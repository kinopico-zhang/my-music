"""My Music HLS 切片 · fMP4 (CMAF) 盒子 (2026-12-26 技术验证批投产)。

FLAC 帧重封装成 AVFoundation 能吃的 fragmented MP4: init 段 (ftyp+moov,
含 mvex/trex 与 fLaC AudioSampleEntry+dfLa) + 媒体段 (styp+moof+mdat)。
两处关键细节是 ffmpeg 对照修出来的: dfLa 是 full box (version 0, flags
0x80) 而非裸盒; 每段开头要 styp (msdh/msix) —— 少一个 AVFoundation/
FFmpegDemuxer 都直接拒开 (spike 实锤)。
"""
import struct

from .hls_flac import FlacInfo

_MATRIX = struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0,
                      0x40000000)


def _box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", 8 + len(payload)) + kind + payload


def _full_box(kind: bytes, version: int, flags: int,
              payload: bytes) -> bytes:
    return _box(kind, bytes([version]) + flags.to_bytes(3, "big") + payload)


def build_init(info: FlacInfo) -> bytes:
    """init 段: ftyp + moov (mvhd/trak/mdia/minf/stbl + mvex/trex)。"""
    ftyp = _box(b"ftyp", b"iso5" + struct.pack(">I", 0)
                + b"iso5" + b"isom" + b"dash" + b"mp42")
    dfla = _full_box(b"dfLa", 0, 0x80, info.streaminfo_raw)
    audio_entry = (
        b"\x00" * 6 + struct.pack(">H", 1)          # reserved + data_ref
        + struct.pack(">HH", 0, 0) + b"\x00" * 4     # version/rev/vendor
        + struct.pack(">HH", info.channels, 16)      # 声道/样本位
        + struct.pack(">hH", 0, 0)                   # compression/packet
        + struct.pack(">I", info.rate << 16)) + dfla
    stsd = _full_box(b"stsd", 0, 0, struct.pack(">I", 1)
                     + _box(b"fLaC", audio_entry))
    stbl = _box(b"stbl", stsd
                + _full_box(b"stts", 0, 0, struct.pack(">I", 0))
                + _full_box(b"stsc", 0, 0, struct.pack(">I", 0))
                + _full_box(b"stsz", 0, 0, struct.pack(">II", 0, 0))
                + _full_box(b"stco", 0, 0, struct.pack(">I", 0)))
    mdhd = _full_box(b"mdhd", 0, 0,
                     struct.pack(">IIII", 0, 0, info.rate, info.total_samples)
                     + b"\x55\xc4" + b"\x00\x00")
    hdlr = _full_box(b"hdlr", 0, 0, b"\x00" * 4 + b"soun" + b"\x00" * 12
                     + b"SoundHandler\x00")
    minf = _box(b"minf",
                _full_box(b"smhd", 0, 0, struct.pack(">H", 0) + b"\x00\x00")
                + _box(b"dinf", _full_box(b"dref", 0, 0,
                                          struct.pack(">I", 1)
                                          + _full_box(b"url ", 0, 1, b"")))
                + stbl)
    mdia = _box(b"mdia", mdhd + hdlr + minf)
    tkhd = _full_box(b"tkhd", 0, 3,
                     struct.pack(">IIIII", 0, 0, 1, 0, 0)
                     + b"\x00" * 8
                     + struct.pack(">hhhh", 0, 0, 0x0100, 0)
                     + _MATRIX
                     + struct.pack(">II", 0, 0))
    trak = _box(b"trak", tkhd + mdia)
    dur_ms = info.total_samples * 1000 // info.rate
    mvhd = _full_box(b"mvhd", 0, 0,
                     struct.pack(">IIII", 0, 0, 1000, dur_ms)
                     + struct.pack(">IHH", 0x00010000, 0x0100, 0)
                     + b"\x00" * 8 + _MATRIX + b"\x00" * 24
                     + struct.pack(">I", 2))
    trex = _full_box(b"trex", 0, 0, struct.pack(">IIIII", 1, 1, 4096, 0, 0))
    mvex = _box(b"mvex", _full_box(b"mehd", 1, 0,
                                   struct.pack(">Q", info.total_samples))
                + trex)
    return ftyp + _box(b"moov", mvhd + trak + mvex)


def build_fragment(seq: int, base_media_time: int,
                   frames: list[tuple[bytes, int]]) -> bytes:
    """媒体段: styp + moof (mfhd/traf: tfhd+tfdt+trun) + mdat。"""
    mfhd = _full_box(b"mfhd", 0, 0, struct.pack(">I", seq))
    tfhd = _full_box(b"tfhd", 0, 0x020000, struct.pack(">I", 1))
    tfdt = _full_box(b"tfdt", 1, 0, struct.pack(">Q", base_media_time))
    sample_data = b"".join(
        struct.pack(">II", samples, len(data)) for data, samples in frames)
    trun = _full_box(b"trun", 0, 0x000301,
                     struct.pack(">Ii", len(frames), 0) + sample_data)
    moof = _box(b"moof", mfhd + _box(b"traf", tfhd + tfdt + trun))
    # 补 data_offset: 从 moof 头到 mdat body (位置 = moof+traf 前缀定长)
    pos = 8 + 16 + 8 + 16 + 20 + 8 + 4 + 4
    assert moof[pos:pos + 4] == struct.pack(">i", 0), "trun offset 定位错"
    offset = len(moof) + 8
    moof = moof[:pos] + struct.pack(">i", offset) + moof[pos + 4:]
    mdat = _box(b"mdat", b"".join(data for data, _ in frames))
    styp = _box(b"styp", b"msdh" + struct.pack(">I", 0) + b"msdh" + b"msix")
    return styp + moof + mdat
