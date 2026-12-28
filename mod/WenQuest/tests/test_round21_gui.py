"""第二十一轮（细则-对标SW-21）：零部件阵列 / 镜像 / 替换、装配特征、大装配（轻化、选择性打开、简化）、
孔表 / 修订表 / 切割清单表、自动出图。数值和手算对照，新命令点命令区按钮。"""

import math
import os

import pytest

from fcutil import close_all, new_doc, pump

import test_assembly_gui as T
from test_round15b_gui import _click

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        if Gui.ActiveDocument is not None:
            Gui.ActiveDocument.resetEdit()
    except Exception:
        pass
    close_all()


def _asm(doc, items, name="Assembly"):
    import FreeCAD

    asm = doc.addObject("Assembly::AssemblyObject", name)
    out = {}
    for n, obj, at in items:
        k = asm.newObject("App::Link", n)
        k.LinkedObject = obj
        k.Placement = FreeCAD.Placement(FreeCAD.Vector(*at), FreeCAD.Rotation())
        out[n] = k
        obj.Visibility = False
    doc.recompute()
    return asm, out


def _box(doc, name, l, w, h):
    o = doc.addObject("Part::Box", name)
    o.Length, o.Width, o.Height = l, w, h
    doc.recompute()
    return o


def _select_comp(asm, sub, point=None, clear=True):
    import FreeCADGui as Gui

    if clear:
        Gui.Selection.clearSelection()
    if point is None:
        Gui.Selection.addSelection(asm.Document.Name, asm.Name, sub)
    else:
        Gui.Selection.addSelection(asm.Document.Name, asm.Name, sub, *point)
    pump(0.5)


def _center(asm, link):
    from wenquest import asmtools

    return asmtools.global_shape(asm, link).BoundBox.Center


def _ask(module, values):
    keep = module.ASK["numbers"]
    module.ASK["numbers"] = lambda title, fields: list(values)
    return keep


# ---------------------------------------------------------------- 5.10
def test_component_pattern_mirror_and_replace():
    """线性阵列 4 个间距 30 → x = 30、60、90，源挪 5 全跟着挪；圆周 6 个 → 半径 50 每隔 60°；
    L 形件（x = 25 处 Φ6 孔）对 YZ 平面镜像 → 体积相同、孔在 x = −25；坐在底座上的方块换成高 20 的 → 底面仍贴底座、顶面高出 10。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import pdfeature

    V = FreeCAD.Vector
    doc = new_doc("Pattern")
    cube = _box(doc, "Cube", 10, 10, 10)
    asm, L = _asm(doc, [("A", cube, (0, 0, 0)), ("B", cube, (45, -5, 0))])
    keep = _ask(pdfeature, [0, 4, 30, 0])
    try:
        _select_comp(asm, "A.")
        _click("assembly", "WQ_ComponentPattern")
        pats = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQComponentPattern"]
        assert len(pats) == 1 and len(pats[0].Instances) == 3
        xs = sorted(round(_center(asm, i).x - 5, 9) for i in pats[0].Instances)
        assert xs == [30, 60, 90]
        L["A"].Placement = FreeCAD.Placement(V(5, 0, 0), FreeCAD.Rotation())
        doc.recompute()
        assert sorted(round(_center(asm, i).x - 5, 9) for i in pats[0].Instances) == [35, 65, 95]
        pdfeature.ASK["numbers"] = lambda title, fields: [1, 6, 60, 2]
        _select_comp(asm, "B.")
        _click("assembly", "WQ_ComponentPattern")
        circ = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQComponentPattern" and o.Mode == "Circular"][0]
        assert len(circ.Instances) == 5
        angs = sorted(round(math.degrees(math.atan2(c.y, c.x)) % 360, 6)
                      for c in (_center(asm, i) for i in circ.Instances))
        assert angs == [60, 120, 180, 240, 300]
        assert all(abs(math.hypot(c.x, c.y) - 50) < 1e-9 for c in (_center(asm, i) for i in circ.Instances))
        # 直接放进装配里的零件（标准件就是这样，不是链接）也要能阵列（细则-对标SW-33 第 5 步：螺钉只阵列出一个空对象）
        d = asm.newObject("Part::Feature", "Direct")
        d.Shape = Part.makeBox(4, 4, 4)
        d.Placement = FreeCAD.Placement(V(18, -2, 0), FreeCAD.Rotation())
        doc.recompute()
        pdfeature.ASK["numbers"] = lambda title, fields: [1, 8, 45, 2]
        _select_comp(asm, "Direct.")
        _click("assembly", "WQ_ComponentPattern")
        direct = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQComponentPattern"][-1]
        assert len(direct.Instances) == 7
        assert all(abs(math.hypot(c.x, c.y) - 20) < 1e-9 for c in (_center(asm, i) for i in direct.Instances))
    finally:
        pdfeature.ASK["numbers"] = keep

    # 镜像
    doc = new_doc("Mirror")
    lp = doc.addObject("Part::Feature", "LPart")
    lp.Shape = Part.makeBox(30, 10, 10).cut(Part.makeCylinder(3, 10, V(25, 5, 0)))
    asm, L = _asm(doc, [("M", lp, (0, 20, 0))])
    yz = [o for o in asm.Origin.OutList if o.TypeId == "App::Plane" and "YZ" in (getattr(o, "Role", "") or o.Name)][0]
    _select_comp(asm, "M.")
    Gui.Selection.addSelection(yz)
    pump(0.5)
    _click("assembly", "WQ_MirrorComponent")
    mp = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQMirroredPart"][0]
    assert abs(mp.Shape.Volume - lp.Shape.Volume) < 1e-6
    hole = [f for f in mp.Shape.Faces if "Cylinder" in f.Surface.TypeId][0]
    c = hole.CenterOfMass                                                       # 孔轴：原来 (25, 25)
    assert abs(c.x + 25) < 1e-9 and abs(c.y - 25) < 1e-9
    assert any(o.TypeId == "App::Link" and o.LinkedObject is mp for o in asm.Group)

    # 替换
    doc = new_doc("Replace")
    base = _box(doc, "Base", 40, 40, 5)
    small = _box(doc, "Small", 10, 10, 10)
    tall = _box(doc, "Tall", 10, 10, 20)
    asm, L = _asm(doc, [("G", base, (0, 0, 0)), ("M", small, (5, 5, 30))])
    T._ground(asm, L["G"])
    from wenquest import mates

    top = T._face_at(base.Shape, V(0, 0, 1), 5)
    bot = T._face_at(small.Shape, V(0, 0, -1), 0)
    j = mates.new_joint(asm, "Distance", T._ref(asm, "G." + top), T._ref(asm, "M." + bot))
    j.Distance = 0
    doc.recompute()
    asm.solve()
    doc.recompute()
    bb = mates.face_world(asm, "M." + bot).BoundBox
    assert abs(bb.ZMin - 5) < 1e-6
    _select_comp(asm, "M.")
    Gui.Selection.addSelection(tall)
    pump(0.5)
    _click("assembly", "WQ_ReplaceComponent")
    assert L["M"].LinkedObject is tall
    from wenquest import asmtools

    bb = asmtools.global_shape(asm, L["M"]).BoundBox
    assert abs(bb.ZMin - 5) < 1e-6 and abs(bb.ZMax - 25) < 1e-6


# ---------------------------------------------------------------- 5.15
def _plate_body(doc, name):
    import PartDesign  # noqa: F401

    body = doc.addObject("PartDesign::Body", name)
    bx = body.newObject("PartDesign::AdditiveBox", name + "Box")
    bx.Length, bx.Width, bx.Height = 50, 50, 10
    doc.recompute()
    return body


def test_assembly_hole_and_cut_only_in_assembly():
    """两块 50 × 50 × 10 板叠起来，在 (25, 25) 打 Φ10 通孔 → 每块 24214.602、零件里仍 25000；传到零件 → 零件也
    24214.602；装配体切除 20 × 20 深 15 → 上板 −4000、下板 −2000。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import asmtools, pdfeature

    V = FreeCAD.Vector
    doc = new_doc("AsmFeat")
    p1, p2 = _plate_body(doc, "P1"), _plate_body(doc, "P2")
    asm, L = _asm(doc, [("L1", p1, (0, 0, 0)), ("L2", p2, (0, 0, 10))])
    top = T._face_at(p2.Shape, V(0, 0, 1), 10)
    keep = _ask(pdfeature, [10, 0])
    try:
        _select_comp(asm, "L2." + top, (25.0, 25.0, 20.0))
        _click("assembly", "WQ_AsmHole")
    finally:
        pdfeature.ASK["numbers"] = keep
    feat = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQAsmCut"][0]
    assert {t.Name for t in feat.Targets} == {"L1", "L2"}
    want = 25000 - math.pi * 25 * 10
    for r in feat.Results:
        assert abs(r.Shape.Volume - want) < 1e-6                                 # 24214.602
    assert abs(p1.Shape.Volume - 25000) < 1e-6 and abs(p2.Shape.Volume - 25000) < 1e-6   # 零件没变
    asmtools.propagate_to_parts(feat)
    assert abs(p1.Shape.Volume - want) < 1e-6 and abs(p2.Shape.Volume - want) < 1e-6

    doc = new_doc("AsmCut")
    p1, p2 = _plate_body(doc, "P1"), _plate_body(doc, "P2")
    asm, L = _asm(doc, [("L1", p1, (0, 0, 0)), ("L2", p2, (0, 0, 10))])
    sk = doc.addObject("Sketcher::SketchObject", "CutSketch")
    sk.Placement = FreeCAD.Placement(V(0, 0, 20), FreeCAD.Rotation())
    pts = [V(15, 15, 0), V(35, 15, 0), V(35, 35, 0), V(15, 35, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    pump(0.5)
    keep = _ask(pdfeature, [15])
    try:
        _click("assembly", "WQ_AsmCut")
    finally:
        pdfeature.ASK["numbers"] = keep
    feat = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQAsmCut"][0]
    vols = {r.Target.Name: r.Shape.Volume for r in feat.Results}
    assert abs(vols["L2"] - 21000) < 1e-6 and abs(vols["L1"] - 23000) < 1e-6


# ---------------------------------------------------------------- 5.12
def _part_file(dirpath, name, size):
    import FreeCAD

    d = FreeCAD.newDocument(name)
    for i in range(5):
        b = d.addObject("Part::Box", "B%d" % i)
        b.Length, b.Width, b.Height = size
    d.recompute()
    p = os.path.join(dirpath, name + ".FCStd")
    d.saveAs(p)
    return d, p


def test_large_assembly_light_selective_and_simplified(tmp_path):
    """零件文件各 5 个实体、装配体各用 1 个 → 打开装配体后 3 个零件文件都轻化、各只读进 1 个对象；还原后 5 个；
    选择性打开勾 1 个 → 1 个完整、2 个轻化且藏起来；简化成包围盒 → 体积 = 包围盒之和；板去掉 Φ5 孔 → 120000；关掉复原。"""
    import FreeCAD
    import Part

    from wenquest import bigasm, pdfeature

    V = FreeCAD.Vector
    d = str(tmp_path)
    sizes = {"PA": (10, 10, 10), "PB": (20, 10, 10), "PC": (30, 10, 10)}
    parts = {n: _part_file(d, n, s) for n, s in sizes.items()}
    a = FreeCAD.newDocument("BigAsm")
    asm_path = os.path.join(d, "BigAsm.FCStd")
    a.saveAs(asm_path)
    asm, L = _asm(a, [("L" + n, parts[n][0].B0, (40 * i, 0, 0)) for i, n in enumerate(sizes)])
    a.save()
    close_all()
    doc = FreeCAD.openDocument(asm_path)
    import FreeCADGui as Gui

    FreeCAD.setActiveDocument(doc.Name)
    Gui.setActiveDocument(doc.Name)  # 装配体在前面（命令区按它出页）
    pump(0.5)
    ext = bigasm.external_docs(doc)
    assert len(ext) == 3 and all(p for _d, p in ext) and bigasm.light_count(doc) == 3
    assert all(len(x.Objects) == 1 for x, _p in ext)
    assert sorted(bigasm.referenced_files(asm_path)) == sorted(p for _d, p in parts.values())
    pa = [x for x, _p in ext if x.Name == "PA"][0]
    bigasm.resolve(pa)
    assert len(pa.Objects) == 5 and bigasm.light_count(doc) == 2

    # 简化（同一个装配体）
    asm = [o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject"][0]
    links = [o for o in asm.Group if o.TypeId == "App::Link"]
    keep = _ask(pdfeature, [0, 6])
    try:
        import FreeCADGui as Gui

        Gui.Selection.clearSelection()
        for k in links:
            Gui.Selection.addSelection(doc.Name, asm.Name, k.Name + ".")
        pump(0.5)
        _click("assembly", "WQ_Simplify")
    finally:
        pdfeature.ASK["numbers"] = keep
    rep = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQSimplifiedRep"][0]
    assert abs(rep.Shape.Volume - sum(x * y * z for x, y, z in sizes.values())) < 1e-6
    assert rep.Visibility and not any(k.Visibility for k in links)
    bigasm.set_active(rep, False)
    assert all(k.Visibility for k in links) and not rep.Visibility
    plate = doc.addObject("Part::Feature", "HolePlate")
    s = Part.makeBox(100, 60, 20)
    for x, y in ((10, 10), (90, 10), (10, 50), (90, 50)):
        s = s.cut(Part.makeCylinder(2.5, 20, V(x, y, 0)))
    plate.Shape = s
    pk = asm.newObject("App::Link", "LPlate")
    pk.LinkedObject = plate
    doc.recompute()
    r2 = bigasm.simplify(asm, [pk], "RemoveHoles", 6)
    assert abs(r2.Shape.Volume - 120000) < 1e-6
    close_all()

    # 选择性打开（命令区）：只勾 PB
    holder = new_doc("Holder")
    holder.addObject("Assembly::AssemblyObject", "Assembly")
    holder.recompute()
    pump(0.5)
    keep_ask = dict(bigasm.ASK)
    bigasm.ASK["path"] = lambda: asm_path
    bigasm.ASK["files"] = lambda title, files: [f for f in files if os.path.basename(f) == "PB.FCStd"]
    try:
        _click("assembly", "WQ_SelectiveOpen")
    finally:
        bigasm.ASK.update(keep_ask)
    doc = FreeCAD.getDocument("BigAsm")
    st = {x.Name: p for x, p in bigasm.external_docs(doc)}
    assert st == {"PA": True, "PB": False, "PC": True}
    vis = {o.Name: o.Visibility for o in doc.Objects if o.TypeId == "App::Link" and o.Name in ("LPA", "LPB", "LPC")}
    assert vis == {"LPA": False, "LPB": True, "LPC": False}


# ---------------------------------------------------------------- 6.11
def test_hole_table_revision_table_and_cut_list(tmp_path, monkeypatch):
    """孔表：Φ10 (20, 15)、(80, 15)、(50, 45)，Φ6 (50, 15) → A1–A3、B1；修订 A → B → C → 修订表 3 行、标题栏 C；
    矩形框切割清单放到工程图上 → 表里 2 组、各 2 根。"""
    import FreeCAD
    import Part

    from wenquest import drawing, newdoc, pdm, pdmgui, profiles, weldment

    from test_pdm_gui import _box_doc, _vault
    from test_weldment_gui import RHS, _frame

    V = FreeCAD.Vector
    doc = new_doc("HoleTable")
    o = doc.addObject("Part::Feature", "Plate")
    s = Part.makeBox(100, 60, 20)
    for x, y, r in ((20, 15, 5), (80, 15, 5), (50, 45, 5), (50, 15, 3)):
        s = s.cut(Part.makeCylinder(r, 20, V(x, y, 0)))
    o.Shape = s
    doc.recompute()
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    grp = drawing.standard_3_view(page, [o])
    pump(0.5)
    top = [v for v in grp.Views if v.Type == "Top"][0]
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(top)
    pump(0.5)
    _click("annotate", "WQ_HoleTable")
    import json

    sym = [v for v in page.Views if "WQHoleTable" in v.PropertiesList][0]
    rows = [tuple(r) for r in json.loads(sym.WQHoleTable)["rows"]]
    assert rows == [("A1", 20, 15, 10), ("A2", 80, 15, 10), ("A3", 50, 45, 10), ("B1", 50, 15, 6)], rows

    # 修订表
    v = _vault(tmp_path)
    doc2 = _box_doc(v, "图/Bracket.FCStd", name="Bracket")
    _d, page2 = newdoc.new_drawing(doc=doc2)
    pump(0.3)
    drawing.standard_3_view(page2)
    doc2.save()
    pdmgui.add()
    for k, comment in enumerate(["首版", "加孔", "改材料"]):
        monkeypatch.setenv(pdm.USER_ENV, "甲")
        if k:
            pdmgui.transition("change", comment="")
        pdmgui.checkout()
        doc2.recompute()
        pdmgui.checkin(comment=comment)
        pdmgui.transition("submit", comment="")
        monkeypatch.setenv(pdm.USER_ENV, "乙")
        pdmgui.transition("approve", comment=comment)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(page2)
    pump(0.5)
    _click("annotate", "WQ_RevisionTable")
    rsym = [x for x in page2.Views if "WQRevisionTable" in x.PropertiesList][0]
    rrows = json.loads(rsym.WQRevisionTable)["rows"]
    assert [r[0] for r in rrows] == ["A", "B", "C"] and [r[1] for r in rrows] == ["首版", "加孔", "改材料"]
    assert all(r[3] == "乙" for r in rrows)
    assert page2.Template.EditableTexts["rev_mark"] == "C"

    # 切割清单表
    doc3 = new_doc("Frame")
    sk = _frame(doc3)
    weldment.structural_member(doc3, [(sk, [])], profiles.find(RHS), "Miter")
    _d, page3 = newdoc.new_drawing(doc=doc3)
    pump(0.5)
    _click("annotate", "WQ_CutListDrawing")
    sv = [x for x in page3.Views if x.TypeId == "TechDraw::DrawViewSpreadsheet"]
    assert len(sv) == 1 and sv[0].CellEnd == "H3"
    rows = weldment.cut_list_rows(sv[0].Source)
    assert [r[2] for r in rows[1:]] == ["1060.00", "660.00"] and [r[5] for r in rows[1:]] == ["2", "2"]


# ---------------------------------------------------------------- 6.12
def test_auto_drawing_views_dimensions_callout_title():
    """100 × 60 × 20 板 + 两个 Φ10 通孔：自动出图 → 4 个视图（前、俯、左、轴测），尺寸 100、60、20，孔的位置 25、30、50，孔标注 2× ⌀10 THRU，
    标题栏名称来自自定义属性。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import custprops, drawing

    V = FreeCAD.Vector
    doc = new_doc("Auto")
    o = doc.addObject("Part::Feature", "Plate")
    s = Part.makeBox(100, 60, 20)
    for x in (25, 75):
        s = s.cut(Part.makeCylinder(5, 20, V(x, 30, 0)))
    o.Shape = s
    doc.recompute()
    custprops.set_text(o, Description="底板")
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(o)
    pump(0.5)
    _click("features", "WQ_AutoDrawing")
    page = [p for p in doc.Objects if p.TypeId == "TechDraw::DrawPage"][0]
    grp = [v for v in page.Views if v.TypeId == "TechDraw::DrawProjGroup"][0]
    assert sorted(v.Type for v in grp.Views) == ["Front", "Left", "Top"]
    iso = [v for v in page.Views if v.TypeId == "TechDraw::DrawViewPart" and v.Name.startswith("Isometric")]
    assert len(iso) == 1 and (iso[0].Direction - FreeCAD.Vector(1, -1, 1)).Length < 1e-9
    # 四个视图都在图纸里（帮助第二版录屏时发现：轴测图放进第一角投影组会跑到图纸外面）
    W, H = float(page.Template.Width), float(page.Template.Height)
    for v in list(grp.Views) + iso:
        x = float(v.X) + (float(grp.X) if v in grp.Views else 0.0)
        y = float(v.Y) + (float(grp.Y) if v in grp.Views else 0.0)
        assert 0 < x < W and 0 < y < H, (v.Name, x, y)
    dims = [d for d in doc.Objects if d.TypeId == "TechDraw::DrawViewDimension"]
    vals = sorted(round(float(d.getRawValue()), 6) for d in dims if d.Type in ("DistanceX", "DistanceY"))
    assert vals == [20, 25, 30, 50, 60, 100], vals           # 第 34 轮起带孔的位置：从侧面 25、30，孔距 50
    hc = [d for d in dims if d.Type == "Diameter"]
    assert len(hc) == 1 and hc[0].FormatSpec.startswith("2× ⌀") and hc[0].FormatSpec.endswith(" THRU")
    assert abs(hc[0].getRawValue() - 10) < 1e-9
    assert page.Template.EditableTexts.get("title") == "底板"
    assert drawing.page_source(page) is o
