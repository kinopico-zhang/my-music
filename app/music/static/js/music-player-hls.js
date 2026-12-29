// music-player-hls — HLS 队列播放模式 (1.9.0): 整条队列交给 iOS 原生
// 媒体管线 (AVPlayer 原生跨 EXT-X-DISCONTINUITY 连播), 切歌不依赖页面
// JS —— iOS 26/27 把 PWA 页面挂起时音频和切歌照走 (真机 12-26 实锤
// 病根, 调研见 rafaelcmm/WebKit 295518)。仅 Safari/iOS + 在线启用;
// 离线或别的引擎回落老路 (blob 直读, 预取仓照建不误离线听)。
"use strict";
/* global audioElement, currentTrack: writable, logPlayback, lyricsCache,
          noteAudioSourceChanged, playQueue: writable, prefetchLyrics,
          renderPlayerChrome, reportPlay, startAudio, trackChangeListeners,
          updateMediaSession, updatePlayButtons */
/* exported hlsBegin, hlsDeactivate, hlsQueueActive, hlsQueueTotal,
            hlsRebuildNext, hlsTimeTick, hlsTimelineIndexAt, playbackOffset,
            seekPlaybackOffset */

let hlsTimeline = null;   // [{tid, start, base, end}] 队列时间轴 (m3u8 解析)
let hlsOn = false;        // 当前源是否为 HLS 队列
let hlsURLSeq = 0;        // 重建 URL 序号 (防同参 URL 重放不出声)
let hlsWarm = null;       // 1.9.12 末曲预热的下一条队列 {trackId, url, text}

function hlsQueueActive() {
  return hlsOn;
}

/** 队列总时长 (ended 假完防御用): 还剩大把内容却报完 = 假完。 */
function hlsQueueTotal() {
  return hlsTimeline && hlsTimeline.length
    ? hlsTimeline[hlsTimeline.length - 1].end : 0;
}

/** 老路接管 (loadTrack 的 hlsBegin 兜底分支): 收 HLS 旗 —— 时间轴映射/
    预取闸门/饿死救援分支全部回老路口径 (残留真旗 = 老路源被当队列记账)。 */
function hlsDeactivate() {
  hlsOn = false;
}

function hlsSupported() {
  return navigator.onLine !== false
    && audioElement().canPlayType("application/vnd.apple.mpegurl") !== "";
}

/** 曲内位置 (存档/锁屏/进度条统一口径): HLS = 时间轴映射, 老路 = 元素。 */
function playbackOffset() {
  const t = audioElement().currentTime;
  if (!hlsOn || !hlsTimeline) return t;
  const idx = hlsTimelineIndexAt(t);
  const seg = hlsTimeline[idx];
  return seg ? t - seg.start + seg.base : t;
}

/** 拖条落点: HLS 换算到时间轴 (只在本曲区间), 老路直写。 */
function seekPlaybackOffset(seconds) {
  const audio = audioElement();
  if (!hlsOn || !hlsTimeline) {
    audio.currentTime = seconds;
    return;
  }
  const seg = hlsTimeline[hlsTimelineIndexAt(audio.currentTime)];
  if (!seg) return;
  // 1.9.11 坐标系修正: seconds 是曲内位置 — 先映回本组的队列区间再钳,
  // 老公式拿曲内秒去和队列尾 (几百秒) 比, 拖到 base 之前全被钳回组头
  // (恢复起播的断点 = 真机「拖不动, 老弹回中间」实锤)
  audio.currentTime = Math.max(seg.start,
    Math.min(seconds - seg.base + seg.start, seg.end));
}

function hlsTimelineIndexAt(time) {
  if (!hlsTimeline) return -1;
  for (let i = hlsTimeline.length - 1; i >= 0; i -= 1) {
    if (time >= hlsTimeline[i].start) return i;
  }
  return -1;
}

/** m3u8 文本 → 时间轴 (EXT-X-MAP 组 = 一首曲, EXTINF 累加 = 位置)。 */
function hlsParse(text) {
  const entries = [];
  let acc = 0;
  let cur = null;
  for (const line of text.split("\n")) {
    const mapMatch = /URI="[^"]*hls\/(\d+)\/init/.exec(line);
    if (mapMatch) {
      cur = { tid: Number(mapMatch[1]), start: acc, base: 0, end: Infinity };
      entries.push(cur);
      continue;
    }
    const infMatch = /^#EXTINF:([\d.]+),/.exec(line);
    if (infMatch && cur) acc += Number(infMatch[1]);
  }
  for (let i = 0; i + 1 < entries.length; i += 1) {
    entries[i].end = entries[i + 1].start;
  }
  if (entries.length) entries[entries.length - 1].end = acc;   // 尾组真终点
  return entries;
}

/** 开一条 HLS 队列 (loadTrack 的分支入口): 从 startTrack@startAt 起。
    落不了地 (离线/拉取炸/首曲非 FLAC 被滤) 返回 false 走老路。 */
async function hlsBegin(track, autoplay, startTime) {
  if (!playQueue || !track || !hlsSupported()) return false;
  // 1.9.11: 单曲循环只装当前曲 (m3u8 一遍, ended→重开); 列表装整窗
  // 1.9.12 末曲预热命中: 复用预热的 URL+清单 (字节已进缓存, 息屏冷启动
  // 从 ~16s 塌成秒起 — URL 必须一字不差, 段的 nonce 才对得上)
  const warm = hlsWarm && hlsWarm.trackId === track.track_id
    && !Math.max(0, startTime || 0) ? hlsWarm : null;
  const ids = playQueue.repeat === "one" ? String(track.track_id)
    : playQueue.tracks.map((t) => t.track_id).join(",");
  const url = warm ? warm.url
    : `/music/api/hls-queue?tracks=${ids}&startTrack=${track.track_id}`
      + `&startAt=${Math.max(0, startTime || 0)}`
      + `&_r=${++hlsURLSeq}`;   // 1.9.9 防重: 同参重建也必是真新 URL
  let text;
  try {
    text = warm ? warm.text : await (await fetch(url)).text();
  } catch (_error) {
    return false;
  }
  const entries = hlsParse(text);
  if (!entries.length || entries[0].tid !== track.track_id) return false;
  hlsWarm = null;   // 消费掉 (或换目标作废)
  // 首曲 base: 曲长 − 组时长 (断点吸附掉的头部; 曲目时长元数据略有出入
  // 只影响显示/存档的秒级精度, 不影响播放)
  const firstSpan = entries[0].end - entries[0].start;
  entries[0].base = Math.max(0, (track.duration_seconds || firstSpan) - firstSpan);
  hlsTimeline = entries;
  hlsOn = true;
  const audio = audioElement();
  logPlayback("switch", `→ #${track.track_id} hls 队列 ${entries.length} 首`
    + `${autoplay ? " auto" : ""}`);
  audio.src = url;   // 每次重建都是新 URL (295518 workaround: 防死连接重放)
  noteAudioSourceChanged();
  if (autoplay) startAudio().catch(() => updatePlayButtons());
  return true;
}

/** timeupdate 每拍: 时间轴跨曲了 (AVPlayer 原生切, 页面只跟账本)。 */
function hlsTimeTick() {
  if (!hlsOn || !hlsTimeline || !playQueue) return;
  const idx = hlsTimelineIndexAt(audioElement().currentTime);
  const entry = idx >= 0 ? hlsTimeline[idx] : null;
  if (!entry || !currentTrack || entry.tid === currentTrack.track_id) return;
  const qIdx = playQueue.tracks.findIndex((t) => t.track_id === entry.tid);
  if (qIdx < 0) return;
  playQueue.position = qIdx;
  currentTrack = playQueue.tracks[qIdx];
  reportPlay(currentTrack.track_id);  // 原生切歌没有 playing 事件, 自己报
  lyricsCache.delete(currentTrack.track_id);
  prefetchLyrics(currentTrack);
  renderPlayerChrome();
  updateMediaSession();
  for (const listener of trackChangeListeners) listener(currentTrack);
  logPlayback("wrap", `#${currentTrack.track_id} hls 原生切歌`);
  if (idx === hlsTimeline.length - 1) hlsWarmNextQueue();   // 1.9.12 末曲预热
}

/** 1.9.12 末曲预热: 播到队列最后一组, 提前把下一条队列 (回绕/下一窗)
    的清单和 init+头几段拉进 HTTP 缓存 — ended→重建的字节全命中, 息屏
    冷启动不再有十几秒死寂空窗 (真机 16s vs 亮屏 0.4s 实锤)。URL 由
    这里分配, hlsBegin 命中时原样复用 (段的 nonce 才对得上)。 */
function hlsWarmNextQueue() {
  if (!hlsOn || !playQueue || !currentTrack || hlsWarm) return;
  const next = playQueue.position + 1;
  const tail = next >= playQueue.tracks.length;
  if (tail && playQueue.repeat !== "all") return;   // 队尾不循环: 没有下一条
  const track = playQueue.repeat === "one" ? currentTrack
    : playQueue.tracks[tail ? 0 : next];
  const ids = playQueue.repeat === "one" ? String(track.track_id)
    : playQueue.tracks.map((t) => t.track_id).join(",");
  const url = `/music/api/hls-queue?tracks=${ids}&startTrack=${track.track_id}`
    + `&startAt=0&_r=${++hlsURLSeq}`;
  fetch(url).then((response) => response.text()).then((text) => {
    hlsWarm = { trackId: track.track_id, url, text };
    const wanted = [];
    for (const line of text.split("\n")) {
      const map = /URI="([^"]+)"/.exec(line);
      if (map) wanted.push(map[1]);
      else if (/^\/music\/media\/hls\/\S+\.mp4$/.test(line)) wanted.push(line);
      if (wanted.length >= 7) break;    // init + 头 6 段
    }
    for (const seg of wanted) fetch(seg).catch(() => {});
  }).catch(() => { hlsWarm = null; });
}

/** 播列表到尾 (ended) 或冻死重建: 从队列下一首 (或本曲断点) 重开一条。 */
async function hlsRebuildNext(autoplay) {
  if (!hlsOn || !playQueue || !currentTrack) return false;
  const next = playQueue.position + 1;
  const tail = next >= playQueue.tracks.length;
  if (tail && playQueue.repeat !== "all") return false;   // 队尾: 同老路停住
  return hlsBegin(playQueue.tracks[tail ? 0 : next], autoplay === true, 0);
}
