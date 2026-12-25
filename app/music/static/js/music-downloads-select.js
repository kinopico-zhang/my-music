// music-downloads-select — My Music 已下载页多选删除 (1.8.6, 用户点名):
// 「多选」进选择模式: 行左缘出选择圈, 点行改勾选 (capture 阶段截下, 不再
// 开播); 勾中了统计条出垃圾桶 (1.8.17, 替掉原「删除 N 首」文字钮);
// 「完成」退出, 删完自动退出。事件绑在已下载页的 pane 层 (正文重铺不丢),
// 模式/勾选住本模块 —— 正文整页重铺后由 syncDownloadsSelect 按 state
// 补勾 (music-library-views 调)。
"use strict";
/* global downloads, logPlayback, toast */
/* exported bindDownloadsSelect, syncDownloadsSelect */

let dlSelecting = false;         // 选择模式开关 (开页复位)
const dlSelected = new Set();    // 勾中的曲目号 (下载中的不参与)

/** 挂到已下载页容器 (renderDownloadsPane 每次开页调一次: pane 是新 DOM,
    不会重复绑; 顺手把上一场的选择模式复位)。 */
function bindDownloadsSelect(target) {
  dlSelecting = false;
  dlSelected.clear();
  // capture 阶段截下点行: 选择模式里点行 = 勾选, 不走开播那条路
  target.addEventListener("click", (event) => {
    if (!dlSelecting) return;
    const row = event.target.closest("[data-dl-row]");
    if (!row) return;                        // 选择圈外 (删除/完成钮等): 放行
    event.stopPropagation();
    if (row.classList.contains("busy")) return;   // 下载中的不参与多选
    const trackId = Number(row.dataset.dlRow);
    if (dlSelected.has(trackId)) {
      dlSelected.delete(trackId);
      row.classList.remove("sel");
    } else {
      dlSelected.add(trackId);
      row.classList.add("sel");
    }
    syncDownloadsSelect(row.closest("#dl-pane-body"));
  }, true);
  target.addEventListener("click", (event) => {
    const toggle = event.target.closest("#dl-select-toggle");
    const remove = event.target.closest("#dl-select-delete");
    const selectAll = event.target.closest("#dl-select-all");
    if (toggle) {
      dlSelecting = !dlSelecting;
      if (!dlSelecting) dlSelected.clear();  // 完成退出: 勾选不留到下一场
    } else if (remove) {
      deleteSelected(target);
      return;
    } else if (selectAll && dlSelecting) {
      // 1.8.178 全选 (用户点名): 一键勾满全部可删行 (下载中的本来就
      // 不参与); 再点一次 = 全清 (反悔口)
      const body = target.querySelector("#dl-pane-body");
      const rows = body ? [...body.querySelectorAll("[data-dl-row]")]
        .filter((row) => !row.classList.contains("busy")) : [];
      const allOn = rows.length > 0
        && rows.every((row) => dlSelected.has(Number(row.dataset.dlRow)));
      dlSelected.clear();
      if (!allOn) {
        for (const row of rows) dlSelected.add(Number(row.dataset.dlRow));
      }
    } else {
      return;
    }
    syncDownloadsSelect(target.querySelector("#dl-pane-body"));
  });
}

/** 删掉勾中的 (一首删完再删下一首); 删完退出选择模式。 */
async function deleteSelected(target) {
  if (!dlSelected.size) return;
  if (!window.confirm(`删除选中的 ${dlSelected.size} 首?`)) return;
  let failed = 0;
  let firstError = "";
  for (const trackId of dlSelected) {
    try {
      await downloads.removeDownload(trackId);   // 每删一首触发一次重铺
    } catch (_error) {
      failed += 1;                               // 单首失败不断批
      if (!firstError) {
        firstError = String((_error && _error.message) || _error).slice(0, 60);
      }
    }
  }
  if (failed) {
    logPlayback("delete-failed",   // 1.8.178 批删失败留痕 (首错原因进日志)
                `${failed} 首未删: ${firstError}`);
    toast(`有 ${failed} 首没删掉, 再试一次`);
  }
  dlSelecting = false;
  dlSelected.clear();
  syncDownloadsSelect(target.querySelector("#dl-pane-body"));
}

/** 把选择模式刷到正文 (开页/整页重铺后调): 圈/勾/按钮文案对齐 state。 */
function syncDownloadsSelect(body) {
  if (!body) return;
  body.classList.toggle("selecting", dlSelecting);
  const toggle = body.querySelector("#dl-select-toggle");
  if (toggle) toggle.textContent = dlSelecting ? "完成" : "多选";
  const remove = body.querySelector("#dl-select-delete");
  if (remove) remove.hidden = !dlSelected.size;   // 勾中了才出垃圾桶 (1.8.17)
  const selectAll = body.querySelector("#dl-select-all");
  if (selectAll) selectAll.hidden = !dlSelecting;   // 1.8.178 选择模式里才露
  for (const row of body.querySelectorAll("[data-dl-row]")) {
    row.classList.toggle("sel", dlSelected.has(Number(row.dataset.dlRow)));
  }
}
