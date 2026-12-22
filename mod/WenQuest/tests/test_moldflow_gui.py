"""第十四轮（细则-对标SW-14）：命令区“填充分析”页，真鼠标点：填充设置 → 浇口 → 计算 → 结果 → 播放 → 报告。

不带求解器时（一般的界面测试）只走设置、浇口和“没装求解器”的提示；带求解器（moldflow.yml）时算一遍直条，
充填时间对上 V / Q。
"""

import json
import os

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    from wenquest import moldflowgui as G

    close_all()
    seen = {"warn": [], "info": []}
    old = dict(G.ASK)
    G.ASK.update(warn=seen["warn"].append, info=seen["info"].append)
    yield seen
    G.ASK.update(old)
    try:
        from wenquest import ribbon, surfeval

        surfeval.hide_all()
        r = ribbon.ribbon()
        if r.page("features") is not None:
            r.select("features")
    except Exception:
        pass
    close_all()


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
    r.select("fill")
    pump(0.2)
    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    btns = [b for b in r.page("fill").findChildren(W.QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    assert btns and btns[0].isVisible(), cmd
    _QtTest().QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.3)


def _setup_answers(G, material="newtonian_test", level="coarse", Q=0.16):
    from wenquest import moldflow as MF

    mats = MF.materials()
    from wenquest.i18n import tr

    def choice(title, label, items, current=0):
        if tr(mats[material]["name"], mats[material]["name_en"]) in items:
            return tr(mats[material]["name"], mats[material]["name_en"])
        mode = [tr(z, e) for k, z, e in G.MODES if k == "flow"][0]
        if mode in items:
            return mode
        lev = [tr(z, e) for k, z, e in G.LEVELS if k == level][0]
        if lev in items:
            return lev
        return items[0]

    nums = {"熔体温度": 200.0, "Melt temperature": 200.0, "模具温度": 200.0, "Mold temperature": 200.0,
            "流量": Q, "Flow rate": Q, "注射压力上限": 150.0, "Pressure limit": 150.0}
    G.ASK["choice"] = choice
    G.ASK["number"] = lambda title, label, value, unit: nums.get(label, value)


def _part(doc):
    import Part

    o = doc.addObject("Part::Feature", "Strip")
    o.Shape = Part.makeBox(40, 2, 2)
    doc.recompute()
    return o


def _setup_and_gate(G, doc, p):
    import FreeCADGui as Gui

    from wenquest import layout, ribbon

    r = ribbon.ribbon()
    r.poll()
    assert "fill" in r.pages
    for c in layout.commands(layout.FILL):
        assert ribbon.available(c), c
    _setup_answers(G)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(p)
    _click("WQ_FillSetup")
    f = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQFill"][0]
    assert f.Part == p and f.Material == "newtonian_test" and f.MeshLevel == "coarse"
    assert abs(f.FlowRate - 0.16) < 1e-12 and f.Mode == "flow" and f.MeltTemperature == 200.0
    # 浇口：在端面（x = 0，Face1）中心点一下
    face = [i for i, fc in enumerate(p.Shape.Faces) if abs(fc.CenterOfMass.x) < 1e-9][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, p.Name, "Face%d" % (face + 1), 0.0, 1.0, 1.0)
    _click("WQ_FillGate")
    assert len(f.Gates) == 1 and (f.Gates[0] - __import__("FreeCAD").Vector(0, 1, 1)).Length < 1e-6
    assert abs(f.GateNormals[0].x + 1) < 1e-9  # 端面朝外法向 −X
    assert len(f.Shape.Solids) == 1  # 浇口标记（小圆锥）
    return f


def test_fill_page_setup_and_gate(_clean):
    from wenquest import moldflow as MF
    from wenquest import moldflowgui as G

    doc = new_doc("FillSetup")
    p = _part(doc)
    f = _setup_and_gate(G, doc, p)
    # 设置写成的算例：格子按最薄壁厚 2 mm、粗网格 4 格 = 0.5 mm；体积 160；浇口带法向
    s, d = G.build_setup(f)
    assert abs(s["cell"] - 0.5) < 1e-9 and abs(s["volume"] - 160) < 1e-9
    assert len(s["gates"]) == 1 and abs(s["gates"][0][3] + 1) < 1e-9
    assert p.Shape.isInside(__import__("FreeCAD").Vector(*s["inside"]), 1e-9, False)
    assert abs(s["end_time"] - 1.3 * 0.16 / 0.16) < 1e-9
    if not MF.available()[0]:
        _clean["warn"].clear()
        _click("WQ_FillRun")
        assert any("setup-moldflow-bluecfd.ps1" in w for w in _clean["warn"]) and os.path.exists(G.SETUP_PS1)


@pytest.mark.skipif(not __import__("wenquest.moldflow", fromlist=["x"]).available()[0], reason="没有 openInjMoldSim")
def test_fill_run_results_play_report_with_real_mouse(tmp_path, _clean):
    import FreeCAD

    from wenquest import moldflowgui as G
    from wenquest import surfeval

    os.environ["WQ_FILL_DIR"] = str(tmp_path)
    doc = new_doc("FillRun")
    p = _part(doc)
    f = _setup_and_gate(G, doc, p)
    G.ASK["yes"] = lambda *a: True
    _click("WQ_FillRun")
    assert f.Name in G.RUNS
    G.wait(f, timeout=3600)
    s = json.loads(f.Summary)
    assert not s["short_shot"] and abs(s["fill_time_s"] - 1.0) < 0.02, s  # V / Q = 160 / 160 = 1 s
    assert any("充填时间" in t or "Fill time" in t for t in _clean["info"])
    assert surfeval.active("fill")  # 算完自动显示充填时间
    labels = [z for _k, z, _e, _u in G.RESULTS]
    labels_en = [e for _k, _z, e, _u in G.RESULTS]
    for want in ("fillTime", "pEnd", "frontT", "weldLine", "airTrap"):
        k = [x[0] for x in G.RESULTS].index(want)
        G.ASK["choice"] = lambda title, label, items, current=0, k=k: items[k]
        _click("WQ_FillResults")
        ov = surfeval.active("fill")[0]
        assert len(ov.colors) == len(ov.data["points"])
    # 充填时间：浇口那头最早（蓝），远端最晚
    m, vals = G.surface_values(f, "fillTime")
    xs = [q.x for q in m["points"]]
    early = [v for x, v in zip(xs, vals) if x < 1]
    late = [v for x, v in zip(xs, vals) if x > 39]
    assert max(early) < 0.1 and min(late) > 0.9
    G.play(f, steps=4, delay=0)
    G.ASK["folder"] = lambda *a: str(tmp_path)
    _click("WQ_FillReport")
    rep = tmp_path / "{}_fill_report.csv".format(f.Name)
    assert rep.exists() and "充填时间" in rep.read_text(encoding="utf-8-sig")
    _ = (labels, labels_en, FreeCAD)


def test_refine_mesh_box():
    """平面只有两个三角形，上色前要剖细：边长都 ≤ h、总面积不变、每条边正好两个三角形共用或在面的边上（不留缝）。"""
    from collections import Counter

    import Part

    from wenquest import analysis
    from wenquest import moldflowgui as G

    m = G.refine_mesh(analysis.face_mesh(Part.makeBox(30, 15, 3)), 1.0)
    P, area, edges = m["points"], 0.0, Counter()
    for a, b, c in m["tris"]:
        area += (P[b] - P[a]).cross(P[c] - P[a]).Length / 2
        for i, j in ((a, b), (b, c), (c, a)):
            assert P[i].distanceToPoint(P[j]) <= 1.0 + 1e-9
            edges[(min(i, j), max(i, j))] += 1
    assert abs(area - 1170.0) < 1e-6
    assert set(edges.values()) <= {1, 2}
    rim = sum(P[i].distanceToPoint(P[j]) for (i, j), n in edges.items() if n == 1)
    assert abs(rim - 2 * 4 * (30 + 15 + 3)) < 1e-6  # 只有一个三角形的边 = 六张面各自的轮廓


def test_fill_pack_channels_cool_buttons(tmp_path, _clean):
    """细则-对标SW-23 界面：保压冷却、水路两个按钮写进设置；有 gmsh 和 CalculiX 时“模具冷却”算出两半模的模温写回。"""
    from wenquest import moldflow_cool as MC
    from wenquest import moldflowgui as G

    os.environ["WQ_FILL_DIR"] = str(tmp_path)
    doc = new_doc("FillPack")
    p = _part(doc)
    f = _setup_and_gate(G, doc, p)
    nums = {"保压时间（0 = 不算保压、冷却）": 2.0, "Packing time (0 = none)": 2.0,
            "保压后冷却时间": 3.0, "Cooling time after packing": 3.0,
            "顶出温度（0 = 不报）": 100.0, "Ejection temperature (0 = none)": 100.0}
    G.ASK["number"] = lambda title, label, value, unit: nums.get(label, value)
    _click("WQ_FillPack")
    assert f.PackTime == 2.0 and f.CoolTime == 3.0 and f.EjectTemperature == 100.0
    s, _d = G.build_setup(f)
    assert s["pack"] == {"stages": [[2.0, None]], "cool": 3.0, "T_eject": 100.0}
    G.ASK["number"] = lambda title, label, value, unit: value
    _click("WQ_FillChannels")
    assert len(f.ChannelPoints) == 2 and list(f.ChannelAxes) == ["x", "x"]  # 上下各一根，沿最长的 x 方向
    assert f.ChannelPoints[0].z < 0 < 2 < f.ChannelPoints[1].z
    f.MoldTemperatureB = f.MoldTemperature + 20
    s, _d = G.build_setup(f)
    assert s["mold_split"] == {"axis": "z", "at": 1.0, "T_b": f.MoldTemperature + 20}
    # 细则-对标SW-26：模具柔度、换热随压力写进设置（柔度加在开模方向那半模）
    f.MoldCompliance, f.HeatTransferPressure = 0.75, True
    s, _d = G.build_setup(f)
    assert s["mold_compliance"] == 0.75 and s["h_mold_p"] and s["mold_split"]["axis"] == "z"
    f.MoldCompliance, f.HeatTransferPressure = 0.0, False
    try:
        MC.gmsh_exe(), MC.ccx_exe()
    except RuntimeError:
        return
    f.Material, f.MeltTemperature = "ps_styron678e", 230.0
    G.ASK["choice"] = lambda *a, **k: None
    _click("WQ_FillCool")
    c = json.loads(f.CoolSummary)
    assert abs(c["heat_balance"]) < 0.02 and set(c["T_cavity_halves_C"]) == {"A", "B"}
    assert f.MoldTemperature > f.CoolantTemperature and f.MoldTemperatureB > f.CoolantTemperature
