"""第 32 轮（细则-对标SW-32）：AI 设计法兰盘——可编辑三维、旋转剖视工程图、改尺寸后结论过期。

AI 应答用录好的（freecad-ai-parts tests/recordings/flange_design）；没有录制时用固定的一份方案，只测造型和出图。
"""
import json
import os
import sys

import pytest

try:
    import FreeCAD as App
except ImportError:                  # 纯 Python 测试那一步只收集、不跑（gui 标记）
    App = None

pytestmark = pytest.mark.gui

FAP = os.environ.get("WQ_FAP_DIR", "")
SHOTS = os.environ.get("WQ_UI_SHOTS", "")

COND = {"upstream": "reducer.harmonic-drive-llc.csf-25-100-2uh", "interface_friction": 0.15, "required_safety": 1.5, "material": "45-QT",
        "boss_height_mm": 3.0, "boss_max_diameter_mm": 62.0, "max_diameter_mm": 110.0,
        "bolts_a": {"size": "M8", "count": 8, "pcd_mm": 42.0, "property_class": "12.9", "tightening_torque_nm": 37.0, "friction": 0.12},
        "bolts_b": {"size": "M6", "property_class": "12.9", "tightening_torque_nm": 15.0, "friction": 0.12},
        "loads": [{"name": "急停", "alternating": False, "torque_nm": 284.0, "radial_force_n": 185.0, "radial_offset_mm": 60.0, "axial_force_n": 0.0}]}
PROP = dict(diameter_mm=86, thickness_mm=10, boss_diameter_mm=62, center_bore_mm=20, b_count=8, b_pcd_mm=74, b_offset_deg=22.5, reason="")


@pytest.fixture
def fap():
    if not FAP or not os.path.isfile(os.path.join(FAP, "assist", "flange_design.py")):
        pytest.skip("要 freecad-ai-parts（带法兰盘设计）")
    if FAP not in sys.path:
        sys.path.insert(0, FAP)
    from assist import flange_design, flange_model
    from freecad_addon.fc import ai_part_doc

    return flange_design, flange_model, ai_part_doc


@pytest.fixture
def doc():
    d = App.newDocument("r32")
    yield d
    App.closeDocument(d.Name)


def _run(fap, tmp_path, status="pass"):
    F, M, _D = fap
    rep = F.evaluate(PROP, COND)
    assert rep["overall"] == "pass", F.L.feedback(rep)
    res = {"part_type": "flange", "status": status, "chosen_round": 1, "conditions": COND, "rounds": [{**rep, "proposal": PROP}]}
    pytest.importorskip("gmsh")
    return {"result": res, "model": M.generate(res, tmp_path, None), "out_dir": str(tmp_path), "kind": "法兰盘"}


def test_flange_is_editable_and_its_verdict_expires(fap, doc, tmp_path):
    _F, _M, D = fap
    out = _run(fap, tmp_path)
    body = D.build_body(doc, out["result"]["rounds"][0]["geometry"], "Flange")
    assert abs(body.Shape.Volume - out["model"]["volume_mm3"]) < 5
    D.track(body, "pass")
    disc = next(o for o in body.Group if o.TypeId == "PartDesign::Pad")
    disc.Length = 12
    doc.recompute()
    assert not [o.Label for o in body.Group if "Invalid" in o.State]
    assert body.AiDesignState == "pass|stale" and body.Label != "Flange"
    disc.Length = 10
    doc.recompute()
    assert body.AiDesignState == "pass" and body.Label == "Flange"


def test_flange_drawing_reads_back_and_has_no_overlaps(fap, doc, tmp_path):
    from wenquest import arrange

    _F, _M, D = fap
    out = _run(fap, tmp_path)
    placed = D.place(doc, out, name="J2 连接法兰" if App.ParamGet("User parameter:BaseApp/Preferences/General").GetString("Language").startswith("Chinese")
                     else "J2 flange", drawing_no="AI-FLANGE-1")
    got = {c["what"]: c["drawing"] for c in placed["dimension_checks"]}
    assert sorted(round(v, 3) for v in got.values()) == [3, 5, 9, 13, 20, 42, 62, 74, 86], got
    assert placed["todo"] and placed["marks"]
    bad = arrange.overlaps(placed["page"])
    if SHOTS:
        import TechDrawGui
        from fcutil import pump


        os.makedirs(SHOTS, exist_ok=True)
        placed["page"].ViewObject.show()                       # 图纸窗口打开过，导出的 PDF 才带图框
        pump(1.5)
        TechDrawGui.exportPageAsPdf(placed["page"], os.path.join(SHOTS, "r32_flange.pdf"))
    assert not bad, bad


@pytest.mark.skipif(not os.path.isfile(os.path.join(FAP, "tests", "recordings", "flange_design", "fea.json")), reason="没有法兰盘的录制")
def test_flange_from_requirement_to_drawing_in_the_panel(fap, tmp_path):
    """面板上：选“法兰盘” → 载入示例 → 开始设计（回放录制）→ 三维、工程图、BOM 放进文档，依据和请人补的列出来。"""
    import re

    from fcutil import new_doc, pump
    from freecad_addon.gui.ai_design_panel import AiDesignPanel
    from kb.library import JsonLibrary
    from wenquest import arrange, i18n

    doc = new_doc("AiFlange")
    p = AiDesignPanel(JsonLibrary(os.path.join(FAP, "data", "library")), None, client_factory=lambda: None)
    p.kind.setCurrentIndex(2)
    p.load_example()
    p.start()
    for _ in range(600):
        pump(0.2)
        if p.go.isEnabled():
            break
    assert p.out and p.out["result"]["status"] == "pass", (p.progress.text(), p.model_info.text())
    assert p.placed, p.model_info.text()
    pl = p.placed
    assert pl["part"].TypeId == "PartDesign::Body" and pl["part"].AiDesignState == "pass"
    assert len(pl["dimension_checks"]) >= 8 and pl["todo"] and pl["marks"]
    assert arrange.overlaps(pl["page"]) == []
    note = "\n".join(next(o for o in pl["page"].Views if o.Name.startswith("TechReq")).Text)
    if i18n.lang() == "en":
        assert not re.search("[\u4e00-\u9fff]", note + p.views["questions"].toPlainText().split("\n", 2)[0] + "".join(pl["part"].Group[i].Label for i in range(3))), note
    print("FLANGE", len(p.out["result"]["rounds"]), p.out["result"]["chosen_round"], p.model_info.text(), note, flush=True)
    if SHOTS:
        import FreeCADGui as Gui
        import TechDrawGui

        os.makedirs(SHOTS, exist_ok=True)
        pl["page"].ViewObject.show()
        pump(1.5)
        TechDrawGui.exportPageAsPdf(pl["page"], os.path.join(SHOTS, "r32_flange_panel.pdf"))
        p.form.resize(620, 860)
        p.form.show()
        p.tabs.setCurrentIndex(1)
        pump(0.5)
        p.form.grab().save(os.path.join(SHOTS, "r32_flange_panel.png"))
        p.form.close()
        view = Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")[0]
        view.viewIsometric()
        view.fitAll()
        pump(0.5)
        view.saveImage(os.path.join(SHOTS, "r32_flange_3d.png"), 1400, 1000, "White")
    App.closeDocument(doc.Name)
