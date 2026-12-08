"""第十二轮（细则-对标SW-12）：管路的实体、检查、管段图、导出；真点命令区“管路”页。"""

import csv
import math
import os

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui

LIB = """kind,spec,od_mm,wall_mm,material,density_kg_m3,angle_deg,radius_mm,center_end_mm,thickness_mm,flange_od_mm,min_bend_radius_mm,min_straight_mm,note
pipe,T60,60.3,3.2,钢,7850,,,,,,,,测试数
elbow,T60,,,,,90,76.2,,,,,,测试数
tee,T60,,,,,,,64.0,,,,,测试数
flange,T60,,,,,,,,20.0,165,,,测试数
tube,T12,12.0,1.0,钢,7850,,,,,,24.0,30.0,测试数
"""


@pytest.fixture(autouse=True)
def _clean():
    from wenquest import pipinggui

    close_all()
    seen = {"warn": [], "info": []}
    old = dict(pipinggui.ASK)
    pipinggui.ASK.update(warn=seen["warn"].append, info=seen["info"].append)
    yield seen
    pipinggui.ASK.update(old)
    try:
        from wenquest import ribbon

        r = ribbon.ribbon()
        if r.page("features") is not None:
            r.select("features")
    except Exception:
        pass
    close_all()


def _lib(doc):
    from wenquest import pipinggui

    o = pipinggui.library_obj(doc, create=True)
    o.Text = LIB
    return o


def ring(D, d):
    return math.pi / 4 * (D * D - d * d)


def test_hard_pipe_solids_match_hand_calc():
    from wenquest import pipinggui as G

    doc = new_doc("Hard")
    _lib(doc)
    r = G.make_route(doc, [(0, 0, 0), (1000, 0, 0), (1000, 600, 0)])
    o = G.make_piping(doc, [r], "T60", "Hard", (True, False))
    res = G.result(o)
    assert res["errors"] == []
    assert [round(p["length"], 9) for p in res["pipes"]] == [1000 - 76.2 - 20, 600 - 76.2]
    kinds = res["kinds"]
    sols = o.Shape.Solids
    A = ring(60.3, 53.9)
    for k, s in zip(kinds, sols):
        if k == "pipe":
            assert any(abs(s.Volume - A * p["length"]) / (A * p["length"]) < 1e-6 for p in res["pipes"])
        if k == "elbow":
            assert abs(s.Volume - A * 76.2 * math.pi / 2) / (A * 76.2 * math.pi / 2) < 1e-3
        if k == "flange":
            assert abs(s.Volume - ring(165, 53.9) * 20) < 1e-6
    assert sorted(kinds) == ["elbow", "flange", "pipe", "pipe"]
    vol = math.pi / 4 * 53.9 ** 2 * (sum(p["length"] for p in res["pipes"]) + 76.2 * math.pi / 2)
    assert abs(res["volume"] - vol) < 1e-6


def test_tee_solid_and_clash():
    import FreeCAD
    import Part

    from wenquest import pipinggui as G

    doc = new_doc("Tee")
    _lib(doc)
    r1 = G.make_route(doc, [(0, 0, 0), (800, 0, 0)])
    r2 = G.make_route(doc, [(400, 0, 0), (400, 300, 0)])
    o = G.make_piping(doc, [r1, r2], "T60", "Hard")
    res = G.result(o)
    assert res["errors"] == [] and "tee" in res["kinds"]
    assert sorted(round(p["length"], 9) for p in res["pipes"]) == [236.0, 336.0, 336.0]
    tee = o.Shape.Solids[res["kinds"].index("tee")]
    assert tee.isValid() and tee.Volume > 0
    blk = doc.addObject("Part::Feature", "Support")
    blk.Shape = Part.makeBox(40, 100, 100, FreeCAD.Vector(150, -50, -50))
    doc.recompute()
    out = G.check(o)
    assert any(lab == "Support" for _k, lab, _v in out["clash"])


def test_tube_solid_ybc_and_checks():
    from wenquest import pipinggui as G

    doc = new_doc("Tube")
    _lib(doc)
    r = G.make_route(doc, [(0, 0, 0), (300, 0, 0), (300, 200, 0), (300, 200, 150)])
    o = G.make_piping(doc, [r], "T12", "Tube")
    res = G.result(o)
    R = 24.0
    cl = (300 - R) + (200 - 2 * R) + (150 - R) + 2 * R * math.pi / 2
    assert abs(res["centerline"] - cl) < 1e-9
    assert [round(c, 9) for _y, _b, c in res["ybc"]] == [90.0, 90.0]
    s = o.Shape.Solids[0]
    assert abs(s.Volume - ring(12, 10) * cl) / (ring(12, 10) * cl) < 1e-3
    out = G.check(o)
    assert {c[4] for c in out["checks"]} == {"pass"}
    # 中间直段缩到不够夹持：判不够
    r.Points = [FreeCAD_V(p) for p in [(0, 0, 0), (300, 0, 0), (300, 2 * R + 30 - 0.01, 0),
                                       (300, 2 * R + 30 - 0.01, 150)]]
    doc.recompute()
    assert [c[4] for c in G.check(o)["checks"] if c[0] == "straight"] == ["pass", "fail", "pass"]


def FreeCAD_V(p):
    import FreeCAD

    return FreeCAD.Vector(*p)


def test_spool_page_and_export(tmp_path):
    from wenquest import pipinggui as G

    doc = new_doc("Spool")
    _lib(doc)
    r = G.make_route(doc, [(0, 0, 0), (1000, 0, 0), (1000, 600, 0)])
    o = G.make_piping(doc, [r], "T60", "Hard")
    page, view, sym = G.spool_page(o)
    pump(0.5)
    assert view.Source == [o] and "923.8" in sym.Symbol and "弯头 T60 90°" in sym.Symbol
    p1, p2 = G.export_csv(o, str(tmp_path))
    rows = list(csv.DictReader(open(p1, encoding="utf-8-sig")))
    assert [float(x["length_mm"]) for x in rows] == [923.8, 523.8]
    assert list(csv.DictReader(open(p2, encoding="utf-8-sig")))[0]["count"] == "1"
    rt = G.make_route(doc, [(0, 0, 0), (300, 0, 0), (300, 200, 0)])
    t = G.make_piping(doc, [rt], "T12", "Tube")
    (y,) = G.export_csv(t, str(tmp_path))
    rows = list(csv.DictReader(open(y, encoding="utf-8-sig")))
    assert rows[0]["bend"] == "1" and abs(float(rows[0]["Y_mm"]) - 276.0) < 1e-3 and rows[-1]["bend"] == "end"


def test_missing_data_reported():
    from wenquest import pipinggui as G

    doc = new_doc("Missing")
    _lib(doc)
    r = G.make_route(doc, [(0, 0, 0), (500, 0, 0), (500 + 250, 250 * math.sqrt(3), 0)])  # 60° 没有弯头
    o = G.make_piping(doc, [r], "T60", "Hard")
    assert any("60.000°" in e[0] for e in G.result(o)["errors"])
    o2 = G.make_piping(doc, [r], "NOPE", "Hard")
    assert G.result(o2)["errors"] and o2.Shape.isNull()


def _QtTest():
    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    return QtTest


def _click(cmd):
    from PySide import QtCore, QtGui

    from wenquest import ribbon

    r = ribbon.ribbon()
    r.poll()
    pump(0.3)
    r.select("piping")
    pump(0.2)
    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    btns = [b for b in r.page("piping").findChildren(W.QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    assert btns and btns[0].isVisible(), cmd
    _QtTest().QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.3)


def test_piping_page_with_real_mouse(tmp_path, _clean):
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import layout, pipinggui as G, ribbon

    doc = new_doc("PipeMouse")
    r = ribbon.ribbon()
    r.poll()
    assert "piping" in r.pages
    for c in layout.commands(layout.PIPING):
        assert ribbon.available(c), c
    lib = tmp_path / "lib.csv"
    lib.write_text(LIB, encoding="utf-8")
    G.ASK["open"] = lambda *a, **k: str(lib)
    _click("WQ_PipeLibrary")
    assert G.library_obj(doc) is not None
    G.make_route(doc, [(0, 0, 0), (1000, 0, 0), (1000, 600, 0)])
    Gui.Selection.clearSelection()
    G.ASK["choice"] = lambda *a, **k: "T60"
    _click("WQ_PipeHard")
    ps = G.pipings_of(doc)
    assert len(ps) == 1 and ps[0].Mode == "Hard" and len(ps[0].Shape.Solids) == 3
    _click("WQ_PipeCheck")
    assert any("干涉" in t or "Clash" in t for t in _clean["info"] + _clean["warn"])
    G.ASK["folder"] = lambda *a, **k: str(tmp_path)
    _click("WQ_PipeExport")
    assert os.path.exists(tmp_path / "pipe_cutlist.csv")
    _click("WQ_PipeDrawing")
    assert any(o.TypeId == "TechDraw::DrawViewPart" and o.Source == [ps[0]] for o in doc.Objects)
    assert FreeCAD.ActiveDocument is doc
