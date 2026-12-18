"""Offline release, recovery, and failure boundaries of the two-screen library."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from pages import PageStore
from schema import Page


@pytest.fixture
def store(tmp_path):
    return PageStore(tmp_path / 'pages.json')


def pair():
    return [Page('a', '月球'), Page('b', '月海', 960, 360)]


def test_no_draft_leaks_on_create_copy_delete_or_restart(store):
    first = store.export()
    for slot, size, angle in [('square', (480, 480), 0), ('tall', (960, 360), 90)]:
        p = store.pick_for_screen('', 0, size)
        assert p.id == f'page_{slot}' and not p.widgets
        assert p.background['type'] == '视频' and p.target['rotate'] == angle
        assert p.background['path'] == f'assets/studio/tide-{slot}.mp4'
    new = store.create('画布', 'blank-wide')
    assert (new.width, new.height, new.target['rotate']) == (960, 360, 90)
    assert not new.widgets
    duplicate = store.duplicate('page_square')
    template = store.save_template(duplicate.id, '样片')
    created = store.create('套用', 'tpl:' + template['id'])
    store.assign(created.id, 'model:VMAXB01', 0)
    store.save(Page('custom', '绝不上屏'), publish=False)
    store.delete('page_square')
    store.delete('page_tall')
    store = PageStore(store.path)
    assert store.revision == first['revision']
    assert store.export()['livePages'] == first['livePages']
    assert set(store.export()['draftIds']) == {new.id, duplicate.id, created.id, 'custom'}
    assert store.pick_for_screen('model:VMAXB01', 0, (480, 480)).id == 'page_square'


def test_pair_inherits_actual_targets_and_rotations_and_is_reversible(store):
    for p, serial, angle in zip(store.list(), ('cooler', 'case'), (180, 270)):
        p.target.update(serial=serial, rotate=angle)
        store.save(p)
        p.target.update(serial='unpublished', rotate=0)
        store.save(p, publish=False)
    before = store.export()
    incoming = pair()
    rev = store.revision
    assert store.apply_pair(incoming, publish=False) == rev
    assert store.export()['livePages'] == before['livePages']
    assert store.apply_pair(incoming, publish=True) == rev + 1
    assert incoming[0].target['serial'] == ''
    active = store.export()['livePages']
    assert set(store.export()['draftIds']) == {'page_square', 'page_tall'}
    for slot in ('square', 'tall'):
        assert active[slot]['target'] == before['livePages'][slot]['target']
    assert store.pick_with_revision('case', 0, (960, 360)) == (store.get('b'), rev + 1)
    assert store.pick_for_screen('cooler', 1, (480, 480)).id == 'a'
    assert store.pick_for_screen('case', 1, (480, 480)).id == '__idle_square'
    store.apply_pair(incoming, publish=True)  # A repeat must not eat the previous release.
    assert store.export()['previousPages'] == before['livePages']
    store = PageStore(store.path)
    assert store.restore_previous('all') == rev + 3
    assert store.export()['livePages'] == before['livePages']
    assert store.export()['pages'][:2] == before['pages']
    store.restore_previous('square')
    assert store.export()['livePages'] == {'square': active['square'], 'tall': before['livePages']['tall']}


def test_recovering_same_id_never_replaces_edited_version(store):
    p = store.get_current()
    old = p.name
    p.name = '第二版'
    store.save(p)
    p.name = '未发布的第三版'
    store.save(p, publish=False)
    store.assign(p.id, 'model:VMAXB01')
    assert store.pick_for_screen('model:VMAXB01', 1, (480, 480)).name == '第二版'
    store.restore_previous('square')
    assert store.pick_for_screen('model:VMAXB01', 1, (480, 480)).name == old
    assert store.get_current().name == '未发布的第三版'
    assert store.export()['draftIds'] == [p.id]
    assert PageStore(store.path).archive() == store.archive()


def test_restore_transfers_exclusive_device_without_creating_a_fake_draft(store):
    store.assign('page_square', 'cooler', 1)
    store.apply_pair([pair()[0]], publish=True)
    assert store.get('page_square').target['serial'] == ''
    store.restore_previous('square')
    assert store.get('page_square').target['serial'] == 'cooler'
    assert store.get('a').target['serial'] == ''
    assert store.export()['draftIds'] == []
    assert store.pick_for_screen('cooler', 0, (480, 480)).id == 'page_square'


def test_snapshot_archive_preserves_deleted_sources_and_empty_slots(store, tmp_path):
    store.replace_all([Page('one', '新作品')], live_pages={'square': None, 'tall': None}, draft_ids=['one'])
    assert store.pick_for_screen('', 0, (480, 480)).id == '__idle_square'
    assert store.pick_for_screen('', 1, (960, 360)).id == '__idle_tall'
    store.apply_pair(pair(), publish=True)
    store.delete('b')
    store.save(Page('a', '修改'))
    store.save(Page('a', '草稿'), publish=False)
    data = store.archive()
    dest = PageStore(tmp_path / 'other.json')
    dest.replace_all(data['pages'], data['currentId'], data['published'], data['priority'],
                     data['livePages'], data['previousPages'], data['draftIds'])
    assert dest.archive() == {**data, 'revision': dest.revision}
    dest.restore_previous('all')
    assert dest.pick_for_screen('', 0, (480, 480)).name == '月球'
    assert dest.pick_for_screen('', 1, (960, 360)).name == '月海'
    assert dest.get('a').name == '草稿' and dest.get('b') is None


def test_zip_roundtrip_keeps_all_three_media_versions_without_original_page(tmp_path):
    from PIL import Image
    from assets import AssetStore
    from editor_server import EditorService

    def service(folder):
        base = tmp_path / folder
        return EditorService(pages=PageStore(base / 'pages.json'), store=AssetStore(base / 'assets'))

    src, dst = service('source'), service('dest')
    for color in ('red', 'green', 'blue'):
        Image.new('RGB', (2, 2), color).save(src.store.root / f'{color}.png')
    previous = Page('old', '上一版', background={'type': '图片', 'path': 'assets/red.png'})
    current = Page('new', '播放中', background={'type': '图片', 'path': 'assets/green.png'})
    src.pages.replace_all([previous])
    src.pages.save(current)
    src.pages.delete(previous.id)
    current.background['path'] = 'assets/blue.png'
    src.pages.save(current, publish=False)
    dst.import_config(src.export_config())
    assert dst.pages.get(previous.id) is None
    data = dst.pages.export()
    for version, color in ((data['previousPages']['square'], 'red'), (data['livePages']['square'], 'green'),
                           (data['pages'][0], 'blue')):
        imported = dst.store.resolve(version['background']['path'])
        assert imported.read_bytes() == (src.store.root / f'{color}.png').read_bytes()
    dst.pages.restore_previous('square')
    assert dst.pages.pick_for_screen('', 0, (480, 480)).id == previous.id
    assert dst.pages.get_current().id == current.id


def test_v2_upgrade_keeps_custom_default_and_published_snapshot(tmp_path):
    path = tmp_path / 'pages.json'
    a, b = pair()
    b.id = 'page_tall'
    b.width = 880
    v2 = {'version': 2, 'currentId': 'a', 'priority': ['a'], 'published': [a.to_dict()],
          'pages': [Page('other', '非当前').to_dict(), Page('a', '草稿').to_dict(), b.to_dict()]}
    original = json.dumps(v2).encode()
    path.write_bytes(original)
    store = PageStore(path)
    assert next(tmp_path.glob('pages.pre-upgrade-*.json')).read_bytes() == original
    assert store.get_current().name == '草稿' and store.export()['draftIds'] == ['a']
    assert store.pick_for_screen('', 0, (480, 480)).name == a.name
    assert store.pick_for_screen('', 0, (960, 360)).width == 880
    assert PageStore(path).archive() == store.archive()


def test_v2_orphan_copy_without_publish_evidence_is_never_a_live_page(tmp_path):
    path = tmp_path / 'pages.json'
    draft = Page('page_0123456789abcdef', '私人草稿 副本')
    path.write_text(json.dumps({'version': 2, 'priority': [], 'pages': [draft.to_dict()]}))
    state = PageStore(path).export()
    assert state['draftIds'] == [draft.id]
    assert state['livePages'] == {'square': None, 'tall': None}
    # v2 导出的 ZIP 包会显式带空 draftIds，和磁盘上的 v2 配置推断规则相同。
    imported = PageStore(tmp_path / 'imported.json')
    imported.replace_all([draft], draft_ids=[])
    assert imported.export()['livePages'] == state['livePages']


def test_invalid_pair_or_wrong_binding_never_partially_publishes(store):
    before = store.archive()
    a, b = pair()
    a.target['serial'] = b.target['serial'] = 'same'
    for bad in ([], [a, b], [a, Page('other', '同尺寸')], [a, Page('a', '同 ID', 960, 360)]):
        with pytest.raises(ValueError):
            store.apply_pair(bad, publish=True)
    with pytest.raises(ValueError):
        store.assign('page_square', 'model:MCVKC03', 0)
    with pytest.raises(ValueError):
        store.restore_previous('all')
    assert store.archive() == before == PageStore(store.path).archive()


def test_failed_writes_never_leak_into_later_commits(store, monkeypatch):
    store.apply_pair(pair(), publish=True)
    before = store.archive()
    disk = store.path.read_bytes()

    def fail(*args):
        raise OSError('disk full')

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'replace', fail)
        for operation in (lambda: store.create('临时'), lambda: store.duplicate('a'),
                          lambda: store.rename('a', '临时'), lambda: store.assign('a', 'temp', 1),
                          lambda: store.delete('a'), lambda: store.set_current('b'),
                          lambda: store.restore_previous('all'), lambda: store.replace_all(pair()),
                          lambda: store.save(Page('a', '修改'), publish=False),
                          lambda: store.apply_pair([Page('x', '新'), Page('y', '新', 960, 360)], publish=True)):
            with pytest.raises(OSError, match='disk full'):
                operation()
            assert store.archive() == before and store.path.read_bytes() == disk
            assert not list(store.path.parent.glob('*.tmp'))
    store.set_current('b')
    assert PageStore(store.path).archive() == {**before, 'currentId': 'b'}


def test_readers_get_matching_snapshot_and_revision_across_commit(store, monkeypatch):
    replace = Path.replace
    writing, finish = Event(), Event()
    old = store.revision

    def pause(tmp, dest):
        writing.set()
        assert finish.wait(5)
        return replace(tmp, dest)

    monkeypatch.setattr(Path, 'replace', pause)
    with ThreadPoolExecutor(2) as workers:
        publish = workers.submit(store.apply_pair, pair(), publish=True)
        assert writing.wait(5)
        read = workers.submit(store.pick_with_revision, '', 1, (960, 360))
        assert store.revision == old
        finish.set()
        page, revision = read.result()
        assert revision == publish.result() == old + 1
        assert page.id == 'b'
    page.name = '外部修改'
    store.list()[-1].name = '外部修改'
    assert store.get('b').name == store.pick_for_screen('', 0, (960, 360)).name == '月海'
