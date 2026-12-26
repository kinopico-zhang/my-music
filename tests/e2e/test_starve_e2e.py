"""E2E: 1.8.183 饿死救援覆盖 blob —— 真机 12-26 实锤案的护栏。

真机实录: 锁屏后台播本地缓存 (blob) 的歌, 元件在 74/115s 冻住 (截断
字节/解码僵死), 页面活着零事件, 锁屏进度是系统外推的假进度; 1.8.176
的救援只管流源 (明确排除 blob), 无人出手。1.8.183: timeupdate 看门狗
(冻结期 tick 还在发, __MUSIC_STARVE_MS 调快) + 两连卡 = 逐出两仓换
网络源断点续。E2E: 冻住 currentTime (实例级 getter 覆盖), 断言两连
出手、最终源换成网络直连。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_playback_e2e import (  # type: ignore[import-not-found]  # noqa: E402  夹具跨文件复用
    _open_player, _play_first_track, e2e_browser, e2e_server,
)


def test_starved_blob_gets_evicted_to_net(e2e_server, e2e_browser):
    page = _open_player(e2e_server, e2e_browser)
    page.evaluate("window.__MUSIC_STARVE_MS = 1500;")
    _play_first_track(page)
    time.sleep(2.5)                        # 出声推进 (strike 清零, lastAdvanceAt 活)
    # 冻住元件 (真机冻死的可观测面: playing 但位置不推进):
    # 实例级覆盖 currentTime getter —— timeupdate 照发, 位置恒 3 秒
    page.evaluate("""() => {
      const audio = document.getElementById('audio');
      const proto = Object.getPrototypeOf(audio);
      let desc = null, p = proto;
      while (p && !desc) {
        desc = Object.getOwnPropertyDescriptor(p, 'currentTime');
        p = Object.getPrototypeOf(p);
      }
      Object.defineProperty(audio, 'currentTime', {
        get: () => 3,                      // 冻在 3s (6s 曲的半中腰)
        set: (v) => desc.set.call(audio, v),
        configurable: true,
      });
      window.__starveSaw = [];
      const origLog = window.logPlayback;
      window.logPlayback = function(line, detail, tid, pos) {
        if (line.indexOf('starved') === 0) window.__starveSaw.push(line);
        return origLog.call(this, line, detail, tid, pos);
      };
    }""")
    # 两连卡: 第一发重挂 (strike 1), 1.5s 后再卡 → 逐出换网络源 (strike 2)
    page.wait_for_function("window.__starveSaw.length >= 2", timeout=20000)
    assert "starved-thaw" in page.evaluate("window.__starveSaw")
    assert "starved-evict" in page.evaluate("window.__starveSaw")
    # 逐出后源必须是网络直连 (带 direct 标记), 不再是 blob:
    page.wait_for_function(
        "document.getElementById('audio').src.indexOf('direct=1') >= 0",
        timeout=10000)
    # 自愈后歌还活着 (真在放, 播放键不是僵尸):
    time.sleep(2.0)
    assert not page.evaluate("document.getElementById('audio').paused"), \
        "饿死换源后没接着播"
