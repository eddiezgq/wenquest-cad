"""第十六轮（细则-对标SW-16）下半：装配基础——固定 / 浮动（真拖动）、七种标准配合（相切点命令区）、爆炸直线、
刚性 / 柔性子装配、装配体 BOM 三种。数值和手算对照。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

import test_assembly_gui as T
from test_native_mates_gui import _drag_world, _line, _top
from test_round15b_gui import _click

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        import FreeCADGui as Gui

        if Gui.ActiveDocument is not None:
            Gui.ActiveDocument.resetEdit()
    except Exception:
        pass
    close_all()


def _asm(doc, items, name="Assembly"):
    """items = [(名, 对象, 位置, 转动)]：装配里一个个链接。返回 (asm, {名: 链接})。"""
    import FreeCAD

    asm = doc.addObject("Assembly::AssemblyObject", name)
    out = {}
    for n, obj, at, rot in items:
        k = asm.newObject("App::Link", n)
        k.LinkedObject = obj
        k.Placement = FreeCAD.Placement(FreeCAD.Vector(*at), rot or FreeCAD.Rotation())
        out[n] = k
        obj.Visibility = False
    doc.recompute()
    return asm, out


def _parts(doc):
    import Part  # noqa: F401

    box = doc.addObject("Part::Box", "Cube")
    box.Length = box.Width = box.Height = 20
    cyl = doc.addObject("Part::Cylinder", "Cyl")
    cyl.Radius, cyl.Height = 5, 30
    cyl3 = doc.addObject("Part::Cylinder", "Cyl3")
    cyl3.Radius, cyl3.Height = 3, 30
    sph = doc.addObject("Part::Sphere", "Ball")
    sph.Radius = 5
    doc.recompute()
    return box, cyl, cyl3, sph


def _face_z(shape, z):
    return [("Face%d" % (i + 1)) for i, f in enumerate(shape.Faces)
            if "Plane" in f.Surface.TypeId and abs(f.CenterOfMass.z - z) < 1e-9][0]


# ---------------------------------------------------------------- 5.1 固定 / 浮动
def test_fix_float_toggle_and_real_drag():
    """命令区“固定 / 浮动”：固定的方块真鼠标拖 15 mm 不动；改成浮动再拖就跟着走（> 1 mm）；另一个浮动的方块能拖。"""
    import FreeCADGui as Gui

    doc = new_doc("FixFloat")
    box, *_ = _parts(doc)
    asm, L = _asm(doc, [("A", box, (0, 0, 0), None), ("B", box, (60, 0, 0), None)])
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, asm.Name, "A.")
    pump(1.0)
    Gui.ActiveDocument.setEdit(asm)       # 装配编辑状态里命令才亮（和用户双击装配一样）
    pump(0.5)
    Gui.Selection.addSelection(doc.Name, asm.Name, "A.")
    pump(1.0)
    _click("assembly", "Assembly_ToggleGrounded")
    Gui.ActiveDocument.resetEdit()
    pump(0.3)
    from wenquest import mates

    grounds = [j for j in mates.joint_group(asm).Group if getattr(j, "ObjectToGround", None) is not None]
    assert len(grounds) == 1 and grounds[0].ObjectToGround is L["A"]
    a0 = L["A"].Placement.Base
    t = _top(L["A"])
    _drag_world(asm, _line(tuple(t), (t.x + 15, t.y, t.z)))
    assert (L["A"].Placement.Base - a0).Length < 1e-9                 # 固定：拖不动
    b0 = L["B"].Placement.Base
    t = _top(L["B"])
    _drag_world(asm, _line(tuple(t), (t.x + 15, t.y, t.z)))
    assert (L["B"].Placement.Base - b0).Length > 1.0                  # 浮动：跟着走
    # 再点一次：A 改浮动
    Gui.ActiveDocument.setEdit(asm)
    pump(0.5)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, asm.Name, "A.")
    pump(1.0)
    _click("assembly", "Assembly_ToggleGrounded")
    Gui.ActiveDocument.resetEdit()
    pump(0.3)
    assert not [o for o in doc.Objects if getattr(o, "ObjectToGround", None) is L["A"]]
    t = _top(L["A"])
    _drag_world(asm, _line(tuple(t), (t.x + 15, t.y, t.z)))
    assert (L["A"].Placement.Base - a0).Length > 1.0


# ---------------------------------------------------------------- 5.2 七种标准配合
def _mate(asm, kind, s1, s2, **props):
    from wenquest import mates

    j = mates.new_joint(asm, kind, T._ref(asm, s1), T._ref(asm, s2))
    for k, v in props.items():
        setattr(j, k, v)
    asm.Document.recompute()
    asm.solve()
    asm.Document.recompute()
    return j


def _normal(link, face):
    import Part

    f = Part.getShape(link, face, needSubElement=True, transform=True)
    u0, u1, v0, v1 = f.ParameterRange
    return f.normalAt((u0 + u1) / 2, (v0 + v1) / 2), f


def test_seven_standard_mates_positions():
    """方块 20×20×20（固定）+ 第二个零件从歪的位置开始，各配合求解后：重合（面距 0）、平行（法向平行）、
    垂直（90°）、距离 12、角度 30°、同轴（轴线距离 0）、相切（命令区点：圆柱 r 5 轴离平面 5；球 r 5 球心离平面 5；
    两圆柱 r 5、3 外切轴距 8）。"""
    import FreeCAD
    import FreeCADGui as Gui

    R = FreeCAD.Rotation
    V = FreeCAD.Vector
    doc = new_doc("Mates")
    box, cyl, cyl3, sph = _parts(doc)
    top, bot = _face_z(box.Shape, 20), _face_z(box.Shape, 0)
    tilt = R(V(1, 0, 0), 20)

    def case(n, obj, at, rot=None):
        asm, L = _asm(doc, [("G" + n, box, (0, 0, 0), None), ("M" + n, obj, at, rot)], "Asm" + n)
        T._ground(asm, L["G" + n])
        doc.recompute()
        return asm, L["G" + n], L["M" + n]

    asm, g, m = case("1", box, (30, 5, 50), tilt)          # 重合
    _mate(asm, "Distance", g.Name + "." + top, m.Name + "." + bot, Distance=0)
    n1, f1 = _normal(g, top)
    n2, f2 = _normal(m, bot)
    assert abs(abs(n1.dot(n2)) - 1) < 1e-9 and abs((f2.CenterOfMass - f1.CenterOfMass).dot(n1)) < 1e-9

    asm, g, m = case("2", box, (30, 5, 50), tilt)          # 平行
    _mate(asm, "Parallel", g.Name + "." + top, m.Name + "." + bot)
    assert abs(abs(_normal(g, top)[0].dot(_normal(m, bot)[0])) - 1) < 1e-9

    asm, g, m = case("3", box, (30, 5, 50), tilt)          # 垂直
    _mate(asm, "Perpendicular", g.Name + "." + top, m.Name + "." + bot)
    assert abs(_normal(g, top)[0].dot(_normal(m, bot)[0])) < 1e-9

    asm, g, m = case("4", box, (30, 5, 50), tilt)          # 距离 12
    _mate(asm, "Distance", g.Name + "." + top, m.Name + "." + bot, Distance=12)
    n1, f1 = _normal(g, top)
    f2 = _normal(m, bot)[1]
    assert abs(abs((f2.CenterOfMass - f1.CenterOfMass).dot(n1)) - 12) < 1e-9

    asm, g, m = case("5", box, (30, 5, 50), tilt)          # 角度 30°
    _mate(asm, "Angle", g.Name + "." + top, m.Name + "." + bot, Angle=30)
    c = abs(_normal(g, top)[0].dot(_normal(m, bot)[0]))
    assert abs(math.degrees(math.acos(min(1.0, c))) - 30) < 1e-6 or abs(math.degrees(math.acos(min(1.0, c))) - 150) < 1e-6

    doc2 = new_doc("Mates2")
    box2, cylb, cyl3b, sphb = _parts(doc2)
    asm, L = _asm(doc2, [("C", cylb, (0, 0, 0), None), ("D", cyl3b, (30, 7, 5), R(V(1, 0, 0), 15))], "AsmC")
    T._ground(asm, L["C"])
    _mate(asm, "Cylindrical", "C.Face1", "D.Face1")         # 同轴
    a1 = L["C"].Placement.Rotation.multVec(V(0, 0, 1))
    a2 = L["D"].Placement.Rotation.multVec(V(0, 0, 1))
    off = L["D"].Placement.Base - L["C"].Placement.Base
    assert abs(abs(a1.dot(a2)) - 1) < 1e-9 and off.cross(a1).Length < 1e-9

    # 相切：命令区“配合”下拉里的“相切”（选两个面再点）
    def tangent_by_ribbon(asm, s1, s2):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(asm.Document.Name, asm.Name, s1)
        Gui.Selection.addSelection(asm.Document.Name, asm.Name, s2)
        pump(1.0)
        _click("assembly", "WQ_TangentMate")
        from wenquest import mates

        js = [j for j in mates.joint_group(asm).Group if getattr(j, "WQMate", "") == "Tangent"]
        assert len(js) == 1
        return js[0]

    top2 = _face_z(box2.Shape, 20)
    asm, L = _asm(doc2, [("G", box2, (0, 0, 0), None), ("P", cylb, (0, 10, 40), R(V(0, 1, 0), 90))], "AsmT1")
    T._ground(asm, L["G"])
    tangent_by_ribbon(asm, "G." + top2, "P.Face1")
    ax = L["P"].Placement.Rotation.multVec(V(0, 0, 1))
    assert abs(ax.z) < 1e-9 and abs(L["P"].Placement.Base.z - 25) < 1e-9     # 轴平行于平面、离平面 20 + 5
    asm, L = _asm(doc2, [("G2", box2, (0, 0, 0), None), ("S", sphb, (5, 5, 50), None)], "AsmT2")
    T._ground(asm, L["G2"])
    tangent_by_ribbon(asm, "G2." + top2, "S.Face1")
    assert abs(L["S"].Placement.Base.z - 25) < 1e-9
    asm, L = _asm(doc2, [("Q1", cylb, (0, 0, 0), None), ("Q2", cyl3b, (30, 0, 0), None)], "AsmT3")
    T._ground(asm, L["Q1"])
    tangent_by_ribbon(asm, "Q1.Face1", "Q2.Face1")
    p = L["Q2"].Placement.Base
    assert abs(math.hypot(p.x, p.y) - 8) < 1e-9


# ---------------------------------------------------------------- 5.8 爆炸直线
def test_exploded_view_steps_and_explode_lines():
    """三个方块分三步爆炸：沿 z 30、沿 x 20、沿 y −15；爆炸后位置 = 原位 + 位移；
    命令区“爆炸直线”：三条虚线，长 30、20、15，起点是各零件原位包围盒中心。"""
    import FreeCAD
    import FreeCADGui as Gui

    import CommandCreateView
    import UtilsAssembly

    from wenquest import explodelines

    V = FreeCAD.Vector
    doc = new_doc("Explode")
    box, *_ = _parts(doc)
    asm, L = _asm(doc, [("A", box, (0, 0, 0), None), ("B", box, (30, 0, 0), None), ("C", box, (60, 0, 0), None)])
    T._ground(asm, L["A"])
    vg = UtilsAssembly.getViewGroup(asm)
    view = vg.newObject("App::FeaturePython", "Exploded View")
    CommandCreateView.ExplodedView(view)
    CommandCreateView.ViewProviderExplodedView(view.ViewObject)
    moves = [("A", V(0, 0, 30)), ("B", V(20, 0, 0)), ("C", V(0, -15, 0))]
    for name, d in moves:
        st = asm.newObject("App::FeaturePython", "Move")
        CommandCreateView.ExplodedViewStep(st, 0)
        CommandCreateView.ViewProviderExplodedViewStep(st.ViewObject)
        st.MovementTransform = FreeCAD.Placement(d, FreeCAD.Rotation())
        st.References = [asm, [name + ".Face1"]]
        view.addObject(st)
    doc.recompute()
    start = {n: V(L[n].Placement.Base) for n in L}
    final = explodelines.final_placements(view)
    for name, d in moves:
        assert (final[L[name].Name].Base - (start[name] + d)).Length < 1e-9
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(view)
    pump(1.0)
    _click("assembly", "WQ_ExplodeLines")
    lines = [o for o in doc.Objects if o.Name.startswith("ExplodeLines_")]
    assert len(lines) == 1
    edges = lines[0].Shape.Edges
    assert sorted(round(e.Length, 9) for e in edges) == [15, 20, 30]
    for (name, d), e in zip(moves, edges):
        c = start[name] + V(10, 10, 10)
        assert (e.Vertexes[0].Point - c).Length < 1e-9 and (e.Vertexes[-1].Point - (c + d)).Length < 1e-9
    assert lines[0].ViewObject.DrawStyle == "Dashed"
    for n in L:                                     # 只算线，不挪零件
        assert (L[n].Placement.Base - start[n]).Length < 1e-9


# ---------------------------------------------------------------- 5.9 子装配
def _sub_assembly(doc):
    """子装配：底座（固定）+ 摆杆，转动副（底座顶面 / 摆杆底面）。"""
    import FreeCAD
    import JointObject

    from wenquest import mates

    V = FreeCAD.Vector
    base = doc.addObject("Part::Box", "Base")
    base.Length = base.Width = 20
    base.Height = 10
    bar = doc.addObject("Part::Box", "Bar")
    bar.Length, bar.Width, bar.Height = 40, 6, 4
    doc.recompute()
    sub = doc.addObject("Assembly::AssemblyObject", "Sub")
    p = sub.newObject("App::Link", "P")
    p.LinkedObject = base
    q = sub.newObject("App::Link", "Q")
    q.LinkedObject = bar
    q.Placement.Base = V(7, 7, 10)
    base.Visibility = bar.Visibility = False
    doc.recompute()
    g = mates.joint_group(sub).newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(g, p)
    mates.new_joint(sub, "Revolute", mates.ref_of(sub, sub, "P." + _face_z(base.Shape, 10)),
                    mates.ref_of(sub, sub, "Q." + _face_z(bar.Shape, 0)))
    doc.recompute()
    sub.solve()
    return sub, base, bar


def test_rigid_and_flexible_subassembly():
    """总装里插子装配：刚性时把摆杆转 90° 再求解，摆杆回到子装配里的位置（相对角 0）；
    柔性时转 90° 求解后保持 90°（子装配里的转动副在总装里能转），摆杆绕转轴转（位置按转动手算）。"""
    import FreeCAD

    V = FreeCAD.Vector
    doc = new_doc("SubAsm")
    top = doc.addObject("Assembly::AssemblyObject", "Top")
    sub, base, _bar = _sub_assembly(doc)
    link = top.newObject("Assembly::AssemblyLink", "SubLink")
    link.LinkedObject = sub
    lone = top.newObject("App::Link", "Lone")
    lone.LinkedObject = base
    lone.Placement.Base = V(100, 0, 0)
    doc.recompute()
    T._ground(top, lone)

    def turn(rigid):
        link.Rigid = rigid
        doc.recompute()
        top.solve()
        doc.recompute()
        p1, q1 = [o for o in link.Group if o.TypeId == "App::Link"]
        before = FreeCAD.Placement(q1.Placement)
        piv = p1.Placement.multVec(V(10, 10, 10))
        q1.Placement = FreeCAD.Placement(V(), FreeCAD.Rotation(V(0, 0, 1), 90), piv).multiply(q1.Placement)
        top.solve()
        doc.recompute()
        rel = p1.Placement.Rotation.inverted().multiply(q1.Placement.Rotation)
        return math.degrees(rel.Angle), before, q1.Placement, piv

    ang, before, after, piv = turn(False)
    assert abs(ang - 90) < 1e-6
    want = FreeCAD.Placement(V(), FreeCAD.Rotation(V(0, 0, 1), 90), piv).multiply(before)
    assert (after.Base - want.Base).Length < 1e-6
    ang, before, after, _p = turn(True)
    assert abs(ang) < 1e-6 and (after.Base - before.Base).Length < 1e-6


# ---------------------------------------------------------------- 5.11 BOM 三种
def test_assembly_bom_three_kinds_from_ribbon():
    """总装 = 子装配 A ×2（每个：螺栓 ×4、板 ×1）+ 底座 ×1 + 螺栓 ×2：
    仅限顶层 A 2、底座 1、螺栓 2；仅限零件 螺栓 10、板 2、底座 1；缩进 A 2（下面螺栓 4、板 1）、底座 1、螺栓 2。"""
    import FreeCAD

    from wenquest import asmbom, custprops

    V = FreeCAD.Vector
    doc = new_doc("Bom")
    top = doc.addObject("Assembly::AssemblyObject", "Top")
    bolt = doc.addObject("Part::Cylinder", "Bolt")
    bolt.Radius, bolt.Height = 4, 20
    plate = doc.addObject("Part::Box", "Plate")
    plate.Length, plate.Width, plate.Height = 40, 40, 5
    base = doc.addObject("Part::Box", "Base")
    base.Length, base.Width, base.Height = 200, 100, 10
    doc.recompute()
    custprops.set_text(bolt, PartNumber="ISO4762-M8x20", Description="螺栓 M8×20")
    custprops.set_text(plate, Description="连接板")
    custprops.set_text(base, Description="底座")
    sub = doc.addObject("Assembly::AssemblyObject", "A")
    k = sub.newObject("App::Link", "Plate1")
    k.LinkedObject = plate
    for i in range(4):
        k = sub.newObject("App::Link", "Bolt%d" % i)
        k.LinkedObject = bolt
        k.Placement.Base = V(5 + 30 * (i % 2), 5 + 30 * (i // 2), 5)
    for i in range(2):
        al = top.newObject("Assembly::AssemblyLink", "A_%d" % i)
        al.LinkedObject = sub
        al.Placement.Base = V(20 + 100 * i, 20, 10)
    k = top.newObject("App::Link", "Base1")
    k.LinkedObject = base
    for i in range(2):
        k = top.newObject("App::Link", "TopBolt%d" % i)
        k.LinkedObject = bolt
        k.Placement.Base = V(10 + 170 * i, 90, 10)
    for o in (bolt, plate, base):
        o.Visibility = False
    doc.recompute()
    assert asmbom.top_assembly(doc) is top
    sub.Label = "子装配 A"

    def table(kind):
        asmbom.ASK["kind"] = lambda: kind
        try:
            _click("assembly", "WQ_AssemblyBom")
        finally:
            asmbom.ASK["kind"] = asmbom._ask_kind
        sh = doc.getObject("WQ_BOM")
        out, r = [], 2
        while sh.getContents("A%d" % r):
            out.append((sh.getContents("A%d" % r).lstrip("'"), sh.getContents("C%d" % r).lstrip("'").strip(),
                        int(float(sh.get("D%d" % r)))))
            r += 1
        return out

    assert table("top") == [("1", "子装配 A", 2), ("2", "底座", 1), ("3", "螺栓 M8×20", 2)]
    assert table("parts") == [("1", "连接板", 2), ("2", "螺栓 M8×20", 10), ("3", "底座", 1)]
    ind = table("indented")
    assert ind == [("1", "子装配 A", 2), ("1.1", "连接板", 1), ("1.2", "螺栓 M8×20", 4), ("2", "底座", 1),
                   ("3", "螺栓 M8×20", 2)]
    sh = doc.getObject("WQ_BOM")
    assert sh.getContents("B3").lstrip("'") == "" and sh.getContents("B4").lstrip("'") == "ISO4762-M8x20"
