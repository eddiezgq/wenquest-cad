"""细则-对标SW-29：平缝机全流程，真点界面从头走一遍（第 1、2 步：零件、装配）。

尺寸和 test_walk_ls_gui.py 同一套（《机械设计》33.11、《缝纫机设计与制造》），那边是程序调接口做的，这边每一步点按钮、
点鼠标、填输入框；做出来的体积两边要一样。步数记在 walkui.LOG。"""

import math
import os

import pytest

import walkui as U
from fcutil import close_all, new_doc, pump
from test_walk_ls_gui import (CHAMFER, CHAMFER_STEP, CR, FILLET, FLAT, HB, ROD_AREA_UNION, ROD_L, ROD_T, SEGS, _circle_at,
                              _edges)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    import FreeCADGui as Gui

    if Gui.ActiveDocument and Gui.ActiveDocument.getInEdit():
        Gui.ActiveDocument.resetEdit()
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    close_all()
    print(U.LOG.table(), flush=True)


def _face(shape, pred):
    return next("Face%d" % (i + 1) for i, f in enumerate(shape.Faces) if pred(f))


def _plane_face(shape, axis, at):
    """法向沿 axis（+ / −）、位置在 at 的平面。"""
    def ok(f):
        if f.Surface.TypeId != "Part::GeomPlane":
            return False
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        return (n - axis).Length < 1e-6 and abs(f.CenterOfMass.dot(axis) - at) < 1e-6
    return _face(shape, ok)


def ui_rod(doc):
    """针杆连杆 N-02。"""
    from FreeCAD import Vector as V

    U.LOG.part("零件 针杆连杆 N-02")
    s = U.Sketch("XY")
    s.view(0, -27, 110)
    s.draw("Sketcher_CreatePolyline", [(-9, 4), (8, 4), (5, -50), (-6, -50), (-9, 4)])
    s.relate("Sketcher_ConstrainSymmetric", ("v", 0, 1), ("v", 0, 2), "RootPoint")
    s.dim("14", ("e", 0), put=(3, 10))
    s.dim("8", ("e", 2), put=(12, -60))
    s.dim(ROD_L, ("v", 0, 2), ("v", 2, 1), put=(20, -25))
    s.dim("4", ("v", 2, 1), "O", put=(2.2, -68))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", ROD_T)
    U.ok()
    s = U.Sketch("XY")
    s.view(0, -27, 110)
    s.draw("Sketcher_CreateCircle", [(0, 0), (9, 3)])
    s.draw("Sketcher_CreateCircle", [(0, -50), (6, -53)])
    s.dim("16", ("e", 0, 0.12), put=(20, 12))
    s.dim("11", ("e", 1, 0.9), put=(20, -65))
    s.dim(ROD_L, "O", ("v", 1, 3), put=(-20, -25))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", ROD_T)
    U.ok()
    for y, d in ((0, 6.6), (-ROD_L, 4.8)):
        tip = doc.getObject("Body").Tip
        s = U.Sketch(face=(tip, _plane_face(tip.Shape, V(0, 0, 1), ROD_T)))
        s.view(0, -27, 110)
        s.draw("Sketcher_CreateCircle", [(0, y if not y else -50), (3, y + 1 if not y else -49)])
        s.dim(d, ("e", 0, 0.1), put=(20, 12))
        if y:
            s.dim(ROD_L, "O", ("v", 0, 3), put=(-20, -25))
        s.done()
        assert s.free[2], s.free
        U.button("features", "PartDesign_Hole")
        U.choose("DepthType", "Through all|完全贯穿|通孔|贯穿")
        U.fill("Diameter", d)
        U.ok()
    return doc.getObject("Body")


def test_ui_rod():
    doc = new_doc("N02ui")
    body = ui_rod(doc)
    want = (ROD_AREA_UNION - math.pi * 3.3 ** 2 - math.pi * 2.4 ** 2) * ROD_T
    assert abs(body.Shape.Volume - want) < 0.01, (body.Shape.Volume, want)


def ui_shaft(doc):
    """上轴 LS-101。"""
    from FreeCAD import Vector as V

    U.LOG.part("零件 上轴 LS-101")
    U.button("features", "WQ_ShaftWizard")
    pump(1.0)
    t = U.visible(U.W().QTableWidget, "ShaftWizardTable")[0]
    for _k in range(len(SEGS) - t.columnCount()):       # 表头上点右键 → 加一段
        t.actions()[0].trigger()
        U.LOG.add("鼠标", 2)
        pump(0.3)
    for i, (d, L) in enumerate(SEGS):
        U._type(t.cellWidget(0, i), L)
        U._type(t.cellWidget(1, i), d)
    U.shot("wizard")
    U.ok()
    pump(0.5)
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    print("SHAFT", body.Shape.BoundBox, [(o.Name, o.TypeId) for o in body.Group], flush=True)
    z = [sum(q[1] for q in SEGS[:i]) for i in range(len(SEGS) + 1)]
    for cmd, name, size, pred in (
            ("PartDesign_Fillet", "filletRadius", FILLET,
             lambda e: _circle_at(e, z[2], 6) or _circle_at(e, z[3], 6) or _circle_at(e, z[1], 5) or _circle_at(e, z[4], 5)),
            ("PartDesign_Chamfer", "chamferSize", CHAMFER, lambda e: _circle_at(e, 0, 5) or _circle_at(e, z[5], 5)),
            ("PartDesign_Chamfer", "chamferSize", CHAMFER_STEP, lambda e: _circle_at(e, z[1], 6) or _circle_at(e, z[4], 6))):
        tip = body.Tip
        U.pick(tip, *_edges(tip.Shape, pred))
        U.button("features", cmd)
        if os.environ.get("WQ_UI_DEBUG"):
            U.dump()
        U.fill(name, size)
        U.ok()
    # 两处平面：侧视（XZ）草图画矩形，两侧对称切通
    s = U.Sketch("XZ")
    for x0, x1 in ((2, 20), (270, 290)):
        n = len(s.sk.Geometry)
        s.view((x0 + x1) / 2, 6, 40)
        s.draw("Sketcher_CreateRectangle", [(x0 + 1, 5.5), (x1 + 1, 8)])
        s.dim(x1 - x0, ("e", n), put=((x0 + x1) / 2 + 3, 12))
        s.dim("2", ("e", n + 1), put=(x1 + 6, 6))
        if x0 > 10:
            s.view(140, 0, 190)
        s.dim(5 - FLAT, "O", ("v", n, 1), put=(-8 if x0 > 10 else x0 - 6, 2))
        s.dim(x0, "O", ("v", n, 1), put=(x0 / 2 + 0.3, -12))
    U.shot("flat_sketch")
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pocket")
    U.choose("sidesMode", "Symmetric|对称")
    U.choose("changeMode", "Through all|完全贯穿|贯穿|通过全部")
    U.shot("flat_pocket")
    U.ok()
    return body


def test_ui_shaft():
    doc = new_doc("LS101ui")
    a = ui_shaft(doc).Shape
    from test_walk_ls_gui import make_upper_shaft

    b = make_upper_shaft(new_doc("LS101api")).Shape
    assert a.isValid() and abs(a.Volume - b.Volume) < 0.01, (a.Volume, b.Volume)


def _circle(s, d, x=0, y=0, k=0, far=30):
    """画圆、标直径；圆心在原点就点原点。"""
    n = len(s.sk.Geometry)
    s.draw("Sketcher_CreateCircle", [(x, y), (x + d * 0.4, y + d * 0.17)])
    s.dim(d, ("e", n, 0.12 + k), put=(far, far * 0.6))
    return n


def ui_crank(doc):
    """曲柄盘。YZ 草图：草图 x = 世界 y，草图 y = 世界 z，法向 +x。"""
    from FreeCAD import Vector as V

    c = CR
    U.LOG.part("零件 曲柄盘 LS-102")
    s = U.Sketch("YZ")
    s.view(0, 0, 90)
    _circle(s, 2 * c["r"], far=35)
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", c["t"])
    U.ok()
    # 平衡块：两段半圆弧 + 两条线
    s = U.Sketch("YZ")
    s.view(0, 0, 90)
    a, b = c["cw_in"], c["cw_out"]
    s.draw("Sketcher_CreateArc", [(0, 0), (0, b), (0, -b)])
    s.draw("Sketcher_CreateArc", [(0, 0), (0, a), (0, -a)])
    s.draw("Sketcher_CreateLine", [s.at(("v", 0, 1)), s.at(("v", 1, 1))])
    s.draw("Sketcher_CreateLine", [s.at(("v", 0, 2)), s.at(("v", 1, 2))])
    s.dim(b, ("e", 0, 0.35), put=(-38, 20))
    s.dim(a, ("e", 1, 0.35), put=(-5, 38))
    print("ARCS", s.sk.Geometry, [(q.Type, q.First, q.FirstPos, q.Second, q.SecondPos) for q in s.sk.Constraints], flush=True)
    s.done()
    print("FREE", s.free, flush=True)
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", c["t"])
    U.ok()
    body = doc.getObject("Body")
    # 曲柄销：画在盘的后面（x = 0，朝 −x）上，朝外拉伸
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, V(-1, 0, 0), 0)))
    print("BACK", s.pl, s.pl.Rotation.multVec(V(1, 0, 0)), s.pl.Rotation.multVec(V(0, 1, 0)), flush=True)
    ux = s.pl.Rotation.multVec(V(1, 0, 0))
    k = 1 if ux.y > 0.5 else -1 if ux.y < -0.5 else 0
    assert k, "后面草图的横轴不是世界 y"
    s.view(0, 0, 90)
    _circle(s, c["pin_d"], x=16 * k, y=0, far=35)
    s.dim(c["pin_r"], "O", ("v", 0, 3), put=(8 * k, -35))
    s.done()
    print("FREE", s.free, flush=True)
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", c["pin_l"])
    U.ok()
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, V(1, 0, 0), c["t"])))
    s.view(0, 0, 90)
    _circle(s, c["bore"], far=35)
    s.done()
    U.button("features", "PartDesign_Pocket")
    U.choose("changeMode", "Through all|完全贯穿|贯穿")
    U.ok()
    # M4 紧定螺钉孔：基准面离 XY 面 22（盘顶），画点，孔向导
    U.pick(next(f for f in body.Origin.OriginFeatures if f.Role == "XY_Plane"))
    U.button("features", "PartDesign_Plane")
    _dumped("plane")
    U.fill("attachmentOffsetZ", c["r"])
    U.ok()
    pl = body.Group[-1]
    print("DATUM", pl.Name, pl.TypeId, pl.Placement, flush=True)
    s = U.Sketch(face=(pl,))
    s.view(0, 0, 60)
    s.draw("Sketcher_CreatePoint", [(5, 0)])
    print("PT", s.sk.Geometry, [(q.Type, q.First, q.FirstPos, q.Second, q.SecondPos) for q in s.sk.Constraints], flush=True)
    s.dim(c["t"] / 2, "O", ("v", 0, 1), put=(2.5, -10))
    s.done()
    print("FREE", s.free, flush=True)
    U.button("features", "PartDesign_Hole")
    U.choose("ThreadType", "ISO metric regular|ISOMetricProfile|公制")
    _dumped("m4")
    U.choose("ThreadSize", r"^M4(x0\.7)?$")
    U.choose("HoleType", "Tap drill|Tapped|攻|底孔")
    _dumped("m4b")
    U.fill("Depth", c["r"] - c["bore"] / 2 + 1)
    U.ok()
    return body


def test_ui_crank():
    doc = new_doc("LS102ui")
    a = ui_crank(doc).Shape
    from test_walk_ls_gui import make_crank

    b = make_crank(new_doc("LS102api")).Shape
    print("CRANK", a.Volume, b.Volume, flush=True)
    # 体积比的是 OCC 的数值积分：盘和螺纹孔的交线两边各算一遍，差 2.5e-6（逐面比，半径、位置都一样）
    assert a.isValid() and abs(a.Volume - b.Volume) < 5e-6 * b.Volume, (a.Volume, b.Volume)
    key = [sorted((f.Surface.TypeId, round(getattr(f.Surface, "Radius", 0), 6), *(round(v, 3) for v in f.CenterOfMass)) for f in q.Faces)
           for q in (a, b)]
    assert len(key[0]) == len(key[1]) and all(p[0] == q[0] and all(abs(x - y) < 2e-3 for x, y in zip(p[1:], q[1:]))
                                              for p, q in zip(*key)), key


def _dumped(name):
    if os.environ.get("WQ_UI_DEBUG"):
        print("PANEL", name, flush=True)
        U.dump()
        U.shot(name)


def ui_housing(doc):
    """机壳前轴承座局部 F-01。"""
    from FreeCAD import Vector as V

    h = HB
    Z = V(0, 0, 1)
    U.LOG.part("零件 前轴承座 F-01")
    s = U.Sketch("XY")
    s.view(0, 0, 90)
    s.draw("Sketcher_CreateRectangle_Center", [(0, 0), (33, 22)])
    s.dim(h["bx"], ("e", 0, 0.3), put=(5, 35))
    s.dim(h["by"], ("e", 1, 0.3), put=(45, 5))
    s.done()
    print("BASE", s.free, s.sk.Geometry, flush=True)
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", h["bt"])
    U.ok()
    body = doc.getObject("Body")
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, Z, h["bt"])))
    s.view(0, 0, 90)
    _circle(s, h["boss_d"], far=40)
    s.done()
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", h["boss_h"])
    U.ok()
    tip = body.Tip
    U.pick(tip, _face(tip.Shape, lambda f: f.Surface.TypeId == "Part::GeomCylinder"))
    U.button("features", "PartDesign_Draft")
    U.fill("draftAngle", h["draft"])
    U.push("buttonPlane")
    U.pick(tip, _plane_face(tip.Shape, Z, h["bt"]))
    _dumped("draft")
    U.ok()
    print("DRAFT", body.Tip.TypeId, body.Shape.Volume, flush=True)
    top = next(f for f in body.Tip.Shape.Faces if f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.z - 28) < 1e-6)
    print("TOPR", math.sqrt(top.Area / math.pi), flush=True)
    # 两条筋
    s = U.Sketch("XZ")
    s.view(0, 15, 60)
    for k in (1, -1):
        n = len(s.sk.Geometry)
        s.draw("Sketcher_CreateLine", [(21 * k, 23), (34 * k, 11.5)])
        s.dim("21", "O", ("v", n, 1), put=(10 * k, 33 if k > 0 else 36))
        s.dim("33", "O", ("v", n, 2), put=(15 * k, -5 if k > 0 else -9))
        s.dim(h["bt"] + h["rib_h"], "O", ("v", n, 1), put=(40 * k, 12))
        s.dim(h["bt"], "O", ("v", n, 2), put=(45 * k, 5))
    s.done()
    print("FREE", s.free, flush=True)
    b = U.numbers(h["rib_t"])
    U.button("features", "WQ_Rib")
    pump(1)
    assert b["done"], b
    tip = body.Tip
    print("RIB", tip.Name, tip.TypeId, tip.Shape.Volume, flush=True)
    ed = ["Edge%d" % i for i, e in enumerate(tip.Shape.Edges, 1)
          if abs(e.BoundBox.ZMin - h["bt"]) < 1e-6 and abs(e.BoundBox.ZMax - h["bt"]) < 1e-6 and e.Curve.TypeId == "Part::GeomCircle"]
    U.pick(tip, *ed)
    U.button("features", "PartDesign_Fillet")
    U.fill("filletRadius", h["fil"])
    U.ok()
    for d, depth in ((h["bore"], h["bore_t"]), (h["thru"], None)):
        tip = body.Tip
        s = U.Sketch(face=(tip, _plane_face(tip.Shape, Z, h["bt"] + h["boss_h"] - (0 if depth else h["bore_t"]))))
        s.view(0, 0, 90)
        _circle(s, d, far=40)
        s.done()
        U.button("features", "PartDesign_Pocket")
        if depth:
            U.fill("lengthEdit", depth)
        else:
            U.choose("changeMode", "Through all|完全贯穿|贯穿")
        U.ok()
    # 四个 M5 柱头孔：做一个，线性阵列两个方向
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, Z, h["bt"])))
    s.view(0, 0, 90)
    s.draw("Sketcher_CreatePoint", [(-27, -17)])
    s.dim(h["bolt"][0], "O", ("v", 0, 1), put=(-10, -35))
    s.dim(h["bolt"][1], "O", ("v", 0, 1), put=(-42, -8))
    s.done()
    print("FREE", s.free, flush=True)
    U.button("features", "PartDesign_Hole")
    U.choose("ThreadType", "ISO metric regular|ISOMetricProfile|公制")
    U.choose("ThreadSize", r"^M5(x0\.8)?$")
    _dumped("m5")
    c = U.visible(U.W().QComboBox, "HoleCutType")[0]
    print("CUTS", [c.itemText(i) for i in range(c.count())], flush=True)
    U.choose("HoleCutType", "152\\.3.*70\\.1")
    U.choose("DepthType", "Through all|完全贯穿|贯穿")
    U.ok()
    U.pick(body.Tip)
    U.button("features", "PartDesign_LinearPattern")
    U.choose("comboMode", "Extent|总长|范围")
    U.fill("spinExtent", 2 * h["bolt"][0])
    U.check("enableCheckbox")
    _dumped("linear")
    U.choose("comboDirection", "Vertical sketch axis|竖直|垂直", nth=1)
    U.fill("spinExtent", 2 * h["bolt"][1], nth=1)
    U.fill("spinOccurrences", 2, nth=1)          # 第二个方向缺省是 1 个
    U.ok()
    print("LIN", body.Tip.TypeId, body.Shape.Volume, body.Shape.isValid(), flush=True)
    # 三个 M3 螺纹孔：做一个，圆周阵列
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, Z, h["bt"] + h["boss_h"])))
    s.view(0, 0, 90)
    s.draw("Sketcher_CreatePoint", [(0, 18)])
    s.dim(h["pcd"] / 2, "O", ("v", 0, 1), put=(-35, 8))
    s.done()
    print("FREE", s.free, flush=True)
    U.button("features", "PartDesign_Hole")
    U.choose("ThreadType", "ISO metric regular|ISOMetricProfile|公制")
    U.choose("ThreadSize", r"^M3(x0\.5)?$")
    U.choose("HoleType", "Tap drill|Tapped|攻|底孔")
    U.fill("Depth", 6)
    U.ok()
    U.pick(body.Tip)
    U.button("features", "PartDesign_PolarPattern")
    _dumped("polar")
    U.fill("spinOccurrences", 3)
    U.ok()
    return body


def test_ui_housing():
    doc = new_doc("F01ui")
    a = ui_housing(doc).Shape
    from test_walk_ls_gui import make_housing

    b = make_housing(new_doc("F01api")).Shape
    print("HOUSING", a.Volume, b.Volume, flush=True)
    assert a.isValid() and abs(a.Volume - b.Volume) < 0.01, (a.Volume, b.Volume)
