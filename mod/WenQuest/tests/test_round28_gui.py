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
    s = stdparts.insert(doc, typ, "M4", "16", FreeCAD.Placement(FreeCAD.Vector(shift, 0, 0), FreeCAD.Rotation()), asm)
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
