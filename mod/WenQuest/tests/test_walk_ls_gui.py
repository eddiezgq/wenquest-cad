"""平缝机全流程实战（docs/细则-平缝机全流程实战.md）：用问渠 CAD 的命令把平缝机 WQ-LS 的几个零件、上轴部件、工程图、分析、
加工、渲染一路做下来；每步存截图和产出文件（WQ_WALK_OUT，缺省临时目录），数值对书里的尺寸和手算。

尺寸出处：上轴 LS-101 ——《机械设计》33.11（wenquest textbook/mechdesign/ch33/code/_ls.py）的 SEGS：
Ø10×22（针杆曲柄座）、Ø12×10（前轴承位）、Ø16×215（轴身）、Ø12×10（后轴承位）、Ø10×40（带轮 / 手轮 / 电机转子），
台阶 Ø12 → Ø16 过渡圆角 R0.5；针杆连杆 N-02 ——《缝纫机设计与制造》虚拟样机 proto_lockstitch.py 的 needle_rod()：
中心距 55、厚 6、上端凸台 R8 孔 Ø6.6、下端凸台 R5.5 孔 Ø4.8、杆身 14 → 8 的梯形。
书里没写、本轮按国标补的工艺结构标“示意”：两端和 Ø10 → Ø12 台阶倒角 C0.5（GB/T 6403.4）、两处紧定螺钉平面深 0.5。"""

import math
import os
import tempfile

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui

OUT = os.environ.get("WQ_WALK_OUT") or os.path.join(tempfile.gettempdir(), "wq-walk-ls")
SEGS = [(10, 22), (12, 10), (16, 215), (12, 10), (10, 40)]   # (直径, 长度)，33.11
FILLET, CHAMFER, FLAT = 0.5, 0.5, 0.5


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
    except Exception:
        pass
    close_all()


def _shot(name, w=1200, h=700):
    import FreeCADGui as Gui

    os.makedirs(OUT, exist_ok=True)
    for o in Gui.ActiveDocument.Document.Objects:      # 草图、基准不进截图（界面里做完特征也会自动隐藏）
        if o.isDerivedFrom("Sketcher::SketchObject") or o.isDerivedFrom("Part::Datum"):
            o.ViewObject.Visibility = False
    v = Gui.ActiveDocument.ActiveView
    v.viewIsometric()
    v.fitAll()
    pump(0.3)
    v.saveImage(os.path.join(OUT, name + ".png"), w, h, "White")


def _save(doc, name):
    os.makedirs(OUT, exist_ok=True)
    doc.saveAs(os.path.join(OUT, name + ".FCStd"))


def _edges(shape, pred):
    return ["Edge%d" % i for i, e in enumerate(shape.Edges, 1) if pred(e)]


def _circle_at(e, x, r):
    c = e.Curve
    return (c.TypeId == "Part::GeomCircle" and abs(c.Radius - r) < 1e-6
            and abs(e.BoundBox.XMin - x) < 1e-6 and abs(e.BoundBox.XMax - x) < 1e-6)


def _chamfer_vol(R, c):
    """45° 倒角 c 去掉的体积（圆柱半径 R 的端面外缘）"""
    return math.pi * (R * R * c - (R ** 3 - (R - c) ** 3) / 3)


def _fillet_vol(r_small, rho):
    """台阶内角（小轴 r_small 与大端面）加圆角 rho 增加的体积（Pappus：截面积 ρ²(1 − π/4)，形心离轴 r_small + ρ(10 − 3π)/(12 − 3π)）"""
    A = rho * rho * (1 - math.pi / 4)
    xc = r_small + rho * (10 - 3 * math.pi) / (12 - 3 * math.pi)
    return 2 * math.pi * xc * A


def _flat_vol(R, depth, L):
    """圆柱上铣深 depth、长 L 的平面去掉的体积（弓形面积 × L）"""
    a = math.acos((R - depth) / R)
    return (R * R * (a - math.sin(a) * math.cos(a))) * L


def make_upper_shaft(doc):
    """上轴 LS-101：轴向导（问渠，装进实体）→ 台阶圆角 → 倒角 → 两处紧定螺钉平面。返回实体。"""
    from WizardShaft import ShaftFeature

    from wenquest import designlib

    sf = ShaftFeature.ShaftFeature(doc)          # 与界面里轴向导表格逐段填数同一入口
    for d, L in SEGS:
        sf.addSegment(L, d, 0)
    doc.recompute()
    body = designlib.into_body(doc)
    rev = body.Tip
    z = [0]
    for d, L in SEGS:
        z.append(z[-1] + L)
    # 台阶圆角 R0.5：Ø12 → Ø16 两处内角（轴向导的轴线是 x）
    fil = body.newObject("PartDesign::Fillet", "StepFillet")
    fil.Base = (rev, _edges(rev.Shape, lambda e: _circle_at(e, z[2], 6) or _circle_at(e, z[3], 6)))
    fil.Radius = FILLET
    doc.recompute()
    # 倒角 C0.5：两端外缘、Ø10 → Ø12 台阶外缘
    ch = body.newObject("PartDesign::Chamfer", "Chamfers")
    sh = fil.Shape
    ch.Base = (fil, _edges(sh, lambda e: _circle_at(e, 0, 5) or _circle_at(e, z[5], 5)
                           or _circle_at(e, z[1], 6) or _circle_at(e, z[4], 6)))
    ch.Size = CHAMFER
    doc.recompute()
    # 紧定螺钉平面（示意）：曲柄座 x 2..20、带轮座 x 270..290，深 0.5，在 +z 一侧
    import Part
    from FreeCAD import Placement, Rotation, Vector

    for nm, x0, x1 in (("FlatCrank", 2, 20), ("FlatPulley", 270, 290)):
        sk = body.newObject("Sketcher::SketchObject", "Sk" + nm)
        sk.AttachmentSupport = None
        sk.MapMode = "Deactivated"
        sk.Placement = Placement(Vector(0, 0, 5 - FLAT), Rotation())
        pts = [Vector(x0, -6, 0), Vector(x1, -6, 0), Vector(x1, 6, 0), Vector(x0, 6, 0)]
        for i in range(4):
            sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
        pk = body.newObject("PartDesign::Pocket", nm)
        pk.Profile = sk
        pk.Type = "ThroughAll"
        pk.Reversed = True                       # 往 +z（材料外侧）切
        doc.recompute()
    doc.recompute()
    return body


def test_s1_upper_shaft():
    """上轴 LS-101：体积对逐段手算（含圆角、倒角、平面的增减），全长 297，最大直径 16。"""
    doc = new_doc("LS101")
    body = make_upper_shaft(doc)
    for o in body.Group:
        assert o.isValid(), (o.Name, o.getStatusString())
    v0 = sum(math.pi / 4 * d * d * L for d, L in SEGS)
    assert abs(v0 - 50359.73) < 0.01                 # π/4 × 64120
    want = (v0 + 2 * _fillet_vol(6, FILLET) - 2 * _chamfer_vol(5, CHAMFER) - 2 * _chamfer_vol(6, CHAMFER)
            - _flat_vol(5, FLAT, 18) - _flat_vol(5, FLAT, 20))   # 曲柄座平面长 18、带轮座 20
    got = body.Shape.Volume
    assert abs(got - want) < 0.01, (got, want)
    bb = body.Shape.BoundBox
    assert abs(bb.XLength - 297) < 1e-6 and abs(bb.ZMax - 5 + FLAT) > 0   # 平面在 Ø10 段，最高点仍是 Ø16 轴身
    assert abs(bb.YLength - 16) < 1e-3
    _shot("s1_upper_shaft")
    _save(doc, "LS-101_upper_shaft")


def test_s1_shaft_wizard_button_puts_shaft_in_body():
    """卡点 1、2 的修复：特征页“设计库”下拉里点轴向导，FreeCAD 向导打开，生成的轴自动在实体里（能接着倒角）。"""
    import FreeCADGui as Gui

    from test_round15b_gui import _click
    from wenquest import designlib

    doc = new_doc("Wiz")
    _click("features", "WQ_ShaftWizard")
    pump(1.5)
    assert Gui.Control.activeDialog(), "轴向导没打开"
    objs = [o for o in doc.Objects if o.Name.startswith("RevolutionShaft")]
    assert objs, [o.Name for o in doc.Objects]
    assert not designlib.loose_shafts(doc)
    assert objs[0].getParentGeoFeatureGroup().TypeId == "PartDesign::Body"
    Gui.Control.closeDialog()
