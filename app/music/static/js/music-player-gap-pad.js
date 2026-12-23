// music-player-gap-pad — 换源空窗的静音垫 (1.8.155, 用户点子「听不见的
// 音频续上」): 切歌/断流重挂的空窗 (旧声刚停、新流还没出声) iOS 会判
// 「没在播」收会话冻页面, 冻死后一切 JS 自救都出不了手 —— 空窗那拍起
// 一段听不见的近零白噪 (样本级近零: 音频流真实在跑, 会话被垫住;
// muted/volume=0 那种元素级静音 iOS 不认活跃), 新流真出声 (playing) 即
// 撤, 30 秒上限兜底 (error 挂起等重试时垫着 = 页面活着 = 重试链活着)。
// 垫的 play 趁旧声还在时下达 (会话活跃, 必成); 已死透时尽力而为
// (被拒不退步, 与无垫现状等价)。
"use strict";
/* global logPlayback */
/* exported gapPadStart, gapPadStop, gapPadInfo */

let padEl = null;
let padUrl = "";
let padTimer = 0;

/** 1 秒 8kHz 单声道近零白噪 wav 的 blob URL (现生成, 零资产): 样本振幅
    ±2/32768 ≈ -80dB —— 人耳听不见, 但音频流真实在跑。手写 wav 头
    (RIFF 44 字节标准), 纯手写字节不引渲染器 —— 播放走 HTMLMediaElement
    的会话余温 (垫的 play 趁旧声在时下达必成)。 */
function makePadUrl() {
  const samples = 8000;                    // 1 秒 @ 8kHz
  const bytes = new DataView(new ArrayBuffer(44 + samples * 2));
  const writeStr = (at, text) => {
    for (let i = 0; i < text.length; i++) bytes.setUint8(at + i, text.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  bytes.setUint32(4, 36 + samples * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  bytes.setUint32(16, 16, true);           // PCM 块长
  bytes.setUint16(20, 1, true);            // PCM 编码
  bytes.setUint16(22, 1, true);            // 单声道
  bytes.setUint32(24, 8000, true);         // 采样率
  bytes.setUint32(28, 16000, true);        // 字节率
  bytes.setUint16(32, 2, true);            // 块对齐
  bytes.setUint16(34, 16, true);           // 位深
  writeStr(36, "data");
  bytes.setUint32(40, samples * 2, true);
  for (let i = 0; i < samples; i++) {
    bytes.setInt16(44 + i * 2, (Math.random() * 2 - 1) * 2, true);
  }
  return URL.createObjectURL(new Blob([bytes.buffer], { type: "audio/wav" }));
}

/** 空窗起垫 (尽力而为): 趁旧声还在时下达必成; 已死透被拒不退步。 */
function gapPadStart(reason) {
  if (padEl && !padEl.paused) return;      // 已垫着
  if (!padEl) {
    padUrl = padUrl || makePadUrl();
    padEl = new Audio(padUrl);
    padEl.loop = true;
  }
  padEl.play().then(() => logPlayback("pad-start", reason))
    .catch(() => { /* 会话死透垫不进: 与无垫现状等价, 不退步 */ });
  clearTimeout(padTimer);
  padTimer = setTimeout(gapPadStop, 30000);   // 兜底撤 (playing 撤为主)
}

/** 撤垫: 新流真出声 (playing 事件里调) 或 30 秒到时。 */
function gapPadStop() {
  if (!padEl || padEl.paused) return;
  padEl.pause();
  logPlayback("pad-stop", "新声已起或到时");
}


/** 垫片当前状态 (死亡报告用, 只读)。 */
function gapPadInfo() {
  return padEl ? { on: !padEl.paused } : null;
}
