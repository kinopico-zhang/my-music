// music-player-audio-events — audio 元素事件 (1.8.166 极简重写)。
// 播放/暂停/重试的本体在 music-player-core; 这里只绑事件 + 渲染进度
// (playing/pause/ended/timeupdate/wrap/error; 1.8.149~165 全退役)。
"use strict";
/* global $, audioElement, autoCache, bindScrubber, checkStarvedPlayback,
          directStreamURL, downloads, enhanceSliderTouch, currentTrack,
          healStarvedPlayback, logPlayback, notePlaybackFailed,
          notePlaybackSucceeded,
          pauseByApp: writable, playInterrupted: writable,
          playbackDuration, playQueue, playRecorded: writable, playerNext,
          prefetchNextTrack, rearmMediaSession, renderTimes, reportPlay,
          resetHealState, savePlayerState, savePlayerStateThrottled,
          scrubbing: writable, startAudio, syncPositionState,
          updateMediaSession, updatePlayButtons, highlightActiveLyric */
/* exported bindPlayerAudioEvents, noteAudioSourceChanged, noteManualSeek, lastKnownTime */

let lastKnownTime = 0;    // 最后推进位置 (死亡报告观测用)
let endedRetries = 0;    // 提前 ended 的重挂次数 (出声复位; 2 次后放行切歌)
let truncatedRefetched = false;   // 1.8.175 本曲已截断换血一次 (防死循环)
let srcChangedAt = 0;     // 1.8.177 换源时刻 (陈货 ended 判废: 竞态绞杀元凶)
let lastTick = 0;       // 上拍位置 (wrap 判定: 高位跳回 = 播完一圈)
let manualSeekAt = 0;   // 最近一次人为 seek (拖条/锁屏不算播完跳回)
let lastAdvanceAt = 0;  // 1.8.176 位置最近一次真推进 (饿死判定用)

/** 换源了 (换曲/缓存升级): 状态旗复位。 */
function noteAudioSourceChanged() {
  resetHealState();
  truncatedRefetched = false;
  srcChangedAt = Date.now();
  lastTick = 0;   // 1.8.181 新源上拍清零: 旧源的高位不得再当 wrap 判据
  lastAdvanceAt = Date.now();   // 1.8.183 饿死窗口也从新源起算 (0 会立刻误判)
}

function noteManualSeek() {   // 1.8.181 人为 seek 记号: 拖条/锁屏落点前调, wrap 3 秒豁免
  manualSeekAt = Date.now();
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
  // 1.8.172 loop 跳回 = 切歌信号 (loop=true 永不自然结束, 播到尾跳回 0)。
  // 1.8.181 真机跳回未必派发 seeking (15.8→4.2 零事件实锤) — seeking +
  // timeupdate 两路都判「高位跳回」; 没判成 wrap 的 seeking 记人为 seek。
  function fromFloorFor() {
    return Math.min(3, (playbackDuration() || 6) * 0.5);   // 短曲跟半曲走
  }
  function handleWrap() {
    lastTick = 0;              // 先清上拍: 同一圈跳回只切一次 (两路并发)
    if (playQueue && playQueue.repeat === "one") {
      playRecorded = false;    // 单曲循环每圈算一遍 (loop 自己跳)
      return;
    }
    logPlayback("wrap", `#${currentTrack ? currentTrack.track_id : 0} loop 跳回切歌`);
    playerNext(true);   // 1.8.173 不先 pause: 静音窗给系统关会话 (code=4 连拒); 声音贴声音换
  }
  audio.addEventListener("seeking", () => {
    const from = lastTick;
    const to = audio.currentTime;
    if (from > fromFloorFor() && to < 1.5 && from - to > 2
        && Date.now() - manualSeekAt > 3000) {
      handleWrap();
      return;
    }
    manualSeekAt = Date.now();   // 人为/程序 seek: 3 秒内的跳回不算播完
  });
  audio.addEventListener("loadedmetadata", () => {
    renderTimes(audio.currentTime, playbackDuration());
    syncPositionState();
  });
  for (const eventName of ["play", "pause", "seeked", "ratechange"]) {
    audio.addEventListener(eventName, syncPositionState);
  }
  audio.addEventListener("timeupdate", () => {
    const prevTick = lastTick;
    if (audio.currentTime > lastTick + 0.05) lastAdvanceAt = Date.now();
    lastTick = audio.currentTime;
    // 1.8.181 wrap 兜底: 真机跳回有时零事件 (15.8→4.2 实锤), 高位跳回即信号
    if (prevTick > fromFloorFor() && audio.currentTime < prevTick - 2
        && Date.now() - manualSeekAt > 3000 && !scrubbing) handleWrap();
    checkStarvedPlayback(audio);     // 1.8.183 后台饿死看门狗 (冻结期 tick 还在发)
    lastKnownTime = audio.currentTime;
    savePlayerStateThrottled();        // 出声就存档
    prefetchNextTrack();               // 深度预取: 保持未来 60s 在本地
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
    // 1.8.177 陈货 ended 判废 (真机 14:48 案: wrap 切歌与提前 ended 重试
    // 两路 play 打架绞死元素, 下一首 1.7s 无声亡): 换源 1.5s 内的 ended
    // 是旧源残事件 — 丢弃 (自然尾 ended 在曲中加载数分钟后才来, 不误伤)
    if (Date.now() - srcChangedAt < 1500) {
      logPlayback("stale-ended-drop", "换源残事件");
      return;
    }
    // iOS 解码偶发提前 ended (20:09 案: 26.5/114 「完」, 音频停=通道死,
    // 后续全拒): 没到库长就报完 = 假完, 重挂续播 (≤2 次, 之后放行切歌)
    const total = playbackDuration();
    const early = total > 30 && audio.currentTime < total - 5 && currentTrack;
    if (early && endedRetries < 2) {
      endedRetries += 1;
      logPlayback("early-ended",
                  `@${Math.round(audio.currentTime)}/${Math.round(total)} 重挂`);
      startAudio().catch(() => updatePlayButtons());
      return;
    }
    // 1.8.175 截断换血: 攒满两回提前 ended = 本地字节被截 (真机实锤: 坏
    // 盘窗口的脏下载/缓存, 42s 只存 18s) —— 逐出两仓 + 换网络源断点续播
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
      return;
    }
    // 1.8.176→183 饿死救援 (真机实报「到 boss 没声音」; 12-26 实锤 blob
    // 74/115s 冻住零事件): 播放中位置 6 秒没推进 = 饿死, 统一处置在 core
    // (重挂; 两连卡逐出换网络源, blob 毒字节也治)
    if (currentTrack && !a.paused && !a.ended && lastKnownTime > 3
        && Date.now() - lastAdvanceAt > 6000) {
      healStarvedPlayback();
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
