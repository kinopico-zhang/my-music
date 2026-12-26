"""My Music 的 HLS 队列路由 (2026-12-26 技术验证批投产)。

/m/api/hls-queue: 把页面队列拼成一条 m3u8 (从断点曲吸附起播, 后续
PLAYLIST_AHEAD 首用 EXT-X-DISCONTINUITY 相接) —— iOS 的媒体管线原生
整队连播, 切歌不依赖页面 JS (绕过 iOS 26/27 PWA 页面挂起病: 音频归
AVPlayer, 页面冻着也照切)。/media/hls/{id}/{init,sN}.mp4: 切片按需
生成落盘缓存 (地址带 ?m= 源 mtime, 不可变缓存 + 换字节自动失效)。
非 FLAC 曲目跳过 (切片器只吃 FLAC; 客户端解析列表自会跳过去)。"""
import re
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

_HLS_DIR = PROJECT_DIR / "data"


def _flac_rows(library: Session, ids: list[int]) -> dict[int, Track]:
    if not ids:
        return {}
    rows = library.execute(select(Track).where(Track.id.in_(ids))).scalars()
    return {row.id: row for row in rows
            if row.file_format == "flac"}


@router.get("/hls-queue")
def hls_queue(tracks: str, startTrack: int = 0, startAt: float = 0.0,  # pylint: disable=invalid-name
              loop: int = 0,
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
    entries = _queue_entries(ordered, base, startTrack, startAt)
    if loop and entries:      # 1.9.1 列表自环: 整表重复 3 圈 (≤64 组封顶) —
        entries = entries * 3  # 页面被挂起也够跑数小时, ended 才会来
        entries = entries[:64]
    body = queue_playlist(entries) if entries else _EMPTY_TEXT
    return Response(body, media_type="application/vnd.apple.mpegurl",
                    headers={"Cache-Control": "no-cache"})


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
