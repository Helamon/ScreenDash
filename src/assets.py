"""屏幕素材：内置主题只读，上传素材可写，动画和视频按共同的播放时间取帧。"""
from __future__ import annotations

import hashlib
import math
import os
import re
import sys
import threading
import time
from bisect import bisect_right
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
VIDEO_EXTS = (".mp4", ".webm", ".mov", ".m4v", ".mkv")
_STUDIO = re.compile(r"(?:assets/)?studio/([a-z0-9_-]+)-(square|tall)\.mp4")
_IMAGE_BYTES = 32 * 1024**2
_GIF_BYTES = 6 * 1024**2
_MAX_READERS = 4
_MAX_PREVIEWS = 2
_VIDEO_EDGE = 1280


def bundle_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def assets_dir() -> Path:
    d = bundle_dir() / "assets"
    d.mkdir(parents=True, exist_ok=True)
    return d


def writable_assets_dir() -> Path:
    """PyInstaller 的 _MEIPASS 每次启动重建，用户作品必须保存在本地数据目录。"""
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ScreenDash" / "assets"
    else:
        base = bundle_dir() / "assets"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return base


def _scaled_size(w: int, h: int, edge: int) -> tuple[int, int]:
    ratio = min(1.0, max(1, edge) / max(w, h))
    return max(1, round(w * ratio)), max(1, round(h * ratio))


class _Video:
    """流式读取，使用 PTS 而非帧号推算时长；仅保留当前帧和一帧前瞻。"""

    def __init__(self, path: Path):
        import av

        fmt = "matroska" if path.suffix.lower() in (".mkv", ".webm") else "mov"
        self.source = av.open(str(path), format=fmt, options={"protocol_whitelist": "file"})
        try:
            self.stream = s = self.source.streams.video[0]
            if not 0 < s.width * s.height <= 4096 * 2304:
                raise ValueError("视频分辨率超出支持范围")
            s.thread_count = 2
            self.rate = float(s.average_rate or s.guessed_rate or 30)
            self.base = float(s.time_base)
            self.frames = self.source.decode(video=0)
            self.current = first = next(self.frames)
            self.start = first.time if first.time is not None else float(s.start_time or 0) * self.base
            self.duration = float(s.duration or 0) * self.base
            if not self.duration:
                self.duration = float(self.source.duration or 0) / av.time_base
            if not self.duration and s.frames:
                self.duration = s.frames / self.rate
            if self.duration <= 0:
                # 极少数无时长的 WebM：仅读包求末尾 PTS，不转图片，不按固定帧数截断。
                with av.open(str(path), format=fmt, options={"protocol_whitelist": "file"}) as probe:
                    self.duration = max(((pkt.pts * self.base - self.start) +
                                         ((pkt.duration or 0) * self.base or 1 / self.rate)
                                         for pkt in probe.demux(video=0) if pkt.pts is not None), default=0)
                if self.duration <= 0:
                    raise ValueError("视频没有有效时长")
            self.at = 0.0
            self.ahead = None
            self.image = self.previous = None
            self.count = int(s.frames or max(1, round(self.duration * self.rate)))
            self.rotation = int(getattr(first, "rotation", 0)) % 360
        except Exception:
            self.source.close()
            raise

    def metadata(self, max_edge: int) -> dict:
        w, h = _scaled_size(self.stream.width, self.stream.height, max_edge)
        if self.rotation in (90, 270):
            w, h = h, w
        return {"fps": self.rate, "count": self.count, "duration": self.duration,
                "w": w, "h": h, "dir": ""}

    def _next(self):
        frame = next(self.frames, None)
        if frame is None:
            return math.inf, None
        when = frame.time - self.start if frame.time is not None else self.at + 1 / self.rate
        return when, frame

    def frame(self, t: float) -> Image.Image:
        # 真实秒数取模。24fps、VFR、双屏不同帧率均不随解码/USB 调用速度漂移。
        at = (t + 1e-6) % self.duration
        # 两块屏同时用一段视频时，后拿到锁的请求可能反而比当前帧早一帧。
        if self.previous and self.previous[0] <= at < self.previous[1]:
            return self.previous[2]
        if at < self.at or at - self.at > 1.0:
            tick = math.floor((self.start + at) / self.base)
            self.source.seek(tick, stream=self.stream, backward=True)
            self.frames = self.source.decode(video=0)
            self.current = next(self.frames)
            self.at = self.current.time - self.start if self.current.time is not None else at
            self.image = self.ahead = self.previous = None
        if self.ahead is None:
            self.ahead = self._next()
        while self.ahead[0] <= at:
            if self.image is not None:
                self.previous = self.at, self.ahead[0], self.image
            self.at, self.current = self.ahead
            self.ahead = self._next()
            self.image = None
        if self.image is None:
            w, h = _scaled_size(self.current.width, self.current.height, _VIDEO_EDGE)
            image = self.current.to_image(width=w, height=h)
            if self.rotation:
                image = image.rotate(self.rotation, expand=True)
            self.image = image.convert("RGBA")
        return self.image

    def close(self):
        self.frames.close()
        self.source.close()


class _Animation:
    """按原始帧时长建立小索引；大 GIF 用 Pillow 顺序合成，避免整段常驻。"""

    def __init__(self, path: Path):
        self.source = im = Image.open(path)
        self.ends: list[int] = []
        self.cache: OrderedDict[int, Image.Image] = OrderedDict()
        try:
            if im.width * im.height > 40_000_000:
                raise ValueError("图片像素过多")
            self.limit = max(1, min(180, _GIF_BYTES // (4 * im.width * im.height)))
            total = 0
            for i, fr in enumerate(ImageSequence.Iterator(im)):
                fr.load()  # WebP 在 load 时才更新 duration
                total += max(10, int(fr.info.get("duration") or 60))
                self.ends.append(total)
                if i < self.limit:
                    self.cache[i] = fr.convert("RGBA")
            if not self.ends:
                raise ValueError("动图没有有效帧")
            if len(self.cache) == len(self.ends):
                im.close()
        except Exception:
            im.close()
            raise

    def frame(self, t: float) -> Image.Image:
        i = bisect_right(self.ends, (t * 1000 + 0.001) % self.ends[-1])
        if i not in self.cache:
            self.source.seek(i)
            self.cache[i] = self.source.convert("RGBA")
            if len(self.cache) > self.limit:
                self.cache.popitem(last=False)
        self.cache.move_to_end(i)
        return self.cache[i]

    def close(self):
        self.source.close()


class _Reader:
    """同一素材串行解码；不同屏与编辑器不持有全局锁等待视频。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.decoder = None
        self.retry_at = 0.0
        self.closed = False

    def frame(self, path: Path, t: float, video: bool):
        with self.lock:
            if self.closed or self.retry_at > time.monotonic():
                return None
            try:
                if self.decoder is None:
                    self.decoder = _Video(path) if video else _Animation(path)
                return self.decoder.frame(t)
            except Exception:  # 损坏文件不拖垮推流，也不每帧重开
                self.retry_at = time.monotonic() + 2
                self._release()
                return None

    def _release(self):
        if self.decoder is not None:
            self.decoder.close()
            self.decoder = None

    def close(self):
        with self.lock:
            self.closed = True
            self._release()


class AssetStore:
    """按文件路径、纳秒时间戳及大小失效。缓存容量不随片长和播放列表增长。"""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else writable_assets_dir()
        self.bundle_root = assets_dir()
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self._lock = threading.Lock()
        self._images = OrderedDict()
        self._video_meta = OrderedDict()
        self._readers = OrderedDict()
        self._previews = OrderedDict()
        self._poster_slots = threading.BoundedSemaphore(2)

    def resolve(self, rel: str) -> Path | None:
        if not isinstance(rel, str) or not rel or "\0" in rel:
            return None
        rel = rel.replace("\\", "/")
        p = Path(rel)
        if ".." in p.parts:
            return None
        if p.parts and p.parts[0] == "assets":
            p = Path(*p.parts[1:])
        try:
            if p.parts and p.parts[0].lower() == "studio":
                match = _STUDIO.fullmatch(rel)
                if not match:
                    return None
                folder = "abyss" if match[1] == "tide" else "collection"
                base = (bundle_dir() / "src" / "web" / folder).resolve()
                candidate = (base / p.name).resolve()
                return candidate if candidate.parent == base and candidate.is_file() else None
            if p.drive and not p.is_absolute():
                return None
            base = self.root.resolve()
            candidate = (base / p).resolve()
            if not candidate.is_relative_to(base):
                return None
            if candidate.is_file():
                return candidate
            if self.bundle_root != self.root and len(p.parts) == 1:
                base = self.bundle_root.resolve()
                candidate = (base / p.name).resolve()
                if candidate.parent == base and candidate.is_file():
                    return candidate
        except (OSError, ValueError, RuntimeError):
            pass
        return None

    def rel_path(self, path: Path) -> str:
        try:
            return "assets/" + path.resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return str(path)

    def _key(self, rel: str):
        p = self.resolve(rel)
        if p is not None:
            try:
                stat = p.stat()
                return p, stat.st_mtime_ns, stat.st_size
            except OSError:
                pass
        return None

    def invalidate(self, rel: str) -> None:
        """移动或删除素材前释放活动句柄（Windows）。"""
        p = self.resolve(rel)
        if p:
            self._drop(p)

    def close(self) -> None:
        self._drop(None)

    def _drop(self, path):
        readers = []
        with self._lock:
            for cache in (self._images, self._video_meta, self._readers, self._previews):
                for key in list(cache):
                    if path is None or key[0] == path:
                        item = cache.pop(key)
                        if cache is self._readers or cache is self._previews:
                            readers.append(item)
        for reader in readers:
            reader.close()

    def image(self, rel: str) -> Image.Image | None:
        key = self._key(rel)
        if not key:
            return None
        with self._lock:
            if key in self._images:
                self._images.move_to_end(key)
                return self._images[key]
        try:
            with Image.open(key[0]) as src:
                if src.width * src.height > 40_000_000:
                    return None
                src.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
                im = ImageOps.exif_transpose(src).convert("RGBA")
        except Exception:
            im = None
        with self._lock:
            self._images[key] = im
            while len(self._images) > 32 or sum(x.width * x.height * 4 for x in self._images.values() if x) > _IMAGE_BYTES:
                self._images.popitem(last=False)
        return im

    def animation(self, rel: str) -> list[tuple[Image.Image, int]]:
        """旧接口：显式请求完整帧列表时返回副本，不缓存。播放请用 animation_frame。"""
        p = self.resolve(rel)
        if not p:
            return []
        try:
            with Image.open(p) as im:
                return [(fr.convert("RGBA"), max(10, int(fr.info.get("duration") or 60)))
                        for fr in ImageSequence.Iterator(im)]
        except Exception:
            return []

    def _frame(self, rel: str, t: float, video: bool, preview: bool):
        key = self._key(rel)
        if not key or (video and key[0].suffix.lower() not in VIDEO_EXTS):
            return None
        key = (*key, video)
        pool, limit = (self._previews, _MAX_PREVIEWS) if preview else (self._readers, _MAX_READERS)
        evicted = None
        with self._lock:
            reader = pool.get(key)
            if reader is None:
                reader = pool[key] = _Reader()
                if len(pool) > limit:
                    evicted = pool.popitem(last=False)[1]
            pool.move_to_end(key)
        if evicted:
            evicted.close()
        return reader.frame(key[0], t, video)

    def animation_frame(self, rel: str, t: float, *, preview: bool = False) -> Image.Image | None:
        return self._frame(rel, t, False, preview)

    def video_meta(self, rel: str, fps: int = 15, max_edge: int = 1024) -> dict | None:
        """保留旧签名和字段；fps、count 是源视频数据。仅验证首帧，不生成帧目录。"""
        key = self._key(rel)
        if not key or key[0].suffix.lower() not in VIDEO_EXTS:
            return None
        key = (*key, max_edge)
        with self._lock:
            if key in self._video_meta:
                self._video_meta.move_to_end(key)
                return dict(self._video_meta[key])
        try:
            video = _Video(key[0])
            try:
                meta = video.metadata(max_edge)
            finally:
                video.close()
        except Exception:
            return None
        with self._lock:
            self._video_meta[key] = meta
            if len(self._video_meta) > 64:
                self._video_meta.popitem(last=False)
        return dict(meta)

    def video_frame(self, rel: str, t: float, fps: int = 15, *, preview: bool = False) -> Image.Image | None:
        """t 为秒，取原始时间轴对应帧，fps 参数为兼容旧调用保留。"""
        return self._frame(rel, t, True, preview)

    def video_poster(self, rel: str) -> Image.Image | None:
        """与正在播放的时间游标隔离，浏览素材库不会让 USB 推流反复 seek。"""
        path = self.resolve(rel)
        if not path or path.suffix.lower() not in VIDEO_EXTS:
            return None
        with self._poster_slots:
            try:
                video = _Video(path)
                try:
                    return video.frame(0)
                finally:
                    video.close()
            except Exception:
                return None

    def list_assets(self) -> list[str]:
        out = []
        for folder, dirs, files in os.walk(self.root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("studio", "icon", "icons")
                       and not (Path(folder) / d).is_junction()]
            for name in files:
                if name.startswith(".") or name.lower() in ("app.png", "icon.png", "bg-tx360.mp4", "bg-vk03.mp4"):
                    continue
                path = Path(folder) / name
                if path.suffix.lower() in IMAGE_EXTS + VIDEO_EXTS and not path.is_symlink():
                    out.append("assets/" + path.relative_to(self.root).as_posix())
        return sorted(out)

    def save_upload(self, data: bytes, filename: str) -> str:
        stem = Path(filename).stem[:40] or "img"
        safe = "".join(c for c in stem if c.isalnum() or c in "._-").lstrip(".") or "img"
        suffix = Path(filename).suffix.lower()
        if suffix not in IMAGE_EXTS + VIDEO_EXTS:
            suffix = ".png"
        digest = hashlib.sha1(data).hexdigest()[:8]
        target = self.root / f"{safe}-{time.strftime('%Y%m%d')}-{digest}{suffix}"
        rel = self.rel_path(target)
        created = not target.exists()
        if created:
            target.write_bytes(data)
        if suffix in VIDEO_EXTS and not self.video_meta(rel):
            if created:
                target.unlink(missing_ok=True)
            raise ValueError("无法解码该视频，请使用常见的视频编码")
        return rel
