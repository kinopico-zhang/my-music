// music-settings-cache — 设置页「一键清空缓存」(1.8.178, 用户点名)。
// 逐条删在真机总失败, 这里整仓一删 (另一条 API 路) + 索引键拔掉 ——
// 曲库不受影响, 只清本机两仓 (已下载 + 自动缓存) 的音频字节; 下载仓键
// 已升代 (?v=2), 就算残条目删不掉也永远读不到 (播放自动回网络)。
"use strict";
/* global toast, logPlayback */
/* exported appendCacheWipe, describeStorageError */
/** 1.8.179 写入层诊断口径: 错误名+原文+localStorage 水位 (键数与KB)。 */
function describeStorageError(error) {
  let text = `${(error && error.name) || "?"}:`
    + ` ${((error && error.message) || String(error)).slice(0, 50)}`;
  try {
    let kb = 0;
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i) || "";
      kb += (key + (localStorage.getItem(key) || "")).length;
    }
    text += ` | ls ${localStorage.length} 键 ${Math.round(kb / 1024)}KB`;
  } catch (_probeError) { /* 水位探不出来就算了 */ }
  return text;
}

/** 1.8.178 一键清空缓存 (用户点名, 在设置里): 逐条删在真机上总失败,
    这里整仓一删 (另一条 API 路) + 索引键拔掉 —— 曲库不受影响, 只清本机
    已下载 + 自动缓存两仓的音频字节。 */
function appendCacheWipe(pageEl, target) {
  pageEl.insertAdjacentHTML("beforeend", `
    <h3 class="stats-title">本地缓存</h3>
    <div class="settings-field">
      <button type="button" class="action" id="set-clear-cache">清空缓存 (已下载 + 自动缓存)</button>
    </div>`);
  target.querySelector("#set-clear-cache").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    if (!window.confirm("清空本机缓存? 已下载和自动缓存的音频全部删掉, 曲库不受影响")) return;
    button.disabled = true;
    try {
      if (window.caches) {
        const names = await caches.keys();
        for (const name of names) {
          if (name.startsWith("music-downloads") || name.startsWith("music-autocache")) {
            await caches.delete(name);
          }
        }
      }
      for (const key of ["music-downloads", "music-autocache"]) {
        try { localStorage.removeItem(key); } catch (_error) { /* 键没了就算了 */ }
      }
      reportStorageProbe();    // 1.8.179 写入层体检: 真错原文+水位进日志
      toast("缓存已清空");
    } catch (error) {
      logPlayback("wipe-failed",   // 留痕: 整仓删都失败的话, 原因进日志
                  String((error && error.message) || error).slice(0, 60));
      toast(`清空失败: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  });
}

/** 1.8.179 写入层体检 (用户令「先查明写入层什么问题」): 探针写一发
    localStorage + Cache API + 系统配额水位 —— 原文进打点, 真凶现形。 */
function reportStorageProbe() {
  const bits = [];
  try {
    localStorage.setItem("__probe", "1");
    localStorage.removeItem("__probe");
    bits.push("ls:ok");
  } catch (error) {
    bits.push(`ls:${(error && error.name) || "?"}`
              + `:${((error && error.message) || "").slice(0, 40)}`);
  }
  if (window.caches) {
    caches.open("__probe").then((cache) => {
      cache.put("/probe", new Response("1"));
      return cache.delete("/probe");
    }).then(() => {
      caches.delete("__probe");
      bits.push("cache:ok");
      finish();
    }).catch((error) => {
      bits.push(`cache:${(error && error.name) || "?"}`
                + `:${((error && error.message) || "").slice(0, 40)}`);
      finish();
    });
  } else {
    bits.push("cache:none");
    finish();
  }
  let done = false;
  function finish() {
    if (done) return;
    done = true;
    if (navigator.storage && navigator.storage.estimate) {
      navigator.storage.estimate().then((est) => {
        bits.push(`quota:${Math.round((est.quota || 0) / 1048576)}MB`
                  + `/used:${Math.round((est.usage || 0) / 1048576)}MB`);
        logPlayback("storage-probe", bits.join(" | "));
      }).catch(() => {
        logPlayback("storage-probe", bits.join(" | "));
      });
    } else {
      logPlayback("storage-probe", bits.join(" | "));
    }
  }
}

