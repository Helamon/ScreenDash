"""本机可视化编辑器与控制台 HTTP API。

仅监听 127.0.0.1，不向局域网暴露；上传只接收图片/视频格式与 64MB 以内文件，
实际解码仍由 Pillow（像素上限）与 PyAV（时长上限）双重防护。
"""
from __future__ import annotations

import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import threading
import time
import urllib.parse
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from PIL import Image

from assets import AssetStore, IMAGE_EXTS, VIDEO_EXTS, assets_dir, bundle_dir
from imaging import enhance_frame, output_frame
from pages import PageStore
from schema import Page, schema_json, validate_page_dict
from studio import COLLECTION, Library, catalog, compose
from theme_store import MAX_CONFIG, MAX_PAGE_JSON, MAX_UPLOAD, ThemeStore, asset_refs as _asset_refs
from panel_color import PanelColor
from widgets import PageRenderer
from version import APP_VERSION

ALLOWED = set(IMAGE_EXTS)
VIDEO_ALLOWED = set(VIDEO_EXTS)
MIME = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".html": "text/html; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
        ".svg": "image/svg+xml", ".json": "application/json", ".mp4": "video/mp4"}


def validate_upload(data: bytes, filename: str) -> None:
    """原生选取与浏览器拖放使用相同的素材约束。"""
    suffix = Path(filename).suffix.lower()
    if not 0 < len(data) <= MAX_UPLOAD:
        raise ValueError('文件大小必须在 1B 到 64MB 之间')
    if suffix in VIDEO_ALLOWED:
        try:
            import av
            with av.open(io.BytesIO(data)) as container:
                if not container.streams.video:
                    raise ValueError('文件不含视频画面')
                stream = container.streams.video[0]
                duration = float(stream.duration * stream.time_base) if stream.duration else (container.duration or 0) / av.time_base
                if duration > 180:
                    raise ValueError('视频最长支持 180 秒')
                if stream.width * stream.height > 4096 * 4096:
                    raise ValueError('视频分辨率过高')
        except ImportError as e:
            raise ValueError('视频背景解码器不可用；请重新安装含 PyAV 的版本') from e
        except OSError as e:
            raise ValueError(f'无法识别视频文件：{e}') from e
    elif suffix in ALLOWED:
        try:
            with Image.open(io.BytesIO(data)) as im:
                if im.width * im.height > 40_000_000:
                    raise ValueError('图片像素过多（最多 4000 万）')
                im.verify()
        except (OSError, Image.DecompressionBombError) as e:
            raise ValueError(f'无法解码图片：{e}') from e
    else:
        raise ValueError('仅支持 png/jpg/webp/gif/bmp 图片或 mp4/m4v/webm/mov/mkv 视频')


def snapshot_data(snapshot: Any = None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """把 Telemetry Snapshot 映射到 schema.BINDINGS 的小数值字典。

    ``extra`` 用来补上 Snapshot 里没有、只有主程序知道的字段
    （推送帧率 `fps`、屏幕名 `screen.name`、运行时长 `uptime`）。
    """
    s = snapshot
    if s is None:
        out = {
            "cpu.load": 16.0, "cpu.temp": 48.0, "cpu.freq": 3150.0, "cpu.power": 65.0,
            "cpu.cores": os.cpu_count() or 0, "gpu.load": 28.0, "gpu.temp": 44.0,
            "gpu.clock": 1485.0, "gpu.power": 125.0, "gpu.mem_used": 2410.0,
            "gpu.mem_total": 12282.0, "gpu.mem_percent": 20.0, "gpu.fan": 30.0,
            "gpu.name": "GeForce RTX 4070 Ti", "ram.percent": 52.0, "ram.used": 16.2,
            "ram.total": 32.0, "net.up": 0.12, "net.down": 2.4,
            "time": time.strftime("%H:%M"), "date": time.strftime("%m/%d"),
            "weekday": "星期" + "一二三四五六日"[time.localtime().tm_wday],
            "uptime": "2天3小时", "fps": 30.0, "screen.name": "默认屏", "none": None,
        }
        if extra:
            out.update(extra)
        return out
    cpu_cores = os.cpu_count() or 0
    ram_total = getattr(s, "ram_total_gb", None)
    if ram_total is None:
        try:
            import psutil
            ram_total = psutil.virtual_memory().total / 1024**3
        except Exception:  # noqa: BLE001
            ram_total = 0
    used = getattr(s, "ram_used_gb", None)
    percent = getattr(s, "ram_percent", None)
    gpu_mem_used = getattr(s, "gpu_mem_used_mb", None)
    gpu_mem_total = getattr(s, "gpu_mem_total_mb", None)
    out = {
        "cpu.load": getattr(s, "cpu_percent", None), "cpu.temp": getattr(s, "cpu_temp_c", None),
        "cpu.freq": getattr(s, "cpu_freq_mhz", None), "cpu.power": getattr(s, "cpu_power_w", None),
        "cpu.cores": cpu_cores,
        "gpu.load": getattr(s, "gpu_percent", None), "gpu.temp": getattr(s, "gpu_temp_c", None),
        "gpu.clock": getattr(s, "gpu_clock_mhz", None), "gpu.power": getattr(s, "gpu_power_w", None),
        "gpu.mem_used": gpu_mem_used, "gpu.mem_total": gpu_mem_total,
        "gpu.mem_percent": (gpu_mem_used / gpu_mem_total * 100 if gpu_mem_used is not None and gpu_mem_total else None),
        "gpu.fan": getattr(s, "gpu_fan_percent", None), "gpu.name": getattr(s, "gpu_name", ""),
        "ram.percent": percent, "ram.used": used, "ram.total": ram_total,
        "net.up": getattr(s, "net_up_mbps", None), "net.down": getattr(s, "net_down_mbps", None),
        "time": time.strftime("%H:%M"), "date": time.strftime("%m/%d"),
        "weekday": "星期" + "一二三四五六日"[time.localtime().tm_wday],
        "uptime": "", "fps": 0.0, "screen.name": "", "none": None,
    }
    if extra:
        out.update(extra)
    return out


class EditorService:
    def __init__(self, pages: PageStore | None = None, data_provider=None,
                 status_provider=None, reload_callback=None, store: AssetStore | None = None,
                 screens_provider=None, extra_provider=None, monitor_request=None, panel_color=None):
        self.pages = pages or PageStore()
        self.panel_color = panel_color or PanelColor(self.pages.path.parent)
        self.library = Library(self.pages.path.parent)
        self.store = store or AssetStore()
        self.themes = ThemeStore(self.pages.path.parent, self.store)
        self._demo = data_provider is None
        self.data_provider = data_provider or (lambda: None)
        self.extra_provider = extra_provider or (lambda: {})
        self.status_provider = status_provider or (lambda: {"running": False, "screens": []})
        self.reload_callback = reload_callback or (lambda: None)
        self.monitor_request = monitor_request or (lambda: None)
        # 推流线程独占 USB 后，服务端再 discover() 会失败，所以由 app 提供缓存结果
        self.screens_provider = screens_provider or (lambda: None)
        self._preview_lock = threading.Lock()
        self._import_lock = threading.RLock()
        self._preview_cache: dict[str, tuple[float, bytes]] = {}
        self._renderer_cache: dict[str, tuple[str, PageRenderer]] = {}

    def data(self) -> dict[str, Any]:
        try:
            snapshot, extra = self.data_provider(), self.extra_provider()
        except Exception:  # noqa: BLE001
            snapshot, extra = None, {}
        # 模拟数据仅用于没有采集器的独立演示环境，真机采集失败不可伪造温度。
        return snapshot_data(object() if snapshot is None and not self._demo else snapshot, extra)

    def diag(self) -> dict[str, Any]:
        """排查用：当场采一帧，报告权限、LHM 状态和具体传感器值。"""
        import ctypes

        from telemetry import Telemetry

        t = Telemetry()
        try:
            t.sample()
            time.sleep(0.3)
            snap = t.sample()
        finally:
            t.close()
        return {
            "admin": bool(ctypes.windll.shell32.IsUserAnAdmin()),
            "lhm_status": getattr(t, "lhm_status", "?"),
            "lhm_detail": getattr(t, "lhm_detail", {}),
            "data": snapshot_data(snap, self.extra_provider()),
        }

    def _page_renderer(self, page: Page, scale: int = 1) -> PageRenderer:
        raw = json.dumps(page.to_dict(), sort_keys=True, ensure_ascii=False)
        cache_key = f"{page.id}@{scale}"
        old = self._renderer_cache.get(cache_key)
        if old and old[0] == raw:
            return old[1]
        r = PageRenderer(page, self.store, scale=scale, preview=True)
        self._renderer_cache[cache_key] = (raw, r)
        while len(self._renderer_cache) > 6:
            self._renderer_cache.pop(next(iter(self._renderer_cache)))
        return r

    def preview(self, page: Page, scale: int = 1, rotate: int | None = None, *, motion=False) -> bytes:
        """渲染一块屏的预览图。

        scale  —— 超采样倍率（1/2），浏览器按缩放和 DPI 请求，放大看也不糊。
        rotate —— 显式指定预览旋转角；缺省保持"设计方向"（不旋转），
                  这样画布上看到的就是排版原样，推送时的旋转只用 target.rotate 生效。
        """
        scale = 1 if scale < 2 or page.width * page.height > 2_000_000 else 2
        deg = 0 if rotate is None else int(rotate) % 360
        key = json.dumps([page.to_dict(), scale, deg, motion], sort_keys=True, ensure_ascii=False)
        now = time.time()
        if page.background.get('reactive') or any(str(w.props.get(binding)).startswith(
                ('cpu.', 'gpu.', 'ram.', 'net.')) for w in page.widgets for binding in ('bind', 'bind_outer')):
            self.monitor_request()
        with self._preview_lock:
            cached = self._preview_cache.get(key)
            if cached and now - cached[0] < (0.035 if motion else 0.12):
                return cached[1]
            renderer = self._page_renderer(page, scale)
            im = renderer.render(self.data(), now)
        im = output_frame(im, deg)
        # 把推送端的整帧调色也带上，做到"所见即所得"
        bri = int(page.target.get("brightness", 100))
        con = int(page.target.get("contrast", 100))
        if bri != 100 or con != 100:
            im = enhance_frame(im, bri, con)
        b = io.BytesIO()
        if motion:
            im.convert('RGB').save(b, format='JPEG', quality=90, subsampling=0)
        else:
            im.save(b, format="PNG", optimize=False)
        data = b.getvalue()
        with self._preview_lock:
            self._preview_cache[key] = (now, data)
            while len(self._preview_cache) > 12:
                self._preview_cache.pop(next(iter(self._preview_cache)))
        return data

    def check_media(self, pages):
        for ref in _asset_refs(pages):
            if ref.get('type') in ('纯色', '渐变'):
                continue
            path = str(ref['path'])
            source = self.store.resolve(path)
            if not source or not source.is_file() or source.suffix.lower() not in ALLOWED | VIDEO_ALLOWED:
                raise ValueError(f'素材不存在或格式不支持：{path}')
            if source.suffix.lower() in VIDEO_ALLOWED and not self.store.video_meta(path):
                raise ValueError(f'无法播放视频：{source.name}')
            if source.suffix.lower() in ALLOWED:
                with Image.open(source) as image:
                    if image.width * image.height > 40_000_000:
                        raise ValueError('图片像素过多')
                    image.verify()

    def poster(self, path):
        src = self.store.resolve(path)
        if not src or not src.is_file() or src.suffix.lower() not in VIDEO_ALLOWED | ALLOWED:
            raise ValueError('素材不可用')
        if src.suffix.lower() in VIDEO_ALLOWED:
            frame = self.store.video_poster(path)
            if frame is None:
                raise ValueError('无法生成视频封面')
            frame = frame.copy()
        else:
            with Image.open(src) as im:
                if im.width * im.height > 40_000_000:
                    raise ValueError('图片像素过多')
                im.thumbnail((480, 360))
                frame = im.convert('RGB')
        frame.thumbnail((480, 360))
        out = io.BytesIO()
        frame.convert('RGB').save(out, format='JPEG', quality=87)
        return out.getvalue()

    def export_config(self) -> bytes:
        """导出配置包：pages.json + 页面引用到的素材（zip）。"""
        buf = io.BytesIO()
        obj = self.pages.archive()
        pages = [Page.from_dict(p) for p in obj["pages"]]
        published = [Page.from_dict(p) for p in obj['published']]
        snapshots = {key: {slot: Page.from_dict(raw) if raw else None for slot, raw in obj[key].items()}
                     for key in ('livePages', 'previousPages') if key in obj}
        paths: dict[Path, str] = {}
        used: set[str] = set()
        total = 0
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for ref in _asset_refs(pages + published + [p for pair in snapshots.values() for p in pair.values() if p]):
                path = str(ref["path"])
                full = self.store.resolve(path)
                if not full or not full.is_file() or full.suffix.lower() not in ALLOWED | VIDEO_ALLOWED:
                    raise ValueError(f"素材不存在或格式不支持：{path}")
                if full not in paths:
                    size = full.stat().st_size
                    total += size
                    if size > MAX_UPLOAD or total > MAX_CONFIG:
                        raise ValueError("素材超出配置包容量限制")
                    name = full.name
                    index = 2
                    while name.casefold() in used:
                        name = f"{full.stem}-{index}{full.suffix}"
                        index += 1
                    used.add(name.casefold())
                    paths[full] = f"assets/{name}"
                    z.write(full, paths[full])
                ref["path"] = paths[full]
            obj.update(version=3, pages=[p.to_dict() for p in pages], published=[p.to_dict() for p in published])
            for key, pair in snapshots.items():
                obj[key] = {slot: p.to_dict() if p else None for slot, p in pair.items()}
            manifest = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            if len(manifest) > MAX_PAGE_JSON:
                raise ValueError("页面配置过大")
            z.writestr("pages.json", manifest)
        if buf.tell() > MAX_CONFIG:
            raise ValueError("配置包超过 200 MB")
        return buf.getvalue()

    def import_config(self, data: bytes, *, dry_run=False) -> dict[str, Any]:
        """导入配置包：校验 pages.json、解出素材、整体替换页面集。"""
        try:
            with self._import_lock, zipfile.ZipFile(io.BytesIO(data)) as z:
                info = self._import_archive(z, dry_run=dry_run)
                if dry_run:
                    return info
        except zipfile.BadZipFile as e:
            raise ValueError("不是有效的 zip 配置包") from e
        self.reload_callback()
        return {"ok": True, "pages": len(self.pages.list()), "currentId": self.pages.current_id}

    def _import_archive(self, z: zipfile.ZipFile, *, dry_run=False) -> dict:
        created: list[Path] = []
        try:
            names = set(z.namelist())
            if "pages.json" not in names:
                raise ValueError("配置包里没有 pages.json")
            if len(names) != len(z.infolist()) or z.getinfo("pages.json").file_size > MAX_PAGE_JSON:
                raise ValueError("配置包有重复条目或页面配置过大")
            try:
                obj = json.loads(z.read("pages.json").decode("utf-8"))
            except (json.JSONDecodeError, UnicodeError) as e:
                raise ValueError(f"pages.json 解析失败：{e}") from e
            raw_pages = obj.get("pages") if isinstance(obj, dict) else obj
            if not isinstance(raw_pages, list) or not raw_pages:
                raise ValueError("pages.json 里没有页面")
            pages = [validate_page_dict(item) for item in raw_pages]
            published = obj.get('published', []) if isinstance(obj, dict) else []
            priority = obj.get('priority', []) if isinstance(obj, dict) else []
            if not isinstance(published, list) or not isinstance(priority, list):
                raise ValueError('发布记录无效')
            published = [validate_page_dict(p) for p in published]
            extra = obj if isinstance(obj, dict) else {}
            if int(extra.get('version', 1)) >= 3 and 'livePages' not in extra:
                raise ValueError('缺少播放快照，未替换原作品')
            snapshots = {}
            for key in ('livePages', 'previousPages'):
                if key not in extra:
                    continue
                pair = extra[key]
                if not isinstance(pair, dict) or not set(pair).issubset({'square', 'tall'}):
                    raise ValueError('双屏快照无效')
                snapshots[key] = {slot: validate_page_dict(p) if p is not None else None for slot, p in pair.items()}
            draft_ids = extra.get('draftIds')
            if draft_ids is not None and (not isinstance(draft_ids, list) or not all(isinstance(v, str) for v in draft_ids)):
                raise ValueError('草稿列表无效')
            if len({p.id for p in pages}) != len(pages):
                raise ValueError("配置包里有重复页面 ID")
            root = Path(self.store.root)
            root.mkdir(parents=True, exist_ok=True)
            mapped: dict[str, str] = {}
            total = 0
            for ref in _asset_refs(pages + published + [p for pair in snapshots.values() for p in pair.values() if p]):
                path = str(ref["path"]).replace("\\", "/")
                base = Path(path).name
                suffix = Path(base).suffix.lower()
                if suffix not in ALLOWED | VIDEO_ALLOWED:
                    raise ValueError(f"素材格式不支持：{base}")
                name = "assets/" + base  # 兼容旧版仅按文件名打包背景
                if name not in names:
                    # 旧包可能未附带组件素材，仅在本机已有原素材时可恢复。
                    local = self.store.resolve(path)
                    if local and local.is_file():
                        continue
                    raise ValueError(f"配置包缺少素材：{base}")
                if name not in mapped:
                    size = z.getinfo(name).file_size
                    total += size
                    if size > MAX_UPLOAD or total > MAX_CONFIG:
                        raise ValueError("素材超出配置包容量限制")
                    content = z.read(name)
                    if dry_run:
                        mapped[name] = name
                        continue
                    # 不用外部文件名写盘。按内容复用，绝不覆盖原配置/模板的素材。
                    target = root / f"import-{hashlib.sha256(content).hexdigest()}{suffix}"
                    try:
                        with target.open("xb") as f:
                            created.append(target)
                            f.write(content)
                    except FileExistsError:
                        if target.is_symlink() or target.stat().st_size != size or target.read_bytes() != content:
                            raise ValueError(f"本地素材冲突：{base}")
                    mapped[name] = "assets/" + target.name
                ref["path"] = mapped[name]
            info = {'ok': True, 'pages': len(pages), 'assets': len(mapped), 'current': len(self.pages.list())}
            if dry_run:
                return info
            self.check_media(pages + published + [p for pair in snapshots.values() for p in pair.values() if p])
            if self.pages.path.exists():
                shutil.copy2(self.pages.path, self.pages.path.with_suffix(".bak"))
            current = obj.get("currentId") if isinstance(obj, dict) else None
            self.pages.replace_all(pages, current, published, priority, snapshots.get('livePages'),
                                   snapshots.get('previousPages'), draft_ids)
            return info
        except Exception:
            for target in created:
                if hasattr(self.store, 'invalidate'):
                    self.store.invalidate('assets/' + target.name)
                target.unlink(missing_ok=True)
            raise

    def mutate_themes(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._import_lock:
            result = self.themes.mutate(body)
            if body.get('action') == 'purge':
                try:
                    if result['id'] in self.library.read()['favorites']:
                        self.library.update({'key': 'favorites', 'item': result['id'], 'on': False})
                except OSError:
                    # The theme commit already succeeded; stale preferences cannot recreate a theme.
                    pass
            return result

    def export_theme(self, theme_id: str) -> bytes:
        with self._import_lock:
            return self.themes.export_theme(theme_id)

    def import_theme(self, data: bytes) -> dict[str, Any]:
        with self._import_lock:
            return self.themes.import_theme(data)

    def bootstrap(self) -> dict[str, Any]:
        # 空列表是正常的离线状态。USB 只由引擎枚举，不能阻塞编辑器启动。
        screens = self.screens_provider() or []
        # 不把正在导入、尚有可能回滚的素材暴露给编辑器。
        with self._import_lock:
            assets = self.store.list_assets()
            themes = self.themes.read()
        return {"schema": schema_json(), **self.pages.export(), "screens": screens,
                "assets": assets, "data": self.data(),
                "templates": self.pages.list_templates(), 'themes': catalog(), 'library': self.library.read(),
                'collection': COLLECTION, **themes, 'pumpColor': self.panel_color.profile,
                'version': APP_VERSION}

    def mutate_pages(self, body: dict[str, Any]) -> dict[str, Any]:
        action = body.get("action")
        if action == 'compose':
            return compose(self, body)
        if action == 'pair-works':
            raw = body.get('pages')
            if not isinstance(raw, list) or len(raw) != 2:
                raise ValueError('请选择两幅作品')
            copies = [validate_page_dict(p) for p in raw]
            for page in copies:
                if self.pages.get(page.id) != page:
                    raise ValueError('作品已更新，请重新打开大厅再配对')
            self.check_media(copies)
            revision = self.pages.apply_pair(copies, publish=True, inherit=False)
            self.reload_callback()
            return {**self.pages.export(), 'ok': True, 'revision': revision}
        if action == 'restore':
            slot = str(body.get('slot') or '')
            previous = self.pages.export()['previousPages']
            self.check_media([Page.from_dict(raw) for k, raw in previous.items() if raw and slot in ('all', k)])
            revision = self.pages.restore_previous(slot)
            self.reload_callback()
            return {**self.pages.export(), 'ok': True, 'revision': revision}
        if action == "create":
            p = self.pages.create(body.get("name") or "新页面", body.get("template") or "blank")
        elif action == "duplicate":
            p = self.pages.duplicate(str(body.get("id") or ""))
            if p is None:
                raise ValueError("找不到要复制的页面")
        elif action == "delete":
            if not self.pages.delete(str(body.get("id") or "")):
                raise ValueError("删除失败：至少要保留一个页面")
        elif action in ('restore-work', 'purge-work'):
            self.pages.recycle(str(body.get('id') or ''), purge=action == 'purge-work')
        elif action == "rename":
            if not self.pages.rename(str(body.get("id") or ""), str(body.get("name") or "")):
                raise ValueError("找不到要重命名的页面")
        elif action == "assign":
            if not self.pages.assign(str(body.get("id") or ""), str(body.get("serial") or ""), body.get("index")):
                raise ValueError("找不到要分配的页面")
            self.reload_callback()
        elif action == "save-template":
            page_id, name = str(body.get("id") or ""), str(body.get("name") or "")
            if "page" in body:
                page = validate_page_dict(body["page"])
                meta = self.pages.save_template(page_id, name, snapshot=page)
            else:
                meta = self.pages.save_template(page_id, name)
            return {**self.pages.export(), "ok": True, "template": meta,
                    "templates": self.pages.list_templates()}
        else:
            raise ValueError(f"不支持的页面操作：{action!r}")
        return {**self.pages.export(), "ok": True}


class EditorHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def verify_request(self, request, client_address):  # noqa: ANN001
        """只服务本机回环：避免 DNS 重绑定/跨站脚本调用本地写接口。"""
        import ipaddress

        try:
            ip = ipaddress.ip_address(client_address[0])
            return ip.is_loopback
        except ValueError:
            return False

    def __init__(self, service: EditorService, host: str = "127.0.0.1", port: int = 8765):
        self.service = service
        super().__init__((host, port), EditorHandler)


class EditorHandler(BaseHTTPRequestHandler):
    server: EditorHTTPServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: ANN001
        # 每秒预览会触发请求，避免 console 爆量
        if self.path.startswith(("/api/", "/")) and self.command != "GET":
            return
        super().log_message(fmt, *args)

    def _send(self, code: int, data: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code: int, obj: Any) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _check_origin(self) -> bool:
        """本地编辑器只允许同源请求：Host/Origin 的域名必须是 localhost/127.0.0.1/[::1]。"""
        expected_port = int(self.server.server_address[1])
        loopbacks = ("127.0.0.1", "localhost", "::1")
        host_header = self.headers.get("Host")
        if host_header:
            parsed_host = urllib.parse.urlsplit("//" + host_header)
            if parsed_host.hostname not in loopbacks or parsed_host.port != expected_port:
                self._json(403, {"error": "Host 不是本机编辑器来源"})
                return False
        for key in ("Origin", "Referer"):
            value = self.headers.get(key)
            if not value or (key == "Origin" and value == "null"):
                # 没有 Origin 的本机客户端（curl/自动化）以及 file:// null Origin 仍可用
                continue
            parsed = urllib.parse.urlsplit(value)
            try:
                port = parsed.port or (443 if parsed.scheme == "https" else 80)
            except ValueError:
                port = -1
            if parsed.scheme not in ("http", "https") or parsed.hostname not in loopbacks or port != expected_port:
                self._json(403, {"error": f"{key} 不是本机编辑器来源"})
                return False
        return True

    def _check_client_header(self) -> bool:
        """写操作必须带 X-ScreenDash: 1。

        跨站页面若带自定义头发请求会触发 CORS 预检，而本服务不响应预检，
        浏览器会直接拦下，因此这道检查能挡住本机网页对本高权限进程的 CSRF。
        """
        if self.headers.get("X-ScreenDash") == "1":
            return True
        self._json(403, {"error": "缺少 X-ScreenDash 请求头：这是编辑器内部接口"})
        return False

    def _body(self, limit: int = 4 * 1024 * 1024) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > limit:
            raise ValueError("请求体过大")
        return self.rfile.read(n)

    def _json_body(self) -> dict[str, Any]:
        raw = self._body()
        if not raw:
            return {}
        obj = json.loads(raw.decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return obj

    def do_GET(self):  # noqa: N802
        if not self._check_origin():
            return
        path = urllib.parse.urlsplit(self.path).path
        svc = self.server.service
        if path == '/api/poster':
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                poster = svc.poster(query.get('path', [''])[0])
            except (ValueError, OSError) as ex:
                self._json(404, {'error': str(ex)})
                return
            self._send(200, poster, 'image/jpeg')
        elif path == "/api/bootstrap":
            self._json(200, svc.bootstrap())
        elif path == "/api/data":
            if 'monitor=1' in urllib.parse.urlsplit(self.path).query:
                svc.monitor_request()
            self._json(200, svc.data())
        elif path == "/api/status":
            self._json(200, {"pusher": svc.status_provider(), "version": APP_VERSION})
        elif path == "/api/diag":
            self._json(200, svc.diag())
        elif path in ('/api/export', '/api/themes/export'):
            try:
                if path == '/api/themes/export':
                    query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    data = svc.export_theme(query.get('id', [''])[0])
                else:
                    data = svc.export_config()
            except (ValueError, OSError) as e:
                self._json(400, {"error": str(e)})
                return
            self._send(200, data, "application/zip")
        elif path.startswith("/assets/"):
            self._serve_asset(path[len("/assets/"):])
        else:
            self._serve_web(path)

    def do_POST(self):  # noqa: N802
        if not self._check_origin() or not self._check_client_header():
            return
        path = urllib.parse.urlsplit(self.path).path
        svc = self.server.service
        try:
            if path == "/api/save":
                body = self._json_body()
                page = validate_page_dict(body.get("page"))
                with svc._import_lock:
                    if body.get('reload', True):
                        svc.check_media([page])
                    revision = svc.pages.save(page, publish=bool(body.get('reload', True)))
                # reload=False 时只落盘、不重启推流，给「保存」与「推送」分离留出口
                if body.get("reload", True):
                    svc.reload_callback()
                self._json(200, {**svc.pages.export(), "ok": True, "revision": revision})
            elif path == "/api/pages":
                body = self._json_body()
                with svc._import_lock:
                    result = svc.mutate_pages(body)
                self._json(200, result)
            elif path == '/api/themes':
                self._json(200, svc.mutate_themes(self._json_body()))
            elif path == '/api/themes/import':
                self._json(200, svc.import_theme(self._body(limit=MAX_CONFIG)))
            elif path == '/api/library':
                self._json(200, svc.library.update(self._json_body()))
            elif path == '/api/pump-color':
                self._json(200, svc.panel_color.save(self._json_body().get('profile')))
            elif path == "/api/preview":
                body = self._json_body()
                page = validate_page_dict(body.get("page"))
                try:
                    scale = int(body.get("scale") or 1)
                except (TypeError, ValueError):
                    scale = 1
                rotate = body.get("rotate")
                try:
                    rotate = None if rotate is None else int(rotate)
                except (TypeError, ValueError):
                    rotate = None
                motion = body.get('motion') is True
                self._send(200, svc.preview(page, scale=scale, rotate=rotate, motion=motion),
                           'image/jpeg' if motion else 'image/png')
            elif path == "/api/upload":
                self._upload()
            elif path in ('/api/import', '/api/import-preview'):
                self._json(200, svc.import_config(self._body(limit=MAX_CONFIG), dry_run=path.endswith('-preview')))
            elif path == "/api/reload":
                svc.reload_callback()
                self._json(200, {"ok": True})
            else:
                self._json(404, {"error": "未找到接口"})
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            self.close_connection = True
        except (ValueError, KeyError, json.JSONDecodeError, UnicodeError) as e:
            self._json(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            self._json(500, {"error": str(e)})

    def _upload(self) -> None:
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_UPLOAD:
            raise ValueError("文件大小必须在 1B 到 64MB 之间")
        filename = urllib.parse.unquote(self.headers.get("X-Filename") or "upload.png")
        data = self.rfile.read(n)
        validate_upload(data, filename)
        if Path(filename).suffix.lower() in VIDEO_ALLOWED:
            self._upload_video(data, filename)
            return
        rel = self.server.service.store.save_upload(data, Path(filename).name)
        self._json(200, {"ok": True, "path": rel})

    def _upload_video(self, data: bytes, filename: str) -> None:
        """视频背景：保留原文件，返回播放器识别出的参数。"""
        rel = self.server.service.store.save_upload(data, Path(filename).name)
        meta = self.server.service.store.video_meta(rel)
        if not meta:
            raise ValueError("无法解码该视频（需要 H.264/H.265 等常见编码，或未安装 PyAV）")
        self._json(200, {"ok": True, "path": rel, "video": meta})

    def _serve_web(self, path: str) -> None:
        root = bundle_dir() / "src" / "web"
        if path in ("", "/"):
            path = "index.html"
        else:
            path = path.lstrip("/")
        target = (root / path).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            self._json(403, {"error": "禁止路径穿越"})
            return
        if not target.is_file():
            self._json(404, {"error": "静态文件不存在"})
            return
        if target.suffix.lower() in VIDEO_ALLOWED:
            self._stream(target)
        else:
            self._send(200, target.read_bytes(), MIME.get(target.suffix.lower(), "application/octet-stream"))

    def _stream(self, target: Path):
        """WebView2 用 Range 探测视频、拖动和循环；避免每个片段把整部视频读进内存。"""
        total = target.stat().st_size
        start, end = 0, total - 1
        header = self.headers.get('Range')
        if header:
            match = re.fullmatch(r'bytes=(\d{0,18})-(\d{0,18})', header.strip())
            if match and any(match.groups()):
                left, right = match.groups()
                if left:
                    start = int(left)
                    end = min(end, int(right)) if right else end
                else:
                    start = max(0, total - int(right))
            else:
                start = total
        if start > end:
            self.send_response(416)
            self.send_header('Content-Range', f'bytes */{total}')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        self.send_response(206 if header else 200)
        self.send_header('Content-Type', MIME.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'private, max-age=300')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if header:
            self.send_header('Content-Range', f'bytes {start}-{end}/{total}')
        self.end_headers()
        try:
            with target.open('rb') as f:
                f.seek(start)
                while start <= end:
                    chunk = f.read(min(end - start + 1, 128 * 1024))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    start += len(chunk)
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def _serve_asset(self, rel: str) -> None:
        # 只允许读取 assets 目录内部的文件：这里不接受绝对路径，也不允许 ".." 越界。
        rel = urllib.parse.unquote(rel)
        if rel.startswith('studio/'):
            source = self.server.service.store.resolve('assets/' + rel)
            if source and source.is_file() and source.suffix.lower() == '.mp4':
                self._stream(source)
                return
        root = self.server.service.store.root.resolve()
        try:
            target = (root / rel.replace("\\", "/")).resolve()
            target.relative_to(root)
        except (ValueError, OSError):
            self._json(403, {"error": "禁止访问 assets 目录之外的文件"})
            return
        if not target.is_file() or target.suffix.lower() not in ALLOWED | VIDEO_ALLOWED:
            self._json(404, {"error": "资源不存在"})
            return
        if target.suffix.lower() in VIDEO_ALLOWED:
            self._stream(target)
        else:
            self._send(200, target.read_bytes(), mimetypes.guess_type(str(target))[0] or "application/octet-stream")

    def log_error(self, fmt, *args):  # noqa: ANN001
        try:
            super().log_error(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


def start_editor(service: EditorService | None = None, host: str = "127.0.0.1", port: int = 8765,
                 open_browser: bool = True) -> tuple[EditorHTTPServer, threading.Thread]:
    server = EditorHTTPServer(service or EditorService(), host, port)
    thread = threading.Thread(target=server.serve_forever, name="ScreenDashEditorHTTP", daemon=True)
    thread.start()
    if open_browser:
        webbrowser.open(f"http://{host}:{port}/")
    return server, thread
