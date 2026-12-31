"""企业零件库 · STEP 系列读表（docs/细则-企业零件库-STEP零件.md）：不要 FreeCAD。数据是虚构演示件。"""

import copy
import os
import shutil

import pytest
import yaml

from wenquest import families as F

DEMO = os.path.join(os.path.dirname(__file__), "data", "enterprise_demo_step")
FOLDER = os.path.join(DEMO, "DEMO-STEP")


@pytest.fixture(autouse=True)
def _chinese(monkeypatch):
    """报错跟着界面语言走，这里按中文核对；英文的在 test_english_messages.py"""
    monkeypatch.setattr("wenquest.i18n._forced", "zh")


def _meta():
    with open(os.path.join(FOLDER, "family.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_demo_step_family_loads(monkeypatch):
    monkeypatch.setattr("wenquest.i18n._forced", "zh")
    fams = F.families(DEMO)
    assert len(fams) == 1 and fams[0][2] is None
    fam = fams[0][0]
    assert "虚构" in fam.name
    assert fam.sizes() == ["演示杯", "演示杯带盖", "演示干涉件", "演示模具"]
    assert fam.variants() == ["whole"]
    assert fam.row("cup_lid")["fits"]["Cup-Lid"][0] == 40      # 键、英文名、中文名都认
    assert fam.row("Demo mold")["kind"] == "mold"
    assert F.label(fam, "演示杯", "whole") == "虚构演示 STEP 系列 · 演示杯"


def test_names_follow_the_interface_language():
    """英文界面下规格列表、插进来的名字原来还是中文（2026-12-30 录英文教程时发现）"""
    from wenquest import i18n

    fam = F.families(DEMO)[0][0]
    try:
        i18n.force("en")
        names = fam.sizes()
        assert names == ["Demo cup", "Demo cup with lid", "Demo clash", "Demo mold"]
        assert F.label(fam, names[3], "whole") == "Demo STEP family (fictional) · Demo mold"
        i18n.force("zh")
        assert fam.sizes()[0] == "演示杯"
    finally:
        i18n.force(None)


@pytest.mark.parametrize("change, msg", [
    (lambda m: m["items"][0].pop("name"), "name.zh"),
    (lambda m: m["items"][0].pop("files"), "files"),
    (lambda m: m["items"][0]["files"][0].update(file="parts/no_such.step"), "文件不在"),
    (lambda m: m["items"][1]["fits"][0].update(pair="Cup-Nothing"), "fits"),
    (lambda m: m["items"][0].update(kind="tool"), "kind"),
    (lambda m: m["items"][1].update(key="cup"), "重复"),
    (lambda m: m.pop("items"), "items"),
])
def test_bad_items_are_refused(change, msg):
    m = copy.deepcopy(_meta())
    change(m)
    with pytest.raises(F.FamilyError, match=msg):
        F.parse(FOLDER, m, None)


def test_table_family_still_needs_sizes_csv(tmp_path):
    src = os.path.join(os.path.dirname(__file__), "data", "enterprise_demo", "DEMO-ETT")
    d = tmp_path / "DEMO-ETT"
    shutil.copytree(src, d)
    os.remove(d / "sizes.csv")
    with pytest.raises(F.FamilyError, match="sizes.csv"):
        F.load(str(d))
