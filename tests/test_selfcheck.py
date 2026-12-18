"""首次运行环境自检测试：全部走探测函数注入，不接触真实硬件/真实进程。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import selfcheck  # noqa: E402


# ---------------------------------------------------------------------------
# 固定测试数据
# ---------------------------------------------------------------------------
PNPUTIL_WITH_LIBUSB = """
Microsoft PnP 工具

实例 ID:                USB\\VID_345F&PID_9132&MI_03\\7&ABCDEF01&0&0003
设备描述:              MS USB Display
类名:                    MSDisplay
制造商:                MS
状态:                    已启动
驱动程序名称:        oem3.inf
服务:                    libusb0
"""

PNPUTIL_WITHOUT_LIBUSB = """
Microsoft PnP 工具

实例 ID:                USB\\VID_345F&PID_9132\\5&2A1B3C4D&0&1
设备描述:              MS912x USB Display
类名:                    USB
驱动程序名称:        usbccgp.sys
服务:                    usbccgp
"""

PNPUTIL_NO_SCREEN = """
Microsoft PnP 工具

实例 ID:                USB\\VID_1234&PID_5678\\5&AAAA&0&1
设备描述:              通用 USB 集线器
驱动程序名称:        usbhub.sys
"""

PNPUTIL_OTHER_DEVICE_HAS_LIBUSB = """
Microsoft PnP 工具

实例 ID:                USB\\VID_1111&PID_2222\\5&BBBB&0&1
设备描述:              别的 libusb 设备
驱动程序名称:        libusb0.inf

实例 ID:                USB\\VID_345F&PID_9132\\5&2A1B3C4D&0&1
设备描述:              MS912x USB Display
驱动程序名称:        hidusb.sys
"""

TASKLIST_RUNNING = '"MythCool.exe","4321","Console","1","12,345 K"\n'
TASKLIST_NOT_RUNNING_ZH = "信息: 没有运行的任务匹配指定标准。\n"
TASKLIST_NOT_RUNNING_EN = (
    "INFO: No tasks are running which match the specified criteria.\n"
)


def _ok_probes() -> dict:
    return {
        "driver_probe": lambda: (True, "libusb-win32 驱动已就位"),
        "enum_probe": lambda: (True, "没有枚举失败的 USB 设备"),
        "mythcool_probe": lambda: (True, "未检测到 Myth.Cool 进程"),
        "admin_probe": lambda: (True, "当前以管理员身份运行"),
        "screens_probe": lambda: (True, "枚举到 2 块屏幕"),
    }


def _assert_structure(result: dict) -> None:
    assert set(result) == {"ok", "checks"}
    assert isinstance(result["ok"], bool)
    checks = result["checks"]
    assert [c["id"] for c in checks] == ["driver", "enum", "mythcool", "admin", "screens"]
    assert [c["name"] for c in checks] == [
        "USB 驱动",
        "USB 枚举异常",
        "官方软件已退出",
        "管理员权限",
        "屏幕连接",
    ]
    for check in checks:
        assert set(check) == {"id", "name", "ok", "detail", "action"}
        assert isinstance(check["ok"], bool)
        assert isinstance(check["detail"], str) and check["detail"]
        assert isinstance(check["action"], str) and check["action"]


# ---------------------------------------------------------------------------
# 集成行为
# ---------------------------------------------------------------------------
def test_all_checks_pass():
    result = selfcheck.run_selfcheck(**_ok_probes())

    _assert_structure(result)
    assert result["ok"] is True
    assert all(check["ok"] for check in result["checks"])
    assert all(check["action"] == "无需处理" for check in result["checks"])


def test_driver_missing_fails_only_driver():
    probes = _ok_probes()
    probes["driver_probe"] = lambda: (False, "未发现 VID_345F&PID_9132 设备")

    result = selfcheck.run_selfcheck(**probes)

    assert result["ok"] is False
    by_id = {check["id"]: check for check in result["checks"]}
    assert by_id["driver"]["ok"] is False
    assert "未发现" in by_id["driver"]["detail"]
    assert by_id["driver"]["action"] != "无需处理"
    assert all(by_id[cid]["ok"] for cid in ("enum", "mythcool", "admin", "screens"))


def test_mythcool_running_fails():
    probes = _ok_probes()
    probes["mythcool_probe"] = lambda: (False, "Myth.Cool 正在运行（PID 4321）")

    result = selfcheck.run_selfcheck(**probes)

    assert result["ok"] is False
    mythcool = next(c for c in result["checks"] if c["id"] == "mythcool")
    assert mythcool["ok"] is False
    assert "PID 4321" in mythcool["detail"]
    assert "退出" in mythcool["action"]


def test_not_admin_fails():
    probes = _ok_probes()
    probes["admin_probe"] = lambda: (False, "当前不是管理员")

    result = selfcheck.run_selfcheck(**probes)

    assert result["ok"] is False
    admin = next(c for c in result["checks"] if c["id"] == "admin")
    assert admin["ok"] is False
    assert "管理员身份运行" in admin["action"]


def test_screens_probe_exception_is_captured():
    probes = _ok_probes()

    def boom() -> tuple[bool, str]:
        raise RuntimeError("USB 枚举炸了")

    probes["screens_probe"] = boom

    result = selfcheck.run_selfcheck(**probes)

    assert result["ok"] is False
    screens = next(c for c in result["checks"] if c["id"] == "screens")
    assert screens["ok"] is False
    assert "RuntimeError" in screens["detail"]
    assert "USB 枚举炸了" in screens["detail"]


def test_run_selfcheck_never_raises_for_any_probe_failure():
    def raiser(exc: BaseException):
        def probe() -> tuple[bool, str]:
            raise exc

        return probe

    result = selfcheck.run_selfcheck(
        driver_probe=raiser(subprocess.TimeoutExpired("pnputil", 5)),
        enum_probe=raiser(OSError("powershell 不见了")),
        mythcool_probe=raiser(OSError("tasklist 不见了")),
        admin_probe=raiser(SystemExit("权限接口不可用")),
        screens_probe=raiser(RuntimeError("未知错误")),
    )

    _assert_structure(result)
    assert result["ok"] is False
    assert all(check["ok"] is False for check in result["checks"])


def test_enum_failure_is_reported_with_replug_hint():
    probes = _ok_probes()
    probes["enum_probe"] = lambda: (False, "有 1 个 USB 设备在枚举阶段失败")

    result = selfcheck.run_selfcheck(**probes)

    assert result["ok"] is False
    enum = next(c for c in result["checks"] if c["id"] == "enum")
    assert enum["ok"] is False
    assert "拔掉" in enum["action"] or "重新插" in enum["action"]


def test_probe_truthy_value_is_coerced_to_bool():
    probes = _ok_probes()
    probes["driver_probe"] = lambda: (1, "驱动正常")  # type: ignore[return-value]

    result = selfcheck.run_selfcheck(**probes)

    assert result["ok"] is True
    assert next(c for c in result["checks"] if c["id"] == "driver")["ok"] is True


# ---------------------------------------------------------------------------
# pnputil / tasklist 输出解析
# ---------------------------------------------------------------------------
def test_pnputil_output_with_libusb_driver():
    ok, detail = selfcheck._inspect_pnputil_output(PNPUTIL_WITH_LIBUSB)

    assert ok is True
    assert "libusb" in detail


def test_pnputil_output_with_wrong_driver():
    ok, detail = selfcheck._inspect_pnputil_output(PNPUTIL_WITHOUT_LIBUSB)

    assert ok is False
    assert "不是 libusb-win32" in detail


def test_pnputil_output_without_screen():
    ok, detail = selfcheck._inspect_pnputil_output(PNPUTIL_NO_SCREEN)

    assert ok is False
    assert "未发现" in detail


def test_pnputil_output_does_not_borrow_driver_from_other_device():
    ok, _ = selfcheck._inspect_pnputil_output(PNPUTIL_OTHER_DEVICE_HAS_LIBUSB)

    assert ok is False


def test_tasklist_detects_running_mythcool():
    ok, detail = selfcheck._inspect_tasklist_output(TASKLIST_RUNNING)

    assert ok is False
    assert "4321" in detail


@pytest.mark.parametrize("text", [TASKLIST_NOT_RUNNING_ZH, TASKLIST_NOT_RUNNING_EN])
def test_tasklist_detects_absent_mythcool(text):
    ok, detail = selfcheck._inspect_tasklist_output(text)

    assert ok is True
    assert "未检测到" in detail


# ---------------------------------------------------------------------------
# 默认探测函数的容错（不依赖真实设备）
# ---------------------------------------------------------------------------
def test_default_driver_probe_runs_pnputil_with_timeout(monkeypatch):
    seen: dict = {}

    class Done:
        returncode = 0
        stdout = PNPUTIL_WITH_LIBUSB
        stderr = ""

    def fake_run(args, **kwargs):
        seen["args"] = args
        seen["kwargs"] = kwargs
        return Done()

    monkeypatch.setattr(selfcheck.subprocess, "run", fake_run)

    ok, _ = selfcheck._default_driver_probe()

    assert ok is True
    assert seen["args"][:2] == ["pnputil", "/enum-devices"]
    assert "/services" in seen["args"]
    assert "/connected" in seen["args"]
    assert seen["kwargs"]["timeout"] <= 5
    assert seen["kwargs"]["timeout"] == selfcheck._SUBPROCESS_TIMEOUT


def test_default_driver_probe_handles_timeout(monkeypatch):
    def fake_run(args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs.get("timeout", 5))

    monkeypatch.setattr(selfcheck.subprocess, "run", fake_run)

    ok, detail = selfcheck._default_driver_probe()

    assert ok is False
    assert "超时" in detail


@pytest.mark.skipif(sys.platform != "win32" or os.getenv('SCREENDASH_HARDWARE_TESTS') != '1',
                    reason="Requires explicit opt-in to probe real hardware on Windows")
def test_run_selfcheck_default_never_raises():
    """端到端冒烟：真实探测可以失败，但绝不能抛异常或破坏返回结构。"""
    result = selfcheck.run_selfcheck()

    _assert_structure(result)
    assert isinstance(result["ok"], bool)
