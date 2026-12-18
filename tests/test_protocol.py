"""协议与编码层单元测试（不访问真实硬件）。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import msdisplay  # noqa: E402

TRAILER = bytes([0xFF, 0xC0, 0, 0, 0, 0, 0, 0])


def test_pack_frame_header_layout():
    body = b"\x11" * 16
    f = msdisplay.MSDisplay.pack_frame(480, 480, body)
    assert f[:4] == b"\xff\x00\x00\x00"
    assert f[4] == 0
    assert f[5] == (480 >> 4) & 0xFF
    assert f[6] == ((480 & 0x0F) << 4) | ((480 >> 8) & 0x0F)
    assert f[7] == 480 & 0xFF
    assert f[8 : 8 + 16] == body
    assert f[-8:] == TRAILER
    assert len(f) == 8 + len(body) + 8


def test_pack_frame_360x960():
    f = msdisplay.MSDisplay.pack_frame(360, 960, b"")
    assert f[5] == (360 >> 4) & 0xFF
    assert f[6] == ((360 & 0x0F) << 4) | ((960 >> 8) & 0x0F)
    assert f[7] == 960 & 0xFF


@pytest.mark.parametrize("w,h", [(0, 480), (480, 0), (4096, 480), (480, 4096)])
def test_pack_frame_rejects_out_of_range(w, h):
    with pytest.raises(ValueError):
        msdisplay.MSDisplay.pack_frame(w, h, b"")


def test_bgr888_length_and_byte_order():
    rgb = bytes([255, 0, 0] * 4)  # 4 个纯红像素
    out = msdisplay.rgb_to_bgr888(rgb)
    assert len(out) == 12
    # RGB(255,0,0) -> BGR(0,0,255)，255 被转义成 0xFE
    assert out[:3] == bytes([0x00, 0x00, 0xFE])


def test_bgr888_escape_only_ff():
    rgb = bytes([1, 2, 254])
    assert msdisplay.rgb_to_bgr888(rgb) == bytes([254, 2, 1])


def test_uyvy_length_and_gray():
    w, h = 4, 2
    rgb = bytes([128, 128, 128]) * (w * h)
    out = msdisplay.rgb_to_uyvy(rgb, w, h)
    assert len(out) == w * h * 2
    # 中灰：Y 约 128，U/V 约 128（±2 的取整误差）
    for i in range(0, len(out), 4):
        u, y0, v, y1 = out[i : i + 4]
        assert abs(y0 - 128) <= 2 and abs(y1 - 128) <= 2
        assert abs(u - 128) <= 2 and abs(v - 128) <= 2


def test_uyvy_odd_width_rejected():
    with pytest.raises(ValueError):
        msdisplay.rgb_to_uyvy(bytes(3 * 3 * 2), 3, 2)


def test_encode_dispatch():
    w = h = 2
    rgb = bytes([10, 20, 30]) * (w * h)
    assert len(msdisplay.encode(rgb, w, h, msdisplay.COLOR_BGR888)) == w * h * 3
    assert len(msdisplay.encode(rgb, w, h, msdisplay.COLOR_UYVY)) == w * h * 2
    with pytest.raises(ValueError):
        msdisplay.encode(rgb, w, h, 0x99)


def test_vic_and_model_tables():
    assert msdisplay.VIC_TABLE[(480, 480)] == 0x8F
    assert msdisplay.VIC_TABLE[(360, 960)] == 0xA0
    assert msdisplay.PANEL_MODELS["VMAXB01"] == (480, 480)
    # MCVKC03 = 瓦尔基里 VK03：设计上是 960x360 横版，固件实际流是 360x960 竖版
    assert msdisplay.PANEL_MODELS["MCVKC03"] == (960, 360)
    assert msdisplay.PANEL_STREAM["MCVKC03"] == (360, 960)
    assert msdisplay.PANEL_ROTATE["MCVKC03"] == 90
    assert msdisplay.VIC_TABLE[msdisplay.PANEL_STREAM["MCVKC03"]] == 0xA0


def test_init_stream_rejects_unknown_resolution():
    """未知分辨率必须报错，而不是退回 VIC=0（会 10Hz 整屏闪烁）。"""
    dev = msdisplay.MSDisplay.__new__(msdisplay.MSDisplay)
    dev.name = "fake"
    dev.chip_id = 0x9132
    with pytest.raises(ValueError, match="VIC"):
        dev.init_stream(123, 456)


def _fake_dev(edid: bytes) -> msdisplay.MSDisplay:
    dev = msdisplay.MSDisplay.__new__(msdisplay.MSDisplay)
    dev.name = "fake"
    dev.panel = None
    dev.usb_serial = "test"
    dev.xdata_read = lambda addr: 0
    dev.xdata_read_n = lambda addr, n: edid[:n]
    return dev


def _make_edid(model: bytes, offset: int = 108) -> bytes:
    edid = bytearray(128)
    edid[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    block = bytearray(18)
    block[0:3] = b"\x00\x00\x00"
    block[3] = 0xFC
    block[5 : 5 + len(model)] = model
    block[5 + len(model)] = 0x0A
    edid[offset : offset + 18] = block
    edid[127] = (-sum(edid[:127])) & 0xFF  # 补 checksum
    return bytes(edid)


def test_read_model_at_90():
    dev = _fake_dev(_make_edid(b"VMAXB01", 90))
    assert dev.read_model() == "VMAXB01"


def test_read_model_at_108():
    dev = _fake_dev(_make_edid(b"MCVKC03", 108))
    assert dev.read_model() == "MCVKC03"


def test_read_model_bad_checksum():
    edid = bytearray(_make_edid(b"VMAXB01", 90))
    edid[127] ^= 0xFF
    assert _fake_dev(bytes(edid)).read_model() == ""


def test_read_model_bad_header():
    assert _fake_dev(bytes(128)).read_model() == ""
