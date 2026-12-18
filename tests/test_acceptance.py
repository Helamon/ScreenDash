import sys
import threading
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import app
import msdisplay as ms
from pages import PageStore
from assets import AssetStore
from editor_server import EditorService


def test_offline_bootstrap_does_not_touch_usb(tmp_path, monkeypatch):
    monkeypatch.setattr(ms.MSDisplay, 'discover', lambda **kw: pytest.fail('unexpected USB scan'))
    s = EditorService(pages=PageStore(tmp_path/'pages.json'), store=AssetStore(tmp_path/'assets'), screens_provider=lambda: [])
    assert s.bootstrap()['screens'] == []


def test_publish_and_draft_survive_restart(tmp_path):
    path = tmp_path/'pages.json'
    ps = PageStore(path)
    p = ps.get('page_tall')
    p.name = '定制机箱屏'
    p.width = 880
    ps.save(p)
    rev = ps.revision
    p.name = '草稿'
    ps.save(p, publish=False)
    assert ps.revision == rev
    ps = PageStore(path)
    assert ps.get(p.id).name == '草稿'
    assert ps.pick_for_screen('', 1, (880, 360)).name == '定制机箱屏'
    ps.save(p)
    assert ps.pick_for_screen('', 1, (880, 360)).name == '草稿'
    assert not ps.export()['draftIds']


def test_exclusive_and_copy(tmp_path):
    ps = PageStore(tmp_path/'pages.json')
    ps.assign('page_square', 'model:VMAXB01', 0)
    p = ps.duplicate('page_square')
    assert not p.target['serial']
    p.target['serial'] = 'model:VMAXB01'
    ps.save(p)
    assert not ps.get('page_square').target['serial']
    assert ps.pick_for_screen('model:VMAXB01', 1, (480,480)).id == p.id
    ps.assign(p.id, '')
    assert ps.pick_for_screen('', 1, (480,480)).id == p.id


def test_io_failure_does_not_publish(tmp_path, monkeypatch):
    ps = PageStore(tmp_path/'pages.json')
    before = ps.export(), ps.revision
    p = ps.get('page_tall'); p.name = '未写入'
    def fail(*a, **k): raise OSError('disk full')
    monkeypatch.setattr(Path, 'replace', fail)
    with pytest.raises(OSError): ps.replace_all([p])
    assert (ps.export(), ps.revision) == before
    with pytest.raises(OSError): ps.save(p)
    assert (ps.export(), ps.revision) == before


def test_same_address_different_bus_and_late_hid(tmp_path, monkeypatch):
    import hidwin
    def dev(bus, sn):
        return NS(bus=bus, address=1, idVendor=ms.VID, idProduct=ms.PID, serial_number=sn)
    a,b = dev(1,''),dev(2,'')
    monkeypatch.setattr(ms,'IS_WIN',True)
    monkeypatch.setattr(ms,'_usb_backend',lambda:(None,'mock'))
    monkeypatch.setattr(ms.usb.core,'find',lambda **k:[b,a])
    monkeypatch.setattr(hidwin,'enumerate_hid',lambda *a:[NS(path='B',serial=''),NS(path='A',serial='')])
    monkeypatch.setattr(ms,'_active_hids', {'B': NS(usb=a)})
    assert [d.hid_path for d in ms.MSDisplay.discover(verbose=False)] == ['B','A']


@pytest.mark.parametrize('model,logical,stream,page_id', [('MCVKC03',(960,360),(360,960),'page_tall'),('VMAXB01',(480,480),(480,480),'page_square')])
def test_render_and_encode_to_mock_usb(tmp_path, model, logical, stream, page_id):
    ps = PageStore(tmp_path/'pages.json')
    rt = app.ScreenRuntime(NS(latest=lambda:None), ps, store=AssetStore(tmp_path/'assets'), index=0)
    rt.info = {'model':model}
    sent = []
    def send(w,h,body,**kw):
        sent.append((w,h,len(body)))
        rt.stop()
    rt.dev = NS(usb_serial='',panel=None,stream=None,init_stream=lambda *a,**kw:None,send_frame=send)
    assert rt.binding_key() == 'model:'+model
    rt._stream_loop()
    assert sent == [(*stream,stream[0]*stream[1]*3)]
    assert rt.delivered == (page_id,ps.revision)


@pytest.mark.parametrize('reverse', [False, True])
def test_identical_serial_pairing(reverse):
    a,b = NS(bus=0,address=1),NS(bus=0,address=2)
    hids = [NS(path='case',serial='same'),NS(path='cooler',serial='same')]
    if reverse: hids.reverse()
    serials = {(0,1):'same',(0,2):'same'}
    video = {(0,1):'A',(0,2):'B'}
    control = {'case':'B','cooler':'A'}
    assert ms._pair_interfaces([a,b],hids,serials,{},video,control) == {(0,1):'cooler',(0,2):'case'}
    assert not ms._pair_interfaces([a,b],hids,serials,{},{},{})
    assert not ms._pair_interfaces([a], [NS(path='case',serial='same')], {(0,1):'same'}, {}, video, control)


def test_archive_keeps_draft_and_live(tmp_path):
    def service(name):
        return EditorService(pages=PageStore(tmp_path/name/'pages.json'), store=AssetStore(tmp_path/name/'assets'))
    a,b = service('source'),service('dest')
    p = a.pages.duplicate('page_tall')
    p.name = '已发布'; a.pages.save(p)
    p.name = '未发布'; a.pages.save(p, publish=False)
    b.import_config(a.export_config())
    assert b.pages.get(p.id).name == '未发布'
    assert b.pages.pick_for_screen('', 0, (960,360)).name == '已发布'


def test_strict_cold_boot_matrix():
    from itertools import permutations, product
    orderings = [(), ('A',), ('B',), ('A','B'), ('B','A')]
    count = 0
    for ports, usb_order, hid_order, visible, serial in product(
            permutations((1,2)), orderings, orderings, range(16), ('', 'DEMO-SERIAL')):
        devices = {label:NS(bus=0,address=port) for label,port in zip('AB',ports)}
        usbs = [devices[k] for k in usb_order]
        hids = [NS(path=k,serial=serial) for k in hid_order]
        video = {ms._address(devices[k]): k if visible & (1 << 'AB'.index(k)) else '' for k in usb_order}
        control = {k:k if visible & (4 << 'AB'.index(k)) else '' for k in hid_order}
        stale = {ms._address(devices['A']):'B', ms._address(devices['B']):'A'}
        result = ms._pair_interfaces(usbs,hids,dict.fromkeys(video,serial),stale,video,control,strict=True)
        expected = {ms._address(devices[k]):k for k in usb_order if k in hid_order and
                    visible & (5 << 'AB'.index(k)) == (5 << 'AB'.index(k))}
        assert result == expected
        count += 1
    assert count == 1600


def test_recheck_after_claim(monkeypatch):
    monkeypatch.setattr(ms,'IS_WIN',True)
    monkeypatch.setattr(ms,'_active_hids',{})
    dev = ms.MSDisplay(NS(bus=0,address=1), 'hid-A')
    dev.container_id = 'A'
    events = []
    monkeypatch.setattr(dev,'_open_interfaces',lambda:events.append('open'))
    monkeypatch.setattr(dev,'_close_interfaces',lambda:events.append('close'))
    monkeypatch.setattr(ms,'_containers',lambda *a:({(0,1):'B'},{'hid-A':'A'}))
    with pytest.raises(RuntimeError, match='配对已变化'):
        dev.open()
    assert events == ['open','close'] and not ms._active_hids


def test_strict_reject_duplicate_container():
    a,b = NS(bus=0,address=1),NS(bus=0,address=2)
    hids = [NS(path='X'), NS(path='Y')]
    for video,control in [({(0,1):'A',(0,2):'A'},{'X':'A','Y':'B'}),
                          ({(0,1):'A',(0,2):'B'},{'X':'A','Y':'A'})]:
        assert not ms._pair_interfaces([a,b],hids,{},{},video,control,strict=True)


@pytest.mark.parametrize('models', [('MCVKC03','VMAXB01'),('VMAXB01','MCVKC03')])
def test_cold_then_late_and_concurrent_scan(tmp_path, monkeypatch, models):
    from concurrent.futures import ThreadPoolExecutor
    devs = []
    monkeypatch.setattr(ms.MSDisplay,'discover',lambda verbose=False:list(devs))
    ps = PageStore(tmp_path/'pages.json')
    sampler = NS(latest=lambda:None, stop=lambda:None, telemetry=NS(close=lambda:None))
    engine = app.Engine(sampler=sampler,pages=ps,store=AssetStore(tmp_path/'assets'),
                        runtimes=[], service=None,server=None,port=0)
    opens = []
    def screen(i, model):
        ready = threading.Event()
        def send(w,h,data,**kw):
            assert (w,h) == {'MCVKC03':(360,960),'VMAXB01':(480,480)}[model]
            ready.set()
        return NS(usb=NS(bus=0,address=i),name=model,open=lambda:opens.append(model),
                  identify=lambda **kw:{'model':model},close=lambda:None,usb_serial='',
                  panel=None,stream=None,init_stream=lambda *a,**kw:None,send_frame=send,ready=ready)
    try:
        engine._scan_and_attach(set()); assert not engine.runtimes
        for i,model in enumerate(models):
            devs.append(screen(i+1, model))
            devs.reverse()
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(engine._scan_and_attach,[set(),set()]))
            assert all(d.ready.wait(4) for d in devs)
            assert len(engine.runtimes)==i+1
        assert opens == list(models)
        assert engine.status()['errors'] == 0
    finally:
        engine.stop()
    assert not engine.running
