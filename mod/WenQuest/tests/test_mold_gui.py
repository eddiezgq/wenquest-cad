"""第十三轮（细则-对标SW-13）：模具。缩放、分型线、关闭曲面、型芯 / 型腔、侧抽和手算对照；真点命令区“模具”页。"""

import csv
import math
import os

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    from wenquest import mold

    close_all()
    seen = {"warn": [], "info": []}
    old = dict(mold.ASK)
    mold.ASK.update(warn=seen["warn"].append, info=seen["info"].append)
    yield seen
    mold.ASK.update(old)
    try:
        from wenquest import ribbon

        r = ribbon.ribbon()
        if r.page("features") is not None:
            r.select("features")
    except Exception:
        pass
    close_all()


def feat(doc, name, shape):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    doc.recompute()
    return o


def bowl_shape():
    import FreeCAD
    import Part

    H, R0 = 60.0, 30.0
    R1 = R0 + H * math.tan(math.radians(3))
    return Part.makeCone(R0, R1, H).cut(Part.makeCone(R0 - 3, R1 - 3, H - 3, FreeCAD.Vector(0, 0, 3))), R1


def test_scale_volume_and_axes():
    import Part

    from wenquest import mold

    doc = new_doc("Scale")
    b = feat(doc, "Blk", Part.makeBox(100, 60, 20))
    s = mold.make_scale(doc, b, 0.5)
    assert abs(s.Shape.Volume - 120000 * 1.005 ** 3) < 1e-6
    assert abs(s.Shape.BoundBox.XLength - 100.5) < 1e-9
    s.ShrinkX, s.ShrinkZ = 1.0, 2.0
    doc.recompute()
    assert abs(s.Shape.Volume - 120000 * 1.01 * 1.005 * 1.02) < 1e-6
    bb = s.Shape.BoundBox
    assert abs(bb.XLength - 101) < 1e-9 and abs(bb.YLength - 60.3) < 1e-9 and abs(bb.ZLength - 20.4) < 1e-9
    assert abs(b.Shape.Volume - 120000) < 1e-9  # 原零件不动


def test_parting_line_bowl_sphere_and_straddle():
    import FreeCAD
    import Part

    from wenquest import mold

    bowl, R1 = bowl_shape()
    pr = mold.parting(bowl, (0, 0, 1))
    assert pr["errors"] == [] and abs(pr["parting"].Length - 2 * math.pi * R1) < 1e-6 and abs(pr["height"] - 60) < 1e-9
    pr = mold.parting(Part.makeSphere(30), (0, 0, 1))
    assert pr["errors"] == [] and abs(pr["parting"].Length - 2 * math.pi * 30) < 1e-6 and abs(pr["height"]) < 1e-9
    # 一个斜着放的圆环：轮廓线不在一个平面上 → 报出跨立面
    tor = Part.makeTorus(30, 8)
    tor.rotate(FreeCAD.Vector(), FreeCAD.Vector(1, 0, 0), 30)
    tor = tor.fuse(Part.makeBox(1, 1, 1, FreeCAD.Vector(100, 100, 100)))
    pr = mold.parting(tor, (0, 0, 1))
    assert pr["straddle"] and any("跨立面" in e[0] or "Straddle" in e[0] for e in pr["errors"])


def test_shutoff_hole_area():
    import FreeCAD
    import Part

    from wenquest import mold

    plate = Part.makeBox(100, 60, 10).cut(Part.makeCylinder(10, 10, FreeCAD.Vector(30, 30, 0)))
    pr = mold.parting(plate, (0, 0, 1))
    fs = mold.shutoff_faces(pr["openings"])
    assert len(fs) == 1 and abs(fs[0].Area - math.pi * 100) < 1e-6
    two = plate.cut(Part.makeCylinder(5, 10, FreeCAD.Vector(70, 30, 0)))
    fs = mold.shutoff_faces(mold.parting(two, (0, 0, 1))["openings"])
    assert sorted(round(f.Area, 6) for f in fs) == sorted([round(math.pi * 25, 6), round(math.pi * 100, 6)])


def test_core_cavity_box_hand_numbers_and_conservation():
    import Part

    from wenquest import mold

    doc = new_doc("CoreCav")
    p = feat(doc, "Part", Part.makeBox(60, 40, 20))
    m = mold.make_mold(doc, p, (0, 0, 1), 20.0)
    assert abs(m.CoreShape.Volume - 100 * 80 * 20) < 1e-6
    assert abs(m.CavityShape.Volume - (100 * 80 * 40 - 48000)) < 1e-6
    assert m.CoreShape.common(m.CavityShape).Volume < 1e-6
    # 贴合面积：型芯只碰零件底面 60 × 40，型腔碰其余
    pb = [f for f in p.Shape.Faces if abs(f.CenterOfMass.z) < 1e-9][0]  # 零件底面
    core_touch = sum(f.common(pb).Area for f in m.CoreShape.Faces)
    cav_touch = sum(f.common(g).Area for f in m.CavityShape.Faces for g in p.Shape.Faces if g is not pb)
    assert abs(cav_touch - (p.Shape.Area - 2400)) < 1e-6
    assert abs(core_touch - 2400) < 1e-6
    m.Margin = 10.0
    doc.recompute()
    assert abs(m.CoreShape.Volume - 80 * 60 * 10) < 1e-6


@pytest.mark.parametrize("which", ["bowl", "plate"])
def test_core_cavity_conservation(which):
    import FreeCAD
    import Part

    from wenquest import mold

    doc = new_doc("Cons")
    shape = bowl_shape()[0] if which == "bowl" else \
        Part.makeBox(100, 60, 10).cut(Part.makeCylinder(10, 10, FreeCAD.Vector(30, 30, 0)))
    p = feat(doc, "Part", shape)
    m = mold.make_mold(doc, p, (0, 0, 1), 15.0)
    blk = mold.block_for(shape, FreeCAD.Vector(0, 0, 1), 15.0)
    tot = m.CoreShape.Volume + m.CavityShape.Volume + shape.Volume
    assert abs(tot - blk.Volume) / blk.Volume < 1e-6
    assert m.CoreShape.common(m.CavityShape).Volume < 1e-6
    assert m.CoreShape.common(shape).Volume < 1e-6 and m.CavityShape.common(shape).Volume < 1e-6


def test_side_core_volume_and_list(tmp_path):
    import FreeCAD
    import Part

    from wenquest import mold

    doc = new_doc("Side")
    part = Part.makeBox(60, 40, 20).cut(Part.makeCylinder(5, 15, FreeCAD.Vector(60, 20, 10), FreeCAD.Vector(-1, 0, 0)))
    p = feat(doc, "Part", part)
    m = mold.make_mold(doc, p, (0, 0, 1), 20.0)
    cav0 = m.CavityShape.Volume
    sq = Part.Face(Part.makePolygon([FreeCAD.Vector(80, 10, 0), FreeCAD.Vector(80, 30, 0), FreeCAD.Vector(80, 30, 20),
                                     FreeCAD.Vector(80, 10, 20), FreeCAD.Vector(80, 10, 0)]))
    sk = feat(doc, "SideSketch", sq)
    sc = mold.make_side_core(doc, m, sk, (-1, 0, 0), 35.0)
    want = 20 * 20 * 20 + math.pi * 25 * 15
    assert abs(sc.Shape.Volume - want) < 1e-6
    assert abs(m.CavityShape.Volume - (cav0 - want)) < 1e-6
    rows = mold.mold_list(m)
    assert len(rows) == 3 and abs(rows[2][4] - want) < 1e-6
    f = mold.export_csv(m, str(tmp_path))
    assert len(list(csv.DictReader(open(f, encoding="utf-8-sig")))) == 3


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
    r.select("mold")
    pump(0.2)
    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    btns = [b for b in r.page("mold").findChildren(W.QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    assert btns and btns[0].isVisible(), cmd
    _QtTest().QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.3)


def test_mold_page_with_real_mouse(tmp_path, _clean):
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import layout, mold, ribbon

    doc = new_doc("MoldMouse")
    p = feat(doc, "Part", Part.makeBox(100, 60, 10).cut(Part.makeCylinder(10, 10, FreeCAD.Vector(30, 30, 0))))
    r = ribbon.ribbon()
    r.poll()
    assert "mold" in r.pages
    for c in layout.commands(layout.MOLD):
        assert ribbon.available(c), c
    mold.ASK["number"] = lambda *a, **k: 0.5
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(p)
    _click("WQ_MoldScale")
    sc = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQMoldScale"][0]
    assert abs(sc.Shape.Volume - p.Shape.Volume * 1.005 ** 3) < 1e-6
    mold.ASK["choice"] = lambda *a, **k: "+Z"
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sc)
    _click("WQ_PartingLine")
    assert any("分型线" in t or "Parting" in t for t in _clean["info"])
    _click("WQ_ShutOff")
    so = [o for o in doc.Objects if o.Name.startswith("ShutOff")][0]
    assert len(so.Shape.Faces) == 1 and abs(so.Shape.Faces[0].Area - math.pi * (10 * 1.005) ** 2) < 1e-6
    mold.ASK["number"] = lambda *a, **k: 20.0
    _click("WQ_CoreCavity")
    m = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQMold"][0]
    blk = mold.block_for(sc.Shape, FreeCAD.Vector(0, 0, 1), 20.0)
    assert abs(m.CoreShape.Volume + m.CavityShape.Volume + sc.Shape.Volume - blk.Volume) / blk.Volume < 1e-6
    assert any(o.Name.startswith("Mold_cavity") for o in doc.Objects)
    mold.ASK["folder"] = lambda *a, **k: str(tmp_path)
    Gui.Selection.clearSelection()
    _click("WQ_MoldList")
    assert os.path.exists(tmp_path / "mold_list.csv")
