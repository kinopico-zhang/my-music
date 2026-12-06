// music-player-play-watchdog — play() 挂起看门狗 (1.8.147)。
// iOS 会话被别的 App (导航播报) 占着时, audio.play() 的 promise 可能永
// 不落定 —— 不 resolve 也不 reject, play/pause/playing 事件一个不发:
// 按钮停在旧图标 (updatePlayButtons 全靠事件刷)、没有声音、打点也全哑
// (遥测全挂在事件上, 生产实锤一条没到 = 「点播放按钮图标都不变」)。
// 挂起窗口内元素只要有动静 (在拉数据/在推进, 慢网不算挂起) 就续命;
// 数据都到位了 (readyState≥2) 还 5 秒无动静 = 挂起: 只打点留证 (play-
// hang), 不动元素 —— 挂起态与幽灵态签名相同 (自称在播/进度冻结/无事
// 件), 自愈循环 (music-player-heal, 退避+封顶) 本来就是医它的: 会话一
// 空出来自动接着放。掐 pause 反而会把它伪装成「用户暂停」, 把重试循环
// 掐死。真挂起的 play() 后续被 load() 换源顶掉, 上游照常吞。
// 从 music-player-audio-events 拆出 (JS 200 行帽按域分家)。
"use strict";
/* global logPlayback */
/* exported playWithWatchdog */

function playWithWatchdog(audio) {
  const hangMs = Number(window.__PLAY_HANG_MS) || 5000;
  const promise = Promise.resolve(audio.play());
  let settled = false;
  const aliveEvents = ["progress", "timeupdate", "waiting", "playing",
                       "canplay", "loadstart", "durationchange",
                       "loadedmetadata", "loadeddata"];
  const onAlive = () => { if (!settled) arm(); };
  let timer = 0;
  function arm() {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (settled) return;
      if (audio.readyState < 2) { arm(); return; }   // 还在拉数据: 慢网不是挂起
      logPlayback("play-hang", "play() 5 秒不落定且元素无动静");
    }, hangMs);
  }
  for (const name of aliveEvents) audio.addEventListener(name, onAlive);
  arm();
  return promise.then(
    (value) => { settled = true; clearTimeout(timer); return value; },
    (error) => { settled = true; clearTimeout(timer); throw error; })
    .finally(() => {
      for (const name of aliveEvents) audio.removeEventListener(name, onAlive);
    });
}
