"""Offline end-to-end contracts at the studio / editor / Windows boundary."""
from pathlib import Path
import io
import sys
import zipfile
from types import SimpleNamespace

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import desktop
from editor_server import AssetStore, EditorService, PageStore, validate_upload
from studio import Library, catalog


@pytest.fixture
def service(tmp_path):
    s = EditorService(PageStore(tmp_path / 'config' / 'pages.json'), store=AssetStore(tmp_path / 'assets'))
    yield s
    s.store.close()


def apply(s, theme='tide', publish=True):
    return s.mutate_pages({'action': 'compose', 'pages': list(catalog()[theme].values()), 'publish': publish})


def test_reapply_does_not_eat_same_named_draft(service):
    state = apply(service, 'horizon', False)
    draft = service.pages.get(state['created']['square'])
    draft.target['serial'] = 'my-pump'
    service.pages.save(draft, publish=False)
    first = apply(service, 'horizon')
    assert first['created']['square'] != draft.id
    assert service.pages.get(draft.id) == draft and draft.id in first['draftIds']
    assert apply(service, 'horizon')['created'] == first['created']
    assert service.pages.get(draft.id) == draft


def test_stale_pair_cannot_publish_a_changed_work(service):
    state = apply(service, 'silk', False)
    pair = [p for p in state['pages'] if p['id'] in state['created'].values()]
    service.pages.rename(pair[0]['id'], '后来改过名字')
    now = service.pages.archive()
    with pytest.raises(ValueError, match='作品已更新'):
        service.mutate_pages({'action': 'pair-works', 'pages': pair})
    assert service.pages.archive() == now


def test_bad_pair_is_not_half_applied(service):
    pair = list(catalog()['vermilion'].values())
    now = service.pages.archive()
    pair[1]['background']['path'] = 'assets/no-such-file.mp4'
    with pytest.raises(ValueError, match='素材不存在'):
        service.mutate_pages({'action': 'compose', 'pages': pair, 'publish': True})
    assert service.pages.archive() == now
    assert PageStore(service.pages.path).archive() == now


def test_keep_previous_during_missing_media(service):
    img = service.store.root / 'my.png'
    Image.new('RGB', (40, 40)).save(img)
    p = service.pages.get('page_square')
    p.background.update(type='图片', path='assets/my.png')
    service.pages.save(p)
    apply(service, 'silk')
    before = service.pages.archive()
    img.unlink()
    with pytest.raises(ValueError, match='素材不存在'):
        service.mutate_pages({'action': 'restore', 'slot': 'all'})
    assert service.pages.archive() == before


def test_native_backup_round_trip_including_playlist(service, tmp_path):
    p = service.pages.get('page_square')
    p.background['playlist'] = [catalog()['horizon']['square']['background']]
    service.pages.save(p, publish=False)
    path = tmp_path / '中文备份.zip'
    bridge = desktop.Bridge.__new__(desktop.Bridge)
    bridge.engine = SimpleNamespace(service=service)
    bridge.window = SimpleNamespace(create_file_dialog=lambda *a, **kw: (str(path),))
    api = desktop.Api(bridge)
    assert api.save_backup() == {'ok': True, 'name': path.name}
    data = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
    before = service.pages.archive()
    assert service.import_config(data, dry_run=True)['assets'] == 3
    assert service.pages.archive() == before
    apply(service, 'nocturne')
    service.import_config(data)
    state = service.pages.export()
    assert state['draftIds'] == ['page_square']
    assert not state['livePages']['square']['background']['playlist']
    service.check_media(service.pages.list())
    assert service.pages.get('page_square').background['playlist'][0]['path'].startswith('assets/import-')
    bridge.window.create_file_dialog = lambda *a, **kw: None
    assert api.save_backup()['cancelled']
    assert path.read_bytes() == data


def test_library_index_persists_and_does_not_remove_source(service):
    path = service.store.root / 'test.jpg'
    Image.new('RGB', (50, 50)).save(path)
    src = path.read_bytes()
    for key in ('favorites', 'hidden'):
        service.library.update({'key': key, 'item': 'assets/test.jpg', 'on': True})
        assert Library(service.pages.path.parent).read()[key] == ['assets/test.jpg']
    assert path.read_bytes() == src
    validate_upload(src, 'test.jpg')
    with pytest.raises(ValueError):
        validate_upload(src, 'wrong.dat')


def test_decoration_never_requests_hardware(service):
    calls = []
    service.monitor_request = lambda: calls.append(1)
    page = service.pages.get('page_square')
    service.preview(page, motion=True)
    assert not calls
    page.background['reactive'] = 'cpu.temp'
    service.preview(page, motion=True)
    assert calls == [1]
