"""组件渲染引擎：把 Page（页面配置）+ 实时数据渲染成一张 PIL 图像。

与旧版 `render.py` 的区别：版式完全由 JSON 描述，组件可任意增删拖动；
这里只负责"一个组件怎么画"，不关心具体页面长什么样。
"""
from __future__ import annotations

import math
import random
import time
from collections import deque
from functools import lru_cache
from typing import Any
from weakref import ref

from PIL import Image, ImageDraw, ImageOps

from assets import AssetStore
from imaging import fit_background, grade_background, temperature_level
from render import DASH, font, load_color, temp_color
from schema import Page, Widget, is_hex_color, media_type

RGB = tuple[int, int, int]
RGBA = tuple[int, int, int, int]


# --------------------------------------------------------------------------- 颜色
def parse_color(v: Any, default: RGB = (232, 238, 248)) -> RGBA:
    if not isinstance(v, str) or not v.startswith("#"):
        return (*default, 255)
    s = v[1:]
    try:
        if len(s) == 3:
            r, g, b = (int(c * 2, 16) for c in s)
            return (r, g, b, 255)
        if len(s) == 6:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), 255)
        if len(s) == 8:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16))
    except ValueError:
        pass
    return (*default, 255)


def with_alpha(c: RGBA, a: int) -> RGBA:
    return (c[0], c[1], c[2], max(0, min(255, a)))


def _auto_color(mode: str, v: float | None, fixed: RGBA) -> RGBA:
    if v is None:
        return fixed
    if mode == "按温度":
        return (*temp_color(v), 255)
    if mode == "按负载":
        return (*load_color(v), 255)
    return fixed


# --------------------------------------------------------------------------- 取值
def value_of(bind: str, data: dict[str, Any]) -> Any:
    if not bind or bind == "none":
        return None
    return data.get(bind)


def format_value(v: Any, fmt: str = "", unit: str = "") -> str:
    if v is None:
        return DASH
    if isinstance(v, str):
        text = v
    else:
        try:
            text = (fmt or "{:.0f}").format(v) if not isinstance(v, bool) else str(v)
        except (ValueError, IndexError, KeyError):
            text = f"{v}"
    return f"{text}{unit}" if unit else text


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


@lru_cache(maxsize=32)
def _order(length: int, cycle: int) -> tuple[int, ...]:
    # 与文件名、进程和设备无关，等长双屏队列的同一轮使用同一排列。
    indexes = list(range(length))
    random.Random(cycle).shuffle(indexes)
    return tuple(indexes)


def active_background(bg: dict, now: float) -> dict:
    """主背景 + 最多 12 个候选项，按绝对时钟取当前项；不预读其他素材。"""
    if bg.get("type") not in ("动图", "视频", "图片") or not bg.get("path"):
        return bg
    items = bg.get("playlist") or []
    if items:
        length = 1 + min(len(items), 12)
        cycle, i = divmod(int(now // max(5, min(3600, int(bg.get("interval", 30))))), length)
        if bg.get("shuffle"):
            i = _order(length, cycle)[i]
        if i:
            item = items[i - 1]
            bg = {**bg, "path": item["path"], "type": item.get("type", "图片")}
    kind = media_type(bg["path"], bg["type"])
    return bg if kind == bg["type"] else {**bg, "type": kind}


# --------------------------------------------------------------------------- 渲染器
class PageRenderer:
    """一块屏对应一个渲染器；内部维护折线图历史与背景缓存。"""

    def __init__(self, page: Page, store: AssetStore | None = None, scale: int = 1, *, preview: bool = False):
        self.page = page
        self.store = store or AssetStore()
        self.preview = preview
        self.hist: dict[str, deque[float | None]] = {}
        self._bg_key: tuple | None = None
        self._bg: Image.Image | None = None
        self._bg_source = None
        self.media_error = ""
        # 超采样：按 scale 倍渲染（几何与字号一起放大），再交给调用方缩回目标尺寸。
        # 编辑器预览靠它让文字/圆环在高分屏或放大查看时保持锐利。
        self.scale = max(1, int(scale))
        self.draw_page = (page if self.scale == 1
                          else page.scaled(self.scale, self.scale, scale_props=True))
        self.w, self.h = self.draw_page.width, self.draw_page.height

    # -- 背景 ---------------------------------------------------------------
    def _background(self, data: dict[str, Any], now: float) -> Image.Image:
        bg = active_background(self.page.background, now)
        typ = bg.get("type")
        level = temperature_level(bg, data)
        path = bg.get("path") or ""
        src = None
        if typ in ("图片", "动图", "视频") and path:
            if typ == "视频":
                src = self.store.video_frame(path, now, preview=self.preview)
            elif typ == "动图" or path.lower().endswith(".webp"):
                src = self.store.animation_frame(path, now, preview=self.preview)
            else:
                src = self.store.image(path)
            if src is None:
                self.media_error = f"无法读取背景：{path}"
        # 弱引用保留源帧身份而不阻止素材缓存淘汰。源文件替换后自动重绘。
        key = (typ, bg.get("color"), bg.get("color2"), path, bg.get("fit"), bg.get("dim"),
               bg.get("opacity"), bg.get("zoom"), bg.get("panX"), bg.get("panY"), bg.get("brightness"),
               bg.get("contrast"), bg.get("saturation"), level, self.w, self.h)
        same_source = self._bg_source() is src if self._bg_source else src is None
        if same_source and self._bg is not None and key == self._bg_key:
            return self._bg

        if typ == "纯色":
            im = Image.new("RGBA", (self.w, self.h), parse_color(bg.get("color"), (11, 14, 26)))
        elif typ == "渐变":
            im = self._gradient(parse_color(bg.get("color"), (11, 14, 26)),
                                parse_color(bg.get("color2"), (4, 6, 14)))
        elif src is not None:
            im = fit_background(src, (self.w, self.h), bg)
        else:
            im = Image.new("RGBA", (self.w, self.h), "black")
        im = grade_background(im, bg, level)
        self._bg_key, self._bg = key, im
        self._bg_source = ref(src) if src is not None else None
        return im

    def _gradient(self, top: RGBA, bottom: RGBA) -> Image.Image:
        h = max(1, self.h)
        base = Image.new("RGBA", (1, h))
        px = base.load()
        for y in range(h):
            t = y / max(1, h - 1)
            px[0, y] = tuple(int(a + (b - a) * t) for a, b in zip(top, bottom))  # type: ignore[assignment]
        return base.resize((self.w, h), Image.Resampling.BILINEAR)

    # -- 主入口 -------------------------------------------------------------
    def render(self, data: dict[str, Any], now: float | None = None) -> Image.Image:
        now = time.time() if now is None else now
        self.media_error = ""
        # 纯色/渐变背景会命中缓存、返回同一个 Image 对象；组件是直接画在这个对象上的，
        # 不复制就会把上一帧的数值/图形叠在下面，表现为画面重叠、残影。
        im = self._background(data, now)
        if self.draw_page.widgets:
            im = im.copy()
        for w in self.draw_page.sorted_widgets():
            try:
                self._draw(im, w, data, now)
            except Exception:  # noqa: BLE001
                # 单个组件画挂了不能拖垮整帧
                continue
        # 推流/编码都要 3 字节 RGB；背景带 alpha 时统一转一次，避免下游拿到 RGBA
        return im if im.mode == "RGB" else im.convert("RGB")

    def fingerprint(self, data: dict[str, Any], now: float | None = None) -> tuple:
        """同一次渲染的输入指纹，用于跳过完全重复的帧。"""
        now = time.time() if now is None else now
        vals = []
        clock = time.strftime("%H:%M:%S", time.localtime(now))
        for w in self.page.widgets:
            p = w.props
            if w.type in ("text", "arc", "bar", "graph", "ring", "sensorq"):
                for k in ("bind", "bind_outer"):
                    b = p.get(k)
                    if b and b not in ("none", "time", "date", "weekday", "uptime"):
                        v = data.get(b)
                        vals.append(round(v, 2) if isinstance(v, float) else v)
            if w.type == "gif":
                vals.append(int(now * 60))
        bg = active_background(self.page.background, now)
        dynamic = bg.get("type") in ("动图", "视频") or (
            bg.get("type") == "图片" and (bg.get("path") or "").lower().endswith(".webp"))
        return (self.w, self.h, bg.get("type"), bg.get("path"), clock, int(now * 60) if dynamic else 0,
                temperature_level(bg, data), tuple(vals))

    # -- 分发 ---------------------------------------------------------------
    def _draw(self, im: Image.Image, w: Widget, data: dict[str, Any], now: float) -> None:
        deg = int((w.props or {}).get("rotation", 0) or 0) % 360
        if not deg:
            self._draw_into(im, w, data, now, (w.x, w.y))
            return
        # 组件自转：先画到等大的透明层，转完再等比贴回原占位。
        # 这样只改视觉方向，不改变布局盒子，前端拖拽/吸附也不用特殊处理。
        lw, lh = max(1, int(round(w.w))), max(1, int(round(w.h)))
        layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
        self._draw_into(layer, w, data, now, (0.0, 0.0))
        turned = layer.rotate(-deg, expand=True, resample=Image.Resampling.BICUBIC)
        fitted = _fit_image(turned, (lw, lh), "contain")
        im.paste(fitted, (int(round(w.x)), int(round(w.y))), fitted)

    def _draw_into(self, im: Image.Image, w: Widget, data: dict[str, Any], now: float,
                   origin: tuple[float, float]) -> None:
        d = ImageDraw.Draw(im, "RGBA")
        ox, oy = origin
        box = (int(round(ox)), int(round(oy)),
               int(round(ox + w.w)), int(round(oy + w.h)))
        t = getattr(self, f"_d_{w.type}", None)
        if t is None:
            return
        t(im, d, w, box, data, now)

    # -- 文本 ---------------------------------------------------------------
    def _d_text(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        bind = p.get("bind") or "none"
        if bind in ("time", "date", "weekday", "uptime", "none"):
            raw = self._text_value(bind, p, data, now)
            v = None
        else:
            v = value_of(bind, data)
            fmt = p.get("format") or "{:.0f}"
            if not fmt and isinstance(v, (int, float)):
                fmt = "{:.0f}"
            raw = format_value(v, fmt, p.get("unit") or "")
        color = _auto_color(p.get("color_mode") or "固定", _num(v) if v is not None else None,
                            parse_color(p.get("color")))
        size = max(4, int(round(_num(p.get("font_size")) or 24)))
        f = font(size, bool(p.get("bold")), p.get("font_family"))
        _draw_text_in_box(d, box, raw, f, color, p.get("align") or "left",
                          p.get("valign") or "middle", int(_num(p.get("letter_spacing"))))

    def _text_value(self, bind: str, p: dict, data: dict, now: float) -> str:
        if bind == "none":
            return str(p.get("text") or "")
        if bind in ("time", "date"):
            # 从数值绑定切换时会保留 {:.0f} 等格式；strftime 会把它当作普通文字。
            default = "%H:%M" if bind == "time" else "%m/%d"
            fmt = p.get("format") or default
            if "{" in fmt and "}" in fmt:
                fmt = default
            local = time.localtime(now)
            try:
                return time.strftime(fmt, local)
            except ValueError:
                return time.strftime(default, local)
        if bind == "weekday":
            return "星期" + "一二三四五六日"[time.localtime(now).tm_wday]
        if bind == "uptime":
            secs = int(time.time() - _boot_time())
            return f"{secs // 86400}天{secs % 86400 // 3600}小时"
        v = data.get(bind)
        return "" if v is None else str(v)

    # -- 时钟 ---------------------------------------------------------------
    def _d_clock(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        text = time.strftime(p.get("pattern") or "%H:%M", time.localtime(now))
        f = font(max(4, int(_num(p.get("font_size")) or 40)), bool(p.get("bold")), p.get("font_family"))
        _draw_text_in_box(d, box, text, f, parse_color(p.get("color")), p.get("align") or "left", "middle", 0)

    # -- 环形 ---------------------------------------------------------------
    def _d_arc(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        v = value_of(p.get("bind") or "none", data)
        mx = _num(p.get("max")) or 100.0
        ratio = 0.0 if v is None else max(0.0, min(1.0, _num(v) / mx))
        width = max(1, int(_num(p.get("width")) or 12))
        start = _num(p.get("start_angle")) if p.get("start_angle") is not None else 135.0
        sweep = _num(p.get("sweep")) if p.get("sweep") is not None else 270.0
        track = parse_color(p.get("track_color"), (28, 34, 52))
        fg = _auto_color(p.get("color_mode") or "固定", _num(v) if v is not None else None,
                         parse_color(p.get("color")))
        # 让出线宽，避免被裁掉
        inset = width / 2 + 1
        x0, y0, x1, y1 = box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset
        if x1 - x0 < 4 or y1 - y0 < 4:
            return
        d.arc((x0, y0, x1, y1), start, start + sweep, fill=track, width=width)
        if ratio <= 0:
            return
        end = start + sweep * ratio
        d.arc((x0, y0, x1, y1), start, end, fill=fg, width=width)
        if p.get("round_cap", True):
            r = width / 2
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            # Pillow 的弧线向内描边，端点要落在描边中心。
            rx, ry = (x1 - x0 - width) / 2, (y1 - y0 - width) / 2
            for ang in (start, end):
                a = math.radians(ang)
                px, py = cx + rx * math.cos(a), cy + ry * math.sin(a)
                d.ellipse((px - r, py - r, px + r, py + r), fill=fg)

    # -- 双环 ---------------------------------------------------------------
    def _d_ring(self, im, d, w: Widget, box, data, now) -> None:
        p = dict(w.props)
        width = max(1, int(_num(p.get("width")) or 12))
        gap = max(0, int(_num(p.get("gap")) or 8))
        mx = _num(p.get("max")) or 100.0
        start = _num(p.get("start_angle")) if p.get("start_angle") is not None else 135.0
        sweep = _num(p.get("sweep")) if p.get("sweep") is not None else 270.0
        track = parse_color(p.get("track_color"), (28, 34, 52))

        outer = dict(p, bind=p.get("bind_outer"), color=p.get("color_outer"), width=width)
        inner = dict(p, bind=p.get("bind"), color=p.get("color"), width=width, sweep=sweep)
        # 外环占满，内环缩进
        self._ring_arc(d, box, outer, mx, start, sweep, track, data)
        inset = width + gap
        inner_box = (box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset)
        if inner_box[2] - inner_box[0] > 8:
            self._ring_arc(d, inner_box, inner, mx, start, sweep, track, data)

    def _ring_arc(self, d, box, p, mx, start, sweep, track, data) -> None:
        v = value_of(p.get("bind") or "none", data)
        mx = _num(p.get("max")) or mx or 100.0
        ratio = 0.0 if v is None else max(0.0, min(1.0, _num(v) / mx))
        width = max(1, int(_num(p.get("width")) or 12))
        fg = _auto_color(p.get("color_mode") or "固定", _num(v) if v is not None else None,
                         parse_color(p.get("color"), (34, 211, 238)))
        inset = width / 2 + 1
        x0, y0, x1, y1 = box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset
        if x1 - x0 < 4 or y1 - y0 < 4:
            return
        d.arc((x0, y0, x1, y1), start, start + sweep, fill=track, width=width)
        if ratio > 0:
            d.arc((x0, y0, x1, y1), start, start + sweep * ratio, fill=fg, width=width)

    # -- 进度条 -------------------------------------------------------------
    def _d_bar(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        v = value_of(p.get("bind") or "none", data)
        mx = _num(p.get("max")) or 100.0
        ratio = 0.0 if v is None else max(0.0, min(1.0, _num(v) / mx))
        fg = _auto_color(p.get("color_mode") or "固定", _num(v) if v is not None else None,
                         parse_color(p.get("color"), (59, 130, 246)))
        track = parse_color(p.get("track_color"), (28, 34, 52))
        radius = max(0, min(int(_num(p.get("radius")) or 0), min(box[2] - box[0], box[3] - box[1]) // 2))
        d.rounded_rectangle(box, radius=radius, fill=track)
        if ratio <= 0:
            return
        if p.get("vertical"):
            h = int((box[3] - box[1]) * ratio)
            d.rounded_rectangle((box[0], box[3] - h, box[2], box[3]), radius=radius, fill=fg)
        else:
            wpx = int((box[2] - box[0]) * ratio)
            if wpx >= 1:
                d.rounded_rectangle((box[0], box[1], box[0] + wpx, box[3]), radius=radius, fill=fg)

    # -- 折线图 -------------------------------------------------------------
    def _d_graph(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        bind = p.get("bind") or "none"
        n = max(8, int(_num(p.get("points")) or 60))
        h = self.hist.get(bind)
        if h is None or h.maxlen != n:
            # 用户改了采样点数：重建队列但保留已有历史（否则旧长度会一直生效）
            old = list(h) if h is not None else []
            h = deque(old[-n:], maxlen=n)
            self.hist[bind] = h
        if bind != "none":
            v = data.get(bind)
            h.append(_num(v) if v is not None else None)
        else:
            h.append(None)
        pts = list(h)
        if not any(x is not None for x in pts):
            return
        mx = _num(p.get("max")) or 100.0
        if p.get("auto_scale"):
            mx = max(1.0, max((x for x in pts if x is not None), default=1.0))
        color = parse_color(p.get("color"), (34, 211, 238))
        lw = max(1, int(_num(p.get("line_width")) or 2))
        if p.get("grid"):
            gc = parse_color(p.get("grid_color"), (35, 43, 66))
            for i in range(1, 4):
                gy = box[1] + (box[3] - box[1]) * i / 4
                d.line((box[0], gy, box[2], gy), fill=gc, width=1)

        bw, bh = box[2] - box[0], box[3] - box[1]
        step = bw / max(1, n - 1)
        coords: list[tuple[float, float]] = []
        for i, val in enumerate(pts):
            if val is None:
                continue
            x = box[0] + i * step
            y = box[3] - bh * max(0.0, min(1.0, val / mx))
            coords.append((x, y))
        if len(coords) < 2:
            return
        if p.get("fill"):
            poly = coords + [(coords[-1][0], box[3]), (coords[0][0], box[3])]
            a = max(0, min(255, int(_num(p.get("fill_alpha")) or 60)))
            layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
            ImageDraw.Draw(layer).polygon(poly, fill=with_alpha(color, a))
            im.alpha_composite(layer)
            d = ImageDraw.Draw(im, "RGBA")
        d.line(coords, fill=color, width=lw, joint="curve")

    # -- 静态图 -------------------------------------------------------------
    def _d_image(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        src = self.store.image(p.get("path") or "")
        if src is None:
            if p.get("path"):
                self.media_error = f"无法读取图片：{p['path']}"
            _placeholder(d, box, (60, 70, 100))
            return
        _paste_fit(im, src, box, p.get("fit") or "contain",
                   int(_num(p.get("opacity")) if p.get("opacity") is not None else 255),
                   p.get("tint") or "")

    def _d_gif(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        path = p.get("path") or ""
        speed = _num(p.get("speed")) or 1.0
        read = self.store.video_frame if media_type(path, "动图") == "视频" else self.store.animation_frame
        pick = read(path, now * speed, preview=self.preview)
        if pick is None:
            if path:
                self.media_error = f"无法读取动态素材：{path}"
            _placeholder(d, box, (60, 70, 100))
            return
        _paste_fit(im, pick, box, p.get("fit") or "contain",
                   int(_num(p.get("opacity")) if p.get("opacity") is not None else 255), "")

    # -- 基础形状 -----------------------------------------------------------
    def _d_rect(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        fill = with_alpha(parse_color(p.get("fill"), (20, 26, 42)),
                          int(_num(p.get("fill_alpha")) if p.get("fill_alpha") is not None else 255))
        outline = parse_color(p.get("outline"), (46, 56, 82))
        ow = max(0, int(_num(p.get("outline_width")) or 0))
        radius = max(0, min(int(_num(p.get("radius")) or 0), min(box[2] - box[0], box[3] - box[1]) // 2))
        if fill[3] < 255:
            layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
            ImageDraw.Draw(layer).rounded_rectangle(box, radius=radius, fill=fill)
            im.alpha_composite(layer)
            d = ImageDraw.Draw(im, "RGBA")
        else:
            d.rounded_rectangle(box, radius=radius, fill=fill)
        if ow > 0:
            d.rounded_rectangle(box, radius=radius, outline=outline, width=ow)

    def _d_line(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        thick = max(1, int(_num(p.get("thickness")) or 2))
        cy = (box[1] + box[3]) // 2
        d.rectangle((box[0], cy - thick // 2, box[2], cy - thick // 2 + thick),
                    fill=parse_color(p.get("fill"), (46, 56, 82)))

    # -- 数值卡片 -----------------------------------------------------------
    def _d_sensorq(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        radius = max(0, min(int(_num(p.get("radius")) or 0), min(box[2] - box[0], box[3] - box[1]) // 2))
        d.rounded_rectangle(box, radius=radius, fill=parse_color(p.get("fill"), (20, 26, 42)))
        pad = max(6, int((box[2] - box[0]) * 0.08))
        title = str(p.get("title") or "")
        if title:
            tf = font(max(4, int(_num(p.get("title_size")) or 18)), False, p.get("font_family"))
            d.text((box[0] + pad, box[1] + pad), title, font=tf,
                   fill=parse_color(p.get("title_color"), (138, 147, 168)))
        v = value_of(p.get("bind") or "none", data)
        txt = format_value(v, p.get("format") or "{:.0f}", p.get("unit") or "")
        vf = font(max(4, int(_num(p.get("value_size")) or 40)), True, p.get("font_family"))
        color = _auto_color(p.get("color_mode") or "固定", _num(v) if v is not None else None,
                            parse_color(p.get("color")))
        tb = d.textbbox((0, 0), txt, font=vf)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        d.text((box[0] + pad, box[3] - pad - th - tb[1]), txt, font=vf, fill=color)

    # -- 图标 ---------------------------------------------------------------
    def _d_icon(self, im, d, w: Widget, box, data, now) -> None:
        p = w.props
        _draw_icon(d, box, p.get("kind") or "cpu", parse_color(p.get("color"), (34, 211, 238)),
                   max(1, int(_num(p.get("thickness")) or 3)))


# --------------------------------------------------------------------------- 绘制辅助
def _boot_time() -> float:
    import psutil

    try:
        return psutil.boot_time()
    except Exception:  # noqa: BLE001
        return time.time()


def _draw_text_in_box(d: ImageDraw.ImageDraw, box, text: str, f, color: RGBA,
                      align: str, valign: str, spacing: int = 0) -> None:
    if not text:
        return
    bw, bh = box[2] - box[0], box[3] - box[1]
    if spacing and len(text) > 1:
        # 字距：逐字绘制
        widths = [d.textbbox((0, 0), ch, font=f)[2] for ch in text]
        total = sum(widths) + spacing * (len(text) - 1)
        x = box[0] + (0 if align == "left" else (bw - total) / 2 if align == "center" else bw - total)
        for ch, cw in zip(text, widths):
            tb = d.textbbox((0, 0), ch, font=f)
            ty = box[1] + (bh - (tb[3] - tb[1])) / 2 - tb[1] if valign == "middle" else (
                box[1] - tb[1] if valign == "top" else box[3] - tb[3])
            d.text((x, ty), ch, font=f, fill=color)
            x += cw + spacing
        return
    tb = d.textbbox((0, 0), text, font=f)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    x = box[0] if align == "left" else (box[0] + (bw - tw) / 2 if align == "center" else box[2] - tw)
    y = box[1] + (bh - th) / 2 - tb[1] if valign == "middle" else (
        box[1] - tb[1] if valign == "top" else box[3] - th - tb[1])
    d.text((x, y), text, font=f, fill=color)


def _placeholder(d: ImageDraw.ImageDraw, box, color: RGB) -> None:
    d.rectangle(box, outline=(*color, 255), width=1)
    d.line((box[0], box[1], box[2], box[3]), fill=(*color, 120))
    d.line((box[0], box[3], box[2], box[1]), fill=(*color, 120))


def _fit_image(src: Image.Image, size: tuple[int, int], mode: str, opacity: int = 255) -> Image.Image:
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    _paste_into(canvas, src, (0, 0, size[0], size[1]), mode, opacity, "")
    return canvas


def _paste_fit(im: Image.Image, src: Image.Image, box, mode: str, opacity: int, tint: str) -> None:
    _paste_into(im, src, box, mode, opacity, tint)


def _paste_into(im: Image.Image, src: Image.Image, box, mode: str, opacity: int, tint: str) -> None:
    bw, bh = box[2] - box[0], box[3] - box[1]
    if bw <= 0 or bh <= 0:
        return
    src = src.convert("RGBA")
    if tint and is_hex_color(tint) and len(tint) == 7:
        tinted = Image.new("RGBA", src.size, parse_color(tint))
        tinted.putalpha(src.getchannel("A"))
        src = tinted
    if opacity < 255:
        src = src.copy()
        a = src.getchannel("A").point(lambda v: v * max(0, min(255, opacity)) // 255)
        src.putalpha(a)

    if mode == "stretch":
        piece = src.resize((max(1, bw), max(1, bh)), Image.Resampling.LANCZOS)
        im.alpha_composite(piece, (box[0], box[1]))
        return
    if mode == "tile":
        for y in range(box[1], box[3], src.height):
            for x in range(box[0], box[2], src.width):
                im.alpha_composite(src, (x, y))
        return
    if mode == "cover":
        piece = ImageOps.fit(src, (max(1, bw), max(1, bh)), Image.Resampling.LANCZOS)
        im.alpha_composite(piece, (box[0], box[1]))
        return
    # contain
    ratio = min(bw / src.width, bh / src.height)
    nw, nh = max(1, int(src.width * ratio)), max(1, int(src.height * ratio))
    piece = src.resize((nw, nh), Image.Resampling.LANCZOS)
    im.alpha_composite(piece, (box[0] + (bw - nw) // 2, box[1] + (bh - nh) // 2))


def _draw_icon(d: ImageDraw.ImageDraw, box, kind: str, color: RGBA, lw: int) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if w < 6 or h < 6:
        return
    s = min(w, h)
    cx, cy = x0 + w / 2, y0 + h / 2

    if kind == "cpu":
        m = s * 0.18
        d.rounded_rectangle((x0 + m, y0 + m, x1 - m, y1 - m), radius=s * 0.08, outline=color, width=lw)
        d.rounded_rectangle((cx - s * 0.14, cy - s * 0.14, cx + s * 0.14, cy + s * 0.14),
                            radius=s * 0.04, outline=color, width=lw)
        for i in range(3):
            off = s * (0.12 + i * 0.13)
            d.line((x0 + m, y0 + m + off, x0 + m * 0.4, y0 + m + off), fill=color, width=lw)
            d.line((x1 - m, y0 + m + off, x1 - m * 0.4, y0 + m + off), fill=color, width=lw)
            d.line((x0 + m + off, y0 + m, x0 + m + off, y0 + m * 0.4), fill=color, width=lw)
            d.line((x0 + m + off, y1 - m, x0 + m + off, y1 - m * 0.4), fill=color, width=lw)
    elif kind == "gpu":
        d.rounded_rectangle((x0 + s * 0.08, y0 + s * 0.26, x1 - s * 0.08, y1 - s * 0.26),
                            radius=s * 0.06, outline=color, width=lw)
        d.ellipse((cx - s * 0.12, cy - s * 0.12, cx + s * 0.12, cy + s * 0.12), outline=color, width=lw)
        d.line((x0 + s * 0.08, y1 - s * 0.16, x1 - s * 0.08, y1 - s * 0.16), fill=color, width=lw)
    elif kind == "ram":
        d.rounded_rectangle((x0 + s * 0.06, y0 + s * 0.3, x1 - s * 0.06, y1 - s * 0.3),
                            radius=s * 0.04, outline=color, width=lw)
        for i in range(4):
            bx = x0 + s * (0.16 + i * 0.17)
            d.rectangle((bx, cy - s * 0.1, bx + s * 0.09, cy + s * 0.1), outline=color, width=lw)
    elif kind == "fan":
        d.ellipse((x0 + s * 0.1, y0 + s * 0.1, x1 - s * 0.1, y1 - s * 0.1), outline=color, width=lw)
        for i in range(4):
            a = math.radians(45 + i * 90)
            d.line((cx, cy, cx + s * 0.28 * math.cos(a), cy + s * 0.28 * math.sin(a)), fill=color, width=lw)
        d.ellipse((cx - s * 0.06, cy - s * 0.06, cx + s * 0.06, cy + s * 0.06), fill=color)
    elif kind == "net":
        d.line((cx, y1 - s * 0.12, cx, y0 + s * 0.12), fill=color, width=lw)
        d.line((cx - s * 0.16, y0 + s * 0.3, cx, y0 + s * 0.12), fill=color, width=lw)
        d.line((cx + s * 0.16, y0 + s * 0.3, cx, y0 + s * 0.12), fill=color, width=lw)
        d.line((x0 + s * 0.14, y1 - s * 0.12, x1 - s * 0.14, y1 - s * 0.12), fill=color, width=lw)
    elif kind == "disk":
        d.ellipse((x0 + s * 0.14, y0 + s * 0.12, x1 - s * 0.14, y0 + s * 0.32), outline=color, width=lw)
        d.line((x0 + s * 0.14, y0 + s * 0.22, x0 + s * 0.14, y1 - s * 0.22), fill=color, width=lw)
        d.line((x1 - s * 0.14, y0 + s * 0.22, x1 - s * 0.14, y1 - s * 0.22), fill=color, width=lw)
        d.arc((x0 + s * 0.14, y1 - s * 0.42, x1 - s * 0.14, y1 - s * 0.02), 0, 180, fill=color, width=lw)
    else:  # temp
        d.rounded_rectangle((cx - s * 0.07, y0 + s * 0.1, cx + s * 0.07, y1 - s * 0.26),
                            radius=s * 0.07, outline=color, width=lw)
        d.ellipse((cx - s * 0.16, y1 - s * 0.36, cx + s * 0.16, y1 - s * 0.04), outline=color, width=lw)
        d.line((cx, y0 + s * 0.28, cx, y1 - s * 0.26), fill=color, width=max(1, lw - 1))
