"""双屏主题、作品实例与独立于 WebView 端口的本地收藏。"""
from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path

from assets import bundle_dir
from schema import Page, validate_page_dict


SLOTS = {'square': (480, 480, '冷头屏'), 'tall': (960, 360, '机箱屏')}
# One ordered catalogue for the desktop, build validation and web gallery.
COLLECTION = {
    'mocha': ['月牙咖啡', 'Moon café', '治愈小店', '给自己留个靠窗的位置。今天值班的是小橘猫，另一只在打盹。', '像素'],
    'tide': ['潮汐之下', 'Pelagia', '深海微光', '水母缓缓浮出蓝色深海。近看一只，远看一群。', '自然'],
    'horizon': ['光子环', 'Event horizon', '星际引力', '光绕过黑洞，在双屏间弯成金色的环。', '科幻'],
    'cypress': ['星涡与柏树', 'Starry night', '梵高油画', '静谧的村庄上方，蓝色笔触把月亮和星星卷进漩涡。', '名画'],
    'noir': ['霓虹夜航', 'After rain', '都市悬疑', '红伞下的人望向对岸。港湾把一座城市的霓虹揉进雨里。', '电影感'],
    'isle': ['云鲸邮局', 'Sky post', '空岛邮差', '穿行在漂浮的小岛之间，把这封信送往云的另一边。', '像素'],
    'wave': ['赤日神奈川', 'Great wave', '浮世绘', '走进葛饰北斋的木版画，在浪尖与小舟之间寻找富士山。', '名画'],
    'ronin': ['雪落无声', 'Wanderer', '雪原剑客', '一人，一把刀。风卷起衣巾，雪山依旧沉默。', '电影感'],
    'byte': ['霓虹兔小队', 'Byte club', '电子伙伴', '把童年的掌机搬进机箱。和霓虹兔一起开启下一关。', '像素'],
    'drive': ['逐日公路', 'Open road', '公路旅行', '引擎轰鸣，岩塔退向身后。沿着公路追上最后一束夕阳。', '电影感'],
    'vermilion': ['朱霞', 'Vermilion', '东方山水', '暖色落在远山之间，让机箱里也有一场日落。', '自然'],
    'silk': ['霓裳', 'Silk', '流动光谱', '薄如绸缎的光波，在靛蓝和玫红之间起伏。', '光影'],
    'nocturne': ['极夜', 'Nocturne', '硬件监控', '冷头屏聚焦温度与负载，机箱屏展开更多实时数据。', '监控'],
}
THEMES = {key: entry[0] for key, entry in COLLECTION.items()}


def theme_page(theme: str, slot: str) -> Page:
    if theme not in THEMES or slot not in SLOTS:
        raise ValueError('没有这个主题或屏幕')
    if theme == 'nocturne':
        path = bundle_dir() / 'src' / 'web' / 'nocturne' / f'{slot}.json'
        return validate_page_dict(json.loads(path.read_text(encoding='utf-8')))
    w, h, name = SLOTS[slot]
    return Page(f'{theme}-{slot}', f'{THEMES[theme]} · {name}', w, h,
                background={'type': '视频', 'path': f'assets/studio/{theme}-{slot}.mp4', 'fit': 'cover'},
                target={'rotate': 90 if slot == 'tall' else 0}).normalized()


def catalog() -> dict:
    return {key: {slot: theme_page(key, slot).to_dict() for slot in SLOTS} for key in THEMES}


def _content(page: Page) -> dict:
    # 复用未改动的主题；忽略设备差异，不能覆盖用户改过的图层或已重命名的作品。
    data = page.to_dict()
    del data['id'], data['target']
    return data


def compose(service, body: dict) -> dict:
    """实例化主题或用户素材。外部传来的 ID 不可指定覆盖已有作品。"""
    raw = body.get('pages')
    if not isinstance(raw, list) or not 1 <= len(raw) <= 2:
        raise ValueError('请选择一块或两块屏幕')
    publish = body.get('publish') is True
    candidates, ids = [], {}
    drafts = set(service.pages.export()['draftIds'])
    existing = [q for q in service.pages.list() if q.id not in drafts]
    for item in raw:
        p = validate_page_dict(item)
        slot = next((k for k, (w, h, _) in SLOTS.items() if (p.width, p.height) == (w, h)), None)
        if not slot or slot in ids:
            raise ValueError('需要不同屏型的作品：480 × 480 或 960 × 360')
        p.target.update(serial='', index=None)
        p.id = 'page_' + uuid.uuid4().hex[:16]
        if publish:
            content = _content(p)
            # 草稿即使只改了输出方向，也不能被大厅的一键应用覆盖。
            match = next((q for q in existing if q.target['rotate'] == p.target['rotate']
                          and _content(q) == content), None)
            if match:
                p.id = match.id
        ids[slot] = p.id
        candidates.append(p)
    service.check_media(candidates)
    revision = service.pages.apply_pair(candidates, publish=publish)
    if publish:
        service.reload_callback()
    return {**service.pages.export(), 'ok': True, 'created': ids, 'revision': revision}


class Library:
    """收藏与隐藏仅修改索引，不搬动或删除作品引用的文件。"""
    def __init__(self, config: Path):
        self.path = config / 'library.json'
        self.lock = threading.RLock()

    def read(self):
        with self.lock:
            try:
                obj = json.loads(self.path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                obj = {}
            return {key: [s for s in obj[key] if isinstance(s, str)]
                    if isinstance(obj, dict) and isinstance(obj.get(key), list) else []
                    for key in ('favorites', 'hidden')}

    def update(self, body: dict):
        key, item = body.get('key'), body.get('item')
        if key not in ('favorites', 'hidden') or not isinstance(item, str) or not 1 <= len(item) <= 512:
            raise ValueError('素材标识不正确')
        with self.lock:
            index = self.read()
            entries = [s for s in index[key] if s != item]
            if body.get('on') is True:
                entries.append(item)
            index[key] = entries
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(index, ensure_ascii=False), encoding='utf-8')
            tmp.replace(self.path)
            return index
