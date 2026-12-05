"""播放打断遥测回传 (1.8.145): 打断全生命周期事件落 jsonl —— 谁登录都能
报, 字段封顶灌不爆, 超 2MB 滚动 (配方照抄 viewport-doctor)。"""
import json
from pathlib import Path

from app.music.webapp import playback_log_routes
from app.music.webapp.telemetry_common import LOG_LIMIT


def _post(auth, events, ua="test-ua"):
    return auth.post("/music/api/playback-log", json={"ua": ua, "events": events})


def test_playback_log_requires_login(client):
    """未登录: 401。"""
    r = client.post("/music/api/playback-log",
                    json={"ua": "", "events": []})
    assert r.status_code == 401


def test_playback_log_appends_jsonl(auth, tmp_path, monkeypatch):
    """一行一事件: 服务端补接收时刻 + 用户短号; 字段原样落盘。"""
    log = tmp_path / "playback-doctor.jsonl"
    monkeypatch.setattr(playback_log_routes, "_log_path", lambda: log)
    events = [
        {"t": 1796436000000, "line": "interrupt", "track_id": 12284,
         "pos": 12.5, "detail": "pause-unowned"},
        {"t": 1796436000000, "line": "ghost-heal", "track_id": 12284,
         "pos": 12.5, "detail": "第 1 刀"},
        {"t": 1796436600000, "line": "resume", "track_id": 12284,
         "pos": 12.5, "detail": "死 10 分钟"},
    ]
    assert _post(auth, events).status_code == 200
    lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 3
    assert lines[0]["line"] == "interrupt" and lines[0]["user"]
    assert "recv" in lines[0] and lines[0]["recv"] > 1.7e9
    assert lines[2]["detail"] == "死 10 分钟"


def test_playback_log_field_caps(auth, tmp_path, monkeypatch):
    """字段封顶 (灌不爆): 超长 line/detail 422, 一批上限 8。"""
    log = tmp_path / "playback-doctor.jsonl"
    monkeypatch.setattr(playback_log_routes, "_log_path", lambda: log)
    bad = {"t": 1, "line": "x" * 25, "detail": ""}
    assert _post(auth, [bad]).status_code == 422
    bad2 = {"t": 1, "line": "ok", "detail": "x" * 81}
    assert _post(auth, [bad2]).status_code == 422
    nine = [{"t": 1, "line": "ok"} for _ in range(9)]
    assert _post(auth, nine).status_code == 422


def test_playback_log_rotates_at_2mb(auth, tmp_path, monkeypatch):
    """超 2MB 滚一份 (.jsonl.1): 打断遥测稀疏, 这辈子未必摸到, 但配方得对。"""
    log = tmp_path / "playback-doctor.jsonl"
    monkeypatch.setattr(playback_log_routes, "_log_path", lambda: log)
    log.write_bytes(b"x" * (LOG_LIMIT + 1))
    assert _post(auth, [{"t": 1, "line": "resume"}]).status_code == 200
    assert (tmp_path / "playback-doctor.jsonl.1").exists()
    last = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    assert last["line"] == "resume"



def test_playback_log_client_sender_wiring():
    """发送器接线: 单发 keepalive POST, 字段客户端先剪 (封顶兜底)。"""
    js = (Path(__file__).parent.parent / "app" / "music" / "static" / "js"
          / "music-playback-log.js").read_text(encoding="utf-8")
    assert '"/music/api/playback-log"' in js
    assert "keepalive: true" in js
    assert "slice(0, 24)" in js and "slice(0, 80)" in js
    html = (Path(__file__).parent.parent / "app" / "music" / "static"
            / "music.html").read_text(encoding="utf-8")
    # 加载序: 发送器先于 audio-events (logPlayback 定义先于调用)
    assert html.index("js/music-playback-log.js") < html.index(
        "js/music-player-audio-events.js")
