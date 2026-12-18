# 可选 CPU 传感器 / Optional CPU sensors

不需要 CPU 温度与封装功耗时可跳过。基本采样不依赖这些 DLL。运行时仅在管理员权限下尝试 LibreHardwareMonitor；读数仍取决于硬件和驱动。可在启动前设置 `SCREENDASH_NO_LHM=1` 禁用。此功能与屏幕 USB 驱动无关。

Skip this for basic telemetry. CPU temperature and package power depend on hardware and drivers. ScreenDash only attempts LibreHardwareMonitor when elevated; set `SCREENDASH_NO_LHM=1` before launch to opt out. This is unrelated to USB display drivers.

## 本地恢复 / Local restore

Windows x64 · Python 3.13 · PowerShell。先阅读下方许可。关闭 ScreenDash，在仓库根目录使用普通权限执行。恢复脚本只用标准库，不运行 DLL、不安装驱动、不修改系统设置。应用运行时另需 `pythonnet` 与 .NET Framework 4.7.2 或更高版本。

Review the licenses below, close ScreenDash and run from the repository root without elevation. The standard-library script does not load DLLs, install drivers or change system settings. At runtime, the app needs `pythonnet` and .NET Framework 4.7.2 or newer.

```powershell
.\.venv\Scripts\python.exe -B tools\restore_sensors.py --accept-licenses
.\.venv\Scripts\python.exe -B tools\restore_sensors.py --check
```

从 [NuGet](https://www.nuget.org/) 下载，按[锁文件](../tools/sensors.lock.json)逐个校验原包和指定 DLL 的 SHA-256，全部通过才发布至 `vendor/bin`。`--check` 只读、离线。已有有效目录会复用；如目录不完整、有额外文件或哈希错误，请查明原因并移走旧目录后再试，不要绕过校验。

The script verifies both the NuGet archives and the exact DLLs against the [SHA-256 lock](../tools/sensors.lock.json) before publishing all 21 files to `vendor/bin`. `--check` is offline and read-only. A valid installation is reused. If any file is missing, unexpected or mismatched, investigate and move the old directory aside before retrying. Never bypass verification.

**离线 / Offline:** `--urls` 只列出下载地址。在可联网机器上下载全部原包，保留原文件名，复制到仓库外同一目录。`--packages` 不联网。 / `--urls` only prints URLs. On a connected machine, download all the original packages. Keep their filenames and transfer them to one directory outside the checkout. `--packages` never falls back to the network.

```powershell
.\.venv\Scripts\python.exe -B tools\restore_sensors.py --urls
.\.venv\Scripts\python.exe -B tools\restore_sensors.py --accept-licenses --packages D:\NuGetOffline
```

## 上游源码和许可 / Upstream sources and licenses

| 组件与版本 / Components and versions | 源码 / Source | 许可 / License |
|---|---|---|
| LibreHardwareMonitorLib 0.9.6 | [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/tree/3d331e3370efb858411f19511373eff65a218701) | [MPL-2.0](https://www.mozilla.org/MPL/2.0/) |
| DiskInfoToolkit 1.1.2 | [DiskInfoToolkit](https://github.com/Blacktempel/DiskInfoToolkit/tree/25319eae5781e75bcf141e844ceab2afe94d40ea) | MPL-2.0 |
| RAMSPDToolkit-NDD 1.4.2 | [RAMSPDToolkit](https://github.com/Blacktempel/RAMSPDToolkit/tree/3b47b960e0830fef344624ad5e389675d5f0a1ce) | MPL-2.0 |
| HidSharp 2.6.4 | [HIDSharp](https://github.com/SeekHisKingdom/HIDSharp) · [2.6.4](https://software.seekye.com/hidsharp) | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| System.Management 10.0.2 | [dotnet](https://github.com/dotnet/dotnet/tree/44525024595742ebe09023abe709df51de65009b) | [MIT](https://licenses.nuget.org/MIT) |
| Microsoft.Bcl.AsyncInterfaces, System.CodeDom, System.Collections.Immutable, System.Formats.Nrbf, System.IO.Pipelines, System.Reflection.Metadata, System.Resources.Extensions, System.Text.Encodings.Web, System.Text.Json, System.Threading.AccessControl — 10.0.3 | [dotnet](https://github.com/dotnet/dotnet/tree/c2435c3e0f46de784341ac3ed62863ce77e117b4) | MIT |
| Microsoft.Bcl.HashCode 6.0.0 | [maintenance-packages](https://github.com/dotnet/maintenance-packages/tree/d0c2a5a83211e271826172a6b0510c25a52dbd53) | MIT |
| System.Buffers 4.6.1 | [maintenance-packages](https://github.com/dotnet/maintenance-packages/tree/6b84308c9ad012f53240d72c1d716d7e42546483) | MIT |
| System.Memory 4.6.3, System.Runtime.CompilerServices.Unsafe 6.1.2, System.Threading.Tasks.Extensions 4.6.3 | [maintenance-packages](https://github.com/dotnet/maintenance-packages/tree/f62ca0009b038cab4725a720f386623a969d73ad) | MIT |
| System.Numerics.Vectors 4.5.0 | [corefx](https://github.com/dotnet/corefx/tree/30ab651fcb4354552bd4891619a0bdd81e0ebdbf) | MIT |

这些依赖不随源码仓库提供，也不适用 ScreenDash 的项目许可。HidSharp 包明确要求接受许可。恢复仅供本机使用，不会自动准备分发所需文件。分发前须核对各包和内嵌组件的条款，保留版权、许可及适用的 NOTICE，并按 MPL-2.0 向接收者提供相应受覆盖源码及获取说明。

These dependencies are not shipped with the source checkout or relicensed by ScreenDash. HidSharp explicitly requires license acceptance. Local restore does **not** prepare a redistribution bundle. Before distribution, review package and embedded-component terms, retain copyrights, licenses and applicable notices, and make the corresponding MPL-covered source available with retrieval instructions.
