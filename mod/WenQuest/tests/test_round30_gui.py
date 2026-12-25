"""细则-对标SW-30：坏网格（第一批）。"""

import os

import pytest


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


def _shaft_mesh(name):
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
        T._shaft_fea("static")
    except Stop:
        pass
    finally:
        ccxtools.FemToolsCcx = real
    return next(o for o in App.ActiveDocument.Objects if o.TypeId.startswith("Fem::FemMeshShape"))


def test_new_mesh_defaults_and_same_mesh_every_time():
    """新建网格：曲边优化“Optimization”、1 线程；同一个零件划三次，节点位置都一样，没有坏单元。"""
    import FreeCAD as App
    from femmesh.gmshtools import GmshTools

    from wenquest import meshcheck as M

    m = _shaft_mesh("a")
    assert m.HighOrderOptimize == "Optimization" and m.OptimizeNetgen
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


def test_bad_elements_are_found_marked_and_healed(monkeypatch):
    """弄坏一个单元（各平台的 gmsh 版本不同，不指望它自己出坏的）：查得出、位置对、红球标在那里；
    允许重划时自动换办法划好，红球收掉。"""
    from wenquest import loadcheck
    from wenquest import meshcheck as M

    m, tool = _box_mesh("b")
    assert M.check(m) == []
    at = _spoil(m)
    monkeypatch.setattr(M, "RETRY", 0)
    M.after_mesh(tool)
    bad = M.check(m)
    print("BAD", bad)
    assert bad and bad[0][1] < 0
    from FreeCAD import Vector

    assert min((Vector(*b[2]) - at).Length for b in bad) < 5
    ball = next(o for o in m.Document.Objects if o.Name.startswith(M.MARK))
    assert len(ball.Shape.Solids) == len(bad) and ball.Shape.BoundBox.isInside(*bad[0][2])
    assert ball.ViewObject.ShapeColor[0] > 0.8 and ball.ViewObject.ShapeColor[1] < 0.2
    line = loadcheck.mesh_line(m.getParentGroup())[0]
    assert "{:.2f}".format(bad[0][2][0]) in line and ("不可信" in line or "cannot be trusted" in line), line
    monkeypatch.setattr(M, "RETRY", 2)
    M.after_mesh(tool)
    assert M.check(m) == [] and m.OptimizeNetgen
    assert not [o for o in m.Document.Objects if o.Name.startswith(M.MARK)]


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
            rows.append((1 + i % 3, info["nodes"], len(M.check(m)), max(res[0].vonMises), diff))
            print("REPEAT", rows[-1], flush=True)
            App.closeDocument(doc.Name)
    finally:
        pref.SetInt("NumOfThreads", 1)
    assert all(r[2] == 0 for r in rows), rows
    vm = [r[3] for r in rows]
    assert (max(vm) - min(vm)) / min(vm) <= 0.01, rows
    assert all(r[4] <= 1 for r in rows), rows
    if os.environ.get("WQ_BENCH_OUT"):                           # 服务器上另记一笔：老设置（不优化、多线程）划 10 次，坏在哪里
        _record_old_setting(rows)


def _record_old_setting(rows):
    import json

    import FreeCAD as App
    from femmesh.gmshtools import GmshTools

    from wenquest import meshcheck as M

    pref, retry, M.RETRY = App.ParamGet(GMSH), M.RETRY, 0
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
        M.RETRY = retry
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
