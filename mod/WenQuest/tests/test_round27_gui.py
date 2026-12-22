"""第二十七轮（细则-对标SW-27）：工程图少绕路。"""

import os

import pytest

from fcutil import close_all, new_doc, pump
from test_drawing_gui import _plate_with_hole, _step_shaft

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _views(page):
    g = [v for v in page.Views if v.TypeId == "TechDraw::DrawProjGroup"][0]
    return {v.Type: v for v in g.Views}


def _shaft_page():
    from wenquest import drawing, modelitems, newdoc

    doc = new_doc("Shaft")
    _step_shaft(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, _missed = modelitems.insert_model_items(page)
    return doc, page, placed


def _pdf(page, name):
    out = os.environ.get("WQ_SHOT")
    if out:
        import TechDrawGui

        page.Document.recompute()
        pump(1.0)
        TechDrawGui.exportPageAsPdf(page, out + name + ".pdf")


def _select(*objs):
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    for o in objs:
        Gui.Selection.addSelection(o)
    pump(0.1)


def test_fit_command_fills_code_and_limits():
    """第 2 项：选 ⌀12 → j5 → “⌀12j5 +0.005 / −0.003”；一次选两个 ⌀10 → h6；换代号不叠加；只标代号时没有偏差。"""
    import FreeCADGui as Gui

    from wenquest import fitcmd

    _doc, page, placed = _shaft_page()
    dia = {}
    for d in placed:
        if d.FormatSpec.startswith("⌀"):
            dia.setdefault(round(float(d.getRawValue())), []).append(d)
    d12 = dia[12][0]
    assert not fitcmd.guess_hole(d12)
    y0 = float(d12.Y)
    length = [d for d in placed if round(float(d.getRawValue())) == 122][0]
    cmd = fitcmd.FitCommand()
    _select()
    assert not cmd.IsActive()
    _select(d12)
    assert cmd.IsActive()
    dlg = cmd.Activated()
    assert dlg.shaft.isChecked() and dlg.code.currentText() == "h6"
    dlg.code.setCurrentText("x9")
    assert not dlg.ok.isEnabled()
    dlg.code.setCurrentText("j5")
    assert dlg.preview.text() == "+0.005  -0.003", dlg.preview.text()
    dlg.dlg.accept()
    pump(0.2)
    assert d12.FormatSpec.endswith("j5") and d12.FormatSpec.startswith("⌀")
    assert (round(d12.OverTolerance, 6), round(d12.UnderTolerance, 6)) == (0.005, -0.003)
    fitcmd.apply(d12, "k6")
    assert d12.FormatSpec.endswith("k6") and "j5" not in d12.FormatSpec
    y1 = float(d12.Y)
    assert 5 < y1 - y0 < 11, (y0, y1)             # 文字长了，往外挪，不压轮廓
    fitcmd.apply(d12, "j5")
    assert abs(float(d12.Y) - y1) < 0.01          # 换个一样长的代号不再挪
    fitcmd.apply(d12, "k6")
    x0 = (float(length.X), float(length.Y))
    fitcmd.apply(length, "h9")
    assert (float(length.X), float(length.Y)) == x0  # 夹在两条界线中间的不动
    assert (round(d12.OverTolerance, 6), round(d12.UnderTolerance, 6)) == (0.012, 0.001)
    fitcmd.apply(d12, "k6", fitcmd.CODE)
    assert d12.FormatSpec.endswith("k6") and d12.OverTolerance == 0 and d12.UnderTolerance == 0
    fitcmd.apply(d12, "j5", fitcmd.DEVIATION)
    assert not d12.FormatSpec.endswith("j5") and round(d12.OverTolerance, 6) == 0.005
    fitcmd.apply(d12, "j5")
    with pytest.raises(ValueError):
        fitcmd.apply(d12, "t6")
    assert d12.FormatSpec.endswith("j5")          # 没有的代号：原来的不动
    _select(*dia[10])
    dlg = cmd.Activated()
    dlg.dlg.accept()
    pump(0.2)
    assert [(d.FormatSpec[-2:], round(d.OverTolerance, 6), round(d.UnderTolerance, 6)) for d in dia[10]] == [("h6", 0, -0.009)] * 2
    _pdf(page, "-fit")
    assert Gui.ActiveDocument is not None


def test_fit_command_knows_a_hole():
    from wenquest import drawing, fitcmd, modelitems, newdoc

    doc = new_doc("Plate")
    _plate_with_hole(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    placed, _m = modelitems.insert_model_items(page)
    d8 = [d for d in placed if d.Type == "Diameter"][0]
    assert fitcmd.guess_hole(d8)
    _select(d8)
    dlg = fitcmd.FitCommand().Activated()
    assert dlg.hole.isChecked() and dlg.code.currentText() == "H7" and dlg.preview.text() == "+0.015  0"
    dlg.dlg.reject()


def _cosmetic(view):
    return [view.getCosmeticEdge(t) for t in view.WQAxisLineTags]


def test_axis_lines_run_3_mm_past_a_shaft_and_cross_its_end_view():
    """第 3 项：轴长 122，侧视图轴线总长 128（两端各伸 3，1:1）、两头是长划；端视图十字线过圆心、伸出 Φ16 圆 3 mm；
    铣平面、圆角不多画；再点一次不叠加。"""
    from wenquest import axislines

    _doc, page, _placed = _shaft_page()
    views = _views(page)
    k = float(views["Front"].getScale())
    _select()
    cmd = axislines.AxisCommand()
    assert cmd.Activated() == 3
    front = _cosmetic(views["Front"])
    xs = sorted(x for e in front for x in (e.Start.x, e.End.x))
    assert abs((xs[-1] - xs[0]) - (122 + 6 / k)) < 1e-3
    assert all(abs(e.Start.y - e.End.y) < 1e-6 for e in front)
    lens = [abs(e.End.x - e.Start.x) * k for e in sorted(front, key=lambda e: min(e.Start.x, e.End.x))]
    assert lens[0] > 5 and lens[-1] > 5 and all(abs(v - 0.5) < 1e-6 for v in lens[1::2])
    left = _cosmetic(views["Left"])
    for c in ("x", "y"):
        vals = [getattr(p, c) for e in left for p in (e.Start, e.End)]
        assert abs(max(vals) - (8 + 3 / k)) < 1e-3 and abs(min(vals) + 8 + 3 / k) < 1e-3
    n = len(front)
    _select(views["Front"])
    assert cmd.Activated() == 1
    assert len(views["Front"].WQAxisLineTags) == n
    _pdf(page, "-axis")


def test_axis_lines_mark_holes_only_where_they_show():
    """板上一个 Φ8 通孔：俯视图画十字线；主视图、左视图里孔是看不见的，不画。"""
    from wenquest import axislines, drawing, newdoc

    doc = new_doc("Plate")
    _plate_with_hole(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(1.0)
    views = _views(page)
    got = {t: axislines.annotate_view(v) for t, v in views.items()}
    assert got == {"Front": 0, "Top": 1, "Left": 0}, got


def test_new_drawing_buttons_are_in_the_annotate_tab():
    import FreeCADGui as Gui

    from wenquest import layout

    have = set(Gui.listCommands())
    for c in ("WQ_FitTolerance", "WQ_AxisLines"):
        assert c in layout.DRAWING_ANNOTATE and c in have
