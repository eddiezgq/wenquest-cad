"""细则-升级FreeCAD26.3：26.3 新出的毛病，我们的补丁（patches/26.3 的 43～45 号）修好了没有。

1.1.4 没有这些毛病，也要过；26.3 官方原版必然不过（第一条会让程序崩溃），所以跳过，只在带补丁的 26.3 上跑（WQ_PATCHED=1）。"""

import glob
import os

import pytest
from fcutil import new_doc, pump
from wenquest.fcapi import global_placement

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _ours():
    import FreeCAD

    if int(FreeCAD.Version()[0]) >= 26 and os.environ.get("WQ_PATCHED") != "1" and os.name != "nt":
        pytest.skip("26.3 官方原版")


def _box_page(doc, box, x=140, y=110):
    import FreeCAD as App

    o = doc.addObject("Part::Feature", "Box")
    o.Shape = box
    page = doc.addObject("TechDraw::DrawPage", "Page")
    t = doc.addObject("TechDraw::DrawSVGTemplate", "T")
    t.Template = App.getResourceDir() + "Mod/TechDraw/Templates/Default_Template_A4_Landscape.svg"
    page.Template = t
    v = doc.addObject("TechDraw::DrawViewPart", "View")
    page.addView(v)
    v.Source, v.Direction, v.XDirection, v.X, v.Y = [o], (0, 0, 1), (1, 0, 0), x, y
    doc.recompute()
    page.ViewObject.show()
    pump(1.5)
    return o, page, v


def test_close_a_drawing_with_the_mouse_on_a_view():
    """43 号：鼠标停在视图上时关文件。官方 26.3 直接崩溃。"""
    import FreeCAD as App
    import Part
    import walkui as U
    from PySide import QtCore

    U.LOG.part("关文件")
    for i in range(3):                       # 图纸页是过一会儿才真正删掉的；那时选中的东西消失也会崩（官方版和我们第一版补丁都崩）
        doc = new_doc("Hover%d" % i)
        _box_page(doc, Part.makeBox(100, 60, 10))
        U.sheet_click(140, 110)
        name = doc.Name
        App.closeDocument(name)
        pump(0.5)
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)      # 平时要等下一次弹窗、动画才轮到
        assert name not in App.listDocuments()


def test_the_origin_can_be_picked_on_a_line():
    """44 号：一条线穿过原点，鼠标放在原点上，选中的是原点（RootPoint），不是线。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    import Part
    from test_round15_gui import Pointer

    doc = new_doc("Root")
    sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    sk.addGeometry(Part.LineSegment(App.Vector(-20, 0, 0), App.Vector(30, 0, 0)), False)
    doc.recompute()
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(0.8)
    p = Pointer()
    p.v.fitAll()
    pump(0.5)
    Gui.Selection.clearSelection()
    p.click(0, 0)
    subs = [n for s in Gui.Selection.getSelectionEx() for n in s.SubElementNames]
    Gui.ActiveDocument.resetEdit()
    assert any("RootPoint" in n for n in subs) and not any("Edge" in n for n in subs), subs


def test_dimension_from_the_origin_with_a_model_edge_on_it():
    """44 号：零件的棱线正好穿过原点（轴的端面），用智能尺寸点原点，标的是到原点的尺寸；
    官方 26.3 抓的是零件棱线，多出一条外部参考线，尺寸标到那条线上。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    import Part
    import walkui as U
    from test_round15_gui import Pointer

    U.LOG.part("标尺寸")
    doc = new_doc("Edge")
    box = doc.addObject("Part::Feature", "Box")
    box.Shape = Part.makeBox(40, 10, 10, App.Vector(0, -5, -5))
    sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    sk.Placement = App.Placement(App.Vector(0, 0, 0), App.Rotation(App.Vector(1, 0, 0), 90))       # XZ 面
    box2 = doc.addObject("Part::Feature", "Box2")
    box2.Shape = Part.makeBox(5, 10, 10, App.Vector(20, -5, 5))                                     # 第二点也压着零件的棱线
    sk.addGeometry(Part.Point(App.Vector(20, 15, 0)), False)
    doc.recompute()
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(0.8)
    p = Pointer(top=False)
    p.v.fitAll()
    pump(0.5)
    pl = global_placement(sk)
    U.button("sketch", "Sketcher_Dimension")
    p.click(0, 0, local=pl)
    p.click(20, 15, local=pl)
    b = U.soon(U.ok, 500)
    p.click(8, 20, local=pl)
    pump(1.0)
    p.end_tool()
    got = [(c.Type, sorted([(c.First, c.FirstPos), (c.Second, c.SecondPos)])) for c in sk.Constraints]
    ext = len(sk.ExternalGeometry)
    U.button("sketch", "Sketcher_LeaveSketch")
    pump(0.5)
    assert b["done"] and ext == 0 and len(got) == 1 and got[0][1] == [(-1, 1), (0, 1)], (got, ext, b["err"])


def test_3d_lines_on_a_section_follow_its_geometry():
    """45 号：剖切原点不在零件中心，用三维坐标画的线（中心线、螺纹线）仍压在零件的边上。100×60×20 的板，
    在 (40, 30, 16) 剖，把顶边 y 0→60、z = 20 画成一条线：图上要和剖视图的上边重合。"""
    import FreeCAD as App
    import Part
    from FreeCAD import Vector as V

    doc = new_doc("Off")
    o, page, v = _box_page(doc, Part.makeBox(100, 60, 20))
    s = doc.addObject("TechDraw::DrawViewSection", "Section")
    page.addView(s)
    s.BaseView, s.Source = v, [o]
    s.SectionNormal, s.Direction, s.XDirection = V(-1, 0, 0), V(-1, 0, 0), V(0, -1, 0)
    s.SectionOrigin = V(40, 30, 16)
    doc.recompute()
    pump(2.0)
    v26 = int(App.Version()[0]) >= 26
    ys = [p.Y for e in s.getVisibleEdges() for p in e.Vertexes]        # 26.3 起默认按屏幕方向给（向下为正），附加线也是；1.1 只有附加线是反的
    top = min(ys) if v26 else max(ys)
    n = len(s.getVisibleEdges())
    s.makeCosmeticLine3D(V(40, 0, 20), V(40, 60, 20))
    doc.recompute()
    pump(1.0)
    new = s.getVisibleEdges()[n:]
    ys = [p.Y if v26 else -p.Y for e in new for p in e.Vertexes]
    assert ys and max(abs(y - top) for y in ys) < 1e-3, (ys, top)


def test_symmetric_pad_of_zero_length_is_an_error_not_a_hang():
    """自己编的 OCCT 要打开错误检查（BUILD_RELEASE_DISABLE_EXCEPTIONS=OFF，和官方一致）：
    缺省关着，零向量算出非数，两侧对称、长度为 0 的拉伸重算时死循环，整个软件卡死。"""
    import FreeCAD as App
    import Part
    from FreeCAD import Vector as V

    doc = new_doc("Zero")
    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sketch")
    P = [V(0, 0), V(50, 0), V(50, 30), V(0, 30)]
    sk.addGeometry([Part.LineSegment(P[i], P[(i + 1) % 4]) for i in range(4)], False)
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile, pad.Length, pad.Midplane = sk, 10, True
    doc.recompute()
    assert abs(pad.Shape.Volume - 15000) < 1e-6
    pad.Length = 0
    doc.recompute()
    assert "Invalid" in pad.State
    pad.Length = 10
    doc.recompute()
    assert "Invalid" not in pad.State and abs(pad.Shape.Volume - 15000) < 1e-6


def test_old_section_keeps_its_place_on_the_page():
    """46 号：1.1.4 存的图纸，剖切原点离零件中心 30 mm。26.3 官方版打开后，剖视图在图上右移 30 mm、下移 6 mm。"""
    from pathlib import Path

    import FreeCAD as App

    doc = App.openDocument(str(Path(__file__).parent / "data" / "section-off-center-1.1.4.FCStd"))
    pump(1.5)
    s = doc.Sec

    def place():
        ps = [p for e in s.getVisibleEdges() for p in e.Vertexes]
        return [round(f(getattr(p, k) for p in ps), 3) for k in "XY" for f in (min, max)]

    assert abs(s.SectionOrigin.x - 20) < 1e-9
    if s.getVisibleEdges():                                                                # 1.1 打开时先不画，重算才有
        assert place() == [-50, 50, -10, 10]                                               # 零件长 100、高 20，中心在视图位置上
    s.touch()
    doc.recompute()
    pump(1.5)
    assert place() == [-50, 50, -10, 10]
    if hasattr(s, "CenterOnOrigin"):
        assert not s.CenterOnOrigin
        new = doc.addObject("TechDraw::DrawViewSection", "New")                                # 新建的照 26.3 的规矩
        assert new.CenterOnOrigin


def test_export_a_page_that_was_never_opened(tmp_path):
    """47 号：脚本建图纸（先给图框文件、再挂到图纸上），没打开过就导出 PDF。官方 26.3 用空指针：Linux 直接崩，
    Windows 上接成“Access violation”，导出的是白纸，后面随机出错。以后由本条和 bench-sw 的 fault.txt 先发现。"""
    import FreeCAD as App
    import Part
    import TechDrawGui

    doc = new_doc("NeverOpened")
    o = doc.addObject("Part::Feature", "Box")
    o.Shape = Part.makeBox(100, 60, 10)
    t = doc.addObject("TechDraw::DrawSVGTemplate", "T")
    t.Template = sorted(glob.glob(os.path.join(App.getResourceDir(), "Mod/TechDraw/Templates/**/A3_Landscape*.svg"), recursive=True))[0]
    page = doc.addObject("TechDraw::DrawPage", "Page")
    page.Template = t
    v = doc.addObject("TechDraw::DrawViewPart", "View")
    page.addView(v)
    v.Source, v.Direction = [o], (0, 0, 1)
    doc.recompute()
    pump(0.5)
    pdf = str(tmp_path / "never.pdf")
    TechDrawGui.exportPageAsPdf(page, pdf)
    # 26.3（补丁 47）有图框和标题栏；1.1.4 这样导出不崩、但没有图框，只有 3 KB
    assert os.path.getsize(pdf) > (8000 if int(App.Version()[0]) >= 26 else 1000)


def test_mate_direction_is_not_decided_by_rounding():
    """48 号：两根轴垂直时，配合朝哪边都一样近；点积是 ±1e-16，原来按它的正负定方向，同样的操作结果时左时右。"""
    import FreeCAD as App

    if int(App.Version()[0]) < 26:
        pytest.skip("补丁 48 在 26.3 那一套里")
    import UtilsAssembly as UA

    x = App.Placement(App.Vector(), App.Rotation(App.Vector(0, 0, 1), App.Vector(1, 0, 0)))
    got = {UA.arePlacementSameDir(x, App.Placement(App.Vector(), App.Rotation(App.Vector(0, 0, 1), App.Vector(e, 0, 1))))
           for e in (-1e-12, -1e-15, 0.0, 1e-15, 1e-12)}
    assert got == {False}, got
    assert UA.arePlacementSameDir(x, x)


def test_saved_picture_has_no_navigation_cube(tmp_path):
    """49 号：存图片时导航方块也画进去、盖在模型上（官方 26.3）。空文档存一张白底图，应该全白。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    new_doc("Blank")
    v = Gui.ActiveDocument.ActiveView
    axes = v.hasAxisCross()
    v.setAxisCross(False)
    pump(0.3)
    p = str(tmp_path / "blank.png")
    v.saveImage(p, 200, 150, "White")
    v.setAxisCross(axes)
    im = QtGui.QImage(p)
    assert im.width() == 200
    dark = sum(1 for x in range(200) for y in range(150) if im.pixelColor(x, y).lightness() < 250)
    assert dark == 0, dark


def test_constraint_icon_does_not_block_a_line_while_a_tool_is_active():
    """50 号：标尺寸时约束图标点不了，也不该挡住旁边的线。官方 26.3 按位置找图标、不管这个开关：图标旁边的短线点不中
    （Windows 上连杆底边 8 mm，服务器走查标不上尺寸）。把图标的范围调大一点，让图标一定压着线。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    import Part
    import Sketcher
    import walkui as U
    from test_round15_gui import Pointer

    U.LOG.part("标尺寸")
    par = App.ParamGet("User parameter:BaseApp/Preferences/View")
    old = par.GetInt("ConstraintIconHitPadding", 3)
    par.SetInt("ConstraintIconHitPadding", 14)
    doc = new_doc("Icon")
    try:
        sk = doc.addObject("Sketcher::SketchObject", "Sketch")
        sk.addGeometry(Part.LineSegment(App.Vector(-9, 5, 0), App.Vector(9, 5, 0)), False)
        sk.addConstraint(Sketcher.Constraint("Horizontal", 0))
        doc.recompute()
        Gui.ActiveDocument.setEdit(sk.Name)
        pump(0.8)
        p = Pointer()
        p.v.fitAll()
        p.v.getCameraNode().height = 150                   # 18 mm 的线在屏幕上只有几十个像素
        pump(0.5)

        def under(x):
            p.move(x, 5)
            return [n for n in getattr(Gui.Selection.getPreselection(), "SubElementNames", []) if n]

        idle = under(0.0)                                  # 没有工具时，图标照旧能点
        U.button("sketch", "Sketcher_Dimension")
        got = [under(x) for x in (-1.0, 0.0, 1.0)]
        if int(App.Version()[0]) >= 26:
            assert any("Constraint" in n for n in idle), idle
        assert all(any("Edge1" in n for n in g) for g in got), got
    finally:
        par.SetInt("ConstraintIconHitPadding", old)
        Gui.runCommand("Sketcher_StopOperation")           # 工具开着就退出草图，1.1.4 会崩
        pump(0.3)
        Gui.ActiveDocument.resetEdit()


def test_change_workbench_after_an_assembly_was_edited_twice_and_closed():
    """51 号：双击装配体进去编辑、退出、再进去，关掉文件，然后切换工作台。官方 26.3 每进一次就多接一条“工作台切换”的信号，
    退出时不断开，文件关了以后还去找已经删掉的装配体：Windows 上报 Access violation（服务器实测 2.9、30 轮就是它），
    Linux 上碰运气。这里数信号的接收者：进出、关掉以后要和原来一样多。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    from PySide import QtCore

    if int(App.Version()[0]) < 26:
        pytest.skip("1.1.4 没有这条信号连接")
    mw = Gui.getMainWindow()

    def n():
        return mw.receivers(QtCore.SIGNAL("workbenchActivated(QString)"))

    Gui.activateWorkbench("AssemblyWorkbench")
    pump(0.3)
    n0 = n()
    doc = new_doc("Twice")
    a = doc.addObject("Assembly::AssemblyObject", "Assembly")
    doc.recompute()
    for _ in range(2):
        Gui.ActiveDocument.setEdit(a.Name)
        pump(0.3)
        assert n() == n0 + 1, (n0, n())
        Gui.ActiveDocument.resetEdit()
        pump(0.3)
        assert n() == n0, (n0, n())
    Gui.ActiveDocument.setEdit(a.Name)                       # 编辑着就关文件
    pump(0.3)
    App.closeDocument(doc.Name)
    pump(0.3)
    assert n() == n0, (n0, n())
    Gui.activateWorkbench("PartDesignWorkbench")
    pump(0.3)


def test_global_placement_matches_freecad():
    """fcapi.global_placement 和 FreeCAD 原来的 getGlobalPlacement 一样：草图在体里、体在零件里、零件在装配里，每层都转过、挪过。"""
    import warnings

    import FreeCAD
    from fcutil import new_doc

    from wenquest.fcapi import global_placement, is_geo

    doc = new_doc("GlobalPl")
    R, V = FreeCAD.Rotation, FreeCAD.Vector
    asm = doc.addObject("Assembly::AssemblyObject", "Asm")
    part, body = doc.addObject("App::Part", "Part"), doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sk")
    part.addObject(body)
    asm.addObject(part)
    for o, pl in ((asm, FreeCAD.Placement(V(1, 2, 3), R(V(0, 0, 1), 30))), (part, FreeCAD.Placement(V(10, 0, 5), R(V(1, 0, 0), 40))),
                  (body, FreeCAD.Placement(V(0, 7, 0), R(V(0, 1, 0), 50))), (sk, FreeCAD.Placement(V(2, 2, 2), R(V(1, 1, 0), 20)))):
        o.Placement = pl
    doc.recompute()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for o in (asm, part, body, sk):
            assert is_geo(o)
            if hasattr(o, "getGlobalPlacement"):            # 27.2 取消以后只验下面的手算
                assert global_placement(o).isSame(o.getGlobalPlacement(), 1e-9), o.Name
    want = asm.Placement.multVec(part.Placement.multVec(body.Placement.multVec(sk.Placement.multVec(V(1, 2, 3)))))
    assert (global_placement(sk).multVec(V(1, 2, 3)) - want).Length < 1e-9
    link = doc.addObject("App::Link", "Ln")
    assert not is_geo(link) and not is_geo(None)
    FreeCAD.closeDocument(doc.Name)
