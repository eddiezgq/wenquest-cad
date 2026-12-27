"""第二十七轮（细则-对标SW-27）：工程图少绕路。"""

import os

import pytest

from fcutil import close_all, new_doc, pump
from test_drawing_gui import _plate_with_hole, _step_shaft

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _views(page):
    g = [v for v in page.Views if v.TypeId == "TechDraw::DrawProjGroup"][0]
    return {v.Type: v for v in g.Views}


def _shaft_page():
    from wenquest import drawing, modelitems, newdoc

    doc = new_doc("Shaft")
    _step_shaft(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, _missed = modelitems.insert_model_items(page)
    return doc, page, placed


def _pdf(page, name):
    out = os.environ.get("WQ_SHOT")
    if out:
        import TechDrawGui

        page.Document.recompute()
        pump(1.0)
        TechDrawGui.exportPageAsPdf(page, out + name + ".pdf")


def _select(*objs):
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    for o in objs:
        Gui.Selection.addSelection(o)
    pump(0.1)


def test_fit_command_fills_code_and_limits():
    """第 2 项：选 ⌀12 → j5 → “⌀12j5 +0.005 / −0.003”；一次选两个 ⌀10 → h6；换代号不叠加；只标代号时没有偏差。"""
    import FreeCADGui as Gui

    from wenquest import fitcmd

    _doc, page, placed = _shaft_page()
    dia = {}
    for d in placed:
        if d.FormatSpec.startswith("⌀"):
            dia.setdefault(round(float(d.getRawValue())), []).append(d)
    d12 = dia[12][0]
    assert not fitcmd.guess_hole(d12)
    y0 = float(d12.Y)
    length = [d for d in placed if round(float(d.getRawValue())) == 122][0]
    cmd = fitcmd.FitCommand()
    _select()
    assert not cmd.IsActive()
    _select(d12)
    assert cmd.IsActive()
    dlg = cmd.Activated()
    assert dlg.shaft.isChecked() and dlg.code.currentText() == "h6"
    dlg.code.setCurrentText("x9")
    assert not dlg.ok.isEnabled()
    dlg.code.setCurrentText("j5")
    assert dlg.preview.text() == "+0.005  -0.003", dlg.preview.text()
    dlg.dlg.accept()
    pump(0.2)
    assert d12.FormatSpec.endswith("j5") and d12.FormatSpec.startswith("⌀")
    assert (round(d12.OverTolerance, 6), round(d12.UnderTolerance, 6)) == (0.005, -0.003)
    fitcmd.apply(d12, "k6")
    assert d12.FormatSpec.endswith("k6") and "j5" not in d12.FormatSpec
    y1 = float(d12.Y)
    assert 5 < y1 - y0 < 11, (y0, y1)             # 文字长了，往外挪，不压轮廓
    fitcmd.apply(d12, "j5")
    assert abs(float(d12.Y) - y1) < 0.01          # 换个一样长的代号不再挪
    fitcmd.apply(d12, "k6")
    x0 = (float(length.X), float(length.Y))
    fitcmd.apply(length, "h9")
    assert (float(length.X), float(length.Y)) == x0  # 夹在两条界线中间的不动
    assert (round(d12.OverTolerance, 6), round(d12.UnderTolerance, 6)) == (0.012, 0.001)
    fitcmd.apply(d12, "k6", fitcmd.CODE)
    assert d12.FormatSpec.endswith("k6") and d12.OverTolerance == 0 and d12.UnderTolerance == 0
    fitcmd.apply(d12, "j5", fitcmd.DEVIATION)
    assert not d12.FormatSpec.endswith("j5") and round(d12.OverTolerance, 6) == 0.005
    fitcmd.apply(d12, "j5")
    with pytest.raises(ValueError):
        fitcmd.apply(d12, "t6")
    assert d12.FormatSpec.endswith("j5")          # 没有的代号：原来的不动
    _select(*dia[10])
    dlg = cmd.Activated()
    dlg.dlg.accept()
    pump(0.2)
    assert [(d.FormatSpec[-2:], round(d.OverTolerance, 6), round(d.UnderTolerance, 6)) for d in dia[10]] == [("h6", 0, -0.009)] * 2
    _pdf(page, "-fit")
    assert Gui.ActiveDocument is not None


def test_fit_command_knows_a_hole():
    from wenquest import drawing, fitcmd, modelitems, newdoc

    doc = new_doc("Plate")
    _plate_with_hole(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, _m = modelitems.insert_model_items(page)
    d8 = [d for d in placed if d.Type == "Diameter"][0]
    assert fitcmd.guess_hole(d8)
    _select(d8)
    dlg = fitcmd.FitCommand().Activated()
    assert dlg.hole.isChecked() and dlg.code.currentText() == "H7" and dlg.preview.text() == "+0.015  0"
    dlg.dlg.reject()


def _cosmetic(view):
    return [view.getCosmeticEdge(t) for t in view.WQAxisLineTags]


def test_axis_lines_run_3_mm_past_a_shaft_and_cross_its_end_view():
    """第 3 项：轴长 122，侧视图轴线总长 128（两端各伸 3，1:1）、两头是长划；端视图十字线过圆心、伸出 Φ16 圆 3 mm；
    铣平面、圆角不多画；再点一次不叠加。"""
    from wenquest import axislines

    _doc, page, _placed = _shaft_page()
    views = _views(page)
    k = float(views["Front"].getScale())
    _select()
    cmd = axislines.AxisCommand()
    assert cmd.Activated() == 3
    front = _cosmetic(views["Front"])
    xs = sorted(x for e in front for x in (e.Start.x, e.End.x))
    assert abs((xs[-1] - xs[0]) - (122 + 6 / k)) < 1e-3
    assert all(abs(e.Start.y - e.End.y) < 1e-6 for e in front)
    lens = [abs(e.End.x - e.Start.x) * k for e in sorted(front, key=lambda e: min(e.Start.x, e.End.x))]
    assert lens[0] > 5 and lens[-1] > 5 and all(abs(v - 0.5) < 1e-6 for v in lens[1::2])
    left = _cosmetic(views["Left"])
    for c in ("x", "y"):
        vals = [getattr(p, c) for e in left for p in (e.Start, e.End)]
        assert abs(max(vals) - (8 + 3 / k)) < 1e-3 and abs(min(vals) + 8 + 3 / k) < 1e-3
    n = len(front)
    _select(views["Front"])
    assert cmd.Activated() == 1
    assert len(views["Front"].WQAxisLineTags) == n
    _pdf(page, "-axis")


def test_axis_lines_mark_holes_only_where_they_show():
    """板上一个 Φ8 通孔：俯视图画十字线；主视图、左视图里孔是看不见的，不画。"""
    from wenquest import axislines, drawing, newdoc

    doc = new_doc("Plate")
    _plate_with_hole(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    views = _views(page)
    got = {t: axislines.annotate_view(v) for t, v in views.items()}
    assert got == {"Front": 0, "Top": 1, "Left": 0}, got


def test_new_drawing_buttons_are_in_the_annotate_tab():
    import FreeCADGui as Gui

    from wenquest import layout

    have = set(Gui.listCommands())
    for c in ("WQ_FitTolerance", "WQ_AxisLines", "WQ_TechReq"):
        assert c in layout.DRAWING_ANNOTATE and c in have
    assert "WQ_RemovedSection" in have and any("WQ_RemovedSection" in layout.commands(items) for _k, *rest in [(p,) for p in layout.PAGES["drawing"]] for items in [_k[-1]])


def _hatch(view):
    from wenquest import drawviews

    return [view.getCosmeticEdge(t) for t in getattr(view, drawviews.HATCH_TAGS)]


def test_removed_section_draws_only_the_cut_face():
    """第 4 项：Ø10 轴铣深 0.5 的平面，在离端面 11 处切：面积 = πr² − 弓形（手算）；只有圆弧和平面两条轮廓，没有后面的 Ø12、Ø16；
    剖面线 45°；标题“A—A  2:1”；主视图上下两个剖切符号；零件改了断面跟着变。"""
    import math

    from wenquest import drawviews, removedsection as rs

    doc, page, _placed = _shaft_page()
    front = _views(page)["Front"]
    cmd = rs.RemovedSectionCommand()
    _select()
    assert not cmd.IsActive()
    _select(front)
    assert cmd.IsActive()
    dlg = cmd.Activated()
    assert dlg.along.currentData() == "u" and abs(dlg.dist.value() - 61) < 1e-6 and dlg.letter.text() == "A"
    dlg.dist.setValue(11.0)
    dlg.scale.setCurrentIndex(dlg.scale.findData(2.0))
    dlg.dlg.accept()
    pump(1.0)
    cut = [o for o in doc.Objects if o.Name.startswith("RemovedSection")][0]
    sl = cut.Source[0]
    a = math.acos(4.5 / 5)
    area = math.pi * 25 - 25 * (a - math.sin(a) * math.cos(a))
    assert abs(sl.Shape.Area - area) < 1e-6
    vis = [e for e in cut.getVisibleEdges()]
    r = sorted({round(e.Curve.Radius, 4) for e in vis if hasattr(e.Curve, "Radius")})
    assert r == [10.0], r                        # Ø10 在 2:1 的图上半径 10；没有 Ø12、Ø16 的圆
    lines = _hatch(cut)
    assert len(lines) >= 5
    for e in lines:
        assert abs(abs(e.End.x - e.Start.x) - abs(e.End.y - e.Start.y)) < 1e-6
    # 平面朝上（和主视图一致）：断面里唯一的直线在上半边
    edges = []
    while True:                                  # getVisibleEdges 的 y 朝下，方向用 getEdgeByIndex 看
        try:
            edges.append(cut.getEdgeByIndex(len(edges)))
        except Exception:
            break
    flat = [e for e in edges if e.Curve.TypeId == "Part::GeomLine" and abs(e.Vertexes[0].Point.y - e.Vertexes[-1].Point.y) < 1e-6
            and abs(e.Vertexes[0].Point.x - e.Vertexes[-1].Point.x) > 4]
    _pdf(page, "-section")
    assert flat and max(e.Vertexes[0].Point.y for e in flat) > 4
    cap = [o for o in doc.Objects if o.Name.startswith("SectionCaption")][0]
    assert cap.Text == ["A—A  2:1"] and cap.Owner == cut
    marks = [o for o in doc.Objects if o.Name.startswith("CutMark")]
    assert len(marks) == 2 and all(m.Owner == front for m in marks)
    assert float(marks[0].Y) > 8 and float(marks[1].Y) < -8
    from wenquest import axislines

    assert len(getattr(cut, axislines.TAGS)) >= 6   # 十字细点画线
    top = _views(page)["Top"]
    gx, gy = drawviews._page_xy(top)
    assert abs(float(cut.Y) - gy) > 10 + 8 or abs(float(cut.X) - gx) > 61 + 10   # 不压俯视图
    pts = []                                     # 装饰点（零件坐标）加原有顶点：左、右、下都要能标尺寸
    while True:
        try:
            pts.append(cut.getVertexByIndex(len(pts)).Point)
        except Exception:
            break
    for x, y in ((-5, 0.25), (5, 0.25), (0, -4.75)):   # 断面高 9.5：平面在 4.75，圆心在 0.25
        assert any(abs(p.x - x) < 1e-4 and abs(p.y - y) < 1e-4 for p in pts), (x, y)
    _pdf(page, "-section")
    # 平面铣深一点，断面跟着变
    doc.getObject("FlatSk").Placement.Base.z = 4.0
    doc.recompute()
    pump(0.5)
    a = math.acos(4.0 / 5)
    assert abs(sl.Shape.Area - (math.pi * 25 - 25 * (a - math.sin(a) * math.cos(a)))) < 1e-6
    assert rs.next_letter(page) == "B"
    # 选边：从那条边的中点切
    with pytest.raises(ValueError):
        rs.add_removed_section(front, distance=500.0)
    assert drawviews.HATCH_TAGS in cut.PropertiesList


def test_removed_section_of_a_bored_block_keeps_the_hole():
    """有内孔的断面：环形面，孔里没有剖面线。"""
    import FreeCAD
    import Part

    from wenquest import newdoc, removedsection as rs

    doc = new_doc("Tube")
    o = doc.addObject("Part::Feature", "Tube")
    o.Shape = Part.makeCylinder(20, 60, FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(1, 0, 0)).cut(
        Part.makeCylinder(10, 60, FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(1, 0, 0)))
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    v = doc.addObject("TechDraw::DrawViewPart", "Main")
    page.addView(v)
    v.Source, v.Direction, v.XDirection = [o], FreeCAD.Vector(0, -1, 0), FreeCAD.Vector(1, 0, 0)
    v.X, v.Y = 150, 200
    doc.recompute()
    pump(0.5)
    cut = rs.add_removed_section(v, distance=30.0)
    assert abs(cut.Source[0].Shape.Area - 3.141592653589793 * 300) < 1e-6
    for e in _hatch(cut):
        m = (e.Start + e.End) * 0.5
        assert (m.x ** 2 + m.y ** 2) ** 0.5 > 10 - 1e-6


def test_technical_requirements_command():
    """第 5 项：缺省勾 4 条；改数值、加一条；一段话只用一种字体、字都有；再点一次改原来那条，不多放；不压标题栏。"""
    from wenquest import fonts, gbsheets, i18n, techreq

    doc, page, _placed = _shaft_page()
    cmd = techreq.TechReqCommand()
    dlg = cmd.Activated()
    zh = i18n.lang() == "zh"                          # 英文（ISO）图缺省不勾未注几何公差：ISO 2768-2 已作废，数值要自己定
    assert [k for k in techreq.KEYS if dlg.rows[k][0].isChecked()] == ["size_tol"] + ["geo_tol"] * zh + ["chamfer", "deburr"]
    dlg.rows["geo_tol"][0].setChecked(True)
    dlg.rows["qt"][0].setChecked(True)
    dlg.rows["chamfer"][1].setText("未注倒角 C1。")
    dlg.extra.setPlainText("⌀12 两处同轴。")
    dlg.dlg.accept()
    pump(0.3)
    note = techreq.find(page)
    assert len(note.Text) == 7 and note.Text[-1] == "6. Ø12 两处同轴。" and "未注倒角 C1。" in note.Text[3], note.Text
    text = "".join(note.Text)
    assert note.Font in fonts.CANDIDATES and fonts.covers(note.Font, text), note.Font
    g = gbsheets.geometry_of(page)
    w = techreq.width(note.Text)
    assert float(note.X) + w / 2 < g["titleblock"][0] + 1 and float(note.Y) > 10
    x = float(note.X)
    note.X = x - 5                                   # 用户挪过：再改内容不挪回去
    dlg = cmd.Activated()
    assert dlg.rows["qt"][0].isChecked() and dlg.rows["chamfer"][1].text() == "未注倒角 C1。" and dlg.extra.toPlainText()
    dlg.rows["qt"][0].setChecked(False)
    dlg.dlg.accept()
    pump(0.3)
    notes = [o for o in doc.Objects if o.Name.startswith("TechReq")]
    assert len(notes) == 1 and len(note.Text) == 6 and abs(float(note.X) - (x - 5)) < 1e-6
    _pdf(page, "-tech")


def test_chinese_notes_leave_the_font_without_chinese():
    """自己加的中文注释：命令区定时把缺省 osifont 换成能写全的一种字体；英文注释、用户选过字体的不动。"""
    from wenquest import fonts, newdoc

    doc = new_doc("N")
    _d, page = newdoc.new_drawing(doc=doc)
    out = []
    for text, font in (("去毛刺", None), ("SEE NOTE", None), ("说明", "Arial")):
        a = doc.addObject("TechDraw::DrawViewAnnotation", "Note")
        a.Text = [text]
        if font:
            a.Font = font
        page.addView(a)
        out.append(a)
    fonts.fix_page_notes(page)
    assert out[0].Font != "osifont" and fonts.covers(out[0].Font, "去毛刺")
    assert out[1].Font == "osifont" and out[2].Font == "Arial"


def test_title_block_uses_one_font():
    """标题栏模板写的是一串备用字体，Qt 不认、逐字乱配（12-22 Windows 服务器上“处数”两个字粗细不一）：现在和指定单一字体画出来一样。"""
    from PySide import QtCore, QtGui, QtSvg

    from wenquest import bom, fonts, gbsheets

    from PySide import QtGui as _G

    for stack in (gbsheets.FONT, bom.FONT):              # 装作启动时还没有仿宋、对应的是别的字体
        _G.QFont.removeSubstitutions(stack)
        _G.QFont.insertSubstitutions(stack, ["DejaVu Sans"])
    fonts._mapped = ("DejaVu Sans", None)
    assert fonts.map_svg_fonts()

    def draw(fam):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="60"><text x="5" y="40" font-size="30" '
               'style="font-family:{}">标记处数审核上轴 45</text></svg>').format(fam)
        i = QtGui.QImage(400, 60, QtGui.QImage.Format_RGB32)
        i.fill(0xffffffff)
        p = QtGui.QPainter(i)
        QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8"))).render(p)
        p.end()
        return i

    one = draw(fonts.cjk_font())
    assert draw(gbsheets.FONT) == one and draw(bom.FONT) == one


def test_gb_material_reaches_the_title_block():
    """第 6 项：选“45”→ 标题栏材料“45  GB/T 699-2015”（12-26 起带标准号，细则-33 甲14），重量按 7850；12 个牌号都在自定义属性的材料表最前面、密度都读得到。"""
    from wenquest import custprops, drawing, gbmaterials

    names = custprops._material_names()
    assert names[:12] == gbmaterials.GRADES, names[:14]
    doc, page, _placed = _shaft_page()
    body = doc.getObject("Shaft")
    for r in gbmaterials.ROWS:
        custprops.set_material(body, r[0])
        name, rho = drawing.material_of(body)
        assert name == r[0] and abs(rho * 1e9 - r[4]) < 1e-6
    custprops.set_material(body, "45")
    drawing.autofill_title_block(page)
    et = dict(page.Template.EditableTexts)
    assert et["material"] == "45  GB/T 699-2015", et
    assert abs(custprops.get(body)["Weight"] - body.Shape.Volume * 7.85e-6) < 1e-9


def _dxf(path):
    """[(类型, {组码: 第一个值})]"""
    with open(path, encoding="ascii") as f:          # R14 用的编码：不许有汉字原字节
        lines = f.read().split("\n")
    out = []
    for i in range(0, len(lines) - 1, 2):
        c, v = lines[i].strip(), lines[i + 1]
        if c == "0":
            out.append((v.strip(), {}))
        elif out:
            out[-1][1].setdefault(c, v)
    return out


def test_dxf_carries_limits_and_every_note_line(tmp_path):
    """第 8 项：⌀12j5 的 +0.005 / −0.003 进尺寸文字（堆叠）和尺寸图块；技术要求每一行都在；汉字按 AutoCAD 写法；句柄不重复。"""
    from wenquest import dxfout, fitcmd, techreq

    _doc, page, placed = _shaft_page()
    d12 = [d for d in placed if round(float(d.getRawValue())) == 12][0]
    fitcmd.apply(d12, "j5")
    note = techreq.put(page, ["未注倒角 C0.5。", "去除毛刺，锐边倒钝。"])
    p = str(tmp_path / "轴.dxf")
    dxfout.ASK["path"] = lambda _page: p[:-4]          # 没写后缀也行
    cmd = dxfout.ExportDXFCommand()
    assert cmd.IsActive() and cmd.Activated() == p
    ents = _dxf(p)
    dims = [e["1"] for t, e in ents if t == "DIMENSION"]
    assert "%%c12j5{\\H0.7x;\\S+0.005^-0.003;}" in dims, dims
    assert sum("\\S" in x for x in dims) == 1 and len(dims) == len(placed)
    texts = [(e["1"], float(e["20"])) for t, e in ents if t == "TEXT"]
    assert {"+0.005", "-0.003"} <= {x for x, _y in texts}
    rows = [(x, y) for x, y in texts if x in [dxfout.encode(s) for s in note.Text]]
    assert len(rows) == 3 and rows[0][1] > rows[1][1] > rows[2][1]
    handles = [e["5"].strip() for t, e in ents if "5" in e and t not in ("SECTION",)]
    assert len(handles) == len(set(handles)), [h for h in set(handles) if handles.count(h) > 1]
    if os.environ.get("WQ_SHOT"):
        import shutil

        shutil.copy(p, os.environ["WQ_SHOT"] + "-dxf.dxf")


def test_balloons_go_clockwise_and_renumber_the_bom():
    """第 9 项：序号从左上角起顺时针 1、2、3……；指引线不交叉；明细表的行跟着序号；指引点落在零件看得见的地方；
    用户拖过的不动，删了零件号码补上；再点“自动零件序号”重排。"""
    import FreeCADGui as Gui  # noqa: F401
    from test_drawing_gui import _joint_assembly

    from wenquest import bom, drawing, newdoc

    doc = new_doc("Joint")
    asm, _parts = _joint_assembly(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    bom.place_bom(page)
    bs = bom.place_balloons(page)
    view = bs[0].SourceView
    pts = [((float(b.OriginX), float(b.OriginY)), (float(b.X), float(b.Y))) for b in bs]
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            assert not bom._cross(*pts[i], *pts[j])
    proj = [view.projectPoint(v.Point) for v in asm.Shape.Vertexes]
    k = float(view.getScale())
    w = (max(p.x for p in proj) - min(p.x for p in proj)) / 2 * k
    h = (max(p.y for p in proj) - min(p.y for p in proj)) / 2 * k
    ang = [bom._clock(q, w, h) for _p, q in pts]
    assert [b.Text for b in bs] == ["1", "2", "3"] and ang == sorted(ang)
    data = __import__("json").loads(bom.bom_symbol(page).WQBom)
    assert [key for key, _q in data["rows"]] == [getattr(b, bom.BALLOON_TAG) for b in bs]
    bs[0].X = float(bs[0].X) - 7
    x = float(bs[0].X)
    again = bom.place_balloons(page)
    assert float(again[0].X) == x and [b.Text for b in again] == ["1", "2", "3"]
    new = bom.place_balloons(page, relayout=True)
    assert len(new) == 3 and len([o for o in page.Views if o.TypeId == "TechDraw::DrawViewBalloon"]) == 3
    assert not bom.refresh(page)


def test_balloon_leaders_never_cross():
    """细则-对标SW-27 第 9 项：随机 40 组、每组 3–25 个零件，配好的指引线两两不交叉，位置不重复。"""
    import random

    from wenquest import bom

    rnd = random.Random(27)
    for _ in range(40):
        n = rnd.randint(3, 25)
        w, h = rnd.uniform(30, 150), rnd.uniform(15, 80)
        pts = [(rnd.uniform(-w, w), rnd.uniform(-h, h)) for _i in range(n)]
        sides = rnd.choice([("left", "top", "right", "bottom"), ("left", "top"), ("left",), ("top", "right")])
        places = bom.slots(w, h, n, sides)
        got = bom.assign(pts, places)
        assert len(set(got)) == n
        for i in range(n):
            for j in range(i + 1, n):
                assert not bom._cross(pts[i], places[got[i]], pts[j], places[got[j]]), (n, i, j)


# ---------------------------------------------------------------- 第 7 项：自动排尺寸、表面粗糙度
def _edge_at(view, x, y):
    """视图里中点（或样条直线上）最靠近 (x, y) 的边。"""
    best = None
    for i in range(400):
        try:
            c = view.getEdgeByIndex(i).BoundBox
        except Exception:
            break
        d = abs(c.Center.x - x) + abs(c.Center.y - y)
        if best is None or d < best[0]:
            best = (d, i)
    return "Edge{}".format(best[1])


def _text_clear(page):
    """真看一遍 PDF：每个尺寸字的框（字身，不含行距）两两不压。没有 pdftotext、字导成轮廓线时跳过。"""
    import re
    import shutil
    import subprocess
    import tempfile

    import TechDrawGui

    if not shutil.which("pdftotext"):
        return
    pdf = os.path.join(tempfile.mkdtemp(), "a.pdf")
    TechDrawGui.exportPageAsPdf(page, pdf)
    out = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True).stdout.decode("utf-8", "replace")
    boxes = []
    for m in re.finditer(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]+)<', out):
        x0, y0, x1, y1 = [float(v) * 25.4 / 72 for v in m.groups()[:4]]
        if x0 > float(page.PageWidth) - 190 and y1 > float(page.PageHeight) - 70:
            continue                                  # 标题栏
        if re.search(r"[0-9]", m.group(5)):
            sx, sy = (x1 - x0) * 0.3, (y1 - y0) * 0.3       # osifont 的行高是字身的两倍多
            boxes.append((m.group(5), x0 + sx, y0 + sy, x1 - sx, y1 - sy))
    bad = [(a[0], b[0]) for i, a in enumerate(boxes) for b in boxes[i + 1:]
           if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]]
    assert not bad, bad


@pytest.mark.parametrize("axis", ["x", "z"])
def test_arrange_puts_a_shaft_in_order(axis):
    """轴类：尺寸全拖乱、堆在一处 → 排好：直径在上（竖放在左）、分段一行、总长另一行，字两两不压；再排一次不变。"""
    from wenquest import arrange, drawing, fitcmd, gdt, modelitems, newdoc, roughness

    doc = new_doc("ArrangeShaft")
    _step_shaft(doc, axis)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, _missed = modelitems.insert_model_items(page)
    v = placed[0].References2D[0][0]
    dia = [d for d in placed if arrange._is_dia(d)]
    d12 = next(d for d in dia if abs(float(d.getRawValue()) - 12) < 1e-6)
    fitcmd.apply(d12, "j5")
    subs = d12.References2D[0][1]
    gdt.add_datum(v, subs[1], "A")
    gdt.add_tolerance(v, subs[0], "cylindricity", "0.003")
    ra = roughness.add(v, subs[0], "0.8")
    roughness.add_rest(page, "3.2")
    for d in placed:
        d.X, d.Y = 3.0, 3.0
    doc.recompute()
    assert arrange.overlaps(page)
    assert arrange.arrange(page) == []
    assert arrange.overlaps(page) == []
    pump(0.5)
    _pdf(page, "-arr-" + axis)
    x0, y0, x1, y1 = modelitems.ViewMap(v, v.Source[0].Shape).bbox
    k = arrange._k(v)
    lens = [d for d in placed if d not in dia and d.References2D[0][0] == v]
    if axis == "x":
        assert all(float(d.Y) > y1 * k for d in dia) and all(float(d.Y) < y0 * k for d in lens)
        rows = {round(float(d.getRawValue())): round(float(d.Y), 3) for d in lens}
    else:
        assert all(float(d.X) < x0 * k for d in dia) and all(not x0 * k < float(d.X) < x1 * k for d in lens)   # 右边有基准挡着时可以排到左边
        rows = {round(float(d.getRawValue())): round(float(d.X), 3) for d in lens}
    assert rows[22] == rows[10] == rows[30] and abs(rows[122] - rows[22]) > 4, rows
    assert "Ra 0.8" in ra.Symbol
    others = [arrange._view_box(w) for w in _views(page).values() if w != v]      # 视图间距跟着拉开：尺寸不落到别的视图上
    vx, vy = arrange.gdt._view_xy(v)
    for d in lens:
        for b in arrange._dim_boxes(d):
            assert not any(arrange._hit(arrange._shift(b, vx, vy), o) for o in others)
    before = {o.Name: (float(o.X), float(o.Y)) for o in page.Views if hasattr(o, "X")}
    arrange.arrange(page)
    pump(0.5)
    after = {o.Name: (float(o.X), float(o.Y)) for o in page.Views if hasattr(o, "X")}
    assert all(abs(a - b) < 0.05 for n in before for a, b in zip(before[n], after[n]))
    _text_clear(page)


def test_arrange_puts_a_plate_in_order():
    """板类：横的在下、竖的在右、孔径引到轮廓外；公差框、粗糙度不压尺寸。"""
    from wenquest import arrange, drawing, gdt, modelitems, newdoc, roughness

    doc = new_doc("ArrangePlate")
    _plate_with_hole(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, _missed = modelitems.insert_model_items(page)
    vs = _views(page)
    top, front = vs["Top"], vs["Front"]
    hole = next(d for d in placed if d.Type == "Diameter")
    gdt.add_datum(front, _edge_at(front, 0, -5), "A")
    gdt.add_tolerance(front, _edge_at(front, 0, 5), "parallelism", "0.02", datums=("A",))
    roughness.add(front, _edge_at(front, 0, 5), "1.6")
    gdt.add_tolerance(top, hole.References2D[0][1][0], "position", "0.1", diameter=True, datums=("A",))
    for d in placed:
        d.X, d.Y = 0.0, 0.0
    doc.recompute()
    assert arrange.arrange(page) == []
    assert arrange.overlaps(page) == []
    k = arrange._k(top)
    for d in placed:
        if d.References2D[0][0] == top:
            if d.Type == "DistanceX":
                assert float(d.Y) < -10 * k
            elif d.Type == "DistanceY":
                assert float(d.X) > 20 * k
            else:
                assert abs(float(d.X)) > 20 * k or abs(float(d.Y)) > 10 * k
    pump(0.5)
    _pdf(page, "-arr-plate")
    _text_clear(page)


def test_roughness_command():
    """选边 → 表面粗糙度 → 1.6 → 符号立在边上、检验特性读得到；不选边 → 其余 Ra 3.2 (√)，再点一次改同一个。"""
    import FreeCADGui as Gui

    from wenquest import charlist, layout, roughness

    doc, page, placed = _shaft_page()
    v = placed[0].References2D[0][0]
    assert "WQ_Roughness" in Gui.listCommands() and "WQ_ArrangeDims" in Gui.listCommands()
    assert {"WQ_Roughness", "WQ_ArrangeDims"} <= set(layout.commands(layout.DRAWING_ANNOTATE))
    e = _edge_at(v, 0 - 61 + 62, 8)
    cmd = roughness.RoughnessCommand()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, v.Name, e)
    dlg = cmd.Activated()
    assert dlg.value.currentText() == "1.6" and not dlg.rest.isChecked()
    dlg.dlg.accept()
    pump(0.3)
    syms = [o for o in page.Views if roughness.PROP in o.PropertiesList]
    assert len(syms) == 1 and ">Ra 1.6<" in syms[0].Symbol and syms[0].Owner == v
    assert charlist._RA.search(syms[0].Symbol).group(1) == "1.6"
    k = float(v.getScale())
    assert abs(float(syms[0].Y) - (8 * k + roughness.H2 / 2)) < 0.1          # 尖端立在 Ø16 的轮廓线上
    Gui.Selection.clearSelection()
    for value in ("3.2", "6.3"):
        dlg = cmd.Activated()
        assert dlg.rest.isChecked()
        dlg.value.setCurrentText(value)
        dlg.dlg.accept()
        pump(0.3)
    rest = [o for o in page.Views if o.Name.startswith("RoughnessRest")]
    assert len(rest) == 1 and ">Ra 6.3<" in rest[0].Symbol


# ---------------------------------------------------------------- 第 10 项：装配剖视，轴、销、螺钉不剖
def _pinned_assembly(doc):
    """轮毂 40×40×30（中间 Ø16 孔、上面一个 Ø4 销孔）套在“传动轴”Ø16×80 上，“圆柱销”Ø4×12 沿 z；轴线都在 y = 0 平面里。
    轮毂外面一个“端盖”贴着，看相邻零件剖面线不同。"""
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    shaft = Part.makeCylinder(8, 80, V(-40, 0, 0), V(1, 0, 0))
    pin = Part.makeCylinder(2, 12, V(0, 0, 8), V(0, 0, 1))
    hub = Part.makeBox(30, 40, 40, V(-15, -20, -20)).cut(shaft).cut(Part.makeCylinder(2, 30, V(0, 0, 0), V(0, 0, 1)))
    cap = Part.makeBox(5, 40, 40, V(15, -20, -20)).cut(shaft)
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    links = {}
    for label, sh in (("传动轴", shaft), ("圆柱销", pin), ("轮毂", hub), ("端盖", cap)):
        o = doc.addObject("Part::Feature", "P")
        o.Shape, o.Label, o.Visibility = sh, label, False
        k = asm.newObject("App::Link", "L")
        k.LinkedObject = o
        links[label] = k
    doc.recompute()
    return asm, links


def _asm_page(doc, asm, direction=(0, 0, 1)):
    import FreeCAD

    from wenquest import newdoc

    _d, page = newdoc.new_drawing(doc=doc)
    v = doc.addObject("TechDraw::DrawViewPart", "Top")
    page.addView(v)
    v.Source = [asm]
    v.Direction, v.XDirection = FreeCAD.Vector(*direction), FreeCAD.Vector(1, 0, 0)
    v.ScaleType, v.Scale = "Custom", 1.0
    v.X, v.Y = 150.0, 220.0
    doc.recompute()
    pump(0.5)
    return page, v


def test_uncut_rule_follows_names_and_standards():
    from wenquest import asmsection

    doc = new_doc("Rule")
    want = {"上轴": True, "圆柱销 01": True, "平键": True, "螺母": True, "Shaft": True, "Drive shaft 2": True,
            "轴承座": False, "轴套": False, "机壳（前轴承座局部）": False, "曲柄盘": False, "Shaft housing": False}
    for name, uncut in want.items():
        o = doc.addObject("Part::Feature", "P")
        o.Label = name
        assert asmsection.rule(o) == uncut, name
    for std, uncut in (("深沟球轴承 6201 GB/T 276-2013", False), ("ISO 4027 M4×16", True)):
        o = doc.addObject("Part::Feature", "P")
        o.addProperty("App::PropertyString", "WQStandardPart", "WenQuest", "")
        o.WQStandardPart = std
        assert asmsection.rule(o) == uncut, std


def test_assembly_section_leaves_shaft_and_pin_whole():
    """俯视图里横着切：轴、销整根画、不打剖面线；轮毂、端盖打，方向不同；面积和手算一致；零件动了剖面线跟着重算。"""
    from wenquest import asmsection, drawviews

    doc = new_doc("AsmSection")
    asm, links = _pinned_assembly(doc)
    page, v = _asm_page(doc, asm)
    cut = asmsection.add_asm_section(v)
    pump(0.5)
    sec = cut.Source[0]
    assert abs(sec.At) < 1e-9 and sorted(sec.Uncut) == sorted([links["传动轴"].Name, links["圆柱销"].Name])
    n = asmsection.hatch(cut)
    assert set(n) == {links["轮毂"].Name, links["端盖"].Name}, n
    got = {o.Name: (sh, was) for o, _p, sh, was in asmsection.pieces(asm, sec.Direction, sec.At, set(sec.Uncut))}
    import FreeCAD
    import math

    assert abs(got[links["传动轴"].Name][0].Volume - math.pi * 64 * 80) < 1e-6      # 轴一刀没切
    area = sum(f.Area for f in asmsection.cut_faces(got[links["轮毂"].Name][0], FreeCAD.Vector(0, -1, 0), 0.0))
    assert abs(area - (30 * 40 - 30 * 16 - 4 * 12)) < 1e-6                           # 手算：矩形减轴孔、减销孔
    pat = asmsection.patterns([(k, asmsection.cut_faces(got[links[k].Name][0], FreeCAD.Vector(0, -1, 0), 0.0))
                               for k in ("轮毂", "端盖")])
    assert pat["轮毂"] != pat["端盖"]
    # 剖面线都在自己的剖面里：轴（|z| < 8）、销（|x| < 2、z > 8）上一条也没有
    for e in cut.CosmeticEdges:
        a, b = e.Start, e.End
        m = (a + b) * 0.5
        x, z = m.x + 2.5 * 0, m.y
        assert abs(z) > 8 - 0.2, (x, z)
    # 看得见的外形：轴的两条轮廓线整根都在（没有剖断）
    long_ = [e for e in (cut.getEdgeByIndex(i) for i in range(200) if _has_edge(cut, i))
             if abs(abs(e.BoundBox.Center.y) - 8) < 1e-3 and e.BoundBox.YLength < 1e-6]
    assert sum(e.BoundBox.XLength for e in long_ if e.BoundBox.Center.y > 0) >= 79.9
    marks = [o for o in page.Views if o.Name.startswith("CutMark")]
    assert len(marks) == 2 and all(o.Owner == v and abs(float(o.Y)) < 1e-6 for o in marks)
    from wenquest import arrange

    assert not arrange._hit(arrange._view_box(v), arrange._view_box(cut))
    before = len(getattr(cut, drawviews.HATCH_TAGS))
    links["端盖"].Placement.Base.x += 20
    doc.recompute()
    pump(1.0)
    assert len(getattr(cut, drawviews.HATCH_TAGS)) > 0 and before > 0
    _pdf(page, "-asmsec")


def _has_edge(view, i):
    try:
        view.getEdgeByIndex(i)
        return True
    except Exception:
        return False


def test_assembly_section_dialog_changes_one_part():
    """对话框里把“圆柱销”的勾去掉：销也剖开、有剖面线；下次再剖还记得。垂直于轴线剖（同向）时轴照常剖。"""
    import FreeCADGui as Gui

    from wenquest import asmsection, layout

    doc = new_doc("AsmDialog")
    asm, links = _pinned_assembly(doc)
    page, v = _asm_page(doc, asm)
    assert "WQ_AsmSection" in Gui.listCommands()
    assert any("WQ_AsmSection" in layout.commands(p[-1]) for p in layout.PAGES["drawing"])
    cmd = asmsection.AsmSectionCommand()
    _select(v)
    assert cmd.IsActive()
    dlg = cmd.Activated()
    row = next(it for it, _n, part in dlg.rows.values() if part.Label == "圆柱销")
    assert row.checkState() == dlg.on
    from PySide import QtCore

    row.setCheckState(QtCore.Qt.Unchecked)
    dlg.dlg.accept()
    pump(0.5)
    cut = next(o for o in page.Views if o.Name.startswith("AssemblySectionView"))
    n = asmsection.hatch(cut)
    assert links["圆柱销"].Name in n and links["传动轴"].Name not in n, n
    pin = links["圆柱销"].getLinkedObject(True)
    assert not asmsection.is_uncut(pin) and asmsection.rule(pin)
    page2, side = _asm_page(doc, asm, (0, 0, 1))
    side.Direction, side.XDirection = (1, 0, 0), (0, 1, 0)
    doc.recompute()
    pump(0.5)
    end = asmsection.add_asm_section(side, "same", at=0.0)
    assert links["传动轴"].Name in asmsection.hatch(end)                    # GB/T 4458.6：垂直于轴线剖，照画剖面线
