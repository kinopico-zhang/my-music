"""My Music 播放器 play() 挂起看门狗接线测试 (1.8.147): iOS 会话被
导航占着时 play() 的 promise 永不落定 —— 事件全静默 (按钮僵尸/遥测全
盲/自愈采不到样)。拆自 test_music_player_interrupt_wiring.py (超 200 行
按域分家)。"""

from tests.music_static_files import MUSIC_STATIC


def test_music_slider_binding_tolerates_missing_script():
    """1.8.148 修「播放中按钮还显示播放形 + 一首播完不切歌」(用户实报
    2026-12-06 第三轮, 遥测直接钉死真凶): 生产 jsonl 第一条 js-error =
    audio-events.js?v=22:110 ReferenceError bindScrubber —— 手机缓存咬住
    一份坏 slider.js?v=1 (NAS 文件 md5 与本地一致, 服务器无辜), bind-
    PlayerAudioEvents 开头的滑杆两行一炸, 后面 play/pause/timeupdate/
    ended 全没绑 (按钮不刷/连播死/进度不走), 异常还顺着 bindPlayerEvents
    → boot.js 传播, 开局存档恢复 + boot 打点一起没跑。两刀: ① 滑杆增强
    垫底 + 包起来记档降级 (slider-bind-failed) —— 单点炸只退进度条原生
    拖动, 事件层必须全活; ② slider.js ?v=1→v=2 击穿毒缓存 (内容零改动
    也升, 家法; share.html 同步换地址)。E2E: 拦掉 slider.js 起新页点歌,
    播放按钮照常翻暂停形。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    share_html = (MUSIC_STATIC / "share.html").read_text(encoding="utf-8")
    # 垫底: pagehide 都绑完才轮到滑杆 (单点炸时其余全绑好)
    assert audio_js.index('window.addEventListener("pagehide", savePlayerState);') \
        < audio_js.index('enhanceSliderTouch($("#fp-scrub"));')
    # 降级记档: 炸了不往上抛 (boot 的存档恢复不能再被连坐), 进打点
    assert 'logPlayback("slider-bind-failed"' in audio_js
    # 毒缓存击穿: 两个引用方都换地址 (music + share)
    assert 'js/music-player-slider.js?v=2"' in html
    assert 'js/music-player-slider.js?v=2"' in share_html


def test_music_boot_log_carries_player_version():
    """1.8.153 boot 打点带播放器版本 (用户令「日志里加上前端版本号就知道
    有没有重启 app」): 动态取自家 audio-events script 的 ?v= —— 不手抄
    (v14 手抄假戳教训: 抄的版本和实发版本对不上, 排障反被误导)。"""
    boot_js = (MUSIC_STATIC / "js" / "music-player-boot.js"
               ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    assert "const scriptVer = (needle) =>" in boot_js
    assert 'script[src*="${needle}"]' in boot_js
    assert "播放器 v${scriptVer(\"music-player-audio-events.js\")" in boot_js
    assert 'js/music-player-boot.js?v=6"' in html


def test_music_boot_log_carries_dual_version():
    """1.8.154 boot 版本打点带双版本: 单取 audio-events ?v= 有歧义 (1.8.152/
    153 audio-events 都 v26, 分不清), 拼上 sources 的 ?v= (兜底域, 本批
    每修都有升) —— 「播放器 v26 兜底 v7」一眼定位跑的哪批。"""
    boot_js = (MUSIC_STATIC / "js" / "music-player-boot.js"
               ).read_text(encoding="utf-8")
    assert 'script[src*="${needle}"]' in boot_js
    assert '兜底 v${scriptVer("music-player-sources.js")' in boot_js
    assert 'js/music-player-boot.js?v=6"' in (MUSIC_STATIC / "music.html"
                                              ).read_text(encoding="utf-8")


def test_music_declared_globals_all_defined():
    """1.8.163 静态检查 (用户令「能不能提前识别, 别一遍遍让我测」): 每个
    js 的 /* global X */ 声明, X 必须在某个 js 文件里有顶层定义 —— 声明
    了不存在的函数 eslint 也骗过 (globals 声明本身就是豁免), 运行时才
    ReferenceError 炸断事件链 (16:51 案 Can't find variable 实锤)。"""
    import re
    js_dir = MUSIC_STATIC / "js"
    files = {p.name: p.read_text(encoding="utf-8") for p in js_dir.glob("*.js")}
    # 收集全部顶层定义 (function/let/const/var 声明)
    defined = set()
    for text in files.values():
        for m in re.finditer(r"^(?:async )?function ([\w$]+)", text, re.M):
            defined.add(m.group(1))
        for m in re.finditer(r"^(?:let|const|var) ([\w$]+)", text, re.M):
            defined.add(m.group(1))
        for m in re.finditer(r"^/\* exported ([^*]+)\*/", text, re.M):
            defined.update(x.strip().rstrip(",") for x in m.group(1).split()
                           if x.strip().rstrip(","))
    # 允许的外部环境/工具 (浏览器 API 与共享工具)
    allow = {"window", "document", "navigator", "location", "fetch",
             "URL", "Blob", "Image", "Audio", "setTimeout", "setInterval",
             "clearTimeout", "clearInterval", "performance", "history",
             "localStorage", "MediaMetadata", "URLSearchParams",
             "crypto", "self", "Notification", "requestIdleCallback",
             "module", "require", "Event", "CustomEvent", "FormData"}
    missing = []
    for name, text in files.items():
        for m in re.finditer(r"^/\* global ([^*]+?)\*/", text, re.M):
            for entry in m.group(1).split(","):
                entry = entry.strip()
                if not entry:
                    continue
                var = entry.split(":")[0].strip().replace("$", "$")
                if var and var not in defined and var not in allow:
                    missing.append(f"{name}: {var}")
    assert not missing, f"声明了但全仓无定义 (运行时 ReferenceError): {missing}"


