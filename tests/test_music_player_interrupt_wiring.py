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
    core_js = (MUSIC_STATIC / "js" / "music-player-core.js"
               ).read_text(encoding="utf-8")
    audio_js, sources_js, queue_js = core_js, core_js, core_js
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
    """1.8.166 极简: 起播被拒 (AbortError 除外) → 当打断重挂再试
    (core 的 startAudio catch → unlockPlay); pause-unowned 立旗 +
    重申锁屏键位 (audio-events)。"""
    core_js = (MUSIC_STATIC / "js" / "music-player-core.js"
               ).read_text(encoding="utf-8")
    events_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                 ).read_text(encoding="utf-8")
    assert 'error.name === "AbortError") throw error;' in core_js
    assert "return unlockPlay();" in core_js
    assert "playInterrupted = true;" in events_js
    assert "updateMediaSession();" in events_js


