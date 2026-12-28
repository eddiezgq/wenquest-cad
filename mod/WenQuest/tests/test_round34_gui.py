"""第 34 轮（细则-对标SW-34）：自动标公差、自动出图的孔位置尺寸。"""
import json
import math
import os
import sys

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _fresh():
    from wenquest import autotol

    if os.path.exists(autotol.path()):
        os.remove(autotol.path())
    yield
    if os.path.exists(autotol.path()):
        os.remove(autotol.path())
    import walkui as U

    for w in U.W().QApplication.topLevelWidgets():
        if w.isVisible() and w.objectName() in ("WQ_AutoToleranceDialog", "WQ_DrawCheckDialog"):
            w.done(0)
    close_all()


def _cyl(r, h, x=0.0, y=0.0, z=0.0):
    import FreeCAD
    import Part

    return Part.makeCylinder(r, h, FreeCAD.Vector(x, y, z))


def _add(doc, shape, name="Part"):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    doc.recompute()
    return o


def _plate():
    """100 × 60 × 12 板：四角 4 × Ø6.6（M6）带 Ø11 深 6 沉孔，中间一个 Ø20"""
    import Part

    s = Part.makeBox(100, 60, 12).cut(_cyl(10, 12, 50, 30))
    for x in (10, 90):
        for y in (10, 50):
            s = s.cut(_cyl(3.3, 12, x, y)).cut(_cyl(5.5, 6, x, y, 6))
    return s


def _disc(d=100, bore=30, t=12, n=6, hole=6.6, pcd=80):
    s = _cyl(d / 2, t).cut(_cyl(bore / 2, t))
    for i in range(n):
        a = 2 * math.pi * i / n
        s = s.cut(_cyl(hole / 2, t, pcd / 2 * math.cos(a), pcd / 2 * math.sin(a)))
    return s


def _rows(shape, **kw):
    from wenquest import autotol, autotolcmd

    part = autotol.read(shape, kw.pop("threads", None), autotolcmd._screw)
    return part, {r["id"]: r for r in autotol.propose(part, through=autotolcmd._through, **kw)}


def test_rules_for_a_disc():
    """外圆作基准 h8、中心孔 H11、通孔 H13、厚度 ±0.1、位置度 (6.6 − 6) ÷ 2 = 0.3；每行都有依据"""
    part, r = _rows(_disc())
    assert part["kind"] == "disc" and part["main"]["d"] == 100
    want = {"dia:100:s": "h8", "dia:30:H": "H11", "hole:6.6:80": "H13", "len:12": "±0.1", "geo:flat": "0.03", "geo:par": "0.04",
            "pos:6.6:80": "0.3", "ra:face": "3.2", "ra:rest": "6.3", "datum:A": "A", "datum:B": "B"}
    assert {k: x["value"] for k, x in r.items()} == want
    assert all(x["basis"] and x["on"] and not x["ask"] for x in r.values())
    assert r["pos:6.6:80"]["do"][2] == ["A", "B"]


def test_same_values_as_the_ai_flange():
    """和 AI 出的法兰图同一套取值：哪边改了，这条就红"""
    d = os.environ.get("WQ_FAP_DIR", "")
    if not os.path.isdir(d):
        pytest.skip("没有 freecad-ai-parts（WQ_FAP_DIR）")
    sys.path.insert(0, d)
    from assist import part_tolerances as PT
    from wenquest.autotol import DEFAULTS as D

    ai = PT.disc({"diameter_mm": 100, "boss_height_mm": 3, "bore_mm": 20})
    f = ai["fits"]
    assert (f["outer"], f["boss"], f["bore"], f["total"], f["hole_a"], ai["thread"]) == (D["datum_od"], D["od"], D["bore"], D["thick"], D["clear"], D["thread"])
    assert ("{:g}".format(ai["flat"]), "{:g}".format(ai["parallel"]), ai["ra"], ai["ra_rest"]) == (D["flat"], D["parallel"], D["ra"], D["ra_rest"])


def test_what_is_not_known_is_asked():
    """单个 Ø20 不是 M18 的螺钉孔；Ø32 像轴承孔；偏心销、销孔都问，不给数"""
    import Part

    part, r = _rows(_plate())
    assert part["kind"] == "block"
    q = next(x for k, x in r.items() if k.startswith("hole:20"))
    assert q["ask"] and not q["value"] and not q["on"]
    assert next(x for k, x in r.items() if k.startswith("hole:11:"))["value"] == "H13" and next(x for k, x in r.items() if k.startswith("hole:6.6:"))["value"] == "H13"
    assert not [k for k in r if k.startswith("pos:20")]
    _p, r = _rows(Part.makeBox(80, 80, 20).cut(_cyl(16, 20, 40, 40)))
    q = r["hole:32:0"]
    assert q["ask"] and not q["value"] and "6002" in q["basis"]
    _p, r = _rows(_disc(n=2, hole=8.0))                    # 两个 Ø8：不在 GB/T 5277 中等装配表里（M8 的是 9），多半是销孔
    assert r["hole:8:80"]["ask"] and not r["hole:8:80"]["value"] and "pos:8:80" not in r
    _p, r = _rows(_cyl(10, 100))
    assert _p["kind"] == "shaft"


def test_fit_with_a_partner():
    """装配里和别的零件同直径：对方没标公差就问；对方图上标了 h7 就配 H7。没打开装配时写明“先按不配合取”。"""
    import FreeCAD

    from wenquest import autotolcmd, drawtables, fitcmd

    _p, r = _rows(_disc())
    assert r["dia:30:H"]["note"]
    doc = new_doc("Fit")
    hub, pin = _add(doc, _disc(), "Hub"), _add(doc, _cyl(15, 40), "Pin")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    for o in (hub, pin):
        k = asm.newObject("App::Link", "L_" + o.Name)
        k.LinkedObject = o
    doc.recompute()
    mates, found = autotolcmd.mates_of(hub)
    assert found and mates == {(30.0, True): ""}
    _p, r = _rows(hub.Shape, mates=mates, assembled=True)
    assert r["dia:30:H"]["ask"] and not r["dia:30:H"]["value"] and not r["dia:100:s"]["note"]
    page, _v, dims = drawtables.auto_drawing(pin)
    d = next(d for d in dims if abs(float(d.getRawValue()) - 30) < 1e-6)
    assert d.FormatSpec.startswith("⌀")
    fitcmd.apply(d, "h7")
    mates, _f = autotolcmd.mates_of(hub)
    assert mates == {(30.0, True): "h7"}
    _p, r = _rows(hub.Shape, mates=mates, assembled=True)
    assert r["dia:30:H"]["value"] == "H7" and not r["dia:30:H"]["ask"]
    from wenquest.autotol import partner_code

    assert [partner_code(*q) for q in (("g6", True), ("h8", True), ("H7", False), ("", True))] == ["H7", "H8", "", ""]
    assert FreeCAD.ActiveDocument is not None


def _look(page):
    """图上标了什么：({直径或长度: (公差框式样, 上偏差, 下偏差)}, 公差框们, 基准字母们, 粗糙度们)"""
    from wenquest import roughness

    dims = {}
    for d in page.Views:
        if d.TypeId == "TechDraw::DrawViewDimension":
            dims.setdefault(round(abs(float(d.getRawValue())), 3), []).append((d.FormatSpec, float(d.OverTolerance), float(d.UnderTolerance), d.TheoreticalExact))
    geo = [json.loads(o.WQGeomTol)["data"] for o in page.Views if "WQGeomTol" in o.PropertiesList]
    ra = sorted(json.loads(getattr(o, roughness.PROP))["value"] for o in page.Views if roughness.PROP in o.PropertiesList)
    return dims, sorted(tuple(map(str, g)) for g in geo if g[0] != "datum"), sorted(g[1] for g in geo if g[0] == "datum"), ra


def _dialog():
    import walkui as U

    d = U.dialog("WQ_AutoToleranceDialog")
    return d, d.findChild(U.W().QTableWidget)


def test_plate_from_auto_drawing_to_tolerances():
    """板：点“自动出图”→ 孔的位置尺寸齐了，接着弹公差表 → 填 Ø20 的 H7 → 全部标上。再点一次说都标过了；撤销一次全退回。"""
    import FreeCADGui as Gui
    import walkui as U
    from wenquest import arrange, custprops, drawcheck, drawing

    U.LOG.part("34 板")
    doc = new_doc("Plate")
    o = _add(doc, _plate(), "Plate")
    custprops.set_text(o, Description="板")
    U.pick(o)
    U.button("features", "WQ_AutoDrawing")
    d, t = _dialog()
    page = drawing.active_page()
    dims, geo, let, ra = _look(page)
    assert not geo and not let and not ra
    # 孔的位置：第一行、第一列从基准侧面量 10，间距 80、40；Ø20 从同一个面量 50、30
    from collections import Counter

    lin = Counter(round(abs(float(q.getRawValue())), 3) for q in page.Views if q.TypeId == "TechDraw::DrawViewDimension" and q.Type != "Diameter")
    assert lin == Counter({100.0: 1, 60.0: 1, 12.0: 1, 10.0: 2, 80.0: 1, 40.0: 1, 50.0: 1, 30.0: 1}), lin
    said = {k: v[0][0] for k, v in dims.items() if "⌀" in v[0][0]}
    assert said == {6.6: "4× ⌀%.4w THRU", 11.0: "4× ⌀%.4w ↧6", 20.0: "⌀%.4w THRU"}, said            # 沉孔写深度，不写 THRU
    top = t.item(0, 0)
    assert "20" in top.text() and top.checkState() == U.core().Qt.Unchecked and not t.item(0, 1).text()         # “请您定”在最上面、没勾
    t.item(0, 1).setText("H77")
    assert top.checkState() == U.core().Qt.Checked
    U.soon(lambda w: (w.accept(), U.LOG.add("确定")))                                               # 填错了：说哪里错，不关表
    U.ok(d)
    assert d.isVisible()
    t.item(0, 1).setText("H7")
    U.ok(d)
    pump(1.0)
    dims, geo, let, ra = _look(page)
    assert dims[20.0][0][0] == "⌀%.4wH7 THRU" and dims[6.6][0][0] == "4× ⌀%.4wH13 THRU" and dims[11.0][0][0] == "4× ⌀%.4wH13 ↧6"
    assert dims[12.0][0][1:3] == (0.1, -0.1)
    assert let == ["A", "B", "C"] and ra == ["3.2", "3.2", "6.3"]
    assert [g[:2] for g in geo] == [("flatness", "0.03"), ("parallelism", "0.04"), ("position", "0.3")] and geo[2][4] == "['A', 'B', 'C']", geo
    assert all(x[3] for x in dims[10.0] + dims[80.0] + dims[40.0]) and not dims[50.0][0][3] and not dims[100.0][0][3]      # 有位置度的定位尺寸加方框
    if os.environ.get("WQ_UI_SHOTS"):
        import TechDrawGui

        TechDrawGui.exportPageAsPdf(page, os.path.join(os.environ["WQ_UI_SHOTS"], "w34_plate.pdf"))
    assert arrange.overlaps(page) == [] and arrange.struck(page) == [], (arrange.overlaps(page), arrange.struck(page))
    ys = {}                                                 # 排完以后还在原来的面上：平面度、基准 A、一个粗糙度在底面，平行度、另一个在顶面
    for q in page.Views:
        p = q.PropertiesList
        tag = json.loads(q.WQGeomTol) if "WQGeomTol" in p else json.loads(getattr(q, "WQRoughness")) if "WQRoughness" in p else {}
        key = tag.get("data", ["ra"])[0] + (tag["data"][1] if tag.get("data", [""])[0] == "datum" else "")
        if tag.get("edge", "").startswith("Edge") and key != "position":
            e = doc.getObject(tag["view"]).getEdgeByIndex(int(tag["edge"][4:]))
            ys.setdefault(key, []).append(round((e.Vertexes[0].Point.y + e.Vertexes[-1].Point.y) / 2, 3))
    assert ys["flatness"] == ys["datumA"] == [-6.0] and ys["parallelism"] == [6.0] and sorted(ys["ra"]) == [-6.0, 6.0], ys
    left = {k for k, _s in drawcheck.check(page)}
    assert left <= {"material", "general"}, left
    for w in U.W().QApplication.topLevelWidgets():
        if w.objectName() == "WQ_DrawCheckDialog" and w.isVisible():
            w.close()
    before = _look(page)
    U.button("annotate", "WQ_AutoTolerance")
    d, t = _dialog()
    assert t.rowCount() == 0, [t.item(i, 0).text() for i in range(t.rowCount())]
    d.reject()
    assert _look(page) == before
    Gui.runCommand("Std_Undo")
    pump(1.0)
    dims, geo, let, ra = _look(page)
    assert not geo and not let and not ra and dims[12.0][0][1:3] == (0.0, 0.0) and dims[6.6][0][0] == "4× ⌀%.4w THRU" and not dims[10.0][0][3]


def test_company_defaults_and_other_datums():
    """换基准重新算；把改过的设计取值存成公司缺省，下次按新的来"""
    import walkui as U
    from wenquest import autotol, autotolcmd, drawtables

    doc = new_doc("Def")
    page, _v, _d = drawtables.auto_drawing(_add(doc, _disc(), "Hub"))
    U.LOG.part("34 缺省")
    dlg = autotolcmd.ask(page)
    d, t = _dialog()
    names = [t.item(i, 0).text() for i in range(t.rowCount())]
    row = lambda s: next(i for i in range(t.rowCount()) if s in t.item(i, 0).text())
    assert t.item(row("100"), 1).text() == "h8", names
    cb = d.findChild(U.W().QComboBox, "datumB")
    assert cb.count() == 2
    cb.setCurrentIndex(1)                                   # 改用中心孔作基准 B：外圆就按不配合取，孔要人定
    cb.activated.emit(1)
    assert t.item(row("100"), 1).text() == "h11" and not t.item(row("30"), 1).text()
    cb.setCurrentIndex(0)
    cb.activated.emit(0)
    t.item(row("100"), 1).setText("h7")
    d.findChild(U.W().QCheckBox, "keep").setChecked(True)
    U.ok(d)
    assert autotol.defaults()["datum_od"] == "h7" and autotol.defaults()["od"] == "h11"
    _p, r = _rows(_disc())
    assert r["dia:100:s"]["value"] == "h7"
    assert dlg is not None


def test_boss_is_not_a_hole_and_round_part_is_dimensioned_as_round():
    """带凸台的盘：外径标 ⌀ 且只标一遍；凸台外圆不标成“THRU”的孔；俯视图里没有顶点的大圆不标错的总宽"""
    from wenquest import drawtables

    doc = new_doc("Boss")
    s = _cyl(50, 10).fuse(_cyl(30, 25))
    for i in range(3):
        a = 2 * math.pi * i / 3
        s = s.cut(_cyl(3.3, 10, 40 * math.cos(a), 40 * math.sin(a)))
    _p, _v, dims = drawtables.auto_drawing(_add(doc, s.removeSplitter(), "Boss"))
    got = sorted((round(float(d.getRawValue()), 3), d.FormatSpec) for d in dims)
    # 第 35 轮起出剖视图：凸台直径、两段厚度都标上（原来只有总厚 25）
    assert got == [(6.6, "3× ⌀%.4w THRU"), (10.0, "%.2w"), (15.0, "%.2w"), (60.0, "⌀%.2w"), (80.0, "⌀%.4w"), (100.0, "⌀%.2w")], got


def test_cut_marks_of_an_aligned_section():
    """旋转剖视：圆视图上两头有字母和箭头、剖视图上方写 A—A，不和尺寸压着"""
    from wenquest import arrange, drawcheck, partdraw
    from test_walk_ui_gui import _sheet

    import FreeCAD

    doc = new_doc("Cut")
    o = _add(doc, _disc(n=5), "Hub")
    page = _sheet()
    sec, _cut = partdraw.aligned_section(page, o, 0.0, 144.0, 300, 170, 1.0)
    v = partdraw.plain_view(page, o, FreeCAD.Vector(0, 0, 1), FreeCAD.Vector(1, 0, 0), 140, 170, 1.0)
    from wenquest import cosmetic

    for q in (sec, v):
        cosmetic._geometry_ready(q, 10)
    out = partdraw.cut_marks(v, sec, 0.0, 144.0, 50)
    marks = [q for q in out if q.TypeId == "TechDraw::DrawViewSymbol"]
    assert len(marks) == 3 and out[-1].Text == ["A—A"] and sum(">A</text>" in q.Symbol for q in marks) == 2
    a, b = [(float(q.X), float(q.Y)) for q in marks[:2]]
    assert a[0] > 50 and abs(a[1]) < 8                      # 0° 那一头在右边；144° 那一头在左上
    assert b[0] < -40 and b[1] > 20
    arrange.arrange(page)
    assert arrange.overlaps(page) == []
    assert drawcheck.check(page)                            # 还没有公差：照样提醒


def test_fill_without_asking():
    """AI 出的图不弹表：有依据的标上，没依据的说出来；螺纹规格从孔标注里认"""
    from wenquest import autotolcmd, drawtables

    doc = new_doc("Fill")
    o = _add(doc, _plate(), "Plate")
    page, _v, dims = drawtables.auto_drawing(o)
    d = next(d for d in dims if abs(float(d.getRawValue()) - 6.6) < 1e-6)
    done, asks = autotolcmd.fill(page)
    assert "H13" in d.FormatSpec and any("0.3" in x for x in done) and any("0.03" in x for x in done), done
    assert len(asks) == 1 and "20" in asks[0], asks
    assert autotolcmd.fill(page)[0] == []                   # 再来一遍没有可标的
    d.FormatSpec = "4× M8 THRU (⌀%.4w)"
    assert autotolcmd.threads_on(page) == {6.6: "M8"}
