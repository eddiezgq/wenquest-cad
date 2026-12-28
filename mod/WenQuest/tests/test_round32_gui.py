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
    name = d.Name
    yield d
    if name in App.listDocuments():
        App.closeDocument(name)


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


def _note_inside(page):
    """技术要求在屏幕上真正占的大小（不是估的）：整块在图框里面，不压标题栏。"""
    from fcutil import pump
    from PySide import QtGui
    from wenquest import arrange, gbsheets, techreq

    page.ViewObject.show()
    pump(1.5)
    note = techreq.find(page)
    g = gbsheets.geometry_of(page)
    bottom = g["height"] - g["frame"][1] - g["frame"][3]
    real = [(i.boundingRect().height() / 10.0, i.boundingRect().width() / 10.0) for w in QtGui.QApplication.allWidgets() if isinstance(w, QtGui.QGraphicsView) and w.scene()
            for i in w.scene().items() if isinstance(i, QtGui.QGraphicsTextItem) and note.Text[0] in i.toPlainText()]
    assert real, "没找到技术要求的文字"
    h, w = max(real)
    x, y = float(note.X), float(note.Y)
    print("NOTE", x, y, (h, w), techreq.height(note.Text), techreq.width(note.Text), flush=True)
    assert y - h / 2 > bottom + 2, (y, h, bottom)
    left, top = g["titleblock"][0], bottom + g["titleblock"][3]
    assert x + w / 2 < left + 1 or y - h / 2 > top, (x, w, left)
    assert x - w / 2 > g["frame"][0], (x, w)
    box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)             # 不压任何视图
    hit = [v.Label for v in page.Views if v.isDerivedFrom("TechDraw::DrawViewPart") and arrange._hit(box, arrange._view_box(v))]
    assert not hit, hit
    assert abs(techreq.height(note.Text) - h) < 0.15 * h and abs(techreq.width(note.Text) - w) < 0.15 * w, (h, w)


def _panel(index, shot, least):
    """面板上：选零件类型 → 载入示例 → 开始设计（回放录制）→ 三维、工程图、BOM 放进文档，依据和请人补的列出来。"""
    import re

    from fcutil import new_doc, pump
    from freecad_addon.gui.ai_design_panel import AiDesignPanel
    from kb.library import JsonLibrary
    from wenquest import arrange, i18n

    doc = new_doc("AiPart")
    p = AiDesignPanel(JsonLibrary(os.path.join(FAP, "data", "library")), None, client_factory=lambda: None)
    p.kind.setCurrentIndex(index)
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
    assert len(pl["dimension_checks"]) >= least and pl["todo"] and pl["marks"]
    for page in pl.get("pages") or [pl["page"]]:
        assert arrange.overlaps(page) == []
        _note_inside(page)
    note = "\n".join(next(o for o in pl["page"].Views if o.Name.startswith("TechReq")).Text)
    if i18n.lang() == "en":
        assert not re.search("[\u4e00-\u9fff]", note + p.views["questions"].toPlainText().split("\n", 2)[0] + "".join(pl["part"].Group[i].Label for i in range(3))), note
    print("AIPART", shot, len(p.out["result"]["rounds"]), p.out["result"]["chosen_round"], p.model_info.text(), note, flush=True)
    if SHOTS:
        import FreeCADGui as Gui
        import TechDrawGui

        os.makedirs(SHOTS, exist_ok=True)
        pl["page"].ViewObject.show()
        pump(1.5)
        TechDrawGui.exportPageAsPdf(pl["page"], os.path.join(SHOTS, shot + ".pdf"))
        p.form.resize(620, 860)
        p.form.show()
        p.tabs.setCurrentIndex(1)
        pump(0.5)
        p.form.grab().save(os.path.join(SHOTS, shot + ".png"))
        p.form.close()
        view = Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")[0]
        view.viewIsometric()
        if index == 4:                                       # 轴承座从装轴承的一面看
            pump(0.5)
            view.setCameraOrientation(App.Rotation(App.Vector(0, 0, 1), -90).multiply(view.getCameraOrientation()))
        view.fitAll()
        pump(0.5)
        view.saveImage(os.path.join(SHOTS, shot.replace("_panel", "_3d") + ".png"), 1400, 1000, "White")
    App.closeDocument(doc.Name)


@pytest.mark.skipif(not os.path.isfile(os.path.join(FAP, "tests", "recordings", "flange_design", "fea.json")), reason="没有法兰盘的录制")
def test_flange_from_requirement_to_drawing_in_the_panel(fap, tmp_path):
    _panel(2, "r32_flange_panel", 8)


# ---------------------------------------------------------------- 第 2 步 电机安装支架
BRACKET_COND = {
    "motor": {"square_mm": 80.0, "pilot_mm": 70.0, "mass_kg": 2.2, "body_length_mm": 97.0, "size": "M6", "count": 4, "pcd_mm": 90.0, "hole_d_mm": 7.0, "offset_deg": 45.0},
    "axis_height_mm": 80.0, "interface_friction": 0.15, "required_safety": 1.5, "material": "6061-T6",
    "loads": [{"name": "急加速", "alternating": False, "belt_force_n": 700.0, "direction": "down", "offset_mm": 25.0, "torque_nm": 8.36}],
    "bolts_motor": {"property_class": "8.8", "tightening_torque_nm": 9.0, "friction": 0.12, "size": "M6"},
    "bolts_base": {"property_class": "8.8", "tightening_torque_nm": 22.0, "friction": 0.12, "size": "M8"}}
RIBBED = dict(length_mm=90, width_mm=98, base_thickness_mm=8, plate_thickness_mm=8, rib_thickness_mm=5, hole_x1_mm=22, hole_x2_mm=80, hole_pitch_y_mm=60)
PLAIN = dict(length_mm=80, width_mm=86, base_thickness_mm=12, plate_thickness_mm=13, rib_thickness_mm=0, hole_x1_mm=27, hole_x2_mm=70, hole_pitch_y_mm=66)


@pytest.fixture
def bracket(fap):
    from assist import bracket_design, bracket_model
    from freecad_addon.fc import ai_bracket_doc

    pytest.importorskip("gmsh")
    return bracket_design, bracket_model, ai_bracket_doc


def _bracket_run(bracket, prop, out):
    D, M, _B = bracket
    rep = D.evaluate(prop, BRACKET_COND)
    assert rep["overall"] == "pass", D.L.feedback(rep)
    res = {"part_type": "bracket", "status": "pass", "chosen_round": 1, "conditions": BRACKET_COND, "rounds": [{**rep, "proposal": prop}]}
    return {"result": res, "model": M.generate(res, out), "out_dir": str(out), "kind": "电机安装支架"}


@pytest.mark.parametrize("prop", [RIBBED, PLAIN], ids=["ribs", "plain"])
def test_bracket_follows_its_size_table(fap, bracket, doc, tmp_path, prop):
    """尺寸表里改一格，零件整个跟着变（筋、孔、圆角都在），结论标过期；改回来就恢复。"""
    D, _M, Bd = bracket
    out = _bracket_run(bracket, prop, tmp_path)
    body = Bd.build_body(doc, out["result"]["rounds"][0]["geometry"], "Bracket")
    assert abs(body.Shape.Volume - out["model"]["volume_mm3"]) < 5
    fap[2].track(body, "pass")
    sheet = doc.getObject("AiPartSizes")
    cell = sheet.getCellFromAlias("Width")
    sheet.set(cell, str(prop["width_mm"] + 10))
    doc.recompute()
    assert not [(o.Label, o.getStatusString()) for o in body.Group if "Invalid" in o.State]
    g2 = D.geometry(dict(prop, width_mm=prop["width_mm"] + 10), BRACKET_COND)
    lo, gain = D.volume_mm3(g2), D.fillet_gain_mm3(g2)[0]
    assert lo - 5 <= body.Shape.Volume <= lo + gain + 5 and abs(body.Shape.BoundBox.YLength - prop["width_mm"] - 10) < 1e-6
    assert body.AiDesignState == "pass|stale"
    sheet.set(cell, str(prop["width_mm"]))
    doc.recompute()
    assert body.AiDesignState == "pass" and body.Label == "Bracket"
    f = str(tmp_path / "b.FCStd")                             # 存盘重开以后照样能改
    doc.saveAs(f)
    App.closeDocument(doc.Name)
    d2 = App.openDocument(f)
    try:
        d2.getObject("AiPartSizes").set(cell, str(prop["width_mm"] + 6))
        d2.getObject("AiPartSizes").set(d2.getObject("AiPartSizes").getCellFromAlias("PlateThk"), str(prop["plate_thickness_mm"] + 2))
        d2.recompute()
        b2 = d2.getObject("AiBracket")
        assert not [(o.Label, o.getStatusString()) for o in b2.Group if "Invalid" in o.State]
        g3 = D.geometry(dict(prop, width_mm=prop["width_mm"] + 6, plate_thickness_mm=prop["plate_thickness_mm"] + 2), BRACKET_COND)
        assert D.volume_mm3(g3) - 5 <= b2.Shape.Volume <= D.volume_mm3(g3) + D.fillet_gain_mm3(g3)[0] + 5
    finally:
        App.closeDocument(d2.Name)


def _complete(placed):
    """第 34 轮验收 6：“图纸检查”不缺项；通孔 H13、螺纹 6H 都写上了；依据写进“图上公差的依据”"""
    from wenquest import drawcheck

    page = placed["page"]
    assert drawcheck.check(page) == [], drawcheck.check(page)
    said = [d.FormatSpec for d in page.Views if d.TypeId == "TechDraw::DrawViewDimension" and d.Type == "Diameter"]
    assert all("H13" in x or "⌴" in x for x in said if "THRU" in x and "M" not in x), said
    assert all("-6H" in x for x in said if " M" in x), said
    assert any("0.03" in x for x in placed["marks"]), placed["marks"]


@pytest.mark.parametrize("prop", [RIBBED, PLAIN], ids=["ribs", "plain"])
def test_bracket_drawing_reads_back(fap, bracket, doc, tmp_path, prop, request):
    from wenquest import arrange

    out = _bracket_run(bracket, prop, tmp_path)
    placed = fap[2].place(doc, out, name="Motor bracket", drawing_no="AI-BRACKET-1")
    if SHOTS:
        import TechDrawGui
        from fcutil import pump

        placed["page"].ViewObject.show()
        pump(1.5)
        TechDrawGui.exportPageAsPdf(placed["page"], os.path.join(SHOTS, "r32_bracket_%s.pdf" % request.node.callspec.id))
    got = {c["what"]: c["drawing"] for c in placed["dimension_checks"]}
    assert len(got) == (14 if prop["rib_thickness_mm"] else 13), got
    assert placed["todo"] and placed["marks"]
    bad = arrange.overlaps(placed["page"])
    assert not bad, bad
    _complete(placed)
    assert any("垂直度" in x or "Perpendicularity" in x for x in placed["todo"]), placed["todo"]        # 立板多正没有依据：问人
    from wenquest import drawviews

    faces = drawviews.cut_faces(doc.getObject("FullSection"))      # L 形侧面的形心在面外，原来会被当成剖面打上剖面线
    assert faces and all(abs(f.CenterOfMass.y) < 1e-6 for f in faces), [f.BoundBox for f in faces]


@pytest.mark.skipif(not os.path.isfile(os.path.join(FAP, "tests", "recordings", "bracket_design", "fea.json")), reason="没有支架的录制")
def test_bracket_from_requirement_to_drawing_in_the_panel(fap, tmp_path):
    _panel(3, "r32_bracket_panel", 12)


# ---------------------------------------------------------------- 第 3 步 轴承座
HOUSING_COND = {
    "bearing": {"outer_d_mm": 32.0, "width_mm": 10.0, "cr_n": 7500.0, "c0_n": 3050.0, "shoulder_max_d_mm": 28.0, "fillet_max_mm": 0.6, "id": "bearing.nsk-ltd.6201", "model": "6201"},
    "outer_ring": "stationary", "axis_height_mm": 45.0, "speed_rpm": 5500.0, "life_h": 20000.0, "equivalent_load_n": 371.0, "interface_friction": 0.15, "required_safety": 2.0,
    "material": "HT200", "cover_screws": {"size": "M4", "count": 4},
    "bolts_base": {"size": "M6", "property_class": "8.8", "tightening_torque_nm": 9.0, "friction": 0.12},
    "loads": [{"name": "向上", "alternating": True, "radial_force_n": 555.0, "direction": "up", "axial_force_n": 0.0}]}
ONE_SCREW = dict(width_mm=90, length_mm=18, base_thickness_mm=9, barrel_diameter_mm=52, holes_per_side=1, hole_pitch_y_mm=72, hole_pitch_x_mm=0, rib_thickness_mm=0)
WITH_RIB = dict(width_mm=100, length_mm=38, base_thickness_mm=8, barrel_diameter_mm=52, holes_per_side=2, hole_pitch_y_mm=76, hole_pitch_x_mm=24, rib_thickness_mm=5)


@pytest.fixture
def housing(fap):
    pytest.importorskip("gmsh")
    housing_design = pytest.importorskip("assist.housing_design")
    from assist import housing_model
    from freecad_addon.fc import ai_housing_doc

    return housing_design, housing_model, ai_housing_doc


def _housing_run(housing, prop, out):
    D, M, _B = housing
    rep = D.evaluate(prop, HOUSING_COND)
    assert rep["overall"] == "pass", D.L.feedback(rep)
    res = {"part_type": "housing", "status": "pass", "chosen_round": 1, "conditions": HOUSING_COND, "rounds": [{**rep, "proposal": prop}]}
    return {"result": res, "model": M.generate(res, out), "out_dir": str(out), "kind": "轴承座"}


@pytest.mark.parametrize("prop", [ONE_SCREW, WITH_RIB], ids=["one", "rib"])
def test_housing_follows_its_size_table(fap, housing, doc, tmp_path, prop):
    """尺寸表里改底脚宽、孔筒外径、轴线高，零件整个跟着变；存盘重开以后照样能改。"""
    D, _M, Hd = housing
    out = _housing_run(housing, prop, tmp_path)
    body = Hd.build_body(doc, out["result"]["rounds"][0]["geometry"], "Housing")
    assert abs(body.Shape.Volume - out["model"]["volume_mm3"]) < 5
    fap[2].track(body, "pass")

    def change(d, b, cells, prop2, cond):
        t = d.getObject("AiPartSizes")
        for k, v in cells.items():
            t.set(t.getCellFromAlias(k), str(v))
        d.recompute()
        assert not [(o.Label, o.getStatusString()) for o in b.Group if "Invalid" in o.State]
        g = D.geometry({**prop, **prop2}, cond)
        lo, gain = D.volume_mm3(g), D.fillet_gain_mm3(g)[0]
        assert lo - 5 <= b.Shape.Volume <= lo + gain + 5, (lo, gain, b.Shape.Volume)
    change(doc, body, {"Width": prop["width_mm"] + 10}, {"width_mm": prop["width_mm"] + 10}, HOUSING_COND)
    assert body.AiDesignState == "pass|stale"
    change(doc, body, {"Width": prop["width_mm"]}, {}, HOUSING_COND)
    assert body.AiDesignState == "pass"
    f = str(tmp_path / "h.FCStd")
    doc.saveAs(f)
    App.closeDocument(doc.Name)
    d2 = App.openDocument(f)
    try:
        change(d2, d2.getObject("AiHousing"), {"AxisHeight": 50, "BaseThk": prop["base_thickness_mm"] + 2}, {"base_thickness_mm": prop["base_thickness_mm"] + 2},
               dict(HOUSING_COND, axis_height_mm=50.0))
    finally:
        App.closeDocument(d2.Name)


@pytest.mark.parametrize("prop", [ONE_SCREW, WITH_RIB], ids=["one", "rib"])
def test_housing_drawing_reads_back(fap, housing, doc, tmp_path, prop, request):
    from wenquest import arrange

    out = _housing_run(housing, prop, tmp_path)
    placed = fap[2].place(doc, out, name="Bearing housing", drawing_no="AI-HOUSING-1")
    if SHOTS:
        import TechDrawGui
        from fcutil import pump

        placed["page"].ViewObject.show()
        pump(1.5)
        TechDrawGui.exportPageAsPdf(placed["page"], os.path.join(SHOTS, "r32_housing_%s.pdf" % request.node.callspec.id))
    got = {c["what"]: c["drawing"] for c in placed["dimension_checks"]}
    assert len(got) == (15 if prop["rib_thickness_mm"] else 13), got
    assert placed["todo"] and placed["marks"]
    kinds = [json.loads(o.WQGeomTol)["data"][0] for o in placed["page"].Views if "WQGeomTol" in o.PropertiesList]
    assert sorted(kinds) == ["circular_runout", "cylindricity", "datum", "datum", "flatness", "position"], kinds      # 第 34 轮：底面平面度
    _complete(placed)
    bad = arrange.overlaps(placed["page"])
    assert not bad, bad


@pytest.mark.skipif(not os.path.isfile(os.path.join(FAP, "tests", "recordings", "housing_design", "fea.json")), reason="没有轴承座的录制")
def test_housing_from_requirement_to_drawing_in_the_panel(fap, tmp_path):
    _panel(4, "r32_housing_panel", 13)


# ---------------------------------------------------------------- 第 4 步 减速箱箱体
_M = lambda size, torque: {"size": size, "property_class": "8.8", "tightening_torque_nm": torque, "friction": 0.12}
GEARBOX_COND = {
    "center_distance_mm": 120.0, "face_width_mm": 30.0, "pressure_angle_deg": 20.0, "torque_nm": 50.0, "axis_height_mm": 135.0, "side_clearance_mm": 10.0,
    "tip_clearance_mm": 12.0, "bottom_clearance_mm": 25.0, "interface_friction": 0.15, "required_safety": 2.0, "alternating": True, "material": "HT200",
    "pinion": {"pitch_d_mm": 60.0, "tip_d_mm": 65.0}, "gear": {"pitch_d_mm": 180.0, "tip_d_mm": 185.0},
    "pinion_bearing": {"outer_d_mm": 68.0, "width_mm": 15.0, "model": "6008"}, "gear_bearing": {"outer_d_mm": 80.0, "width_mm": 16.0, "model": "6010"},
    "cover_screws": {"size": "M5", "count": 4}, "bolts_joint": _M("M8", 22.0), "bolts_base": _M("M10", 44.0)}
GEARBOX = dict(wall_mm=8, flange_thickness_mm=15, side_flange_mm=19.5, end_flange_mm=19.5, foot_thickness_mm=14, foot_end_mm=38, boss_wall_mm=12, rib_thickness_mm=8)


@pytest.fixture
def gearbox(fap):
    pytest.importorskip("gmsh")
    gearbox_design = pytest.importorskip("assist.gearbox_design")
    from assist import gearbox_model
    from freecad_addon.fc import ai_gearbox_doc

    return gearbox_design, gearbox_model, ai_gearbox_doc


def _gearbox_run(gearbox, out):
    D, M, _B = gearbox
    rep = D.evaluate(GEARBOX, GEARBOX_COND)
    assert rep["overall"] == "pass", D.L.feedback(rep)
    res = {"part_type": "gearbox", "status": "pass", "chosen_round": 1, "conditions": GEARBOX_COND, "rounds": [{**rep, "proposal": GEARBOX}]}
    model = M.generate(res, out)
    assert model["readback"] == "pass", model["problems"]
    return {"result": res, "model": model, "out_dir": str(out), "kind": "减速箱箱体"}


def test_gearbox_halves_share_one_size_table(fap, gearbox, doc, tmp_path):
    """箱座、箱盖用一张尺寸表：改中心距、壁厚，两件一起变；存盘重开以后照样能改。"""
    D, _M2, Gd = gearbox
    out = _gearbox_run(gearbox, tmp_path)
    g = out["result"]["rounds"][0]["geometry"]
    sizes = Gd.size_table(doc, g, "Gearbox")
    bodies = [Gd.build_part(doc, g, sizes, part, part) for part in ("base", "lid")]
    for b, row in zip(bodies, out["model"]["parts"]):
        assert abs(b.Shape.Volume - row["volume_mm3"]) < 2e-5 * row["volume_mm3"], (b.Name, b.Shape.Volume, row)
        fap[2].track(b, "pass")
    assert bodies[0].Shape.common(bodies[1].Shape).Volume < 1e-3          # 合在一起不重叠

    def change(d, cells, prop2, cond):
        t = d.getObject("AiPartSizes")
        for k, v in cells.items():
            t.set(t.getCellFromAlias(k), str(v))
        d.recompute()
        g2 = D.geometry({**GEARBOX, **prop2}, cond)
        gain = D.fillet_gain_mm3(g2)
        for i, name in enumerate(("AiGearBase", "AiGearLid")):
            b, want = d.getObject(name), D.volumes_mm3(g2)[i]
            assert not [(o.Label, o.getStatusString()) for o in b.Group if "Invalid" in o.State]
            assert want - 0.002 * want <= b.Shape.Volume <= want * 1.002 + 1.5 * gain[i], (name, want, gain[i], b.Shape.Volume)
    change(doc, {"FootThk": 15}, {"foot_thickness_mm": 15}, GEARBOX_COND)
    assert [b.AiDesignState for b in bodies] == ["pass|stale", "pass"]        # 底脚只在箱座上
    change(doc, {"FootThk": 14}, {}, GEARBOX_COND)
    assert bodies[0].AiDesignState == "pass"
    f = str(tmp_path / "g.FCStd")
    doc.saveAs(f)
    App.closeDocument(doc.Name)
    d2 = App.openDocument(f)
    try:
        change(d2, {"AxisHeight": 145}, {}, dict(GEARBOX_COND, axis_height_mm=145.0))
        assert all(d2.getObject(n).AiDesignState == "pass|stale" for n in ("AiGearBase", "AiGearLid"))
    finally:
        App.closeDocument(d2.Name)


def test_gearbox_drawings_read_back(fap, gearbox, doc, tmp_path):
    from wenquest import arrange

    out = _gearbox_run(gearbox, tmp_path)
    placed = fap[2].place(doc, out, name="Gearbox housing", drawing_no="AI-GEARBOX")
    if SHOTS:
        import TechDrawGui
        from fcutil import pump

        for i, page in enumerate(placed["pages"], 1):
            page.ViewObject.show()
            pump(1.5)
            TechDrawGui.exportPageAsPdf(page, os.path.join(SHOTS, "r32_gearbox_%d.pdf" % i))
    got = [c["what"] for c in placed["dimension_checks"]]
    assert len(got) >= 36, got
    assert placed["todo"] and placed["marks"] and len(placed["pages"]) == 2
    bad = [arrange.overlaps(p) for p in placed["pages"]]
    assert not any(bad), bad
    crossed = [arrange.crossings(p) for p in placed["pages"]]                 # 第 35 轮：箱座 13 → 5 以内，箱盖 6 → 3 以内
    assert len(crossed[0]) <= 5 and len(crossed[1]) <= 3, crossed
    for p in placed["pages"]:
        _complete(dict(placed, page=p))


@pytest.mark.skipif(not os.path.isfile(os.path.join(FAP, "tests", "recordings", "gearbox_design", "fea.json")), reason="没有箱体的录制")
def test_gearbox_from_requirement_to_drawing_in_the_panel(fap, tmp_path):
    _panel(5, "r32_gearbox_panel", 37)


# ---------------------------------------------------------------- 自检不受 AI 设计影响
def _process_state():
    """本进程会传给子进程的东西：环境变量、Windows 的 DLL 目录、当前目录。"""
    from PySide import QtCore

    e = QtCore.QProcessEnvironment.systemEnvironment()         # 系统那一份；C 层改的 os.environ 看不见
    out = {k: e.value(k) for k in e.keys()}
    out["_cwd"] = os.getcwd()
    if os.name == "nt":
        import ctypes

        buf = ctypes.create_unicode_buffer(32768)
        ctypes.windll.kernel32.GetDllDirectoryW(32768, buf)
        out["_dll_directory"] = buf.value
    return out


def test_self_check_still_runs_after_an_ai_design(fap, tmp_path):
    """先用 AI 设计、再点软件自检：自检的进程要起得来（12-26 在 Windows 上起不来，20 项全报“不过”）。"""
    from test_round31_gui import _run as self_check

    first = _process_state()                                  # 要用 PySide，不能放在导入时：收集测试的那一步没有它
    _panel(2, "r32_flange_panel", 8)
    now = _process_state()
    if SHOTS:
        with open(os.path.join(SHOTS, "process_state.txt"), "w", encoding="utf-8") as f:
            for k in sorted(set(now) | set(first)):
                a, b = first.get(k), now.get(k)
                f.write("{} {} [{}]\n  {}\n  {}\n".format("SAME" if a == b else "CHANGED", k, "{} {}".format(len(a or ""), len(b or "")), a, b))
    d, rows = self_check(only=["geometry"])
    assert len(rows) == 3 and all(r["status"] == "pass" for r in rows.values()), (rows, d.run.why)
    d.close()
