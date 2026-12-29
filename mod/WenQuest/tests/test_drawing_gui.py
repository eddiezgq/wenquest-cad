"""第二轮（细则-对标SW-2）：工程图。"""

import pytest

from fcutil import close_all, new_doc, pump, rect_sketch

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _block(doc, w=40.0, h=20.0, length=10.0):
    body, sk = rect_sketch(doc, w, h)
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = length
    doc.recompute()
    return body


def _material(name):
    import Materials

    mm = Materials.MaterialManager()
    for uuid, m in mm.Materials.items():
        if m.Name == name:
            return mm.getMaterial(uuid)
    raise LookupError(name)


def test_title_block_fills_name_material_weight_and_scale():
    """6.10：放标准三视图后标题栏自动填图名、材料、重量（体积 × 密度）、比例；没设材料就不填重量。"""
    from wenquest import drawing, newdoc

    doc = new_doc("Bracket")
    body = _block(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(0.5)
    et = page.Template.EditableTexts
    assert et["title"] == "Bracket"
    assert not et["weight"].strip() and not et["material"].strip()  # FreeCAD 缺省材料（Default）：不填、不估
    body.ShapeMaterial = _material("Steel-C15")
    doc.recompute()
    drawing.autofill_title_block(page)
    et = page.Template.EditableTexts
    assert et["material"] == "Steel-C15"
    assert et["weight"] == "0.0624"  # 手算：40×20×10 = 8000 mm³ × 7.8e-6 kg/mm³（材料库 Steel-C15）= 0.0624 kg
    assert et["scale"].replace(" ", "") in ("1:1", "1:2", "2:1", "1:5", "1:10") or ":" in et["scale"]


def test_title_block_keeps_what_the_user_typed():
    from wenquest import drawing, newdoc

    doc = new_doc("Shaft")
    body = _block(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(0.3)
    et = dict(page.Template.EditableTexts)
    et["title"] = "传动轴"
    page.Template.EditableTexts = et
    body.ShapeMaterial = _material("general_steel")  # 材料库里这个材料没写密度（1.1.4、26.3 都有）
    doc.recompute()
    drawing.autofill_title_block(page)
    assert page.Template.EditableTexts["title"] == "传动轴"  # 手填的不动
    assert page.Template.EditableTexts["material"] == "general_steel"
    assert not page.Template.EditableTexts["weight"].strip()  # 没密度：不填重量、不估


def test_weight_follows_a_material_change():
    from wenquest import drawing, newdoc

    doc = new_doc("Plate")
    body = _block(doc)
    body.ShapeMaterial = _material("Steel-C15")
    doc.recompute()
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    w1 = float(page.Template.EditableTexts["weight"])
    body.ShapeMaterial = _material("Aluminum-6061-T6")
    doc.recompute()
    drawing.autofill_title_block(page)
    w2 = float(page.Template.EditableTexts["weight"])
    assert page.Template.EditableTexts["material"] == "Aluminum-6061-T6"
    assert w2 < w1 * 0.5  # 铝约是钢的三分之一


def _plate_with_hole(doc):
    """40×20 的板（草图里标了水平 40、竖直 20），拉伸 10；中心一个直径 8 的通孔（草图标直径）。"""
    import FreeCAD
    import Part
    import Sketcher

    V = FreeCAD.Vector
    body, sk = rect_sketch(doc, 40, 20)
    sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 40.0))
    sk.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 20.0))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = 10
    doc.recompute()
    hs = body.newObject("Sketcher::SketchObject", "HoleSketch")
    hs.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    hs.MapMode = "FlatFace"
    hs.addGeometry(Part.Circle(V(20, 10, 0), V(0, 0, 1), 4))
    hs.addConstraint(Sketcher.Constraint("Diameter", 0, 8.0))
    pocket = body.newObject("PartDesign::Pocket", "Pocket")
    pocket.Profile = hs
    pocket.Type = "ThroughAll"
    pocket.Reversed = True
    doc.recompute()
    assert abs(body.Shape.Volume - (40 * 20 * 10 - 3.141592653589793 * 16 * 10)) < 1e-3  # 手算
    return body


def test_model_items_bring_the_driving_dimensions_into_the_views():
    """6.3：草图的 40、20、Φ8 放在俯视图，拉伸深度 10 放在主视图；每个只一次，数值与零件一致。"""
    from wenquest import drawing, modelitems, newdoc

    doc = new_doc("Plate")
    body = _plate_with_hole(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(0.5)
    placed, missed = modelitems.insert_model_items(page)
    pump(0.5)
    got = sorted((d.References2D[0][0].Type, d.Type, round(float(d.getRawValue()), 3)) for d in placed)
    assert got == sorted([("Top", "DistanceX", 40.0), ("Top", "DistanceY", 20.0), ("Top", "Diameter", 8.0),
                          ("Front", "DistanceY", 10.0)]), (got, missed)
    assert missed == []
    # 尺寸放在视图轮廓外面（不压线）：俯视图 40 在下边以下、20 在右边以外（图纸 mm = 零件 mm × 比例）
    k = [v for v in page.Views if v.TypeId == "TechDraw::DrawProjGroup"][0].Scale
    for d in placed:
        if d.References2D[0][0].Type == "Top" and d.Type == "DistanceX":
            assert float(d.Y) < -10 * k
        if d.References2D[0][0].Type == "Top" and d.Type == "DistanceY":
            assert float(d.X) > 20 * k
    # 再点一次不重复放
    placed2, missed2 = modelitems.insert_model_items(page)
    assert placed2 == [] and missed2 == []
    assert len([o for o in doc.Objects if o.TypeId == "TechDraw::DrawViewDimension"]) == 4


def _step_shaft(doc, axis="x"):
    """台阶轴 Ø10×22、Ø12×10、Ø16×60、Ø10×30（总长 122）：草图画半个轮廓、标半径和段长，旋转；台阶 R0.5、两端 C0.5，
    左段铣深 0.5 的平面（x 2–20）。axis="z"：同一根轴竖着放。"""
    import FreeCAD
    import Part
    import Sketcher

    V = FreeCAD.Vector
    segs = [(10, 22), (12, 10), (16, 60), (10, 30)]
    body = doc.addObject("PartDesign::Body", "Shaft")
    sk = body.newObject("Sketcher::SketchObject", "Profile")
    pts, x = [V(0, 0, 0)], 0.0
    for d, L in segs:
        pts += [V(x, d / 2, 0), V(x + L, d / 2, 0)]
        x += L
    pts.append(V(x, 0, 0))
    for p, q in zip(pts, pts[1:] + pts[:1]):
        sk.addGeometry(Part.LineSegment(p, q))
    sk.addConstraint(Sketcher.Constraint("DistanceX", 1, 1, 1, 2, 22.0))
    sk.addConstraint(Sketcher.Constraint("DistanceY", 0, 1, 0, 2, 5.0))
    sk.addConstraint(Sketcher.Constraint("DistanceX", -1, 1, 0, 1, 0.0))   # 只定位的 0 尺寸：不该进图
    rev = body.newObject("PartDesign::Revolution", "Rev")
    rev.Profile, rev.ReferenceAxis, rev.Angle = sk, (sk, ["H_Axis"]), 360
    doc.recompute()

    def ring(e, x_, r):
        return (e.Curve.TypeId == "Part::GeomCircle" and abs(e.Curve.Radius - r) < 1e-6
                and abs(e.BoundBox.XMin - x_) < 1e-6 and abs(e.BoundBox.XMax - x_) < 1e-6)

    fil = body.newObject("PartDesign::Fillet", "F")
    fil.Base = (rev, ["Edge%d" % i for i, e in enumerate(rev.Shape.Edges, 1)
                      if ring(e, 22, 5) or ring(e, 32, 6) or ring(e, 92, 5)])
    fil.Radius = 0.5
    doc.recompute()
    ch = body.newObject("PartDesign::Chamfer", "C")
    ch.Base = (fil, ["Edge%d" % i for i, e in enumerate(fil.Shape.Edges, 1) if ring(e, 0, 5) or ring(e, 122, 5)])
    ch.Size = 0.5
    doc.recompute()
    flat = body.newObject("Sketcher::SketchObject", "FlatSk")
    flat.Placement = FreeCAD.Placement(V(0, 0, 4.5), FreeCAD.Rotation())
    c = [V(2, -6, 0), V(20, -6, 0), V(20, 6, 0), V(2, 6, 0)]
    for i in range(4):
        flat.addGeometry(Part.LineSegment(c[i], c[(i + 1) % 4]))
    pk = body.newObject("PartDesign::Pocket", "Flat")
    pk.Profile, pk.Type, pk.Reversed = flat, "ThroughAll", True
    if axis == "z":
        body.Placement = FreeCAD.Placement(V(3, 4, 5), FreeCAD.Rotation(V(0, 1, 0), -90))
    doc.recompute()
    assert pk.isValid() and ch.isValid() and fil.isValid()
    return body


@pytest.mark.parametrize("axis", ["x", "z"])
def test_model_items_give_a_turned_part_its_diameters_and_a_length_chain(axis):
    """细则-对标SW-27 第 1 项（平缝机卡点 8）：轴给直径 ⌀（不给草图里的半径）；段长成链、最长的 60 空着，总长在最外；0 尺寸不进图。"""
    from wenquest import drawing, modelitems, newdoc

    doc = new_doc("Shaft")
    _step_shaft(doc, axis)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, missed = modelitems.insert_model_items(page)
    pump(0.5)
    assert missed == [], missed
    across, along = ("DistanceY", "DistanceX") if axis == "x" else ("DistanceX", "DistanceY")
    dia = sorted(round(float(d.getRawValue()), 4) for d in placed if d.FormatSpec.startswith("⌀"))
    assert dia == [10, 10, 12, 16]
    assert all(d.Type == across for d in placed if d.FormatSpec.startswith("⌀"))
    chain = [d for d in placed if not d.FormatSpec.startswith("⌀")]
    assert sorted(round(float(d.getRawValue()), 4) for d in chain) == [10, 22, 30, 122]
    assert all(d.Type == along for d in chain)
    # 分段同一排、总长在外一排；直径在另一侧
    off = {round(float(d.getRawValue())): float(d.Y if axis == "x" else d.X) for d in chain}
    assert abs(off[10] - off[22]) < 0.01 and abs(off[10] - off[30]) < 0.01
    assert abs(off[122]) > abs(off[10]) + 5
    for d in placed:
        if d.FormatSpec.startswith("⌀"):
            assert float(d.Y if axis == "x" else d.X) * off[122] < 0
    import FreeCADGui as Gui

    out = __import__("os").environ.get("WQ_SHOT")
    if out:
        import TechDrawGui

        doc.recompute()
        pump(1.0)
        TechDrawGui.exportPageAsPdf(page, out + "-" + axis + ".pdf")
    assert Gui.ActiveDocument is not None
    again, _m = modelitems.insert_model_items(page)
    assert again == []


def _plate_drawing():
    from wenquest import drawing, newdoc

    doc = new_doc("Plate")
    _plate_with_hole(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    g = drawing.standard_3_view(page)
    pump(1.0)
    views = {v.Type: v for v in g.Views}
    return doc, page, g, views


def test_all_fourteen_tolerance_frames_are_valid_svg():
    """6.6：GB/T 1182 的 14 个特征项目都能画；框高 7（2 倍 3.5 号字），符号格是正方形，基准各占一格。"""
    import xml.etree.ElementTree as ET

    from wenquest import gdt

    assert len(gdt.KEYS) == 14
    for key in gdt.KEYS:
        svg, w, h = gdt.frame_svg(key, "0.02", datums=("A", "B"))
        root = ET.fromstring(svg)
        assert h == 7.0 and w >= 7.0 * 4 - 1e-9, key  # 符号 + 公差 + 两个基准
        assert len(root) >= 5, key
    svg, w, h, cx, cy = gdt.datum_svg("A", (0, -1))
    ET.fromstring(svg)


def test_tolerance_frame_and_datum_sit_on_the_selected_edges():
    """框格的引线箭头落在所选边的中点；基准三角的底边中点也落在边上（图纸 mm = 组位置 + 视图偏移 + 零件 mm × 比例）。"""
    import json

    from wenquest import gdt

    doc, page, g, views = _plate_drawing()
    k = float(g.Scale)
    front = views["Front"]
    sym = gdt.add_datum(front, "Edge2", "A")  # 主视图下边：零件里 y = -5
    data = json.loads(sym.WQGeomTol)
    assert data["data"] == ["datum", "A"] and data["edge"] == "Edge2"
    _svg, _w, _h, cx, cy = gdt.datum_svg("A", (0, -1))
    px, py = gdt.page_xy(sym)
    assert abs(py - cy - (float(g.Y) + float(front.Y) - 5 * k)) < 1e-6
    assert abs(px - cx - (float(g.X) + float(front.X))) < 1e-6
    assert sym.Owner == front  # 挂在视图上：视图挪动跟着走
    g.X = float(g.X) - 30
    doc.recompute()
    px2, _py2 = gdt.page_xy(sym)
    assert abs(px2 - (px - 30)) < 1e-6
    top = views["Top"]
    fr = gdt.add_tolerance(top, "Edge2", "parallelism", "0.02", datums=("A",))
    d = json.loads(fr.WQGeomTol)["data"]
    assert d[:2] == ["parallelism", "0.02"] and d[-1] == ["A"]


def test_geometric_tolerance_command_uses_the_selected_edge():
    import FreeCADGui as Gui

    doc, page, g, views = _plate_drawing()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, views["Top"].Name, "Edge2")
    assert Gui.Command.get("WQ_GeomTolerance").isActive()
    from wenquest import gdt

    dlg = gdt.GeomToleranceCommand().Activated()
    pump(0.3)
    dlg.kind.setCurrentIndex(gdt.KEYS.index("perpendicularity"))
    dlg.value.setText("0.05")
    dlg.datums[0].setText("a")
    dlg.dlg.accept()
    pump(0.5)
    syms = [o for o in doc.Objects if o.TypeId == "TechDraw::DrawViewSymbol" and "WQGeomTol" in o.PropertiesList]
    assert len(syms) == 1
    assert "perpendicularity" in syms[0].WQGeomTol and '"A"' in syms[0].WQGeomTol


def _joint_assembly(doc):
    """装配：底座 1、支架 2、螺钉 4（螺钉是同一个零件的 4 个实例）。底座、支架有材料，螺钉没设材料。"""
    import FreeCAD

    V = FreeCAD.Vector
    parts = {}
    for name, (w, h, t) in {"Base": (60, 40, 8), "Bracket": (20, 10, 30), "Screw": (4, 4, 12)}.items():
        b, s = rect_sketch(doc, w, h)
        b.Label = name
        s.Label = name + "Sketch"
        p = b.newObject("PartDesign::Pad", name + "Pad")
        p.Profile = s
        p.Length = t
        parts[name] = b
    doc.recompute()
    parts["Base"].ShapeMaterial = _material("Steel-C15")
    parts["Bracket"].ShapeMaterial = _material("Aluminum-6061-T6")
    parts["Base"].addProperty("App::PropertyString", "DrawingNumber", "Base", "")
    parts["Base"].DrawingNumber = "WQ-J1-001"
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    places = [("Base", V(0, 0, 0)), ("Bracket", V(5, 15, 8)), ("Bracket", V(35, 15, 8))] + \
        [("Screw", V(x, y, 8)) for x, y in ((2, 2), (54, 2), (2, 34), (54, 34))]
    for i, (name, at) in enumerate(places):
        link = asm.newObject("App::Link", "Link{}".format(i))
        link.LinkedObject = parts[name]
        link.Placement.Base = at
    for b in parts.values():
        b.Visibility = False
    doc.recompute()
    return asm, parts


def test_bom_counts_parts_and_balloons_follow_the_row_numbers():
    """6.9：同一零件合并、数量自动数；序号号码 = 明细表行号；重量 = 体积 × 密度（没材料不填）。"""
    from wenquest import bom, drawing, newdoc

    doc = new_doc("Joint")
    asm, parts = _joint_assembly(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    g = drawing.standard_3_view(page)
    assert g.Source == [asm]
    pump(1.0)
    sym, rows = bom.place_bom(page)
    got = [(r["no"], r["name"], r["qty"], r["code"], r["material"]) for r in rows]
    assert got == [(1, "Base", 1, "WQ-J1-001", "Steel-C15"), (2, "Bracket", 2, "", "Aluminum-6061-T6"),
                   (3, "Screw", 4, "", "")]
    assert rows[0]["unit"] == "0.1498"  # 60×40×8 = 19200 mm³ × 7.8e-6 = 0.14976 kg
    assert rows[1]["unit"] == "0.0162" and rows[1]["total"] == "0.0324"  # 20×10×30 = 6000 mm³ × 2.7e-6 × 2
    assert rows[2]["unit"] == ""  # 螺钉没设材料：不填
    balloons = bom.place_balloons(page)
    assert sorted(b.Text for b in balloons) == ["1", "2", "3"]
    # 加一个支架、删两颗螺钉：更新后数量、序号都对
    link = asm.newObject("App::Link", "LinkX")
    link.LinkedObject = parts["Bracket"]
    doc.removeObject("Link3")
    doc.removeObject("Link4")
    doc.recompute()
    assert bom.refresh(page)
    data = __import__("json").loads(sym.WQBom)
    # 第二十七轮起行的次序跟着序号（沿视图顺时针），所以按零件对数量
    assert [dict(map(tuple, data["rows"]))[r["key"]] for r in rows] == [1, 3, 2] and len(data["rows"]) == 3
    assert sorted(o.Text for o in page.Views if o.TypeId == "TechDraw::DrawViewBalloon") == ["1", "2", "3"]
    assert not bom.refresh(page)  # 没变就不动


def test_bom_sits_on_top_of_the_title_block():
    from wenquest import bom, drawing, gbsheets, newdoc

    doc = new_doc("Joint")
    asm, parts = _joint_assembly(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    sym, rows = bom.place_bom(page)
    g = gbsheets.geometry_of(page)                                # 国标或 ISO，跟界面语言
    tx, ty, tw, th = g["titleblock"]
    _svg, w, h = bom.bom_svg(rows)
    assert w == 180 and h == bom.HEAD + 7 * len(rows)
    assert abs(float(sym.X) - w / 2 - tx) < 1e-6  # 左边和标题栏对齐
    assert abs(float(sym.Y) - h / 2 - (g["height"] - ty)) < 1e-6  # 下边贴着标题栏上边


def test_model_items_on_a_stepped_shaft():
    """6.3 验收零件之二：台阶轴（XZ 面上画半个轮廓再旋转）。第二轮只能标半径，细段的 6 标不上；
    第二十七轮（细则-对标SW-27 第 1 项）改成和 SolidWorks 一样标直径：Ø20、Ø12、短段 20、总长 50 都在主视图上，一个不漏
    （粗段 30 空着：20 + 30 = 50 再标就成了封闭尺寸链，GB/T 4458.4）。"""
    import FreeCAD
    import Part
    import Sketcher

    from wenquest import drawing, modelitems, newdoc

    V = FreeCAD.Vector
    doc = new_doc("Shaft")
    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Profile")
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[4], "")]  # XZ_Plane
    sk.MapMode = "FlatFace"
    # 半轮廓：x 是轴向，y 是半径（0 → 10 → 6）
    pts = [V(0, 0, 0), V(0, 10, 0), V(30, 10, 0), V(30, 6, 0), V(50, 6, 0), V(50, 0, 0)]
    for i in range(len(pts)):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % len(pts)]))
    for i in range(len(pts)):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % len(pts), 1))
    sk.addConstraint(Sketcher.Constraint("DistanceX", 1, 1, 1, 2, 30.0))  # 粗段长 30
    sk.addConstraint(Sketcher.Constraint("DistanceX", 3, 1, 3, 2, 20.0))  # 细段长 20
    sk.addConstraint(Sketcher.Constraint("DistanceY", 0, 1, 0, 2, 10.0))  # 粗段半径 10
    sk.addConstraint(Sketcher.Constraint("DistanceY", 4, 2, 4, 1, 6.0))   # 细段半径 6
    rev = body.newObject("PartDesign::Revolution", "Revolution")
    rev.Profile = sk
    rev.ReferenceAxis = (sk, ["H_Axis"])
    rev.Angle = 360
    doc.recompute()
    assert abs(body.Shape.Volume - 3.141592653589793 * (100 * 30 + 36 * 20)) < 1e-3  # 手算
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, missed = modelitems.insert_model_items(page)
    got = sorted((d.References2D[0][0].Type, round(float(d.getRawValue()), 3)) for d in placed)
    assert got == sorted([("Front", 20.0), ("Front", 12.0), ("Front", 20.0), ("Front", 50.0)]), (got, missed)
    assert sorted(round(float(d.getRawValue()), 3) for d in placed if d.FormatSpec.startswith("⌀")) == [12.0, 20.0]
    assert missed == []


def test_bom_header_and_gdt_symbols_follow_the_standards():
    """GB/T 10609.2-2009 图 A.1：表头上半格单件、总计，下半格“质量”；GB/T 1182-2018 附录 F 量得的符号大小。"""
    import re

    from wenquest import bom, gdt, i18n

    with i18n.using("zh"):
        svg, w, h = bom.bom_svg([])
    assert (w, h) == (180, 14) and "质量" in svg and "重量" not in svg
    ys = {t: float(y) for y, t in re.findall(r'<text x="[^"]+" y="([^"]+)"[^>]*>([^<]+)</text>', svg)}
    assert ys["单件"] < 7 < ys["质量"] and ys["总计"] < 7

    def box(key):
        d = " ".join(re.findall(r' d="([^"]+)"', gdt.symbol_paths(key, 0, 0, 7)))
        nums = [float(v) for v in re.findall(r"-?\d+\.\d+", d)]
        if key.startswith("profile"):  # 弧：取起止点和半径
            x1, y1, r, _, x2, _ = nums[:6]
            return x2 - x1, r, y1
        xs, ys_ = nums[0::2], nums[1::2]
        return max(xs) - min(xs), max(ys_) - min(ys_), max(ys_)

    for key, (bw, bh) in {"perpendicularity": (0.73, 0.71), "angularity": (0.71, 0.69),
                          "profile_surface": (0.75, 0.375)}.items():
        got_w, got_h, bottom = box(key)
        assert abs(got_w - bw * 7) < 0.1 and abs(got_h - bh * 7) < 0.15, (key, got_w, got_h)
        assert 7 * 0.5 < bottom < 7, key
