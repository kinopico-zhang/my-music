// ghost-heal.test — 幽灵播放自愈判定 (1.8.145) 的决策表。
// 纯逻辑 (music-player-ghost-heal.js) node 直测: 后台被导航播报夺走会话
// (元素没 pause、进度冻结) 什么时候医、退避多长、连挂封顶、进度复位清零。
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const dir = path.join(path.dirname(fileURLToPath(import.meta.url)),
                      "../../app/music/static/js");
const { createGhostHealDetector, FREEZE_MS, BACKOFF_MS, MAX_HEALS } =
  require(path.join(dir, "music-player-ghost-heal.js"));

const S = 1000;
function playing(nowMs, pos) { return [nowMs, pos, false]; }
function pausedAt(nowMs, pos) { return [nowMs, pos, true]; }

test("正常出声: 进度在走就永远不医", () => {
  const d = createGhostHealDetector();
  let t = 0, pos = 0;
  for (let i = 0; i < 200; i++) {
    t += 5000; pos += 4.2;               // 5s 一拍, 每拍走 4.2s
    assert.equal(d.sample(...playing(t, pos)), false);
  }
});

test("幽灵: 冻结满 10 秒医第一刀, 退避 20/40/80/160s, 封顶 5 刀", () => {
  const d = createGhostHealDetector();
  let t = 0;
  d.sample(...playing(0, 100));          // 最后一次真走
  t += 9 * S;
  assert.equal(d.sample(...playing(t, 100)), false, "冻结 9 秒不医");
  t += S;                                // 冻结 10 秒
  assert.equal(d.sample(...playing(t, 100)), true, "冻结 10 秒医第 1 刀");
  // 之后一路冻着: 退避间隔内不医, 到点医
  const gaps = BACKOFF_MS;               // [20s, 40s, 80s, 160s]
  for (let i = 0; i < gaps.length; i++) {
    t += gaps[i] - S;
    assert.equal(d.sample(...playing(t, 100)), false, `退避内 (第 ${i + 2} 刀前)`);
    t += S;
    assert.equal(d.sample(...playing(t, 100)), true, `退避到点医第 ${i + 2} 刀`);
  }
  // 封顶: 再怎么冻也不医了
  t += 10 * 60 * S;
  assert.equal(d.sample(...playing(t, 100)), false, "连挂封顶停手");
});

test("医好了: 进度一走计数清零, 下次打断当场就医", () => {
  const d = createGhostHealDetector();
  d.sample(...playing(0, 50));
  assert.equal(d.sample(...playing(FREEZE_MS, 50)), true);   // 第 1 刀
  d.sample(...playing(FREEZE_MS + 100, 55));                // 医好了, 歌声继续
  assert.equal(d.sample(...playing(FREEZE_MS + 100 + 30 * S, 90)), false);
  // 新一轮打断: 冻结 10 秒, 立刻又医 (计数已清)
  assert.equal(d.sample(...playing(FREEZE_MS + 100 + 30 * S + FREEZE_MS, 90)),
              true);
});

test("用户暂停 (元素 paused=true): 冻多久都不医", () => {
  const d = createGhostHealDetector();
  d.sample(...playing(0, 80));
  for (const dt of [FREEZE_MS, FREEZE_MS * 100, FREEZE_MS * 10000]) {
    assert.equal(d.sample(...pausedAt(dt, 80)), false);
  }
});

test("用户拖进度条 (位置大挪): 算活着, 计数清零", () => {
  const d = createGhostHealDetector();
  d.sample(...playing(0, 10));
  assert.equal(d.sample(...playing(FREEZE_MS, 10)), true);   // 第 1 刀
  d.sample(...playing(FREEZE_MS + 200, 10 + 120));           // 拖走了 2 分钟
  assert.equal(d.sample(...playing(FREEZE_MS + 200 + FREEZE_MS - 1000, 130)),
              false, "清零后冻结未满门槛");
  assert.equal(d.sample(...playing(FREEZE_MS + 200 + 2 * FREEZE_MS, 130)),
              true, "清零后新冻结满门槛照医");
});

test("换源归零: reset 后从头判", () => {
  const d = createGhostHealDetector();
  d.sample(...playing(0, 30));
  d.sample(...playing(FREEZE_MS, 30));                       // 医过 1 刀
  d.reset();
  d.sample(...playing(0, 0));                                // 新源从头
  assert.equal(d.sample(...playing(FREEZE_MS, 0)), true);    // 新源冻结照医
});

test("稳态 4Hz 正常播放 30 秒零误医 (2026-12-06 生产回归钉)", () => {
  // 真实节律: timeupdate 稳态 4 次/秒 (1.8.144 注释口径), 每拍走 0.25s ——
  // 旧门槛 0.3 > 0.25 把每拍都读成冻结, 任何歌播 10 秒必触发假幽灵自愈
  // (iOS 后台里 load+play 被拒 → 连播全死 + 播放按钮状态错位)。
  const d = createGhostHealDetector();
  let t = 0, pos = 100;
  let heals = 0;
  for (let i = 0; i < 120; i++) {          // 120 拍 × 250ms = 30 秒
    t += 250; pos += 0.25;
    if (d.sample(t, pos, false)) heals += 1;
  }
  assert.equal(heals, 0, `稳态 4Hz 误医 ${heals} 次`);
});

test("慢速 0.5x (4Hz 每拍 0.125s) 也不误医", () => {
  const d = createGhostHealDetector();
  let t = 0, pos = 0, heals = 0;
  for (let i = 0; i < 80; i++) {
    t += 250; pos += 0.125;
    if (d.sample(t, pos, false)) heals += 1;
  }
  assert.equal(heals, 0);
});

test("封顶数与退避表自洽 (1 + 退避档数)", () => {
  assert.equal(MAX_HEALS, 1 + BACKOFF_MS.length);
  assert.equal(FREEZE_MS, 10000);
});
