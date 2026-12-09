"""第十五轮（细则-对标SW-15）：拉伸八种终止条件 + 薄壁、多厚度抽壳、拔模、参考几何、测量、草图颜色、检查 / 修复草图。
新命令真鼠标点命令区按钮；数值和手算对照。"""

import math

import pytest

from fcutil import close_all, new_doc, pump, rect_sketch

pytestmark = pytest.mark.gui
V = None


@pytest.fixture(autouse=True)
def _clean():
    global V
    import FreeCAD

    V = FreeCAD.Vector
    close_all()
    yield
    try:
        from wenquest import ribbon

        r = ribbon.ribbon()
        if r.page("features") is not None:
            r.select("features")
    except Exception:
        pass
    close_all()


def _W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


def _click(page, cmd):
    from PySide import QtCore

    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    from wenquest import ribbon

    r = ribbon.ribbon()
    r.poll()
    pump(0.3)
    r.select(page)
    pump(0.8)
    btns = [b for b in r.page(page).findChildren(_W().QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    if not btns:  # 下拉里的命令：点下拉的菜单项
        acts = [a for a in r.page(page).findChildren(_W().QAction if hasattr(_W(), "QAction") else __import__("PySide").QtGui.QAction)
                if a.objectName() == "wq:" + cmd]
        assert acts, cmd
        assert acts[0].isEnabled(), cmd + " 是灰的"
        acts[0].trigger()
        pump(0.5)
        return
    assert btns[0].isVisible(), cmd
    assert btns[0].isEnabled(), cmd + " 是灰的"
    QtTest.QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.5)


def _select(obj, subs=()):
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    if not subs:
        Gui.Selection.addSelection(obj)
    for s in subs:
        Gui.Selection.addSelection(obj.Document.Name, obj.Name, s)
    pump(1.0)


def _faces(shape, pred):
    return ["Face%d" % (i + 1) for i, f in enumerate(shape.Faces) if pred(f)]


# ---------------------------------------------------------------- 3.1 拉伸

def _pad(doc, body, sk, **kw):
    p = body.newObject("PartDesign::Pad", "Pad")
    p.Profile = sk
    for k, v in kw.items():
        setattr(p, k, v)
    doc.recompute()
    return p


def test_extrude_end_conditions_and_up_to_vertex(_clean):
    """给定深度、两侧对称、到离面指定距离、成形到顶点（新，命令区点）、成形到下一面 / 最远面 / 实体。"""
    import FreeCAD
    import Part

    from wenquest import pdfeature

    doc = new_doc("Ext")
    body, sk = rect_sketch(doc, 20, 10)
    doc.recompute()
    p = _pad(doc, body, sk, Length=5)
    assert abs(p.Shape.Volume - 1000) < 1e-6
    p.Midplane = True
    doc.recompute()
    bb = p.Shape.BoundBox
    assert abs(p.Shape.Volume - 1000) < 1e-6 and abs(bb.ZMin + 2.5) < 1e-9 and abs(bb.ZMax - 2.5) < 1e-9
    p.Midplane = False
    # 到离指定面距离：基准面 z = 8，离 2（停在面下 2）→ 高 6
    pl = body.newObject("PartDesign::Plane", "Z8")
    pl.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    pl.MapMode = "FlatFace"
    pl.AttachmentOffset = FreeCAD.Placement(V(0, 0, 8), FreeCAD.Rotation())
    doc.recompute()
    p.Type = "UpToFace"
    p.UpToFace = (pl, [""])
    p.Offset = -2
    doc.recompute()
    assert abs(p.Shape.Volume - 1200) < 1e-6, p.Shape.Volume
    body.removeObject(p)
    doc.removeObject(p.Name)
    doc.recompute()
    # 成形到顶点：命令区点“成形到顶点”，选草图 + 一个 z = 7 的点
    vtx = doc.addObject("Part::Vertex", "V7")
    vtx.X, vtx.Y, vtx.Z = 3, 3, 7
    doc.recompute()
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    Gui.Selection.addSelection(doc.Name, vtx.Name, "Vertex1")
    pump(1.0)
    _click("features", "WQ_PadToVertex")
    f = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQPadToVertex"][0]
    assert abs(f.Shape.Volume - 1400) < 1e-6 and abs(f.Length.Value - 7) < 1e-9
    vtx.Z = 9
    doc.recompute()
    assert abs(f.Shape.Volume - 1800) < 1e-6  # 点挪了跟着变
    body.removeObject(f)
    doc.removeObject(f.Name)
    doc.recompute()
    # 成形到下一面 / 最远面：上方两层板（z 10–12、15–17），草图 z = 0 的 20 × 10
    roofs = []
    for z0, nm in ((10, "R1"), (15, "R2")):
        r = doc.addObject("Part::Box", nm)
        r.Length, r.Width, r.Height = 30, 20, 2
        r.Placement.Base = V(-5, -5, z0)
        roofs.append(r)
    doc.recompute()
    p = _pad(doc, body, sk, Type="UpToShape")
    # 成形到实体：FreeCAD 要选实体的面（选整个实体报“够不着”），选板朝下的面
    p.UpToShape = [(roofs[0], _faces(roofs[0].Shape, lambda f: abs(f.CenterOfMass.z - 10) < 1e-9))]
    doc.recompute()
    assert abs(p.Shape.Volume - 2000) < 1e-6, p.Shape.Volume  # 到第一层板（下表面 z = 10）
    p.UpToShape = [(roofs[1], _faces(roofs[1].Shape, lambda f: abs(f.CenterOfMass.z - 15) < 1e-9))]
    doc.recompute()
    assert abs(p.Shape.Volume - 3000) < 1e-6, p.Shape.Volume  # 到第二层板（z = 15）
    _ = (Part, pdfeature, math)


def test_up_to_next_and_last_face_inside_body(_clean):
    """成形到下一面（UpToFirst）/ 最远面（UpToLast）：同一个实体里先有一个“桥”（两层板连着立柱），
    从 z = 0 往上拉 20 × 10：到下一面 z = 10、到最远面 z = 17。"""
    import FreeCAD
    import Part

    doc = new_doc("Next")
    body = doc.addObject("PartDesign::Body", "Body")
    bridge = Part.makeBox(30, 20, 2, V(-5, -5, 10)).fuse([Part.makeBox(30, 20, 2, V(-5, -5, 15)),
                                                          Part.makeBox(2, 20, 17, V(-25, -5, 0)),
                                                          Part.makeBox(20, 20, 2, V(-25, -5, 15))]).removeSplitter()
    bf = doc.addObject("Part::Feature", "Bridge")
    bf.Shape = bridge
    body.BaseFeature = bf
    doc.recompute()
    import Sketcher

    sk = body.newObject("Sketcher::SketchObject", "Sk")
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    sk.MapMode = "FlatFace"
    pts = [V(0, 0, 0), V(20, 0, 0), V(20, 10, 0), V(0, 10, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    doc.recompute()
    v0 = bridge.Volume
    p = body.newObject("PartDesign::Pad", "Pad")
    p.Profile = sk
    p.Type = "UpToFirst"
    doc.recompute()
    assert abs(p.Shape.Volume - (v0 + 200 * 10)) < 1e-6, (p.Shape.Volume, v0)
    p.Type = "UpToLast"
    doc.recompute()
    assert abs(p.Shape.Volume - (v0 + 200 * 10 + 200 * 3)) < 1e-6, (p.Shape.Volume, v0)  # 0–10、12–15 两段
    _ = FreeCAD


def test_thin_feature_closed_and_open(_clean):
    """薄壁：闭合 20 × 10 向内壁厚 1、深 5 → 280；开口 L 形（20 + 10）两侧对称壁厚 1 → 150。命令区点“薄壁拉伸”。"""
    import Part
    import Sketcher

    from wenquest import extrude, pdfeature

    doc = new_doc("Thin")
    body, sk = rect_sketch(doc, 20, 10)
    doc.recompute()
    old = dict(pdfeature.ASK), dict(extrude.ASK)
    try:
        pdfeature.ASK["numbers"] = lambda title, fields: [5.0, 1.0]
        extrude.ASK["side"] = lambda sk: "Inside"
        _select(sk)
        _click("features", "WQ_ThinPad")
        f = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQThinPad"][0]
        assert abs(f.Shape.Volume - 280) < 1e-6, f.Shape.Volume
        f.ThinSide = "Outside"
        doc.recompute()
        assert abs(f.Shape.Volume - (22 * 12 - 200) * 5) < 1e-6
        f.ThinSide = "Both"
        doc.recompute()
        assert abs(f.Shape.Volume - (21 * 11 - 19 * 9) * 5) < 1e-6
        # 开口 L 形
        sk2 = body.newObject("Sketcher::SketchObject", "L")
        sk2.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sk2.MapMode = "FlatFace"
        sk2.AttachmentOffset.Base = V(0, 0, 50)
        sk2.addGeometry(Part.LineSegment(V(0, 0, 0), V(20, 0, 0)))
        sk2.addGeometry(Part.LineSegment(V(20, 0, 0), V(20, 10, 0)))
        sk2.addConstraint(Sketcher.Constraint("Coincident", 0, 2, 1, 1))
        doc.recompute()
        extrude.ASK["side"] = lambda sk: "Both"
        _select(sk2)
        _click("features", "WQ_ThinPad")
        g = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQThinPad"][-1]
        assert abs(g.Shape.Volume - f.Shape.Volume - 150) < 1e-6, g.Shape.Volume - f.Shape.Volume
    finally:
        pdfeature.ASK.update(old[0])
        extrude.ASK.update(old[1])


# ---------------------------------------------------------------- 3.7 多厚度抽壳

def test_multi_thickness_shell(_clean):
    """40 × 30 × 20 开顶面，默认 2、+X 侧面 5 → 8556。命令区“抽壳”下拉里点“多厚度抽壳”。"""
    from wenquest import multishell, pdfeature

    doc = new_doc("Shell")
    body, sk = rect_sketch(doc, 40, 30)
    doc.recompute()
    p = _pad(doc, body, sk, Length=20)
    top = _faces(p.Shape, lambda f: abs(f.CenterOfMass.z - 20) < 1e-9)
    xp = _faces(p.Shape, lambda f: abs(f.CenterOfMass.x - 40) < 1e-9)
    old = dict(pdfeature.ASK), dict(multishell.ASK)
    try:
        multishell.ASK["open_count"] = lambda faces: 1
        pdfeature.ASK["numbers"] = lambda title, fields: [2.0, 5.0][:len(fields)]
        _select(p, top + xp)
        _click("features", "WQ_MultiShell")
        f = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQMultiShell"][0]
        assert abs(f.Shape.Volume - 8556) < 1e-6, f.Shape.Volume
        assert f.Faces == xp and list(f.Thicknesses) == [5.0]
        f.Thickness = 3.0
        doc.recompute()
        assert abs(f.Shape.Volume - (24000 - 32 * 24 * 17)) < 1e-6  # 默认改 3：内腔 (40−3−5)×(30−6)×(20−3)
    finally:
        pdfeature.ASK.update(old[0])
        multishell.ASK.update(old[1])


# ---------------------------------------------------------------- 3.9 拔模

def test_draft_volume_matches_frustum(_clean):
    """20 × 20 × 10 方块，底面为中性面，四个侧面向内拔模 3° → 棱台 V = h/3 (A1 + A2 + √(A1 A2))。"""
    doc = new_doc("Draft")
    body, sk = rect_sketch(doc, 20, 20)
    doc.recompute()
    p = _pad(doc, body, sk, Length=10)
    sides = _faces(p.Shape, lambda f: abs(f.normalAt(0, 0).z) < 1e-9)
    bottom = _faces(p.Shape, lambda f: abs(f.CenterOfMass.z) < 1e-9)
    d = body.newObject("PartDesign::Draft", "Draft")
    d.Base = (p, sides)
    d.NeutralPlane = (p, bottom)
    d.Angle = 3
    doc.recompute()
    t = 10 * math.tan(math.radians(3))
    a1, a2 = 400.0, (20 - 2 * t) ** 2
    want = 10 / 3 * (a1 + a2 + math.sqrt(a1 * a2))
    if abs(d.Shape.Volume - want) > 1e-6:  # 方向反了（向外拔）就再试一次反向
        d.Reversed = not d.Reversed
        doc.recompute()
    assert abs(d.Shape.Volume - want) < 1e-6, (d.Shape.Volume, want)
    bb = d.Shape.BoundBox
    assert abs(bb.XLength - 20) < 1e-9
    top = [f for f in d.Shape.Faces if abs(f.CenterOfMass.z - 10) < 1e-9][0]
    assert abs(top.Area - a2) < 1e-6


# ---------------------------------------------------------------- 3.17 参考几何

def test_reference_geometry_positions(_clean):
    """等距面、成角度面、三点面；两点轴、圆柱轴；交点、圆心点；坐标系。"""
    import FreeCAD
    import Part

    doc = new_doc("Ref")
    body = doc.addObject("PartDesign::Body", "Body")
    xy = body.Origin.OriginFeatures[3]
    p1 = body.newObject("PartDesign::Plane", "Off15")
    p1.AttachmentSupport = [(xy, "")]
    p1.MapMode = "FlatFace"
    p1.AttachmentOffset = FreeCAD.Placement(V(0, 0, 15), FreeCAD.Rotation())
    p2 = body.newObject("PartDesign::Plane", "Ang30")
    p2.AttachmentSupport = [(xy, "")]
    p2.MapMode = "FlatFace"
    p2.AttachmentOffset = FreeCAD.Placement(V(), FreeCAD.Rotation(V(1, 0, 0), 30))
    pts = [doc.addObject("Part::Vertex", "P%d" % i) for i in range(3)]
    for o, (x, y, z) in zip(pts, [(0, 0, 0), (10, 0, 0), (0, 10, 5)]):
        o.X, o.Y, o.Z = x, y, z
    doc.recompute()
    p3 = body.newObject("PartDesign::Plane", "ThreePt")
    p3.AttachmentSupport = [(pts[0], "Vertex1"), (pts[1], "Vertex1"), (pts[2], "Vertex1")]
    p3.MapMode = "ThreePointsPlane"
    ax = body.newObject("PartDesign::Line", "TwoPt")
    ax.AttachmentSupport = [(pts[1], "Vertex1"), (pts[2], "Vertex1")]
    ax.MapMode = "TwoPointLine"
    cyl = doc.addObject("Part::Cylinder", "Cyl")
    cyl.Radius, cyl.Height = 5, 10
    cyl.Placement.Base = V(30, 20, 0)
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    ca = body.newObject("PartDesign::Line", "CylAxis")
    circ = ["Edge%d" % (i + 1) for i, e in enumerate(cyl.Shape.Edges) if isinstance(e.Curve, Part.Circle)]
    ca.AttachmentSupport = [(cyl, circ[0])]
    ca.MapMode = "AxisOfCurvature"
    cp = body.newObject("PartDesign::Point", "Center")
    cp.AttachmentSupport = [(cyl, circ[0])]
    cp.MapMode = "CenterOfCurvature"
    ip = body.newObject("PartDesign::Point", "Corner")
    e = [i for i, ed in enumerate(box.Shape.Edges) if ed.Vertexes[0].Point.Length < 1e-9 or ed.Vertexes[1].Point.Length < 1e-9]
    ip.AttachmentSupport = [(box, "Edge%d" % (e[0] + 1)), (box, "Edge%d" % (e[1] + 1))]
    ip.MapMode = "IntersectionPoint"
    cs = body.newObject("PartDesign::CoordinateSystem", "CS")
    cs.AttachmentSupport = [(pts[1], "Vertex1")]
    cs.MapMode = "Translate"
    doc.recompute()
    assert abs(p1.Placement.Base.z - 15) < 1e-9
    n2 = p2.Placement.Rotation.multVec(V(0, 0, 1))
    assert (n2 - V(0, -math.sin(math.radians(30)), math.cos(math.radians(30)))).Length < 1e-9
    n3 = p3.Placement.Rotation.multVec(V(0, 0, 1))
    want = V(10, 0, 0).cross(V(0, 10, 5)).normalize()
    assert abs(abs(n3.dot(want)) - 1) < 1e-9 and p3.Shape.isInside(V(0, 10, 5), 1e-6, True) is not None
    d = ax.Placement.Rotation.multVec(V(0, 0, 1))
    assert abs(abs(d.dot(V(-10, 10, 5).normalize())) - 1) < 1e-9
    da = ca.Placement.Rotation.multVec(V(0, 0, 1))
    assert abs(abs(da.z) - 1) < 1e-9 and abs(ca.Placement.Base.x - 30) < 1e-9 and abs(ca.Placement.Base.y - 20) < 1e-9
    assert abs(cp.Placement.Base.x - 30) < 1e-9 and abs(cp.Placement.Base.y - 20) < 1e-9
    assert ip.Placement.Base.Length < 1e-9, ip.Placement.Base
    assert (cs.Placement.Base - V(10, 0, 0)).Length < 1e-9
    _ = Part


# ---------------------------------------------------------------- 4.6 测量

def _task_ok():
    """点任务面板的“确定”。"""
    from PySide import QtCore

    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    import FreeCADGui as Gui

    boxes = [b for b in Gui.getMainWindow().findChildren(_W().QDialogButtonBox) if b.isVisible()]
    for bb in boxes:
        ok = bb.button(_W().QDialogButtonBox.Ok) or bb.button(_W().QDialogButtonBox.Save) or bb.button(_W().QDialogButtonBox.Apply)
        if ok is not None and ok.isVisible():
            QtTest.QTest.mouseClick(ok, QtCore.Qt.LeftButton)
            pump(0.5)
            return True
    return False


def _measure(doc, picks):
    """选几何（[(对象, 子元素)]），点命令区“测量”，按“确定”：返回新建的测量对象。"""
    import FreeCADGui as Gui

    before = set(o.Name for o in doc.Objects)
    Gui.Selection.clearSelection()
    for o, sub in picks:  # 先选，再点“测量”（面板打开时读当前选择）
        Gui.Selection.addSelection(doc.Name, o.Name, sub)
        pump(0.3)
    _click("evaluate", "Std_Measure")
    pump(0.5)
    assert _task_ok(), "测量面板没有“确定”"
    doc.recompute()
    if Gui.Control.activeDialog():  # 存了测量后面板还开着（继续测下一个）：关掉
        Gui.Control.closeDialog()
        pump(0.3)
    new = [o for o in doc.Objects if o.Name not in before and o.TypeId.startswith("Measure::")]
    assert new, picks
    return new[-1]


def test_measure_values(_clean):
    """统一测量（命令区点“测量”、选几何、确定）：点到点 13、平行面距离 5、边长 20、两面夹角 90° / 45°、面积 200、
    圆弧半径 10。"""
    import Part

    doc = new_doc("Meas")
    pa, pb = doc.addObject("Part::Vertex", "A"), doc.addObject("Part::Vertex", "B")
    pb.X, pb.Y, pb.Z = 3, 4, 12
    box = doc.addObject("Part::Box", "Box")
    box.Length, box.Width, box.Height = 20, 10, 5
    wedge = doc.addObject("Part::Feature", "Wedge")
    wedge.Shape = Part.makeBox(10, 10, 10, V(40, 0, 0)).cut(
        Part.makeBox(30, 30, 30, V(40, 0, 10)).rotated(V(40, 0, 10), V(0, 1, 0), 45))
    cyl = doc.addObject("Part::Cylinder", "Cyl")
    cyl.Radius, cyl.Height = 10, 5
    cyl.Placement.Base = V(80, 0, 0)
    doc.recompute()
    m = _measure(doc, [(pa, "Vertex1"), (pb, "Vertex1")])
    assert abs(m.Distance.Value - 13) < 1e-9, m.TypeId
    bot = _faces(box.Shape, lambda f: abs(f.CenterOfMass.z) < 1e-9)[0]
    top = _faces(box.Shape, lambda f: abs(f.CenterOfMass.z - 5) < 1e-9)[0]
    m = _measure(doc, [(box, bot), (box, top)])
    assert abs(m.Distance.Value - 5) < 1e-9, m.TypeId
    e20 = ["Edge%d" % (i + 1) for i, e in enumerate(box.Shape.Edges) if abs(e.Length - 20) < 1e-9][0]
    m = _measure(doc, [(box, e20)])
    assert abs(m.Length.Value - 20) < 1e-9, m.TypeId
    side = _faces(box.Shape, lambda f: abs(f.CenterOfMass.x) < 1e-9)[0]
    m = _measure(doc, [(box, top), (box, side)])
    assert abs(m.Angle.Value - 90) < 1e-9, m.TypeId
    wt = _faces(wedge.Shape, lambda f: abs(f.normalAt(0, 0).z) < 1e-9 and abs(f.normalAt(0, 0).x + 1) < 1e-9)
    wsl = _faces(wedge.Shape, lambda f: abs(abs(f.normalAt(0, 0).x) - math.sqrt(0.5)) < 1e-9)
    m = _measure(doc, [(wedge, wsl[0]), (wedge, wt[0])])
    assert abs(m.Angle.Value - 45) < 1e-9 or abs(m.Angle.Value - 135) < 1e-9, m.Angle
    m = _measure(doc, [(box, top)])
    assert abs(m.Area.Value - 200) < 1e-9, m.TypeId
    ce = ["Edge%d" % (i + 1) for i, e in enumerate(cyl.Shape.Edges) if isinstance(e.Curve, Part.Circle)][0]
    m = _measure(doc, [(cyl, ce)])
    r = getattr(m, "Radius", None)
    assert r is not None and abs(r.Value - 10) < 1e-9, m.TypeId


# ---------------------------------------------------------------- 2.2 草图颜色、2.6 检查 / 修复草图

def test_sketch_colours_solidworks_convention(_clean):
    """新装的问渠：草图欠定义蓝、完全定义黑（FreeCAD 参数里存 0xRRGGBBAA）。"""
    import FreeCAD

    from wenquest import defaults

    pump(4.5)  # 首次启动 FreeCAD 套主题以后，问渠再看一次颜色
    g = FreeCAD.ParamGet(defaults.VIEW)
    assert g.GetUnsigned("SketchEdgeColor") == 0x0000FFFF
    assert g.GetUnsigned("FullyConstraintElementColor") == 0x000000FF
    assert g.GetUnsigned("SketchVertexColor") == 0x0000FFFF


def test_check_and_repair_sketch_from_ribbon(_clean):
    """矩形 20 × 10 留 0.005 的缺口，外加一条重复线、一条零长度线：检查草图报出三处，修复后检查通过，能拉伸 5 → 体积 = 面积 × 5。"""
    import FreeCADGui as Gui
    import Part

    from wenquest import sketchcheck

    doc = new_doc("Chk")
    body, sk = rect_sketch(doc, 20, 10)
    for c in list(range(len(sk.Constraints)))[::-1]:
        if sk.Constraints[c].Type == "Coincident" and sk.Constraints[c].First == 3:
            sk.delConstraint(c)
    doc.recompute()
    sk.moveGeometry(3, 2, V(0, 0.005, 0), False)
    sk.addGeometry(Part.LineSegment(V(0, 0, 0), V(20, 0, 0)))          # 重复线
    sk.addGeometry(Part.LineSegment(V(5, 5, 0), V(5 + 1e-9, 5, 0)))    # 零长度线
    doc.recompute()
    seen = []
    old = dict(sketchcheck.ASK)
    try:
        sketchcheck.ASK.update(kind=lambda: "extrude", info=seen.append)
        Gui.ActiveDocument.setEdit(sk)
        pump(0.5)
        _click("sketch", "WQ_CheckSketch")
        rep = seen[-1]
        types = {i["type"] for i in sketchcheck.check(sk)}
        assert {"open", "overlap", "zero"} <= types, rep
        assert "0.005" in rep and ("可修复" in rep or "repairable" in rep)
        _click("sketch", "WQ_RepairSketch")
        assert ("1" in seen[-1]) and sketchcheck.check(sk) == [], seen[-1]
        Gui.ActiveDocument.resetEdit()
        pump(0.3)
        doc.recompute()
        face = Part.Face(Part.Wire(Part.__sortEdges__(sk.Shape.Edges)))
        p = _pad(doc, body, sk, Length=5)
        assert p.isValid() and abs(p.Shape.Volume - face.Area * 5) < 1e-6 and abs(face.Area - 200) < 0.1
    finally:
        sketchcheck.ASK.update(old)
