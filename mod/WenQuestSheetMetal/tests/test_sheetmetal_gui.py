# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 WenQuest
"""问渠钣金扩展（细则-对标SW-5 第 2 步）：钣金页的命令在问渠里能用，数值和手算对照。

在 FreeCAD 界面里跑：WQ_ADDONS=<放钣金插件的文件夹> run_gui.py（问渠的测试启动器会把本文件夹加进来）。
"""

import math
import time

import pytest

pytestmark = pytest.mark.gui
V = None
T, R = 2.0, 2.0


def pump(seconds=0.3):
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    end = time.time() + seconds
    while time.time() < end:
        QtWidgets.QApplication.processEvents()


@pytest.fixture(autouse=True)
def _doc():
    global V
    import FreeCAD
    import FreeCADGui

    V = FreeCAD.Vector
    for n in list(FreeCAD.listDocuments()):
        FreeCAD.closeDocument(n)
    doc = FreeCAD.newDocument("SM")
    FreeCADGui.activeDocument().activeView()
    pump(0.2)
    yield doc
    for n in list(FreeCAD.listDocuments()):
        FreeCAD.closeDocument(n)
    pump(0.2)


def _sketch(doc, pts, closed=False, z=0.0, name="Sketch"):
    import Part

    sk = doc.addObject("Sketcher::SketchObject", name)
    sk.Placement.Base = V(0, 0, z)
    n = len(pts) if closed else len(pts) - 1
    for i in range(n):
        sk.addGeometry(Part.LineSegment(V(*pts[i], 0), V(*pts[(i + 1) % len(pts)], 0)))
    doc.recompute()
    return sk


def _plane_face(shape, zval):
    for i, f in enumerate(shape.Faces, 1):
        bb = f.BoundBox
        if f.Surface.__class__.__name__ == "Plane" and abs(bb.ZMin - zval) < 1e-6 and bb.ZLength < 1e-9:
            return f"Face{i}"
    raise LookupError(zval)


def _commands_registered():
    import FreeCADGui as Gui

    if Gui.Command.get("SheetMetal_AddBase") is None:
        pytest.skip("没带钣金插件")


def test_commands_registered_at_startup_without_switching_workbench():
    import FreeCADGui as Gui
    from wqsheetmetal import commands

    _commands_registered()
    for c in ["SheetMetal_AddBase", "SheetMetal_AddWall", "SheetMetal_AddHem", "SheetMetal_AddFoldWall",
              "SheetMetal_FromSolid", "SheetMetal_AddBend", "SheetMetal_AddJunction", "SheetMetal_Unfold",
              "SheetMetal_AddCornerRelief", "SheetMetal_Forming", "WQ_SheetMetalJog"]:
        assert Gui.Command.get(c) is not None, c
    assert commands.FAILED == {}


def test_base_flange_task_panel_spin_boxes_take_effect(_doc):
    """基体法兰的任务面板（钣金插件自己的）：在厚度、内半径、长度框里填数，零件跟着变（12-11 查出：PySide6 6.12 上
    数字框的 valueChanged 接不上，填了不生效；问渠按 valueChanged(double) 重接）。L 形草图外边 50、30，厚 2、R 2、宽 20、里侧。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    _commands_registered()
    sk = _sketch(_doc, [(0, 30), (0, 0), (50, 0)])
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(_doc.Name, sk.Name)
    Gui.runCommand("SheetMetal_AddBase")
    pump(0.5)
    try:
        b = [o for o in _doc.Objects if hasattr(o, "BendSide")][0]

        def box(name):
            return [w for w in W.QApplication.allWidgets() if w.objectName() == name and w.isVisible()][0]

        for name, v in (("spinThickness", 2.0), ("spinRadius", 2.0), ("spinLength", 20.0)):
            sb = box(name)
            assert sb.metaObject().className() == "Gui::QuantitySpinBox"
            sb.setProperty("rawValue", v)
            pump(0.1)
        box("comboBendPlane").setCurrentIndex(1)  # 外部 / 里侧 / 居中
        pump(0.2)
        assert (b.Thickness.Value, b.Radius.Value, b.Length.Value, b.BendSide) == (T, R, 20.0, "Inside")
        _doc.recompute()
        bb = b.Shape.BoundBox
        assert (round(bb.XLength, 6), round(bb.YLength, 6), round(bb.ZLength, 6)) == (50.0, 30.0, 20.0)
    finally:
        Gui.Control.closeDialog()
        pump(0.2)


def test_base_flange_inside_keeps_sketch_outer_size(_doc):
    """L 形基体法兰，折弯在里侧（Inside）：外形就是草图 50 × 30，厚 2，宽 20。"""
    import SheetMetalBaseCmd

    _commands_registered()
    sk = _sketch(_doc, [(0, 30), (0, 0), (50, 0)])
    b = _doc.addObject("Part::FeaturePython", "BaseFlange")
    SheetMetalBaseCmd.SMBaseBend(b, sk)
    b.BendSide, b.Radius, b.Thickness, b.Length = "Inside", R, T, 20.0
    _doc.recompute()
    bb = b.Shape.BoundBox
    assert b.Shape.isValid()
    assert (round(bb.XLength, 6), round(bb.YLength, 6), round(bb.ZLength, 6)) == (50.0, 30.0, 20.0)
    # 体积：两段直板 + 一个 90° 圆角环，宽 20
    straight = (50 - T - R) + (30 - T - R)
    vol = (straight * T + math.pi / 4 * ((R + T) ** 2 - R ** 2)) * 20
    assert abs(b.Shape.Volume - vol) < 1e-6


def test_edge_flange_90_height_30(_doc):
    """平板 50 × 30 × 2，右边线上边线法兰 90°、内半径 2、腿长 30（材料在外）：
    外形 = 50 + R + T = 54 宽，高 = T + R + 30 = 34；体积 = 板 + 1/4 圆环 + 腿。"""
    import SheetMetalBaseCmd
    import SheetMetalCmd

    _commands_registered()
    sk = _sketch(_doc, [(0, 0), (50, 0), (50, 30), (0, 30)], closed=True)
    b = _doc.addObject("Part::FeaturePython", "Plate")
    SheetMetalBaseCmd.SMBaseBend(b, sk)
    b.Thickness, b.Radius = T, R
    _doc.recompute()
    edge = [("Edge%d" % i) for i, e in enumerate(b.Shape.Edges, 1)
            if abs(e.BoundBox.XMin - 50) < 1e-6 and e.BoundBox.XLength < 1e-9 and abs(e.BoundBox.ZMin - T) < 1e-6
            and e.BoundBox.ZLength < 1e-9][0]
    w = _doc.addObject("Part::FeaturePython", "EdgeFlange")
    SheetMetalCmd.SMBendWall(w, b, [edge])
    w.radius, w.length, w.angle = R, 30.0, 90.0
    _doc.recompute()
    s = w.Shape
    assert w.BendType == "Material Outside" and w.LengthSpec == "Leg"
    assert s.isValid()
    bb = s.BoundBox
    assert (round(bb.XLength, 6), round(bb.YLength, 6), round(bb.ZLength, 6)) == (50 + R + T, 30.0, T + R + 30)
    vol = 50 * 30 * T + math.pi / 4 * ((R + T) ** 2 - R ** 2) * 30 + 30 * T * 30
    assert abs(s.Volume - vol) < 1e-6


def _plate(doc):
    import Part

    pl = doc.addObject("Part::Feature", "Plate")
    pl.Shape = Part.makeBox(100, 40, T)
    sk = _sketch(doc, [(40, -5), (40, 45)], z=T, name="JogLine")
    return pl, sk


@pytest.mark.parametrize("down,flip", [(False, False), (True, False), (False, True), (True, True)])
def test_jog_offset_exact(_doc, down, flip):
    """转折：板 100 × 40 × 2，x = 40 一条线，转折量 10、R2、K0.5：两段平行板面错开 10.000，体积不变（K=0.5 中性层在中间）。"""
    from wqsheetmetal import jog

    _commands_registered()
    pl, sk = _plate(_doc)
    j = jog.jog(pl, _plane_face(pl.Shape, T), sk, 10.0, R, 0.5, down)
    j.FlipSide = flip
    _doc.recompute()
    s = j.Shape
    assert s.isValid() and "Invalid" not in j.State
    flats = sorted({round(f.BoundBox.ZMin, 7) for f in s.Faces
                    if f.Surface.__class__.__name__ == "Plane" and f.BoundBox.ZLength < 1e-9})
    # 原来的上下表面 0、2，加上转折后那段的上下表面 ±10
    assert flats == ([-10.0, -8.0, 0.0, 2.0] if down else [0.0, 2.0, 10.0, 12.0])
    assert abs(s.Volume - 100 * 40 * T) < 1e-6
    # 不动的那一段（z = 0 的下表面）在基准线哪一侧：翻转后换边
    fixed = [f.BoundBox for f in s.Faces if f.Surface.__class__.__name__ == "Plane"
             and abs(f.BoundBox.ZMin) < 1e-9 and f.BoundBox.ZLength < 1e-9]
    assert len(fixed) == 1
    assert (round(fixed[0].XMin, 6), round(fixed[0].XMax, 6)) == ((40.0, 100.0) if flip else (0.0, 40.0))


def test_jog_command_from_selection(_doc):
    """命令：选板面 + 草图，填转折量（测试里替换对话框），建出转折。"""
    import FreeCADGui as Gui
    from wqsheetmetal import commands

    _commands_registered()
    pl, sk = _plate(_doc)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(_doc.Name, pl.Name, _plane_face(pl.Shape, T))
    Gui.Selection.addSelection(_doc.Name, sk.Name)
    keep = commands.ASK["numbers"]
    commands.ASK["numbers"] = lambda title, fields: [7.5, 1.0, 0.4]
    try:
        assert Gui.Command.get("WQ_SheetMetalJog").isActive()
        Gui.runCommand("WQ_SheetMetalJog")
    finally:
        commands.ASK["numbers"] = keep
    j = [o for o in _doc.Objects if getattr(o, "WQType", "") == "WQJog"][0]
    assert j.Label == "转折" and abs(j.Offset.Value - 7.5) < 1e-12
    zs = {round(f.BoundBox.ZMin, 7) for f in j.Shape.Faces
          if f.Surface.__class__.__name__ == "Plane" and f.BoundBox.ZLength < 1e-9}
    assert zs == {0.0, 2.0, 7.5, 9.5}


def test_open_box_to_sheet_metal_unfolds_flat(_doc):
    """转换到钣金：60 × 40 × 30 方盒实体，去掉顶面、四条竖边裂开，厚 2：展开后是平板，厚度 2.000，体积不变（K=0.5）。"""
    import SheetMetalFromSolid
    import SheetMetalUnfoldCmd

    _commands_registered()
    bx = _doc.addObject("Part::Box", "Box")
    bx.Length, bx.Width, bx.Height = 60, 40, 30
    _doc.recompute()
    top = _plane_face(bx.Shape, 30)
    vert = ["Edge%d" % i for i, e in enumerate(bx.Shape.Edges, 1) if e.BoundBox.ZLength > 29]
    assert len(vert) == 4
    f = _doc.addObject("Part::FeaturePython", "FromSolid")
    SheetMetalFromSolid.SMFromSolid(f, bx, [top] + vert)
    f.Thickness, f.Radius = T, 1.0
    _doc.recompute()
    s = f.Shape
    assert s.isValid() and "Invalid" not in f.State
    bottom = max((i for i, fc in enumerate(s.Faces, 1) if fc.Surface.__class__.__name__ == "Plane"
                  and abs(fc.normalAt(0, 0).z) > 0.99), key=lambda i: s.Faces[i - 1].Area)
    u = _doc.addObject("Part::FeaturePython", "Unfold")
    SheetMetalUnfoldCmd.SMUnfold(u, f, ["Face%d" % bottom])
    u.KFactor = 0.5
    _doc.recompute()
    assert "Invalid" not in u.State and not u.Shape.isNull()
    assert abs(u.Shape.BoundBox.ZLength - T) < 1e-6
    assert abs(u.Shape.Volume - s.Volume) < 1e-6
    # 每个面都是平面，只有两个方向（上、下表面）+ 侧面竖直
    for fc in u.Shape.Faces:
        assert fc.Surface.__class__.__name__ == "Plane"


# ---------------------------------------------------------------- 第 3 步：展开与折弯计算（7.2、7.3）
L_FLAT = (50 - T - R) + (30 - T - R) + math.pi / 2 * (R + 0.5 * T)  # 76.712


def _l_bracket(doc):
    """L 形件：T = 2、R = 2、两外边 50、30（里侧折弯，外形就是草图），宽 20。返回 (零件, 50 那边的里侧面)。"""
    import SheetMetalBaseCmd

    sk = _sketch(doc, [(0, 30), (0, 0), (50, 0)])
    b = doc.addObject("Part::FeaturePython", "Bracket")
    SheetMetalBaseCmd.SMBaseBend(b, sk)
    b.BendSide, b.Radius, b.Thickness, b.Length = "Inside", R, T, 20.0
    doc.recompute()
    # 50 那边的里侧面：法向 +Y、在 y = T 处
    face = [("Face%d" % i) for i, f in enumerate(b.Shape.Faces, 1) if f.Surface.__class__.__name__ == "Plane"
            and abs(f.BoundBox.YMin - T) < 1e-6 and f.BoundBox.YLength < 1e-9][0]
    return b, face


def _flat_length(fp):
    bb = fp.Shape.BoundBox
    return max(bb.XLength, bb.YLength)


def test_bendcalc_formulas():
    from wqsheetmetal import bendcalc

    th = math.pi / 2
    assert abs(bendcalc.allowance(th, 2, 2, 0.5) - math.pi / 2 * 3) < 1e-12
    k = bendcalc.k_from_deduction(4.0, 2, 2)
    assert abs(k - (2 * 4 * 1 - 4 - math.pi / 2 * 2) / (math.pi / 2 * 2)) < 1e-12
    assert abs(k - 0.273) < 0.001
    assert abs(bendcalc.deduction(th, 2, 2, k) - 4.0) < 1e-12  # 来回换一致
    assert abs(bendcalc.k_from_allowance(bendcalc.allowance(th, 3, 1.5, 0.42), 3, 1.5) - 0.42) < 1e-12
    with pytest.raises(ValueError):
        bendcalc.k_factor("BD", 20.0, 2, 2)  # 折弯扣除太大：K < 0


def test_flat_pattern_k_factor(_doc):
    """L 形件 K = 0.5：展开长 = 46 + 26 + π/2·3 = 76.712；平板厚 2.000；一道折弯，注释 向上 90° R2。"""
    from wqsheetmetal import commands, flat

    _commands_registered()
    b, face = _l_bracket(_doc)
    fp = flat.flat_pattern(b, face, "K", 0.5)
    assert "Invalid" not in fp.State
    assert abs(_flat_length(fp) - L_FLAT) < 1e-6 and abs(L_FLAT - 76.712) < 5e-4
    bb = fp.Shape.BoundBox
    assert abs(bb.ZLength - T) < 1e-9 and abs(bb.ZMax) < 1e-9 and abs(min(bb.XLength, bb.YLength) - 20) < 1e-9
    assert abs(fp.Thickness.Value - T) < 1e-9
    assert list(fp.BendNotes) == [commands.tr("向上 90° R2", "UP 90° R2")]
    # 折弯线在两段直板之间、正好在折弯区中间：离短边 26 + BA/2
    p, q, _n = flat.bends_of(fp)[0]
    ba = math.pi / 2 * (R + 0.5 * T)
    along = abs((p - V(bb.XMin, bb.YMin, 0)).x) if bb.XLength > bb.YLength else abs((p - V(bb.XMin, bb.YMin, 0)).y)
    assert min(abs(along - (26 + ba / 2)), abs(along - (46 + ba / 2))) < 1e-6
    assert abs((q - p).Length - 20) < 1e-6


def test_flat_pattern_bend_deduction(_doc):
    """填折弯扣除 BD = 4.0：K = 0.273（误差 < 0.001），展开长 = 50 + 30 − 4 = 76.000。填折弯余量 BA 同理。"""
    from wqsheetmetal import bendcalc, flat

    _commands_registered()
    b, face = _l_bracket(_doc)
    fp = flat.flat_pattern(b, face, "BD", 4.0)
    assert abs(fp.UsedKFactor - 0.273) < 0.001
    assert abs(fp.UsedKFactor - bendcalc.k_from_deduction(4.0, R, T)) < 1e-12  # 内半径从零件上量出来 = 2
    assert abs(_flat_length(fp) - 76.0) < 1e-6
    ba = 3.5
    fp2 = flat.flat_pattern(b, face, "BA", ba)
    assert abs(_flat_length(fp2) - (46 + 26 + ba)) < 1e-6


def test_bend_table_switches_material(_doc):
    """折弯表：两行（测试数据）。零件和平板型式连到表；换一行，板厚、内半径、K 跟着变，展开长按新值。"""
    from wqsheetmetal import flat

    _commands_registered()
    b, face = _l_bracket(_doc)
    tb = flat.new_table(_doc, [("冷轧钢", 2, 2, 0.5, None, None), ("测试材料B", 1.5, 1.5, None, None, 3.2)])
    assert list(tb.getEnumerationsOfProperty("Material")) == ["冷轧钢 2 mm", "测试材料B 1.5 mm"]
    fp = flat.flat_pattern(b, face, "K", 0.3)
    bound = flat.bind_table(tb, [b, fp])
    assert sorted(bound) == sorted([b.Name + ".Thickness", b.Name + ".Radius", fp.Name + ".KFactor", fp.Name + ".Radius"])
    tb.Material = "冷轧钢 2 mm"
    _doc.recompute()
    assert abs(_flat_length(fp) - L_FLAT) < 1e-6
    tb.Material = "测试材料B 1.5 mm"
    _doc.recompute()
    T2, R2 = 1.5, 1.5
    K2 = (3.2 / (math.pi / 2) - R2) / T2  # 这一行填的是折弯余量 3.2
    assert abs(b.Thickness.Value - T2) < 1e-12 and abs(b.Radius.Value - R2) < 1e-12
    assert abs(tb.KFactor - K2) < 1e-12 and abs(fp.UsedKFactor - K2) < 1e-12
    # 外形还是 50 × 30（里侧折弯）：展开长 = (50 − 3) + (30 − 3) + 3.2
    assert abs(_flat_length(fp) - (47 + 27 + 3.2)) < 1e-6
    assert list(fp.BendNotes)[0].endswith("90° R1.5")


def test_flat_pattern_drawing_view(_doc):
    """工程图里放平板型式视图：折弯线条数 = 折弯数，细点画线；每道折弯一条注释，放在折弯线旁边。"""
    import os

    from wqsheetmetal import commands, flat

    _commands_registered()
    b, face = _l_bracket(_doc)
    fp = flat.flat_pattern(b, face, "K", 0.5)
    page = _doc.addObject("TechDraw::DrawPage", "Page")
    tm = _doc.addObject("TechDraw::DrawSVGTemplate", "Template")
    import FreeCAD

    tm.Template = os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Templates", "ISO", "A4_Landscape_blank.svg")
    page.Template = tm
    v, notes = flat.flat_view(page, fp, 150, 100, 1.0)
    assert len(v.getVisibleEdges()) == 4 + 1  # 平板外轮廓 4 条 + 折弯线（装饰线也算可见边）
    ces = [v.getCosmeticEdge(t) for t in [c.Tag for c in v.CosmeticEdges]] if hasattr(v.CosmeticEdges[0], "Tag") \
        else [v.getCosmeticEdge(t) for t in v.CosmeticEdges]
    assert len(ces) == 1 == len(notes)
    assert ces[0].Format["style"] == flat.BEND_STYLE and abs(ces[0].Format["weight"] - flat.THIN) < 1e-9
    assert list(notes[0].Text) == [commands.tr("向上 90° R2", "UP 90° R2")]
    # 注释在折弯线中点旁边（图纸坐标，离线 < 10 mm），文字和线平行
    ce = ces[0]
    mid = (ce.Start + ce.End) * 0.5
    px, py = float(v.X) + mid.x, float(v.Y) + mid.y
    assert math.hypot(float(notes[0].X) - px, float(notes[0].Y) - py) < 10
    d = ce.End - ce.Start
    assert abs(abs(math.cos(math.radians(float(notes[0].Rotation)) - math.atan2(d.y, d.x))) - 1) < 1e-6


def test_flat_pattern_dxf(_doc, tmp_path):
    """平板型式出 DXF：外轮廓 4 条线（OUTLINE 层），折弯线 1 条（BEND 层），长度和平板一致。"""
    from wqsheetmetal import flat

    _commands_registered()
    b, face = _l_bracket(_doc)
    fp = flat.flat_pattern(b, face, "K", 0.5)
    path = str(tmp_path / "flat.dxf")
    assert flat.export_dxf(fp, path) == 5
    txt = open(path, encoding="ascii").read().split("\n")
    assert txt[-2] == "EOF"
    pairs = list(zip(txt[0:-1:2], txt[1::2]))  # (组码, 值)
    ents, cur = [], None
    for code, val in pairs:
        if code == "0":
            cur = {"kind": val} if val in ("LINE", "CIRCLE", "ARC") else None
            if cur is not None:
                ents.append(cur)
        elif cur is not None:
            cur[code] = val
    assert sorted((e["kind"], e["8"]) for e in ents) == sorted([("LINE", "OUTLINE")] * 4 + [("LINE", "BEND")])
    lens = sorted(round(math.hypot(float(e["11"]) - float(e["10"]), float(e["21"]) - float(e["20"])), 6) for e in ents)
    assert lens == sorted([20.0, 20.0, 20.0, round(L_FLAT, 6), round(L_FLAT, 6)])


def test_flat_commands_from_selection(_doc, tmp_path):
    """命令区按钮：选面 → 平板型式（填折弯扣除）；选零件 → 折弯表（新建，填第一行）；选平板型式 → 工程图、导出 DXF。"""
    import FreeCADGui as Gui

    from wqsheetmetal import commands, flat

    _commands_registered()
    b, face = _l_bracket(_doc)
    keep = dict(commands.ASK)
    told = []
    try:
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(_doc.Name, b.Name, face)
        commands.ASK["form"] = lambda title, fields: [1, 4.0]  # 第 2 种填法：折弯扣除 4.0
        assert Gui.Command.get("WQ_SheetMetalFlatPattern").isActive()
        Gui.runCommand("WQ_SheetMetalFlatPattern")
        fp = [o for o in _doc.Objects if getattr(o, "WQType", "") == flat.FlatPattern.TYPE][0]
        assert fp.BendRule == "BD" and abs(_flat_length(fp) - 76.0) < 1e-6
        # 折弯表：新建一张，第一行 测试材料A、T2、R2、K0.5，零件和平板型式都连上
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(_doc.Name, b.Name)
        Gui.Selection.addSelection(_doc.Name, fp.Name)
        commands.ASK["form"] = lambda title, fields: ["测试材料A", 2.0, 2.0, 0.5]
        commands.ASK["tell"] = told.append
        Gui.runCommand("WQ_SheetMetalBendTable")
        tb = [o for o in _doc.Objects if getattr(o, "WQType", "") == flat.BendTable.TYPE][0]
        assert tb.Material == "测试材料A 2 mm" and told
        assert fp.BendRule == "K" and abs(fp.UsedKFactor - 0.5) < 1e-12 and abs(_flat_length(fp) - L_FLAT) < 1e-6
        # 工程图
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(_doc.Name, fp.Name)
        Gui.runCommand("WQ_SheetMetalFlatDrawing")
        pump(0.5)
        views = [o for o in _doc.Objects if o.TypeId == "TechDraw::DrawViewPart"]
        notes = [o for o in _doc.Objects if o.TypeId == "TechDraw::DrawViewAnnotation"]
        assert len(views) == 1 and len(notes) == 1 and float(views[0].Scale) == 2.0  # 76.7 × 20 放 A4：2:1 正好放得下
        # DXF
        path = str(tmp_path / "cmd.dxf")
        commands.ASK["save"] = lambda *a: path
        Gui.runCommand("WQ_SheetMetalExportDXF")
        assert open(path, encoding="ascii").read().rstrip().endswith("EOF")
    finally:
        commands.ASK.clear()
        commands.ASK.update(keep)


def test_fit_scale_picks_standard_ratio():
    from wqsheetmetal import commands

    assert commands.fit_scale(76.7, 20, 297, 210) == 2  # 153 × 40 < 70 % 的 A4
    assert commands.fit_scale(300, 100, 297, 210) == 1 / 2
    assert commands.fit_scale(20, 10, 297, 210) == 10


# ---------------------------------------------------------------- 第 4 步：成形工具（7.4）
def _sheet(doc):
    """平板 100 × 60 × 2：上表面 z = 2（冲的面），下表面 z = 0。"""
    import Part

    pl = doc.addObject("Part::Feature", "Sheet")
    pl.Shape = Part.makeBox(100, 60, T)
    return pl, _plane_face(pl.Shape, T)


def _planes(shape, normal):
    """法向和 normal 平行的平面的位置（沿 normal）。"""
    out = set()
    for f in shape.Faces:
        if f.Surface.__class__.__name__ != "Plane":
            continue
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        if abs(abs(n.dot(normal)) - 1) < 1e-9:
            out.add(round(f.CenterOfMass.dot(normal), 7))
    return sorted(out)


def _radii(shape, kind="Cylinder"):
    return sorted({round(f.Surface.Radius, 7) for f in shape.Faces if f.Surface.__class__.__name__ == kind})


def test_dimple(_doc):
    """圆凸台 D10 H3（直壁）：板面上内径 10、外径 14，凸出板底面 3.000；板厚处处 2：底 z = −1 / −3，壁 R5 / R7；
    体积 = 板 + 壁 π·H·((r + T)² − r²)。"""
    from wqsheetmetal import forming

    _commands_registered()
    pl, top = _sheet(_doc)
    o = forming.forming(pl, top, "Dimple", Diameter=10.0, Height=3.0)
    s = o.Shape
    assert s.isValid() and len(s.Solids) == 1 and abs(o.Thickness.Value - T) < 1e-9
    assert abs(s.BoundBox.ZMin - (0 - 3.0)) < 1e-9
    assert _radii(s) == [5.0, 7.0]
    assert _planes(s, V(0, 0, 1)) == [-3.0, -1.0, 0.0, 2.0]
    r = 5.0
    assert abs(s.Volume - (100 * 60 * T + math.pi * 3.0 * ((r + T) ** 2 - r ** 2))) < 1e-6


def test_flanged_hole(_doc):
    """翻边孔 D10、翻边高 4：孔径 10，翻边凸出板底面 4，壁厚 2（R5 / R7）；
    体积 = 板 − 孔 πr²T + 翻边 π((r + T)² − r²)·H。"""
    from wqsheetmetal import forming

    _commands_registered()
    pl, top = _sheet(_doc)
    o = forming.forming(pl, top, "FlangedHole", Diameter=10.0, Height=4.0)
    s = o.Shape
    assert s.isValid() and len(s.Solids) == 1
    assert abs(s.BoundBox.ZMin + 4.0) < 1e-9 and _radii(s) == [5.0, 7.0]
    r = 5.0
    assert abs(s.Volume - (100 * 60 * T - math.pi * r * r * T + math.pi * ((r + T) ** 2 - r * r) * 4.0)) < 1e-6
    # 是通孔：沿轴线的一条线不碰实体
    import Part

    assert Part.makeLine(V(50, 30, -10), V(50, 30, 10)).common(s).Length < 1e-9


def test_louver(_doc):
    """百叶窗 L30 W8 H4：开口那一边敞着，两端封住；百叶片厚 2（斜面内外两面相距 2），两端壁厚 2（x = 35/33、65/67）；
    体积按截面算：板 + (L + 2T)·（截面在板外的面积） − 冲头 L·W·H/2。"""
    from wqsheetmetal import forming

    _commands_registered()
    pl, top = _sheet(_doc)
    L, W, H = 30.0, 8.0, 4.0
    o = forming.forming(pl, top, "Louver", Length=L, Width=W, Height=H)
    s = o.Shape
    assert s.isValid() and len(s.Solids) == 1
    norm = math.hypot(W, H)
    nrm = V(0, -H / norm, -W / norm)
    ramp = _planes(s, nrm)
    # 斜面内表面过铰边 (y = 26, z = 2)，外表面再远 T
    inner = V(50, 30 - W / 2, T).dot(nrm)
    assert round(inner, 7) in ramp and round(inner + T, 7) in ramp
    assert _planes(s, V(1, 0, 0)) == [0.0, 33.0, 35.0, 65.0, 67.0, 100.0]
    # 截面（y, z，以板面中心为原点、板面 z = 0）：板外（z < −T）那块是 (4, −2)、B(4, −4)、B'、A''
    B = (W / 2, -H)
    B1 = (B[0] + nrm.y * T, B[1] + nrm.z * T)
    t = (-T - B1[1]) / (H / norm)
    A2 = (B1[0] - W / norm * t, -T)
    poly = [(W / 2, -T), B, B1, A2]
    area = abs(sum(poly[i][0] * poly[i - 1][1] - poly[i - 1][0] * poly[i][1] for i in range(4))) / 2
    assert abs(s.Volume - (100 * 60 * T + (L + 2 * T) * area - L * W * H / 2)) < 1e-6
    # 开口：从开口外侧沿 −Y 方向看进去是空的（开口上沿 z = 2 和百叶片边沿 z = −2 之间）
    import Part

    assert Part.makeLine(V(50, 30 + W / 2 - 0.5, -0.5), V(50, 30 + W / 2 - 0.5, 1.5)).common(s).Length < 1e-9


def test_rib(_doc):
    """长条加强筋 L30 r3：凸出板底面 3，外表面离中心线处处 r + T = 5、内表面 3（厚度 2）。"""
    from wqsheetmetal import forming

    _commands_registered()
    pl, top = _sheet(_doc)
    o = forming.forming(pl, top, "Rib", Length=30.0, RibRadius=3.0)
    s = o.Shape
    assert s.isValid() and len(s.Solids) == 1
    assert abs(s.BoundBox.ZMin + 3.0) < 1e-9
    import Part

    axis = Part.makeLine(V(35, 30, T), V(65, 30, T))  # 两端半球中心之间，在冲的面上
    curved = [f for f in s.Faces if f.Surface.__class__.__name__ in ("Cylinder", "Sphere", "SurfaceOfRevolution")]
    assert curved
    rs = set()
    for f in curved:
        for u, v in f.getUVNodes() if hasattr(f, "getUVNodes") else []:
            rs.add(round(axis.distToShape(Part.Vertex(f.valueAt(u, v)))[0], 6))
        rs.add(round(axis.distToShape(Part.Vertex(f.CenterOfMass if f.isInside(f.CenterOfMass, 1e-6, True)
                                                 else f.Vertexes[0].Point))[0], 6))
    assert rs <= {3.0, 5.0}, rs


def test_forming_at_sketch_points(_doc):
    """草图里三个点：冲三个圆凸台，体积 = 板 + 3 × 一个的壁。"""
    import Part

    from wqsheetmetal import forming

    _commands_registered()
    pl, top = _sheet(_doc)
    sk = _doc.addObject("Sketcher::SketchObject", "Points")
    sk.Placement.Base = V(0, 0, T)
    for x, y in ((20, 20), (50, 30), (80, 40)):
        sk.addGeometry(Part.Point(V(x, y, 0)))
    _doc.recompute()
    o = forming.forming(pl, top, "Dimple", Diameter=10.0, Height=3.0, Points=sk)
    r = 5.0
    assert abs(o.Shape.Volume - (100 * 60 * T + 3 * math.pi * 3.0 * ((r + T) ** 2 - r ** 2))) < 1e-6
    assert _radii(o.Shape) == [5.0, 7.0] and o.Shape.isValid()


def test_forming_command(_doc):
    """命令：选板面 → 选工具（百叶窗）→ 填尺寸和位置 → 冲在离面中心 (10, −5) 处，转 90°。"""
    import FreeCADGui as Gui

    from wqsheetmetal import commands, forming

    _commands_registered()
    pl, top = _sheet(_doc)
    keep = dict(commands.ASK)
    answers = [[1], [30.0, 8.0, 4.0, 10.0, -5.0, 90.0]]
    try:
        commands.ASK["form"] = lambda title, fields: answers.pop(0)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(_doc.Name, pl.Name, top)
        assert Gui.Command.get("WQ_SheetMetalFormingTool").isActive()
        Gui.runCommand("WQ_SheetMetalFormingTool")
    finally:
        commands.ASK.clear()
        commands.ASK.update(keep)
    o = [x for x in _doc.Objects if getattr(x, "WQType", "") == forming.Forming.TYPE][0]
    assert o.Tool == "Louver" and o.Label == commands.tr("百叶窗", "Louver")
    bb = o.Shape.BoundBox
    # 转 90° 后百叶窗沿 Y：两端壁外侧在 y = 30 − 5 ± (15 + 2)
    assert _planes(o.Shape, V(0, 1, 0))[1:-1][0] == round(25 - 17, 7) and abs(bb.ZMin) > T


def test_unfold_with_forming_records_plugin_rule(_doc):
    """展开带成形的零件（照实记录插件的规则）：成形区不展开，平板上留下冲头接触面那么大的孔
    （圆凸台 D10 → Φ10 孔，百叶窗 20 × 8 → 20 × 8 方孔）；其余照常：展开长 76.712 + 30（L 形件长边改 80）。"""
    from wqsheetmetal import flat, forming

    _commands_registered()
    import SheetMetalBaseCmd

    sk = _sketch(_doc, [(0, 30), (0, 0), (80, 0)])
    b = _doc.addObject("Part::FeaturePython", "Bracket80")
    SheetMetalBaseCmd.SMBaseBend(b, sk)
    b.BendSide, b.Radius, b.Thickness, b.Length = "Inside", R, T, 40.0
    _doc.recompute()

    def inner(shape):
        return [("Face%d" % i) for i, f in enumerate(shape.Faces, 1) if f.Surface.__class__.__name__ == "Plane"
                and abs(f.BoundBox.YMin - T) < 1e-6 and f.BoundBox.YLength < 1e-9 and f.Area > 500][0]

    length = L_FLAT + 30
    for kind, kw, hole in (("Dimple", {"Diameter": 10.0, "Height": 3.0}, math.pi * 25),
                           ("Louver", {"Length": 20.0, "Width": 8.0, "Height": 4.0}, 20 * 8)):
        o = forming.forming(b, inner(b.Shape), kind, OffsetX=15.0, **kw)
        fp = flat.flat_pattern(o, inner(o.Shape), "K", 0.5)
        assert abs(_flat_length(fp) - length) < 1e-6
        assert abs(fp.Shape.Volume - (length * 40 - hole) * T) < 1e-6, kind


# ---------------------------------------------------------------- 补丁版 FreeCAD 兼容（12-05）
def test_bend_direction_by_geometry_matches_plugin_on_unpatched_build(_doc):
    """折弯方向改成按几何判断（compat.py）：在没打补丁 03 的 FreeCAD 上和插件原来的判断逐个面一致（正反两个方向的面都比）。
    补丁版上插件原来的判断会把反向面判反（Eddie 电脑 12-05：方盒转钣金展开失败）。"""
    import Part
    import SheetMetalBaseCmd
    import SheetMetalFromSolid
    import SheetMetalNewUnfolder as NU

    from wqsheetmetal import compat

    _commands_registered()
    BD = NU.BendDirection

    def original(face):  # 插件 V0.8.22 原来的写法（照抄判断逻辑，用于对照）
        a, b = face.curvatureAt(0, 0)
        if a < 0 and abs(b) < 1e-7:
            return BD.DOWN if face.Orientation == "Forward" else BD.UP
        if b > 0 and abs(a) < 1e-7:
            return BD.UP if face.Orientation == "Forward" else BD.DOWN
        return None

    reversed_curv = _doc.addObject("Part::Feature", "Probe")
    reversed_curv.Shape = Part.makeCylinder(5, 10)
    f0 = reversed_curv.Shape.Faces[0]
    a0, b0 = f0.curvatureAt(0, 0)
    a1, b1 = f0.reversed().curvatureAt(0, 0)
    if (a0, b0) != (a1, b1):
        pytest.skip("这个 FreeCAD 打了补丁 03（反向面的曲率取反），没法和插件原来的判断对照")
    shapes = []
    sk = _sketch(_doc, [(0, 30), (0, 0), (50, 0), (50, 20)])
    for side in ("Inside", "Outside"):
        b = _doc.addObject("Part::FeaturePython", "U" + side)
        SheetMetalBaseCmd.SMBaseBend(b, sk)
        b.BendSide, b.Radius, b.Thickness, b.Length = side, R, T, 20.0
        _doc.recompute()
        shapes.append(b.Shape)
    bx = _doc.addObject("Part::Box", "Box")
    bx.Length, bx.Width, bx.Height = 60, 40, 30
    _doc.recompute()
    vert = ["Edge%d" % i for i, e in enumerate(bx.Shape.Edges, 1) if e.BoundBox.ZLength > 29]
    fs = _doc.addObject("Part::FeaturePython", "FromSolid")
    SheetMetalFromSolid.SMFromSolid(fs, bx, [_plane_face(bx.Shape, 30)] + vert)
    fs.Thickness, fs.Radius = T, 1.0
    _doc.recompute()
    shapes.append(fs.Shape)
    n = 0
    for sh in shapes:
        for f in sh.Faces:
            if f.Surface.__class__.__name__ != "Cylinder":
                continue
            for g in (f, f.reversed()):
                want = original(g)
                assert want is not None
                assert (BD.DOWN if compat.bend_direction_from_geometry(g) == "DOWN" else BD.UP) == want
                n += 1
    assert n >= 2 * (2 * 2 + 4 * 2)  # 两个 U 形件各 2 道折弯、方盒 4 道，每道内外两个面，正反各比一次
    cyl = [f for f in shapes[0].Faces if f.Surface.__class__.__name__ == "Cylinder"][0]
    assert compat.install() and NU.BendDirection.from_face(cyl) == original(cyl)


def test_edge_flange_two_adjacent_edges_auto_miter(_doc):
    """边线法兰一次选两条相邻边（插件自动斜接，最小间隙 0.2）：两条腿在角上各伸到对方内表面前 0.2 停住，
    在高 20 处截面两条腿相距 0.2·√2；体积 = 两个单边法兰 − 底板 + 两段伸出的腿 2 × (30 × 2 × 1.8)。"""
    import SheetMetalBaseCmd
    import SheetMetalCmd

    _commands_registered()
    sk = _sketch(_doc, [(0, 0), (50, 0), (50, 30), (0, 30)], closed=True)
    b = _doc.addObject("Part::FeaturePython", "Plate")
    SheetMetalBaseCmd.SMBaseBend(b, sk)
    b.Thickness, b.Radius = T, R
    _doc.recompute()

    def top_edge(x=None, y=None):
        for i, e in enumerate(b.Shape.Edges, 1):
            bb = e.BoundBox
            if abs(bb.ZMin - T) > 1e-6 or bb.ZLength > 1e-9:
                continue
            if x is not None and abs(bb.XMin - x) < 1e-6 and bb.XLength < 1e-9:
                return "Edge%d" % i
            if y is not None and abs(bb.YMin - y) < 1e-6 and bb.YLength < 1e-9:
                return "Edge%d" % i

    walls = {}
    for name, edges in (("x", [top_edge(x=50)]), ("y", [top_edge(y=30)]), ("xy", [top_edge(x=50), top_edge(y=30)])):
        w = _doc.addObject("Part::FeaturePython", "Wall" + name)
        SheetMetalCmd.SMBendWall(w, b, edges)
        w.radius, w.length = R, 30.0
        _doc.recompute()
        walls[name] = w
    xy = walls["xy"]
    assert xy.AutoMiter and abs(xy.minGap.Value - 0.2) < 1e-12
    s = xy.Shape
    assert s.isValid() and len(s.Solids) == 1
    sec = s.slice(V(0, 0, 1), 20.0)
    boxes = sorted((round(w.BoundBox.XMin, 6), round(w.BoundBox.XMax, 6), round(w.BoundBox.YMin, 6),
                    round(w.BoundBox.YMax, 6)) for w in sec)
    g = 0.2
    assert boxes == sorted([(52.0, 54.0, 0.0, 32.0 - g),
                            (0.0, 52.0 - g, 32.0, 34.0)])
    assert abs(sec[0].distToShape(sec[1])[0] - g * math.sqrt(2)) < 1e-9
    ext = 32.0 - g - 30.0  # 腿在角上多伸出 1.8
    want = walls["x"].Shape.Volume + walls["y"].Shape.Volume - b.Shape.Volume + 2 * (30 * T * ext)
    assert abs(s.Volume - want) < 1e-6


def test_miter_flange_along_two_edges(_doc):
    """斜接法兰（细则-对标SW-18，对标表 7.1）：板 100 × 60 × 2（R 2），沿前边、右边；轮廓从前边左端起往上 22、再往外 12。
    截面面积 A = 48 + 6π，形心离板边 d_c；法兰体积 = A(160 + 2d_c − √2·g)：g = 0.2 → 11302.118，g = 0.5 → 11273.757；
    能展开：4 道折弯（90°、R 2），展开后板 100 × 60 外加 33.425 宽的条。"""
    import FreeCADGui as Gui
    import Part
    import SheetMetalBaseCmd

    import FreeCAD
    from wqsheetmetal import commands, flat, miter

    _commands_registered()
    sk = _sketch(_doc, [(0, 0), (100, 0), (100, 60), (0, 60)], closed=True)
    b = _doc.addObject("Part::FeaturePython", "Plate")
    SheetMetalBaseCmd.SMBaseBend(b, sk)
    b.Thickness, b.Radius = T, R
    _doc.recompute()

    def top_edge(x=None, y=None):
        for i, e in enumerate(b.Shape.Edges, 1):
            bb = e.BoundBox
            if abs(bb.ZMin - T) > 1e-6 or bb.ZLength > 1e-9:
                continue
            if x is not None and abs(bb.XMin - x) < 1e-6 and bb.XLength < 1e-9:
                return "Edge%d" % i
            if y is not None and abs(bb.YMin - y) < 1e-6 and bb.YLength < 1e-9:
                return "Edge%d" % i

    prof = _doc.addObject("Sketcher::SketchObject", "Profile")
    # 草图平面 x = 0：草图 x 轴 → 往外（−y），y 轴 → 往上（+z），原点在前边左端的上表面 (0, 0, 2)
    prof.Placement = FreeCAD.Placement(V(0, 0, T), FreeCAD.Rotation(V(0, -1, 0), V(0, 0, 1), V(-1, 0, 0), "ZXY"))
    prof.addGeometry(Part.LineSegment(V(0, 0, 0), V(0, 22, 0)))
    prof.addGeometry(Part.LineSegment(V(0, 22, 0), V(12, 22, 0)))
    _doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(_doc.Name, prof.Name)
    Gui.Selection.addSelection(_doc.Name, b.Name, top_edge(y=0))
    Gui.Selection.addSelection(_doc.Name, b.Name, top_edge(x=100))
    keep = commands.ASK["numbers"]
    commands.ASK["numbers"] = lambda title, fields: [0.2]
    try:
        assert Gui.Command.get("WQ_SheetMetalMiterFlange").isActive()
        Gui.runCommand("WQ_SheetMetalMiterFlange")
    finally:
        commands.ASK["numbers"] = keep
    mf = [o for o in _doc.Objects if getattr(o, "WQType", "") == "WQMiterFlange"][0]
    A = 48 + 6 * math.pi
    dc = (56 / 3 + 96 + (18 * math.pi - 56 / 3) + 160) / A
    assert abs(miter.section_area([(0, 0), (0, 22), (12, 22)], T, R) - A) < 1e-9
    assert abs(A - 66.849556) < 1e-6 and abs(dc - 4.675404) < 1e-6
    s = mf.Shape
    assert s.isValid() and len(s.Solids) == 1
    want = 12000 + A * (160 + 2 * dc - math.sqrt(2) * 0.2)
    assert abs(want - 23302.118) < 1e-3 and abs(s.Volume - want) / want < 1e-9, s.Volume
    # 拐角：高 10 处两段的截面相距 g（斜接面各退 g/2，垂直于平分面量）
    mf.Gap = 0.5
    _doc.recompute()
    assert abs(mf.Shape.Volume - 12000 - A * (160 + 2 * dc - math.sqrt(2) * 0.5)) < 1e-6
    assert abs(mf.Shape.Volume - 12000 - 11273.757) < 1e-3
    mf.Gap = 0.2
    _doc.recompute()
    # 展开：基准面是板的底面
    bot = ["Face%d" % (i + 1) for i, f in enumerate(mf.Shape.Faces)
           if abs(f.CenterOfMass.z) < 1e-9 and f.Area > 5000][0]
    solid, th, bends = flat.unfold(mf, bot, 0.5)
    assert abs(th - T) < 1e-9 and len(bends) == 4
    # 展开器按基准面（底面）那一侧量半径：根部两道 R + T = 4（向下），上面两道 R = 2（向上）
    assert all(abs(x["angle"] - 90) < 1e-6 for x in bends)
    assert sorted((round(x["radius"], 9), x["up"]) for x in bends) == [(2.0, True), (2.0, True), (4.0, False), (4.0, False)]
    bb = solid.BoundBox
    strip = 16 + 8 + 2 * (R + 0.5 * T) * math.pi / 2
    assert abs(strip - 33.425) < 1e-3
    assert abs(bb.XLength - (100 + strip)) < 1e-6 and abs(bb.YLength - (60 + strip)) < 1e-6
