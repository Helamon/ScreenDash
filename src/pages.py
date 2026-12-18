"""ScreenDash 作品库。编辑页、播放快照和上一版互相独立，同一次落盘提交。

源码使用 config/pages.json；打包后使用 %LOCALAPPDATA%/ScreenDash/config/pages.json。
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from schema import Page, template_square, template_tall
from assets import bundle_dir


_SLOTS = ("square", "tall")
_MODELS = {"model:VMAXB01": "square", "model:MCVKC03": "tall"}


def _slot(page: Page) -> str:
    return "square" if page.width == page.height else "tall"


def _upgrade_default_pages(pages: list[Page]) -> bool:
    """仅修正 v1 旧模板的默认名称和未调校的色彩，不替换用户作品。"""
    templates = {p.id: p for p in (template_square(), template_tall())}
    old_names = {"机箱屏 · 默认", "方形屏 · 默认", "竖屏 · 默认", "冷头屏 · 默认", ""}
    changed = False
    for page in pages:
        template = templates.get(page.id)
        if (not template or page.name not in old_names
                or (page.width, page.height) != (template.width, template.height)):
            continue
        if page.name != template.name:
            page.name = template.name
            changed = True
        target = page.target
        if (target.get("color") == "uyvy" and not target.get("colorUpgraded")
                and all(int(target.get(k, 100)) == 100 for k in ("brightness", "contrast"))):
            target.update(color="bgr888", colorUpgraded=True)
            changed = True
    return changed


def _page(value: Page | dict) -> Page:
    value = copy.deepcopy(value)
    if isinstance(value, Page):
        page = value.normalized()
    elif isinstance(value, dict):
        page = Page.from_dict(value)
    else:
        raise ValueError("页面格式错误")
    if not isinstance(page.id, str) or not page.id.strip() or page.id.startswith("__idle_"):
        raise ValueError("页面 ID 无效")
    page.target["serial"] = page.target["serial"].strip()
    return page


def _starter_pages() -> list[Page]:
    return [Page(f"page_{slot}", f"潮汐之下 · {name}", w, h,
                 background={"type": "视频", "path": f"assets/studio/tide-{slot}.mp4"},
                 target={"rotate": rotate}).normalized()
            for slot, name, w, h, rotate in (("square", "冷头屏", 480, 480, 0),
                                             ("tall", "机箱屏", 960, 360, 90))]


def _check_routes(live: dict[str, Page]) -> None:
    serials = set()
    ids = set()
    for slot, page in live.items():
        serial = page.target["serial"]
        if _slot(page) != slot or _MODELS.get(serial, slot) != slot:
            raise ValueError("作品尺寸与目标屏幕不符，请检查屏幕绑定")
        if serial and serial in serials:
            raise ValueError("不能把两幅作品绑定到同一块屏幕")
        if page.id in ids:
            raise ValueError("这幅作品正在另一块屏幕播放，请先复制作品再更改屏幕类型")
        ids.add(page.id)
        serials.add(serial)


def _snapshots(raw: dict) -> dict[str, Page]:
    if not isinstance(raw, dict) or raw.keys() - set(_SLOTS):
        raise ValueError("屏幕快照格式错误")
    result = {slot: _page(value) for slot, value in raw.items() if value is not None}
    for slot, page in result.items():
        _check_routes({slot: page})
    return result


def _legacy_live(pages, published, priority, drafts) -> dict[str, Page]:
    # 旧版用 published 存草稿的上屏前身。只在迁移时推断一次，之后绝不再
    # 从编辑器列表选页。显式绑定优先；无法匹配本机型的绑定保留在作品库。
    ordered = dict.fromkeys([*(key for key in priority if isinstance(key, str)), *pages])
    candidates = [published.get(key, pages[key]) for key in ordered
                  if key in pages and (key not in drafts or key in published)]
    live = {}
    used = set()
    for page in sorted(candidates, key=lambda p: not p.target["serial"]):
        slot, serial = _slot(page), page.target["serial"]
        if slot in live or _MODELS.get(serial, slot) != slot or (serial and serial in used):
            continue
        live[slot] = page
        used.add(serial)
    return live


def _without_binding(page: Page) -> Page:
    return replace(page, target=dict(page.target, serial="", index=None))


@dataclass
class _Library:
    # 已提交的 Page 只读：编辑时替换整个 Page，不原地改嵌套字典；对外只给副本。
    pages: dict[str, Page]
    current_id: str
    drafts: set[str]
    live: dict[str, Page]
    previous: dict[str, Page]
    revision: int = 0
    trash: dict[str, Page] = field(default_factory=dict)

    def fork(self) -> _Library:
        return replace(self, pages=self.pages.copy(), drafts=self.drafts.copy(),
                       live=self.live.copy(), previous=self.previous.copy(), trash=self.trash.copy())

    @classmethod
    def from_pages(cls, pages, current_id=None, published=(), priority=(), live_pages=None,
                   previous_pages=None, draft_ids=None) -> _Library:
        if not pages:
            raise ValueError("页面集不能为空")
        library = {p.id: p for p in map(_page, pages)}
        if len(library) != len(pages):
            raise ValueError("页面 ID 重复")
        if current_id not in library:
            current_id = next(iter(library))
        old = {p.id: p for p in map(_page, published) if p.id in library}
        if draft_ids is not None and (not isinstance(draft_ids, (list, tuple, set))
                                      or any(not isinstance(k, str) or k not in library for k in draft_ids)):
            raise ValueError("草稿记录无效")
        drafts = set(old if draft_ids is None else draft_ids)
        if live_pages is None:
            # v2 新建/复制使用此 ID 格式，但只有显式发布才会进入 priority。
            # 原页已删时，也不要把无人发布过的副本迁移成播放版本。
            drafts.update(key for key, page in library.items()
                          if re.fullmatch(r"page_[0-9a-f]{16}", key) and key not in priority
                          and not page.target["serial"] and page.target.get("index") is None)
        live = (_legacy_live(library, old, priority, drafts) if live_pages is None
                else _snapshots(live_pages))
        _check_routes(live)
        previous = {} if previous_pages is None else _snapshots(previous_pages)
        return cls(library, current_id, drafts, live, previous)

    def export(self, *, archive=False, local=False) -> dict[str, Any]:
        def slots(pages):
            return {key: pages[key].to_dict() if key in pages else None for key in _SLOTS}

        data = {"pages": [p.to_dict() for p in self.pages.values()], "currentId": self.current_id,
                "draftIds": [k for k in self.pages if k in self.drafts], "revision": self.revision,
                "livePages": slots(self.live), "previousPages": slots(self.previous)}
        # 本地回收站与作品一起提交，但不随配置 ZIP 外发。
        if local or not archive:
            data['deletedWorks'] = {token: p.to_dict() for token, p in self.trash.items()}
        if archive:
            # 保留 v2 可识别的已发布草稿记录。v3 始终以 livePages 为准，包括空槽。
            live = [self.live[key] for key in _SLOTS if key in self.live]
            data.update(version=3, priority=[p.id for p in live if p.id in self.pages],
                        published=[p.to_dict() for p in live if p.id in self.drafts])
        return data

    def unbind_others(self, page: Page) -> None:
        serial = page.target["serial"]
        if not serial:
            return
        for key, other in self.pages.items():
            if key != page.id and key not in self.drafts and other.target["serial"] == serial:
                self.pages[key] = _without_binding(other)

    def play(self, page: Page) -> None:
        slot = _slot(page)
        old = self.live.get(slot)
        if old is not None and old != page:
            self.previous[slot] = old
        self.live[slot] = page
        self.unbind_others(page)


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        with tmp.open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


class PageStore:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else self.default_path()
        self._lock = threading.RLock()
        self._load_or_init()

    @staticmethod
    def default_path() -> Path:
        if getattr(__import__("sys"), "frozen", False):
            base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ScreenDash"
            return base / "config" / "pages.json"
        return bundle_dir() / "config" / "pages.json"

    @property
    def revision(self) -> int:
        return self._state.revision

    @property
    def current_id(self) -> str:
        return self._state.current_id

    @property
    def pages(self) -> list[Page]:
        return self.list()

    def _load_or_init(self) -> None:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8-sig"))
                version = int(data.get("version", 1))
                if version >= 3 and data.get("livePages") is None:
                    raise ValueError("缺少播放快照")
                state = _Library.from_pages(data["pages"], data.get("currentId"),
                                            data.get("published", []), data.get("priority", []),
                                            data.get("livePages"), data.get("previousPages"),
                                            data.get("draftIds"))
                if version == 1:
                    _upgrade_default_pages(list(state.pages.values()))
                state.revision = max(1, int(data.get("revision", 1)))
                trash = data.get('deletedWorks')
                if isinstance(trash, dict):
                    for token, raw in trash.items():
                        try:
                            state.trash[token] = _page(raw)
                        except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
                            continue  # 单个回收条目损坏不应重置整库。
            except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
                self.path.replace(self.path.with_suffix(f".bad-{time.time_ns()}.json"))
            else:
                if version < 3:
                    # 不按内置 ID 重建页面：旧默认页也可能是用户亲手修改过的作品。
                    self.path.with_suffix(f".pre-upgrade-{time.time_ns()}.json").write_bytes(self.path.read_bytes())
                    _write_json(self.path, state.export(archive=True))
                self._state = state
                return
        state = _Library.from_pages(_starter_pages())
        state.revision = 1
        _write_json(self.path, state.export(archive=True))
        self._state = state

    def _save_locked(self, state: _Library, *, notify: bool = False) -> int:
        # 锁内准备新状态，原子替换成功后才让 USB 线程和 UI 看到同一版数据。
        _check_routes(state.live)
        state.revision = self.revision + int(notify)
        _write_json(self.path, state.export(archive=True, local=True))
        self._state = state
        return state.revision

    def save(self, page: Page, *, publish: bool = True) -> int:
        # 工坊明确选择“自动匹配”或转向时，不能继承并覆盖用户的设置。
        return self._apply([page], publish=publish, inherit=False)

    def apply_pair(self, pages: list[Page], *, publish: bool, inherit: bool = True) -> int:
        """应用主题时，未指定设备的作品沿用该屏的实际绑定和物理安装方向。"""
        return self._apply(pages, publish=publish, inherit=inherit)

    def _apply(self, pages: list[Page], *, publish: bool, inherit: bool) -> int:
        if len(pages) not in (1, 2):
            raise ValueError("请提供一幅作品或一套双屏作品")
        pages = [_page(p) for p in pages]
        if len({_slot(p) for p in pages}) != len(pages) or len({p.id for p in pages}) != len(pages):
            raise ValueError("双屏作品需要不同的页面 ID，且必须一方一长")
        with self._lock:
            state = self._state.fork()
            for page in pages:
                old = state.live.get(_slot(page))
                if inherit and not page.target["serial"] and old is not None:
                    for key in ("serial", "index", "rotate"):
                        if key in old.target:
                            page.target[key] = old.target[key]
                        else:
                            page.target.pop(key, None)
                state.pages[page.id] = page
                if publish:
                    state.drafts.discard(page.id)
                    state.play(page)
                else:
                    state.drafts.add(page.id)
            state.current_id = pages[0].id
            return self._save_locked(state, notify=publish)

    def restore_previous(self, slot: str) -> int:
        """切换播放快照和独占绑定，不覆盖草稿或重新创建编辑页。再次恢复可切回。"""
        if slot not in (*_SLOTS, "all"):
            raise ValueError("无效的屏幕类型")
        with self._lock:
            state = self._state.fork()
            keys = [k for k in _SLOTS if k in state.previous and slot in (k, "all")]
            if not keys:
                raise ValueError("没有可恢复的播放版本")
            for key in keys:
                previous = state.previous.pop(key)
                if key in state.live:
                    state.previous[key] = state.live[key]
                state.live[key] = previous
                state.unbind_others(previous)
                edited = state.pages.get(previous.id)
                if edited is not None:
                    if edited == previous:
                        state.drafts.discard(previous.id)
                    elif (previous.id not in state.drafts
                          and _without_binding(edited) == _without_binding(previous)):
                        # 仅因换主题释放过独占绑定，不应在恢复后凭空多出一份草稿。
                        state.pages[previous.id] = previous
                    else:
                        state.drafts.add(previous.id)
            return self._save_locked(state, notify=True)

    def replace_all(self, pages: list[Page], current_id: str | None = None, published=(), priority=(),
                    live_pages=None, previous_pages=None, draft_ids=None) -> None:
        """导入配置。旧包只传前四项；新版空槽用 null 表示，不能从草稿补位。"""
        state = _Library.from_pages(pages, current_id, published, priority,
                                    live_pages, previous_pages, draft_ids)
        with self._lock:
            state.trash = self._state.trash.copy()
            self._save_locked(state, notify=True)

    def list(self) -> list[Page]:
        with self._lock:
            return copy.deepcopy(list(self._state.pages.values()))

    def get(self, page_id: str) -> Page | None:
        with self._lock:
            return copy.deepcopy(self._state.pages.get(page_id))

    def get_current(self) -> Page:
        with self._lock:
            return copy.deepcopy(self._state.pages[self.current_id])

    def set_current(self, page_id: str) -> bool:
        with self._lock:
            if page_id not in self._state.pages:
                return False
            self._save_locked(replace(self._state, current_id=page_id))
            return True

    def create(self, name: str, template: str = "blank") -> Page:
        if isinstance(template, str) and template.startswith("tpl:"):
            p = self.load_template(template[4:])
        elif template == "square":
            p = template_square()
        elif template == "tall":
            p = template_tall()
        elif template == "blank-wide":
            p = Page("", "新页面", 960, 360, target={"rotate": 90})
        else:
            p = Page("", "新页面")
        p.id = "page_" + uuid.uuid4().hex[:16]
        p.name = name or p.name
        p.target.update(serial="", index=None)
        p.normalized()
        self.save(p, publish=False)
        return p

    def duplicate(self, page_id: str) -> Page | None:
        with self._lock:
            src = self.get(page_id)
            if src is None:
                return None
            src.id = "page_" + uuid.uuid4().hex[:16]
            src.target.update(serial="", index=None)
            src.name = src.name[:37] + " 副本"
            for w in src.widgets:
                w.id = "w" + uuid.uuid4().hex[:12]
            self.save(src, publish=False)
            return src

    def delete(self, page_id: str) -> bool:
        with self._lock:
            if len(self._state.pages) <= 1 or page_id not in self._state.pages:
                return False
            state = self._state.fork()
            state.trash[uuid.uuid4().hex] = state.pages.pop(page_id)
            state.drafts.discard(page_id)
            if state.current_id == page_id:
                state.current_id = next(iter(state.pages))
            # 删除编辑页不改变播放，尤其不能让同尺寸的草稿“顶替”被删除的作品。
            self._save_locked(state)
            return True

    def recycle(self, token: str, *, purge: bool = False) -> None:
        """恢复为草稿，或仅清除回收记录。即使导入过同 ID 的作品也不覆盖。"""
        with self._lock:
            state = self._state.fork()
            page = state.trash.pop(token, None)
            if page is None:
                raise ValueError('回收站中已没有这幅作品')
            if not purge:
                if page.id in state.pages:
                    page = replace(page, id='page_' + uuid.uuid4().hex[:16])
                state.pages[page.id] = page
                if page != state.live.get(_slot(page)):
                    state.drafts.add(page.id)
                state.current_id = page.id
            self._save_locked(state)

    def rename(self, page_id: str, name: str) -> bool:
        name = (name or "").strip()[:40] or "未命名页面"
        with self._lock:
            state = self._state.fork()
            if page_id not in state.pages:
                return False
            state.pages[page_id] = replace(state.pages[page_id], name=name)
            for slot, page in state.live.items():
                if page.id == page_id and page_id not in state.drafts:
                    state.live[slot] = replace(page, name=name)
            self._save_locked(state, notify=state.live != self._state.live)
            return True

    def assign(self, page_id: str, serial: str, index: int | None = None) -> bool:
        binding = {"serial": (serial or "").strip(), "index": None if index is None else int(index)}
        with self._lock:
            state = self._state.fork()
            page = state.pages.get(page_id)
            if page is None:
                return False
            page = replace(page, target={**page.target, **binding})
            _check_routes({_slot(page): page})
            state.pages[page_id] = page
            # 未发布的作品只记选择；已有播放版本只改其路由，不夹带草稿内容。
            for slot, live in state.live.items():
                if live.id == page_id:
                    state.live[slot] = replace(live, target={**live.target, **binding})
                    state.unbind_others(page)
            self._save_locked(state, notify=state.live != self._state.live)
            return True

    def pick_with_revision(self, serial: str, index: int, logical: tuple[int, int]) -> tuple[Page, int]:
        """一次取出播放页与对应版本号；USB 枚举顺序变化不应改变播放内容。"""
        w, h = logical
        slot = "square" if w == h else "tall"
        with self._lock:
            page = self._state.live.get(slot)
            if (page is not None and _MODELS.get(serial, slot) == slot
                    and page.target["serial"] in ("", serial)):
                return copy.deepcopy(page), self.revision
            idle = Page(f"__idle_{slot}", "待机 · 无匹配作品", w, h,
                        background={"type": "纯色", "color": "#000000"},
                        target={"rotate": 0 if slot == "square" else 90}).normalized()
            return idle, self.revision

    def pick_for_screen(self, serial: str, index: int, logical: tuple[int, int]) -> Page:
        return self.pick_with_revision(serial, index, logical)[0]

    def export(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._state.export())

    def archive(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._state.export(archive=True))

    # ------------------------------------------------------------------ 模板库
    @property
    def template_dir(self) -> Path:
        """用户保存的页面模板：config/templates/<tpl_id>.json，一页一文件。"""
        return self.path.parent / "templates"

    @staticmethod
    def _safe_tpl_name(name: str) -> str:
        keep = [c for c in str(name).strip() if c.isalnum() or c in "-_ "]
        return "".join(keep)[:32].strip() or "模板"

    def list_templates(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        d = self.template_dir
        if d.exists():
            for f in sorted(d.glob("*.json")):
                try:
                    raw = json.loads(f.read_text(encoding="utf-8"))
                    out.append({"id": f.stem,
                                "name": str(raw.get("name") or f.stem),
                                "width": int(raw.get("width") or 480),
                                "height": int(raw.get("height") or 480),
                                "widgets": len(raw.get("widgets") or [])})
                except (OSError, ValueError, TypeError, AttributeError):
                    continue
        return out

    def save_template(self, page_id: str, name: str, *, snapshot: Page | None = None) -> dict[str, Any]:
        page = copy.deepcopy(snapshot) if snapshot is not None else self.get(page_id)
        if page is None:
            raise ValueError("页面不存在")
        data = page.to_dict()
        tpl_name = self._safe_tpl_name(name or page.name)
        data["name"] = tpl_name
        data["id"] = "tpl_" + uuid.uuid4().hex[:16]
        data.setdefault("target", {}).update(serial="", index=None)
        _write_json(self.template_dir / f"{data['id']}.json", data)
        return {"id": data["id"], "name": tpl_name,
                "width": data["width"], "height": data["height"]}

    def load_template(self, tpl_id: str) -> Page:
        if not tpl_id or "/" in tpl_id or "\\" in tpl_id or ".." in tpl_id or ":" in tpl_id:
            raise ValueError("模板不存在")
        f = self.template_dir / f"{tpl_id}.json"
        if not f.exists():
            raise ValueError("模板不存在")
        data = json.loads(f.read_text(encoding="utf-8"))
        data["id"] = "page_" + uuid.uuid4().hex[:16]
        return Page.from_dict(data)
