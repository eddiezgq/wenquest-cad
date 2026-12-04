"""第 3b 轮（细则-对标SW-3b）：求解器原生的高级配合。要打了 3b 补丁的问渠 CAD（官方 FreeCAD 跳过）。"""

import math
import os
import tempfile

import pytest

from fcutil import close_all, new_doc, pump

import test_assembly_gui as T

pytestmark = pytest.mark.gui


def _supported():
    from wenquest import nativemates

    return nativemates.supported()


@pytest.fixture(autouse=True)
def _clean():
    if not _supported():
        pytest.skip("求解器没有 3b 补丁（官方 FreeCAD）")
    close_all()
    yield
    close_all()


def _box(doc, name, l, w, h, at=(0, 0, 0)):
    import FreeCAD

    b = doc.addObject("Part::Box", name)
    b.Length, b.Width, b.Height = l, w, h
    b.Placement.Base = FreeCAD.Vector(*at)
    return b


def _link(asm, name, obj, at=(0, 0, 0)):
    import FreeCAD

    k = asm.newObject("App::Link", name)
    k.LinkedObject = obj
    k.Placement.Base = FreeCAD.Vector(*at)
    return k


def _edge_along(shape, direction, through=None):
    """形体上方向为 direction 的直线边名（through 给定时边要过这一点所在的线）。"""
    import FreeCAD

    d = FreeCAD.Vector(*direction)
    for i, e in enumerate(shape.Edges):
        if "Line" not in e.Curve.TypeId:
            continue
        v = e.Vertexes[-1].Point - e.Vertexes[0].Point
        if abs(abs(v.normalize().dot(d)) - 1) < 1e-9:
            if through is None or (e.Vertexes[0].Point - FreeCAD.Vector(*through)).cross(v).Length < 1e-6:
                return "Edge{}".format(i + 1)
    raise LookupError(direction)


def _view(top=True):
    import FreeCADGui as Gui

    v = Gui.ActiveDocument.ActiveView
    v.viewTop() if top else v.viewIsometric()
    v.fitAll()
    pump(0.3)
    return v


def _drag_world(asm, pts, mod=None):
    """装配编辑状态下真鼠标事件：在世界坐标 pts[0] 按下，依次移过各点，最后一点松开。"""
    import FreeCAD
    import FreeCADGui as Gui
    from PySide import QtCore, QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest

    Gui.ActiveDocument.setEdit(asm)
    pump(0.3)
    v = _view()  # 进编辑状态后再定视图（同第三轮的拖动测试）
    vp = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget)
          if w.metaObject().className() == "Gui::View3DInventorViewer"][-1]
    vp = vp.viewport() if hasattr(vp, "viewport") else vp
    mod = mod if mod is not None else QtCore.Qt.NoModifier

    def scr(p):
        x, y = v.getPointOnViewport(FreeCAD.Vector(*p))
        r = vp.devicePixelRatioF() if hasattr(vp, "devicePixelRatioF") else 1.0
        return QtCore.QPoint(int(x / r), int(vp.height() - y / r))

    QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, mod, scr(pts[0]))
    pump(0.1)
    for p3 in pts[1:]:
        p = scr(p3)
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)),
                               QtCore.Qt.NoButton, QtCore.Qt.LeftButton, mod)
        QtWidgets.QApplication.sendEvent(vp, ev)
        pump(0.03)
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, mod, scr(pts[-1]))
    pump(0.3)
    Gui.ActiveDocument.resetEdit()
    pump(0.2)


def _top(link):
    """链接零件（按世界坐标的包围盒）顶面中心，俯视时按得到。"""
    import FreeCAD

    sh = link.LinkedObject.Shape.copy()
    sh.transformShape(link.Placement.toMatrix())
    bb = sh.BoundBox
    return FreeCAD.Vector((bb.XMin + bb.XMax) / 2, (bb.YMin + bb.YMax) / 2, bb.ZMax)


def _line(a, b, n=30):
    return [tuple(a[k] + (b[k] - a[k]) * i / n for k in range(3)) for i in range(n + 1)]


# ---------------------------------------------------------------- 线性耦合
def _two_rails(doc):
    """接地的两条沿 x 的滑轨（y = 0、y = 40），滑块 A、B 各在一条上（边对边的滑动配合）。"""
    from wenquest import mates

    rail = _box(doc, "RailPart", 200, 2, 2)
    a = _box(doc, "APart", 10, 10, 10)
    b = _box(doc, "BPart", 10, 10, 10)
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    G = _link(asm, "G", rail, (-100, -2, 0))
    G2 = _link(asm, "G2", rail, (-100, 38, 0))
    A = _link(asm, "A", a, (20, 0, 0))
    B = _link(asm, "B", b, (-30, 40, 0))
    for o in (rail, a, b):
        o.Visibility = False
    doc.recompute()
    T._ground(asm, G)
    T._ground(asm, G2)
    ex = _edge_along(rail.Shape, (1, 0, 0), (0, 2, 0))
    for r, k in ((G, A), (G2, B)):
        mates.new_joint(asm, "Slider", T._ref(asm, r.Name + "." + ex),
                        T._ref(asm, k.Name + "." + _edge_along(a.Shape, (1, 0, 0), (0, 0, 0))))
    A.Placement.Base.x, B.Placement.Base.x = 20, -30
    doc.recompute()
    asm.solve()
    return asm, G, A, B, a, b


def test_linear_coupler_ratio_two_in_a_real_drag():
    """两个滑块都沿 x：B 走的 = 2 × A 走的；真鼠标拖 A，再拖 B（耦合是双向的）。"""
    from wenquest import nativemates

    doc = new_doc("Coupler")
    asm, G, A, B, a, b = _two_rails(doc)
    m = nativemates.linear_coupler(asm, T._ref(asm, "A." + T._face_at(a.Shape, (1, 0, 0), 10)),
                                   T._ref(asm, "G.Face1"),
                                   T._ref(asm, "B." + T._face_at(b.Shape, (1, 0, 0), 10)),
                                   T._ref(asm, "G2.Face1"), 2.0)
    assert m.WQMateType == "LinearCoupler"
    x0, y0 = A.Placement.Base.x, B.Placement.Base.x
    t = _top(A)
    _drag_world(asm, _line(tuple(t), (t.x + 10, t.y, t.z)))
    dx, dy = A.Placement.Base.x - x0, B.Placement.Base.x - y0
    assert dx > 5
    assert abs(dy - 2 * dx) < 1e-6, (dx, dy)
    y1 = B.Placement.Base.x
    t = _top(B)
    _drag_world(asm, _line(tuple(t), (t.x - 15, t.y, t.z)))
    assert abs((B.Placement.Base.x - y0) - 2 * (A.Placement.Base.x - x0)) < 1e-6
    assert B.Placement.Base.x < y1 - 5


# ---------------------------------------------------------------- 对称、宽度
def _sym_assembly(doc):
    from wenquest import mates

    g = _box(doc, "GroundPart", 2, 40, 30)
    box = _box(doc, "BlockPart", 10, 10, 10)
    rail = _box(doc, "RailPart", 200, 2, 2)
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    M = _link(asm, "Mid", g, (-2, -15, 0))   # 右面 x = 0 是对称面
    R = _link(asm, "Rail", rail, (-100, -2, 0))
    B = _link(asm, "B", box, (10, 0, 0))
    C = _link(asm, "C", box, (-40, 0, 0))
    for o in (g, box, rail):
        o.Visibility = False
    doc.recompute()
    T._ground(asm, M)
    T._ground(asm, R)
    ex = _edge_along(rail.Shape, (1, 0, 0), (0, 2, 0))
    for k in (B, C):  # B、C 都在沿 x 的滑轨上
        mates.new_joint(asm, "Slider", T._ref(asm, "Rail." + ex),
                        T._ref(asm, k.Name + "." + _edge_along(box.Shape, (1, 0, 0), (0, 0, 0))))
    B.Placement.Base.x, C.Placement.Base.x = 10, -40
    doc.recompute()
    asm.solve()
    return asm, M, B, C, g, box


def test_symmetric_works_both_ways():
    """B 左面在 x = 10，C 右面跟到 −10；真鼠标拖 C 到更左，B 跟着到右边（第三轮做不到）。"""
    from wenquest import nativemates

    doc = new_doc("Sym3b")
    asm, M, B, C, g, box = _sym_assembly(doc)
    nativemates.symmetric(asm, T._ref(asm, "Mid." + T._face_at(g.Shape, (1, 0, 0), 2)),
                          T._ref(asm, "B." + T._face_at(box.Shape, (-1, 0, 0), 0)),
                          T._ref(asm, "C." + T._face_at(box.Shape, (1, 0, 0), 10)))
    assert abs(B.Placement.Base.x + (C.Placement.Base.x + 10)) < 1e-6
    _view()
    cx = C.Placement.Base.x
    _drag_world(asm, _line((cx + 5, 5, 10), (cx - 15, 5, 10)))
    assert C.Placement.Base.x < cx - 5
    assert abs(B.Placement.Base.x + (C.Placement.Base.x + 10)) < 1e-6
    bx = B.Placement.Base.x
    _drag_world(asm, _line((bx + 5, 5, 10), (bx + 20, 5, 10)))
    assert B.Placement.Base.x > bx + 5
    assert abs(B.Placement.Base.x + (C.Placement.Base.x + 10)) < 1e-6


def test_width_is_native_and_follows_the_groove():
    """凸台在 16 宽的槽里两边各 3；槽改 20 宽，两边各 5（没有第三轮的距离重算）；拖凸台也保持居中。"""
    import FreeCAD

    from wenquest import mates, nativemates

    doc = new_doc("Width3b")
    wl = _box(doc, "WallL", 10, 20, 10)
    wr = _box(doc, "WallR", 10, 20, 10, (26, 0, 0))
    u = doc.addObject("Part::MultiFuse", "Channel")
    u.Shapes = [wl, wr]
    tab = _box(doc, "TabPart", 10, 20, 10)
    rail = _box(doc, "RailPart", 60, 2, 2)
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    G = _link(asm, "Groove", u)
    R = _link(asm, "Rail", rail, (-10, -2, 0))
    Tb = _link(asm, "Tab", tab, (11, 0, 0))
    for o in (wl, wr, u, tab, rail):
        o.Visibility = False
    doc.recompute()
    T._ground(asm, G)
    T._ground(asm, R)
    mates.new_joint(asm, "Slider", T._ref(asm, "Rail." + _edge_along(rail.Shape, (1, 0, 0), (0, 2, 0))),
                    T._ref(asm, "Tab." + _edge_along(tab.Shape, (1, 0, 0), (0, 0, 0))))
    Tb.Placement.Base.x = 11
    doc.recompute()
    asm.solve()
    m = nativemates.width(asm, [T._ref(asm, "Groove." + T._face_at(u.Shape, (1, 0, 0), 10)),
                                T._ref(asm, "Groove." + T._face_at(u.Shape, (-1, 0, 0), 26))],
                          [T._ref(asm, "Tab." + T._face_at(tab.Shape, (-1, 0, 0), 0)),
                           T._ref(asm, "Tab." + T._face_at(tab.Shape, (1, 0, 0), 10))])
    assert m.WQMateType == "Width" and not mates._joints(asm)[-1].Label.startswith("宽度")
    assert abs(Tb.Placement.Base.x - 13.0) < 1e-6
    _view()
    _drag_world(asm, _line((18, 10, 10), (30, 10, 10)))
    assert abs(Tb.Placement.Base.x - 13.0) < 1e-6
    wr.Placement.Base = FreeCAD.Vector(30, 0, 0)  # 槽改 20 宽
    doc.recompute()
    pump(0.3)
    assert abs(Tb.Placement.Base.x - 15.0) < 1e-6, Tb.Placement


# ---------------------------------------------------------------- 只限距离、只限夹角
def test_limit_distance_only_limits_the_distance():
    """滑块和板之间没有别的配合：真鼠标往外拖停在 30、往回停在 10；侧移照样能动（第三轮做不到）。"""
    from wenquest import mates, nativemates

    doc = new_doc("LimD3b")
    plate = _box(doc, "PlatePart", 100, 60, 5)
    blk = _box(doc, "BlockPart", 10, 10, 10)
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    P = _link(asm, "Plate", plate)
    Bk = _link(asm, "Block", blk, (40, 20, 5))
    plate.Visibility = blk.Visibility = False
    doc.recompute()
    T._ground(asm, P)  # 滑块和板之间只有问渠只限距离，没有 FreeCAD 配合
    m = nativemates.limit_distance(asm, T._ref(asm, "Plate." + T._face_at(plate.Shape, (-1, 0, 0), 0)),
                                   T._ref(asm, "Block." + T._face_at(blk.Shape, (-1, 0, 0), 0)), 10, 30)
    assert abs(nativemates.signed_distance(m) - 30.0) < 1e-6  # 原来 40，挪进范围
    assert not [j for j in mates._joints(asm) if j.JointType == "Slider"]
    y = Bk.Placement.Base.y
    t = _top(Bk)
    _drag_world(asm, _line(tuple(t), (t.x + 35, t.y + 15, t.z)))
    assert abs(nativemates.signed_distance(m) - 30.0) < 1e-3
    assert Bk.Placement.Base.y > y + 10  # 侧移不受限
    t = _top(Bk)
    _drag_world(asm, _line(tuple(t), (t.x - 45, t.y, t.z)))
    assert abs(nativemates.signed_distance(m) - 10.0) < 1e-3


def test_limit_angle_without_a_revolute():
    """门和底座之间只有球铰（没有转动配合），两面法向夹角限在 0–90°：真鼠标推门，夹角不出范围。"""
    from wenquest import mates, nativemates

    doc = new_doc("LimA3b")
    base = _box(doc, "BasePart", 60, 60, 5)
    door = _box(doc, "DoorPart", 40, 2, 30)
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    Bs = _link(asm, "Base", base)
    _link(asm, "Door", door, (10, 29, 5))
    base.Visibility = door.Visibility = False
    doc.recompute()
    T._ground(asm, Bs)
    mates.new_joint(asm, "Revolute", T._ref(asm, "Base." + T._face_at(base.Shape, (0, 0, 1), 5)),
                    T._ref(asm, "Door." + T._face_at(door.Shape, (0, 0, -1), 0)))
    rev = mates._joints(asm)[-1]
    rev.JointType = "Ball"  # 只留球铰：没有转轴
    doc.recompute()
    asm.solve()
    m = nativemates.limit_angle(asm, T._ref(asm, "Base." + T._face_at(base.Shape, (0, -1, 0), 0)),
                                T._ref(asm, "Door." + T._face_at(door.Shape, (0, -1, 0), 0)), 0, 90)
    assert not [j for j in mates._joints(asm) if j.JointType == "Revolute"]
    _view()
    pts = [(30 + 18 * math.cos(math.radians(t)), 30 + 18 * math.sin(math.radians(t)), 35) for t in range(0, 181, 5)]
    _drag_world(asm, pts)
    assert nativemates.angle_between(m) <= 90.0 + 1e-3


# ---------------------------------------------------------------- 路径
def _track(doc, asm_name="Assembly"):
    """接地的圆轨道 R = 50（Part::Circle，一条边）+ 一个小方块；返回 (asm, 轨道链接, 方块链接, 方块)。"""
    circ = doc.addObject("Part::Circle", "TrackPart")
    circ.Radius = 50
    blk = _box(doc, "CarPart", 4, 4, 4)
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", asm_name)
    Tr = _link(asm, "Track", circ)
    Car = _link(asm, "Car", blk, (60, 10, 0))
    circ.Visibility = blk.Visibility = False
    doc.recompute()
    T._ground(asm, Tr)
    return asm, Tr, Car, blk


def _car_point(Car):
    """配合用的点：方块的 Vertex1（自己坐标里 (0, 0, 4)）在世界里的位置。"""
    return Car.Placement.multVec(Car.LinkedObject.Shape.Vertexes[0].Point)


def test_path_point_on_a_circle_driven_by_distance():
    """方块的角点在 R = 50 的圆上；按沿路径距离 78.540（四分之一圆）驱动，点到 (0, 50, 0)（误差 < 1e-4 mm）。"""
    from wenquest import nativemates

    doc = new_doc("Path3b")
    asm, Tr, Car, blk = _track(doc)
    m = nativemates.path(asm, T._ref(asm, "Car.Vertex1"), [T._ref(asm, "Track.Edge1")])
    assert abs(m.PathLength - 2 * math.pi * 50) < 1e-6
    p = _car_point(Car)
    assert abs(math.hypot(p.x, p.y) - 50.0) < 1e-4 and abs(p.z) < 1e-6
    m.PathDrive, m.PathDistance = True, 50 * math.pi / 2
    pump(0.2)
    p = _car_point(Car)
    # Part::Circle 从 (50, 0) 开始逆时针：四分之一圆在 (0, 50)
    assert (p - __import__("FreeCAD").Vector(0, 50, 0)).Length < 1e-4, p


def test_path_follow_and_drag_stays_on_the_curve():
    """跟随路径：方块的 z 和切线夹角 < 0.01°；真鼠标拖方块，点不离开圆。"""
    import FreeCAD

    from wenquest import nativemates

    doc = new_doc("PathF3b")
    asm, Tr, Car, blk = _track(doc)
    nativemates.path(asm, T._ref(asm, "Car.Vertex1"), [T._ref(asm, "Track.Edge1")], follow=True)
    p = _car_point(Car)
    t = FreeCAD.Vector(-p.y, p.x, 0).normalize()
    z = Car.Placement.Rotation.multVec(FreeCAD.Vector(0, 0, 1))
    assert math.degrees(math.acos(min(1.0, abs(z.dot(t))))) < 0.01
    t = _top(Car)
    _drag_world(asm, _line(tuple(t), (0, 70, t.z)))
    p = _car_point(Car)
    assert abs(math.hypot(p.x, p.y) - 50.0) < 1e-4
    assert p.y > 20  # 拖着沿圆走了


def test_path_follows_an_edited_curve():
    """路径曲线改了（半径 50 → 40），重算后点还在新曲线上。"""
    from wenquest import mates, nativemates

    doc = new_doc("PathE3b")
    asm, Tr, Car, blk = _track(doc)
    mates.install()
    nativemates.path(asm, T._ref(asm, "Car.Vertex1"), [T._ref(asm, "Track.Edge1")])
    doc.getObject("TrackPart").Radius = 40
    doc.recompute()
    pump(0.3)
    p = _car_point(Car)
    assert abs(math.hypot(p.x, p.y) - 40.0) < 1e-4


# ---------------------------------------------------------------- 存盘重开、旧文件
def test_saved_and_reopened_gives_the_same_result():
    import FreeCAD

    from wenquest import nativemates

    doc = new_doc("Reopen3b")
    asm, G, A, B, a, b = _two_rails(doc)
    nativemates.linear_coupler(asm, T._ref(asm, "A." + T._face_at(a.Shape, (1, 0, 0), 10)),
                               T._ref(asm, "G.Face1"),
                               T._ref(asm, "B." + T._face_at(b.Shape, (1, 0, 0), 10)),
                               T._ref(asm, "G2.Face1"), 2.0)
    path = os.path.join(tempfile.mkdtemp(), "coupler.FCStd")
    doc.saveAs(path)
    FreeCAD.closeDocument(doc.Name)
    pump(0.2)
    doc = FreeCAD.openDocument(path)
    pump(0.3)
    asm = doc.getObject("Assembly")
    A, B = doc.getObject("A"), doc.getObject("B")
    m = nativemates.mates_of(asm)[0]
    assert m.WQMateType == "LinearCoupler" and abs(m.Ratio - 2.0) < 1e-12
    x0, y0 = A.Placement.Base.x, B.Placement.Base.x
    A.Placement.Base.x = x0 + 4  # 挪 A 后求解：B 跟着（拖动和求解是同一套方程）
    asm.solve()
    assert abs((B.Placement.Base.x - y0) - 2 * (A.Placement.Base.x - x0)) < 1e-6


def test_round_three_width_is_migrated():
    """第三轮的宽度（距离配合 + 程序重算）打开后换成原生宽度，位置不变。"""
    from wenquest import mates, nativemates

    doc = new_doc("Migrate3b")
    wl = _box(doc, "WallL", 10, 20, 10)
    wr = _box(doc, "WallR", 10, 20, 10, (26, 0, 0))
    u = doc.addObject("Part::MultiFuse", "Channel")
    u.Shapes = [wl, wr]
    tab = _box(doc, "TabPart", 10, 20, 10)
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    G = _link(asm, "Groove", u)
    Tb = _link(asm, "Tab", tab, (11, 0, 0))
    for o in (wl, wr, u, tab):
        o.Visibility = False
    doc.recompute()
    T._ground(asm, G)
    mates.width_mate(asm, [T._ref(asm, "Groove." + T._face_at(u.Shape, (1, 0, 0), 10)),
                           T._ref(asm, "Groove." + T._face_at(u.Shape, (-1, 0, 0), 26))],
                     [T._ref(asm, "Tab." + T._face_at(tab.Shape, (-1, 0, 0), 0)),
                      T._ref(asm, "Tab." + T._face_at(tab.Shape, (1, 0, 0), 10))])
    assert abs(Tb.Placement.Base.x - 13.0) < 1e-6
    assert nativemates.migrate(asm) == 1
    assert not [j for j in mates._joints(asm) if mates.mate_data(j).get("kind") == "width"]
    assert [m.WQMateType for m in nativemates.mates_of(asm)] == ["Width"]
    assert abs(Tb.Placement.Base.x - 13.0) < 1e-6
