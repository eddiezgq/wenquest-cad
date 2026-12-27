"""细则-对标SW-33：机器人关节模组（示范臂肘关节 J3），从需求到交付，真点界面走一遍。

第 1 步 载荷（多体动力学窗口）→ 第 2 步 选型、订货图 → 第 3 步 AI 设计输出法兰（AI 应答用录好的，其余现算）。
步数记在 walkui.LOG。要 freecad-ai-parts（WQ_FAP_DIR）。"""

import math
import os
import re
import sys
import time

import pytest

import walkui as U
from fcutil import close_all, pump

FAP = os.environ.get("WQ_FAP_DIR") or ""
pytestmark = [pytest.mark.gui, pytest.mark.skipif(not FAP or not os.path.isdir(os.path.join(FAP, "freecad_addon")), reason="没有 AI 工作台（WQ_FAP_DIR）")]
CJK = re.compile("[\u4e00-\u9fff]")

# 示范臂（examples/ai-design/cobot-j2）：公开的 UR5e 臂长、质量；节拍取自《机械设计》33.10
ARM = {"l1_mm": "425", "m1_kg": "8.393", "l2_mm": "392.25", "m2_kg": "2.275", "payload_kg": "6.626",
       "j2_start_deg": "20", "j3_start_deg": "-34", "j2_deg": "54", "j3_deg": "-75", "move_s": "1", "dwell_s": "0.5"}
CHAIN = ["SGM7J-02A（轴端代码 6）", "CSF-25-100-2UH", "SGD7S-1R6A"]


def _shut():
    """关掉 AI 工作台的窗口：开着会把三维视图挤小，草图点不准（人也会先关掉）"""
    for n in ("FapMbdPanel", "FapSelectionPanel", "FapAiDesignPanel", "FapCheckPanel", "FapJointPanel", "FapBomPanel", "FapLibraryBrowser"):
        for w in U.visible(U.W().QWidget, n):
            w.close()
    pump(0.5)


@pytest.fixture(autouse=True)
def _clean():
    if FAP not in sys.path:
        sys.path.insert(0, FAP)
    close_all()
    _ai()
    yield
    _shut()
    close_all()
    print(U.LOG.table(), flush=True)


def _ai():
    """AI 工作台没随软件加载时（本机测试环境）先登记它，再点“加载问渠 AI”那一步。安装版里它随软件加载。"""
    import FreeCADGui as Gui
    from wenquest import ribbon

    if "FAP_Mbd" in Gui.listCommands():
        return
    from freecad_addon.gui import workbench

    if "AiPartsWorkbench" not in Gui.listWorkbenches():
        workbench.register()
    ribbon.load_ai()
    pump(1.0)
    ribbon.ribbon().build()
    pump(0.5)


def _until(cond, seconds, what):
    t = time.time()
    while not cond():
        assert time.time() - t < seconds, what() if callable(what) else what
        pump(0.1)


def _win(name):
    ws = U.visible(U.W().QWidget, name)
    assert ws, "没有打开 " + name
    return ws[0]


def _press(b):
    assert b.isEnabled(), b.text() + " 是灰的"
    U.QT().mouseClick(b, U.core().Qt.LeftButton)
    U.LOG.add("按钮")
    pump(0.3)


def _english(w):
    """英文界面里窗口上不许有中文（示例里的零件名除外）"""
    from wenquest import i18n

    if i18n.lang() != "en":
        return
    from test_round31b_gui import _texts

    left = sorted({t for _k, t in _texts(w) if CJK.search(t)})
    assert not left, left[:10]


def _fits():
    """开了几个窗口以后，主窗口不许比屏幕高（按钮会掉到屏幕外面）"""
    import FreeCADGui as Gui

    mw = Gui.getMainWindow()
    have = mw.screen().availableGeometry().height()
    assert mw.height() <= have, (mw.height(), have)


def _tree_english(doc):
    from wenquest import i18n

    if i18n.lang() == "en":
        left = [o.Label for o in doc.Objects if CJK.search(o.Label)]
        assert not left, left


def _save_json(name, data):
    """这一步的结果存下来，第 9 步的校核报告用"""
    import json

    from test_walk_ui_gui import UI_DIR

    os.makedirs(UI_DIR, exist_ok=True)
    with open(os.path.join(UI_DIR, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, default=str)


def _loads():
    """第 1 步：填机械臂和往返节拍，读 J3 的扭矩、转速、受力。"""
    U.LOG.part("1 载荷：多体动力学")
    U.button("simulation", "FAP_Mbd")
    p = _win("FapMbdPanel")
    for k, v in ARM.items():
        U._type(p.inputs[k], v)
    if not p.there_and_back.isChecked():
        U.LOG.add("选择")
        p.there_and_back.click()
    _press(p.run_button)
    _until(lambda: not p.busy, 120, "多体没算完")
    assert p.result and p.result["status"] == "ok", p.status.text()
    row = next(r for r in range(p.table.rowCount()) if p.table.item(r, 0).text() == "j3")
    shown = [float(p.table.item(row, c).text().split()[0]) for c in (1, 2, 3, 5)]
    print("J3", shown, flush=True)
    s = p.result["data"]["series"]
    for t, angle in ((1.25, 54 - 75), (2.75, 20 - 34)):            # 停着的时候：质量 × 力臂 × cos 角
        k = min(range(len(s["t_s"])), key=lambda i: abs(s["t_s"][i] - t))
        hand = 9.81 * (2.275 * 0.39225 / 2 + 6.626 * 0.39225) * math.cos(math.radians(angle))
        print("DWELL", angle, s["j3"]["drive"][k], hand, flush=True)
        assert abs(s["j3"]["drive"][k]) == pytest.approx(hand, rel=0.01)
    pump(0.5)
    U.shot("w33_1_loads")
    assert p.table.viewport().rect().contains(p.table.visualItemRect(p.table.item(row, 0))), "J3 那一行被挡住"
    assert p.plot is not None and p.plot.height() >= 150, "曲线被压扁"
    _fits()
    assert p.widget().widget().width() <= p.widget().viewport().width(), "窗口右边被裁掉"
    _english(p)
    return p, shown


def _select(p):
    """第 2 步：送去选型 → 补数 → 查找方案。"""
    U.LOG.part("2 选型、订货图")
    p.joint.setCurrentText("j3")
    U.LOG.add("选择")
    _press(p.send_button)
    q = _win("FapSelectionPanel")
    for k, v in (("output_torque_cont_nm", "30"), ("output_torque_peak_nm", "36"), ("output_speed_rpm", "16"), ("ambient_temp_c", "20"),
                 ("voltage_v", "220"), ("phases", "3")):          # 载荷往上取整留余量，供电是现场条件
        U._type(q.inputs[k], v)
    _press(q.find_button)
    _until(lambda: q.find_button.isEnabled(), 180, "选型没查完")
    assert q.rows, q.status.text()
    return q


def test_step1_loads_from_the_duty_cycle():
    _p, (peak, rms, rpm, force) = _loads()
    # 峰值在起步那一刻：重力 + 惯性。梯形速度（加速段占 1/4）：角加速度 = 16/3 × 转角 / 时间²
    a2, a3 = (16 / 3 * math.radians(x) for x in (54 - 20, -75 + 34))
    ml = 2.275 * 0.39225 / 2 + 6.626 * 0.39225
    inertia = 2.275 * 0.39225 ** 2 / 3 + 6.626 * 0.39225 ** 2
    hand = 9.81 * ml * math.cos(math.radians(-14)) + ml * 0.425 * a2 * math.cos(math.radians(34)) + inertia * (a2 + a3)
    print("PEAK", peak, hand, flush=True)
    assert peak == pytest.approx(hand, rel=0.01)
    assert rpm == pytest.approx(abs(4 / 3 * math.radians(41)) * 30 / math.pi, rel=0.01)
    assert 27.9 < rms < peak and force == pytest.approx(96.8, abs=0.5)
    _save_json("J3-loads", {"peak": peak, "hand": hand, "rms": rms, "rpm": rpm, "force": force})      # 第 9 步的校核报告用


def test_step2_selection_and_order_drawing():
    import FreeCAD as App

    from engine.compose import compose_chain
    from freecad_addon.gui.host import get_host

    p, _shown = _loads()
    q = _select(p)
    lib = get_host().library()
    req, err = q.requirement()
    assert err is None and req["load_inertia_kgm2"] > 0, (err, req)              # 负载惯量由多体窗口带过来，不用人算
    want = [[lib.get(k["component"])["model"] for k in d.system["components"]] for d in compose_chain(req, lib.all(), top_n=20, include_unknown=True, allow_missing_drive=True)]
    names = [[lib.get(k["component"])["model"] for k in r.system["components"]] for r in q.rows]
    print("ROWS", names[:5], flush=True)
    assert names[0] == want[0], (names, want[:3])
    i = names.index(CHAIN)
    U.LOG.add("选择")
    q.table.selectRow(i)
    pump(0.3)
    row = q.selected()
    text = q.detail.toPlainText()
    print("DETAIL", text[:1500], flush=True)
    U.shot("w33_2_selection")
    _english(q)
    assert row.verdict["order"], row.verdict
    _press(q.place_button)
    _until(lambda: q.find_button.isEnabled(), 180, "没放完")
    insts = {k["component"].split(".")[-1] for k in get_host().layout["instances"]}
    assert {"sgm7j-02a-6", "csf-25-100-2uh"} <= insts, (insts, q.status.text())
    pump(1.0)
    U.shot("w33_2_layout")
    _fits()
    _tree_english(App.ActiveDocument)
    import FreeCADGui as Gui

    for cmd, name in (("FAP_Joints", "FapJointPanel"), ("FAP_Bom", "FapBomPanel"), ("FAP_Checks", "FapCheckPanel")):     # 放进布局以后，写着零件名的窗口
        Gui.runCommand(cmd)
        pump(0.5)
        _english(_win(name))
        if cmd != "FAP_Checks":
            _win(name).close()
    _save_json("J3-select", {"chain": [lib.get(k["component"])["model"] for k in row.system["components"]], "detail": text,
                             "status": row.verdict.get("status"), "first": names[0]})
    before = set(App.listDocuments())
    _press(q.order_button)
    pump(1.5)
    new = [App.getDocument(n) for n in set(App.listDocuments()) - before]
    assert len(new) == 1, q.status.text()
    pages = [o for o in new[0].Objects if o.isDerivedFrom("TechDraw::DrawPage")]
    assert len(pages) == 1
    motor = next(x for x in lib.get("servo_motor.yaskawa-electric-corporation.sgm7j-02a-6")["ports"] if x["type"] == "mechanical.flange")["spec"]
    dims = sorted(round(float(o.getRawValue()), 3) for o in pages[0].Views if o.isDerivedFrom("TechDraw::DrawViewDimension"))
    print("ORDER", dims, {k: v.get("value", v.get("nominal")) for k, v in motor.items()}, flush=True)
    assert any(abs(d - motor["pcd_mm"]["value"]) < 1e-3 for d in dims), (dims, motor["pcd_mm"]["value"])
    U.shot("w33_2_order")
    _pdf(pages[0], "J3-motor-side flange order drawing")


REQ = os.path.join(FAP, "examples", "ai-design", "cobot-j3-flange", "requirement.txt")
REC = os.path.join(FAP, "tests", "recordings", "flange_j3_design")


@pytest.fixture
def enterprise(tmp_path, monkeypatch):
    """企业库已经设好（菜单“企业库”选过文件夹、重启过）。"""
    from freecad_addon.core import library_choice
    from freecad_addon.gui.host import get_host
    from kb.enterprise import EnterpriseLibrary

    d = tmp_path / "enterprise"
    EnterpriseLibrary(d, create=True)
    host = get_host()
    old = host._factory, host._lib
    monkeypatch.setenv("FAP_ENTERPRISE_LIBRARY", str(d))
    choice = library_choice.choose(os.environ, pack_allowed=False)
    host._factory, host._lib = (lambda: library_choice.load(choice)), None
    # 换企业库要重启软件：工具服务第一次用时就把库读进去了，前面的步骤用过的话要换新的，布局也从空的开始
    from freecad_addon.fc.inprocess import InProcessBackend
    from mcp_server.server import create_server

    tools, layout = host.tools, host.layout
    host.tools = type(tools)(create_server(host.library, lambda: InProcessBackend(host.executor)))
    host.layout = {"instances": [], "connections": []}
    yield host
    host._factory, host._lib = old
    host.tools, host.layout = tools, layout


def _flange(host, monkeypatch):
    """第 3 步：贴需求原话 → 开始设计 → 通过、放进文档 → 填图号、确认人 → 入企业库。AI 应答用录好的，有限元现算。"""
    from fcutil import new_doc

    U.LOG.part("3 AI 设计输出法兰")
    monkeypatch.setenv("FAP_LLM_REPLAY", REC)
    monkeypatch.setenv("FAP_AI_PROVIDER", "claude")
    doc = new_doc("J3Flange")
    U.button("ai", "FAP_AiDesign")
    from freecad_addon.gui import ai_design_panel as A

    p = A._LAST_PANEL
    p.library, p.enterprise = host.library(), host.library().top        # 面板可能是换企业库之前开的
    run = A.C.run                    # 录制时原话末尾有换行，窗口会去掉：补回来，回放才对得上
    monkeypatch.setattr(A.C, "run", lambda st, *a, **k: run(st + "\n", *a, **k))
    i = A.C.PART_TYPES.index("法兰盘")
    p.kind.setCurrentIndex(i)
    U.LOG.add("选择")
    with open(REQ, encoding="utf-8") as f:
        p.text.setPlainText(f.read())
    U.LOG.add("填数")
    pump(0.3)
    _press(p.go)
    _until(lambda: p.go.isEnabled(), 1500, lambda: "设计没跑完：" + p.progress.text())
    assert p.out and p.out["result"]["status"] == "pass", (p.progress.text(), p.model_info.text())
    assert p.placed, p.model_info.text()
    U.shot("w33_3_designed")
    U._type(p.name, "J3 output flange")
    U._type(p.drawing_no, "WQ-C5-J3-01")
    U._type(p.vendor, "WenQuest Demo")
    U._type(p.by, "Eddie")
    _press(p.ok)
    pump(0.5)
    print("INFO", p.model_info.text(), flush=True)
    comps = host.library().top.all("custom_part")
    assert len(comps) == 1, p.model_info.text()
    from test_walk_ui_gui import _keep

    _keep(doc, "J3-flange")                              # 第 8 步加工用，不用再算一遍
    return doc, p, comps[0]


@pytest.mark.skipif(not os.path.isfile(os.path.join(REC, "result.json")), reason="没有 J3 法兰的录制")
def test_step3_ai_flange_into_the_library(enterprise, monkeypatch):
    from wenquest import arrange

    _doc, p, comp = _flange(enterprise, monkeypatch)
    r = p.out["result"]
    assert p.out["replay"] is False and p.placed["part"].AiDesignState == "pass"
    stop = next(x for x in r["conditions"]["loads"] if not x["alternating"])
    lib = enterprise.library()
    motor, red = (lib.get(c) for c in ("servo_motor.yaskawa-electric-corporation.sgm7j-02a-6", "reducer.harmonic-drive-llc.csf-25-100-2uh"))
    # 急停扭矩 = 电机峰值扭矩 × 速比 × 效率（选型校验 C6 用的 0.77）
    want = motor["params"]["peak_torque_nm"]["value"] * red["params"]["ratio"]["value"] * 0.77
    assert stop["torque_nm"] == pytest.approx(want, rel=1e-3), (stop, want)
    assert len(p.placed["dimension_checks"]) >= 8
    p.placed["page"].ViewObject.show()
    pump(1.5)
    U.shot("w33_3_drawing")
    if os.environ.get("WQ_UI_SHOTS"):
        import TechDrawGui

        TechDrawGui.exportPageAsPdf(p.placed["page"], os.path.join(os.environ["WQ_UI_SHOTS"], "w33_3_flange.pdf"))
    assert arrange.overlaps(p.placed["page"]) == []
    t = dict(p.placed["page"].Template.EditableTexts)
    assert (t["drawing_number"], t["approver"], t["title"]) == ("WQ-C5-J3-01", "Eddie", "J3 output flange"), t
    assert p.placed["part"].Label == "J3 output flange"
    assert comp["model"] == "WQ-C5-J3-01" and comp["params"]["mass_kg"]["value"] == pytest.approx(r["rounds"][r["chosen_round"] - 1]["mass_kg"], rel=2e-3)
    from freecad_addon.gui import ai_design_panel as A

    A._DOCK.close()


# ---------------------------------------------------------------- 第 4 步：安装座
# 圆盘 Φ156 × 10，中间 Φ84（输出法兰 Φ80 从里面转）；朝减速器一面有定位凸圈 Φ122 / Φ108 × 8（减速器外壳 Φ107）；
# 8 × M5 通、分布圆 96 接减速器外壳的 Φ5.5 孔；6 × Φ6.6、分布圆 140 固定到大臂。凸圈外根部 R2，外圆底边 C1。
SEAT = {"d": 156, "bore": 84, "t": 10, "collar_d": 122, "collar_bore": 108, "collar_h": 8, "fillet": 2, "chamfer": 1,
        "a": (8, 96, 4.2), "b": (6, 140, 6.6)}


def seat_volume(q=SEAT):
    ring = lambda a, b, h: math.pi / 4 * (a * a - b * b) * h
    v = ring(q["d"], q["bore"], q["t"]) + ring(q["collar_d"], q["collar_bore"], q["collar_h"])
    r = q["fillet"]
    v += 2 * math.pi * (q["collar_d"] / 2 + 0.22340 * r) * (1 - math.pi / 4) * r * r
    v -= 2 * math.pi * (q["d"] / 2 - q["chamfer"] / 3) * q["chamfer"] ** 2 / 2
    for n, _pcd, d in (q["a"], q["b"]):
        v -= n * math.pi / 4 * d * d * q["t"]
    return v


def ui_seat(doc):
    from FreeCAD import Vector as V

    from test_walk_ui_gui import THRU, _plane_face

    q, Z = SEAT, V(0, 0, 1)
    U.LOG.part("4 画安装座")
    body = lambda: next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")

    def rings(s, d1, d2):
        s.view(0, 0, 220)
        s.draw("Sketcher_CreateCircle", [(0, 0), (d1 / 2 - 3, 4)])
        s.draw("Sketcher_CreateCircle", [(0, 0), (d2 / 2 - 3, -4)])
        s.dim(d1, ("e", 0, 0.12), put=(95, 60))
        s.dim(d2, ("e", 1, 0.62), put=(-95, -60))
        s.done()
        assert s.free[2], s.free

    def pad(h):
        U.button("features", "PartDesign_Pad")
        U.fill("lengthEdit", h)
        U.ok()

    def top(inner):
        """z = 盘面的平面：凸圈里面那圈 / 外面那圈"""
        sh = body().Tip.Shape
        lim = q["collar_bore"] / 2
        return "Face%d" % next(i for i, f in enumerate(sh.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and abs(f.BoundBox.ZMin - q["t"]) < 1e-6
                               and f.BoundBox.ZLength < 1e-6 and (f.BoundBox.XMax < lim + 0.01) == inner)

    def holes(inner, n, pcd, **pick):
        s = U.Sketch(face=(body().Tip, top(inner)))
        s.view(0, 0, 220)
        s.draw("Sketcher_CreatePoint", [(0, pcd / 2 + 3)])
        s.dim(pcd / 2, "O", ("v", 0, 1), put=(-20, pcd / 4))
        s.done()
        assert s.free[2], s.free
        U.button("features", "PartDesign_Hole")
        for k, v in pick.items():
            U.choose(k, v) if isinstance(v, str) else U.fill(k, v)
        U.choose("DepthType", THRU)
        pump(0.6)
        U.ok()
        f = body().Tip
        assert not f.Threaded or str(f.ThreadClass) == "6H", f.ThreadClass       # FreeCAD 缺省是 4G
        U.pick(body().Tip)
        U.button("features", "PartDesign_PolarPattern")
        U.fill("spinOccurrences", n)
        U.ok()

    rings(U.Sketch("XY"), q["d"], q["bore"])
    pad(q["t"])
    rings(U.Sketch(face=(body().Tip, _plane_face(body().Tip.Shape, Z, q["t"]))), q["collar_d"], q["collar_bore"])
    pad(q["collar_h"])
    edge = lambda z, r: "Edge%d" % next(i for i, e in enumerate(body().Tip.Shape.Edges, 1) if getattr(e.Curve, "Radius", 0) == pytest.approx(r)
                                        and abs(e.BoundBox.ZMin - z) < 1e-6 and e.BoundBox.ZLength < 1e-6)
    for cmd, name, size, e in (("PartDesign_Fillet", "filletRadius", q["fillet"], (q["t"], q["collar_d"] / 2)),
                               ("PartDesign_Chamfer", "chamferSize", q["chamfer"], (0, q["d"] / 2))):
        U.pick(body().Tip, edge(*e))
        U.button("features", cmd)
        U.fill(name, size)
        U.ok()
    holes(True, q["a"][0], q["a"][1], ThreadType="ISO metric regular|ISOMetricProfile|米制普通", ThreadSize=r"^M5(x0\.8)?$", HoleType="Tap drill|Tapped|攻|底孔")
    holes(False, q["b"][0], q["b"][1], Diameter=q["b"][2])
    return body()


def test_step4_mounting_seat():
    import FreeCADGui as Gui

    from fcutil import new_doc

    doc = new_doc("J3Seat")
    b = ui_seat(doc)
    Gui.activeView().viewIsometric()
    Gui.SendMsgToActiveView("ViewFit")
    pump(0.5)
    U.shot("w33_4_seat")
    assert b.Shape.isValid() and len(b.Shape.Solids) == 1
    print("SEAT", b.Shape.Volume, seat_volume(), b.Shape.Volume * 7.85e-6, "kg", flush=True)
    assert b.Shape.Volume == pytest.approx(seat_volume(), rel=1e-4)


# ---------------------------------------------------------------- 第 5 步：拼装
def _layout(host, monkeypatch):
    """第 1～3 步的结果放进同一个布局：电机 + 减速器（选型窗口放的）+ AI 法兰（零件库里挑，两个接口一选、点“连接”）。"""
    import FreeCAD as App
    import FreeCADGui as Gui

    doc, p3, comp = _flange(host, monkeypatch)
    from freecad_addon.gui import ai_design_panel as A

    A._DOCK.close()
    App.closeDocument(doc.Name)
    p, _shown = _loads()
    q = _select(p)
    if q.host.layout.get("instances"):                 # 第 2 步放过一套：软件问“会清空当前场景，继续吗？”，点“是”
        b = U.soon(lambda w: U.press("Yes|是", w))
        _press(q.place_button)
        assert b["done"] and b["err"] is None, b
    else:
        _press(q.place_button)
    _until(lambda: q.find_button.isEnabled(), 180, "没放完")
    U.LOG.part("5 拼装")
    U.button("ai", "FAP_Browser")
    b = _win("FapLibraryBrowser")
    _fits()
    if b.host is not host:
        b.host = host
    b.refresh()
    b.select_node("custom_part")
    rows = [r.id for r in b._rows]
    assert comp["id"] in rows, rows
    b.table.selectRow(rows.index(comp["id"]))
    U.LOG.add("选择", 2)
    n = len(host.layout["instances"])
    _press(b.place_button)
    _until(lambda: len(host.layout["instances"]) > n and b.place_button.isEnabled(), 60, lambda: b.status.text())
    name = next(i["instance"] for i in host.layout["instances"] if i["component"] == comp["id"])
    lay = App.getDocument("FapLayout")
    red = next(i["instance"] for i in host.layout["instances"] if i["component"].startswith("reducer"))
    Gui.Selection.clearSelection()
    for r in (red + "__output_flange", name + "__a_face"):
        Gui.Selection.addSelection(lay.getObject(r))
        U.LOG.add("选择")
    pump(0.3)
    n = len(host.layout["connections"])
    U.button("ai", "FAP_Connect")
    _until(lambda: len(host.layout["connections"]) == n + 1, 60, "没接上")
    pump(1.0)
    return lay, red, name, comp


def test_step5_flange_snaps_onto_the_reducer(enterprise, monkeypatch):
    import FreeCAD as App

    from test_walk_ui_gui import _keep

    lay, red, name, comp = _layout(enterprise, monkeypatch)
    _keep(lay, "J3-layout")                                                                    # 后面装装配体用，不用再算一遍
    U.shot("w33_5_layout")
    f, r = lay.getObject(name).Shape, lay.getObject(red).Shape
    assert f.Volume == pytest.approx(comp["params"]["volume_mm3"]["value"], rel=1e-3)          # 真实形状，不是包络
    assert (f.BoundBox.ZMin, f.BoundBox.ZMax) == pytest.approx((r.BoundBox.ZMax, r.BoundBox.ZMax + 12), abs=1e-6), (f.BoundBox, r.BoundBox)     # 贴在输出端面外侧
    print("POSE", f.BoundBox, r.BoundBox, enterprise.layout["connections"], flush=True)


def _file(name):
    from test_walk_ui_gui import UI_DIR

    return os.path.join(UI_DIR, name + ".FCStd")


def _ready(enterprise, monkeypatch):
    """前几步的成品：布局、安装座。已经做过就用存盘的那份。"""
    import FreeCAD as App

    from fcutil import new_doc
    from test_walk_ui_gui import _keep

    if not os.path.isfile(_file("J3-layout")):
        lay, *_ = _layout(enterprise, monkeypatch)
        _keep(lay, "J3-layout")
        App.closeDocument(lay.Name)
        _shut()
    if not os.path.isfile(_file("J3-seat")):
        d = new_doc("J3Seat")
        ui_seat(d).Label = "J3 seat"
        _keep(d, "J3-seat")
        App.closeDocument(d.Name)
    close_all()


def ui_joint_assembly():
    """新建装配体 → 插入减速器、电机、法兰、安装座 → 配合。"""
    import FreeCAD as App

    from test_walk_ui_gui import _keep, _new_assembly

    lay, seat = (App.openDocument(_file(n)) for n in ("J3-layout", "J3-seat"))
    pump(1.0)
    U.LOG.part("5 拼装：装配体")
    doc = _new_assembly()
    _keep(doc, "J3-module")
    asm = next(o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject")
    App.ParamGet("User parameter:BaseApp/Preferences/Mod/Assembly").SetInt("GroundFirstPart", 1)
    U.button("assembly", "Assembly_Insert")
    tree = U.visible(U.W().QTreeWidget, "partList")[0]
    out = []

    def walk(i, n=0):
        out.append(i)
        print("INSERT", "  " * n + i.text(0), flush=True)
        for k in range(i.childCount()):
            walk(i.child(k), n + 1)
    for k in range(tree.topLevelItemCount()):
        walk(tree.topLevelItem(k))
    U.shot("w33_5_insert")
    links = {}
    for k in ("reducer", "motor", "custom_part", "J3 seat"):
        it = next(i for i in out if i.text(0) == k)
        had = {o.Name for o in doc.Objects}
        tree.scrollToItem(it)
        U.QT().mouseClick(tree.viewport(), U.core().Qt.LeftButton, U.core().Qt.NoModifier, tree.visualItemRect(it).center())
        U.LOG.add("选择")
        pump(0.8)
        links[k] = next(o for o in doc.Objects if o.Name not in had and o.TypeId == "App::Link")
    U.ok()
    U.shot("w33_5_inserted")
    for k, o in links.items():
        print("LINK", k, o.Label, o.Placement, o.LinkTransform, o.getLinkedObject().Placement, o.Shape.BoundBox, flush=True)
    return doc, asm, links


def _pos(a, b):
    return a.Placement.inverse() * b.Placement


def ui_joint_mates(doc, asm, L):
    from FreeCAD import Vector as V

    from test_walk_ui_gui import _mate, _ring

    red, mot, fl, seat = (L[k] for k in ("reducer", "motor", "custom_part", "J3 seat"))
    Z = V(0, 0, 1)
    _mate(asm, "Assembly_CreateJointFixed", (red, _ring(red, 2, 0, 7)), (mot, _ring(mot, 2, 30, 7)), offset=OFF["motor"][0], flip=OFF["motor"][1])
    j = _mate(asm, "Assembly_CreateJointRevolute", (red, _ring(red, 2, 46, 53.5)), (fl, _ring(fl, 2, 46, 28.5)), flip=OFF["flange"][1])
    _mate(asm, "Assembly_CreateJointFixed", (red, _ring(red, 2, 46, 53.5)), (seat, _ring(seat, 2, 10, 54)), flip=OFF["seat"][1])
    for k, o in L.items():
        q = _pos(red, o)
        print("AT", k, q.Base, q.Rotation.multVec(Z), flush=True)
    U.shot("w33_5_mated")
    for o, base, axis in ((mot, V(0, 0, 0), Z), (fl, V(0, 0, 46), Z), (seat, V(0, 0, 56), -Z)):
        q = _pos(red, o)
        assert (q.Base - base).Length < 0.01 and (q.Rotation.multVec(Z) - axis).Length < 1e-6, (o.Label, q)
    return j


OFF = {"motor": (-30, False), "flange": (None, False), "seat": (None, True)}


def ui_joint_screws(doc, asm, L):
    """法兰的 8 个沉孔各装一个 GB/T 70.1 M8×12：装一个、固定在法兰上，圆周阵列。头下剩 3 mm，拧进减速器 9 mm（样本螺孔深 12）。"""
    from test_walk_ui_gui import _mate, _ring, _std

    fl = L["custom_part"]
    had = {o.Name for o in doc.Objects}
    _std("螺钉|crew", "GB/T 70\\.1", "^M8$", "^12$")
    new = [o for o in doc.Objects if o.Name not in had and hasattr(o, "Shape") and not o.Shape.isNull() and o.isDerivedFrom("Part::Feature")]
    assert len(new) == 1, [o.Name for o in new]
    sc = new[0]
    _mate(asm, "Assembly_CreateJointFixed", (fl, _ring(fl, 2, 49, 7.5, (21, 0))), (sc, _ring(sc, 2, 0, 4)), flip=OFF["screw"][1])
    print("SCREW", sc.Label, _pos(fl, sc), sc.Shape.BoundBox, flush=True)
    U.pick(asm, sc.Name + ".")
    b = U.numbers(1, 8, 45, 2)
    U.button("assembly", "WQ_ComponentPattern")
    pump(1.0)
    assert b["done"], b["err"]
    pat = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQComponentPattern"]
    assert len(pat) == 1 and len(pat[0].Instances) == 7, pat
    U.shot("w33_5_screws")
    return sc, pat[0]


def _heads(pat):
    """阵列出来的每个螺钉的轴线位置"""
    return [(round(x.Placement.Base.x, 3), round(x.Placement.Base.y, 3)) for x in pat.Instances]


def _holes_at(fl):
    """法兰 A 面孔现在在哪（装配坐标）"""
    from FreeCAD import Vector as V

    return [fl.Placement.multVec(V(21 * math.cos(math.radians(45 * i)), 21 * math.sin(math.radians(45 * i)), 0)) for i in range(8)]


def ui_joint_checks(doc, asm, L, rev, sc, pat):
    """干涉检查，再把输出端转一整圈。"""
    from FreeCAD import Vector as V

    U.button("assembly", "WQ_Interference")
    pump(1.0)
    U.shot("w33_5_interference")
    t = U.visible(U.W().QTableWidget)[0]
    rows = [[t.item(r, k).text() if t.item(r, k) else "" for k in range(t.columnCount())] for r in range(t.rowCount())]
    print("INTERF", rows, flush=True)
    U.push("WQ_TaskCancel")
    # 只剩螺钉拧进减速器的那一段：库里的减速器是包络，没有螺孔（M8 × 9 mm，8 个）
    assert len(rows) == 8 and all("reducer" in r[:2] and any("M8" in x for x in r[:2]) for r in rows), rows
    assert all(float(r[2]) <= math.pi / 4 * 64 * 9 + 1 for r in rows), rows
    fl, seat = L["custom_part"], L["J3 seat"]
    s0 = seat.Placement
    U.pick(rev)
    U.button("assembly", "WQ_AngleDrive")
    d = U.visible(U.W().QDialog, "WQ_AngleDriveDialog")[0]
    worst, first = 0.0, None
    for a in range(0, 361, 45):
        if a:
            U._type(U.visible(U.W().QDoubleSpinBox, None, d)[0], a)
            pump(0.4)
        x = fl.Placement.Rotation.multVec(V(1, 0, 0))
        ang = math.degrees(math.atan2(x.y, x.x))
        first = ang if first is None else first
        assert min(abs((ang - first - k * a + 180) % 360 - 180) for k in (1, -1)) < 1e-6, (a, ang)
        assert (fl.Placement.Base - V(0, 0, 46)).Length < 1e-6 and seat.Placement.isSame(s0, 1e-9)
        got = _heads(pat) + [(round(sc.Placement.Base.x, 3), round(sc.Placement.Base.y, 3))]
        for h in _holes_at(fl):
            worst = max(worst, min(math.hypot(h.x - q[0], h.y - q[1]) for q in got))
    print("TURN 孔对螺钉最大偏差 %.4f mm，%d 个螺钉" % (worst, len(set(got))), flush=True)
    assert worst < 0.01 and len(set(got)) == 8
    b = [q for q in d.findChildren(U.W().QPushButton) if q.isVisible()][-1]
    U.QT().mouseClick(b, U.core().Qt.LeftButton)
    U.LOG.add("确定")
    pump(0.5)
    return rows


OFF = {"motor": (-30, False), "flange": (None, False), "seat": (None, True), "screw": (None, False)}


def test_step5_assembly(enterprise, monkeypatch):
    pytest.importorskip("FastenersCmd")                 # 国标螺钉要紧固件插件；推送检查的机器没装，服务器实测有
    from test_walk_ui_gui import _fit, _keep

    _ready(enterprise, monkeypatch)
    doc, asm, L = ui_joint_assembly()
    rev = ui_joint_mates(doc, asm, L)
    sc, pat = ui_joint_screws(doc, asm, L)
    rows = ui_joint_checks(doc, asm, L, rev, sc, pat)
    _fit()
    U.shot("w33_5_module")
    _keep(doc, "J3-module")
    print("ROWS", rows, flush=True)


# ---------------------------------------------------------------- 第 6 步：校核
T_STOP = 171.7                          # 急停扭矩 N·m（第 3 步的那个数）


def ui_seat_fea():
    """安装座：6 个 Φ6.6 孔壁固定（接大臂），8 个 M5 孔壁加急停扭矩 → 静力，再算一阶频率。"""
    import FreeCAD as App
    import FreeCADGui as Gui

    doc = App.openDocument(_file("J3-seat"))
    pump(0.8)
    U.LOG.part("6 校核：安装座静力")
    U.front(doc)
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    walls = lambda r: ["Face%d" % i for i, f in enumerate(body.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - r) < 1e-3]
    U.button("simulation", "FEM_Analysis")
    U.button("simulation", "FEM_MaterialSolid")
    U.material("45")
    U.ok()
    assert (len(walls(3.3)), len(walls(2.1))) == (6, 8), (walls(3.3), walls(2.1))
    U.none()
    U.button("simulation", "FEM_ConstraintFixed")
    U.push("btnAdd")
    for w in walls(3.3):
        U.pick(body, w)
    U.push("btnAdd")
    U.shot("w33_6_fixed")
    U.ok()
    fix = next(o for o in doc.Objects if o.TypeId == "Fem::ConstraintFixed")
    print("FIXED", fix.References, flush=True)
    U.pick(body, *walls(2.1))
    U.button("simulation", "WQ_Torque")
    d = U.dialog("WQ_TorqueDialog")
    U.fill("WQ_TorqueValue", T_STOP, d)
    U.shot("w33_6_torque")
    U.ok(d)
    U.pick(body)
    U.button("simulation", "FEM_MeshGmshFromShape")
    U.fill("qsb_max_size", 4)
    m = next(o for o in doc.Objects if hasattr(o, "FemMesh"))
    U.apply_()
    U.until(lambda: m.FemMesh.NodeCount > 0, 300, "网格")
    pump(1.0)
    U.shot("w33_6_mesh")
    U.ok()
    sol = next((o for o in doc.Objects if o.isDerivedFrom("Fem::FemSolverObject")), None)
    if sol is None:
        U.button("simulation", "FEM_SolverCalculiX")
        sol = next(o for o in doc.Objects if o.isDerivedFrom("Fem::FemSolverObject"))
    U.pick(sol)
    U.button("simulation", "FEM_SolverRun")
    res = lambda: [o for o in doc.Objects if o.isDerivedFrom("Fem::FemResultObject")]
    U.until(res, 600, "求解")
    pump(2.0)
    U.shot("w33_6_result")
    r = res()[0]
    nodes = r.Mesh.FemMesh.Nodes
    out = {"nodes": m.FemMesh.NodeCount, "vm": max(r.vonMises), "u": max(r.DisplacementLengths)}
    # 环形截面上的平均切应力对手算 T / (2π r² t)：取凸圈外、固定孔里面那一圈（盘厚 10）
    R = 64.5
    sx, sy, txy = (dict(zip(r.NodeNumbers, getattr(r, k))) for k in ("NodeStressXX", "NodeStressYY", "NodeStressXY"))
    cell = {}
    for n, p in nodes.items():
        q = math.hypot(p.x, p.y)
        if abs(q - R) < 1.2 and p.z < SEAT["t"] + 1e-6:
            a = math.atan2(p.y, p.x)
            t = ((sy[n] - sx[n]) * math.sin(2 * a) / 2 + txy[n] * math.cos(2 * a)) * (q / R) ** 2          # 换算到半径 R 上
            cell.setdefault((int((a + math.pi) / (2 * math.pi) * 24) % 24, min(4, int(p.z / SEAT["t"] * 5))), []).append(t)
    # 孔边、表面的节点密，直接平均会偏：角度分 24 格、厚度分 5 层，每格先平均
    layer = [[sum(v) / len(v) for (i, k), v in cell.items() if k == z] for z in range(5)]
    assert min(len(x) for x in layer) >= 20, [len(x) for x in layer]
    out["layers"] = [round(sum(x) / len(x), 3) for x in layer]
    out["tau"] = abs(sum(sum(x) / len(x) for x in layer) / 5)
    out["tau_hand"] = T_STOP * 1000 / (2 * math.pi * R * R * SEAT["t"])
    # 内圈（减速器贴着的那圈）绕轴线转了多少
    disp = dict(zip(r.NodeNumbers, r.DisplacementVectors))
    turn = [(-disp[n].x * p.y + disp[n].y * p.x) / (p.x ** 2 + p.y ** 2) for n, p in nodes.items() if abs(math.hypot(p.x, p.y) - SEAT["bore"] / 2) < 0.05]
    out["turn_rad"] = abs(sum(turn) / len(turn))

    U.LOG.part("6 校核：安装座频率")
    Gui.ActiveDocument.setEdit(sol.Name)
    U.LOG.add("选择")
    pump(1)
    U.check("rb_frequency_analysis")
    U.close_panel()
    U.pick(sol)
    asked = U.soon(lambda w: U.press("另存一份|Keep a copy", w))
    U.button("simulation", "FEM_SolverRun")
    assert asked["done"] and asked["err"] is None, asked
    modes = lambda: [o for o in res() if getattr(o, "EigenmodeFrequency", 0) > 0]
    U.until(modes, 600, "模态")
    pump(2.0)
    out["freq"] = sorted(o.EigenmodeFrequency for o in modes())[:3]
    U.shot("w33_6_modes")
    return out


def _stiffness(lib, seat, flange_rad_per_nm):
    """整个关节的扭转：减速器（样本三段刚度）+ 法兰 + 安装座串联。返回扭矩 → (减速器转角, 总转角) 角分"""
    v = lambda k: lib.get("reducer.harmonic-drive-llc.csf-25-100-2uh")["params"][k]["value"]
    k1, k2, k3, t1, t2 = (v(k) for k in ("torsional_stiffness_k1_nm_per_arcmin", "torsional_stiffness_k2_nm_per_arcmin",
                                         "torsional_stiffness_k3_nm_per_arcmin", "torsion_t1_nm", "torsion_t2_nm"))
    arc = 60 * 180 / math.pi

    def at(t):
        red = min(t, t1) / k1 + max(0, min(t, t2) - t1) / k2 + max(0, t - t2) / k3
        return red, red + (seat["turn_rad"] / T_STOP + flange_rad_per_nm) * t * arc
    return at


def test_step6_seat_strength_and_joint_stiffness(enterprise, monkeypatch):
    import json

    from test_walk_ls_gui import _ccx_path
    from test_walk_ui_gui import UI_DIR

    if _ccx_path() is None:
        pytest.skip("没有 CalculiX（ccx）")
    import FreeCAD as App

    from fcutil import new_doc
    from test_walk_ui_gui import _keep

    if not os.path.isfile(_file("J3-seat")):
        d = new_doc("J3Seat")
        ui_seat(d).Label = "J3 seat"
        _keep(d, "J3-seat")
        App.closeDocument(d.Name)
    out = ui_seat_fea()
    print("SEATFEA", out, flush=True)
    assert out["tau"] == pytest.approx(out["tau_hand"], rel=0.05)              # 扭矩真的传过去了，大小也对
    yield_mpa = 355                                                            # 45 钢调质，零件库材料 45-QT 的屈服
    assert yield_mpa / out["vm"] > 1.5
    # 法兰的转角：第 3 步有限元给的最大位移（急停）除以外圆半径，偏大估
    with open(os.path.join(REC, "fea.json"), encoding="utf-8") as f:
        runs = json.load(f)[-1]["result"]["runs"]
    u = next(x["u_max_mm"] for x in runs if x["load"] == "急停")
    at = _stiffness(enterprise.library(), out, u / 40 / T_STOP)
    rows = {t: at(t) for t in (28.55, 31.64, T_STOP)}
    sag = {t: math.tan(math.radians(q[1] / 60)) * 392.25 for t, q in rows.items()}
    print("STIFF 扭矩 N·m → 减速器角分、总角分：", {k: (round(a, 3), round(b, 3)) for k, (a, b) in rows.items()},
          "小臂末端下沉 mm：", {k: round(v, 3) for k, v in sag.items()}, flush=True)
    assert rows[28.55][0] == pytest.approx(14 / 9.0175 + 14.55 / 14.5444, rel=1e-3)
    assert rows[28.55][1] < 1.02 * rows[28.55][0]                              # 两个自制件加起来不到减速器的 2 %
    with open(os.path.join(UI_DIR, "J3-fea.json"), "w", encoding="utf-8") as f:
        json.dump({**out, "yield": yield_mpa, "stiffness": {str(k): v for k, v in rows.items()}, "sag_mm": {str(k): v for k, v in sag.items()},
                   "flange": [{k: x[k] for k in ("load", "vm_max_mpa", "u_max_mm")} for x in runs]}, f)


# ---------------------------------------------------------------- 第 7 步：出图
def _dims(page, view=None):
    return [o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension" and (view is None or o.References2D[0][0] == view)]


def _pdf(page, name):
    import shutil

    import TechDrawGui

    from test_walk_ui_gui import UI_DIR

    pump(1.0)
    f = os.path.join(UI_DIR, name + ".pdf")
    TechDrawGui.exportPageAsPdf(page, f)
    if os.environ.get("WQ_UI_SHOTS"):
        shutil.copyfile(f, os.path.join(os.environ["WQ_UI_SHOTS"], name + ".pdf"))
    return f


def _keep_copy(doc, name):
    """出过图的模型另存一份（文件 → 另存副本），不动前几步的成品"""
    from test_walk_ui_gui import UI_DIR

    doc.saveCopy(os.path.join(UI_DIR, name + ".FCStd"))


def _vertical(view, x, y0):
    """视图里 x 处的竖线中，跨过高度 y0 的那条"""
    from test_walk_ls_gui import _edge_where

    return _edge_where(view, lambda e: e.Curve.TypeId == "Part::GeomLine" and all(abs(q.Point.x - x) < 0.01 for q in e.Vertexes)
                       and min(q.Point.y for q in e.Vertexes) < y0 < max(q.Point.y for q in e.Vertexes))


def _type_lines(d, text):
    """技术要求对话框最下面的“其他要求”"""
    w = d.findChild(U.W().QPlainTextEdit)
    w.setFocus()
    w.setPlainText(text)
    U.LOG.add("填数")
    pump(0.2)


def ui_seat_drawing(doc):
    """安装座零件图：圆视图 + A—A 全剖 → 模型项目 → 轴线、螺纹线 → 孔标注 → 基准、位置度、粗糙度、技术要求 → 自动排尺寸。"""
    from test_walk_ls_gui import _edge_where
    from test_walk_ui_gui import _dlg, _props, _sheet

    U.LOG.part("7 出图：安装座")
    U.front(doc)
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    _props(body, number="WQ-C5-J3-02", name="J3 安装座", material="45")
    page = _sheet()
    U.pick(body)
    U.button("layout", "TechDraw_View")
    U.push("butDownRotate")                             # 从凸圈一面看
    U.ok()
    v = page.Views[0]
    pump(1.0)
    U.pick(v)
    U.button("layout", "TechDraw_SectionView")
    pump(0.5)
    U.push("pbLeft")
    U.fill("leSymbol", "A")
    U.ok()
    sec = next(o for o in page.Views if o.TypeId == "TechDraw::DrawViewSection")
    U.until(lambda: abs(float(sec.X) - float(v.X)) > 90, 20, "剖视图没有自己放到旁边")
    U.until(lambda: list(getattr(sec, "WQHiddenSeams", [])), 20, "孔里的接缝线没有藏起来")
    U.none()
    for cmd in ("WQ_ModelItems", "WQ_AxisLines", "WQ_ThreadsToDrawing"):
        U.button("annotate", cmd)
        pump(1.0)
    q = SEAT
    ring = lambda n, pcd, d: _edge_where(v, lambda e: e.Closed and abs(getattr(e.Curve, "Radius", 0) - d / 2) < 1e-4
                                         and abs(math.hypot(e.Curve.Center.x, e.Curve.Center.y) - pcd / 2) < 1e-3)
    for g in (q["a"], q["b"]):
        U.pick(v, ring(*g))
        U.button("annotate", "WQ_HoleCallout")
    size = lambda val: next(d for d in _dims(page) if abs(float(d.getRawValue()) - val) < 1e-6)
    for val, tol in ((q["d"], "h8"), (q["collar_d"], "h11"), (q["collar_bore"], "H11"), (q["bore"], "H11"),
                     (q["t"], "±0.1"), (q["collar_h"], "±0.1"), (q["b"][2], "H13")):     # 让位的孔、凸圈 11 级；通孔 H13（GB/T 5277 中等装配）
        U.pick(size(val))
        _dlg("WQ_FitTolerance", tol)
    back, seat = _vertical(sec, 9.0, 62.0), _vertical(sec, -1.0, 52.5)          # 贴大臂的端面；贴减速器的端面
    rim = _edge_where(sec, lambda e: e.Curve.TypeId == "Part::GeomLine" and all(abs(p.Point.y - q["d"] / 2) < 0.01 for p in e.Vertexes))
    for sub, c in ((back, "A"), (rim, "B")):
        U.pick(sec, sub)
        _dlg("WQ_Datum", c)
    U.pick(sec, back)
    _dlg("WQ_GeomTolerance", "^平面度|^Flatness", "0.03")
    U.pick(sec, seat)
    _dlg("WQ_GeomTolerance", "^平行度|^Parallelism", "0.04", None, None, "A")
    for g, tol in ((q["a"], "0.25"), (q["b"], "0.3")):    # 螺钉 M5 配减速器 Ø5.5 孔、M6 配 Ø6.6 孔：间隙一半给本件（GB/T 13319 固定紧固件）
        U.pick(v, _edge_where(v, lambda e: e.Closed and abs(getattr(e.Curve, "Radius", 0) - g[2] / 2) < 1e-4                # 左边的一个孔
                              and abs(math.hypot(e.Curve.Center.x, e.Curve.Center.y) - g[1] / 2) < 1e-3 and e.Curve.Center.x < -0.4 * g[1]))
        _dlg("WQ_GeomTolerance", "^位置度|^Position", tol, True, None, "A", "B")
    for sub in (back, seat):
        U.pick(sec, sub)
        _dlg("WQ_Roughness", "3.2")
    U.none()
    _dlg("WQ_Roughness", "6.3")
    U.button("annotate", "WQ_TechReq")
    d = U.dialog("WQ_TechReqDialog")
    boxes, texts = d.findChildren(U.W().QCheckBox), d.findChildren(U.W().QLineEdit)
    zh = CJK.search(texts[0].text())
    for i, text in ((2, "外圆底边倒角 C1。" if zh else "Chamfer C1 at the bottom outer edge."),
                    (3, "凸圈根部圆角 R2。" if zh else "Fillet R2 at the root of the collar."),
                    (5, None)):                         # 调质 220～250 HBW
        U.put(boxes[i], True)
        if text:
            U.put(texts[i], text)
    U.ok(d)
    U.button("annotate", "WQ_ArrangeDims")
    pump(1.5)
    return page, v, sec


def test_step7_seat_drawing(enterprise, monkeypatch):
    import FreeCAD as App

    from wenquest import arrange

    _ready(enterprise, monkeypatch)
    doc = App.openDocument(_file("J3-seat"))
    pump(1.0)
    page, v, sec = ui_seat_drawing(doc)
    q = SEAT
    got = sorted(round(float(d.getRawValue()), 3) for d in _dims(page))
    assert got == sorted([q["d"], q["bore"], q["collar_d"], q["collar_bore"], q["t"], q["collar_h"], q["a"][1], q["b"][1], q["a"][2], q["b"][2]]), got
    # 直径标在剖视图上，分布圆和孔标在圆视图上
    assert sorted(round(float(d.getRawValue())) for d in _dims(page, sec)) == [8, 10, 84, 108, 122, 156]
    said = sorted(d.FormatSpec for d in _dims(page, v) if "THRU" in d.FormatSpec)
    assert said == ["6× ⌀%.4wH13 THRU", "8× M5-6H THRU (⌀%.4w)"], said
    lim = {round(float(d.getRawValue()), 3): (float(d.OverTolerance), float(d.UnderTolerance)) for d in _dims(page)}
    want = {156: (0, -0.063), 122: (0, -0.25), 108: (0.22, 0), 84: (0.22, 0), 10: (0.1, -0.1), 8: (0.1, -0.1)}   # GB/T 1800.1-2020 表 1
    assert all(lim[k] == pytest.approx(v, abs=1e-6) for k, v in want.items()), lim
    assert all(d.TheoreticalExact for d in _dims(page, v) if round(float(d.getRawValue())) in (96, 140))        # 有位置度的分布圆：理论正确尺寸
    from wenquest import drawcheck

    assert drawcheck.check(page) == [], drawcheck.check(page)
    assert float(sec.X) < float(v.X) and abs(float(sec.Y) - float(v.Y)) < 1e-6          # 第一角：箭头朝左，剖视图在左，上下对齐
    assert any(o.TypeId == "TechDraw::DrawViewAnnotation" and list(o.Text) == ["A—A"] for o in page.Views)
    et = page.Template.EditableTexts
    assert et["material"] == "45  GB/T 699-2015" and et["title"] == "J3 安装座" and et.get("drawing_number") == "WQ-C5-J3-02", et
    U.shot("w33_7_seat")
    _pdf(page, "WQ-C5-J3-02 seat")
    _keep_copy(doc, "J3-seat_drawing")
    assert arrange.overlaps(page) == [] and arrange.struck(page) == [], (arrange.overlaps(page), arrange.struck(page))


def test_step7_flange_drawing(enterprise, monkeypatch):
    """输出法兰的图是 AI 工作台出的：材料、公差带、基准、几何公差、粗糙度都要自己带齐，不留给人补（甲14）。"""
    from wenquest import arrange, drawcheck

    _doc, p, _comp = _flange(enterprise, monkeypatch)
    page = p.placed["page"]
    from freecad_addon.gui import ai_design_panel as A

    A._DOCK.close()
    U.LOG.part("7 出图：输出法兰")
    page.ViewObject.show()
    pump(1.5)
    U.shot("w33_7_flange")
    _pdf(page, "WQ-C5-J3-01 output flange")
    print("TODO", p.placed["todo"], flush=True)
    print("MARKS", p.placed["marks"], flush=True)
    assert drawcheck.check(page) == [], drawcheck.check(page)
    lim = {round(float(d.getRawValue()), 3): (float(d.OverTolerance), float(d.UnderTolerance)) for d in _dims(page)}
    for k, v in {80: (0, -0.046), 57: (0, -0.19), 18: (0.11, 0), 12: (0.1, -0.1), 3: (0.1, -0.1)}.items():      # GB/T 1800.1-2020 表 1
        assert lim[k] == pytest.approx(v, abs=1e-6), (k, lim)
    assert any("H13 THRU" in d.FormatSpec for d in _dims(page)) and any("M6-6H" in d.FormatSpec for d in _dims(page))
    assert not any("没标上" in t for t in p.placed["todo"]), p.placed["todo"]
    assert arrange.overlaps(page) == [] and arrange.struck(page) == [], (arrange.overlaps(page), arrange.struck(page))


def ui_module_drawing():
    """模组装配图：自定义属性 → 端视图 → 装配剖视（电机、减速器是外购件，不剖）→ 选中剖视出明细表、序号 → 外形和安装尺寸 → 技术要求。"""
    import FreeCAD as App

    from test_walk_ls_gui import _edge_where
    from test_walk_ui_gui import _props, _sheet, _smart
    from wenquest import modelitems

    lay, seat = (App.openDocument(_file(n)) for n in ("J3-layout", "J3-seat"))
    doc = App.openDocument(_file("J3-module"))
    pump(1.5)
    U.LOG.part("7 出图：模组装配图")
    U.front(seat)
    _props(next(o for o in seat.Objects if o.TypeId == "PartDesign::Body"), number="WQ-C5-J3-02", name="J3 安装座", material="45")
    U.front(lay)
    _props(lay.getObject("custom_part"), name="J3 输出法兰")          # 图号、材料、重量库里带过来
    U.front(doc)
    asm = next(o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject")
    U.pick(asm)
    U.button("assembly", "WQ_CustomProperties")
    d = U.dialog(title="自定义属性|Custom Prop")
    f = U.form(d)
    U.put(f[0], "WQ-C5-J3-00")
    U.put(f[1], "J3 关节模组")
    U.ok(d)
    page = _sheet()
    U.pick(asm)
    U.button("layout", "TechDraw_View")
    U.push("butDownRotate")
    U.choose("cmbScaleType", "Custom|自定义")
    U.fill("sbScaleDen", 2)
    U.ok()
    v = page.Views[0]
    pump(1.5)
    U.pick(v)
    U.button("layout", "WQ_AsmSection")
    d = U.dialog("WQ_AsmSectionDialog")
    lw = d.findChild(U.W().QListWidget)
    print("LIST", [lw.item(i).text() for i in range(lw.count())], flush=True)
    for i in range(lw.count()):
        if lw.item(i).text() in ("motor", "reducer"):
            lw.item(i).setCheckState(U.core().Qt.Checked)
            U.LOG.add("选择")
    U.ok(d)
    pump(2.0)
    sec = next(o for o in page.Views if o.Name.startswith("AssemblySectionView"))
    U.pick(sec)
    U.button("annotate", "WQ_BOM")
    pump(1.5)
    U.none()
    U.button("annotate", "WQ_AxisLines")
    U.pick(v, _edge_where(v, lambda e: e.Closed and abs(getattr(e.Curve, "Radius", 0) - 3.3) < 1e-4))
    U.button("annotate", "WQ_HoleCallout")
    # 外形尺寸：总长、最大外径
    pts = modelitems.ViewMap(sec, sec.Source[0].Shape).vx
    pick = lambda key: "Vertex%d" % min(range(len(pts)), key=lambda i: key(pts[i]))
    y0, y1 = min(p.y for p in pts), max(p.y for p in pts)
    _smart(page, sec, (pick(lambda p: (round(p.y, 3), -p.x)), pick(lambda p: (-round(p.y, 3), -p.x))), 60, 0, y1 - y0)
    rim = _edge_where(v, lambda e: e.Closed and abs(getattr(e.Curve, "Radius", 0) - SEAT["d"] / 2) < 1e-4)
    _smart(page, v, (rim,), 60, 20, SEAT["d"])
    U.none()
    U.button("annotate", "WQ_TechReq")
    d = U.dialog("WQ_TechReqDialog")
    boxes = d.findChildren(U.W().QCheckBox)
    zh = CJK.search(d.findChildren(U.W().QLineEdit)[0].text())
    for i, b in enumerate(boxes):
        U.put(b, i == 14)                                   # 装配后转动灵活，无卡滞
    _type_lines(d, "\n".join(("找正：安装座外圆对减速器输出法兰的径向圆跳动不大于 0.05，再拧紧螺钉。",
                              "安装座与减速器用 8 个 M5 螺钉（GB/T 70.1）连接，长度按减速器外壳法兰厚度定，未列入明细表。") if zh else
                             ("Centre the seat on the reducer output flange: runout of its rim 0.05 max before tightening.",
                              "Seat to reducer: 8 screws M5 (ISO 4762), length to suit the reducer housing flange, not in the parts list.")))
    U.ok(d)
    U.button("annotate", "WQ_ArrangeDims")
    pump(1.5)
    return page, asm, v, sec


def test_step7_module_drawing(enterprise, monkeypatch):
    pytest.importorskip("FastenersCmd")
    from wenquest import arrange, bom, i18n

    if not os.path.isfile(_file("J3-module")):
        test_step5_assembly(enterprise, monkeypatch)
        close_all()
    page, asm, v, sec = ui_module_drawing()
    with i18n.using("zh"):
        rows = bom.rows_of(asm, bom.saved_order(page))
    for r in rows:
        print("ROW", {k: r[k] for k in ("no", "code", "name", "qty", "material", "unit", "total", "note")}, flush=True)
    U.shot("w33_7_module_sheet")
    _pdf(page, "WQ-C5-J3-00 joint module")
    _keep_copy(asm.Document, "J3-module_drawing")
    for n in ("J3_seat", "J3_layout"):                     # 图号、名称填在零件文件里：全部保存（装配图、明细表引用它们）
        next(d for d in __import__("FreeCAD").listDocuments().values() if d.FileName and os.path.splitext(os.path.basename(d.FileName))[0] == n.replace("_", "-")).save()
    got = {r["code"]: (r["name"], r["qty"], bool(r["material"]), bool(r["unit"])) for r in rows}
    assert got == {"SGM7J-02A": ("伺服电机", 1, False, True), "CSF-25-100-2UH": ("减速器", 1, False, True),
                   "WQ-C5-J3-01": ("J3 输出法兰", 1, True, True), "WQ-C5-J3-02": ("J3 安装座", 1, True, True),
                   "GB/T 70.1-2008": ("内六角圆柱头螺钉 M8×12", 8, False, False)}, got
    bs = [o for o in page.Views if o.TypeId == "TechDraw::DrawViewBalloon"]
    assert len(bs) == 5 and all(b.SourceView == sec for b in bs)
    assert sorted(round(float(d.getRawValue()), 2) for d in _dims(page)) == [6.6, 127.5, 156.0]
    assert any(d.FormatSpec.startswith("6× ") for d in _dims(page))
    assert arrange.overlaps(page) == [] and arrange.struck(page) == [], (arrange.overlaps(page), arrange.struck(page))


# ---------------------------------------------------------------- 第 8 步：输出法兰的加工程序
J3_TOOLS = (("DR6.6", "DR5", 44, 5, "Ø5 麻花钻（虚构）", None), ("TAP-M8", "TAP-M6", 45, 6, "M6×1 机用丝锥（虚构）", 1))
J3_LIB = "关节示例刀具"


def _flange_doc(enterprise, monkeypatch):
    import FreeCAD as App

    if not os.path.isfile(_file("J3-flange")):
        doc, *_ = _flange(enterprise, monkeypatch)
        App.closeDocument(doc.Name)
        _shut()
    close_all()
    doc = App.openDocument(_file("J3-flange"))
    pump(0.8)
    U.LOG.part("8 加工 准备")
    U.front(doc)
    return doc, next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")


def _new_job(doc, body, cmd):
    from freecad_addon.fc import cam_objects as CO

    U.pick(body)
    msg = U.message(lambda: U.button("machining", cmd))
    assert msg == "", msg
    job = next(o for o in doc.Objects if CO.is_job(o))
    U.put(U.panel_row("^刀具库|^Tool library"), J3_LIB)
    U.put(U.panel_row("工件材料|Workpiece material"), "C45E")
    return job


def _confirm_all(job):
    U.ok()
    U.pick(job)
    msg = U.message(lambda: U.button("machining", "FAP_CamOpConfirm"))
    assert msg == "", msg
    U.button("machining", "FAP_CamJob")


def _words(path):
    """程序文件 → 逐行的字 [{字母: 数}]，去掉注释"""
    import re

    with open(path, encoding="utf-8") as f:
        return [{a: float(v) for a, v in re.findall(r"([A-Z])(-?[0-9.]+)", re.sub(r"\(.*?\)", "", ln))} for ln in f]


def flange_true_r(n=60):
    """法兰的手算轮廓（从左端起的位置, 半径），凸台朝右：Ø80 长 9、根部 R1、Ø57 长 3。"""
    import math

    arc = [(10 - math.cos(a), 29.5 - math.sin(a)) for a in (i * math.pi / 2 / n for i in range(n + 1))]
    return [(0.0, 40.0), (9.0, 40.0)] + arc + [(12.0, 28.5)]


def ui_flange_turning(doc, body):
    """车削：法兰掉个头（凸台朝右）→ 新建车削作业 → 棒料车完切下来（一次装夹，三个圆同轴）→ 起草 → 确认 → 计算 → 出程序。"""
    from freecad_addon.fc import cam_objects as CO
    from test_walk_ui_gui import _calc, _job_text, _save_nc, _turned_error

    U.LOG.part("8 加工 法兰车削")
    U.pick(body)                                         # 凸台画在下面，车削时要朝右端（+Z）：编辑 → 位置…，绕 X 转 180°
    U.menu("Std_Placement")
    U.fill("xAxis", 1)
    U.fill("yAxis", 0)
    U.fill("zAxis", 0)
    U.fill("angle", 180)
    U.ok()
    job = _new_job(doc, body, "FAP_CamNewTurnJob")
    U.put(U.panel_row("切断刀宽|[Pp]art"), 3)             # 单件毛坯只剩 4 mm 可夹：用棒料，车完切下来
    U.press("规则起草|Rule")
    ops = [(o.OpKind, o.ToolId) for s in CO.setups(job) for o in CO.ops(s)]
    assert [k for k, _t in ops] == ["rough", "finish", "drill", "bore", "part"], ops
    _confirm_all(job)
    bad = _calc(job, "w33_8_turn")
    assert bad == [], bad
    d = _turned_error(job, flange_true_r())
    assert d <= 0.01, d
    print("STEP8 turn", _job_text()[0], "shape error %.4f" % d, flush=True)
    return _save_nc(job)


def ui_flange_drilling(doc, body):
    """钻孔：毛坯 = 设计树里打孔以前的那一步（车好的盘）→ 沉孔、Ø9、Ø5 底孔、攻 M6 → 出程序。"""
    from freecad_addon.fc import cam_objects as CO
    from test_walk_ui_gui import _calc, _job_text, _save_nc

    U.LOG.part("8 加工 法兰钻孔攻丝")
    job = _new_job(doc, body, "FAP_CamNewMillJob")
    U.put(U.panel_row("毛坯模型|Stock model"), r"\(Pocket\)")
    U.put(U.panel_row("^夹具|^Fixture"), "9")                        # 平口钳夹 Ø80 侧面：凸台 3 + 法兰 6；垫铁要用 ≤ 10 宽的（软件按 20 宽摆，Ø9 钻头会碰，填不了宽度：乙10），人确认
    U.put(U.panel_row("刀长|length"), "EM10=120, DR9=120, DR5=120, TAP-M6=120")
    U.put(U.panel_row("离工作台|above the table"), 60)
    U.press("规则起草|Rule")
    assert "View3D" in str(U.gui_view()), U.gui_view()     # 算刀路时原来会自己跳到工程图窗口
    U.ok()
    kinds = [o.OpKind for s in CO.setups(job) for o in CO.ops(s)]
    assert kinds == ["cbore", "drill", "drill", "helix"], kinds    # 外圆车好了，不许再起草“铣外轮廓”
    op = next(o for s in CO.setups(job) for o in CO.ops(s) if o.OpKind == "helix")
    U.pick(op)                                           # 中心孔车好了：删掉“螺旋铣孔 Ø18”
    U.message(lambda: U.menu("Std_Delete"))
    U.pick(job)
    msg = U.message(lambda: U.button("machining", "FAP_CamAddMill_tap"))
    assert msg == "", msg
    ops = [(o.OpKind, o.ToolId) for s in CO.setups(job) for o in CO.ops(s)]
    assert ops == [("cbore", "EM10"), ("drill", "DR5"), ("drill", "DR9"), ("tap", "TAP-M6")], ops
    _confirm_all(job)
    bad = _calc(job, "w33_8_drill")
    txt = _job_text()
    print("STEP8 drill", txt, flush=True)
    assert bad == [], bad
    assert not [t for t in txt[2] if "多留最多" in t or "切进零件" in t], txt[2]      # Ø5 底孔原来没钻穿
    return _save_nc(job)


def _holes_in(path):
    """程序里每把刀下到的最深处 → {刀号: {(x, y): z}}（循环行、直线进给都算；坐标写在哪一行就从哪一行起生效）"""
    x = y = z = 0.0
    t, out = 0, {}
    for w in _words(path):
        t = int(w["T"]) if "T" in w else t
        x, y, z = w.get("X", x), w.get("Y", y), w.get("Z", z)
        if "Z" in w and z < 0:
            q = out.setdefault(t, {})
            k = (round(x, 3), round(y, 3))
            q[k] = min(z, q.get(k, 0.0))
    return out


def _keep_card(card, nc, key):
    """工艺卡跟着程序放进交付包：和程序同名"""
    import shutil

    from test_walk_ui_gui import NC, UI_DIR

    shutil.copy2(card, os.path.join(UI_DIR, "nc_pkg", "_".join(NC[key].split("_")[:2]) + "_工艺卡.docx"))


def _on_circle(pts, r, n):
    """n 个孔都在半径 r 的圆上、等分"""
    import math

    assert len(pts) == n, pts
    a = sorted(math.degrees(math.atan2(y, x)) % 360 for x, y in pts)
    assert all(abs(math.hypot(x, y) - r) < 2e-3 for x, y in pts), pts
    assert all(abs(q - p - 360 / n) < 0.01 for p, q in zip(a, a[1:])), a


def test_step8_flange_programs(enterprise, monkeypatch):
    import math

    from test_walk_ls_gui import _cam

    _cam()                                               # 没带问渠CAM（推送检查的机器）就跳过
    from test_walk_ui_gui import _cam_page, _keep_nc, ui_tool_library

    doc, body = _flange_doc(enterprise, monkeypatch)
    _cam_page()
    ui_tool_library(J3_LIB, J3_TOOLS)
    fs = ui_flange_drilling(doc, body)
    cards = [f for f in fs if f.endswith(".docx")]
    nc = _keep_nc(fs, "flange_mill")
    _keep_card(cards[-1], nc[0], "flange_mill")
    U.ok()                                               # 关掉作业面板再开下一份
    hs = _holes_in(nc[0])
    print("NC holes", {t: q for t, q in hs.items() if t != 1}, flush=True)
    # 手算核对：Z0 在沉孔那一面；螺孔在外圈（厚 9），Ø9 在凸台上（厚 12），钻尖 118°，多钻一个钻尖长才钻透
    tip = lambda d: d / 2 / math.tan(math.radians(59))
    for t, r, n, z in ((2, 34, 6, -9 - tip(5)), (3, 21, 8, -12 - tip(9)), (4, 34, 6, -9 - 2)):
        _on_circle(hs[t], r, n)
        assert all(abs(v - z) < 2e-3 for v in hs[t].values()), (t, z, hs[t])
    assert max(abs(y) + 4.5 for _x, y in hs[3]) <= 25.5 + 1e-3      # 钻透后让得开两侧 10 宽的垫铁（从 |y| = 30 起）
    assert min(hs[1].values()) == -9, hs[1]              # 沉孔 Ø15 深 9
    doc, body = _flange_doc(enterprise, monkeypatch)
    fs = ui_flange_turning(doc, body)
    cards += [f for f in fs if f.endswith(".docx")]
    assert len(set(cards)) == 2, cards                     # 两份工艺卡都在，后存的不许盖掉先存的
    nc = _keep_nc(fs, "flange_turn")
    _keep_card(cards[-1], nc[0], "flange_turn")
    assert body.Label == "J3 output flange", body.Label    # 掉个头不算改形状，不许标“校核结论已过期”
    ds = {w["X"] for w in _words(nc[0]) if "X" in w}
    assert {80.0, 57.0, 18.0} <= ds, sorted(ds)            # Ø80、Ø57、Ø18 在一次装夹里车出来
    text = open(nc[0], encoding="utf-8").read()
    assert text.count("M30") == 1, text[-300:]


# ---------------------------------------------------------------- 第 9 步：渲染和交付包
def ui_joint_render():
    """爆炸图：把各件摆开 → 贴外观 → 渲染窗口选白底、正常 → 保存。电机、减速器用展示外形（见 joint_show.py）。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    import joint_show as J
    from freecad_addon.gui.host import get_host
    from fcutil import new_doc
    from test_walk_ui_gui import UI_DIR, _appearance, render_to

    from wenquest import render

    lib = get_host().library()
    mod = App.openDocument(_file("J3-module"))
    pump(0.5)
    ps = J.parts(lib.get, mod, explode=True)
    doc = new_doc("J3Show")
    U.LOG.part("9 渲染 模组爆炸图")
    groups = {}
    for _g, n, sh, k, c in ps:
        o = doc.addObject("Part::Feature", "Show")
        o.Shape, o.Label = sh, n
        groups.setdefault((k, c), []).append(o)
    doc.recompute()
    U.front(doc)
    name = {"steel": "^钢$|^Steel$", "car_paint": "车漆|Car paint", "plastic_matte": "哑光塑料|Matte plastic", "rubber": "橡胶|Rubber"}
    for (k, c), objs in groups.items():
        _appearance(objs, name[k], tuple(round(255 * x) for x in c) if c else None)
    items = render.scene_items(doc)
    assert len(items) == len(ps) and {render.appearance_of(i.obj)[0] for i in items} == set(name), [render.appearance_of(i.obj) for i in items]
    c = J.camera(render.bbox(items), az=-32, dist=4.9)
    v = Gui.ActiveDocument.ActiveView                    # 摆视角：转、缩放用鼠标，这里直接摆好
    v.setCameraType("Perspective")
    z = c["dir"] * -1
    x = c["up"].cross(z).normalize()
    v.setCameraOrientation(App.Rotation(x, z.cross(x), z, "ZXY").Q)
    pump(1.5)
    n = v.getCameraNode()
    n.position.setValue(*c["pos"])
    n.heightAngle.setValue(math.radians(c["fov"]))
    n.nearDistance.setValue(10)
    n.farDistance.setValue(9000)
    U.none()
    U.LOG.add("鼠标", 3)
    pump(0.5)
    out = os.path.join(UI_DIR, "J3-module_exploded.png")
    return out, render_to(out)


def test_step9_render(enterprise, monkeypatch):
    from wenquest import render

    if not render.available():
        pytest.skip("没装渲染引擎 pyluxcore")
    if not os.path.isfile(_file("J3-module")):
        pytest.importorskip("FastenersCmd")
        test_step5_assembly(enterprise, monkeypatch)
        close_all()
    out, img = ui_joint_render()
    dark = (img.mean(axis=2) < 200).mean()
    print("RENDER", img.shape, "mean %.0f std %.0f dark %.3f" % (img.mean(), img.std(), dark), os.path.getsize(out), flush=True)
    assert img.std() > 15 and 0.05 < dark < 0.6           # 白底上看得见东西，又没撑满
    e = img.mean(axis=2) < 150
    assert not e[:3].any() and not e[-3:].any() and not e[:, :3].any() and not e[:, -3:].any()      # 没有被画面边切掉


J3_PKG = [   # (文件夹, 成品文件, 包里的名字, 说明)
    ("1_模型 Models", "J3-module.FCStd", None, "模组装配体，关节能转"),
    ("1_模型 Models", "J3-layout.FCStd", None, "电机、减速器外形包络（装配体引用它，不要拆开放）"),
    ("1_模型 Models", "J3-seat.FCStd", None, "安装座 WQ-C5-J3-02，设计树可改"),
    ("1_模型 Models", "J3-flange.FCStd", None, "输出法兰 WQ-C5-J3-01，AI 设计，设计树可改；带零件图"),
    ("1_模型 Models", "J3-module_drawing.FCStd", None, "装配图源文件"),
    ("1_模型 Models", "J3-seat_drawing.FCStd", None, "安装座零件图源文件"),
    ("3_图纸 Drawings", "WQ-C5-J3-00 joint module.pdf", "WQ-C5-J3-00_关节模组装配图.pdf", "端视图、全剖、序号、明细表"),
    ("3_图纸 Drawings", "WQ-C5-J3-01 output flange.pdf", "WQ-C5-J3-01_输出法兰.pdf", "材料、公差、几何公差、粗糙度齐全"),
    ("3_图纸 Drawings", "WQ-C5-J3-02 seat.pdf", "WQ-C5-J3-02_安装座.pdf", "同上"),
    ("3_图纸 Drawings", "J3-motor-side flange order drawing.pdf", "电机侧法兰_订货图.pdf", "随减速器向厂家订货用"),
    ("6_加工 NC", os.path.join("nc_pkg", "WQ-C5-J3-01_O1001_车削.nc"), None, "输出法兰车削：棒料一次装夹、切断"),
    ("6_加工 NC", os.path.join("nc_pkg", "WQ-C5-J3-01_O6001_钻孔沉孔攻丝.nc"), None, "输出法兰沉孔、钻孔、攻丝"),
    ("6_加工 NC", os.path.join("nc_pkg", "WQ-C5-J3-01_O1001_工艺卡.docx"), None, "车削工艺卡"),
    ("6_加工 NC", os.path.join("nc_pkg", "WQ-C5-J3-01_O6001_工艺卡.docx"), None, "钻孔攻丝工艺卡"),
    ("7_渲染 Render", "J3-module_exploded.png", "J3_关节模组_爆炸图.png", "电机、减速器：孔、止口、轴照样本，外壳分缝、散热筋、插头电缆是示意")]
J3_JSON = ("J3-loads", "J3-select", "J3-fea")
J3_README = """# WQ-C5 肘关节 J3 模组 · 交付包

- 从需求到这个包，每一步都是在问渠 CAD 界面上点出来的；AI 设计法兰那一步用的是录下来的真实应答。
- 机械臂是示范件：臂长、质量取自公开资料，不是哪一款真机。
- **加工程序不能直接上机床**：机床、刀具是示例（虚构），换成自己的机床、刀具重算；首件空运行、单段试切。
- 模型用问渠 CAD 打开，1_模型 里的文件不要拆开放。STEP 任何 CAD 都能读。

## 不在三维里的件

| 件 | 说明 |
| --- | --- |
| 驱动器 SGD7S-1R6A | 装在电柜里 |
| 电机侧法兰 | 随减速器向厂家订货，见订货图；已包在减速器外形里 |
| 8 个 M5 螺钉（安装座 ↔ 减速器外壳） | 长度等减速器外壳法兰的厚度，样本里没查到 |

## 用以前要人确认

1. 公差里 h8、h11 / H11、±0.1、平面度、平行度、粗糙度是设计取值；通孔 H13、螺纹 6H 照国标。
2. 安装座对减速器没有定心止口，靠装配时找正（径向圆跳动 0.05）。拿到减速器外形图后，建议改成止口配合。
3. 安装座和大臂相连的 6 个 Φ6.6 孔是示意位置，大臂没有真图。

"""


def joint_report(path):
    """校核报告（Word）：载荷、选型、强度、刚度。数都取自前几步存下来的结果，不另写。"""
    import json

    from docx import Document

    from test_walk_ui_gui import UI_DIR

    lo, se, fe = (json.load(open(os.path.join(UI_DIR, n + ".json"), encoding="utf-8")) for n in J3_JSON)
    d = Document()
    d.styles["Normal"].font.name = "Microsoft YaHei"
    from docx.oxml.ns import qn

    for st in ("Normal", "Title", "Heading 1"):
        d.styles[st].element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "微软雅黑")

    def table(head, rows):
        t = d.add_table(rows=1, cols=len(head), style="Light Grid Accent 1")
        for c, x in zip(t.rows[0].cells, head):
            c.text = x
        for r in rows:
            for c, x in zip(t.add_row().cells, r):
                c.text = str(x)

    vm = {x["load"]: x["vm_max_mpa"] for x in fe["flange"]}
    y = fe["yield"]
    worst = min(y / fe["vm"], y / max(vm.values()))
    d.add_heading("WQ-C5 肘关节 J3 模组校核报告", 0)
    d.add_paragraph("结论：选型通过，只有电机侧法兰要按图向厂家订货；强度通过，两个自制件对屈服的安全系数最小 %.1f。关节的扭转变形几乎全来自减速器。" % worst)
    d.add_heading("1 载荷（多体动力学，搬运节拍）", 1)
    table(("项目", "数值", "对照"), [
        ("峰值扭矩", "%.1f N·m" % lo["peak"], "手算 %.1f N·m，差 %.1f %%" % (lo["hand"], 100 * abs(lo["peak"] / lo["hand"] - 1))),
        ("均方根扭矩", "%.1f N·m" % lo["rms"], "—"), ("最高转速", "%.1f r/min" % lo["rpm"], "—"),
        ("关节处最大受力", "%.1f N" % lo["force"], "—"), ("急停扭矩", "%.1f N·m" % T_STOP, "偶尔一次，用来校核强度")])
    d.add_heading("2 选型", 1)
    table(("件", "型号"), list(zip(("电机", "减速器", "驱动器"), se["chain"])))
    d.add_paragraph("选型窗口给出的核对结果：")
    for ln in se["detail"].splitlines():
        if ln.strip():
            d.add_paragraph(ln.strip()).paragraph_format.space_after = 0
    d.add_heading("3 强度（有限元，45 钢调质，屈服 %g MPa）" % y, 1)
    table(("件", "工况", "最大等效应力", "安全系数"),
          [("输出法兰", k, "%.1f MPa" % v, "%.1f" % (y / v)) for k, v in vm.items()] + [("安装座", "急停", "%.1f MPa" % fe["vm"], "%.0f" % (y / fe["vm"]))])
    d.add_paragraph("安装座环面平均切应力 %.3f MPa，手算 T /（2πr²t）= %.3f MPa，差 %.1f %%。安装座一阶频率 %.0f Hz。"
                    % (fe["tau"], fe["tau_hand"], 100 * abs(fe["tau"] / fe["tau_hand"] - 1), fe["freq"][0]))
    d.add_heading("4 扭转刚度（减速器样本三段刚度，串联法兰和安装座）", 1)
    table(("扭矩 N·m", "减速器转角（角分）", "总转角（角分）", "小臂末端下沉 mm"),
          [(k, "%.3f" % a, "%.3f" % b, "%.3f" % fe["sag_mm"][k]) for k, (a, b) in fe["stiffness"].items()])
    d.add_heading("5 没算的", 1)
    for x in ("减速器输出轴承的倾斜、小臂自己的弯曲没算进下沉。", "安装座的径向力和弯矩手算约 0.06 MPa，没进有限元。",
              "机械臂是示范件，换成真机要重算载荷。"):
        d.add_paragraph(x, style="List Bullet")
    d.save(path)
    return worst


def ui_joint_package():
    import shutil
    import zipfile

    import FreeCAD as App
    import Import
    import Part
    from test_walk_ls_gui import _solids_of
    from test_walk_ui_gui import UI_DIR

    from wenquest import asmbom, bom

    pkg = os.path.join(UI_DIR, "WQ-C5-J3_关节模组_交付包")
    shutil.rmtree(pkg, ignore_errors=True)
    put = lambda sub, f="": (os.makedirs(os.path.join(pkg, sub), exist_ok=True), os.path.join(pkg, sub, f))[1]
    rows = []
    more = [("7_渲染 Render", f, to, "同上")                   # 正式产品照另渲（tools/render_joint.py），有就一起放
            for f, to in (("J3-module_hero.png", "J3_关节模组_产品图.png"), ("J3-module_exploded_named.png", "J3_关节模组_爆炸图_标名称.png"))
            if os.path.isfile(os.path.join(UI_DIR, f))]
    for sub, f, to, what in J3_PKG + more:
        to = to or os.path.basename(f)
        shutil.copy2(os.path.join(UI_DIR, f), put(sub, to))
        rows.append((sub, to, what))
    U.LOG.part("9 交付包")
    # STEP：从包里的副本打开、重算、导出，读回比体积
    vol = {}
    for f, step in (("J3-flange", "WQ-C5-J3-01_输出法兰"), ("J3-seat", "WQ-C5-J3-02_安装座"), ("J3-module", "WQ-C5-J3-00_关节模组")):
        doc = App.openDocument(os.path.join(pkg, "1_模型 Models", f + ".FCStd"))
        doc.recompute()
        bad = [o.Name for o in doc.Objects if not o.isValid() and o.TypeId.startswith(("PartDesign", "Part::", "Assembly"))]
        assert not bad, (f, bad)
        far = [o.LinkedObject.Document.FileName for o in doc.Objects if o.TypeId == "App::Link" and o.LinkedObject and o.LinkedObject.Document != doc]
        assert all(os.path.realpath(x).startswith(os.path.realpath(pkg)) for x in far), far          # 引用的是包里的零件，换台电脑也打得开
        objs = _solids_of(doc)
        path = put("2_STEP", step + ".step")
        Import.export(objs, path)
        U.LOG.add("鼠标", 2)
        v0, v1 = sum(q.Volume for o in objs for q in o.Shape.Solids), sum(q.Volume for q in Part.read(path).Solids)
        assert v0 > 0 and abs(v1 - v0) / v0 < 1e-4, (f, v0, v1)
        vol[f] = v0
        rows.append(("2_STEP", step + ".step", "%.0f mm³" % v0))
        close_all()
    assert vol["J3-flange"] == pytest.approx(34568.76, abs=0.5) and vol["J3-seat"] == pytest.approx(seat_volume(), rel=1e-6), vol
    # 明细表：装配体页“装配体 BOM” → 表格 → 导出
    doc = App.openDocument(os.path.join(pkg, "1_模型 Models", "J3-module_drawing.FCStd"))
    pump(1)
    U.front(doc)
    b = U.soon(lambda w: U.ok(w), 500)
    U.button("assembly", "WQ_AssemblyBom")
    assert b["err"] is None, b
    sh = [o for o in doc.Objects if o.TypeId == "Spreadsheet::Sheet"][-1]
    csv = put("4_明细表 BOM", "WQ-C5-J3-00_明细表.csv")
    assert sh.exportFile(csv, ",")
    with open(csv, encoding="utf-8") as fh:
        text = fh.read()
    with open(csv, "w", encoding="utf-8-sig") as fh:         # Excel 要有 BOM 头才认得汉字
        fh.write(text)
    print("PKG bom", repr(text), flush=True)
    asm = asmbom.top_assembly(doc)
    num = lambda x: "" if x in (None, "") else "%.4g" % float(x)
    qty = lambda rs, code: sorted((r["name"], r[code] or r.get("standard", ""), r["qty"], r["material"] or "", num(r["unit"])) for r in rs)
    a, b = qty(asmbom.rows(asm, "parts"), "number"), qty(bom.rows_of(asm), "code")
    assert a == b and len(a) == 5, (a, b)                    # 导出的明细表和图纸上的一致（甲27：原来电机、减速器、法兰没有型号、材料、重量）
    for w in ("SGM7J-02A", "CSF-25-100-2UH", "WQ-C5-J3-01", "WQ-C5-J3-02", "M8×12"):
        assert w in text, (w, text)
    rows.append(("4_明细表 BOM", "WQ-C5-J3-00_明细表.csv", "Excel 能直接打开"))
    close_all()
    worst = joint_report(put("5_分析 Analysis", "J3_校核报告.docx"))
    print("REP min safety", worst, flush=True)
    assert worst > 1.5
    rows.append(("5_分析 Analysis", "J3_校核报告.docx", "载荷、选型、强度、刚度，对手算"))
    # 逐个打开
    from docx import Document

    for sub, f, _w in rows:
        q = os.path.join(pkg, sub, f)
        if f.endswith(".nc"):
            with open(q, encoding="utf-8") as fh:
                t = fh.read()
            assert t.startswith("%") and "EXAMPLE MACHINE" in t and t.rstrip().endswith("%"), f
        elif f.endswith(".pdf"):
            with open(q, "rb") as fh:
                assert fh.read(5) == b"%PDF-", f
        elif f.endswith(".docx"):
            assert len(Document(q).tables) >= 3, f
        elif f.endswith("drawing.FCStd"):
            dd = App.openDocument(q)
            pages = [o for o in dd.Objects if o.isDerivedFrom("TechDraw::DrawPage")]
            assert len(pages) == 1 and len(pages[0].Views) >= 3, f
            close_all()
    rows.sort()
    with open(os.path.join(pkg, "说明.md"), "w", encoding="utf-8") as fh:
        fh.write(J3_README + "## 清单\n\n| 文件夹 | 文件 | 内容 |\n| --- | --- | --- |\n" + "".join("| %s | %s | %s |\n" % r for r in rows))
    z = pkg + ".zip"
    if os.path.exists(z):
        os.remove(z)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _d, files in os.walk(pkg):
            for f in files:
                q = os.path.join(root, f)
                zf.write(q, os.path.relpath(q, UI_DIR))
    with zipfile.ZipFile(z) as zf:
        assert zf.testzip() is None and len(zf.namelist()) == len(rows) + 1
    return z, rows


def test_step9_package():
    from test_walk_ui_gui import UI_DIR

    miss = [f for f in [q[1] for q in J3_PKG] + [n + ".json" for n in J3_JSON] if not os.path.isfile(os.path.join(UI_DIR, f))]
    if miss:
        pytest.skip("前面几步的产出还没有：%s" % miss)
    z, rows = ui_joint_package()
    print("PKG", z, os.path.getsize(z), len(rows) + 1, "files", flush=True)
