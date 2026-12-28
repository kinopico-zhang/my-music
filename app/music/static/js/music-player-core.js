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
/* global audioElement, autoCache, currentTrack, directStreamURL, downloads,
          hlsBegin, hlsQueueActive, lastAdvanceAt: writable, logPlayback,
          playbackDuration, playbackOffset, reblobCurrentSource,
          updatePlayButtons */
/* exported pauseAudio, startAudio, notePlaybackFailed, checkStarvedPlayback,
            healStarvedPlayback, notePlaybackSucceeded, playInterrupted,
            pauseByApp, resetHealState */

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
let starveStrikes = 0;      // 1.8.183 同一处连续饿死次数 (位置挪窝/换曲复位)
let starveLastPos = -1;     // 上回饿死的位置 (挪 >2s = 救治生效, 重新计数)

// 1.8.183 饿死处置 (真机实锤: blob 源在 74/115s 冻住, 页面活着零事件,
// 锁屏进度是系统外推的假进度 —— 1.8.176 的救援只管流源, blob 卡死没人
// 管): 播放中位置不推进 = 元件卡死 (截断字节/解码僵死/会话被夺的公共
// 终点)。第一下重挂; 同一曲再卡 = 本源字节有毒, 逐出两仓换网络源断点续
// (1.8.175 截断换血同款)。看门狗节流可调 (__MUSIC_STARVE_MS, E2E 用)。
function healStarvedPlayback() {
  const audio = audioElement();
  const at = audio.currentTime;
  // 上回饿死后位置真挪了 (>2s) = 救治生效过, 重新计数; 原地再卡 = 同一处
  // 的死 (截断字节), 连计两回升级逐出。playing 事件不算数: 重挂短暂出声
  // 也会发 playing, 拿它清零就永远停在第一级 (E2E 实锤 ['thaw','thaw'])。
  if (Math.abs(at - starveLastPos) > 2) starveStrikes = 0;
  starveLastPos = at;
  starveStrikes += 1;
  lastAdvanceAt = Date.now();   // 出手即起算: 重挂自己也要一个完整窗口
  if (hlsQueueActive()) {   // 1.9.10: 一档重挂队列; 同位再卡 = 装载僵尸
    if (starveStrikes <= 1) {   // (play() 挂起 1.8.147 病 / 媒体判重拒载)
      logPlayback("starved-thaw", `@${Math.round(at)}s hls 队列重挂`);
      hlsBegin(currentTrack, true, playbackOffset()).then((ok) => {
        if (!ok) unlockPlay().catch(() => updatePlayButtons());
      });
      return;
    }
    logPlayback("starved-remount", `@${Math.round(at)}s hls 重踢装载`);
    audio.load();   // 装载算法重来: m3u8 挂上但一字节不拉的僵尸实锤
    startAudio().catch(() => updatePlayButtons());
    return;
  }
  if (starveStrikes === 1) {
    logPlayback("starved-thaw", `@${Math.round(at)}s 位置冻住重挂`);
    unlockPlay().catch(() => updatePlayButtons());
    return;
  }
  if (!currentTrack) return;
  logPlayback("starved-evict",
              `#${currentTrack.track_id} @${Math.round(at)}s 逐出换网络源`);
  try { downloads.removeDownload(currentTrack.track_id).catch(() => {}); }
  catch (_e) { /* 仓不可用就算了, 换源才是主刀 */ }
  try { if (autoCache) autoCache.remove(currentTrack.track_id).catch(() => {}); }
  catch (_e) { /* 同上 */ }
  audio.src = directStreamURL(currentTrack.track_id) + `&_r=${Date.now()}`;   // 1.8.184 295518 workaround: 救援必全新 URL
  audio.currentTime = at;   // 断点续 (HAVE_NOTHING 时是待生效进度)
  startAudio().catch(() => updatePlayButtons());
}

/** timeupdate 每拍调 (真机冻结期 tick 还在发, 后台也活着): 播放中位置
    30 秒没推进就出手。 */
function checkStarvedPlayback(audio) {
  if (audio.paused || !currentTrack) return;
  // 1.9.8: HLS 的 currentTime 是队列时间轴 (整单几百秒), 拿单曲时长比恒
  // "贴尾" = 看门狗整个队列期失明 (真机: 段缓冲耗尽哑掉 4 分钟无人救,
  // 用户手点下一首才动) —— 曲内口径对照
  const pos = hlsQueueActive() ? playbackOffset() : audio.currentTime;
  if (pos > playbackDuration() - 2) return;   // 贴尾不算
  if (Date.now() - lastAdvanceAt < (window.__MUSIC_STARVE_MS || 30000)) return;
  healStarvedPlayback();
}

/** 换曲了: 打断/暂停旗复位 (loadTrack 调)。 */
function resetHealState() {
  playInterrupted = false;
  pauseByApp = false;
  retried = false;
  starveStrikes = 0;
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

/** 出声了: 重试资格复位 (饿死计数不清 —— 挪窝才算, 见 healStarvedPlayback)。 */
function notePlaybackSucceeded() {
  retried = false;
  clearTimeout(retryTimer);
  retryTimer = 0;
}
