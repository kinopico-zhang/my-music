"""My Music 播放器 play() 挂起看门狗接线测试 (1.8.147): iOS 会话被
导航占着时 play() 的 promise 永不落定 —— 事件全静默 (按钮僵尸/遥测全
盲/自愈采不到样)。拆自 test_music_player_interrupt_wiring.py (超 200 行
按域分家)。"""

from tests.music_static_files import MUSIC_STATIC


def test_music_play_hang_watchdog_wiring():
    """1.8.147 修「点播放按钮图标不变 + 后台还是不能连播」(用户实报
    2026-12-06 第二轮, 生产实锤: 新版脚本已加载、viewport 打点能到、
    playback-doctor.jsonl 却一条没有 = play()/audio 事件全静默)。根因:
    iOS 会话被导航占着时 audio.play() 的 promise 可能永不落定 —— 不
    resolve 也不 reject, play/pause/playing 事件一个不发: updatePlay-
    Buttons 全靠事件刷 (按钮僵尸), logPlayback 全挂事件上 (遥测全盲),
    timeupdate 也不发 (幽灵判定采不到样 = 自愈永远不出手)。三刀接线:
    ① playWithWatchdog 包住所有 play() 调用 —— 挂起窗口内元素有动静
    (progress/timeupdate 等装载推进事件) 就续命, 数据到位 (readyState
    ≥2) 还 5 秒无动静 = 挂起: 只打点留证 (play-hang) 不动元素 —— 挂起
    态与幽灵态签名相同 (自称在播/进度冻结/无事件), 自愈循环 (退避+封顶)
    本来就是医它的, 掐 pause 反而伪装成用户暂停把重试循环掐死; 慢网
    (readyState<2 还在拉数据) 只续命不记挂;
    ② 幽灵判定加第二驱动 —— setInterval 慢轮询: timeupdate 只有出声才
    发, 哑死态采不到样; 后台冻结期间不跑, 但 iOS 每分钟的唤醒拍会补触发
    overdue 的 interval (E2E 可用 __GHOST_POLL_MS 调快);
    ③ 打点铺满: tap (播停键点按, 元素当时态)/unlock (重挂)/ended (自然
    播完)/element-error/unfreeze (回前台归位)/boot/restore (开局与现场
    恢复), JS 运行错与未捕获拒绝也进档 (music-playback-log 挂 error/
    unhandledrejection, 同消息只记前 3 次)。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    watchdog_js = (MUSIC_STATIC / "js" / "music-player-play-watchdog.js"
                   ).read_text(encoding="utf-8")
    heal_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
               ).read_text(encoding="utf-8")
    queue_js = (MUSIC_STATIC / "js" / "music-player-queue.js"
                ).read_text(encoding="utf-8")
    log_js = (MUSIC_STATIC / "js" / "music-playback-log.js"
              ).read_text(encoding="utf-8")
    boot_js = (MUSIC_STATIC / "js" / "music-player-boot.js"
               ).read_text(encoding="utf-8")
    persistence_js = (MUSIC_STATIC / "js" / "music-player-persistence.js"
                      ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    # ① 看门狗: 所有 play() 都过它 (startAudio 裸路 + unlockPlay 重挂路)
    assert "function playWithWatchdog(audio) {" in watchdog_js
    assert audio_js.count("playWithWatchdog(audioElement())") == 1
    assert audio_js.count("return playWithWatchdog(audio).then") == 1
    # 挂起判定: 有动静续命 + 数据到位才算挂起 (慢网 readyState<2 只续命)
    assert 'if (audio.readyState < 2) { arm(); return; }' in watchdog_js
    # 挂起只留证不动元素: 掐 pause 会把挂起态伪装成「用户暂停」, 判定器
    # 的用户暂停闸会把自愈重试循环掐死 (会话空出来也不自动续播了)
    assert "audio.pause();" not in watchdog_js
    # 1.8.159 升级: TU 推进判据 + 当场医 (假 playing 喂饱旧版实锤)
    assert 'logPlayback("play-hang", `第 ${hangHealStreak + 1} 医 (TU 未推)`);' in watchdog_js
    assert "unlockPlay().catch(() => updatePlayButtons());" in watchdog_js
    assert "hangHealStreak >= 2" in watchdog_js
    assert 'logPlayback("play-hang"' in watchdog_js
    # 挂起窗参数可调 (E2E __PLAY_HANG_MS 调快), 生产默认 5 秒
    assert "Number(window.__PLAY_HANG_MS) || 5000" in watchdog_js
    # ② 第二驱动: 慢轮询 (生产 30 秒, E2E __GHOST_POLL_MS 调快), 住 heal
    assert "Number(window.__GHOST_POLL_MS) || 30000" in heal_js
    assert "setInterval(() => {" in heal_js   # 1.8.154 包裹形态: 内部两驱动
    # 快驱动照旧: timeupdate 每拍过判定 (audio-events 原位)
    assert "safeCall(maybeHealGhostPlayback);" in audio_js
    # 加载序: 判定器 → 看门狗 → 驱动 → audio-events (定义先于使用)
    assert "createGhostHealDetector();" in heal_js
    assert html.index("js/music-player-ghost-heal.js") \
        < html.index("js/music-player-play-watchdog.js") \
        < html.index("js/music-player-heal.js") \
        < html.index("js/music-player-audio-events.js")
    assert 'js/music-player-play-watchdog.js?v=2"' in html
    assert 'js/music-player-heal.js?v=8"' in html
    # ③ 打点铺满: 播停键点按 (元素当时态进 detail) / 重挂 / 播完 / 元素错
    assert 'logPlayback("tap"' in queue_js
    assert 'logPlayback("unlock"' in audio_js
    assert 'logPlayback("ended"' in audio_js
    assert 'logPlayback("element-error"' in audio_js
    assert 'logPlayback("boot"' in boot_js
    assert 'logPlayback("restore"' in persistence_js
    # JS 错/未捕获拒绝也进档: 同消息只记前 3 次 (防刷爆滚动档)
    assert 'addEventListener("error"' in log_js
    assert 'addEventListener("unhandledrejection"' in log_js
    assert "if (seen <= 3) logPlayback(kind, text.slice(0, 80), 0, -1);" in log_js
    # 早期错误安全: 显式 trackId=0/pos=-1 绕开 currentTrack (此时可能未定义)
    assert "logPlayback(kind, text.slice(0, 80), 0, -1);" in log_js
    # 本批升号 (内容变了, 缓存家法)
    assert 'js/music-player-audio-events.js?v=33"' in html
    assert 'js/music-playback-log.js?v=2"' in html
    assert 'js/music-player-boot.js?v=6"' in html
    assert 'js/music-player-persistence.js?v=8"' in html
    assert 'js/music-player-queue.js?v=16"' in html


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


def test_music_network_retry_runs_in_background():
    """1.8.153 修「后台播着播着就停」的最后一环 (切歌空窗冻死案 2026-12-23
    二连报, 服务日志 11:05:42 切歌 play 拒 → error code=4 → 换 blob 救回
    又挂 → 转挂起重试 → **document.hidden 闸直接 return 永远等回前台**
    → 冻死; 预取明明成功 (stream/5007 全量 200), 死在重试不动手)。撤
    hidden 闸: 断流续播是「正在播的歌接上」不是「自己开声」(1.8.83 的
    本意是抢声, 不是搁置); 真有别的 app 占着会话, play 被系统拒 =
    抢不动, 无害。首试 3 秒快续播, 退避 15 秒防转圈 (出声清零)。"""
    heal_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
               ).read_text(encoding="utf-8")   # 1.8.158 重试域住 heal
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    # 撤闸: 重试计时回调里不再看 document.hidden
    assert "if (!pendingNetworkRetry || document.hidden) return;" not in heal_js
    assert "if (!pendingNetworkRetry) return;" in heal_js
    # 快慢两档 + 出声清零
    assert "networkRetryAttempts === 0 ? 3000 : 15000" in heal_js
    assert "networkRetryAttempts = 0;      // 1.8.153 出声了" in heal_js
    assert 'js/music-player-sources.js?v=11"' in html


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


def test_music_pending_retry_driven_by_slow_poll():
    """1.8.154 挂起重试第三驱动 (切歌空窗冻死案「又停了」2026-12-23 11:17):
    #5007 短曲自然播完切 #5008, 换源那拍 play 在后台被拒 (1.8.76 时代就
    在对抗的 iOS 偶发坑) → error → armNetworkRetry 挂 3 秒 timer →
    **timer 在冻结页面永不触发** (1.8.153 撤了前台闸, 但 timer 本身冻死,
    零打点实锤) —— 慢轮询的 interval 被 iOS 唤醒拍补跑 (1.8.147 验证过
    的机制) 顺手驱动 pendingNetworkRetry 重试: 页面只要醒着一拍就试一把。
    回前台路 (visibilitychange 即刻重试) 照旧双保险。"""
    heal_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
               ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    assert "if (pendingNetworkRetry) retryAfterNetworkDrop();" in heal_js
    assert heal_js.index("maybeHealGhostPlayback();") \
        < heal_js.index("if (pendingNetworkRetry)")
    assert 'js/music-player-heal.js?v=8"' in html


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


def test_music_pad_stop_trusts_real_playback():
    """1.8.157 修「假 playing 撤垫」(死亡报告 2026-12-23 14:23 实锤:
    换源后 iOS 发 playing 但 currentTime 卡 0 永不出声 —— paused=false/
    buffered 齐/锁屏显示在播的幽灵态; playing 触发撤垫=白垫, 撤后页面
    无活跃音频, 自愈的 play 全被 AbortError 拒, 死寂到用户回前台)。
    撤垫只信真出声 (timeupdate 且 currentTime 推进 >0.05); heal 重挂
    被拒立刻补垫撑会话, 下一刀的 play 不再被拒。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    heal_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
               ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    # playing 事件不撤垫; timeupdate 推进才撤
    assert "gapPadStop" not in audio_js[audio_js.index('addEventListener("playing"')
                                      :audio_js.index('addEventListener("play"')]
    assert 'if (audio.currentTime > 0.05) gapPadStop();' in audio_js
    assert audio_js.index('if (audio.currentTime > 0.05) gapPadStop();') \
        < audio_js.index("lastTimeupdateAt = Date.now();")
    # heal 被拒补垫
    assert 'gapPadStart("被拒补垫");' in heal_js
    assert 'js/music-player-audio-events.js?v=33"' in html
    assert 'js/music-player-heal.js?v=8"' in html


def test_music_unlock_reblobs_and_thaw_resumes_ghost():
    """1.8.158 双刀 (死亡报告 14:36/14:40/14:42 三案实锤):
    ① unlockPlay 的 blob 源不再 load() —— iOS 上 blob URL 经 load() 会
    打残 (heal 连刀后 ready=0/NO_SOURCE/err=4), 走 reblobCurrentSource
    重读缓存造新 URL (sources 域);
    ② thaw 归位后不再 return —— 落到 auto-resume (幽灵态 paused=false
    曾挡住「回前台自动续」, 用户「有时续有时不」的根源; pauseAudio 幽灵
    分支顺手立打断旗, 归位即续, 冻死幽灵「回来就响」)。
    顺手: 失败兜底+挂起重试域整段搬 music-player-heal (自愈域)。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    sources_js = (MUSIC_STATIC / "js" / "music-player-sources.js"
                  ).read_text(encoding="utf-8")
    heal_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
               ).read_text(encoding="utf-8")
    thaw_js = (MUSIC_STATIC / "js" / "music-player-thaw.js"
               ).read_text(encoding="utf-8")
    # ① blob 分支调 reblob, 不 load
    assert 'audio.src.startsWith("blob:") && await reblobCurrentSource()' \
        in audio_js
    assert 'logPlayback("unlock", `blob 重造' in audio_js
    assert "async function reblobCurrentSource()" in sources_js
    # ② 归位后接 auto-resume (无 return)
    assert "return;                    // 归位成暂停就完事" not in thaw_js
    assert 'logPlayback("unfreeze"' in thaw_js
    # 域搬家: 兜底/重试住 heal (sources 头注前不再出现)
    assert "retryAfterNetworkDrop" not in sources_js.split("1.8.158")[0]
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    assert 'js/music-player-audio-events.js?v=33"' in html
    assert 'js/music-player-sources.js?v=11"' in html
    assert 'js/music-player-heal.js?v=8"' in html
    assert 'js/music-player-thaw.js?v=3"' in html


def test_music_rebuild_on_typeerror():
    """1.8.162 修「停了也不切歌」(16:31 案: heal 出手 → unlockPlay 被
    TypeError 拒 (WebKit 内部错 = 元素坏死, play() 直接抛) → 自愈链
    被炸断 —— watchdog/假 ended 闸/挂起重试全走 unlockPlay 全炸, 元素
    卡死坏态无 ended 无切歌)。对策: rebuildAudioElement (sources 域)
    —— 重建干净元素 + 重绑事件 + 进度放回 (lastKnownTime); heal 的
    TypeError 分支换元素后立刻 startAudio。锅在代码不在网络: 每单死因
    都是代码层没兜住 (用户点名)。"""
    sources_js = (MUSIC_STATIC / "js" / "music-player-sources.js"
                  ).read_text(encoding="utf-8")
    heal_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
               ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    assert "function rebuildAudioElement()" in sources_js
    assert "bindPlayerAudioEvents(fresh);" in sources_js
    assert "old.replaceWith(fresh);" in sources_js
    # heal 的 TypeError 分支: 换元素再试播
    assert 'error.name === "TypeError"' in heal_js
    assert "rebuildAudioElement();" in heal_js
    assert "startAudio().catch(() => updatePlayButtons());" in heal_js
    assert 'js/music-player-sources.js?v=11"' in html
    assert 'js/music-player-heal.js?v=8"' in html


def test_music_queue_depth_prefetch():
    """1.8.163 用户方案落地: 「整个播放列表当一条超大音频」—— 深度预取
    未来 60 秒全本地 (当前曲剩余 + 后续整曲累计 ≥ 地平线); 下一首仍进
    prefetched 单槽秒切, 更远的落自动缓存; 当前曲走流也边播边存 (用户
    口径「点击播放就边缓存边播放」)。切歌永远本地字节, 流建立/换源空窗
    /慢窗接力全没有发生的条件。附带: error 4 连击 (半坏元素, 5005 案
    四轮全炸) 直接换新元素。"""
    prefetch_js = (MUSIC_STATIC / "js" / "music-player-prefetch.js"
                   ).read_text(encoding="utf-8")
    heal_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
               ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    assert "const PREFETCH_HORIZON_S = 60;" in prefetch_js
    assert "for (let i = 1; i < upcoming.length && horizon < PREFETCH_HORIZON_S;" \
        in prefetch_js
    assert "function prefetchDeepIntoCache(track)" in prefetch_js
    assert "function stashCurrentIfStreaming()" in prefetch_js
    # error 4 连击换件 (heal)
    assert "audioElement().error && audioElement().error.code === 4" in heal_js
    assert 'logPlayback("rebuild", "error 4 连击换新元素");' in heal_js
    import re as _re
    assert _re.search(r"player-prefetch\.js\?v=\d+", html)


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


def test_music_cross_file_handler_calls_guarded():
    """1.8.163 跨文件 handler 调用必须 typeof 守卫: iOS 蜂窝下 script
    加载竞态 (16:51 案 heal.js 的 resetErrorStreak Can't find variable
    炸断 playing 链)。复位类已搬 heal 自家 (notePlaybackSucceeded);
    audio-events 里剩余的跨文件 handler 调用 (watchdog 的复位) 有守卫。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    assert 'typeof resetHangHealStreak === "function"' in audio_js
    assert "resetErrorStreak" not in audio_js   # 已搬 heal, 不再跨文件
