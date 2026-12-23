// handoff — My Music 后台连播提前接力的裁决 (1.8.100, 纯逻辑 node 直测)。
// iOS 在「上一曲停了、下一曲还没出声」的空窗里能把整页挂起: ended 里
// 同步 play() 也躲不开 —— play 真正出声在 WebKit 内部异步落地, 偶发整页
// 先被冻住, 元素假在播 (锁屏进度是浏览器按上次报的位置自估的), 一整首
// 没声, 过一阵锁屏卡片整个没了 (实报「第二首没声音, 进度条还在走」)。
// 裁决: 趁还剩零点几秒、声音还在响就先切 —— 会话活着, 换源即接上,
// 空窗根本不出现。前台不切 (自然播完零裁切), ended 路永远保底。
"use strict";

/** 提前量 (下一首本地字节已就绪): 秒切, 歌尾至多裁掉这一段。 */
const HANDOFF_WINDOW_S = 0.45;
/** 提前量 (下一首没就绪, 得现场走网络): 外网蜂窝流建立要 1~3 秒,
    0.45 秒窗切过去 play 落在空窗里被拒 → 冻死 (2026-12-23 三连案:
    短曲播完时预取还没拉完)。放大到 3 秒给流建立留时间 —— 后台宁裁
    尾不冻死 (前台不切, 自然播完零裁切规矩不破)。1.8.161 自适应: 会话
    断流过 (networkRetry/heal 出过手 = 网络差实锤) 慢窗放大到 6 秒 —
    3 秒窗不够蜂窝建流 (16:25 案: 5004 播完切 5005, 流没起来空窗
    卡死 32 秒, 用户重启两次)。 */
const HANDOFF_SLOW_WINDOW_S = 3;
/** 网络差实锤时的慢窗 (会话断流过: 流建立时间翻倍都不止)。 */
const HANDOFF_NET_SLOW_WINDOW_S = 6;
/** 复位余量: 复位线 = 提前窗 + 这数, 窗外才算新曲时间轴 (资格复位)。 */
const HANDOFF_RESET_MARGIN_S = 0.5;
/** 假 ended 容差: 结束时进度离库时长不到这数 = 真播完。 */
const FAKE_END_TOLERANCE_S = 5;
/** 短曲不判假 ended: iOS 常把短曲提前几秒收尾, 属正常 (20s 曲收在 14s)。
    1.8.165 60→30: 41.6s 的「Opening」元素时长谎报 26.6 提前 ended
    (17:29 案实锤, 差 15 秒), 60 的盲区正好放过它。 */
const FAKE_END_MIN_TRACK_S = 30;
/** 同曲连续假 ended 次数上限: 重挂后又立刻假 = 网络真死, 停手等用户。 */
const FAKE_END_MAX_STREAK = 3;
/** 饥饿容差: 进度贴着已缓冲末尾 (半秒内) = 缓冲耗尽, 不是被抢声。 */
const STARVED_TOLERANCE_S = 0.5;

/**
 * 这个 ended 是假的吗? (1.8.151) 流连接被系统杀掉 (后台冻结/弱网) 后,
 * iOS 把「缓冲播尽 + 拉不到后续」当成媒体播完发 ended —— 服务日志
 * 12-09~12-21 六起实锤 (结束时进度离库时长 20~267 秒, 每起紧跟下一首
 * element-error code=4)。库时长是可信基准 (元素时长在 iOS 流上会翻脸,
 * 见 slider 头注)。假 ended 不切歌: 同源重挂续播 (调用方)。
 * @param {Object} state
 * @param {number} state.pos       ended 时刻的元素进度
 * @param {number} state.duration  库时长 (可信基准)
 * @param {number} state.streak    本曲连续假 ended 次数 (防死循环)
 * @returns {boolean} true = 假的, 别切歌
 */
function isFakeEnded(state) {
  const { pos, duration, streak } = state;
  if (!(duration >= FAKE_END_MIN_TRACK_S)) return false;
  if (pos >= duration - FAKE_END_TOLERANCE_S) return false;
  return streak < FAKE_END_MAX_STREAK;
}

/**
 * 这个 pause 是饥饿型吗? (1.8.152) 外网听歌网络波动断流, 缓冲播尽音频
 * 停 → 系统掐会话发 pause —— 与「别的 app 抢声」同脸 (pause-unowned),
 * 但判定可分: 抢声时缓冲充足 (远超进度), 饿死时进度贴着已缓冲末尾。
 * 饿死该立即自愈 (没有别人在响); 抢声只立旗 (1.8.83 规矩)。
 * @param {Object} state
 * @param {number} state.pos          pause 时刻的进度
 * @param {boolean} state.hasBuffer   buffered 时轴非空
 * @param {number} state.bufferedEnd  已缓冲末尾 (hasBuffer 时有效)
 * @returns {boolean} true = 饿的, 立即重挂拉流
 */
function isStarvedPause(state) {
  const { pos, hasBuffer, bufferedEnd } = state;
  if (!hasBuffer) return true;
  return pos >= bufferedEnd - STARVED_TOLERANCE_S;
}

/**
 * 这一拍 timeupdate 要不要提前接力切下一曲?
 * @param {Object} state
 * @param {boolean} state.hidden     页面在后台 (前台自然播完, 零裁切)
 * @param {boolean} state.scrubbing  正在拖进度条 (别抢用户手里的操作)
 * @param {boolean} state.repeatOne  单曲循环 (ended 自己回开头, 不换曲)
 * @param {number} state.remaining   还剩几秒 (元素时长优先, 库时长兜底)
 * @param {boolean} state.spent      本曲末尾已接力过 (timeupdate 连拍只动一次手)
 * @returns {{handoff: boolean, spent: boolean}} handoff = 现在切;
 *   spent = 这拍之后接力资格的最新值 (剩余回到 1 秒之上复位)。
 */
function shouldHandoffEarly(state) {
  // 1.8.155 窗自适应: 下一首本地就绪 (预取 blob/缓存) 秒切; 没就绪
  // (短曲窗口不够蜂窝拉完整曲, 得现场建流) 提前 3 秒切给网络留时间;
  // 复位线跟窗走 (旧固定 1 秒 < 慢窗 3 秒, 慢窗永远够不着 —— node 测试逮住)
  const window = state.nextReady ? HANDOFF_WINDOW_S
    : (state.netSlow ? HANDOFF_NET_SLOW_WINDOW_S : HANDOFF_SLOW_WINDOW_S);
  if (state.remaining > window + HANDOFF_RESET_MARGIN_S) {
    return { handoff: false, spent: false };   // 新曲时间轴: 资格复位
  }
  if (state.spent || !state.hidden || state.scrubbing || state.repeatOne) {
    return { handoff: false, spent: state.spent };
  }
  if (!(state.remaining > 0) || state.remaining > window) {
    return { handoff: false, spent: state.spent };   // ≤0 交给 ended 保底
  }
  return { handoff: true, spent: true };
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { HANDOFF_WINDOW_S, HANDOFF_SLOW_WINDOW_S,
                     HANDOFF_NET_SLOW_WINDOW_S, HANDOFF_RESET_MARGIN_S,
                     shouldHandoffEarly,
                     isFakeEnded, FAKE_END_TOLERANCE_S,
                     FAKE_END_MIN_TRACK_S, FAKE_END_MAX_STREAK,
                     isStarvedPause, STARVED_TOLERANCE_S };
}
