"""My Music 播放打断遥测回传路由 (1.8.145): 打断全生命周期流水落盘 +
死亡报告 (1.8.156, 纯观测零修复): 回前台时把死时完整现场 (音频元素每
字段/缓冲时轴/自救各旗/垫片/网络) 大 payload 落 data/death-reports.jsonl
—— 事件打点的 80 字符装不下, 冻结≠销毁 (内存变量跨冻结存活, 醒来读
到的就是死时状态)。谁登录都能报, 快照体积封顶 4KB。"""
import json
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


def _reports_path() -> Path:
    """死亡报告落盘 (函数化: 测试 monkeypatch, 同 _log_path 配方)。"""
    return PROJECT_DIR / "data" / "death-reports.jsonl"


@router.post("/death-report")
def music_death_report(body: dict[str, object], request: Request,
                       users: Session = Depends(database.get_users_db)
                       ) -> OkResponse:
    """回前台时的死亡现场快照, 追加进 data/death-reports.jsonl (封顶 4KB)。"""
    user = _require_user(request, users)
    snapshot = json.dumps(body, ensure_ascii=False, default=str)
    if len(snapshot) > 4096:
        snapshot = snapshot[:4096]
    append_jsonl(_reports_path(), [{
        "recv": round(time.time(), 3), "user": user.uuid[:8], "report": body}])
    return OkResponse(ok=True)
