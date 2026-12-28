// music-player-prefetch — My Music 队列深度预取 (1.8.163 用户方案「整个
// 播放列表当一条超大音频」): 提前把「未来 60 秒」的音频全部拉到本地 —
// 当前曲剩余 + 后续整曲, 直到累计时长 ≥ 地平线。切歌永远走本地字节,
// 流建立/换源空窗/慢窗接力全都不需要 (病根不存在就不用治病)。下一首
// 仍进 prefetched 单槽秒切 (1.8.59), 其余落自动缓存 (autoCacheStash,
// 1.8.77); 当前曲走流时也 fire-and-forget 落缓存 (边播边存, 用户口径
// 「点击播放就边缓存边播放」)。预取不经 SW (iOS 冻 SW 会掐音频)。
"use strict";
/* global autoCacheStash, currentTrack, directStreamURL, hlsQueueActive,
          playQueue, playerCurrentTrackId, prefetched: writable,
          prefetchSequence: writable, queueUpcoming, resolveTrackSource,
          trackLocalCached, audioElement */
/* exported discardPrefetch, prefetchNextTrack */

/** 地平线: 未来这么多秒的音频全在本地 (用户口径「缓存未来 1 分钟」)。 */
const PREFETCH_HORIZON_S = 60;

/** 深度预取: 当前曲剩余 + 后续整曲拉到 ≥ 地平线全在本地; 单曲循环免。
    下一首进 prefetched 槽秒切, 其余 autoCacheStash; 当前曲走流也补拉。 */
function prefetchNextTrack() {
  if (!playQueue || playQueue.repeat === "one") return;   // 单曲循环没有"下一曲"
  // 1.9.8 HLS 队列期预取哑火: 队列由 AVPlayer 自己缓冲, 页面再整曲拉
  // 文件 = 同一根管子两台抽水机 (真机实锤: 切进第 2 首那拍预取开拉第
  // 3 首 8.2MB, 80+ 个请求灌 4 分钟, 段请求被饿死 → 段缓冲耗尽就地哑;
  // stalled 事件还回手补一刀预取 = 死循环放大)
  if (hlsQueueActive()) return;
  // 1.8.179 预取冷却: 落库刚失败 (写入层报错) 60 秒内不再拉 —— 带宽留给
  // 正在播的那首 (真机实锤: 预取死循环重拉同一首 6 次, 播放被饿死在 8 秒)
  if (Date.now() - (window.__musicStashFailAt || 0) < 60000) return;
  const upcoming = queueUpcoming(playQueue);   // [当前, next, next2, ...]
  const audio = audioElement();
  let horizon = Math.max(0,
    (playbackDurationOf(upcoming[0]) || 0) - (audio.currentTime || 0));
  for (let i = 1; i < upcoming.length && horizon < PREFETCH_HORIZON_S; i++) {
    const track = upcoming[i];
    if (!track || !track.playable) continue;
    if (i === 1) prefetchNextIntoSlot(track);   // 下一首: blob 槽 (秒切)
    else prefetchDeepIntoCache(track);          // 更远: 落自动缓存
    horizon += (track.duration_seconds || 0);
  }
  stashCurrentIfStreaming();   // 边播边存 (用户口径)
}

function playbackDurationOf(track) {
  return track && isFinite(track.duration_seconds) ? track.duration_seconds : 0;
}

/** 下一首进 prefetched 单槽 (1.8.59 原路): blob 秒切 + 封面焐热。 */
function prefetchNextIntoSlot(next) {
  if (next.track_id === playerCurrentTrackId()) return;
  if (next.album_id) {
    const warmCover = new Image();
    warmCover.src = `/music/media/albums/${next.album_id}/artwork`;
  }
  if (prefetched && prefetched.trackId === next.track_id) return;   // 已就位
  discardPrefetch();
  const trackId = next.track_id;
  const token = prefetchSequence;
  resolveTrackSource(trackId)
    .then((source) => {
      const stale = token !== prefetchSequence
        || playerCurrentTrackId() === trackId     // 已经切到这首了
        || nextUpcomingTrack() !== next;          // 不再是下一曲
      if (stale) {
        if (source.startsWith("blob:")) URL.revokeObjectURL(source);   // 没人接了: 回收
        return;
      }
      if (source.startsWith("blob:")) {           // 已下载: 缓存直读现成 blob
        prefetched = { trackId, objectURL: source };
        return;
      }
      return fetch(source)                        // 流媒体: 直连拉整曲
        .then((response) => (response.ok ? response.blob()
          : Promise.reject(new Error(`HTTP ${response.status}`))))
        .then((blob) => {
          if (token !== prefetchSequence) return;             // 目标已经变了
          if (playerCurrentTrackId() === trackId) return;     // 已经切到这首了
          if (nextUpcomingTrack() !== next) return;           // 不再是下一曲
          prefetched = { trackId, objectURL: URL.createObjectURL(blob) };
          autoCacheStash(trackId, blob);   // 同一份字节落缓存, 以后不走网络
        });
    })
    .catch(() => { /* 预取失败: 到时候正常走网络 */ });
}

/** 更远的曲落自动缓存 (不占 prefetched 槽; 切到时 trackLocalCached 走 blob)。 */
function prefetchDeepIntoCache(track) {
  if (track.track_id === playerCurrentTrackId()) return;
  if (trackLocalCached(track.track_id)) return;   // 已在本地
  fetch(directStreamURL(track.track_id))
    .then((response) => (response.ok ? response.blob() : null))
    .then((blob) => { if (blob) autoCacheStash(track.track_id, blob); })
    .catch(() => { /* 网络不行就少拉一首, 切到时正常走 */ });
}

/** 当前曲边播边存 (走流且没缓存时): 自愈/重播从此有本地字节。 */
function stashCurrentIfStreaming() {
  const track = currentTrack;
  const audio = audioElement();
  if (!track || !track.playable || trackLocalCached(track.track_id)) return;
  if (audio.src.startsWith("blob:")) return;      // 已在本地读
  fetch(directStreamURL(track.track_id))
    .then((response) => (response.ok ? response.blob() : null))
    .then((blob) => { if (blob) autoCacheStash(track.track_id, blob); })
    .catch(() => {});
}

/** 下一曲 (不含当前; 队列快播完且不循环时没有)。 */
function nextUpcomingTrack() {
  const upcoming = queueUpcoming(playQueue);
  return upcoming.length > 1 ? upcoming[1] : null;
}

function discardPrefetch() {
  prefetchSequence++;              // 在途的旧请求回来也认作过期
  if (prefetched) {
    URL.revokeObjectURL(prefetched.objectURL);
    prefetched = null;
  }
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { prefetchNextTrack, discardPrefetch };
}
