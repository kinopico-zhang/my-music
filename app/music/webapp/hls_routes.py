"""My Music 的 HLS 队列路由: 队列拼 m3u8 交给 iOS 原生管线连播 (切歌
不依赖页面 JS, 绕过页面挂起病)。/media/hls/{id}/{init,sN}.mp4 切片按需
生成落盘缓存 (?m= mtime 不可变)。非 FLAC 跳过; loop=3 自环 VOD。"""
import re
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import database
from ...config import PROJECT_DIR
from .. import hls_segments
from ..hls_segments import PLAYLIST_AHEAD, QueueEntry, queue_playlist, \
    snap_segment
from ..library_database import Track, get_db, music_directory
from .common import _require_user

router = APIRouter(prefix="/api")
media_router = APIRouter(prefix="/media/hls")

_SEG_NAME = re.compile(r"s\d+\.mp4")
_EMPTY_TEXT = "#EXTM3U\n#EXT-X-ENDLIST\n"
_LIVE_CAP = 120       # 生长型列表组数封顶 (~数小时; 到顶 ENDLIST 收口)
_LIVE_BATCH = 3       # 每次重取同步补几组 (一般已被后台预热)
_LIVE_STATE: dict[str, list[int]] = {}    # 签名 → 已物化曲目号 (只增)
_LIVE_PREGEN: set[str] = set()            # 正在后台预热的签名
_LIVE_LOCK = threading.Lock()

_HLS_DIR = PROJECT_DIR / "data"


def _flac_rows(library: Session, ids: list[int]) -> dict[int, Track]:
    if not ids:
        return {}
    rows = library.execute(select(Track).where(Track.id.in_(ids))).scalars()
    return {row.id: row for row in rows
            if row.file_format == "flac"}


@router.get("/hls-queue")
def hls_queue(tracks: str, startTrack: int = 0, startAt: float = 0.0,  # pylint: disable=invalid-name
              live: int = 0, loop: int = 0,
              request: Request = None,  # type: ignore[assignment]
              users: Session = Depends(database.get_users_db),
              library: Session = Depends(get_db)) -> Response:
    """队列 → m3u8。tracks= 曲目号逗号串 (页面队列序); startTrack =
    断点曲; startAt = 断点秒。坏曲 (文件没了/解析炸) 逐首跳过不断链。"""
    _require_user(request, users)
    ids = _parse_ids(tracks)
    rows = _flac_rows(library, ids)
    ordered = [rows[i] for i in ids if i in rows]
    base = music_directory()
    if not ordered or base is None:
        return _empty_playlist()
    if live:      # 1.9.2 实验位 (休眠): 无 ENDLIST 被 AVPlayer 当直播流,
        # 起播跳直播沿 → ended 重建死循环 (真机「点播放没反应」实锤)
        entries = _live_entries(ordered, base, startTrack, startAt)
        grown_out = len(entries) >= _LIVE_CAP
        body = (queue_playlist(entries, live=not grown_out)
                if entries else _EMPTY_TEXT)
    elif loop:
        entries = _queue_entries(ordered, base, startTrack, startAt)
        entries = (entries * 3)[:64] if entries else entries   # 1.9.3 回 VOD 自环
        body = queue_playlist(entries) if entries else _EMPTY_TEXT
    else:
        entries = _queue_entries(ordered, base, startTrack, startAt)
        body = queue_playlist(entries) if entries else _EMPTY_TEXT
    return Response(body, media_type="application/vnd.apple.mpegurl",
                    headers={"Cache-Control": "no-cache"})


def _try_ensure(row: Track, base: Path) -> list[float] | None:
    """该曲切片就绪 → 段时长表; 失败 None (跳过这首)。"""
    try:
        return hls_segments.ensure_segments(
            _HLS_DIR, row.id, base / row.file_path, row.file_mtime)
    except (OSError, ValueError):
        return None


def _start_index(ordered: list[Track], start_track: int) -> int:
    for idx, row in enumerate(ordered):
        if row.id == start_track:
            return idx
    return 0


def _live_entries(ordered: list[Track], base: Path, start_track: int,
                  start_at: float) -> list[QueueEntry]:
    """生长型 (EVENT) 列表: 每次重取补 _LIVE_BATCH 组, 后台预热一批 —
    AVPlayer 播到已列尾部会自己回来重取 (取列表的是系统播放器不是页
    面!), 页面被挂起也照跑; 签名=队列+断点 (前缀稳定只增); 坏曲跳过。"""
    sig = f"{[r.id for r in ordered]}:{start_track}:{start_at:.1f}"
    with _LIVE_LOCK:
        materialized = _LIVE_STATE.setdefault(sig, [])
        while len(_LIVE_STATE) > 32:      # LRU: 丢最老签名
            oldest = next(iter(_LIVE_STATE))
            if oldest == sig:
                break
            del _LIVE_STATE[oldest]
    start_idx = _start_index(ordered, start_track)
    appended = 0
    failed = 0
    while (appended < _LIVE_BATCH and len(materialized) < _LIVE_CAP
           and failed < 4):
        pos = start_idx + len(materialized) + failed
        row = ordered[pos % len(ordered)]
        if _try_ensure(row, base) is not None:
            materialized.append(row.id)
            appended += 1
        else:
            failed += 1
    _spawn_pregen(sig, ordered, base, start_idx, list(materialized))
    entries: list[QueueEntry] = []
    for offset, tid in enumerate(materialized):
        row = next(r for r in ordered if r.id == tid)
        durations = _try_ensure(row, base) or []
        start_seg = (snap_segment(durations, start_at)
                     if offset == 0 and row.id == start_track else 0)
        entries.append(QueueEntry(row.id, row.file_mtime, durations,
                                  start_seg))
    return entries


def _spawn_pregen(sig: str, ordered: list[Track], base: Path,
                  start_idx: int, materialized: list[int]) -> None:
    """后台预热再往后 _LIVE_BATCH 组 (下次重取秒回)。"""
    if sig in _LIVE_PREGEN or len(materialized) >= _LIVE_CAP:
        return
    _LIVE_PREGEN.add(sig)

    def worker() -> None:
        try:
            for i in range(_LIVE_BATCH):
                row = ordered[(start_idx + len(materialized) + i)
                              % len(ordered)]
                _try_ensure(row, base)
        finally:
            _LIVE_PREGEN.discard(sig)

    threading.Thread(target=worker, daemon=True).start()


def _empty_playlist() -> Response:
    return Response(_EMPTY_TEXT, media_type="application/vnd.apple.mpegurl")


def _parse_ids(tracks: str) -> list[int]:
    """逗号串 → 有序去重曲目号 (封顶 64)。"""
    ids: list[int] = []
    for token in tracks.split(","):
        try:
            value = int(token)
        except ValueError:
            continue
        if value > 0 and value not in ids:
            ids.append(value)
    return ids[:64]


def _queue_entries(ordered: list[Track], base: Path,
                   start_track: int, start_at: float) -> list[QueueEntry]:
    """从断点曲起 PLAYLIST_AHEAD 首的切片条目 (坏曲逐首跳过)。"""
    start_idx = 0
    if start_track:
        for idx, row in enumerate(ordered):
            if row.id == start_track:
                start_idx = idx
                break
    entries: list[QueueEntry] = []
    for row in ordered[start_idx:start_idx + PLAYLIST_AHEAD]:
        try:
            durations = hls_segments.ensure_segments(
                _HLS_DIR, row.id, base / row.file_path, row.file_mtime)
        except (OSError, ValueError):
            continue
        start_seg = (snap_segment(durations, start_at)
                     if row.id == start_track else 0)
        entries.append(QueueEntry(row.id, row.file_mtime, durations,
                                  start_seg))
    return entries


@media_router.get("/{track_id}/{name}")
def hls_media(track_id: int, name: str,
              request: Request = None,  # type: ignore[assignment]
              users: Session = Depends(database.get_users_db)) -> Response:
    """切片/init 文件 (缓存生成于 hls-queue 请求; ?m= mtime 定版本)。"""
    _require_user(request, users)
    if name != "init.mp4" and not _SEG_NAME.fullmatch(name):
        return Response("bad name", status_code=404)
    path = hls_segments.cache_dir(_HLS_DIR, track_id) / name
    if not path.is_file():
        return Response("not generated", status_code=404)
    return FileResponse(path, media_type="audio/mp4",
                        headers={"Cache-Control":
                                 "public, max-age=31536000, immutable"})
