"""第 33 轮（细则-对标SW-33）补的界面功能：有限元“扭矩”。"""
import math

import pytest

from fcutil import new_doc, pump

pytestmark = pytest.mark.gui


def _disc(doc, n=6, r=40.0):
    import FreeCAD
    import Part

    s = Part.makeCylinder(60, 10)
    for i in range(n):
        a = 2 * math.pi * i / n
        s = s.cut(Part.makeCylinder(3, 10, FreeCAD.Vector(r * math.cos(a), r * math.sin(a), 0)))
    o = doc.addObject("Part::Feature", "Disc")
    o.Shape = s.cut(Part.makeCylinder(10, 10))
    doc.recompute()
    walls = [(o, "Face%d" % i) for i, f in enumerate(o.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - 3) < 1e-6]
    bore = next((o, "Face%d" % i) for i, f in enumerate(o.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - 10) < 1e-6)
    return o, walls, bore


def test_torque_on_a_ring_of_holes():
    """每个孔的切向力对轴线的矩加起来正好是填的扭矩，合力是零；反向、选错都有说法。"""
    import FreeCAD
    import FreeCADGui as Gui
    import walkui as U

    from wenquest import femtorque as T
    from wenquest import loadcheck

    U.LOG.part("扭矩")
    doc = new_doc("Torque")
    o, walls, bore = _disc(doc)
    assert len(walls) == 6
    Gui.Selection.clearSelection()
    for x, n in walls:
        Gui.Selection.addSelection(x, n)
    pump(0.3)
    cmd = T.TorqueCommand()
    assert cmd.IsActive()
    dlg = cmd.Activated()
    U._type(dlg.value, 171.7)
    assert dlg.each.text().startswith("715.4"), dlg.each.text()                 # 171.7 / (6 × 0.04)
    U.ok(dlg.dlg)
    fs = [f for f in doc.Objects if getattr(f, "WQType", "") == T.TYPE]

    def total(fs):
        m, s = FreeCAD.Vector(), FreeCAD.Vector()
        for f in fs:
            c = f.References[0][0].Shape.getElement(f.References[0][1][0]).Surface.Center
            v = FreeCAD.Vector(f.DirectionVector) * f.Force.getValueAs("N").Value
            m, s = m + c.cross(v), s + v
        return m, s
    m, s = total(fs)
    assert len(fs) == 6 and abs(m.z - 171700) < 0.5 and s.Length < 1e-6, (m, s)
    an = next(x for x in doc.Objects if x.TypeId == "Fem::FemAnalysis")
    assert len(loadcheck.loads(an)) == 6
    m, _s = total(T.add_torque(walls, -50, an))
    assert abs(m.z + 50000) < 0.5, m
    for bad in (walls[:1], walls[:4], walls[:5] + [bore], walls + [walls[0]], [(o, "Face%d" % next(
            i for i, f in enumerate(o.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane"))] + walls):
        with pytest.raises(ValueError):
            T.add_torque(bad, 10, an)
    with pytest.raises(ValueError):
        T.add_torque(walls, 0, an)
