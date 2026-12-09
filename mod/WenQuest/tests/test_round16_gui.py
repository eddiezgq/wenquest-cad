"""第十六轮（细则-对标SW-16）上半：放样（引导线 / 中心线）、设计表、方程式、自定义属性。
新命令真鼠标点命令区按钮（下拉里的点菜单项）；数值和手算对照。"""

import math
import os
import tempfile

import pytest

from fcutil import close_all, new_doc, pump

from test_round15b_gui import _click, _select

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        from wenquest import ribbon

        r = ribbon.ribbon()
        if r.page("features") is not None:
            r.select("features")
    except Exception:
        pass
    for mod in ("designtable", "equations", "custprops"):
        try:
            d = getattr(__import__("wenquest." + mod, fromlist=["LAST"]), "LAST")
            if d is not None:
                d.dlg.close()
        except Exception:
            pass
    close_all()


def _integral(f, a, b, n=200000):
    h = (b - a) / n
    return sum(f(a + (i + 0.5) * h) for i in range(n)) * h


def _sketch(body, name, z=0.0, placement=None):
    import FreeCAD

    sk = body.newObject("Sketcher::SketchObject", name)
    if placement is not None:
        sk.Placement = placement
    else:
        sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sk.MapMode = "FlatFace"
        sk.AttachmentOffset = FreeCAD.Placement(FreeCAD.Vector(0, 0, z), FreeCAD.Rotation())
    return sk


def _square(body, name, h, z):
    import FreeCAD
    import Part
    import Sketcher

    V = FreeCAD.Vector
    sk = _sketch(body, name, z)
    P = [V(-h, -h, 0), V(h, -h, 0), V(h, h, 0), V(-h, h, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(P[i], P[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    return sk


def _circle(body, name, r, z=0.0, placement=None):
    import FreeCAD
    import Part

    sk = _sketch(body, name, z, placement)
    sk.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), r))
    return sk


def _curve(doc, name, poles):
    """三维曲线（引导线）：给定控制点的贝塞尔曲线。"""
    import FreeCAD
    import Part

    bz = Part.BezierCurve()
    bz.setPoles([FreeCAD.Vector(*p) for p in poles])
    o = doc.addObject("Part::Feature", name)
    o.Shape = bz.toShape()
    return o


def _select_in_order(items):
    """按顺序选：items = [对象 或 (对象, 子元素)]。"""
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    for it in items:
        if isinstance(it, tuple):
            Gui.Selection.addSelection(it[0].Document.Name, it[0].Name, it[1])
        else:
            Gui.Selection.addSelection(it)
    pump(1.0)


# ---------------------------------------------------------------- 3.3 放样
def test_guide_loft_square_and_circle_from_ribbon():
    """方截面 20×20 → 10×10、高 15，引导线过一角、半边长 w(z) = 10 − z/3 + 0.02·z(15 − z)：体积 ∫4w² dz = 4215.5；
    不加引导线是棱台 3500。圆截面 r 10 → 5、直引导线：圆台 875π；引导线往外鼓：体积 = ∫π w² dz。"""
    import PartDesign  # noqa: F401

    doc = new_doc("GuideLoft")
    body = doc.addObject("PartDesign::Body", "Body")
    a = _square(body, "S0", 10, 0)
    b = _square(body, "S1", 5, 15)
    g = _curve(doc, "Guide", [(10, 10, 0), (9.75, 9.75, 7.5), (5, 5, 15)])   # 二次贝塞尔：w(z) 正好是上面的抛物线
    doc.recompute()
    plain = body.newObject("PartDesign::AdditiveLoft", "Plain")
    plain.Profile = a
    plain.Sections = [b]
    doc.recompute()
    assert abs(plain.Shape.Volume - 3500) < 1e-6
    body.removeObject(plain)
    doc.removeObject("Plain")
    doc.recompute()
    _select_in_order([a, b, g])
    _click("features", "WQ_GuideLoft")
    f = [o for o in body.Group if getattr(o, "WQType", "") == "WQGuideLoft"]
    assert len(f) == 1, [o.Name for o in body.Group]
    f = f[0]
    w = lambda z: 10 - z / 3 + 0.02 * z * (15 - z)  # noqa: E731
    exact = _integral(lambda z: 4 * w(z) ** 2, 0, 15)
    assert abs(exact - 4215.5) < 1e-6
    assert f.Shape.isValid() and abs(f.Shape.Volume - exact) / exact < 1e-6, f.Shape.Volume

    doc2 = new_doc("GuideLoft2")
    body2 = doc2.addObject("PartDesign::Body", "Body")
    c0, c1 = _circle(body2, "C0", 10, 0), _circle(body2, "C1", 5, 15)
    g2 = _curve(doc2, "Guide", [(10, 0, 0), (5, 0, 15)])
    doc2.recompute()
    _select_in_order([c0, c1, g2])
    _click("features", "WQ_GuideLoft")
    f2 = [o for o in body2.Group if getattr(o, "WQType", "") == "WQGuideLoft"][0]
    cone = math.pi * 15 / 3 * (100 + 50 + 25)
    assert abs(f2.Shape.Volume - cone) / cone < 1e-5, (f2.Shape.Volume, cone)
    g2.Shape = _curve(doc2, "G3", [(10, 0, 0), (12, 0, 7.5), (5, 0, 15)]).Shape   # 半径 w(z)：二次曲线
    f2.touch()
    doc2.recompute()
    wz = lambda z: (1 - z / 15) ** 2 * 10 + 2 * (z / 15) * (1 - z / 15) * 12 + (z / 15) ** 2 * 5  # noqa: E731
    bulge = _integral(lambda z: math.pi * wz(z) ** 2, 0, 15)
    assert abs(f2.Shape.Volume - bulge) / bulge < 1e-5, (f2.Shape.Volume, bulge)


def test_centerline_loft_from_ribbon():
    """中心线：半径 50 的四分之一圆弧；截面 r 5 → r 3（半径沿弧长线性变）：体积 ∫π r(s)² ds = 4030.09；终点截面垂直于中心线。"""
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    doc = new_doc("CLoft")
    body = doc.addObject("PartDesign::Body", "Body")
    c0 = _circle(body, "C0", 5, placement=FreeCAD.Placement(V(50, 0, 0), FreeCAD.Rotation()))
    c1 = _circle(body, "C1", 3, placement=FreeCAD.Placement(V(0, 0, 50), FreeCAD.Rotation(V(0, 1, 0), -90)))
    cl = _sketch(body, "CL", placement=FreeCAD.Placement(V(0, 0, 0), FreeCAD.Rotation(V(1, 0, 0), 90)))
    cl.addGeometry(Part.ArcOfCircle(Part.Circle(V(0, 0, 0), V(0, 0, 1), 50), 0, math.pi / 2))
    doc.recompute()
    _select_in_order([c0, c1, cl])
    _click("features", "WQ_CenterlineLoft")
    f = [o for o in body.Group if getattr(o, "WQType", "") == "WQCenterlineLoft"]
    assert len(f) == 1
    L = math.pi / 2 * 50
    exact = _integral(lambda s: math.pi * (5 - 2 * s / L) ** 2, 0, L)
    assert abs(exact - 4030.0885) < 1e-3
    vol = f[0].Shape.Volume
    assert f[0].Shape.isValid() and abs(vol - exact) / exact < 1e-6, vol
    top = [x for x in f[0].Shape.Faces if "Plane" in x.Surface.TypeId and x.CenterOfMass.z > 49]
    assert len(top) == 1 and abs(top[0].Area - 9 * math.pi) < 1e-6
    n = top[0].normalAt(0, 0)
    assert abs(abs(n.x) - 1) < 1e-9          # 终点截面垂直于中心线（中心线在 (0,0,50) 处沿 −x）


# ---------------------------------------------------------------- 4.2 设计表
def _plate(doc):
    import FreeCAD
    import PartDesign  # noqa: F401

    body = doc.addObject("PartDesign::Body", "Body")
    box = body.newObject("PartDesign::AdditiveBox", "Box")
    box.Length, box.Width, box.Height = 40, 20, 5
    cyl = body.newObject("PartDesign::SubtractiveCylinder", "Hole")
    cyl.Radius, cyl.Height = 4, 100
    cyl.Placement = FreeCAD.Placement(FreeCAD.Vector(10, 10, -50), FreeCAD.Rotation())
    doc.recompute()
    return body


def test_design_table_drives_three_configurations():
    """导入 CSV（三行配置 S / M / L，L 压缩孔）→ 体积 3748.673 / 8748.673 / 25600；表里改 M 的长 70 → 10248.673；
    导出再导入不变。设计表从命令区打开。"""
    from wenquest import configs, designtable

    doc = new_doc("DT")
    body = _plate(doc)
    tmp = tempfile.mkdtemp()
    src = os.path.join(tmp, "table.csv")
    with open(src, "w", encoding="utf-8-sig") as fh:
        fh.write("配置,Box.Length,Box.Width,Box.Height,Hole.Suppressed\nS,40,20,5,0\nM,60,30,5,0\nL,80,40,8,1\n")
    _select(body)
    _click("features", "WQ_DesignTable")
    dt = designtable.LAST
    assert dt is not None and dt.dlg.isVisible()
    designtable.ASK["open"] = lambda parent: src
    designtable.ASK["save"] = lambda parent: os.path.join(tmp, "out.csv")
    try:
        dt.b_import.click()
        pump(0.5)
        assert configs.configs(body) == ["S", "M", "L"]
        assert dt.grid.rowCount() == 3 and dt.grid.columnCount() == 5
        want = {"S": 4000 - 80 * math.pi, "M": 9000 - 80 * math.pi, "L": 25600.0}
        for n, v in want.items():
            configs.activate(body, n)
            assert abs(body.Shape.Volume - v) < 1e-6, (n, body.Shape.Volume, v)
        configs.activate(body, "M")
        dt.grid.item(1, 1).setText("70")      # 在表格里直接改格子
        pump(0.5)
        assert abs(body.Shape.Volume - (10500 - 80 * math.pi)) < 1e-6
        dt.b_export.click()
        pump(0.3)
        with open(os.path.join(tmp, "out.csv"), encoding="utf-8-sig") as fh:
            text = fh.read()
        assert text.splitlines()[1:] == ["S,40,20,5,0", "M,70,30,5,0", "L,80,40,8,1"]
        designtable.ASK["open"] = lambda parent: os.path.join(tmp, "out.csv")
        dt.b_import.click()
        pump(0.3)
        assert configs.configs(body) == ["S", "M", "L"]
        configs.activate(body, "L")
        assert abs(body.Shape.Volume - 25600) < 1e-6
    finally:
        designtable.ASK.update(save=designtable._ask_save, open=designtable._ask_open)


# ---------------------------------------------------------------- 4.3 方程式
def test_equations_window_global_variable_drives_hole():
    """全局变量 D = 10，孔径 = D、孔深 = 2·D：50×50×20 板 → 50000 − π·25·20 = 48429.204；
    方程式窗口里把 D 改 8 → 50000 − π·16·16 = 49195.752；改公式“孔深 = D”→ 50000 − π·16·8。"""
    import FreeCAD
    import PartDesign  # noqa: F401

    from wenquest import equations

    doc = new_doc("Eq")
    body = doc.addObject("PartDesign::Body", "Body")
    bx = body.newObject("PartDesign::AdditiveBox", "Box")
    bx.Length = bx.Width = 50
    bx.Height = 20
    h = body.newObject("PartDesign::SubtractiveCylinder", "Hole")
    h.Placement = FreeCAD.Placement(FreeCAD.Vector(25, 25, 0), FreeCAD.Rotation())
    doc.recompute()
    _select(body)
    _click("features", "WQ_Equations")
    dlg = equations.LAST
    assert dlg is not None and dlg.dlg.isVisible()
    equations.ASK["var"] = lambda parent: ("D", 10.0)
    try:
        dlg.b_addvar.click()
        pump(0.3)
    finally:
        equations.ASK["var"] = equations._ask_var
    assert equations.variables(doc) == {"D": 10.0}
    equations.set_equation(h, "Radius", "GlobalVariables.D / 2")
    equations.set_equation(h, "Height", "2 * GlobalVariables.D")
    dlg.refresh()
    assert dlg.eqs.rowCount() == 2 and dlg.vars.rowCount() == 1
    assert abs(body.Shape.Volume - (50000 - math.pi * 25 * 20)) < 1e-6
    dlg.vars.item(0, 1).setText("8")
    pump(0.3)
    assert abs(body.Shape.Volume - 49195.752280681) < 1e-6
    row = [i for i in range(dlg.eqs.rowCount()) if dlg.eqs.item(i, 0).text().endswith("Height")][0]
    dlg.eqs.item(row, 1).setText("GlobalVariables.D")
    pump(0.3)
    assert abs(body.Shape.Volume - (50000 - math.pi * 16 * 8)) < 1e-6
    assert abs(float(dlg.eqs.item(row, 2).text()) - 8) < 1e-9


# ---------------------------------------------------------------- 4.4 自定义属性
def test_custom_properties_flow_into_title_block_and_bom():
    """40×20×10 钢块（Steel-C15，密度 7.8 g/cm³）：重量 8000 × 7.8e-6 = 0.0624 kg；
    标题栏的图号、名称、材料、重量、设计与属性一致；改零件号，标题栏跟着改。"""
    import PartDesign  # noqa: F401

    from wenquest import bom, custprops, drawing, newdoc

    doc = new_doc("Props")
    body = doc.addObject("PartDesign::Body", "Body")
    bx = body.newObject("PartDesign::AdditiveBox", "Box")
    bx.Length, bx.Width, bx.Height = 40, 20, 10
    doc.recompute()
    _select(body)
    _click("features", "WQ_CustomProperties")
    d = custprops.LAST
    assert d is not None and d.dlg.isVisible()
    d.edits["PartNumber"].setText("WQ-1601")
    d.edits["Description"].setText("支架")
    d.edits["DrawnBy"].setText("Eddie")
    d.mat.setCurrentText("Steel-C15")
    d._ok()
    pump(0.3)
    p = custprops.get(body)
    assert p["PartNumber"] == "WQ-1601" and p["Description"] == "支架" and p["Material"] == "Steel-C15"
    assert abs(p["Weight"] - 0.0624) < 1e-12
    _dd, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(0.5)
    drawing.autofill_title_block(page)
    et = page.Template.EditableTexts
    assert (et["drawing_number"], et["title"], et["material"], et["weight"], et["designer"]) == \
        ("WQ-1601", "支架", "Steel-C15", "0.0624", "Eddie")
    custprops.set_text(body, PartNumber="WQ-1601A")
    pump(0.3)
    assert page.Template.EditableTexts["drawing_number"] == "WQ-1601A"
    # 明细表：同一文档里的装配放两件
    adoc = doc
    asm = adoc.addObject("Assembly::AssemblyObject", "Assembly")
    for i in range(2):
        k = asm.newObject("App::Link", "P%d" % i)
        k.LinkedObject = body
    adoc.recompute()
    rows = bom.rows_of(asm)
    assert len(rows) == 1 and rows[0]["code"] == "WQ-1601A" and rows[0]["name"] == "支架" and rows[0]["qty"] == 2
    assert rows[0]["unit"] == "0.0624" and rows[0]["total"] == "0.1248"
