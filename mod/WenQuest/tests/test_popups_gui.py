"""第 5 步：关联工具栏、S 键栏、鼠标笔势（细则-对标SW-1 第四节 5，第三节表 2）。"""

import pytest

from fcutil import close_all, new_doc, pump, rect_sketch

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    from wenquest import popups

    popups._close("context")
    popups._close("sbar")
    close_all()


def _part():
    import FreeCADGui as Gui

    doc = new_doc()
    body, sk = rect_sketch(doc, 20, 10)
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = 5
    doc.recompute()
    Gui.Selection.clearSelection()
    return doc, body, sk, pad


def _sel(obj, sub=""):
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    if sub:
        Gui.Selection.addSelection(obj, sub)
    else:
        Gui.Selection.addSelection(obj)
    pump(0.3)


def _bar():
    from wenquest import popups

    return popups._current["context"]


def test_context_bar_for_face_edge_sketch_and_feature():
    from wenquest import popups

    doc, body, sk, pad = _part()
    top = next(i for i, f in enumerate(pad.Shape.Faces, 1) if f.CenterOfMass.z > 4.9)
    edge = next(i for i, e in enumerate(pad.Shape.Edges, 1) if abs(e.Length - 20) < 1e-9)
    cases = [
        ((pad, "Face%d" % top), "face"),
        ((pad, "Edge%d" % edge), "edge"),
        ((sk, ""), "sketch"),
        ((pad, ""), "feature"),
    ]
    for (obj, sub), kind in cases:
        _sel(obj, sub)
        bar = _bar()
        assert bar is not None and bar.isVisible(), kind
        assert bar.kind == kind
        expect = [it if isinstance(it, str) else it[0] for it in popups.CONTEXT[kind]]
        assert bar.commands() == expect, kind


def test_context_bar_buttons_work_fillet_from_an_edge():
    import math

    import FreeCADGui as Gui

    doc, body, sk, pad = _part()
    edge = next(i for i, e in enumerate(pad.Shape.Edges, 1) if abs(e.Length - 20) < 1e-9)
    _sel(pad, "Edge%d" % edge)
    bar = _bar()
    b = [b for b in bar.buttons if b.defaultAction().property("wq_command") == "PartDesign_Fillet"][0]
    b.defaultAction().trigger()
    pump(0.6)
    fil = doc.getObject("Fillet")
    assert fil is not None
    fil.Radius = 2
    doc.recompute()
    Gui.Control.activeTaskDialog().accept() if hasattr(Gui.Control, "activeTaskDialog") else Gui.ActiveDocument.resetEdit()
    pump(0.5)
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    assert abs(body.Shape.Volume - (1000 - (1 - math.pi / 4) * 4 * 20)) < 1e-3


def test_suppress_from_the_context_bar_and_back():
    import FreeCADGui as Gui

    doc, body, sk, pad = _part()
    pocket_sk = body.newObject("Sketcher::SketchObject", "S2")
    pocket_sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    pocket_sk.MapMode = "FlatFace"
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    pts = [V(2, 2, 0), V(6, 2, 0), V(6, 6, 0), V(2, 6, 0)]
    for k in range(4):
        pocket_sk.addGeometry(Part.LineSegment(pts[k], pts[(k + 1) % 4]))
    pocket = body.newObject("PartDesign::Pocket", "Pocket")
    pocket.Profile = pocket_sk
    pocket.Type = "ThroughAll"
    pocket.Reversed = True
    doc.recompute()
    v_cut = body.Shape.Volume
    assert abs(v_cut - (1000 - 16 * 5)) < 1e-6
    _sel(pocket)
    bar = _bar()
    act = [b for b in bar.buttons if b.defaultAction().property("wq_command") == "WQ_ToggleSuppress"][0].defaultAction()
    act.trigger()
    pump(0.3)
    assert pocket.Suppressed and abs(body.Shape.Volume - 1000) < 1e-6  # 压缩：切除不算
    _sel(pocket)
    Gui.runCommand("WQ_ToggleSuppress")
    pump(0.3)
    assert not pocket.Suppressed and abs(body.Shape.Volume - v_cut) < 1e-6


def test_roll_back_from_the_context_bar_sets_the_tip():
    doc, body, sk, pad = _part()
    _sel(sk)
    import FreeCADGui as Gui

    _sel(pad)
    assert "PartDesign_MoveTip" in _bar().commands()
    Gui.runCommand("PartDesign_MoveTip")
    pump(0.3)
    assert body.Tip == pad


def test_no_context_bar_while_a_task_panel_is_open():
    import FreeCADGui as Gui

    doc, body, sk, pad = _part()
    _sel(pad)
    Gui.runCommand("PartDesign_Fillet")
    pump(0.5)
    edge = next(i for i, e in enumerate(pad.Shape.Edges, 1) if abs(e.Length - 20) < 1e-9)
    from wenquest import popups

    popups._close("context")
    Gui.Selection.addSelection(pad, "Edge%d" % edge)
    pump(0.3)
    assert _bar() is None
    Gui.Control.closeDialog()
    pump(0.3)


def _press_s(widget):
    from PySide import QtCore, QtGui

    for t in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress):
        ev = QtGui.QKeyEvent(t, QtCore.Qt.Key_S, QtCore.Qt.NoModifier, "s")
        QtGui.QGuiApplication.sendEvent(widget, ev)
    pump(0.2)


def test_s_key_in_the_3d_view_opens_the_shortcut_bar_for_the_context():
    import FreeCADGui as Gui

    from wenquest import popups, ribbon

    doc, body, sk, pad = _part()
    ribbon.ribbon().poll()
    h = popups.hook_active_view()
    assert h is not None and h.kind == "3d"
    _press_s(h.view)
    w = popups._current["sbar"]
    assert w is not None and w.isVisible() and w.ctx == "part"
    assert w.commands() == popups.sbar_commands("part")
    w.close()
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(0.5)
    ribbon.ribbon().poll()
    _press_s(h.view)
    w = popups._current["sbar"]
    assert w.ctx == "sketch" and "Sketcher_CreateLine" in w.commands()
    w.close()
    Gui.ActiveDocument.resetEdit()
    pump(0.3)


def test_shortcut_bar_customization_is_saved():
    from PySide import QtCore

    from wenquest import popups

    new_doc()
    popups.reset_sbar("part")
    dlg = popups.SBarDialog("part")
    # 去掉第一个，加上“抽壳”以外的“拔模”，第一个下移
    dlg.chosen.setCurrentRow(0)
    dlg.chosen.item(0).setSelected(True)
    dlg.remove()
    items = [dlg.all.item(i) for i in range(dlg.all.count())]
    draft = [it for it in items if it.data(QtCore.Qt.UserRole) == "PartDesign_Draft"][0]
    dlg.all.clearSelection()
    draft.setSelected(True)
    dlg.add()
    dlg.chosen.setCurrentRow(0)
    dlg.move(1)
    want = dlg.chosen_commands()
    dlg.accept()
    assert popups.sbar_commands("part") == want
    assert want[-1] == "PartDesign_Draft" and "PartDesign_NewSketch" not in want
    # 参数里存着（FreeCAD 退出时写进 user.cfg，重开读回来）
    import FreeCAD

    from wenquest import PARAM_PATH

    assert FreeCAD.ParamGet(PARAM_PATH + "/SBar").GetString("part").split(",") == want
    popups.reset_sbar("part")
    assert popups.sbar_commands("part") == popups.SBAR_DEFAULT["part"]


@pytest.mark.parametrize("dx,dy,d", [(60, 0, "right"), (0, -60, "up"), (-60, 0, "left"), (0, 60, "down"),
                                     (50, -50, "up-right"), (-50, -50, "up-left"), (-50, 50, "down-left"),
                                     (50, 50, "down-right")])
def test_gesture_directions(dx, dy, d):
    from wenquest import popups

    assert popups.direction(dx, dy) == d


def _drag_right(h, dx, dy):
    from PySide import QtCore, QtGui

    vp = h.viewport
    c = QtCore.QPointF(vp.width() / 2, vp.height() / 2)
    g = QtCore.QPointF(vp.mapToGlobal(c.toPoint()))

    def ev(t, local, buttons, button):
        gl = QtCore.QPointF(vp.mapToGlobal(local.toPoint()))
        return QtGui.QMouseEvent(t, local, gl, button, buttons, QtCore.Qt.NoModifier)

    R = QtCore.Qt.RightButton
    QtGui.QGuiApplication.sendEvent(vp, ev(QtCore.QEvent.MouseButtonPress, c, R, R))
    for k in range(1, 6):
        p = QtCore.QPointF(c.x() + dx * k / 5, c.y() + dy * k / 5)
        QtGui.QGuiApplication.sendEvent(vp, ev(QtCore.QEvent.MouseMove, p, R, QtCore.Qt.NoButton))
        pump(0.02)
    end = QtCore.QPointF(c.x() + dx, c.y() + dy)
    QtGui.QGuiApplication.sendEvent(vp, ev(QtCore.QEvent.MouseButtonRelease, end, QtCore.Qt.NoButton, R))
    pump(0.4)
    return g


@pytest.mark.parametrize("d,dx,dy", [("up", 0, -80), ("down", 0, 80), ("left", -80, 0), ("right", 80, 0),
                                     ("up-left", -60, -60), ("up-right", 60, -60), ("down-left", -60, 60),
                                     ("down-right", 60, 60)])
def test_each_part_gesture_runs_its_command(d, dx, dy):
    import FreeCADGui as Gui

    from wenquest import popups, ribbon

    doc, body, sk, pad = _part()
    if d == "down-right":  # 正视于要先选一个面
        top = next(i for i, f in enumerate(pad.Shape.Faces, 1) if f.CenterOfMass.z > 4.9)
        _sel(pad, "Face%d" % top)
        popups._close("context")
    ribbon.ribbon().poll()
    h = popups.hook_active_view()
    Gui.ActiveDocument.ActiveView.viewIsometric()
    pump(0.2)
    cam0 = Gui.ActiveDocument.ActiveView.getCameraOrientation()
    _drag_right(h, dx, dy)
    assert h.last_gesture == (d, popups.GESTURES["part"][d])
    pump(0.5)
    if d != "up-right":  # 等轴测本来就是等轴测
        assert Gui.ActiveDocument.ActiveView.getCameraOrientation() != cam0
    assert Gui.ActiveDocument.ActiveView.isPopupMenuEnabled()  # 笔势之后右键菜单照常


def test_sketch_gesture_starts_a_sketch_tool():
    import FreeCADGui as Gui

    from wenquest import popups, ribbon

    doc, body, sk, pad = _part()
    ribbon.ribbon().poll()
    h = popups.hook_active_view()
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(0.5)
    _drag_right(h, 0, -80)
    assert h.last_gesture == ("up", "Sketcher_CreateLine")
    pump(0.3)
    Gui.ActiveDocument.resetEdit()
    pump(0.3)


def test_plain_right_click_still_opens_the_context_menu():
    """只点右键（不拖）：照常弹 FreeCAD 的右键菜单（按下被扣住后补发）。"""
    from PySide import QtCore, QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    from wenquest import popups, ribbon

    _part()
    ribbon.ribbon().poll()
    h = popups.hook_active_view()
    seen = []

    def close_menu():
        w = QtWidgets.QApplication.activePopupWidget()
        if w is not None:
            seen.append(w.metaObject().className())
            w.close()

    t = QtCore.QTimer()
    t.timeout.connect(close_menu)
    t.start(100)
    _drag_right(h, 0, 0)
    pump(0.5)
    t.stop()
    assert seen, "没弹右键菜单"
    assert h.last_gesture is None
