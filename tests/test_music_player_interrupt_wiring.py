"""My Music 播放器打断/幽灵播放接线测试: 会话被别的 app (来电/视频) 夺走
后的各副面孔 —— 拒播态 (play 被拒)、没收 pause (幽灵播放)、页面冻结。
拆自 test_music_player_audio_wiring.py (超 200 行按域分家)。"""

from tests.music_static_files import MUSIC_STATIC


def test_music_interrupt_auto_resume_removed():
    """1.8.83 撤「打断后自动续播」(用户实报: 切到别的 app 看视频, 这边
    自动恢复的音乐会把视频的声音抢走)。1.8.78 的整套小步重试排程
    (INTERRUPT_RESUME_DELAYS / scheduleInterruptResume / cancelInterruptResume)
    全数退场 —— 打断一落地绝不排小步重试抢别的 app 声音。1.8.149 例外
    (小红书实案): 回前台这刻 + 打断旗在 + 元素停着 → unlockPlay 自动续播
    (visibilitychange 钩子, 见 test_music_visible_auto_resume_wiring) ——
    人都回 app 了不算抢; 1.8.71 的同源重挂解锁原样保留: 认出打断只立旗
    (playInterrupted), 下次手动起播仍先 load() 重挂、进度过闸放回
    (1.8.73 的 seek 闸还在)。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    sources_js = (MUSIC_STATIC / "js" / "music-player-sources.js"
                  ).read_text(encoding="utf-8")
    queue_js = (MUSIC_STATIC / "js" / "music-player-queue.js").read_text(
        encoding="utf-8")
    # 排程本体全撤: 三个模块里都不许再出现
    for js in (audio_js, sources_js, queue_js):
        assert "scheduleInterruptResume" not in js
        assert "cancelInterruptResume" not in js
        assert "INTERRUPT_RESUME_DELAYS" not in js
        assert "interruptResumeGeneration" not in js
    # 认出打断只立旗, 不排任何自动恢复 (1.8.71 的解锁态还在)
    assert "playInterrupted = true;" in audio_js
    assert "audio.load();" in audio_js              # 解锁: 同源重挂保留
    assert "const resumable = at > 0" in audio_js   # 进度过闸放回保留 (1.8.73)
    # startAudio 无参 (存档位置参数是给排程重试用的, 一起退场)
    assert "startAudio(at)" not in audio_js
    assert "startAudio(preferredAt)" not in audio_js


def test_music_rejected_play_retry_wiring():
    """1.8.84 修「看完别的 app 的视频, 锁屏点播放没反应」(用户实报): 会话
    被夺时掐我们的 pause 事件可能没跑到 JS (页面冻结/键位被丢), 打断旗没
    立上、元素却进了拒播态 —— 锁屏 play 落进来只是一次裸 play(), 被拒后
    被媒体的 catch(() => {}) 静默吞掉, 再没下文 (服务日志实锤: 锁屏点播放
    后连重挂会发的重新拉流请求都没有)。对策: startAudio 被拒 (AbortError
    除外 —— 换源/暂停的正常接力) 就当被打断, 重挂 (unlockPlay, 1.8.71
    机制抽成本体) 再试一把; 打断一落地就重申锁屏键位/元数据 (iOS 交出
    会话后可能丢 action handlers, 不重挂点不进来)。只兜明确起播请求,
    不自己开声 —— 1.8.83 撤自动续播的规矩不破。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    # 起播被拒 → 当打断 → 重挂再试; 旗在 (pause 认出打断 / 上次被拒) 直走重挂
    assert "function unlockPlay()" in audio_js
    assert 'if (error && error.name === "AbortError") throw error;' in audio_js
    assert audio_js.count("return unlockPlay();") == 2
    # 认出打断即重申锁屏键位/元数据
    assert "playInterrupted = true;\n  lastInterruptAt = Date.now();" in audio_js
    assert 'logPlayback("interrupt"' in audio_js
    assert "updateMediaSession();" in audio_js


def test_music_ghost_playback_detection_wiring():
    """1.8.85 修「控制中心点暂停再点播放, 进度走却没声」(用户实报第二轮):
    会话被夺时元素可能根本没收 pause —— paused 一直 false、声音没了、
    timeupdate 停更 (控制中心还显示正在播放, 进度还是外推的假走)。用户
    第一次点「暂停键」其实是纠正幽灵态, 但旧代码记成自发暂停 → 第二次
    点播放只是一次裸 play(), 元素照旧幽灵播放 (服务日志实锤: 两次点击
    连重挂会发的重新拉流请求都没有)。对策: timeupdate 打时刻戳, 暂停键
    来时停更超 5 秒 (页面冻结/时钟停走都算) 即判幽灵 —— 直接记打断, 下
    次点播放走重挂解锁 (1.8.71 验证过的路子)。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    # 探针: timeupdate 里打时刻戳
    assert "let lastTimeupdateAt = 0;" in audio_js
    assert "lastTimeupdateAt = Date.now();" in audio_js
    # 暂停分流: 停更超 5 秒 = 幽灵 (记打断, 不记自发); 正常暂停照旧
    assert "if (Date.now() - lastTimeupdateAt > 5000) playInterrupted = true;" \
        in audio_js
    assert "else pauseByApp = true;" in audio_js


def test_music_ghost_probe_at_start_and_thaw_wiring():
    """1.8.86 修「1.8.85 还是没啥用」(用户实报第三轮): 服务日志实锤 —— 看
    长视频期间 iOS 把页面整个冻结 (viewport 医生攒批只有 3 秒, 事件却迟到
    8 分钟), 控制中心按键落进来时根本没有 JS 在跑, 光修按键处理路白修。
    转向两刀: ① 幽灵探针挪进起播入口本体 —— 元素自称在播但 timeupdate
    停更超 5 秒即判幽灵直接重挂 (1.8.85 只在暂停键路上设伏, 用户直接点
    播放就绕过去了); ② 页面解冻回前台自愈 —— visibilitychange 时幽灵
    (停更超 30 秒, 门槛抬高防后台网络卡顿误伤) 归位成诚实暂停 (pauseAudio
    幽灵分支立旗, pause 事件链重申锁屏键位)。冻结中的页面救不了 (平台限
    制), 回到应用点一下播放即真声。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    # ① 起播入口本体探幽灵: 自称在播 + 停更超 5 秒 = 直接重挂
    assert "if (playInterrupted ||" in audio_js
    assert "(!audioElement().paused && Date.now() - lastTimeupdateAt > 5000))" \
        in audio_js
    # ② 解冻自愈: 回前台 + 幽灵 (30 秒门槛) → 归位诚实暂停 (1.8.147 加打点;
    # 1.8.149 起整块搬去 music-player-thaw.js, 200 行帽分家)
    thaw_js = (MUSIC_STATIC / "js" / "music-player-thaw.js"
               ).read_text(encoding="utf-8")
    assert 'document.addEventListener("visibilitychange"' in thaw_js
    assert 'if (document.visibilityState !== "visible") return;' in thaw_js
    assert "Date.now() - lastTimeupdateAt > 30000) {" in thaw_js
    assert 'logPlayback("unfreeze"' in thaw_js


def test_music_ghost_heal_during_playback_wiring():
    """1.8.145 修「后台听歌开导航, 播着播着断了接不上」(用户实报 2026-12-05,
    服务端日志实锤两起: 打断后断播 12.6/31.2 分钟, 期间 timeupdate 每分钟
    还零星醒一拍 —— 唤醒通道活着, 老探针埋的入口 (起播/回前台) 后台导航
    场景都到不了, 白醒)。对策: 幽灵判定挪进出声路本体 —— timeupdate 每拍
    过 createGhostHealDetector (music-player-ghost-heal.js, 纯逻辑带 node
    直测), 冻结超 10 秒且元素自称在播 = 会话被夺没发 pause, 同源重挂续播
    (unlockPlay 保进度); 起步先冻 10 秒 + 连挂指数退避 + 封顶 5 次 =
    导航播报间空档当场医好, 长视频/电话场景最多探几下就闭嘴 (1.8.83 撤
    自动续播「抢别的 app 声音」的教训不破), 进度一走计数清零; scrubbing
    (拖进度条时进度本来不走) 别误医; 换源归零。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    heal_js = (MUSIC_STATIC / "js" / "music-player-ghost-heal.js"
               ).read_text(encoding="utf-8")
    heal_driver_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
                      ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    # 判定器实例 + 医法住 heal 驱动文件 (1.8.147 从 audio-events 拆出,
    # 定义先于使用 — 加载序), timeupdate 快驱动照旧在 audio-events
    assert "const ghostHeal = createGhostHealDetector();" in heal_driver_js
    assert heal_driver_js.index("const ghostHeal = createGhostHealDetector();") \
        < heal_driver_js.index("function maybeHealGhostPlayback()")
    assert "safeCall(maybeHealGhostPlayback);" in audio_js   # timeupdate 每拍过判定
    assert audio_js.index("lastTimeupdateAt = Date.now();") \
        < audio_js.index("safeCall(maybeHealGhostPlayback);")
    # 医法 = 打断解锁路 (load 重挂 + 进度放回), 医果打点 (成功/被拒不硬抢)
    assert "playInterrupted = true;" in audio_js   # 1.8.158 起注释精简, 旗照立
    assert 'unlockPlay().then(() => logPlayback("heal-ok"' in heal_driver_js
    assert 'logPlayback("heal-rejected"' in heal_driver_js
    # 医失败不留僵尸: 界面按钮同步成诚实暂停
    assert "updatePlayButtons();\n    });" in heal_driver_js
    # 拖进度条不误医 (住 heal 驱动) / 换源归零 (noteAudioSourceChanged 在 audio-events)
    assert "if (!currentTrack || scrubbing) return;" in heal_driver_js
    assert "if (h) h.reset();" in audio_js   # 1.8.163 typeof 守卫版
    # 纯逻辑本体: 冻结门槛 / 退避 / 封顶 (数值与 node 决策表同源);
    # 进度门槛 0.05 (2026-12-06 回归修: 0.3 > 稳态 4Hz×1x 单拍 0.25s,
    # 正常播放被读成冻结 → 假幽灵风暴 → iOS 后台连播全死 + 按钮错位)
    assert "const PROGRESS_EPSILON = 0.05;" in heal_js
    assert "const FREEZE_MS = 10000;" in heal_js
    assert "const BACKOFF_MS = [20000, 40000, 80000, 160000];" in heal_js
    assert "MAX_HEALS" in heal_js
    # 遥测打点 (1.8.145): 打断认出 (audio-events pause 路)/自愈出手
    # (heal 驱动)/医果/复活 (带死时长) 全打
    assert 'logPlayback("interrupt"' in audio_js
    assert 'logPlayback("ghost-heal"' in heal_driver_js
    assert 'logPlayback("heal-ok"' in heal_driver_js \
        and 'logPlayback("heal-rejected"' in heal_driver_js
    assert 'logPlayback("resume"' in audio_js
    assert "let lastInterruptAt = 0;" in audio_js
    # 加载序: 判定器 + 遥测发送器都先于 audio-events (定义先于调用)
    assert html.index("js/music-player-ghost-heal.js") \
        < html.index("js/music-player-audio-events.js")
    assert html.index("js/music-playback-log.js") \
        < html.index("js/music-player-audio-events.js")
    assert 'js/music-player-ghost-heal.js?v=2"' in html
    assert 'js/music-player-audio-events.js?v=33"' in html


def test_music_visible_auto_resume_wiring():
    """1.8.149 修「开别的 app 看视频超 3 秒, 关掉后音乐再也不回来」(用户
    实报 2026-12-21 小红书案): <3 秒的短打断 iOS 系统自己续 (用户实测秒关
    能回); 长打断 iOS 不再恢复, PWA 后台又冻着 (timeupdate/setInterval 全
    停, 每分钟唤醒拍也只在出声时才有) —— 回前台这刻是唯一可靠的出手时机。
    打断旗 (playInterrupted = 系统 pause-unowned 认出) + 元素停着 →
    unlockPlay 同源重挂续播。误医闸: 用户自己暂停走 pauseByApp (旗不立);
    幽灵在播态先归位诚实暂停 (unfreeze 分支带 return, 不再顺嘴续播);
    被拒 = 诚实暂停不留僵尸 (1.8.147 医失败同款)。"""
    thaw_js = (MUSIC_STATIC / "js" / "music-player-thaw.js"
               ).read_text(encoding="utf-8")
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    # 回前台钩子 (1.8.149 起住 thaw.js): visible 先判幽灵归位 (带 return),
    # 再判打断旗自动续播
    # 1.8.158 归位后不再 return —— 落到 auto-resume (冻死幽灵「回来就响」)
    assert "pauseAudio();\n  }" in thaw_js
    assert "if (playInterrupted && audio.paused && currentTrack) {" in thaw_js
    assert 'logPlayback("auto-resume"' in thaw_js
    assert "unlockPlay().catch(() => updatePlayButtons());" in thaw_js
    # 1.8.78 的排程机器名不许回潮 (自动续播只有回前台这一条路)
    assert "scheduleInterruptResume" not in thaw_js
    # unlockPlay 从 audio-events 导出 (thaw 调它); 加载序: thaw 在后
    assert "startAudio, unlockPlay */" in audio_js
    assert html.index("js/music-player-thaw.js?v=3") \
        > html.index("js/music-player-audio-events.js?v=33")
    # 升号防中间态缓存 (audio-events v24 / thaw v1)
    assert 'js/music-player-audio-events.js?v=33"' in html
    assert 'js/music-player-thaw.js?v=3"' in html


def test_music_fake_ended_gate_wiring():
    """1.8.151 修「被打断后回 app 续播, 没到歌尾就被切歌」(用户实报
    2026-12-22; 服务日志 12-09~12-21 六起假 ended 实锤: ended 时进度离
    库时长 20~267 秒, 每起紧跟下一首 element-error code=4 —— 流连接被
    系统杀掉后, iOS 把「缓冲播尽 + 拉不到后续」当媒体播完发 ended)。
    对策: ended 先过闸 isFakeEnded (判定住 handoff.js, node 决策表直测):
    库时长可信 (元素时长在 iOS 流上会翻脸), 离结尾还远 = 假的 → 不切歌,
    unlockPlay 同源重挂续播; 连击三次 (playing 复位前) = 网络真死, 诚实
    暂停等用户。真 ended / 短曲 / 单曲循环照旧走原路。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    handoff_js = (MUSIC_STATIC / "js" / "handoff.js"
                  ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    # 闸在切歌之前 (fake-ended 早于 ended 打点与 playerNext)
    assert audio_js.index('logPlayback("fake-ended"') \
        < audio_js.index('logPlayback("ended"')
    assert "if (healFakeEnded" not in audio_js    # 闸住 ended 本体, 不走函数转发
    assert "unlockPlay().catch(() => updatePlayButtons());" in audio_js
    # 连击计数: 假 +1 / 真 ended 与出声复位
    assert "let fakeEndedStreak = 0;" in audio_js
    assert "fakeEndedStreak = 0;   // 真 ended: 连击复位" in audio_js
    assert "fakeEndedStreak = 0;   // 假 ended 连击复位 (1.8.151)" in audio_js
    # 判定本体 (handoff.js) + 升号 (1.8.152 再升: handoff v3)
    assert "function isFakeEnded(state) {" in handoff_js
    assert 'js/handoff.js?v=6"' in html
    assert 'js/music-player-audio-events.js?v=33"' in html


def test_music_starved_pause_immediate_heal_wiring():
    """1.8.152 修「后台纯放着放着就停」(用户实报 2026-12-23, 未开别的
    app; 服务日志: 10:14:49 interrupt pause-unowned 后 40 分钟全静默;
    打点是单发即时 keepalive —— interrupt 能到 = pause 那刻页面活着,
    有自愈窗口)。根因: 外网 (公网 IP 实锤) 听歌网络波动断流 → 缓冲
    耗尽音频停 → 系统掐会话发 pause → 无人自愈 → 冻死。autocache 只
    预取下一曲, 正在播的第一次听全靠流裸奔 (服务端 206 全正常, 断在
    手机侧)。对策: noteAudioPaused 尾部过 healStarvedPause (heal 域)
    —— isStarvedPause 判饥饿 (进度贴缓冲末尾, 判定住 handoff.js, node
    直测): 饿死当场 unlockPlay 重挂抢跑冻结窗口, 连击上限复用
    fakeEndedStreak (出声复位, 3 次真断诚实暂停); 抢声型 (缓冲充足)
    照旧只立旗, 1.8.83 不破。"""
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                ).read_text(encoding="utf-8")
    heal_js = (MUSIC_STATIC / "js" / "music-player-heal.js"
               ).read_text(encoding="utf-8")
    handoff_js = (MUSIC_STATIC / "js" / "handoff.js"
                  ).read_text(encoding="utf-8")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    # 接线: 打断认出后立即过饥饿判定 (在键位重申之后, 旗已立)
    assert audio_js.index("healStarvedPause();   // 1.8.152") \
        > audio_js.index("updateMediaSession();")
    assert "function healStarvedPause() {" in heal_js
    assert "pause-starved" in heal_js
    assert "fakeEndedStreak >= 3" in heal_js      # 连击上限复用 (出声复位)
    # 判定本体 + 常量
    assert "function isStarvedPause(state) {" in handoff_js
    assert "const STARVED_TOLERANCE_S = 0.5;" in handoff_js
    # 升号: heal v2 / handoff v3 / audio-events v26
    assert 'js/music-player-heal.js?v=8"' in html
    assert 'js/handoff.js?v=6"' in html
    assert 'js/music-player-audio-events.js?v=33"' in html
