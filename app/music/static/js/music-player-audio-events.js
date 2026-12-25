// music-player-audio-events — audio 元素事件 (1.8.166 极简重写)。
// 播放/暂停/重试的本体在 music-player-core; 这里只绑事件 + 渲染进度:
// playing (键位/出声复位) / pause (认系统打断) / ended (切下一首 ——
// 数据在本地, blob 完整文件 ended 可信, 无需假 ended 闸) / timeupdate
// (进度 + 深度预取节流 + 存档) / error (3 秒重试一次, core)。
// 1.8.149~165 的看门狗/幽灵判定/接力裁决/静音垫/解冻归位全退役。
"use strict";
/* global $, audioElement, autoCache, bindScrubber, directStreamURL,
          downloads, enhanceSliderTouch, currentTrack,
          logPlayback, notePlaybackFailed, notePlaybackSucceeded,
          pauseByApp: writable, playInterrupted: writable,
          playbackDuration, playQueue, playRecorded: writable, playerNext,
          prefetchNextTrack, rearmMediaSession, renderTimes, reportPlay,
          resetHealState, savePlayerState, savePlayerStateThrottled,
          scrubbing: writable, startAudio, syncPositionState,
          unlockPlay, updateMediaSession, updatePlayButtons, highlightActiveLyric */
/* exported bindPlayerAudioEvents, noteAudioSourceChanged, lastKnownTime */

let lastKnownTime = 0;    // 最后推进位置 (死亡报告观测用)
let endedRetries = 0;    // 提前 ended 的重挂次数 (出声复位; 2 次后放行切歌)
let truncatedRefetched = false;   // 1.8.175 本曲已截断换血一次 (防死循环)
let srcChangedAt = 0;     // 1.8.177 换源时刻 (陈货 ended 判废: 竞态绞杀元凶)
let lastTick = 0;       // 上拍位置 (wrap 判定: from > 3 且 to < 1.5)
let manualSeekAt = 0;   // 最近一次手动 seek (拖条不算播完跳回)
let lastAdvanceAt = 0;  // 1.8.176 位置最近一次真推进 (饿死判定用)

/** 换源了 (换曲/缓存升级): 状态旗复位。 */
function noteAudioSourceChanged() {
  resetHealState();
  truncatedRefetched = false;
  srcChangedAt = Date.now();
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
  // 1.8.172 loop 跳回 = 切歌信号 (Andy Yeung 正解): loop=true 永不自然
  // 结束 (ended 会关会话且后台拒重开); 播到尾浏览器跳回 0 发 seeking —
  // 同一事件里完成切歌 (不用 timer, 后台 timer 会延迟)
  audio.addEventListener("seeking", () => {
    const from = lastTick;
    const to = audio.currentTime;
    // 1.8.180 wrap 门槛适配短曲: from > 3 在 3.2s 的曲上永远差一拍
    // (最后 timeupdate 落在 2.9s, 差 0.1 秒就到不了门槛 → 单曲死循环,
    // 真机实报「第二首单曲循环」) — 改为跟时长走: 超过半曲即算播过
    const fromFloor = Math.min(3, (playbackDuration() || 6) * 0.5);
    const wrapped = from > fromFloor && to < 1.5 && from - to > Math.min(2, fromFloor)
      && Date.now() - manualSeekAt > 3000;   // 3 秒内拖过条: 是人拖的
    if (!wrapped) return;
    if (playQueue && playQueue.repeat === "one") {
      playRecorded = false;      // 单曲循环每圈算一遍 (loop 自己跳)
      return;
    }
    logPlayback("wrap", `#${currentTrack ? currentTrack.track_id : 0} loop 跳回切歌`);
    playerNext(true);   // 1.8.173 不先 pause: 换源本身会掐旧声, pause 只会
    // 在 swap 前后白开一扇静音窗 —— 系统就趁这窗关会话 (iOS27 VM 实测
    // 切歌后 play() 被 code=4 连拒死循环的引信); 声音贴着声音换, 会话不松口
  });
  audio.addEventListener("seeked", () => {   // 标记手动 seek (拖条)
    if (scrubbing) manualSeekAt = Date.now();
  });
  audio.addEventListener("loadedmetadata", () => {
    renderTimes(audio.currentTime, playbackDuration());
    syncPositionState();
  });
  for (const eventName of ["play", "pause", "seeked", "ratechange"]) {
    audio.addEventListener(eventName, syncPositionState);
  }
  audio.addEventListener("timeupdate", () => {
    if (audio.currentTime > lastTick + 0.05) lastAdvanceAt = Date.now();
    lastTick = audio.currentTime;
    lastKnownTime = audio.currentTime;
    savePlayerStateThrottled();        // 出声就存档
    prefetchNextTrack();               // 深度预取: 保持未来 60s 在本地
    // 1.8.172: 切歌信号 = loop 跳回 (下方 wrap 监听), 不再赌拍距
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
    // 1.8.177 陈货 ended 判废 (真机 14:48 案: #5009 毒字节尾上 wrap 切歌
    // 与提前 ended 重试同时出手, 两路 play 打架把元素绞死, 下一首 1.7s 无
    // 声亡): 换源后 1.5 秒内到的 ended 是旧源的残事件 —— 丢弃, 让换源
    // 那条路独自走完 (真机的自然尾 ended 在曲中加载数分钟后才来, 不误伤)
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
    // 1.8.175 截断换血: 攒满两回提前 ended = 本地字节被截 (真机实锤: 坏盘
    // 窗口的脏下载/缓存, 42s 只存 18s, 播到假尾就死) —— 逐出两仓 + 换网络
    // 源从断点续播, 本曲一次 (换完仍假完就放行切歌, 不死循环)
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
    // 1.8.176 饿死救援 (真机实报「到 boss 没声音了也不切歌」): 蜂窝连接
    // 僵死时元素挂着「播放中」但位置冻住 (无错无事件, 只剩预取在空转)
    // —— 回前台位置 6 秒没推进 + 流源 = 饿死, 重挂流断点续播 (元素
    // 「播放中」时 startAudio 会空转, 必须走 unlockPlay 的重挂路)
    if (currentTrack && !a.paused && !a.ended && lastKnownTime > 3
        && Date.now() - lastAdvanceAt > 6000
        && !a.src.startsWith("blob:")) {
      logPlayback("starved-thaw",
                  `@${Math.round(lastKnownTime)}s 流饿死重挂`);
      unlockPlay().catch(() => updatePlayButtons());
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
