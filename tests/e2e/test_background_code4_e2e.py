"""E2E: 1.8.173 后台 code=4 死循环闸 (iOS 27 虚拟机实测复现的修复护栏)。

VM 上完整复现的病: 会话被系统关掉后 play() 连被拒 (element-error
code=4), 每发重挂又把死窗越开越宽 + 3 秒兜底 timer 再来一发, 后台空转
烧电直到回前台。修法 = 后台遇 code=4 立旗收手 (playInterrupted), 回
前台 visibilitychange 续播接手。

E2E 手法: 藏页 (document.hidden 钉死) + 人造元素错 (error 注 code=4 +
派发 error 事件) —— 数 unlockPlay 调用量: 后台必须一发不调; 回前台
dispatch visibilitychange 后正好一发 (续播接手), 播放继续。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_playback_e2e import (  # type: ignore[import-not-found]  # noqa: E402  夹具跨文件复用
    _open_player, _play_first_track, e2e_browser, e2e_server,
)


def test_background_code4_bails_without_thrash(e2e_server, e2e_browser):
    page = _open_player(e2e_server, e2e_browser)
    _play_first_track(page)
    time.sleep(1.5)                       # 出声 (重试资格复位, 观测口径干净)
    # 数 unlockPlay 调用 + 藏页
    page.evaluate("""() => {
      window.__unlocks = 0;
      const orig = window.unlockPlay;
      window.unlockPlay = function() {
        window.__unlocks += 1;
        return orig.apply(this, arguments);
      };
      Object.defineProperty(document, "hidden",
                            {value: true, configurable: true});
    }""")
    # 人造 code=4 元素错 (会话被关的拒答签名) + 元素停摆 (pause 模拟死态)
    page.evaluate("""() => {
      const a = document.getElementById('audio');
      a.pause();
      Object.defineProperty(a, "error",
                            {value: {code: 4}, configurable: true});
      a.dispatchEvent(new Event('error'));
    }""")
    assert page.evaluate("window.__unlocks") == 0, \
        "后台遇 code=4 不得扑腾重挂 (旧版死循环的发动机)"
    # 回前台: visibilitychange 续播接手 (这发 unlock 是正路)
    page.evaluate("""() => {
      const a = document.getElementById('audio');
      delete a.error;
      delete document.hidden;
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    page.wait_for_function("window.__unlocks >= 1", timeout=8000)
    assert page.evaluate("window.__unlocks") == 1, \
        "回前台续播应恰好一发 (多了 = 又进扑腾)"
    assert not page.evaluate(
        "document.getElementById('audio').paused"), "续播后真在播"
