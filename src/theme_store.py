"""双屏主题库：只保存设计快照，不读写作品、设备路由或播放状态。"""
from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import threading
import uuid
import zipfile
import zlib
from collections.abc import Iterable
from pathlib import Path

from PIL import Image

from assets import AssetStore, IMAGE_EXTS, VIDEO_EXTS
from pages import _write_json
from schema import Page, TARGET_DEFAULT, validate_page_dict
from studio import COLLECTION, SLOTS

MAX_UPLOAD = 64 * 1024 * 1024
MAX_CONFIG = 200 * 1024 * 1024
MAX_PAGE_JSON = 8 * 1024 * 1024
_MAX_ASSETS = 512
_BUILTIN = 'assets/studio/'


def asset_refs(pages: Iterable[Page]):
    """可改写的引用容器，仅在导出副本或导入候选页上修改。"""
    for page in pages:
        if page.background.get('path'):
            yield page.background
        for entry in page.background.get('playlist') or []:
            if isinstance(entry, dict) and entry.get('path'):
                yield entry
        for widget in page.widgets:
            if widget.type in ('image', 'gif') and widget.props.get('path'):
                yield widget.props


def _parse(body: dict, theme_id: str) -> tuple[dict, dict[str, Page]]:
    meta = {'id': theme_id, 'deleted': False}
    for key, label, limit in (('name', '名称', 32), ('description', '描述', 120), ('category', '分类', 12)):
        value = body.get(key, '')
        if not isinstance(value, str) or len(value.strip()) > limit:
            raise ValueError(f'主题{label}应为不超过 {limit} 个字的文本')
        meta[key] = value.strip()
    if not meta['name']:
        raise ValueError('请填写主题名称')
    if not meta['category']:
        meta['category'] = '自定义'
    if meta['category'] in {'全部', '收藏', '动态', '我的主题', '回收站'}:
        raise ValueError('分类与系统筛选项重名，请换一个分类名称')
    raw = body.get('pages')
    if not isinstance(raw, dict) or set(raw) != set(SLOTS):
        raise ValueError('请提供冷头屏和机箱屏两幅设计')
    pages = {}
    for slot, (w, h, label) in SLOTS.items():
        item = raw[slot]
        if not isinstance(item, dict) or (item.get('width'), item.get('height')) != (w, h):
            raise ValueError(f'{label}需要 {w} × {h} 的设计')
        if isinstance(item.get('widgets'), list) and len(item['widgets']) > 512:
            raise ValueError(f'{label}组件过多')
        bg = item.get('background', {})
        if not isinstance(bg, dict) or not isinstance(bg.get('playlist', []), list):
            raise ValueError(f'{label}背景或播放列表格式错误')
        try:
            page = validate_page_dict(item)
        except (TypeError, OverflowError, AttributeError) as exc:
            raise ValueError(f'{label}页面格式错误') from exc
        if (len(page.background['playlist']) != len(bg.get('playlist', []))
                or (page.background['type'] in ('图片', '视频', '动图') and not page.background['path'])):
            raise ValueError(f'{label}缺少背景素材或播放列表不完整')
        # 分享包会被直接预览，限制单层画布以及数字格式串可能产生的内存分配。
        for widget in page.widgets:
            if (not all(abs(v) <= 4096 for v in (widget.x, widget.y, widget.w, widget.h))
                    or widget.w * widget.h > 4_000_000):
                raise ValueError(f'{label}组件尺寸无效')
            fmt = widget.props.get('format')
            if isinstance(fmt, str) and (len(fmt) > 256 or re.search(r'\{[^{}]*\d{4}', fmt)):
                raise ValueError(f'{label}组件格式串过长')
        page.id = f'{theme_id}-{slot}'
        page.target = dict(TARGET_DEFAULT, rotate=page.target['rotate'], index=None)
        pages[slot] = page
    for ref in asset_refs(pages.values()):
        if not isinstance(ref['path'], str):
            raise ValueError('主题素材路径必须为文本')
        path = ref['path'].replace('\\', '/')
        if (any(part in ('', '.', '..') for part in path.split('/')) or ':' in path or '\0' in path
                or Path(path).suffix.lower() not in IMAGE_EXTS + VIDEO_EXTS):
            raise ValueError('主题中的素材路径或格式无效')
        ref['path'] = path if path.startswith('assets/') else 'assets/' + path
    return meta, pages


def _record(meta: dict, pages: dict[str, Page]) -> dict:
    return {**meta, 'pages': {slot: page.to_dict() for slot, page in pages.items()}}


def _find(items: list[dict], theme_id: str) -> dict:
    for item in items:
        if item['id'] == theme_id:
            return item
    raise ValueError('找不到个人主题')


class ThemeStore:
    def __init__(self, config: Path, store: AssetStore):
        self.path = config / 'themes.json'
        self.store = store
        self.lock = threading.RLock()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return {'personalThemes': [], 'hiddenThemes': []}
        if (not isinstance(data, dict) or data.get('version') != 1
                or not isinstance(data.get('personalThemes'), list)
                or not isinstance(data.get('hiddenThemes'), list)
                or not all(isinstance(key, str) for key in data['hiddenThemes'])):
            raise ValueError('无法读取个人主题库，未覆盖原文件')
        for item in data['personalThemes']:
            if (not isinstance(item, dict) or not isinstance(item.get('deleted'), bool)
                    or not all(isinstance(item.get(k), str) for k in ('id', 'name', 'description', 'category'))
                    or not re.fullmatch(r'user_[a-z0-9_]+', item['id'])
                    or not isinstance(item.get('pages'), dict) or set(item['pages']) != set(SLOTS)
                    or not all(isinstance(p, dict) and isinstance(p.get('widgets'), list)
                               and isinstance(p.get('background'), dict) and isinstance(p.get('target'), dict)
                               for p in item['pages'].values())):
                raise ValueError('个人主题记录损坏，未覆盖原文件')
        return {'personalThemes': data['personalThemes'], 'hiddenThemes': data['hiddenThemes']}

    def read(self) -> dict:
        with self.lock:
            try:
                return self._load()
            except (OSError, ValueError):
                # 主题库损坏不得阻断作品和播放；修改时仍严格读取，避免覆盖。
                return {'personalThemes': [], 'hiddenThemes': []}

    def _commit(self, data: dict, theme_id: str) -> dict:
        result = {**data, 'id': theme_id, 'assets': self.store.list_assets()}
        _write_json(self.path, {'version': 1, **data})
        return result

    def _sources(self, pages: dict[str, Page]) -> dict[str, Path]:
        sources = {}
        for ref in asset_refs(pages.values()):
            path = ref['path']
            if path in sources:
                continue
            source = self.store.resolve(path)
            if not source or not source.is_file() or source.suffix.lower() not in IMAGE_EXTS + VIDEO_EXTS:
                raise ValueError(f'主题素材不存在或格式不支持：{path}')
            if not 0 < source.stat().st_size <= MAX_UPLOAD:
                raise ValueError('单份主题素材不得超过 64 MB')
            if source.suffix.lower() in VIDEO_EXTS:
                # AssetStore 限定容器、协议与分辨率，实际解码第一帧。
                info = self.store.video_meta(path)
                if not info or not 0 < info['duration'] <= 180:
                    raise ValueError(f'视频不可播放或超过 180 秒：{source.name}')
            else:
                try:
                    formats = ('PNG', 'JPEG', 'WEBP', 'GIF', 'BMP')
                    with Image.open(source, formats=formats) as image:
                        if image.width * image.height > 40_000_000:
                            raise ValueError('图片像素过多')
                        image.verify()
                    with Image.open(source, formats=formats) as image:
                        image.load()
                except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
                    raise ValueError(f'图片不可用：{source.name}') from exc
            sources[path] = source
        return sources

    def mutate(self, body: dict) -> dict:
        action = body.get('action')
        theme_id = body.get('id')
        with self.lock:
            data = self._load()
            items, hidden = data['personalThemes'], data['hiddenThemes']
            if action == 'create':
                theme_id = 'user_' + uuid.uuid4().hex
            elif not isinstance(theme_id, str):
                raise ValueError('请选择主题')
            elif theme_id in COLLECTION:
                if action not in ('delete', 'restore'):
                    raise ValueError('内置主题只能隐藏或恢复')
                if theme_id in hidden:
                    hidden.remove(theme_id)
                if action == 'delete':
                    hidden.append(theme_id)
                return self._commit(data, theme_id)
            else:
                item = _find(items, theme_id)
                if action in ('delete', 'restore'):
                    item['deleted'] = action == 'delete'
                    return self._commit(data, theme_id)
                if action == 'purge' and item['deleted']:
                    items.remove(item)
                    return self._commit(data, theme_id)
                if action != 'update' or item['deleted']:
                    raise ValueError('只能更新现有主题或永久删除回收站中的主题')
                items.remove(item)
            meta, pages = _parse(body, theme_id)
            self._sources(pages)
            items.insert(0, _record(meta, pages))
            return self._commit(data, theme_id)

    def export_theme(self, theme_id: str) -> bytes:
        with self.lock:
            item = _find(self._load()['personalThemes'], theme_id)
            meta, pages = _parse(item, theme_id)
            sources = self._sources(pages)
            buf = io.BytesIO()
            packed, total = set(), 0
            with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
                mapped = {}
                for path, source in sources.items():
                    if path.startswith(_BUILTIN):
                        continue
                    content = source.read_bytes()
                    name = 'assets/' + hashlib.sha256(content).hexdigest() + source.suffix.lower()
                    mapped[path] = name
                    if name in packed:
                        continue
                    total += len(content)
                    if total > MAX_CONFIG or len(packed) >= _MAX_ASSETS:
                        raise ValueError('主题包素材过多或超过 200 MB')
                    archive.writestr(name, content)
                    packed.add(name)
                for ref in asset_refs(pages.values()):
                    ref['path'] = mapped.get(ref['path'], ref['path'])
                manifest = json.dumps({'version': 1, **_record(meta, pages)}, ensure_ascii=False,
                                      allow_nan=False).encode('utf-8')
                if len(manifest) > MAX_PAGE_JSON:
                    raise ValueError('主题配置过大')
                archive.writestr('theme.json', manifest)
            if buf.tell() > MAX_CONFIG:
                raise ValueError('主题包超过 200 MB')
            return buf.getvalue()

    def import_theme(self, payload: bytes) -> dict:
        if not 0 < len(payload) <= MAX_CONFIG:
            raise ValueError('主题包为空或超过 200 MB')
        created = []
        with self.lock:
            data = self._load()
            try:
                try:
                    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                        item = self._unpack(archive, created)
                except (zipfile.BadZipFile, zlib.error, EOFError, RecursionError, NotImplementedError) as exc:
                    raise ValueError('主题包格式无效或文件损坏') from exc
                data['personalThemes'].insert(0, item)
                return self._commit(data, item['id'])
            except Exception:
                for target in created:
                    self.store.invalidate('assets/' + target.name)
                    target.unlink(missing_ok=True)
                raise

    def _unpack(self, archive: zipfile.ZipFile, created: list[Path]) -> dict:
        entries = archive.infolist()
        names = set(archive.namelist())
        if 'theme.json' not in names or len(entries) != len(names) or len(entries) > _MAX_ASSETS + 1:
            raise ValueError('主题包缺少 theme.json、条目重复或过多')
        total = 0
        for entry in entries:
            if (entry.orig_filename != entry.filename or entry.flag_bits & 1
                    or entry.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError('主题包包含不支持的条目')
            if entry.filename == 'theme.json':
                if entry.file_size > MAX_PAGE_JSON:
                    raise ValueError('主题配置过大')
                continue
            total += entry.file_size
            if (not re.fullmatch(r'assets/[0-9a-f]{64}\.[a-z0-9]+', entry.filename)
                    or not 0 < entry.file_size <= MAX_UPLOAD or total > MAX_CONFIG):
                raise ValueError('主题包素材路径或大小无效')
        body = json.loads(archive.read('theme.json').decode('utf-8'))
        if not isinstance(body, dict) or body.get('version') != 1:
            raise ValueError('不支持的主题包版本')
        # 包内 ID 和删除状态一律无效；只按内容寻址、独占新建，不按 ZIP 路径解压。
        meta, pages = _parse(body, 'user_' + uuid.uuid4().hex)
        refs = [ref for ref in asset_refs(pages.values()) if not ref['path'].startswith(_BUILTIN)]
        if {ref['path'] for ref in refs} != names - {'theme.json'}:
            raise ValueError('主题包缺少素材或包含多余文件')
        mapped = {}
        for ref in refs:
            name = ref['path']
            if name not in mapped:
                content = archive.read(name)
                digest = hashlib.sha256(content).hexdigest()
                if Path(name).stem != digest:
                    raise ValueError('主题包素材校验失败')
                target = self.store.root / ('import-' + digest + Path(name).suffix)
                try:
                    with target.open('xb') as out:
                        created.append(target)
                        out.write(content)
                except FileExistsError:
                    if (target.is_symlink() or not target.is_file()
                            or target.stat().st_size != len(content) or target.read_bytes() != content):
                        raise ValueError('本地已有同名但内容不同的素材，未覆盖原文件')
                mapped[name] = 'assets/' + target.name
            ref['path'] = mapped[name]
        self._sources(pages)
        return _record(meta, pages)
