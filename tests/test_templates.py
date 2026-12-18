"""模板库：页面 ↔ config/templates/*.json 的存取。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from pages import PageStore  # noqa: E402


def test_save_and_load_template(tmp_path):
    st = PageStore(tmp_path / "pages.json")
    page = st.create("模板来源页", "tall")
    meta = st.save_template(page.id, "我的 960 模板")
    assert meta["width"] == 960 and meta["height"] == 360
    lst = st.list_templates()
    assert lst and lst[0]["name"] == "我的 960 模板" and lst[0]["widgets"] >= 1
    assert (st.template_dir / f"{meta['id']}.json").exists()

    new_page = st.create("套用页", f"tpl:{meta['id']}")
    assert new_page.name == "套用页"
    assert (new_page.width, new_page.height) == (960, 360)
    assert new_page.id != page.id
    assert [w.type for w in new_page.widgets] == [w.type for w in page.widgets]


def test_template_serial_cleared(tmp_path):
    st = PageStore(tmp_path / "pages.json")
    page = st.create("绑定页", "square")
    st.assign(page.id, "SOMESERIAL", 1)
    meta = st.save_template(page.id, "带绑定的模板")
    import json
    raw = json.loads((st.template_dir / f"{meta['id']}.json").read_text(encoding="utf-8"))
    assert raw["target"]["serial"] == ""


def test_template_name_sanitized(tmp_path):
    st = PageStore(tmp_path / "pages.json")
    page = st.create("x", "square")
    meta = st.save_template(page.id, "a/b:c*")
    assert not any(c in meta["name"] for c in "/\\:*?\"<>|")


def test_load_bad_template(tmp_path):
    st = PageStore(tmp_path / "pages.json")
    with pytest.raises(ValueError):
        st.load_template("../pages")
    with pytest.raises(ValueError):
        st.load_template("missing")


def test_save_template_missing_page(tmp_path):
    st = PageStore(tmp_path / "pages.json")
    with pytest.raises(ValueError):
        st.save_template("nope", "x")
