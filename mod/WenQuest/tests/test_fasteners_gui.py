"""第五轮第 5、6 步（细则-对标SW-5）：标准件库（5.13）、智能扣件（5.14）。要带紧固件插件（WQ_ADDONS）。"""

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _need_plugin():
    from wenquest import stdparts

    if not stdparts.available():
        pytest.skip("没带紧固件插件（WQ_ADDONS）")


def _asm(doc):
    return doc.addObject("Assembly::AssemblyObject", "Assembly")


def _circle_radii(shape, z, axis_xy=(0.0, 0.0)):
    return sorted({round(e.Curve.Radius, 6) for e in shape.Edges if e.Curve.__class__.__name__ == "Circle"
                   and abs(e.Curve.Location.z - z) < 1e-6 and abs(e.Curve.Location.x - axis_xy[0]) < 1e-6
                   and abs(e.Curve.Location.y - axis_xy[1]) < 1e-6})


def test_library_not_empty_when_group_names_are_translated(monkeypatch):
    """中文界面里插件把分组名（Hex head…）翻成中文：库里照样要列出螺栓、螺母、垫圈、销（WenQuest 第 203 轮录第 15 课时查出全空）。"""
    from wenquest import stdparts

    _need_plugin()
    fc = stdparts._cmds()
    want = {c: stdparts.standards(c) for c in ("bolt", "nut", "washer", "pin")}
    assert all(want.values())
    tr = {getattr(fc, v): "译-" + v for v in stdparts.GROUP_VARS.values()}
    table = {}
    for typ, row in fc.FSScrewCommandTable.items():
        row = list(row)
        row[fc.CMD_GROUP] = tr.get(row[fc.CMD_GROUP], row[fc.CMD_GROUP])
        table[typ] = tuple(row)
    for v in stdparts.GROUP_VARS.values():
        monkeypatch.setattr(fc, v, "译-" + v)
    monkeypatch.setattr(fc, "FSScrewCommandTable", table)
    assert {c: stdparts.standards(c) for c in want} == want


def test_library_lists_iso_din_by_category():
    from wenquest import stdparts

    _need_plugin()
    bolts = [t for t, _n in stdparts.standards("bolt")]
    assert "ISO4017" in bolts and "ISO4762" in bolts and "DIN933" in bolts
    assert all(t.startswith(("GB", "ISO", "DIN")) for t in bolts)
    assert set(bolts[:3]) == {"GB5782", "GB5783", "GB70.1"}  # 国标排在前面
    assert "ISO4032" in [t for t, _n in stdparts.standards("nut")]
    assert "ISO7089" in [t for t, _n in stdparts.standards("washer")]
    assert stdparts.standards("pin")
    assert "M8" in stdparts.sizes("ISO4017") and "30" in stdparts.lengths("ISO4017", "M8")
    assert stdparts.lengths("ISO4032", "M8") == []
    assert stdparts.pretty("ISO4017") == "ISO 4017"


# 国标原值（GB/T 5782-2025、5783-2025、6170-2015、97.1-2002、70.1-2008，来自 164580.com 的 GB 页；
# GB/T 276-2013 来自国家标准全文公开系统原文表 6、7、8）。这里手写标准值，不从数据文件读，防止抄错一起错。
GB_EXPECT = {
    "M8": {"k": 5.3, "s": 13, "m": 6.8, "h": 1.6, "dc": 16, "d1": 8.4, "dk": 13, "k70": 8, "s70": 6},
    "M12": {"k": 7.5, "s": 18, "m": 10.8, "h": 2.5, "dc": 24, "d1": 13, "dk": 18, "k70": 12, "s70": 10},
    "M20": {"k": 12.5, "s": 30, "m": 18, "h": 3, "dc": 37, "d1": 21, "dk": 30, "k70": 20, "s70": 17},
}
BEARING_EXPECT = {"6000": (10, 26, 8), "6204": (20, 47, 14), "6310": (50, 110, 27)}


def test_gb_fasteners_match_standard_values():
    """细则-对标SW-24 验收②：M8、M12、M20 的国标螺栓、螺母、垫圈、内六角螺钉尺寸与标准一致。"""
    from wenquest import stdparts

    _need_plugin()
    doc = new_doc()
    asm = _asm(doc)
    for size, x in GB_EXPECT.items():
        b = stdparts.insert(doc, "GB5782", size, "60", container=asm)
        bb = b.Shape.BoundBox
        assert abs(bb.ZMin + 60) < 1e-6 and abs(bb.ZMax - x["k"]) < 1e-6 and abs(bb.YLength - x["s"]) < 1e-6, size
        assert b.WQStandardPart == "GB/T 5782-2025 {}×60".format(size)
        f = stdparts.insert(doc, "GB5783", size, "40", container=asm)
        assert abs(f.Shape.BoundBox.ZMax - x["k"]) < 1e-6 and abs(f.Shape.BoundBox.YLength - x["s"]) < 1e-6
        n = stdparts.insert(doc, "GB6170", size, container=asm)
        assert abs(n.Shape.BoundBox.ZLength - x["m"]) < 1e-6 and abs(n.Shape.BoundBox.YLength - x["s"]) < 1e-6, size
        w = stdparts.insert(doc, "GB97.1", size, container=asm)
        assert abs(w.Shape.BoundBox.ZLength - x["h"]) < 1e-6 and abs(w.Shape.BoundBox.XLength - x["dc"]) < 1e-6
        assert x["d1"] / 2 in _circle_radii(w.Shape, 0.0)
        c = stdparts.insert(doc, "GB70.1", size, "50", container=asm)
        cb = c.Shape.optimalBoundingBox(False, False)  # 圆柱头：网格包围盒不准
        assert abs(cb.ZMax - x["k70"]) < 1e-4 and abs(cb.XLength - x["dk"]) < 1e-4, size
        assert stdparts.table_row("GB70.1", size)["s_mean"] == pytest.approx(x["s70"], abs=0.2)
    doc.recompute()
    assert all(o.isValid() for o in asm.Group)


def test_gb276_bearings_match_standard():
    """细则-对标SW-24 验收③：6000、6204、6310 的 d、D、B 与 GB/T 276-2013 一致，不靠紧固件插件。"""
    from wenquest import bearings, stdparts

    assert ("GB276" in [t for t, _n in stdparts.standards("bearing")])
    codes = stdparts.sizes("GB276")
    assert len(codes) == 56 + 48 + 42 and codes[0] == "604"  # 10 系列 56、02 系列 48、03 系列 42
    doc = new_doc()
    asm = _asm(doc)
    for code, (d, D, B) in BEARING_EXPECT.items():
        o = stdparts.insert(doc, "GB276", code, container=asm)
        bb = o.Shape.optimalBoundingBox(False, False)  # 套圈有圆角（环面），普通包围盒会放大
        assert abs(bb.XLength - D) < 1e-4 and abs(bb.YLength - D) < 1e-4 and abs(bb.ZLength - B) < 1e-4, (code, bb)
        radii = [f.Surface.Radius for f in o.Shape.Faces if f.Surface.__class__.__name__ == "Cylinder"]  # 套圈柱面（钢球是球面）
        assert abs(min(radii) - d / 2) < 1e-6, code
        assert o.WQStandardPart == bearings.label(code) and o in asm.Group
        assert (o.WQ_d.Value, o.WQ_D.Value, o.WQ_B.Value) == (d, D, B)
    assert stdparts.lengths("GB276", "6204") == []


def test_insert_bolt_nut_washer_sizes_match_plugin_tables():
    """ISO 4017 M8×30、ISO 4032 M8、ISO 7089 M8：尺寸和插件表里的值一致（从表里读，不手抄）。"""
    from wenquest import stdparts

    _need_plugin()
    doc = new_doc()
    asm = _asm(doc)
    b = stdparts.insert(doc, "ISO4017", "M8", "30", container=asm)
    n = stdparts.insert(doc, "ISO4032", "M8", container=asm)
    w = stdparts.insert(doc, "ISO7089", "M8", container=asm)
    assert b in asm.Group and n in asm.Group and w in asm.Group
    assert b.WQStandardPart == "ISO 4017 M8×30" and n.WQStandardPart == "ISO 4032 M8"
    tb, tn, tw = (stdparts.table_row(t, "M8") for t in ("ISO4017", "ISO4032", "ISO7089"))
    bb = b.Shape.BoundBox
    assert abs(bb.ZMin + 30.0) < 1e-6 and abs(bb.ZMax - tb["k"]) < 1e-6  # 杆长 30，头高 k
    assert abs(bb.YLength - tb["s"]) < 1e-6  # 对边宽 s
    bn = n.Shape.BoundBox
    assert abs(bn.ZLength - tn["m"]) < 1e-6 and abs(bn.YLength - tn["s_nom"]) < 1e-6
    bw = w.Shape.BoundBox
    assert abs(bw.ZLength - tw["h"]) < 1e-6 and abs(bw.XLength - tw["d2_max"]) < 1e-6
    assert tw["d1_min"] / 2 in _circle_radii(w.Shape, 0.0)  # 内孔


def test_library_dialog_cascades_and_inserts():
    """真对话框：类型 → 标准 → 规格 → 长度 四级联动；选 螺栓 / ISO 4017 / M8 / 30、数量 2，确定后装配里多两颗。"""
    from PySide import QtCore, QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    from wenquest import stdparts

    _need_plugin()
    doc = new_doc()
    asm = _asm(doc)
    doc.recompute()
    seen = {}

    def drive():
        dlg = stdparts.ask_part.dialog
        cat, std, size, length = dlg.findChildren(W.QComboBox)
        count = dlg.findChildren(W.QSpinBox)[0]
        cat.setCurrentIndex(1)  # 螺母：没有长度
        seen["nut_len_enabled"] = length.isEnabled()
        cat.setCurrentIndex(0)
        std.setCurrentIndex(std.findData("ISO4017"))
        size.setCurrentIndex(size.findText("M8"))
        seen["lengths"] = [length.itemText(i) for i in range(length.count())]
        length.setCurrentIndex(length.findText("30"))
        count.setValue(2)
        dlg.accept()

    QtCore.QTimer.singleShot(300, drive)
    Gui.runCommand("WQ_StandardParts")
    pump(0.5)
    assert seen["nut_len_enabled"] is False
    assert seen["lengths"] == stdparts.lengths("ISO4017", "M8")
    bolts = [o for o in asm.Group if getattr(o, "WQStandardPart", "") == "ISO 4017 M8×30"]
    assert len(bolts) == 2


# ---------------------------------------------------------------- 智能扣件
HOLES = [(-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)]


def _plates(doc, asm, d=9.0):
    """两块 60 × 60 × 10 的板叠在一起（z 0–10、10–20），各有 4 个 Φd 通孔；都接地。"""
    import FreeCAD
    import JointObject
    import Part

    from wenquest import mates

    V = FreeCAD.Vector
    out = []
    for i, z in enumerate((0.0, 10.0)):
        s = Part.makeBox(60, 60, 10, V(-30, -30, z))
        for x, y in HOLES:
            s = s.cut(Part.makeCylinder(d / 2, 10, V(x, y, z)))
        p = doc.addObject("Part::Feature", "Plate%d" % (i + 1))
        p.Shape = s
        asm.addObject(p)
        out.append(p)
    doc.recompute()
    for p in out:
        g = mates.joint_group(asm).newObject("App::FeaturePython", "Ground")
        JointObject.GroundedJoint(g, p)
    doc.recompute()
    return out


def test_iso273_table_from_freecad_hole_feature():
    from wenquest import smartfast

    t = smartfast.iso273()
    assert t["M8"] == {"Fine": 8.4, "Medium": 9.0, "Coarse": 10.0}
    assert smartfast.size_from_clearance(9.0)[0] == ("M8", "Medium")
    assert ("M8", "Fine") in smartfast.size_from_clearance(8.4)


def test_smart_fasteners_plan_two_plates():
    """两块 10 mm 板、4 个 Φ9 光孔：认出 4 处 M8（ISO 273 中等），夹紧 20；
    最短长度 = 20 + 垫圈厚 + 螺母高 + 2 个螺距（都从插件表读），取第一个不短于它的标准长度。"""
    from wenquest import smartfast, stdparts

    _need_plugin()
    doc = new_doc()
    asm = _asm(doc)
    _plates(doc, asm)
    items = smartfast.plan(asm)
    assert len(items) == 4 and all(it["ok"] for it in items)
    P = float(stdparts.table_row("ISO4017", "M8")["P"])
    h = float(stdparts.table_row("ISO7089", "M8")["h"])
    m = float(stdparts.table_row("ISO4032", "M8")["m"])
    need = 20 + h + m + 2 * P
    first = [x for x in stdparts.lengths("ISO4017", "M8") if float(x) >= need][0]
    for it in items:
        assert it["size"] == "M8" and it["fit"] == "Medium"
        assert abs(it["clamp"] - 20.0) < 1e-9 and abs(it["min_length"] - need) < 1e-9
        assert it["length"] == first
    assert sorted((round(it["point"].x, 6), round(it["point"].y, 6), round(it["point"].z, 6)) for it in items) == \
        sorted((x, y, 20.0) for x, y in HOLES)
    assert "M8" in smartfast.describe(items[0]) and first in smartfast.describe(items[0])


def test_smart_fasteners_unmatched_and_blind_holes_are_listed_not_added():
    """孔径 9.3（不在 ISO 273 表里）：列出来、标“不装”；盲孔也列出来。"""
    import FreeCAD
    import Part

    from wenquest import smartfast

    _need_plugin()
    doc = new_doc()
    asm = _asm(doc)
    _plates(doc, asm, d=9.3)
    blind = doc.addObject("Part::Feature", "BlindBlock")
    blind.Shape = Part.makeBox(20, 20, 10, FreeCAD.Vector(100, 0, 0)).cut(
        Part.makeCylinder(4.5, 6, FreeCAD.Vector(110, 10, 4)))
    asm.addObject(blind)
    doc.recompute()
    items = smartfast.plan(asm)
    assert len(items) == 5 and not any(it["ok"] for it in items)
    assert sum(1 for it in items if it["stack"] is None) == 1  # 盲孔


def test_smart_fasteners_confirm_then_add_with_mates():
    """列清单 → 点“装上” → 4 套螺栓、垫圈、螺母装在孔里：螺栓头贴上板、垫圈贴下板、螺母贴垫圈，
    轴线和孔对齐（误差 < 1e-6 mm）；每件一个转动配合，解算后不动；取消就什么都不装。"""
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import smartfast, stdparts

    _need_plugin()
    V = FreeCAD.Vector
    doc = new_doc()
    asm = _asm(doc)
    _plates(doc, asm)
    keep = dict(smartfast.ASK)
    shown = []
    try:
        smartfast.ASK["confirm"] = lambda items: shown.append(items) or False  # 先取消
        Gui.runCommand("WQ_SmartFasteners")
        assert len(shown[0]) == 4 and not [o for o in asm.Group if getattr(o, "WQSmartFastener", False)]
        smartfast.ASK["confirm"] = lambda items: True
        Gui.runCommand("WQ_SmartFasteners")
    finally:
        smartfast.ASK.clear()
        smartfast.ASK.update(keep)
    pump(0.3)
    added = [o for o in asm.Group if getattr(o, "WQSmartFastener", False)]
    assert len(added) == 12
    h = float(stdparts.table_row("ISO7089", "M8")["h"])
    for x, y in HOLES:
        here = [o for o in added if abs(o.Placement.Base.x - x) < 1e-6 and abs(o.Placement.Base.y - y) < 1e-6]
        assert len(here) == 3
        for o in here:
            ax = o.Placement.Rotation.multVec(V(0, 0, 1))
            assert abs(abs(ax.z) - 1) < 1e-9  # 轴线竖直，和孔平行
        bolt = [o for o in here if o.Type == "ISO4017"][0]
        washer = [o for o in here if o.Type == "ISO7089"][0]
        nut = [o for o in here if o.Type == "ISO4032"][0]
        assert abs(bolt.Placement.Base.z - 20.0) < 1e-6 and bolt.Placement.Rotation.multVec(V(0, 0, 1)).z > 0
        assert abs(washer.Placement.Base.z) < 1e-6 and washer.Placement.Rotation.multVec(V(0, 0, 1)).z < 0
        assert abs(nut.Placement.Base.z + h) < 1e-6
        # 螺栓杆穿过两块板：杆的最低点在螺母下面
        assert bolt.Shape.BoundBox.ZMin < nut.Shape.BoundBox.ZMin + 1e-6
    joints = [o for o in asm.Group if o.Name.startswith("Joints")][0].Group
    revs = [j for j in joints if getattr(j, "JointType", "") == "Revolute"]
    assert len(revs) == 12
