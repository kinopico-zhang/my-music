// music-player-thaw — 页面解冻/回前台的归位与续播 (1.8.149 拆自
// audio-events, JS 200 行帽按域分家)。
// 1.8.86 解冻自愈: 看长视频期间 iOS 冻结整个页面, 控制中心按键没人接
// (viewport 医生事件迟到 8 分钟为证) —— 冻结的页面救不了, 回前台这刻把
// 幽灵播放归位成诚实暂停, 点播放即真声。30 秒门槛防误伤。
// 1.8.149 打断自动续播 (小红书实案 2026-12-21): <3 秒的短打断 iOS 自己
// 会续 (用户「秒关视频音乐能回来」正是系统行为); 长打断 (>3 秒) iOS
// 不再自动恢复, PWA 后台又冻着 (timeupdate/setInterval 全停, 每分钟
// 唤醒拍也只在出声时才有) —— 回前台这刻是恢复的可靠时机。打断旗在
// (playInterrupted = 系统 pause-unowned 认出; 用户自己暂停走 pauseByApp,
// 不误续) 且元素确实停着 → 同源重挂续播。1.8.83 撤的是「打断一落地就排
// 小步重试抢别的 app 声音」, 这里人都回 app 了, 不算抢。
"use strict";
/* global audioElement, currentTrack, logPlayback, pauseAudio, sendDeathReport,
          playInterrupted, unlockPlay, updatePlayButtons, lastTimeupdateAt */

document.addEventListener("visibilitychange", () => {
  const audio = audioElement();
  if (document.visibilityState !== "visible") return;
  sendDeathReport();   // 1.8.156 死亡报告: 回前台这刻把死时现场全量报上来
  if (!audio.paused && Date.now() - lastTimeupdateAt > 30000) {
    // 归位成诚实暂停 (pauseAudio 幽灵分支顺手立打断旗) 后不收手 —— 落到
    // auto-resume 自动续: 冻死归来的幽灵 (非用户纠正) 用户要的是「回来
    // 就响」(1.8.158 死亡报告: 幽灵态 paused=false 曾挡住 auto-resume)
    logPlayback("unfreeze", "回前台把幽灵播放归位成诚实暂停");
    pauseAudio();
  }
  if (playInterrupted && audio.paused && currentTrack) {
    logPlayback("auto-resume", "回前台续播被打断的歌");
    unlockPlay().catch(() => updatePlayButtons());   // 被拒=诚实暂停不留僵尸
  }
});
