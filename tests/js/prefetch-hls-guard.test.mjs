/* music-player-prefetch.js 的 HLS 闸门回归 (1.9.8): HLS 队列期深度预取必须
   哑火 —— 真机实锤: 原生切进第 2 首那一拍, 预取开拉第 3 首整曲 8.2MB,
   80+ 个请求灌了 4 分钟, AVPlayer 自己的段请求同管被饿死, 段缓冲耗尽
   就地哑掉; stalled 事件还回手补一刀预取 = 死循环放大。 */
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const dir = path.join(path.dirname(fileURLToPath(import.meta.url)),
  "../../app/music/static/js");
const { prefetchNextTrack } =
  require(path.join(dir, "music-player-prefetch.js"));

/** 搭最小桩台: 数 fetch 调用, 其余依赖全给可运行的最小值。 */
function stage(hlsActive) {
  let fetches = 0;
  globalThis.hlsQueueActive = () => hlsActive;
  globalThis.playQueue = { repeat: "all" };
  globalThis.queueUpcoming = () => [];
  globalThis.currentTrack = { track_id: 1, playable: true };
  globalThis.playerCurrentTrackId = () => 1;
  globalThis.trackLocalCached = () => false;
  globalThis.audioElement = () => ({ currentTime: 3, src: "https://x/y" });
  globalThis.directStreamURL = (id) => `/music/media/stream/${id}`;
  globalThis.autoCacheStash = () => {};
  globalThis.window = { __musicStashFailAt: 0 };
  globalThis.fetch = () => {
    fetches += 1;
    return Promise.resolve({ ok: false });   // 走到即计, 不真拉
  };
  return () => fetches;
}

test("HLS 队列期: 深度预取哑火 (带宽全留给 AVPlayer 的段请求)", () => {
  const count = stage(true);
  prefetchNextTrack();
  assert.equal(count(), 0);
});

test("老路 (非 HLS): 预取照常出手 (边播边存)", () => {
  const count = stage(false);
  prefetchNextTrack();
  assert.equal(count(), 1);      // stashCurrentIfStreaming 起了 fetch
});
