"""E2E: 1.8.177 陈货 ended 判废 (真机 14:48 竞态绞杀案的修复护栏)。

真机实录: 毒字节的假尾上, wrap 切歌 (换源) 与上一首的提前 ended 重试
同时出手 —— 两路 play 打架把音频元素绞死, 下一首 1.7s 无声亡。修法 =
换源后 1.5 秒内到达的 ended 视为旧源残事件直接丢弃。E2E: 换源后立刻
派发 ended, 断言被丢弃 (计数器命中) 且不触发切歌。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_playback_e2e import (  # type: ignore[import-not-found]  # noqa: E402  夹具跨文件复用
    _open_player, _play_first_track, e2e_browser, e2e_server,
)


def test_stale_ended_dropped_after_source_change(e2e_server, e2e_browser):
    page = _open_player(e2e_server, e2e_browser)
    _play_first_track(page)
    page.evaluate("""() => {
      window.__drops = 0;
      window.__switches = 0;
      const origLog = window.logPlayback;
      window.logPlayback = function(line, detail, tid, pos) {
        if (line === "stale-ended-drop") window.__drops += 1;
        if (line === "switch") window.__switches += 1;
        return origLog.call(this, line, detail, tid, pos);
      };
    }""")
    # 换源后立刻打陈货 ended —— 必须丢弃 (队列不动, 不重试)
    page.evaluate("""() => {
      const a = document.getElementById('audio');
      loadTrack({track_id: 99901, title: "哨兵曲", artist: "e2e",
                 duration: 300, playable: true}, false);
      a.dispatchEvent(new Event('ended'));
    }""")
    time.sleep(0.8)                 # 若未丢弃, 切歌/重试早已发生
    assert page.evaluate("window.__drops") == 1, \
        "换源残事件必须被 stale-ended-drop 丢弃"
    assert page.evaluate("currentTrack && currentTrack.track_id") == 99901, \
        "陈货 ended 不得触发切歌 (竞态绞杀的另一半)"
    # 1.5 秒窗过后, ended 恢复正常处理 (真机自然尾 ended 不误伤)
    time.sleep(1.2)
    page.evaluate(
        "document.getElementById('audio').dispatchEvent(new Event('ended'))")
    page.wait_for_function("window.__switches >= 1", timeout=8000)
    assert page.evaluate("window.__switches") == 1, \
        "窗过之后的 ended 应正常走切歌"
