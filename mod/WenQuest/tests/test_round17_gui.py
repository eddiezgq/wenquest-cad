"""第十七轮（细则-对标SW-17）：工程图逐项核数——第一角 / 第三角、半剖 / 断裂剖视、链式 / 坐标 / 倒角尺寸、孔标注、
公差与配合、粗糙度 / 焊接符号、中心线 / 螺纹线、导出 PDF / DXF。新命令点命令区按钮。"""

import math
import os
import tempfile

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
    except Exception:
        pass
    close_all()


def _plate(doc, name="Plate"):
    """板 80 × 50 × 10，通孔 Φ8 (15, 25)、Φ20 (40, 25)、Φ8 (65, 25)；前上长边（y = 0, z = 10）倒角 C2。"""
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    s = Part.makeBox(80, 50, 10)
    for x, r in ((15, 4), (40, 10), (65, 4)):
        s = s.cut(Part.makeCylinder(r, 10, V(x, 25, 0)))
    e = [e for e in s.Edges if abs(e.BoundBox.YMax) < 1e-9 and abs(e.BoundBox.ZMin - 10) < 1e-9
         and abs(e.BoundBox.XLength - 80) < 1e-9][0]
    s = s.makeChamfer(2, [e])
    o = doc.addObject("Part::Feature", name)
    o.Shape = s
    doc.recompute()
    return o


def _page(doc):
    from wenquest import newdoc

    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    return page


def _view(page, src, direction, xdir=(1, 0, 0), x=150.0, y=150.0, scale=1.0, name="View"):
    import FreeCAD

    from wenquest import cosmetic

    doc = page.Document
    v = doc.addObject("TechDraw::DrawViewPart", name)
    page.addView(v)
    v.Source = [src]
    v.Direction = FreeCAD.Vector(*direction)
    v.XDirection = FreeCAD.Vector(*xdir)
    v.ScaleType = "Custom"
    v.Scale = scale
    v.X, v.Y = x, y
    doc.recompute()
    assert cosmetic._geometry_ready(v, 10)
    return v


def _select(obj, sub=""):
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    if isinstance(sub, (list, tuple)):
        for s in sub:
            Gui.Selection.addSelection(obj.Document.Name, obj.Name, s)
    else:
        Gui.Selection.addSelection(obj.Document.Name, obj.Name, sub)
    pump(1.0)


def _vertex_names(view, pts3d):
    """三维点 → 视图里最近的顶点名（含装饰顶点）。"""
    import FreeCAD

    out = []
    cands = []
    i = 0
    while True:
        try:
            p = view.getVertexBySelection("Vertex%d" % i)
        except Exception:
            break
        if p is None:
            break
        cands.append(("Vertex%d" % i, FreeCAD.Vector(p.Point)))
        i += 1
    c0 = view.Source[0].Shape.BoundBox.Center        # 视图以形体包围盒中心为原点
    for q in pts3d:
        pp = view.projectPoint(q - c0) * float(view.Scale)
        best = min(cands, key=lambda c: (c[1].x - pp.x) ** 2 + (c[1].y - pp.y) ** 2)
        assert (best[1].x - pp.x) ** 2 + (best[1].y - pp.y) ** 2 < 1e-6, (q, pp, best)
        out.append(best[0])
    return out


def _new(doc, before, typ):
    return [o for o in doc.Objects if o.Name not in before and o.TypeId == typ]


# ---------------------------------------------------------------- 6.1
def test_first_and_third_angle_projection_from_ribbon():
    """标准三视图第一角：俯视在主视下面、左视在右边；命令区“第一角 / 第三角”切到第三角：俯视在上面、右视在右边；
    再切回第一角。轴测图（投影组里的 FrontTopRight）能加。"""
    from wenquest import drawing

    doc = new_doc("Proj")
    _plate(doc)
    page = _page(doc)
    g = drawing.standard_3_view(page)
    pump(1.0)

    def pos():
        doc.recompute()
        pump(0.5)
        return {v.Type: (float(v.X), float(v.Y)) for v in g.Views}

    p = pos()
    assert g.ProjectionType == "First angle"
    assert p["Top"][1] < p["Front"][1] and abs(p["Top"][0] - p["Front"][0]) < 1e-6
    assert p["Left"][0] > p["Front"][0] and abs(p["Left"][1] - p["Front"][1]) < 1e-6
    _select(g)
    _click("layout", "WQ_ProjectionAngle")
    p = pos()
    assert g.ProjectionType == "Third angle" and "Right" in p and "Left" not in p
    assert p["Top"][1] > p["Front"][1] and p["Right"][0] > p["Front"][0]
    _select(g)
    _click("layout", "WQ_ProjectionAngle")
    p = pos()
    assert g.ProjectionType == "First angle" and "Left" in p and "Right" not in p
    assert p["Top"][1] < p["Front"][1] and p["Left"][0] > p["Front"][0]
    g.addProjection("FrontTopRight")
    p = pos()
    iso = [v for v in g.Views if v.Type == "FrontTopRight"][0]
    from wenquest import cosmetic

    assert cosmetic._geometry_ready(iso, 10)
    circles = [e for e in iso.getVisibleEdges() if hasattr(e.Curve, "MajorRadius")]
    assert len(circles) >= 3                       # 轴测图里三个孔是椭圆


# ---------------------------------------------------------------- 6.2
def test_half_section_and_broken_out_section_from_ribbon():
    """管 Φ40 / Φ20 × 30 主视图半剖：剖切后体积 ¾·π(20² − 10²)·30 = 21205.750，剖到的面 300，打 45° 剖面线；
    板（一个 Φ8 孔在 (15, 25)）断裂剖视，区域 x 5–25、z 0–10，从前面挖 25：挖掉 5000 − 80π，剖到的面 200 − 80 = 120。"""
    import FreeCAD
    import Part

    from wenquest import drawviews

    V = FreeCAD.Vector
    doc = new_doc("Sec")
    tube = doc.addObject("Part::Feature", "Tube")
    tube.Shape = Part.makeCylinder(20, 30).cut(Part.makeCylinder(10, 30))
    tube.Placement.Base = V(0, 0, 0)
    doc.recompute()
    page = _page(doc)
    front = _view(page, tube, (0, -1, 0), scale=2.0)
    _select(front)
    _click("layout", "WQ_HalfSection")
    hs = [o for o in doc.Objects if o.Name.startswith("HalfSection") and o.TypeId == "TechDraw::DrawViewPart"]
    assert len(hs) == 1
    hs = hs[0]
    cut = hs.Source[0]
    assert abs(cut.Shape.Volume - 0.75 * math.pi * 300 * 30) < 1e-6
    faces = drawviews.cut_faces(hs)
    assert abs(sum(f.Area for f in faces) - 300) < 1e-6
    tags = hs.WQHatchTags
    assert len(tags) > 10 and not front.Visibility
    assert float(hs.Scale) == 2.0 and (float(hs.X), float(hs.Y)) == (150.0, 150.0)
    # 剖面线都在剖面里、45°
    segs = drawviews.hatch(hs)
    for a, b in segs:
        d = b - a
        assert abs(abs(d.x) - abs(d.z)) < 1e-6 and abs(d.y) < 1e-9
        m = (a + b) * 0.5
        assert min(f.distToShape(Part.Vertex(m))[0] for f in faces) < 1e-6
    # 零件改了：剖面跟着变（管长 30 → 40，剖面 400）
    tube.Shape = Part.makeCylinder(20, 40).cut(Part.makeCylinder(10, 40))
    cut.touch()
    doc.recompute()
    pump(1.0)
    assert abs(sum(f.Area for f in drawviews.cut_faces(hs)) - 400) < 1e-6

    plate = doc.addObject("Part::Feature", "Plate1")
    plate.Shape = Part.makeBox(80, 50, 10).cut(Part.makeCylinder(4, 10, V(15, 25, 0)))
    doc.recompute()
    pv = _view(page, plate, (0, -1, 0), x=300.0, y=100.0, name="PlateFront")
    drawviews.ASK["broken"] = lambda v: ((5.0, 25.0, 0.0, 10.0), 25.0)
    try:
        _select(pv)
        _click("layout", "WQ_BrokenOutSection")
    finally:
        drawviews.ASK["broken"] = drawviews._ask_broken
    bo = [o for o in doc.Objects if o.Name.startswith("BrokenOutSection")][0]
    removed = plate.Shape.Volume - bo.Source[0].Shape.Volume
    assert abs(removed - (5000 - 80 * math.pi)) < 1e-6
    assert abs(sum(f.Area for f in drawviews.cut_faces(bo)) - (200 - 80)) < 1e-6
    assert len(bo.WQHatchTags) > 3
    # 其余视图：全剖、局部视图（2 倍）都能建
    sec = doc.addObject("TechDraw::DrawViewSection", "Section")
    page.addView(sec)
    sec.BaseView = pv
    sec.Source = [plate]
    sec.SectionNormal = V(0, -1, 0)
    sec.Direction = V(0, -1, 0)
    sec.SectionOrigin = V(40, 25, 5)
    sec.X, sec.Y = 300, 200
    det = doc.addObject("TechDraw::DrawViewDetail", "Detail")
    page.addView(det)
    det.BaseView = pv
    det.Source = [plate]
    det.Direction = V(0, -1, 0)
    det.AnchorPoint = V(15, 5, 0)
    det.Radius = 8
    det.Scale = 2
    det.X, det.Y = 350, 250
    doc.recompute()
    from wenquest import cosmetic

    assert cosmetic._geometry_ready(sec, 10) and cosmetic._geometry_ready(det, 10)


# ---------------------------------------------------------------- 6.4、6.5
def test_chain_ordinate_chamfer_dimensions_and_hole_callout():
    """俯视图：链式 15、25、25、15（左边 → Φ8 → Φ20 → Φ8 → 右边）；坐标 15、40、65、80（从左边量）；
    孔标注“2× ⌀8 THRU”；右视图倒角尺寸 2 × 45°；公差 50 ± 0.1；Φ20 配合 H7 = +0.021 / 0（ISO 286-2）。"""
    import FreeCAD

    import TechDraw  # noqa: F401
    import importlib

    TaskHoleShaftFit = importlib.import_module("TechDrawTools.TaskHoleShaftFit")

    V = FreeCAD.Vector
    doc = new_doc("Dims")
    plate = _plate(doc)
    page = _page(doc)
    top = _view(page, plate, (0, 0, 1), x=150, y=180, name="Top")
    for x in (15, 40, 65):
        top.makeCosmeticVertex3d(V(x, 25, 10))
    doc.recompute()
    pump(0.5)
    # 左右两头用板的角点（y = 0 那条边上的两个角），x 坐标和 y=25 一样用
    names = _vertex_names(top, [V(0, 0, 10), V(15, 25, 10), V(40, 25, 10), V(65, 25, 10), V(80, 0, 10)])
    assert len(set(names)) == 5, names
    before = {o.Name for o in doc.Objects}
    _select(top, names)
    _click("annotate", "TechDraw_ExtensionCreateHorizChainDimension")
    dims = _new(doc, before, "TechDraw::DrawViewDimension")
    assert sorted(round(d.getRawValue(), 6) for d in dims) == [15, 15, 25, 25], [d.getRawValue() for d in dims]
    before = {o.Name for o in doc.Objects}
    _select(top, names)
    _click("annotate", "TechDraw_ExtensionCreateHorizCoordDimension")
    dims = _new(doc, before, "TechDraw::DrawViewDimension")
    assert sorted(round(d.getRawValue(), 6) for d in dims) == [15, 40, 65, 80]
    # 孔标注：点一个 Φ8 圆
    circ = [i for i, e in enumerate(top.getVisibleEdges()) if hasattr(e.Curve, "Radius") and abs(e.Curve.Radius - 4) < 1e-6]
    assert len(circ) == 2
    before = {o.Name for o in doc.Objects}
    _select(top, "Edge%d" % circ[0])
    _click("annotate", "WQ_HoleCallout")
    hc = _new(doc, before, "TechDraw::DrawViewDimension")
    assert len(hc) == 1 and abs(hc[0].getRawValue() - 8) < 1e-9
    assert hc[0].FormatSpec.startswith("2× ⌀") and hc[0].FormatSpec.endswith(" THRU")
    from wenquest import drawviews

    assert drawviews.callout_text(*drawviews.hole_info(top, "Edge%d" % circ[0])) == "2× ⌀8 THRU"
    c20 = [i for i, e in enumerate(top.getVisibleEdges()) if hasattr(e.Curve, "Radius") and abs(e.Curve.Radius - 10) < 1e-6]
    assert drawviews.callout_text(*drawviews.hole_info(top, "Edge%d" % c20[0])) == "⌀20 THRU"
    # 倒角尺寸：右视图里倒角那条斜线的两个端点
    right = _view(page, plate, (1, 0, 0), (0, 1, 0), x=320, y=180, name="Right")
    ch = _vertex_names(right, [V(80, 0, 8), V(80, 2, 10)])
    before = {o.Name for o in doc.Objects}
    _select(right, ch)
    _click("annotate", "TechDraw_ExtensionCreateHorizChamferDimension")
    cd = _new(doc, before, "TechDraw::DrawViewDimension")
    assert len(cd) == 1 and abs(cd[0].getRawValue() - 2) < 1e-9 and cd[0].FormatSpec.endswith("x45°")
    # 公差：宽 50 ± 0.1
    d50 = doc.addObject("TechDraw::DrawViewDimension", "W50")
    d50.Type = "DistanceY"
    vn = _vertex_names(top, [V(80, 0, 10), V(80, 50, 10)])
    d50.References2D = [(top, vn)]
    page.addView(d50)
    d50.EqualTolerance = True
    d50.OverTolerance = 0.1
    doc.recompute()
    assert abs(d50.getRawValue() - 50) < 1e-9 and abs(d50.OverTolerance.Value - 0.1) < 1e-12
    assert abs(d50.UnderTolerance.Value + 0.1) < 1e-12
    # 配合：Φ20 孔 H7 / 轴 g6（ISO 286-2，18–30 段：IT7 = 21 µm、IT6 = 13 µm、g 的上偏差 −7 µm）
    iso = TaskHoleShaftFit.ISO286()
    iso.calculate(20.0, "H", 7)
    assert [round(x, 6) for x in iso.getValues()] == [0.021, 0.0]
    iso.calculate(20.0, "g", 6)
    assert [round(x, 6) for x in iso.getValues()] == [-0.007, -0.020]


# ---------------------------------------------------------------- 6.7、6.8
def _scene_widgets(dialog_widget):
    """任务面板里画在图形场景上的控件（FreeCAD 的粗糙度对话框把输入框放在 QGraphicsScene 里）。"""
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    out = []
    for gv in dialog_widget.findChildren(W.QGraphicsView):
        try:
            items = gv.scene().items()
        except RuntimeError:
            continue
        for it in items:
            try:
                w = it.widget() if hasattr(it, "widget") else None
                if w is not None and w.isVisible():
                    out.append(w)
            except RuntimeError:            # 图纸场景里已删掉的控件
                pass
    return out


def test_surface_finish_and_weld_symbol():
    """命令区“表面粗糙度”：选视图 → 对话框选 Ra 3,2 → 符号放到视图上，文字写成 ISO 的“Ra 3,2”（FreeCAD 原来写成“Ra3, 2”，问渠改正）；
    焊接符号：引线上角焊、焊脚 5。"""
    import FreeCAD
    import FreeCADGui as Gui
    from PySide import QtGui

    from test_round15b_gui import _task_ok

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    doc = new_doc("Sym")
    plate = _plate(doc)
    page = _page(doc)
    front = _view(page, plate, (0, -1, 0), x=150, y=180, name="Front")
    before = {o.Name for o in doc.Objects}
    _select(front)
    _click("annotate", "TechDraw_SurfaceFinishSymbols")
    pump(1.0)
    dlg = Gui.Control.activeDialog()
    assert dlg
    mw = Gui.getMainWindow()
    combos = []
    for w in W.QApplication.allWidgets():          # 对话框把下拉框放在图形场景里（不是任务面板的子控件）
        try:
            if isinstance(w, W.QComboBox) and any(w.itemText(i).startswith("Ra") for i in range(w.count())):
                combos.append(w)
        except RuntimeError:
            pass
    assert combos
    cb = combos[0]
    k = [i for i in range(cb.count()) if cb.itemText(i).startswith("Ra3")][0]
    cb.setCurrentIndex(k)
    pump(0.3)
    _task_ok()
    pump(4.0)                                      # 命令区约 3 秒一次把粗糙度写法改成 ISO 的
    sym = [o for o in doc.Objects if o.Name not in before and o.TypeId == "TechDraw::DrawViewSymbol"]
    assert len(sym) == 1 and sym[0].Owner == front
    assert ">Ra 3,2<" in sym[0].Symbol and "Ra3, 2" not in sym[0].Symbol
    # 焊接符号：引线 + 焊接符号 + 箭头侧的角焊格（ISO 2553）
    import TechDraw  # noqa: F401

    lead = doc.addObject("TechDraw::DrawLeaderLine", "Leader")
    page.addView(lead)
    lead.LeaderParent = front
    lead.WayPoints = [FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(20, 15, 0), FreeCAD.Vector(40, 15, 0)]
    weld = doc.addObject("TechDraw::DrawWeldSymbol", "Weld")
    page.addView(weld)
    weld.Leader = lead
    tile = doc.addObject("TechDraw::DrawTileWeld", "Tile")
    tile.TileParent = weld
    tile.TileRow = 0
    tile.LeftText = "a5"
    # FreeCAD 自带的焊接符号只有 AWS、GOST 两套；角焊的三角形 ISO 2553 和 AWS 画法一样，用 AWS 的
    sym_dir = os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Symbols", "Welding", "AWS")
    fillet = [f for f in os.listdir(sym_dir) if f.lower().startswith("fillet")] if os.path.isdir(sym_dir) else []
    if fillet:
        tile.SymbolFile = os.path.join(sym_dir, fillet[0])
    doc.recompute()
    assert weld.Leader == lead and tile.TileParent == weld and tile.LeftText == "a5"
    assert fillet, "FreeCAD 自带焊接符号库里没有角焊"


def test_centerlines_center_marks_and_thread_lines():
    """Φ20 孔中心十字过 (40, 25)；两 Φ8 孔中心连线（两点中心线）过 (15, 25)、(65, 25)；
    M8 螺纹孔（Φ6.8 底孔）的装饰螺纹线：端视图约 3/4 圈细实线圆半径 4（大径），侧视图两条细线在 ±4；
    M8 小径 = 8 − 1.0825 × 1.25 = 6.647（ISO 68-1）。"""
    import FreeCAD
    import Part

    from wenquest import cosmetic
    from wenquest import thread as th

    V = FreeCAD.Vector
    doc = new_doc("CL")
    plate = _plate(doc)
    page = _page(doc)
    top = _view(page, plate, (0, 0, 1), x=150, y=180, name="Top")
    c0 = plate.Shape.BoundBox.Center
    edges = top.getVisibleEdges()
    big = [i for i, e in enumerate(edges) if hasattr(e.Curve, "Radius") and abs(e.Curve.Radius - 10) < 1e-6][0]
    n0 = len(top.CosmeticEdges) if "CosmeticEdges" in top.PropertiesList else 0
    _select(top, "Edge%d" % big)
    _click("annotate", "TechDraw_ExtensionCircleCenterLines")
    doc.recompute()
    pump(0.5)
    ces = list(top.CosmeticEdges)[n0:]
    assert len(ces) >= 2, len(ces)
    ctr = top.projectPoint(V(40, 25, 10) - c0)
    for ce in ces:                              # 十字的线都过孔心
        a, b = V(ce.Start), V(ce.End)
        a.y, b.y = -a.y, -b.y                   # 装饰线存的是 Y 朝下的坐标
        d = b - a
        t = (ctr - a).dot(d) / d.dot(d)
        assert ((a + d * t) - ctr).Length < 1e-6, (a, b, ctr)
    # 两点中心线：两个 Φ8 孔心（先放两个装饰点）
    for x in (15, 65):
        top.makeCosmeticVertex3d(V(x, 25, 10))
    doc.recompute()
    names = _vertex_names(top, [V(15, 25, 10), V(65, 25, 10)])
    _select(top, names)
    nc = len(top.CenterLines) if "CenterLines" in top.PropertiesList else 0
    tag = top.makeCenterLine(names, 2)          # 2 = 两点中心线
    doc.recompute()
    assert tag and len(top.CenterLines) == nc + 1
    # 螺纹：块上一个 Φ6.8 底孔，标 M8 内螺纹
    blk = doc.addObject("Part::Feature", "Tapped")
    blk.Shape = Part.makeBox(30, 30, 20).cut(Part.makeCylinder(3.4, 20, V(15, 15, 0)))
    doc.recompute()
    circ = [e for e in blk.Shape.Edges if hasattr(e.Curve, "Radius") and abs(e.Curve.Radius - 3.4) < 1e-9
            and abs(e.BoundBox.ZMax - 20) < 1e-9][0]
    ename = "Edge%d" % (blk.Shape.Edges.index(circ) + 1) if circ in blk.Shape.Edges else None
    ename = ename or ["Edge%d" % (i + 1) for i, e in enumerate(blk.Shape.Edges) if e.isSame(circ)][0]
    t = cosmetic.make(blk, ename, "M8x1.25", 15.0)
    doc.recompute()
    d, P = th.parse(t.Size)
    b = th.basic(d, P)
    assert (d, P) == (8.0, 1.25) and round(b["d1"], 3) == 6.647
    endv = _view(page, blk, (0, 0, 1), x=320, y=180, name="TapTop")
    side = _view(page, blk, (0, -1, 0), x=320, y=100, name="TapFront")
    tags_end = cosmetic.annotate_view(endv, [t])
    tags_side = cosmetic.annotate_view(side, [t])
    doc.recompute()
    arcs = [ce for ce in endv.CosmeticEdges if ce.Tag in tags_end]
    assert len(arcs) == 1 and abs(arcs[0].Radius - 4.0) < 1e-6        # 内螺纹端视：大径细实线圆
    lines = [ce for ce in side.CosmeticEdges if ce.Tag in tags_side]
    assert len(lines) == 3
    xs = sorted(round(abs(V(ce.Start).x - V(ce.End).x), 6) for ce in lines)
    assert xs == [0.0, 0.0, 8.0]                # 两条细线竖直，终止线横跨大径 8


# ---------------------------------------------------------------- 6.13
def test_export_pdf_and_dxf():
    """图纸导出 PDF：1 页、A3 横 420 × 297 mm；导出 DXF：有图线、有尺寸 80（主视图长 80 的尺寸）。"""
    import TechDraw

    from wenquest import drawing

    doc = new_doc("Exp")
    _plate(doc)
    page = _page(doc)
    drawing.standard_3_view(page)
    pump(1.0)
    g = [v for v in page.Views if v.TypeId == "TechDraw::DrawProjGroup"][0]
    front = [v for v in g.Views if v.Type == "Front"][0]
    from wenquest import cosmetic

    assert cosmetic._geometry_ready(front, 10)
    tmp = tempfile.mkdtemp()
    pdf = os.path.join(tmp, "p.pdf")
    import FreeCAD
    import TechDrawGui

    vn = _vertex_names(front, [FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(80, 0, 0)])
    dim = page.Document.addObject("TechDraw::DrawViewDimension", "L80")
    dim.Type = "DistanceX"
    dim.References2D = [(front, vn)]
    page.addView(dim)
    page.Document.recompute()
    assert abs(dim.getRawValue() - 80) < 1e-9
    pump(1.0)

    TechDrawGui.exportPageAsPdf(page, pdf)
    with open(pdf, "rb") as fh:
        data = fh.read()
    assert data.startswith(b"%PDF") and data.count(b"/Type /Page") - data.count(b"/Type /Pages") == 1
    import re

    box = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)", data)
    w, h = float(box.group(1)) / 72 * 25.4, float(box.group(2)) / 72 * 25.4
    assert abs(w - 420) < 1 and abs(h - 297) < 1, (w, h)
    dxf = os.path.join(tmp, "p.dxf")
    TechDraw.writeDXFPage(page, dxf)
    with open(dxf, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    assert "LINE" in text and "ENTITIES" in text
    assert "\n80\n" in text or "\n80.0\n" in text or ">80<" in text or "\n80.00\n" in text, "DXF 里没有尺寸 80"
