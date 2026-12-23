// music-player-heal — 幽灵播放自愈的判定驱动 (1.8.145 出声路本体, 1.8.147
// 补第二驱动)。后台被导航播报夺走会话后进度冻结: timeupdate 每拍过判定,
// 冻结超 10 秒同源重挂续播 (退避+封顶见 music-player-ghost-heal 头注);
// 后台每分钟还醒一拍正好搭车。1.8.147 慢轮询补位: timeupdate 只有出声
// 才发 —— 元素哑死 (play() 挂起/会话被夺后彻底静默) 后判定器采不到样,
// 医不了哑死态; 挂个慢轮询, 前台照跑, 后台冻结期间不跑, 但 iOS 后台每
// 分钟的唤醒拍会补触发 overdue 的 interval —— 哑死态下每醒一拍就有一拍
// 采样 (用户暂停/拖进度条的误医闸都在判定器本体里)。
// 1.8.152 饥饿型 pause 立即自愈: 外网听歌网络波动断流, 缓冲播尽 → 系统
// 掐会话发 pause —— pause 到页面冻结有窗口 (打点能到 = 页面活着), 抢跑
// 重挂拉流 (判定 isStarvedPause 住 handoff.js)。从 music-player-audio-events
// 拆出 (JS 200 行帽按域分家)。
"use strict";
/* global audioElement, createGhostHealDetector, currentTrack,
          fakeEndedStreak: writable, gapPadStart, isStarvedPause,
          lastInterruptAt: writable,
          logPlayback, pendingNetworkRetry: writable, retryAfterNetworkDrop,
          scrubbing: writable, unlockPlay, updatePlayButtons */
/* exported maybeHealGhostPlayback, healStarvedPause */

const ghostHeal = createGhostHealDetector();   // 1.8.145 出声路上的幽灵自愈判定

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
      // 医失败 (对方占着会话/play 被拒): load 已把元素掐停 —— 界面同步成
      // 诚实暂停, 别留「按钮显示在播、实际没声」的僵尸 (2026-12-06 实报)
      // 1.8.157 补垫: play 被拒常因页面无活跃音频 (假 playing 撤垫案) —
      // 垫回去撑住会话, 下一刀的 play 不再被拒 (页面活着垫就起得来)
      logPlayback("heal-rejected", String(error && error.name || error));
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
