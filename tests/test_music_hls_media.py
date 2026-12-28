"""My Music HLS 媒体路由测试 (1.9.7): 缓存直发闸门 + 全队列预热。

直发闸门 = 本批主刀: 1.9.6 修好扫描器后 hls_media 仍只看文件存在就
直发, 换代标记形同虚设 —— 真机吃旧毒段, 同一首歌同一个位置卡死两连
(Meet/VIVA, hls-cache 目录 mtime 停在部署前一刻实锤)。"""
import json
import time
from pathlib import Path

from app.music.webapp import hls_routes
from tests.test_music_hls import _flac_with_frames, _seed_single_track


def _seed_playlist(root: Path) -> list[int]:
    """三曲歌单 (6.5s/1.1s/1.1s FLAC) → 曲目号列表。"""
    from app.music.library_database import (Album, Artist, Track,
                                            session_factory)
    (root / "d").mkdir(parents=True, exist_ok=True)
    for i, frames in enumerate((70, 12, 12)):
        (root / "d" / f"t{i}.flac").write_bytes(_flac_with_frames(frames))
    with session_factory()() as session:
        artist = Artist(name="x", directory="d")
        session.add(artist)
        session.flush()
        album = Album(title="t", artist_id=artist.id, directory="d",
                      track_count=3, duration_seconds=6.0, added_at=1.0)
        session.add(album)
        session.flush()
        session.add_all([
            Track(album_id=album.id, title=f"T{i}", file_path=f"d/t{i}.flac",
                  file_mtime=111.0 + i, file_format="flac",
                  duration_seconds=6.5 if i == 0 else 1.1)
            for i in range(3)])
        session.commit()
        return [row.id for row in session.query(Track).order_by(Track.id)]


def test_media_regenerates_stale_cache(auth, tmp_path, monkeypatch):
    """毒缓存必须重切才发: gen 过期的段文件照发 = 修了等于没修。"""
    tid = _seed_single_track(tmp_path / "music-library")
    monkeypatch.setattr(hls_routes, "_HLS_DIR", tmp_path)
    first = auth.get(f"/music/media/hls/{tid}/s0.mp4?m=111")
    assert first.status_code == 200
    cdir = tmp_path / "hls-cache" / str(tid)
    # 毒化 (生产实况复刻): meta 退回老换代 + 段文件换成垃圾字节
    meta = json.loads((cdir / "meta.json").read_text(encoding="utf-8"))
    meta["gen"] = 1
    (cdir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (cdir / "s0.mp4").write_bytes(b"POISON-POISON")
    resp = auth.get(f"/music/media/hls/{tid}/s0.mp4?m=111")
    assert resp.status_code == 200
    assert resp.content[4:8] == b"styp"      # 重切真段, 不是毒字节
    meta2 = json.loads((cdir / "meta.json").read_text(encoding="utf-8"))
    assert meta2["gen"] == 2                 # 换代标记回填
    # 源 mtime 变了 (URL ?m= 不同) 同样拦下直发旧文件
    meta3 = json.loads((cdir / "meta.json").read_text(encoding="utf-8"))
    meta3["mtime"] = 999.0
    (cdir / "meta.json").write_text(json.dumps(meta3), encoding="utf-8")
    resp2 = auth.get(f"/music/media/hls/{tid}/s0.mp4?m=111")
    assert resp2.status_code == 200 and resp2.content[4:8] == b"styp"


def test_queue_request_sweeps_whole_playlist(auth, tmp_path, monkeypatch):
    """全队列预热 (1.9.7 从头两首扩全量): m3u8 一回, 后台把列表里的
    曲全部切到位 —— 边界饿死 (懒生成撞慢切片) 退役。"""
    ids = _seed_playlist(tmp_path / "music-library")
    monkeypatch.setattr(hls_routes, "_HLS_DIR", tmp_path)
    playlist = auth.get(f"/music/api/hls-queue?tracks={','.join(map(str, ids))}")
    assert playlist.status_code == 200
    for tid in ids:                          # 后台线程, 轮询收敛
        for _ in range(100):
            if (tmp_path / "hls-cache" / str(tid) / "meta.json").is_file():
                break
            time.sleep(0.05)
        meta = tmp_path / "hls-cache" / str(tid) / "meta.json"
        assert meta.is_file()
        seg = auth.get(f"/music/media/hls/{tid}/s0.mp4")
        assert seg.status_code == 200 and seg.content[4:8] == b"styp"
