"""企业零件库 · 气管插管生成器（docs/细则-企业零件库-气管插管.md）。只用虚构演示表；要 FreeCAD。"""

import math
import os
import shutil

import pytest

from fcutil import close_all, new_doc

pytestmark = pytest.mark.gui
DEMO = os.path.join(os.path.dirname(__file__), "data", "enterprise_demo")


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
    from wenquest import families as F

    return F.families()[0][0]


def _section_radii(shape, c, t):
    rs = [(p - c).Length for w in shape.slice(t, t.dot(c)) for p in w.discretize(90)]
    return min(rs), max(rs)


def _frame(meta, s):
    from FreeCAD import Vector as V

    R = meta["bend_R"]
    th = s / R
    return V(R * math.sin(th), R - R * math.cos(th), 0), V(math.cos(th), math.sin(th), 0)


@pytest.mark.parametrize("size", [4.0, 8.0])
def test_cuffed_sizes_valid_and_match_table(lib, size):
    from wenquest import families as F

    parts, meta = F.build(lib, size, "cuffed", use_cache=False)
    assert set(parts) == {"Tube", "Cuff", "Connector", "InflationLine", "PilotBalloon", "Valve"}
    assert meta["check"]["ok"], meta["check"]
    row = lib.row(size)
    s_mid = (meta["cuff_end"] + meta["d_exit"]) / 2  # 套囊和出线孔之间的管身
    lo, hi = _section_radii(parts["Tube"], *_frame(meta, s_mid))
    assert abs(2 * lo - row["id_mm"]) < 0.02 and abs(2 * hi - row["od_mm"]) < 0.02
    lo, hi = _section_radii(parts["Cuff"], *_frame(meta, (meta["cuff_start"] + meta["cuff_end"]) / 2))
    assert abs(2 * hi - row["cuff_d_mm"]) < 0.3
    assert meta["cuff_start"] < row["cuff_hole_from_tip_mm"] < meta["cuff_end"] <= row["cuff_end_max_from_tip_mm"]
    assert abs(meta["eye_area"] / meta["lumen_area"] - 0.85) < 1e-9  # 演示表 eye_area_ratio


def test_eye_die_rule_and_uncuffed(lib):
    from wenquest import families as F

    parts, meta = F.build(lib, 9.0, "uncuffed", use_cache=False)
    assert set(parts) == {"Tube", "Connector"} and meta["check"]["ok"]
    assert meta["eye_die_id"] == 8.0  # 演示表：9 号用 8 号的墨菲孔模具
    assert meta["eye_area"] / meta["lumen_area"] < 0.85


def test_connector_iso5356_taper(lib):
    from wenquest import families as F
    from wenquest.families import ett

    parts, meta = F.build(lib, 4.0, "uncuffed", use_cache=False)
    con = parts["Connector"]
    cone = [f for f in con.Faces if f.Surface.__class__.__name__ == "Cone" and f.Surface.Radius > 7]
    assert cone, "机器端锥面"
    half = math.degrees(cone[0].Surface.SemiAngle)
    assert abs(math.tan(math.radians(abs(half))) * 2 - ett.ISO5356_TAPER) < 1e-6  # 1:40（直径）


def test_insert_and_cache(lib):
    from wenquest import families as F

    doc = new_doc()
    grp = F.insert(doc, lib, 4.0, "cuffed")
    assert grp.TypeId == "App::Part" and len(grp.Group) == 6
    assert grp.WQStandardPart.startswith("演示气管插管") and "带囊" in grp.WQStandardPart
    assert all(getattr(o, "WQAppearance", "") for o in grp.Group)
    _p, meta = F.build(lib, 4.0, "cuffed")
    assert meta["from_cache"] and meta["check"]["ok"]
