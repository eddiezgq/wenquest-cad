"""第三十一轮第二批（细则-对标SW-31 第三节）：对标表 T2、T3、T5、T7、T8、T9 从界面真走一遍。"""

import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FAP = os.environ.get("WQ_FAP_DIR") or ""
# 整个文件都要 AI 工作台；没有它的测试机（wenquest-ui.yml 的 conda FreeCAD）跳过，服务器走查（bench-walk）里跳过算没过
pytestmark = [pytest.mark.gui, pytest.mark.skipif(not FAP or not os.path.isdir(os.path.join(FAP, "freecad_addon")), reason="没有 AI 工作台（WQ_FAP_DIR）")]
CJK = re.compile("[\u4e00-\u9fff]")


def _fap():
    if FAP not in sys.path:
        sys.path.insert(0, FAP)


def _shot(w, name):
    out = os.environ.get("WQ_UI_SHOTS")
    if out and os.path.isdir(out):
        w.grab().save(os.path.join(out, name + ".png"))


def _until(cond, seconds=180, what=""):
    import time

    from fcutil import pump

    t = time.time()
    while not cond():
        assert time.time() - t < seconds, what or "等超时"
        pump(0.1)


def _texts(root):
    """窗口里看得见的每段字：[(类名, 文字)]。输入框里用户填的、列表里的零件数据不算。"""
    from PySide import QtWidgets as W

    out = []
    for w in [root, *root.findChildren(W.QWidget)]:
        for f in ("windowTitle", "text", "title", "toolTip", "placeholderText", "currentText"):
            if f == "text" and isinstance(w, (W.QLineEdit, W.QSpinBox, W.QDoubleSpinBox)):
                continue
            g = getattr(w, f, None)
            if callable(g):
                try:
                    s = g()
                except TypeError:
                    continue
                if isinstance(s, str) and s:
                    out.append((type(w).__name__ + "." + f, s))
        if isinstance(w, W.QTableWidget):
            out += [("header", w.horizontalHeaderItem(i).text()) for i in range(w.columnCount()) if w.horizontalHeaderItem(i)]
            out += [("cell", w.item(r, c).text()) for r in range(w.rowCount()) for c in range(w.columnCount()) if w.item(r, c)]
        if isinstance(w, W.QTabWidget):
            out += [("tab", w.tabText(i)) for i in range(w.count())]
    return out


PANELS = [
    ("selection_panel", "SelectionPanel"), ("browser", "LibraryBrowser"), ("check_panel", "CheckPanel"), ("bom_panel", "BomPanel"),
    ("joint_panel", "JointPanel"), ("mbd_panel", "MbdPanel"),
]


def _open_all():
    """AI 工作台的窗口：{名字: 窗口}"""
    _fap()
    import importlib

    from freecad_addon.gui.host import get_host
    from kb.library import JsonLibrary

    host = get_host()
    lib = JsonLibrary(os.path.join(FAP, "data", "library"))
    out = {}
    for m, c in PANELS:
        out[c] = getattr(importlib.import_module("freecad_addon.gui." + m), c)(None, host=host)
    from freecad_addon.gui.ai_design_panel import AiDesignPanel
    from freecad_addon.gui.import_dialog import ImportDialog, NewPartDialog
    from freecad_addon.gui.robot_design_panel import RobotDesignPanel

    a, r = AiDesignPanel(lib), RobotDesignPanel(lib)
    out["AiDesignPanel"], out["RobotDesignPanel"] = a, r
    out["ImportDialog"] = ImportDialog(host.library(), "reducer.harmonic-drive-llc.csf-25-100-2uh")
    out["NewPartDialog"] = NewPartDialog(host.library())
    return out


def _widget(x):
    from PySide import QtWidgets as W

    return x if isinstance(x, W.QWidget) else next(getattr(x, n) for n in ("form", "widget", "win") if isinstance(getattr(x, n, None), W.QWidget))


def test_no_chinese_left_in_the_ai_windows():
    from wenquest import i18n

    if i18n.lang() != "en":
        pytest.skip("英文界面才查")
    bad = {}
    for name, x in _open_all().items():
        w = _widget(x)
        left = sorted({t for _k, t in _texts(w) if CJK.search(t)})
        if left:
            bad[name] = left
        w.close()
    for k, v in bad.items():
        print("T8LEFT", k, v, flush=True)
    assert not bad, {k: v[:8] for k, v in bad.items()}


DOCKS = {"FAP_Selection": "FapSelectionPanel", "FAP_Browser": "FapLibraryBrowser", "FAP_Checks": "FapCheckPanel", "FAP_Bom": "FapBomPanel",
         "FAP_Joints": "FapJointPanel", "FAP_AiDesign": "FapAiDesignPanel", "FAP_RobotDesign": "FapRobotDesignPanel"}


def _switch(name):
    """和“编辑 → 偏好设置 → 语言”做的一样：写参数、换语言。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    from fcutil import pump

    App.ParamGet("User parameter:BaseApp/Preferences/General").SetString("Language", name)
    Gui.setLocale(name)
    pump(2.0)


def _wins():
    import FreeCADGui as Gui
    from PySide import QtWidgets as W

    mw = Gui.getMainWindow()
    return {n: [w for w in mw.findChildren(W.QWidget, n) if w.isVisible()] for n in DOCKS.values()}


def _ribbon_texts():
    from PySide import QtWidgets as W
    from wenquest import ribbon

    r = ribbon.ribbon()
    out = [r.tabs.tabText(i) for i in range(r.tabs.count())]
    for p in r.pages.values():                      # 只看现在这一套页（换下来的旧页等着被 Qt 回收）
        for b in p.findChildren(W.QToolButton):
            out += [b.text(), b.toolTip()]
    return sorted({re.sub("<[^>]+>", "|", t) for t in out if t})


def test_language_switches_without_restart():
    """T8：不重启，中 → 英 → 中：命令区每一页和已经打开的 AI 窗口都跟着换；填好的内容还在。"""
    import FreeCAD as App
    import FreeCADGui as Gui
    from fcutil import new_doc, pump
    from PySide import QtWidgets as W
    from wenquest import i18n

    start = App.ParamGet("User parameter:BaseApp/Preferences/General").GetString("Language")
    _fap()
    if "FAP_Selection" not in Gui.listCommands():
        from freecad_addon.gui import workbench

        if "AiPartsWorkbench" not in Gui.listWorkbenches():
            workbench.register()
        Gui.activateWorkbench("AiPartsWorkbench")
        pump(1.0)
        Gui.activateWorkbench("WenQuestWorkbench")
        pump(0.5)
    doc = new_doc("Lang")
    try:
        _switch("Chinese (Simplified)")
        assert i18n.lang() == "zh"
        for c in DOCKS:
            Gui.runCommand(c)
            pump(0.5)
        have = {n for n, w in _wins().items() if w}
        assert have == set(DOCKS.values()), have
        sel = _wins()["FapSelectionPanel"][0]
        next(iter(sel.findChildren(W.QLineEdit))).setText("30")
        for lang, bad in (("English", lambda t: CJK.search(t)), ("Chinese (Simplified)", None)):
            _switch(lang)
            left = {}
            for n, ws in _wins().items():
                assert ws, n + " 切换后不见了"
                ts = {t for _k, t in _texts(ws[0])}
                if bad:
                    left[n] = sorted(t for t in ts if bad(t))
                else:
                    assert sum(1 for t in ts if CJK.search(t)) > 3, (n, sorted(ts)[:10])
            if bad:
                left["ribbon"] = [t for t in _ribbon_texts() if bad(t)]
                for k, v in left.items():
                    if v:
                        print("T8SWITCH", k, v[:12], len(v), flush=True)
                assert not any(left.values()), {k: v[:5] for k, v in left.items() if v}
            assert "30" in [e.text() for e in _wins()["FapSelectionPanel"][0].findChildren(W.QLineEdit)], "填的内容丢了"
    finally:
        _switch(start or "English")
        for ws in _wins().values():
            for w in ws:
                w.close()
        App.closeDocument(doc.Name)


def _english_only(w):
    """英文界面里，操作过程中冒出来的提示也不许有中文（零件自己的中文名除外）。"""
    from wenquest import i18n

    if i18n.lang() == "en":
        left = [t for _k, t in _texts(w) if CJK.search(t)]
        assert not left, left[:5]


def _lib():
    _fap()
    from kb.library import JsonLibrary

    return JsonLibrary(os.path.join(FAP, "data", "library"))


def test_parts_snap_together_by_ports_and_are_judged_on_the_spot():
    """T2：零件库放电机、减速器，3D 里选两个接口标记点“连接”，校验窗口当场给结论；轴径对不上的当场不通过、写明两个数；换上建议的零件就过。"""
    import FreeCAD as App
    import FreeCADGui as Gui

    lib = _lib()
    from freecad_addon.gui.browser import LibraryBrowser
    from freecad_addon.gui.check_panel import CheckPanel, PortConnector
    from freecad_addon.gui.host import ToolsHost

    host = ToolsHost(lambda: lib, note="test")
    dock, panel, conn = LibraryBrowser(host=host), CheckPanel(host=host), PortConnector(host)
    try:
        def put(cid):
            c = lib.get(cid)
            dock.select_node(c["category"])
            dock.text.setText(c["model"].split("（")[0])
            rows = [r.id for r in dock._rows]
            dock.table.selectRow(rows.index(cid))
            n = len(dock.instances)
            name = dock.place_selected()
            _until(lambda: len(dock.instances) > n and dock.place_button.isEnabled(), what=dock.status.text())
            return name

        def join(a, b):
            doc = App.getDocument("FapLayout")
            Gui.Selection.clearSelection()
            for r in (a, b):
                Gui.Selection.addSelection(doc.getObject(r.replace(".", "__")))
            n = len(host.layout["connections"])
            conn.last = ""
            assert conn.connect_selected() is True
            _until(lambda: conn.last)
            assert len(host.layout["connections"]) == n + 1, conn.last
            _until(lambda: len(panel.layout_state["connections"]) == n + 1)
            return {c["check"]: c for c in panel.result["checks"]}

        yas, hd = "servo_motor.yaskawa-electric-corporation.", "reducer.harmonic-drive-llc."
        m = put(yas + "sgm7j-04a-6")                      # 轴 Ø14
        r = put(hd + "csf-17-100-2uh")                    # 孔比它小
        join(m + ".mount_flange", r + ".motor_flange")
        c = join(m + ".shaft", r + ".input_bore")
        print("T2BAD", c["C2"]["status"], c["C2"]["message"], flush=True)
        assert panel.result["overall"] == "fail" and c["C2"]["status"] == "fail"
        assert len(set(re.findall(r"[0-9]+(?:\.[0-9]+)?", c["C2"]["message"]))) >= 2, c["C2"]["message"]   # 两个直径都写出来
        mark = Gui.getDocument("FapLayout").getObject(m + "__shaft").ShapeColor
        assert mark[0] > 0.7 and mark[1] < 0.4, mark                                                       # 接口标记变红
        _english_only(panel)
        assert not CJK.search(panel.report.toPlainText()) or __import__("wenquest.i18n", fromlist=["x"]).lang() == "zh", panel.report.toPlainText()
        _shot(panel, "t2_fail")
        sb = panel.swap
        sb.instance.setCurrentText(r)                      # 电机不动，换减速器
        assert sb.find()
        _until(lambda: not sb.busy)
        assert sb.suggestions, sb.status.text()
        new = sb.suggestions[0]["component_id"]
        assert sb.swap_selected()
        _until(lambda: not sb.busy and any(i["component"] == new for i in panel.layout_state["instances"])
               and len(panel.layout_state["connections"]) == 2)
        c = {x["check"]: x for x in panel.recheck()["checks"]}
        print("T2OK", c["C2"]["status"], c["C2"]["message"], new, flush=True)
        assert c["C2"]["status"] == "pass"
        _shot(panel, "t2_pass")
    finally:
        panel.close()
        dock.close()
        host.tools.close()
        if "FapLayout" in App.listDocuments():
            App.closeDocument("FapLayout")


ROBOTS = [("tpl_b_arm_ur5e", None), ("tpl_b_hum_g1", None), ("tpl_b_leg_go1", None)]


@pytest.mark.parametrize("tid", [t for t, _ in ROBOTS])
def test_open_source_robot_opens_and_a_swapped_joint_is_judged(tid):
    """T3：121 台整机模板在列；机械臂、人形、四足各开一台（按固定提交下载），拖关节真的动；换一个关节模组，当场出结论，写明需要多少、有多少。"""
    pytest.importorskip("mujoco")
    import FreeCAD as App
    from fcutil import new_doc, pump

    lib = _lib()
    from freecad_addon.fc import template_doc
    from freecad_addon.gui.browser import LibraryBrowser
    from freecad_addon.gui.host import ToolsHost
    from freecad_addon.gui.joint_panel import JointPanel
    from freecad_addon.gui.template_swap import SwapDialog
    from kb import templates

    ts = templates.templates()
    assert len(ts) == 121
    host = ToolsHost(lambda: lib, note="test")
    dock, joints = LibraryBrowser(host=host), JointPanel(host=host)
    doc = new_doc("Tpl")
    try:
        t = next(x for x in ts if x["id"] == tid)
        assert dock.place_template(t, confirm=False)
        _until(lambda: dock.place_button.isEnabled(), 600, dock.status.text())
        key, model = joints.current_template()
        assert model is not None, dock.status.text()
        d = App.getDocument(key[0])
        names = sorted(joints.tpl_swap_buttons)
        assert names
        pick = next((n for n in names if "knee" in n or "elbow" in n), names[0])
        was = {n: App.Placement(o.Placement) for n, o in template_doc.links(d, key[1]).items()}
        row = joints.tpl_rows[pick]
        joints.set_template_joint(pick, row.spin.value() + (10 if row.spin.value() + 10 <= row.spin.maximum() else -10))
        pump(0.5)
        moved = [n for n, o in template_doc.links(d, key[1]).items() if not o.Placement.isSame(was[n], 1e-6)]
        assert moved and len(moved) < len(was), moved
        dlg = SwapDialog(model, pick, lib.all())
        verdicts = [dlg.table.item(i, 3).text() for i in range(dlg.table.rowCount())]
        assert len(verdicts) >= 30 and len(set(verdicts)) >= 1
        dlg.deleteLater()
        r = joints.swap_joint(pick, "smart_actuator.robotis.xm540-w270")
        s1 = next(c for c in r["checks"] if c["check"] == "S1")
        print("T3", tid, len(joints.tpl_rows), pick, len(moved), r["overall"], s1["message"], "|", r["note"], flush=True)
        if tid == "tpl_b_arm_ur5e":                       # 固定底座：重力力矩算得出，写明需要多少、有多少
            assert r["overall"] == "fail" and len(re.findall(r"[0-9.]+ N·m", s1["message"])) == 2, s1
        else:                                             # 人形、四足是浮动底座：力矩要看哪几条腿着地，不估，写明原因
            assert r["overall"] == "unknown" and "浮动底座" in r["note"], r["note"]
        assert joints.tpl_verdicts[pick].text()
        _shot(joints, "t3_" + tid)
        joints.unswap_joint(pick)
    finally:
        for x in (dock, joints):
            x.close()
            x.deleteLater()
        App.closeDocument(doc.Name)


def _wait_panel(p, seconds=1200):
    _until(lambda: p.go.isEnabled(), seconds, p.progress.text())


@pytest.mark.parametrize("kind", [0, 1])
def test_ai_designs_a_part_from_words(kind):
    """T5：载入示例（录好的 AI 应答，不联网）→ 开始设计 → 每一轮的校核、三维、工程图、BOM 都有，图上尺寸和设计一致。"""
    import FreeCAD as App
    from fcutil import new_doc

    lib = _lib()
    from freecad_addon.gui.ai_design_panel import AiDesignPanel

    doc = new_doc("AiPart")
    p = AiDesignPanel(lib)
    try:
        p.kind.setCurrentIndex(kind)
        p.load_example()
        p.start()
        _wait_panel(p)
        assert p.out and p.out["result"]["status"].startswith("pass"), p.progress.text()
        assert p.placed and p.placed["dimension_checks"], p.model_info.text()
        assert all(abs(c["design"] - c["drawing"]) <= 0.01 for c in p.placed["dimension_checks"])
        _english_only(p.progress)
        _english_only(p.model_info)
        print("T5", kind, p.out["result"]["status"], len(p.out["result"]["rounds"]), len(p.placed["dimension_checks"]), flush=True)
        _shot(p.form, "t5_part%d" % kind)
    finally:
        p.form.close()
        App.closeDocument(doc.Name)


def test_ai_design_stops_when_it_cannot_be_done(monkeypatch):
    """T5：把轴承寿命要求改成做不到的 1 亿小时：不许硬出——不生成模型、不出图，说明卡在哪一项、差多少。"""
    import copy

    import FreeCAD as App
    from fcutil import new_doc

    lib = _lib()
    from freecad_addon.core import ai_design as C
    from freecad_addon.gui.ai_design_panel import AiDesignPanel

    good, client = C.example_text(C.PART_TYPES[0]), C.example_client(C.PART_TYPES[0])
    bad = good.replace("20000 h", "100000000 h")
    assert bad != good

    class Stubborn:
        """AI 每一轮都给录好的最后那个方案（真实 AI 也只能在库里的轴承里挑）。"""

        model = client.model

        def __init__(self):
            self.n = 0

        def complete(self, req):
            from assist import design as D

            self.n += 1
            if self.n == 1:
                r = copy.deepcopy(client.complete(D.conditions_request(good, model=self.model)))
                import json

                r["tool_input"] = json.loads(json.dumps(r["tool_input"], ensure_ascii=False).replace("20000", "100000000"))
                return r
            with open(os.path.join(FAP, "examples", "ai-design", "ls-upper-shaft", "out", "result.json"), encoding="utf-8") as f:
                import json

                rounds = json.load(f)["rounds"]
            return {"id": "sim", "tool_input": copy.deepcopy(rounds[min(self.n - 2, len(rounds) - 1)]["proposal"]), "simulated": True}

    monkeypatch.setattr(C, "example_text", lambda kind=None: bad)
    monkeypatch.setattr(C, "example_client", lambda kind=None: Stubborn())
    doc = new_doc("AiBad")
    p = AiDesignPanel(lib)
    try:
        p.load_example()
        p.start()
        _wait_panel(p)
        res = p.out["result"]
        fails = [i for i in res["rounds"][-1]["items"] if i["status"] == "fail"]
        print("T5STOP", res["status"], len(res["rounds"]), [(i["item"], i.get("value"), i.get("limit")) for i in fails][:3], flush=True)
        assert res["status"] == "stuck" and fails
        assert p.out["model"] is None and not p.placed and not p.ok.isEnabled()
        assert not [o for o in doc.Objects if o.TypeId.startswith(("Part::", "TechDraw::"))]
        text = p.views["rounds"].toPlainText()
        assert re.search("1 ?0{8}|1e\\+?08|100,000,000", text), text[-1500:]
        _shot(p.form, "t5_stop")
    finally:
        p.form.close()
        App.closeDocument(doc.Name)


def _datasheet(folder, lib, rid):
    """一份规格书（Excel 选型表）和 AI 读它的模拟应答。"""
    import copy

    from ingest.synthetic import datasheets, row_label
    from openpyxl import Workbook

    a = copy.deepcopy(next(s for s in datasheets(0, ["reducer"]) if s.answer["layout"] == "two_col").answer)
    a["component"]["model"] = lib.get(rid)["model"]
    wb = Workbook()
    wb.remove(wb.active)
    for page in sorted({e["page"] for e in a["fields"]}):
        ws = wb.create_sheet("P%d" % page)
        ws.append(["Harmonic Drive " + a["component"]["model"]])
        for e in a["fields"]:
            if e["page"] == page:
                ws.append([row_label(e, a["lang"], a["layout"]), e["text"]])
    path = os.path.join(str(folder), "selection.xlsx")
    wb.save(path)
    return path, a


def test_company_library_from_a_datasheet(tmp_path):
    """T9：规格书 → AI 抽取 → 代码逐个对原文 → 人确认 → 入企业库：每个数有出处和页码；AI 读错的数被拦下，进不了库。"""
    pytest.importorskip("openpyxl")
    base = _lib()
    from freecad_addon.gui.import_dialog import ImportDialog
    from ingest.llm_simulate import SimulatedClient, proposals_from_answer, simulated_response
    from kb.enterprise import EnterpriseLibrary
    from kb.library import LayeredLibrary

    rid = "reducer.harmonic-drive-llc.csf-25-100-2uh"
    path, a = _datasheet(tmp_path, base, rid)
    props = proposals_from_answer(a)
    wrong = next(p for p in props if p["target"] == "params/rated_torque_nm")
    wrong["value"] = wrong["value"] * 2 + 1                                    # AI 把额定扭矩读错
    ent = EnterpriseLibrary(tmp_path / "ent", create=True)
    lib = LayeredLibrary(ent, base)
    dlg = ImportDialog(lib, rid, lambda: SimulatedClient(simulated_response(a, props)))
    try:
        dlg.file.setText(path)
        dlg.actor.setText("Zhang")
        assert dlg.extract()
        _until(lambda: not dlg.busy)
        shown = {r.target for r in dlg.rows}
        assert "params/rated_torque_nm" not in shown and re.search("[1-9]", dlg.note.text()), dlg.note.text()
        assert "params/rated_torque_nm" in {r.get("target") for r in dlg.extraction["rejected"]}
        _english_only(dlg)
        _shot(dlg, "t9_import")
        assert dlg.save(), dlg.status.text()
        comp = lib.get(rid)
        assert lib.origin(rid) == "enterprise" and dlg.written
        assert comp["params"]["rated_torque_nm"] == base.get(rid)["params"]["rated_torque_nm"]
        n = 0
        for tgt in dlg.written:
            if tgt.startswith("params/"):
                src = comp["params"][tgt.split("/")[1]]["source"]
                assert src["doc"].startswith("src-ent-") and src["page"] >= 1 and "Zhang" in src["note"], src
                n += 1
        print("T9", len(shown), len(dlg.written), n, dlg.note.text(), flush=True)
        assert n >= 1
    finally:
        dlg.close()


def test_ai_designs_a_whole_robot_from_words():
    """T5：整机——教学桌面机械臂示例（录好的 AI 应答和有限元结果）→ 构型、选件、装配、仿真、校核、报告、三维和 BOM。"""
    import FreeCAD as App

    lib = _lib()
    from freecad_addon.gui.robot_design_panel import RobotDesignPanel

    before = set(App.listDocuments())
    p = RobotDesignPanel(lib)
    try:
        p.load_example()
        p.start()
        _wait_panel(p, 2400)
        steps = [(s["step"], s["status"]) for s in p.out["steps"]] if p.out else None
        print("T5ROBOT", p.out and p.out["status"], steps, len((p.placed or {}).get("objects", {})), flush=True)
        assert p.out and p.out["status"] in ("pass", "unknown") and not p.out.get("stopped_at"), p.progress.text()
        assert p.placed and len(p.placed["objects"]) >= 10 and p.placed["bom_rows"] >= 5, p.model_info.text()
        _english_only(p.progress)
        _shot(p.form, "t5_robot")
    finally:
        p.form.close()
        for n in set(App.listDocuments()) - before:
            App.closeDocument(n)


def test_one_analysis_gives_two_reports_with_the_same_numbers(tmp_path):
    """T8：同一次多体计算出中文、英文各一份 Word 报告：表里的数一个不差，英文那份没有中文。摆的周期对公式。"""
    import math

    docx = pytest.importorskip("docx")
    _fap()
    from freecad_addon.core import mbd_study as S

    m, r, i = 1.0, 0.5, 1e-5
    model = {"format": "mbd-model/1", "name": "Pendulum", "gravity_mm_s2": [0, 0, -9810],
             "bodies": [{"id": "bob", "mass_kg": m, "cm_mm": [500, 0, 0], "inertia_kg_m2": {"ixx": i, "iyy": i, "izz": i}}],
             "joints": [{"id": "pivot", "type": "revolute", "body_i": "ground", "body_j": "bob", "point_mm": [0, 0, 0], "axis": [0, 1, 0]}],
             "analysis": {"type": "dynamic", "end_time_s": 2, "output_steps": 400}}
    data, _msgs = S.run(model)
    x = [p[0] for p in data["bodies"]["bob"]["cm_mm"]]
    t = data["times_s"]
    k = next(k for k in range(len(x) - 1) if x[k] > 0 >= x[k + 1])
    quarter = t[k] - x[k] * (t[k + 1] - t[k]) / (x[k + 1] - x[k])
    a, b = 1.0, math.sqrt(0.5)
    while abs(a - b) > 1e-15:
        a, b = (a + b) / 2, math.sqrt(a * b)
    want = math.sqrt((m * r * r + i) / (m * 9.81 * r)) * math.pi / (2 * a)
    assert abs(quarter / want - 1) < 1e-3, (quarter, want)
    out = {}
    for lang in ("zh", "en"):
        got = S.write_report(model, data, tmp_path / lang, lang=lang)
        d = docx.Document(str(tmp_path / lang / "report.docx"))
        cells = [c.text for tb in d.tables for row in tb.rows for c in row.cells]
        out[lang] = (cells + [p.text for p in d.paragraphs], [re.findall(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?", c) for c in cells])
        assert got
    assert out["zh"][1] == out["en"][1]
    left = [s for s in out["en"][0] if CJK.search(s)]
    print("T8REPORT", len(out["zh"][1]), sum(map(len, out["zh"][1])), round(quarter, 6), round(want, 6), left[:5], flush=True)
    assert not left, left[:8]
    assert sum(1 for s in out["zh"][0] if CJK.search(s)) > 20
