// music-player-audio-events — audio 元素事件 (出声计数/进度/播完切歌/兜底存档); 按钮事件在 music-player-events。
// 1.8.70-86 会话被夺三面孔; 1.8.145+ 幽灵自愈 (heal)。1.8.147 看门狗
// (1.8.159 升医生); 1.8.151 假 ended 闸 (handoff.js); 1.8.155 空窗垫
// (gap-pad); 1.8.158 blob 重造 (reblob); 1.8.160 闸读 lastKnownTime。
"use strict";
/* global $, audioElement, bindScrubber, enhanceSliderTouch, currentTrack,
          gapPadStart, gapPadStop, ghostHeal, healStarvedPause, isFakeEnded,
          highlightActiveLyric, logPlayback, maybeHandoffEarly,
          maybeHealGhostPlayback, reblobCurrentSource, notePlaybackFailed,
          reblobCurrentSource, resetHangHealStreak, notePlaybackFailed, notePlaybackSucceeded, playbackDuration, playWithWatchdog,
          renderTimes, playQueue, playRecorded: writable, playerNext,
          rearmMediaSession, reportPlay, savePlayerState, savePlayerStateThrottled,
          updateMediaSession, scrubbing: writable, syncPositionState, updatePlayButtons */
/* exported bindPlayerAudioEvents, noteAudioSourceChanged, pauseAudio,
            startAudio, unlockPlay */

// ------------------------------------------------ 起播/暂停 (audio 元素的主人)

let pauseByApp = false;       // 我们自己掐的 pause (按钮/锁屏/换源) —— pause 事件好认出系统打断
let playInterrupted = false;  // 系统掐的暂停 (别的 App 抢声音): 下次起播先同源重挂解锁
let lastTimeupdateAt = 0;     // 元素最近一次报 timeupdate 的时刻 (幽灵播放探针, 会话被夺/页面冻结后停更)
let lastInterruptAt = 0;      // 打断认出的时刻 (1.8.145 遥测: 复活时带上死了多久)
let lastKnownTime = 0;        // 最后推进到的位置: ended 时元素已被复位, 闸读它才准
let fakeEndedStreak = 0;      // 本曲连续假 ended 次数 (1.8.151 重挂防死循环)

function startAudio() {
  // 1.8.86 幽灵探针: 自称在播但 TU 停更超 5 秒 = 裸 play() 假成功, 直接重挂。
  if (playInterrupted ||
      (!audioElement().paused && Date.now() - lastTimeupdateAt > 5000)) {
    return unlockPlay();
  }
  // 1.8.84 裸 play() 被拒 (AbortError 除外 —— 换源/暂停的正常接力): 元素
  // 被掐进拒播态而旗没立上 —— 当被打断重挂再试一把, 再拒照实抛; 只在
  // 明确起播请求后兜, 绝不自己开声 (1.8.83 规矩不破)。
  return playWithWatchdog(audioElement()).catch((error) => {
    if (error && error.name === "AbortError") throw error;
    playInterrupted = true;
    return unlockPlay();
  });
}

/** 打断解锁 (1.8.71): 被打断后 iOS 把 audio 掐进「拒播」态, 裸 play() 被
    拒或挂起 —— 重挂才肯走; 进度放回要过闸 (重挂前读时长)。blob 源走
    reblobCurrentSource 重造 URL (1.8.158: iOS 上 blob 经 load() 会打残)。 */
async function unlockPlay() {
  gapPadStart("重挂空窗");   // 1.8.155 重挂空窗垫 (被拒不退步)
  const audio = audioElement();
  const at = audio.currentTime;
  const resumable = at > 0 && isFinite(audio.duration) && at < audio.duration - 1;
  playInterrupted = true;
  if (audio.src.startsWith("blob:") && await reblobCurrentSource()) {
    logPlayback("unlock", `blob 重造 @${Math.round(at)}s`);
  } else {
    logPlayback("unlock", `同源重挂 @${Math.round(at)}s`);
    audio.load();
  }
  if (resumable) audio.currentTime = at;
  return playWithWatchdog(audio).then((result) => {
    playInterrupted = false;   // 出声在望, 打断态正式销
    return result;
  });
}

/** 自己发起的暂停: 记一笔, pause 事件来时才认得出「不是我们掐的 = 系统
    打断」。幽灵例外 (1.8.85): 会话被夺时元素没收 pause, 暂停键是用户在
    纠正幽灵态 —— 记成打断 (下次点播放走重挂)。 */
function pauseAudio() {
  const audio = audioElement();
  if (audio.paused) return;
  if (Date.now() - lastTimeupdateAt > 5000) playInterrupted = true;
  else pauseByApp = true;
  audio.pause();
}

/** pause 事件到了: 自发的销旗; 系统掐的记成打断 (1.8.71 解锁路), 只立旗
    不自动恢复 (1.8.83 撤)。换源的补刀 pause 不算 (readyState 没到元数据)。 */
function noteAudioPaused() {
  if (pauseByApp) {
    pauseByApp = false;
    return;
  }
  if (audioElement().readyState < 2) return;   // 新源未装载的 pause = 换源补刀
  if (audioElement().ended) return;   // 自然播完的 pause = 切歌接力, 不是打断
  playInterrupted = true;
  lastInterruptAt = Date.now();
  logPlayback("interrupt", "pause-unowned");
  // 打断一落地就重申锁屏键位/元数据: iOS 交出会话后可能丢 action handlers
  updateMediaSession();
  healStarvedPause();   // 1.8.152 饿死型 (缓冲耗尽): 立即重挂抢跑冻结窗口
}

/** 换源了 (换曲/缓存直读升级): 打断解锁态作废, 免得 startAudio 白重挂。 */
function noteAudioSourceChanged() {
  playInterrupted = false;
  ghostHeal.reset();   // 1.8.145 幽灵判定随换源归零 (不跨曲携带)
}

function bindPlayerAudioEvents(audio) {
  // 1.8.147 幽灵判定的第二驱动 (慢轮询) 拆去 music-player-heal —— 这边
  // timeupdate 每拍照旧过判定 (出声路的快驱动)。

  audio.addEventListener("playing", () => {
    resetHangHealStreak();  // 1.8.159 真出声了: watchdog 医挂连击复位
    fakeEndedStreak = 0;   // 假 ended 连击复位 (1.8.151 出声=网络活了)
    rearmMediaSession();   // 1.8.70 iOS 认出声那刻的键位, 重挂 (幂等)
    if (lastInterruptAt) {   // 1.8.145 打断复活: 带上死了多久 (遥测闭环)
      logPlayback("resume", `死 ${Math.round((Date.now() - lastInterruptAt) / 60000)} 分钟`);
      lastInterruptAt = 0;
    }
    notePlaybackSucceeded();   // 1.8.76 出声了: 连挂计数清零
    // 真正出声了才算"听过" (恢复现场直接暂停的不算); 暂停续播不重复报。
    // 1.8.124 发后不管退役: 走补报队列 (integration 的 reportPlay) —— 报不上暂存本机等回网补, 排行离线也不缺账
    if (playRecorded || !currentTrack) return;
    playRecorded = true;
    reportPlay(currentTrack.track_id);
  });
  audio.addEventListener("play", () => {
    updatePlayButtons();
    rearmMediaSession();   // 1.8.70 play 一落地就重挂, 缓冲久也不怕 (playing 再兜一次)
  });
  audio.addEventListener("pause", () => {
    updatePlayButtons();
    savePlayerState();
    noteAudioPaused();   // 1.8.71 区分自发暂停与系统打断 (打断 → 起播先解锁)
  });
  audio.addEventListener("loadedmetadata", () => {
    renderTimes(audio.currentTime, playbackDuration());
    syncPositionState();
  });
  // 锁屏进度是浏览器外推估的: 暂停/跳句/拖动/变速后不重报就自顾自走。
  for (const eventName of ["play", "pause", "seeked", "ratechange"]) {
    audio.addEventListener(eventName, syncPositionState);
  }
  audio.addEventListener("timeupdate", () => {
    if (audio.currentTime > 0.05) gapPadStop();   // 1.8.157 真出声才撤垫
    lastTimeupdateAt = Date.now();   // 幽灵播放探针 (1.8.85): 还在出声推进
    lastKnownTime = audio.currentTime;
    maybeHealGhostPlayback();        // 1.8.145 幽灵自愈: 后台导航打断的断播就地医
    savePlayerStateThrottled();      // 1.8.144 出声就存档 (后台定时器冻结也丢不了)
    maybeHandoffEarly();             // 后台连播提前接力 (1.8.100): 趁还响着切
    // 显示基准走 playbackDuration (库时长): 元素时长在 iOS 流上 seek 后会
    // 翻脸 (NaN / 偏短); 进度钳在 [0,1] (见 slider 头注)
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
    // 假 ended 闸 (1.8.151): 流连接被杀后 iOS 把「缓冲播尽」当播完 (日志
    // 六起: 进度离库长 20~267s) —— 库时长可信, 离结尾还远就不切歌, 重挂
    // 续播; 连击三次网络真死就诚实暂停 (判定 handoff.js, node 直测)
    if (isFakeEnded({ pos: lastKnownTime, duration: playbackDuration(),
                      streak: fakeEndedStreak })) {
      fakeEndedStreak += 1;
      logPlayback("fake-ended", currentTrack ? `#${currentTrack.track_id} `
        + `${Math.round(audio.currentTime)}/${Math.round(playbackDuration())}s 重挂` : "重挂");
      unlockPlay().catch(() => updatePlayButtons());
      return;
    }
    fakeEndedStreak = 0;   // 真 ended: 连击复位
    logPlayback("ended", currentTrack ? `#${currentTrack.track_id} 自然播完` : "自然播完");
    if (playQueue && playQueue.repeat === "one") {   // 单曲循环: 回开头重播
      audio.currentTime = 0;
      playRecorded = false;   // 1.8.142: 每圈都是一遍完整收听, 重报一次
      startAudio().catch(() => {});
      return;
    }
    playerNext(true);   // 1.8.66 自然播完强续播 (其余切歌都保持原播放状态)
  });
  audio.addEventListener("error", () => {
    // 兜底在 music-player-sources (notePlaybackFailed): 1.8.96 起出错一律
    // 不跳歌 —— 缓存救回或挂起重试, 跳过是用户才能定的
    logPlayback("element-error", `code=${audio.error ? audio.error.code : "?"}`);
    if (currentTrack) notePlaybackFailed();
  });

  window.addEventListener("pagehide", savePlayerState);

  // 滑杆命中区增强 (进度条轨道 7px 手指按不准, 外面垫 28px 拖拽面):
  // 1.8.76 拆去 music-player-slider; 1.8.145 渲染/拖动块搬 slider 时误删
  // enhanceSliderTouch (外观层跟着丢, 进度条退 iOS 原生 range), 补回。
  // 1.8.148 垫底 + 包起来记档: 这两行依赖 slider.js 的全局, 手机缓存咬
  // 住一份坏档 (生产实锤 2026-12-06: bindScrubber undefined → 断链炸在
  // 事件绑定前头, 播放键不刷 + 连播死 + 开局存档恢复全没跑) —— 单点炸
  // 不许断整条事件层, 进度条退原生拖不动, 播停/切歌/进度显示全活着。
  try {
    enhanceSliderTouch($("#fp-scrub"));
    bindScrubber(audio);
  } catch (error) {
    logPlayback("slider-bind-failed", String(error && error.message || error));
  }
}
