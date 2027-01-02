"""第二十九轮（细则-对标SW-29）：从界面走平缝机时改掉的甲类卡点，各留一条小测试。"""

import json
import os

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _box_drawing(w=60, h=40, t=8, name="Box"):
    """一块板 + 国标 A3 图纸 + 一个俯视图。"""
    import FreeCAD
    import Part

    from wenquest import cosmetic, newdoc

    doc = new_doc(name)
    o = doc.addObject("Part::Feature", "Plate")
    o.Shape = Part.makeBox(w, h, t)
    doc.recompute()
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    v = doc.addObject("TechDraw::DrawViewPart", "View")
    page.addView(v)
    v.Source = [o]
    v.Direction = FreeCAD.Vector(0, 0, 1)
    v.XDirection = FreeCAD.Vector(1, 0, 0)
    v.X, v.Y = 150, 180
    doc.recompute()
    assert cosmetic._geometry_ready(v)
    return doc, page, v


def _edges(v):
    out, i = {}, 0
    while True:
        try:
            e = v.getEdgeByIndex(i)
        except Exception:
            return out
        if e is None:
            return out
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        out["Edge%d" % i] = (a, b)
        i += 1


def test_smart_distance_between_two_edges_joins_the_rows():
    """智能尺寸选两条边标的“距离”：自动排尺寸原来会崩；正好水平 / 竖直的并进行列，也不当成直径。"""
    from wenquest import arrange

    doc, page, v = _box_drawing()
    es = _edges(v)
    upright = [n for n, (a, b) in es.items() if abs(a.x - b.x) < 1e-6]
    flat = [n for n, (a, b) in es.items() if abs(a.y - b.y) < 1e-6]
    assert len(upright) == len(flat) == 2
    ds = []
    for subs in (upright, flat):
        d = doc.addObject("TechDraw::DrawViewDimension", "Dimension")
        d.Type = "Distance"
        d.References2D = [(v, tuple(subs))]
        page.addView(d)
        ds.append(d)
    doc.recompute()
    pump(0.5)
    assert arrange.arrange(page) == [] and arrange.overlaps(page) == []
    assert [(d.Type, round(float(d.getRawValue()), 6)) for d in ds] == [("DistanceX", 60.0), ("DistanceY", 40.0)]
    assert not any(arrange._is_dia(d) for d in ds)


def test_common_datum_fits_in_the_dialog():
    from wenquest import gdt

    dlg = gdt.GeomToleranceDialog()
    dlg.datums[0].setText("A-B")
    assert dlg.datums[0].text() == "A-B"


def test_earlier_sheets_count_the_new_one():
    from wenquest import newdoc

    doc, page, _v = _box_drawing()
    assert page.Template.EditableTexts["sheet_count"] == "1"
    _d, second = newdoc.new_drawing(doc=doc)
    assert [p.Template.EditableTexts[k] for p in (page, second) for k in ("sheet_count", "sheet_number")] == ["2", "1", "2", "2"]


def test_force_box_reads_newtons_on_the_simulation_page():
    """问渠缺省单位制里“力”没有单位，填 424.17 按 mN 算；仿真页换成 N、MPa，离开换回来，图纸偏差仍写 mm。"""
    import FreeCAD

    from wenquest import defaults, femunits

    P = FreeCAD.ParamGet(defaults.UNITS)
    U = FreeCAD.Units
    was, now = P.GetInt("UserSchema", 0), U.getSchema()
    text = lambda: U.Quantity("424.17 N").UserString
    small = lambda: U.Quantity("0.005 mm").UserString
    try:
        P.SetInt("UserSchema", femunits.SMALL)
        U.setSchema(femunits.SMALL)
        assert "N" not in text() and "mm" in small()
        femunits.page_changed("part", "simulation")
        assert U.getSchema() == femunits.STANDARD and text().endswith("N") and text().startswith("424.17")
        assert U.Quantity("210 GPa").UserString.endswith("Pa")
        femunits.page_changed("part", "features")
        assert U.getSchema() == femunits.SMALL and "mm" in small()
        # 用户自己挑了别的单位制：不动
        P.SetInt("UserSchema", 2)
        U.setSchema(2)
        femunits.page_changed("part", "simulation")
        assert U.getSchema() == 2
    finally:
        femunits.page_changed("part", "features")
        P.SetInt("UserSchema", was)
        U.setSchema(now)


def _assembly(doc):
    """盒子里藏一个滚子，外面再露一个同样的滚子。"""
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    out = []
    for n, sh, at in (("Case", Part.makeBox(150, 60, 60), [V(0, 0, 0)]),
                      ("Roller", Part.makeCylinder(10, 20, V(0, 0, 0), V(1, 0, 0)), [V(40, 30, 30), V(180, 30, 30)])):
        o = doc.addObject("Part::Feature", n)
        o.Shape = sh
        o.Visibility = False
        for p in at:
            k = asm.newObject("App::Link", n + "Link")
            k.LinkedObject = o
            k.Placement.Base = p
            out.append(k)
    out[0].Label = "Case"
    doc.recompute()
    return asm


def test_balloon_points_at_the_roller_you_can_see_and_the_table_clears_the_view():
    """同一种零件有藏着的有露着的：序号指露着的；明细表盖住视图时视图往上让开，用户排过的不动。"""
    import FreeCAD

    from wenquest import arrange, bom, cosmetic, newdoc

    doc = new_doc("Rollers")
    asm = _assembly(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    v = doc.addObject("TechDraw::DrawViewPart", "View")
    page.addView(v)
    v.Source = [asm]
    v.Direction = FreeCAD.Vector(0, -1, 0)
    v.XDirection = FreeCAD.Vector(1, 0, 0)
    v.X, v.Y = 260, 90                                       # 正好压在明细表上
    doc.recompute()
    assert cosmetic._geometry_ready(v)
    sym, _rows = bom.place_bom(page, asm)
    assert bom.clear_view(page, asm) is True
    pump(0.5)
    table = [b for o, b in arrange.text_boxes(page) if o == sym][0]
    assert not any(arrange._through(s, table) for s in bom._ink(v))
    top = max(p[1] for s in bom._ink(v) for p in s)
    assert top <= float(page.PageHeight) - 15.0
    y = float(v.Y)
    assert bom.clear_view(page, asm) is None and float(v.Y) == y
    balloons = {b.Text: b for b in bom.place_balloons(page, asm, v)}
    rows = bom.rows_of(asm, bom.saved_order(page))
    roller = next(r for r in rows if r["qty"] == 2)
    b = balloons[str(roller["no"])]
    q = v.projectPoint(FreeCAD.Vector(190, 20, 30))
    c = v.projectPoint(asm.Shape.BoundBox.Center)
    assert abs(float(b.OriginX) - (q.x - c.x)) < 11, (float(b.OriginX), q.x - c.x)


def test_gb_counterbore_tables_are_there_before_any_file_opens(tmp_path):
    """新电脑第一次运行就打开带国标沉孔的零件：表已经放好，重算后沉孔还在；随带的表和现算的一样。"""
    from wenquest import holes

    shipped = {f: open(os.path.join(holes.SHIPPED, f), encoding="utf-8").read() for f in os.listdir(holes.SHIPPED)}
    assert shipped == {f: json.dumps(js, ensure_ascii=False, indent=1) for f, js in holes.all_json()}
    d = holes.user_dir()
    assert set(shipped) <= set(os.listdir(d))                 # 启动时就放好了（不等 1.5 秒的定时器）
    gone = os.path.join(d, sorted(shipped)[0])
    os.remove(gone)
    assert holes.seed() == [gone] and holes.seed() == []


def test_machining_page_shows_only_with_the_cam_commands_and_has_icons():
    """“加工”页：带了问渠CAM 才有；每个按钮、每个下拉都有图标。"""
    import FreeCADGui as Gui

    from wenquest import layout, machining, ribbon

    new_doc("Mach")
    have = machining.register()
    r = ribbon.ribbon()
    r.build("part")
    assert ("machining" in r.pages) == have == (Gui.Command.get("FAP_CamJob") is not None)
    for it in layout.MACHINING:
        name = it[3] if isinstance(it, tuple) else ribbon.ICON_FROM.get(it) if it != "|" else None
        if name:
            assert not ribbon.borrowed_icon(name).isNull(), name
    assert all(isinstance(it, tuple) or it == "|" or it in ribbon.ICON_FROM for it in layout.MACHINING)
    if have:                                              # 登记的工序和页上的一样多，新加的工序不会漏
        from freecad_addon.gui import cam_tree_panels as CP

        on_page = layout.commands(layout.MACHINING)
        assert not [c for c in list(CP.ADD_OPS) if c not in on_page]
        # 其余登记的命令也要点得到：五轴工序、锐边去毛刺原来漏了（0.23.0 验收，细则-功能区补漏）；下面几个在树上右键
        menu = [c for c in CP.COMMANDS if c.startswith("FAP_CamOp_")] + ["FAP_CamOpCopy", "FAP_CamOpHide", "FAP_CamNewOp"]
        assert not [c for c in CP.COMMANDS if c not in on_page and c not in menu]
        later = {"FAP_CamFive_deburr5", "FAP_CamPlaneSetups"}    # 比安装包里的 AI 工作台新（freecad-ai-parts #1556、#1558）；没登记时下拉里不显示
        assert not [c for c in on_page if c.startswith("FAP_") and c not in later and Gui.Command.get(c) is None]
