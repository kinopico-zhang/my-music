// music-playback-log — 播放打断遥测发送器 (1.8.145): 打断全生命周期事件
// 单发上报 (POST /api/playback-log, keepalive 带走, 失败不重试 —— 遥测
// 图的是下次排障有因果链, 丢一笔下一笔照样看得见故事)。事件稀疏 (打断
// 认出/幽灵判定/自愈出手/医果/复活), 不是心跳, 不会刷屏。
// 1.8.147 打点面铺满 (用户「日志不够就加更多日志」): boot/restore/tap/
// unlock/ended/play-hang/element-error/unfreeze 全进同一份档; JS 运行错
// 与未捕获拒绝也收进来 —— iOS 特有的炸裂以前只能靠猜。同一消息只记前
// 3 次 (同一条错误循环复发不刷爆 2MB 滚动档)。加载序在最前 (music.html
// 首个播放器脚本): 错误钩子挂得越早, 掉的越少。
/* exported logPlayback */
"use strict";

/* global currentTrack, audioElement */

function logPlayback(line, detail, trackId, pos) {
  const track = trackId === undefined ? (currentTrack ? currentTrack.track_id : 0) : trackId;
  const at = pos === undefined
    ? (currentTrack ? audioElement().currentTime : -1) : pos;
  try {
    fetch("/music/api/playback-log", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      keepalive: true,
      body: JSON.stringify({
        ua: String(navigator.userAgent || "").slice(0, 280),
        events: [{ t: Date.now(), line: String(line).slice(0, 24),
                   track_id: track | 0, pos: Math.max(-1, at),
                   detail: String(detail || "").slice(0, 80) }],
      }),
    }).catch(() => {});
  } catch (_e) { /* 遥测发不出去不影响听歌 */ }
}

// JS 运行错 / 未捕获拒绝进同一份档 (1.8.147): iOS 上页面炸了没有控制台
// 可看, 打进 jsonl 才有现场。显式传 trackId=0/pos=-1 —— currentTrack 那
// 时候可能还没定义 (此脚本加载在 state 之前)。
const seenPageErrors = new Map();
function logPageError(kind, message) {
  const text = String(message).slice(0, 120);
  const seen = (seenPageErrors.get(text) || 0) + 1;
  seenPageErrors.set(text, seen);
  if (seen <= 3) logPlayback(kind, text.slice(0, 80), 0, -1);
}
addEventListener("error", (event) => {
  if (!event || !event.message) return;   // 资源加载失败 (无 message) 不算
  const where = String(event.filename || "").split("/").pop();
  logPageError("js-error", `${where}:${event.lineno || 0} ${event.message}`);
});
addEventListener("unhandledrejection", (event) => {
  const reason = event && event.reason;
  logPageError("js-rejection", reason && reason.name
    ? `${reason.name}: ${reason.message || ""}` : String(reason));
});
