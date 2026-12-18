"""Independent local trash, playback and personal themes across restarts."""
import io
import json
from pathlib import Path
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from assets import AssetStore
from editor_server import EditorService
from pages import PageStore
from schema import Page


@pytest.fixture
def svc(tmp_path):
    assets = AssetStore(tmp_path / 'assets')
    pages = PageStore(tmp_path / 'config' / 'pages.json')
    yield EditorService(pages, store=assets, reload_callback=lambda: pytest.fail('unexpected reload'))
    assets.close()


def test_recycle_draft_without_stopping_live_or_changing_theme(svc):
    store = svc.pages
    live = store.export()['livePages']
    theme = svc.mutate_themes(dict(action='create', name='我的搭配', pages=live))
    work = store.get('page_square')
    work.name = '新草稿'
    store.save(work, publish=False)
    rev = store.revision
    result = svc.mutate_pages(dict(action='delete', id=work.id))
    token, = result['deletedWorks']
    assert result['deletedWorks'][token]['name'] == '新草稿'
    assert not store.get(work.id) and result['currentId'] != work.id
    assert store.revision == rev and result['livePages'] == live
    assert svc.bootstrap()['personalThemes'] == theme['personalThemes']
    with zipfile.ZipFile(io.BytesIO(svc.export_config())) as backup:
        assert 'deletedWorks' not in json.loads(backup.read('pages.json'))
    svc.pages = PageStore(store.path)
    assert svc.pages.export() == store.export()
    result = svc.mutate_pages(dict(action='restore-work', id=token))
    assert result['draftIds'] == [work.id] and result['livePages'] == live
    assert result['revision'] == rev and not result['deletedWorks']
    assert PageStore(store.path).get_current() == work


def test_recycle_purge_only_one_deleted_instance(svc):
    store = svc.pages
    before = store.export()
    assert store.delete('page_tall')
    token, = store.export()['deletedWorks']
    with pytest.raises(ValueError):
        svc.mutate_pages(dict(action='purge-work', id='page_tall'))
    svc.mutate_pages(dict(action='purge-work', id=token))
    after = PageStore(store.path).export()
    for k in ('livePages', 'previousPages', 'revision', 'deletedWorks'):
        assert after[k] == before[k]
    assert not store.delete('page_square')


def test_recycle_after_import_id_collision(svc):
    store = svc.pages
    old = store.get('page_square')
    assert store.delete(old.id)
    token, = store.export()['deletedWorks']
    store.replace_all([Page(old.id, '来自备份')])
    store.recycle(token)
    assert store.get(old.id).name == '来自备份'
    assert store.get_current().name == old.name and store.current_id != old.id
    assert store.export()['draftIds'] == [store.current_id]


def test_restore_transaction_rolls_back(svc, monkeypatch):
    store = svc.pages
    store.delete('page_square')
    before = store.export()
    token, = before['deletedWorks']
    def fail(*args):
        raise OSError('full')
    monkeypatch.setattr(Path, 'replace', fail)
    for purge in (True, False):
        with pytest.raises(OSError):
            store.recycle(token, purge=purge)
        assert store.export() == before == PageStore(store.path).export()


def test_personal_favorite_restores_but_purge_cleans_it(svc):
    item = svc.mutate_themes(dict(action='create', name='星海', pages=svc.pages.export()['livePages']))['id']
    svc.library.update(dict(key='favorites', item=item, on=True))
    for action in ('delete', 'restore', 'delete', 'purge'):
        svc.mutate_themes(dict(action=action, id=item))
        assert (item in svc.library.read()['favorites']) == (action != 'purge')
