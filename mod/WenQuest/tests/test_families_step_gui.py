"""企业零件库 · STEP 系列插入（docs/细则-企业零件库-STEP零件.md）。只用虚构演示件；要 FreeCAD。"""

import os
import shutil

import pytest

from fcutil import close_all, new_doc

pytestmark = pytest.mark.gui
DEMO = os.path.join(os.path.dirname(__file__), "data", "enterprise_demo_step")


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


@pytest.fixture
def lib(tmp_path, monkeypatch):
    d = tmp_path / "lib"
    shutil.copytree(DEMO, d)
    monkeypatch.setenv("WQ_ENTERPRISE_LIB", str(d))
    monkeypatch.setattr("wenquest.i18n._forced", "zh")          # 下面按中文名挑零件
    from wenquest import families as F

    return F.families()[0][0]


def test_designed_press_fit_is_recorded_not_refused(lib):
    from wenquest import families as F

    parts, meta = F.build(lib, "cup_lid", "whole", use_cache=False)
    c = meta["check"]
    assert c["ok"] and not c["overlaps"]
    assert 5 < c["fits"]["Cup-Lid"]["mm3"] <= 40


def test_clash_is_refused(lib):
    from wenquest import families as F

    doc = new_doc()
    with pytest.raises(F.FamilyError, match="干涉|interference"):
        F.insert(doc, lib, "clash", "whole")
    assert not doc.findObjects("App::Part")


def test_mold_with_many_solids_inserts_and_caches(lib):
    from wenquest import families as F

    doc = new_doc()
    grp = F.insert(doc, lib, "演示模具", "whole")
    kids = [o for o in grp.Group if o.TypeId == "Part::Feature"]
    assert sorted(o.Name for o in kids) == ["Fixed", "Moving"]
    assert len(doc.getObject("Fixed").Shape.Solids) == 2
    assert grp.WQFamily == "DEMO-STEP"
    _parts, meta = F.build(lib, "mold", "whole")
    assert meta["from_cache"] and meta["check"]["ok"]


def test_product_gets_its_appearance(lib):
    from wenquest import families as F

    doc = new_doc()
    F.insert(doc, lib, "Demo cup", "whole")
    o = doc.getObject("Cup")
    assert o.WQAppearance == "plastic_glossy"


def test_dialog_lists_items(lib):
    from wenquest import stdparts as S

    typ = [t for t, _n in S.standards("enterprise") if t.endswith("DEMO-STEP")][0]
    assert "演示模具" in S.sizes(typ)
    assert S.lengths(typ, "演示模具") in (["整件"], ["Whole"])
