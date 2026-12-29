"""第十九轮（细则-对标SW-19）：B 档 7 行——选择过滤器、移动 / 替换面、分割 / 移动复制实体、拖动改尺寸（真鼠标）、
齿轮 / 链轮 / 轴核数、凸轮 / 铰链 / 槽口配合、有限元静力 / 模态 / 热。数值和手算对照，新命令点命令区按钮。"""

import math
import os
import shutil

import pytest

from fcutil import close_all, new_doc, pump

from test_round15_gui import Pointer, _QtTest, _W
from test_round15b_gui import _click

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        from wenquest import instant3d, selfilter

        selfilter.set_filter(None)
        instant3d.set_on(False)
    except Exception:
        pass
    try:
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        if Gui.ActiveDocument is not None:
            Gui.ActiveDocument.resetEdit()
    except Exception:
        pass
    close_all()


def _box_body(doc, L=40, W=20, H=10):
    import PartDesign  # noqa: F401

    body = doc.addObject("PartDesign::Body", "Body")
    bx = body.newObject("PartDesign::AdditiveBox", "Box")
    bx.Length, bx.Width, bx.Height = L, W, H
    doc.recompute()
    return body, bx


def _face(obj, pred):
    return ["Face%d" % (i + 1) for i, f in enumerate(obj.Shape.Faces) if pred(f)][0]


def _top_view(fit=True):
    import FreeCADGui as Gui

    v = Gui.ActiveDocument.ActiveView
    v.setCameraType("Orthographic")
    v.viewIsometric()
    if fit:
        v.fitAll()
    pump(0.5)
    return v


# ---------------------------------------------------------------- 1.11
def test_selection_filter_faces_edges_from_ribbon():
    """命令区“选择过滤器 → 只选面”：真鼠标点方块的面能选上，点棱边选不上；“只选边”反过来；关掉恢复。"""
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import selfilter

    V = FreeCAD.Vector
    doc = new_doc("Filter")
    box = doc.addObject("Part::Box", "Box")
    box.Length = box.Width = box.Height = 20
    doc.recompute()
    _top_view()
    P = Pointer()
    face_pt = V(10, 10, 20)               # 顶面中心
    edge_pt = V(10, 0, 20)                # 前上棱中点

    def pick(p):
        Gui.Selection.clearSelection()
        pump(0.2)
        P.click(p.x, p.y, z=p.z)
        pump(0.3)
        return [x for s in Gui.Selection.getSelectionEx() for x in s.SubElementNames]

    assert any(x.startswith("Face") for x in pick(face_pt))
    assert any(x.startswith("Edge") for x in pick(edge_pt))
    _click("features", "WQ_FilterFaces")
    assert selfilter.current() == "Face"
    assert any(x.startswith("Face") for x in pick(face_pt))
    assert not any(x.startswith("Edge") for x in pick(edge_pt))
    _click("features", "WQ_FilterEdges")
    assert selfilter.current() == "Edge"
    assert not any(x.startswith("Face") for x in pick(face_pt))
    assert any(x.startswith("Edge") for x in pick(edge_pt))
    _click("features", "WQ_FilterOff")
    assert selfilter.current() is None
    assert any(x.startswith("Face") for x in pick(face_pt))


# ---------------------------------------------------------------- 3.16
def test_move_face_and_replace_face_from_ribbon():
    """40×20×10 方块：顶面移动 +5 → 12000；改 −3 → 5600；顶面替换到 z = 13 的基准面 → 10400。"""
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import pdfeature

    doc = new_doc("Direct")
    body, bx = _box_body(doc)
    top = _face(bx, lambda f: abs(f.CenterOfMass.z - 10) < 1e-9)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, bx.Name, top)
    pump(1.0)
    keep = pdfeature.ASK["numbers"]
    pdfeature.ASK["numbers"] = lambda title, fields: [5.0]
    try:
        _click("features", "WQ_MoveFace")
    finally:
        pdfeature.ASK["numbers"] = keep
    mf = [o for o in body.Group if getattr(o, "WQType", "") == "WQMoveFace"][0]
    assert abs(mf.Shape.Volume - 12000) < 1e-6 and abs(body.Shape.Volume - 12000) < 1e-6
    mf.Distance = -3
    doc.recompute()
    assert abs(body.Shape.Volume - 5600) < 1e-6
    body.removeObject(mf)
    doc.removeObject(mf.Name)
    doc.recompute()
    dp = body.newObject("PartDesign::Plane", "DatumZ13")
    dp.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    dp.MapMode = "FlatFace"
    dp.AttachmentOffset = FreeCAD.Placement(FreeCAD.Vector(0, 0, 13), FreeCAD.Rotation())
    doc.recompute()
    body.Tip = bx
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, bx.Name, top)
    Gui.Selection.addSelection(dp)
    pump(1.0)
    _click("features", "WQ_ReplaceFace")
    rf = [o for o in body.Group if getattr(o, "WQType", "") == "WQReplaceFace"][0]
    assert abs(float(rf.Distance) - 3) < 1e-9 and abs(rf.Shape.Volume - 10400) < 1e-6


# ---------------------------------------------------------------- 3.15
def test_split_and_move_copy_body_from_ribbon():
    """40×20×10 方块在 x = 15 处分割 → 3000 + 5000；复制一份平移 (50, 0, 0)、绕 z 转 90° → 原件不动、
    副本 8000、包围盒中心 (70, 10, 5)、长宽对调（20 × 40）。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import multibody

    V = FreeCAD.Vector
    doc = new_doc("Bodies")
    box = doc.addObject("Part::Box", "Block")
    box.Length, box.Width, box.Height = 40, 20, 10
    pl = doc.addObject("Part::Plane", "CutPlane")
    pl.Length = pl.Width = 100
    pl.Placement = FreeCAD.Placement(V(15, -40, -40), FreeCAD.Rotation(V(0, 1, 0), 90))
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(box)
    Gui.Selection.addSelection(doc.Name, pl.Name, "Face1")
    pump(1.0)
    _click("features", "WQ_SplitBody")
    parts = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQSplitPart"]
    assert len(parts) == 2
    assert sorted(round(p.Shape.Volume, 6) for p in parts) == [3000.0, 5000.0]
    box.Length = 50                               # 源零件改了，两块跟着变
    doc.recompute()
    assert sorted(round(p.Shape.Volume, 6) for p in parts) == [3000.0, 7000.0]
    box.Length = 40
    doc.recompute()
    multibody.ASK["numbers"] = lambda title, fields: [50.0, 0.0, 0.0, 90.0, 1.0]
    try:
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(box)
        pump(1.0)
        _click("features", "WQ_MoveCopyBody")
    finally:
        multibody.ASK["numbers"] = multibody._ask
    cp = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQMovedCopy"][0]
    bb = cp.Shape.BoundBox
    assert abs(cp.Shape.Volume - 8000) < 1e-6
    assert (bb.Center - V(70, 10, 5)).Length < 1e-9 and abs(bb.XLength - 20) < 1e-9 and abs(bb.YLength - 40) < 1e-9
    assert box.Placement.Base.Length < 1e-12
    _ = Part


# ---------------------------------------------------------------- 1.6
def _drag(P, start, end, steps=8):
    """真鼠标：在视口像素 start 按下左键，分几步拖到 end，松开。"""
    from PySide import QtCore, QtGui

    W = _W()
    QT = _QtTest()

    def ev(kind, p, buttons):
        e = QtGui.QMouseEvent(kind, QtCore.QPointF(p), QtCore.QPointF(P.vp.mapToGlobal(p)),
                              QtCore.Qt.LeftButton if kind != QtCore.QEvent.MouseMove else QtCore.Qt.NoButton,
                              buttons, QtCore.Qt.NoModifier)
        W.QApplication.sendEvent(P.vp, e)

    ev(QtCore.QEvent.MouseMove, start, QtCore.Qt.NoButton)
    pump(0.2)
    QT.QTest.mousePress(P.vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, start)
    pump(0.1)
    for k in range(1, steps + 1):
        p = QtCore.QPoint(int(round(start.x() + (end.x() - start.x()) * k / steps)),
                          int(round(start.y() + (end.y() - start.y()) * k / steps)))
        ev(QtCore.QEvent.MouseMove, p, QtCore.Qt.LeftButton)
        pump(0.05)
    QT.QTest.mouseRelease(P.vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, end)
    pump(0.5)


def _cam_pose(text):
    import re

    return tuple(re.search(r"%s ([^\n]*)" % k, text).group(1).strip() for k in ("position", "orientation", "height"))


def test_instant3d_drag_extrude_depth_and_fillet_radius():
    """命令区“拖动改尺寸”打开，选中凸台 20 × 10 深 10：真鼠标把顶面上的箭头沿法向拖约 10 mm → 深度 20（吸附 0.5，误差 ≤ 0.5），
    体积 = 200 × 深度；视图不跟着转。选中圆角 R 2，拖箭头约 2 mm → 半径约 4。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part
    import Sketcher

    from PySide import QtCore

    from wenquest import instant3d

    V = FreeCAD.Vector
    doc = new_doc("I3D")
    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sk")
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    sk.MapMode = "FlatFace"
    P0 = [V(0, 0, 0), V(20, 0, 0), V(20, 10, 0), V(0, 10, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(P0[i], P0[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile, pad.Length = sk, 10
    doc.recompute()
    v = Gui.ActiveDocument.ActiveView
    v.setCameraType("Orthographic")
    v.viewFront()
    v.setCamera("#Inventor V2.1 ascii\nOrthographicCamera {\n position 10 -200 15\n orientation 1 0 0 1.5707964\n"
                " nearDistance 1\n farDistance 1000\n aspectRatio 1\n focalDistance 200\n height 70\n}\n")
    pump(0.5)
    _click("features", "WQ_Instant3D")
    assert instant3d.STATE["on"]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(pad)
    pump(0.8)
    h = instant3d.STATE["handle"]
    assert h is not None and h.obj is pad and h.prop == "Length"
    assert (h.p - V(10, 5, 10)).Length < 1e-9 and (h.n - V(0, 0, 1)).Length < 1e-9
    P = Pointer()
    cam0 = v.getCamera()
    tip = P.scr(h.p.x, h.p.y, h.p.z + 8)
    dx, dy = h._px_per_mm()
    px = 10 * math.hypot(dx, dy)                    # 10 mm 在屏幕上多少像素（沿 z 往上 = 屏幕往上）
    end = QtCore.QPoint(tip.x(), int(round(tip.y() - px)))
    _drag(P, tip, end)
    assert abs(float(pad.Length) - 20) <= 0.5 + 1e-9, float(pad.Length)
    assert abs(float(pad.Length) / 0.5 - round(float(pad.Length) / 0.5)) < 1e-9
    assert abs(pad.Shape.Volume - 200 * float(pad.Length)) < 1e-6
    assert _cam_pose(v.getCamera()) == _cam_pose(cam0)   # 拖箭头时视图没转（近远裁剪面会自动调，不比）
    # 圆角
    edge = ["Edge%d" % (i + 1) for i, e in enumerate(pad.Shape.Edges)
            if abs(e.BoundBox.ZMin - float(pad.Length)) < 1e-9 and abs(e.BoundBox.YMin) < 1e-9
            and e.BoundBox.ZLength < 1e-9][0]
    fil = body.newObject("PartDesign::Fillet", "Fillet")
    fil.Base = (pad, [edge])
    fil.Radius = 2
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(fil)
    pump(0.8)
    h = instant3d.STATE["handle"]
    assert h is not None and h.obj is fil and h.prop == "Radius"
    tip = P.scr(*(h.p + h.n * 8))
    dx, dy = h._px_per_mm()
    end = QtCore.QPoint(int(round(tip.x() + dx * 2)), int(round(tip.y() - dy * 2)))
    _drag(P, tip, end)
    assert abs(float(fil.Radius) - 4) <= 0.5 + 1e-9, float(fil.Radius)
    _click("features", "WQ_Instant3D")
    assert not instant3d.STATE["on"] and instant3d.STATE["handle"] is None


# ---------------------------------------------------------------- 3.18
def test_gear_sprocket_shaft_dimensions():
    """渐开线齿轮 m 2、z 20：齿顶圆 44、齿根圆 35（ISO 53：齿根高 1.25m）；链轮 ISO 606 08B（节距 12.7）、z 20：
    滚子座圆心都在节圆上，节圆直径 p / sin(180°/z) = 81.184；轴向导 Φ20 × 50 + Φ30 × 20：体积 9500π = 29845.13。"""
    import FreeCAD
    import InvoluteGearFeature
    import SprocketFeature
    from WizardShaft import ShaftFeature

    doc = new_doc("Gear")
    g = InvoluteGearFeature.makeInvoluteGear("Gear")
    g.NumberOfTeeth = 20
    g.Modules = 2
    doc.recompute()
    rs = []
    for e in g.Shape.Edges:
        for k in range(41):
            t = e.FirstParameter + (e.LastParameter - e.FirstParameter) * k / 40
            rs.append(e.valueAt(t).Length)
    # FreeCAD 的渐开线用样条拟合，齿顶尖处多出 0.004（0.01%）
    assert abs(2 * max(rs) - 44) < 0.01 and abs(2 * min(rs) - 35) < 1e-6, (2 * max(rs), 2 * min(rs))
    s = SprocketFeature.makeSprocket("Sprocket")
    # 规格表的值只在任务面板里填；这里照 ISO 606 08B 填：节距 12.7、滚子直径 8.51
    # （FreeCAD 自带的表里 08B 的“滚子直径”写成 7.75，那是内宽 b1，记进细则偏差）
    s.Pitch = "12.7 mm"
    s.RollerDiameter = "8.51 mm"
    s.NumberOfTeeth = 20
    doc.recompute()
    p = float(s.Pitch)
    assert abs(p - 12.7) < 1e-9
    want = p / math.sin(math.pi / 20)
    assert abs(want - 81.184) < 1e-3
    seats = [e for e in s.Shape.Edges if hasattr(e.Curve, "Radius") and hasattr(e.Curve, "Center")
             and abs(2 * FreeCAD.Vector(e.Curve.Center).Length - want) < 1e-6]
    centres = {(round(e.Curve.Center.x, 6), round(e.Curve.Center.y, 6)) for e in seats}
    assert len(centres) == 20, len(centres)          # 每个齿槽的滚子座圆心都在节圆上（座圆弧一齿两段）
    doc2 = new_doc("Shaft")
    sf = ShaftFeature.ShaftFeature(doc2)
    sf.addSegment(50, 20, 0)
    sf.addSegment(20, 30, 0)
    doc2.recompute()
    solids = [o for o in doc2.Objects if hasattr(o, "Shape") and o.Shape.Solids and o.TypeId.startswith("PartDesign::")]
    vol = max(o.Shape.Volume for o in solids)
    assert abs(vol - 9500 * math.pi) < 1e-3, vol


# ---------------------------------------------------------------- 5.4
def test_cam_mate_follower_lift():
    """凸轮（命令区“机械配合”下拉）：偏心圆凸轮 R 20、偏心 5，尖底从动件沿 +x：转 0° / 90° / 180° / 45° →
    尖端在 25 / 19.365 / 15 / …（s = e·cosθ + √(R² − e²sin²θ)）。"""
    import FreeCAD
    import FreeCADGui as Gui
    import JointObject
    import Part

    from wenquest import mates

    V = FreeCAD.Vector
    R = FreeCAD.Rotation
    doc = new_doc("Mech")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    camp = doc.addObject("Part::Feature", "CamDisc")
    camp.Shape = Part.makeCylinder(20, 5, V(5, 0, 0))          # 偏心 5：圆心在 (5, 0)，绕原点转
    fol = doc.addObject("Part::Feature", "Follower")
    fol.Shape = Part.makeCone(0, 3, 10, V(30, 0, 2.5), V(1, 0, 0))   # 尖端朝 −x
    doc.recompute()
    cam = asm.newObject("App::Link", "Cam")
    cam.LinkedObject = camp
    fl = asm.newObject("App::Link", "Fol")
    fl.LinkedObject = fol
    camp.Visibility = fol.Visibility = False
    doc.recompute()
    g = mates.joint_group(asm).newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(g, cam)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, asm.Name, "Cam.Face1")
    Gui.Selection.addSelection(doc.Name, asm.Name, "Fol.Face1")
    pump(1.0)
    _click("assembly", "WQ_CamMate")
    rel = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQCamFollower"]
    assert len(rel) == 1
    rel = rel[0]

    def lift(theta):
        cam.Placement = FreeCAD.Placement(V(0, 0, 0), R(V(0, 0, 1), theta))
        doc.recompute()
        tip = min((fl.Placement.multVec(V(vx.Point)) for vx in fol.Shape.Vertexes), key=lambda q: q.x)
        return tip.x

    for th in (0, 90, 180, 45):
        t = math.radians(th)
        want = 5 * math.cos(t) + math.sqrt(400 - 25 * math.sin(t) ** 2)
        assert abs(lift(th) - want) < 1e-6, (th, lift(th), want)
        assert abs(rel.Lift - want) < 1e-6



def _need_limits():
    from wenquest import nativemates

    if not nativemates.supported():
        pytest.skip("求解器没有 3b 补丁（官方 FreeCAD 的转角 / 行程限位拖动时不生效）")


def test_hinge_mate_limits_in_a_real_drag():
    """铰链：门框立柱 Φ6、门板绕它转；转角限 0–90°：真鼠标拖门板外端沿圆弧转到 150°，停在 90°。"""
    import FreeCAD
    import FreeCADGui as Gui
    import JointObject
    import Part

    from test_native_mates_gui import _drag_world
    from wenquest import mates

    _need_limits()
    V = FreeCAD.Vector
    doc2 = new_doc("Hinge")
    asm2 = doc2.addObject("Assembly::AssemblyObject", "Assembly")
    frame = doc2.addObject("Part::Feature", "Frame")
    frame.Shape = Part.makeCylinder(3, 20).fuse(Part.makeBox(10, 2, 20, V(-12, -1, 0)))
    door = doc2.addObject("Part::Feature", "Door")
    door.Shape = Part.makeCylinder(3, 20, V(0, 0, 20)).fuse(Part.makeBox(40, 2, 20, V(2, -1, 20)))
    doc2.recompute()
    fr = asm2.newObject("App::Link", "Fr")
    fr.LinkedObject = frame
    dr = asm2.newObject("App::Link", "Dr")
    dr.LinkedObject = door
    frame.Visibility = door.Visibility = False
    doc2.recompute()
    g2 = mates.joint_group(asm2).newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(g2, fr)
    top = ["Edge%d" % (i + 1) for i, e in enumerate(frame.Shape.Edges) if hasattr(e.Curve, "Radius")
           and abs(e.Curve.Radius - 3) < 1e-9 and abs(e.BoundBox.ZMin - 20) < 1e-9][0]
    bot = ["Edge%d" % (i + 1) for i, e in enumerate(door.Shape.Edges) if hasattr(e.Curve, "Radius")
           and abs(e.Curve.Radius - 3) < 1e-9 and abs(e.BoundBox.ZMin - 20) < 1e-9][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc2.Name, asm2.Name, "Fr." + top)
    Gui.Selection.addSelection(doc2.Name, asm2.Name, "Dr." + bot)
    pump(1.0)
    _click("assembly", "WQ_HingeMate")
    hj = [j for j in mates.joint_group(asm2).Group if getattr(j, "WQMate", "") == "Hinge"][0]
    assert hj.EnableAngleMin and hj.EnableAngleMax and float(hj.AngleMax) == 90

    def door_angle():
        x = dr.Placement.Rotation.multVec(V(1, 0, 0))
        return math.degrees(math.atan2(x.y, x.x))

    a0 = door_angle()
    pts = [(38 * math.cos(math.radians(t)), 38 * math.sin(math.radians(t)), 40) for t in range(int(a0), 151, 5)]
    _drag_world(asm2, pts)
    assert door_angle() <= 90 + 1e-3 and door_angle() > a0 + 30, door_angle()


def test_slot_mate_in_a_real_drag():
    """槽口：销 Φ6 在长 40 宽 6 的槽里（两头圆心相距 34）：真鼠标把销往 +x 拖过头，停在槽端（销心 x = 17）；横着拖不动。"""
    import FreeCAD
    import FreeCADGui as Gui
    import JointObject
    import Part

    from test_native_mates_gui import _drag_world
    from wenquest import mates

    _need_limits()
    V = FreeCAD.Vector
    R = FreeCAD.Rotation
    doc3 = new_doc("Slot")
    asm3 = doc3.addObject("Assembly::AssemblyObject", "Assembly")
    plate = doc3.addObject("Part::Feature", "Plate")
    slot_shape = Part.makeBox(34, 6, 5, V(-17, -3, 0)).fuse(Part.makeCylinder(3, 5, V(-17, 0, 0))).fuse(
        Part.makeCylinder(3, 5, V(17, 0, 0)))
    plate.Shape = Part.makeBox(80, 30, 5, V(-40, -15, 0)).cut(slot_shape)
    pin = doc3.addObject("Part::Feature", "Pin")
    pin.Shape = Part.makeCylinder(3, 15, V(0, 0, -5))
    doc3.recompute()
    pl = asm3.newObject("App::Link", "Pl")
    pl.LinkedObject = plate
    pn = asm3.newObject("App::Link", "Pn")
    pn.LinkedObject = pin
    plate.Visibility = pin.Visibility = False
    doc3.recompute()
    g3 = mates.joint_group(asm3).newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(g3, pl)
    arcs = ["Edge%d" % (i + 1) for i, e in enumerate(plate.Shape.Edges) if hasattr(e.Curve, "Radius")
            and abs(e.Curve.Radius - 3) < 1e-9 and abs(e.BoundBox.ZMin - 5) < 1e-9]
    ends = sorted(arcs, key=lambda n: plate.Shape.getElement(n).Curve.Center.x)
    pe = ["Edge%d" % (i + 1) for i, e in enumerate(pin.Shape.Edges) if hasattr(e.Curve, "Radius")
          and abs(e.BoundBox.ZMin - 10) < 1e-9][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc3.Name, asm3.Name, "Pn." + pe)
    Gui.Selection.addSelection(doc3.Name, asm3.Name, "Pl." + ends[0])
    Gui.Selection.addSelection(doc3.Name, asm3.Name, "Pl." + ends[-1])
    pump(1.0)
    _click("assembly", "WQ_SlotMate")
    sj = [j for j in mates.joint_group(asm3).Group if getattr(j, "WQMate", "") == "Slot"][0]
    assert abs(float(sj.LengthMax) - 17) < 1e-9 and abs(float(sj.LengthMin) + 17) < 1e-9
    x0 = pn.Placement.Base.x
    _drag_world(asm3, [(0, 0, 10)] + [(x, 0, 10) for x in range(2, 41, 2)])
    assert abs(pn.Placement.Base.x - 17) < 1e-3 and abs(pn.Placement.Base.y) < 1e-6, pn.Placement.Base
    assert pn.Placement.Base.x > x0 + 10
    _drag_world(asm3, [(17, 0, 10)] + [(17 - y / 2, y, 10) for y in range(1, 11)])   # 斜着往槽外拖：只沿槽走
    assert abs(pn.Placement.Base.y) < 1e-6 and pn.Placement.Base.x < 17 - 1
    _ = R



# ---------------------------------------------------------------- 10.6
def _ccx():
    import FreeCAD

    p = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/Ccx").GetString("ccxBinaryPath", "")
    if p and shutil.which(p):
        print("CalculiX (preference):", p)
        return p
    import sys

    cands = [os.path.join(sys.prefix, "Library", "bin", "ccx.exe"), os.environ.get("FAP_CCX"),
             shutil.which("ccx"), os.path.join(FreeCAD.getHomePath(), "bin", "ccx.exe"),
             os.path.join(FreeCAD.getHomePath(), "bin", "ccx"), os.path.join(sys.prefix, "bin", "ccx")]
    for c in cands:
        if c and os.path.isfile(c):
            print("CalculiX:", c)
            FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/Ccx").SetString("ccxBinaryPath", c)
            return c
    return None


def _fem(kind):
    """悬臂梁 10 × 10 × 100 钢（E 210 GPa、ν 0.3、ρ 7850、λ 50）：二阶四面体（Gmsh，最大边长 3）。"""
    import FreeCAD
    import ObjectsFem
    from femmesh.gmshtools import GmshTools
    from femtools import ccxtools

    doc = new_doc("Fem_" + kind)
    box = doc.addObject("Part::Box", "Beam")
    box.Length, box.Width, box.Height = 100, 10, 10
    doc.recompute()

    def face(pred):
        return ["Face%d" % (i + 1) for i, f in enumerate(box.Shape.Faces) if pred(f)][0]

    fx0 = face(lambda f: abs(f.CenterOfMass.x) < 1e-9)
    fx1 = face(lambda f: abs(f.CenterOfMass.x - 100) < 1e-9)
    ftop = face(lambda f: abs(f.CenterOfMass.z - 10) < 1e-9)
    an = ObjectsFem.makeAnalysis(doc, "Analysis")
    sol = ObjectsFem.makeSolverCalculiXCcxTools(doc, "Solver")
    sol.AnalysisType = {"static": "static", "modal": "frequency", "thermal": "thermomech"}[kind]
    if kind == "modal":
        sol.EigenmodesCount = 4
    if kind == "thermal":
        sol.ThermoMechSteadyState = True
    an.addObject(sol)
    mat = ObjectsFem.makeMaterialSolid(doc, "Steel")
    m = mat.Material
    m.update({"Name": "Steel", "YoungsModulus": "210000 MPa", "PoissonRatio": "0.3", "Density": "7850 kg/m^3",
              "ThermalConductivity": "50 W/m/K", "ThermalExpansionCoefficient": "0 um/m/K", "SpecificHeat": "500 J/kg/K"})
    mat.Material = m
    an.addObject(mat)
    fix = ObjectsFem.makeConstraintFixed(doc, "Fix")
    fix.References = [(box, fx0)]
    an.addObject(fix)
    if kind == "static":
        f = ObjectsFem.makeConstraintForce(doc, "Force")
        f.References = [(box, fx1)]
        f.Force = 100
        f.Direction = (box, [ftop])
        f.Reversed = True
        an.addObject(f)
    if kind == "thermal":
        for name, fc, t in (("T100", fx0, 373.15), ("T0", fx1, 273.15)):
            tc = ObjectsFem.makeConstraintTemperature(doc, name)
            tc.References = [(box, fc)]
            tc.Temperature = t
            an.addObject(tc)
        it = ObjectsFem.makeConstraintInitialTemperature(doc, "Init")
        setattr(it, "InitialTemperature" if hasattr(it, "InitialTemperature") else "initialTemperature", 300)      # 26.3 改名
        an.addObject(it)
    mesh = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    mesh.Shape = box
    mesh.ElementOrder = "2nd"
    mesh.CharacteristicLengthMax = 3
    an.addObject(mesh)
    doc.recompute()
    err = GmshTools(mesh).create_mesh()
    assert not err, err
    fea = ccxtools.FemToolsCcx(an, sol)
    fea.update_objects()
    fea.setup_working_dir()
    fea.setup_ccx()
    assert not fea.check_prerequisites()
    fea.purge_results()
    fea.write_inp_file()
    fea.ccx_run()
    fea.load_results()
    res = [o for o in an.Group if o.isDerivedFrom("Fem::FemResultObject")]
    assert res
    _ = FreeCAD
    return res


def test_fem_static_modal_thermal_against_textbook():
    """悬臂梁 10 × 10 × 100 钢：端部 100 N 挠度 PL³/3EI = 0.1905 mm（误差 ≤ 3%）；一阶弯曲频率
    (1.8751²/2π)·√(EI/ρAL⁴) = 835.5 Hz（≤ 3%）；两端 100 °C / 0 °C 稳态中点 50 °C（≤ 0.5 °C）。"""
    import sys

    import FreeCAD

    from wenquest import workbench as _wb

    # 方截面梁两阶弯曲频率相同：FreeCAD 的结果管线要求步值互不相同，问渠启动时包了一层去重（第二十轮实测）
    assert _wb.unique_steps([833.4, 833.4, 4996.1]) == [833.4, 833.4 + 833.4e-6, 4996.1]
    _wb.patch_fem_modal_pipeline()
    bundled = [c for c in (os.path.join(sys.prefix, "Library", "ccx", "ccx.exe"),     # 0.20 起：MSYS2 CalculiX 2.23 优先
                           os.path.join(sys.prefix, "Library", "bin", "ccx.exe")) if os.path.isfile(c)]
    if bundled:  # 安装包自带的 ccx：问渠启动时已把 FEM 首选项指向首选的那个
        from wenquest import workbench

        workbench.point_fem_to_bundled_ccx()
        got = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/Ccx").GetString("ccxBinaryPath", "")
        assert shutil.which(got), got
        assert os.path.normcase(got) == os.path.normcase(bundled[0]), (got, bundled)
    if _ccx() is None:
        pytest.skip("没有 CalculiX（ccx）")
    E, I, L, P = 210000.0, 1e4 / 12, 100.0, 100.0
    d_hand = P * L ** 3 / (3 * E * I)
    assert abs(d_hand - 0.190476) < 1e-6
    r = _fem("static")[0]
    dz = max(abs(v.z) for v in r.DisplacementVectors)
    dz_mm = dz * 1000                                   # 结果对象里的位移是米（FreeCAD 读回 ccx 结果时换成 SI）
    assert abs(dz_mm - d_hand) / d_hand < 0.03, dz_mm
    f_hand = 1.875104 ** 2 / (2 * math.pi) * math.sqrt(E * I / (7.85e-9 * 100 * L ** 4))
    assert abs(f_hand - 835.5) < 0.1
    rs = _fem("modal")
    f1 = min(o.EigenmodeFrequency for o in rs)
    assert abs(f1 - f_hand) / f_hand < 0.03, f1
    r = _fem("thermal")[0]
    nodes = r.Mesh.FemMesh.Nodes
    temps = dict(zip(r.NodeNumbers, r.Temperature))
    mid = [temps[n] for n, p in nodes.items() if abs(p.x - 50) < 1e-6]
    assert mid and abs(sum(mid) / len(mid) - 273.15 - 50) < 0.5
