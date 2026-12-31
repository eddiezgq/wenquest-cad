"""新攻丝的孔，螺纹公差带缺省是 6H，不是 FreeCAD 单子里的第一个 4G（GB/T 197）。

12-31：换到 26.3 以后，先选规格、再选“底孔”时，螺纹那组选项还藏着，按“看得见”找框找不到，孔留在 4G，图上就标 M5-4G。
原来只有第 33 课的大测试（test_walk_joint_gui.py，不在每次推送里跑）会发现；以后这一条每次推送就会先发现。"""
import pytest
import walkui as U
from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    import FreeCADGui as Gui

    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    close_all()


def _plate(doc):
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    b = doc.addObject("PartDesign::Body", "Body")
    box = b.newObject("PartDesign::AdditiveBox", "Box")
    box.Length = box.Width = 40
    box.Height = 10
    s = b.newObject("Sketcher::SketchObject", "Sketch")
    s.Placement.Base.z = 10
    s.addGeometry(Part.Circle(FreeCAD.Vector(20, 20, 0), FreeCAD.Vector(0, 0, 1), 2))
    doc.recompute()
    Gui.ActiveDocument.ActiveView.setActiveObject("pdbody", b)
    return b, s


PICKS = {"ThreadType": "ISO metric regular|ISOMetricProfile|米制普通", "ThreadSize": r"^M5(x0\.8)?$", "HoleType": "Tap drill|Tapped|攻|底孔"}


@pytest.mark.parametrize("order", [("ThreadType", "ThreadSize", "HoleType"), ("ThreadType", "HoleType", "ThreadSize")])
def test_new_tapped_hole_gets_6h(order):
    U.LOG.part("攻丝孔")
    doc = new_doc("Hole6H")
    body, s = _plate(doc)
    U.front(doc)
    U.pick(s)
    U.button("features", "PartDesign_Hole")
    for k in order:
        U.choose(k, PICKS[k])
    pump(0.6)
    U.ok()
    h = body.Tip
    assert h.TypeId == "PartDesign::Hole" and h.Threaded and h.isValid()
    assert str(h.ThreadSize).startswith("M5") and str(h.ThreadClass) == "6H"
