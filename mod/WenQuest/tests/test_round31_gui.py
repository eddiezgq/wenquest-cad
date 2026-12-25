"""第三十一轮（细则-对标SW-31）：软件自检（T4）、AI 出图（T6）、选型（T1）。"""

import filecmp
import os
import re
import sys

import pytest

pytestmark = pytest.mark.gui
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
MOD = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(MOD))
PATCHED = os.name == "nt"                       # 服务器上是问渠 CAD（带补丁）；本机是原版 FreeCAD，内核那几题本来就不过


def _run(seconds=600, **kw):
    """从命令区点按钮以外的跑法：指定只跑哪几组、弄坏哪一项。返回 (窗口, 结果)。"""
    import time

    from fcutil import pump
    from wenquest import selfcheck as S

    for w in list(S._open):                          # 上一条测试没过时留下的窗口
        w.close()
    d = S.show(**kw)
    t = time.time()
    while not d.run.over and time.time() - t < seconds:
        pump(0.5)
    if not d.run.over or any(r["status"] == "fail" for r in d.rows.values() if isinstance(r, dict)):   # 服务器上看原因用
        for f in sorted(os.listdir(d.run.dir)) if os.path.isdir(d.run.dir) else []:
            with open(os.path.join(d.run.dir, f), encoding="utf-8", errors="replace") as h:
                print("SELFCHECK-LOG", f, h.read()[-3000:], flush=True)
        print("SELFCHECK-ROWS", d.rows, flush=True)
    assert d.run.over, "没跑完"
    pump(0.5)
    return d, d.rows


def _shot(d, name):
    out = os.environ.get("WQ_UI_SHOTS")
    if out and os.path.isdir(out):
        d.grab().save(os.path.join(out, name + ".png"))


def test_bundled_kernel_tests_are_the_same_files():
    """随界面层带的内核测试和仓库 tests/ 里的是同一份；报告里每一题都有说明。"""
    from wenquest import selfcheck as S

    here = os.path.join(MOD, "selfcheck")
    names = sorted(f for f in os.listdir(here) if f.startswith("Test") or f.endswith("_tests.py"))
    assert len(names) == 16 and {"kernel." + n[:-3] for n in names} == {i for i in S.ITEMS if i.startswith("kernel.")}
    src = os.path.join(ROOT, "tests")
    if os.path.isdir(src):
        for n in names:
            assert filecmp.cmp(os.path.join(here, n), os.path.join(src, n), shallow=False), n


def test_self_check_from_the_ribbon():
    """问渠工具页点“软件自检”：几何、有限元、求解器、接触、多体对上公式；报告中英对照。带补丁的问渠 CAD 上全部通过。"""
    import walkui as U
    from fcutil import new_doc, pump
    from wenquest import selfcheck as S

    import FreeCAD as App

    U.LOG.part("软件自检")
    doc = new_doc("SelfCheckBtn")
    pump(0.5)
    U.button("tools", "WQ_SelfCheck")
    assert S._open and S._open[0].isVisible()
    S._open[0].close()                                  # 中途关掉：进程停下，不留窗口
    pump(0.5)
    assert not S._open
    App.closeDocument(doc.Name)

    d, rows = _run(only=None if PATCHED else ["geometry", "fem", "contact", "mbd"])
    ok, bad, skip = S.summary(rows, d.run.wanted)
    print("SELFCHECK", [(i, r.get("got"), r.get("expected"), r.get("error_pct"), r["status"], r.get("note")) for i, r in rows.items()], flush=True)
    if PATCHED:
        assert not bad and not skip and len(ok) == len(S.ITEMS), (bad, skip)
    else:                                               # 原版 FreeCAD 带的 CalculiX 接触本来就算错（已知），自检要报得出来
        assert set(bad) <= {"contact.balance"} and not skip, (bad, skip)
    assert abs(rows["fem.cantilever"]["expected"] - 0.190476) < 1e-6 and abs(rows["fem.frequency"]["expected"] - 835.5) < 0.1
    assert abs(rows["mbd.pendulum"]["expected"] - 1.674352) < 1e-5           # 2π√(0.5/9.81)·1.180341·(1 + 2e-5)：手算 1.674352
    for s in ("悬臂梁", "Steel cantilever", "PL³/3EI"):
        assert s in d.html, s
    _shot(d, "selfcheck")
    d.close()


@pytest.mark.parametrize("what", ["geometry.plate_volume", "solver.repeat", "solver.balance", "crash.geometry.cone_inertia"])
def test_self_check_reports_what_is_broken(what):
    """故意弄坏一项（算错、解得不一样、受力不平衡、程序崩溃）：只有这一项标红，写明影响什么；崩溃以后接着做完别的。"""
    from wenquest import selfcheck as S

    item = what.replace("crash.", "")
    d, rows = _run(only=["fem"] if item.startswith("solver") else ["geometry"], env={"WQ_SELFCHECK_BREAK": what})
    ok, bad, skip = S.summary(rows, d.run.wanted)
    assert bad == [item] and not skip and len(ok) == len(d.run.wanted) - 1, (ok, bad, skip)
    assert d.html.count("class='bad'") == 1 and S.ITEMS[item][2][0] in d.html and S.ITEMS[item][2][1] in d.html
    if what.startswith("crash."):
        assert "程序崩溃" in d.html and d.run.runs == 2
    _shot(d, "selfcheck_bad")
    d.close()


@pytest.mark.skipif(PATCHED, reason="只在原版 FreeCAD 上")
def test_unpatched_freecad_does_not_pass_the_kernel_checks():
    """原版 FreeCAD：内核题有不过的，还有一题会让程序崩溃；自检都报得出来，并且从头做到尾。"""
    from wenquest import selfcheck as S

    d, rows = _run(only=["kernel"])
    ok, bad, skip = S.summary(rows, d.run.wanted)
    assert len(ok) + len(bad) == 16 and not skip and len(bad) >= 5, (ok, bad)
    assert rows["kernel.TestMeshFixDegenerations"]["note"] == "crash" and all(r["note"] for r in rows.values() if r["status"] == "fail")
    assert len(rows) == 16
    print("UNPATCHED", ok, bad, flush=True)
    _shot(d, "selfcheck_unpatched")
    d.close()


# ---------------------------------------------------------------- T6 AI 设计零件出图
FAP = os.environ.get("WQ_FAP_DIR") or ""
CASES = {"ls-upper-shaft": ("上轴", "AI-101", 2, {"js5"}), "cobot-j2": ("关节输出轴", "AI-J2-01", 1, set())}


def _generate(case, res, out, lib):
    """按设计数据生成并回读模型。安装包自带 gmsh；本机这份 FreeCAD 没有，就用系统的 Python 生成。"""
    import importlib.util
    import json
    import subprocess

    mod = "joint_model" if case == "cobot-j2" else "shaft_model"
    if importlib.util.find_spec("gmsh"):
        return importlib.import_module("assist." + mod).generate(res, out, lib.get)
    code = ("import json, sys; from assist import {0} as M; from kb.library import JsonLibrary\n"
            "r = json.load(open('examples/ai-design/{1}/out/result.json', encoding='utf-8'))\n"
            "print('GEN' + json.dumps(M.generate(r, sys.argv[1], JsonLibrary('data/library').get), default=str))").format(mod, case)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "LD_"))}
    txt = subprocess.run(["/usr/bin/env", "python3", "-c", code, out], cwd=FAP, env=dict(env, PYTHONPATH=FAP), capture_output=True, text=True, check=True).stdout
    return json.loads(txt[txt.index("GEN") + 3:])


@pytest.mark.skipif(not os.path.isfile(os.path.join(FAP, "assist", "shaft_tolerance.py")), reason="没有带 ADR-0318 的 AI 工作台（WQ_FAP_DIR）")
@pytest.mark.parametrize("case", sorted(CASES))
def test_ai_shaft_drawing_is_ready_for_the_shop(case, tmp_path):
    """T6：AI 设计的轴出图——国标图框、标题栏自动填、轴承位公差带 / 圆柱度 / 跳动 / Ra、技术要求；每个尺寸和设计数据回读一致，字不压字。"""
    import json

    import FreeCAD as App
    from fcutil import new_doc, pump
    from wenquest import arrange, fits

    if FAP not in sys.path:
        sys.path.insert(0, FAP)
    from freecad_addon.core import ai_design as C
    from freecad_addon.fc import ai_design_doc as D
    from kb.library import JsonLibrary

    name, no, seats, codes = CASES[case]
    lib = JsonLibrary(os.path.join(FAP, "data", "library"))
    with open(os.path.join(FAP, "examples", "ai-design", case, "out", "result.json"), encoding="utf-8") as f:
        res = json.load(f)
    gen = _generate(case, res, str(tmp_path), lib)
    doc = new_doc("AiDrawing")
    segs = C.segments(res, lib.get)
    out = D.place(doc, {"result": res, "model": gen, "out_dir": str(tmp_path)}, segs, name=name, drawing_no=no, get=lib.get, **C.drawing_extras(res))
    page = out["page"]
    page.ViewObject.show()
    pump(1.5)
    assert "GB" in os.path.dirname(page.Template.Template) and "A3" in os.path.basename(page.Template.Template)
    et = page.Template.EditableTexts
    assert (et["title"], et["drawing_number"]) == (name, no) and et["material"] and float(et["weight"]) > 0 and et["scale"], et
    assert out["dimension_checks"] and all(abs(c["design"] - c["drawing"]) <= D.DIM_TOL_MM for c in out["dimension_checks"])
    dims = [o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension"]
    toleranced = [d for d in dims if d.OverTolerance or d.UnderTolerance]
    assert {d.FormatSpec.split("w")[-1] for d in toleranced} == codes, [d.FormatSpec for d in toleranced]
    for d in toleranced:
        lim = fits.limits(round(float(d.getRawValue()), 6), "js5")
        assert (round(float(d.OverTolerance), 6), round(float(d.UnderTolerance), 6)) == (lim[0] / 1000, lim[1] / 1000) == (0.004, -0.004)
    tags = [json.loads(o.WQGeomTol)["data"] for o in page.Views if "WQGeomTol" in o.PropertiesList]
    kinds = [t[0] for t in tags]
    assert kinds.count("datum") == seats and kinds.count("cylindricity") == seats, kinds
    assert kinds.count("circular_runout") == (2 if codes else 1) and all(("A-B" if codes else "'A'") in str(t) for t in tags if t[0] == "circular_runout"), tags
    assert sum(o.Name.startswith("Roughness") for o in page.Views) == seats
    note = next(o for o in page.Views if o.TypeId == "TechDraw::DrawViewAnnotation")
    assert "GB/T 1804" in "\n".join(note.Text)
    assert out["marks"] and out["todo"]
    bad = arrange.overlaps(page)
    d = os.environ.get("WQ_UI_SHOTS")
    if d and os.path.isdir(d):
        import TechDrawGui

        TechDrawGui.exportPageAsPdf(page, os.path.join(d, "ai_%s.pdf" % case))
    print("AIDRAW", case, note.Text, out["todo"], bad, flush=True)
    assert bad == [], bad
    App.closeDocument(doc.Name)


T1_CASES = [("10", "25", "30", "", "order"), ("15", "35", "30", "", "order"), ("30", "80", "25", "", "order"),
            ("60", "150", "20", "", "unknown"), ("100", "250", "15", "20", "unknown")]


def test_selection_says_order_to_drawing_or_what_is_missing(tmp_path):
    """T1：选型面板对 5 种关节给明确结论：能用的“通过，法兰按图订货”并出订货图，图上每个数等于电机样本；库里没有够大的驱动器时写明要什么样的。"""
    import time

    import FreeCAD as App
    from fcutil import pump

    if FAP not in sys.path:
        sys.path.insert(0, FAP)
    from assist.i18n import lang
    from freecad_addon.core import order_flange
    from freecad_addon.gui.host import get_host
    from freecad_addon.gui.selection_panel import SelectionPanel
    from wenquest import arrange

    panel = SelectionPanel(None, host=get_host())
    panel.resize(760, 900)
    panel.show()
    zh = lang() == "zh"
    shots = os.environ.get("WQ_UI_SHOTS")
    try:
        for cont, peak, rpm, temp, want in T1_CASES:
            for k, v in zip(("output_torque_cont_nm", "output_torque_peak_nm", "output_speed_rpm", "ambient_temp_c"), (cont, peak, rpm, temp)):
                panel.inputs[k].setText(v)
            assert panel.find()
            t = time.time()
            while not panel.find_button.isEnabled() and time.time() - t < 120:
                pump(0.2)
            assert panel.rows, (cont, panel.status.text())
            row, text = panel.selected(), panel.detail.toPlainText()
            assert row.verdict["key"] == want, (cont, row.verdict)
            assert panel.order_button.isEnabled() == (want == "order")
            print("T1", cont, panel.table.item(0, 1).text(), "|", text.split("\n")[0:4], flush=True)
            if want == "unknown":
                assert "4.2 A" in text, text
            if not zh:
                assert not re.search("[\u4e00-\u9fff]", text), text
            if shots and os.path.isdir(shots):
                panel.grab().save(os.path.join(shots, "t1_panel_%s.png" % cont))
            if want != "order":
                continue
            doc = panel.order_drawing()
            assert doc is not None, panel.status.text()
            pump(1.0)
            d = order_flange.flange_data(row.verdict["order"][0], get_host().library().get)
            page = next(o for o in doc.Objects if o.TypeId == "TechDraw::DrawPage")
            got = sorted(round(float(o.getRawValue()), 3) for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension")
            assert got == sorted(round(v, 3) for v in (d["pcd"], d["hole"], d["pilot"], d["square"]) if v), got
            shape = next(o for o in doc.Objects if o.isDerivedFrom("Part::Feature")).Shape
            holes = [f for f in shape.Faces if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - d["hole"] / 2) < 1e-6]
            assert shape.isValid() and len(holes) == d["holes"]
            for f in holes:
                assert abs((f.Surface.Center.x ** 2 + f.Surface.Center.y ** 2) ** 0.5 - d["pcd"] / 2) < 1e-6
            if not zh:
                note = "".join("".join(o.Text) for o in page.Views if o.TypeId == "TechDraw::DrawViewAnnotation")
                assert not re.search("[\u4e00-\u9fff]", note + page.Template.EditableTexts["title"]), note
            if shots and os.path.isdir(shots):
                import TechDrawGui

                TechDrawGui.exportPageAsPdf(page, os.path.join(shots, "t1_order_%s.pdf" % cont))
            bad = arrange.overlaps(page)
            assert bad == [], bad
            App.closeDocument(doc.Name)
    finally:
        panel.close()
        panel.deleteLater()
