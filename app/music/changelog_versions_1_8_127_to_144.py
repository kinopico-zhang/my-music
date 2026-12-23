"""1.8 系列归档段: 1.8.144~127 (从活跃文件分家, 条目一字未动,
条目规矩见活跃文件头注)。"""
from typing import Final

from ..schemas import ChangelogItem, ChangelogVersion

VERSIONS_1_8_127_TO_144: Final[list[ChangelogVersion]] = [
    ChangelogVersion(version="1.8.144", date="2026-11-02", items=[
    ChangelogItem(kind="修复", text="修了锁屏或切去别的应用听歌时进度"
                                   "不跟着走 —— 一杀掉应用重开就回到刚"
                                   "开播的位置; 现在进度跟着声音本身走,"
                                   "怎么听重启都停在实际听到的地方。"),
]),
    ChangelogVersion(version="1.8.143", date="2026-11-02", items=[
    ChangelogItem(kind="修复", text="修了重启应用后播放现场回不来 —— 进度"
                                   "和播放按钮全部消失, 一直以为是浏览器清"
                                   "了数据, 其实档一直在, 只是恢复那条路"
                                   "自己断了; 现在重启就接着上次的位置放。"),
]),
    ChangelogVersion(version="1.8.142", date="2026-11-02", items=[
    ChangelogItem(kind="新增", text="播放进度改存在服务端 —— 手机浏览器会随"
                                   "时清掉本地数据, 以前清一次进度就丢一次; "
                                   "现在换设备登录、清了缓存, 打开都从上次"
                                   "听到的位置接着放。"),
    ChangelogItem(kind="修复", text="修了播放排行的计数口径 —— 单曲循环听一"
                                   "整天只记一次, 现在每完整听一遍都算一次, "
                                   "排行和真实收听终于对得上。"),
]),
    ChangelogVersion(version="1.8.141", date="2026-10-26", items=[
    ChangelogItem(kind="新增", text="画中画小窗改方形跟唱版 —— 上半屏歌词"
                                   "跟着唱滚动点亮, 原来的封面和按键条沉到"
                                   "窗底; 切去别的应用干活, 词浮在手边。"),
    ChangelogItem(kind="修复", text="修了歌词跟唱滚动偶发的空转耗电 —— 部分"
                                   "手机和浏览器缩放下, 滚到行位的最后几像素"
                                   "永远挪不到位, 每次换行动画都停不下来一直"
                                   "在转; 现在收尾每帧至少挪一像素, 必能停稳。"),
]),
    ChangelogVersion(version="1.8.140", date="2026-10-11", items=[
    ChangelogItem(kind="修复", text="特斯拉车机的音乐控制界面能显示当前歌曲"
                                   "的封面了, 不再只是浏览器的图标。"),
    ChangelogItem(kind="修复", text="特斯拉车机的浏览器里切歌, 列表不再自己"
                                   "上下跳动。"),
]),
    ChangelogVersion(version="1.8.133", date="2026-10-04", items=[
    ChangelogItem(kind="新增", text="播放页的 ⋯ 菜单多了「调整歌词」—— 弹出"
                                   "的面板盖在歌词页上, 歌照常放着: 搜一下"
                                   "换个词 (网易云/QQ/LRCLIB 三家候选点一下"
                                   "就换上), 词快了慢了还能 ±0.5 秒微调, 点"
                                   "一下当场见效。"),
]),
    ChangelogVersion(version="1.8.132", date="2026-10-03", items=[
    ChangelogItem(kind="修复", text="手机上更新日志页的禁缩放其实没装上 ——"
                                   " 负责的共享脚本此前在服务器上缺席过"
                                   " (地址 404), 浏览器把「不存在」当成了"
                                   " 可长期缓存的结果, 补上文件也不再来取;"
                                   " 换了新版本号的地址后手机重新拿到, 恢复"
                                   " 正常。"),
    ChangelogItem(kind="改进", text="带版本号的页面资源一律许缓存一整年、不再"
                                   " 逐个回服务器核对 —— 手机走公网访问时翻页"
                                   " 快了 (线上服务 9 月底已先行, 这回钉进本仓"
                                   " 和测试, 应用单独跑也齐)。"),
    ChangelogItem(kind="改进", text="登录/注册/账号三张门厅页也补齐了禁缩放 ——"
                                   " 全应用 1.8.6 起就有的防放大唯独这三页"
                                   " 漏了网, 现在跟齐。"),
]),
    ChangelogVersion(version="1.8.131", date="2026-10-02", items=[
    ChangelogItem(kind="改进", text="更新日志页也禁了双击和两指捏合放大 ——"
                                   " 全应用 1.8.6 起就有的禁缩放唯独这页"
                                   " 漏了网, 现在补齐。"),
]),
    ChangelogVersion(version="1.8.130", date="2026-10-01", items=[
    ChangelogItem(kind="改进", text="分享出去的链接, 播放页和应用里的长一样了"
                                   " —— 封面左右滑 3D 切歌、传输键站进度条上"
                                   "方、底排 循环/歌词/队列 三键同款, 封面下"
                                   "的音质行也有, 还能翻开待播队列点歌跳播、"
                                   "滚词时点「回到当前句」。"),
]),
    ChangelogVersion(version="1.8.129", date="2026-09-30", items=[
    ChangelogItem(kind="改进", text="封面下的音质行跟着封面一起 3D 翻面进"
                                   "出 —— 左右滑切歌时三行小字各随各的封面"
                                   "飞, 邻曲的字提前备好, 滑到中间就有。"),
]),
    ChangelogVersion(version="1.8.128", date="2026-09-30", items=[
    ChangelogItem(kind="改进", text="音质参数行挪到封面正下方居中 —— 原先挤"
                                   "在艺人名下面跟左对齐文字混在一起, 现在贴"
                                   "着封面走, 歌词/队列视图里随封面一起退场。"),
]),
    ChangelogVersion(version="1.8.127", date="2026-09-30", items=[
    ChangelogItem(kind="新增", text="播放页封面下多了一行当前歌曲的音质"
                                   "参数 (格式 · 采样率/位深 · 码率, 比如"
                                   " FLAC · 44.1kHz / 16bit · 1049kbps),"
                                   " 音质好坏一眼可辨; 老歌第一次打开时现"
                                   "场读一次文件, 之后都走库存档。"),
]),
]
