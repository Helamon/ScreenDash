"""页面视觉参数（颜色格式 / 亮度 / 对比度）的默认值与旧配置迁移。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pages import _upgrade_default_pages, template_square  # noqa: E402
from schema import TARGET_DEFAULT  # noqa: E402


def test_default_target_is_lossless_bgr888():
    assert TARGET_DEFAULT["color"] == "bgr888"
    assert TARGET_DEFAULT["brightness"] == 100
    assert TARGET_DEFAULT["contrast"] == 100


def test_upgrade_turns_legacy_uyvy_page_into_bgr888():
    page = template_square()
    page.target["color"] = "uyvy"
    page.target.pop("brightness", None)
    page.target.pop("contrast", None)
    assert _upgrade_default_pages([page]) is True
    assert page.target["color"] == "bgr888"
    assert page.target["colorUpgraded"] is True
    # 第二次加载不应再被改动（用户自己改回 UYVY 也不会被强制覆盖）
    assert _upgrade_default_pages([page]) is False


def test_upgrade_does_not_touch_page_with_user_tuned_visuals():
    page = template_square()
    page.target["color"] = "uyvy"
    page.target["brightness"] = 140          # 有亮度字段 = 用户改过
    _upgrade_default_pages([page])
    assert page.target["color"] == "uyvy"
    assert page.target["brightness"] == 140
