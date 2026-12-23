// music-player-play-watchdog — play() 挂起看门狗 (1.8.147)。
// iOS 会话被别的 App (导航播报) 占着时, audio.play() 的 promise 可能永
// 不落定 —— 不 resolve 也不 reject, play/pause/playing 事件一个不发:
// 按钮停在旧图标 (updatePlayButtons 全靠事件刷)、没有声音、打点也全哑
// (遥测全挂在事件上, 生产实锤一条没到 = 「点播放按钮图标都不变」)。
// 1.8.159 升级为医生: 续命只信 timeupdate 且 currentTime 在推 (1.8.157
// 铁律: playing/paused/progress 都会假 —— 死亡报告 15:08 案实锤假
// playing 把 1.8.147 版 watchdog 喂饱, blob 起播挂 24.5 秒无人医, 专辑
// 第二首就死); 数据齐 (readyState≥2) 5 秒不推进 = 挂起 → 当场
// unlockPlay 重挂再试 (1.8.158 的 reblob 路), 连击两次封顶诚实暂停。
// 慢轮询 (heal, 30s) 仍是兜底; 掐 pause 会伪装成用户暂停掐死循环, 不掐。
"use strict";
/* global logPlayback, unlockPlay, updatePlayButtons */
/* exported playWithWatchdog, resetHangHealStreak */

let hangHealStreak = 0;   // watchdog 医挂起连击 (真出声复位, 2 次封顶)

function resetHangHealStreak() { hangHealStreak = 0; }

function playWithWatchdog(audio) {
  const hangMs = Number(window.__PLAY_HANG_MS) || 5000;
  const promise = Promise.resolve(audio.play());
  let settled = false;
  let lastTime = -1;          // TU 推进判据: currentTime 真在走才续命
  const onTick = () => {
    if (settled) return;
    if (audio.currentTime > lastTime + 0.01) { lastTime = audio.currentTime; arm(); }
  };
  let timer = 0;
  function arm() {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (settled) return;
      if (audio.readyState < 2) { arm(); return; }   // 拉数据: 慢网不是挂起
      if (lastTime >= 0) { arm(); return; }          // TU 推进过: 活着
      logPlayback("play-hang", `第 ${hangHealStreak + 1} 医 (TU 未推)`);
      if (hangHealStreak >= 2) {                     // 封顶: 诚实暂停留证
        updatePlayButtons();
        return;
      }
      hangHealStreak += 1;
      unlockPlay().catch(() => updatePlayButtons());  // 当场医 (reblob/重挂)
    }, hangMs);
  }
  audio.addEventListener("timeupdate", onTick);
  arm();
  return promise.then(
    (value) => { settled = true; clearTimeout(timer); return value; },
    (error) => { settled = true; clearTimeout(timer); throw error; })
    .finally(() => audio.removeEventListener("timeupdate", onTick));
}
