#!/usr/bin/env python3
"""MS912x（MacroSilicon / USB Display 345f:9132）纯用户态驱动 —— Windows 版。

架构（Windows 真机实测）
-------------------------
  控制面：interface 0 是标准 HID 设备，被 Windows hidclass 占用，libusb 无法 claim。
          因此通过 hid.dll 的 HidD_SetFeature / HidD_GetFeature 收发 8 字节 Feature Report。
  视频面：interface 3 由 libusb-win32 接管，bulk OUT 0x04 推帧，每帧末尾一个 ZLP。

报文（逆向自官方 MSDisplayAddon.node，并与公开协议研究交叉验证）
  HID: report ID 0，8 字节 payload；读取响应 payload 从缓冲区第 1 字节起，
       因此协议中“响应第 3 字节”在本机实现里是 buf[4]。
  xdata 读: B5 addr_hi addr_lo -> 4 字节数据
  xdata 写: B6 addr_hi addr_lo value
  A6 命令族: 01 输入格式 / 02 输出模式(VIC) / 03 传输模式 / 04 启停传输 / 05 视频开关 / 07 电源
  帧封装: FF 00 00 00 | 00 | w>>4 | ((w&0xF)<<4)|(h>>8) | h&0xFF | body | FF C0 00 00 00 00 00 00

像素格式
  color 0x11 = BGR888，每像素 3 字节，body 内 0xFF -> 0xFE 转义（本机稳定路径）
  color 0x22 = UYVY 4:2:2，每像素 2 字节

关键坑位（已实测）
  * 输出模式必须用厂自定义 VIC：480×480 -> 0x8F，360×960 -> 0xA0。
    用 VIC=0 能出图，但会出现约 10Hz 的整屏亮度脉动 —— 这正是官方软件“闪烁/抖动”的根因。
  * 每帧 bulk 后必须发 ZLP，否则固件不提交。
  * 首帧顺序：bulk -> ZLP -> A6 00 trigger -> screen gate on -> A6 05 video on。
"""
from __future__ import annotations

import os
import struct
import sys
import threading
import time

# numpy 的 OpenBLAS 会按 CPU 线程数预留大块缓冲（本机 20 线程时打包版工作集
# 从 219MB 涨到 827MB），而这里只做整型数组切片，不需要多线程 BLAS。
# 必须在 import numpy 之前设置。
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import numpy as np
import usb.core
import usb.util

VID = 0x345F
PID = 0x9132
EP_OUT = 0x04
INTF_HID = 0
INTF_VIDEO = 3

COLOR_BGR888 = 0x11
COLOR_UYVY = 0x22

# 厂自定义 VIC 表（官方应用日志恢复 + 实机验证）
VIC_TABLE = {
    (480, 480): 0x8F,
    (240, 320): 0x93,
    (320, 240): 0x94,
    (240, 240): 0x9C,
    (360, 960): 0xA0,
    (480, 272): 0x9F,
}

# EDID 型号串 -> 逻辑分辨率：用户在编辑器里按这个尺寸所见即所得地排版
PANEL_MODELS = {
    "VMAXB01": (480, 480),   # 冷头屏（CPU 散热器，方形）
    "MCVKC03": (960, 360),   # 机箱副屏（VK03 之类，横向长条，物理横装）
}

# EDID 型号串 -> 界面友好名（用户起的：按这块屏装在哪命名）
PANEL_LABELS = {
    "VMAXB01": "冷头屏",
    "MCVKC03": "机箱屏",
}

# 面板固件真正接收的流尺寸（也就是 VIC 表里的尺寸）。
# 逻辑尺寸与它不一致时，输出层负责旋转/补边再推，别直接把逻辑尺寸塞给 init_stream。
PANEL_STREAM = {
    "MCVKC03": (360, 960),   # VIC 0xA0：固件按竖排接收
}

# 逻辑尺寸 -> 原生流尺寸的默认旋转（顺时针）。用户在编辑器里仍可逐页覆盖。
PANEL_ROTATE = {
    "MCVKC03": 90,           # 960×360 横版设计 → 顺时针 90° → 360×960 竖排
}

STATUS_9132 = {
    "power": 0xC454,
    "transfer_mode": 0x1026,
    "video_in": 0x1123,
    "video_out": 0x1125,
    "video_on": 0x118D,
    "trans": 0x118D,
}
STATUS_OTHER = {
    "power": 0xC454,
    "transfer_mode": 0xC558,
    "video_in": 0xC555,
    "video_out": 0xC557,
    "video_on": 0xC555,
    "trans": 0xC555,
}

IS_WIN = sys.platform == "win32"
_pair_lock = threading.Lock()
_active_hids = {}  # HID 路径 -> 已占用的显示实例，后接设备不能抢走控制面


def _address(d):
    return (getattr(d, 'bus', None), d.address)


def _video_driver_key(d):
    """libusb-win32 GET_DEVICE_PROPERTY(DevicePropertyDriverKeyName), read only."""
    import ctypes as c
    import struct
    k = c.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.restype = c.c_void_p
    path = r'\\.\libusb0-%04d' % d.address
    handle = c.c_void_p(k.CreateFileW(path, 0, 3, None, 3, 0, None))
    if handle.value in (None, c.c_void_p(-1).value):
        return ''
    try:
        request = struct.pack('<6I', 500, 7, 0, 0, 0, 0)
        buf, size = c.create_string_buffer(2048), c.c_ulong()
        if k.DeviceIoControl(handle, 0x222400, request, len(request), buf, len(buf), c.byref(size), None):
            return buf.raw[:size.value].decode('utf-16-le', 'ignore').strip('\0').lower()
        return ''
    finally:
        k.CloseHandle(handle)


def _containers(usbs, hids, vid, pid):
    import winreg as reg
    base = 'SYSTEM\\CurrentControlSet\\Enum\\'
    def value(path, name):
        try:
            with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, base + path) as key:
                return reg.QueryValueEx(key, name)[0].lower()
        except OSError:
            return ''
    root = f'USB\\VID_{vid:04X}&PID_{pid:04X}&MI_03'
    drivers = {}
    try:
        with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, base + root) as key:
            for i in range(reg.QueryInfoKey(key)[0]):
                path = root + '\\' + reg.EnumKey(key, i)
                driver = value(path, 'Driver')
                if driver:
                    container = value(path, 'ContainerID')
                    drivers[driver] = container if drivers.get(driver, container) == container else ''
    except OSError:
        pass
    return ({_address(d): drivers.get(_video_driver_key(d), '') for d in usbs},
            {h.path: value('\\'.join(h.path[4:].split('#')[:3]), 'ContainerID') for h in hids})


def _pair_interfaces(usbs, hids, serials, paired, video, control, *, strict=False):
    """物理容器优先；不能将重复序列号或枚举顺序当作身份。"""
    if strict:
        # 设备先后上线时甚至可能只看见 A 的视频和 B 的 HID。旧地址可能复用，
        # 所以必须以本次枚举的双向唯一物理身份为准，不继承上一次的地址映射。
        verified = {}
        for d in usbs:
            key = _address(d)
            cid = video.get(key)
            if not cid or cid.strip('{}-0') == '' or sum(video.get(_address(u)) == cid for u in usbs) != 1:
                continue
            matches = [h.path for h in hids if control.get(h.path) == cid]
            if len(matches) == 1:
                verified[key] = matches[0]
        return verified
    def compatible(d, h):
        a, b = video.get(_address(d)), control.get(h.path)
        if a and b:
            return a == b
        sn = serials.get(_address(d))
        return not (sn and h.serial and sn != h.serial)
    for mode in ('container', 'serial', 'remaining'):
        pending = [d for d in usbs if _address(d) not in paired]
        available = [h for h in hids if h.path not in paired.values()]
        for d in pending:
            key = _address(d)
            if mode == 'remaining':
                if len(pending) != 1 or len(available) != 1:
                    continue
                candidates = available
            else:
                ids = video if mode == 'container' else serials
                identity = ids.get(key)
                if not identity or list(ids.values()).count(identity) != 1:
                    continue
                candidates = [h for h in available if (control.get(h.path) if mode == 'container' else h.serial) == identity]
            if len(candidates) == 1 and compatible(d, candidates[0]):
                paired[key] = candidates[0].path
    return paired


def _usb_backend():
    """Windows 用 libusb-win32（libusb0），其他平台优先 libusb-1.0。"""
    order = []
    if not IS_WIN:
        order.append("libusb1")
    order.append("libusb0")
    if IS_WIN:
        order.append("libusb1")
    for mod_name in order:
        try:
            mod = __import__(f"usb.backend.{mod_name}", fromlist=["get_backend"])
            be = mod.get_backend()
            if be is not None:
                return be, mod_name
        except Exception:  # noqa: BLE001
            continue
    raise SystemExit("未找到可用 libusb 后端（需要 libusb0.dll 或 libusb-1.0.dll）")


class MSDisplay:
    """一块 MS912x 屏幕：HID 控制面 + bulk 视频面。"""

    def __init__(self, usb_dev, hid_path: str | None = None, name: str = "", panel: tuple[int, int] | None = None):
        self.usb = usb_dev
        self.hid_path = hid_path
        self.name = name or f"screen@{usb_dev.address}"
        self.usb_serial = ""
        self.panel = panel  # 逻辑分辨率（编辑器排版用）；None 表示未定
        self.stream: tuple[int, int] | None = None  # 面板真正接收的流尺寸
        self.chip_id = 0
        self.video_port = 0
        self.sdram_type = 0
        self.hpd = 0
        self.status = STATUS_OTHER
        self._hid = None
        self._opened = False
        self._claimed = False
        self._hid_lock = threading.Lock()
        self._output_enabled = False
        self._stream_vic = 0
        self._next_fid = 1
        self.frames_sent = 0
        self.bytes_sent = 0
        self.last_frame_ms = 0.0

    # ------------------------------------------------------------------ 发现
    @staticmethod
    def discover(vid: int = VID, pid: int = PID, verbose: bool = True) -> list["MSDisplay"]:
        """枚举并配对 HID 控制面与 bulk 视频面。

        Windows 双屏仅接受唯一且相同的 ContainerID。身份暂缺时等待重扫。
        """
        be, kind = _usb_backend()
        usbs = [d for d in usb.core.find(find_all=True, backend=be) if d.idVendor == vid and d.idProduct == pid]
        usbs.sort(key=lambda d: (d.bus, d.address))

        hids = []
        if IS_WIN:
            from hidwin import enumerate_hid

            hids = enumerate_hid(vid, pid)

        # 读 USB 序列号
        usb_serials = {}
        for d in usbs:
            try:
                usb_serials[_address(d)] = d.serial_number or ""
            except Exception:  # noqa: BLE001
                usb_serials[_address(d)] = ""

        with _pair_lock:
            paired = {_address(instance.usb): path for path, instance in _active_hids.items()}
        video, control = {}, {}
        if IS_WIN and kind == 'libusb0':
            video, control = _containers(usbs, hids, vid, pid)
        strict = IS_WIN and kind in ('libusb0', 'libusb1') and (vid, pid) == (VID, PID)
        paired = _pair_interfaces(usbs, hids, usb_serials, paired, video, control, strict=strict)

        out = []
        for d in usbs:
            m = MSDisplay(d, paired.get(_address(d)), f"{vid:04x}:{pid:04x}@{d.address}")
            m.usb_serial = usb_serials.get(_address(d), "")
            m.container_id = video.get(_address(d), '') if strict else ''
            out.append(m)
        if verbose:
            print(
                f"[discover] backend={kind} 屏幕={len(out)} HID={len(hids)}",
                file=sys.stderr,
            )
            for m in out:
                print(f"  - {m.name} hid={'有' if m.hid_path else '无'}", file=sys.stderr)
        return out

    # ------------------------------------------------------------------ 打开
    def open(self) -> "MSDisplay":
        if IS_WIN and not self.hid_path:
            raise RuntimeError(f'{self.name}: HID 尚未配对，等待重新枚举')
        if IS_WIN:
            with _pair_lock:
                if self.hid_path in _active_hids:
                    raise RuntimeError(f'{self.name}: HID 已被占用，等待重新配对')
                _active_hids[self.hid_path] = self
        try:
            self._open_interfaces()
            # claim 期间可能发生重新枚举。发送任何屏幕控制命令前再核对一次。
            if getattr(self, 'container_id', ''):
                from types import SimpleNamespace
                v, c = _containers([self.usb], [SimpleNamespace(path=self.hid_path)], VID, PID)
                if not (v.get(_address(self.usb)) == self.container_id == c.get(self.hid_path)):
                    raise RuntimeError(f'{self.name}: USB 配对已变化，等待重新枚举')
            return self
        except BaseException:
            self.close()
            raise

    def _open_interfaces(self):
        # 视频面：只 claim interface 3（interface 0 归 Windows HID 驱动）
        try:
            if self.usb.is_kernel_driver_active(INTF_VIDEO):
                self.usb.detach_kernel_driver(INTF_VIDEO)
        except (usb.core.USBError, NotImplementedError, ValueError):
            pass
        try:
            usb.util.claim_interface(self.usb, INTF_VIDEO)
            self._claimed = True
        except (usb.core.USBError, AttributeError) as e:
            raise RuntimeError(f"{self.name}: claim interface 3 失败：{e}") from e
        try:
            self.usb.clear_halt(EP_OUT)
        except Exception:  # noqa: BLE001
            pass

        # 控制面
        if IS_WIN and self.hid_path:
            from hidwin import HidFeature

            try:
                self._hid = HidFeature(self.hid_path, report_len=9)
            except OSError as e:
                # 控制面打不开时回滚视频面，避免句柄泄漏
                self.close()
                raise RuntimeError(f"{self.name}: 打开 HID 控制面失败：{e}") from e
        self._opened = True
        return self

    def close(self) -> None:
        try:
            self._close_interfaces()
        finally:
            with _pair_lock:
                if _active_hids.get(self.hid_path) is self:
                    del _active_hids[self.hid_path]

    def _close_interfaces(self):
        if self._hid is not None:
            try:
                self._hid.close()
            finally:
                self._hid = None
        if self._claimed:
            try:
                usb.util.release_interface(self.usb, INTF_VIDEO)
            except Exception:  # noqa: BLE001
                pass
            self._claimed = False
        try:
            usb.util.dispose_resources(self.usb)
        except Exception:  # noqa: BLE001
            pass
        self._opened = False

    def __enter__(self) -> "MSDisplay":
        return self.open()

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------ HID 控制面
    def hid_set(self, payload) -> None:
        data = bytes(payload)[:8].ljust(8, b"\x00")
        with self._hid_lock:
            if self._hid is not None:
                self._hid.set_feature(data)
            else:  # 非 Windows / 无 HID 路径：走 libusb 控制传输
                self.usb.ctrl_transfer(0x21, 0x09, 0x0300, INTF_HID, data, timeout=1000)

    def hid_get(self) -> bytes:
        """返回 8 字节 payload（已去掉 report ID 字节）。"""
        with self._hid_lock:
            if self._hid is not None:
                return self._hid.get_feature()[1:9]
            raw = bytes(self.usb.ctrl_transfer(0xA1, 0x01, 0x0300, INTF_HID, 8, timeout=1000))
        return raw[:8]

    def xdata_read(self, addr: int) -> int:
        self.hid_set([0xB5, (addr >> 8) & 0xFF, addr & 0xFF])
        r = self.hid_get()
        if len(r) < 4:
            raise IOError(f"{self.name}: xdata 响应过短 {r.hex()}")
        return r[3]

    def xdata_read_n(self, addr: int, n: int) -> bytes:
        out = bytearray()
        off = 0
        while off < n:
            self.hid_set([0xB5, ((addr + off) >> 8) & 0xFF, (addr + off) & 0xFF])
            r = self.hid_get()
            out += r[3 : 3 + min(4, n - off)]
            off += 4
        return bytes(out)

    def xdata_write(self, addr: int, value: int) -> None:
        self.hid_set([0xB6, (addr >> 8) & 0xFF, addr & 0xFF, value & 0xFF])

    def _wait_zero(self, addr: int, timeout_s: float = 1.5, label: str = "") -> bool:
        deadline = time.time() + timeout_s
        last = -1
        while time.time() < deadline:
            try:
                last = self.xdata_read(addr)
                if last == 0:
                    return True
            except (usb.core.USBError, OSError):
                # HID 层的 IOError/OSError 与 libusb 的 USBError 都当作可重试
                pass
            time.sleep(0.002)
        print(f"[{self.name}] 等待 {label or hex(addr)} 超时 last={last:#x}", file=sys.stderr)
        return False

    def _a6(self, payload, status_key: str | None = None, settle: float = 0.02) -> None:
        self.hid_set(payload)
        time.sleep(settle)
        if status_key is not None and not self._wait_zero(self.status[status_key], label=status_key):
            raise RuntimeError(f"{self.name}: 命令 {status_key} 未完成")

    # ---------------------------------------------------------------- 指令
    def set_transfer_mode(self, mode: int = 3) -> None:
        self._a6([0xA6, 0x03, mode & 0xFF], "transfer_mode", settle=0.01)

    def set_power_on(self, on: bool) -> None:
        self._a6([0xA6, 0x07, 1 if on else 0], "power", settle=0.1)

    def set_video_on(self, on: bool) -> None:
        self._a6([0xA6, 0x05, 1 if on else 0], "video_on", settle=0.01)
        if not on:
            self._output_enabled = False

    def start_trans(self, on: bool) -> None:
        self._a6([0xA6, 0x04, 1 if on else 0], "trans", settle=0.01)

    def set_video_in(self, width: int, height: int, color: int) -> None:
        self._a6(
            [0xA6, 0x01, (width >> 8) & 0xFF, width & 0xFF, (height >> 8) & 0xFF, height & 0xFF, color & 0xFF, 0],
            "video_in",
            settle=0.01,
        )

    def set_video_out(self, width: int, height: int, vic: int = 0) -> None:
        self._a6(
            [0xA6, 0x02, vic & 0xFF, 0x00, (width >> 8) & 0xFF, width & 0xFF, (height >> 8) & 0xFF, height & 0xFF],
            "video_out",
            settle=0.02,
        )

    def frame_trigger(self, fid: int, delay_ms: int = 100) -> None:
        self.hid_set([0xA6, 0x00, fid & 0xFF, delay_ms & 0xFF, 0, 0, 0, 0])

    def set_screen_on(self, on: bool) -> None:
        port, chip = self.video_port, self.chip_id
        if chip == 0x9132:
            addr, bit, invert = (0xFB07, 0x02, True) if port == 5 else (0xF037, 0x01, False)
        elif port == 5:
            addr, bit, invert = 0xF507, 0x02, True
        elif port == 2:
            addr, bit, invert = 0xF004, 0x80, False
        elif port == 3:
            addr, bit, invert = 0xF030, 0x01, False
        elif port == 6:
            addr, bit, invert = 0xF005, 0x10, False
        else:
            addr, bit, invert = 0xF004, 0x02, False
        cur = self.xdata_read(addr)
        new = (cur & ~bit) if (on == invert) else (cur | bit)
        if new != cur:
            self.xdata_write(addr, new)

    # ---------------------------------------------------------------- 识别
    def read_edid(self) -> bytes:
        """从 xdata 0xC000 读 128 字节 EDID。"""
        return self.xdata_read_n(0xC000, 128)

    def read_model(self) -> str:
        """解析 EDID 描述块里的型号串（tag 0xFC）。

        型号串不一定在偏移 108：本机 VMAXB01 在 90、MCVKC03 在 108，
        因此四个描述块都要扫。
        """
        try:
            edid = self.read_edid()
        except (usb.core.USBError, OSError):
            return ""
        if len(edid) < 128 or edid[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
            return ""
        if sum(edid[:128]) & 0xFF:
            return ""  # checksum 错误，内容不可信
        for off in (54, 72, 90, 108):
            block = edid[off : off + 18]
            if len(block) < 18 or block[0:3] != b"\x00\x00\x00" or block[3] != 0xFC:
                continue
            text = block[5:18].split(b"\x0a")[0].decode("ascii", "ignore").strip()
            if text:
                return text
        return ""

    def identify(self, verbose: bool = True) -> dict:
        sig_f000 = self.xdata_read_n(0xF000, 3)
        chip = 0
        if len(sig_f000) >= 3 and sig_f000[1:] == b"\x16\x0a":
            chip = {0xB7: 0x912C, 0xA7: 0x912A}.get(sig_f000[0], 0x9120)
        sig_ff00 = self.xdata_read_n(0xFF00, 3)
        if len(sig_ff00) >= 3 and sig_ff00[1:] == b"\x13\x0a":
            chip = 0x9132
        self.chip_id = chip
        self.status = STATUS_9132 if chip == 0x9132 else STATUS_OTHER
        self.sdram_type = self.xdata_read(48)
        self.video_port = self.xdata_read(49)
        self.hpd = self.xdata_read(50)
        model = self.read_model()
        if model:
            if not self.panel:
                self.panel = PANEL_MODELS.get(model)
            self.stream = PANEL_STREAM.get(model, self.panel)
        info = {
            "name": self.name,
            "serial": self.usb_serial,
            "chip": f"0x{chip:04x}",
            "sig_9132": sig_ff00.hex(),
            "sig_f000": sig_f000.hex(),
            "port": self.video_port,
            "sdram": self.sdram_type,
            "hpd": self.hpd,
            "model": model,
            "panel": self.panel,
            "stream": self.stream,
        }
        if verbose:
            print(f"[id] {info}", file=sys.stderr)
        return info

    # ------------------------------------------------------------ 流初始化
    def init_stream(self, width: int, height: int, color: int = COLOR_BGR888, vic: int | None = None) -> None:
        if width % 2 and color == COLOR_UYVY:
            raise ValueError("UYVY 需要偶数宽度")
        if vic is None:
            if (width, height) not in VIC_TABLE:
                raise ValueError(
                    f"{self.name}: 分辨率 {width}x{height} 不在已知 VIC 表中。"
                    "盲目使用 VIC=0 会导致约 10Hz 的整屏闪烁，请显式传 vic 或修正分辨率。"
                )
            vic = VIC_TABLE[(width, height)]
        if not self.chip_id:
            self.identify(verbose=False)
        self.set_transfer_mode(3)
        self.xdata_write(0xDEEE, 1)
        self.set_power_on(True)
        self.set_video_on(False)
        self.set_screen_on(False)
        self.set_video_in(width, height, color)
        self.set_video_out(width, height, vic=vic)
        self.start_trans(True)
        self._stream_vic = vic
        # panel = 逻辑分辨率（编辑器排版用），stream = 真正推过去的流尺寸
        self.stream = (width, height)
        if self.panel is None:
            self.panel = (width, height)

    # ------------------------------------------------------------------ 帧
    @staticmethod
    def pack_frame(width: int, height: int, body: bytes) -> bytes:
        # 帧头把宽高压进 12bit / 12bit，超出会静默截断成错尺寸
        if not (1 <= width <= 0xFFF and 1 <= height <= 0xFFF):
            raise ValueError(f"帧尺寸 {width}x{height} 超出 12bit 字段范围")
        header = bytearray(8)
        struct.pack_into("<I", header, 0, 0xFF)
        header[4] = 0
        header[5] = (width >> 4) & 0xFF
        header[6] = ((width & 0x0F) << 4) | ((height >> 8) & 0x0F)
        header[7] = height & 0xFF
        trailer = bytes([0xFF, 0xC0, 0, 0, 0, 0, 0, 0])
        return bytes(header) + body + trailer

    def send_frame(
        self,
        width: int,
        height: int,
        body: bytes,
        color: int = COLOR_BGR888,
        trigger: bool = True,
        enable_output: bool = False,
        chunk: int = 0x80000,
        timeout: int = 8000,
    ) -> float:
        bpp = 2 if color == COLOR_UYVY else 3
        expect = width * height * bpp
        if len(body) != expect:
            raise ValueError(f"body 长度 {len(body)} != {expect}")
        frame = self.pack_frame(width, height, body)
        t0 = time.perf_counter()
        off = 0
        # bulk 超时也必须把 trigger 发出去，否则固件进入等待状态后画面永久冻结
        try:
            while off < len(frame):
                n = self.usb.write(EP_OUT, frame[off : off + chunk], timeout=timeout)
                if n <= 0:
                    raise RuntimeError(f"{self.name}: bulk 写入中断于 {off}/{len(frame)}")
                off += n
            self.usb.write(EP_OUT, b"", timeout=timeout)  # ZLP
        finally:
            if trigger:
                try:
                    self.frame_trigger(self._next_fid)
                except (usb.core.USBError, OSError):
                    pass
                self._next_fid ^= 1
        elapsed = time.perf_counter() - t0
        self.last_frame_ms = elapsed * 1000.0
        self.frames_sent += 1
        self.bytes_sent += len(frame)
        if enable_output and not self._output_enabled:
            self.set_screen_on(True)
            self.set_video_on(True)
            self._output_enabled = True
        return elapsed


# ------------------------------------------------------------ 像素编码
def rgb_to_bgr888(rgb: bytes) -> bytes:
    """RGB -> 线上 BGR888（color 0x11），0xFF 转义为 0xFE。

    实测该转义是本机固件要求的字节填充：不做会把最亮通道压到 254，
    屏幕上看不出差别，但字节流不会与帧头对齐。用 numpy 向量化，
    480×480 单帧约 0.4ms。
    """
    a = np.frombuffer(rgb, dtype=np.uint8).reshape(-1, 3)
    out = np.empty_like(a)
    out[:, 0] = a[:, 2]
    out[:, 1] = a[:, 1]
    out[:, 2] = a[:, 0]
    flat = out.reshape(-1)
    flat[flat == 0xFF] = 0xFE
    return flat.tobytes()


def rgb_to_uyvy(rgb: bytes, width: int, height: int) -> bytes:
    """RGB -> UYVY 4:2:2（color 0x22），BT.601 limited range。

    带宽只有 BGR888 的 2/3，实测 480×480 帧率从 28fps 提升到 59fps。
    """
    if width % 2:
        raise ValueError("UYVY 宽度必须为偶数")
    expect = width * height * 3
    if len(rgb) != expect:
        raise ValueError(f"rgb 长度 {len(rgb)} != {expect}")
    a = np.frombuffer(rgb, dtype=np.uint8).reshape(height, width, 3).astype(np.int32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    y = ((66 * r + 129 * g + 25 * b + 128) >> 8) + 16
    # Horizontal pairs share chroma. Sum first; average only once (9th bit).
    r2 = r[:, 0::2] + r[:, 1::2]
    g2 = g[:, 0::2] + g[:, 1::2]
    b2 = b[:, 0::2] + b[:, 1::2]
    u = ((-38 * r2 - 74 * g2 + 112 * b2 + 256) >> 9) + 128
    v = ((112 * r2 - 94 * g2 - 18 * b2 + 256) >> 9) + 128
    out = np.empty((height, width // 2, 4), dtype=np.uint8)
    out[..., 0] = np.clip(u, 0, 255)
    out[..., 1] = np.clip(y[:, 0::2], 0, 255)
    out[..., 2] = np.clip(v, 0, 255)
    out[..., 3] = np.clip(y[:, 1::2], 0, 255)
    return out.tobytes()


def encode(rgb: bytes, width: int, height: int, color: int) -> bytes:
    if color == COLOR_UYVY:
        return rgb_to_uyvy(rgb, width, height)
    if color == COLOR_BGR888:
        return rgb_to_bgr888(rgb)
    raise ValueError(f"不支持的 color=0x{color:02x}")
