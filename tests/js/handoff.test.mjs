// handoff.test — 后台连播提前接力裁决的决策表 (1.8.100)。
// 纯逻辑 (handoff.js) node 直测: 什么时候趁声音还在响就切下一曲。
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const dir = path.join(path.dirname(fileURLToPath(import.meta.url)),
                      "../../app/music/static/js");
const { HANDOFF_WINDOW_S, HANDOFF_RESET_MARGIN_S, shouldHandoffEarly } =
  require(path.join(dir, "handoff.js"));

const BASE = { hidden: true, scrubbing: false, repeatOne: false,
               remaining: 0.3, spent: false, nextReady: true };

test("窗口常量: 提前量零点几秒, 复位余量 0.5 (复位线跟窗走)", () => {
  assert.equal(HANDOFF_WINDOW_S, 0.45);
  assert.equal(HANDOFF_RESET_MARGIN_S, 0.5);
});

test("后台 + 还剩零点几秒 + 没拖进度条 → 接力, 资格记一次", () => {
  const v = shouldHandoffEarly(BASE);
  assert.deepEqual(v, { handoff: true, spent: true });
});

test("前台不接力 (自然播完零裁切, ended 路原样)", () => {
  assert.equal(shouldHandoffEarly({ ...BASE, hidden: false }).handoff, false);
});

test("拖进度条不接力 (别抢用户手里的操作)", () => {
  assert.equal(shouldHandoffEarly({ ...BASE, scrubbing: true }).handoff, false);
});

test("单曲循环不接力 (ended 自己回开头, 不换曲)", () => {
  assert.equal(shouldHandoffEarly({ ...BASE, repeatOne: true }).handoff, false);
});

test("剩余回 1 秒之上 → 资格复位 (新曲时间轴, 末尾可再触发)", () => {
  const v = shouldHandoffEarly({ ...BASE, remaining: 30, spent: true });
  assert.deepEqual(v, { handoff: false, spent: false });
});

test("本曲末尾已接力过 → 连拍不再动手 (防 timeupdate 密集触发连切)", () => {
  const v = shouldHandoffEarly({ ...BASE, spent: true });
  assert.deepEqual(v, { handoff: false, spent: true });
});

test("窗口边界 (就绪): 0.45 内动手, 出窗不动, ≤0 交给 ended 保底", () => {
  assert.equal(
    shouldHandoffEarly({ ...BASE, remaining: HANDOFF_WINDOW_S }).handoff, true);
  assert.equal(
    shouldHandoffEarly({ ...BASE, remaining: HANDOFF_WINDOW_S + 0.01 })
      .handoff, false);
  assert.equal(shouldHandoffEarly({ ...BASE, remaining: 0 }).handoff, false);
  assert.equal(shouldHandoffEarly({ ...BASE, remaining: -0.5 }).handoff, false);
});

// 1.8.151 假 ended 闸决策表: 流断被 Safari 误报播完 (服务日志 12-09~
// 12-21 六起实锤, 结束时进度离库长 20~267s, 紧跟下一首 element-error 4)。
const { isFakeEnded, FAKE_END_TOLERANCE_S, FAKE_END_MIN_TRACK_S,
        FAKE_END_MAX_STREAK } = require(path.join(dir, "handoff.js"));

test("假 ended 常量: 容差 5s / 短曲不判 30s (1.8.165) / 连击上限 3", () => {
  assert.equal(FAKE_END_TOLERANCE_S, 5);
  assert.equal(FAKE_END_MIN_TRACK_S, 30);
  assert.equal(FAKE_END_MAX_STREAK, 3);
});

test("长歌中途 (进度离库长 20s+) → 假 ended, 不切歌", () => {
  assert.equal(isFakeEnded({ pos: 27.9, duration: 268.9, streak: 0 }), true);
  assert.equal(isFakeEnded({ pos: 173.3, duration: 328.1, streak: 0 }), true);
});

test("播到位 (进度在库长容差内) → 真 ended, 正常切歌", () => {
  assert.equal(isFakeEnded({ pos: 268.6, duration: 269.0, streak: 0 }), false);
  assert.equal(isFakeEnded({ pos: 302.9, duration: 305.5, streak: 0 }), false);
});

test("短曲 (<30s) 不判: iOS 常把短曲提前几秒收尾, 属正常", () => {
  assert.equal(isFakeEnded({ pos: 14.3, duration: 20.8, streak: 0 }), false);
  assert.equal(isFakeEnded({ pos: 2.5, duration: 3.2, streak: 0 }), false);
});

test("1.8.165 41.6s 曲提前 ended (元素谎报 26.6): 60 盲区放过, 30 拦住", () => {
  assert.equal(isFakeEnded({ pos: 26.6, duration: 41.6, streak: 0 }), true);
});

test("连击到上限 → 放弃: 网络真死别死循环, 交给用户", () => {
  assert.equal(isFakeEnded({ pos: 27.9, duration: 268.9, streak: 3 }), false);
  assert.equal(isFakeEnded({ pos: 27.9, duration: 268.9, streak: 2 }), true);
});

// 1.8.155 提前量自适应: 下一首没本地字节 (短曲窗口不够蜂窝拉完整曲)
// 得现场建流 —— 外网流建立 1~3 秒, 0.45 秒窗切过去 play 落在空窗被拒
// → 冻死 (2026-12-23 三连案)。没就绪放大到 3 秒 (边下边播提前起流,
// 趁旧歌还响着建立), 后台宁裁尾不冻死。
const { HANDOFF_SLOW_WINDOW_S } = require(path.join(dir, "handoff.js"));

test("下一首没就绪 → 提前量放大到 3 秒 (给流建立留时间)", () => {
  assert.equal(HANDOFF_SLOW_WINDOW_S, 3);
  const v = shouldHandoffEarly({ ...BASE, remaining: 2.5, nextReady: false });
  assert.deepEqual(v, { handoff: true, spent: true });
  // 复位线跟着慢窗走: 2.5 秒在旧复位线 (1 秒) 之外也进窗 —— 慢窗够得着
  assert.equal(shouldHandoffEarly(
    { ...BASE, remaining: 3.6, nextReady: false }).handoff, false);  // 窗外复位
});

test("下一首已就绪 (预取/缓存) → 照旧 0.45 秒秒切, 不裁尾", () => {
  assert.equal(shouldHandoffEarly({ ...BASE, remaining: 1.5, nextReady: true })
    .handoff, false);
  assert.equal(shouldHandoffEarly({ ...BASE, remaining: 0.3, nextReady: true })
    .handoff, true);
});

test("慢窗也不越界: 剩 5 秒不动手 (3 秒窗之外), 前台/拖条照旧不切", () => {
  assert.equal(shouldHandoffEarly({ ...BASE, remaining: 5, nextReady: false })
    .handoff, false);
  assert.equal(shouldHandoffEarly(
    { ...BASE, remaining: 2, nextReady: false, hidden: false }).handoff, false);
  assert.equal(shouldHandoffEarly(
    { ...BASE, remaining: 2, nextReady: false, scrubbing: true }).handoff, false);
});

// 1.8.161 netSlow 慢窗: 会话断流过 (重试/假 ended 出过手 = 网络差实锤,
// 16:25 案 3 秒窗不够蜂窝建流, 空窗卡死 32 秒) → 慢窗放大到 6 秒
const { HANDOFF_NET_SLOW_WINDOW_S } = require(path.join(dir, "handoff.js"));

test("netSlow (断流过) → 慢窗放大到 6 秒, 正常网络保持 3 秒", () => {
  assert.equal(HANDOFF_NET_SLOW_WINDOW_S, 6);
  assert.equal(shouldHandoffEarly({ ...BASE, remaining: 5, nextReady: false,
                                     netSlow: true }).handoff, true);
  assert.equal(shouldHandoffEarly({ ...BASE, remaining: 5, nextReady: false,
                                     netSlow: false }).handoff, false);
  assert.equal(shouldHandoffEarly({ ...BASE, remaining: 6.7, nextReady: false,
                                     netSlow: true }).handoff, false);  // 窗外
});
