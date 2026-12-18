"""编辑器核心单元测试：不需要真屏，也不碰 USB。"""
from __future__ import annotations

import io
import json
import sys
import time
import zipfile
from pathlib import Path

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from PIL import Image
from assets import AssetStore
from editor_server import EditorService, snapshot_data
from pages import PageStore
from schema import BINDINGS, WIDGET_TYPES, Page, Widget, validate_page_dict, template_square, template_tall
from widgets import PageRenderer, format_value, parse_color


def test_all_widget_types_have_fields_and_size():
    for name, spec in WIDGET_TYPES.items():
        assert spec["fields"] and len(spec["size"]) == 2 and spec["label"]
        keys = [f["key"] for f in spec["fields"]]
        assert len(keys) == len(set(keys))


def test_bind_fields_reference_known_bindings():
    for spec in WIDGET_TYPES.values():
        for f in spec["fields"]:
            if f["type"] == "bind":
                assert f["default"] in BINDINGS


def test_widget_normalized_coerces_values():
    w = Widget.from_dict({"type": "text", "x": "3.14159", "y": -5, "w": 0, "h": "abc",
                          "props": {"bind": "bad", "font_size": "999", "color": "red"}})
    assert w.x == 3.14 and w.w == 1 and w.h == 40
    assert w.props["bind"] in BINDINGS and w.props["color"].startswith("#")


def test_unknown_widget_type_rejected():
    with pytest.raises(ValueError): validate_page_dict({"widgets": [{"type": "wat"}]})
    with pytest.raises(ValueError): validate_page_dict({"widgets": "nope"})


def test_page_geometry_and_z_order():
    p = template_square(); n = len(p.widgets); w = p.add("text", 10, 10)
    assert len(p.widgets) == n + 1 and w.z == p.max_z()
    assert p.remove(w.id) and not p.remove("missing")
    assert [x.z for x in p.sorted_widgets()] == sorted(x.z for x in p.sorted_widgets())


def test_templates_have_bytes_fitting_their_panel():
    for p, size in ((template_square(), (480, 480)), (template_tall(), (960, 360))):
        assert (p.width, p.height) == size and len(p.widgets) >= 10
        assert all(w.x >= 0 and w.y >= 0 and w.x+w.w <= p.width+0.01 and w.y+w.h <= p.height+0.01 for w in p.widgets)


def test_page_roundtrip():
    p = template_tall()
    assert Page.from_dict(json.loads(json.dumps(p.to_dict()))).to_dict() == p.to_dict()


def test_widget_scaled():
    w = Widget.from_dict({"type":"rect","x":10,"y":20,"w":30,"h":40}).scaled(2, .5)
    assert (w.x,w.y,w.w,w.h)==(20,10,60,20)


def test_page_store_crud(tmp_path):
    ps=PageStore(tmp_path/"pages.json"); assert len(ps.list())==2
    rev=ps.revision; p=ps.create("我的页面","square"); assert ps.revision==rev and ps.get(p.id)
    assert p.id in ps.export()['draftIds']  # 新作品尚未推流
    d=ps.duplicate(p.id); assert d and d.id!=p.id
    assert ps.rename(p.id,"改名") and ps.get(p.id).name=="改名"
    assert ps.delete(d.id) and len(ps.list())==3
    assert ps.set_current(p.id) and ps.current_id==p.id


def test_page_store_keeps_last_page(tmp_path):
    ps=PageStore(tmp_path/"pages.json")
    for p in ps.list()[1:]: assert ps.delete(p.id)
    assert len(ps.list())==1 and not ps.delete(ps.list()[0].id)


def test_page_store_recovers_from_broken_json(tmp_path):
    f=tmp_path/"pages.json"; f.write_text("{ bad",encoding="utf8")
    assert len(PageStore(f).list())==2 and list(tmp_path.glob("pages.bad-*.json"))


def test_pick_for_screen_prefers_serial(tmp_path):
    ps=PageStore(tmp_path/"pages.json"); a,b=ps.list()
    ps.assign(a.id,"A",None); ps.assign(b.id,"B",None)
    assert ps.pick_for_screen("B",0,(360,960)).id==b.id
    assert ps.pick_for_screen("A",1,(480,480)).id==a.id
    assert ps.pick_for_screen("X",0,(480,480)).id=="__idle_square"


def test_pick_for_screen_falls_back_by_size_only_after_publish(tmp_path):
    ps=PageStore(tmp_path/"pages.json"); p=ps.create("空白","blank")
    for q in ps.list():
        if q.id!=p.id: ps.assign(q.id,"OTHER-"+q.id,None)
    assert ps.pick_for_screen("NOBODY",0,(p.width,p.height)).id=="__idle_square"
    ps.save(p)
    assert ps.pick_for_screen("NOBODY",0,(p.width,p.height)).id==p.id


def test_upload_and_resolve(tmp_path):
    store=AssetStore(tmp_path/"assets"); b=tmp_path/"x.png"
    Image.new("RGB",(8,8),(1,2,3)).save(b)
    rel=store.save_upload(b.read_bytes(),"my 图.png")
    assert rel.startswith("assets/") and store.resolve(rel) and store.resolve(rel[7:])
    assert store.resolve("assets/none.png") is None
    im=store.image(rel); assert im and im.size==(8,8) and store.image(rel) is im


def test_gif_frames_and_mtime_invalidation(tmp_path):
    store=AssetStore(tmp_path/"assets")
    frames=[Image.new("RGB",(8,8),c) for c in ((255,0,0),(0,255,0),(0,0,255))]
    b=tmp_path/"a.gif"; frames[0].save(b,save_all=True,append_images=frames[1:],duration=100,loop=0)
    rel=store.save_upload(b.read_bytes(),"a.gif"); assert len(store.animation(rel))==3
    time.sleep(.01)
    frames[1].save(tmp_path/"b.gif",save_all=True,append_images=[frames[0]],duration=100,loop=0)
    assert store.save_upload((tmp_path/"b.gif").read_bytes(),"a2.gif")


def test_broken_image_returns_none(tmp_path):
    store=AssetStore(tmp_path/"assets"); (store.root/"bad.png").write_bytes(b"no")
    assert store.resolve("assets/bad.png") and store.image("assets/bad.png") is None


def test_assetstore_rejects_absolute_and_parent_paths(tmp_path):
    store=AssetStore(tmp_path/"assets")
    outside=tmp_path/"secret.png"; Image.new("RGB",(2,2)).save(outside)
    assert store.resolve(str(outside)) is None
    assert store.resolve("../secret.png") is None


def test_render_all_widget_types_on_all_panels():
    for p,size in ((template_square(),(480,480)),(template_tall(),(960,360))):
        im=PageRenderer(p).render(snapshot_data(None),1_700_000_000)
        assert im.size==size and im.mode in ("RGB","RGBA")


def test_render_each_type_individually():
    data=snapshot_data(None)
    for t in WIDGET_TYPES:
        p=Page(id="p",name="t",width=200,height=120,widgets=[Widget.from_dict({"type":t,"x":4,"y":4,"w":192,"h":112})])
        assert PageRenderer(p).render(data,1_700_000_000).size==(200,120)


def test_fingerprint_changes_with_data():
    p=template_square(); r=PageRenderer(p); d=snapshot_data(None)
    a=r.fingerprint(d,1_700_000_000); assert r.fingerprint(d,1_700_000_000)==a
    d["cpu.load"]=(d["cpu.load"] or 0)+40
    assert r.fingerprint(d,1_700_000_000)!=a


def test_missing_values_render_dashes():
    assert format_value(None)=="--"


def test_parse_color():
    assert parse_color("#ff0000")[:3]==(255,0,0)
    assert parse_color("nonsense",(1,2,3))[:3]==(1,2,3)


def test_background_image_and_gradient(tmp_path):
    store=AssetStore(tmp_path/"assets"); b=tmp_path/"bg.png"
    Image.new("RGB",(4,4),(200,10,20)).save(b)
    rel=store.save_upload(b.read_bytes(),"bg.png")
    p=Page(id="p",name="img",width=40,height=40,background={"type":"图片","path":rel,"fit":"stretch"},widgets=[])
    assert PageRenderer(p,store).render({}).getpixel((20,20))[:3]==(200,10,20)
    p.background={"type":"渐变","color":"#ff0000","color2":"#0000ff"}
    assert PageRenderer(p,store).render({}).size==(40,40)


def test_snapshot_has_every_binding():
    d=snapshot_data(None); assert set(BINDINGS).issubset(d)


def test_service_bootstrap_export_shape(tmp_path):
    svc=EditorService(pages=PageStore(tmp_path/"pages.json"),store=AssetStore(tmp_path/"assets"),
                      screens_provider=lambda: [{"index": 0, "serial": "test"}])
    b=svc.bootstrap(); assert {"schema","pages","screens","data"}.issubset(b)
    assert len(b["pages"])>=2 and set(BINDINGS).issubset(b["data"])


def _editor(root):
    store = AssetStore(root / "assets")
    store.bundle_root = store.root
    return EditorService(pages=PageStore(root / "pages.json"), store=store)


def test_config_roundtrip_includes_widgets_and_handles_same_basename(tmp_path):
    source = _editor(tmp_path / "source")
    dest = _editor(tmp_path / "dest")
    root = source.store.root
    (root / "sub").mkdir()
    Image.new("RGB", (4, 4), "red").save(root / "a.png")
    Image.new("RGB", (4, 4), "blue").save(root / "sub/a.png")
    Image.new("RGB", (4, 4), "green").save(root / "b.gif")
    page = Page("p", "assets", background={"type": "图片", "path": "assets/a.png"})
    page.add("image").props["path"] = "assets/sub/a.png"
    page.add("gif").props["path"] = "assets/b.gif"
    page.add("image").props["path"] = "a.png"
    source.pages.replace_all([page])
    before = source.pages.export()
    archive = source.export_config()
    assert source.pages.export() == before
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        assert len(z.namelist()) == 4  # 3 distinct assets and the manifest
    existing = dest.store.root / "a.png"
    existing.write_bytes(b"original")
    original_config = dest.pages.path.read_bytes()
    assert dest.import_config(archive)["ok"]
    assert dest.pages.path.with_suffix(".bak").read_bytes() == original_config
    assert dest.import_config(archive)["ok"]
    assert existing.read_bytes() == b"original"
    assert len(dest.store.list_assets()) == 4
    restored = dest.pages.get_current()
    paths = [restored.background["path"], *(w.props["path"] for w in restored.widgets)]
    assert paths[0] == paths[3]
    for rel, old in zip(paths, ["a.png", "sub/a.png", "b.gif"]):
        assert dest.store.resolve(rel).read_bytes() == (root / old).read_bytes()


def test_config_missing_asset_rolls_back(tmp_path):
    svc = _editor(tmp_path)
    original = svc.pages.path.read_bytes()
    page = Page("p", "missing", background={"type": "图片", "path": "assets/bg.png"})
    page.add("gif").props["path"] = "assets/missing.gif"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("pages.json", json.dumps({"pages": [page.to_dict()]}))
        z.writestr("assets/bg.png", b"background")
    with pytest.raises(ValueError, match="missing.gif"):
        svc.import_config(buf.getvalue())
    assert not svc.store.list_assets()
    assert svc.pages.path.read_bytes() == original
    svc.pages.save(page)
    with pytest.raises(ValueError, match="bg.png"):
        svc.export_config()


def test_import_commit_failure_keeps_preexisting_assets(tmp_path, monkeypatch):
    src = _editor(tmp_path / "src")
    dest = _editor(tmp_path / "dest")
    page = Page("p", "new", background={"type": "图片", "path": "assets/bg.png"})
    Image.new("RGB", (4, 4), "red").save(src.store.root / "bg.png")
    src.pages.replace_all([page])
    dest.import_config(src.export_config())
    previous = dest.store.list_assets()
    original = dest.pages.path.read_bytes()
    page.add("image").props["path"] = "assets/new.png"
    Image.new("RGB", (4, 4), "blue").save(src.store.root / "new.png")
    src.pages.save(page)

    def fail(*args):
        raise OSError("no space")

    monkeypatch.setattr(dest.pages, "replace_all", fail)
    with pytest.raises(OSError, match="no space"):
        dest.import_config(src.export_config())
    assert dest.store.list_assets() == previous
    assert dest.pages.path.read_bytes() == original


def test_save_template_snapshot_and_legacy_id(tmp_path):
    svc = _editor(tmp_path)
    draft = svc.pages.get_current()
    original = svc.pages.path.read_bytes()
    previous = draft.background["color"]
    draft.background["color"] = "#123456"
    req = {"action": "save-template", "id": draft.id, "name": "test"}
    for extra, expected in [({"page": draft.to_dict()}, "#123456"), ({}, previous)]:
        response = svc.mutate_pages({**req, **extra})
        template = svc.pages.load_template(response["template"]["id"])
        assert template.background["color"] == expected
    assert svc.pages.path.read_bytes() == original
    assert svc.pages.get_current().background["color"] == previous
    with pytest.raises(ValueError):
        svc.mutate_pages({**req, "page": {"widgets": [{"type": "unknown"}]}})


def test_render_has_no_ghosting_between_frames():
    """纯色/渐变背景是缓存复用的同一个 Image，组件必须画在每帧的干净副本上，
    否则上一帧的数字会留在画布上（实测表现为数值重叠、残影）。"""
    p = template_square()
    r = PageRenderer(p)
    low = {"cpu.load": 8.0, "gpu.load": 12.0, "ram.percent": 20.0}
    high = {"cpu.load": 93.0, "gpu.load": 88.0, "ram.percent": 77.0}
    r.render(low, 1_700_000_000)
    second = r.render(high, 1_700_000_001)
    fresh = PageRenderer(p).render(high, 1_700_000_001)
    assert second.tobytes() == fresh.tobytes()

    tall = PageRenderer(template_tall())
    tall.render(low, 1_700_000_000)
    assert tall.render(high, 1_700_000_001).tobytes() == \
        PageRenderer(template_tall()).render(high, 1_700_000_001).tobytes()
