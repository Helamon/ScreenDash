#!/usr/bin/env python3
"""Windows 原生 HID 控制面（hid.dll），用于 MS912x 屏幕的 Feature Report 通道。

为什么不用 libusb 走 interface 0：
  MS9132 的 interface 0 是标准 HID 设备，Windows 由 hidclass/hidusb 驱动接管，
  libusb0 无法 claim（win error 87）。而 interface 3（vendor 视频面）由
  libusb-win32 接管。因此控制面走 HidD_SetFeature/GetFeature，视频面走 bulk。

报文约定（与逆向结论一致）：
  8 字节 payload，report ID = 0
  HidD_SetFeature 的缓冲区 = [reportID(0)] + 8 字节 payload（共 9 字节）
  读取时返回 data 位于缓冲区第 1 字节起，故协议里的 response byte 3 == buf[4]
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("hidwin 仅在 Windows 可用")

hid = ctypes.WinDLL("hid.dll", use_last_error=True)
setupapi = ctypes.WinDLL("setupapi.dll", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)

GUID_DEVINTERFACE_HID = "{4D1E55B2-F16F-11CF-88CB-001111000030}"
DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
INVALID_HANDLE_VALUE = wt.HANDLE(-1).value
GENERIC_WRITE = 0x40000000
GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x01
FILE_SHARE_WRITE = 0x02
OPEN_EXISTING = 3

MAX_REPORT = 64


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wt.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wt.ULONG),
        ("VendorID", wt.USHORT),
        ("ProductID", wt.USHORT),
        ("VersionNumber", wt.USHORT),
    ]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wt.USHORT),
        ("UsagePage", wt.USHORT),
        ("InputReportByteLength", wt.USHORT),
        ("OutputReportByteLength", wt.USHORT),
        ("FeatureReportByteLength", wt.USHORT),
        ("Reserved", wt.USHORT * 17),
        ("NumberLinkCollectionNodes", wt.USHORT),
        ("NumberInputButtonCaps", wt.USHORT),
        ("NumberInputValueCaps", wt.USHORT),
        ("NumberInputDataIndices", wt.USHORT),
        ("NumberOutputButtonCaps", wt.USHORT),
        ("NumberOutputValueCaps", wt.USHORT),
        ("NumberOutputDataIndices", wt.USHORT),
        ("NumberFeatureButtonCaps", wt.USHORT),
        ("NumberFeatureValueCaps", wt.USHORT),
        ("NumberFeatureDataIndices", wt.USHORT),
    ]


setupapi.SetupDiGetClassDevsW.restype = wt.HANDLE
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
setupapi.SetupDiEnumDeviceInterfaces.restype = wt.BOOL
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    wt.HANDLE,
    ctypes.c_void_p,
    ctypes.POINTER(GUID),
    wt.DWORD,
    ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
]
setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wt.BOOL
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    wt.HANDLE,
    ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
    ctypes.c_void_p,
    wt.DWORD,
    ctypes.POINTER(wt.DWORD),
    ctypes.c_void_p,
]
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wt.HANDLE]

hid.HidD_GetAttributes.restype = wt.BOOL
hid.HidD_GetAttributes.argtypes = [wt.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
hid.HidD_GetFeature.restype = wt.BOOL
hid.HidD_GetFeature.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.ULONG]
hid.HidD_SetFeature.restype = wt.BOOL
hid.HidD_SetFeature.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.ULONG]
hid.HidD_GetProductString.restype = wt.BOOL
hid.HidD_GetProductString.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.ULONG]
hid.HidD_GetManufacturerString.restype = wt.BOOL
hid.HidD_GetManufacturerString.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.ULONG]
hid.HidD_GetSerialNumberString.restype = wt.BOOL
hid.HidD_GetSerialNumberString.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.ULONG]

kernel32.CreateFileW.restype = wt.HANDLE
kernel32.CreateFileW.argtypes = [
    wt.LPCWSTR,
    wt.DWORD,
    wt.DWORD,
    ctypes.c_void_p,
    wt.DWORD,
    wt.DWORD,
    wt.HANDLE,
]
kernel32.CloseHandle.argtypes = [wt.HANDLE]


def _guid_from_string(s: str) -> GUID:
    import uuid

    u = uuid.UUID(s)
    g = GUID()
    g.Data1, g.Data2, g.Data3 = u.time_low, u.time_mid, u.time_hi_version
    for i, b in enumerate(u.bytes[8:]):
        g.Data4[i] = b
    return g


def _string_prop(fn, handle, length=512) -> str:
    buf = ctypes.create_string_buffer(length)
    if fn(handle, buf, length):
        return buf.raw.decode("utf-16-le", "ignore").split("\x00")[0]
    return ""


class HidPath:
    """一个已定位但未打开的 HID 设备接口。"""

    def __init__(self, path: str, vid: int, pid: int, product: str, serial: str):
        self.path = path
        self.vid = vid
        self.pid = pid
        self.product = product
        self.serial = serial

    def __repr__(self) -> str:
        return f"HidPath({self.vid:04x}:{self.pid:04x} {self.product!r} sn={self.serial!r})"


def enumerate_hid(vid: int | None = None, pid: int | None = None) -> list[HidPath]:
    """枚举 HID 设备接口，可按 VID/PID 过滤。"""
    guid = _guid_from_string(GUID_DEVINTERFACE_HID)
    hdi = setupapi.SetupDiGetClassDevsW(
        ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
    )
    if hdi == INVALID_HANDLE_VALUE:
        raise OSError(f"SetupDiGetClassDevs 失败: {ctypes.get_last_error()}")

    out: list[HidPath] = []
    try:
        idx = 0
        while True:
            did = SP_DEVICE_INTERFACE_DATA()
            did.cbSize = ctypes.sizeof(did)
            if not setupapi.SetupDiEnumDeviceInterfaces(hdi, None, ctypes.byref(guid), idx, ctypes.byref(did)):
                break
            idx += 1
            need = wt.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdi, ctypes.byref(did), None, 0, ctypes.byref(need), None
            )
            if need.value == 0:
                continue
            buf = ctypes.create_string_buffer(need.value)
            # cbSize 在 64 位下为 8，32 位下为 6
            ctypes.memmove(buf, ctypes.byref(wt.DWORD(8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)), 4)
            if not setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdi, ctypes.byref(did), buf, need.value, ctypes.byref(need), None
            ):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            h = kernel32.CreateFileW(
                path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
            )
            if h == INVALID_HANDLE_VALUE:
                h = kernel32.CreateFileW(path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None)
            if h == INVALID_HANDLE_VALUE:
                continue
            try:
                attrs = HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(attrs)
                if not hid.HidD_GetAttributes(h, ctypes.byref(attrs)):
                    continue
                if vid is not None and attrs.VendorID != vid:
                    continue
                if pid is not None and attrs.ProductID != pid:
                    continue
                out.append(
                    HidPath(
                        path=path,
                        vid=attrs.VendorID,
                        pid=attrs.ProductID,
                        product=_string_prop(hid.HidD_GetProductString, h),
                        serial=_string_prop(hid.HidD_GetSerialNumberString, h),
                    )
                )
            finally:
                kernel32.CloseHandle(h)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdi)
    return out


class HidFeature:
    """对单个 HID 设备接口做 Feature Report 收发。"""

    def __init__(self, path: str, report_len: int = 9):
        self.path = path
        self.report_len = report_len
        self._h = kernel32.CreateFileW(
            path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
        )
        if self._h == INVALID_HANDLE_VALUE:
            raise OSError(f"CreateFile 失败（{ctypes.get_last_error()}）: {path}")

    def close(self) -> None:
        if self._h:
            kernel32.CloseHandle(self._h)
            self._h = None

    def __enter__(self) -> "HidFeature":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def set_feature(self, payload: bytes) -> None:
        p = bytes(payload)[: self.report_len - 1].ljust(self.report_len - 1, b"\x00")
        buf = ctypes.create_string_buffer(bytes([0]) + p, self.report_len)
        if not hid.HidD_SetFeature(self._h, buf, self.report_len):
            raise OSError(f"HidD_SetFeature 失败（{ctypes.get_last_error()}）")

    def get_feature(self) -> bytes:
        buf = ctypes.create_string_buffer(self.report_len)
        if not hid.HidD_GetFeature(self._h, buf, self.report_len):
            raise OSError(f"HidD_GetFeature 失败（{ctypes.get_last_error()}）")
        return buf.raw[: self.report_len]


if __name__ == "__main__":
    for p in enumerate_hid(0x345F, 0x9132):
        print(p)
