// music-player-audio-events — My Music 播放器 audio 元素事件 (出声计数/进度/播完切歌/兜底存档)。
// 拆自 music-player.js (结构化重构: 按逻辑再切一刀, 前半按钮事件留在 music-player-events)。
// 1.8.70 起播即重挂锁屏键位 (iOS 只认出声那刻的键位), play/playing 各挂一遍。
// 1.8.71 起播/暂停统一入口: iOS 被别的 App 打断会把 audio 掐进「拒播」态,
// 直接 play() 不走 —— 非自发 pause 记成打断, 下次起播先同源 load() 重挂
// 解锁, 进度放回原位 (1.8.73 两道闸: 换源补刀不算; seek 位置对时长才放行)。
// 1.8.74 进度显示不信 audio.duration (流上 seek 后翻脸), 换库时长。
// 1.8.76 播放挂了交给 notePlaybackFailed (缓存救回/连挂封顶), 不只弹一句。
// 1.8.78 加过「打断后自动续播」, 1.8.83 撤了 (自动恢复抢别的 app 声音)。
// 1.8.84-86 会话被夺的三副面孔都修: 裸 play() 被拒当打断重挂; 没收
// pause 的幽灵 (paused false + timeupdate 停更超 5 秒) 记打断; 起播入口
// 直接探, 解冻回前台自愈。
// 1.8.124 出声计数走补报队列 (play-outbox.js), 排行离线不缺账。
// 1.8.145 幽灵自愈挪进出声路本体 (ghost-heal 判定): 后台被导航播报夺走
// 会话后进度冻结, 老探针的入口后台到不了 —— timeupdate 每拍过判定, 冻
// 结超 10 秒同源重挂续播 (退避+封顶, 见 ghost-heal 头注); 后台每分钟还
// 醒一拍 (tick 唤醒源) 正好搭车。滑杆渲染/拖动同批搬 slider; 打断全生命
// 周期打点走 music-playback-log (interrupt/ghost-heal/heal-ok/resume)。
"use strict";
/* global $, audioElement, bindScrubber, currentTrack,
          createGhostHealDetector, renderTimes, logPlayback,
          highlightActiveLyric,
          maybeHandoffEarly, notePlaybackFailed, notePlaybackSucceeded,
          playbackDuration,
          playQueue, playRecorded: writable, playerNext,
          rearmMediaSession, reportPlay, savePlayerState, savePlayerStateThrottled, updateMediaSession,
          scrubbing: writable, syncPositionState, updatePlayButtons */
/* exported bindPlayerAudioEvents, noteAudioSourceChanged, pauseAudio,
            startAudio */

// ------------------------------------------------ 起播/暂停 (audio 元素的主人)

let pauseByApp = false;       // 我们自己掐的 pause (按钮/锁屏/换源) —— pause 事件好认出系统打断
let playInterrupted = false;  // 系统掐的暂停 (别的 App 抢声音): 下次起播先同源重挂解锁
let lastTimeupdateAt = 0;     // 元素最近一次报 timeupdate 的时刻 (幽灵播放探针, 会话被夺/页面冻结后停更)
let lastInterruptAt = 0;      // 打断认出的时刻 (1.8.145 遥测: 复活时带上死了多久)

const ghostHeal = createGhostHealDetector();   // 1.8.145 出声路上的幽灵自愈判定

/** 幽灵自愈 (1.8.145): 判定器说该医了 —— 同源重挂续播 (unlockPlay 保进度,
    拒了=对方还占着会话, 下次醒再试, 判定器管退避和封顶)。拖进度条时
    (scrubbing) 进度本来就不走, 别误医。 */
function maybeHealGhostPlayback() {
  const audio = audioElement();
  if (!currentTrack || scrubbing) return;
  if (!ghostHeal.sample(Date.now(), audio.currentTime, audio.paused)) return;
  playInterrupted = true;         // 医的也是打断解锁路: load() 重挂 + 进度放回
  lastInterruptAt = lastInterruptAt || Date.now();
  logPlayback("ghost-heal", `第 ${ghostHeal.healCount()} 刀`);
  unlockPlay().then(() => logPlayback("heal-ok", "重挂续播成功"))
    .catch((error) => logPlayback("heal-rejected", String(error && error.name || error)));
}

function startAudio() {
  // 1.8.86 幽灵探针在起播入口本体: 自称在播但 timeupdate 停更超 5 秒 =
  // 会话早被夺走/页面冻过, 裸 play() 只会假成功没声 —— 直接重挂, 全入口盖住。
  if (playInterrupted ||
      (!audioElement().paused && Date.now() - lastTimeupdateAt > 5000)) {
    return unlockPlay();
  }
  // 1.8.84 裸 play() 被拒 (AbortError 除外 —— 换源/暂停的正常接力): 元素
  // 被掐进拒播态而打断旗没立上 —— 当被打断重挂再试一把, 再拒照实抛。
  // 只在明确起播请求后兜, 绝不自己开声 (1.8.83 撤自动续播的规矩不破)。
  return audioElement().play().catch((error) => {
    if (error && error.name === "AbortError") throw error;
    playInterrupted = true;
    return unlockPlay();
  });
}

/** 打断解锁 (1.8.71 机制本体): 被打断后 iOS 把 audio 掐进「拒播」态, 直接
    play() 要么被拒要么挂着不出声 —— 同源 load() 重挂才肯走。进度放回要过
    闸: 位置在当前源时长内 (时长要在 load() 前读, load 一跑就归零)。 */
function unlockPlay() {
  const audio = audioElement();
  const at = audio.currentTime;
  const resumable = at > 0 && isFinite(audio.duration) && at < audio.duration - 1;
  audio.load();
  if (resumable) audio.currentTime = at;
  return audio.play().then((result) => {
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
}

/** 换了音频源 (loadTrack 换曲/缓存直读升级): 打断解锁态作废, 不然
    startAudio 会把刚挂好的源再白重挂一次。 */
function noteAudioSourceChanged() {
  playInterrupted = false;
  ghostHeal.reset();   // 1.8.145 幽灵判定随换源归零 (不跨曲携带)
}

function bindPlayerAudioEvents(audio) {
  // 滑杆命中区增强 (进度条轨道 7px 手指按不准, 外面垫 28px 拖拽面):
  // 1.8.76 拆去 music-player-slider, 代码逐字节未动
  // 1.8.145 滑杆渲染/拖动整块搬去 music-player-slider (本模块顶到 200 行帽)
  bindScrubber(audio);

  // 解冻自愈 (1.8.86, 实报第三轮): 看长视频期间 iOS 冻结整个页面, 控制中
  // 心按键没人接 (viewport 医生事件迟到 8 分钟为证) —— 冻结的页面救不了,
  // 回前台这刻把幽灵播放归位成诚实暂停, 点播放即真声。30 秒门槛防误伤。
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" &&
        !audio.paused && Date.now() - lastTimeupdateAt > 30000) pauseAudio();
  });

  audio.addEventListener("playing", () => {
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
    lastTimeupdateAt = Date.now();   // 幽灵播放探针 (1.8.85): 还在出声推进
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
    if (currentTrack) notePlaybackFailed();
  });

  window.addEventListener("pagehide", savePlayerState);
}
