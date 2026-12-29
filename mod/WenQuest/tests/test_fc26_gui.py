"""细则-升级FreeCAD26.3：26.3 新出的毛病，我们的补丁（patches/26.3 的 43～45 号）修好了没有。

1.1.4 没有这些毛病，也要过；26.3 官方原版必然不过（第一条会让程序崩溃），所以跳过，只在带补丁的 26.3 上跑（WQ_PATCHED=1）。"""

import os

import pytest
from fcutil import new_doc, pump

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

    U.LOG.part("关文件")
    doc = new_doc("Hover")
    _box_page(doc, Part.makeBox(100, 60, 10))
    U.sheet_click(140, 110)
    name = doc.Name
    App.closeDocument(name)
    pump(0.5)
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


def test_3d_lines_on_a_section_follow_its_geometry():
    """45 号：剖切原点不在零件中心，用三维坐标画的线（中心线、螺纹线）仍压在零件的边上。100×60×20 的板，
    在 (40, 30, 16) 剖，把顶边 y 0→60、z = 20 画成一条线：图上要和剖视图的上边重合。"""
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
    top = max(p.Y for e in s.getVisibleEdges() for p in e.Vertexes)
    n = len(s.getVisibleEdges())
    s.makeCosmeticLine3D(V(40, 0, 20), V(40, 60, 20))
    doc.recompute()
    pump(1.0)
    new = s.getVisibleEdges()[n:]
    ys = [-p.Y for e in new for p in e.Vertexes]                       # 附加线读出来的纵坐标是反的（TechDraw 的老习惯）
    assert ys and max(abs(y - top) for y in ys) < 1e-3, (ys, top)
