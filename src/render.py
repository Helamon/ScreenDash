"""双屏仪表盘渲染。

设计要点（为帧率服务）：
  1. 静态层（底纹、轨道、标签）只画一次并缓存，每帧仅合成动态内容。
  2. 坐标按“设计稿尺寸”分别做横纵缩放，竖屏不会因为短边缩小而整体缩水。
  3. 同一套代码适配方形 480×480 与竖屏 360×960，未知尺寸走等比兜底。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# 仅使用系统已有字体，不随程序分发 Windows 字库或其子集。
# 每个字体族提供 (常规路径, 加粗路径)；None 表示回退到雅黑。
# 新增本机字体：在 FONT_FAMILIES 里注册。
# ---------------------------------------------------------------------------
FONT_FAMILIES: dict[str, tuple[str | None, str | None]] = {
    "微软雅黑": (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc"),
    "微软雅黑 UI": (r"C:\Windows\Fonts\msyhl.ttc", r"C:\Windows\Fonts\msyhbd.ttc"),
    "黑体": (r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simhei.ttf"),
    "宋体": (r"C:\Windows\Fonts\simsun.ttc", r"C:\Windows\Fonts\simsun.ttc"),
    "楷体": (r"C:\Windows\Fonts\simkai.ttf", r"C:\Windows\Fonts\simkai.ttf"),
    "仿宋": (r"C:\Windows\Fonts\simfang.ttf", r"C:\Windows\Fonts\simfang.ttf"),
    "等线": (r"C:\Windows\Fonts\Deng.ttf", r"C:\Windows\Fonts\Dengb.ttf"),
    "等线 Light": (r"C:\Windows\Fonts\DengL.ttf", r"C:\Windows\Fonts\Deng.ttf"),
    "方正舒体": (r"C:\Windows\Fonts\FZSTK.TTF", r"C:\Windows\Fonts\FZSTK.TTF"),
    "方正姚体": (r"C:\Windows\Fonts\FZYTK.TTF", r"C:\Windows\Fonts\FZYTK.TTF"),
    "华文彩云": (r"C:\Windows\Fonts\STCAIYUN.TTF", r"C:\Windows\Fonts\STCAIYUN.TTF"),
    "华文琥珀": (r"C:\Windows\Fonts\STHUPO.TTF", r"C:\Windows\Fonts\STHUPO.TTF"),
    "华文楷体": (r"C:\Windows\Fonts\STKAITI.TTF", r"C:\Windows\Fonts\STKAITI.TTF"),
    "华文隶书": (r"C:\Windows\Fonts\STLITI.TTF", r"C:\Windows\Fonts\STLITI.TTF"),
    "华文宋体": (r"C:\Windows\Fonts\STSONG.TTF", r"C:\Windows\Fonts\STSONG.TTF"),
    "Arial": (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    "Times New Roman": (r"C:\Windows\Fonts\times.ttf", r"C:\Windows\Fonts\timesbd.ttf"),
    "Consolas": (r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\consolab.ttf"),
}

# 默认字体族（历史数据没有 font_family 时使用）
DEFAULT_FONT_FAMILY = "微软雅黑"

# 编辑器可选的字体列表（与 FONT_FAMILIES 键一致）
FONT_CHOICES = list(FONT_FAMILIES.keys())

FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"


# 雅黑缺失时的回退（分发到精简系统时可能没有）
FONT_BOLD_FALLBACK = (r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\arialbd.ttf")
FONT_REG_FALLBACK = (r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\arial.ttf")

BG_TOP = (11, 14, 26)
BG_BOTTOM = (4, 6, 14)
CYAN = (34, 211, 238)
BLUE = (59, 130, 246)
ORANGE = (249, 115, 22)
RED = (239, 68, 68)
GREEN = (34, 197, 94)
MUTED = (110, 120, 145)
TEXT = (232, 238, 248)
TRACK = (28, 34, 52)
CARD = (20, 26, 42)
CARD_EDGE = (46, 56, 82)

DASH = "--"


@lru_cache(maxsize=256)
def font(size: int, bold: bool = False, family: str | None = None):
    """依次尝试指定字体、系统默认中文字体和后备字体。"""
    if family and family in FONT_FAMILIES:
        path = FONT_FAMILIES[family][1] if bold else FONT_FAMILIES[family][0]
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            pass
    candidates = (
        (FONT_BOLD if bold else FONT_REG),
        *(FONT_BOLD_FALLBACK if bold else FONT_REG_FALLBACK),
    )
    for path in candidates:
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default()


def temp_color(v: float | None) -> tuple[int, int, int]:
    if v is None:
        return MUTED
    if v < 60:
        return CYAN
    if v < 75:
        return GREEN
    if v < 85:
        return ORANGE
    return RED


def load_color(v: float | None) -> tuple[int, int, int]:
    if v is None:
        return MUTED
    return CYAN if v < 70 else (ORANGE if v < 90 else RED)


def _gradient(w: int, h: int) -> Image.Image:
    base = Image.new("RGB", (1, h))
    d = ImageDraw.Draw(base)
    for y in range(h):
        t = y / max(1, h - 1)
        d.point((0, y), tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    return base.resize((w, h), Image.Resampling.BILINEAR)


@dataclass
class Frame:
    """一次渲染所需的全部数据。None 表示该项未知，渲染为 --。"""

    cpu_load: float | None = 0.0
    cpu_temp: float | None = None
    cpu_freq: float | None = 0.0
    cpu_power: float | None = None
    gpu_load: float | None = None
    gpu_temp: float | None = None
    gpu_clock: float | None = None
    gpu_power: float | None = None
    gpu_mem_used: float | None = None
    gpu_mem_total: float | None = None
    ram_load: float | None = 0.0
    ram_used: float | None = None
    net_up: float | None = None
    net_down: float | None = None
    fps: float | None = None


# 这些字段在界面上按 1 位小数显示，指纹也保留 1 位；其余按整数显示。
_FP_TENTH = frozenset({"ram_used", "net_up", "net_down"})


def _pct(v: float | None) -> str:
    return DASH if v is None else f"{v:.0f}%"


class Dashboard:
    """单块屏的渲染器；静态层按面板尺寸缓存。"""

    #: 设计稿尺寸，决定坐标缩放比例
    DESIGN = {(480, 480): (480, 480), (360, 960): (360, 960), (960, 360): (960, 360)}

    def __init__(self, width: int, height: int):
        self.w, self.h = width, height
        dw, dh = self.DESIGN.get((width, height), (width, height))
        self.kx = width / dw
        self.ky = height / dh
        self.kt = min(self.kx, self.ky)  # 字号/线宽用较小者，避免被拉伸
        self.tall = height > width * 1.2
        self.wide = width > height * 1.2
        self._static: Image.Image | None = None

    # 坐标缩放
    def x(self, v: float) -> int:
        return int(round(v * self.kx))

    def y(self, v: float) -> int:
        return int(round(v * self.ky))

    def t(self, v: float) -> int:
        return max(1, int(round(v * self.kt)))

    def pt(self, px: float, py: float) -> tuple[int, int]:
        return self.x(px), self.y(py)

    # ---------------------------------------------------------------- 静态层
    def static_layer(self) -> Image.Image:
        if self._static is not None:
            return self._static
        im = _gradient(self.w, self.h)
        d = ImageDraw.Draw(im)
        if self.wide:
            # 冷头屏横置：左/中两块负载环，右侧数据卡片
            for cx in (150, 392):
                r = 96
                d.ellipse((self.x(cx - r), self.y(196 - r), self.x(cx + r), self.y(196 + r)),
                          outline=TRACK, width=self.t(12))
            d.rounded_rectangle((self.x(536), self.y(72), self.x(936), self.y(304)),
                                radius=self.t(18), fill=CARD, outline=CARD_EDGE, width=self.t(2))
        elif self.tall:
            # 三张卡片：CPU / GPU / 内存
            for top, hh in ((88, 300), (404, 300), (720, 216)):
                d.rounded_rectangle(
                    (self.x(22), self.y(top), self.x(338), self.y(top + hh)),
                    radius=self.t(20), fill=CARD, outline=CARD_EDGE, width=self.t(2),
                )
        else:
            for cx in (126, 354):
                r = 96
                d.ellipse(
                    (self.x(cx - r), self.y(200 - r), self.x(cx + r), self.y(200 + r)),
                    outline=TRACK, width=self.t(13),
                )
            for i in range(3):
                yy = 362 + i * 34
                d.rounded_rectangle(
                    (self.x(26), self.y(yy), self.x(454), self.y(yy + 8)),
                    radius=self.t(4), fill=TRACK,
                )
        self._static = im
        return im

    # ---------------------------------------------------------------- 指纹
    def fingerprint(self, f: Frame, now: float | None = None) -> tuple:
        """返回渲染输入指纹：只要指纹不变，渲染出的像素就一定不变。

        推流线程用它跳过静止帧的重绘（传感器只有 1Hz，30fps 里绝大多数帧是重复的）。
        浮点按各处显示精度取整，避免最后一位抖动导致永不命中。
        """
        if now is None:
            now = time.time()
        lt = time.localtime(now)
        if self.wide:
            # 横屏只画到分钟
            clock = (time.strftime("%H:%M", lt), time.strftime("%m/%d", lt))
        elif self.tall:
            clock = (time.strftime("%H:%M", lt),)
        else:
            clock = (time.strftime("%H:%M:%S", lt),)
        vals = []
        for key in f.__dataclass_fields__:
            if key == "fps":
                # 实测帧率随时间漂移，若纳入指纹会永远判定"有变化"而失去跳帧；
                # 心跳重绘时它自然会刷新。
                continue
            v = getattr(f, key)
            if isinstance(v, float):
                v = round(v, 1) if key in _FP_TENTH else round(v)
            vals.append(v)
        return (self.w, self.h) + clock + tuple(vals)

    # ------------------------------------------------------------------ 渲染
    def render(self, f: Frame, now: float | None = None) -> Image.Image:
        if now is None:
            now = time.time()
        im = self.static_layer().copy()
        d = ImageDraw.Draw(im)
        if self.wide:
            self._render_wide(d, f, now)
        elif self.tall:
            self._render_tall(d, f, now)
        else:
            self._render_square(d, f, now)
        return im

    # --------------------------------------------------------- 横屏（冷头屏）
    def _render_wide(self, d: ImageDraw.ImageDraw, f: Frame, now: float) -> None:
        d.text((self.x(24), self.y(28)), time.strftime("%H:%M", time.localtime(now)),
               font=font(self.t(40), True), fill=TEXT, anchor="lt")
        d.text((self.x(150), self.y(40)), time.strftime("%m/%d", time.localtime(now)),
               font=font(self.t(18)), fill=MUTED, anchor="lt")

        for cx, temp, load, label in (
            (150, f.cpu_temp, f.cpu_load, "CPU"),
            (392, f.gpu_temp, f.gpu_load, "GPU"),
        ):
            cy, r = 196, 96
            frac = 0.0 if load is None else max(0.0, min(1.0, load / 100.0))
            if frac > 0.004:
                d.arc((self.x(cx - r), self.y(cy - r), self.x(cx + r), self.y(cy + r)),
                      135, 135 + frac * 270, fill=temp_color(temp), width=self.t(12))
            d.text((self.x(cx), self.y(cy - 16)), DASH if temp is None else f"{temp:.0f}",
                   font=font(self.t(54), True), fill=TEXT, anchor="mm")
            d.text((self.x(cx), self.y(cy + 28)), "°C", font=font(self.t(20)), fill=MUTED, anchor="mm")
            d.text((self.x(cx), self.y(cy - r - 12)), label,
                   font=font(self.t(22), True), fill=temp_color(temp), anchor="mm")
            d.text((self.x(cx), self.y(cy + r + 10)), _pct(load),
                   font=font(self.t(19), True), fill=load_color(load), anchor="mm")

        rows = [
            ("内存", _pct(f.ram_load), ORANGE),
            ("CPU 频率", DASH if f.cpu_freq is None else f"{f.cpu_freq / 1000:.2f} GHz", BLUE),
            ("GPU 功耗", DASH if f.gpu_power is None else f"{f.gpu_power:.0f} W", GREEN),
            ("GPU 显存", DASH if f.gpu_mem_used is None else
             f"{f.gpu_mem_used / 1024:.1f} / {(f.gpu_mem_total or 0) / 1024:.0f} GB", CYAN),
        ]
        for i, (name, val, color) in enumerate(rows):
            yy = 108 + i * 48
            d.text((self.x(566), self.y(yy)), name, font=font(self.t(18)), fill=MUTED, anchor="lm")
            d.text((self.x(906), self.y(yy)), val, font=font(self.t(22), True), fill=color, anchor="rm")
            d.rounded_rectangle((self.x(566), self.y(yy + 22), self.x(906), self.y(yy + 25)),
                                radius=self.t(2), fill=TRACK)

    # --------------------------------------------------------- 方形（机箱屏）
    def _render_square(self, d: ImageDraw.ImageDraw, f: Frame, now: float) -> None:
        d.text((self.x(240), self.y(34)), time.strftime("%H:%M", time.localtime(now)),
               font=font(self.t(38), True), fill=TEXT, anchor="mm")

        for cx, temp, load, label in (
            (126, f.cpu_temp, f.cpu_load, "CPU"),
            (354, f.gpu_temp, f.gpu_load, "GPU"),
        ):
            cy, r = 200, 96
            frac = 0.0 if load is None else max(0.0, min(1.0, load / 100.0))
            if frac > 0.004:
                d.arc((self.x(cx - r), self.y(cy - r), self.x(cx + r), self.y(cy + r)),
                      135, 135 + frac * 270, fill=temp_color(temp), width=self.t(13))
            d.text((self.x(cx), self.y(cy - 18)), DASH if temp is None else f"{temp:.0f}",
                   font=font(self.t(58), True), fill=TEXT, anchor="mm")
            d.text((self.x(cx), self.y(cy + 30)), "°C", font=font(self.t(22)), fill=MUTED, anchor="mm")
            d.text((self.x(cx), self.y(cy - r - 10)), label,
                   font=font(self.t(24), True), fill=temp_color(temp), anchor="mm")
            d.text((self.x(cx), self.y(cy + r + 8)), _pct(load),
                   font=font(self.t(20), True), fill=load_color(load), anchor="mm")

        rows = [
            ("内存", _pct(f.ram_load), 0.0 if f.ram_load is None else f.ram_load / 100.0, ORANGE),
            ("CPU 频率", DASH if f.cpu_freq is None else f"{f.cpu_freq / 1000:.2f}G",
             0.0 if f.cpu_freq is None else min(1.0, f.cpu_freq / 5500.0), BLUE),
            ("GPU 功耗", DASH if f.gpu_power is None else f"{f.gpu_power:.0f}W",
             0.0 if f.gpu_power is None else min(1.0, f.gpu_power / 300.0), GREEN),
        ]
        for i, (name, val, frac, color) in enumerate(rows):
            yy = 362 + i * 34
            d.text((self.x(26), self.y(yy - 16)), name, font=font(self.t(16)), fill=MUTED, anchor="lm")
            d.text((self.x(454), self.y(yy - 16)), val, font=font(self.t(16), True), fill=TEXT, anchor="rm")
            if frac > 0.003:
                w = int((self.x(454) - self.x(26)) * min(1.0, frac))
                d.rounded_rectangle((self.x(26), self.y(yy), self.x(26) + max(self.t(8), w),
                                     self.y(yy + 8)), radius=self.t(4), fill=color)

    # --------------------------------------------------------- 竖屏（冷头屏）
    def _render_tall(self, d: ImageDraw.ImageDraw, f: Frame, now: float) -> None:
        d.text((self.x(180), self.y(36)), time.strftime("%H:%M:%S", time.localtime(now)),
               font=font(self.t(42), True), fill=TEXT, anchor="mm")
        d.text((self.x(180), self.y(74)), "开源驱动 · 低占用替代版",
               font=font(self.t(16)), fill=MUTED, anchor="mm")

        self._card(d, 88, title="CPU", temp=f.cpu_temp, load=f.cpu_load, lines=[
            ("频率", DASH if f.cpu_freq is None else f"{f.cpu_freq / 1000:.2f} GHz"),
            ("功耗", DASH if f.cpu_power is None else f"{f.cpu_power:.0f} W"),
        ])
        self._card(d, 404, title="GPU", temp=f.gpu_temp, load=f.gpu_load, lines=[
            ("核心频率", DASH if f.gpu_clock is None else f"{f.gpu_clock:.0f} MHz"),
            ("显存", DASH if f.gpu_mem_used is None else
             f"{f.gpu_mem_used / 1024:.1f} / {(f.gpu_mem_total or 0) / 1024:.0f} GB"),
        ])
        # 内存卡片
        top = 720
        d.text((self.x(44), self.y(top + 30)), "内存", font=font(self.t(19)), fill=MUTED, anchor="lm")
        d.text((self.x(44), self.y(top + 74)), _pct(f.ram_load),
               font=font(self.t(44), True), fill=TEXT, anchor="lm")
        if f.ram_used is not None:
            d.text((self.x(316), self.y(top + 74)), f"{f.ram_used:.1f} GB",
                   font=font(self.t(18)), fill=MUTED, anchor="rm")
        by = top + 108
        d.rounded_rectangle((self.x(44), self.y(by), self.x(316), self.y(by + 10)),
                            radius=self.t(5), fill=TRACK)
        if f.ram_load:
            d.rounded_rectangle(
                (self.x(44), self.y(by), self.x(44) + max(self.t(10), int(self.x(272) * min(1.0, f.ram_load / 100))),
                 self.y(by + 10)), radius=self.t(5), fill=ORANGE)
        if f.net_up is not None:
            d.text((self.x(44), self.y(top + 152)), f"↑ {f.net_up:.1f} MB/s",
                   font=font(self.t(17)), fill=CYAN, anchor="lm")
        if f.net_down is not None:
            d.text((self.x(316), self.y(top + 152)), f"↓ {f.net_down:.1f} MB/s",
                   font=font(self.t(17)), fill=CYAN, anchor="rm")
        if f.fps is not None:
            d.text((self.x(316), self.y(top + 192)), f"{f.fps:.0f} fps",
                   font=font(self.t(15)), fill=MUTED, anchor="rm")

    def _card(self, d: ImageDraw.ImageDraw, top: float, *, title: str, temp: float | None,
              load: float | None, lines: list[tuple[str, str]]) -> None:
        color = temp_color(temp)
        d.text((self.x(44), self.y(top + 40)), title,
               font=font(self.t(22), True), fill=color, anchor="lm")
        temp_txt = DASH if temp is None else f"{temp:.0f}"
        d.text((self.x(44), self.y(top + 120)), temp_txt,
               font=font(self.t(84), True), fill=TEXT, anchor="lm")
        if temp is not None:
            d.text((self.x(44 + 100), self.y(top + 148)), "°C",
                   font=font(self.t(22)), fill=MUTED, anchor="lm")
        # 负载环
        cx, cy, r = 264, top + 104, 50
        d.ellipse((self.x(cx - r), self.y(cy - r), self.x(cx + r), self.y(cy + r)),
                  outline=TRACK, width=self.t(11))
        frac = 0.0 if load is None else max(0.0, min(1.0, load / 100.0))
        if frac > 0.004:
            d.arc((self.x(cx - r), self.y(cy - r), self.x(cx + r), self.y(cy + r)),
                  90, 90 + frac * 360, fill=load_color(load), width=self.t(11))
        d.text((self.x(cx), self.y(cy)), _pct(load),
               font=font(self.t(22), True), fill=TEXT, anchor="mm")
        for i, (k, v) in enumerate(lines):
            yy = top + 226 + i * 34
            d.text((self.x(44), self.y(yy)), k, font=font(self.t(17)), fill=MUTED, anchor="lm")
            d.text((self.x(316), self.y(yy)), v, font=font(self.t(18), True), fill=TEXT, anchor="rm")
