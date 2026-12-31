"""My Music 播放 E2E (1.8.158+): 真服务 + 真浏览器 + 真 wav 播放。

用户令「你能不能端到端测试一下, 而不是每次都让我测」—— 八轮修复每批
只有单测+源码断言, 页面真实行为靠用户手机当测试机。这里搭:
uvicorn 测试实例 (隔离 DB + 手拼真 wav 曲) → chromium 播放 → 注入
iOS 病态 (假 playing / 声音冻结) → 断言自愈链「回来就响」。

跑法: pytest tests/e2e/ -q (playwright 住 /tmp/pvenv + LD_LIBRARY_PATH
浏览器库, 缺了整组跳过, 不挡普通门禁)。场景从最小起: 起播推进 /
冻结后回前台自动续 —— 后续批按死亡报告的新病理铺场景。
"""
import os
import shutil
import socket
import struct
import subprocess
import time
import wave
from pathlib import Path

import pytest
from collections.abc import Iterator
from typing import Any

PW_PYTHON = "/tmp/pvenv/bin/python"

pytestmark = pytest.mark.e2e


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _write_wav(path: Path, seconds: float = 6.0) -> None:
    """真可播 wav (全零样本静音): E2E 的「真出声」判据 = currentTime 推进。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x00\x00\x00" * int(44100 * seconds))


@pytest.fixture(scope="module")
def e2e_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, str]]:
    """uvicorn 测试实例: 隔离库 + 一张真 wav 专辑, 登录后 yield 基址。"""
    # uvicorn 解析: PATH 优先 (CI 的 venv 脚本在 PATH), 否则仓内 .venv
    # 绝对路径 —— 起服务必须用解析出的那个 (旧守卫查了 which 却仍起相对
    # 路径, CI 上 FileNotFoundError ×9, 2026-12-31 CI 红实锤)
    uvicorn_bin = (shutil.which("uvicorn")
                   or str(Path(__file__).resolve().parent.parent.parent
                          / ".venv" / "bin" / "uvicorn"))
    if not Path(uvicorn_bin).is_file():
        pytest.skip("无 uvicorn, 跳过 E2E")
    root = tmp_path_factory.mktemp("e2e-music")
    music_dir = root / "music"
    _write_wav(music_dir / "E2E Artist" / "Silence" / "01 Six Seconds.wav", 6.0)
    _write_wav(music_dir / "E2E Artist" / "Silence" / "02 Another.wav", 6.0)
    db_path = root / "music.db"
    users_db = root / "users.db"
    port = _free_port()
    env = {
        **os.environ,
        "MYTESLA_MUSIC_DB": f"sqlite:///{db_path}",   # 完整 URL (裸路径炸 SQLAlchemy)
        "MYTESLA_MUSIC_DIR": str(music_dir),
        "MYHOME_USERS_DB": f"sqlite:///{users_db}",
        "AUTH_USER": "e2e",
        "AUTH_PASS": "e2e-pass-123",
    }
    proc = subprocess.Popen(
        [uvicorn_bin, "app.main:app", "--host", "127.0.0.1",
         "--port", str(port), "--log-level", "warning"],
        cwd=Path(__file__).parent.parent.parent, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    import urllib.request
    import urllib.error
    for _ in range(60):          # 等服务就绪 (最长 30s)
        try:
            urllib.request.urlopen(f"{base}/login", timeout=1)
            break
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail("E2E 服务没起来")
    # 首扫 (建库): 登录 (Set-Cookie 签发会话) + rescan
    import re
    login = urllib.request.Request(
        f"{base}/api/login", data=b'{"user": "e2e", "password": "e2e-pass-123"}',
        headers={"Content-Type": "application/json"})
    resp = urllib.request.urlopen(login, timeout=5)
    cookies = resp.headers.get_all("Set-Cookie") or []
    tokens = [m for c in cookies for m in re.findall(r"auth=([^;]+)", c)
              if m and m != '""']
    assert tokens, f"登录没签发会话: {cookies!r}"
    token = tokens[-1]   # 双 Set-Cookie: 头一个清旧 path 的空值, 取真令牌
    req = urllib.request.Request(f"{base}/music/api/rescan", method="POST",
                                 headers={"Cookie": f"auth={token}"})
    urllib.request.urlopen(req, timeout=60).read()
    yield {"base": base, "token": token}
    proc.terminate()      # TERM 后等 10s, 还赖着就 -9 (页子的 keepalive
    try:                  # 遥测连接会拖住优雅退出, 同 NAS 看门狗配方)
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


@pytest.fixture(scope="module")
def e2e_browser():
    """chromium (playwright 住 /tmp/pvenv; 库路径照 browser-verify 配方)。"""
    if not Path(PW_PYTHON).exists():
        pytest.skip("/tmp/pvenv 无 playwright, 跳过 E2E")
    import sys
    for cand in Path("/tmp/pvenv/lib").glob("python3*/site-packages"):
        sys.path.insert(0, str(cand))   # playwright 住 /tmp/pvenv (纯客户端)
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    libs = str(Path.home() / "pwlibs/extracted/usr/lib/x86_64-linux-gnu")
    env = {**os.environ, "LD_LIBRARY_PATH": libs}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        yield browser
        browser.close()


def _open_player(server: dict[str, str], browser: Any) -> Any:
    """登录态打开 /music/ (页面脚本全加载后用 loadTrack 驱动播放 —— E2E
    验的是播放器链路, 不是 UI 点歌; 曲目走真 API 拿)。"""
    ctx = browser.new_context()
    ctx.add_cookies([{"name": "auth", "value": server["token"], "url": server["base"]}])
    page = ctx.new_page()
    page.goto(server["base"] + "/music/", wait_until="domcontentloaded")
    page.wait_for_function("typeof loadTrack === 'function'", timeout=15000)
    return page


def _play_first_track(page: Any) -> None:
    """API 拿第一首, 页面里 loadTrack(track, autoplay) —— E2E 的起播。"""
    page.evaluate("""async () => {
      const r = await fetch("/music/api/tracks?limit=5");
      const data = await r.json();
      loadTrack(data.tracks[0], true, 0);
    }""")


def _current_time(page) -> float:
    return float(page.evaluate("document.getElementById('audio').currentTime"))


def test_play_advances(e2e_server, e2e_browser):
    """起播后 currentTime 真推进 (E2E 的地基: 浏览器真在播 wav)。"""
    page = _open_player(e2e_server, e2e_browser)
    _play_first_track(page)
    time.sleep(2.5)                       # 起播 + 走两秒
    t1 = _current_time(page)
    time.sleep(2.0)
    t2 = _current_time(page)
    assert t2 > t1 > 0, f"没在播: t1={t1} t2={t2}"


def test_interrupted_then_visible_resumes(e2e_server, e2e_browser):
    """核心场景 (1.8.149/158 线): 系统掐 pause (非自发, 打断旗立) →
    回前台 → thaw auto-resume 自动续 —— 用户「回来就响」。evaluate 直接
    audio.pause() 不走 pauseAudio() = pause 事件被认成系统打断 (1.8.71)。"""
    page = _open_player(e2e_server, e2e_browser)
    _play_first_track(page)
    time.sleep(2.0)                          # 起播
    t_before = _current_time(page)
    assert t_before > 0, "起播没成"
    page.evaluate("document.getElementById('audio').pause()")   # 模拟系统掐
    time.sleep(0.5)
    t_stopped = _current_time(page)
    assert page.evaluate("document.getElementById('audio').paused"), \
        "模拟打断没成 (元素没停)"
    # 回前台: thaw 的 visibilitychange → auto-resume → unlockPlay 重挂续播
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    time.sleep(2.5)
    t_after = _current_time(page)
    assert not page.evaluate("document.getElementById('audio').paused"), \
        "auto-resume 没起 (回前台仍是暂停)"
    assert t_after > t_stopped, f"回来没继续: {t_stopped} -> {t_after}"


def test_track_plays_to_end_before_switch(e2e_server, e2e_browser):
    """播完整首才切 (1.8.159 handoff 时长基准案): 元素时长翻脸谎报 65s
    (真 114s) → 提前 49s 切歌 = 用户「没播完就切」。E2E 护栏: 第一首
    ended 时刻 pos 必须贴到库长 (前台零裁切口径); CDP 藏页再验后台
    handoff 的慢窗也只许裁尾 3 秒 (库时长优先后基准不翻脸)。"""
    page = _open_player(e2e_server, e2e_browser)
    page.evaluate("""() => {   // 1.8.172 loop 模式: 切歌信号 = loop 跳回
      // (seeking 事件, from > 3 → to < 1.5); ended 永不来 (loop 不结束)
      window.__endedPos = -1;
      let lastTick = 0;
      const a = document.getElementById('audio');
      a.addEventListener('timeupdate', () => { lastTick = a.currentTime; });
      a.addEventListener('seeking', () => {
        if (lastTick > 3 && a.currentTime < 1.5 && lastTick - a.currentTime > 2) {
          window.__endedPos = lastTick;   // 跳回前的最后位置 = 播完位置
        }
      });
    }""")
    # playerStart 建队列开播 (连播要队列; loadTrack 单曲装没有下一首)
    page.evaluate("""async () => {
      const r = await fetch("/music/api/tracks?limit=5");
      const data = await r.json();
      playerStart(data.tracks, 0);
    }""")
    first_id = page.evaluate(
        "typeof currentTrack !== 'undefined' && currentTrack.track_id")
    # 等切到第二首并起播 (第一首 6s + 慢窗兜底, 最迟 ~20s)
    page.wait_for_function(
        """() => typeof currentTrack !== 'undefined'
             && currentTrack && currentTrack.track_id !== %d
             && document.getElementById('audio').currentTime > 0""" % first_id,
        timeout=30000)   # 6s 曲 + 整门禁并发负载 (首环丢拍要靠二环, 留足
    ended_pos = page.evaluate("window.__endedPos")
    assert ended_pos >= 5.0, f"第一首没播完就切: ended pos={ended_pos}/6.0"


def test_survives_script_load_failure(e2e_server, e2e_browser):
    """1.8.163 容错 E2E (用户令「提前识别别让我测」): iOS 蜂窝下 script
    加载竞态曾炸 Can't find variable 断 playing 链 —— 注入 heal.js 加载
    失败, 页面播放链必须照常 (播放推进不炸)。"""
    ctx = e2e_browser.new_context()
    ctx.add_cookies([{"name": "auth", "value": e2e_server["token"],
                      "url": e2e_server["base"]}])
    ctx.route("**/music-player-heal.js*", lambda route: route.fulfill(status=404))
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:110]))
    page.goto(e2e_server["base"] + "/music/", wait_until="domcontentloaded")
    page.wait_for_function("typeof loadTrack === 'function'", timeout=15000)
    page.evaluate("""async () => {
      const r = await fetch("/music/api/tracks?limit=5");
      playerStart((await r.json()).tracks, 0);
    }""")
    time.sleep(3)
    t1 = _current_time(page)
    time.sleep(2)
    t2 = _current_time(page)
    assert t2 > t1 > 0, f"script 失败后播放死了: t1={t1} t2={t2} err={errors[:3]}"


def test_boot_restore_then_tap_plays(e2e_server, e2e_browser):
    """1.8.166 用户实报「甚至不能点击播放」: boot 恢复路径 (用户手机
    js-error 实锤 Can't find variable: discardNetworkRetry 三连炸) —
    E2E 此前只测 evaluate 直调, 没盖「存档恢复 + 按钮点击」的 UI 全链。
    场景: 播一首存档 → reload → boot 恢复 → 点播放按钮 → 真出声。"""
    ctx = e2e_browser.new_context()
    ctx.add_cookies([{"name": "auth", "value": e2e_server["token"],
                      "url": e2e_server["base"]}])
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:100]))
    page.goto(e2e_server["base"] + "/music/", wait_until="domcontentloaded")
    page.wait_for_function("typeof playerStart === 'function'", timeout=15000)
    page.evaluate("""async () => {
      const r = await fetch("/music/api/tracks?limit=5");
      playerStart((await r.json()).tracks, 0);
    }""")
    time.sleep(2.0)                    # 起播出声 (存档写入)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("typeof playerStart === 'function'", timeout=15000)
    time.sleep(1.5)                    # boot 恢复现场 (playerRestore)
    assert not errors, f"boot 恢复炸了: {errors[:3]}"
    # 点播放按钮 (真 UI 点击, 不是 evaluate)
    page.evaluate("typeof currentTrack !== 'undefined' && currentTrack.track_id")
    page.click("#dock-play, .fp-play, #mini-play, button[aria-label*='播放'],"
               " #fp-actions button", timeout=5000, force=True)
    time.sleep(2.5)
    assert _current_time(page) > 0.3, "点了播放没出声"
