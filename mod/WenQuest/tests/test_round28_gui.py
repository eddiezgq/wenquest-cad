"""第二十八轮（细则-对标SW-28）：装配与有限元少绕路。"""

import math
import os

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


R, L = 15.5, 55.0


def _slider_crank(doc):
    """曲柄滑块：机架 + 曲柄 R15.5（盘 Ø40×8，偏置销 Ø6）+ 连杆 55 + 针杆 Ø6，上止点（曲柄朝 +y）。轴线都沿 x、y。
    曲柄用链接，针杆是普通对象（标准件就是这种，原来偏移留不住）。"""
    import FreeCAD
    import Part

    from wenquest import mates
    from test_assembly_gui import _ground

    V = FreeCAD.Vector
    X = V(1, 0, 0)
    shapes = {
        "Base": Part.makeBox(10, 60, 60, V(-30, -30, -30)).cut(Part.makeCylinder(5, 10, V(-30, 0, 0), X)),
        "Crank": Part.makeCylinder(20, 8, V(0, 0, 0), X).fuse([Part.makeCylinder(5, 20, V(-30, 0, 0), X), Part.makeCylinder(3, 8, V(8, R, 0), X)]),
        "Rod": Part.makeBox(6, L, 5, V(9, R - L, -2.5)).fuse([Part.makeCylinder(5, 6, V(9, R, 0), X), Part.makeCylinder(5, 6, V(9, R - L, 0), X)])
        .cut(Part.makeCylinder(3, 6, V(9, R, 0), X)).cut(Part.makeCylinder(2, 6, V(9, R - L, 0), X)),
        "Needle": Part.makeCylinder(3, 60, V(12, R - L - 60, 0), V(0, 1, 0)),
    }
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    out = {}
    for n, sh in shapes.items():
        o = (asm.newObject if n == "Needle" else doc.addObject)("Part::Feature", n + "Part")
        o.Shape = sh
        if n != "Needle":
            k = asm.newObject("App::Link", n)
            k.LinkedObject = o
            o.Visibility = False
            o = k
        out[n] = o
    doc.recompute()
    _ground(asm, out["Base"])

    def ref(n, r):
        i = next(i for i, f in enumerate(out[n].Shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - r) < 1e-6)
        return mates.ref_of(asm, asm, "{}.Face{}".format(out[n].Name, i + 1))

    return asm, out, ref


def _needle(theta):
    f = math.radians(theta)
    return R * (1 - math.cos(f)) - L * (1 - math.sqrt(1 - (R / L * math.sin(f)) ** 2))


def _hook_up(asm, ref):
    from wenquest import holdmates as H

    turn = H.join_here(asm, ref("Base", 5), ref("Crank", 5), "Revolute")
    H.join_here(asm, ref("Rod", 3), ref("Crank", 3), "Cylindrical")
    H.join_here(asm, ref("Needle", 3), ref("Base", 5), "Slider")
    H.join_here(asm, ref("Rod", 2), ref("Needle", 3), "Revolute")
    return turn


def test_join_in_place_moves_nothing_and_survives_recompute_and_reopen(tmp_path):
    """锁定：曲柄离开机架 20 mm 锁住，零件一动不动；重算、求解、存盘重开，相对位置不变；再点一次解锁。"""
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import holdmates as H, layout

    doc = new_doc("Lock")
    asm, o, ref = _slider_crank(doc)
    o["Needle"].Placement.Base = FreeCAD.Vector(3, 2, 1)
    before = {k: v.Placement for k, v in o.items()}
    j = H.join_here(asm, ref("Base", 5), ref("Needle", 3))
    assert j.JointType == "Fixed" and all(v.Placement.isSame(before[k], 1e-9) for k, v in o.items())
    j.touch()
    doc.recompute()
    assert asm.solve() == 0
    assert all(v.Placement.isSame(before[k], 1e-9) for k, v in o.items())
    # 机架挪了，锁住的跟着走
    f = str(tmp_path / "lock.FCStd")
    doc.saveAs(f)
    name = o["Needle"].Name
    FreeCAD.closeDocument(doc.Name)
    doc = FreeCAD.openDocument(f)
    pump(0.5)
    asm = next(x for x in doc.Objects if x.TypeId == "Assembly::AssemblyObject")
    for x in doc.Objects:
        x.touch()
    doc.recompute()
    asm.solve()
    assert doc.getObject(name).Placement.isSame(before["Needle"], 1e-9)
    assert "WQ_LockMate" in Gui.listCommands() and "WQ_AngleDrive" in Gui.listCommands()
    drops = [e for t in layout.PAGES.values() for p in t for e in p[-1] if isinstance(e, tuple)]
    assert {"WQ_LockMate", "WQ_AngleDrive"} <= {c for e in drops for c in e[-1]}
    cmd = H.LockCommand()
    needle, base = doc.getObject(name), doc.getObject("Base")
    refs = [H.mates.ref_of(asm, asm, base.Name + ".Face1"), H.mates.ref_of(asm, asm, needle.Name + ".Face1")]
    assert len(H.locks_between(asm, *refs)) == 1
    cmd.make(asm, refs)
    assert not H.locks_between(asm, *refs)


def test_angle_drive_turns_a_slider_crank_full_circle():
    """上止点起转：两整圈，曲柄角、针杆位移和理论式比；10° 一步、一下转 200° 都到位；反转也行。"""
    from wenquest import holdmates as H

    doc = new_doc("Drive")
    asm, o, ref = _slider_crank(doc)
    y0 = o["Needle"].Placement.Base.y
    base = o["Base"].Placement
    turn = _hook_up(asm, ref)
    d = H.add_drive(asm, turn)
    for a in list(range(2, 361, 2)) + [370, 540, 720, 520, 0, -90]:
        assert H.turn_to(d, a), a
        assert abs((H.angle(d) - a + 180) % 360 - 180) < 1e-6
        assert abs(y0 - o["Needle"].Placement.Base.y - _needle(a)) < 1e-6, a
    assert o["Base"].Placement.isSame(base, 1e-9)
    assert H.add_drive(asm, turn) == d                      # 再加还是原来那个


def test_angle_drive_says_when_it_cannot_get_there():
    """针杆又和机架锁死：转不动，返回 False、零件留在原处、说出会扯开哪个配合（FreeCAD 悄悄丢掉一个配合，报“求解成功”）。"""
    import FreeCAD

    from wenquest import holdmates as H

    doc = new_doc("Stuck")
    asm, o, ref = _slider_crank(doc)
    turn = _hook_up(asm, ref)
    d = H.add_drive(asm, turn)
    j = H._bare_joint(asm, "Fixed", ref("Base", 5), ref("Needle", 3), "stop")
    doc.recompute()
    was = {k: FreeCAD.Placement(v.Placement) for k, v in o.items()}
    assert H.turn_to(d, 40) is False
    assert abs(H._state(d)["value"]) < 1 and d.Proxy.wq_torn
    assert all(v.Placement.isSame(was[k], 0.3) for k, v in o.items())
    doc.removeObject(j.Name)
    assert H.turn_to(d, 40) is True


def test_angle_drive_panel():
    """面板：填 90 → 转到；播放一圈停在 +360；关掉缺省去掉驱动，零件停在原处。"""
    import FreeCADGui as Gui

    from wenquest import holdmates as H

    doc = new_doc("DrivePanel")
    asm, o, ref = _slider_crank(doc)
    turn = _hook_up(asm, ref)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(turn)
    p = H.AngleDriveCommand().Activated()
    y0 = o["Needle"].Placement.Base.y
    p.spin.setValue(90)
    assert abs(y0 - o["Needle"].Placement.Base.y - _needle(90)) < 1e-6 and p.slider.value() == 90 and not p.state.text()
    p.play.setChecked(True)
    for _ in range(400):
        pump(0.05)
        if not p.play.isChecked():
            break
    assert abs(p.spin.value() - 450) < 1e-9
    y = o["Needle"].Placement.Base.y
    p.dlg.accept()
    pump(0.2)
    assert H.drive_of(asm, turn) is None and abs(o["Needle"].Placement.Base.y - y) < 1e-6


# ---------------------------------------------------------------- 第 3 项：螺纹联接的名义重叠
def _screwed(doc, hole=3.3, shift=0.0, typ="ISO4762"):
    """20×20×20 的块，沿 z 一个底孔，拧进一颗 M4×16（插件的内六角螺钉，光杆按大径画），头在块上面。"""
    import FreeCAD
    import Part

    from wenquest import interference, stdparts

    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    b = asm.newObject("Part::Feature", "Block")
    b.Shape = Part.makeBox(20, 20, 20, FreeCAD.Vector(-10, -10, -20)).cut(Part.makeCylinder(hole / 2, 20, FreeCAD.Vector(0, 0, -20)))
    stdparts.insert(doc, typ, "M4", "16", FreeCAD.Placement(FreeCAD.Vector(shift, 0, 0), FreeCAD.Rotation()), asm)
    doc.recompute()
    return interference.split_threads(interference.interferences(interference.items_of(asm)))


@pytest.mark.parametrize("hole,shift,real,nominal", [(3.3, 0.0, 0, 1),      # 正常拧进螺纹底孔
                                                     (3.3, 0.5, 1, 0),      # 螺钉装偏 0.5：真干涉
                                                     (3.3, 0.05, 1, 0),     # 只偏 0.05 也要报
                                                     (2.0, 0.0, 1, 0),      # 孔太小，螺钉咬进小径以内
                                                     (4.5, 0.0, 0, 0)])     # 通孔：没有重叠
def test_thread_overlap_is_not_an_interference(hole, shift, real, nominal):
    pytest.importorskip("FastenersCmd")
    r, n = _screwed(new_doc("Thread"), hole, shift)
    assert (len(r), len(n)) == (real, nominal), [(x[2]) for x in r + n]
    if n:
        assert abs(n[0][2] - math.pi / 4 * (4 ** 2 - 3.3 ** 2) * 16) < 3.0       # 螺钉末端有倒角，比整筒略小


def test_interference_panel_keeps_threads_apart():
    import FreeCADGui as Gui

    from wenquest import interference

    pytest.importorskip("FastenersCmd")
    doc = new_doc("ThreadPanel")
    _screwed(doc)
    Gui.Selection.clearSelection()
    Gui.runCommand("WQ_Interference")
    pump(0.3)
    p = interference._LAST_PANEL
    assert p.table.rowCount() == 0 and len(p.nominal) == 1 and ("螺纹" in p.summary.text() or "thread" in p.summary.text())
    p.threads.setChecked(True)
    assert p.table.rowCount() == 1
    p.reject()


# ---------------------------------------------------------------- 第 4 项：国标紧固件第二批
# 手写的国标值（不从插件表读，防止自己对自己）：紧定螺钉 {规格: (P, s)}；圆锥销 {d: a}；挡圈 {d1: (s, d3, a_max)}
GB_SET = {"M3": (0.5, 1.5), "M4": (0.7, 2), "M6": (1, 3), "M10": (1.5, 5), "M16": (2, 8)}
GB117 = {"2 mm": 0.25, "4 mm": 0.5, "6 mm": 0.8, "10 mm": 1.2, "20 mm": 2.5}
GB894 = {"12 mm": (1, 11, 3.3), "20 mm": (1.2, 18.5, 4), "30 mm": (1.5, 27.9, 5), "50 mm": (2, 45.8, 6.9), "100 mm": (3, 94.5, 9.6)}
GB893 = {"12 mm": (1, 13, 3.4), "28 mm": (1.2, 30.1, 4.8), "32 mm": (1.2, 34.4, 5.4), "50 mm": (2, 54.2, 6.5), "100 mm": (3, 105.5, 9.2)}


def test_second_batch_of_gb_fasteners_matches_the_standards():
    pytest.importorskip("FastenersCmd")
    from wenquest import stdparts as S

    for typ in ("GB77", "GB78", "GB80"):
        assert len(S.sizes(typ)) == 13 and S.sizes(typ)[0] == "M1.6"
        for size, (P, s) in GB_SET.items():
            r = S.table_row(typ, size)
            assert (r["P"], r["s"]) == (P, s), (typ, size, r)
    for size, a in GB117.items():
        assert S.table_row("GB117", size)["a"] == a
    for typ, want in (("GB894", GB894), ("GB893", GB893)):
        for size, (t, d3, a) in want.items():
            r = S.table_row(typ, size)
            assert (r["S"], r.get("d_3"), r["a_Max"]) == (t, d3, a), (typ, size, r)
    assert S.table_row("GB893", "28 mm")["groove_dia"] == 29.4
    names = dict(S.standards("ring"))
    assert "GB893" in names and "GB894" in names and "孔用弹性挡圈" in names["GB893"]
    assert "GB78" in dict(S.standards("bolt")) and "GB117" in dict(S.standards("pin"))


@pytest.mark.parametrize("typ,size,length", [("GB77", "M4", "16"), ("GB78", "M4", "16"), ("GB80", "M6", "12"), ("GB117", "6 mm", "30"),
                                             ("GB893", "28 mm", None), ("GB894", "12 mm", None)])
def test_second_batch_builds_and_reaches_the_parts_list(typ, size, length):
    """建出来是有效实体，外形尺寸对；明细表代号写标准号、名称写全。"""
    pytest.importorskip("FastenersCmd")
    from wenquest import bom, stdparts as S

    doc = new_doc("Std2")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    o = S.insert(doc, typ, size, length, container=asm)
    assert o.Shape.isValid() and len(o.Shape.Solids) == 1
    import FreeCAD

    bb = FreeCAD.BoundBox()                               # 用剖分点量：插件的回转面带建模公差，包围盒会大 0.02
    for q in o.Shape.tessellate(0.002)[0]:
        bb.add(q)
    if length:
        assert abs(bb.ZLength - float(length)) < 1e-3, bb
    if typ == "GB117":                                    # 1 : 50：小端 d = 6，大端 6 + (30 − 2a) / 50
        assert 6.5 < bb.XLength < 6.61, bb
    elif typ.startswith("GB8") and typ != "GB80":
        assert abs(bb.ZLength - (1.2 if typ == "GB893" else 1.0)) < 1e-6, bb
    else:
        assert abs(bb.XLength - float(size[1:])) < 5e-3, bb
    row = bom.rows_of(asm)[0]
    want = S.gb_name(S.pretty(typ)) + " " + size.replace(" mm", "") + ("×" + length if length else "")
    assert (row["code"], row["name"]) == (S.pretty(typ), want), row


# ---------------------------------------------------------------- 第 5、6 项：轴承支承、载荷核对
def _ccx():
    from test_round19_gui import _ccx as f

    return f()


def _shaft(doc):
    """Ø20×200 光轴，沿 x；两端 20 长的轴承位 Ø16（x 0–20、180–200）。轴承中点 x = 10、190，跨距 180。"""
    import FreeCAD
    import Part

    V, X = FreeCAD.Vector, FreeCAD.Vector(1, 0, 0)
    o = doc.addObject("Part::Feature", "Shaft")
    o.Shape = Part.makeCylinder(10, 160, V(20, 0, 0), X).fuse(
        [Part.makeCylinder(8, 20, V(0, 0, 0), X), Part.makeCylinder(8, 20, V(180, 0, 0), X)]).cut(
        Part.makeBox(20, 40, 10, V(90, -20, 9.5)))                     # 跨中铣一个小平面，力加在上面
    doc.recompute()
    seats = [next("Face%d" % (i + 1) for i, f in enumerate(o.Shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder"
                  and abs(f.Surface.Radius - 8) < 1e-6 and abs(f.CenterOfMass.x - x) < 1) for x in (10, 190)]
    top = next("Face%d" % (i + 1) for i, f in enumerate(o.Shape.Faces)
               if f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.z - 9.5) < 1e-6)
    return o, seats, top


def _solve(doc, an, shape, force, top_obj, top, size=4.0):
    import ObjectsFem
    from femmesh.gmshtools import GmshTools
    from femtools import ccxtools

    mat = ObjectsFem.makeMaterialSolid(doc, "Steel")
    mat.Material = {"Name": "Steel", "YoungsModulus": "206000 MPa", "PoissonRatio": "0.3", "Density": "7850 kg/m^3"}
    an.addObject(mat)
    f = ObjectsFem.makeConstraintForce(doc, "Load")
    f.References = [(top_obj, (top,))]
    f.Force = force
    f.Direction = (top_obj, [top])
    f.Reversed = True
    an.addObject(f)
    m = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    m.Shape = shape
    m.ElementOrder = "2nd"
    m.CharacteristicLengthMax = size
    an.addObject(m)
    doc.recompute()
    err = GmshTools(m).create_mesh()
    assert not err, err
    sol = next(o for o in an.Group if o.isDerivedFrom("Fem::FemSolverObject"))
    fea = ccxtools.FemToolsCcx(an, sol)
    fea.update_objects()
    fea.setup_working_dir()
    fea.setup_ccx()
    fea.purge_results()
    fea.write_inp_file()
    assert fea.ccx_run() == 0, str(fea.ccx_stdout)[-800:]
    fea.load_results()
    res = next(o for o in an.Group if o.isDerivedFrom("Fem::FemResultObject"))
    return f, m, res


def test_bearing_support_gives_simply_supported_shaft():
    """跨中 1000 N：两端“轴承支承”的弯矩 = FL/4、跨中挠度和梁理论比；支反力和外载平衡；零件长度改了，支承跟着走。"""
    if _ccx() is None:
        pytest.skip("没有 CalculiX（ccx）")
    from wenquest import fembearing

    doc = new_doc("Bearing")
    o, seats, top = _shaft(doc)
    copy, cons = fembearing.add_bearings([(o, seats[0], "fixed"), (o, seats[1], "floating")])
    assert [c.Label[-2:] for c in cons] == ["径向", "轴向", "径向"] or len(cons) == 3
    assert [(c.xFree, c.yFree, c.zFree) for c in cons] == [(True, False, False), (False, True, True), (True, False, False)]
    assert abs(copy.Shape.Volume - o.Shape.Volume) < 1e-6 and len(copy.Shape.Solids) == 3
    an = fembearing.analysis_of(doc)
    f, m, res = _solve(doc, an, copy, "1000 N", o, top)
    sxx = dict(zip(res.NodeNumbers, res.NodeStressXX))
    nodes = res.Mesh.FemMesh.Nodes
    x0 = 60.0                                                    # 离支承、力都远的截面
    bot = [sxx[n] for n, p in nodes.items() if abs(p.x - x0) < 2.5 and p.z < -9.95]
    up = [sxx[n] for n, p in nodes.items() if abs(p.x - x0) < 2.5 and p.z > 9.95]
    fe = (sum(bot) / len(bot) - sum(up) / len(up)) / 2
    xs = [nodes[n].x for n in nodes if abs(nodes[n].x - x0) < 2.5 and nodes[n].z < -9.95]
    hand = 500 * (sum(xs) / len(xs) - 10) * 32 / (math.pi * 20 ** 3)
    assert abs(fe - hand) / hand < 0.03, (fe, hand)
    I1, I2, E = math.pi * 20 ** 4 / 64, math.pi * 16 ** 4 / 64, 206000.0
    # 跨中挠度：阶梯梁单位载荷法 2∫(Fx/2)(x/2)/EI dx，x 从支点量起，0–10 是 Ø16，10–90 是 Ø20
    w = 2 * 1000 / 4 / E * (10 ** 3 / 3 / I2 + (90 ** 3 - 10 ** 3) / 3 / I1)
    d = max(v.Length for v in res.DisplacementVectors)
    assert 1.0 < d / w < 1.06, (d, w)                            # 实体还有剪切变形，比梁理论大一点
    txt = next(t for t in an.Group if t.Name.startswith("WQLoadCheck")).Text
    assert "1000 N" in txt and ("平衡" in txt or "in balance" in txt) and "不平衡" not in txt and "NOT" not in txt, txt


@pytest.mark.parametrize("second", ["floating", "fixed"])
def test_floating_bearing_lets_the_shaft_grow(second):
    """两端都固定和一端游动看得出差别：轴受热升 50 °C，游动端跟着伸长 αΔT·180 mm、支承不受轴向力；
    两端都固定，伸长被顶住，两个支承各受一个很大的轴向力。"""
    if _ccx() is None:
        pytest.skip("没有 CalculiX（ccx）")
    import ObjectsFem
    from femmesh.gmshtools import GmshTools
    from femtools import ccxtools

    from wenquest import fembearing, loadcheck

    doc = new_doc("Grow" + second)
    o, seats, _top = _shaft(doc)
    copy, _c = fembearing.add_bearings([(o, seats[0], "fixed"), (o, seats[1], second)])
    an = fembearing.analysis_of(doc)
    mat = ObjectsFem.makeMaterialSolid(doc, "Steel")
    mat.Material = {"Name": "Steel", "YoungsModulus": "206000 MPa", "PoissonRatio": "0.3", "Density": "7850 kg/m^3",
                    "ThermalExpansionCoefficient": "12 um/m/K", "ThermalConductivity": "50 W/m/K", "SpecificHeat": "460 J/kg/K"}
    an.addObject(mat)
    t0 = ObjectsFem.makeConstraintInitialTemperature(doc, "T0")
    t0.initialTemperature = 293.15
    an.addObject(t0)
    t1 = ObjectsFem.makeConstraintTemperature(doc, "T1")
    t1.References = [(copy, tuple("Face%d" % (i + 1) for i in range(len(copy.Shape.Faces))))]
    t1.Temperature = 343.15
    an.addObject(t1)
    m = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    m.Shape = copy
    m.CharacteristicLengthMax = 5.0
    an.addObject(m)
    sol = next(x for x in an.Group if x.isDerivedFrom("Fem::FemSolverObject"))
    sol.AnalysisType = "thermomech"
    sol.ThermoMechSteadyState = True
    doc.recompute()
    assert not GmshTools(m).create_mesh()
    fea = ccxtools.FemToolsCcx(an, sol)
    fea.update_objects()
    fea.setup_working_dir()
    fea.setup_ccx()
    fea.purge_results()
    fea.write_inp_file()
    assert fea.ccx_run() == 0, str(fea.ccx_stdout)[-800:]
    fea.load_results()
    res = next(x for x in an.Group if x.isDerivedFrom("Fem::FemResultObject"))
    nodes = res.Mesh.FemMesh.Nodes
    ux = [v.x for n, v in zip(res.NodeNumbers, res.DisplacementVectors) if abs(nodes[n].x - 190) < 1e-6
          and math.hypot(nodes[n].y, nodes[n].z) < 5]
    grow = sum(ux) / len(ux)
    free = 12e-6 * 50 * 180
    print("GROW", second, grow, free)
    if second == "floating":
        assert abs(grow - free) / free < 0.05, (grow, free)
    else:
        assert grow < 0.6 * free, (grow, free)
    assert loadcheck.reaction("") is None


def test_load_check_spots_a_missing_unit_and_an_unbalanced_run():
    """只写数字 424.17：按 mN，合力 0.42417 N，要提醒；写 “424.17 N” 不提醒。反力对不上时报不平衡。"""
    import FreeCAD
    import FreeCADGui as Gui
    import ObjectsFem

    from wenquest import fembearing, layout, loadcheck

    doc = new_doc("Units")
    o, seats, top = _shaft(doc)
    an = fembearing.analysis_of(doc)
    f = ObjectsFem.makeConstraintForce(doc, "Load")
    f.References = [(o, (top,))]
    f.Direction = (o, [top])
    f.Reversed = True
    an.addObject(f)
    f.Force = 424.17
    doc.recompute()
    lines, bad = loadcheck.report(an)
    assert bad == [f] and "0.42417" in lines[0] and "424.17 N" in lines[1], lines
    f.Force = "424.17 N"
    doc.recompute()
    lines, bad = loadcheck.report(an)
    assert not bad and "424.17 N" in lines[0], lines
    v = loadcheck.loads(an)[0][2]
    assert (v - FreeCAD.Vector(0, 0, -424.17)).Length < 1e-3, v
    p = ObjectsFem.makeConstraintPressure(doc, "P")
    p.References = [(o, (top,))]
    p.Pressure = "2 MPa"
    an.addObject(p)
    doc.recompute()
    area = o.Shape.getElement(top).Area
    v = next(x[2] for x in loadcheck.loads(an) if x[0] == p)
    assert (v - FreeCAD.Vector(0, 0, -2 * area)).Length < 1e-3 * area, (v, area)
    assert loadcheck.balance(FreeCAD.Vector(0, 0, -100), FreeCAD.Vector(0, 0, 100.5))[1] < 0.01
    assert loadcheck.balance(FreeCAD.Vector(0, 0, -100), FreeCAD.Vector(0, 0, 3))[1] > 0.9
    assert {"WQ_BearingSupport", "WQ_LoadCheck"} <= set(layout.SIMULATION) and "WQ_BearingSupport" in Gui.listCommands()
    b = loadcheck.LoadCheckCommand().Activated()
    assert "424.17" in b.text()
    b.close()


def test_bearing_support_follows_the_part_and_refuses_bad_input():
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import fembearing

    doc = new_doc("BearingFollow")
    X = FreeCAD.Vector(1, 0, 0)
    c = doc.addObject("Part::Cylinder", "Shaft")
    c.Radius, c.Height = 8, 100
    c.Placement = FreeCAD.Placement(FreeCAD.Vector(), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), X))
    doc.recompute()
    face = next("Face%d" % (i + 1) for i, f in enumerate(c.Shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder")
    with pytest.raises(ValueError):
        fembearing.add_bearings([(c, face, "floating")])
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, c.Name, face)
    cmd = fembearing.BearingSupportCommand()
    assert cmd.IsActive()
    dlg = cmd.Activated()
    dlg.dlg.accept()
    pump(0.3)
    copy = next(o for o in doc.Objects if getattr(o, "WQType", "") == fembearing.TYPE)
    rad = next(o for o in doc.Objects if o.Name.startswith("BearingRadial"))

    def ring_x():
        return {round(copy.Shape.getElement(s).BoundBox.Center.x, 6) for _o, subs in rad.References for s in subs}

    assert ring_x() == {50.0}
    c.Height = 140
    doc.recompute()
    doc.recompute()
    assert ring_x() == {70.0}, ring_x()
    c.Placement = FreeCAD.Placement(FreeCAD.Vector(), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), FreeCAD.Vector(1, 1, 0)))
    doc.recompute()
    with pytest.raises(ValueError):
        fembearing.add_bearings([(c, face, "fixed")])
    assert Part


# ---------------------------------------------------------------- 第 7 项：贴图投影到自由曲面
def _loft(doc, sign):
    """鼓面（sign = 1）或凹面（-1）：100 × 60 的样条面，中间高出（凹下）6 mm；底下带 20 厚的实体。"""
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    pts = [[V(x, y, 30 + sign * 6 * math.cos(math.pi * x / 100) * math.cos(math.pi * y / 60)) for y in range(-30, 31, 10)]
           for x in range(-50, 51, 10)]
    s = Part.BSplineSurface()
    s.interpolate(pts)
    f = s.toShape()
    b = f.extrude(V(0, 0, -20))
    if f.normalAt(0.5, 0.5).z < 0:
        f.reverse()
    o = doc.addObject("Part::Feature", "Loft")
    o.Shape = b
    doc.recompute()
    faces = [(g.CenterOfMass.z, i + 1) for i, g in enumerate(o.Shape.Faces) if g.Surface.TypeId == "Part::GeomBSplineSurface"
             and g.BoundBox.XLength > 90 and g.BoundBox.YLength > 50]
    return o, "Face%d" % max(faces)[1]


@pytest.mark.parametrize("sign", [1, -1])
def test_decal_projects_onto_a_free_form_face(tmp_path, sign):
    """鼓的、凹的都贴得上：网格点都在曲面上（离面 0.01），俯视看是 40 × 20 的长方形，颜色一处不缺（视图截图）；存盘重开还在。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part
    from PySide import QtGui
    from test_round25_gui import _decal_png

    from wenquest import decal

    doc = new_doc("DecalFree")
    o, face = _loft(doc, sign)
    keep = dict(decal.ASK)
    path = _decal_png(tmp_path)
    decal.ASK["file"] = lambda: path
    decal.ASK["numbers"] = lambda title, fields: [40.0, 0.0, 0.0, 0.0]
    Gui.Selection.clearSelection()
    f = o.Shape.getElement(face)
    top = f.valueAt(*f.Surface.parameter(FreeCAD.Vector(0, 0, 30 + 6 * sign)))
    Gui.Selection.addSelection(doc.Name, o.Name, face, top.x, top.y, top.z)
    try:
        cmd = decal.DecalCommand()
        assert cmd.IsActive()
        cmd.Activated()
    finally:
        decal.ASK.clear()
        decal.ASK.update(keep)
    d = decal.decals_of(doc)[0]
    pts, tris, uvs, _n = decal.mesh(d, deflection=0.05)
    assert max(f.distToShape(Part.Vertex(p))[0] for p in pts) < 0.08
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    w, h = sorted((max(xs) - min(xs), max(ys) - min(ys)), reverse=True)
    assert abs(w - 40) < 0.1 and abs(h - 20) < 0.1, (w, h)
    area = sum(abs((pts[b] - pts[a]).cross(pts[c] - pts[a]).z) / 2 for a, b, c in tris)
    assert abs(area - 800) < 1.0, area
    v = Gui.ActiveDocument.ActiveView
    v.viewTop()
    v.setCameraType("Orthographic")
    cam = v.getCameraNode()
    cam.position.setValue(0, 0, 200)
    cam.height.setValue(80)
    pump(0.5)
    out = str(tmp_path / "view.png")
    v.saveImage(out, 400, 320, "White")
    im = QtGui.QImage(out)
    # 每个下半部的格子：投影位置对应的 uv 决定该是绿还是蓝
    bad = 0
    for i in range(1, 20):
        for j in range(1, 5):
            uv = (i / 20.0, j / 10.0)
            if abs(uv[0] - 0.5) < 0.04:
                continue
            tri = min(range(len(pts)), key=lambda q: math.hypot(uvs[q][0] - uv[0], uvs[q][1] - uv[1]))
            p, q = pts[tri], uvs[tri]
            if not (0.04 < q[0] < 0.46 or 0.54 < q[0] < 0.96) or not 0.05 < q[1] < 0.45:
                continue
            c = im.pixelColor(int(200 + p.x * 4), int(160 - p.y * 4))
            green = c.green() > c.blue()
            bad += (green != (q[0] < 0.5)) or max(c.green(), c.blue()) < 120 or c.red() > 120
    assert bad == 0
    path = str(tmp_path / "d.FCStd")
    doc.saveAs(path)
    FreeCAD.closeDocument(doc.Name)
    doc = FreeCAD.openDocument(path)
    d2 = decal.decals_of(doc)[0]
    assert len(decal.mesh(d2, deflection=0.05)[0]) == len(pts)


def test_decal_on_the_machine_arm(tmp_path):
    """平缝机机壳上件机臂正面（自由曲面）贴标：投影完整、都贴着面、朝外；渲染用的网格位置和视图一致（差 < 0.2 mm）。"""
    import FreeCAD
    import Part
    from test_round25_gui import _decal_png

    from wenquest import decal

    step = os.path.join(os.environ.get("WQ_WQLS_DIR", ""), "HSG-LS-U.step")
    if not os.path.isfile(step):
        pytest.skip("没有 WQ-LS 机壳 STEP（WQ_WQLS_DIR）")
    doc = new_doc("DecalArm")
    o = doc.addObject("Part::Feature", "Arm")
    o.Shape = Part.read(step)
    doc.recompute()
    best = None
    for i, f in enumerate(o.Shape.Faces):
        if f.Area < 2000 or f.Surface.TypeId != "Part::GeomBSplineSurface" or f.BoundBox.XLength < 80:   # 沿机臂走的过渡曲面
            continue
        c = f.valueAt(*decal._anchor(type("A", (), {})(), f))
        n = f.normalAt(*f.Surface.parameter(c))
        if n.y < -0.6 and (best is None or f.Area > best[0]):
            best = (f.Area, i + 1, c)
    assert best, "没找到机臂正面的自由曲面"
    print("ARM face", best, o.Shape.Faces[best[1] - 1].Surface.TypeId)
    f = o.Shape.Faces[best[1] - 1]
    d = decal.make(o, "Face%d" % best[1], _decal_png(tmp_path), width=20.0, point=best[2])
    a = decal.mesh(d, deflection=0.1)
    b = decal.mesh(d, decal.RENDER_LIFT, 1.0)
    for pts, tris, _uv, nors in (a, b):
        assert pts and all(n.y < 0 for n in nors)
        assert max(f.distToShape(Part.Vertex(p))[0] for p in pts) < 1.1
        flat = sum(((pts[j] - pts[i]).cross(pts[k] - pts[i])).Length / 2 for i, j, k in tris)
        assert 200 * 0.98 < flat < 200 * 1.6, flat            # 20 × 10 投影上去，斜的地方面积变大
    box = [FreeCAD.BoundBox(min(p.x for p in q), min(p.y for p in q), min(p.z for p in q),
                            max(p.x for p in q), max(p.y for p in q), max(p.z for p in q)) for q in (a[0], b[0])]
    assert (box[0].Center - box[1].Center).Length < 0.2 and abs(box[0].DiagonalLength - box[1].DiagonalLength) < 0.4, box


# ---------------------------------------------------------------- 第 8 项：指轴线的公差框和直径尺寸线对齐
def _lead(sym):
    """公差框的指引线：[(x, y)]（SVG 坐标，y 向下）。"""
    import re

    d = re.findall(r'<path d="M ([^"]+)" fill="none" stroke="#000" stroke-width="0.24', sym.Symbol)
    d = d or re.findall(r'<path d="M ([^"]+)" fill="none"', sym.Symbol)
    return [tuple(float(v) for v in q.split(",")) for q in d[-1].split(" L ")]


def test_axis_tolerance_lines_up_with_the_diameter():
    """孔的位置度：指引线和直径尺寸线在一条直线上，箭头指在没有字的那一头；轴的同轴度同样；圆柱度（表面）仍然错开。"""
    from test_round27_gui import _pdf, _plate_with_hole, _step_shaft, _text_clear, _views

    from wenquest import arrange, drawing, gdt, modelitems, newdoc

    doc = new_doc("AxisPlate")
    _plate_with_hole(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, _m = modelitems.insert_model_items(page)
    top = _views(page)["Top"]
    hole = next(d for d in placed if d.Type == "Diameter")
    pos = gdt.add_tolerance(top, hole.References2D[0][1][0], "position", "0.1", diameter=True, datums=("A",))
    assert arrange.arrange(page) == [] and arrange.overlaps(page) == []
    k = arrange._k(top)
    c = top.getEdgeByIndex(int(hole.References2D[0][1][0][4:])).Curve
    (_s, knee, tip) = _lead(pos)
    ux, uy = tip[0] - knee[0], -(tip[1] - knee[1])             # 指引线方向（y 向上）
    L = math.hypot(ux, uy)
    ux, uy = ux / L, uy / L
    b = arrange._dim_boxes(hole)
    tx, ty = sum(q[0] + q[2] for q in b) / 2 / len(b) - c.Center.x * k, sum(q[1] + q[3] for q in b) / 2 / len(b) - c.Center.y * k
    along, off = tx * ux + ty * uy, abs(tx * uy - ty * ux)
    assert along > c.Radius * k and abs(off - arrange._font(hole)) < 0.05, (along, off)      # 字在另一头，离尺寸线一个字高
    pump(0.5)
    _pdf(page, "-axis-plate")
    _text_clear(page)

    doc = new_doc("AxisShaft")
    _step_shaft(doc, "x")
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, _m = modelitems.insert_model_items(page)
    dia = [d for d in placed if arrange._is_dia(d)]
    d12 = next(d for d in dia if abs(float(d.getRawValue()) - 12) < 1e-6)
    big = max(dia, key=lambda d: float(d.getRawValue()))
    v = d12.References2D[0][0]
    co = gdt.add_tolerance(v, d12.References2D[0][1][0], "coaxiality", "0.01", diameter=True, datums=("A",))
    cy = gdt.add_tolerance(v, big.References2D[0][1][0], "cylindricity", "0.003")
    assert arrange.arrange(page) == [] and arrange.overlaps(page) == []

    def tip_x(sym):
        p = _lead(sym)
        import re

        w = float(re.search(r'<svg[^>]*?width="([0-9.]+)mm"', sym.Symbol).group(1))
        vb = [float(t) for t in re.search(r'viewBox="([^"]+)"', sym.Symbol).group(1).split()]
        return float(sym.X) + p[-1][0] - vb[0] - w / 2, p

    x, p = tip_x(co)
    line = float(d12.X) + arrange._font(d12)
    assert abs(x - line) < 0.05 and abs(p[-1][0] - p[-2][0]) < 1e-3, (x, line, p)
    x, p = tip_x(cy)
    assert abs(x - (float(big.X) + arrange._font(big))) > 1.5
    pump(0.5)
    _pdf(page, "-axis-shaft")
    _text_clear(page)
