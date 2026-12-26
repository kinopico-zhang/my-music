"""My Music 播放器 play() 挂起看门狗接线测试 (1.8.147): iOS 会话被
导航占着时 play() 的 promise 永不落定 —— 事件全静默 (按钮僵尸/遥测全
盲/自愈采不到样)。拆自 test_music_player_interrupt_wiring.py (超 200 行
按域分家)。"""

from pathlib import Path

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
    assert 'js/music-player-slider.js?v=4"' in html
    assert 'js/music-player-slider.js?v=4"' in share_html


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
    assert 'js/music-player-boot.js?v=7"' in html


def test_music_boot_log_carries_dual_version():
    """1.8.154 boot 版本打点带双版本: 单取 audio-events ?v= 有歧义 (1.8.152/
    153 audio-events 都 v26, 分不清), 拼上 sources 的 ?v= (兜底域, 本批
    每修都有升) —— 「播放器 v26 兜底 v7」一眼定位跑的哪批。"""
    boot_js = (MUSIC_STATIC / "js" / "music-player-boot.js"
               ).read_text(encoding="utf-8")
    assert 'script[src*="${needle}"]' in boot_js
    assert '兜底 v${scriptVer("music-player-sources.js")' in boot_js
    assert 'js/music-player-boot.js?v=7"' in (MUSIC_STATIC / "music.html"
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




def test_music_wrap_switch_holds_session():
    """1.8.173 修整张列表放不完就断 (iOS 27 虚拟机完整复现, 用户令「要
    能够完整的播放列表」): 切歌先 pause 会在换源前白开一扇静音窗 —— 系
    统趁窗关会话, 新歌 play() 被 code=4 连拒成死循环 (每发重挂还把死窗
    越开越宽); 两刀: ① wrap 切歌撤 pause (声音贴着声音换, 换源本身掐
    旧声); ② 后台遇 code=4 立旗收手不扑腾, 回前台续播接手。断言接线防
    回潮 (E2E 见 test_background_code4_bails)。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    core_js = (MUSIC_STATIC / "js" / "music-player-core.js"
               ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    # ① wrap 处 logPlayback 直接 playerNext, 中间不得出现 pause
    wrap_at = audio_js.index("loop 跳回切歌")
    next_at = audio_js.index("playerNext(true);", wrap_at)
    assert "audio.pause()" not in audio_js[wrap_at:next_at]
    # ② 后台 code=4 闸在位 (收手不扑腾) 且 timer 到点也复检同一闸
    assert "document.hidden && audio.error && audio.error.code === 4" in core_js
    assert "document.hidden && a.error && a.error.code === 4" in core_js
    # 升号集 (毒缓存家法: 动了必升, 测试钉跟走)
    assert 'js/music-player-audio-events.js?v=47"' in html
    assert 'js/music-player-core.js?v=7"' in html


def test_music_shell_self_heal_wiring():
    """1.8.182 壳自愈 (用户真机实锤: 1.8.181 部署后四次重启 boot 全
    v43 —— 冷启动离线竞速那拍网络没醒, SW 的网络优先取壳回退吃了旧
    缓存, 新版永远上身不了): 页面开局自己问服务端 /music/api/build,
    跑着的脚本落后于壳里的就 location.reload() 就地换新 (sessionStorage
    防循环; 探针刚走通 = 刷时网络必醒); registration.update() 显式催
    SW 更新 (register 同参不查更新, 24h 节流外的补刀); SW 壳取用
    no-store 不再赌 HTTP 缓存。服务端 build 口现读 music.html 的
    audio-events ?v= (单一真相)。"""
    boot_js = (MUSIC_STATIC / "js" / "music-player-boot.js"
               ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    sw = (MUSIC_STATIC / "sw.js").read_text(encoding="utf-8")
    routes = (Path(__file__).resolve().parent.parent
              / "app" / "music" / "webapp" / "page_routes.py"
              ).read_text(encoding="utf-8")
    assert 'fetch("/music/api/build")' in boot_js
    assert '"stale-shell"' in boot_js            # 自愈留痕: 排障看得到换版那拍
    assert "__musicShellReload" in boot_js       # 防循环闸
    assert "location.reload();" in boot_js
    assert "registration.update()" in boot_js    # 24h 节流外的显式催更
    assert 'cache: "no-store"' in sw             # 壳取用不走 HTTP 缓存
    assert "music-shell-v144" in sw
    assert '@api_router.get("/build")' in routes
    assert 'music-player-audio-events\\.js\\?v=(\\d+)' in routes
    assert 'js/music-player-boot.js?v=7"' in html


def test_music_starve_heal_covers_blob_wiring():
    """1.8.183 饿死救援覆盖 blob (真机 12-26 实锤: 锁屏后台播本地缓存,
    元件 74/115s 冻住零事件, 锁屏进度是系统外推假进度; 1.8.176 只管流源
    明确排除 blob): timeupdate 看门狗 (checkStarvedPlayback, 阈值
    __MUSIC_STARVE_MS 可调) + 回前台 6s 判统一走 core 的
    healStarvedPlayback (两连卡 = 逐出两仓换网络源断点续, 1.8.175 配方)。
    E2E 见 test_starve_e2e (冻住 currentTime 实证两连出手 + 换源续播)。"""
    events_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                 ).read_text(encoding="utf-8")
    core_js = (MUSIC_STATIC / "js" / "music-player-core.js"
               ).read_text(encoding="utf-8")
    assert "checkStarvedPlayback(audio);" in events_js      # timeupdate 看门狗
    assert "healStarvedPlayback();" in events_js            # 回前台统一处置
    assert "!a.src.startsWith" not in events_js             # blob 排除退役
    assert '"starved-thaw"' in core_js                      # 第一发: 重挂
    assert '"starved-evict"' in core_js                     # 两连卡: 逐出换源
    assert "__MUSIC_STARVE_MS" in core_js                   # E2E 调速钮
    assert "starveStrikes = 0" in core_js                   # 出声/换曲复位


def test_music_lockscreen_play_tap_heals_wiring():
    """1.8.184 锁屏播放键 = 救援口 (真机实锤: iOS 后台冻死 blob 元件,
    位置半截零事件, timeupdate 同停 —— 后台看门狗无事件可跑, 用户第一
    反应是点锁屏 ⏯): 挂着「在播」但位置 8 秒没推进 = 冻死, media-tap
    play 直接走 healStarvedPlayback (重挂/两连卡逐出换源), 不解锁也能救。"""
    ms_js = (MUSIC_STATIC / "js" / "music-player-media-session.js"
             ).read_text(encoding="utf-8")
    assert "healStarvedPlayback();" in ms_js
    assert "Date.now() - lastAdvanceAt > 8000" in ms_js
    assert 'navigator.audioSession.type = "playback"' in ms_js   # 播放型会话
    assert "`&_r=${Date.now()}`" in (MUSIC_STATIC / "js" / "music-player-core.js"
                                     ).read_text(encoding="utf-8")   # 救援全新 URL
