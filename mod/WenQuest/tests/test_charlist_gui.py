"""质量 + CAD（细则-质量特性-38c）：在真的工程图上读尺寸、形位公差、粗糙度，编检验气泡，改图后旧号不变，导出三份文件，
推送和取回结果（用假的服务器）、上色。零件：80 × 50 × 10 的板，中间一个 Φ12 通孔。"""

import io
import json
import os
import tempfile

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _plate(doc):
    import FreeCAD
    import Part

    shape = Part.makeBox(80, 50, 10).cut(Part.makeCylinder(6, 10, FreeCAD.Vector(40, 25, 0)))
    obj = doc.addObject("Part::Feature", "Plate")
    obj.Shape = shape
    doc.recompute()
    return obj


def _page_with_view(doc, src):
    from test_round17_gui import _page, _view

    page = _page(doc)
    return page, _view(page, src, (0, 0, 1), x=150, y=150, name="Top")


def _dim(doc, page, view, name, typ, refs, **props):
    d = doc.addObject("TechDraw::DrawViewDimension", name)
    d.Type = typ
    d.References2D = [(view, refs)]
    d.MeasureType = "Projected"
    page.addView(d)
    for k, v in props.items():
        setattr(d, k, v)
    doc.recompute()
    return d


class _Fake:
    def __init__(self, answer):
        self.answer, self.seen = answer, []

    def __call__(self, req, timeout=30):
        self.seen.append(req)
        fake = self

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        return R(json.dumps(fake.answer).encode())


def test_balloons_export_push_and_colours():
    import FreeCAD

    from test_round17_gui import _vertex_names
    from wenquest import charballoons as CB
    from wenquest import gdt

    V = FreeCAD.Vector
    doc = new_doc("Pin")
    plate = _plate(doc)
    page, top = _page_with_view(doc, plate)
    pump(0.5)
    w = _dim(doc, page, top, "Width", "DistanceX", _vertex_names(top, [V(0, 0, 10), V(80, 0, 10)]),
             FormatSpec="%.1f")
    w.EqualTolerance = True
    w.OverTolerance = 0.1
    w.X, w.Y = 0.0, -35.0
    circ = [i for i, e in enumerate(top.getVisibleEdges()) if hasattr(e.Curve, "Radius")]
    hole = _dim(doc, page, top, "Hole", "Diameter", "Edge%d" % circ[0], FormatSpec="⌀%.0f H7")
    hole.X, hole.Y = 25.0, 20.0
    basic = _dim(doc, page, top, "Basic", "DistanceY", _vertex_names(top, [V(0, 0, 10), V(0, 50, 10)]),
                 FormatSpec="%.0f")
    basic.TheoreticalExact = True
    flat = gdt.add_tolerance(top, "Edge0", "flatness", 0.02)
    sym = doc.addObject("TechDraw::DrawViewSymbol", "Finish")
    sym.Symbol = '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="10"><text x="1" y="8">Ra 3,2</text></svg>'
    page.addView(sym)
    sym.X, sym.Y = 190.0, 190.0
    doc.recompute()
    pump(0.5)

    from wenquest import custprops

    info = CB.part_info(page)
    assert info["drawing_rev"] == "" and info["general_tolerance"] == ""          # 没填的不猜
    custprops.set_text(plate, PartNumber="WQ-PLATE", Revision="B", GeneralTolerance="ISO 2768-m")
    info = CB.part_info(page)
    assert (info["code"], info["drawing_no"], info["drawing_rev"], info["general_tolerance"]) == \
        ("WQ-PLATE", "WQ-PLATE", "B", "ISO 2768-m")
    nos = CB.place(page)
    assert set(nos) == {"Width", "Hole", flat.Name, "Finish"}                    # 理论正确尺寸不编
    balloons = CB._balloons(page)
    assert sorted(b.Text for b in balloons.values()) == ["1", "2", "3", "4"]
    assert all(b.BubbleShape in ("Inspection", "Circular") and b.SourceView == top for b in balloons.values())
    doc_ = CB.characteristics(page)
    by = {c["no"]: c for c in doc_["characteristics"]}
    width = by[nos["Width"]]
    assert (width["kind"], width["nominal"], width["upper_dev"], width["lower_dev"]) == ("distance", 80, 0.1, -0.1)
    assert (by[nos["Hole"]]["kind"], by[nos["Hole"]]["nominal"], by[nos["Hole"]]["fit"]) == ("diameter", 12, "H7")
    assert (by[nos[flat.Name]]["kind"], by[nos[flat.Name]]["tolerance"]) == ("flatness", 0.02)
    assert (by[nos["Finish"]]["kind"], by[nos["Finish"]]["tolerance"]) == ("roughness", 3.2)

    # 删掉宽度、再加一个高度尺寸：旧号不变，新号接 5
    old = dict(nos)
    doc.removeObject("Width")
    h = _dim(doc, page, top, "Height", "DistanceY", _vertex_names(top, [V(80, 0, 10), V(80, 50, 10)]),
             FormatSpec="%.1f", OverTolerance=0.05)
    h.UnderTolerance = -0.05
    nos = CB.place(page)
    assert nos["Height"] == "5" and "Width" not in nos
    assert all(nos[s] == old[s] for s in old if s != "Width")
    assert sorted(b.Text for b in CB._balloons(page).values()) == sorted(nos.values())   # 宽度的气泡跟着删了
    assert old["Width"] not in nos.values()                                                # 号不复用

    tmp = tempfile.mkdtemp()
    paths = CB.export(page, tmp)
    assert os.path.exists(paths["json"]) and os.path.exists(paths["qif"])
    with open(paths["json"], encoding="utf-8") as fh:
        assert json.load(fh)["format"] == "wqo-characteristics/1"
    if "pdf" in paths:
        with open(paths["pdf"], "rb") as fh:
            assert fh.read(4) == b"%PDF"

    CB.set_server("https://quality.example", "wqo_test_token")
    fake = _Fake({"list_id": 7, "status": "draft", "characteristics": 4})
    assert CB.push(page, opener=fake)["list_id"] == 7
    req = fake.seen[0]
    assert req.full_url == "https://quality.example/api/integration/v1/characteristics"
    assert req.get_header("Authorization") == "Bearer wqo_test_token"
    sent = json.loads(req.data)["doc"]["characteristics"]
    assert [c["no"] for c in sent] == sorted(nos.values(), key=int)                       # 按气泡号排
    fake = _Fake({"report": "FAI-00001", "results": {nos["Hole"]: "fail", nos[flat.Name]: "pass"}})
    res = CB.pull_results(page, opener=fake)
    assert "drawing_no=" in fake.seen[0].full_url and res[nos["Hole"]] == "fail"
    pump(0.3)
    b = CB._balloons(page)
    assert tuple(round(x, 2) for x in b["Hole"].ViewObject.Color[:3]) == (0.85, 0.1, 0.1)
    assert tuple(round(x, 2) for x in b[flat.Name].ViewObject.Color[:3]) == (0.13, 0.55, 0.13)
    CB.set_server("", "")


def test_balloons_follow_the_view_scale():
    """视图 2:1 时气泡箭头仍指到标注上（气泡位置按视图比例画，要除掉比例）。"""
    from test_round17_gui import _page, _view
    from wenquest import charballoons as CB

    doc = new_doc("Scaled")
    plate = _plate(doc)
    page = _page(doc)
    top = _view(page, plate, (0, 0, 1), x=150, y=150, scale=2.0, name="Top")
    pump(0.5)
    names = {}
    for i in range(64):                      # 视图顶点按毫米给（不乘比例）：板的左下、右下角是 (−40, −25)、(40, −25)
        try:
            p = top.getVertexBySelection("Vertex%d" % i)
        except Exception:
            p = None
        if p is None:
            break
        names[(round(p.Point.x, 3), round(p.Point.y, 3))] = "Vertex%d" % i
    w = _dim(doc, page, top, "Width", "DistanceX", [names[(-40.0, -25.0)], names[(40.0, -25.0)]],
             FormatSpec="%.1f")
    w.EqualTolerance = True
    w.OverTolerance = 0.1
    w.X, w.Y = 10.0, -60.0
    doc.recompute()
    CB.place(page)
    b = CB._balloons(page)["Width"]
    assert (round(b.OriginX * 2, 6), round(b.OriginY * 2, 6)) == (10.0, -60.0)
