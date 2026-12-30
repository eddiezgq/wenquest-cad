"""第十五轮（细则-对标SW-15）：草图与特征 A 档补齐。草图实体、草图工具真鼠标画；新特征（成形到顶点、薄壁、
多厚度抽壳、检查 / 修复草图）和手算对照；拔模、参考几何、测量核数。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        import FreeCADGui as Gui

        if Gui.ActiveDocument and Gui.ActiveDocument.getInEdit():
            Gui.ActiveDocument.resetEdit()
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


def _QtTest():
    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    return QtTest


SPIN = {}  # 下一次弹出的模态对话框里第一个整数框填多少（正多边形的边数）


def _accept_modal_soon(ms=600):
    """按钮弹出模态对话框（例如正多边形问边数）时，过一会儿填好、按“确定”。"""
    from PySide import QtCore

    def go():
        w = _W().QApplication.activeModalWidget()
        if w is not None and hasattr(w, "accept"):
            print("MODAL", [(sb.objectName(), sb.value()) for sb in w.findChildren(_W().QSpinBox)], flush=True)
            if "int" in SPIN:
                for sb in w.findChildren(_W().QSpinBox):
                    sb.setValue(SPIN.pop("int"))
                    break
            for sb in w.findChildren(_W().QSpinBox):  # 按名字填：{"ColsQuantitySpinBox": 5, …}
                if sb.objectName() in SPIN:
                    sb.setValue(SPIN.pop(sb.objectName()))
            w.accept()
    QtCore.QTimer.singleShot(ms, go)


def _ribbon_click(page, cmd):
    from PySide import QtCore

    from wenquest import ribbon

    r = ribbon.ribbon()
    r.poll()
    pump(0.2)
    r.select(page)
    pump(0.2)
    W = _W()
    btns = [b for b in r.page(page).findChildren(W.QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    assert btns and btns[0].isVisible(), cmd
    assert btns[0].isEnabled(), cmd + " 按钮是灰的"
    _accept_modal_soon()
    _QtTest().QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.8)


class Pointer:
    """在 3D 视图上按模型坐标点鼠标（草图在 XY 平面，俯视）。"""

    def __init__(self, top=True):
        import FreeCADGui as Gui

        W = _W()
        self.v = Gui.ActiveDocument.ActiveView
        d = self.v.getViewDirection()
        if top and max(abs(d.x), abs(d.y), abs(d.z)) < 0.999:        # 26.3 上新文件缺省是斜视；测试自己摆正了的不动
            self.v.viewTop()
            pump(0.5)
        vp = [w for w in Gui.getMainWindow().findChildren(W.QWidget)
              if w.metaObject().className() == "Gui::View3DInventorViewer"][-1]
        self.vp = vp.viewport() if hasattr(vp, "viewport") else vp

    def scr(self, x, y, z=0.0, local=None):
        """local：草图的全局放置（给了就按草图坐标点）。"""
        import FreeCAD
        from PySide import QtCore

        p = FreeCAD.Vector(x, y, z)
        if local is not None:
            p = local.multVec(p)
        px, py = self.v.getPointOnViewport(p)
        return QtCore.QPoint(int(round(px)), int(round(self.vp.height() - py)))

    def move(self, x, y, z=0.0, local=None):
        from PySide import QtCore, QtGui

        # 先挪到旁边一个像素再挪到目标：预选（鼠标下的线高亮）要靠移动触发；Windows 服务器是软件渲染、拾取慢，
        # 每次移动后多等一会儿（12-09 服务器上“延伸”第一下没点中线）
        p = self.scr(x, y, z, local)
        for q in (p + QtCore.QPoint(1, 0), p):
            ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(q), QtCore.QPointF(self.vp.mapToGlobal(q)),
                                   QtCore.Qt.NoButton, QtCore.Qt.NoButton, QtCore.Qt.NoModifier)
            _W().QApplication.sendEvent(self.vp, ev)
            pump(0.15)

    def click(self, x, y, button=None, z=0.0, local=None):
        from PySide import QtCore

        b = button or QtCore.Qt.LeftButton
        self.move(x, y, z, local)
        _QtTest().QTest.mousePress(self.vp, b, QtCore.Qt.NoModifier, self.scr(x, y, z, local))
        pump(0.05)
        _QtTest().QTest.mouseRelease(self.vp, b, QtCore.Qt.NoModifier, self.scr(x, y, z, local))
        pump(0.15)

    def esc(self):
        from PySide import QtCore

        _QtTest().QTest.keyClick(self.vp, QtCore.Qt.Key_Escape)
        pump(0.2)

    def end_tool(self):
        """结束当前草图工具：按 Esc 直到工具退出（草图命令又能点了）；不多按（多按一次会退出草图）。"""
        import FreeCADGui as Gui

        pump(0.3)
        for _ in range(4):
            if Gui.Command.get("Sketcher_CreatePoint").isActive():
                return
            self.esc()
        assert Gui.Command.get("Sketcher_CreatePoint").isActive(), "草图工具退不出来"

    def focus(self, cx, cy, height=60.0):
        """把视图对准 (cx, cy)、竖向看 height 毫米：小屏（英文 1024×728 那遍）视口矮，整张图一起看每像素太粗，
        画每个实体前对准它（12-09 总控：小屏上 1.5 像素 = 0.503 mm，没过 tol < 0.5 的前提）。"""
        self.v.setCamera("#Inventor V2.1 ascii\nOrthographicCamera {{\n position {} {} 200\n orientation 0 0 1 0\n"
                         " nearDistance 1\n farDistance 1000\n aspectRatio 1\n focalDistance 200\n height {}\n}}\n"
                         .format(cx, cy, height))
        pump(0.3)

    def mm_per_px(self):
        a, b = self.scr(0, 0), self.scr(100, 0)
        return 100.0 / max(1, abs(b.x() - a.x()))


def _edit_sketch(doc, in_body=True):
    import FreeCAD
    import FreeCADGui as Gui

    if in_body:
        body = doc.addObject("PartDesign::Body", "Body")
        sk = body.newObject("Sketcher::SketchObject", "Sketch")
        sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sk.MapMode = "FlatFace"
    else:  # 不在实体里（引用实体外的零件用）
        body = None
        sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    doc.recompute()
    Gui.ActiveDocument.setEdit(sk)
    pump(0.5)
    v = Gui.ActiveDocument.ActiveView
    v.setCamera("#Inventor V2.1 ascii\nOrthographicCamera {\n position 60 55 200\n orientation 0 0 1 0\n"
                " nearDistance 1\n farDistance 1000\n aspectRatio 1\n focalDistance 200\n height 150\n}\n")
    pump(0.5)
    _ = FreeCAD
    return body, sk


def _new_geo(sk, before):
    return [(i, g) for i, g in enumerate(sk.Geometry) if i >= before]


def test_sketch_entities_by_mouse():
    """2.1：草图页八种实体，真鼠标画，量出的尺寸和点的位置对上（像素精度 ±1.5 像素）。"""
    import FreeCAD
    import Part

    doc = new_doc("Ent")
    _body, sk = _edit_sketch(doc)
    P = Pointer()
    tol = 0.0

    def draw(cmd, pts, finish=None):
        nonlocal tol
        print("DRAW", cmd, flush=True)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        P.focus((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        tol = 1.5 * P.mm_per_px()
        assert tol < 0.5, tol
        n0 = len(sk.Geometry)
        _ribbon_click("sketch", cmd)
        for p in pts:
            P.click(*p)
        if finish == "right":
            from PySide import QtCore

            P.click(*pts[-1], button=QtCore.Qt.RightButton)
        P.end_tool()
        doc.recompute()
        import FreeCADGui as Gui

        assert Gui.ActiveDocument.getInEdit() is not None
        return [g for _i, g in _new_geo(sk, n0) if not sk.getConstruction(_i)]

    g = draw("Sketcher_CreateLine", [(0, 0), (30, 40)])
    assert len(g) == 1 and g[0].TypeId == "Part::GeomLineSegment" and abs(g[0].length() - 50) < tol
    g = draw("Sketcher_CreateCircle", [(60, 20), (70, 20)])
    assert g[0].TypeId == "Part::GeomCircle" and abs(g[0].Radius - 10) < tol
    assert abs(Part.Face(Part.Wire(g[0].toShape())).Area - math.pi * g[0].Radius ** 2) < 1e-9
    g = draw("Sketcher_CreateArc", [(20, 70), (30, 70), (20, 80)])
    arc = [x for x in g if x.TypeId == "Part::GeomArcOfCircle"][0]
    assert abs(arc.Radius - 10) < tol and abs(arc.LastParameter - arc.FirstParameter - math.pi / 2) < 0.03
    assert abs(arc.length() - arc.Radius * (arc.LastParameter - arc.FirstParameter)) < 1e-9
    g = draw("Sketcher_CreateRectangle", [(40, 60), (60, 70)])
    lines = [x for x in g if x.TypeId == "Part::GeomLineSegment"]
    assert len(lines) == 4 and abs(sum(x.length() for x in lines) - 60) < 4 * tol
    w = Part.Wire(Part.__sortEdges__([x.toShape() for x in lines]))
    assert abs(Part.Face(w).Area - 200) < 30 * tol
    SPIN["int"] = 6
    g = draw("Sketcher_CreateRegularPolygon", [(90, 80), (100, 80)])
    sides = [x for x in g if x.TypeId == "Part::GeomLineSegment"]
    assert len(sides) == 6
    R = 10.0
    a = Part.Face(Part.Wire(Part.__sortEdges__([x.toShape() for x in sides]))).Area
    assert abs(a - 3 * math.sqrt(3) / 2 * R * R) < 60 * tol  # 259.8076（外接圆半径 10）
    g = draw("Sketcher_CreateEllipseByCenter", [(100, 30), (120, 30), (100, 40)])
    el = [x for x in g if x.TypeId == "Part::GeomEllipse"][0]
    assert abs(el.MajorRadius - 20) < tol and abs(el.MinorRadius - 10) < tol
    assert abs(Part.Face(Part.Wire(el.toShape())).Area - math.pi * el.MajorRadius * el.MinorRadius) < 1e-6
    # 槽口：点第一个圆心、第二个圆心，再点一下定半径
    g = draw("Sketcher_CreateSlot", [(10, 100), (30, 100), (30, 105)])
    print("SLOT", [(x.TypeId, getattr(x, "Radius", None)) for x in g], flush=True)
    arcs = [x for x in g if x.TypeId == "Part::GeomArcOfCircle"]
    sl = [x for x in g if x.TypeId == "Part::GeomLineSegment"]
    assert len(arcs) == 2 and len(sl) == 2
    r = arcs[0].Radius
    a = Part.Face(Part.Wire(Part.__sortEdges__([x.toShape() for x in arcs + sl]))).Area
    assert abs(a - (math.pi * r * r + 2 * r * sl[0].length())) < 1e-6  # 槽口面积 πr² + 2r·L
    # 样条：过点样条（SolidWorks 的样条过所点的点），点完右键结束
    pts = [(40, 100), (50, 110), (60, 100), (70, 110), (80, 100)]
    g = draw("Sketcher_CreateBSplineByInterpolation", pts, finish="right")
    bs = [x for x in g if x.TypeId == "Part::GeomBSplineCurve"]
    assert len(bs) == 1, [x.TypeId for x in g]
    e = bs[0].toShape()
    for x, y in pts:
        assert e.distToShape(Part.Vertex(FreeCAD.Vector(x, y, 0)))[0] < tol, (x, y)
    _ = FreeCAD


def _sketch_with(doc, segs=(), circles=()):
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    body, sk = _edit_sketch(doc)
    ids = []
    for a, b in segs:
        ids.append(sk.addGeometry(Part.LineSegment(V(*a, 0), V(*b, 0))))
    for c, r in circles:
        ids.append(sk.addGeometry(Part.Circle(V(*c, 0), V(0, 0, 1), r)))
    doc.recompute()
    pump(0.3)
    return sk, ids


def _select(sk, ids):
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    for i in ids:
        Gui.Selection.addSelection(sk.Document.Name, sk.Name, "Edge%d" % (i + 1))
    pump(1.0)  # 按钮能不能点由 FreeCAD 定时刷新


def test_sketch_tools_trim_extend_by_mouse():
    """2.4：剪裁（点掉交点右边那段）、延伸（延伸到另一条线）。"""
    doc = new_doc("Trim")
    sk, ids = _sketch_with(doc, segs=[((0, 0), (40, 0)), ((20, -10), (20, 10)), ((-10, 20), (10, 20)), ((30, 10), (30, 30))])
    P = Pointer()
    tol = 1.5 * P.mm_per_px()
    _ribbon_click("sketch", "Sketcher_Trimming")
    P.click(30, 0)
    P.end_tool()
    doc.recompute()
    l1 = [g for g in sk.Geometry if g.TypeId == "Part::GeomLineSegment" and abs(g.StartPoint.y) < 1e-9 and abs(g.EndPoint.y) < 1e-9]
    assert len(l1) == 1 and abs(l1[0].length() - 20) < 1e-6, [(g.StartPoint, g.EndPoint) for g in l1]
    _ribbon_click("sketch", "Sketcher_Extend")
    # 点线上离右端 7 的地方（离端点太近会先预选到端点，延伸只认线；Windows 服务器上拾取半径大，26.3 又放大了，小窗口上离 3 点不中线）
    P.move(3, 20)
    pump(0.5)
    import FreeCADGui as Gui

    print("PRESEL", Gui.Selection.getPreselection().SubElementNames, flush=True)
    P.click(3, 20)
    P.click(30, 25)
    P.end_tool()
    doc.recompute()
    l3 = [g for g in sk.Geometry if g.TypeId == "Part::GeomLineSegment" and abs(g.StartPoint.y - 20) < 1e-9 and abs(g.EndPoint.y - 20) < 1e-9]
    assert len(l3) == 1 and abs(l3[0].length() - 40) < 1e-6 and abs(max(l3[0].StartPoint.x, l3[0].EndPoint.x) - 30) < 1e-6
    _ = tol


def test_sketch_tools_offset_mirror_move_rotate_scale_by_mouse():
    """2.3 等距实体、2.4 镜像 / 移动 / 旋转 / 缩放：选中几何、点命令、在图上点。"""
    import FreeCAD

    doc = new_doc("Tools")
    sk, ids = _sketch_with(doc, segs=[((0, 40), (10, 50)), ((20, 30), (20, 60))], circles=[((60, 0), 10)])
    P = Pointer()
    tol = 1.5 * P.mm_per_px()
    # 镜像：线 (0,40)–(10,50) 关于竖线 x = 20 → (40,40)–(30,50)
    n0 = len(sk.Geometry)
    _select(sk, [ids[0]])
    _ribbon_click("sketch", "Sketcher_Symmetry")
    P.click(20, 45)  # 再点镜像线
    P.end_tool()
    doc.recompute()
    new = [g for g in sk.Geometry[n0:] if g.TypeId == "Part::GeomLineSegment"]
    assert new, "mirror"
    ends = sorted([(round(p.x, 6), round(p.y, 6)) for p in (new[0].StartPoint, new[0].EndPoint)])
    assert ends == [(30.0, 50.0), (40.0, 40.0)], ends
    # 等距：圆 r = 10 往外点到 r = 12 的地方
    n0 = len(sk.Geometry)
    _select(sk, [ids[2]])
    _ribbon_click("sketch", "Sketcher_Offset")
    P.click(72, 0)
    P.end_tool()
    doc.recompute()
    new = [g for g in sk.Geometry[n0:] if g.TypeId == "Part::GeomCircle"]
    assert new and abs(new[0].Radius - 12) < tol and (new[0].Location - FreeCAD.Vector(60, 0, 0)).Length < 1e-6
    # 20 × 10 矩形往外等距 d（圆角）：周长 = 60 + 2πd
    import Part

    V = FreeCAD.Vector
    P0 = [V(80, 40, 0), V(100, 40, 0), V(100, 50, 0), V(80, 50, 0)]
    rid = [sk.addGeometry(Part.LineSegment(P0[i], P0[(i + 1) % 4])) for i in range(4)]
    import Sketcher

    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", rid[i], 2, rid[(i + 1) % 4], 1))
    doc.recompute()
    n0 = len(sk.Geometry)
    _select(sk, rid)
    _ribbon_click("sketch", "Sketcher_Offset")
    P.click(90, 53)
    P.end_tool()
    doc.recompute()
    off = list(sk.Geometry[n0:])
    top = [g for g in off if g.TypeId == "Part::GeomLineSegment" and abs(g.StartPoint.y - g.EndPoint.y) < 1e-9 and g.StartPoint.y > 50]
    assert len(off) == 8 and top, [g.TypeId for g in off]  # 四条边 + 四个圆角
    d = top[0].StartPoint.y - 50
    per = sum(g.length() for g in off)
    assert abs(d - 3) < tol and abs(per - (60 + 2 * math.pi * d)) < 1e-6, (d, per)


def test_sketch_move_rotate_scale_array_by_mouse():
    """2.4：移动、旋转、缩放、阵列（选中几何、点命令、在图上点）。工具改完几何会换编号，按圆心找。"""
    import FreeCAD

    V = FreeCAD.Vector
    doc = new_doc("Move")
    sk, _ids = _sketch_with(doc, circles=[((10, 10), 3), ((50, 50), 4), ((90, 10), 2), ((10, 90), 2)])
    P = Pointer()
    tol = 1.5 * P.mm_per_px()

    def circles():
        return [(i, g) for i, g in enumerate(sk.Geometry) if g.TypeId == "Part::GeomCircle"]

    def at(x, y):
        return [i for i, g in circles() if (g.Location - V(x, y, 0)).Length < 1e-6][0]

    # 移动：圆心 (10,10) 拖到 (30,20)
    _select(sk, [at(10, 10)])
    _ribbon_click("sketch", "Sketcher_Translate")
    P.click(10, 10)
    P.click(30, 20)
    P.end_tool()
    doc.recompute()
    moved = [g for _i, g in circles() if abs(g.Radius - 3) < 1e-9]
    assert len(moved) == 1 and (moved[0].Location - V(30, 20, 0)).Length < tol * 1.5
    # 旋转：圆心 (50,50) 绕 (40,50) 转 90°（点中心、起始方向、终止方向）
    _select(sk, [at(50, 50)])
    _ribbon_click("sketch", "Sketcher_Rotate")
    P.click(40, 50)
    P.click(50, 50)
    P.click(40, 60)
    P.end_tool()
    doc.recompute()
    rot = [g for _i, g in circles() if abs(g.Radius - 4) < 1e-9]
    assert len(rot) == 1 and (rot[0].Location - V(40, 60, 0)).Length < 2 * tol, rot[0].Location
    # 缩放：圆 (90,10) r = 2，以圆心为基点，参考点离 12、新点离 24 → 2 倍，r = 4（26.3 上两次点击离得太近，不到 10 个像素，不算第二点）
    _select(sk, [at(90, 10)])
    _ribbon_click("sketch", "Sketcher_Scale")
    P.click(90, 10)
    P.click(102, 10)
    P.click(114, 10)
    P.end_tool()
    doc.recompute()
    sc = [g for _i, g in circles() if (g.Location - V(90, 10, 0)).Length < tol]
    print("SC", [(g.Location, g.Radius) for _i, g in circles()], flush=True)
    assert len(sc) == 1 and abs(sc[0].Radius - 4) < 4 * tol, sc
    # 阵列：圆 (10,90) 一行 5 个，间距点到 12
    SPIN["int"] = 5
    _select(sk, [at(10, 90)])
    _ribbon_click("sketch", "Sketcher_RectangularArray")
    P.click(22, 90)
    P.end_tool()
    doc.recompute()
    arr = sorted((g.Location for _i, g in circles() if abs(g.Location.y - 90) < 3 and abs(g.Radius - 2) < 1e-9), key=lambda c: c.x)
    steps = [b - a for a, b in zip(arr, arr[1:])]
    assert len(arr) == 5 and all((d - steps[0]).Length < 1e-5 for d in steps)  # 等距（一模一样的间距）
    assert abs(steps[0].Length - 12) < 2 * tol and abs(steps[0].y) < 2 * tol  # 点到的间距 12（像素精度）


def test_convert_entities_and_intersection_curve_by_mouse():
    """2.3：转换实体引用（点方块顶面的四条边 → 草图里四条线，总长 60）、交叉曲线（点圆柱面 → 草图平面上 r = 10 的圆，
    周长 20π）。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    doc = new_doc("Conv")
    box = doc.addObject("Part::Box", "Box")
    box.Length, box.Width, box.Height = 20, 10, 5
    box.Placement.Base = FreeCAD.Vector(0, 0, -10)
    cyl = doc.addObject("Part::Cylinder", "Cyl")
    cyl.Radius, cyl.Height = 10, 20
    cyl.Placement.Base = FreeCAD.Vector(60, 30, -10)
    doc.recompute()
    _body, sk = _edit_sketch(doc, in_body=False)
    P = Pointer()
    n0 = len(sk.Geometry)
    _ribbon_click("sketch", "Sketcher_Projection")
    for x, y in ((10, 0), (20, 5), (10, 10), (0, 5)):  # 俯视，方块顶面（z = −5）的四条边
        P.click(x, y)
    P.end_tool()
    doc.recompute()
    edges = [sub for _o, subs in sk.ExternalGeometry for sub in subs]
    ext = list(sk.ExternalGeo)[2:]  # 前两条是草图的 H、V 轴
    assert len(edges) == 4 and len(ext) == 4, (edges, ext)
    assert abs(sum(g.length() for g in ext) - 60) < 1e-6  # 20 × 10 的四条边
    assert all(abs(g.StartPoint.z) < 1e-9 for g in ext)  # 投到草图平面上
    # 交叉曲线：点圆柱的侧面（俯视看就是那一圈）
    n1 = len(sk.Geometry)
    _ribbon_click("sketch", "Sketcher_Intersection")
    P.v.viewIsometric()  # 侧面俯视看不见：转成等轴测再点
    pump(0.5)
    d = P.v.getViewDirection()
    nrm = FreeCAD.Vector(-d.x, -d.y, 0).normalize()  # 侧面上朝着相机的那一点
    P.click(60 + 10 * nrm.x, 30 + 10 * nrm.y, z=2.0)
    P.end_tool()
    doc.recompute()
    new = list(sk.ExternalGeo)[6:] + list(sk.Geometry[n1:])
    print("EXT", [g.TypeId for g in new], flush=True)
    circ = [g for g in new if g.TypeId == "Part::GeomCircle"]
    assert len(circ) == 1 and abs(circ[0].Radius - 10) < 1e-6 and abs(circ[0].length() - 20 * math.pi) < 1e-6
    assert (circ[0].Location - FreeCAD.Vector(60, 30, 0)).Length < 1e-6
    _ = (Gui, Part, n0)
