"""第三轮（细则-对标SW-3）：装配。"""

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _boxes_assembly(doc, places, size=(20.0, 20.0, 20.0)):
    """装配：一个 size 方块零件的若干个实例，places 是各实例的位置。返回 (asm, links)。"""
    import FreeCAD

    box = doc.addObject("Part::Box", "Cube")
    box.Length, box.Width, box.Height = size
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    links = []
    for i, at in enumerate(places):
        link = asm.newObject("App::Link", "Block{}".format(i + 1))
        link.LinkedObject = box
        link.Placement.Base = FreeCAD.Vector(*at)
        links.append(link)
    box.Visibility = False
    doc.recompute()
    return asm, links


def test_interference_volume_matches_hand_calculation():
    """5.6：两个 20×20×20 方块，第二个挪 (10, 0, 15)：重叠 10×20×5 = 1000 mm³。"""
    from wenquest import interference

    doc = new_doc("Interf")
    asm, _links = _boxes_assembly(doc, [(0, 0, 0), (10, 0, 15)])
    items = interference.items_of(asm)
    assert [it.label for it in items] == ["Block1", "Block2"]
    res = interference.interferences(items)
    assert len(res) == 1
    assert abs(res[0][2] - 1000.0) < 1e-6
    bb = res[0][3].BoundBox
    assert (round(bb.XMin, 6), round(bb.XMax, 6), round(bb.ZMin, 6), round(bb.ZMax, 6)) == (10, 20, 15, 20)


def test_touching_blocks_are_reported_only_when_asked():
    """贴合（面重合）的两块：默认不算干涉；勾“贴合也算”时列出，体积 0。"""
    from wenquest import interference

    doc = new_doc("Touch")
    asm, _ = _boxes_assembly(doc, [(0, 0, 0), (20, 0, 0)])
    items = interference.items_of(asm)
    assert interference.interferences(items) == []
    res = interference.interferences(items, include_touch=True)
    assert len(res) == 1 and res[0][2] == 0.0


def test_clearance_verification_reports_the_real_gap():
    """分开 3 mm：填 5 mm 报 3.000 mm、两点之间连线长 3；填 2 mm 不报。"""
    from wenquest import interference

    doc = new_doc("Gap")
    asm, _ = _boxes_assembly(doc, [(0, 0, 0), (23, 0, 0), (100, 0, 0)])
    items = interference.items_of(asm)
    res = interference.clearances(items, 5.0)
    assert len(res) == 1
    a, b, d, p1, p2 = res[0]
    assert (a.label, b.label) == ("Block1", "Block2")
    assert abs(d - 3.0) < 1e-9 and abs((p2 - p1).Length - 3.0) < 1e-9
    assert interference.clearances(items, 2.0) == []


def test_interference_follows_nested_and_placed_assemblies():
    """子装配里的零件、装配体本身挪了位置：形体都变换到世界坐标再算。"""
    import FreeCAD

    from wenquest import interference

    doc = new_doc("Nested")
    asm, _ = _boxes_assembly(doc, [(0, 0, 0)])
    sub = asm.newObject("Assembly::AssemblyObject", "Sub")
    link = sub.newObject("App::Link", "Inner")
    link.LinkedObject = doc.getObject("Cube")
    link.Placement.Base = FreeCAD.Vector(15, 0, 0)  # 和 Block1 重叠 5×20×20 = 2000
    asm.Placement.Base = FreeCAD.Vector(100, 0, 0)
    doc.recompute()
    items = interference.items_of(asm)
    assert sorted(it.label for it in items) == ["Block1", "Inner"]
    assert all(it.shape.BoundBox.XMin >= 100 - 1e-9 for it in items)
    res = interference.interferences(items)
    assert len(res) == 1 and abs(res[0][2] - 2000.0) < 1e-6


def test_interference_panel_lists_and_cleans_up():
    """命令：面板列出干涉、红色临时干涉体；选一行其他零件变透明；关面板临时对象都删掉、透明度复原。"""
    import FreeCADGui as Gui

    from wenquest import interference

    doc = new_doc("Panel")
    asm, links = _boxes_assembly(doc, [(0, 0, 0), (10, 0, 15), (60, 0, 0)])
    Gui.Selection.clearSelection()
    Gui.runCommand("WQ_Interference")
    pump(0.3)
    panel = interference._LAST_PANEL
    assert panel.table.rowCount() == 1
    assert panel.table.item(0, 2).text() == "1000.000"
    reds = [o for o in doc.Objects if o.Name.startswith("WQ_Interference")]
    assert len(reds) == 1 and abs(reds[0].Shape.Volume - 1000.0) < 1e-6
    panel.table.selectRow(0)
    pump(0.1)
    assert links[2].ViewObject.Transparency == 80
    panel.reject()
    pump(0.2)
    assert not [o for o in doc.Objects if o.Name.startswith("WQ_")]
    assert links[2].ViewObject.Transparency == 0


def _slider_assembly(doc):
    """滑块（10×20×20）放在 x=0，挡块（20×20×20）在 x=50（滑块右面 x=10，挡块左面 x=50，间隙 40）。"""
    import FreeCAD

    slider = doc.addObject("Part::Box", "SliderPart")
    slider.Length, slider.Width, slider.Height = 10, 20, 20
    stop = doc.addObject("Part::Box", "StopPart")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    a = asm.newObject("App::Link", "Slider")
    a.LinkedObject = slider
    b = asm.newObject("App::Link", "Stop")
    b.LinkedObject = stop
    b.Placement.Base = FreeCAD.Vector(50, 0, 0)
    slider.Visibility = stop.Visibility = False
    doc.recompute()
    return asm, a, b


def _drag(doc, link, xs):
    """模拟拖动：一步步改放置，每步后让事件循环跑一下（碰撞检测在下一轮事件循环里检查）。"""
    import FreeCAD

    for x in xs:
        link.Placement = FreeCAD.Placement(FreeCAD.Vector(x, 0, 0), FreeCAD.Rotation())
        pump(0.05)


def test_drag_stops_at_contact():
    """5.7：滑块拖向挡块，每步 7 mm（跨过接触点）；碰上就停在 x=40（滑块右面贴挡块左面），误差 < 0.5 mm；
    接触的面标红；往回拖又能动。"""
    from wenquest import collision

    doc = new_doc("Drag")
    asm, slider, _stop = _slider_assembly(doc)
    collision.set_stop_at_collision(True)
    collision.enable(True)
    try:
        w = collision.watch(doc)
        w.force = True
        _drag(doc, slider, [7, 14, 21, 28, 35, 42, 49, 56])
        assert abs(slider.Placement.Base.x - 40.0) < 0.5
        assert w.hits == [("Slider", "Stop")]
        hit = doc.getObject(collision.HIT_GROUP)
        assert hit is not None and len(hit.Group) == 1
        faces = hit.Group[0].Shape.Faces
        assert faces and all(abs(f.BoundBox.XMin - 50) < 0.5 or abs(f.BoundBox.XMax - 40) < 0.5 for f in faces)
        _drag(doc, slider, [30])  # 往回拖：不碰，放得下，红色去掉
        assert abs(slider.Placement.Base.x - 30.0) < 1e-9
        assert doc.getObject(collision.HIT_GROUP) is None
    finally:
        collision.enable(False)


def test_drag_only_highlights_when_stop_is_off():
    from wenquest import collision

    doc = new_doc("Highlight")
    asm, slider, _stop = _slider_assembly(doc)
    collision.set_stop_at_collision(False)
    collision.enable(True)
    try:
        w = collision.watch(doc)
        w.force = True
        _drag(doc, slider, [45])
        assert abs(slider.Placement.Base.x - 45.0) < 1e-9  # 不停
        assert w.hits == [("Slider", "Stop")]
        assert doc.getObject(collision.HIT_GROUP) is not None
    finally:
        collision.set_stop_at_collision(True)
        collision.enable(False)


def test_solver_moves_are_not_checked():
    """不是拖动（鼠标没按着）时零件挪动不管：例如建配合、求解时。"""
    from wenquest import collision

    doc = new_doc("NoDrag")
    asm, slider, _stop = _slider_assembly(doc)
    collision.enable(True)
    try:
        collision.watch(doc)
        _drag(doc, slider, [45])
        assert abs(slider.Placement.Base.x - 45.0) < 1e-9
        assert doc.getObject(collision.HIT_GROUP) is None
    finally:
        collision.enable(False)


def test_collision_check_is_fast_on_100_parts():
    """100 个零件（10×10 排开、互不接触），拖一个：每步检查 < 0.1 s。"""
    import time

    import FreeCAD

    from wenquest import collision

    doc = new_doc("Many")
    places = [(i % 10 * 30, i // 10 * 30, 0) for i in range(100)]
    asm, links = _boxes_assembly(doc, places)
    w = collision.Watcher(asm)
    t = time.time()
    n = 10
    for k in range(n):
        links[0].Placement.Base = FreeCAD.Vector(0, 0, k * 0.5)
        w.check({links[0].Name})
    per = (time.time() - t) / n
    assert per < 0.1, per


def test_real_mouse_drag_in_the_assembly_stops_at_contact():
    """真拖动：装配体进编辑状态，在三维视图里按住滑块往挡块拖（FreeCAD 内核的拖动求解），碰上停在 x=40，
    松开后还在 40（松开时 FreeCAD 会再放一次位置，问渠也拦住）。"""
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

    from wenquest import collision

    doc = new_doc("RealDrag")
    asm, slider, _stop = _slider_assembly(doc)
    Gui.ActiveDocument.setEdit(asm)
    pump(0.5)
    v = Gui.ActiveDocument.ActiveView
    v.viewTop()
    v.fitAll()
    pump(0.5)
    collision.set_stop_at_collision(True)
    collision.enable(True)
    try:
        collision.watch(doc)
        vp = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget)
              if w.metaObject().className() == "Gui::View3DInventorViewer"][-1]
        vp = vp.viewport() if hasattr(vp, "viewport") else vp

        def scr(x):
            px, py = v.getPointOnViewport(FreeCAD.Vector(x, 10, 20))
            return QtCore.QPoint(int(px), int(vp.height() - py))

        QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, scr(5))
        pump(0.1)
        for x in range(9, 80, 4):
            p = scr(x)
            ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)),
                                   QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(vp, ev)
            pump(0.05)
        assert abs(slider.Placement.Base.x - 40.0) < 0.5
        QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, scr(78))
        pump(0.5)
        assert abs(slider.Placement.Base.x - 40.0) < 0.5
        assert collision.watcher(doc).hits == [("Slider", "Stop")]
    finally:
        collision.enable(False)
        Gui.ActiveDocument.resetEdit()
