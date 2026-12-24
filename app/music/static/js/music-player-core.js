// music-player-core — 播放核心 (1.8.166 按用户方案重写)。
//
// 用户方案: 「把播放列表当做一个完整的音频」—— 深度预取保持未来 60
// 秒的音频全在本地 (music-player-prefetch), 播放永远优先本地字节,
// ended 就切下一首 (数据在, 秒切没有空窗)。
//
// 旧的自愈机器 (play-watchdog 看门狗 / ghost-heal 幽灵判定 / 假 ended
// 闸 / handoff 慢窗接力 / gap-pad 空窗静音垫 / thaw 解冻归位 ——
// 1.8.149~165 十七层补丁) 全部退役: 那是「切歌现场等网络」时代的病,
// 数据永远在本地就没有那些病。出错只做一件简单的事: 3 秒后重试
// 一次, 再不行就诚实停下 (按钮显示真实状态, 不留僵尸)。
//
// 事件绑定/锁屏键位/MediaSession 住各旧文件 (接线名不变); 这里是
// 起播/暂停/重试的本体。
"use strict";
/* global audioElement, currentTrack, logPlayback, reblobCurrentSource,
          updatePlayButtons */
/* exported pauseAudio, startAudio, notePlaybackFailed,
            notePlaybackSucceeded, playInterrupted, pauseByApp,
            resetHealState */

let playInterrupted = false;  // 被系统掐过: 下次起播先重挂
let pauseByApp = false;       // 我们自己掐的 pause (认系统打断用)

// 1.8.166 兼容垫: iOS 可能咬着旧缓存的 script (机器退役后函数不存在,
// 旧代码调用炸 Can't find variable 断按钮 —— 用户「甚至不能点击播放」
// 实锤)。退役名单全部 no-op 兜底, 旧缓存跑在新页面不炸。
for (const legacy of [
  "discardNetworkRetry", "retryAfterNetworkDrop", "armNetworkRetry",
  "maybeHealGhostPlayback", "gapPadStart", "gapPadStop", "gapPadInfo",
  "maybeHandoffEarly", "isFakeEnded", "isStarvedPause", "healStarvedPause",
  "resetHangHealStreak", "resetErrorStreak", "rebuildAudioElement",
  "safeCall", "shouldHandoffEarly", "createGhostHealDetector",
]) {
  if (typeof window[legacy] === "undefined") window[legacy] = () => undefined;
}

let retryTimer = 0;         // 出错后的那一次 3 秒重试
let retried = false;        // 本曲试过了 (出声复位; 一曲只自救一次)

/** 换曲了: 打断/暂停旗复位 (loadTrack 调)。 */
function resetHealState() {
  playInterrupted = false;
  pauseByApp = false;
  retried = false;
  clearTimeout(retryTimer);
  retryTimer = 0;
}

/** 起播: 本地优先 (blob 直读), 裸 play 被拒就重挂一次。 */
function startAudio() {
  const audio = audioElement();
  if (playInterrupted || (!audio.paused && audio.currentTime === 0
                          && !audio.readyState)) {
    return unlockPlay();
  }
  return Promise.resolve(audio.play()).catch((error) => {
    if (error && error.name === "AbortError") throw error;   // 换源接力
    playInterrupted = true;
    return unlockPlay();
  });
}

/** 重挂: blob 重造新 URL (iOS 上 blob 经 load() 会打残), 流同源 load。 */
async function unlockPlay() {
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
  return Promise.resolve(audio.play()).then((result) => {
    playInterrupted = false;
    return result;
  });
}

/** 暂停 (用户/锁屏/换源都走这): pause 事件好认出「不是我们掐的」。 */
function pauseAudio() {
  const audio = audioElement();
  if (audio.paused) return;
  pauseByApp = true;         // 旗供 pause 事件认自发暂停 (events 层读)
  audio.pause();
}

/** 出错 (audio error 事件调): 当场重挂一发 (趁切歌余温 —— iOS 后台
    无音频时 timer 会冻死, 3 秒后的重试永远不触发, 19:54 案死寂实锤),
    3 秒后再兜一发, 都坏就诚实停。error = 元素拒播态, 重试走重挂路。 */
function notePlaybackFailed() {
  const audio = audioElement();
  logPlayback("element-error",
              `code=${audio.error ? audio.error.code : "?"}`);
  if (!currentTrack || retried) {          // 本曲已试过: 诚实暂停
    updatePlayButtons();
    return;
  }
  // 1.8.173 code=4 且在后台 = 会话被系统关掉的拒答, 重挂只会再被拒
  // (WebKit 173332: 后台拒重开) 还白开死窗烧电; 立旗收手, 回前台
  // visibilitychange 的续播接手 (用户回前台 = 一秒内自己响)
  if (document.hidden && audio.error && audio.error.code === 4) {
    playInterrupted = true;
    updatePlayButtons();
    return;
  }
  retried = true;
  playInterrupted = true;                  // 立旗: 回前台恢复也能救
  unlockPlay().catch(() => updatePlayButtons());   // 立即一发 (timer 会冻)
  clearTimeout(retryTimer);
  retryTimer = setTimeout(() => {
    retryTimer = 0;
    const a = audioElement();              // 到点还挂在后台 code=4: 等回前台
    if (document.hidden && a.error && a.error.code === 4) return;
    unlockPlay().catch(() => updatePlayButtons()); // 冻不死就再兜一发
  }, 3000);
}

/** 出声了: 重试资格复位。 */
function notePlaybackSucceeded() {
  retried = false;
  clearTimeout(retryTimer);
  retryTimer = 0;
}
