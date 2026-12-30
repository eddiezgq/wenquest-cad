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
    get = interference.get_transparency
    assert [get(k) for k in links] == [60, 60, 60]  # 有干涉：零件都半透明，红色干涉体看得见
    panel.table.selectRow(0)
    pump(0.1)
    assert [get(k) for k in links] == [40, 40, 85]  # 同一零件的三个实例各管各的
    assert not Gui.Selection.getSelectionEx()  # 不选零件：选中色会盖住红色干涉体（12-03 本机实测）
    panel.reject()
    pump(0.2)
    assert not [o for o in doc.Objects if o.Name.startswith("WQ_")]
    assert [get(k) for k in links] == [0, 0, 0] and not any(k.ViewObject.OverrideMaterial for k in links)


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
        _drag(doc, slider, [40])  # 停住后还贴着（不穿进去）：红色留着，不闪掉
        assert w.hits == [("Slider", "Stop")] and doc.getObject(collision.HIT_GROUP) is not None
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


def test_ribbon_switch_buttons_toggle_and_show_state():
    """命令区上的“碰撞检测”按钮：鼠标点一下开、再点一下关，按钮显示按下状态（12-03 本机实测发现点了没反应）。"""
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

    doc = new_doc("Switch")
    _slider_assembly(doc)
    collision.enable(False)
    pump(1.0)  # 命令区按文档切到装配页
    btn = [b for b in Gui.getMainWindow().findChildren(QtWidgets.QToolButton)
           if b.objectName() == "wqbtn:WQ_CollisionDetection" and b.isVisible()]
    assert btn, "命令区上没找到“碰撞检测”按钮"
    b = btn[0]
    try:
        QtTest.QTest.mouseClick(b, QtCore.Qt.LeftButton)
        pump(0.2)
        assert collision.enabled() and b.isChecked()
        QtTest.QTest.mouseClick(b, QtCore.Qt.LeftButton)
        pump(0.2)
        assert not collision.enabled() and not b.isChecked()
    finally:
        collision.enable(False)


def test_advanced_mates_dropdown_lists_the_commands_directly():
    """命令区“高级配合”下拉：点开直接是全部高级配合命令（不再多一层），点按钮本身运行第一个命令（限制距离）。
    12-03 本机实测发现：下拉里只有一个“高级配合 ▸”，点按钮本身没反应。"""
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

    from wenquest import mates, taskpanel

    doc = new_doc("Dropdown")
    _slider_assembly(doc)
    pump(1.0)
    btn = [b for b in Gui.getMainWindow().findChildren(QtWidgets.QToolButton)
           if b.objectName() == "wqbtn:group:Advanced Mates" and b.isVisible()]
    assert btn, "命令区上没找到“高级配合”"
    b = btn[0]
    names = [a.property("wq_command") for a in b.menu().actions()]
    assert names == ["WQ_LimitDistance", "WQ_LimitAngle", "WQ_WidthMate", "WQ_SymmetricMate", "WQ_PathMate",
                     "WQ_LinearCoupler"]
    assert all(a.menu() is None for a in b.menu().actions())
    shown = []
    old = mates._message
    mates._message = shown.append  # 没选面时提示，不弹模态框挡住测试
    try:
        Gui.Selection.clearSelection()
        QtTest.QTest.mouseClick(b, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(8, b.height() // 2))
        pump(0.3)
    finally:
        mates._message = old
    assert taskpanel._LAST["cmd"] == "WQ_LimitDistance" and shown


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


# ---------------------------------------------------------------- 5.3 高级配合
def _ground(asm, link):
    import JointObject

    from wenquest import mates

    g = mates.joint_group(asm).newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(g, link)
    return g


def _face_at(shape, normal, coord):
    """形体上法向为 normal、在该方向坐标为 coord 的平面名（FaceN）。"""
    import FreeCAD

    n = FreeCAD.Vector(*normal)
    for i, f in enumerate(shape.Faces):
        try:
            fn = f.normalAt(0, 0)
        except Exception:
            continue
        axis = FreeCAD.Vector(abs(n.x), abs(n.y), abs(n.z))
        if (fn - n).Length < 1e-6 and abs(f.CenterOfMass.dot(axis) - coord * 1.0) < 1e-6:
            return "Face{}".format(i + 1)
    raise LookupError((normal, coord))


def _ref(asm, sub):
    from wenquest import mates

    return mates.ref_of(asm, asm, sub)


def _rail_assembly(doc, block_x=20.0):
    """导轨 100×20×5（接地）+ 滑块 10×20×10，滑块沿 x 滑动（两条 x 向底边做滑动配合）。"""
    import FreeCAD

    from wenquest import mates

    base = doc.addObject("Part::Box", "RailPart")
    base.Length, base.Width, base.Height = 100, 20, 5
    blk = doc.addObject("Part::Box", "BlockPart")
    blk.Length, blk.Width, blk.Height = 10, 20, 10
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    a = asm.newObject("App::Link", "Rail")
    a.LinkedObject = base
    b = asm.newObject("App::Link", "Block")
    b.LinkedObject = blk
    b.Placement.Base = FreeCAD.Vector(block_x, 0, 5)
    base.Visibility = blk.Visibility = False
    doc.recompute()
    _ground(asm, a)

    def xedge(shape, z):
        for i, e in enumerate(shape.Edges):
            p, q = e.Vertexes[0].Point, e.Vertexes[-1].Point
            if abs(p.z - z) < 1e-6 and abs(q.z - z) < 1e-6 and abs(p.y) < 1e-6 and abs(q.y) < 1e-6 and abs(p.x - q.x) > 1:
                return "Edge{}".format(i + 1)

    j = mates.new_joint(asm, "Slider", _ref(asm, "Rail." + xedge(base.Shape, 5)), _ref(asm, "Block." + xedge(blk.Shape, 0)))
    b.Placement.Base = FreeCAD.Vector(block_x, 0, 5)  # 滑动配合会把两条边的中点对齐，挪回要的位置
    doc.recompute()
    return asm, a, b, j


def test_limit_distance_maps_to_the_slider_limits():
    """限制距离：导轨左端面（x=0）到滑块左面的距离限在 10–30 mm：用已有的滑动配合的限位；
    滑块现在在 40（超出）→ 挪进来到 30；拖动（真鼠标）往右拖不过 30、往左拖不过 10。"""
    from wenquest import mates

    doc = new_doc("LimitD")
    asm, rail, block, slider = _rail_assembly(doc, block_x=40.0)
    f_rail = _face_at(rail.LinkedObject.Shape, (-1, 0, 0), 0)
    f_block = _face_at(block.LinkedObject.Shape, (-1, 0, 0), 0)
    j, created = mates.limit_distance(asm, _ref(asm, "Rail." + f_rail), _ref(asm, "Block." + f_block), 10, 30)
    assert j is slider and not created
    assert j.EnableLengthMin and j.EnableLengthMax
    assert abs(block.Placement.Base.x - 30.0) < 1e-6  # 挪进限位
    s, _phi, _z = mates.joint_offset(j)
    lo, hi = mates._f(j.LengthMin), mates._f(j.LengthMax)
    assert abs((hi - lo) - 20.0) < 1e-6
    assert min(abs(s - hi), abs(s - lo)) < 1e-6  # 停在限位边上
    for target, expect in ((95, 30.0), (-20, 10.0)):
        _mouse_drag_x(doc, asm, block, target)
        assert abs(block.Placement.Base.x - expect) < 0.5, (target, block.Placement.Base.x)


def _mouse_drag_x(doc, asm, link, target_x):
    """装配体编辑状态下，按住零件上表面中心沿 x 拖到 target_x（真鼠标事件）。"""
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
    v = Gui.ActiveDocument.ActiveView
    v.viewTop()
    v.fitAll()
    pump(0.3)
    vp = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget)
          if w.metaObject().className() == "Gui::View3DInventorViewer"][-1]
    vp = vp.viewport() if hasattr(vp, "viewport") else vp
    bb = link.Shape.BoundBox if hasattr(link, "Shape") else None
    x0 = (bb.XMin + bb.XMax) / 2 if bb else link.Placement.Base.x + 5
    y0 = (bb.YMin + bb.YMax) / 2 if bb else 10
    z0 = bb.ZMax if bb else 15

    def scr(x):
        px, py = v.getPointOnViewport(FreeCAD.Vector(x, y0, z0))
        return QtCore.QPoint(int(px), int(vp.height() - py))

    QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, scr(x0))
    pump(0.1)
    n = 30
    for k in range(1, n + 1):
        p = scr(x0 + (target_x - x0) * k / n)
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)),
                               QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(vp, ev)
        pump(0.03)
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, scr(target_x))
    pump(0.3)
    Gui.ActiveDocument.resetEdit()
    pump(0.2)


def test_width_mate_centres_the_tab_and_follows_the_groove():
    """宽度：10 宽的凸台放进 16 宽的槽：两边各 3；槽改成 20 宽：两边各 5。"""
    import FreeCAD

    from wenquest import mates

    doc = new_doc("Width")
    # 槽：两块 10×20×10 的墙之间留 16（墙由同一个零件 U 形件给出：底板 + 两墙，槽宽由参数决定）
    wall_l = doc.addObject("Part::Box", "WallL")
    wall_l.Length, wall_l.Width, wall_l.Height = 10, 20, 10
    wall_r = doc.addObject("Part::Box", "WallR")
    wall_r.Length, wall_r.Width, wall_r.Height = 10, 20, 10
    wall_r.Placement.Base = FreeCAD.Vector(26, 0, 0)  # 槽 x ∈ [10, 26]，宽 16
    u = doc.addObject("Part::MultiFuse", "Channel")
    u.Shapes = [wall_l, wall_r]
    tab = doc.addObject("Part::Box", "TabPart")
    tab.Length, tab.Width, tab.Height = 10, 20, 10
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    a = asm.newObject("App::Link", "Groove")
    a.LinkedObject = u
    b = asm.newObject("App::Link", "Tab")
    b.LinkedObject = tab
    b.Placement.Base = FreeCAD.Vector(11, 0, 0)
    for o in (wall_l, wall_r, u, tab):
        o.Visibility = False
    doc.recompute()
    _ground(asm, a)
    g1 = _face_at(u.Shape, (1, 0, 0), 10)  # 左墙的右面，法向 +x（朝槽里）
    g2 = _face_at(u.Shape, (-1, 0, 0), 26)
    t1 = _face_at(tab.Shape, (-1, 0, 0), 0)
    t2 = _face_at(tab.Shape, (1, 0, 0), 10)
    j = mates.width_mate(asm, [_ref(asm, "Groove." + g1), _ref(asm, "Groove." + g2)],
                         [_ref(asm, "Tab." + t1), _ref(asm, "Tab." + t2)])
    assert abs(mates._f(j.Distance) - 3.0) < 1e-9
    assert abs(b.Placement.Base.x - 13.0) < 1e-6  # 两边各 3
    assert mates.mate_data(j)["kind"] == "width"
    from wenquest import nativemates

    if nativemates.supported():
        assert nativemates.migrate(asm) == 1  # 3b 的求解器：打开文件时换成原生宽度（test_native_mates_gui 里细测）
    wall_r.Placement.Base = FreeCAD.Vector(30, 0, 0)  # 槽改成 20 宽
    doc.recompute()
    pump(0.2)
    if nativemates.supported():
        assert [m.WQMateType for m in nativemates.mates_of(asm)] == ["Width"]
    else:
        assert abs(mates._f(j.Distance) - 5.0) < 1e-9
    assert abs(b.Placement.Base.x - 15.0) < 1e-6  # 两边各 5


def test_symmetric_mate_mirrors_the_second_part():
    """对称：对称面 x=0（接地件的面），块 B 的左面在 x=10，块 C 的右面跟着在 x=−10；B 挪到 x=25，C 到 −25。"""
    import FreeCAD

    from wenquest import mates

    doc = new_doc("Sym")
    g = doc.addObject("Part::Box", "GroundPart")
    g.Length, g.Width, g.Height = 50, 10, 10
    box = doc.addObject("Part::Box", "BlockPart")
    box.Length, box.Width, box.Height = 10, 10, 10
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    a = asm.newObject("App::Link", "Ground")
    a.LinkedObject = g
    a.Placement.Base = FreeCAD.Vector(-50, -30, 0)  # x ∈ [−50, 0]，右面 x=0 是对称面
    b = asm.newObject("App::Link", "B")
    b.LinkedObject = box
    b.Placement.Base = FreeCAD.Vector(10, 0, 0)
    c = asm.newObject("App::Link", "C")
    c.LinkedObject = box
    c.Placement.Base = FreeCAD.Vector(-30, 0, 0)
    g.Visibility = box.Visibility = False
    doc.recompute()
    _ground(asm, a)
    _ground(asm, b)  # B 不动，看 C 跟着
    s = _face_at(g.Shape, (1, 0, 0), 50)  # 零件自己坐标里 x=50，装配里在 x=0
    e1 = _face_at(box.Shape, (-1, 0, 0), 0)  # B 的左面
    e2 = _face_at(box.Shape, (1, 0, 0), 10)  # C 的右面
    j = mates.symmetric_mate(asm, _ref(asm, "Ground." + s), _ref(asm, "B." + e1), _ref(asm, "C." + e2))
    assert abs(c.Placement.Base.x - (-20.0)) < 1e-6, c.Placement  # C 右面在 −10
    # B 挪到 x=25（左面 25）：C 右面到 −25
    for o in mates.joint_group(asm).Group:
        if getattr(o, "ObjectToGround", None) is b:
            doc.removeObject(o.Name)
    b.Placement.Base = FreeCAD.Vector(25, 0, 0)
    mates.update(asm)
    assert abs(c.Placement.Base.x - (-35.0)) < 1e-6, c.Placement
    assert abs(b.Placement.Base.x - 25.0) < 1e-6


def test_symmetric_mate_follows_by_itself():
    """对称：不调用 update，B 一挪（放置变了），C 自动跟着对称。"""
    import FreeCAD

    from wenquest import mates

    doc = new_doc("Sym2")
    g = doc.addObject("Part::Box", "GroundPart")
    g.Length, g.Width, g.Height = 50, 10, 10
    box = doc.addObject("Part::Box", "BlockPart")
    box.Length, box.Width, box.Height = 10, 10, 10
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    a = asm.newObject("App::Link", "Ground")
    a.LinkedObject = g
    a.Placement.Base = FreeCAD.Vector(-50, -30, 0)
    b = asm.newObject("App::Link", "B")
    b.LinkedObject = box
    b.Placement.Base = FreeCAD.Vector(10, 0, 0)
    c = asm.newObject("App::Link", "C")
    c.LinkedObject = box
    c.Placement.Base = FreeCAD.Vector(-30, 0, 0)
    g.Visibility = box.Visibility = False
    doc.recompute()
    _ground(asm, a)
    mates.symmetric_mate(asm, _ref(asm, "Ground." + _face_at(g.Shape, (1, 0, 0), 50)),
                         _ref(asm, "B." + _face_at(box.Shape, (-1, 0, 0), 0)),
                         _ref(asm, "C." + _face_at(box.Shape, (1, 0, 0), 10)))
    b.Placement = FreeCAD.Placement(FreeCAD.Vector(30, 0, 0), FreeCAD.Rotation())
    pump(0.3)
    from wenquest import nativemates

    if nativemates.supported():
        # 3b：对称在求解器里、双向：改完位置求解一次，B、C 一起保持对称（不再是 C 单向跟着 B）
        doc.recompute()
        pump(0.2)
        asm.solve()
        assert abs(b.Placement.Base.x + (c.Placement.Base.x + 10)) < 1e-6, (b.Placement, c.Placement)
        return
    assert abs(c.Placement.Base.x - (-40.0)) < 1e-6, c.Placement


def test_limit_angle_maps_to_the_revolute_limits():
    """限制角度：门（40×2×30）绕底面中心的竖轴转（转动配合），门的前面和底座的前面夹角限在 0–90°：
    换算成转动配合的转角限位，宽 90°；没有转动配合时提示、不建。"""
    import FreeCAD

    from wenquest import mates

    doc = new_doc("Door")
    base = doc.addObject("Part::Box", "BasePart")
    base.Length, base.Width, base.Height = 60, 60, 5
    door = doc.addObject("Part::Box", "DoorPart")
    door.Length, door.Width, door.Height = 40, 2, 30
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    a = asm.newObject("App::Link", "Base")
    a.LinkedObject = base
    d = asm.newObject("App::Link", "Door")
    d.LinkedObject = door
    d.Placement.Base = FreeCAD.Vector(10, 29, 5)
    base.Visibility = door.Visibility = False
    doc.recompute()
    _ground(asm, a)
    f_base = _face_at(base.Shape, (0, -1, 0), 0)
    f_door = _face_at(door.Shape, (0, -1, 0), 0)
    try:
        mates.limit_angle(asm, _ref(asm, "Base." + f_base), _ref(asm, "Door." + f_door), 0, 90)
        raise AssertionError("没有转动配合时应该提示")
    except LookupError:
        pass
    rev = mates.new_joint(asm, "Revolute", _ref(asm, "Base." + _face_at(base.Shape, (0, 0, 1), 5)),
                          _ref(asm, "Door." + _face_at(door.Shape, (0, 0, -1), 0)))
    doc.recompute()
    j = mates.limit_angle(asm, _ref(asm, "Base." + f_base), _ref(asm, "Door." + f_door), 0, 90)
    assert j is rev and j.EnableAngleMin and j.EnableAngleMax
    lo, hi = mates._f(j.AngleMin), mates._f(j.AngleMax)
    assert abs((hi - lo) - 90.0) < 1e-6
    _s, phi, _z = mates.joint_offset(j)
    assert lo - 1e-6 <= phi <= hi + 1e-6  # 现在 0°：在限位里（边上）


def test_limit_angle_holds_in_a_real_drag():
    """真鼠标转门：往一个方向转过 180° 停在 90°；再往回转过头停在 0°。"""
    import math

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

    from wenquest import mates

    doc = new_doc("DoorDrag")
    base = doc.addObject("Part::Box", "BasePart")
    base.Length, base.Width, base.Height = 60, 60, 5
    door = doc.addObject("Part::Box", "DoorPart")
    door.Length, door.Width, door.Height = 40, 2, 30
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    a = asm.newObject("App::Link", "Base")
    a.LinkedObject = base
    d = asm.newObject("App::Link", "Door")
    d.LinkedObject = door
    d.Placement.Base = FreeCAD.Vector(10, 29, 5)
    base.Visibility = door.Visibility = False
    doc.recompute()
    _ground(asm, a)
    mates.new_joint(asm, "Revolute", _ref(asm, "Base." + _face_at(base.Shape, (0, 0, 1), 5)),
                    _ref(asm, "Door." + _face_at(door.Shape, (0, 0, -1), 0)))
    doc.recompute()
    j = mates.limit_angle(asm, _ref(asm, "Base." + _face_at(base.Shape, (0, -1, 0), 0)),
                          _ref(asm, "Door." + _face_at(door.Shape, (0, -1, 0), 0)), 0, 90)
    Gui.ActiveDocument.setEdit(asm)
    pump(0.3)
    v = Gui.ActiveDocument.ActiveView
    v.viewTop()
    v.fitAll()
    pump(0.3)
    vp = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget)
          if w.metaObject().className() == "Gui::View3DInventorViewer"][-1]
    vp = vp.viewport() if hasattr(vp, "viewport") else vp

    def scr(ang):  # 转轴 (30, 30)，半径 18 处、门顶上
        p = FreeCAD.Vector(30 + 18 * math.cos(math.radians(ang)), 30 + 18 * math.sin(math.radians(ang)), 35)
        px, py = v.getPointOnViewport(p)
        return QtCore.QPoint(int(px), int(vp.height() - py))

    def sweep(angles):
        QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, scr(angles[0]))
        pump(0.1)
        for ang in angles:
            p = scr(ang)
            ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)),
                                   QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(vp, ev)
            pump(0.03)
        QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, scr(angles[-1]))
        pump(0.3)
        return mates.joint_offset(j)[1]

    try:
        assert abs(sweep(list(range(0, 181, 5))) - 90.0) < 0.5
        assert abs(sweep(list(range(90, -91, -5))) - 0.0) < 0.5
    finally:
        Gui.ActiveDocument.resetEdit()


# ---------------------------------------------------------------- 5.5 智能配合
def _peg_and_plate(doc):
    """带 Φ8 通孔的板（40×40×10，孔心 (20, 20)，接地）+ Φ8×20 的销（放在旁边）。"""
    import FreeCAD

    plate_box = doc.addObject("Part::Box", "PlateBox")
    plate_box.Length, plate_box.Width, plate_box.Height = 40, 40, 10
    hole = doc.addObject("Part::Cylinder", "Hole")
    hole.Radius, hole.Height = 4, 10
    hole.Placement.Base = FreeCAD.Vector(20, 20, 0)
    plate = doc.addObject("Part::Cut", "PlateCut")
    plate.Base, plate.Tool = plate_box, hole
    pin = doc.addObject("Part::Cylinder", "PinPart")
    pin.Radius, pin.Height = 4, 20
    doc.recompute()
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    a = asm.newObject("App::Link", "Plate")
    a.LinkedObject = plate
    b = asm.newObject("App::Link", "Pin")
    b.LinkedObject = pin
    b.Placement.Base = FreeCAD.Vector(70, 10, 0)
    for o in (plate_box, hole, plate, pin):
        o.Visibility = False
    doc.recompute()
    _ground(asm, a)
    return asm, a, b, plate, pin


def _edge_circle_at(shape, z):
    for i, e in enumerate(shape.Edges):
        if "Circle" in e.Curve.TypeId and abs(e.Curve.Location.z - z) < 1e-6:
            return "Edge{}".format(i + 1)
    raise LookupError(z)


def _cyl_face(shape):
    for i, f in enumerate(shape.Faces):
        if "Cylinder" in f.Surface.TypeId:
            return "Face{}".format(i + 1)
    raise LookupError("cylinder")


def _axis_of(link):
    """销的轴线（世界坐标）：(底面圆心, 方向)。"""
    import FreeCAD

    pl = link.Placement
    return pl.multVec(FreeCAD.Vector(0, 0, 0)), pl.Rotation.multVec(FreeCAD.Vector(0, 0, 1))


def test_smart_mate_peg_into_hole_by_circular_edges():
    """销的底圆边拖到孔的上圆边：转动配合；销轴线和孔轴线重合（< 0.01 mm），销底面落在板上表面。"""
    import FreeCAD

    from wenquest import smartmate

    doc = new_doc("Peg")
    asm, plate_l, pin_l, plate, pin = _peg_and_plate(doc)
    r_pin = _ref(asm, "Pin." + _edge_circle_at(pin.Shape, 0))
    r_hole = _ref(asm, "Plate." + _edge_circle_at(plate.Shape, 10))
    assert smartmate.infer(asm, r_pin, r_hole) == "Revolute"
    j, kind = smartmate.smart_mate(asm, r_pin, r_hole)
    assert kind == "Revolute" and j.JointType == "Revolute"
    base, axis = _axis_of(pin_l)
    hole_axis_pt = FreeCAD.Vector(20, 20, 0)
    off = (base - hole_axis_pt) - axis * (base - hole_axis_pt).dot(axis)
    assert off.Length < 0.01 and abs(abs(axis.z) - 1) < 1e-6
    assert abs(base.z - 10.0) < 0.01  # 销的底圆心在孔上口


def test_smart_mate_cylinder_faces_make_concentric():
    import FreeCAD

    from wenquest import smartmate

    doc = new_doc("Concentric")
    asm, plate_l, pin_l, plate, pin = _peg_and_plate(doc)
    r_pin = _ref(asm, "Pin." + _cyl_face(pin.Shape))
    r_hole = _ref(asm, "Plate." + _cyl_face(plate.Shape))
    j, kind = smartmate.smart_mate(asm, r_pin, r_hole)
    assert kind == "Cylindrical"
    base, axis = _axis_of(pin_l)
    off = (base - FreeCAD.Vector(20, 20, 0))
    off = off - axis * off.dot(axis)
    assert off.Length < 0.01 and abs(abs(axis.z) - 1) < 1e-6


def test_smart_mate_planes_become_coincident_and_face_each_other():
    """方块的底面拖到底座的上表面：距离 0，两面重合、法向相反。"""
    import FreeCAD

    from wenquest import mates, smartmate

    doc = new_doc("Planes")
    asm, links = _boxes_assembly(doc, [(0, 0, 0), (50, 10, 30)])
    _ground(asm, links[0])
    cube = doc.getObject("Cube").Shape
    r_top = _ref(asm, "Block1." + _face_at(cube, (0, 0, 1), 20))
    r_bottom = _ref(asm, "Block2." + _face_at(cube, (0, 0, -1), 0))
    j, kind = smartmate.smart_mate(asm, r_bottom, r_top)
    assert kind == "Distance" and abs(mates._f(j.Distance)) < 1e-9
    fb = mates.face_world(asm, mates.ref_path(asm, r_bottom))
    c, n = mates.plane_of(fb)
    assert abs(c.z - 20.0) < 1e-6 and abs(n.z + 1.0) < 1e-6  # 贴在上表面、朝下
    assert links[1].Placement.Base.z > 19.9  # 方块在底座上面，没穿进去


def test_smart_mate_refuses_unknown_pairs():
    from wenquest import smartmate

    doc = new_doc("Unknown")
    asm, plate_l, pin_l, plate, pin = _peg_and_plate(doc)
    n_before = len(doc.Objects)
    r_pt = _ref(asm, "Pin.Vertex1")
    r_cyl = _ref(asm, "Plate." + _cyl_face(plate.Shape))
    assert smartmate.infer(asm, r_pt, r_cyl) is None
    assert smartmate.smart_mate(asm, r_pt, r_cyl) == (None, None)
    assert len(doc.Objects) == n_before


def test_alt_drag_in_the_3d_view_makes_a_smart_mate():
    """真鼠标：三维视图里按住 Alt，从方块 2 的侧面拖到方块 1 的侧面上松开：建好重合配合。"""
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

    from wenquest import smartmate

    doc = new_doc("AltDrag")
    asm, links = _boxes_assembly(doc, [(0, 0, 0), (60, 0, 0)])
    _ground(asm, links[0])
    v = Gui.ActiveDocument.ActiveView
    v.viewTop()
    v.fitAll()
    pump(0.3)
    h = smartmate.install_alt_drag(v)
    vp = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget)
          if w.metaObject().className() == "Gui::View3DInventorViewer"][-1]
    vp = vp.viewport() if hasattr(vp, "viewport") else vp

    def scr(x, y, z=20):
        px, py = v.getPointOnViewport(FreeCAD.Vector(x, y, z))
        return QtCore.QPoint(int(px), int(vp.height() - py))

    alt = QtCore.Qt.AltModifier
    QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, alt, scr(70, 10))  # 方块 2 的上表面
    pump(0.1)
    for k in range(1, 11):
        p = scr(70 - 6 * k, 10)
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)),
                               QtCore.Qt.NoButton, QtCore.Qt.LeftButton, alt)
        QtWidgets.QApplication.sendEvent(vp, ev)
        pump(0.02)
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, alt, scr(10, 10))  # 方块 1 的上表面
    pump(0.5)
    j, kind = h.last
    assert kind == "Distance" and j is not None
    # 两个上表面重合、法向相反：方块 2 翻过来扣在方块 1 的上表面上
    from wenquest import mates

    cube = doc.getObject("Cube").Shape
    top = _face_at(cube, (0, 0, 1), 20)
    c1, n1 = mates.plane_of(mates.face_world(asm, "Block1." + top))
    c2, n2 = mates.plane_of(mates.face_world(asm, "Block2." + top))
    assert abs(c1.z - c2.z) < 1e-6 and n1.dot(n2) < -0.999
