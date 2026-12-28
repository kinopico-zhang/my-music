"""My Music HLS 帧扫描测试: CRC8/CRC16 两道校验、假同步拒绝
(1.9.5c 真凶 — 老扫描器劈帧进切片, AVPlayer 撞上趴窝)。"""
from app.music.hls_flac import _crc16, parse_streaminfo, scan_frames
from app.music.hls_segments import QueueEntry, queue_playlist, snap_segment
from tests.music_audio_seed import _flac_bytes
from tests.test_music_hls import _flac_with_frames, _frame


def test_flac_parse_and_scan():
    data = _flac_with_frames(20)
    info = parse_streaminfo(data)
    assert (info.rate, info.channels, info.bps) == (44100, 2, 16)
    assert info.streaminfo_raw[0] & 0x7F == 0            # STREAMINFO 块头在
    frames = scan_frames(data)
    assert len(frames) == 20
    assert all(samples == 4096 for _, samples in frames)


def test_scan_rejects_false_sync():
    """1.9.5c: 音频体里的假同步 (CRC8 撞得过) 必须被整帧 CRC16 拒掉 —
    老扫描器会当帧界把帧劈开, 坏字节进切片 = AVPlayer 撞上趴窝
    (真机两连卡死 + ffmpeg 裁判 13 处解码错实锤)。"""
    frames_bytes = [_frame(i, fake_sync=i == 5) for i in range(10)]
    data = _flac_bytes(None) + b"".join(frames_bytes)
    frames = scan_frames(data)
    assert len(frames) == 10          # 假同步没劈开任何帧
    base = len(_flac_bytes(None)) + sum(len(f) for f in frames_bytes[:5])
    assert frames[5][0] == base           # 第 6 帧的起点不受影响
    # 音频体里的 0xFF 没造出第 21 帧: CRC8 把关 (扫出恰 20)


def test_queue_playlist_and_snap():
    text = queue_playlist([QueueEntry(5005, 100.0, [3.0, 3.0]),
                           QueueEntry(5008, 200.0, [4.0, 4.0], 1)])
    assert text.count("#EXT-X-MAP") == 2
    assert "#EXT-X-DISCONTINUITY" in text
    assert "/music/media/hls/5005/init.mp4?m=100" in text
    assert "init.mp4?m=100&r=0" in text and "s1.mp4?m=200&r=1" in text
    assert "/music/media/hls/5008/s1.mp4?m=200" in text
    assert "hls/5008/s0.mp4" not in text          # 断点吸附跳过 s0
    assert text.strip().endswith("#EXT-X-ENDLIST")
    assert snap_segment([3.0, 4.0], 0.5) == 0
    assert snap_segment([3.0, 4.0], 3.5) == 1
    assert snap_segment([3.0, 4.0], 99.0) == 1


def test_crc16_known_vector():
    """查表 CRC-16 (poly 0x8005, init 0) 对标准检验值 — 提速不能改语义。"""
    assert _crc16(b"123456789") == 0xFEE8
    # 与帧构造器 (逐位参考实现) 逐字节等价
    assert _crc16(b"\x5a" * 300) == _reference_crc16(b"\x5a" * 300)


def _reference_crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x8005) & 0xFFFF if crc & 0x8000 \
                else (crc << 1) & 0xFFFF
    return crc
