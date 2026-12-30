"""第十一轮（细则-对标SW-11）：电气线束。连接点、装配实例里的连接点、按接线表布线的线长（手算）、
每段直径、弯曲与干涉检查、展平图长度、导出表格；真点命令区“电气”页。"""

import csv
import math
import os

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui

LIB = ("type,area_mm2,od_mm,color,min_bend_factor,note\n"
       "A,0.5,2.0,红,5,测试\nB,1.0,2.0,黑,5,测试\n")
WL = "wire,from,to,type\nW1,J1-1,J2-1,A\nW2,J1-2,J2-2,B\nW3,J1-3,J3-1,A\n"


@pytest.fixture(autouse=True)
def _clean():
    from wenquest import electrical

    close_all()
    seen = {"warn": [], "info": []}
    old = dict(electrical.ASK)
    electrical.ASK.update(warn=seen["warn"].append, info=seen["info"].append)
    yield seen
    electrical.ASK.update(old)
    try:
        from wenquest import ribbon

        r = ribbon.ribbon()
        if r.page("features") is not None:
            r.select("features")
    except Exception:
        pass
    close_all()


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol


def test_connection_point_face_and_circular_edge(tmp_path):
    import FreeCAD
    import Part

    from wenquest import electrical

    doc = new_doc("Conn")
    box = doc.addObject("Part::Feature", "Plug")
    box.Shape = Part.makeBox(20, 10, 8)
    box.Placement = FreeCAD.Placement(FreeCAD.Vector(100, 50, 0), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 90))
    doc.recompute()
    top = [f"Face{i + 1}" for i, f in enumerate(box.Shape.Faces) if close(f.CenterOfMass.z, 8)][0]
    electrical.add_connection_point(box, top, "1", "J1")
    cyl = doc.addObject("Part::Feature", "Socket")
    cyl.Shape = Part.makeCylinder(3, 12, FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(1, 0, 0))
    doc.recompute()
    rim = [f"Edge{i + 1}" for i, e in enumerate(cyl.Shape.Edges)
           if hasattr(e.Curve, "Radius") and close(e.Curve.Location.x, 12)][0]
    electrical.add_connection_point(cyl, rim, "1", "J2")
    pts = electrical.all_points(doc)
    (p, d) = pts[("J1", "1")]
    c = box.Shape.Faces[int(top[4:]) - 1].CenterOfMass
    assert (FreeCAD.Vector(*p) - c).Length < 1e-9 and (FreeCAD.Vector(*d) - FreeCAD.Vector(0, 0, 1)).Length < 1e-9
    (p, d) = pts[("J2", "1")]
    assert (FreeCAD.Vector(*p) - FreeCAD.Vector(12, 0, 0)).Length < 1e-9
    assert (FreeCAD.Vector(*d) - FreeCAD.Vector(1, 0, 0)).Length < 1e-9  # 朝外
    # 零件挪了，连接点跟着走；存盘再打开还在
    box.Placement.Base = FreeCAD.Vector(0, 0, 0)
    doc.recompute()
    p2 = electrical.all_points(doc)[("J1", "1")][0]
    assert (FreeCAD.Vector(*p2) - box.Shape.Faces[int(top[4:]) - 1].CenterOfMass).Length < 1e-9
    fn = str(tmp_path / "conn.FCStd")
    doc.saveAs(fn)
    FreeCAD.closeDocument(doc.Name)
    d2 = FreeCAD.openDocument(fn)
    assert set(electrical.all_points(d2)) == {("J1", "1"), ("J2", "1")}


def _scene(doc):
    """控制盒 J1（3 针）在原点左边，J2（2 针）在 (100, 80) 上方，J3 在分支 (160, 40) 右边；
    路径：主干 (0,0)→(100,0)→(100,80)，拐角 R30；分支 (100,40)→(160,40)。"""
    import FreeCAD
    import Part

    from wenquest import electrical

    def plug(name, base, pins, face_dir):
        o = doc.addObject("Part::Feature", name)
        o.Shape = Part.makeBox(10, 10, 10)
        o.Placement.Base = FreeCAD.Vector(*base)
        doc.recompute()
        f = [f"Face{i + 1}" for i, fc in enumerate(o.Shape.Faces)
             if (fc.normalAt(0, 0) - FreeCAD.Vector(*face_dir)).Length < 1e-9][0]
        for p in pins:
            electrical.add_connection_point(o, f, p, name)
        return o

    plug("J1", (-15, -5, -5), ["1", "2", "3"], (1, 0, 0))  # 面中心 (-5, 0, 0)
    plug("J2", (95, 85, -5), ["1", "2"], (0, -1, 0))  # 面中心 (100, 85, 0)
    plug("J3", (165, 35, -5), ["1"], (-1, 0, 0))  # 面中心 (165, 40, 0)
    electrical.make_route(doc, [(0, 0, 0), (100, 0, 0), (100, 80, 0)], [0, 30, 0], "主干")
    electrical.make_route(doc, [(100, 40, 0), (160, 40, 0)], None, "分支")
    return electrical.make_harness(doc, WL, LIB, extra_mm=10.0)


def test_harness_lengths_diameters_bends_match_hand_calc():
    from wenquest import electrical

    doc = new_doc("Harness")
    h = _scene(doc)
    res = electrical.result(h)
    assert res["errors"] == []
    t = 30.0  # R30 转 90°：切点离拐角 R·tan45° = 30
    main = (100 - t) + (80 - t) + 30 * math.pi / 2
    w = {x["wire"]: x for x in res["wires"]}
    assert close(w["W1"]["route_length"], main, 1e-9)
    assert close(w["W1"]["length"], main + 5 + 5 + 10, 1e-9)  # 两头各出线 5 mm + 余量 10
    assert close(w["W3"]["route_length"], (100 - t) + 30 * math.pi / 2 + (40 - t) + 60, 1e-9)
    assert close(w["W3"]["length"], w["W3"]["route_length"] + 5 + 5 + 10, 1e-9)
    D = {k: v for k, v in res["diameters"].items()}
    three = [k for k, ids in res["edges"].items() if len(ids) == 3][0]
    two = [k for k, ids in res["edges"].items() if len(ids) == 2][0]
    assert close(D[three], 2 * (1 + 2 / math.sqrt(3)), 2e-3) and close(D[two], 4.0, 1e-3)
    assert [b["result"] for b in res["bends"]] == ["pass"]  # R30 ≥ 5 × 4.309
    assert len(h.Shape.Solids) == 3  # 三段管子
    b = {x["type"]: x for x in res["bom"]}
    assert b["A"]["count"] == 2 and close(b["A"]["length"], w["W1"]["length"] + w["W3"]["length"], 1e-9)


def test_bend_and_clash_check():
    import FreeCAD
    import Part

    from wenquest import electrical

    doc = new_doc("Check")
    h = _scene(doc)
    r = doc.getObject("HarnessRoute")
    r.Radii = [0, 21.0, 0]  # 要 5 × 4.3094 = 21.547：不够
    blk = doc.addObject("Part::Feature", "Bracket")
    blk.Shape = Part.makeBox(10, 10, 10, FreeCAD.Vector(40, -5, -5))  # 主干第一段从中间穿过
    doc.recompute()
    out = electrical.check(h)
    assert [b["result"] for b in out["bends"]] == ["fail"]
    assert any(lab == "Bracket" and v > 0 for _k, lab, v in out["clash"])
    assert not any(lab.startswith("J") for _k, lab, _v in out["clash"])


def test_unknown_when_od_missing():
    from wenquest import electrical

    doc = new_doc("Unknown")
    h = _scene(doc)
    h.Library = "type,area_mm2,od_mm,color,min_bend_factor,note\nA,0.5,,红,5,\nB,1.0,2.0,黑,,\n"
    doc.recompute()
    res = electrical.result(h)
    assert all(v is None for v in res["diameters"].values())
    assert {b["result"] for b in res["bends"]} == {"unknown"}


def test_flatten_page_lengths_and_export(tmp_path):
    from wenquest import electrical

    doc = new_doc("Flat")
    h = _scene(doc)
    page, sym, info = electrical.flatten_page(h)
    net = electrical.network_of(h.Routes)
    assert info["skipped"] == []
    for k, (a, b) in info["edges"].items():
        assert close(math.dist(a, b), net.edges[int(k)]["length"], 1e-9)
    assert close(sum(math.dist(a, b) for a, b in info["edges"].values()), net.total_length(), 1e-9)
    assert "W1" in sym.Symbol and "J3" in sym.Symbol
    p1, p2 = electrical.export_csv(h, str(tmp_path))
    rows = list(csv.DictReader(open(p1, encoding="utf-8-sig")))
    res = electrical.result(h)
    assert [r["wire"] for r in rows] == ["W1", "W2", "W3"]
    for r, w in zip(rows, res["wires"]):
        assert close(float(r["length_mm"]), w["length"], 0.005)
    bom = list(csv.DictReader(open(p2, encoding="utf-8-sig")))
    assert {r["type"]: int(r["count"]) for r in bom} == {"A": 2, "B": 1}


def test_assembly_instances_have_their_own_points():
    import FreeCAD
    import Part

    from wenquest import electrical

    doc = new_doc("AsmConn")
    plug = doc.addObject("Part::Feature", "Plug")
    plug.Shape = Part.makeBox(10, 10, 10)
    doc.recompute()
    f = [f"Face{i + 1}" for i, fc in enumerate(plug.Shape.Faces)
         if (fc.normalAt(0, 0) - FreeCAD.Vector(1, 0, 0)).Length < 1e-9][0]
    electrical.add_connection_point(plug, f, "1")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    for i, at in enumerate([(0, 0, 0), (0, 100, 0)]):
        lk = asm.newObject("App::Link", "J{}".format(i + 1))
        lk.LinkedObject = plug
        lk.Placement.Base = FreeCAD.Vector(*at)
    plug.Visibility = False
    doc.recompute()
    pts = electrical.all_points(doc)
    assert set(pts) == {("J1", "1"), ("J2", "1")}
    assert (FreeCAD.Vector(*pts[("J2", "1")][0]) - FreeCAD.Vector(10, 105, 5)).Length < 1e-9


def _QtTest():
    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    return QtTest


def _click(cmd):
    from PySide import QtCore, QtGui

    from wenquest import ribbon

    r = ribbon.ribbon()
    r.poll()
    pump(0.3)
    r.select("electrical")
    pump(0.2)
    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    btns = [b for b in r.page("electrical").findChildren(W.QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    assert btns and btns[0].isVisible(), cmd
    _QtTest().QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.3)


def test_electrical_page_with_real_mouse(tmp_path, _clean):
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import electrical, layout, ribbon

    doc = new_doc("Mouse")
    h = _scene(doc)
    doc.removeObject(h.Name)
    doc.recompute()
    r = ribbon.ribbon()
    r.poll()
    assert "electrical" in r.pages
    for c in layout.commands(layout.ELECTRICAL):
        assert ribbon.available(c), c
    # 连接点：选 J3 的一个面，点按钮（针号问答换成 “9”）
    j3 = doc.getObject("J3")
    electrical.ASK["text"] = lambda *a, **k: "9"
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(j3, "Face2")
    _click("WQ_ConnPoint")
    assert any(p["pin"] == "9" for p in electrical.local_points(j3))
    Gui.Selection.clearSelection()
    lib = tmp_path / "lib.csv"
    lib.write_text(LIB, encoding="utf-8")
    wl = tmp_path / "wl.csv"
    wl.write_text(WL, encoding="utf-8")
    electrical.ASK["open"] = lambda *a, **k: str(lib)
    _click("WQ_WireLibrary")
    electrical.ASK["open"] = lambda *a, **k: str(wl)
    _click("WQ_HarnessWireList")
    hs = electrical.harnesses_of(doc)
    assert len(hs) == 1 and len(electrical.result(hs[0])["wires"]) == 3
    _click("WQ_HarnessCheck")
    assert any("合格" in t or "ok" in t for t in _clean["info"] + _clean["warn"])
    electrical.ASK["folder"] = lambda *a, **k: str(tmp_path)
    _click("WQ_HarnessExport")
    assert os.path.exists(tmp_path / "wirelist.csv") and os.path.exists(tmp_path / "harness_bom.csv")
    _click("WQ_HarnessFlatten")  # 新开图纸（之后当前窗口是图纸，最后点）
    assert any(o.TypeId == "TechDraw::DrawViewSymbol" and "WQFlatten" in o.PropertiesList for o in doc.Objects)
    assert FreeCAD.ActiveDocument is doc
