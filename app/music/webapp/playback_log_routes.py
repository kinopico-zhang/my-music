"""My Music 播放打断遥测回传路由 (1.8.145): 打断全生命周期流水落盘。

音乐被别的 app 夺走会话 (导航播报/来电/视频) 这条线的排查数据:
打断认出 → 幽灵判定 → 自愈出手 → 医果 → 复活 (带死时长), 一行一事件
追加进 data/playback-doctor.jsonl (2MB 滚动)。谁登录都能报, 事件字段
全部封顶 (见 playback_schemas)。配方照抄 viewport-doctor (1.8.10)。"""
import time
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ... import database
from ...config import PROJECT_DIR
from ...schemas import OkResponse
from ..schemas import PlaybackLogReport
from .common import _require_user
from .telemetry_common import append_jsonl

router = APIRouter(prefix="/api")

def _log_path() -> Path:
    """落盘位置 (函数化: 测试 monkeypatch 到临时目录, 不碰真档)。"""
    return PROJECT_DIR / "data" / "playback-doctor.jsonl"


@router.post("/playback-log", response_model=OkResponse)
def music_playback_log(body: PlaybackLogReport, request: Request,
                       users: Session = Depends(database.get_users_db)) -> OkResponse:
    """客户端回传一批打断事件, 追加进 data/playback-doctor.jsonl。"""
    user = _require_user(request, users)
    append_jsonl(_log_path(), [
        {"recv": round(time.time(), 3), "user": user.uuid[:8], "ua": body.ua,
         **event.model_dump()} for event in body.events])
    return OkResponse(ok=True)
