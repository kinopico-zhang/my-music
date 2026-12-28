"""My Music HLS 切片 · FLAC 解析 (2026-12-26 技术验证批投产)。

HLS 队列的原料: STREAMINFO (采样率/声道/位深/总采样) + 帧边界表。FLAC
帧长不在帧头里 —— 帧尾 = 下一个 CRC8 验证过的帧头; 同步字在音频数据里
偶有假阳性, CRC8 校验足以甄别 (整帧另有 CRC16, 切片不需要)。纯 Python
无新依赖 (NAS 无 ffmpeg), 重封装的盒子在 hls_mp4。
"""
import functools
from dataclasses import dataclass
from pathlib import Path

BLOCKSIZE_CODE = {1: 192, 2: 576, 3: 1152, 4: 2304, 5: 4608, 8: 256, 9: 512,
                  10: 1024, 11: 2048, 12: 4096, 13: 8192, 14: 16384, 15: 32768}


@dataclass(frozen=True)
class FlacInfo:
    """STREAMINFO 摘要 (streaminfo_raw 含 4 字节块头, 供 dfLa 原样用)。"""

    streaminfo_raw: bytes   # 完整 STREAMINFO 块 (含 4 字节块头, dfLa 原样塞)
    rate: int               # 采样率
    channels: int           # 声道数
    bps: int                # 位深
    total_samples: int      # 总采样数
    total_frames: int       # 帧数 (scan 后回填)


def _crc8(data: bytes) -> int:
    """FLAC CRC-8 (poly 0x07, init 0)。"""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def parse_streaminfo(data: bytes) -> FlacInfo:
    """fLaC 头 → STREAMINFO (字节偏移: [10:12] 采样率高 12 位 ... 见下)。"""
    if data[:4] != b"fLaC":
        raise ValueError("not flac")
    i = 4
    while i < len(data):
        header = data[i]
        last = header & 0x80
        btype = header & 0x7F
        length = int.from_bytes(data[i + 1:i + 4], "big")
        if btype == 0:
            si = data[i + 4:i + 4 + length]
            # bits: 80-99 采样率 | 100-102 声道 | 103-107 位深-1 | 108-143 总数
            rate = (si[10] << 12) | (si[11] << 4) | (si[12] >> 4)
            channels = ((si[12] >> 1) & 0x7) + 1
            bps = (((si[12] & 1) << 4) | (si[13] >> 4)) + 1
            total = ((si[13] & 0xF) << 32) | int.from_bytes(si[14:18], "big")
            raw = bytes([header]) + data[i + 1:i + 4 + length]
            return FlacInfo(raw, rate, channels, bps, total, 0)
        i += 4 + length
        if last:
            break
    raise ValueError("no streaminfo")


_UTF8_BOUNDS = (0x80, 0xE0, 0xF0, 0xF8, 0xFC, 0xFE)


def _utf8_len(first: int) -> int:
    """UTF-8 帧号/采样号长度: 首字节前导 1 的个数 (0xFF 无效)。"""
    for length, bound in enumerate(_UTF8_BOUNDS, start=1):
        if first < bound:
            return length
    return 7 if first == 0xFE else 0


def _parse_frame_header(data: bytes, pos: int) -> tuple[int, int] | None:
    """帧头 + CRC8 验证 → (头长, 帧内采样数) 或 None (假同步/截尾)。"""
    try:
        if data[pos] != 0xFF or (data[pos + 1] & 0xFE) != 0xF8:
            return None
        j = pos + 2
        bs_code = data[j] >> 4
        sr_code = data[j] & 0xF
        j += 2                       # 块/率字节 + 声道/位深字节
        nlen = _utf8_len(data[j])    # 帧号/采样号 UTF-8 长度
        if nlen == 0:
            return None
        j += nlen
        if bs_code == 6:
            samples: int = data[j] + 1
            j += 1
        elif bs_code == 7:
            samples = int.from_bytes(data[j:j + 2], "big") + 1
            j += 2
        else:
            fallback = BLOCKSIZE_CODE.get(bs_code)
            samples = fallback if fallback else -1
        if sr_code in (12, 13, 14):
            j += 2
        j += 1                       # CRC8
        if (samples > 0 and j <= len(data)
                and _crc8(data[pos:j - 1]) == data[j - 1]):
            return (j - pos, samples)
        return None
    except IndexError:
        return None


_CRC16_TABLE = tuple(
    # 查表 CRC-16 (poly 0x8005, init 0): NAS 实测比逐位快 7.6 倍 —— 42MB
    # 的 VIVA 整帧校验从 73s 降到 ~10s, 懒生成撞慢扫描 = 边界饿死就靠它
    functools.reduce(lambda c, _: ((c << 1) ^ 0x8005) & 0xFFFF
                     if c & 0x8000 else (c << 1) & 0xFFFF, range(8), n << 8)
    for n in range(256))


def _crc16(data: bytes) -> int:
    """FLAC 帧 CRC-16 (poly 0x8005, init 0): 帧尾 2 字节就是它。"""
    crc = 0
    table = _CRC16_TABLE
    for byte in data:
        crc = ((crc << 8) & 0xFFFF) ^ table[((crc >> 8) ^ byte) & 0xFF]
    return crc


def scan_frames(data: bytes) -> list[tuple[int, int]]:
    """全部帧起点 [(字节偏移, 帧内采样数)]。

    帧尾 = 下一帧头。两道校验: 帧头 CRC8 (假同步粗筛) + **整帧 CRC16**
    (帧尾 2 字节自带 — 1.9.5c 真凶: 只靠 CRC8 时音频数据里的天然同步
    字样有 1/256 撞过率, ~100MB 的歌单劈出 13 处假帧, 坏字节进切片 =
    AVPlayer 撞上就地趴窝 (真机两连卡死 + ffmpeg 裁判实锤)。候选边界
    逐对验 CRC16: 不过 = 假同步, 跳过; 过 = 真帧界。文件尾当最后一
    个候选 (FLAC 文件恰好收在末帧的 CRC16 上)。"""
    candidates: list[tuple[int, int]] = []
    n = len(data)
    # find 跳步找 0xFF (C 速): 逐字节 if 的 42M 次 Python 迭代也是大头
    i = data.find(0xFF, 0, n - 4)
    while i >= 0:
        parsed = _parse_frame_header(data, i)
        if parsed:
            candidates.append((i, parsed[1]))
            i += parsed[0] if parsed[0] > 0 else 1
        else:
            i += 1
        i = data.find(0xFF, i, n - 4)
    if not candidates:
        return []
    frames: list[tuple[int, int]] = []
    by_pos = dict(candidates)
    last = candidates[0]
    finished = False
    for boundary in [c[0] for c in candidates[1:]] + [n]:
        seg = data[last[0]:boundary]
        if (len(seg) >= 4
                and _crc16(seg[:-2]) == int.from_bytes(seg[-2:], "big")):
            frames.append(last)
            if boundary < n:
                last = (boundary, by_pos[boundary])
            else:
                finished = True
        # CRC16 不过 = boundary 是假同步: 跳过 (last 不动, 帧继续延伸)
    if not finished:
        frames.append(last)   # 尾帧兜底 (文件尾正常时已在循环里验证)
    return frames


def read_track(path: Path) -> tuple[FlacInfo, bytes, list[tuple[int, int]]]:
    """读文件 → (信息, 全字节, 帧表)。"""
    data = path.read_bytes()
    info = parse_streaminfo(data)
    frames = scan_frames(data)
    if not frames:
        raise ValueError(f"{path.name}: no frames")
    return FlacInfo(info.streaminfo_raw, info.rate, info.channels, info.bps,
                    info.total_samples, len(frames)), data, frames
