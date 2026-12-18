"""低负担硬件监控：psutil 基础值 + NVIDIA nvidia-smi + 可选 LHM。

LHM 读取温度需要管理员权限；本程序不自动提权、不读写风扇控制，只读传感器。
当用户未提升权限时会优雅降级，温度显示 --。
"""
from __future__ import annotations

import csv
import io
import os
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import psutil


@dataclass
class Snapshot:
    timestamp: float
    cpu_percent: float
    cpu_freq_mhz: float
    ram_percent: float
    ram_used_gb: float
    gpu_name: str = ""
    gpu_temp_c: float | None = None
    gpu_percent: float | None = None
    gpu_clock_mhz: float | None = None
    gpu_mem_used_mb: float | None = None
    gpu_mem_total_mb: float | None = None
    gpu_fan_percent: float | None = None
    gpu_power_w: float | None = None
    cpu_temp_c: float | None = None
    cpu_power_w: float | None = None
    net_up_mbps: float | None = None
    net_down_mbps: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class Telemetry:
    def __init__(self, interval: float = 1.0, nvidia_smi: str | None = None):
        self.interval = interval
        self.nvidia_smi = nvidia_smi or self._find_nvidia_smi()
        self._lhm_computer = None
        self._lhm_open = False
        self._last_lhm = 0.0
        self._last_gpu = 0.0
        self._cpu_temp: float | None = None
        self._cpu_power: float | None = None
        self._gpu_temp: float | None = None
        self._gpu_load: float | None = None
        self._gpu_clock: float | None = None
        self._gpu_power: float | None = None
        self._gpu_mem_used: float | None = None
        self._gpu_mem_total: float | None = None
        self._gpu_name = ""
        self._gpu_fan: float | None = None
        self._last_net = psutil.net_io_counters()
        self._last_net_t = time.perf_counter()
        self.net_up_mbps: float | None = None
        self.net_down_mbps: float | None = None
        # 诊断用：LHM 打开到什么程度、看到了哪些温度/功耗传感器
        self.lhm_status = "not-started"
        self.lhm_detail: dict[str, object] = {}
        psutil.cpu_percent(interval=None)

    @staticmethod
    def _find_nvidia_smi() -> str | None:
        candidates = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "NVIDIA Corporation" / "NVSMI" / "nvidia-smi.exe",
            Path(r"C:\Windows\System32\nvidia-smi.exe"),
        ]
        for p in candidates:
            if p.is_file():
                return str(p)
        return None

    def _read_gpu(self) -> None:
        # nvidia-smi 每次都要创建进程，2 秒一次足够（GPU 频率/负载变化远慢于此）
        if not self.nvidia_smi or time.monotonic() - self._last_gpu < 2.0:
            return
        self._last_gpu = time.monotonic()
        fields = "name,temperature.gpu,utilization.gpu,clocks.sm,memory.used,memory.total,fan.speed,power.draw"
        try:
            cp = subprocess.run(
                [self.nvidia_smi, f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=1.5, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            row = next(csv.reader(io.StringIO(cp.stdout)))
            row = [x.strip() for x in row]
            def val(i: int) -> float | None:
                try:
                    return float(row[i])
                except (ValueError, IndexError):
                    return None
            self._gpu_name = row[0] if row else ""
            self._gpu_temp = val(1)
            self._gpu_load = val(2)
            self._gpu_clock = val(3)
            self._gpu_mem_used = val(4)
            self._gpu_mem_total = val(5)
            self._gpu_fan = val(6)
            self._gpu_power = val(7)
        except (OSError, subprocess.SubprocessError, StopIteration):
            return

    def _read_lhm(self) -> None:
        """读取温度/功耗。默认 3 秒采一次，降低 SMBus/驱动负担。"""
        if os.environ.get("SCREENDASH_NO_LHM"):
            self.lhm_status = "disabled(env)"
            return
        if time.monotonic() - self._last_lhm < 3.0:
            return
        self._last_lhm = time.monotonic()
        try:
            if self._lhm_computer is None:
                import ctypes
                if not ctypes.windll.shell32.IsUserAnAdmin():
                    self.lhm_status = "denied(not-admin)"
                    return
                from lhm import load_lhm
                Computer = load_lhm()
                c = Computer()
                c.IsCpuEnabled = True
                c.IsGpuEnabled = False  # GPU 已由 nvidia-smi 读取
                c.IsMotherboardEnabled = True
                c.IsMemoryEnabled = False
                c.IsStorageEnabled = False
                c.IsNetworkEnabled = False
                c.Open()
                self._lhm_computer = c
                self._lhm_open = True
                self.lhm_status = "open"
            for hw in self._lhm_computer.Hardware:
                hw.Update()
                if str(hw.HardwareType) != "Cpu":
                    continue
                temps = []
                seen: dict[str, object] = {}
                for sensor in hw.Sensors:
                    st = str(sensor.SensorType)
                    name = str(sensor.Name)
                    val = float(sensor.Value) if sensor.Value is not None else None
                    if st in ("Temperature", "Power") and len(seen) < 40:
                        seen[f"{st}:{name}"] = val
                    if val is None:
                        continue
                    if st == "Temperature" and name in ("Core Max", "CPU Package"):
                        temps.append(val)
                    if st == "Power" and "Package" in name:
                        self._cpu_power = val
                if temps:
                    self._cpu_temp = max(temps)
                self.lhm_detail = {"cpu": str(hw.Name), "sensors": seen}
        except Exception as exc:  # noqa: BLE001
            # LHM 的 .NET 依赖或权限不可用时，其他采样仍正常工作
            self.lhm_status = f"error: {type(exc).__name__}: {exc}"
            return

    def sample(self) -> Snapshot:
        cpu = psutil.cpu_percent(interval=None)
        freq = psutil.cpu_freq()
        mem = psutil.virtual_memory()
        net = psutil.net_io_counters()
        now = time.perf_counter()
        elapsed = max(0.01, now - self._last_net_t)
        self.net_up_mbps = (net.bytes_sent - self._last_net.bytes_sent) / elapsed / 1e6
        self.net_down_mbps = (net.bytes_recv - self._last_net.bytes_recv) / elapsed / 1e6
        self._last_net, self._last_net_t = net, now
        self._read_gpu()
        self._read_lhm()
        return Snapshot(
            timestamp=time.time(), cpu_percent=cpu,
            cpu_freq_mhz=float(freq.current) if freq else 0.0,
            ram_percent=mem.percent, ram_used_gb=mem.used / (1024 ** 3),
            gpu_name=self._gpu_name, gpu_temp_c=self._gpu_temp,
            gpu_percent=self._gpu_load, gpu_clock_mhz=self._gpu_clock,
            gpu_mem_used_mb=self._gpu_mem_used, gpu_mem_total_mb=self._gpu_mem_total,
            gpu_fan_percent=self._gpu_fan, gpu_power_w=self._gpu_power,
            cpu_temp_c=self._cpu_temp, cpu_power_w=self._cpu_power,
            net_up_mbps=self.net_up_mbps, net_down_mbps=self.net_down_mbps,
        )

    def close(self) -> None:
        if self._lhm_open and self._lhm_computer is not None:
            try:
                self._lhm_computer.Close()
            except Exception:
                pass
        self._lhm_open = False
        self._lhm_computer = None
