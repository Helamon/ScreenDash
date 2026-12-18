"""页面与组件的配置模型 —— 编辑器、渲染引擎、推流端共用的唯一契约。

设计原则
  1. 配置就是普通 JSON，人能看懂、能手改、能版本管理。
  2. 每个组件 = 一个矩形盒子 + 一组类型化属性；位置/大小一律用"页面逻辑坐标"，
     与面板实际像素无关（推送时统一缩放），这样同一份页面可以推到不同分辨率的屏。
  3. 属性表单由 WIDGET_TYPES 描述，前端不硬编码任何组件，新增组件只改这个文件。
"""
from __future__ import annotations

import copy
import json
import math
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

# --------------------------------------------------------------------------- 数据绑定
#: key -> (中文名, 单位, 取值范围提示)。渲染端按 key 从 Snapshot 取值。
BINDINGS: dict[str, dict[str, str]] = {
    "cpu.load": {"label": "CPU 占用率", "unit": "%", "group": "CPU"},
    "cpu.temp": {"label": "CPU 温度", "unit": "℃", "group": "CPU"},
    "cpu.freq": {"label": "CPU 频率", "unit": "MHz", "group": "CPU"},
    "cpu.power": {"label": "CPU 功耗", "unit": "W", "group": "CPU"},
    "cpu.cores": {"label": "CPU 核心数", "unit": "", "group": "CPU"},
    "gpu.load": {"label": "GPU 占用率", "unit": "%", "group": "GPU"},
    "gpu.temp": {"label": "GPU 温度", "unit": "℃", "group": "GPU"},
    "gpu.clock": {"label": "GPU 频率", "unit": "MHz", "group": "GPU"},
    "gpu.power": {"label": "GPU 功耗", "unit": "W", "group": "GPU"},
    "gpu.mem_used": {"label": "显存占用", "unit": "MB", "group": "GPU"},
    "gpu.mem_total": {"label": "显存总量", "unit": "MB", "group": "GPU"},
    "gpu.mem_percent": {"label": "显存占用率", "unit": "%", "group": "GPU"},
    "gpu.fan": {"label": "GPU 风扇", "unit": "%", "group": "GPU"},
    "gpu.name": {"label": "显卡型号", "unit": "", "group": "GPU"},
    "ram.percent": {"label": "内存占用率", "unit": "%", "group": "内存"},
    "ram.used": {"label": "已用内存", "unit": "GB", "group": "内存"},
    "ram.total": {"label": "内存总量", "unit": "GB", "group": "内存"},
    "net.up": {"label": "上传速率", "unit": "MB/s", "group": "网络"},
    "net.down": {"label": "下载速率", "unit": "MB/s", "group": "网络"},
    "time": {"label": "当前时间", "unit": "", "group": "系统"},
    "date": {"label": "日期", "unit": "", "group": "系统"},
    "weekday": {"label": "星期", "unit": "", "group": "系统"},
    "uptime": {"label": "运行时长", "unit": "", "group": "系统"},
    "fps": {"label": "推送帧率", "unit": "fps", "group": "系统"},
    "screen.name": {"label": "屏幕名称", "unit": "", "group": "系统"},
    "none": {"label": "（不绑定）", "unit": "", "group": "系统"},
}

#: 这些绑定是纯文本（时钟/日期/型号），其余按数值处理
TEXT_BINDINGS = frozenset({"time", "date", "weekday", "uptime", "gpu.name", "screen.name", "none"})
#: 0..100 之间、可驱动环形/条形进度的绑定
PERCENT_BINDINGS = frozenset({
    "cpu.load", "cpu.temp", "cpu.freq", "cpu.power", "gpu.load", "gpu.temp", "gpu.clock",
    "gpu.power", "gpu.mem_percent", "ram.percent", "ram.used", "net.up", "net.down", "none",
})

HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")

#: 属性里"以像素为单位"的键 —— 编辑器放大预览（超采样）时这些值要跟着倍率放大，
#: 而 max / points / 角度 / 比例类字段绝不能缩放，所以用白名单而不是"全部数值"。
PIXEL_PROPS = frozenset({
    "font_size", "width", "radius", "line_width", "thickness", "gap",
    "outline_width", "title_size", "value_size", "letter_spacing",
})


def is_hex_color(v: Any) -> bool:
    return isinstance(v, str) and bool(HEX_RE.match(v))


# --------------------------------------------------------------------------- 组件定义
# 字段 type: text / int / float / bool / color / enum / bind / path / percent
#   bind  —— 下拉框，选项来自 BINDINGS
#   path  —— 资源文件相对路径（assets/xxx.png），带上传按钮
WIDGET_TYPES: dict[str, dict[str, Any]] = {
    "text": {
        "label": "文本 / 数值",
        "size": [180, 48],
        "fields": [
            {"key": "bind", "label": "绑定数据", "type": "bind", "default": "cpu.load"},
            {"key": "text", "label": "固定文字", "type": "text", "default": "标签"},
            {"key": "format", "label": "数字格式", "type": "text", "default": "{:.0f}", "hint": "Python 格式串，留空用默认"},
            {"key": "unit", "label": "单位", "type": "text", "default": ""},
            {"key": "font_size", "label": "字号", "type": "int", "default": 36, "min": 6, "max": 400},
            {"key": "bold", "label": "加粗", "type": "bool", "default": False},
            {"key": "color", "label": "颜色", "type": "color", "default": "#E8EEF8"},
            {"key": "color_mode", "label": "自动配色", "type": "enum",
             "options": ["固定", "按温度", "按负载"], "default": "固定"},
            {"key": "align", "label": "水平对齐", "type": "enum", "options": ["left", "center", "right"], "default": "left"},
            {"key": "valign", "label": "垂直对齐", "type": "enum", "options": ["top", "middle", "bottom"], "default": "middle"},
            {"key": "letter_spacing", "label": "字距", "type": "int", "default": 0, "min": -20, "max": 80},
            {"key": "font_family", "label": "字体", "type": "enum", "default": "微软雅黑",
             "options": ["微软雅黑", "微软雅黑 UI", "黑体", "宋体", "楷体", "仿宋", "等线", "等线 Light",
                         "方正舒体", "方正姚体", "华文彩云", "华文琥珀", "华文楷体", "华文隶书", "华文宋体",
                         "Arial", "Times New Roman", "Consolas"]},
        ],
    },    "arc": {
        "label": "环形进度",
        "size": [200, 200],
        "fields": [
            {"key": "bind", "label": "绑定数据", "type": "bind", "default": "cpu.load"},
            {"key": "max", "label": "满量程", "type": "float", "default": 100},
            {"key": "width", "label": "环宽", "type": "int", "default": 14, "min": 2, "max": 120},
            {"key": "start_angle", "label": "起始角度", "type": "int", "default": 135, "min": -360, "max": 360, "hint": "0=3点方向，顺时针"},
            {"key": "sweep", "label": "扫过角度", "type": "int", "default": 270, "min": 10, "max": 360},
            {"key": "color", "label": "前景色", "type": "color", "default": "#22D3EE"},
            {"key": "color_mode", "label": "自动配色", "type": "enum",
             "options": ["固定", "按温度", "按负载"], "default": "固定"},
            {"key": "track_color", "label": "底环色", "type": "color", "default": "#1C2234"},
            {"key": "round_cap", "label": "圆头", "type": "bool", "default": True},
        ],
    },
    "bar": {
        "label": "进度条",
        "size": [240, 24],
        "fields": [
            {"key": "bind", "label": "绑定数据", "type": "bind", "default": "ram.percent"},
            {"key": "max", "label": "满量程", "type": "float", "default": 100},
            {"key": "color", "label": "前景色", "type": "color", "default": "#3B82F6"},
            {"key": "color_mode", "label": "自动配色", "type": "enum",
             "options": ["固定", "按温度", "按负载"], "default": "固定"},
            {"key": "track_color", "label": "底槽色", "type": "color", "default": "#1C2234"},
            {"key": "radius", "label": "圆角", "type": "int", "default": 8, "min": 0, "max": 80},
            {"key": "vertical", "label": "竖直", "type": "bool", "default": False},
        ],
    },
    "graph": {
        "label": "折线图",
        "size": [280, 110],
        "fields": [
            {"key": "bind", "label": "绑定数据", "type": "bind", "default": "cpu.load"},
            {"key": "points", "label": "采样点数", "type": "int", "default": 60, "min": 8, "max": 600},
            {"key": "max", "label": "满量程", "type": "float", "default": 100},
            {"key": "auto_scale", "label": "自动量程", "type": "bool", "default": False},
            {"key": "color", "label": "线条色", "type": "color", "default": "#22D3EE"},
            {"key": "fill", "label": "填充", "type": "bool", "default": True},
            {"key": "fill_alpha", "label": "填充透明度", "type": "int", "default": 60, "min": 0, "max": 255},
            {"key": "line_width", "label": "线宽", "type": "int", "default": 3, "min": 1, "max": 24},
            {"key": "grid", "label": "网格", "type": "bool", "default": False},
            {"key": "grid_color", "label": "网格色", "type": "color", "default": "#232B42"},
        ],
    },
    "image": {
        "label": "图片",
        "size": [160, 160],
        "fields": [
            {"key": "path", "label": "图片文件", "type": "path", "default": ""},
            {"key": "fit", "label": "填充方式", "type": "enum",
             "options": ["contain", "cover", "stretch", "tile"], "default": "contain"},
            {"key": "opacity", "label": "不透明度", "type": "int", "default": 255, "min": 0, "max": 255},
            {"key": "tint", "label": "着色", "type": "color", "default": "#00000000", "hint": "换成这个颜色，留全透明=不处理"},
        ],
    },
    "gif": {
        "label": "动图 / 视频",
        "size": [200, 200],
        "fields": [
            {"key": "path", "label": "动图 / 视频文件", "type": "path", "default": ""},
            {"key": "fit", "label": "填充方式", "type": "enum",
             "options": ["contain", "cover", "stretch"], "default": "contain"},
            {"key": "speed", "label": "播放倍速", "type": "float", "default": 1.0},
            {"key": "opacity", "label": "不透明度", "type": "int", "default": 255, "min": 0, "max": 255},
        ],
    },
    "clock": {
        "label": "时钟",
        "size": [200, 70],
        "fields": [
            {"key": "pattern", "label": "时间格式", "type": "text", "default": "%H:%M", "hint": "strftime 格式"},
            {"key": "font_size", "label": "字号", "type": "int", "default": 56, "min": 6, "max": 400},
            {"key": "bold", "label": "加粗", "type": "bool", "default": True},
            {"key": "color", "label": "颜色", "type": "color", "default": "#FFFFFF"},
            {"key": "align", "label": "水平对齐", "type": "enum", "options": ["left", "center", "right"], "default": "left"},
            {"key": "font_family", "label": "字体", "type": "enum", "default": "微软雅黑",
             "options": ["微软雅黑", "微软雅黑 UI", "黑体", "宋体", "楷体", "仿宋", "等线", "等线 Light",
                         "方正舒体", "方正姚体", "华文彩云", "华文琥珀", "华文楷体", "华文隶书", "华文宋体",
                         "Arial", "Times New Roman", "Consolas"]},
        ],
    },
    "rect": {
        "label": "卡片 / 面板",
        "size": [220, 140],
        "fields": [
            {"key": "fill", "label": "填充色", "type": "color", "default": "#141A2A"},
            {"key": "fill_alpha", "label": "填充透明度", "type": "int", "default": 255, "min": 0, "max": 255},
            {"key": "outline", "label": "描边色", "type": "color", "default": "#2E3852"},
            {"key": "outline_width", "label": "描边宽度", "type": "int", "default": 2, "min": 0, "max": 40},
            {"key": "radius", "label": "圆角", "type": "int", "default": 18, "min": 0, "max": 200},
        ],
    },
    "line": {
        "label": "分隔线",
        "size": [240, 2],
        "fields": [
            {"key": "fill", "label": "颜色", "type": "color", "default": "#2E3852"},
            {"key": "thickness", "label": "粗细", "type": "int", "default": 2, "min": 1, "max": 40},
        ],
    },
    "icon": {
        "label": "硬件图标",
        "size": [72, 72],
        "fields": [
            {"key": "kind", "label": "图标", "type": "enum",
             "options": ["cpu", "gpu", "ram", "fan", "net", "disk", "temp"], "default": "cpu"},
            {"key": "color", "label": "颜色", "type": "color", "default": "#22D3EE"},
            {"key": "thickness", "label": "线宽", "type": "int", "default": 3, "min": 1, "max": 16},
        ],
    },
    "ring": {
        "label": "双环仪表",
        "size": [220, 220],
        "fields": [
            {"key": "bind", "label": "内环数据", "type": "bind", "default": "cpu.load"},
            {"key": "bind_outer", "label": "外环数据", "type": "bind", "default": "gpu.load"},
            {"key": "max", "label": "满量程", "type": "float", "default": 100},
            {"key": "width", "label": "环宽", "type": "int", "default": 12, "min": 2, "max": 60},
            {"key": "gap", "label": "环间距", "type": "int", "default": 10, "min": 0, "max": 60},
            {"key": "color", "label": "内环色", "type": "color", "default": "#22D3EE"},
            {"key": "color_outer", "label": "外环色", "type": "color", "default": "#3B82F6"},
            {"key": "track_color", "label": "底环色", "type": "color", "default": "#1C2234"},
            {"key": "start_angle", "label": "起始角度", "type": "int", "default": 135, "min": -360, "max": 360},
            {"key": "sweep", "label": "扫过角度", "type": "int", "default": 270, "min": 10, "max": 360},
        ],
    },
    "sensorq": {
        "label": "数值卡片",
        "size": [200, 120],
        "fields": [
            {"key": "title", "label": "标题", "type": "text", "default": "CPU 温度"},
            {"key": "bind", "label": "绑定数据", "type": "bind", "default": "cpu.temp"},
            {"key": "format", "label": "数字格式", "type": "text", "default": "{:.0f}"},
            {"key": "unit", "label": "单位", "type": "text", "default": "℃"},
            {"key": "title_size", "label": "标题字号", "type": "int", "default": 20, "min": 6, "max": 120},
            {"key": "value_size", "label": "数值字号", "type": "int", "default": 48, "min": 6, "max": 300},
            {"key": "fill", "label": "背景色", "type": "color", "default": "#141A2A"},
            {"key": "radius", "label": "圆角", "type": "int", "default": 18, "min": 0, "max": 200},
            {"key": "color", "label": "数值颜色", "type": "color", "default": "#E8EEF8"},
            {"key": "color_mode", "label": "自动配色", "type": "enum",
             "options": ["固定", "按温度", "按负载"], "default": "按温度"},
            {"key": "title_color", "label": "标题颜色", "type": "color", "default": "#8A93A8"},
            {"key": "font_family", "label": "字体", "type": "enum", "default": "微软雅黑",
             "options": ["微软雅黑", "微软雅黑 UI", "黑体", "宋体", "楷体", "仿宋", "等线", "等线 Light",
                         "方正舒体", "方正姚体", "华文彩云", "华文琥珀", "华文楷体", "华文隶书", "华文宋体",
                         "Arial", "Times New Roman", "Consolas"]},
        ],
    },
}

# --------------------------------------------------------------------------- 背景
BACKGROUND_TYPES = ["纯色", "渐变", "图片", "视频", "动图"]
FIT_MODES = ["contain", "cover", "stretch", "tile"]

BACKGROUND_DEFAULT: dict[str, Any] = {
    "type": "渐变",
    "color": "#0B0E1A",
    "color2": "#04060E",
    "path": "",
    "fit": "cover",
    "opacity": 255,
    "dim": 0,          # 0..255，
    "zoom": 1.0, "panX": 0.0, "panY": 0.0,
    "brightness": 100, "contrast": 100, "saturation": 100,
    "reactive": "", "playlist": [], "interval": 30, "shuffle": False,
}


def media_type(path: str, kind: str) -> str:
    """兼容旧版快捷入口把视频/动图保存为图片的页面。"""
    if kind in ("图片", "动图", "视频"):
        if path.lower().endswith((".mp4", ".webm", ".mov", ".m4v", ".mkv")):
            return "视频"
        if path.lower().endswith(".gif"):
            return "动图"
    return kind


def _normalize_background(bg: dict) -> None:
    for key, lo, hi in (("opacity", 0, 255), ("dim", 0, 255), ("zoom", 1, 4),
                        ("panX", -1, 1), ("panY", -1, 1), ("interval", 5, 3600),
                        ("brightness", 0, 200), ("contrast", 0, 200), ("saturation", 0, 200)):
        try:
            value = float(bg[key])
            if not math.isfinite(value):
                raise ValueError
            value = min(hi, max(lo, value))
            bg[key] = value if key in ("zoom", "panX", "panY") else int(value)
        except (TypeError, ValueError, OverflowError):
            bg[key] = BACKGROUND_DEFAULT[key]
    bg["path"] = str(bg.get("path") or "")
    bg["type"] = media_type(bg["path"], bg["type"])
    bg["reactive"] = "cpu.temp" if bg["reactive"] == "cpu.temp" else ""
    bg["shuffle"] = bg["shuffle"] is True
    playlist = bg["playlist"]
    bg["playlist"] = []
    if isinstance(playlist, list):
        for item in playlist[:12]:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
                continue
            kind = item.get("type")
            if kind not in ("图片", "视频", "动图"):
                kind = "图片"
            bg["playlist"].append({"path": item["path"], "type": media_type(item["path"], kind)})

# 只向用户暴露 serial/rotate；其余为锁定的推荐值，保留在配置中兼容渲染/推流端。
TARGET_DEFAULT: dict[str, Any] = {
    "serial": "",      # 空 = 按索引匹配
    "rotate": 0,
    "color": "bgr888", # 固定无损色阶
    "fps": 30,         # 固定目标帧率
    "brightness": 100, # 固定原始亮度
    "contrast": 100,   # 固定原始对比度
}


# --------------------------------------------------------------------------- 模型
def new_id(prefix: str = "w") -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def _coerce(defn: dict, value: Any) -> Any:
    """把编辑器传来的值收敛成字段声明的类型，非法值回落到默认值。"""
    t = defn.get("type")
    default = defn.get("default")
    try:
        if t == "int":
            v = int(round(float(value)))
            if "min" in defn:
                v = max(defn["min"], v)
            if "max" in defn:
                v = min(defn["max"], v)
            return v
        if t == "float":
            return float(value)
        if t == "bool":
            return bool(value)
        if t == "color":
            return value if is_hex_color(value) else default
        if t == "enum":
            return value if value in defn.get("options", []) else default
        if t == "bind":
            return value if value in BINDINGS else default
        if t in ("text", "path"):
            return "" if value is None else str(value)
    except (TypeError, ValueError):
        return default
    return value


@dataclass
class Widget:
    id: str
    type: str
    x: float = 0.0
    y: float = 0.0
    w: float = 100.0
    h: float = 40.0
    z: int = 0
    props: dict[str, Any] = field(default_factory=dict)

    def normalized(self) -> "Widget":
        spec = WIDGET_TYPES.get(self.type)
        if spec is None:
            raise ValueError(f"未知组件类型 {self.type!r}")
        props = dict(self.props or {})
        out = {}
        for f in spec["fields"]:
            out[f["key"]] = _coerce(f, props.get(f["key"], f.get("default")))
        # 保住未知字段，方便以后扩展（但渲染端只认声明过的）
        for k, v in props.items():
            out.setdefault(k, v)
        self.props = out
        self.x, self.y = round(float(self.x), 2), round(float(self.y), 2)
        self.w, self.h = max(1.0, round(float(self.w), 2)), max(1.0, round(float(self.h), 2))
        self.z = int(self.z)
        return self

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type, "x": self.x, "y": self.y,
                "w": self.w, "h": self.h, "z": self.z, "props": dict(self.props)}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Widget":
        def num(key: str, default: float) -> float:
            try:
                return float(d.get(key, default))
            except (TypeError, ValueError):
                return default

        return Widget(
            id=str(d.get("id") or new_id()),
            type=str(d.get("type") or "text"),
            x=num("x", 0.0), y=num("y", 0.0),
            w=num("w", 100.0), h=num("h", 40.0),
            z=int(num("z", 0)),
            props=dict(d.get("props") or {}),
        ).normalized()

    def scaled(self, kx: float, ky: float, scale_props: bool = False) -> "Widget":
        """按比例换算几何坐标。

        scale_props=True 时同时把字号/线宽这类"像素量"乘上倍率，用于编辑器
        超采样预览（渲染到 2 倍画布再缩回，文字与圆环边缘才不糊）。
        """
        props = dict(self.props)
        if scale_props:
            k = max(kx, ky)
            for key in PIXEL_PROPS & props.keys():
                try:
                    props[key] = float(props[key]) * k
                except (TypeError, ValueError):
                    continue
        return Widget(self.id, self.type, self.x * kx, self.y * ky,
                      self.w * kx, self.h * ky, self.z, props)


@dataclass
class Page:
    id: str
    name: str
    width: int = 480
    height: int = 480
    background: dict[str, Any] = field(default_factory=lambda: copy.deepcopy(BACKGROUND_DEFAULT))
    widgets: list[Widget] = field(default_factory=list)
    target: dict[str, Any] = field(default_factory=lambda: copy.deepcopy(TARGET_DEFAULT))

    # -- 查询
    def widget(self, wid: str) -> Widget | None:
        return next((w for w in self.widgets if w.id == wid), None)

    def sorted_widgets(self) -> list[Widget]:
        return sorted(self.widgets, key=lambda w: w.z)  # Python 稳定排序，同层保留原有顺序

    def max_z(self) -> int:
        return max((w.z for w in self.widgets), default=0)

    # -- 编辑
    def add(self, wtype: str, x: float = 0.0, y: float = 0.0) -> Widget:
        spec = WIDGET_TYPES[wtype]
        w, h = spec["size"]
        z = self.max_z() + 1
        wd = Widget(new_id(), wtype, x, y, min(w, self.width), min(h, self.height), z,
                    {f["key"]: f.get("default") for f in spec["fields"]}).normalized()
        self.widgets.append(wd)
        return wd

    def remove(self, wid: str) -> bool:
        n = len(self.widgets)
        self.widgets = [w for w in self.widgets if w.id != wid]
        return len(self.widgets) != n

    def reorder(self, wid: str, delta: int) -> bool:
        wd = self.widget(wid)
        if wd is None:
            return False
        wd.z = wd.z + delta
        if wd.z < 0:
            wd.z = 0
        self._normalize_z()
        return True

    def _normalize_z(self) -> None:
        for i, w in enumerate(sorted(self.widgets, key=lambda w: w.z)):
            w.z = i

    # -- 序列化
    def normalized(self) -> "Page":
        self.width = max(16, min(4096, int(self.width)))
        self.height = max(16, min(4096, int(self.height)))
        bg = copy.deepcopy(BACKGROUND_DEFAULT)
        bg.update(self.background or {})
        if bg.get("type") not in BACKGROUND_TYPES:
            bg["type"] = "渐变"
        if not is_hex_color(bg.get("color")):
            bg["color"] = BACKGROUND_DEFAULT["color"]
        if not is_hex_color(bg.get("color2")):
            bg["color2"] = BACKGROUND_DEFAULT["color2"]
        _normalize_background(bg)
        if bg.get("fit") not in FIT_MODES:
            bg["fit"] = "cover"
        self.background = bg

        tgt = copy.deepcopy(TARGET_DEFAULT)
        tgt.update(self.target or {})
        tgt["rotate"] = int(tgt.get("rotate", 0)) % 360
        if tgt["rotate"] not in (0, 90, 180, 270):
            tgt["rotate"] = 0
        # 固定为推荐值（用户不再改），兼容旧配置中的自定义值并强制归一
        tgt["color"] = "bgr888"
        tgt["fps"] = 30
        tgt["brightness"] = 100
        tgt["contrast"] = 100
        tgt["serial"] = str(tgt.get("serial") or "")
        self.target = tgt

        self.widgets = [w.normalized() for w in self.widgets]
        self._normalize_z()
        self.name = (self.name or "未命名页面").strip()[:40]
        return self

    def scaled(self, kx: float, ky: float, scale_props: bool = False) -> "Page":
        """按倍率缩放整页几何（编辑器预览的超采样渲染用）。

        PageRenderer(scale=2) 会拿它生成一张两倍画布的副本，渲染完再缩回目标尺寸，
        文字与圆环边缘才不会糊。scale_props 决定是否把字号/线宽一起放大。
        """
        return Page(
            id=self.id,
            name=self.name,
            width=max(1, int(round(self.width * kx))),
            height=max(1, int(round(self.height * ky))),
            background=copy.deepcopy(self.background),
            widgets=[w.scaled(kx, ky, scale_props) for w in self.widgets],
            target=copy.deepcopy(self.target),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "width": self.width, "height": self.height,
            "background": dict(self.background), "target": dict(self.target),
            "widgets": [w.to_dict() for w in self.widgets],
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Page":
        p = Page(
            id=str(d.get("id") or new_id("p")),
            name=str(d.get("name") or "未命名页面"),
            width=int(d.get("width", 480)), height=int(d.get("height", 480)),
            background=dict(d.get("background") or {}),
            target=dict(d.get("target") or {}),
            widgets=[Widget.from_dict(w) for w in (d.get("widgets") or [])],
        )
        return p.normalized()


# --------------------------------------------------------------------------- 内置模板
def _t(name: str, bind: str, x: float, y: float, w: float, h: float, **kw) -> Widget:
    props = {"bind": bind}
    props.update(kw)
    return Widget.from_dict({"type": "text", "x": x, "y": y, "w": w, "h": h, "props": props})


def _label(text: str, x: float, y: float, w: float, h: float, size: int = 20,
           color: str = "#8A93A8", bold: bool = False) -> Widget:
    return Widget.from_dict({
        "type": "text", "x": x, "y": y, "w": w, "h": h,
        "props": {"bind": "none", "text": text, "font_size": size, "color": color, "bold": bold},
    })


def template_square() -> Page:
    """480×480 冷头屏（CPU 散热器）：双环 + 三条数据。"""
    ws: list[Widget] = []
    for side, cx, cy, bind_pct, bind_temp, bind_freq in (
        ("CPU", 120, 168, "cpu.load", "cpu.temp", "cpu.freq"),
        ("GPU", 360, 168, "gpu.load", "gpu.temp", "gpu.clock"),
    ):
        ws.append(Widget.from_dict({"type": "arc", "x": cx - 100, "y": cy - 100, "w": 200, "h": 200,
                                    "props": {"bind": bind_pct, "width": 14, "start_angle": 135,
                                              "sweep": 270, "color": "#22D3EE" if side == "CPU" else "#3B82F6"}}))
        ws.append(_t(side, "none", cx - 60, cy - 60, 120, 26, text=side,
                     align="center", font_size=21, color="#A9B4C9", bold=True))
        ws.append(_t(f"{side.lower()}_load_text", bind_pct, cx - 72, cy - 32, 144, 54,
                     font_size=42, bold=True, align="center", format="{:.0f}", unit="%"))
        ws.append(_t(f"{side.lower()}_temp_text", bind_temp, cx - 60, cy + 28, 120, 30,
                     font_size=22, align="center", color_mode="按温度", format="{:.0f}", unit="℃"))
        ws.append(_t(f"{side.lower()}_freq_text", bind_freq, cx - 60, cy + 62, 120, 24,
                     font_size=18, align="center", color="#8A93A8",
                     format="{:.0f}", unit=" MHz"))

    for i, (title, bind, color, maximum, unit) in enumerate((
        ("内存", "ram.percent", "#22D3EE", 100, "%"),
        ("CPU 频率", "cpu.freq", "#3B82F6", 6500, " MHz"),
        ("GPU 功耗", "gpu.power", "#F97316", 600, " W"),
    )):
        y = 336 + i * 44
        ws.append(_label(title, 40, y + 6, 110, 22, 18))
        ws.append(Widget.from_dict({"type": "bar", "x": 144, "y": y + 11, "w": 177, "h": 12,
                                    "props": {"bind": bind, "color": color, "max": maximum}}))
        ws.append(_t(f"row{i}_val", bind, 326, y + 3, 114, 28, font_size=20, align="right",
                     format="{:.0f}", unit=unit))
    p = Page("page_square", "冷头屏 · 默认", 480, 480, widgets=ws,
             background={"type": "渐变", "color": "#0B0E1A", "color2": "#04060E"})
    return p.normalized()


def template_tall() -> Page:
    """960×360 机箱副屏（横长条，瓦尔基里 VK03 之类）：三张并排数值卡片。

    注意：面板固件按 360×960 竖排接收（VIC 0xA0），所以默认 target.rotate=90，
    编辑时按 960×360 横版所见即所得，推送前由输出层顺时针转 90° 补正。
    """
    ws: list[Widget] = []
    cards = (
        ("CPU", 24, [("cpu.load", "占用率", "%"), ("cpu.temp", "温度", "℃"),
                     ("cpu.freq", "频率", "MHz"), ("cpu.power", "功耗", "W")]),
        ("GPU", 336, [("gpu.load", "占用率", "%"), ("gpu.temp", "温度", "℃"),
                      ("gpu.clock", "频率", "MHz"), ("gpu.power", "功耗", "W")]),
        ("内存 / 网络", 648, [("ram.percent", "内存占用", "%"), ("ram.used", "已用内存", "GB"),
                              ("net.down", "下载", "MB/s"), ("net.up", "上传", "MB/s")]),
    )
    card_w, card_h = 288, 300
    for title, x, rows in cards:
        y = 30
        ws.append(Widget.from_dict({"type": "rect", "x": x, "y": y, "w": card_w, "h": card_h,
                                    "props": {"fill": "#141A2A", "outline": "#2E3852", "radius": 20}}))
        ws.append(_label(title, x + 22, y + 16, 220, 30, 22, "#A9B4C9", True))
        for i, (bind, name, unit) in enumerate(rows):
            ry = y + 58 + i * 58
            ws.append(_label(name, x + 22, ry + 8, 80, 24, 16))
            ws.append(Widget.from_dict({"type": "text", "x": x + 100, "y": ry, "w": 168, "h": 40,
                                        "props": {"bind": bind, "font_size": 24 if bind.startswith("net.") else 28, "bold": True, "align": "right",
                                                  "format": "{:.1f}" if bind in ("ram.used", "net.down", "net.up") else "{:.0f}",
                                                  "unit": unit}}))
    return Page("page_tall", "机箱屏 · 默认", 960, 360, widgets=ws,
                background={"type": "渐变", "color": "#0B0E1A", "color2": "#04060E"},
                target={**copy.deepcopy(TARGET_DEFAULT), "rotate": 90}).normalized()


DEFAULT_PAGES: dict[str, callable] = {
    "square": template_square,
    "tall": template_tall,
}


# --------------------------------------------------------------------------- 校验
def validate_page_dict(d: dict[str, Any]) -> Page:
    """从不可信输入（HTTP 请求）构造页面，失败抛 ValueError。"""
    if not isinstance(d, dict):
        raise ValueError("页面必须是 JSON 对象")
    widgets = d.get("widgets")
    if widgets is not None and not isinstance(widgets, list):
        raise ValueError("widgets 必须是数组")
    for w in widgets or []:
        if not isinstance(w, dict):
            raise ValueError("组件必须是对象")
        if w.get("type") not in WIDGET_TYPES:
            raise ValueError(f"未知组件类型 {w.get('type')!r}")
    return Page.from_dict(d)


def page_json(page: Page, *, indent: int | None = 2) -> str:
    return json.dumps(page.to_dict(), ensure_ascii=False, indent=indent)


def schema_json() -> dict[str, Any]:
    """前端渲染组件库、属性面板所需的全部元信息。"""
    return {
        "widgetTypes": WIDGET_TYPES,
        "bindings": BINDINGS,
        "textBindings": sorted(TEXT_BINDINGS),
        "backgroundTypes": BACKGROUND_TYPES,
        "fitModes": FIT_MODES,
        "backgroundDefault": BACKGROUND_DEFAULT,
        "targetDefault": TARGET_DEFAULT,
    }


def clamp_widget(page: Page, w: Widget) -> Widget:
    """把组件限制在页面内（允许一半露出，方便做溢出效果？不——完全限制更省心）。"""
    w.w = max(4.0, min(w.w, page.width))
    w.h = max(4.0, min(w.h, page.height))
    w.x = max(0.0, min(w.x, page.width - w.w))
    w.y = max(0.0, min(w.y, page.height - w.h))
    return w


def snap(value: float, grid: int = 1) -> float:
    if grid <= 1:
        return round(value, 2)
    return float(int(math.floor(value / grid + 0.5)) * grid)
