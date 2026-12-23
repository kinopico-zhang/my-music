// music-player-sources — My Music 曲目音频源解析与失败兜底: 本地字节
// (手动下载 > 自动缓存) 优先, 流媒体直连兜底; 播放挂了先试缓存救回,
// 不行就地挂起等信号重试 —— 跳不跳下一首用户定 (1.8.96)。
// 拆自 music-player-queue (1.8.76: 换源/兜底与队列驱动分家, queue 顶到
// 200 行帽按逻辑再切一刀 —— loadTrack 管"播什么", 这儿管"声音从哪来")。
// 1.8.76 锁屏/后台连播三刀的源侧两刀: 已下载/已自动缓存的歌在 loadTrack
// 里先按流占位 (同步赋址不断流), 这儿补刀换 blob (还没出声才换); 流挂了
// localBlobFor 救回原位置接着放 —— 那时救不回还强续跳歌, 1.8.96 撤了
// (跳过是用户才能定的), 救不回一律转挂起重试。
// 1.8.78 的打断后自动续播 1.8.83 撤了 (用户实报: 切去别的 app 看视频,
// 视频会被这边自动恢复的音乐打断) —— 打断后想接着播自己点 (锁屏键/
// 回 app 点播放, 1.8.71 的解锁还在)。
// 1.8.87 断网连播两刀: ① 补刀换源把起播意图带进换源自己下达; ② error
// 一律不跳歌 (1.8.96 用户点名「跳过是用户才能定的」), 缓存救不回转挂起重试。
// 1.8.153 挂起重试撤「不在前台不动手」闸: 断流续播≠自己开声, 后台照样
// 重试 (别的 app 占会话时 play 被拒, 无害); 首试 3 秒, 退避 15 秒。
// 1.8.122 缓存真查: localBlobFor 撞「索引有、字节没」当场出账 (行图标翻),
// 不等下趟对账 —— Safari 会随机清缓存, 「已下载」以真有没有为准。
"use strict";
/* global audioElement, autoCache, autoCacheEnabled, currentTrack, logPlayback,
          downloads, downloadsEnabled, gapPadStart, noteAudioSourceChanged,
          startAudio, toast */
/* exported discardNetworkRetry, directStreamURL, loadSequence,
            notePlaybackFailed, notePlaybackSucceeded, pendingNetworkRetry,
            playerUpgradeDownloadedSource, playingObjectURL,
            resolveTrackSource, retryAfterNetworkDrop, trackLocalCached */

let playingObjectURL = "";   // audio 正在用的 blob 源; 换曲时 revoke (攒着撑内存)
let loadSequence = 0;        // 换源解析的过站号: 快速连切, 旧的解析回来直接作废
let pendingNetworkRetry = false;  // 断网挂起 (1.8.87 ②): 歌/位置原地不动, 等信号自动接着放
let networkRetryTimer = 0;        // 挂起期间的一次性重试计时 (iOS 冻结没声的页面, 多半靠回前台兜)
let networkRetryAttempts = 0;     // 1.8.153 挂起连击: 首试 3 秒, 之后退避 15 秒 (出声复位)
let networkRetryToasted = false;  // 一次断网只提一声
let lastRecoverAt = 0;            // 上次缓存救回出手打点: 刚救回又挂 (缓存字节烂) 转挂起, 不原地转圈

/** 下载能力在线且这首歌已手动下载? (调用可能早于下载模块加载 —— boot
    顺序, typeof 兜住还没影子的全局, 不至于 ReferenceError。) */
function trackDownloaded(trackId) {
  return typeof downloadsEnabled !== "undefined" && downloadsEnabled
    && downloads && downloads.isDownloaded(trackId);
}

/** 自动缓存里有这首? (同上一道 typeof 兜底: 集成模块加载更晚)。 */
function autoCached(trackId) {
  return typeof autoCacheEnabled !== "undefined" && autoCacheEnabled
    && autoCache && autoCache.has(trackId);
}

/** 本地 (手动下载或自动缓存) 有这份音? 同步答, 只看索引不碰字节。 */
function trackLocalCached(trackId) {
  return trackDownloaded(trackId) || autoCached(trackId);
}

/** 流媒体直连地址: SW 见 ?direct 标记放行, 浏览器媒体栈自己连网络。 */
function directStreamURL(trackId) {
  return `/music/media/stream/${trackId}?direct=1`;
}

/** 本地音字节: 手动下载优先 (用户亲手下的不许被 LRU 清), 自动缓存次之。
    1.8.122 索引谎报当场出账: 索引说下载过、字节却读不出 (系统清了仓) 时
    立刻 removeDownload —— 行图标跟着翻 (notify), 不等下一趟对账; 自动
    缓存侧 autoCache.blob 自带同款自愈。 */
async function localBlobFor(trackId) {
  if (trackDownloaded(trackId)) {
    const blob = await downloads.cachedBlob(trackId);
    if (blob) return blob;
    downloads.removeDownload(trackId).catch(() => {});   // 字节没了不算下载过
  }
  if (autoCached(trackId)) return autoCache.blob(trackId);
  return null;
}

/** 曲目音频源: 本地有直读成 blob, 其余流媒体直连。 */
async function resolveTrackSource(trackId) {
  const blob = await localBlobFor(trackId);
  if (blob) return URL.createObjectURL(blob);
  return directStreamURL(trackId);
}

/** 补刀换缓存源 (1.8.59 恢复现场引入, 1.8.76 扩到常规切歌): 缓存歌在
    loadTrack 里先按流占位 (同步赋址, iOS 在「没有出声的音频」那一瞬能
    把整页挂起, 不能等异步读), 本地字节一就位就换 blob; 流上已出声就按
    流听完 (onlyIfNotAudible)。resumeAfterSwap (1.8.87 ①): 占位上挂着的
    play() 会被换 src 掐成 AbortError 吞掉, 且 audio.paused 那刻还是假
    true —— 起播意图由这边带回, 换完自己重启, 不然永远停在暂停态。 */
async function playerUpgradeDownloadedSource(onlyIfNotAudible, resumeAfterSwap) {
  const track = currentTrack;
  const audio = audioElement();
  if (!track || !trackLocalCached(track.track_id)) return;
  if (!audio.src || audio.src.startsWith("blob:")) return;   // 已是缓存源
  const token = ++loadSequence;
  const blob = await localBlobFor(track.track_id);
  if (!blob || token !== loadSequence || currentTrack !== track) return;
  if (onlyIfNotAudible && !audio.paused && audio.readyState >= 2) return;
  const wasPaused = audio.paused;
  const at = audio.currentTime;          // 恢复态的待生效进度别丢
  const source = URL.createObjectURL(blob);
  if (playingObjectURL) URL.revokeObjectURL(playingObjectURL);
  playingObjectURL = source;
  audio.src = source;
  noteAudioSourceChanged();   // 不然 startAudio 会把新源再白重挂一次
  audio.currentTime = at;
  if (!wasPaused || resumeAfterSwap) startAudio().catch(() => {});
}

/** 出声了: 断网挂起重试不需要了 (playing 事件里调)。 */
function notePlaybackSucceeded() {
  networkRetryToasted = false;   // 下次断网重新提一声
  networkRetryAttempts = 0;      // 1.8.153 出声了: 重试连击清零 (下次首试快)
  discardNetworkRetry();
}

/** 播放挂了 (audio error 事件): 本地有整曲立刻换原位置接着放, 没有
    就地挂起重试 (1.8.96 只剩这一路; WebKit 网络失败常报 code 4, 信号差
    与文件烂分不清, 跳歌是用户才能定的)。 */
function notePlaybackFailed() {
  gapPadStart("error挂起");   // 1.8.155 垫住会话: 页面活重试链才活
  if (!currentTrack) return;
  if (Date.now() - lastRecoverAt < 3000) {   // 刚救回又挂: 计时节流
    armNetworkRetry();
    return;
  }
  if (trackLocalCached(currentTrack.track_id)) recoverFailedPlayback();
  else armNetworkRetry();
}

/** 失败兜底 (1.8.76): 当前曲先问本地字节, 有就原位置接着放; 没有转
    挂起等信号 (救不回强续跳歌那套 1.8.96 撤了, 跳过是用户才能定的)。 */
async function recoverFailedPlayback() {
  const track = currentTrack;
  if (!track) return;
  const at = audioElement().currentTime;   // 挂掉时的位置, 缓存救回接着放
  const token = ++loadSequence;
  const blob = await localBlobFor(track.track_id);
  if (token !== loadSequence || currentTrack !== track) return;   // 已经切走了
  if (!blob) {
    armNetworkRetry();   // 索引说有缓存, 字节却读不出: 当断网挂起 (计时节流)
    return;
  }
  lastRecoverAt = Date.now();   // 出手打点: 挂了又立刻挂, notePlaybackFailed 转挂起
  logPlayback("recover", `#${track.track_id} 缓存救回 @${Math.round(at)}s`);
  const audio = audioElement();
  const source = URL.createObjectURL(blob);
  if (playingObjectURL) URL.revokeObjectURL(playingObjectURL);
  playingObjectURL = source;
  audio.src = source;
  noteAudioSourceChanged();
  if (at > 0 && track.duration_seconds) {
    audio.currentTime = Math.min(at, track.duration_seconds - 1);   // blob 是整曲, 旧位置接得上
  }
  startAudio().catch(() => {});
}

/** 挂起重试: 缓存有换缓存源, 没有再拉流; 还断就再来 (节流)。绝不跳歌。 */
function retryAfterNetworkDrop() {
  discardNetworkRetry();
  logPlayback("network-retry", currentTrack ? `#${currentTrack.track_id}` : "");
  if (!currentTrack) return;
  if (trackLocalCached(currentTrack.track_id)) {
    recoverFailedPlayback();
    return;
  }
  startAudio().catch(() => {});
}

/** 断网挂起: 歌和位置原地不动, 首试 3 秒、退避 15 秒, 出声作废。
    1.8.153 撤 document.hidden 闸: 后台断流也重试 (接上正在播的歌 ≠ 自己
    开声; 别的 app 占会话时 play 被拒, 无害抢不动)。 */
function armNetworkRetry() {
  pendingNetworkRetry = true;
  if (!networkRetryTimer) {
    const delay = networkRetryAttempts === 0 ? 3000 : 15000;
    networkRetryTimer = setTimeout(() => {
      networkRetryTimer = 0;
      if (!pendingNetworkRetry) return;
      networkRetryAttempts += 1;   // 出动过: 之后的挂起走退避档
      retryAfterNetworkDrop();
    }, delay);
  }
  if (!networkRetryToasted) {
    networkRetryToasted = true;
    toast("信号断了, 回来会自动接着放");
  }
}

/** 挂起重试作废: 换曲了/出声了就是不需要了 (loadTrack 与 playing 事件里调)。 */
function discardNetworkRetry() {
  pendingNetworkRetry = false;
  if (networkRetryTimer) {
    clearTimeout(networkRetryTimer);
    networkRetryTimer = 0;
  }
}

// 回前台: 挂起中的断网重试即刻试一把 (开车等红灯点亮手机那下)。
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && pendingNetworkRetry) {
    retryAfterNetworkDrop();
  }
});
