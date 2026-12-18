"""个人主题及 ZIP 分享：仅使用临时配置、临时素材和离线编辑器。"""
import hashlib
import io
import json
import re
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from assets import AssetStore
from editor_server import EditorService, start_editor
from pages import PageStore
from schema import Page
from studio import theme_page


@pytest.fixture
def service(tmp_path):
    pages = PageStore(tmp_path / 'config' / 'pages.json')
    store = AssetStore(tmp_path / 'assets')
    svc = EditorService(pages, store=store, reload_callback=lambda: pytest.fail('意外重启推流'))
    before = pages.archive(), pages.path.read_bytes()
    yield svc
    store.close()
    assert (pages.archive(), pages.path.read_bytes()) == before


def design():
    square = Page('src1', '冷头', target={'serial': 'TEST-PUMP', 'index': 1, 'rotate': 180})
    tall = Page('src2', '机箱', 960, 360, target={'serial': 'TEST-CASE', 'index': 2, 'rotate': 90})
    return {'action': 'create', 'name': '我的主题', 'description': '说明', 'category': '分类',
            'pages': {'square': square.to_dict(), 'tall': tall.to_dict()}}


def pack(manifest, files=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('theme.json', json.dumps(manifest))
        for path, content in files:
            archive.writestr(path, content)
    return buf.getvalue()


def test_manage_independent_snapshots(service):
    body = design()
    assert service.bootstrap()['personalThemes'] == []
    state = service.mutate_themes(body)
    assert set(state) == {'personalThemes', 'hiddenThemes', 'id', 'assets'}
    key = state['id']
    assert re.fullmatch('user_[a-z0-9_]+', key)
    first = state['personalThemes'][0]
    assert not first['deleted'] and first['id'] == key
    for slot, angle in [('square', 180), ('tall', 90)]:
        target = first['pages'][slot]['target']
        assert target['serial'] == '' and target['index'] is None and target['rotate'] == angle
        assert body['pages'][slot]['target']['serial'].startswith('TEST-')
    body['pages']['square']['name'] = '修改原设计'
    second = service.mutate_themes(dict(body, id=key))
    assert [t['id'] for t in second['personalThemes']] == [second['id'], key]
    assert second['personalThemes'][1]['pages']['square']['name'] == '冷头'
    updated = service.mutate_themes(dict(body, action='update', id=key, name='更新标题'))
    assert updated['personalThemes'][0]['name'] == '更新标题'
    assert updated['personalThemes'][0]['pages']['square']['name'] == '修改原设计'
    with pytest.raises(ValueError):
        service.mutate_themes({'action': 'purge', 'id': key})
    deleted = service.mutate_themes({'action': 'delete', 'id': key})
    assert deleted['personalThemes'][0]['deleted']
    restarted = EditorService(service.pages, store=service.store).bootstrap()
    assert restarted['personalThemes'] == deleted['personalThemes']
    assert service.mutate_themes({'action': 'restore', 'id': key}) == updated
    service.mutate_themes({'action': 'delete', 'id': key})
    assert service.mutate_themes({'action': 'purge', 'id': key})['personalThemes'] == second['personalThemes'][:1]


def test_builtin_hide_restore_only(service):
    assert service.mutate_themes({'action': 'delete', 'id': 'tide'})['hiddenThemes'] == ['tide']
    assert 'tide' in service.bootstrap()['themes']
    for action in ('purge', 'update'):
        with pytest.raises(ValueError):
            service.mutate_themes(dict(design(), action=action, id='tide'))
    with pytest.raises(ValueError):
        service.export_theme('tide')
    assert service.mutate_themes({'action': 'restore', 'id': 'tide'})['hiddenThemes'] == []


@pytest.mark.parametrize('change', [dict(name='  '), dict(name='字' * 33), dict(description='a' * 121),
                                    dict(category='b' * 13), dict(pages={}), dict(action='update', id='missing')])
def test_invalid_edit_rejected(service, change):
    with pytest.raises(ValueError):
        service.mutate_themes({**design(), **change})
    assert not service.themes.path.exists()


def test_bad_slot_and_broken_media_leave_previous_intact(service):
    initial = service.mutate_themes(design())
    body = dict(design(), action='update', id=initial['id'])
    with pytest.raises(ValueError):
        service.mutate_themes(dict(body, pages=dict(body['pages'], tall=body['pages']['square'])))
    for path in ('assets/missing.png', '../x.jpg', 'D:/local.jpg', '/abs.png'):
        body['pages']['tall']['background']['playlist'] = [{'path': path}]
        with pytest.raises(ValueError):
            service.mutate_themes(body)
    assert service.themes.read()['personalThemes'] == initial['personalThemes']


@pytest.mark.parametrize('invalid', [
    {'background': {'type': '图片', 'path': ''}},
    {'background': {'playlist': [{'path': ''}]}},
    {'widgets': [{'type': 'image', 'w': 100_000}]},
    {'widgets': [{'type': 'text', 'props': {'format': '{:10000000f}'}}]},
])
def test_invalid_package_does_not_reach_preview(service, invalid):
    body = dict(design(), version=1)
    body['pages']['square'].update(invalid)
    with pytest.raises(ValueError):
        service.import_theme(pack(body))
    assert not service.themes.path.exists()


def test_broken_theme_index_not_overwritten(service):
    service.themes.path.write_bytes(b'{broken')
    assert service.bootstrap()['personalThemes'] == []
    with pytest.raises(ValueError):
        service.mutate_themes(design())
    assert service.themes.path.read_bytes() == b'{broken'


def test_share_includes_referenced_media_only_and_no_overwrite(service):
    src = service.store.root / '中文.png'
    Image.new('RGB', (12, 10), 'green').save(src)
    rel = 'assets/' + src.name
    body = design()
    body['pages']['tall'] = theme_page('tide', 'tall').to_dict()
    body['pages']['tall']['background']['playlist'] = [{'path': rel, 'type': '图片'}]
    body['pages']['square']['widgets'] = [{'type': 'image', 'props': {'path': rel}}]
    state = service.mutate_themes(body)
    blob = service.export_theme(state['id'])
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        assert len(archive.namelist()) == 2 and archive.testzip() is None
        manifest = archive.read('theme.json')
        assert b'TEST-' not in manifest and b'assets/studio/tide-tall.mp4' in manifest
        assert src.name.encode() not in manifest
    first = service.import_theme(blob)
    again = service.import_theme(blob)
    assert len({item['id'] for item in again['personalThemes']}) == 3
    assert first['assets'] == again['assets'] and len(first['assets']) == 2
    original, imported = first['personalThemes'][1], first['personalThemes'][0]
    assert original == state['personalThemes'][0]
    path = imported['pages']['tall']['background']['playlist'][0]['path']
    assert path == imported['pages']['square']['widgets'][0]['props']['path']
    assert path != rel and service.store.resolve(path).read_bytes() == src.read_bytes()
    service.mutate_themes({'action': 'delete', 'id': first['id']})
    assert service.mutate_themes({'action': 'purge', 'id': first['id']})['assets'] == first['assets']


def test_bad_packages_never_touch_local_assets(service, tmp_path):
    src = service.store.root / 'local.png'
    Image.new('RGB', (8, 8)).save(src)
    content = src.read_bytes()
    meta = dict(design(), version=1, id='tide', deleted=True)
    bg = meta['pages']['square']['background']
    bg.update(type='图片', path='assets/local.png')
    for blob in [b'junk', pack(meta), pack(meta, [('../escape.png', content)]), pack(design())]:
        with pytest.raises(ValueError):
            service.import_theme(blob)
    with pytest.warns(UserWarning):
        duplicate = pack(meta, [('theme.json', b'{}')])
    with pytest.raises(ValueError):
        service.import_theme(duplicate)
    name = 'assets/' + hashlib.sha256(content).hexdigest() + '.png'
    bg['path'] = name
    with pytest.raises(ValueError, match='校验'):
        service.import_theme(pack(meta, [(name, b'tampered')]))
    conflicting = service.store.root / ('import-' + Path(name).name)
    conflicting.write_bytes(b'keep me')
    with pytest.raises(ValueError, match='未覆盖'):
        service.import_theme(pack(meta, [(name, content)]))
    assert conflicting.read_bytes() == b'keep me'
    assert src.read_bytes() == content and not (tmp_path / 'escape.png').exists()
    assert not service.themes.path.exists()


def test_import_rolls_back_decode_and_commit_errors(service, monkeypatch):
    initial = service.mutate_themes(design())
    before = service.themes.path.read_bytes()
    buf = io.BytesIO()
    Image.new('RGB', (10, 10), 'blue').save(buf, 'PNG')
    good, bad = buf.getvalue(), b'invalid image'
    a, b = ['assets/' + hashlib.sha256(data).hexdigest() + '.png' for data in (good, bad)]
    body = dict(design(), version=1)
    body['pages']['square']['background'].update(type='图片', path=a)
    body['pages']['tall']['background'].update(type='图片', path=b)
    with pytest.raises(ValueError, match='图片'):
        service.import_theme(pack(body, [(a, good), (b, bad)]))
    assert service.store.list_assets() == []
    body['pages']['tall']['background']['path'] = a

    def fail(*args):
        raise OSError('磁盘已满')

    monkeypatch.setattr(Path, 'replace', fail)
    with pytest.raises(OSError, match='磁盘已满'):
        service.import_theme(pack(body, [(a, good)]))
    assert service.store.list_assets() == [] and service.themes.path.read_bytes() == before
    assert not list(service.themes.path.parent.glob('*.tmp'))
    assert service.themes.read()['personalThemes'] == initial['personalThemes']


def test_concurrent_creates(service):
    with ThreadPoolExecutor(max_workers=4) as pool:
        states = list(pool.map(service.mutate_themes, [design() for _ in range(8)]))
    assert {t['id'] for t in service.themes.read()['personalThemes']} == {s['id'] for s in states}


def test_http_contract(service):
    server, thread = start_editor(service, port=0, open_browser=False)
    headers = {'X-ScreenDash': '1'}
    conn = HTTPConnection(*server.server_address, timeout=5)
    try:
        payload = json.dumps(design()).encode()
        conn.request('POST', '/api/themes', headers={'Content-Length': '0'})
        response = conn.getresponse()
        assert response.status == 403 and response.read()
        conn.request('POST', '/api/themes', payload, headers)
        state = json.loads(conn.getresponse().read())
        conn.request('GET', '/api/themes/export?id=' + state['id'])
        response = conn.getresponse()
        assert response.status == 200 and response.headers['Content-Type'] == 'application/zip'
        conn.request('POST', '/api/themes/import', response.read(), headers)
        imported = json.loads(conn.getresponse().read())
        assert imported['id'] != state['id'] and len(imported['personalThemes']) == 2
        conn.request('GET', '/api/bootstrap')
        assert json.loads(conn.getresponse().read())['personalThemes'] == imported['personalThemes']
    finally:
        conn.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
