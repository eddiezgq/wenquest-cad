"""第 4 步：任务面板统一样式——顶上 SolidWorks 叫法 + ✓ ✗，Enter / Esc（细则-对标SW-1 第四节 4）。"""

import pytest

from fcutil import close_all, new_doc, pump, rect_sketch

pytestmark = pytest.mark.gui

# 命令区里会打开任务面板的命令：(命令, 要先选什么)
PANEL_COMMANDS = [
    ("PartDesign_Pad", "sketch"),
    ("PartDesign_Pocket", "sketch_on_pad"),
    ("PartDesign_Revolution", "sketch"),
    ("PartDesign_Groove", "sketch_on_pad_axis"),
    ("PartDesign_Fillet", "edge"),
    ("PartDesign_Chamfer", "edge"),
    ("PartDesign_Draft", "face"),
    ("PartDesign_Thickness", "face"),
    ("PartDesign_LinearPattern", "feature"),
    ("PartDesign_PolarPattern", "feature"),
    ("PartDesign_Mirrored", "feature"),
    ("PartDesign_MultiTransform", "feature"),
    ("PartDesign_Hole", "circle_sketch"),
    ("PartDesign_Plane", "none"),
    ("PartDesign_Line", "none"),
    ("PartDesign_Point", "none"),
]


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    import FreeCADGui as Gui

    try:
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
    except Exception:
        pass
    close_all()


def _setup(kind):
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    doc = new_doc()
    body, sk = rect_sketch(doc, 20, 10)
    Gui.Selection.clearSelection()
    if kind == "sketch":  # 旋转凸台缺省绕草图 V 轴：矩形一边在 x = 0 上，转得出来
        Gui.Selection.addSelection(sk)
        return doc, body
    pad = body.newObject("PartDesign::Pad", "Base")
    pad.Profile = sk
    pad.Length = 5
    doc.recompute()
    if kind == "edge":
        i = next(i for i, e in enumerate(pad.Shape.Edges, 1) if abs(e.Length - 20) < 1e-9)
        Gui.Selection.addSelection(pad, "Edge%d" % i)
    elif kind == "face":
        i = next(i for i, f in enumerate(pad.Shape.Faces, 1) if f.Surface.Axis.z > 0.99 and f.CenterOfMass.z > 4.9)
        Gui.Selection.addSelection(pad, "Face%d" % i)
    elif kind == "feature":
        Gui.Selection.addSelection(pad)
    elif kind in ("sketch_on_pad", "sketch_on_pad_axis", "circle_sketch"):
        s2 = body.newObject("Sketcher::SketchObject", "Sketch2")
        s2.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        s2.MapMode = "FlatFace"
        if kind == "circle_sketch":
            s2.AttachmentOffset = FreeCAD.Placement(FreeCAD.Vector(0, 0, 5), FreeCAD.Rotation())
            s2.addGeometry(Part.Circle(FreeCAD.Vector(10, 5, 0), FreeCAD.Vector(0, 0, 1), 2))
        else:
            V = FreeCAD.Vector
            pts = [V(2, 2, 0), V(6, 2, 0), V(6, 6, 0), V(2, 6, 0)]
            for k in range(4):
                s2.addGeometry(Part.LineSegment(pts[k], pts[(k + 1) % 4]))
        doc.recompute()
        Gui.Selection.addSelection(s2)
    return doc, body


@pytest.mark.parametrize("cmd,kind", PANEL_COMMANDS)
def test_panel_has_solidworks_title_and_check_cross_on_top(cmd, kind):
    import FreeCADGui as Gui
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    from wenquest import ribbon, taskpanel, terms

    _setup(kind)
    pump(0.3)
    Gui.runCommand(cmd)
    pump(0.6)
    assert Gui.Control.activeDialog(), cmd
    ribbon.ribbon().poll()
    pump(0.2)
    ctls = [c for c in taskpanel.controls() if c.isVisible()]
    assert ctls, cmd
    ctl = ctls[0]
    title = ctl.findChild(QtWidgets.QLabel, "WQ_TaskTitle")
    assert title is not None and title.text() == terms.label(cmd)
    ok = ctl.findChild(QtWidgets.QPushButton, "WQ_TaskOK")
    cancel = ctl.findChild(QtWidgets.QPushButton, "WQ_TaskCancel")
    assert ok is not None and not ok.icon().isNull()
    assert cancel is not None and not cancel.icon().isNull()
    # 按钮条在面板最上面
    panel = ctl.parentWidget()
    assert ctl.mapTo(panel, ctl.rect().topLeft()).y() <= 10
    cancel.click()
    pump(0.4)
    assert not Gui.Control.activeDialog()


def _key(widget, key):
    from PySide import QtCore, QtGui

    for t in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
        QtGui.QApplication.sendEvent(widget, QtGui.QKeyEvent(t, key, QtCore.Qt.NoModifier))


def test_enter_accepts_and_escape_cancels():
    import FreeCADGui as Gui
    from PySide import QtCore

    from wenquest import taskpanel

    from wenquest import ribbon

    doc, body = _setup("sketch")
    Gui.runCommand("PartDesign_Pad")
    pump(0.6)
    ribbon.ribbon().poll()  # 命令区的定时器（300 ms）会做这一步：把任务页翻到前面
    pump(0.2)
    ctl = [c for c in taskpanel.controls() if c.isVisible()][0]
    tv = ctl.parentWidget()
    while tv is not None and tv.metaObject().className() != "Gui::TaskView::TaskView":
        tv = tv.parentWidget()
    assert tv is not None
    _key(tv, QtCore.Qt.Key_Escape)
    pump(0.5)
    assert not Gui.Control.activeDialog()
    assert doc.getObject("Pad") is None  # 取消：没有留下特征
    Gui.Selection.addSelection(doc.getObject("Sketch"))
    Gui.runCommand("PartDesign_Pad")
    pump(0.6)
    ribbon.ribbon().poll()
    pump(0.2)
    ctl = [c for c in taskpanel.controls() if c.isVisible()][0]
    _key(tv, QtCore.Qt.Key_Return)
    pump(0.5)
    assert not Gui.Control.activeDialog()
    assert doc.getObject("Pad") is not None
    assert abs(body.Shape.Volume - 20 * 10 * 10) < 1e-6  # 缺省长度 10


def test_task_panel_sits_on_the_left_with_the_model_tree_and_says_ok_cancel():
    import FreeCADGui as Gui
    from PySide import QtCore, QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    from wenquest import i18n, ribbon, taskpanel

    _setup("sketch")
    Gui.runCommand("PartDesign_Pad")
    pump(0.6)
    ribbon.ribbon().poll()
    pump(0.3)
    mw = Gui.getMainWindow()
    tasks = mw.findChild(QtWidgets.QDockWidget, "Tasks")
    assert mw.dockWidgetArea(tasks) == QtCore.Qt.LeftDockWidgetArea
    ctl = [c for c in taskpanel.controls() if c.isVisible()][0]
    ok = ctl.findChild(QtWidgets.QPushButton, "WQ_TaskOK")
    assert ok.text() == ("确定" if i18n.lang() == "zh" else "OK")


def test_closing_the_panel_turns_back_to_the_model_tree():
    import FreeCADGui as Gui
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    from wenquest import ribbon

    _setup("sketch")
    Gui.runCommand("PartDesign_Pad")
    pump(0.6)
    r = ribbon.ribbon()
    r.poll()
    Gui.Control.closeDialog()
    pump(0.4)
    r.poll()
    pump(0.2)
    mw = Gui.getMainWindow()
    model = mw.findChild(QtWidgets.QDockWidget, "Model")
    assert not model.visibleRegion().isEmpty()


def test_big_buttons_show_their_whole_name():
    from wenquest import ribbon

    new_doc()
    r = ribbon.ribbon()
    r.build()
    b = r.page("features").findChild(QtWidgets_cls(), "wqbtn:PartDesign_Pad")
    assert b.width() >= b.fontMetrics().horizontalAdvance(b.text())


def QtWidgets_cls():
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    return QtWidgets.QToolButton


def test_no_leftover_overlay_eats_the_first_escape():
    """FreeCAD 1.1 缺省把任务面板放右边浮层；问渠搬到左边后不能留空浮层（它会先吃掉第一次 Esc）。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    mw = Gui.getMainWindow()
    pump(0.5)
    visible = [w.objectName() for w in mw.findChildren(QtWidgets.QWidget)
               if w.metaObject().className() == "Gui::OverlayTabWidget" and w.isVisible()]
    assert visible == []


def test_model_tree_in_an_overlay_is_brought_back_next_to_the_task_panel():
    """12-03 Eddie 本机：老配置里模型树在左边浮层（浮在 3D 视图上），任务面板单独占一列空着。"""
    import FreeCAD
    import FreeCADGui as Gui
    from PySide import QtCore, QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    from wenquest import PARAM_PATH, taskpanel

    new_doc()
    mw = Gui.getMainWindow()
    model = mw.findChild(QtWidgets.QDockWidget, "Model")
    tasks = mw.findChild(QtWidgets.QDockWidget, "Tasks")
    Gui.runCommand("Std_DockOverlayAll")  # 没有浮层时 = 全部放进浮层（老用户的样子）
    pump(0.5)
    assert taskpanel.in_overlay(model)
    FreeCAD.ParamGet(PARAM_PATH).SetInt("DockLayout", 0)
    try:
        assert taskpanel.dock_left(raise_tasks=False)
        pump(0.5)
        assert not taskpanel.in_overlay(model) and not taskpanel.in_overlay(tasks)
        assert mw.dockWidgetArea(model) == QtCore.Qt.LeftDockWidgetArea
        assert tasks in mw.tabifiedDockWidgets(model)
    finally:
        if taskpanel.in_overlay(model):
            Gui.runCommand("Std_DockOverlayAll")
        FreeCAD.ParamGet(PARAM_PATH).SetInt("DockLayout", taskpanel.DOCK_LAYOUT)
