// music-player-death-report — 死亡报告 (1.8.156, 纯观测零修复): 回前台
// 这刻把「死时」的完整现场一口气报上来 —— iOS 后台冻住页面后手机上
// 到底什么状态 (音频元素每字段/缓冲时轴/自救各旗/垫片/网络), 现有
// 打点全是「死前碎片」, 每次排障都靠猜。冻结≠销毁: 内存变量跨冻结存
// 活, 醒来时读到的就是死时状态。POST /api/death-report 落
// data/death-reports.jsonl, 快照走大 payload (事件打点的 80 字符封顶
// 装不下)。谁登录都能报。
"use strict";
/* global audioElement, currentTrack, fakeEndedStreak, gapPadInfo,
          lastInterruptAt, lastTimeupdateAt, pauseByApp, playInterrupted,
          pendingNetworkRetry, scrubbing */
/* exported sendDeathReport */

function scriptVerOf(needle) {
  const el = document.querySelector(`script[src*="${needle}"]`);
  return (el && el.src.match(/[?&]v=(\d+)/) || [])[1] || "?";
}

/** 死时现场快照: 音频元素全字段 + 缓冲时轴 (判饿死) + 自救各旗 +
    垫片 + 网络环境。回前台 (thaw) 时触发, 距上次 timeupdate 的毫秒数
    告诉我们「声音实际停了多久」。 */
function collectDeathReport() {
  const audio = audioElement();
  const buffered = [];
  try {
    for (let i = 0; i < audio.buffered.length; i++) {
      buffered.push([Math.round(audio.buffered.start(i)),
                     Math.round(audio.buffered.end(i))]);
    }
  } catch (_e) { /* 读时轴个别浏览器炸, 不挡报告 */ }
  return {
    t: Date.now(),
    reason: "thaw",
    track: currentTrack ? currentTrack.track_id : 0,
    ver: `ev${scriptVerOf("music-player-audio-events.js")}`
      + `/src${scriptVerOf("music-player-sources.js")}`
      + `/pad${scriptVerOf("music-player-gap-pad.js")}`,
    audio: {
      paused: audio.paused, ended: audio.ended,
      readyState: audio.readyState, networkState: audio.networkState,
      currentTime: Math.round(audio.currentTime * 10) / 10,
      duration: isFinite(audio.duration) ? Math.round(audio.duration) : null,
      src: audio.src.startsWith("blob:") ? "blob"
        : (audio.src.includes("/stream/") ? "net" : "other"),
      error: audio.error ? { code: audio.error.code } : null,
      buffered,
    },
    heal: {
      playInterrupted, pauseByApp, fakeEndedStreak,
      pendingNetworkRetry, scrubbing,
      msSinceTimeupdate: lastTimeupdateAt ? Date.now() - lastTimeupdateAt : -1,
      msSinceInterrupt: lastInterruptAt ? Date.now() - lastInterruptAt : -1,
      pad: gapPadInfo(),
    },
    page: {
      hidden: document.hidden, online: navigator.onLine,
      conn: (navigator.connection || {}).effectiveType || "",
    },
    mediaSession: (navigator.mediaSession || {}).playbackState || "",
  };
}

/** 回前台报一发 (fire-and-forget: 网络都断的话下次回前台再补)。 */
function sendDeathReport() {
  try {
    fetch("/music/api/death-report", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectDeathReport()),
    }).catch(() => {});
  } catch (_e) { /* 收集本身炸 (元素没影) 也不挡回前台 */ }
}
