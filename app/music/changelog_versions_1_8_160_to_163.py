"""1.8 系列归档段: 1.8.163~160 (从活跃文件分家, 条目一字未动)。"""
from typing import Final

from ..schemas import ChangelogItem, ChangelogVersion

VERSIONS_1_8_160_TO_163: Final[list[ChangelogVersion]] = [
    ChangelogVersion(version="1.8.163", date="2026-12-23", items=[
    ChangelogItem(kind="改进", text="按你的思路重做了连播的数据底盘: 整"
                                   "个播放列表当成一条大音频 —— 提前把「"
                                   "未来一分钟」的歌全部拉到手机本地, 正在"
                                   "播的这首也边播边存; 从此换歌永远读本"
                                   "地, 不再现场等网络, 换歌空窗和卡死从"
                                   "根上没有发生的条件; 播放零件报错连续"
                                   "两次也直接整个换新, 修复链再无断点"),
]),
    ChangelogVersion(version="1.8.162", date="2026-12-23", items=[
    ChangelogItem(kind="修复", text="修了歌停了以后怎么都不动 (不切歌"
                                   "也不恢复): 播放零件偶发进入坏死态"
                                   "(系统内部报错, 一切恢复手段调用它都"
                                   "被弹回), 自动修复链当场断成两截 —"
                                   "— 现在识别出这种坏死就整个换新零件"
                                   "(播放进度原样接上), 修复链不再被卡"
                                   "断"),
]),
    ChangelogVersion(version="1.8.161", date="2026-12-23", items=[
    ChangelogItem(kind="修复", text="修了换歌瞬间卡死半分钟: 手机网络差"
                                   "的时候 (这轮连播里断过流的), 换歌前"
                                   "留的建流时间不够用, 新歌接不上就把整"
                                   "个应用拖死 —— 现在这类网络差的会话"
                                   "自动把预留时间翻倍, 宁可多等两秒不让"
                                   "它死"),
]),
    ChangelogVersion(version="1.8.160", date="2026-12-23", items=[
    ChangelogItem(kind="修复", text="修了歌没放完就跳下一首: 换歌定时器"
                                   "信了会撒谎的时长 (系统报的比实际短一"
                                   "大截, 以为快放完了提前切) —— 现在只信"
                                   "曲库里这首的真实时长; 播完判定也改读"
                                   "最后一刻的实际进度, 不再被换歌瞬间清"
                                   "零的读数骗到"),
]),
]
