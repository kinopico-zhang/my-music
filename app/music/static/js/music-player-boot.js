// music-player-boot — My Music 播放器开局接线: 绑事件 + 恢复上次现场 (须最后加载)。
// 拆自 music-player.js (结构化重构: 按逻辑再切一刀, 前半按钮事件留在 music-player-events)。
"use strict";
/* global audioElement, bindPlayerEvents, currentTrack, logPlayback,
          playerRestore, playerStateServerBackfill */

bindPlayerEvents();
playerRestore();
playerStateServerBackfill();   // 1.8.142: 本地档没了从服务端捞 (异步, 不挡开局)
// 1.8.147 开机打点: 每次打开应用留一行 (恢复没恢复、恢复了谁) —— 排障
// 时对时间轴: 这行之后紧跟着的行为都是同一会话的故事
// 1.8.153 打点带播放器版本 (动态取 audio-events 的 ?v=, 不手抄): 排障时
// 一眼看出这局跑的哪版代码 (用户令「日志里加上前端版本号就知道有没有重启」)
const scriptVer = (needle) => {
  const el = document.querySelector(`script[src*="${needle}"]`);
  return (el && el.src.match(/[?&]v=(\d+)/) || [])[1];
};
logPlayback("boot", (currentTrack
  ? `开局恢复 #${currentTrack.track_id} @ ${Math.round(audioElement().currentTime)}s`
  : "开局无现场") + ` · 播放器 v${scriptVer("music-player-audio-events.js")
    || "?"} 兜底 v${scriptVer("music-player-sources.js") || "?"}`);
