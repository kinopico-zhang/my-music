// music-playback-log — 播放打断遥测发送器 (1.8.145): 打断全生命周期事件
// 单发上报 (POST /api/playback-log, keepalive 带走, 失败不重试 —— 遥测
// 图的是下次排障有因果链, 丢一笔下一笔照样看得见故事)。事件稀疏 (打断
// 认出/幽灵判定/自愈出手/医果/复活), 不是心跳, 不会刷屏。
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
