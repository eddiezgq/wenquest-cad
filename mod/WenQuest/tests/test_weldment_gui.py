"""第六轮（细则-对标SW-6）：型材库 8.3、结构构件与拐角、剪裁 / 延伸 8.1、切割清单与焊缝 8.2。数值和手算对照。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def V(*a):
    import FreeCAD

    return FreeCAD.Vector(*a)


def _sketch_lines(doc, name, pts, closed=False, rot=None):
    """草图（rot 定平面）里按全局坐标画折线。"""
    import FreeCAD
    import Part

    sk = doc.addObject("Sketcher::SketchObject", name)
    sk.Placement = FreeCAD.Placement(V(*pts[0]), rot if rot is not None else FreeCAD.Rotation())  # 草图平面过第一个点
    inv = sk.Placement.inverse()
    n = len(pts) if closed else len(pts) - 1
    for i in range(n):
        sk.addGeometry(Part.LineSegment(inv.multVec(V(*pts[i])), inv.multVec(V(*pts[(i + 1) % len(pts)]))))
    doc.recompute()
    return sk


def _frame(doc):
    return _sketch_lines(doc, "Frame", [(0, 0, 0), (1000, 0, 0), (1000, 600, 0), (0, 600, 0)], closed=True)


RHS = "RHS60x40x4"
A_RHS = 60 * 40 - 52 * 32  # 736


# ---------------------------------------------------------------- 1 型材库
def test_profile_library_areas_match_hand():
    """每类挑一个：截面积和手算一致（表里无圆角时的公式）。"""
    from wenquest import profiles

    hand = {"IPE200": 2 * 100 * 8.5 + (200 - 2 * 8.5) * 5.6, RHS: A_RHS,
            "CHS48.3x3.2": math.pi / 4 * (48.3 ** 2 - 41.9 ** 2), "ISA50x50x5": 50 * 5 + 45 * 5,
            "UPE80": 80 * 4 + 2 * (50 - 4) * 7, "ISNT 30": 30 * 4 + 26 * 4}
    for name, a in hand.items():
        p = profiles.find(name)
        assert abs(profiles.area(p) - a) < 1e-6, name
        assert abs(profiles.math_area(p) - a) < 1e-9, name
    assert abs(hand["IPE200"] - 2724.8) < 1e-9 and abs(hand["CHS48.3x3.2"] - 453.39) < 0.01
    kinds = [k for k, _z, _e in profiles.kinds()]
    assert kinds == ["H", "U", "L", "T", "RH", "C"]
    assert "IPE" in profiles.categories("H") and "HEA" in profiles.categories("H")
    assert "Eurocode timber" not in [p["category"] for p in profiles.load()]
    assert all(not p.get("gb") for p in profiles.load() if p["category"] in ("IPE", "HEA", "UPE"))
    # 表里的数原样用：IPE200 宽 100、高 200、腹板 5.6、翼缘 8.5
    assert profiles.find("IPE200")["dims"] == {"width": 100.0, "height": 200.0, "web": 5.6, "flange": 8.5}


def test_gb706_profiles_match_standard_table():
    """细则-对标SW-24 验收第 1 条：GB/T 706-2026 五张表（工字钢、斜腿槽钢、平行腿槽钢、等边、不等边角钢）逐行：
    三维截面（带斜翼缘、r1、r2）的面积对标准表截面积差 < 0.5 %，每米重量（7.85 g/cm³）对理论重量差 < 0.5 %
    （表里重量只到 3 位有效数字，取 0.6 %）；表 5 公式算的面积和截面面积差 < 0.1 %。本机纯几何核算：最大差 0.045 %。"""
    from wenquest import profiles

    gb = [p for p in profiles.load() if p.get("gb")]
    assert [sum(1 for p in gb if p["gb"] == t) for t in ("A1", "A2", "A3", "A4", "A5")] == [45, 41, 38, 144, 71]
    for p in gb:
        a = profiles.area(p) / 100.0
        assert abs(a / p["A_cm2"] - 1) < 0.005, (p["name"], a, p["A_cm2"])
        assert abs(profiles.math_area(p) / 100.0 / a - 1) < 0.001, p["name"]
        if p.get("m_kgm"):
            assert abs(a * 0.785 / p["m_kgm"] - 1) < 0.006, (p["name"], a * 0.785, p["m_kgm"])
    spot = {"I10": 14.33, "I20a": 35.55, "I40a": 86.07, "[8": 10.24, "[20a": 28.83, "[40a": 75.04,
            "PC20a": 29.04, "∠50×5": 4.803, "∠100×10": 19.26, "∠200×20": 76.51, "∠160×100×10": 25.32}
    for name, A in spot.items():
        assert abs(profiles.area(profiles.find(name)) / 100.0 / A - 1) < 0.005, name
    assert profiles.categories("H")[0] == "GB/T 706-2026 工字钢"
    assert "GB/T 706-2026" in profiles.label(profiles.find("I20a"))
    f = profiles.face(profiles.find("I20a"))
    assert abs(f.BoundBox.XLength - 100) < 1e-6 and abs(f.BoundBox.YLength - 200) < 1e-6
    assert any(e.Curve.__class__.__name__ == "Circle" for e in f.Edges)  # 有圆角


# ---------------------------------------------------------------- 2 结构构件、拐角
def test_frame_miter():
    """1000 × 600 矩形（中心线）、RHS 60×40×4、四角斜接：体积各 = 736 × 中心线长，总 2 355 200；
    外边长 1060 / 660；两端 45°；杆之间不重叠，斜切面贴合（相邻两根的距离 0）。"""
    from wenquest import profiles, weldment

    doc = new_doc()
    sk = _frame(doc)
    m = weldment.structural_member(doc, [(sk, [])], profiles.find(RHS), "Miter")
    ss = m.Shape.Solids
    assert len(ss) == 4 and all(s.isValid() for s in ss)
    for s, L in zip(ss, (1000, 600, 1000, 600)):
        assert abs(s.Volume - A_RHS * L) < 1e-6
    assert abs(m.Shape.Volume - 2355200) < 1e-5
    assert [round(x, 6) for x in m.MemberLengths] == [1060, 660, 1060, 660]
    assert list(m.MemberAngles) == ["45/45"] * 4
    for i in range(4):
        j = (i + 1) % 4
        assert ss[i].common(ss[j]).Volume < 1e-6
        assert ss[i].distToShape(ss[j])[0] < 1e-9
    # 60 那一面在框平面里：框外沿 −30 到 1030
    bb = m.Shape.BoundBox
    assert (round(bb.XMin, 6), round(bb.XMax, 6), round(bb.ZLength, 6)) == (-30, 1030, 40)


def test_frame_butt_and_parametric_update():
    """对接 1：长边 1060 到头、短边 540；对接 2：短边 660、长边 940；总体积不变。改型材、改草图，杆跟着重算。"""
    from wenquest import profiles, weldment

    doc = new_doc()
    sk = _frame(doc)
    m = weldment.structural_member(doc, [(sk, [])], profiles.find(RHS), "Butt1")
    assert [round(x, 6) for x in m.MemberLengths] == [1060, 540, 1060, 540]
    assert list(m.MemberAngles) == ["0/0"] * 4 and abs(m.Shape.Volume - 2355200) < 1e-5
    m.Corner = "Butt2"
    doc.recompute()
    assert [round(x, 6) for x in m.MemberLengths] == [940, 660, 940, 660]
    m.Corner = "Miter"
    m.Profile = "RHS50x30x3"
    m.ProfileCategory = "RHS"
    doc.recompute()
    a2 = 50 * 30 - 44 * 24
    assert abs(m.Shape.Volume - a2 * 3200) < 1e-5 and [round(x, 6) for x in m.MemberLengths] == [1050, 650, 1050, 650]


def test_frame_follows_sketch_change():
    import Part

    from wenquest import profiles, weldment

    doc = new_doc()
    sk = _frame(doc)
    m = weldment.structural_member(doc, [(sk, [])], profiles.find(RHS), "Miter")
    # 把框改成 1200 × 600：重画草图
    sk.deleteAllGeometry()
    pts = [V(0, 0, 0), V(1200, 0, 0), V(1200, 600, 0), V(0, 600, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    doc.recompute()
    assert [round(x, 6) for x in m.MemberLengths] == [1260, 660, 1260, 660]
    assert abs(m.Shape.Volume - A_RHS * 3600) < 1e-5


# ---------------------------------------------------------------- 3 剪裁 / 延伸
def _beam_and_post(doc):
    import FreeCAD

    from wenquest import profiles, weldment

    xz = FreeCAD.Rotation(V(1, 0, 0), 90)
    beam = _sketch_lines(doc, "Beam", [(-200, 0, 600), (200, 0, 700)], rot=xz)
    post = _sketch_lines(doc, "Post", [(0, 0, 0), (0, 0, 500)], rot=xz)
    prof = profiles.find(RHS)
    mb = weldment.structural_member(doc, [(beam, [])], prof)
    mp = weldment.structural_member(doc, [(post, [])], prof)
    bottom = min(((i, f) for i, f in enumerate(mb.Shape.Faces, 1) if f.Surface.__class__.__name__ == "Plane"
                  and f.normalAt(0, 0).z < -0.5), key=lambda x: x[1].CenterOfMass.z)[0]
    return mb, mp, "Face%d" % bottom


def test_extend_post_to_sloped_beam():
    """竖杆（顶在 z = 500）延伸到斜梁（坡度 1/4）下表面：贴面 → 顶面和梁下表面重合，切角 atan(1/4) = 14.036°，
    最长处 650 + 30/4 − 30·√17/4 = 626.577；平切 → 垂直切在最先碰到的地方 650 − 30/4 − 30·√17/4 = 611.577，和梁不重叠。"""
    from wenquest import weldment

    doc = new_doc()
    mb, mp, bottom = _beam_and_post(doc)
    bf = mb.Shape.getElement(bottom)
    pn = bf.normalAt(0, 0)
    off = 30 * math.sqrt(17) / 4
    t = weldment.trim_extend_member(mp, 0, mb, bottom, "Face")
    assert abs(t.MemberLengths[0] - (650 + 7.5 - off)) < 1e-6
    assert t.MemberAngles[0] == "0/{:g}".format(round(math.degrees(math.atan(0.25)), 4))
    top = [f for f in t.Shape.Faces if f.Surface.__class__.__name__ == "Plane"
           and abs(abs(f.normalAt(0, 0).dot(pn)) - 1) < 1e-9]
    assert top and max(abs((v.Point - bf.CenterOfMass).dot(pn)) for f in top for v in f.Vertexes) < 1e-6
    assert t.Shape.common(mb.Shape).Volume < 1e-6
    s = weldment.trim_extend_member(mp, 0, mb, bottom, "Square")
    assert abs(s.MemberLengths[0] - (650 - 7.5 - off)) < 1e-6 and s.MemberAngles[0] == "0/0"
    assert s.Shape.common(mb.Shape).Volume < 1e-6


def test_trim_member_to_side_of_another():
    """一根横杆 x 从 0 伸到 600，剪到 x = 500 处竖杆（60 宽）朝它的侧面 x = 470：剩 470；切下来的部分没了。"""
    import FreeCAD

    from wenquest import profiles, weldment

    doc = new_doc()
    xz = FreeCAD.Rotation(V(1, 0, 0), 90)
    post = _sketch_lines(doc, "Post", [(500, 0, -300), (500, 0, 300)], rot=xz)
    bar = _sketch_lines(doc, "Bar", [(0, 0, 0), (600, 0, 0)], rot=xz)
    prof = profiles.find(RHS)
    mp = weldment.structural_member(doc, [(post, [])], prof)
    mbar = weldment.structural_member(doc, [(bar, [])], prof)
    side = [("Face%d" % i) for i, f in enumerate(mp.Shape.Faces, 1) if f.Surface.__class__.__name__ == "Plane"
            and abs(f.normalAt(0, 0).x + 1) < 1e-9 and abs(f.CenterOfMass.x - 470) < 1e-6][0]
    t = weldment.trim_extend_member(mbar, 0, mp, side, "Face")
    assert abs(t.MemberLengths[0] - 470) < 1e-6 and abs(t.Shape.BoundBox.XMax - 470) < 1e-6
    assert abs(t.Shape.Volume - A_RHS * 470) < 1e-5


# ---------------------------------------------------------------- 4、5 切割清单、焊缝
def _material(name):
    import Materials

    mm = Materials.MaterialManager()
    for uuid, m in mm.Materials.items():
        if m.Name == name:
            return mm.getMaterial(uuid)
    raise LookupError(name)


def test_cut_list_groups_and_updates():
    """斜接框 → 两组：RHS60x40x4 长 1060、45°/45°、2 根；长 660、2 根；S235JR（7.8 g/cm³）单重 = 736 × 长 × 7.8e-6 kg；
    没材料时重量“未知”；改框尺寸清单跟着改。"""
    import Part

    from wenquest import profiles, weldment

    doc = new_doc()
    sk = _frame(doc)
    m = weldment.structural_member(doc, [(sk, [])], profiles.find(RHS), "Miter")
    cl = weldment.make_cut_list(doc)
    rows = weldment.cut_list_rows(cl.Table)
    assert rows[1][1:6] == [RHS, "1060.00", "45°", "45°", "2"] and rows[2][1:6] == [RHS, "660.00", "45°", "45°", "2"]
    assert rows[1][6] in ("未知", "unknown")
    m.ShapeMaterial = _material("Steel-S235JR")
    doc.recompute()
    rows = weldment.cut_list_rows(cl.Table)
    unit = A_RHS * 1000 * 7.8e-6  # 斜接杆体积 = 面积 × 中心线长
    assert abs(float(rows[1][6]) - round(unit, 3)) < 1e-9 and abs(float(rows[1][7]) - round(2 * unit, 3)) < 1e-9
    sk.deleteAllGeometry()
    pts = [V(0, 0, 0), V(800, 0, 0), V(800, 600, 0), V(0, 600, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    doc.recompute()
    rows = weldment.cut_list_rows(cl.Table)
    assert [r[2] for r in rows[1:]] == ["860.00", "660.00"]


def test_weld_bead_t_joint_and_cut_list():
    """T 形相接：竖杆底面坐在横梁顶面上，沿相接的一条边（长 40）做焊脚 4 的角焊缝：体积 = 4²/2 × 40 = 320，
    和两根杆都不重叠；切割清单下面单列“焊缝 1 条，总长 40”。"""
    import FreeCAD

    from wenquest import profiles, weldment

    doc = new_doc()
    beam = _sketch_lines(doc, "Beam", [(0, 0, 0), (1000, 0, 0)])
    post = _sketch_lines(doc, "Post", [(500, 0, 20), (500, 0, 520)], rot=FreeCAD.Rotation(V(1, 0, 0), 90))
    prof = profiles.find(RHS)
    mb = weldment.structural_member(doc, [(beam, [])], prof)
    mp = weldment.structural_member(doc, [(post, [])], prof)
    e = [("Edge%d" % i) for i, x in enumerate(mp.Shape.Edges, 1) if x.BoundBox.ZLength < 1e-9
         and abs(x.BoundBox.ZMin - 20) < 1e-9 and abs(x.BoundBox.XMin - 530) < 1e-9]
    w = weldment.weld_bead(doc, [(mp, e)], 4.0)
    assert abs(w.Shape.Volume - 320) < 1e-6 and list(w.BeadLengths) == [40.0]
    assert w.Shape.common(mp.Shape).Volume < 1e-9 and w.Shape.common(mb.Shape).Volume < 1e-9
    assert w.Shape.distToShape(mp.Shape)[0] < 1e-9 and w.Shape.distToShape(mb.Shape)[0] < 1e-9
    cl = weldment.make_cut_list(doc)
    rows = weldment.cut_list_rows(cl.Table)
    assert rows[-1][0] in ("焊缝", "Welds") and "40.00" in rows[-1][1]
    assert sorted(r[2] for r in rows[1:-1]) == ["1000.00", "500.00"]


# ---------------------------------------------------------------- 界面
def test_weldment_commands_from_selection():
    """命令区：选草图 → 结构构件（真对话框三级联动选 RHS60x40x4、斜接）；选杆面 + 边界面 → 剪裁；选边 → 焊缝；
    切割清单、工程图里的切割清单表。"""
    import FreeCAD
    import FreeCADGui as Gui
    from PySide import QtCore, QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    from wenquest import weldment

    doc = new_doc()
    sk = _frame(doc)
    seen = {}

    def drive():
        dlg = weldment.ask_member.dialog
        kind, cat, size, corner, pierce = dlg.findChildren(W.QComboBox)[:5]
        kind.setCurrentIndex(kind.findData("RH"))
        cat.setCurrentIndex(cat.findText("RHS"))
        seen["n"] = size.count()
        size.setCurrentIndex(size.findText(RHS))
        corner.setCurrentIndex(corner.findData("Miter"))
        dlg.accept()

    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, sk.Name)
    QtCore.QTimer.singleShot(300, drive)
    Gui.runCommand("WQ_StructuralMember")
    pump(0.5)
    m = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQStructuralMember"][0]
    assert seen["n"] > 100 and m.Profile == RHS and abs(m.Shape.Volume - 2355200) < 1e-5
    Gui.Selection.clearSelection()
    from wenquest import WORKBENCH

    Gui.activateWorkbench(WORKBENCH)
    Gui.runCommand("WQ_CutList")
    pump(0.3)
    # 切割清单打开电子表格窗口，但不离开问渠（离开了命令区就没了，12-11 查出）
    assert Gui.activeWorkbench().name() == WORKBENCH
    cl = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQCutList"][0]
    assert weldment.cut_list_rows(cl.Table)[1][5] == "2"
    Gui.runCommand("WQ_CutListDrawing")
    pump(0.5)
    v = [o for o in doc.Objects if o.TypeId == "TechDraw::DrawViewSpreadsheet"][0]
    assert v.Source == cl.Table and v.CellEnd == "H3"
    assert FreeCAD.ActiveDocument is doc


def test_trim_and_weld_commands():
    """选竖杆的一个面 + 斜梁下表面 → 剪裁 / 延伸（贴面）；选 T 形相接边 → 焊缝（焊脚 4）。"""
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import profiles, weldment

    doc = new_doc()
    mb, mp, bottom = _beam_and_post(doc)
    keep = dict(weldment.ASK)
    try:
        weldment.ASK["mode"] = lambda: "Face"
        weldment.ASK["number"] = lambda *a: 4.0
        side = [("Face%d" % i) for i, f in enumerate(mp.Shape.Faces, 1) if f.Surface.__class__.__name__ == "Plane"
                and abs(f.normalAt(0, 0).z) < 1e-9][0]
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, mp.Name, side)
        Gui.Selection.addSelection(doc.Name, mb.Name, bottom)
        assert Gui.Command.get("WQ_TrimExtend").isActive()
        Gui.runCommand("WQ_TrimExtend")
        t = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQTrimExtend"][0]
        assert abs(t.MemberLengths[0] - (657.5 - 30 * math.sqrt(17) / 4)) < 1e-6
        # 焊缝：另做一个 T 形
        beam = _sketch_lines(doc, "Beam2", [(0, 0, -1000), (1000, 0, -1000)])
        post = _sketch_lines(doc, "Post2", [(500, 0, -980), (500, 0, -480)], rot=FreeCAD.Rotation(V(1, 0, 0), 90))
        prof = profiles.find(RHS)
        weldment.structural_member(doc, [(beam, [])], prof)
        mp2 = weldment.structural_member(doc, [(post, [])], prof)
        e = [("Edge%d" % i) for i, x in enumerate(mp2.Shape.Edges, 1) if x.BoundBox.ZLength < 1e-9
             and abs(x.BoundBox.ZMin + 980) < 1e-9 and abs(x.BoundBox.XMin - 530) < 1e-9][0]
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, mp2.Name, e)
        Gui.runCommand("WQ_WeldBead")
        w = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQWeldBead"][0]
        assert abs(w.Shape.Volume - 4 * 4 / 2 * 40) < 1e-6
    finally:
        weldment.ASK.clear()
        weldment.ASK.update(keep)
