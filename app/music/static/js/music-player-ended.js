// music-player-ended — ended 事件机器 (1.9.9 从 audio-events 拆出, 那边
// 顶到 200 行帽): 陈货判废 / HLS 假完防御 / 老路假完重挂 + 截断换血 /
// 单曲循环 / 队尾续播。守卫状态住这里; 换源那半经 noteEndedSourceChanged。
"use strict";
/* global autoCache, currentTrack, directStreamURL, downloads, hlsBegin,
          hlsBegin, hlsQueueActive, hlsQueueTotal, hlsRebuildNext,
          logPlayback, noteRepeatLoop, playbackDuration, playbackOffset,
          playQueue, playerNext, resetHealState, startAudio,
          updatePlayButtons */
/* exported bindPlayerEnded, noteEndedSourceChanged, resetEndedGuards */

let endedRetries = 0;          // 提前 ended 的重挂次数 (2 次后放行)
let hlsEarlyEndedRetries = 0;  // 1.9.9 HLS 假完重挂次数 (同款护栏)
let truncatedRefetched = false;   // 本曲已截断换血一次 (防死循环)
let srcChangedAt = 0;          // 换源时刻 (陈货 ended 判废)

/** 换源的 ended 侧半刀 (audio-events 的 noteAudioSourceChanged 调):
    陈货判废起点 + 截断换血资格复位。 */
function noteEndedSourceChanged() {
  resetHealState();
  truncatedRefetched = false;
  srcChangedAt = Date.now();
}

/** 出声了: 假完护栏复位 (playing 事件调)。 */
function resetEndedGuards() {
  endedRetries = 0;
  hlsEarlyEndedRetries = 0;
}

function bindPlayerEnded(audio) {
  audio.addEventListener("ended", () => {
    // 陈货 ended 判废: 换源 1.5s 内 = 残事件, 丢弃
    if (Date.now() - srcChangedAt < 1500) {
      logPlayback("stale-ended-drop", "换源残事件");
      return;
    }
    // 1.9.11 单曲循环要在 HLS 分支前 (队列模式的 m3u8 也会到尾):
    // HLS 从头重开一条 (全新 URL), 老路倒回 0 续播
    if (playQueue && playQueue.repeat === "one") {
      noteRepeatLoop();                  // 每圈都算一遍
      if (hlsQueueActive()) {
        hlsBegin(currentTrack, true, 0).catch(() => updatePlayButtons());
        return;
      }
      audio.currentTime = 0;
      startAudio().catch(() => {});
      return;
    }
    if (hlsQueueActive()) {
      // 1.9.9 假完防御 (老路 early-ended 的 HLS 版): 队列还剩大把内容
      // 却报完 = AVPlayer 早终 (真机实锤: 第 12 首放 3 秒就 ended, 队列
      // 还剩 98%; 一刀信它 = 末两首被吞 + 最后一首自环) — 重挂本曲断点
      // 续 (≤2 次, 仍假完才信它走正常续播)
      if (hlsEarlyEndedRetries < 2 && currentTrack
          && audio.currentTime < hlsQueueTotal() - 10) {
        hlsEarlyEndedRetries += 1;
        logPlayback("hls-early-ended",
                    `@${Math.round(audio.currentTime)}s/`
                    + `${Math.round(hlsQueueTotal())}s 假完重挂`);
        hlsBegin(currentTrack, true, playbackOffset());
        return;
      }
      hlsRebuildNext(true);   // 播列表到尾: 重建下一条 (或回绕)
      return;
    }
    // 偶发提前 ended: 没到库长 = 假完, 重挂续播 (≤2 次)
    const total = playbackDuration();
    const early = total > 30 && audio.currentTime < total - 5 && currentTrack;
    if (early && endedRetries < 2) {
      endedRetries += 1;
      logPlayback("early-ended",
                  `@${Math.round(audio.currentTime)}/${Math.round(total)} 重挂`);
      startAudio().catch(() => updatePlayButtons());
      return;
    }
    // 截断换血: 两回假完 = 字节截断 — 逐出换网络源断点续
    if (early && !truncatedRefetched) {
      truncatedRefetched = true;
      logPlayback("truncated-refetch",
                  `#${currentTrack.track_id} @${Math.round(audio.currentTime)}s`
                  + " 本地字节截断, 逐出换网络源");
      try { downloads.removeDownload(currentTrack.track_id).catch(() => {}); }
      catch (_e) { /* 仓不可用就算了, 换源才是主刀 */ }
      try { if (autoCache) autoCache.remove(currentTrack.track_id).catch(() => {}); }
      catch (_e) { /* 同上 */ }
      const at = audio.currentTime;
      audio.src = directStreamURL(currentTrack.track_id);
      audio.currentTime = at;    // 断点续 (HAVE_NOTHING 时是待生效进度)
      startAudio().catch(() => updatePlayButtons());
      return;
    }
    endedRetries = 0;
    truncatedRefetched = false;
    logPlayback("ended", currentTrack ? `#${currentTrack.track_id} 完` : "完");
    if (playQueue && playQueue.repeat === "one") {
      audio.currentTime = 0;
      noteRepeatLoop();                // 单曲循环每圈都算一遍
      startAudio().catch(() => {});
      return;
    }
    playerNext(true);
  });
}
