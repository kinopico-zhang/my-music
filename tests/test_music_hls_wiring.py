"""My Music HLS 队列接线钉 (1.9.0, 拆自 test_music_play_hang_wiring 超 200 行帽)。

服务端切片与 m3u8 断言在 test_music_hls; 实播验证走 vphone
(ios-pwa-audio-survival 记忆)。
"""
from tests.music_static_files import MUSIC_STATIC


def test_music_hls_queue_integration_wiring():
    """1.9.0 HLS 队列接线: loadTrack 分支 (Safari+在线走 hlsBegin, 失败
    老路兜底) + timeupdate 每拍跟账本 (hlsTimeTick) + ended=播列表尾重建
    + 拖条/存档/锁屏位置统一走 playbackOffset (HLS 时间轴→曲内) + 饿死
    救援重建播列表 (全新 URL)。服务端切片/m3u8 见 test_music_hls;
    实播验证走 vphone (ios-pwa-audio-survival 记忆)。"""
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    queue_js = (MUSIC_STATIC / "js" / "music-player-queue.js"
                ).read_text(encoding="utf-8")
    events_js = (MUSIC_STATIC / "js" / "music-player-audio-events.js"
                 ).read_text(encoding="utf-8")
    core_js = (MUSIC_STATIC / "js" / "music-player-core.js"
               ).read_text(encoding="utf-8")
    slider_js = (MUSIC_STATIC / "js" / "music-player-slider.js"
                 ).read_text(encoding="utf-8")
    persist_js = (MUSIC_STATIC / "js" / "music-player-persistence.js"
                  ).read_text(encoding="utf-8")
    ms_js = (MUSIC_STATIC / "js" / "music-player-media-session.js"
             ).read_text(encoding="utf-8")
    hls_js = (MUSIC_STATIC / "js" / "music-player-hls.js"
              ).read_text(encoding="utf-8")
    assert "await hlsBegin(track, autoplay, startTime)" in queue_js
    assert "audio.loop = false;" in queue_js      # HLS 时 ended=列表尾
    assert "hlsTimeTick();" in events_js
    assert "hlsRebuildNext(true);" in events_js   # ended → 重建下一条
    assert "playbackOffset()" in events_js        # 进度条曲内口径
    assert "hlsQueueActive()) {" in core_js       # 饿死救援重建播列表
    assert "seekPlaybackOffset(" in slider_js     # 拖条落点换算
    assert persist_js.count("playbackOffset()") == 2
    assert "playbackOffset()" in ms_js            # 锁屏 positionState
    assert "hls\\/(\\d+)\\/init" in hls_js          # m3u8 时间轴解析
    assert "js/music-player-hls.js?v=4" in html
