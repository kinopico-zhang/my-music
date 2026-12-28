"""My Music 播放器 audio 接线测试: 起播/暂停统一入口, 切歌不改播放状态,
进度显示基准 (1.8.74), 锁屏/后台连播三刀 (1.8.76)。拆自
test_music_player_wiring.py (超 200 行按域分家); 打断/幽灵一域 (1.8.83
撤自动续播起) 1.8.86 拆去 test_music_player_interrupt_wiring.py。"""


from tests.music_static_files import MUSIC_STATIC


def test_music_scrub_display_uses_library_duration():
    """1.8.74 修「拖完进度条剩余时间是 0, 还在继续播放」(用户实报): iOS 在
    流媒体上 seek 后 audio.duration 会翻脸 —— NaN 一阵, 或按 seek 那段
    206 响应估出个偏短的, 剩余时间提前见 0、进度条乱跳, 声音却照播。
    显示基准换成 playbackDuration(): 先信库里扫描器读文件得出的
    duration_seconds, 元素时长只在库里没有时兜底。"""
    state_js = (MUSIC_STATIC / "js" / "music-player-state.js").read_text(
        encoding="utf-8")
    audio_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js").read_text(
        encoding="utf-8")
    ended_js = (MUSIC_STATIC / "js" / "music-player-ended.js").read_text(
        encoding="utf-8")   # 1.9.9 ended 机器分家
    session_js = (MUSIC_STATIC / "js" / "music-player-media-session.js"
                  ).read_text(encoding="utf-8")
    # 基准本体: 库时长优先, 元素时长兜底 (NaN/非正数不算数)
    assert "function playbackDuration" in state_js
    assert "currentTrack.duration_seconds" in state_js
    slider_js = (MUSIC_STATIC / "js" / "music-player-slider.js"
                 ).read_text(encoding="utf-8")
    assert (audio_js.count("const total = playbackDuration();") == 1  # 170 假完闸 (171 提前切退役)
            and ended_js.count("const total = playbackDuration();") == 1  # 1.9.9 分家
            and slider_js.count("const total = playbackDuration();") == 2)
    assert "function renderTimes(" in slider_js   # 单一来源, slider 导出
    assert "renderTimes(audio.currentTime, playbackDuration());" in audio_js
    assert "audio.duration || 0" not in audio_js + slider_js   # 旧口径不许回来
    # 进度钳在 [0,1]: 库时长万一比实际音频长也不撑破进度条
    assert "Math.min(1, Math.max(0, offset / total))" in audio_js  # 1.9.0 曲内口径
    # 锁屏进度同基准 (元素时长翻脸别把锁屏也带偏)
    assert "const duration = playbackDuration();" in session_js
    # 释放兜底: 指针捕获失灵时 pointerup 落不到垫子上, scrubbing 卡在
    # true 会冻住进度显示 —— 窗口级再接一次 (垫子上已释放过就空跑)。
    # 1.8.76 滑杆命中区增强拆去 music-player-slider (代码逐字节未动)
    slider_js = (MUSIC_STATIC / "js" / "music-player-slider.js").read_text(
        encoding="utf-8")
    assert 'window.addEventListener("pointerup", release);' in slider_js
    assert 'window.addEventListener("pointercancel", release);' in slider_js
    assert 'bindScrubber();' in audio_js   # 1.9.0 落点走 seekPlaybackOffset (元素不传了)
