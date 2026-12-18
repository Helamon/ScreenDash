"""画面输出变换 —— 编辑器预览与真机推流共用，保证"所见即所得"。

旋转语义（跟用户直觉对齐）：
  页面永远按"这块屏的正向所见"来设计；rotate 只是把最终画面再转一次输出。
  转完之后如果比例与面板不符，就等比缩放、居中、用页面底色补边，
  这样 360×960 的竖屏也能显示横版内容（上下留边），而不是被拉伸变形。
"""
from __future__ import annotations

import math

from PIL import Image, ImageEnhance

_TRANSPOSE = {
    0: None,
    90: Image.Transpose.ROTATE_270,   # Pillow 的 ROTATE_90 是逆时针 90°
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_90,
}


def rotate_image(im: Image.Image, degrees: int) -> Image.Image:
    """按顺时针角度旋转画面；非 90 的倍数原样返回。"""
    op = _TRANSPOSE.get(int(degrees) % 360)
    return im if op is None else im.transpose(op)


def fit_to_screen(im: Image.Image, size: tuple[int, int], bg: str = "#000000") -> Image.Image:
    """把画面装进 size 指定的画布：比例一致直接 resize，否则等比缩放居中补边。"""
    w, h = int(size[0]), int(size[1])
    if im.size == (w, h):
        return im
    if w <= 0 or h <= 0:
        raise ValueError(f"非法面板尺寸 {size}")
    same_ratio = abs(im.width * h - im.height * w) <= max(1, w // 100)
    if same_ratio:
        return im.resize((w, h), Image.Resampling.LANCZOS)
    scale = min(w / im.width, h / im.height)
    nw = max(1, int(round(im.width * scale)))
    nh = max(1, int(round(im.height * scale)))
    scaled = im.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new(im.mode if im.mode == "RGB" else "RGB", (w, h), bg)
    canvas.paste(scaled, ((w - nw) // 2, (h - nh) // 2))
    return canvas


def output_frame(im: Image.Image, rotate: int = 0,
                 size: tuple[int, int] | None = None, bg: str = "#000000") -> Image.Image:
    """渲染结果 → 屏幕真正会显示的那一帧。"""
    out = rotate_image(im, rotate)
    if size is not None and out.size != size:
        out = fit_to_screen(out, size, bg=bg)
    return out if out.mode == "RGB" else out.convert("RGB")


def enhance_frame(im: Image.Image, brightness: int = 100, contrast: int = 100) -> Image.Image:
    """推流前的整帧提亮/加对比。

    USB 屏没有背光控制，"亮度"只能作用在画面上。Myth.Cool 观感更亮的一部分原因
    就是它在推流前做过类似处理；这里给用户一个可调的口子。
    百分比制：100 = 不变，50 = 减半，200 = 翻倍。
    """
    b = max(40, min(200, int(brightness))) / 100.0
    c = max(40, min(200, int(contrast))) / 100.0
    if b == 1.0 and c == 1.0:
        return im
    out = im
    if b != 1.0:
        out = ImageEnhance.Brightness(out).enhance(b)
    if c != 1.0:
        out = ImageEnhance.Contrast(out).enhance(c)
    return out


def _tile(src: Image.Image, size: tuple[int, int], zoom: float, fx: float, fy: float) -> Image.Image:
    """重复平铺；倍增已绘制区域，避免微小图案逐像素粘贴。"""
    w, h = size
    tw, th = round(src.width * zoom), round(src.height * zoom)
    # 平铺默认原点为左上角；移动对应半个周期。
    ox, oy = round(tw * (fx - .5)) % tw, round(th * (fy - .5)) % th
    out = Image.new("RGBA", size)
    for dx, x in ((0, ox), (tw - ox, 0)):
        for dy, y in ((0, oy), (th - oy, 0)):
            sw, sh = min(w - dx, tw - x), min(h - dy, th - y)
            if sw <= 0 or sh <= 0:
                continue
            box = (x * src.width / tw, y * src.height / th,
                   (x + sw) * src.width / tw, (y + sh) * src.height / th)
            out.paste(src.resize((sw, sh), Image.Resampling.LANCZOS, box), (dx, dy))
    while tw < w:
        out.paste(out.crop((0, 0, min(tw, w - tw), min(th, h))), (tw, 0))
        tw *= 2
    while th < h:
        out.paste(out.crop((0, 0, w, min(th, h - th))), (0, th))
        th *= 2
    return out


def fit_background(src: Image.Image, size: tuple[int, int], bg: dict) -> Image.Image:
    """先适配再缩放，直接反算可见源矩形，4× 放大也不生成巨大的中间帧。"""
    mode = bg.get("fit", "cover")
    zoom = max(1., min(4., float(bg.get("zoom", 1))))
    fx, fy = (max(0., min(1., (float(bg.get(k, 0)) + 1) / 2)) for k in ("panX", "panY"))
    if mode == "tile":
        return _tile(src, size, zoom, fx, fy)
    w, h = size
    sx, sy = w / src.width, h / src.height
    if mode != "stretch":
        sx = sy = min(sx, sy) if mode == "contain" else max(sx, sy)
    tw, th = src.width * sx * zoom, src.height * sy * zoom
    dw, dh = max(1, min(w, round(tw))), max(1, min(h, round(th)))
    sw, sh = src.width * min(1., w / tw), src.height * min(1., h / th)
    x, y = (src.width - sw) * fx, (src.height - sh) * fy
    if (dw, dh) == src.size and sw == src.width and sh == src.height:
        piece = src
    else:
        piece = src.resize((dw, dh), Image.Resampling.LANCZOS,
                           box=(x, y, min(src.width, x + sw), min(src.height, y + sh)))
    if piece.size == size:
        return piece
    canvas = Image.new("RGBA", size)
    canvas.paste(piece, (round((w - dw) * fx), round((h - dh) * fy)))
    return canvas


def temperature_level(bg: dict, data: dict) -> int | None:
    """35~85°C 平滑过渡；未接入传感器时不模拟温度。"""
    v = data.get("cpu.temp")
    if bg.get("reactive") != "cpu.temp" or type(v) not in (float, int) or not math.isfinite(v):
        return None
    return max(0, min(100, round((v - 35) * 2)))


def grade_background(im: Image.Image, bg: dict, level: int | None) -> Image.Image:
    """在合成文字之前调色，保留透明度，不修改缓存的原始帧。"""
    for key, effect in (("saturation", ImageEnhance.Color), ("contrast", ImageEnhance.Contrast),
                        ("brightness", ImageEnhance.Brightness)):
        value = bg.get(key, 100)
        if value != 100:
            im = effect(im).enhance(value / 100)
    if level is not None:
        t = level / 100
        cold, warm = (50, 152, 255), (255, 122, 36)
        lut = []
        for a, b in zip(cold, warm):
            tint = a * (1 - t) + b * t
            lut.extend(min(255, round(v * (.72 + .38 * tint / 255) + tint * .09)) for v in range(256))
        im = im.point(lut + list(range(256)))
    if bg.get("type") in ("图片", "视频", "动图"):
        opacity = bg.get("opacity", 255) * (255 - bg.get("dim", 0)) / 255
        # 背景透明度针对黑色底板。直接 convert('RGB') 会丢掉 alpha，导致旧版透明度无效。
        opaque_video = bg.get("type") == "视频" and bg.get("fit") != "contain"
        if opacity < 255 or (not opaque_video and im.getchannel("A").getextrema()[0] < 255):
            alpha = im.getchannel("A")
            if opacity < 255:
                alpha = alpha.point(lambda v: round(v * opacity / 255))
            out = Image.new("RGBA", im.size, "black")
            out.paste(im, mask=alpha)
            out.putalpha(255)
            return out
    return im
