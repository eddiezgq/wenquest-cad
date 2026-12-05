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
