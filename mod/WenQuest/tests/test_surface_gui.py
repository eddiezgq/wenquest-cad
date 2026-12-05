"""第七轮（细则-对标SW-7）：曲面造型 9.1、曲面编辑 9.2、曲率与斑马纹 9.3。数值和手算对照。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui

PI = math.pi


@pytest.fixture(autouse=True)
def _clean():
    yield
    from wenquest import surfeval

    surfeval.hide_all()
    close_all()


@pytest.fixture(autouse=True)
def _start():
    close_all()


def V(*a):
    import FreeCAD

    return FreeCAD.Vector(*a)


def _sketch(doc, name, geos, base=(0, 0, 0), rot=None):
    """草图平面过 base（rot 定方向）；geos 是全局坐标的 Part 几何，画进草图。"""
    import FreeCAD

    sk = doc.addObject("Sketcher::SketchObject", name)
    sk.Placement = FreeCAD.Placement(V(*base), rot if rot is not None else FreeCAD.Rotation())
    inv = sk.Placement.inverse()
    for g in geos:
        g = g.copy()
        g.transform(inv.toMatrix())
        sk.addGeometry(g)
    doc.recompute()
    return sk


def _poly(doc, name, pts, closed=True, rot=None):
    import Part

    n = len(pts) if closed else len(pts) - 1
    return _sketch(doc, name, [Part.LineSegment(V(*pts[i]), V(*pts[(i + 1) % len(pts)])) for i in range(n)],
                   pts[0], rot)


def _circle(doc, name, r, c=(0, 0, 0), normal=(0, 0, 1)):
    import FreeCAD
    import Part

    rot = FreeCAD.Rotation(V(0, 0, 1), V(*normal))
    return _sketch(doc, name, [Part.Circle(V(*c), V(*normal), r)], c, rot)


def XZ():
    import FreeCAD

    return FreeCAD.Rotation(V(1, 0, 0), 90)  # 草图 X → 全局 X，草图 Y → 全局 Z


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1.0, abs(b))


# ---------------------------------------------------------------- 1 造型曲面（9.1）
def test_extruded_surface_area():
    from wenquest import surfaces

    doc = new_doc()
    sk = _poly(doc, "Rect", [(0, 0, 0), (50, 0, 0), (50, 30, 0), (0, 30, 0)])
    o = surfaces.extruded_surface(doc, sk, 20)
    assert close(o.Shape.Area, (50 + 30) * 2 * 20)
    assert not o.Shape.Solids and o.Label in ("拉伸曲面", "Extruded Surface")
    import Part

    sk.deleteAllGeometry()  # 改草图（60 × 30），曲面跟着重算
    pts = [V(0, 0, 0), V(60, 0, 0), V(60, 30, 0), V(0, 30, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    doc.recompute()
    assert close(o.Shape.Area, (60 + 30) * 2 * 20)


def test_revolved_surface_cylinder_and_torus():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    line = _sketch(doc, "Gen", [Part.LineSegment(V(20, 0, 0), V(20, 0, 50))], rot=XZ())
    o = surfaces.revolved_surface(doc, line)  # 绕草图竖轴 = 全局 Z
    assert close(o.Shape.Area, 2 * PI * 20 * 50)
    circ = _sketch(doc, "Ring", [Part.Circle(V(30, 0, 0), V(0, -1, 0), 10)], rot=XZ())
    t = surfaces.revolved_surface(doc, circ)
    assert close(t.Shape.Area, 2 * PI * 30 * 2 * PI * 10)  # 帕普斯：11843.525
    assert not t.Shape.Solids


def test_revolved_surface_axis_link():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    sk = _sketch(doc, "Gen", [Part.LineSegment(V(20, 0, 0), V(20, 0, 50))], rot=XZ())
    ax = _sketch(doc, "Axis", [Part.LineSegment(V(0, 0, 0), V(0, 0, 10))], rot=XZ())
    o = surfaces.revolved_surface(doc, sk, 180, (ax, ["Edge1"]))
    assert close(o.Shape.Area, PI * 20 * 50)


def test_lofted_surface_frustum():
    from wenquest import surfaces

    doc = new_doc()
    c1 = _circle(doc, "C1", 20)
    c2 = _circle(doc, "C2", 10, (0, 0, 30))
    o = surfaces.lofted_surface(doc, [c1, c2], ruled=True)
    assert close(o.Shape.Area, PI * 30 * math.sqrt(100 + 900), 1e-5)  # 2980.376


def test_swept_surface_tube():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    prof = _circle(doc, "Prof", 5, (0, 0, 0), (1, 0, 0))
    path = _sketch(doc, "Path", [Part.LineSegment(V(0, 0, 0), V(100, 0, 0))])
    o = surfaces.swept_surface(doc, prof, path)
    assert close(o.Shape.Area, 2 * PI * 5 * 100, 1e-5)
    assert not o.Shape.Solids


def test_planar_and_boundary_surface():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    sk = _poly(doc, "Rect", [(0, 0, 0), (50, 0, 0), (50, 30, 0), (0, 30, 0)])
    p = surfaces.planar_surface(doc, [sk])
    assert close(p.Shape.Area, 1500)
    # 边界曲面：空间四条边（两条直线 + 两条圆弧）
    a = Part.Arc(V(0, 0, 0), V(25, 0, 10), V(50, 0, 0))
    b = Part.Arc(V(0, 40, 0), V(25, 40, 10), V(50, 40, 0))
    e = doc.addObject("Part::Feature", "Edges")
    e.Shape = Part.makeCompound([a.toShape(), Part.makeLine(V(50, 0, 0), V(50, 40, 0)), b.toShape(),
                                 Part.makeLine(V(0, 40, 0), V(0, 0, 0))])
    doc.recompute()
    o = surfaces.boundary_surface(doc, [(e, "Edge1"), (e, "Edge2"), (e, "Edge3"), (e, "Edge4")])
    f = o.Shape.Faces[0]
    for ed in e.Shape.Edges:  # 四条边都在曲面边界上
        for k in range(5):
            q = ed.valueAt(ed.FirstParameter + k / 4 * (ed.LastParameter - ed.FirstParameter))
            assert min(fe.distToShape(Part.Vertex(q))[0] for fe in f.Edges) < 1e-6


# ---------------------------------------------------------------- 2 曲面编辑（9.2）
def _feature(doc, name, shape):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    doc.recompute()
    return o


def test_offset_surface_sphere_cylinder():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    sph = _feature(doc, "Sph", Part.makeSphere(25).Faces[0])
    o = surfaces.offset_surface(doc, [(sph, [])], 5)
    assert close(o.Shape.Area, 4 * PI * 30 ** 2)  # 11309.734
    cyl = _feature(doc, "Cyl", Part.makeCylinder(20, 50))
    o2 = surfaces.offset_surface(doc, [(cyl, ["Face1"])], 3)
    assert close(o2.Shape.Area, 2 * PI * 23 * 50)
    o2.Reverse = True
    doc.recompute()
    assert close(o2.Shape.Area, 2 * PI * 17 * 50)


def test_trim_surface_by_plane_and_sketch():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    pl = _feature(doc, "Plane", Part.makePlane(100, 100))
    cut = _feature(doc, "Cut", Part.Plane(V(50, 0, 0), V(1, 0, 1)).toShape(-200, 200, -200, 200))
    t = surfaces.trim_surface(doc, [(pl, [])], cut, V(80, 50, 0))
    assert t.Pieces == 2 and close(t.Shape.Area, 5000)
    assert t.Shape.BoundBox.XMin > 49.999  # 留的是点的那一半
    pl2 = _feature(doc, "Plane2", Part.makePlane(100, 100))
    circ = _circle(doc, "Hole", 20, (50, 50, 0))
    t2 = surfaces.trim_surface(doc, [(pl2, [])], circ, V(5, 5, 0))
    assert close(t2.Shape.Area, 10000 - PI * 400)
    t2.Mode = "Remove"  # 去掉点的那块 → 留圆
    doc.recompute()
    assert close(t2.Shape.Area, PI * 400)


def test_knit_box_faces_into_solid():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    box = Part.makeBox(50, 30, 20)
    objs = [_feature(doc, "F%d" % i, f.copy()) for i, f in enumerate(box.Faces)]
    k = surfaces.knit_surface(doc, [(o, []) for o in objs])
    assert k.Shape.ShapeType == "Shell" and k.Shape.isClosed() and k.Closed and k.Pieces == 1 and k.FreeEdges == 0
    k.MakeSolid = True
    doc.recompute()
    assert k.Shape.ShapeType == "Solid" and close(k.Shape.Volume, 30000)
    # 拿走一张面：缝出来不封闭，照实报，不硬缝
    k2 = surfaces.knit_surface(doc, [(o, []) for o in objs[:5]], make_solid=True)
    assert k2.Shape.ShapeType == "Shell" and not k2.Closed and k2.FreeEdges == 4 and "4" in k2.Status


def test_knit_reports_gap():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    a = _feature(doc, "A", Part.makePlane(10, 10))
    b = _feature(doc, "B", Part.makePlane(10, 10, V(10.5, 0, 0)))  # 缝隙 0.5
    k = surfaces.knit_surface(doc, [(a, []), (b, [])], make_solid=True)
    assert k.Shape.ShapeType != "Solid" and k.Pieces == 2 and close(k.Gap, 0.5) and "0.5" in k.Status
    b.Placement.Base = V(0, 0, 0)  # 挪回来贴上：缝成一张（6 条自由边：外圈）
    b.Shape = Part.makePlane(10, 10, V(10, 0, 0))
    doc.recompute()
    assert k.Pieces == 1 and k.FreeEdges == 6 and not k.Closed


def test_thicken_plane_and_cylinder():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    pl = _feature(doc, "Plane", Part.makePlane(100, 60))
    t = surfaces.thicken(doc, [(pl, [])], 2)
    assert t.Shape.ShapeType == "Solid" and close(t.Shape.Volume, 12000)
    assert close(t.Shape.BoundBox.ZMax, 2) and close(t.Shape.BoundBox.ZMin, 0)  # 沿法向 +Z
    t.Side = "Inside"
    doc.recompute()
    assert close(t.Shape.BoundBox.ZMin, -2) and close(t.Shape.Volume, 12000)
    t.Side = "Both"
    doc.recompute()
    assert close(t.Shape.BoundBox.ZMin, -1) and close(t.Shape.Volume, 12000)
    cyl = _feature(doc, "Cyl", Part.makeCylinder(20, 50))
    t2 = surfaces.thicken(doc, [(cyl, ["Face1"])], 3)
    assert close(t2.Shape.Volume, PI * (23 ** 2 - 20 ** 2) * 50)
    assert t2.Shape.isValid()


def test_filling_and_extend():
    import Part

    from wenquest import surfaces

    doc = new_doc()
    sq = _feature(doc, "Sq", Part.Wire(Part.makePolygon([V(0, 0, 0), V(40, 0, 0), V(40, 40, 5), V(0, 40, 0),
                                                           V(0, 0, 0)])))
    f = surfaces.filled_surface(doc, [(sq, "Edge%d" % i) for i in range(1, 5)])
    face = f.Shape.Faces[0]
    for ed in sq.Shape.Edges:
        assert face.distToShape(Part.Vertex(ed.valueAt((ed.FirstParameter + ed.LastParameter) / 2)))[0] < 1e-3
    pl = _feature(doc, "Plane", Part.makePlane(20, 10))
    e = surfaces.extend_surface(doc, pl, "Face1", 0.5)
    assert e.Shape.Area > 200
    bb, b0 = e.Shape.BoundBox, pl.Shape.BoundBox
    assert bb.XMin < b0.XMin and bb.XMax > b0.XMax and bb.YMin < b0.YMin and bb.YMax > b0.YMax


# ---------------------------------------------------------------- 命令（真点命令区按钮）
def _ribbon_click(cmd):
    from PySide import QtCore, QtGui

    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    from wenquest import ribbon

    r = ribbon.ribbon()
    r.poll()
    pump(0.3)  # 命令区重建时旧页要先真删掉，再找按钮
    r.select("surface")
    pump(0.2)
    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    btns = [b for b in r.page("surface").findChildren(W.QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    assert btns and btns[0].isVisible(), cmd
    assert btns[0].defaultAction().isEnabled(), cmd
    QtTest.QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.3)


def test_surface_page_commands():
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import layout, ribbon, surfaces

    doc = new_doc()
    r = ribbon.ribbon()
    r.poll()
    assert "surface" in r.pages
    for c in layout.commands(layout.SURFACE):
        assert ribbon.available(c), c
    sk = _poly(doc, "Rect", [(0, 0, 0), (50, 0, 0), (50, 30, 0), (0, 30, 0)])
    surfaces.ASK["number"] = lambda *a, **k: 20.0
    try:
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(sk)
        r.poll()
        pump(0.2)
        _ribbon_click("WQ_ExtrudedSurface")
        ext = [o for o in doc.Objects if o.TypeId == "Part::Extrusion"]
        assert ext and close(ext[0].Shape.Area, 3200)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(ext[0], "Face1")
        surfaces.ASK["number"] = lambda *a, **k: 2.0
        r.poll()
        _ribbon_click("WQ_Thicken")
        th = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQThicken"]
        assert th and close(th[0].Shape.Volume, 50 * 20 * 2, 1e-5)
    finally:
        surfaces.ASK["number"] = surfaces._ask_number
    assert FreeCAD.ActiveDocument is doc


# ---------------------------------------------------------------- 3 曲率（9.3）
def test_curvature_sphere_cylinder():
    import Part

    from wenquest import surfeval

    sph = Part.makeSphere(25).Faces[0]
    for p in surfeval.mesh(sph, 1.0)[0][::7]:
        k1, k2, g, m = surfeval.curvatures(sph, p)
        assert close(k1, 1 / 25) and close(k2, 1 / 25) and close(g, 1 / 625) and close(m, 1 / 25)
    cyl = Part.makeCylinder(20, 50).Faces[0]
    for p in surfeval.mesh(cyl, 1.0)[0][::5]:
        k1, k2, g, m = surfeval.curvatures(cyl, p)
        assert close(k1, 1 / 20) and abs(k2) < 1e-9 and abs(g) < 1e-9 and close(m, 1 / 40)
    # 反向面（从里面看的球面）：凹，取负
    rs = sph.reversed()
    assert close(surfeval.curvature(rs, V(25, 0, 0), "Mean"), -1 / 25)


def test_curvature_overlay_colors_and_legend():
    import FreeCADGui as Gui
    import Part

    from wenquest import surfeval

    doc = new_doc()
    o = doc.addObject("Part::Feature", "Sph")
    o.Shape = Part.makeSphere(25)
    doc.recompute()
    before = [m.DiffuseColor for m in o.ViewObject.ShapeAppearance] if hasattr(o.ViewObject, "ShapeAppearance") else None
    ov = surfeval.show(o, None, "curvature", kind="Gauss")
    pump(0.3)
    assert close(ov.data["lo"], 1 / 625) and close(ov.data["hi"], 1 / 625)
    assert len(set(ov.colors)) == 1  # 处处一样：一种颜色
    assert ov.legend is not None and ov.legend.isVisible()
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    mx = ov.legend.findChild(W.QLabel, "max").text()
    assert close(float(mx), 1 / 625, 1e-5)
    root = Gui.ActiveDocument.ActiveView.getSceneGraph()
    assert root.findChild(ov.sep) >= 0
    surfeval.hide(o, "curvature")
    pump(0.2)
    assert root.findChild(ov.sep) < 0 and not surfeval.showing(o, "curvature")
    if before is not None:
        assert [m.DiffuseColor for m in o.ViewObject.ShapeAppearance] == before  # 原来的颜色没动
    # 圆柱面：平均曲率 1/40；高斯 0
    c = doc.addObject("Part::Feature", "Cyl")
    c.Shape = Part.makeCylinder(20, 50)
    doc.recompute()
    ov2 = surfeval.show(c, ["Face1"], "curvature", kind="Mean")
    assert close(ov2.data["lo"], 1 / 40) and close(ov2.data["hi"], 1 / 40)
    ov3 = surfeval.show(c, ["Face1"], "curvature", kind="Gauss")
    assert abs(ov3.data["hi"]) < 1e-9 and abs(ov3.data["lo"]) < 1e-9
    # 整个圆柱（含两个平端面）：平均曲率 0 … 1/40，颜色从蓝到红
    ov4 = surfeval.show(c, None, "curvature", kind="Mean")
    assert abs(ov4.data["lo"]) < 1e-9 and close(ov4.data["hi"], 1 / 40) and len({tuple(round(x, 6) for x in c) for c in ov4.colors}) == 2


def test_curvature_command_toggle():
    import FreeCADGui as Gui
    import Part

    from wenquest import surfeval

    doc = new_doc()
    o = doc.addObject("Part::Feature", "Sph")
    o.Shape = Part.makeSphere(10)
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(o)
    surfeval.ASK["kind"] = lambda: "Mean"
    try:
        Gui.runCommand("WQ_Curvature")
        pump(0.3)
        assert surfeval.showing(o, "curvature")
        Gui.runCommand("WQ_Curvature")  # 再点一次关掉
        pump(0.2)
        assert not surfeval.showing(o, "curvature")
    finally:
        surfeval.ASK["kind"] = surfeval._ask_kind


# ---------------------------------------------------------------- 4 斑马纹（9.3）
def _zebra_at(face, p, d, up):
    from wenquest import surfeval

    return surfeval.zebra_angle(surfeval.normal(face, p), d, up)


def test_zebra_continuity_g0_g1():
    import FreeCAD
    import Part

    d, up = V(0.3, -0.4, -1).normalize(), V(1, 0, 0)  # “上”方向取和折线垂直的方向（条纹和折线平行时看不出断开）
    up = (up - d * up.dot(d)).normalize()
    # 共面两块板：接缝两边条纹值相等
    a = Part.makePlane(50, 50)
    b = Part.makePlane(50, 50, V(50, 0, 0))
    seam = V(50, 25, 0)
    assert abs(_zebra_at(a.Faces[0], seam, d, up) - _zebra_at(b.Faces[0], seam, d, up)) < 1e-9
    # 成 30° 的两块板（G0）：接缝两边条纹值不等（断开）
    c = Part.makePlane(50, 50, V(50, 0, 0))
    c.rotate(V(50, 0, 0), V(0, 1, 0), -30)
    assert abs(_zebra_at(a.Faces[0], seam, d, up) - _zebra_at(c.Faces[0], seam, d, up)) > 5
    # 平板 + 相切圆柱面（G1）：接缝处值相等，但条纹值沿 x 的变化率不等（拐折）
    R = 30.0
    cyl = Part.makeCylinder(R, 50, V(50, 0, R), V(0, 1, 0)).Faces[0].reversed()  # 在 x = 50 处与平板相切；法向朝轴（+Z），和平板一致
    q = V(50, 25, 0)
    assert cyl.distToShape(Part.Vertex(q))[0] < 1e-6
    assert abs(_zebra_at(a.Faces[0], q, d, up) - _zebra_at(cyl, q, d, up)) < 1e-6
    h = 0.5
    th = h / R
    q2 = V(50 + R * math.sin(th), 25, R - R * math.cos(th))
    slope_plane = (_zebra_at(a.Faces[0], q, d, up) - _zebra_at(a.Faces[0], V(50 - h, 25, 0), d, up)) / h
    slope_cyl = (_zebra_at(cyl, q2, d, up) - _zebra_at(cyl, q, d, up)) / h
    assert abs(slope_plane) < 1e-9 and abs(slope_cyl) > 0.1
    assert FreeCAD is not None


def test_zebra_overlay_follows_real_mouse_drag():
    import FreeCADGui as Gui
    import Part
    from PySide import QtCore, QtGui

    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    from wenquest import surfeval

    doc = new_doc()
    o = doc.addObject("Part::Feature", "Cyl")
    o.Shape = Part.makeCylinder(20, 50)
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    pump(0.3)
    ov = surfeval.show(o, ["Face1"], "zebra", width=10)
    pump(0.3)
    c0, n0 = list(ov.coords), ov.updates
    d, up = surfeval.camera_dirs(view)
    assert ov.coords == surfeval.zebra_coords(ov.data["normals"], d, up, 10)
    stripes = {surfeval.stripe(s * 20, 10) for s in c0}
    assert stripes == {0, 1}  # 有黑有白
    # 真鼠标：在视图上拖着转（导航风格按 FreeCAD 默认：中键 + 左键 / 或右键拖；这里两种都发）
    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    vp = [w for w in Gui.getMainWindow().findChildren(W.QWidget)
          if w.metaObject().className() == "Gui::View3DInventorViewer"][-1]
    vp = vp.viewport() if hasattr(vp, "viewport") else vp
    cx, cy = vp.width() // 2, vp.height() // 2
    rot0 = view.getCameraOrientation()
    # 导航方式是问渠默认的 SolidWorks 式：按住中键拖 = 转视图
    start = QtCore.QPoint(cx, cy)
    QtTest.QTest.mousePress(vp, QtCore.Qt.MiddleButton, QtCore.Qt.NoModifier, start)
    pump(0.1)
    for k in range(1, 16):
        p = QtCore.QPoint(cx + 10 * k, cy + 4 * k)
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)),
                               QtCore.Qt.NoButton, QtCore.Qt.MiddleButton, QtCore.Qt.NoModifier)
        W.QApplication.sendEvent(vp, ev)
        pump(0.05)
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.MiddleButton, QtCore.Qt.NoModifier, QtCore.QPoint(cx + 150, cy + 60))
    pump(0.5)
    assert view.getCameraOrientation() != rot0, "视图没转"
    assert ov.updates > n0 and ov.coords != c0  # 条纹跟着重算
    d, up = surfeval.camera_dirs(view)
    assert ov.coords == surfeval.zebra_coords(ov.data["normals"], d, up, 10)
    surfeval.hide(o, "zebra")
    pump(0.2)
    assert view.getSceneGraph().findChild(ov.sep) < 0 and ov.sensor is None
