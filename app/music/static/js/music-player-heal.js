// music-player-heal — 幽灵播放自愈的判定驱动 (1.8.145 本体, 147 补第二
// 驱动)。后台被夺会话后进度冻结: timeupdate 每拍过判定, 冻结超 10 秒
// 同源重挂续播 (退避+封顶见 ghost-heal 头注);
// 后台每分钟还醒一拍正好搭车。1.8.147 慢轮询补位: timeupdate 只有出声
// 才发 —— 元素哑死 (play() 挂起/会话被夺后彻底静默) 后判定器采不到样,
// 医不了哑死态; 挂个慢轮询, 前台照跑, 后台冻结期间不跑, 但 iOS 后台每
// 分钟的唤醒拍会补触发 overdue 的 interval —— 哑死态下每醒一拍就有一拍
// 采样 (用户暂停/拖进度条的误医闸都在判定器本体里)。
// 1.8.152 饥饿型 pause 立即自愈 (判定住 handoff.js); 从 audio-events 分家。
"use strict";
/* global audioElement, createGhostHealDetector, currentTrack, localBlobFor,
          logPlayback, noteAudioSourceChanged, rebuildAudioElement, startAudio,
          toast,
          trackLocalCached, unlockPlay, updatePlayButtons,
          playingObjectURL: writable, loadSequence: writable,
          fakeEndedStreak: writable, gapPadStart, isStarvedPause,
          lastInterruptAt: writable, scrubbing: writable */
/* exported maybeHealGhostPlayback, healStarvedPause,
            notePlaybackFailed, notePlaybackSucceeded,
            recoverFailedPlayback, resetErrorStreak, retryAfterNetworkDrop,
            armNetworkRetry, discardNetworkRetry */

const ghostHeal = createGhostHealDetector();

// 挂起重试的模块级状态 (1.8.158 随域从 sources 搬来; 死亡报告共享读)
let pendingNetworkRetry = false;
let networkRetryTimer = 0;
let networkRetryAttempts = 0;
let networkRetryToasted = false;
let lastRecoverAt = 0;   // 1.8.145 出声路上的幽灵自愈判定

/** 幽灵自愈 (1.8.145): 判定器说该医了 —— 同源重挂续播 (unlockPlay 保进度,
    拒了=对方还占着会话, 下次醒再试, 判定器管退避和封顶)。拖进度条时
    (scrubbing) 进度本来就不走, 别误医。 */
function maybeHealGhostPlayback() {
  const audio = audioElement();
  if (!currentTrack || scrubbing) return;
  if (!ghostHeal.sample(Date.now(), audio.currentTime, audio.paused)) return;
  lastInterruptAt = lastInterruptAt || Date.now();
  logPlayback("ghost-heal", `第 ${ghostHeal.healCount()} 刀`);
  unlockPlay().then(() => logPlayback("heal-ok", "重挂续播成功"))
    .catch((error) => {
      // 医失败 (对方占着会话/play 被拒): 界面同步成诚实暂停 (不留僵尸);
      // 1.8.157 补垫撑会话; 1.8.162 TypeError (WebKit 内部错 = 元素坏死,
      // 16:31 案自愈链被它炸断, 「停了也不切歌」) —— 换新元素, 下一刀
      // 在干净元素上不再抛
      logPlayback("heal-rejected", String(error && error.name || error));
      if (error && error.name === "TypeError") {
        rebuildAudioElement();
        startAudio().catch(() => updatePlayButtons());
        return;
      }
      gapPadStart("被拒补垫");
      updatePlayButtons();
    });
}

// 第二驱动 (1.8.147): 30 秒一拍 (E2E 可用 __GHOST_POLL_MS 调快)。挂顶层
// 不进 bind —— 判定自带闸 (无曲/拖条/用户暂停都不动手), 谁先醒谁采样。
const healPollMs = Number(window.__GHOST_POLL_MS) || 30000;
setInterval(() => {
  maybeHealGhostPlayback();
  if (pendingNetworkRetry) retryAfterNetworkDrop();   // 1.8.154 唤醒拍重试
}, healPollMs);

/** 饥饿型 pause 的立即自愈 (1.8.152): noteAudioPaused 认出打断后过一嘴 —
    进度贴着缓冲末尾 (饿死, 判定住 handoff.js) 就当场 unlockPlay 重挂拉流,
    抢在页面冻结前; 连击上限复用 fakeEndedStreak (出声复位, 3 次网络真断
    就诚实暂停)。抢声型 (缓冲充足) 返回 false, 走 1.8.83 只立旗的老路。 */
function healStarvedPause() {
  const audio = audioElement();
  const ranges = audio.buffered;
  if (!isStarvedPause({ pos: audio.currentTime,
                        hasBuffer: ranges && ranges.length > 0,
                        bufferedEnd: ranges && ranges.length
                          ? ranges.end(ranges.length - 1) : 0 })) {
    return false;
  }
  logPlayback("interrupt", "pause-starved");
  if (fakeEndedStreak >= 3) {   // unlockPlay 自愈连击 (出声复位): 真断别死循环
    updatePlayButtons();
    return true;
  }
  fakeEndedStreak += 1;
  unlockPlay().catch(() => updatePlayButtons());
  return true;
}

// ---- 失败兜底 + 挂起重试域 (1.8.158 从 sources 分家) ----
/** 出声了: 断网挂起重试不需要了 (playing 事件里调)。 */
let errorStreak = 0;   // element-error 连击 (2 次 = 半坏元素, 换零件)

function notePlaybackSucceeded() {
  networkRetryToasted = false;   // 下次断网重新提一声
  networkRetryAttempts = 0;      // 1.8.153 出声了: 重试连击清零 (下次首试快)
  errorStreak = 0;               // 1.8.163 出声复位 (原调 audio-events,
  // iOS 蜂窝 script 竞态炸过, 搬回自家时序免疫)
  discardNetworkRetry();
}

/** 播放挂了: 本地有整曲立刻原位置接着放, 没有挂起重试 (1.8.96 只剩
    这一路; code 4 信号差与文件烂分不清, 跳歌是用户才能定的)。 */
function notePlaybackFailed() {
  gapPadStart("error挂起");   // 1.8.155 垫住会话: 页面活重试链才活
  // 1.8.163 error 4 连击 = 半坏元素 (5005 案四轮全炸): 换零件
  if (audioElement().error && audioElement().error.code === 4) {
    errorStreak += 1;
    if (errorStreak >= 2) {
      errorStreak = 0;
      logPlayback("rebuild", "error 4 连击换新元素");
      rebuildAudioElement();
      startAudio().catch(() => updatePlayButtons());
      return;
    }
  } else {
    errorStreak = 0;
  }
  if (!currentTrack) return
  if (Date.now() - lastRecoverAt < 3000) {   // 刚救回又挂: 计时节流
    armNetworkRetry();
    return;
  }
  if (trackLocalCached(currentTrack.track_id)) recoverFailedPlayback();
  else armNetworkRetry();
}

/** 失败兜底 (1.8.76): 当前曲先问本地字节, 有就原位置接着放; 没有转
    挂起等信号 (救不回强续跳歌那套 1.8.96 撤了, 跳过是用户才能定的)。 */
async function recoverFailedPlayback() {
  const track = currentTrack;
  if (!track) return;
  const at = audioElement().currentTime;   // 挂掉时的位置, 缓存救回接着放
  const token = ++loadSequence;
  const blob = await localBlobFor(track.track_id);
  if (token !== loadSequence || currentTrack !== track) return;   // 已经切走了
  if (!blob) {
    armNetworkRetry();   // 索引说有缓存, 字节却读不出: 当断网挂起 (计时节流)
    return;
  }
  lastRecoverAt = Date.now();   // 出手打点: 挂了又立刻挂, notePlaybackFailed 转挂起
  logPlayback("recover", `#${track.track_id} 缓存救回 @${Math.round(at)}s`);
  const audio = audioElement();
  const source = URL.createObjectURL(blob);
  if (playingObjectURL) URL.revokeObjectURL(playingObjectURL);
  playingObjectURL = source;
  audio.src = source;
  noteAudioSourceChanged();
  if (at > 0 && track.duration_seconds) {
    audio.currentTime = Math.min(at, track.duration_seconds - 1);   // blob 是整曲, 旧位置接得上
  }
  startAudio().catch(() => {});
}

/** 挂起重试: 缓存有换缓存源, 没有再拉流; 还断就再来 (节流)。绝不跳歌。 */
function retryAfterNetworkDrop() {
  discardNetworkRetry();
  logPlayback("network-retry", currentTrack ? `#${currentTrack.track_id}` : "");
  if (!currentTrack) return;
  if (trackLocalCached(currentTrack.track_id)) {
    recoverFailedPlayback();
    return;
  }
  startAudio().catch(() => {});
}

/** 断网挂起: 歌和位置原地不动, 首试 3 秒、退避 15 秒, 出声作废。
    1.8.153 撤 document.hidden 闸: 后台断流也重试 (接上正在播的歌 ≠ 自己
    开声; 别的 app 占会话时 play 被拒, 无害抢不动)。 */
function armNetworkRetry() {
  pendingNetworkRetry = true;
  if (!networkRetryTimer) {
    const delay = networkRetryAttempts === 0 ? 3000 : 15000;
    networkRetryTimer = setTimeout(() => {
      networkRetryTimer = 0;
      if (!pendingNetworkRetry) return;
      networkRetryAttempts += 1;   // 出动过: 之后的挂起走退避档
      retryAfterNetworkDrop();
    }, delay);
  }
  if (!networkRetryToasted) {
    networkRetryToasted = true;
    toast("信号断了, 回来会自动接着放");
  }
}

/** 挂起重试作废: 换曲了/出声了就是不需要了 (loadTrack 与 playing 事件里调)。 */
function discardNetworkRetry() {
  pendingNetworkRetry = false;
  if (networkRetryTimer) {
    clearTimeout(networkRetryTimer);
    networkRetryTimer = 0;
  }
}

// 回前台: 挂起中的断网重试即刻试一把 (开车等红灯点亮手机那下)。
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && pendingNetworkRetry) {
    retryAfterNetworkDrop();
  }
});
