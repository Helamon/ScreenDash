"""隔离的双屏播放/裁剪/缓存回归，不访问用户配置或 USB。"""
from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import assets
from assets import AssetStore
from imaging import fit_background
from schema import Page, template_square, template_tall
from widgets import PageRenderer, active_background


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(assets, "bundle_dir", lambda: tmp_path / "bundle")
    s = AssetStore(tmp_path / "assets")
    yield s
    s.close()


def movie(path, count=36, rate=12, colors=("red", "lime", "blue")):
    av = pytest.importorskip("av")
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=rate)
        stream.width, stream.height, stream.pix_fmt = 64, 32, "yuv420p"
        stream.codec_context.gop_size = 8
        for i in range(count):
            image = Image.new("RGB", (64, 32), colors[i * len(colors) // count])
            f = av.VideoFrame.from_image(image)
            f.pts = i
            for packet in stream.encode(f):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)


def rgb(im):
    return im.getpixel((im.width // 2, im.height // 2))[:3]


def dominant(im):
    pixel = rgb(im)
    assert max(pixel) > 215
    return pixel.index(max(pixel))


def test_video_uses_real_pts_and_seek_without_disk_expansion(store):
    movie(store.root / "长片.mp4", count=741, rate=3)
    meta = store.video_meta("长片.mp4")
    assert (meta["fps"], meta["count"], meta["duration"]) == (3, 741, 247)
    assert not store._readers  # 导入验证不占播放器和句柄
    for sec, color in ((0, 0), (82.1, 0), (83, 1), (164.2, 1), (246.99, 2),
                       (247, 0), (123, 1), (247 * 7 + 246.8, 2), (0, 0)):
        assert dominant(store.video_frame("assets/长片.mp4", sec)) == color
    assert list(store.root.iterdir()) == [store.root / "长片.mp4"]
    assert len(store._readers) == 1
    tail = store.video_frame("长片.mp4", 246.8)
    assert dominant(store.video_poster("长片.mp4")) == 0
    assert store.video_frame("长片.mp4", 246.8) is tail
    store.invalidate("长片.mp4")
    (store.root / "长片.mp4").rename(store.root / "moved.mp4")
    assert not store._readers and not store._video_meta


def test_video_corruption_and_recovery(store):
    with pytest.raises(ValueError):
        store.save_upload(b"broken", "bad.mp4")
    assert not store.list_assets()
    page = Page("p", "", 64, 32, background={"path": "x.mp4", "type": "图片"}).normalized()
    assert page.background["type"] == "视频"
    r = PageRenderer(page, store)
    r.render({}, 1.5)
    assert "x.mp4" in r.media_error
    movie(store.root / "x.mp4")
    assert dominant(r.render({}, 1.5)) == 1 and not r.media_error
    store.invalidate("x.mp4")
    movie(store.root / "x.mp4", count=48, colors=("blue",))
    assert dominant(r.render({}, 1.5)) == 2
    assert store.video_meta("x.mp4")["count"] == 48


def test_clock_shared_across_devices_and_gif_video_widget(store):
    movie(store.root / "a.mp4", rate=12, count=36)
    movie(store.root / "b.mp4", rate=24, count=72)
    a = Page("a", "", 64, 32, background={"type": "视频", "path": "a.mp4"}).normalized()
    b = Page("b", "", 64, 32)
    clip = b.add("gif")
    clip.props["path"] = "b.mp4"
    left, right = PageRenderer(a, store), PageRenderer(b, store)
    with ThreadPoolExecutor(2) as pool:
        for t in (1700000000.1, 1700000001.3, 1700000002.6, 1700000003.1):
            assert list(pool.map(lambda r: dominant(r.render({}, t)), (left, right))) == [int(t) % 3] * 2
    assert right.fingerprint({}, 42) != right.fingerprint({}, 42.035)
    clip.props["speed"] = 2
    assert dominant(right.render({}, 1.06)) == 2
    clip.props["path"] = "missing.mp4"
    right.render({}, 0)
    assert right.media_error


def test_video_cache_bound_and_concurrent_reads(store):
    for i in range(7):
        movie(store.root / f"{i}.mp4")
        assert dominant(store.video_frame(f"{i}.mp4", 1.6)) == 1
    assert len(store._readers) <= 4
    slide = store.video_frame("6.mp4", 1.68)
    assert store.video_frame("6.mp4", 1.78) is not slide
    assert store.video_frame("6.mp4", 1.68) is slide
    for i in range(7):
        p = Page("p", "", 64, 32, background={"type": "视频", "path": f"{i}.mp4"})
        assert dominant(PageRenderer(p, store, preview=True).render({}, .5)) == 0
    assert len(store._previews) == 2 and store.video_frame("6.mp4", 1.68) is slide
    ticks = [2.9, 0., .3, 1., 2.5] * 4
    with ThreadPoolExecutor(3) as pool:
        colors = pool.map(lambda t: dominant(store.video_frame("6.mp4", t)), ticks)
        assert list(colors) == [int(t) for t in ticks]
    store.close()
    assert not store._readers and not store._previews


def test_gif_variable_duration_and_large_animation_limit(store, monkeypatch):
    frames = [Image.new("RGB", (40, 20), color) for color in ("red", "lime", "blue")]
    frames[0].save(store.root / "a.gif", save_all=True, append_images=frames[1:], duration=[60, 230, 80], loop=0)
    monkeypatch.setattr(assets, "_GIF_BYTES", 40 * 20 * 4)
    r = PageRenderer(Page("p", "", 40, 20, background={"type": "图片", "path": "a.gif"}), store)
    for t, channel in ((0, 0), (.059, 0), (.060, 1), (.289, 1), (.290, 2), (.369, 2), (.370, 0), (37.31, 2)):
        assert dominant(r.render({}, t)) == channel
    assert len(next(iter(store._readers.values())).decoder.cache) == 1
    assert [ms for _, ms in store.animation("a.gif")] == [60, 230, 80]


def test_studio_is_immutable_and_library_hides_internal_files(store):
    for slug, folder in (("tide", "abyss"), ("silk_1-x", "collection")):
        path = assets.bundle_dir() / "src" / "web" / folder / f"{slug}-tall.mp4"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"studio")
        fake = store.root / "studio" / path.name
        fake.parent.mkdir(exist_ok=True)
        fake.write_bytes(b"local")
        assert store.resolve(f"assets/studio/{path.name}") == path
        assert store.resolve(f"studio/{path.name}") == path
        for bad in (f"studio/../studio/{path.name}", f"studio/.//{path.name}", "studio/Tide-tall.mp4",
                    "studio/tide-tall.png", "studio/tide-tall.mp4:abc", f"studio/../../{path.name}"):
            assert store.resolve(bad) is None
    for name in (".video-cache/frames/0.jpg", ".trash/x.png", "app.png", "icon.png", "icons/x.png", "wall/a.jpg"):
        p = store.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()
    assert store.list_assets() == ["assets/wall/a.jpg"]


def test_static_cache_and_same_path_change(store, monkeypatch):
    monkeypatch.setattr(assets, "_IMAGE_BYTES", 64 * 32 * 4 * 2)
    for n in range(6):
        Image.new("RGB", (64, 32), "red").save(store.root / f"{n}.png")
        store.image(f"{n}.png")
    assert len(store._images) <= 2
    p = Page("p", "", 64, 32, background={"type": "图片", "path": "1.png"})
    r = PageRenderer(p, store)
    assert dominant(r.render({}, 0)) == 0
    path = store.root / "1.png"
    stamp = path.stat().st_mtime_ns + 500_000_000
    Image.new("RGB", (64, 32), "lime").save(path)
    os.utime(path, ns=(stamp, stamp))
    assert dominant(r.render({}, 0)) == 1


def test_cover_contain_stretch_and_tile():
    src = Image.new("RGBA", (90, 30), "red")
    draw = ImageDraw.Draw(src)
    draw.rectangle((30, 0, 59, 29), fill="lime")
    draw.rectangle((60, 0, 89, 29), fill="blue")
    for pan in (-1, 0, 1):
        assert dominant(fit_background(src, (30, 30), {"panX": pan})) == pan + 1
        assert dominant(fit_background(src, (30, 30), {"panX": pan, "zoom": 3, "fit": "stretch"})) == pan + 1
        vertical = src.transpose(Image.Transpose.ROTATE_270)
        assert dominant(fit_background(vertical, (30, 30), {"panY": pan})) == pan + 1
    piece = fit_background(src, (30, 30), {"fit": "contain", "panY": 1})
    assert piece.getbbox() == (0, 20, 30, 30)
    piece = fit_background(src, (30, 30), {"fit": "contain", "zoom": 3, "panX": 1})
    assert dominant(piece) == 2
    tile = fit_background(src, (197, 87), {"fit": "tile", "zoom": 1.5, "panX": -1, "panY": .2})
    assert tile.crop((0, 0, 62, 42)).tobytes() == tile.crop((135, 45, 197, 87)).tobytes()


def test_grade_and_reactive_never_modify_widgets_or_source(store):
    Image.new("RGB", (32, 32), (140, 100, 80)).save(store.root / "a.png")
    p = Page("p", "", 32, 32, background={"type": "图片", "path": "a.png"}).normalized()
    w = p.add("rect")
    w.w = w.h = 8
    w.props.update(fill="#E96503", radius=0, outline_width=0)
    r = PageRenderer(p, store)
    first = r.render({}, 0)
    assert rgb(first) == (140, 100, 80)
    for key, expected in (("opacity", 0), ("dim", 255), ("brightness", 0)):
        old = p.background[key]
        p.background[key] = expected
        assert rgb(r.render({}, 0)) == (0, 0, 0)
        p.background[key] = old
    p.background["saturation"] = 0
    assert len(set(rgb(r.render({}, 0)))) == 1
    p.background["reactive"] = "cpu.temp"
    cold, hot = {"cpu.temp": 25}, {"cpu.temp": 90}
    assert r.fingerprint(cold, 0) != r.fingerprint(hot, 0)
    c, h = r.render(cold, 0), r.render(hot, 0)
    assert rgb(c)[0] < rgb(c)[2] and rgb(h)[0] > rgb(h)[2]
    assert c.getpixel((4, 4)) == h.getpixel((4, 4)) == first.getpixel((4, 4))
    p.background["saturation"] = 100
    for data in ({}, {"cpu.temp": None}, {"cpu.temp": float("nan")}):
        assert r.render(data, 0).tobytes() == first.tobytes()
    assert rgb(store.image("a.png")) == (140, 100, 80)


def test_playlist_interval_shuffle_and_defaults(store):
    for i, color in enumerate(("red", "lime", "blue")):
        Image.new("RGB", (16, 16), color).save(store.root / f"{i}.png")
    bg = {"type": "图片", "path": "0.png", "interval": 5, "playlist": [{"path": "1.png"}, {"path": "2.png"}]}
    page = Page("p", "", 16, 16, background=bg).normalized()
    r = PageRenderer(page, store)
    assert dominant(r.render({}, 4.99)) == 0
    assert len(store._images) == 1
    assert dominant(r.render({}, 5)) == 1 and dominant(r.render({}, 10)) == 2
    assert dominant(r.render({}, 15)) == 0
    page.background["shuffle"] = True
    other = {**page.background, "path": "0.jpg", "playlist": [{"path": "1.jpg"}, {"path": "2.jpg"}]}
    for cycle in (0, 1, 17000000):
        ticks = [(cycle * 3 + i) * 5 for i in range(3)]
        left = [dominant(r.render({}, t)) for t in ticks]
        assert sorted(left) == [0, 1, 2]
        assert left == [int(active_background(other, t)["path"][0]) for t in ticks]
    bg.update(zoom=100, panX=-2, panY=9, interval=-1, contrast="bad", saturation="nan", brightness=-5,
              reactive="gpu.temp", playlist=bg["playlist"] * 40)
    normalized = Page.from_dict({"background": bg}).background
    assert len(normalized["playlist"]) == 12
    assert [normalized[k] for k in ("zoom", "panX", "panY", "interval", "contrast", "saturation", "brightness", "reactive")] == [4, -1, 1, 5, 100, 100, 0, ""]
    assert Page.from_dict({}).background["playlist"] == []


def test_monitor_templates_layers_units_and_ranges(store):
    p = template_square()
    for target in (p, template_tall()):
        assert target.sorted_widgets() == target.widgets
    r = PageRenderer(p, store)
    first = r.render({"cpu.freq": 1200, "gpu.power": 125}, 0)
    second = r.render({"cpu.freq": 5600, "gpu.power": 350}, 0)
    for bar in [w for w in p.widgets if w.type == "bar"]:
        bind = bar.props["bind"]
        assert any(w.type == "text" and w.y > 300 and w.props["bind"] == bind and w.props["unit"] for w in p.widgets)
        if bind != "ram.percent":
            box = (bar.x, bar.y, bar.x+bar.w, bar.y+bar.h)
            assert first.crop(box).tobytes() != second.crop(box).tobytes()


@pytest.mark.parametrize("bind,default,custom", [("time", "%H:%M", "%H:%M:%S"), ("date", "%m/%d", "%Y-%m-%d")])
def test_text_binding_clock_ignores_stale_number_format(store, bind, default, custom):
    page = Page("clock", "", 480, 480)
    text = page.add("text")
    text.props["bind"] = bind
    r = PageRenderer(page, store)
    stamp = 1700000000
    local = time.localtime(stamp)
    for fmt in (text.props["format"], "{:.0f}", "{:.1f}", "{}", ""):
        text.props["format"] = fmt
        assert r._text_value(bind, text.props, {}, stamp) == time.strftime(default, local)
    text.props["format"] = custom
    assert r._text_value(bind, text.props, {}, stamp) == time.strftime(custom, local)
