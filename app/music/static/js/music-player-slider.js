// music-player-slider — My Music 滑杆命中区增强: 进度条轨道只有 7px,
// 手指按不准 —— 外面垫一层 28px 高的拖拽面, 指针走到哪值跟到哪。
// 拆自 music-player-audio-events (1.8.76: audio 元素事件与滑杆 DOM 增强
// 分家 —— 两边都顶着 200 行帽, 按逻辑再切一刀, 代码逐字节未动)。
"use strict";
/* exported enhanceSliderTouch, bindScrubber, renderTimes */
/* global $, noteManualSeek, playbackDuration, formatPlaybackTime,
          scrubbing: writable, seekPlaybackOffset */

function enhanceSliderTouch(input) {
  const wrap = document.createElement("div");
  wrap.className = "slider-hit";
  input.replaceWith(wrap);
  wrap.appendChild(input);
  let dragging = false;
  const apply = (clientX) => {
    const rect = wrap.getBoundingClientRect();
    if (rect.width <= 0) return;
    const min = Number(input.min);
    const max = Number(input.max);
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    input.value = String(Math.round(min + ratio * (max - min)));
    input.dispatchEvent(new Event("input", { bubbles: true }));
  };
  wrap.addEventListener("pointerdown", (event) => {
    dragging = true;
    event.preventDefault();               // 别触发文字选择/页面滚动
    wrap.setPointerCapture(event.pointerId);
    apply(event.clientX);
  });
  wrap.addEventListener("pointermove", (event) => {
    if (dragging) apply(event.clientX);
  });
  const release = () => {
    if (!dragging) return;
    dragging = false;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  };
  wrap.addEventListener("pointerup", release);
  wrap.addEventListener("pointercancel", release);
  // 释放的兜底: 指针捕获万一失灵 (老 WebKit/系统手势抢走), pointerup
  // 落不到垫子上 —— scrubbing 会卡在 true, timeupdate 从此不刷时间,
  // 进度显示冻在拖动那格。窗口级再接一次 (垫子上已释放过就空跑)。
  window.addEventListener("pointerup", release);
  window.addEventListener("pointercancel", release);
}

// 1.8.145 从 audio-events 搬来 (本模块 1.8.76 拆分时漏迁的尾巴; 代码逐字
// 节未动): 进度滑杆的渲染与拖动落点。渲染基准走 playbackDuration (库里
// 时长): 元素时长在 iOS 流上 seek 后会翻脸 (NaN / 偏短), 信它就是
// 「剩余 -0:00 歌照播」; 进度钳在 [0,1], 库里时长万一比实际音频长也不
// 撑破进度条。
function renderTimes(current, total) {
  $("#fp-time-cur").textContent = `-${formatPlaybackTime(current)}`;
  $("#fp-time-total").textContent =
    `-${formatPlaybackTime(Math.max(0, (total || 0) - current))}`;
}

function bindScrubber() {   // 1.9.0 落点走 seekPlaybackOffset, 元素不直碰
  const scrubber = $("#fp-scrub");
  scrubber.addEventListener("input", () => {
    scrubbing = true;
    const total = playbackDuration();
    const time = total * Number(scrubber.value) / 1000;  // 拖动预览: 比例即曲内位置
    renderTimes(time, total);
    scrubber.style.setProperty("--fill", `${scrubber.value / 10}%`);
  });
  const applyScrub = () => {
    if (!scrubbing) return;
    scrubbing = false;
    const total = playbackDuration();
    noteManualSeek();   // 1.8.181 先记人为 seek 再落点: 拖回开头不算播完
    seekPlaybackOffset(total * Number(scrubber.value) / 1000);   // 1.9.0 HLS 换算
  };
  scrubber.addEventListener("change", applyScrub);
  scrubber.addEventListener("touchend", applyScrub);
}
