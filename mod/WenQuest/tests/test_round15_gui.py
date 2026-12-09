"""第十五轮（细则-对标SW-15）：草图与特征 A 档补齐。草图实体、草图工具真鼠标画；新特征（成形到顶点、薄壁、
多厚度抽壳、检查 / 修复草图）和手算对照；拔模、参考几何、测量核数。"""

import math

import pytest

from fcutil import close_all, new_doc, pump, rect_sketch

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
            if "int" in SPIN:
                for sb in w.findChildren(_W().QSpinBox):
                    sb.setValue(SPIN.pop("int"))
                    break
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
    _accept_modal_soon()
    _QtTest().QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.8)


class Pointer:
    """在 3D 视图上按模型坐标点鼠标（草图在 XY 平面，俯视）。"""

    def __init__(self):
        import FreeCADGui as Gui

        W = _W()
        self.v = Gui.ActiveDocument.ActiveView
        vp = [w for w in Gui.getMainWindow().findChildren(W.QWidget)
              if w.metaObject().className() == "Gui::View3DInventorViewer"][-1]
        self.vp = vp.viewport() if hasattr(vp, "viewport") else vp

    def scr(self, x, y):
        import FreeCAD
        from PySide import QtCore

        px, py = self.v.getPointOnViewport(FreeCAD.Vector(x, y, 0))
        return QtCore.QPoint(int(round(px)), int(round(self.vp.height() - py)))

    def move(self, x, y):
        from PySide import QtCore, QtGui

        p = self.scr(x, y)
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(self.vp.mapToGlobal(p)),
                               QtCore.Qt.NoButton, QtCore.Qt.NoButton, QtCore.Qt.NoModifier)
        _W().QApplication.sendEvent(self.vp, ev)
        pump(0.05)

    def click(self, x, y, button=None):
        from PySide import QtCore

        b = button or QtCore.Qt.LeftButton
        self.move(x, y)
        _QtTest().QTest.mousePress(self.vp, b, QtCore.Qt.NoModifier, self.scr(x, y))
        pump(0.05)
        _QtTest().QTest.mouseRelease(self.vp, b, QtCore.Qt.NoModifier, self.scr(x, y))
        pump(0.15)

    def esc(self):
        from PySide import QtCore

        _QtTest().QTest.keyClick(self.vp, QtCore.Qt.Key_Escape)
        pump(0.2)

    def mm_per_px(self):
        a, b = self.scr(0, 0), self.scr(100, 0)
        return 100.0 / max(1, abs(b.x() - a.x()))


def _edit_sketch(doc):
    import FreeCAD
    import FreeCADGui as Gui

    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sketch")
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    sk.MapMode = "FlatFace"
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
    tol = 1.5 * P.mm_per_px()
    assert tol < 0.5

    def draw(cmd, pts, finish=None):
        print("DRAW", cmd, flush=True)
        n0 = len(sk.Geometry)
        _ribbon_click("sketch", cmd)
        for p in pts:
            P.click(*p)
        if finish == "right":
            from PySide import QtCore

            P.click(*pts[-1], button=QtCore.Qt.RightButton)
        P.esc()  # 结束这个工具（再按一次会退出草图）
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
