"""My Music 的 HLS 队列路由: 队列拼 m3u8 交给 iOS 原生管线连播 (切歌
不依赖页面 JS, 绕过页面挂起病)。/media/hls/{id}/{init,sN}.mp4 切片按需
生成落盘缓存 (?m= mtime 不可变)。非 FLAC 跳过; loop=3 自环 VOD。"""
import json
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
from ..hls_segments import (PLAYLIST_AHEAD, QueueEntry, durations_for,
                           queue_playlist, snap_segment)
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
              loop: int = 0, _r: int = 0,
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
    # 1.9.11 自环退役: m3u8 一遍到底 (循环全靠 ended→重建链; 队尾自环
    # = 最后一首连播三遍才换歌, 真机被当「单曲循环卡死」实报)。loop 参数
    # 忽略 (旧壳还发着, 兼容)
    _ = loop
    entries = _queue_entries(ordered, startTrack, startAt)
    _kick_slice(entries[:PLAYLIST_AHEAD], ordered, base)   # 1.9.7 全队列预热
    body = queue_playlist(entries, render=_r) if entries \
        else _EMPTY_TEXT   # _r 回声: 客户端每次重建必新 URL
    # 1.9.12 可缓存: URL 带 _r 每次全新, 同 URL 内容确定 — 30s 窗口内
    # AVPlayer 的二次取列表 (以及末曲预热的复用) 走缓存, 息屏冷启动少拉一程
    return Response(body, media_type="application/vnd.apple.mpegurl",
                    headers={"Cache-Control": "max-age=30"})


def _empty_playlist() -> Response:
    return Response(_EMPTY_TEXT, media_type="application/vnd.apple.mpegurl")


def _parse_ids(tracks: str) -> list[int]:
    """逗号串 → 有序去重曲目号。封顶 1000 (2027-01-01 大队列修: 旧 64
    上限把断点曲截丢 — 客户端全库队列 560 首, startTrack 落在 64 名外,
    清单从队首起头 ≠ 断点曲 → 客户端弃 HLS 走老路, ended 重建链全瘫 =
    「只播放一首就停」实锤; 上限只防荒谬 URL, m3u8 本身仍只拼
    PLAYLIST_AHEAD 首, 放大零代价)。"""
    ids: list[int] = []
    for token in tracks.split(","):
        try:
            value = int(token)
        except ValueError:
            continue
        if value > 0 and value not in ids:
            ids.append(value)
    return ids[:1000]


def _queue_entries(ordered: list[Track],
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
        # 1.9.5 懒生成: m3u8 零 IO (估段/已切真值查表), 段文件等播放器
        # 来取才现切 —— 冷歌单点播秒回 (不再同步切 10~25 秒卡死按钮)
        durations = durations_for(_HLS_DIR, row.id, row.file_mtime,
                                  row.duration_seconds,
                                  row.sample_rate or 44100)
        start_seg = (snap_segment(durations, start_at)
                     if row.id == start_track else 0)
        entries.append(QueueEntry(row.id, row.file_mtime, durations,
                                  start_seg))
    return entries


def _kick_slice(entries: list[QueueEntry], ordered: list[Track],
                base: Path | None) -> None:
    """m3u8 已回 —— 后台把整条队列 (≤20 首, 1.9.7 从头两首扩全量:
    播放器追到边界时多半已切好; 过期/换代缓存也在这里重烤) 切到位。
    ensure_segments 自带新鲜检查 (新鲜秒回) 与同曲锁 (不双烤)。"""
    if base is None:
        return
    rows = {row.id: row for row in ordered}

    def worker() -> None:
        for entry in entries:
            row = rows.get(entry.tid)
            if row is None:
                continue
            try:
                hls_segments.ensure_segments(_HLS_DIR, entry.tid,
                                             base / row.file_path,
                                             row.file_mtime,
                                             row.duration_seconds,
                                             row.sample_rate or 44100)
            except (OSError, ValueError):
                return

    threading.Thread(target=worker, daemon=True).start()


@media_router.get("/{track_id}/{name}")
def hls_media(track_id: int, name: str,
              request: Request = None,  # type: ignore[assignment]
              users: Session = Depends(database.get_users_db),
              library: Session = Depends(get_db)) -> Response:
    """切片/init 文件 (?m= mtime 定版本)。1.9.5 懒生成: 文件还没有就
    现场切这首 (播放器来取时才切 —— 它本就有几个 targetduration 的缓冲
    余量, 一两秒生成无感), 切不了 404。1.9.7 直发闸门: 文件在也先验
    新鲜 (换代/源 mtime 变了照发旧字节 = 修了等于没修)。"""
    _require_user(request, users)
    if name != "init.mp4" and not _SEG_NAME.fullmatch(name):
        return Response("bad name", status_code=404)
    path = hls_segments.cache_dir(_HLS_DIR, track_id) / name
    row = library.get(Track, track_id)
    base = music_directory()
    fresh = (row is not None
             and hls_segments.is_fresh(_HLS_DIR, track_id, row.file_mtime))
    if not path.is_file() or not fresh:
        if row is None or base is None or row.file_format != "flac":
            return Response("not generatable", status_code=404)
        try:
            hls_segments.ensure_segments(_HLS_DIR, track_id,
                                         base / row.file_path,
                                         row.file_mtime,
                                         row.duration_seconds,
                                         row.sample_rate or 44100)
        except (OSError, ValueError):
            return Response("slice failed", status_code=404)
        if not path.is_file():
            # 404 兜底: 库时长与帧数的残余 ±1 (估段在段边界) — 回最后
            # 一段 (播一小截尾巴然后前进), 不让 AVPlayer 撞 404 全停
            try:
                meta = json.loads((path.parent / "meta.json")
                                  .read_text(encoding="utf-8"))
                last_idx = len(meta["durations"]) - 1
                last = path.parent / f"s{last_idx}.mp4"
                if last.is_file():
                    return FileResponse(last, media_type="audio/mp4",
                                        headers={"Cache-Control":
                                                 "public, max-age=31536000,"
                                                 " immutable"})
            except (OSError, ValueError, KeyError):
                pass
            return Response("missing segment", status_code=404)
    return FileResponse(path, media_type="audio/mp4",
                        headers={"Cache-Control":
                                 "public, max-age=31536000, immutable"})
