"""第二十轮（细则-对标SW-20）：草图文字、草图块、3D 草图、边界凸台 / 切除、包覆 / 圆顶 / 弯曲 / 变形。
数值和手算对照，新命令点命令区按钮。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

from test_round15b_gui import _click

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        if Gui.ActiveDocument is not None:
            Gui.ActiveDocument.resetEdit()
    except Exception:
        pass
    close_all()


def _body(doc):
    import PartDesign  # noqa: F401

    return doc.addObject("PartDesign::Body", "Body")


def _plane(body, role):
    return [x for x in body.Origin.OutList if x.TypeId == "App::Plane" and role in (getattr(x, "Role", "") or x.Name)][0]


def _sketch(body, role="XY", offset=None, name="Sketch"):
    import FreeCAD

    sk = body.newObject("Sketcher::SketchObject", name)
    sk.AttachmentSupport = [(_plane(body, role), "")]
    sk.MapMode = "FlatFace"
    if offset is not None:
        sk.AttachmentOffset = FreeCAD.Placement(FreeCAD.Vector(0, 0, offset), FreeCAD.Rotation())
    return sk


def _rect(sk, x0, y0, x1, y1):
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    pts = [V(x0, y0, 0), V(x1, y0, 0), V(x1, y1, 0), V(x0, y1, 0)]
    return [sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4])) for i in range(4)]


def _edit(sk):
    import FreeCADGui as Gui

    sk.Document.recompute()
    Gui.ActiveDocument.setEdit(sk)
    pump(1.0)


def _leave():
    import FreeCADGui as Gui

    Gui.ActiveDocument.resetEdit()
    pump(0.5)


def _pad(body, profile, length):
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = profile
    pad.Length = length
    body.Document.recompute()
    return pad


def _rel(a, b):
    return abs(a - b) / abs(b)


# ---------------------------------------------------------------- 2.5
def test_sketch_text_pads_and_follows_edits():
    """编辑草图时点命令区“文字”，写 WQ、字高 10：两个轮廓（Q 带一个孔）；拉伸 2 → 体积 = 2 × 字形面积；
    撑满宽度 50 → 宽 50；改成 WQ1 → 3 个轮廓，体积跟着变。"""
    from wenquest import sketchtext

    doc = new_doc("Text")
    body = _body(doc)
    sk = _sketch(body)
    _edit(sk)
    keep = sketchtext.ASK["text"]
    sketchtext.ASK["text"] = lambda title, text, size, width: ("WQ", 10.0, 0.0)
    try:
        _click("sketch", "WQ_SketchText")
    finally:
        sketchtext.ASK["text"] = keep
    _leave()
    txt = [o for o in body.Group if getattr(o, "WQType", "") == "WQSketchText"][0]
    faces = txt.Shape.Faces
    assert len(faces) == 2 and sorted(len(f.Wires) for f in faces) == [1, 2]   # W；Q 带孔
    assert all(abs(f.normalAt(0, 0).z) > 1 - 1e-9 for f in faces)            # 在草图（XY）平面上
    area = sum(f.Area for f in faces)
    pad = _pad(body, txt, 2)
    assert pad.isValid() and _rel(pad.Shape.Volume, 2 * area) < 1e-6
    txt.FitWidth = 50
    doc.recompute()
    assert abs(txt.Shape.BoundBox.XLength - 50) < 0.01
    assert _rel(pad.Shape.Volume, 2 * sum(f.Area for f in txt.Shape.Faces)) < 1e-6
    txt.FitWidth = 0
    txt.String = "WQ1"
    doc.recompute()
    assert len(txt.Shape.Faces) == 3
    a3 = sum(f.Area for f in txt.Shape.Faces)
    assert a3 > area and _rel(pad.Shape.Volume, 2 * a3) < 1e-6


# ---------------------------------------------------------------- 2.8
def test_sketch_block_moves_as_one_and_updates_everywhere():
    """块 = 20 × 10 矩形 + 中心 Φ6 圆；插入 (0, 0) 和 (50, 0) 转 90°；第二处插入点挪到 (60, 5) → 5 个几何都平移
    (10, 5)；拉伸 1 → 2 × (200 − 9π) = 343.451；在第二处把圆改 Φ8、“保存块” → 两处都变，2 × (200 − 16π) = 299.469。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part
    import Sketcher

    from wenquest import pdfeature, sketchblock

    V = FreeCAD.Vector
    doc = new_doc("Block")
    body = _body(doc)
    sk = _sketch(body)
    ids = _rect(sk, -10, -5, 10, 5)
    ids.append(sk.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 3)))
    _edit(sk)
    Gui.Selection.clearSelection()
    for g in ids:
        Gui.Selection.addSelection(doc.Name, sk.Name, "Edge%d" % (g + 1))
    pump(0.5)
    _click("sketch", "WQ_MakeBlock")
    blk = sketchblock.blocks(doc)[0]
    assert len(sketchblock.items_of(blk)) == 5
    keep = pdfeature.ASK["numbers"]
    pdfeature.ASK["numbers"] = lambda title, fields: [50.0, 0.0, 90.0]
    try:
        Gui.Selection.clearSelection()
        _click("sketch", "WQ_InsertBlock")
    finally:
        pdfeature.ASK["numbers"] = keep
    recs = sketchblock.instances(sk, blk)
    assert len(recs) == 2
    r2 = recs[1]

    def pts(rec):
        out = []
        for g in rec["geos"]:
            geo = sk.Geometry[g]
            out += [geo.Location] if isinstance(geo, Part.Circle) else [geo.StartPoint, geo.EndPoint]
        return out

    before = pts(r2)
    bb = Part.makeCompound([sk.Geometry[g].toShape() for g in r2["geos"]]).BoundBox
    assert abs(bb.XLength - 10) < 1e-9 and abs(bb.YLength - 20) < 1e-9      # 转了 90°
    sk.moveGeometry(r2["anchor"], 1, V(60, 5, 0))
    doc.recompute()
    assert sk.solve() == 0
    after = pts(r2)
    assert all((b - a - V(10, 5, 0)).Length < 1e-7 for a, b in zip(before, after))
    _leave()
    pad = _pad(body, sk, 1)
    assert abs(pad.Shape.Volume - 2 * (200 - 9 * math.pi)) < 1e-6           # 343.451
    _edit(sk)
    circ = [g for g in r2["geos"] if isinstance(sk.Geometry[g], Part.Circle)][0]
    ci = [i for i, c in enumerate(sk.Constraints) if c.Type == "Radius" and c.First == circ][0]
    sk.setDatum(ci, FreeCAD.Units.Quantity("4 mm"))
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, sk.Name, "Edge%d" % (circ + 1))
    pump(0.5)
    _click("sketch", "WQ_SaveBlock")
    _leave()
    doc.recompute()
    rads = [sk.Geometry[g].Radius for r in sketchblock.instances(sk, blk) for g in r["geos"]
            if isinstance(sk.Geometry[g], Part.Circle)]
    assert len(rads) == 2 and all(abs(r - 4) < 1e-9 for r in rads)
    anchors = [sketchblock.anchor_point(sk, r) for r in sketchblock.instances(sk, blk)]
    assert sorted((round(a.x, 6), round(a.y, 6)) for a in anchors) == [(0.0, 0.0), (60.0, 5.0)]   # 位置不变
    assert abs(pad.Shape.Volume - 2 * (200 - 16 * math.pi)) < 1e-6          # 299.469
    _ = Sketcher


# ---------------------------------------------------------------- 2.7
def test_3d_sketch_path_fillets_sweep_and_spline():
    """3D 草图 (0,0,0) → (100,0,0) → (100,80,0) → (100,80,60)，拐角 R10 → 路径长 231.416；沿它扫 Φ10 圆 →
    π × 25 × 231.416 = 18175.36；改成过点样条：4 个点都在线上；改第三个点的 z → 扫描跟着变。"""
    import FreeCAD
    import Part

    from wenquest import sketch3d

    V = FreeCAD.Vector
    doc = new_doc("Sketch3D")
    body = _body(doc)
    pts = [V(0, 0, 0), V(100, 0, 0), V(100, 80, 0), V(100, 80, 60)]
    keep = sketch3d.ASK["points"]
    sketch3d.ASK["points"] = lambda title, p, kind, r: (pts, "Lines", 10.0, [])
    try:
        _click("sketch", "WQ_Sketch3D")
    finally:
        sketch3d.ASK["points"] = keep
    s3 = [o for o in body.Group if getattr(o, "WQType", "") == "WQSketch3D"][0]
    L = 240 - 4 * 10 + 2 * (math.pi / 2 * 10)
    assert abs(sketch3d.length(s3) - L) < 1e-9                                # 231.416
    prof = _sketch(body, "YZ", name="Profile")
    prof.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 5))
    doc.recompute()
    pipe = body.newObject("PartDesign::AdditivePipe", "Pipe")
    pipe.Profile = prof
    pipe.Spine = (s3, ["Edge%d" % (i + 1) for i in range(len(s3.Shape.Edges))])
    doc.recompute()
    assert pipe.isValid() and _rel(pipe.Shape.Volume, math.pi * 25 * L) < 1e-6   # 18175.36
    s3.Kind = "Spline"
    doc.recompute()
    assert max(s3.Shape.distToShape(Part.Vertex(p))[0] for p in pts) < 1e-6
    s3.Kind = "Lines"
    v0 = pipe.Shape.Volume
    p = list(s3.Points)
    p[3] = V(100, 80, 90)
    s3.Points = p
    doc.recompute()
    L2 = 270 - 4 * 10 + 2 * (math.pi / 2 * 10)
    assert abs(sketch3d.length(s3) - L2) < 1e-9 and pipe.Shape.Volume > v0


# ---------------------------------------------------------------- 3.4
def test_boundary_boss_and_cut():
    """两个 R10 圆（z 0、30）→ 圆柱 9424.778；20 × 20 和 10 × 10 正方形 + 四根直引导线 → 棱台 7000；
    同样的棱台从 40³ 方块里切掉 → 57000。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import sketch3d

    V = FreeCAD.Vector
    doc = new_doc("Boundary")
    body = _body(doc)
    c1 = _sketch(body, name="C1")
    c1.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 10))
    c2 = _sketch(body, offset=30, name="C2")
    c2.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 10))
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(c1)
    Gui.Selection.addSelection(c2)
    pump(0.5)
    _click("features", "WQ_BoundaryBoss")
    bnd = [o for o in body.Group if getattr(o, "WQType", "") == "WQBoundary"][0]
    assert abs(bnd.Shape.Volume - math.pi * 100 * 30) < 1e-6                 # 9424.778

    doc2 = new_doc("Boundary2")
    body = _body(doc2)
    box = body.newObject("PartDesign::AdditiveBox", "Box")
    box.Length = box.Width = box.Height = 40
    box.Placement = FreeCAD.Placement(V(-20, -20, 0), FreeCAD.Rotation())
    s1 = _sketch(body, name="Big")
    _rect(s1, -10, -10, 10, 10)
    s2 = _sketch(body, offset=30, name="Small")
    _rect(s2, -5, -5, 5, 5)
    doc2.recompute()
    corners = [(V(x, y, 0), V(x / 2, y / 2, 30)) for x, y in ((-10, -10), (10, -10), (10, 10), (-10, 10))]
    g = sketch3d.make(body, [p for c in corners for p in c], "Lines", 0.0, [2, 4, 6])
    assert len(g.Shape.Wires) == 4
    Gui.Selection.clearSelection()
    for o in (s1, s2, g):
        Gui.Selection.addSelection(o)
    pump(0.5)
    _click("features", "WQ_BoundaryCut")
    cut = [o for o in body.Group if getattr(o, "WQType", "") == "WQBoundary"][0]
    assert cut.Cut and abs(cut.Shape.Volume - 57000) < 1e-3                   # 64000 − 7000
    from wenquest import boundary

    tool = boundary.boundary_solid([boundary._wire(s1), boundary._wire(s2)], boundary._guide_edges([g]))
    assert abs(tool.Volume - 7000) < 1e-3


# ---------------------------------------------------------------- 3.14
def _sel_face(obj, pred, point=None):
    import FreeCADGui as Gui

    name = ["Face%d" % (i + 1) for i, f in enumerate(obj.Shape.Faces) if pred(f)][0]
    Gui.Selection.clearSelection()
    if point is None:
        Gui.Selection.addSelection(obj.Document.Name, obj.Name, name)
    else:
        Gui.Selection.addSelection(obj.Document.Name, obj.Name, name, *point)
    pump(0.5)
    return name


def test_wrap_dome_flex_deform():
    """包覆：R20 圆柱上 弧向 30 × 轴向 20 凸起 2 → +1260，凹进 → −1140，划线体积不变、面多 1 块；
    圆顶 h5 → +3207.04、顶高 35；弯曲（100 × 10 × 10）：伸展 1.2 → 12000，锥削 0.5 → 5833.33，扭转 90° → 10000
    且末端转了 90°，折弯 90° → 10000 且末端法向转 90°；点变形：板顶面中心拉高 10、半径 30。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import pdfeature

    V = FreeCAD.Vector
    keep = pdfeature.ASK["numbers"]
    try:
        # ---- 包覆
        doc = new_doc("Wrap")
        body = _body(doc)
        cyl = body.newObject("PartDesign::AdditiveCylinder", "Cyl")
        cyl.Radius, cyl.Height = 20, 30
        sk = body.newObject("Sketcher::SketchObject", "WrapSketch")
        sk.MapMode = "Deactivated"
        sk.Placement = FreeCAD.Placement(V(0, 25, 0), FreeCAD.Rotation(V(1, 0, 0), 90))  # y = 25 的平面，平行于轴
        _rect(sk, -15, 5, 15, 25)
        doc.recompute()
        v0, nf0 = cyl.Shape.Volume, len(cyl.Shape.Faces)
        _sel_face(cyl, lambda f: isinstance(f.Surface, Part.Cylinder))
        Gui.Selection.addSelection(sk)
        pump(0.5)
        pdfeature.ASK["numbers"] = lambda title, fields: [0.0, 2.0]
        _click("features", "WQ_Wrap")
        wr = [o for o in body.Group if getattr(o, "WQType", "") == "WQWrap"][0]
        assert abs(wr.Shape.Volume - v0 - 1260) < 1e-3
        wr.Mode = "Deboss"
        doc.recompute()
        assert abs(v0 - wr.Shape.Volume - 1140) < 1e-3
        wr.Mode = "Scribe"
        doc.recompute()
        assert abs(wr.Shape.Volume - v0) < 1e-6 and len(wr.Shape.Faces) == nf0 + 1

        # ---- 圆顶
        doc = new_doc("Dome")
        body = _body(doc)
        cyl = body.newObject("PartDesign::AdditiveCylinder", "Cyl")
        cyl.Radius, cyl.Height = 20, 30
        doc.recompute()
        v0 = cyl.Shape.Volume
        _sel_face(cyl, lambda f: abs(f.CenterOfMass.z - 30) < 1e-9 and len(f.Edges) == 1)
        pdfeature.ASK["numbers"] = lambda title, fields: [5.0]
        _click("features", "WQ_Dome")
        dm = [o for o in body.Group if getattr(o, "WQType", "") == "WQDome"][0]
        assert abs(dm.Shape.Volume - v0 - math.pi * 5 * (3 * 400 + 25) / 6) < 1e-3   # 3207.04
        assert abs(dm.Shape.BoundBox.ZMax - 35) < 1e-6

        # ---- 弯曲
        doc = new_doc("Flex")
        body = _body(doc)
        bar = body.newObject("PartDesign::AdditiveBox", "Bar")
        bar.Length, bar.Width, bar.Height = 100, 10, 10
        doc.recompute()
        Gui.Selection.clearSelection()
        pdfeature.ASK["numbers"] = lambda title, fields: [3.0, 1.2]
        _click("features", "WQ_Flex")
        fx = [o for o in body.Group if getattr(o, "WQType", "") == "WQFlex"][0]
        assert fx.Mode == "Stretch" and _rel(fx.Shape.Volume, 12000) < 1e-3
        fx.Mode, fx.Value = "Taper", 0.5
        doc.recompute()
        assert _rel(fx.Shape.Volume, 10000 * (1 - 0.5 + 0.25 / 3)) < 5e-3       # 5833.33
        fx.Mode, fx.Value = "Twist", 90
        doc.recompute()
        assert _rel(fx.Shape.Volume, 10000) < 5e-3
        # 原来 y = 0 的侧面：起点那头还在 y = 0，末端那条边转到了 z = 0
        side = [f for f in fx.Shape.Faces if f.distToShape(Part.Vertex(V(0, 0, 5)))[0] < 1e-6
                and f.distToShape(Part.Vertex(V(0, 10, 5)))[0] > 1]
        assert side
        far = [v.Point for v in side[0].Vertexes if abs(v.Point.x - 100) < 1e-6]
        assert len(far) == 2 and all(abs(p.z) < 1e-6 for p in far)
        assert abs(abs(far[1].y - far[0].y) - 10) < 1e-6                       # 末端那条边沿 y：转了 90°
        fx.Mode, fx.Value = "Bend", 90
        doc.recompute()
        assert _rel(fx.Shape.Volume, 10000) < 1e-2
        rho = 100 / (math.pi / 2)
        end = [f for f in fx.Shape.Faces if (f.CenterOfMass - V(rho, 5 + rho, 5)).Length < 1e-3]
        assert end
        n = end[0].normalAt(*end[0].Surface.parameter(end[0].CenterOfMass))
        assert math.degrees(math.acos(min(1.0, abs(n.y)))) < 0.5               # 末端法向从 x 转到 y：90°

        # ---- 点变形
        doc = new_doc("Deform")
        body = _body(doc)
        pl = body.newObject("PartDesign::AdditiveBox", "Plate")
        pl.Length, pl.Width, pl.Height = 100, 100, 10
        doc.recompute()
        v0 = pl.Shape.Volume
        _sel_face(pl, lambda f: abs(f.CenterOfMass.z - 10) < 1e-9, (50.0, 50.0, 10.0))
        pdfeature.ASK["numbers"] = lambda title, fields: [10.0, 30.0]
        _click("features", "WQ_Deform")
        dfm = [o for o in body.Group if getattr(o, "WQType", "") == "WQPointDeform"][0]
        assert abs(dfm.Shape.BoundBox.ZMax - 20) < 0.1
        assert dfm.Shape.distToShape(Part.Vertex(V(85, 85, 10)))[0] < 1e-6       # 半径 30 外不动
        assert dfm.Shape.Volume > v0
    finally:
        pdfeature.ASK["numbers"] = keep


def test_sketch_block_reads_real_click_selection_names(monkeypatch):
    """录屏时发现（帮助第二版）：真鼠标在编辑中的草图里点出来的未解析名是 "Sketch.;g1.edge1"（小写 edge），
    原来只认 addSelection 给的 "Edge1"，“制作块”一直是灰的。两种写法都要认。"""
    import FreeCADGui as Gui

    from wenquest import sketchblock

    class S:
        def __init__(self, subs):
            self.SubElementNames = subs

    fake = [S(("Sketch.;g1.edge1", "Sketch.;g5.edge5")), S(("Edge3",))]
    monkeypatch.setattr(Gui.Selection, "getSelectionEx", lambda *a, **k: fake)
    assert sketchblock._selected_geos(None) == [0, 2, 4]
