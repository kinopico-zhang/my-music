// music-player-ghost-heal — 幽灵播放自愈的判定 (纯逻辑, node --test 直测)。
//
// 幽灵播放 (1.8.84/85 起的老熟人): 会话被别的 app 夺走 (导航播报/来电),
// audio 元素没收 pause —— paused 一直 false、声音没了、进度冻结。老对策
// 只把探针埋在「用户起播 / 回前台」两个入口, 后台导航场景两个都到不了,
// 一次打断能躺半小时 (2026-12-05 生产实报: 高德导航打断后断播 12.6/31.2
// 分钟, 服务端日志实锤期间 timeupdate 每分钟还在零星醒 — 唤醒通道活着,
// 白醒了)。
//
// 对策 (1.8.145): 判定挪进出声路本体 —— timeupdate 每次都喂进来, 进度
// 冻结超阈值且元素自称在播 = 幽灵, 出 heal 指令 (DOM 层拿着去同源重挂
// 续播)。防「抢别的 app 声音」(1.8.83 撤自动续播的教训 — 切走看视频被
// 这边抢声): 起步先冻 10 秒 (播报 2-5 秒早过去了), 连挂指数退避, 连挂
// 5 次封顶停手; 进度真走了 (自愈成功 / 用户操作) 计数清零, 导航场景
// 每次打断都当场医好, 长视频/电话场景最多探几下就闭嘴。
/* exported createGhostHealDetector */

// 2026-12-06 生产回归修: 门槛必须小于「最快事件节律下的单拍步长」——
// timeupdate 稳态 4 次/秒 (1.8.144 口径), 1x 每拍 0.25s; 0.3 的门槛把每拍
// 都读成冻结, 任何歌播 10 秒必触发假幽灵 (iOS 后台 load+play 被拒 → 连播
// 全死)。0.05: 1x/0.5x/0.25x 全档清得过, 真冻结 (位置纹丝不动) 照咬。
const PROGRESS_EPSILON = 0.05;
const FREEZE_MS = 10000;          // 冻结多久才判幽灵 (缓冲卡顿别误伤)
const BACKOFF_MS = [20000, 40000, 80000, 160000];   // 连挂退避 (第 1 次医完仍冻着, 之后的间隔)
const MAX_HEALS = 1 + BACKOFF_MS.length;            // 封顶 5 次, 之后等进度复位

/** 判定器工厂: sample() 喂 (墙钟 ms, 当前进度秒, 是否暂停), 返回 true =
    该医了 (DOM 层拿着去 unlockPlay)。进度恢复自动清零计数; reset() 供换
    源时归零。纯逻辑无 DOM, 页面脚本与 node --test 共用。 */
function createGhostHealDetector() {
  let lastAdvanceAt = -1;   // 进度最近一次真挪动的墙钟 (负数 = 还没起步)
  let lastPos = -1;
  let heals = 0;
  let lastHealAt = 0;

  return {
    sample(nowMs, posSec, paused) {
      if (paused) {          // 清白暂停 (用户/系统发了 pause 的): 不归我们管
        lastPos = posSec;
        return false;
      }
      if (lastPos < 0 || Math.abs(posSec - lastPos) >= PROGRESS_EPSILON) {
        lastAdvanceAt = nowMs;   // 真在走 (或用户拖了进度条 — 活着就不算幽灵)
        lastPos = posSec;
        heals = 0;               // 进度动了: 上一次医好了/或从没病, 计数清零
        return false;
      }
      lastPos = posSec;
      if (lastAdvanceAt < 0) return false;         // 还没起步 (起播缓冲中), 不动
      if (nowMs - lastAdvanceAt < FREEZE_MS) return false;   // 冻结未满门槛
      if (heals >= MAX_HEALS) return false;        // 连挂封顶: 等进度复位再上岗
      if (heals > 0 && nowMs - lastHealAt < BACKOFF_MS[heals - 1]) return false;
      heals += 1;
      lastHealAt = nowMs;
      return true;
    },
    healCount() {
      return heals;     // 遥测详情用: 这是第几刀 (封顶内)
    },
    reset() {
      lastAdvanceAt = -1;
      lastPos = -1;
      heals = 0;
      lastHealAt = 0;
    },
  };
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { createGhostHealDetector, PROGRESS_EPSILON, FREEZE_MS,
                     BACKOFF_MS, MAX_HEALS };
}
