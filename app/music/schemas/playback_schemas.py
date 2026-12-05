"""播放打断遥测的回传请求体 (POST /api/playback-log, 1.8.145)。

音乐播放在 iOS 上被别的 app (导航播报/来电/视频) 夺走会话后的全生命周期
打点: 打断认出 / 幽灵判定 / 自愈出手 / 医果 / 复活 (带死了多久)。谁登录
都能报, 字段全部封顶 —— 灌水灌不爆 (见 Field 上限)。落盘一行一事件
(data/playback-doctor.jsonl, 2MB 滚动), 下次「播着播着断了」读文件就是
完整因果链, 不用再考古服务日志。"""
from pydantic import BaseModel, Field


class PlaybackEvent(BaseModel):
    """遥测里的一行: 事件名 + 当刻的播放现场。"""

    t: float = Field(ge=0)                # 客户端时间戳 (ms)
    line: str = Field(max_length=24)      # 事件名 (interrupt/ghost-heal/heal-ok/resume…)
    track_id: int = Field(default=0, ge=0)
    pos: float = Field(default=-1, ge=-1)  # 当刻进度 (秒); 未知 -1
    detail: str = Field(default="", max_length=80)


class PlaybackLogReport(BaseModel):
    """一次上报: 上报端 UA + 事件 (打断全生命周期事件稀疏, 单发即可)。"""

    ua: str = Field(default="", max_length=300)
    events: list[PlaybackEvent] = Field(max_length=8)
