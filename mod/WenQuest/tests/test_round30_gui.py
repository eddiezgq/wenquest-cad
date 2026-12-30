"""细则-对标SW-30：坏网格（第一批）。"""

import os

import pytest
from wenquest.fcapi import view_message


pytestmark = pytest.mark.gui
GMSH = "User parameter:BaseApp/Preferences/Mod/Fem/Gmsh"


def _tet10(m):
    """直角四面体（边长 1），第一条边的中间节点放在 x = m（正常是 0.5）。"""
    import Fem

    fm = Fem.FemMesh()
    p = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (m, 0, 0), (.5, .5, 0), (0, .5, 0), (0, 0, .5), (.5, 0, .5), (0, .5, .5)]
    for i, q in enumerate(p):
        fm.addNode(*q, i + 1)
    fm.addVolume(list(range(1, 11)))
    return fm


def test_bad_element_against_hand_jacobian():
    """手算：第一条边 x(ξ) = 4mξ(1−ξ) + ξ(2ξ−1)，角点处 dx/dξ = 4m − 1，另一头 3 − 4m。
    m = 0.5 → 1、1；m = 0.25 → 0（刚好坏）；m = 0.2 → −0.2 / 2.2。"""
    from wenquest import meshcheck as M

    assert M.bad_elements(_tet10(0.5)) == []
    assert M.bad_elements(_tet10(0.35)) == []                    # 0.4 / 1.6 = 0.25：歪一点，还能用
    (b,) = M.bad_elements(_tet10(0.25))
    assert abs(b[1]) < 1e-9 and b[2] == pytest.approx((.25, .25, .25))
    (b,) = M.bad_elements(_tet10(0.2))
    assert b[1] == pytest.approx(-0.2 / 2.2, abs=1e-9)


def _shaft_mesh(name, size=2.0):
    """上轴 LS-101 带轴承支承、曲柄力的静力分析，不求解。"""
    import FreeCAD as App
    import test_walk_ls_gui as T
    from femtools import ccxtools

    class Stop(Exception):
        pass

    def stop(*_a, **_k):
        raise Stop

    real = ccxtools.FemToolsCcx
    ccxtools.FemToolsCcx = stop
    try:
        T._shaft_fea("static", size=size)
    except Stop:
        pass
    finally:
        ccxtools.FemToolsCcx = real
    return next(o for o in App.ActiveDocument.Objects if o.TypeId.startswith("Fem::FemMeshShape"))


def test_new_mesh_defaults_and_same_mesh_every_time():
    """新建网格：Netgen 优化打开、1 线程；同一个零件划三次，节点位置都一样，没有坏单元。"""
    import FreeCAD as App
    from femmesh.gmshtools import GmshTools

    from wenquest import meshcheck as M

    m = _shaft_mesh("a")
    assert m.OptimizeNetgen and m.HighOrderOptimize == "None"
    assert App.ParamGet(GMSH).GetInt("NumOfThreads", 0) == 1
    first = None
    for _i in range(3):
        GmshTools(m).create_mesh()
        assert M.check(m) == []
        pts = [tuple(v) for _k, v in sorted(m.FemMesh.Nodes.items())]
        first = first or pts
        assert len(pts) == len(first)
        assert max(abs(a - b) for p, q in zip(pts, first) for a, b in zip(p, q)) < 1e-9      # 只差浮点末位
    assert not [o for o in m.Document.Objects if o.Name.startswith(M.MARK)]
    assert "没有坏单元" in M.summary(m) or "no bad" in M.summary(m)


def _box_mesh(name):
    """20×10×5 方块，二阶网格。返回 (网格对象, 划网格工具)。"""
    import ObjectsFem
    import Part
    from femmesh.gmshtools import GmshTools

    from fcutil import new_doc

    doc = new_doc(name)
    o = doc.addObject("Part::Feature", "Box")
    o.Shape = Part.makeBox(20, 10, 5)
    an = ObjectsFem.makeAnalysis(doc, "Analysis")
    m = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    m.Shape = o
    m.ElementOrder = "2nd"
    m.CharacteristicLengthMax = 4
    an.addObject(m)
    doc.recompute()
    tool = GmshTools(m)
    tool.create_mesh()
    assert m.FemMesh.VolumeCount > 0
    return m, tool


def _spoil(m):
    """把第一个单元第一条边的中间节点挪到离角点 0.15 处（手算 4 × 0.15 − 1 < 0，必坏）。返回坏单元大致位置。"""
    import Fem

    old = m.FemMesh
    first = old.getElementNodes(old.Volumes[0])
    nodes = dict(old.Nodes)
    a, b = nodes[first[0]], nodes[first[1]]
    nodes[first[4]] = a + (b - a) * 0.15
    fm = Fem.FemMesh()
    for k, v in nodes.items():
        fm.addNode(v.x, v.y, v.z, k)
    for k in old.Volumes:
        fm.addVolume(list(old.getElementNodes(k)), k)
    m.FemMesh = fm
    return a


def test_bad_elements_are_found_and_straightened(monkeypatch):
    """弄坏一个中间节点（各平台的 gmsh 版本不同，不指望它自己出坏的）：查得出、位置对；修不了时红球标在那里；
    修的时候只动这个节点，拉回两端点的正中，别的节点不动，红球收掉。"""
    from FreeCAD import Vector

    from wenquest import loadcheck
    from wenquest import meshcheck as M

    m, tool = _box_mesh("b")
    assert M.check(m) == []
    good = dict(m.FemMesh.Nodes)
    at = _spoil(m)
    fix = M.straighten
    monkeypatch.setattr(M, "straighten", lambda fm: ({}, 0.0))
    M.after_mesh(tool)
    bad = M.check(m)
    print("BAD", bad)
    assert bad and bad[0][1] == pytest.approx((4 * .15 - 1) / (3 - 4 * .15), abs=1e-9)            # 手算
    assert min((Vector(*b[2]) - at).Length for b in bad) < 5
    ball = next(o for o in m.Document.Objects if o.Name.startswith(M.MARK))
    assert len(ball.Shape.Solids) == len(bad) and ball.Shape.BoundBox.isInside(*bad[0][2])
    assert ball.ViewObject.ShapeColor[0] > 0.8 and ball.ViewObject.ShapeColor[1] < 0.2
    line = loadcheck.mesh_line(m.getParentGroup())[0]
    assert "{:.2f}".format(bad[0][2][0]) in line and ("不可信" in line or "cannot be trusted" in line), line
    monkeypatch.setattr(M, "straighten", fix)
    M.after_mesh(tool)
    assert M.check(m) == []
    assert not [o for o in m.Document.Objects if o.Name.startswith(M.MARK)]
    now = m.FemMesh.Nodes
    assert set(now) == set(good) and max((now[k] - good[k]).Length for k in good) < 1e-6           # 方块的边本来就是直的


def test_coarse_mesh_on_small_fillets(monkeypatch):
    """上轴用 6 mm 粗网格（圆角只有 0.5 mm）：原来几十个坏单元；划完不许卡住，坏单元全修好，移动量不超过弦高，支反力平衡。"""
    import re
    import time

    import FreeCAD as App
    import test_walk_ls_gui as T
    from femmesh.gmshtools import GmshTools

    from wenquest import meshcheck as M

    m = _shaft_mesh("coarse", 6.0)
    seen = []
    fix = M.straighten

    def spy(fm):
        seen.append((len(M.bad_elements(fm)), fix(fm)))
        return seen[-1][1]

    monkeypatch.setattr(M, "straighten", spy)
    t = time.time()
    GmshTools(m).create_mesh()
    dt = time.time() - t
    print("COARSE %.0f s" % dt, "bad before", [q[0] for q in seen], "moved", [(len(q[1][0]), round(q[1][1], 3)) for q in seen], "after", len(M.check(m)))
    assert dt < 60 and M.check(m) == []
    assert all(q[1][1] < 8 for q in seen)                                   # 最粗的轴半径 8，弦高不会比它大
    if T._ccx_path() is None:
        return
    App.closeDocument(m.Document.Name)
    doc, res, _info = T._shaft_fea("static", size=6.0)
    an = next(o for o in doc.Objects if o.TypeId == "Fem::FemAnalysis")
    txt = next(x for x in an.Group if x.Name.startswith("WQLoadCheck")).Text
    print("COARSE vm %.2f" % max(res[0].vonMises), txt.split("\n")[-1])
    assert float(re.search(r"(?:相差|difference) ([\d.e+-]+) %", txt).group(1)) <= 1


def test_mesh_kept_when_gmsh_quits_with_an_error():
    """gmsh 优化没达标会报错退出（退出码 1），网格其实已写好：不许丢，照样读进来、照样查。"""
    import Fem
    from PySide import QtCore

    from wenquest import meshcheck as M

    m, tool = _box_mesh("c")
    n = m.FemMesh.NodeCount
    m.FemMesh = Fem.FemMesh()
    assert m.FemMesh.NodeCount == 0
    tool._process_finished(1, QtCore.QProcess.ExitStatus.NormalExit)
    assert m.FemMesh.NodeCount == n and M.check(m) == [] and tool._wq_read


def test_upper_shaft_peak_stress_repeats():
    """上轴连划、连算：坏单元 0，最大应力相差 ≤ 1 %，支反力差 ≤ 1 %（服务器 10 次，本机 2 次）。
    1 线程每次网格一样，这里换着用 1、2、3 线程，让网格真的不同。"""
    import re

    import FreeCAD as App
    import test_walk_ls_gui as T

    from wenquest import meshcheck as M

    if T._ccx_path() is None:
        pytest.skip("没有 CalculiX（ccx）")
    pref = App.ParamGet(GMSH)
    n = 10 if os.environ.get("WQ_BENCH_OUT") else 2
    rows = []
    try:
        for i in range(n):
            pref.SetInt("NumOfThreads", 1 + i % 3)
            doc, res, info = T._shaft_fea("static")
            m = next(o for o in doc.Objects if o.TypeId.startswith("Fem::FemMeshShape"))
            an = next(o for o in doc.Objects if o.TypeId == "Fem::FemAnalysis")
            txt = next(t for t in an.Group if t.Name.startswith("WQLoadCheck")).Text
            diff = float(re.search(r"(?:相差|difference) ([\d.e+-]+) %", txt).group(1))
            assert "逐个节点受力平衡" in txt or "every node in balance" in txt, txt
            dat = next((t for t in doc.Objects if t.TypeId == "App::TextDocument" and "dat" in t.Name.lower()), None)
            assert dat is None or len(dat.Text) < 20000, len(dat.Text)         # 节点受力那一段不进文件
            rows.append((1 + i % 3, info["nodes"], len(M.check(m)), max(res[0].vonMises), diff))
            print("REPEAT", rows[-1], flush=True)
            App.closeDocument(doc.Name)
    finally:
        pref.SetInt("NumOfThreads", 1)
    assert all(r[2] == 0 for r in rows), rows
    vm = [r[3] for r in rows]
    assert (max(vm) - min(vm)) / min(vm) <= 0.01, rows
    assert all(r[4] <= 1 for r in rows), rows
    if os.environ.get("WQ_BENCH_OUT"):                           # 服务器上另记一笔：老设置（不优化、不修、多线程）划 10 次，坏在哪里
        _record_old_setting(rows)


def _small_job(tmp, load):
    """10×10×10 的方块（C3D8 两层），底面固定，自己写输入文件、自己算。"""
    import subprocess

    import test_walk_ls_gui as T

    from wenquest import residual as R

    nid = lambda i, j, k: 1 + i + 3 * j + 9 * k                                        # noqa: E731
    out = ["*NODE, NSET=Nall"] + ["{}, {}, {}, {}".format(nid(i, j, k), 5 * i, 5 * j, 5 * k) for k in range(3) for j in range(3) for i in range(3)]
    out += ["*ELEMENT, TYPE=C3D8, ELSET=E"]
    q = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for e, (i, j, k) in enumerate((i, j, k) for k in range(2) for j in range(2) for i in range(2)):
        out.append(", ".join(str(x) for x in [e + 1] + [nid(i + a, j + b, k + c) for c in (0, 1) for a, b in q]))
    out += ["*NSET, NSET=Fix"] + ["%d," % nid(i, j, 0) for j in range(3) for i in range(3)]
    out += ["*MATERIAL, NAME=S", "*ELASTIC", "210000, 0.3", "*SOLID SECTION, ELSET=E, MATERIAL=S", "*STEP", "*STATIC, SOLVER=SPOOLES", "*BOUNDARY", "Fix, 1, 3"]
    out += load + ["*NODE FILE", "U", "*END STEP", ""]
    inp = R.ask("\n".join(out))
    f = os.path.join(str(tmp), "job")
    with open(f + ".inp", "w") as h:
        h.write(inp)
    subprocess.run([T._ccx_path(), "-i", "job"], cwd=str(tmp), check=True, stdout=subprocess.DEVNULL)
    return f, inp


def test_every_node_in_balance(tmp_path):
    """卡点 75：逐个节点核对受力。解对时不平衡力 < 外载的 1e-6；动一个节点 0.1 % 的外载就要查出来，而总支反力看不出。"""
    import test_walk_ls_gui as T

    from wenquest import loadcheck
    from wenquest import residual as R

    if T._ccx_path() is None:
        pytest.skip("没有 CalculiX（ccx）")
    for load in (["*CLOAD", "19, 1, 60.", "27, 3, -80."], ["*DLOAD", "5, P2, 3."]):
        f, inp = _small_job(tmp_path, load)
        with open(f + ".dat") as h:
            dat = h.read()
        rest, arr = R.take(dat)
        assert len(arr) == 27 and "WQNODES" not in rest.upper()
        assert R.worst(inp, arr)[0] < 1e-6, R.worst(inp, arr)
        r = R.strip_file(f)                                             # 真走一遍：读、拿掉、判
        assert r[0] < 1e-6 < r[2] and R.strip_file(f) is None
        bad = arr.copy()
        k = [i for i, n in enumerate(bad[:, 0]) if n == 12][0]             # 不在受压单元上的节点
        bad[k, 1] += 0.1
        w = R.worst(inp, bad)
        assert w[1] == 12 and w[0] > R.limit(inp), w
    loadcheck._last[os.path.normcase(os.path.abspath(f))] = (App_V(0, 0, 75), "x", "x")
    text, ok = loadcheck.after(f, " total force (fx,fy,fz) for set " + loadcheck.SET + " and time 1.\n\n 0. 0. -75.\n", (4e-4, 14, 1e-5))
    assert ok is False and "14" in text and ("没解对" in text or "not solved correctly" in text), text
    from PySide import QtWidgets
    for b in QtWidgets.QApplication.topLevelWidgets():
        if b.objectName() == "WQ_BalanceBox":
            b.close()
    # 自重、接触：节点上本来就有别的力，不做这项
    assert R.ask(inp.replace("5, P2, 3.", "E, GRAV, 9810., 0., 0., -1.")).count("WQNODES") == inp.count("WQNODES")
    assert "WQNODES" not in R.ask("*TIE, NAME=T\na, b\n*STEP\n*STATIC\n*CLOAD\n1, 1, 1.\n*END STEP")


def App_V(*a):
    import FreeCAD

    return FreeCAD.Vector(*a)


def _record_old_setting(rows):
    import json

    import FreeCAD as App
    from femmesh.gmshtools import GmshTools

    from wenquest import meshcheck as M

    pref, fix, M.straighten = App.ParamGet(GMSH), M.straighten, lambda fm: ({}, 0.0)
    old = []
    try:
        m = _shaft_mesh("old")
        m.HighOrderOptimize = "None"
        m.OptimizeNetgen = False
        for i in range(10):
            pref.SetInt("NumOfThreads", 1 if i == 0 else 4)
            GmshTools(m).create_mesh()
            old.append([m.FemMesh.NodeCount, [(round(b[1], 4), [round(x, 2) for x in b[2]]) for b in M.check(m)]])
    finally:
        pref.SetInt("NumOfThreads", 1)
        M.straighten = fix
    with open(os.path.join(os.environ["WQ_BENCH_OUT"], "mesh_repeat.json"), "w", encoding="utf-8") as f:
        json.dump({"new": rows, "old": old}, f, indent=1)


def test_ok_in_the_mesh_panel_meshes_first():
    """卡点 54：打开划网格面板直接点“确定”，先划好再关，网格不是空的；划过的再打开，点“确定”就直接关。"""
    import FreeCADGui as Gui
    import Part
    import walkui as U
    from fcutil import new_doc, pump

    U.LOG.part("划网格 确定")
    doc = new_doc("OkMesh")
    o = doc.addObject("Part::Feature", "Box")
    o.Shape = Part.makeBox(20, 10, 5)
    import ObjectsFem

    m = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    m.Shape = o
    m.CharacteristicLengthMax = 4
    doc.recompute()
    Gui.ActiveDocument.setEdit(m.Name)
    pump(1.0)
    U.ok()
    U.until(lambda: m.FemMesh.NodeCount > 0 and not Gui.Control.activeDialog(), 60, "划网格并关面板")
    n = m.FemMesh.NodeCount
    Gui.ActiveDocument.setEdit(m.Name)
    pump(1.0)
    U.ok()
    U.until(lambda: not Gui.Control.activeDialog(), 10, "关面板")
    assert m.FemMesh.NodeCount == n


def test_modes_store_shapes_only_and_stress_on_demand():
    """卡点 51、56：十阶模态存盘 ≤ 100 MB；每阶只有位移和应力分量、共用一份网格；等效应力、主应力、应变要看时才算，和原来存的一样；名字带频率。"""
    import FreeCAD as App
    import numpy as np
    import test_walk_ls_gui as T
    from wenquest import femresults as F

    if T._ccx_path() is None:
        pytest.skip("没有 CalculiX（ccx）")
    keep = {}
    fn = F.slim

    def spy(results, an):
        r = results[0]
        keep.update({n: np.array(getattr(r, n)) for n in ("NodeStressYZ", "NodeStrainXX", "NodeStrainXZ", "vonMises", "PrincipalMax", "PrincipalMin", "MaxShear")})
        return fn(results, an)

    F.slim = spy
    try:
        doc, res, info = T._shaft_fea("modal", n_modes=10)
    finally:
        F.slim = fn
    modes = sorted((r for r in res if r.Eigenmode), key=lambda r: r.Eigenmode)
    assert len(modes) == 10 and len({r.Mesh.Name for r in modes}) == 1 and all(F.is_slim(r) for r in modes)
    assert "{:.1f} Hz".format(modes[0].EigenmodeFrequency) in modes[0].Label, modes[0].Label
    f = os.path.join(App.getTempPath(), "wq_modes.FCStd")
    doc.saveAs(f)
    mb = os.path.getsize(f) / 1e6
    os.remove(f)
    assert F.ensure(modes[0])
    err = {n: float(np.abs(np.array(getattr(modes[0], n)) - v).max() / np.abs(v).max()) for n, v in keep.items()}
    print("MODES nodes", info["nodes"], "file %.0f MB" % mb, "stress vs ccx", {k: round(v, 5) for k, v in err.items()})
    assert mb <= 100 and all(v < 1e-4 for v in err.values()), (mb, err)
    F.drop(modes[0])
    assert F.is_slim(modes[0])


def test_component_names_in_the_assembly_tree():
    """卡点 30：通用名（Body、STEP 翻译器的名字）换成文件名；起过名字的不动；第二个加 -2。"""
    import Part
    from fcutil import new_doc
    from wenquest import asmnames as A

    import FreeCAD as App

    part = new_doc("P")
    o = part.addObject("Part::Feature", "Body")
    o.Shape = Part.makeBox(1, 2, 3)
    f = os.path.join(App.getTempPath(), "曲柄盘 LS-102.FCStd")
    part.saveAs(f)
    for label in ("Body", "Body001", "实体", "Open CASCADE STEP translator 7.8 1"):
        o.Label = label
        assert A.real_name(o) == "曲柄盘 LS-102", label
    o.Label = "我的零件"
    assert A.real_name(o) == "我的零件"
    o.Label = "Body"
    doc = new_doc("Asm")
    g = os.path.join(App.getTempPath(), "wq_asm_names.FCStd")
    doc.saveAs(g)
    names = []
    for _i in range(3):
        k = doc.addObject("App::Link", "L")
        k.LinkedObject = o
        names.append(A.rename(k, o))
    assert names == ["曲柄盘 LS-102", "曲柄盘 LS-102-2", "曲柄盘 LS-102-3"] == [k.Label for k in doc.Objects]
    App.closeDocument(doc.Name)
    App.closeDocument(part.Name)
    os.remove(f)
    os.remove(g)


def _click_relate(s, cmd, *subs):
    import walkui as U
    from fcutil import pump

    U.pick(s.sk, *[s.vtx(*q[1:]) if q[0] == "v" else "Edge%d" % (q[1] + 1) if q[0] == "e" else q for q in subs])
    U.button("sketch", cmd)
    pump(1.0)


def test_automatic_constraint_gives_way():
    """卡点 29：画水平线自动带“水平”，再加对称就多余——自动的删掉；人自己加的水平不删，照旧报过定义。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    import walkui as U
    from fcutil import new_doc, pump
    from wenquest import autocons as A

    U.LOG.part("自动约束")
    doc = new_doc("AutoCons")
    s = U.Sketch("XY")
    s.view(0, 0, 60)
    s.draw("Sketcher_CreateLine", [(-10, 6), (12, 6)])
    assert [c.Type for c in s.sk.Constraints] == ["Horizontal"], [c.Type for c in s.sk.Constraints]
    _click_relate(s, "Sketcher_ConstrainSymmetric", ("v", 0, 1), ("v", 0, 2), "V_Axis")
    assert [c.Type for c in s.sk.Constraints] == ["Symmetric"], [c.Type for c in s.sk.Constraints]
    assert s.sk.solve() == 0 and not A.over(s.sk)
    msg = Gui.getMainWindow().statusBar().currentMessage()
    assert "水平" in msg or "horizontal" in msg, msg
    U.shot("autocons")

    # 人自己加的水平：斜着画一条，点“水平”，再加对称 → 不删，照旧过定义
    s.draw("Sketcher_CreateLine", [(-10, -8), (12, -14)])
    _click_relate(s, "Sketcher_ConstrainHorizontal", ("e", 1))
    n = s.sk.ConstraintCount
    _click_relate(s, "Sketcher_ConstrainSymmetric", ("v", 1, 1), ("v", 1, 2), "V_Axis")
    types = [c.Type for c in s.sk.Constraints]
    assert types.count("Horizontal") == 1 and s.sk.ConstraintCount == n + 1 and A.over(s.sk), (types, A.over(s.sk))
    s.sk.delConstraint(s.sk.ConstraintCount - 1)
    pump(0.5)
    s.done()
    App.closeDocument(doc.Name)


def test_new_file_view_width_and_first_fit():
    """卡点 28：新文件的视图 200 mm 宽；第一个实体画完自动适应一次，之后不再动。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    from fcutil import new_doc, pump

    doc = new_doc("NewView")
    pump(1.0)
    v = Gui.activeView()

    def width():
        w, h = v.getSize()
        return v.getCameraNode().height.getValue() * w / h

    assert abs(width() - 200) < 0.5, width()
    b = doc.addObject("Part::Box", "Box")
    b.Length, b.Width, b.Height = 1000, 600, 300
    doc.recompute()
    pump(1.0)
    w1 = width()
    assert 1000 < w1 < 4000, w1
    v.getCameraNode().height.setValue(50)
    b.Length = 500
    doc.recompute()
    pump(1.0)
    assert abs(v.getCameraNode().height.getValue() - 50) < 0.1        # 第二次不再动
    f = os.path.join(App.getTempPath(), "wq_newview.FCStd")
    doc.saveAs(f)
    App.closeDocument(doc.Name)
    doc = App.openDocument(f)
    pump(1.0)
    from wenquest import newview as N

    assert doc.Name not in N._new                                      # 打开的文件不管
    App.closeDocument(doc.Name)
    os.remove(f)


def test_dimension_lands_where_you_click():
    """卡点 48：选好两个对象后，点在线上、顶点上、框里，尺寸都放在点的地方；只选一个时点第二条边仍是量两者之间。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    import Part
    import walkui as U
    from fcutil import new_doc, pump

    U.LOG.part("尺寸放哪儿")
    doc = new_doc("DimPlace")
    o = doc.addObject("Part::Feature", "Box")
    o.Shape = Part.makeBox(100, 60, 10)
    page = doc.addObject("TechDraw::DrawPage", "Page")
    t = doc.addObject("TechDraw::DrawSVGTemplate", "T")
    t.Template = App.getResourceDir() + "Mod/TechDraw/Templates/Default_Template_A4_Landscape.svg"
    page.Template = t
    v = doc.addObject("TechDraw::DrawViewPart", "View")
    page.addView(v)
    v.Source, v.Direction, v.XDirection, v.X, v.Y = [o], (0, 0, 1), (1, 0, 0), 140, 110
    doc.recompute()
    page.ViewObject.show()
    pump(1.5)
    view_message("ViewFit")
    pump(0.5)
    mids = {}
    for i in range(4):
        c = v.getEdgeByIndex(i).BoundBox.Center
        mids[(round(c.x), round(c.y))] = "Edge%d" % i
    bottom, right = mids[(0, -30)], mids[(50, 0)]

    def place(subs, *spots):
        n = {x.Name for x in page.Views}
        Gui.Selection.clearSelection()
        for s in subs:
            Gui.Selection.addSelection(v, s)
        pump(0.3)
        Gui.runCommand("TechDraw_Dimension")
        pump(0.5)
        for x, y in spots:
            U.sheet_click(140 + x, 110 + y)
            pump(0.4)
        U.key("Escape")
        pump(0.4)
        new = [x for x in page.Views if x.Name not in n]
        assert len(new) == 1, (subs, spots, [x.Name for x in new])
        return new[0]

    place((bottom, right), (15, -12))                                  # 热身：窗口刚打开，测试把画面滚过去，Windows 上第一下坐标不准
    ref = place((bottom, right), (15, -12))                            # 空白处：标签和鼠标差多少，是 FreeCAD 自己的规矩
    ox, oy = ref.X.Value - 15, ref.Y.Value + 12
    assert abs(ox) < 10 and abs(oy) < 10, (ox, oy)
    for x, y in ((-10, -30), (-50, 10), (-50, -30), (0, 30)):          # 边上、左边上、顶点上、上边上
        d = place((bottom, right), (x, y))
        assert d.Type == "Angle" and abs(d.X.Value - x - ox) < 1 and abs(d.Y.Value - y - oy) < 1, (x, y, d.X, d.Y, ox, oy)
    d = place((bottom,), (0, 30), (70, 5))
    assert d.Type.startswith("Distance") and abs(d.getRawValue() - 60) < 1e-6, (d.Type, d.getRawValue())
    U.sheet_click(5, 5)                                                # 鼠标离开视图再关：停在上面关的那种另有一条测试（test_fc26_gui.py）
    App.closeDocument(doc.Name)


def test_windows_solves_on_one_core():
    """卡点 75：Windows 上 CalculiX 单核；自己设过的不动；另一条求解路（QProcess）也带得过去。"""
    from PySide import QtCore
    from wenquest import ccxfix

    env = {"CCX_NPROC_RESULTS": "4"}
    ccxfix.one_core(env, windows=True)
    assert env == {"CCX_NPROC_RESULTS": "4", "CCX_NPROC_EQUATION_SOLVER": "1", "CCX_NPROC_STIFFNESS": "1"}
    env = {}
    ccxfix.one_core(env, windows=False)
    assert env == {}
    if os.name == "nt":
        assert QtCore.QProcessEnvironment.systemEnvironment().value("CCX_NPROC_EQUATION_SOLVER") == "1"


def test_result_title_survives_reopening_the_same_file():
    """带云图的文件关掉、马上再打开同名文件：标题不去碰已经关掉的视图（12-25 服务器上崩过，0xC0000374）。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    from fcutil import new_doc, pump
    from wenquest import femresults as R

    R._state["timer"].stop()                                           # 定时器停掉，由测试决定什么时候查
    f = os.path.join(App.getTempPath(), "wq_title.FCStd")
    doc = new_doc("wq_title")
    doc.saveAs(f)
    seen = []
    for _i in range(5):
        view = Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")[0]
        t = R.ScreenText(view, (0.9, -0.8, 0), "等效应力  MPa", right=True)
        R._titles[doc.Name] = (t, "等效应力  MPa", doc)
        pump(0.1)
        App.closeDocument(doc.Name)
        doc = App.openDocument(f)
        assert doc.Name in R._titles                                   # 同名：定时器还没来得及清
        assert R._titles[doc.Name][2] is not doc
        assert R.refresh_title(doc) == "" and doc.Name not in R._titles
        assert not t.alive()
        t2 = R.ScreenText(Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")[0], (0.9, -0.8, 0), "x")
        assert t2.alive()
        t2.hide()
        assert t2.sup is None
        seen.append(t2)
        t.sup = object()
        t.hide()                                                       # 视图没了再拆：安全返回
        pump(0.2)
    R._state["timer"].start(500)
    App.closeDocument(doc.Name)
    os.remove(f)
