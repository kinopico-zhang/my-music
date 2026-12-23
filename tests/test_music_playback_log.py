"""播放打断遥测回传 (1.8.145): 打断全生命周期事件落 jsonl —— 谁登录都能
报, 字段封顶灌不爆, 超 2MB 滚动 (配方照抄 viewport-doctor)。"""
import json
import re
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


def test_death_report_appends_snapshot(auth, tmp_path, monkeypatch):
    """死亡报告 (1.8.156, 纯观测零修复): 回前台时的死时现场大快照落
    death-reports.jsonl —— 事件打点 80 字符装不下; 冻结≠销毁, 快照读到
    的就是死时状态。谁登录都能报。"""
    report = tmp_path / "death-reports.jsonl"
    monkeypatch.setattr(playback_log_routes, "_reports_path", lambda: report)
    snapshot = {"t": 1797996000000, "reason": "thaw", "track": 5010,
                "ver": "ev27/src9/pad2",
                "audio": {"paused": True, "readyState": 4,
                          "currentTime": 47.2, "src": "net",
                          "error": {"code": 4},
                          "buffered": [[0, 47]]},
                "heal": {"playInterrupted": True, "fakeEndedStreak": 0,
                         "msSinceTimeupdate": 1790000, "pad": None},
                "page": {"hidden": False, "online": True, "conn": "4g"}}
    r = auth.post("/music/api/death-report", json=snapshot)
    assert r.status_code == 200 and r.json()["ok"] is True
    line = json.loads(report.read_text(encoding="utf-8").splitlines()[-1])
    assert line["user"] and "recv" in line
    assert line["report"]["audio"]["error"]["code"] == 4
    assert line["report"]["heal"]["msSinceTimeupdate"] == 1790000
    # 未登录: 401 (谁登录都能报, 但要登录)
    from fastapi.testclient import TestClient
    import app.main as m_app
    bare = TestClient(m_app.app)
    assert bare.post("/music/api/death-report", json={}).status_code == 401


def test_death_report_client_wiring():
    """死亡报告接线 (纯观测, 一个修复都不掺): thaw 回前台触发; 快照盖
    音频元素全字段/缓冲时轴 (判饿死)/自救各旗/垫片/网络/双端版本;
    切歌 (switch) 留痕 (之前连播切歌无痕 = 排障绕晕的根源); 缓存救回
    (recover) / 挂起重试出手 (network-retry) 补盲点。"""
    static = Path(__file__).parent.parent / "app" / "music" / "static"
    report_js = (static / "js" / "music-player-death-report.js"
                 ).read_text(encoding="utf-8")
    thaw_js = (static / "js" / "music-player-thaw.js"
               ).read_text(encoding="utf-8")
    queue_js = (static / "js" / "music-player-queue.js").read_text(
        encoding="utf-8")
    sources_js = (static / "js" / "music-player-sources.js"
                  ).read_text(encoding="utf-8")
    html = (static / "music.html").read_text(encoding="utf-8")
    assert '"/music/api/death-report"' in report_js
    assert "readyState: audio.readyState" in report_js
    assert "buffered.push" in report_js
    assert "msSinceTimeupdate" in report_js and "gapPadInfo()" in report_js
    assert "networkState: audio.networkState" in report_js
    # thaw 触发点 + gap-pad 只读探针
    assert "sendDeathReport();" in thaw_js
    assert "function gapPadInfo() {" in (static / "js" / "music-player-gap-pad.js"
                                         ).read_text(encoding="utf-8")
    # 盲点打点: 切歌/缓存救回/重试出手
    assert 'logPlayback("switch"' in queue_js
    heal_js = (static / "js" / "music-player-heal.js").read_text(encoding="utf-8")
    assert 'logPlayback("recover"' in heal_js
    assert 'logPlayback("network-retry"' in heal_js
    # 升号: death-report v1 / thaw v2 / queue v7 / sources v9 / gap-pad v2
    assert 'js/music-player-death-report.js?v=2"' in html
    assert 'js/music-player-thaw.js?v=3"' in html
    assert 'js/player-queue.js?v=8"' in html
    assert 'js/music-player-sources.js?v=10"' in html
    assert 'js/music-player-gap-pad.js?v=2"' in html
    assert len(re.findall(r'<script src=', html)) >= 80
