"""第 33 轮（细则-对标SW-33）补的界面功能：有限元“扭矩”。"""
import math

import pytest

from fcutil import close_all, new_doc, pump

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
    cmd = T.TorqueCommand()
    for _ in range(5):                      # 进程里第一条测试：“开始”页可能晚一步打开、抢走当前窗口，选中的面就读不到（12-27 CI）
        U.front(doc)
        Gui.Selection.clearSelection()
        for x, n in walls:
            Gui.Selection.addSelection(x, n)
        pump(0.3)
        if FreeCAD.ActiveDocument is doc and cmd.IsActive():
            break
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


# ---------------------------------------------------------------- 第 7 步出图：甲10～甲18
def _hub(doc):
    """圆盘 Ø80×10 + 凸圈 Ø60 / Ø50 × 6，中间 Ø20 通；凸圈里面 4 × M5 螺纹孔（分布圆 36，只穿过 10 厚的盘）。"""
    import FreeCAD as App
    import Part

    V = App.Vector
    b = doc.addObject("PartDesign::Body", "Body")

    def sketch(z, rs=(), pt=None):
        s = b.newObject("Sketcher::SketchObject", "Sketch")
        s.AttachmentSupport = [(doc.getObject([o.Name for o in b.Origin.OriginFeatures if "XY" in o.Name][0]), "")]
        s.MapMode = "FlatFace"
        s.AttachmentOffset = App.Placement(V(0, 0, z), App.Rotation())
        import Sketcher

        for r in rs:
            i = s.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), r))
            s.addConstraint(Sketcher.Constraint("Coincident", i, 3, -1, 1))
            s.addConstraint(Sketcher.Constraint("Diameter", i, 2 * r))
        if pt:
            i = s.addGeometry(Part.Point(V(0, pt, 0)))
            s.addConstraint(Sketcher.Constraint("PointOnObject", i, 1, -2))
            s.addConstraint(Sketcher.Constraint("DistanceY", -1, 1, i, 1, pt))
        doc.recompute()
        return s

    for z, rs, h in ((0, (40, 10), 10), (10, (30, 25), 6)):
        p = b.newObject("PartDesign::Pad", "Pad")
        p.Profile, p.Length = sketch(z, rs), h
        doc.recompute()
    h = b.newObject("PartDesign::Hole", "Hole")
    h.Profile = sketch(10, pt=18)
    h.ThreadType, h.Threaded = "ISOMetricProfile", True
    h.ThreadSize = next(x for x in h.getEnumerationsOfProperty("ThreadSize") if x in ("M5", "M5x0.8"))
    h.ThreadClass, h.DepthType = "6H", "ThroughAll"
    doc.recompute()
    c = b.newObject("PartDesign::PolarPattern", "Polar")
    c.Originals, c.Axis, c.Occurrences = [h], (h.Profile[0], ["N_Axis"]), 4
    b.Tip = c
    doc.recompute()
    assert b.Shape.isValid() and len([f for f in b.Shape.Faces if getattr(f.Surface, "Radius", 0) == pytest.approx(h.Diameter.Value / 2)]) == 4
    return b


def test_drawing_of_a_hub_at_half_scale():
    """1:2 的图：剖视图自己放到旁边、写 A—A；厚度、分布圆标得出来；螺纹孔写规格、数得对、是通孔；直径标在剖视图上。"""
    from fcutil import close_all, new_doc, pump
    from wenquest import arrange, axislines, cosmetic, drawcheck, drawviews, fitcmd, gdt, modelitems, newdoc

    doc = new_doc("Disc")
    try:
        b = _hub(doc)
        _d, page = newdoc.new_drawing(doc=doc)
        import FreeCAD as App

        v = doc.addObject("TechDraw::DrawViewPart", "Round")
        page.addView(v)
        v.Source, v.Direction, v.XDirection = [b], App.Vector(0, 0, 1), App.Vector(1, 0, 0)
        v.ScaleType, v.Scale, v.X, v.Y = "Custom", 0.5, 200, 180
        s = doc.addObject("TechDraw::DrawViewSection", "Sec")
        page.addView(s)
        s.BaseView, s.Source, s.SectionSymbol = v, [b], "A"
        s.SectionDirection = "Right"
        s.SectionNormal, s.Direction, s.XDirection = App.Vector(1, 0, 0), App.Vector(1, 0, 0), App.Vector(0, 1, 0)
        s.Rotation, s.SectionOrigin = 90, App.Vector(0, 0, 8)
        s.ScaleType, s.Scale, s.X, s.Y = "Custom", 0.5, 200, 180
        doc.recompute()
        assert cosmetic._geometry_ready(v, 10) and cosmetic._geometry_ready(s, 10)
        drawviews.place_sections(page)
        assert float(s.X) < 200 - 20 - 8 and abs(float(s.Y) - 180) < 1e-6, (s.X, s.Y)            # 第一角：箭头朝左，放左边，对齐
        s.X = float(s.X) - 7
        x = float(s.X)
        assert drawviews.place_sections(page) == 0 and float(s.X) == x                             # 人拖过的不动
        assert [list(o.Text) for o in page.Views if o.TypeId == "TechDraw::DrawViewAnnotation"] == [["A—A"]]
        assert cosmetic._geometry_ready(s, 10)
        placed, missed = modelitems.insert_model_items(page)
        assert not missed, missed
        val = lambda q: sorted(round(float(d.getRawValue()), 3) for d in placed if d.References2D[0][0] == q)
        assert val(s) == [6, 10, 20, 50, 60, 80] and val(v) == [36], (val(s), val(v))
        axislines.annotate_view(v)
        assert cosmetic.annotate_page(page) >= 4                                                  # 孔向导的螺纹孔也画线
        i = next(k for k, e in enumerate(modelitems.ViewMap(v, b.Shape).edges) if e.Closed and abs(e.Curve.Radius - 2.1) < 0.1)
        d = drawviews.hole_callout(v, "Edge%d" % i)
        assert d.FormatSpec == "4× M5-6H THRU (⌀%.4w)", d.FormatSpec
        assert {k for k, _t in drawcheck.check(page)} >= {"material", "size", "geo", "rough", "general"}
        thick = next(q for q in placed if abs(float(q.getRawValue()) - 10) < 1e-6)
        fitcmd.apply(thick, "±0.1")
        assert (float(thick.OverTolerance), float(thick.UnderTolerance)) == pytest.approx((0.1, -0.1)) and "size" not in dict(drawcheck.check(page))
        gdt.add_tolerance(v, "Edge%d" % i, "position", "0.25", diameter=True, datums=["A"])
        assert next(q for q in placed if q.Type == "Diameter").TheoreticalExact                    # 分布圆：理论正确尺寸
        assert "datum" in dict(drawcheck.check(page))                                             # 写了基准 A，图上没有 A
        arrange.arrange(page)
        pump(0.5)
        assert arrange.overlaps(page) == [] and arrange.struck(page) == [], (arrange.overlaps(page), arrange.struck(page))
    finally:
        close_all()


def test_coarse_grades_and_typed_limits():
    """通孔 H13（GB/T 1800.1-2020 表 1：Ø6.6 IT13 = 0.22）；±0.1、+0.2/0 能直接写；别的字母没有 IT13。"""
    from wenquest import fitcmd, fits

    assert fits.limits(6.6, "H13") == (220, 0) and fits.limits(80, "h12") == (0, -300) and fits.limits(50, "f13") is None
    assert fitcmd.deviations("±0.1") == (0.1, -0.1) and fitcmd.deviations("+0.2/0") == (0.2, 0.0) and fitcmd.deviations("0/0.1") is None
    assert fitcmd.with_code("6× ⌀%.4w THRU", "H13") == "6× ⌀%.4wH13 THRU" and fitcmd.base_format("6× ⌀%.4wH13 THRU") == "6× ⌀%.4w THRU"


def test_assembly_bom_reads_library_data_like_the_drawing():
    """甲27：零件库放进来的外购件，“装配体 BOM”要和图纸明细表一样带型号、名称、材料、重量——原来只有 motor、“未知”。"""
    from fcutil import new_doc

    from wenquest import asmbom, bom, i18n

    doc = new_doc("LibBom")
    try:
        asm = doc.addObject("Assembly::AssemblyObject", "Top")
        part = doc.addObject("Part::Box", "motor")
        for k, v in (("FapModel", "SGM7J-02A"), ("FapName", "伺服电机"), ("FapMassKg", "0.8"), ("FapMaterial", "—"), ("FapVendor", "Yaskawa Electric")):
            part.addProperty("App::PropertyString", k)
            setattr(part, k, v)
        for i in range(2):
            asm.newObject("App::Link", "M%d" % i).LinkedObject = part
        doc.recompute()
        with i18n.using("zh"):
            r, d = asmbom.rows(asm, "parts")[0], bom.rows_of(asm)[0]
        assert (r["number"], r["name"], r["qty"], r["material"], r["unit"], r["total"]) == ("SGM7J-02A", "伺服电机", 2, "—", 0.8, 1.6), r
        assert (d["code"], d["name"], d["qty"], d["material"], float(d["unit"]), float(d["total"])) == ("SGM7J-02A", "伺服电机", 2, "—", 0.8, 1.6), d
    finally:
        close_all()
