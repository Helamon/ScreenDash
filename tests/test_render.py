"""遥测与渲染单元测试（不访问 USB）。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from render import Dashboard, Frame, temp_color  # noqa: E402
from app import parse_panel  # noqa: E402


@pytest.mark.parametrize("size", [(480, 480), (360, 960), (960, 360)])
def test_dashboard_dimensions(size):
    image = Dashboard(*size).render(Frame(cpu_load=42, gpu_load=77, ram_load=63), now=0)
    assert image.size == size
    assert image.mode == "RGB"


def test_dashboard_handles_missing_sensors():
    image = Dashboard(480, 480).render(Frame(cpu_temp=None, gpu_temp=None, gpu_load=None), now=0)
    assert image.size == (480, 480)


def test_temp_color_unknown_is_muted():
    from render import MUTED
    assert temp_color(None) == MUTED


@pytest.mark.parametrize(("text", "expected"), [(None, None), ("480x480", (480, 480)), ("360X960", (360, 960))])
def test_parse_panel(text, expected):
    assert parse_panel(text) == expected


def test_parse_panel_invalid():
    with pytest.raises(SystemExit):
        parse_panel("oops")


def test_fingerprint_ignores_fps():
    """实测帧率一直在漂，纳入指纹会让跳帧永远失效。"""
    dash = Dashboard(360, 960)
    a = dash.fingerprint(Frame(cpu_load=10, fps=30.0), now=1000)
    b = dash.fingerprint(Frame(cpu_load=10, fps=29.4), now=1000)
    assert a == b


def test_fingerprint_tracks_data_and_clock():
    dash = Dashboard(480, 480)
    base = Frame(cpu_load=10.0, cpu_temp=50.0)
    key = dash.fingerprint(base, now=1000)
    assert dash.fingerprint(base, now=1000.4) == key          # 同一秒内不变
    assert dash.fingerprint(base, now=1001) != key            # 方屏画到秒
    assert dash.fingerprint(Frame(cpu_load=10.4), now=1000) == dash.fingerprint(
        Frame(cpu_load=10.0), now=1000)                       # 显示精度内取整
    assert dash.fingerprint(Frame(cpu_load=11.0), now=1000) != key


def test_fingerprint_wide_only_needs_minute():
    """横屏不打秒，同一分钟内同数据应视为同一帧。"""
    dash = Dashboard(960, 360)
    t0 = (1000 // 60) * 60 + 5          # 落在某一分钟的第 5 秒
    a = dash.fingerprint(Frame(cpu_load=10), now=t0)
    b = dash.fingerprint(Frame(cpu_load=10), now=t0 + 30)
    c = dash.fingerprint(Frame(cpu_load=10), now=t0 + 60)
    assert a == b
    assert a != c


# ---------------- 推流前调色（亮度 / 对比度） ----------------

from imaging import enhance_frame  # noqa: E402
from PIL import Image  # noqa: E402


def _gray():
    return Image.new("RGB", (8, 8), (100, 100, 100))


def test_enhance_identity_is_noop():
    im = _gray()
    assert enhance_frame(im, 100, 100) is im


def test_enhance_brightness_moves_value():
    dark = enhance_frame(_gray(), 50, 100).getpixel((0, 0))[0]
    light = enhance_frame(_gray(), 180, 100).getpixel((0, 0))[0]
    assert dark < 100 < light


def test_enhance_contrast_widens_spread():
    im = Image.new("RGB", (2, 1))
    im.putpixel((0, 0), (60, 60, 60))
    im.putpixel((1, 0), (160, 160, 160))
    out = enhance_frame(im, 100, 180)
    dark = out.getpixel((0, 0))[0]
    bright = out.getpixel((1, 0))[0]
    assert dark <= 60 and bright >= 160          # 对比度增强后差距只会变大

