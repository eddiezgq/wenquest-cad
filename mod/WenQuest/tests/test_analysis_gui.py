"""第八轮（细则-对标SW-8）：检查 10.1；拔模、厚度、底切、对称 10.2。数值和手算对照。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    from wenquest import surfeval

    surfeval.hide_all()
    close_all()


def V(*a):
    import FreeCAD

    return FreeCAD.Vector(*a)


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1.0, abs(b))


def _feat(doc, name, shape):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    doc.recompute()
    return o


def _rows(rows, kind):
    return [r for r in rows if r[0] == kind]


# ---------------------------------------------------------------- 1 检查（10.1）
def test_check_good_box_and_open_shell():
    import Part

    from wenquest import analysis

    rows = analysis.check(Part.makeBox(50, 30, 20))
    assert analysis.problems(rows) == []
    assert _rows(rows, "open") == [("open", "", 0, "")] and _rows(rows, "invalid") == [("invalid", "", 0, "")]
    box = Part.makeBox(50, 30, 20)
    top = [f for f in box.Faces if abs(f.CenterOfMass.z - 20) < 1e-9][0]
    sh = Part.makeCompound([f.copy() for f in box.Faces if not f.isSame(top)])
    sh.sewShape()
    shell = sh.Shells[0]
    rows = analysis.check(shell)
    op = _rows(rows, "open")
    assert len(op) == 4 and close(sum(r[2] for r in op), 2 * (50 + 30))
    # 两块没缝上的面：报分成 2 块、缝隙最大 0.5
    two = Part.makeCompound([Part.makePlane(10, 10), Part.makePlane(10, 10, V(10.5, 0, 0))])
    g = _rows(analysis.check(two), "gap")
    assert g and close(g[0][2], 0.5)


def test_check_short_edge_min_radius_selfint():
    import Part

    from wenquest import analysis

    step = Part.makeBox(20, 10, 10).fuse(Part.makeBox(20, 10, 10.05, V(0, 10, 0))).removeSplitter()
    rows = analysis.check(step, short=0.1)
    s = _rows(rows, "short")[0]
    assert close(s[2], 0.05) and close(step.getElement(s[1]).Length, 0.05)
    assert any(r[0] == "short" for r in analysis.problems(rows, 0.1))
    b = Part.makeBox(30, 20, 10)
    fil = b.makeFillet(3, b.Edges)
    r = _rows(analysis.check(fil), "radius")[0]
    assert close(r[2], 3.0)
    bow = Part.Face(Part.makePolygon([V(0, 0, 0), V(10, 10, 0), V(10, 0, 0), V(0, 10, 0), V(0, 0, 0)]))
    rows = analysis.check(bow)
    assert _rows(rows, "invalid")[0][2] is None or any("intersect" in r[3].lower() for r in _rows(rows, "selfint"))
    assert any(r[0] in ("invalid", "selfint") for r in analysis.problems(rows))
    assert any("intersect" in r[3].lower() for r in _rows(rows, "selfint"))


def test_check_panel_click_selects_edge():
    import FreeCADGui as Gui
    import Part
    from PySide import QtCore

    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    from wenquest import analysis

    doc = new_doc()
    step = _feat(doc, "Step", Part.makeBox(20, 10, 10).fuse(Part.makeBox(20, 10, 10.05, V(0, 10, 0))).removeSplitter())
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(step)
    analysis.ASK["form"] = lambda *a, **k: {"short": 0.1}
    try:
        Gui.runCommand("WQ_Check")
        pump(0.3)
    finally:
        analysis.ASK["form"] = analysis._ask_form
    dock = analysis._CHECK["panel"]
    tab = dock.table
    row = [i for i, r in enumerate(dock.rows) if r[0] == "short"][0]
    rect = tab.visualItemRect(tab.item(row, 0))
    QtTest.QTest.mouseClick(tab.viewport(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, rect.center())
    pump(0.2)
    sel = Gui.Selection.getSelectionEx()
    assert sel and sel[0].SubElementNames == (dock.rows[row][1],)
    assert tab.item(row, 0).foreground().color().red() == 200  # 问题行标红
    assert close(sel[0].SubObjects[0].Length, 0.05)
    dock.close()


# ---------------------------------------------------------------- 2 拔模
def _cls(data):
    return {f["face"]: f["class"] for f in data["faces"]}


def test_draft_box_cone_sphere():
    import Part

    from wenquest import analysis

    box = Part.makeBox(30, 20, 10)
    d = analysis.draft_analysis(box, V(0, 0, 1), 1.0)
    for f, fc in zip(box.Faces, d["faces"]):
        z = f.normalAt(0, 0).z
        want = "positive" if z > 0.5 else "negative" if z < -0.5 else "requires"
        assert fc["class"] == want
    a = math.radians(5)
    cone = Part.makeCone(20, 20 - 30 * math.tan(a), 30)
    side = [i for i, f in enumerate(cone.Faces) if f.Surface.TypeId == "Part::GeomCone"][0]
    f = cone.Faces[side]
    for u, v in analysis._uv_grid(f):
        assert abs(analysis.draft_angle(f.normalAt(u, v), V(0, 0, 1)) - 5.0) < 1e-6
    assert analysis.draft_analysis(cone, V(0, 0, 1), 3.0)["faces"][side]["class"] == "positive"
    assert analysis.draft_analysis(cone, V(0, 0, 1), 7.0)["faces"][side]["class"] == "requires"
    s = analysis.draft_analysis(Part.makeSphere(10), V(0, 0, 1), 1.0)
    assert {f["class"] for f in s["faces"]} == {"straddle"}


def test_draft_command_overlay_and_export(tmp_path):
    import FreeCADGui as Gui
    import Part

    from wenquest import analysis, surfeval

    doc = new_doc()
    o = _feat(doc, "Box", Part.makeBox(30, 20, 10))
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(o)
    analysis.ASK["form"] = lambda *a, **k: {"dir": 0, "angle": 1.0}
    out = tmp_path / "draft.csv"
    analysis.ASK_SAVE["fn"] = lambda: str(out)
    try:
        Gui.runCommand("WQ_DraftAnalysis")
        pump(0.3)
        assert surfeval.showing(o, "draft")
        ov = surfeval.active("draft")[0]
        assert ov.legend is not None and ov.legend.isVisible()
        from PySide import QtGui

        W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        btn = ov.legend.findChild(W.QPushButton, "export")
        try:
            from PySide6 import QtTest
        except ImportError:
            from PySide2 import QtTest
        from PySide import QtCore

        QtTest.QTest.mouseClick(btn, QtCore.Qt.LeftButton)
        text = out.read_text(encoding="utf-8-sig")
        assert text.splitlines()[0].startswith("face,class") and text.count("requires") == 4
        Gui.runCommand("WQ_DraftAnalysis")  # 再点一次关掉
        pump(0.2)
        assert not surfeval.showing(o, "draft")
    finally:
        analysis.ASK["form"] = analysis._ask_form
        analysis.ASK_SAVE["fn"] = analysis._ask_save


# ---------------------------------------------------------------- 3 厚度
def _face_vals(data, i):
    return [v for v, fi in zip(data["values"], data["face_of"]) if fi == i and v is not None]


def test_thickness_plate_tube_wedge():
    import Part

    from wenquest import analysis

    plate = Part.makeBox(100, 60, 2)
    d = analysis.thickness_analysis(plate, 2.5)
    for i, f in enumerate(plate.Faces):
        if abs(f.normalAt(0, 0).z) > 0.5:
            vs = _face_vals(d, i)
            assert vs and all(abs(v - 2) < 1e-6 for v in vs) and d["faces"][i]["thin"]
    tube = Part.makeCylinder(10, 50).cut(Part.makeCylinder(7, 50))
    d = analysis.thickness_analysis(tube, 2.5)
    for i, f in enumerate(tube.Faces):
        if f.Surface.TypeId == "Part::GeomCylinder":
            vs = _face_vals(d, i)
            assert vs and all(abs(v - 3) < 1e-6 for v in vs) and not d["faces"][i]["thin"]
    L, h = 80.0, 20.0
    tri = Part.Face(Part.makePolygon([V(0, 0, 0), V(L, 0, 0), V(L, 0, h), V(0, 0, 0)]))
    wedge = tri.extrude(V(0, 30, 0))
    d = analysis.thickness_analysis(wedge, 1.0)
    rays = analysis.Rays(wedge)
    base = [i for i, f in enumerate(wedge.Faces) if f.normalAt(0, 0).z < -0.5][0]
    pts = [(p, n) for p, n, fi in zip(d["points"], d["normals"], d["face_of"]) if fi == base]
    checked = 0
    for x in (10.0, 25.0, 40.0, 60.0, 75.0):
        t = analysis.thickness_at(rays, wedge, V(x, 15, 0), V(0, 0, -1))
        assert abs(t - h * x / L) < 1e-3
        checked += 1
    for p, _n in pts:
        if 1 < p.x < L - 1:
            assert abs(analysis.thickness_at(rays, wedge, p, V(0, 0, -1)) - h * p.x / L) < 1e-3
    assert checked == 5


# ---------------------------------------------------------------- 4 底切
def _tslot():
    import Part

    b = Part.makeBox(60, 40, 30)
    return b.cut(Part.makeBox(10, 40, 10, V(25, 0, 20))).cut(Part.makeBox(30, 40, 8, V(15, 0, 12)))


def _face_where(shape, test):
    return [i for i, f in enumerate(shape.Faces) if test(f, f.CenterOfMass, f.normalAt(*_mid(f)))]


def _mid(f):
    u0, u1, v0, v1 = f.ParameterRange
    return (u0 + u1) / 2, (v0 + v1) / 2


def test_undercut_tslot():
    from wenquest import analysis

    t = _tslot()
    d = analysis.undercut_analysis(t, V(0, 0, 1), grid=30)
    frac = {i: f["undercut"] for i, f in enumerate(d["faces"])}
    shoulders = _face_where(t, lambda f, c, n: abs(c.z - 20) < 1e-6 and n.z < -0.5)
    walls = _face_where(t, lambda f, c, n: abs(c.z - 16) < 1e-6 and abs(n.x) > 0.5)
    floor = _face_where(t, lambda f, c, n: abs(c.z - 12) < 1e-6 and n.z > 0.5)
    assert len(shoulders) == 2 and len(walls) == 2 and len(floor) == 1
    for i in shoulders + walls:
        assert frac[i] == 1.0
    assert abs(frac[floor[0]] - 2 / 3) < 1e-9
    for i in set(frac) - set(shoulders + walls + floor):
        assert frac[i] == 0.0
    d2 = analysis.undercut_analysis(t, V(0, 1, 0), grid=6)
    assert all(f["undercut"] == 0.0 for f in d2["faces"])


# ---------------------------------------------------------------- 5 对称
def test_symmetry_box_holes():
    import Part

    from wenquest import analysis

    box = Part.makeBox(40, 20, 20, V(-20, -10, -10))
    c = _cls(analysis.symmetry_check(box, V(0, 0, 0), V(1, 0, 0)))
    assert set(c.values()) == {"symmetric"}
    one = box.cut(Part.makeCylinder(3, 40, V(15, 0, -20)))
    c = analysis.symmetry_check(one, V(0, 0, 0), V(1, 0, 0))["faces"]
    for i, f in enumerate(one.Faces):
        want = "unique" if f.Surface.TypeId == "Part::GeomCylinder" else \
            "asymmetric" if abs(f.normalAt(*_mid(f)).z) > 0.5 else "symmetric"
        assert c[i]["class"] == want, (i, c[i])
    two = one.cut(Part.makeCylinder(2, 40, V(-15, 0, -20)))
    c = analysis.symmetry_check(two, V(0, 0, 0), V(1, 0, 0))["faces"]
    for i, f in enumerate(two.Faces):
        if f.Surface.TypeId == "Part::GeomCylinder":
            assert c[i]["class"] == "asymmetric"


def test_thickness_undercut_symmetry_overlays():
    import FreeCADGui as Gui
    import Part

    from wenquest import analysis, surfeval

    doc = new_doc()
    o = _feat(doc, "T", _tslot())
    for cmd, mode, ans in (("WQ_ThicknessAnalysis", "thickness", {"tmin": 2.0}),
                           ("WQ_UndercutAnalysis", "undercut", {"dir": 0}),
                           ("WQ_SymmetryCheck", "symmetry", {"plane": 0})):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(o)
        analysis.ASK["form"] = lambda *a, ans=ans, **k: ans
        try:
            Gui.runCommand(cmd)
            pump(0.3)
        finally:
            analysis.ASK["form"] = analysis._ask_form
        assert surfeval.showing(o, mode), mode
        ov = surfeval.active(mode)[0]
        assert len(ov.colors) == len(ov.data["points"]) and ov.legend.isVisible()
    assert Gui.ActiveDocument.ActiveView.getSceneGraph().findChild(ov.sep) >= 0
    assert Part is not None
