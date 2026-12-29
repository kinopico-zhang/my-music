"""My Music 更新日志测试: 独立版本线 (2026-09-14 从 My Tesla 的日志拆出) +
条目接口 + 页面骨架 + 主页入口。渲染器与 My Tesla 共用 /static/changelog-page.js。
"""
from app.music import changelog
from tests.music_static_files import MUSIC_STATIC


# ---------------------------------------------------------------- 数据
def test_versions_wellformed():
    """独立版本线从 1.0.0 起; 每版字段齐全, 文案是用户视角的一句话。"""
    vs = changelog.entries()
    assert [v.version for v in vs] == ["1.9.12", "1.9.11", "1.9.10", "1.9.9", "1.9.8", "1.9.7", "1.9.6", "1.9.5", "1.9.4", "1.9.3", "1.9.2", "1.9.1", "1.9.0", "1.8.184", "1.8.183", "1.8.182", "1.8.181", "1.8.180", "1.8.179", "1.8.178", "1.8.177", "1.8.176", "1.8.175", "1.8.174", "1.8.173", "1.8.172", "1.8.171", "1.8.170", "1.8.169", "1.8.168", "1.8.167", "1.8.166", "1.8.165", "1.8.164", "1.8.163", "1.8.162", "1.8.161", "1.8.160", "1.8.159", "1.8.158", "1.8.157", "1.8.156", "1.8.155", "1.8.154", "1.8.153", "1.8.152", "1.8.151", "1.8.150", "1.8.149", "1.8.148", "1.8.147", "1.8.145", "1.8.144", "1.8.143",  # pylint: disable=line-too-long
                                   "1.8.142", "1.8.141", "1.8.140",
                                       "1.8.133", "1.8.132", "1.8.131", "1.8.130", "1.8.129",
                                       "1.8.128", "1.8.127", "1.8.126", "1.8.125",
                                       "1.8.124", "1.8.123",
                                       "1.8.122",
                                       "1.8.121",
                                       "1.8.120",
                                       "1.8.119", "1.8.118", "1.8.117", "1.8.116",
                                       "1.8.115", "1.8.114", "1.8.113",
                                       "1.8.112",
                                       "1.8.111",
                                       "1.8.110", "1.8.109",
                                       "1.8.108",
                                       "1.8.107", "1.8.106", "1.8.105",
                                       "1.8.104", "1.8.103", "1.8.102",
                                       "1.8.101", "1.8.100", "1.8.99",
                                       "1.8.98",
                                       "1.8.97",
                                       "1.8.96", "1.8.95",
                                       "1.8.94",
                                       "1.8.93", "1.8.92", "1.8.91", "1.8.90",
                                       "1.8.89", "1.8.88", "1.8.87", "1.8.86",
                                       "1.8.85",
                                       "1.8.84", "1.8.83", "1.8.82", "1.8.81",
                                       "1.8.80", "1.8.79", "1.8.78",
                                       "1.8.77", "1.8.76", "1.8.75", "1.8.74",
                                       "1.8.73", "1.8.72",
                                       "1.8.71", "1.8.70", "1.8.69",
                                       "1.8.68", "1.8.67", "1.8.66",
                                       "1.8.65", "1.8.64", "1.8.63",
                                       "1.8.62",
                                       "1.8.61",
                                       "1.8.60", "1.8.59", "1.8.58",
                                       "1.8.57",
                                       "1.8.56",
                                       "1.8.55",
                                       "1.8.54",
                                       "1.8.53", "1.8.52", "1.8.51", "1.8.50",
                                       "1.8.49",
                                       "1.8.48", "1.8.47", "1.8.46", "1.8.45", "1.8.44",
                                       "1.8.43", "1.8.42", "1.8.41", "1.8.40", "1.8.39",
                                       "1.8.38", "1.8.37", "1.8.36", "1.8.35",
                                       "1.8.34",
                                       "1.8.33", "1.8.32", "1.8.31", "1.8.30",
                                       "1.8.29",
                                       "1.8.28", "1.8.27", "1.8.26", "1.8.25",
                                       "1.8.24",
                                       "1.8.23", "1.8.22", "1.8.21", "1.8.20",
                                       "1.8.19",
                                       "1.8.18",
                                       "1.8.17", "1.8.16", "1.8.15", "1.8.14",
                                       "1.8.13", "1.8.12", "1.8.11", "1.8.10",
                                       "1.8.9", "1.8.8",
                                       "1.8.7", "1.8.6", "1.8.5", "1.8.4",
                                       "1.8.3", "1.8.2", "1.8.1", "1.8.0",
                                       "1.7.2", "1.7.1", "1.7.0", "1.6.0",
                                       "1.5.1", "1.5.0", "1.4.1", "1.4.0",
                                       "1.3.0", "1.2.1", "1.2.0", "1.1.0",
                                       "1.0.0"]
    assert vs[0].date == "2026-12-29"   # 1.9.12 (末曲预热)
    kinds = {it.kind for it in vs[0].items}
    assert kinds <= {"新增", "改进", "修复"}   # 合并批次 (单功能批次不硬凑别的类)
    for v in vs:
        assert v.items
        assert len(v.date) == 10 and v.date[4] == "-"
        for it in v.items:
            assert it.kind in ("新增", "改进", "修复")
            assert len(it.text) >= 4
            # 2026-09-21 用户定的规矩: 一条一句话 —— 全文至多一个句号且必须收尾
            assert it.text.count("。") <= 1
            assert it.text.endswith("。") or "。" not in it.text
            assert "api/" not in it.text and "http" not in it.text
    # 头条是主打 (新功能或修的主 bug); 纯改口/调措辞的版本条条都是改进, 不硬凑
    assert vs[0].items[0].kind in ("新增", "修复") \
        or {it.kind for it in vs[0].items} == {"改进"}
    assert "My Tesla" not in " ".join(it.text for v in vs for it in v.items)


# ---------------------------------------------------------------- 接口
def test_music_changelog_entries_endpoint(auth):
    """条目接口原样吐数据 (新→老), 字段形状与共用渲染器对齐。"""
    es = auth.get("/music/changelog/api/entries").json()
    assert [e["version"] for e in es] == [v.version for v in changelog.entries()]
    for e, v in zip(es, changelog.entries()):
        assert e["date"] == v.date
        assert e["items"] == [{"kind": it.kind, "text": it.text}
                              for it in v.items]
    # 头条是主打 (同上: 纯改口的版本整版都是改进)
    assert es[0]["items"][0]["kind"] in ("新增", "修复") \
        or {i["kind"] for i in es[0]["items"]} == {"改进"}


# ---------------------------------------------------------------- 页面
def test_music_changelog_page_skeleton(auth):
    """更新日志页: 与 My Tesla 同一套骨架, 数据源/资源换成听歌应用自己的。"""
    html = auth.get("/music/changelog").text
    html += auth.get("/static/changelog-page.js?v=1").text
    for frag in [
        "<title>更新日志 · My Music</title>",
        '<a href="/music/">听歌</a>',                            # 回主页
        '<a class="on" href="/music/changelog">更新日志</a>',   # 菜单 (自身亮)
        'id="brand-menu"', 'id="logout"',
        'id="entries"', 'id="list"', 'id="loading"', 'id="error"', 'id="retry"',
        'data-changelog-api="/music/changelog/api/entries"',   # 数据源 (body)
        'href="/music/static/manifest.json"',                  # 独立 PWA 身份
        'const KIND_CLS = { "新增": "add", "改进": "imp", "修复": "fix" };',
        "更新日志 · My Music",
        'changelog-page.css?v=2',                              # 1.8.131 收口后进新缓存
    ]:
        assert frag in html, f"更新日志页缺少 {frag}"
    assert "lastpage.js" not in html    # 上次停留页是 Tesla 应用的概念
    # 1.8.131 禁缩放 (全应用 1.8.6 起就有, 这页漏网): meta 掐双击/聚焦放大,
    # no-zoom.js 是 body 后第一条脚本 (拦 iOS 捏合的非标准 gesture 事件),
    # 页 css 的 body 收口 pan-y (Chrome/Android 捏合)
    assert "maximum-scale=1, user-scalable=no" in html
    body_at = html.index("<body")
    assert html.index("<script", body_at + 1) == \
        html.index('<script src="/static/no-zoom.js?v=2"></script>')
    assert "gesturestart" in auth.get("/static/no-zoom.js?v=2").text
    assert "touch-action: pan-y;" in \
        auth.get("/music/static/css/changelog-page.css?v=2").text


def test_changelog_link_in_music_menu(auth):
    """听歌应用的更新日志入口: 顶栏菜单撤了 (导航挪去底部页签栏), 入口进
    设置页「更新」子页 (1.8.17 起设置拆四个左右滑的子页; 应用内视图,
    不再整页跳走)。"""
    js = auth.get("/music/static/js/music-settings-view.js").text
    assert 'data-set-tab="changelog">更新</button>' in js   # 「更新」子页的页签


def test_music_build_endpoint(auth):
    """1.9.4 壳自愈探针全量化: /music/api/build 现读 music.html 全部脚本
    ?v= (单看 audio-events 分不清同号不同批 —— 真机吃 1.9.2 毒壳 21 小时
    实锤), no-cache —— 页面逐脚本对照, 落后就地自刷。"""
    import re
    resp = auth.get("/music/api/build")
    assert resp.status_code == 200
    assert resp.headers["cache-control"] in ("no-cache", "no-store")
    html = (MUSIC_STATIC / "music.html").read_text(encoding="utf-8")
    scripts = dict(re.findall(r'src="/music/static/js/([^"?]+)\?v=(\d+)"', html))
    assert resp.json() == {"scripts": scripts}
    assert len(scripts) >= 30                       # 脚本表不空
    assert scripts["music-player-hls.js"]           # HLS 批的脚本在表里
    assert int(scripts["music-player-audio-events.js"]) >= 44
