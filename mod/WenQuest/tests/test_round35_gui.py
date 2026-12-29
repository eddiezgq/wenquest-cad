"""第 35 轮（细则-对标SW-35）：自动出图按零件类型选视图（盘类剖视 + 圆视图，带台阶孔的板剖左视图），引线少交叉，长名称不出格。"""
import math
import os

import pytest

from fcutil import close_all, new_doc, pump
from test_round34_gui import _add, _cyl, _disc, _fresh, _look, _plate  # noqa: F401

pytestmark = pytest.mark.gui
SHOTS = os.environ.get("WQ_UI_SHOTS", "")


def _pdf(page, name):
    if SHOTS:
        import TechDrawGui

        TechDrawGui.exportPageAsPdf(page, os.path.join(SHOTS, name + ".pdf"))


def _seat():
    """J3 安装座的形状：Ø156 × 10 底盘、Ø122 高 8 凸圈，内孔 Ø108 / Ø84，6 × Ø6.6（Ø140）、8 × Ø4.2（Ø96）"""
    s = _cyl(78, 10).fuse(_cyl(61, 18)).cut(_cyl(42, 18)).cut(_cyl(54, 8, z=10))
    for n, r, d in ((6, 70, 6.6), (8, 48, 4.2)):
        for i in range(n):
            a = 2 * math.pi * i / n + math.pi / 2
            s = s.cut(_cyl(d / 2, 18, r * math.cos(a), r * math.sin(a)))
    return s.removeSplitter()


def _vals(page, view=None):
    return sorted(round(abs(float(d.getRawValue())), 3) for d in page.Views
                  if d.TypeId == "TechDraw::DrawViewDimension" and (view is None or d.References2D[0][0] == view))


def _clean(page, most):
    from wenquest import arrange

    c = arrange.crossings(page)
    assert arrange.overlaps(page) == [] and arrange.struck(page) == [], (arrange.overlaps(page), arrange.struck(page))
    assert len(c) <= most, c


@pytest.mark.parametrize("axis", ["x", "y", "z"])
def test_disc_gets_a_section_and_a_round_view_facing_the_axis(axis):
    """盘的轴线朝 X、Y、Z：圆视图都正对轴线，剖切面过轴线，直径和两段厚度都标在 A—A 上"""
    import FreeCAD

    from wenquest import drawtables

    V = FreeCAD.Vector
    doc = new_doc("Seat")
    s = _seat()
    if axis != "z":
        s.Placement = FreeCAD.Placement(V(5, 7, 9), FreeCAD.Rotation(V(0, 0, 1), V(1, 0, 0) if axis == "x" else V(0, 1, 0)))
    page, views, _d = drawtables.auto_drawing(_add(doc, s, "Seat"))
    v, sec = views["Round"], views["Section"]
    ax = {"x": V(1, 0, 0), "y": V(0, 1, 0), "z": V(0, 0, 1)}[axis]
    assert V(v.Direction).dot(ax) == pytest.approx(1)                            # 从凸圈那一头看
    assert abs(V(sec.SectionNormal).dot(ax)) < 1e-9 and sec.BaseView == v
    assert _vals(page, sec) == [8, 10, 84, 108, 122, 156] and _vals(page, v) == [4.2, 6.6, 96, 140], (_vals(page, sec), _vals(page, v))
    assert any(o.TypeId == "TechDraw::DrawViewAnnotation" and list(o.Text) == ["A—A"] for o in page.Views)
    _pdf(page, "w35_disc_" + axis)
    _clean(page, 2)


def test_seat_tolerances_all_have_a_place():
    """安装座形状自动出图 → 自动标公差：没有“图上没有、标不了的”；交叉 ≤ 2（第 34 轮是 8）"""
    import walkui as U
    from wenquest import autotolcmd, drawtables

    doc = new_doc("Seat2")
    page, _v, _d = drawtables.auto_drawing(_add(doc, _seat(), "Seat"))
    U.LOG.part("35 座")
    dlg = autotolcmd.ask(page)
    assert not dlg.foot.isVisible(), dlg.foot.text()
    U.ok(dlg.dlg)
    pump(1.0)
    _dims, geo, let, ra = _look(page)
    assert [g[0] for g in geo][:2] == ["flatness", "parallelism"] and let == ["A", "B"] and ra == ["3.2", "3.2", "6.3"]
    _pdf(page, "w35_seat")
    _clean(page, 2)


def test_hole_note_has_one_leader_and_carries_the_position_frame(tmp_path):
    """孔标注：从孔边一根引线，字平写在横线上；位置度框挂在横线下面，不再另拉一根线"""
    import json

    from wenquest import arrange, autotolcmd, drawtables

    doc = new_doc("Note")
    page, _v, _d = drawtables.auto_drawing(_add(doc, _disc(), "Hub"))
    autotolcmd.fill(page)
    d = next(q for q in page.Views if q.TypeId == "TechDraw::DrawViewDimension" and "THRU" in q.FormatSpec)
    assert str(d.ViewObject.RenderingExtent) == "Confined" and str(d.ViewObject.StandardAndStyle) == "ISO Referencing"
    f = next(q for q in page.Views if "WQGeomTol" in q.PropertiesList and json.loads(q.WQGeomTol)["data"][0] == "position")
    tag = json.loads(f.WQGeomTol)
    assert "lead" not in tag["frame"] and tag["edge"] == d.References2D[0][1][0]
    assert not [1 for o, _k, _s in arrange.lines_of(page) if o == f]
    assert 0 < arrange._line_at(d) - float(f.Y) < 8
    _clean(page, 1)
    from test_round27_gui import _dxf
    from wenquest import dxfout

    p = str(tmp_path / "hub.dxf")                          # 单边引线导出 DXF：尺寸一个不少，字还在
    dxfout.ASK["path"] = lambda _page: p
    dxfout.ExportDXFCommand().Activated()
    said = [e["1"] for t, e in _dxf(p) if t == "DIMENSION"]
    assert len(said) == len(_vals(page)) and any("THRU" in x and "6.6" in x for x in said), said
    assert not [x for x in said if x.count("%%p") > 1], said       # “12±0.1±0.1”
    lines = [e for t, e in _dxf(p) if t == "LINE" and e.get("8", "").strip() == d.Name]
    assert len(lines) == 2 and all(math.hypot(float(e["10"]) - float(e["11"]), float(e["20"]) - float(e["21"])) > 3 for e in lines), lines      # 引线、横线都在
    t12 = next(q for q in page.Views if q.TypeId == "TechDraw::DrawViewDimension" and q.Type == "DistanceX")
    ys = [float(e["20"]) for t, e in _dxf(p) if t == "LINE" and e.get("8", "").strip() == t12.Name and abs(float(e["20"]) - float(e["21"])) < 1e-6]
    assert len(ys) == 1 and ys[0] == pytest.approx(arrange._line_at(t12) + arrange.gdt._view_xy(t12.References2D[0][0])[1], abs=0.01)      # 尺寸线在字下面
    if SHOTS:
        import shutil

        shutil.copy(p, os.path.join(SHOTS, "w35_hub.dxf"))


def test_plate_with_steps_gets_a_section_and_through_holes_do_not():
    """中间有台阶孔的板：左视图换成剖过它的 A—A，两个直径和深度都在上面；只有通孔的板还是三视图；沉孔的板剖过沉孔"""
    import Part

    from wenquest import drawtables

    doc = new_doc("Step")
    s = Part.makeBox(100, 60, 20).cut(_cyl(10, 20, 40, 30)).cut(_cyl(16, 8, 40, 30, 12))
    page, views, _d = drawtables.auto_drawing(_add(doc, s, "Step"))
    sec = views["Section"]
    assert "Left" not in views and abs(sec.SectionOrigin.x - 40) < 1e-6 and _vals(page, sec) == [8, 20, 32], _vals(page, sec)
    assert _vals(page).count(32) == 1 and _vals(page).count(20) == 2              # 直径不在俯视图里再标一遍（另一个 20 是板厚）
    _pdf(page, "w35_step")
    _clean(page, 2)
    _p, views, _d = drawtables.auto_drawing(_add(doc, Part.makeBox(100, 60, 20).cut(_cyl(10, 20, 40, 30)), "Plain"))
    assert "Section" not in views and "Left" in views
    _p, views, _d = drawtables.auto_drawing(_add(doc, _plate(), "Cbore"))
    assert "Section" in views and abs(views["Section"].SectionOrigin.x - 10) < 1e-6


def test_crossings_are_counted():
    """数交叉的检查自己是对的：两条尺寸线摆成十字算一处，尺寸界线相交不算"""
    from wenquest import arrange, drawtables

    doc = new_doc("Cross")
    page, _v, _d = drawtables.auto_drawing(_add(doc, _seat(), "Seat"))
    ds = [q for q in page.Views if q.TypeId == "TechDraw::DrawViewDimension" and q.Type == "Diameter" and "THRU" not in q.FormatSpec]
    assert len(ds) == 2
    for d, x in zip(ds, (1, -1)):
        d.ViewObject.RenderingExtent, d.ViewObject.StandardAndStyle = "Normal", "ISO Oriented"
        d.X, d.Y = 90 * x, 90
    doc.recompute()
    assert {ds[0].Name, ds[1].Name} in [set(q) for q in arrange.crossings(page)]


def test_dimension_starts_from_the_near_corner():
    """尺寸界线从离尺寸线近的角点引出，数值不变"""
    import Part

    from wenquest import arrange, drawtables

    doc = new_doc("Near")
    s = Part.makeBox(100, 60, 20).cut(Part.makeBox(30, 60, 10, _v(0, 0, 10)))
    page, views, _d = drawtables.auto_drawing(_add(doc, s, "Ell"))
    d = next(q for q in page.Views if q.TypeId == "TechDraw::DrawViewDimension" and q.Type == "DistanceY" and q.References2D[0][0] == views["Front"])
    assert abs(abs(float(d.getRawValue())) - 20) < 1e-6
    side = 1 if float(d.X) > 0 else -1
    k = arrange._k(views["Front"])
    assert all(p[0] * side > 49 * k for p in arrange._dim_points(d)) or side < 0, (float(d.X), arrange._dim_points(d))
    _clean(page, 0)


def _v(*a):
    import FreeCAD

    return FreeCAD.Vector(*a)


def test_long_title_stays_in_its_cell(tmp_path):
    """标题栏的名称太长：缩小字；存盘重开还在；改短了恢复原来的字高"""
    import re

    import FreeCAD
    from wenquest import custprops, drawing, drawtables

    size = lambda p: float(re.search(drawing._TITLE, open(p.Template.PageResult, encoding="utf-8").read()).group(2))
    doc = new_doc("Title")
    o = _add(doc, _plate(), "Plate")
    custprops.set_text(o, Description="三轴关节模组输出端薄壁交叉滚子轴承安装座与法兰过渡板")
    page, _v2, _d = drawtables.auto_drawing(o)
    small = size(page)
    assert drawing.TITLE_MIN <= small < 4
    assert page.Template.EditableTexts["title"].startswith("三轴关节")
    f = str(tmp_path / "t.FCStd")
    doc.saveAs(f)
    close_all()
    doc = FreeCAD.openDocument(f)
    page = next(q for q in doc.Objects if q.TypeId == "TechDraw::DrawPage")
    assert size(page) == small
    custprops.set_text(doc.getObject("Plate"), Description="板")
    doc.recompute()
    drawing.autofill_title_block(page)
    assert page.Template.EditableTexts["title"] == "板" and size(page) >= 4


def test_background_work_is_finished_before_the_next_recompute():
    """自动出图连跑几次崩一次：FreeCAD 在后台找面时又重算同一个视图。settle 以后：消隐线到位、后台空闲，不用等事件循环"""
    from PySide6 import QtCore
    from wenquest import drawviews, newdoc, partdraw

    doc = new_doc("Settle")
    o = _add(doc, _plate(), "Plate")
    _d, page = newdoc.new_drawing(doc=doc)
    v = partdraw.plain_view(page, o, _v(0, 0, 1), _v(1, 0, 0), 200, 150, 1.0)
    pool = QtCore.QThreadPool.globalInstance()
    doc.recompute()
    drawviews.settle()
    assert len(v.getVisibleEdges()) > 8 and pool.activeThreadCount() == 0
    drawviews.watch()                                      # 挂上以后，重算、关文件前自己会等
    for i in range(5):
        v.Scale = 1.0 + 0.1 * i
        v.makeCosmeticVertex3d(_v(5 * i, 5, 0))
        doc.recompute()
    drawviews.settle()
    assert pool.activeThreadCount() == 0


def test_overall_size_ignores_arc_centres():
    """Ø42 × 60 的轴铣一条键槽：主视图里键槽两头是圆弧，圆心在零件外面，总高不能量到圆心（标成过 63.08）"""
    import Part
    from wenquest import drawtables

    s = Part.makeCylinder(21, 60, _v(0, 0, 0), _v(1, 0, 0))
    key = Part.makeBox(38, 12, 10, _v(11, -6, 16))
    for x in (11, 49):
        key = key.fuse(_cyl(6, 10, x, 0, 16))
    doc = new_doc("Key")
    from wenquest import cosmetic, newdoc

    # 第 36 轮起轴走主视图加断面，不再用这个函数：板、块还用，所以直接在三视图上量
    page = newdoc.new_drawing(doc=doc)[1]
    views = drawtables._three_views(page, _add(doc, s.cut(key), "Shaft"))
    for v in ("Front", "Top"):
        cosmetic._geometry_ready(views[v], 10)
        for typ in ("DistanceX", "DistanceY"):
            drawtables._extreme_dim(page, views[v], typ)
    doc.recompute()
    assert _vals(page) == [42, 42, 60, 60], _vals(page)
