"""第 36 轮（细则-对标SW-36）：轴类零件一次出图、标公差。"""
import math
import os

import pytest

from fcutil import new_doc, pump
from test_round34_gui import _add, _fresh, _look  # noqa: F401
from test_round35_gui import _clean, _pdf, _vals

pytestmark = pytest.mark.gui


def _v(*a):
    import FreeCAD

    return FreeCAD.Vector(*a)


def _turned(segs, axis=(1, 0, 0)):
    """逐段圆柱接成的轴：segs = [(直径, 长)]，沿 x"""
    import Part

    s, x = None, 0.0
    for d, L in segs:
        c = Part.makeCylinder(d / 2, L, _v(x, 0, 0), _v(1, 0, 0))
        s, x = c if s is None else s.fuse(c), x + L
    return s


def _keyway(s, x0, x1, w, h):
    """朝 +z 的两头圆的键槽：x0..x1，宽 w，槽底离轴心 h"""
    import Part

    k = Part.makeBox(x1 - x0 - w, w, 40, _v(x0 + w / 2, -w / 2, h))
    for x in (x0 + w / 2, x1 - w / 2):
        k = k.fuse(Part.makeCylinder(w / 2, 40, _v(x, 0, h)))
    return s.cut(k)


def _six():
    """六段轴 185 长：Ø25 上 8 宽 4 深、Ø42 上 12 宽 5 深的键槽（尺寸照 GB/T 1095）"""
    s = _turned(((25, 40), (30, 35), (35, 20), (42, 60), (50, 8), (35, 22)))
    return _keyway(_keyway(s, 5, 35, 8, 8.5), 105, 145, 12, 16).removeSplitter()


SIX = sorted([25, 30, 35, 42, 50, 35, 40, 35, 20, 8, 22, 185, 30, 5, 40, 10, 8, 21, 12, 37])


def _draw(shape, name, turn=None):
    import FreeCAD
    from wenquest import drawtables

    doc = new_doc(name)
    if turn:
        shape.Placement = FreeCAD.Placement(_v(5, 7, 9), FreeCAD.Rotation(_v(1, 0, 0), _v(*turn)))
    o = _add(doc, shape, name)
    page, views, dims = drawtables.auto_drawing(o)
    pump(0.3)
    return page, views, dims


@pytest.mark.parametrize("axis", ["x", "y", "z"])
def test_keyed_shaft_is_fully_dimensioned(axis):
    """六段轴：一个主视图加两个断面，直径、长度、两条键槽的长宽深和位置一个不少，没有别的数；轴朝哪边都一样"""
    page, views, _d = _draw(_six(), "Six", {"x": None, "y": (0, 1, 0), "z": (0, 0, 1)}[axis])
    _pdf(page, "w36_six_" + axis)
    got = _vals(page)
    assert got == SIX, (got, SIX)
    assert {"Main", "Cut1", "Cut2"} <= set(views) and not {"Top", "Left", "Right"} & set(views), views
    _clean(page, 4)


def test_end_holes_cross_hole_groove_and_two_flats():
    """轴端 M6 底孔、横孔、退刀槽、对着铣的两个平面、一长一短两种倒角：都标得上；倒角写进技术要求"""
    import Part
    from wenquest import drawcheck, drawviews, techreq

    s = _turned(((20, 30), (18, 3), (30, 50), (20, 27)))
    for x in (0, 110):                                                                     # 两头 C1
        ring = Part.makeCylinder(20, 1, _v(x - (x > 0), 0, 0), _v(1, 0, 0))
        s = s.cut(ring.cut(Part.makeCone(9 if x == 0 else 10, 10 if x == 0 else 9, 1, _v(x - (x > 0), 0, 0), _v(1, 0, 0))))
    s = s.cut(Part.makeCylinder(2.5, 14, _v(0, 0, 0), _v(1, 0, 0))).cut(Part.makeCylinder(3, 40, _v(60, 0, -20)))
    for z in (8, -28):                                                                     # 右端对边 16，长 12
        s = s.cut(Part.makeBox(12, 60, 20, _v(98, -30, z)))
    page, views, _d = _draw(s, "Mixed")
    _pdf(page, "w36_mixed")
    text = {round(abs(float(d.getRawValue())), 3): d.FormatSpec for d in page.Views if d.TypeId == "TechDraw::DrawViewDimension"}
    assert text[5] == "⌀%.4w ↧14" and text[3] == "%.2w×⌀18" and text[6] == "⌀%.2w" and 16 in text and 12 in text, text
    assert _vals(page) == sorted([20, 30, 20, 33, 27, 110, 3, 5, 6, 23, 12, 16]), _vals(page)      # 33 段（含退刀槽）、27 段；横孔离近的台肩 23
    first = drawviews.first_angle(page)
    assert (float(views["End-1"].X) > float(views["Main"].X)) == first                     # 从左边看的图：第一角放右边
    assert any("C1" in t for t in techreq.find(page).Text), list(techreq.find(page).Text)
    assert "general" in {k for k, _t in drawcheck.check(page)}                             # “未注倒角”不能当成写了未注公差
    _clean(page, 4)


def test_hollow_shaft_gets_a_full_section():
    """空心轴：主视图全剖，内外直径都标上；轴承配合表只管实心轴，所以问人"""
    import Part
    from wenquest import autotolcmd

    s = _turned(((30, 30), (40, 70))).cut(Part.makeCylinder(8, 100, _v(0, 0, 0), _v(1, 0, 0))).cut(Part.makeCylinder(12, 30, _v(70, 0, 0), _v(1, 0, 0)))
    page, views, _d = _draw(s, "Tube")
    _pdf(page, "w36_tube")
    assert views["Main"].isDerivedFrom("TechDraw::DrawViewSection")
    assert _vals(page) == [16, 24, 30, 30, 30, 40, 100], _vals(page)                         # Ø30、30 长、内孔 Ø24 深 30
    r = {x["id"]: x for x in autotolcmd.plan(page, seats=[0])[0]}
    assert r["fit:0"]["ask"] and not r["fit:0"]["value"] and r["cyl:0"]["value"] == "0.003", r
    _clean(page, 4)


def test_same_values_as_the_ai_shaft():
    """和 AI 出的阶梯轴图同一套取值：哪边改了，这条就红"""
    import sys

    d = os.environ.get("WQ_FAP_DIR", "")
    if not os.path.isdir(d):
        pytest.skip("没有 freecad-ai-parts（WQ_FAP_DIR）")
    sys.path.insert(0, d)
    from assist import shaft_tolerance as ST
    from wenquest import shafttol as T

    assert T.SOURCE == ST.SOURCE and T.IT == ST.IT and float(T.RA_SEAT) == ST.RA_SEAT_UM
    for x in (5, 10, 17, 18, 25, 50, 99, 100, 139):
        assert T.fit(x) == ST.shaft_fit(x, 0.08), x


def _rows(page, **kw):
    from wenquest import autotolcmd

    return {r["id"]: r for r in autotolcmd.plan(page, **kw)[0]}


def test_keyed_shaft_tolerances_without_an_assembly():
    """没打开装配：Ø30、两段 Ø35 列成“像轴承位”，不给数；勾上以后按正常载荷取。键槽 N9、0/−0.2。标上以后再点一次没有剩的"""
    import walkui as U
    from wenquest import autotolcmd, drawcheck

    U.LOG.part("36 六段轴")
    page, _views, _d = _draw(_six(), "Six")
    r = _rows(page)
    assert [k for k in r if k.startswith("fit:")] == ["fit:1", "fit:2", "fit:5", "fit:0", "fit:3"] and all(r[k]["ask"] and not r[k]["value"] for k in r if k.startswith("fit:")), list(r)
    assert not any(k.startswith(("datum", "cyl", "shoulder")) for k in r)
    d = autotolcmd.ask(page)
    pump(0.3)
    for i in (1, 5):
        d.seats[i].setChecked(True)
    pump(0.3)
    r = {x["id"]: x for x in d.rows}
    assert {k: r[k]["value"] for k in ("fit:1", "fit:5", "cyl:1", "cyl:5", "shoulder:1:75", "shoulder:5:163", "ra:seat", "key:25:8:w", "key:25:8:h", "key:42:12:w", "key:42:12:h")} == {
        "fit:1": "k5", "fit:5": "k5", "cyl:1": "0.003", "cyl:5": "0.0035", "shoulder:1:75": "0.004", "shoulder:5:163": "0.004", "ra:seat": "0.8",
        "key:25:8:w": "N9", "key:25:8:h": "0/-0.2", "key:42:12:w": "N9", "key:42:12:h": "0/-0.2"}, {k: x["value"] for k, x in r.items()}
    assert all(x["state"] == "todo" for x in d.rows), [(x["id"], x["state"]) for x in d.rows if x["state"] != "todo"]
    if os.environ.get("WQ_UI_SHOTS"):
        d.dlg.grab().save(os.path.join(os.environ["WQ_UI_SHOTS"], "w36_table_six.png"))
    U.ok(d.dlg)
    pump(1.0)
    _pdf(page, "w36_six_tol")
    dims, geo, let, ra = _look(page)
    assert let == ["A", "B"] and [g[:2] for g in geo] == [("circular_runout", "0.004")] * 2 + [("cylindricity", "0.003"), ("cylindricity", "0.0035")], (geo, let)
    assert ra == ["0.8", "0.8", "3.2", "3.2", "6.3"], ra
    assert dims[30.0][0][0] in ("⌀%.2wk5", "⌀%.4wk5", "%.2w") or any("k5" in x[0] for x in dims[30.0]), dims[30.0]
    assert sorted("k5" in x[0] for x in dims[35.0] if "⌀" in x[0]) == [False, True], dims[35.0]                       # 只有勾了的那一段
    assert dims[21.0][0][1:3] == (0.0, -0.2) and dims[37.0][0][1:3] == (0.0, -0.2) and "N9" in dims[8.0][0][0] + dims[8.0][-1][0], (dims[21.0], dims[8.0])
    assert not [x for x in _rows(page, seats=[1, 5]).values() if x["state"] == "todo" and not x["ask"]]
    assert {k for k, _t in drawcheck.check(page)} <= {"material", "general"}, drawcheck.check(page)
    _clean(page, 4)


def test_shared_witness_line_is_not_a_crossing():
    """5 和 40 从同一个端面引出，5 的箭头在外面、穿过 40 的界线：那是同一条界线，不算交叉；直径落在轮廓线中间也没有界线"""
    from wenquest import arrange

    page, _views, _d = _draw(_six(), "Six")
    ext = {}
    for o, k, _s in arrange.lines_of(page):
        ext.setdefault(o.Name, []).append(k)
    dia = [d.Name for d in page.Views if d.TypeId == "TechDraw::DrawViewDimension" and "⌀" in d.FormatSpec]
    assert len(dia) == 6 and sum("ext" in ext[n] for n in dia) <= 1, {n: ext[n] for n in dia}
    assert arrange.crossings(page) == [], arrange.crossings(page)


def _odd(name):
    """容易标漏、标重的几种轴"""
    import Part

    two = _turned(((30, 60), (40, 50)))
    if name == "pin":                                     # 光轴：顶点全在接缝一侧，视图对偏过一个直径，直径标不上
        return _turned(((12, 60),))
    if name == "split_floor":                             # 键槽底没合并，是三块：当成过三条槽
        return _keyway(_turned(((40, 100), (50, 600), (40, 120))), 10, 80, 12, 15)
    if name == "taper":
        return two.fuse(Part.makeCone(20, 10, 60, _v(110, 0, 0), _v(1, 0, 0))).removeSplitter()
    if name == "open_key":                                # 键槽开到轴端：没有“离台肩多远”
        return two.cut(Part.makeBox(30, 8, 20, _v(-5, -4, 11)))
    if name == "two_ways":                                # 两条键槽差 90°
        return _keyway(two, 10, 50, 8, 11).cut(Part.makeBox(30, 20, 10, _v(65, 15, -5)))
    if name == "square":
        return _turned(((20, 30), (30, 60), (20, 30))).common(Part.makeBox(300, 300, 300, _v(20, -150, -150)).fuse(Part.makeBox(40, 16, 16, _v(-20, -8, -8))))
    r = 7 / math.cos(math.pi / 6)                         # 六角头，对边 14
    hexa = Part.Face(Part.makePolygon([_v(-5, r * math.cos(a * math.pi / 3), r * math.sin(a * math.pi / 3)) for a in range(7)])).extrude(_v(17, 0, 0))
    return _turned(((20, 30), (30, 60))).common(Part.makeBox(300, 300, 300, _v(12, -150, -150)).fuse(hexa))


@pytest.mark.parametrize("name, want", [
    ("pin", [12, 60]), ("split_floor", [10, 12, 35, 40, 40, 50, 70, 100, 120, 820]), ("taper", [20, 30, 40, 50, 60, 170]),
    ("open_key", [8, 25, 26, 30, 40, 50, 110]), ("two_ways", [5, 8, 10, 10, 26, 30, 30, 35, 40, 40, 50, 110]),
    ("square", [16, 16, 20, 20, 20, 30, 30, 30, 120]), ("hex", [12, 14, 18, 20, 30, 90])])
def test_odd_shafts(name, want):
    """该标的一个不少，也不重复"""
    page, _views, _d = _draw(_odd(name), name)
    _pdf(page, "w36_" + name)
    assert _vals(page) == want, _vals(page)
    _clean(page, 2)
