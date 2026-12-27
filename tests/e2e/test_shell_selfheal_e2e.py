"""E2E: 1.8.182 壳自愈 —— 新版送达的命门 (真机实锤: 冷启动离线竞速吃旧
壳, 1.8.181 部署后四次重启 boot 全 v43, 新代码永远上身不了)。

页面开局自己跟服务端对版本 (/music/api/build), 落后就 location.reload()
就地换新, sessionStorage 防循环。E2E: 拦探针报一个假高版本, 断言页面
真的自刷了、且只刷一次 (init_script 计数每局页面加载, 2 = 刷过一轮)。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_playback_e2e import (  # type: ignore[import-not-found]  # noqa: E402  夹具跨文件复用
    e2e_browser, e2e_server,
)


def test_stale_shell_reloads_once(e2e_server, e2e_browser):
    ctx = e2e_browser.new_context()
    ctx.add_cookies([{"name": "auth", "value": e2e_server["token"],
                      "url": e2e_server["base"]}])
    ctx.add_init_script(
        "sessionStorage.setItem('__shellHealLoads',"
        " String(Number(sessionStorage.getItem('__shellHealLoads') || 0) + 1));"
        "window.__shellHealLoads = Number(sessionStorage.getItem('__shellHealLoads'));")
    # 探针永远报 99999: 自身 44 落后 → 必须自刷
    ctx.route("**/music/api/build*",
              lambda route: route.fulfill(status=200,
                                          content_type="application/json",
                                          body='{"scripts":{"music-player-audio-events.js":"99999"}}'))
    page = ctx.new_page()
    page.goto(e2e_server["base"] + "/music/", wait_until="domcontentloaded")
    page.wait_for_function("window.__shellHealLoads >= 2", timeout=20000)  # 刷过一轮
    # 防循环闸在位: 探针仍报 99999, 也不再刷第三轮
    page.wait_for_timeout(900)
    assert page.evaluate("window.__shellHealLoads") == 2, "刷了不止一轮 (防循环闸失效)"
    assert page.evaluate(
        "sessionStorage.getItem('__musicShellReload') === '1'")
    ctx.close()
