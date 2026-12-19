"""第四轮（细则-对标SW-4）：零件补缺、配置、质量属性。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _material(name):
    import Materials

    mm = Materials.MaterialManager()
    for uuid, m in mm.Materials.items():
        if m.Name == name:
            return mm.getMaterial(uuid)
    raise LookupError(name)


def _box_body(doc, size=(100.0, 50.0, 20.0), name="Body"):
    """零件设计实体：一个 size 的长方体（加法长方体特征）。"""
    body = doc.addObject("PartDesign::Body", name)
    box = body.newObject("PartDesign::AdditiveBox", "Box")
    box.Length, box.Width, box.Height = size
    doc.recompute()
    return body


# ---------------------------------------------------------------- 4.5 质量属性
RHO_C15 = 7.8e-3  # g/mm³：FreeCAD 材料库 Steel-C15 写的是 7800 kg/m³


def test_mass_properties_of_steel_block():
    """4.5：100×50×20 的 C15 钢块，密度 7.8 g/cm³：质量 780 g，质心 (50, 25, 10)，
    质心处 Ixx = m(b² + c²)/12 = 188500、Iyy = 676000、Izz = 812500 g·mm²，不是主轴方向的积为 0。"""
    from wenquest import massprops

    doc = new_doc("Mass")
    body = _box_body(doc)
    body.ShapeMaterial = _material("Steel-C15")
    doc.recompute()
    res = massprops.compute(massprops.bodies_of_document(doc))
    m = 100 * 50 * 20 * RHO_C15
    assert abs(res["volume"] - 100000.0) < 1e-6
    assert abs(res["area"] - 16000.0) < 1e-6
    assert abs(res["mass"] - m) < 1e-9 and abs(m - 780.0) < 1e-9
    c = res["com"]
    assert max(abs(c.x - 50), abs(c.y - 25), abs(c.z - 10)) < 1e-9
    I = res["I_com"]
    assert abs(I[0][0] - m * (50 ** 2 + 20 ** 2) / 12) < 1e-6 and abs(I[0][0] - 188500.0) < 1e-6
    assert abs(I[1][1] - 676000.0) < 1e-6 and abs(I[2][2] - 812500.0) < 1e-6
    assert max(abs(I[0][1]), abs(I[0][2]), abs(I[1][2])) < 1e-6
    # 原点处：平行轴定理，Ixx_o = Ixx + m(yc² + zc²)，Ixy_o = −m·xc·yc
    O = res["I_origin"]
    assert abs(O[0][0] - (188500.0 + m * (25 ** 2 + 10 ** 2))) < 1e-6
    assert abs(O[0][1] - (-m * 50 * 25)) < 1e-6
    assert [round(x, 6) for x in res["moments"]] == [188500.0, 676000.0, 812500.0]
    ax = res["axes"]
    assert abs(abs(ax[0].x) - 1) < 1e-9 and abs(abs(ax[2].z) - 1) < 1e-9
    txt = massprops.report(res, "kg-m")
    assert "0.780 kg" in txt


def test_mass_properties_unknown_without_material():
    """没设材料：质量、惯量是“未知”，不当 0；体积、表面积照算。"""
    from wenquest import massprops

    doc = new_doc("NoMat")
    _box_body(doc)
    res = massprops.compute(massprops.bodies_of_document(doc))
    assert res["mass"] is None and res["I_com"] is None and res["unknown"] == ["Body"]
    assert abs(res["volume"] - 100000.0) < 1e-6
    txt = massprops.report(res)
    assert "未知" in txt or "unknown" in txt


def test_mass_properties_of_assembly_parallel_axis():
    """装配：两个 C15 钢块叠起来（第二个在 z = 20）：总质量 1560 g，总质心 (50, 25, 20)；
    质心处 Ixx = 2 × (188500 + 780 × 10²) = 533000、Iyy = 2 × (676000 + 78000) = 1508000、Izz = 1625000。"""
    import FreeCAD

    from wenquest import massprops

    doc = new_doc("MassAsm")
    body = _box_body(doc)
    body.ShapeMaterial = _material("Steel-C15")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    for i, z in enumerate((0.0, 20.0)):
        link = asm.newObject("App::Link", "Block{}".format(i + 1))
        link.LinkedObject = body
        link.Placement.Base = FreeCAD.Vector(0, 0, z)
    body.Visibility = False
    doc.recompute()
    res = massprops.compute(massprops.bodies_of_document(doc))
    assert [p["label"] for p in res["parts"]] == ["Block1", "Block2"]
    assert abs(res["mass"] - 1560.0) < 1e-9
    c = res["com"]
    assert max(abs(c.x - 50), abs(c.y - 25), abs(c.z - 20)) < 1e-9
    I = res["I_com"]
    assert abs(I[0][0] - 533000.0) < 1e-6 and abs(I[1][1] - 1508000.0) < 1e-6 and abs(I[2][2] - 1625000.0) < 1e-6


def test_mass_properties_dialog_opens_from_ribbon():
    """评估页有“质量属性”，点了弹出对话框，文字里有质量。"""
    import FreeCADGui as Gui

    from wenquest import massprops

    doc = new_doc("MassUi")
    body = _box_body(doc)
    body.ShapeMaterial = _material("Steel-C15")
    doc.recompute()
    Gui.runCommand("WQ_MassProperties")
    pump()
    d = massprops._LAST_DIALOG
    assert d is not None and d.dlg.isVisible()
    assert "780.000 g" in d.text.toPlainText()
    d.units.setCurrentIndex(2)
    pump()
    assert "kg·m²" in d.text.toPlainText()
    d.dlg.close()


# ---------------------------------------------------------------- 3.5 圆角
def _edge_name(shape, p0, p1):
    """形体上两端点是 p0、p1 的直线边的名字。"""
    import FreeCAD

    a, b = FreeCAD.Vector(*p0), FreeCAD.Vector(*p1)
    for i, e in enumerate(shape.Edges, 1):
        v = [x.Point for x in e.Vertexes]
        if len(v) == 2 and ({(v[0] - a).Length < 1e-6, (v[1] - b).Length < 1e-6} == {True} or
                            {(v[0] - b).Length < 1e-6, (v[1] - a).Length < 1e-6} == {True}):
            return "Edge{}".format(i)
    raise LookupError((p0, p1))


def _face_name(shape, axis, value):
    """形体上法向沿 axis（0/1/2）、位置在 value 的平面的名字。"""
    for i, f in enumerate(shape.Faces, 1):
        bb = f.BoundBox
        lo, hi = (bb.XMin, bb.XMax) if axis == 0 else (bb.YMin, bb.YMax) if axis == 1 else (bb.ZMin, bb.ZMax)
        if abs(lo - value) < 1e-6 and abs(hi - value) < 1e-6:
            return "Face{}".format(i)
    raise LookupError((axis, value))


def _end_radius(shape, x):
    """x = 常数的端面上曲线边的曲率半径（圆角截面）。"""
    out = []
    for f in shape.Faces:
        bb = f.BoundBox
        if abs(bb.XMin - x) < 1e-6 and abs(bb.XMax - x) < 1e-6:
            for e in f.Edges:
                if e.Curve.__class__.__name__ != "Line":
                    t = 0.5 * (e.FirstParameter + e.LastParameter)
                    out.append(1.0 / e.curvatureAt(t))
    assert len(out) == 1, out
    return out[0]


def test_variable_fillet_radius_at_both_ends():
    """3.5 变半径：20×10×10 方块，沿 x 的上后边，起点半径 1、终点半径 3：两端面上的圆角截面半径是 1.000、3.000。"""
    from wenquest import fillets

    doc = new_doc("VarFillet")
    body = _box_body(doc, (20.0, 10.0, 10.0))
    e = _edge_name(body.Tip.Shape, (0, 10, 10), (20, 10, 10))
    f = fillets.variable_fillet(body, [e], 1.0, 3.0)
    assert body.Tip is f and f.Shape.isValid() and f.Shape.Solids
    ends = sorted([_end_radius(f.Shape, 0.0), _end_radius(f.Shape, 20.0)])
    assert abs(ends[0] - 1.0) < 1e-3 and abs(ends[1] - 3.0) < 1e-3


def test_face_fillet_equals_edge_fillet_on_shared_edge():
    """3.5 面圆角：上面、后面两组面倒 R2，和在它们公共边上直接倒 R2 的 FreeCAD 圆角体积相同。"""
    from wenquest import fillets

    doc = new_doc("FaceFillet")
    body = _box_body(doc, (20.0, 10.0, 10.0))
    tip = body.Tip.Shape
    top, back = _face_name(tip, 2, 10.0), _face_name(tip, 1, 10.0)
    assert fillets.shared_edges(tip, [top], [back]) == [_edge_name(tip, (0, 10, 10), (20, 10, 10))]
    f = fillets.face_fillet(body, [top], [back], 2.0)
    ref = tip.makeFillet(2.0, [tip.getElement(_edge_name(tip, (0, 10, 10), (20, 10, 10)))])
    assert abs(f.Shape.Volume - ref.Volume) < 1e-6
    # 手算：1000×2 − (1 − π/4)·r²·L
    assert abs(f.Shape.Volume - (2000.0 - (1 - math.pi / 4) * 4 * 20)) < 1e-6


def test_face_fillet_refuses_faces_that_do_not_meet():
    """两组面不相邻：报错（特征标红、没有形体），不硬做。"""
    from wenquest import fillets

    doc = new_doc("FaceFilletBad")
    body = _box_body(doc, (20.0, 10.0, 10.0))
    tip = body.Tip.Shape
    f = fillets.face_fillet(body, [_face_name(tip, 2, 10.0)], [_face_name(tip, 2, 0.0)], 2.0)
    assert "Invalid" in f.State or "Error" in str(f.State) or f.Shape.isNull()


def test_full_round_fillet_volume():
    """3.5 完整圆角：100×40×10 的板，端面 x = 100 做完整圆角（侧面是上、下面）：端头变 R5 半圆柱面，
    体积少 2 × (1 − π/4) × 5² × 40 = 429.204 mm³。"""
    from wenquest import fillets

    doc = new_doc("FullRound")
    body = _box_body(doc, (100.0, 40.0, 10.0))
    tip = body.Tip.Shape
    f = fillets.full_round(body, _face_name(tip, 2, 10.0), _face_name(tip, 0, 100.0), _face_name(tip, 2, 0.0))
    assert f.Shape.isValid()
    assert abs((40000.0 - f.Shape.Volume) - 2 * (1 - math.pi / 4) * 25 * 40) < 1e-6
    assert abs(f.Radius.Value - 5.0) < 1e-9
    cyl = [x for x in f.Shape.Faces if x.Surface.__class__.__name__ == "Cylinder"]
    assert len(cyl) == 1 and abs(cyl[0].Surface.Radius - 5.0) < 1e-9
    assert abs(f.Shape.BoundBox.XMax - 100.0) < 1e-9


def test_fillet_expert_groups_and_changes_a_group():
    """3.5 圆角专家：两个 R2（FreeCAD 圆角、问渠面圆角）和一个 R3，分 2 组；R2 组改 R1.5，两个都改，
    体积和直接按新半径倒的一样。"""
    from wenquest import fillets

    doc = new_doc("Xpert")
    body = _box_body(doc, (100.0, 60.0, 40.0))
    s0 = body.Tip.Shape
    e1 = _edge_name(s0, (0, 0, 0), (100, 0, 0))
    fa = body.newObject("PartDesign::Fillet", "Fillet")
    fa.Base = (doc.getObject("Box"), [e1])
    fa.Radius = 2.0
    doc.recompute()
    s1 = fa.Shape
    top, back = _face_name(s1, 2, 40.0), _face_name(s1, 1, 60.0)
    fb = fillets.face_fillet(body, [top], [back], 2.0)
    s2 = fb.Shape
    e3 = _edge_name(s2, (0, 60, 0), (100, 60, 0))
    fc = body.newObject("PartDesign::Fillet", "Fillet001")
    fc.Base = (fb, [e3])
    fc.Radius = 3.0
    doc.recompute()
    g = fillets.groups(body)
    assert [(r, [o.Name for o in objs]) for r, objs in g] == [(2.0, [fa.Name, fb.Name]), (3.0, [fc.Name])]
    assert fillets.set_group_radius(body, 2.0, 1.5) == 2
    assert fa.Radius.Value == 1.5 and fb.Radius.Value == 1.5
    ref = s0.makeFillet(1.5, [s0.getElement(e1)])
    ref = ref.makeFillet(1.5, [ref.getElement(_edge_name(ref, (0, 60, 40), (100, 60, 40)))])
    ref = ref.makeFillet(3.0, [ref.getElement(_edge_name(ref, (0, 60, 0), (100, 60, 0)))])
    assert abs(body.Tip.Shape.Volume - ref.Volume) < 1e-6


def test_fillet_dropdown_has_four_new_commands():
    """命令区“特征”页的“圆角”下拉：FreeCAD 圆角 + 问渠 4 个。"""
    from wenquest import layout

    drop = [it for it in layout.FEATURES if isinstance(it, tuple) and it[1] == "圆角"]
    assert drop and drop[0][4] == ["PartDesign_Fillet", "WQ_VariableFillet", "WQ_FaceFillet",
                                   "WQ_FullRoundFillet", "WQ_FilletExpert"]


def test_variable_fillet_from_command_and_reopen(tmp_path, monkeypatch):
    """界面：选边 → 命令区“变半径圆角” → 填 1、3；圆角专家面板打开能看到分组；存盘重开后改半径还能重算。"""
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import fillets, pdfeature

    doc = new_doc("VarCmd")
    body = _box_body(doc, (20.0, 10.0, 10.0))
    e = _edge_name(body.Tip.Shape, (0, 10, 10), (20, 10, 10))
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, body.Tip.Name, e)
    monkeypatch.setitem(pdfeature.ASK, "numbers", lambda title, fields: [1.0, 3.0])
    assert Gui.Command.get("WQ_VariableFillet").isActive()
    Gui.runCommand("WQ_VariableFillet")
    pump()
    f = body.Tip
    assert f.WQType == "WQVariableFillet" and f.Edges == [e]
    Gui.Selection.clearSelection()
    Gui.runCommand("WQ_FilletExpert")
    pump()
    assert fillets._LAST_EXPERT is not None and fillets._LAST_EXPERT.table.rowCount() == 0  # 变半径不归组
    Gui.Control.closeDialog()
    path = str(tmp_path / "var.FCStd")
    doc.saveAs(path)
    FreeCAD.closeDocument(doc.Name)
    doc = FreeCAD.openDocument(path)
    f = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQVariableFillet"][0]
    f.RadiusEnd = 2.0
    doc.recompute()
    assert f.Shape.isValid() and abs(_end_radius(f.Shape, 20.0) - 2.0) < 1e-3 or abs(_end_radius(f.Shape, 0.0) - 2.0) < 1e-3


# ---------------------------------------------------------------- 3.8 筋
def _l_bracket(doc):
    """L 形支架：水平边 x 0–60、z 0–10，竖边 x 0–10、z 0–60，宽 y 0–40。"""
    body = doc.addObject("PartDesign::Body", "Body")
    a = body.newObject("PartDesign::AdditiveBox", "Leg1")
    a.Length, a.Width, a.Height = 60.0, 40.0, 10.0
    b = body.newObject("PartDesign::AdditiveBox", "Leg2")
    b.Length, b.Width, b.Height = 10.0, 40.0, 60.0
    doc.recompute()
    return body


def _line_sketch(body, p0, p1, placement):
    import FreeCAD
    import Part

    sk = body.newObject("Sketcher::SketchObject", "RibSketch")
    sk.Placement = placement
    sk.addGeometry(Part.LineSegment(FreeCAD.Vector(*p0, 0), FreeCAD.Vector(*p1, 0)))
    body.Document.recompute()
    return sk


def _xz_mid():
    import FreeCAD

    # 草图 x → 全局 X，草图 y → 全局 Z，放在 y = 20 的中间平面
    return FreeCAD.Placement(FreeCAD.Vector(0, 20, 0), FreeCAD.Rotation(FreeCAD.Vector(1, 0, 0), 90))


@pytest.mark.parametrize("p0,p1", [((10, 50), (50, 10)), ((15, 45), (45, 15))])
def test_rib_parallel_adds_triangle(p0, p1):
    """3.8 筋：L 形支架中间平面画线 (10, 50)–(50, 10)，筋厚 4（两侧各 2）：加上三角形 (10,10)(10,50)(50,10)
    面积 800 × 4 = 3200 mm³。线画短一点（两端不碰实体），自动延伸，结果一样。"""
    from wenquest import rib

    doc = new_doc("Rib")
    body = _l_bracket(doc)
    v0 = body.Tip.Shape.Volume
    assert abs(v0 - (60 * 40 * 10 + 10 * 40 * 50)) < 1e-6
    sk = _line_sketch(body, p0, p1, _xz_mid())
    r = rib.rib(body, sk, 4.0)
    assert body.Tip is r and r.Shape.isValid() and len(r.Shape.Solids) == 1
    assert abs(r.Shape.Volume - v0 - 3200.0) < 1e-6
    bb = r.Shape.BoundBox
    assert abs(bb.YMax - 40) < 1e-9 and abs(bb.XMax - 60) < 1e-9 and abs(bb.ZMax - 60) < 1e-9


def test_rib_one_side_and_normal_direction():
    """单侧厚度：筋在 y 20–24（侧 1）或 16–20（侧 2），体积一样 3200。垂直于草图：100×60×10 的板上方 z = 30
    的草图里画一条 y = 30 的线，筋向下长到板面：20（高）× 4（厚）× 100（长）= 8000 mm³。"""
    import FreeCAD

    from wenquest import rib

    doc = new_doc("Rib2")
    body = _l_bracket(doc)
    v0 = body.Tip.Shape.Volume
    sk = _line_sketch(body, (10, 50), (50, 10), _xz_mid())
    r = rib.rib(body, sk, 4.0, side="Side1")
    assert abs(r.Shape.Volume - v0 - 3200.0) < 1e-6
    added = r.Shape.cut(r.BaseFeature.Shape).BoundBox
    assert (round(added.YMin, 6), round(added.YMax, 6)) in ((20.0, 24.0), (16.0, 20.0))

    doc2 = new_doc("Rib3")
    body2 = _box_body(doc2, (100.0, 60.0, 10.0))
    sk2 = _line_sketch(body2, (20, 30), (80, 30), FreeCAD.Placement(FreeCAD.Vector(0, 0, 30), FreeCAD.Rotation()))
    r2 = rib.rib(body2, sk2, 4.0, direction="NormalToSketch")
    assert r2.Shape.isValid() and len(r2.Shape.Solids) == 1
    assert abs(r2.Shape.Volume - 60000.0 - 8000.0) < 1e-6
    assert abs(r2.Shape.BoundBox.ZMax - 30) < 1e-9


def test_rib_that_reaches_nothing_is_an_error():
    """草图线在实体外很远、两边都没被实体围住：报错，不硬做。"""
    import FreeCAD

    from wenquest import rib

    doc = new_doc("RibBad")
    body = _box_body(doc, (20.0, 20.0, 20.0))
    sk = _line_sketch(body, (100, 100), (120, 100), FreeCAD.Placement(FreeCAD.Vector(0, 0, 50), FreeCAD.Rotation()))
    r = rib.rib(body, sk, 2.0)
    assert "Invalid" in r.State or r.Shape.isNull()


# ---------------------------------------------------------------- 3.11 阵列
def _plate_with_hole(doc, size, at, r, origin=(0.0, 0.0, 0.0)):
    """板（加法长方体，从 origin 开始）+ 一个贯穿的圆孔（减法圆柱，孔心 at）。返回 (body, 板, 孔)。"""
    import FreeCAD

    body = doc.addObject("PartDesign::Body", "Body")
    box = body.newObject("PartDesign::AdditiveBox", "Plate")
    box.Length, box.Width, box.Height = size
    box.Placement.Base = FreeCAD.Vector(*origin)
    hole = body.newObject("PartDesign::SubtractiveCylinder", "Hole")
    hole.Radius, hole.Height = r, size[2]
    hole.Placement.Base = FreeCAD.Vector(at[0], at[1], origin[2])
    doc.recompute()
    return body, box, hole


def _hole_centers(shape, r):
    """形体上半径 r 的整圆边的圆心 (x, y)（孔的上下口；三点定圆心，不依赖曲线对象的局部坐标）。"""
    out = []
    for e in shape.Edges:
        if e.Curve.__class__.__name__ != "Circle" or not e.isClosed():
            continue
        p = e.discretize(4)[:3]
        a, b, c = p
        ab, ac = b - a, c - a
        n = ab.cross(ac)
        if n.Length < 1e-12:
            continue
        o = a + (n.cross(ab) * ac.dot(ac) + ac.cross(n) * ab.dot(ab)) * (1.0 / (2 * n.dot(n)))
        if abs((a - o).Length - r) < 1e-6:
            out.append((round(o.x, 6) + 0.0, round(o.y, 6) + 0.0))
    return sorted(set(out))


def test_curve_driven_pattern_on_circle():
    """3.11 曲线驱动：R50 整圆上 8 个 Φ6 孔，在整条圆上均分：孔心都在半径 50.000 上，相邻夹角 45.000°。"""
    import FreeCAD
    import Part

    from wenquest import patterns

    doc = new_doc("CurvePat")
    body, _box, hole = _plate_with_hole(doc, (140.0, 140.0, 10.0), (50.0, 0.0), 3.0, (-70.0, -70.0, 0.0))
    sk = body.newObject("Sketcher::SketchObject", "Path")
    sk.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 50.0))
    doc.recompute()
    p = patterns.curve_pattern(body, [hole], sk, 8, equal=True, align=True)
    assert p.Shape.isValid() and p.InstanceCount == 8
    cs = _hole_centers(p.Shape, 3.0)
    assert len(cs) == 8
    angs = sorted(math.degrees(math.atan2(y, x)) % 360 for x, y in cs)
    for x, y in cs:
        assert abs(math.hypot(x, y) - 50.0) < 1e-6
    gaps = [angs[i + 1] - angs[i] for i in range(7)]
    assert max(abs(g - 45.0) for g in gaps) < 1e-6
    assert abs(p.Shape.Volume - (140 * 140 * 10 - 8 * math.pi * 9 * 10)) < 1e-6


def test_sketch_driven_pattern_puts_a_copy_on_each_point():
    """3.11 草图驱动：草图里 5 个点（其中一个就是种子位置），5 个孔的孔心和点一致。"""
    import FreeCAD
    import Part

    from wenquest import patterns

    doc = new_doc("SketchPat")
    body, _box, hole = _plate_with_hole(doc, (100.0, 60.0, 10.0), (10.0, 10.0), 2.0)
    sk = body.newObject("Sketcher::SketchObject", "Points")
    sk.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 0, 10), FreeCAD.Rotation())
    pts = [(10, 10), (30, 20), (55, 35), (80, 15), (90, 50)]
    for x, y in pts:
        sk.addGeometry(Part.Point(FreeCAD.Vector(x, y, 0)))
    doc.recompute()
    p = patterns.sketch_pattern(body, [hole], sk)
    assert p.InstanceCount == 5
    assert _hole_centers(p.Shape, 2.0) == sorted((float(x), float(y)) for x, y in pts)


def test_fill_pattern_square_and_circular():
    """3.11 填充：100×60 的面，Φ4 种子孔在 (10, 10)，方格 10 × 10，边距 5：x 10…90 × y 10…50 共 9 × 5 = 45 个，
    压边的（x = 0、100 或 y = 0、60）一个都没有；体积少 45 × π × 2² × 10。
    同心圆：100×100 的面，种子在中心，圈距 10、圈上间距 10、边距 5：半径 r 的圈放 ⌊2πr/10⌋ 个，
    孔心要在 7…93 的方框里（|x − 50|、|y − 50| ≤ 43）：r = 10…40 四圈整圈都在（6 + 12 + 18 + 25），
    r = 50 那圈 31 个里只有对角线附近 10 个在（|50 cos a|、|50 sin a| 都 ≤ 43），r ≥ 60 的圈没有：
    共 1 + 6 + 12 + 18 + 25 + 10 = 72 个。"""
    from wenquest import patterns

    doc = new_doc("FillPat")
    body, box, hole = _plate_with_hole(doc, (100.0, 60.0, 10.0), (10.0, 10.0), 2.0)
    top = _face_name(box.Shape, 2, 10.0)
    p = patterns.fill_pattern(body, [hole], box, top, "Square", 10.0, 10.0, 5.0)
    assert p.InstanceCount == 45
    cs = _hole_centers(p.Shape, 2.0)
    assert cs == sorted((float(x), float(y)) for x in range(10, 91, 10) for y in range(10, 51, 10))
    assert abs(p.Shape.Volume - (60000 - 45 * math.pi * 4 * 10)) < 1e-5

    doc2 = new_doc("FillPat2")
    body2, box2, hole2 = _plate_with_hole(doc2, (100.0, 100.0, 10.0), (50.0, 50.0), 2.0)
    p2 = patterns.fill_pattern(body2, [hole2], box2, _face_name(box2.Shape, 2, 10.0), "Circular", 10.0, 10.0, 5.0)
    ring50 = sum(1 for i in range(31) if abs(50 * math.cos(2 * math.pi * i / 31)) <= 43
                 and abs(50 * math.sin(2 * math.pi * i / 31)) <= 43)
    assert ring50 == 10
    assert p2.InstanceCount == 1 + 6 + 12 + 18 + 25 + ring50


def test_pattern_commands_from_selection(monkeypatch):
    """界面：选孔特征和点草图 → “草图驱动的阵列”；选孔特征和板的上表面 → “填充阵列”（填 10、10、5）。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import pdfeature

    doc = new_doc("PatCmd")
    body, box, hole = _plate_with_hole(doc, (100.0, 60.0, 10.0), (10.0, 10.0), 2.0)
    sk = body.newObject("Sketcher::SketchObject", "Points")
    sk.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 0, 10), FreeCAD.Rotation())
    sk.addGeometry(Part.Point(FreeCAD.Vector(50, 30, 0)))
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(hole)
    Gui.Selection.addSelection(sk)
    assert Gui.Command.get("WQ_SketchPattern").isActive()
    Gui.runCommand("WQ_SketchPattern")
    pump()
    assert body.Tip.WQType == "WQSketchPattern" and body.Tip.InstanceCount == 2
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(hole)
    Gui.Selection.addSelection(doc.Name, box.Name, _face_name(box.Shape, 2, 10.0))
    monkeypatch.setitem(pdfeature.ASK, "numbers", lambda title, fields: [10.0, 10.0, 5.0])
    assert Gui.Command.get("WQ_FillPattern").isActive()
    Gui.runCommand("WQ_FillPattern")
    pump()
    assert body.Tip.WQType == "WQFillPattern" and body.Tip.InstanceCount == 45


# ---------------------------------------------------------------- 3.13 螺纹
def _rod(doc, r=5.0, h=20.0):
    body = doc.addObject("PartDesign::Body", "Body")
    c = body.newObject("PartDesign::AdditiveCylinder", "Rod")
    c.Radius, c.Height = r, h
    doc.recompute()
    return body


def _circle_edge(shape, z, r):
    for i, e in enumerate(shape.Edges, 1):
        if e.Curve.__class__.__name__ == "Circle" and abs(e.Curve.Radius - r) < 1e-9 and \
                abs(e.BoundBox.ZMin - z) < 1e-9 and abs(e.BoundBox.ZMax - z) < 1e-9:
            return "Edge{}".format(i)
    raise LookupError((z, r))


def _radii_at(shape, z):
    import FreeCAD

    rs = []
    for w in shape.slice(FreeCAD.Vector(0, 0, 1), z):
        for p in w.discretize(4000):
            rs.append(math.hypot(p.x, p.y))
    return min(rs), max(rs)


def _crest_z(shape, axis_dir, r):
    """轴向截面里 半径 = r 的牙顶平台的中点 z（axis_dir：(1,0) 看 +x 一侧，(0,1) 看 +y 一侧）。"""
    import FreeCAD

    n = FreeCAD.Vector(-axis_dir[1], axis_dir[0], 0)  # 截面法向
    out = []
    for w in shape.slice(n, 0.0):
        for e in w.Edges:
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            ra = a.x * axis_dir[0] + a.y * axis_dir[1]
            rb = b.x * axis_dir[0] + b.y * axis_dir[1]
            if abs(ra - r) < 1e-6 and abs(rb - r) < 1e-6 and abs(a.z - b.z) > 1e-6:
                out.append(0.5 * (a.z + b.z))
    return sorted(out)


def test_external_thread_m10():
    """3.13 Φ10 圆柱上 M10x1.5 外螺纹（ISO 粗牙），长 20：牙顶直径 10.000，牙底直径 10 − 5H/4·2 = 8.376；
    沿轴相邻牙顶距离 1.500；体积少 = 牙槽截面积 × 2π × 形心半径 / P × 20（手算 267.966），误差 < 0.1 %。"""
    from wenquest import thread

    assert "M10x1.5" in thread.sizes() and "M10x1.25" in thread.sizes(fine=True)
    doc = new_doc("Thread")
    body = _rod(doc)
    e = _circle_edge(body.Tip.Shape, 0.0, 5.0)
    t = thread.thread(body, e, length=20.0)
    assert t.Size == "M10x1.5" and not t.Internal
    assert t.Shape.isValid()
    rmin, rmax = _radii_at(t.Shape, 10.0)
    assert abs(2 * rmax - 10.0) < 1e-3 and abs(2 * rmin - (10 - 1.25 * math.sqrt(3) / 2 * 1.5)) < 1e-3
    assert abs(2 * rmin - 8.376) < 1e-3
    zs = _crest_z(t.Shape, (1, 0), 5.0)
    gaps = [zs[i + 1] - zs[i] for i in range(len(zs) - 1)]
    assert len(gaps) >= 10 and max(abs(g - 1.5) for g in gaps) < 1e-4
    removed = math.pi * 25 * 20 - t.Shape.Volume
    hand = thread.removed_area_per_length(10.0, 1.5, False) * 20
    assert abs(hand - 267.966) < 1e-3
    assert abs(removed - hand) / hand < 1e-3


def test_left_hand_thread_turns_the_other_way():
    """左旋：+y 一侧的牙顶比 +x 一侧低 P/4（右旋高 P/4）。"""
    from wenquest import thread

    def phase(left):
        doc = new_doc("Hand{}".format(int(left)))
        body = _rod(doc)
        t = thread.thread(body, _circle_edge(body.Tip.Shape, 0.0, 5.0), length=20.0, left=left)
        zx = _crest_z(t.Shape, (1, 0), 5.0)
        zy = _crest_z(t.Shape, (0, 1), 5.0)
        x0 = zx[len(zx) // 2]
        y0 = min(zy, key=lambda z: abs(z - x0 - 0.75))
        return (y0 - x0) % 1.5

    assert abs(phase(False) - 0.375) < 1e-3
    assert abs(phase(True) - 1.125) < 1e-3


def test_internal_thread_in_hole():
    """内螺纹：块上钻 Φ8.376（M10 的小径 D1）的通孔，选孔口圆边：自动认成内螺纹 M10x1.5；
    孔壁最大半径 5.000（牙底在大径 D），体积少 = 手算（内螺纹牙槽截面）× 20，误差 < 0.1 %。"""
    import FreeCAD

    from wenquest import thread

    doc = new_doc("Nut")
    body = doc.addObject("PartDesign::Body", "Body")
    blk = body.newObject("PartDesign::AdditiveBox", "Block")
    blk.Length, blk.Width, blk.Height = 30.0, 30.0, 20.0
    blk.Placement.Base = FreeCAD.Vector(-15, -15, 0)
    d1 = 10 - 1.25 * math.sqrt(3) / 2 * 1.5
    h = body.newObject("PartDesign::SubtractiveCylinder", "Bore")
    h.Radius, h.Height = d1 / 2, 20.0
    doc.recompute()
    v0 = h.Shape.Volume
    t = thread.thread(body, _circle_edge(h.Shape, 20.0, d1 / 2), length=20.0)
    assert t.Internal and t.Size == "M10x1.5" and t.Shape.isValid()
    import FreeCAD as App

    rs = [math.hypot(p.x, p.y) for w in t.Shape.slice(App.Vector(0, 0, 1), 10.0) for p in w.discretize(4000)]
    hole = [r for r in rs if r < 7]  # 孔壁（外面是 30×30 的块边）
    assert abs(max(hole) - 5.0) < 1e-3 and abs(min(hole) - d1 / 2) < 1e-3
    hand = thread.removed_area_per_length(10.0, 1.5, True) * 20
    assert abs((v0 - t.Shape.Volume) - hand) / hand < 1e-3


# ---------------------------------------------------------------- 3.10 GB 柱头孔、装饰螺纹线
def test_gb_counterbore_tables_in_hole_feature():
    """3.10：问渠把 GB/T 152.3 两张柱头孔表、152.4 鱼眼坑表、152.2 沉头孔表装进孔特征。逐行核：
    选 GB 表后孔特征的沉孔直径 d2、深度 t（锥角）和表一致；孔特征自己的通孔直径（ISO 273 中等）和表里的 d1 一致。
    M8 另对标准原值（手写）：152.3 Φ15 深 9；152.4 Φ18；152.2 Φ17.3、90°；通孔都是 Φ9。"""
    from wenquest import holes

    holes.install()
    doc = new_doc("GBHole")
    body = doc.addObject("PartDesign::Body", "Body")
    h = body.newObject("PartDesign::Hole", "Hole")
    h.ThreadType = "ISOMetricProfile"
    checked = 0
    for _f, name, rows in holes.TABLES:
        for nominal, (d1, d2, t, _d3) in rows.items():
            size = holes.coarse_name(nominal)
            assert size is not None, nominal
            h.ThreadSize = size
            h.ThreadFit = "Medium" if "Medium" in h.getEnumerationsOfProperty("ThreadFit") else \
                h.getEnumerationsOfProperty("ThreadFit")[0]
            assert name in h.getEnumerationsOfProperty("HoleCutType")
            h.HoleCutType = name
            assert abs(h.HoleCutDiameter.Value - d2) < 1e-9, (name, nominal)
            assert abs(h.HoleCutDepth.Value - t) < 1e-9, (name, nominal)
            assert abs(h.Diameter.Value - d1) < 1e-9, (name, nominal, h.Diameter.Value, d1)
            checked += 1
    assert checked == 25
    for nominal, (d1, d2, _d3) in holes.GB_152_4.items():
        h.ThreadSize = holes.coarse_name(nominal)
        h.HoleCutType = holes.NAME_152_4
        assert abs(h.HoleCutDiameter.Value - d2) < 1e-9 and abs(h.Diameter.Value - d1) < 1e-9, nominal
    for nominal, (dh, dc, _t) in holes.GB_152_2.items():
        h.ThreadSize = holes.coarse_name(nominal)
        h.HoleCutType = holes.NAME_152_2
        assert abs(h.HoleCutDiameter.Value - dc) < 1e-9 and abs(h.Diameter.Value - dh) < 1e-9, nominal
        assert abs(h.HoleCutCountersinkAngle.Value - 90) < 1e-9
    h.ThreadSize = holes.coarse_name("M8")
    for name, want in ((holes.TABLES[0][1], (15.0, 9.0)), (holes.NAME_152_4, (18.0, None)), (holes.NAME_152_2, (17.3, None))):
        h.HoleCutType = name
        assert abs(h.HoleCutDiameter.Value - want[0]) < 1e-9 and abs(h.Diameter.Value - 9.0) < 1e-9, name
        assert want[1] is None or abs(h.HoleCutDepth.Value - want[1]) < 1e-9


def test_pipe_thread_g_matches_gbt7307():
    """3.10 管螺纹：孔特征的 BSP（ISO 228-1）就是 GB/T 7307 的 G 螺纹：12 个尺寸代号的大径逐个一致；
    GB 表自身 d − d1 = 1.280654 P（基本牙型）。G1/2 手写标准值：大径 20.955、螺距 1.814、小径 18.631。"""
    from wenquest import holes

    doc = new_doc("PipeG")
    body = doc.addObject("PartDesign::Body", "Body")
    h = body.newObject("PartDesign::Hole", "Hole")
    h.ThreadType = "BSP"
    first = h.getEnumerationsOfProperty("ThreadSize")[0]
    for size, (_n, P, d, _d2, d1) in holes.PIPE_G.items():
        assert size in h.getEnumerationsOfProperty("ThreadSize")
        assert abs(d - d1 - 1.280654 * P) < 2e-3, size
        if size == first:
            continue  # 见下：FreeCAD 1.1.4 第一个规格不更新 ThreadDiameter
        h.ThreadSize = size
        assert abs(h.ThreadDiameter.Value - d) < 1e-9, size
    assert holes.PIPE_G["1/2"][1:3] == (1.814, 20.955) and holes.PIPE_G["1/2"][4] == 18.631
    h.ThreadSize = first
    if abs(h.ThreadDiameter.Value - holes.PIPE_G[first][2]) > 1e-9:
        pytest.xfail("FreeCAD 1.1.4 孔特征每种螺纹的第一个规格不更新 ThreadDiameter（补丁 42，下一版安装包修好）")


def test_cosmetic_thread_3d_and_drawing():
    """3.10 装饰螺纹线：Φ10 × 30 的轴，下端圆边标 M10 长 20：三维里画小径 8.376 的范围；放标准三视图后自动加线：
    主视图（侧视）两条细线相距 8.376、长 20，终止线（粗）长 10；俯视图（端视）3/4 圈细线圆，半径 4.188。"""
    from wenquest import cosmetic, drawing, newdoc

    doc = new_doc("Cosm")
    body = _rod(doc, 5.0, 30.0)
    ct = cosmetic.make(body.Tip, _circle_edge(body.Tip.Shape, 0.0, 5.0), length=20.0)
    assert ct.Size == "M10x1.5" and not ct.Internal
    d1 = 10 - 1.25 * math.sqrt(3) / 2 * 1.5
    circles = [e for e in ct.Shape.Edges if e.Curve.__class__.__name__ == "Circle"]
    assert len(circles) == 2 and all(abs(e.Curve.Radius - d1 / 2) < 1e-9 for e in circles)
    assert abs(ct.Shape.BoundBox.ZMax - 20.0) < 1e-9
    _d, page = newdoc.new_drawing(doc=doc)
    drawing.standard_3_view(page, [body])
    pump()
    views = {v.Label: v for v in cosmetic._part_views(page)}
    front = [v for v in views.values() if abs(v.Direction.y + 1) < 1e-9][0]
    top = [v for v in views.values() if abs(v.Direction.z - 1) < 1e-9][0]
    ft = getattr(front, cosmetic.TAGS)
    assert len(ft) == 3
    edges = [front.getCosmeticEdge(t) for t in ft]
    lengths = sorted(round((e.End - e.Start).Length, 6) for e in edges)
    assert lengths == [10.0, 20.0, 20.0]
    thin = [e for e in edges if abs((e.End - e.Start).Length - 20.0) < 1e-6]
    sep = abs(thin[0].Start.x - thin[1].Start.x)
    assert abs(sep - d1) < 1e-6
    # 两条小径线细（0.25）、终止线粗（0.5），都是实线
    by_len = sorted(((e.End - e.Start).Length, e.Format["weight"], e.Format["style"]) for e in edges)
    assert [(round(a, 6), w, st) for a, w, st in by_len] == [(10.0, 0.5, 1), (20.0, 0.25, 1), (20.0, 0.25, 1)]
    tt = getattr(top, cosmetic.TAGS)
    assert len(tt) == 1 and abs(top.getCosmeticEdge(tt[0]).Radius - d1 / 2) < 1e-6


# ---------------------------------------------------------------- 4.1 配置
def _bolt(doc):
    """螺栓杆：Φ8 圆柱，高 20，上端 1 mm 倒角。"""
    body = doc.addObject("PartDesign::Body", "Body")
    body.Label = "Bolt"
    cyl = body.newObject("PartDesign::AdditiveCylinder", "Shank")
    cyl.Radius, cyl.Height = 4.0, 20.0
    doc.recompute()
    ch = body.newObject("PartDesign::Chamfer", "Chamfer")
    ch.Base = (cyl, [_circle_edge(cyl.Shape, 20.0, 4.0)])
    ch.Size = 1.0
    doc.recompute()
    return body, cyl, ch


CHAMFER = 0.5 * 2 * math.pi * (4 - 1.0 / 3)  # 1×1 倒角去掉的环：截面 0.5，形心半径 4 − 1/3


def _two_configs(body, cyl, ch):
    from wenquest import configs

    configs.setup(body, "M8×20")
    configs.add_param(body, cyl, "Height")
    configs.add_suppression(body, ch)
    configs.add_config(body, "M8×30")
    configs.set_value(body, "M8×20", "Chamfer.Suppressed", 1)
    configs.set_value(body, "M8×30", "Shank.Height", 30)
    configs.activate(body, "M8×20")


def test_part_configurations_switch_dimensions_and_suppression():
    """4.1 螺栓两个配置“M8×20”“M8×30”：切换后长度 20.000 / 30.000，体积和手算一致；
    “M8×20”里压缩倒角，切过去倒角没了，切回来又有。改名、删除配置。"""
    from wenquest import configs

    doc = new_doc("Cfg")
    body, cyl, ch = _bolt(doc)
    _two_configs(body, cyl, ch)
    assert configs.configs(body) == ["M8×20", "M8×30"]
    assert configs.params(body) == ["Shank.Height", "Chamfer.Suppressed"]
    assert body.Configuration == "M8×20" and cyl.Height.Value == 20.0 and ch.Suppressed
    assert abs(body.Shape.Volume - math.pi * 16 * 20) < 1e-6
    configs.activate(body, "M8×30")
    assert cyl.Height.Value == 30.0 and not ch.Suppressed
    assert abs(body.Shape.Volume - (math.pi * 16 * 30 - CHAMFER)) < 1e-6
    configs.activate(body, "M8×20")
    assert abs(body.Shape.Volume - math.pi * 16 * 20) < 1e-6
    configs.add_config(body, "M8×40", copy_from="M8×30")
    configs.set_value(body, "M8×40", "Shank.Height", 40)
    configs.rename_config(body, "M8×40", "M8×45")
    configs.set_value(body, "M8×45", "Shank.Height", 45)
    configs.activate(body, "M8×45")
    assert cyl.Height.Value == 45.0 and not ch.Suppressed
    configs.delete_config(body, "M8×45")
    assert configs.configs(body) == ["M8×20", "M8×30"] and body.Configuration == "M8×20"


def test_assembly_instances_use_different_configurations(tmp_path):
    """4.1 装配里同一个螺栓插两次，一个 M8×20、一个 M8×30，同时显示；BOM 分两行，配置名在名称后面；存盘重开不变。"""
    import FreeCAD

    from wenquest import bom, configs

    doc = new_doc("CfgAsm")
    body, cyl, ch = _bolt(doc)
    _two_configs(body, cyl, ch)
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    links = []
    for i in range(2):
        link = asm.newObject("App::Link", "Bolt{}".format(i + 1))
        link.LinkedObject = body
        link.Placement.Base = FreeCAD.Vector(20 * i, 0, 0)
        links.append(link)
    body.Visibility = False
    doc.recompute()
    configs.set_link_config(links[0], "M8×20")
    configs.set_link_config(links[1], "M8×30")
    v20, v30 = math.pi * 16 * 20, math.pi * 16 * 30 - CHAMFER
    assert abs(links[0].Shape.Volume - v20) < 1e-6 and abs(links[1].Shape.Volume - v30) < 1e-6
    assert body.Configuration == "M8×20"  # 原件不变
    rows = bom.rows_of(asm)
    assert [(r["name"], r["qty"]) for r in rows] == [("Bolt M8×20", 1), ("Bolt M8×30", 1)]
    path = str(tmp_path / "cfgasm.FCStd")
    doc.saveAs(path)
    FreeCAD.closeDocument(doc.Name)
    doc = FreeCAD.openDocument(path)
    doc.recompute()
    l1, l2 = doc.getObject("Bolt1"), doc.getObject("Bolt2")
    assert l1.Configuration == "M8×20" and l2.Configuration == "M8×30"
    assert abs(l1.Shape.Volume - v20) < 1e-6 and abs(l2.Shape.Volume - v30) < 1e-6


def test_configuration_manager_panel():
    """配置管理器：列出配置、双击切换、在表里改值。"""
    import FreeCADGui as Gui

    from wenquest import configs

    doc = new_doc("CfgUi")
    body, cyl, ch = _bolt(doc)
    _two_configs(body, cyl, ch)
    Gui.ActiveDocument.ActiveView.setActiveObject("pdbody", body)
    Gui.runCommand("WQ_ConfigurationManager")
    pump()
    m = configs._LAST_MANAGER
    assert m is not None and m.dock.isVisible()
    assert [m.list.item(i).text() for i in range(m.list.count())] == ["M8×20", "M8×30"]
    assert m.table.rowCount() == 2 and m.table.columnCount() == 2
    m.list.itemDoubleClicked.emit(m.list.item(1))
    pump()
    assert body.Configuration == "M8×30" and cyl.Height.Value == 30.0
    m.table.item(0, 1).setText("35")
    pump()
    assert cyl.Height.Value == 35.0
    m.dock.close()


def test_fill_pattern_picks_feature_and_its_own_face():
    """录屏时发现（帮助第二版）：设计树里选孔、再 Ctrl 点同一个孔特征的上表面，解析后的选择并成一条“Hole.Face”，
    整特征那一条丢了，“填充阵列”一直灰着。按未解析的选择读：特征和面都要认出来。"""
    import FreeCADGui as Gui

    from fcutil import pump
    from wenquest import patterns

    doc = new_doc("FillPick")
    body, box, hole = _plate_with_hole(doc, (100.0, 60.0, 10.0), (10.0, 10.0), 2.0)
    top = _face_name(hole.Shape, 2, 10.0)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, body.Name, hole.Name + ".")
    Gui.Selection.addSelection(doc.Name, body.Name, hole.Name + "." + top)
    pump(0.2)
    feats, _sk, faces = patterns._pick()
    assert feats == [hole]
    assert [(o.Name, n) for o, n in faces] == [(hole.Name, top)]
    assert Gui.Command.get("WQ_FillPattern").isActive()
    Gui.Selection.clearSelection()
    # 选的面是孔特征自己的面（带着种子孔）：边界只看外圈，照样 45 个
    p = patterns.fill_pattern(body, [hole], hole, top, "Square", 10.0, 10.0, 5.0)
    doc.recompute()
    assert p.InstanceCount == 45
    assert abs(p.Shape.Volume - (60000 - 45 * math.pi * 4 * 10)) < 1e-5
