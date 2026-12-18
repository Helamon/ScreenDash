# 二进制分发前核查 / Before distributing binaries

**2.2.0 只发布源码、成片和本机安装启动脚本。** CI 验证打包，不发布 EXE。不要把本地构建、已安装目录、wheel 缓存或恢复的 DLL 当作发布包上传。安装时校验 SHA-256 能确认文件身份，不能证明再分发权。

**2.2.0 publishes source, finished themes and local setup/launch scripts.** CI tests packaging but does not publish an EXE. Keep local builds, installed environments, wheel caches and restored DLLs out of release archives. SHA-256 identifies a file; it does not grant redistribution rights.

## 当前阻断项：PyAV / Current blocker: PyAV

核查对象 / Artifact: [av-19.0.2-cp312-abi3-win_amd64.whl](https://pypi.org/project/av/19.0.2/#files) · [Windows x64 pin](../requirements.txt)  
SHA-256: `3ce5a1d7b916d13c16ac58f1756f0fee4af2d53f02bc1403e18550b50d375a22`

| 核查项 / Check | 结果 / Finding |
| --- | --- |
| [PyAV bindings](https://github.com/PyAV-Org/PyAV/blob/v19.0.2/LICENSE.txt) | BSD-3-Clause，不能据此判断 FFmpeg 或编解码库的许可。 / Not a license for FFmpeg or its codecs. |
| FFmpeg 9.0.2 · libavcodec 63.1.102 | 自报 / reports `LGPL version 3 or later`; `--enable-shared --enable-version3 --enable-libx264 --enable-libx265`; 无 / no `--enable-gpl`. |
| Windows PE | 23 个 DLL 与 PyPI wheel 逐一匹配；`avcodec-63-*.dll` 的导入表直接列出 `libx264-165-*.dll` 和 `libx265-*.dll`。 / All 23 installed DLLs matched the wheel byte-for-byte. Both codecs are direct imports of the avcodec DLL. |
| [PyAV build reference](https://github.com/PyAV-Org/PyAV/blob/v19.0.2/scripts/ffmpeg-latest.json) → [pyav-ffmpeg 9.0.2-1](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-1/scripts/pkg.py) | [构建补丁 / Build patch](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-1/patches/ffmpeg.patch) 将这两个库从 `EXTERNAL_LIBRARY_GPL_LIST` 移到 `EXTERNAL_LIBRARY_VERSION3_LIST`。 / The patch moves both libraries from the GPL list to the version-3 list. |

[FFmpeg 9.0.2 的许可说明](https://github.com/FFmpeg/FFmpeg/blob/n9.0.2/LICENSE.md)将两者列为 GPL 库，要求组合时启用 GPL。构建补丁改变的是配置检查，不是授权。即使仅播放视频，分发时仍会带上这些 DLL。**暂不转发此 wheel 或包含它的 EXE**，也不要只删 DLL：直接导入会失效。

[FFmpeg 9.0.2's license notes](https://github.com/FFmpeg/FFmpeg/blob/n9.0.2/LICENSE.md) list both libraries as GPL and require GPL mode for that combination. Patching a configuration check does not change licensing. Even playback-only use would ship these DLLs. **Hold this wheel and any EXE containing it from distribution.** Simply deleting the DLLs would break direct imports.

### 本机复核 / Reproduce the checks

在已安装[开发依赖](../requirements-dev.txt)的 PowerShell 环境中运行。`library_meta` 是此版 PyAV 内部接口；换版本或平台后重新核查实际文件。

Run in PowerShell with the [development dependencies](../requirements-dev.txt) installed. `library_meta` is internal to this PyAV version. Recheck actual files for every version and platform.

```powershell
@'
from importlib.metadata import distribution
import av, av._core, pefile

print(av.__version__, av.ffmpeg_version_info, av._core.library_meta['libavcodec'])
dlls = [f for f in distribution('av').files if f.suffix == '.dll']
print(len(dlls), [f.name for f in dlls])
for f in dlls:
    if f.name.startswith('avcodec-'):
        with pefile.PE(str(f.locate())) as pe:
            print([entry.dll.decode() for entry in pe.DIRECTORY_ENTRY_IMPORT])
'@ | python -B -
```

## 发布前待办 / Release checklist

1. **选择视频构建。** 优先用未改许可检查的 FFmpeg 重建 PyAV，排除 x264、x265、其他 GPL 和 `nonfree` 组件，核对配置和实际链接并回归测试 13 套成片。如保留 GPL 组件，先核实组合许可兼容性、整体分发条件和完整对应源码义务；单独评估编解码专利。  
   **Choose a media build.** Prefer rebuilding PyAV against FFmpeg with unmodified license checks and without x264, x265, other GPL or `nonfree` components. Check linkage and test all 13 themes. If retaining GPL components, first resolve license compatibility, terms for the combined work and complete corresponding source obligations. Assess [codec patents](https://ffmpeg.org/legal.html) separately.
2. **按实物清点。** 从干净环境生成并解包候选产物，记录文件、版本、哈希、来源、静态链接库和运行时钩子。检查 [Python 许可](https://docs.python.org/3.13/license.html)、NumPy 的 OpenBLAS/LAPACK 和编译器运行库、Pillow 的图像库、PyAV 的[外部库](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.0.2-1/scripts/build-ffmpeg.py)以及 pywebview 的 JS 和 DLL。[PyInstaller 例外](https://pyinstaller.org/en/stable/license.html)不替依赖授权。  
   **Inventory the unpacked build.** Record files, versions, hashes, origins, statically linked code and runtime hooks. Review Python, NumPy's BLAS/LAPACK and compiler runtimes, Pillow codecs, PyAV's external libraries and pywebview's JavaScript and DLLs. The PyInstaller exception does not cover dependencies.
3. **随包提供许可与源码。** 收齐版权、免责、许可全文及适用的 NOTICE；按条款提供精确对应的源码、修改、构建脚本与安装说明。对 pystray 等 LGPL 库附 [GPL](https://github.com/moses-palmer/pystray/blob/v0.19.5/COPYING) 和 [LGPL](https://github.com/moses-palmer/pystray/blob/v0.19.5/COPYING.LGPL)，明确允许为调试修改而逆向，实测替换兼容库或提供可重新组合的材料。单文件打包不会自动满足这些要求。  
   **Supply notices and source.** Include copyrights, disclaimers, licenses and applicable NOTICE files. Provide matching source, changes, build scripts and installation information as required. For LGPL libraries such as pystray, include both license texts, permit reverse engineering to debug changes and test replacement or supply relinking materials. A single-file build does not establish compliance.
4. **分别核对外部组件。** pywebview 内的 Core、WinForms 和 Loader 与 [WebView2 SDK 1.0.3856.49](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49/License) 文件一致；[Runtime 分发](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)另计。若收录[传感器组件](SENSORS.md)，落实 MPL 覆盖文件源码获取方式和其他包的声明要求。未确认授权的驱动、字体、运行库及[素材](ARTWORK.md)不得加入。  
   **Check external components separately.** pywebview's Core, WinForms and Loader match the linked WebView2 SDK; Runtime terms are separate. For optional sensors, provide access to MPL-covered source and meet the other packages' notice terms. Exclude drivers, fonts, runtimes and artwork without verified rights.

[第三方清单 / Dependency index](../THIRD_PARTY_NOTICES.md) · 这是发布检查表，不是法律意见或二进制授权证明。 / This checklist is not legal advice or clearance to redistribute binaries.
