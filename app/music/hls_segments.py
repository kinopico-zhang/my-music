"""My Music HLS 切片 · 曲目切片生成与缓存 (2026-12-26 技术验证批投产)。

每首 FLAC 生成: init.mp4 + s{n}.mp4 (~6s 一段) + meta.json (段时长表)。
落盘 data/hls-cache/{track_id}/, 原子写防半成品; 段地址带 ?m={mtime}。
队列播放列表把多首曲用 EXT-X-DISCONTINUITY 拼成一条系统原生连播的流
(切歌发生在媒体管线, 页面被挂起也照切 —— 绕过 iOS 26/27 PWA 挂起病)。
"""
import json
import math
import threading
from typing import Any
from dataclasses import dataclass
from pathlib import Path

from .hls_flac import FlacInfo, read_track
from .hls_mp4 import build_fragment, build_init

SEG_SEC = 6.0
_SCANNER_GEN = 2   # 1.9.5c CRC16 扫描换代: 老切片有假帧劈坏的字节, 全部重切
PLAYLIST_AHEAD = 20          # 队列列表一次拼多少首 (1.9.1: 10→20, 挂起的页面跑完列表就静音)
TARGET_DURATION = 10


def cache_dir(base: Path, track_id: int) -> Path:
    """该曲的切片缓存目录。"""
    return base / "hls-cache" / str(track_id)


def frames_per_segment(rate: int) -> int:
    """切片器一段装多少帧 (≥6s 的最少帧数 — 44100Hz 是 65 帧=6.037s)。"""
    return max(1, math.ceil(rate * SEG_SEC / 4096))


def segment_count(db_duration: float, rate: int = 44100) -> int:
    """m3u8 与切片器共用的段数口径 (段数必须两头一致, 否则列表尾 404 —
    真机实锤: VIVA 库长 331.4s, 估 56 段切出 55 段, 播放器撞 404 全停)。
    用和切片器同一套帧数学 (库长×采样率→帧数→每段帧数), 别拿秒除 6。"""
    frames = max(1, round(max(db_duration, 1.0) * rate / 4096))
    return max(1, math.ceil(frames / frames_per_segment(rate)))


def _load_fresh_meta(base: Path, track_id: int,
                     mtime: float) -> dict[str, Any] | None:
    """新鲜 meta 或 None (mtime 失配/换代/没有都算不新鲜)。"""
    try:
        meta: dict[str, Any] = json.loads(
            (cache_dir(base, track_id) / "meta.json").read_text(encoding="utf-8"))
        if (abs(meta.get("mtime", -1) - mtime) < 0.5
                and meta.get("gen") == _SCANNER_GEN):
            return meta
    except (OSError, ValueError, KeyError):
        pass
    return None


def is_fresh(base: Path, track_id: int, mtime: float) -> bool:
    """缓存直发闸门: 文件在 ≠ 能发 —— 照发旧毒段 = 修了等于没修。"""
    return _load_fresh_meta(base, track_id, mtime) is not None


def durations_for(base: Path, track_id: int, mtime: float,
                  db_duration: float, rate: int = 44100) -> list[float]:
    """m3u8 的段时长表: 已切片用真值 (meta), 没切按帧数学估 (同口径)
    —— 列表秒回 (1.9.5 懒生成; 1.9.5b 段数承诺精确到帧)。"""
    meta = _load_fresh_meta(base, track_id, mtime)
    if meta is not None:
        return [float(x) for x in meta["durations"]]
    # 估段与切片器同一套帧数学 (段长=真实帧段长, 尾段吃余数) — 段数
    # 承诺必须逐段对上, 撞 404 会全停 (真机 VIVA 56 vs 55 实锤)
    count = segment_count(db_duration, rate)
    each = frames_per_segment(rate) * 4096 / rate
    tail = max(db_duration, 1.0) - each * (count - 1)
    return [each] * (count - 1) + [max(tail, 0.1)]


def ensure_segments(base: Path, track_id: int, src: Path,
                    mtime: float, db_duration: float = 0.0,
                    rate: int = 44100) -> list[float]:
    """段时长表 (秒); 缓存新鲜直接回, 过期/没有就现生成落盘 (同曲锁
    防双烤)。失败抛异常 (调用方跳过这首, 不炸整条队列)。"""
    with _track_lock(track_id):
        return _ensure_segments_locked(base, track_id, src,
                                       mtime, db_duration, rate)


_GEN_LOCKS: dict[int, threading.Lock] = {}
_GEN_LOCKS_GUARD = threading.Lock()


def _track_lock(track_id: int) -> threading.Lock:
    """同曲互斥: 预热线程与段请求不双烤一炉; 后来者等锁, 醒来多半已命中。"""
    with _GEN_LOCKS_GUARD:
        return _GEN_LOCKS.setdefault(track_id, threading.Lock())


def _ensure_segments_locked(base: Path, track_id: int, src: Path,
                            mtime: float, db_duration: float = 0.0,
                            rate: int = 44100) -> list[float]:
    cdir = cache_dir(base, track_id)
    meta_path = cdir / "meta.json"
    meta = _load_fresh_meta(base, track_id, mtime)
    if meta is not None:
        return [float(x) for x in meta["durations"]]
    info, data, frames = read_track(src)
    if info.rate <= 0:
        raise ValueError(f"#{track_id}: bad rate")
    cdir.mkdir(parents=True, exist_ok=True)
    want = segment_count(db_duration, rate) if db_duration > 0 else None
    durations, seg_idx = _write_segments(cdir, info, data, frames, want)
    _atomic_write(cdir / "init.mp4", build_init(info))
    meta_path.write_text(
        json.dumps({"mtime": mtime, "durations": durations,
                    "rate": info.rate, "gen": _SCANNER_GEN}), encoding="utf-8")
    # 多余的旧段 (源变短了) 清掉
    for idx in range(seg_idx, seg_idx + 200):
        stale = cdir / f"s{idx}.mp4"
        if not stale.exists():
            break
        stale.unlink()
    return durations


def _write_segments(cdir: Path, info: FlacInfo, data: bytes,
                    frames: list[tuple[int, int]], want: int | None = None
                    ) -> tuple[list[float], int]:
    """帧表 → 落盘 → (段时长表, 段数)。want = m3u8 承诺的段数
    (segment_count 同口径): 第 want 段只收尾一次 (吃掉全部剩余帧 —
    逐帧收会碎成 0.09s 的渣段); 帧比承诺多 → 照常多切 (不列进 m3u8,
    无害), 帧比承诺少 → 少切 (库时长来自 STREAMINFO, 实测不发生)。"""
    durations: list[float] = []
    samples_so_far = 0
    seg_frames: list[tuple[bytes, int]] = []
    seg_samples = 0
    seg_idx = 0
    for k, (start, samples) in enumerate(frames):
        end = frames[k + 1][0] if k + 1 < len(frames) else len(data)
        seg_frames.append((data[start:end], samples))
        seg_samples += samples
        samples_so_far += samples
        is_last_promise = want is not None and seg_idx == want - 1
        if (k == len(frames) - 1
                or (not is_last_promise
                    and seg_samples >= info.rate * SEG_SEC)):
            _atomic_write(cdir / f"s{seg_idx}.mp4", build_fragment(
                seg_idx + 1, samples_so_far - seg_samples, seg_frames))
            durations.append(seg_samples / info.rate)
            seg_idx += 1
            seg_frames = []
            seg_samples = 0
    return durations, seg_idx


def _atomic_write(path: Path, payload: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)


@dataclass(frozen=True)
class QueueEntry:
    """m3u8 里一首曲的条目: start_seg = 首曲断点吸附的起播段。"""

    tid: int
    mtime: float
    durations: list[float]
    start_seg: int = 0


def queue_playlist(entries: list[QueueEntry], live: bool = False) -> str:
    """拼队列 m3u8 (多曲 EXT-X-DISCONTINUITY 相接)。段地址带 ?m= 源
    mtime: 不可变缓存 + 源文件换字节自动失效。live=True 生长型 (EVENT,
    不带 ENDLIST): AVPlayer 播到列表尾前自己回来重取, 服务端每次多长
    几首 —— 取列表的是系统播放器不是页面, 页面被挂起也照跑 (1.9.2)。"""
    lines = ["#EXTM3U", "#EXT-X-VERSION:7",
             f"#EXT-X-TARGETDURATION:{TARGET_DURATION}",
             "#EXT-X-PLAYLIST-TYPE:EVENT" if live
             else "#EXT-X-PLAYLIST-TYPE:VOD"]
    for idx, entry in enumerate(entries):
        if idx > 0:
            lines.append("#EXT-X-DISCONTINUITY")
        lines.append(f'#EXT-X-MAP:URI="/music/media/hls/{entry.tid}/init.mp4'
                     f'?m={entry.mtime:.0f}"')
        for seg in range(entry.start_seg, len(entry.durations)):
            lines.append(f"#EXTINF:{entry.durations[seg]:.3f},")
            lines.append(f'/music/media/hls/{entry.tid}/s{seg}.mp4'
                         f'?m={entry.mtime:.0f}')
    if not live:
        lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


def snap_segment(durations: list[float], position: float) -> int:
    """断点 → 起播段下标 (整段吸附, 最多回退 SEG_SEC 秒)。"""
    acc = 0.0
    for idx, dur in enumerate(durations):
        if acc + dur > position:
            return idx
        acc += dur
    return len(durations) - 1
