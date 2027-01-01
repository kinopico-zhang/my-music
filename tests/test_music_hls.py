"""My Music HLS 切片测试 (2026-12-26 技术验证批投产)。

覆盖: FLAC 解析/帧扫描、fMP4 盒结构 (dfLa full box + 段头 styp —— 这
两处是 ffmpeg 对照修出来的, 少一个 AVFoundation/FFmpegDemuxer 直接
拒开, 断言钉死防回潮)、切片落盘缓存 (mtime 失配重生成)、队列 m3u8
(断点吸附/换曲 mtime 变更)、路由口 (鉴权 + 播列表 + 切片 404 路径)。
带音频帧的 FLAC 在测试里手拼 (仓里的 seed 只拼元数据块没有帧);
iOS 27 虚拟机上的实播验证另走 vphone 链 (ios-pwa-audio-survival 记忆)。"""
import json
from pathlib import Path
import struct

from app.music.hls_flac import parse_streaminfo
from app.music.hls_mp4 import build_fragment, build_init
from app.music.hls_segments import ensure_segments
from tests.music_audio_seed import _flac_bytes


def _crc16(data: bytes) -> int:
    """FLAC 帧 CRC-16 (poly 0x8005, init 0) — 帧尾 2 字节。"""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x8005) & 0xFFFF if crc & 0x8000 \
                else (crc << 1) & 0xFFFF
    return crc


def _frame(number: int, payload: int = 96, fake_sync: bool = False) -> bytes:
    """合成一个头/尾校验齐全的 FLAC 帧 (44100/2ch/4096 样本; 音频体是
    填充字节, 结构测试不解码)。fake_sync=True 时音频体里埋一段 CRC8 也
    撞得过的假同步字样 (1.9.5c 真凶: 老扫描器只验 CRC8 会把它当帧界,
    帧从中间劈开坏字节进切片)。"""
    header = bytes([0xFF, 0xF8, 0xC0, 0x10, number])
    crc = 0
    for byte in header:                 # CRC-8 poly 0x07 (与实现同法)
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    body = bytearray(b"\x5a" * payload)
    if fake_sync:                        # 造一个 CRC8 过关的假同步字节串
        head2 = bytes([0xFF, 0xF8, 0xC0, 0x10, 0x00])
        c2 = 0
        for byte in head2:
            c2 ^= byte
            for _ in range(8):
                c2 = ((c2 << 1) ^ 0x07) & 0xFF if c2 & 0x80 else (c2 << 1) & 0xFF
        body[20:26] = head2 + bytes([c2]) + b"\x01\x02"
    frame = header + bytes([crc]) + bytes(body)
    return frame + _crc16(frame).to_bytes(2, "big")


def _flac_with_frames(n_frames: int, total_samples: int = 88200) -> bytes:
    body = b"".join(_frame(i) for i in range(n_frames))
    return _flac_bytes(None, total_samples=total_samples) + body


def test_boxes_dfla_full_and_styp():
    info = parse_streaminfo(_flac_with_frames(2))
    init = build_init(info)
    i = init.find(b"dfLa")
    assert i > 0
    assert struct.unpack(">I", init[i - 4:i])[0] == 8 + 4 + 38   # full box
    assert init[i + 4] == 0 and init[i + 5:i + 8] == b"\x00\x00\x80"
    assert b"mvex" in init and b"trex" in init and b"soun" in init
    frag = build_fragment(1, 0, [(_frame(0, 40), 4096),
                                 (_frame(1, 40), 4096)])
    assert frag[4:8] == b"styp"                            # CMAF 段类型盒
    # trun data_offset 指到 mdat body (从 moof 起算)
    moof_at = frag.find(b"moof") - 4
    moof_len = struct.unpack(">I", frag[moof_at:moof_at + 4])[0]
    t = frag.find(b"trun") - 4
    count = struct.unpack(">I", frag[t + 12:t + 16])[0]
    offset = struct.unpack(">i", frag[t + 16:t + 20])[0]
    assert count == 2
    assert offset == moof_len + 8
    assert frag[moof_at + moof_len + 8:moof_at + moof_len + 9] == b"\xff"


def test_ensure_segments_cache(tmp_path):
    src = tmp_path / "a.flac"
    src.write_bytes(_flac_with_frames(70))   # ≈6.5s → 2 段
    first = ensure_segments(tmp_path, 1, src, 123.0)
    assert len(first) == 2
    cdir = tmp_path / "hls-cache" / "1"
    assert (cdir / "init.mp4").is_file() and (cdir / "s0.mp4").is_file()
    s0_stamp = (cdir / "s0.mp4").stat().st_mtime_ns
    assert ensure_segments(tmp_path, 1, src, 123.0) == first   # 命中缓存
    assert (cdir / "s0.mp4").stat().st_mtime_ns == s0_stamp
    # 源 mtime 变 → 重生成 (换短文件)
    src.write_bytes(_flac_with_frames(12))
    shorter = ensure_segments(tmp_path, 1, src, 456.0)  # 1.1s → 1 段
    assert len(shorter) == 1


def test_hls_queue_route(auth, tmp_path, monkeypatch):
    from app.music.library_database import (Album, Artist, Track,
                                            session_factory)
    from app.music.webapp import hls_routes

    root = tmp_path / "music-library"
    root.mkdir()
    (root / "d").mkdir()
    (root / "d" / "a.flac").write_bytes(_flac_with_frames(70))
    (root / "d" / "b.flac").write_bytes(_flac_with_frames(12))
    with session_factory()() as session:
        artist = Artist(name="x", directory="d")
        session.add(artist)
        session.flush()
        album = Album(title="t", artist_id=artist.id, directory="d",
                      track_count=2, duration_seconds=6.0, added_at=1.0)
        session.add(album)
        session.flush()
        session.add_all([
            Track(album_id=album.id, title="A", file_path="d/a.flac",
                  file_mtime=111.0, file_format="flac", duration_seconds=6.5),
            Track(album_id=album.id, title="B", file_path="d/b.flac",
                  file_mtime=222.0, file_format="flac", duration_seconds=1.1),
            Track(album_id=album.id, title="C", file_path="d/c.flac",
                  file_mtime=333.0, file_format="mp3", duration_seconds=9.9),
        ])
        session.commit()
        ids = [row.id for row in session.query(Track).order_by(Track.id)]
    monkeypatch.setattr(hls_routes, "_HLS_DIR", tmp_path)
    resp = auth.get(f"/music/api/hls-queue?tracks={','.join(map(str, ids))}"
                    f"&startTrack={ids[0]}&startAt=1.0")
    assert resp.status_code == 200
    assert "mpegurl" in resp.headers["content-type"]
    body = resp.text
    assert "hls/d" not in body and "c.flac" not in body       # 非 FLAC 不进
    assert f"/music/media/hls/{ids[0]}/init.mp4?m=111" in body
    assert f"/music/media/hls/{ids[1]}/init.mp4?m=222" in body
    seg = auth.get(f"/music/media/hls/{ids[0]}/init.mp4?m=111")
    assert seg.status_code == 200
    assert seg.content[4:8] == b"ftyp"                    # init 段是 MP4
    assert auth.get("/music/media/hls/999/init.mp4").status_code == 404
    assert auth.get("/music/media/hls/1/../../etc/passwd").status_code == 404


def test_hls_queue_start_beyond_parse_cap(auth, tmp_path, monkeypatch):
    """大队列断点修 (2027-01-01): 全库队列 560 首、startTrack 排 64 名外
    —— 旧 _parse_ids 截 64 把断点截丢, 清单从队首起头 → 客户端硬闸
    (首曲 ≠ 断点曲) 弃 HLS, ended 重建链全瘫 = 只播一首就停。断点必须
    在任意位置都解析得到 (m3u8 仍只拼 PLAYLIST_AHEAD 首)。"""
    from app.music.library_database import (Album, Artist, Track,
                                            session_factory)
    from app.music.webapp import hls_routes

    root = tmp_path / "music-library"
    root.mkdir()
    (root / "d").mkdir()
    (root / "d" / "a.flac").write_bytes(_flac_with_frames(70))
    (root / "d" / "b.flac").write_bytes(_flac_with_frames(12))
    with session_factory()() as session:
        artist = Artist(name="x", directory="d")
        session.add(artist)
        session.flush()
        album = Album(title="t", artist_id=artist.id, directory="d",
                      track_count=2, duration_seconds=6.0, added_at=1.0)
        session.add(album)
        session.flush()
        # 70 首 mp3 先占 id 序 (被 FLAC 过滤, 但占位让真 FLAC 排到 64 名外)
        for i in range(70):
            session.add(Track(album_id=album.id, title=f"m{i}",
                              file_path=f"d/m{i}.mp3", file_mtime=1.0,
                              file_format="mp3", duration_seconds=9.9))
        session.flush()
        session.add_all([
            Track(album_id=album.id, title="A", file_path="d/a.flac",
                  file_mtime=111.0, file_format="flac", duration_seconds=6.5),
            Track(album_id=album.id, title="B", file_path="d/b.flac",
                  file_mtime=222.0, file_format="flac", duration_seconds=1.1),
        ])
        session.commit()
        ids = [row.id for row in session.query(Track).order_by(Track.id)]
    monkeypatch.setattr(hls_routes, "_HLS_DIR", tmp_path)
    far = ids[-1]                                    # 排最末 (72 名, 旧帽外)
    resp = auth.get(f"/music/api/hls-queue?tracks={','.join(map(str, ids))}"
                    f"&startTrack={far}&startAt=0")
    assert resp.status_code == 200
    assert f"hls/{far}/init.mp4?m=" in resp.text      # 断点曲起头
    assert f"hls/{ids[0]}/init.mp4" not in resp.text  # 队首不再冒头



def _seed_single_track(root: Path) -> int:
    """单曲歌单 (6.5s FLAC) → 曲目号。"""
    from app.music.library_database import (Album, Artist, Track,
                                            session_factory)
    (root / "d").mkdir(parents=True, exist_ok=True)
    (root / "d" / "a.flac").write_bytes(_flac_with_frames(70))
    with session_factory()() as session:
        artist = Artist(name="x", directory="d")
        session.add(artist)
        session.flush()
        album = Album(title="t", artist_id=artist.id, directory="d",
                      track_count=1, duration_seconds=6.5, added_at=1.0)
        session.add(album)
        session.flush()
        session.add(Track(album_id=album.id, title="A", file_path="d/a.flac",
                          file_mtime=111.0, file_format="flac",
                          duration_seconds=6.5))
        session.commit()
        seeded = session.query(Track).first()
        assert seeded is not None
        return seeded.id


def test_hls_lazy_generation(auth, tmp_path, monkeypatch):
    """1.9.5 懒生成: m3u8 零 IO 秒回 (估段, 不碰音频文件 —— 冷歌单点播
    不再同步切 10~25 秒 = 「点播放没反应」), 段文件来取才现切; 段数与
    m3u8 的 segment_count 钉死一致 (对不上 = 列表尾 404 卡住)。"""
    from app.music.webapp import hls_routes

    tid = _seed_single_track(tmp_path / "music-library")
    monkeypatch.setattr(hls_routes, "_HLS_DIR", tmp_path)
    # m3u8 秒回 (生成全在后台/段请求时 — 请求本身零等待)
    import time as _time
    t0 = _time.perf_counter()
    playlist = auth.get(f"/music/api/hls-queue?tracks={tid}&loop=3").text
    assert _time.perf_counter() - t0 < 0.5
    assert f"/music/media/hls/{tid}/init.mp4?m=111" in playlist
    # 1.9.11 自环退役: loop 参数忽略, m3u8 一遍到底 → 单组
    assert playlist.count("#EXT-X-MAP") == 1
    assert "s0.mp4" in playlist and "s1.mp4" in playlist
    assert "s2.mp4" not in playlist
    # 段请求 → 现切 → 200 (缓存被清也照切), 且段数与 m3u8 一致
    import shutil as _shutil
    _shutil.rmtree(tmp_path / "hls-cache", ignore_errors=True)
    seg = auth.get(f"/music/media/hls/{tid}/s1.mp4?m=111")
    assert seg.status_code == 200 and seg.content[4:8] == b"styp"
    meta = json.loads((tmp_path / "hls-cache" / str(tid) / "meta.json")
                      .read_text(encoding="utf-8"))
    assert len(meta["durations"]) == 2      # 与 m3u8 的估段数一致
    # 切完之后: m3u8 用真值 (meta), 不再是均分估计
    playlist2 = auth.get(f"/music/api/hls-queue?tracks={tid}").text
    assert "s1.mp4" in playlist2
