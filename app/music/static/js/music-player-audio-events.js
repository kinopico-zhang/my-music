// music-player-audio-events — audio 元素事件 (1.8.166 极简重写)。
// 播放/暂停/重试的本体在 music-player-core; 这里只绑事件 + 渲染进度:
// playing (键位/出声复位) / pause (认系统打断) / ended (切下一首 ——
// 数据在本地, blob 完整文件 ended 可信, 无需假 ended 闸) / timeupdate
// (进度 + 深度预取节流 + 存档) / error (3 秒重试一次, core)。
// 1.8.149~165 的看门狗/幽灵判定/接力裁决/静音垫/解冻归位全退役。
"use strict";
/* global $, audioElement, bindScrubber, enhanceSliderTouch, currentTrack,
          logPlayback, notePlaybackFailed, notePlaybackSucceeded,
          pauseByApp: writable, playInterrupted: writable,
          playbackDuration, playQueue, playRecorded: writable, playerNext,
          prefetchNextTrack, rearmMediaSession, renderTimes, reportPlay,
          resetHealState, savePlayerState, savePlayerStateThrottled,
          scrubbing: writable, startAudio, syncPositionState,
          updateMediaSession, updatePlayButtons, highlightActiveLyric */
/* exported bindPlayerAudioEvents, noteAudioSourceChanged, lastKnownTime */

let lastKnownTime = 0;    // 最后推进位置 (死亡报告观测用)
let endedRetries = 0;    // 提前 ended 的重挂次数 (出声复位; 2 次后放行切歌)

/** 换源了 (换曲/缓存升级): 状态旗复位。 */
function noteAudioSourceChanged() {
  resetHealState();
}

function bindPlayerAudioEvents(audio) {
  audio.addEventListener("playing", () => {
    endedRetries = 0;                // 真出声了: 提前 ended 重挂复位
    updatePlayButtons();
    rearmMediaSession();               // iOS 认出声那刻的键位, 重挂 (幂等)
    notePlaybackSucceeded();           // 出声: 重试资格复位 (core)
    if (playRecorded || !currentTrack) return;   // 出声才算"听过"
    playRecorded = true;
    reportPlay(currentTrack.track_id);
  });
  audio.addEventListener("play", () => {
    updatePlayButtons();
    rearmMediaSession();
  });
  audio.addEventListener("pause", () => {
    updatePlayButtons();
    savePlayerState();
    if (pauseByApp) {                  // 我们掐的: 销旗
      pauseByApp = false;
      return;
    }
    if (audio.readyState < 2 || audio.ended) return;  // 换源补刀/播完接力
    playInterrupted = true;            // 系统掐的: 下次起播先重挂
    logPlayback("interrupt", "pause-unowned");
    updateMediaSession();              // iOS 交出会话后可能丢键位, 重申
  });
  audio.addEventListener("loadedmetadata", () => {
    renderTimes(audio.currentTime, playbackDuration());
    syncPositionState();
  });
  for (const eventName of ["play", "pause", "seeked", "ratechange"]) {
    audio.addEventListener(eventName, syncPositionState);
  }
  audio.addEventListener("timeupdate", () => {
    lastKnownTime = audio.currentTime;
    savePlayerStateThrottled();        // 出声就存档
    prefetchNextTrack();               // 深度预取: 保持未来 60s 在本地
    // 趁还响着提前切: 后台换歌那一瞬 iOS 锁 play (数据在本地也拒,
    // error 4 = 拒绝回执) —— 剩最后一点时提前换, 通道不空窗锁不住。
    // 1.8.170 窗 0.35→1.2: iOS 后台 timeupdate 节流后一秒才一拍,
    // 0.35 的窗被整拍跳过 (20:18 案: 窗口错过 → ended 路 → 通道死
    // → 切歌全拒); 1.2 秒稳吃一拍, 代价是歌尾多裁一点。
    if (document.hidden && !scrubbing && playQueue
        && playQueue.repeat !== "one") {
      const total = playbackDuration();
      if (total > 0 && total - audio.currentTime < 1.2
          && total - audio.currentTime > 0) {
        playerNext(true);
      }
    }
    const total = playbackDuration();
    const progress = total > 0
      ? Math.min(1, Math.max(0, audio.currentTime / total)) : 0;
    $("#mini-progress").style.width = `${Math.round(progress * 100)}%`;
    if (!scrubbing) {
      const scrubber = $("#fp-scrub");
      scrubber.value = String(Math.round(progress * 1000));
      scrubber.style.setProperty("--fill", `${Math.round(progress * 100)}%`);
      renderTimes(audio.currentTime, total);
    }
    syncPositionState();
    highlightActiveLyric();
  });
  audio.addEventListener("ended", () => {
    // iOS 解码偶发提前 ended (20:09 案: 26.5/114 「完」, 音频停=通道死,
    // 后续全拒): 没到库长就报完 = 假完, 重挂续播 (≤2 次, 之后放行切歌)
    const total = playbackDuration();
    if (total > 30 && audio.currentTime < total - 5 && endedRetries < 2) {
      endedRetries += 1;
      logPlayback("early-ended",
                  `@${Math.round(audio.currentTime)}/${Math.round(total)} 重挂`);
      startAudio().catch(() => updatePlayButtons());
      return;
    }
    endedRetries = 0;
    logPlayback("ended", currentTrack ? `#${currentTrack.track_id} 完` : "完");
    if (playQueue && playQueue.repeat === "one") {
      audio.currentTime = 0;
      playRecorded = false;            // 单曲循环每圈都算一遍
      startAudio().catch(() => {});
      return;
    }
    playerNext(true);
  });
  audio.addEventListener("error", () => {
    if (currentTrack) notePlaybackFailed();   // core: 3 秒重试一次
  });
  audio.addEventListener("stalled", () => {
    prefetchNextTrack();               // 数据断顿: 补预取
  });

  // 回前台「回来就响」: 被系统掐停的歌自动续上 (数据在本地, 直接播)
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    const a = audioElement();
    if (a.paused && playInterrupted && currentTrack) {
      startAudio().catch(() => updatePlayButtons());
    }
  });

  window.addEventListener("pagehide", savePlayerState);

  // 滑杆增强 (单点炸不断事件层, 1.8.148 教训)
  try {
    enhanceSliderTouch($("#fp-scrub"));
    bindScrubber(audio);
  } catch (error) {
    logPlayback("slider-bind-failed", String(error && error.message || error));
  }
}
