"""企业零件库读表与查列（docs/细则-企业零件库-气管插管.md）：不要 FreeCAD。数据是虚构演示表。"""

import os

import pytest
import yaml

from wenquest import families as F

DEMO = os.path.join(os.path.dirname(__file__), "data", "enterprise_demo")


@pytest.fixture(autouse=True)
def _chinese(monkeypatch):
    """报错跟着界面语言走，这里按中文核对；英文的在 test_english_messages.py"""
    monkeypatch.setattr("wenquest.i18n._forced", "zh")


def _meta():
    with open(os.path.join(DEMO, "DEMO-ETT", "family.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def _csv():
    with open(os.path.join(DEMO, "DEMO-ETT", "sizes.csv"), encoding="utf-8") as f:
        return f.read()


def test_demo_family_loads():
    fams = F.families(DEMO)
    assert len(fams) == 1 and fams[0][2] is None
    fam = fams[0][0]
    assert fam.sizes() == ["4", "8", "9"]
    assert fam.variants() == ["cuffed", "uncuffed"]
    assert fam.row(8)["cuff_d_mm"] == 25
    assert "虚构" in fam.name


def test_missing_column_is_refused():
    text = _csv().replace(",cuff_vol_ml", "").replace(",3,25,", ",25,").replace(",12,48,", ",48,").replace(",14,50,", ",50,")
    with pytest.raises(F.FamilyError, match="cuff_vol_ml"):
        F.parse(DEMO, _meta(), text)


def test_empty_cell_is_not_guessed():
    text = _csv().replace("8.0,8.0,10.8,320,25", "8.0,8.0,10.8,320,")
    with pytest.raises(F.FamilyError, match="第 3 行的 cuff_d_mm"):
        F.parse(DEMO, _meta(), text)


def test_missing_param_is_refused():
    meta = _meta()
    del meta["params"]["connector"]["cone_len_mm"]
    with pytest.raises(F.FamilyError, match="cone_len_mm"):
        F.parse(DEMO, meta, _csv())
    meta = _meta()
    del meta["params"]["bevel_deg"]
    with pytest.raises(F.FamilyError, match="bevel_deg"):
        F.parse(DEMO, meta, _csv())


def test_inconsistent_rows_are_refused():
    with pytest.raises(F.FamilyError, match="内径 < 外径"):
        F.parse(DEMO, _meta(), _csv().replace("4.0,4.0,5.6", "4.0,6.0,5.6"))
    meta = _meta()
    meta["params"]["eye_die"] = [[9.0, 7.5]]
    with pytest.raises(F.FamilyError, match="7.5"):
        F.parse(DEMO, meta, _csv())
    meta = _meta()
    meta["params"]["line_length_mm"] = [[8.0, 150]]
    with pytest.raises(F.FamilyError, match="没有覆盖规格 9"):
        F.parse(DEMO, meta, _csv())


def test_broken_family_listed_with_reason(tmp_path):
    bad = tmp_path / "BAD"
    bad.mkdir()
    (bad / "family.yaml").write_text("name: {zh: 坏的}\n", encoding="utf-8")
    (bad / "sizes.csv").write_text("size\n1\n", encoding="utf-8")
    fams = F.families(str(tmp_path))
    assert fams[0][0] is None and "generator" in fams[0][2]


def test_no_library_folder_is_empty(tmp_path):
    assert F.families(str(tmp_path / "nope")) == []
