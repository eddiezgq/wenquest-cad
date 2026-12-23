"""移出断面命令（细则-对标SW-27 第 4 项，平缝机卡点 12）：只画切到的面，不画后面看得见的轮廓（GB/T 4458.6）。

FreeCAD 的剖视图没有“只画断面”的开关。这里在零件上切一片（文档里一个“断面”对象，不改零件），单独出一个视图：
45° 细实线剖面线、细点画线十字、上方标“A—A  2:1”；原视图上画剖切符号（粗短线 + 箭头 + 字母）。
零件改了，断面、剖面线跟着重算；圆的上下左右四个象限点加了点，能直接标尺寸。
剖切符号和标题挂在各自的视图上，视图移动时跟着走。
"""

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TYPE = "WQSectionSlice"
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # 不用 I、O，免得和 1、0 混
STROKE, ARROW, OUT = 5.0, 6.0, 2.0       # 粗短线长、箭头长、离轮廓的距离（图纸 mm）
CENTER_OVER = 2.0
VTX = "WQQuadrantTags"


class SectionSlice:
    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkList", "Sources", "Section", tr("被切的零件", "Parts"))
        obj.addProperty("App::PropertyVector", "Point", "Section", tr("剖切面上一点", "Point on the cutting plane"))
        obj.addProperty("App::PropertyVector", "Normal", "Section", tr("剖切面法向（朝观察者）", "Plane normal (towards the viewer)"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "")
        obj.WQType = TYPE
        obj.setEditorMode("WQType", 2)

    def execute(self, obj):
        import Part

        from . import drawviews

        n = V(obj.Normal)
        n.normalize()
        faces = slice_faces(drawviews._source_shape(obj.Sources), V(obj.Point), n)
        if not faces:
            raise ValueError(tr("剖切面没切到零件", "the cutting plane misses the part"))
        obj.Shape = Part.makeCompound(faces)
        for v in obj.InList:
            if v.isDerivedFrom("TechDraw::DrawViewPart") and drawviews.HATCH_TAGS in v.PropertiesList:
                drawviews._pending.add((v.Document.Name, v.Name))

    def dumps(self):
        return None

    def loads(self, state):
        return None


def slice_faces(shape, point, normal):
    """剖切面切到的面（带内孔）。用大平面和实体求交，内外轮廓不用自己分。"""
    import Part

    L = shape.BoundBox.DiagonalLength * 2 + 10
    x = normal.cross(V(0, 0, 1) if abs(normal.z) < 0.9 else V(1, 0, 0))
    x.normalize()
    y = normal.cross(x)
    c = shape.BoundBox.Center
    c = c - normal * (c - point).dot(normal)
    pl = Part.Face(Part.makePolygon([c + x * a * L + y * b * L for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))]))
    out = []
    for s in shape.Solids:
        out += s.common(pl).Faces
    return out


def used_letters(page):
    out = set()
    for o in page.Views:
        for name in ("WQSectionLetter", "SectionSymbol"):
            t = getattr(o, name, "")
            if t:
                out.add(t)
    return out


def next_letter(page):
    used = used_letters(page)
    return next((c for c in LETTERS if c not in used), "A")


def _frame(view):
    """视图的 u、v、n 和零件在 u、v 上的范围。"""
    from . import drawviews

    u, v, n = drawviews._axes(view.Direction, view.XDirection)
    shape = drawviews._source_shape(view.Source)
    return u, v, n, shape, _span(shape, u), _span(shape, v)


def _span(shape, d):
    from . import drawviews

    vs = [p.Point.dot(d) for e in shape.Edges for p in e.Vertexes]
    lo, hi = drawviews._extent(shape, d)
    return (min(vs), max(vs)) if vs and abs(d.x) + abs(d.y) + abs(d.z) > 1 + 1e-9 else (lo, hi)


def default_cut(view, sub=None):
    """(沿哪个方向 'u' / 'v', 离左端 / 下端多远)：选了边就从边的中点切，否则从长的方向的中间切。"""
    _u, _v, _n, _s, (u0, u1), (v0, v1) = _frame(view)
    along = "u" if u1 - u0 >= v1 - v0 else "v"
    L = (u1 - u0) if along == "u" else (v1 - v0)
    d = L / 2
    if sub and sub.startswith(("Edge", "Vertex")):
        try:
            i = int("".join(c for c in sub if c.isdigit()))
            if sub.startswith("Edge"):
                pts = [p.Point for p in view.getEdgeByIndex(i).Vertexes]
            else:
                pts = [view.getVertexByIndex(i).Point]
            m = sum((getattr(p, "x" if along == "u" else "y") for p in (pts[0], pts[-1]))) / 2
            d = min(max(m + L / 2, 0.0), L)
        except Exception:
            pass
    return along, d


def _mark_svg(letter, turn):
    """一端的剖切符号：粗短线 5、箭头 6、字母。画布 24 × 24 mm，中心就是粗短线的中点；turn = 'right'（看向右）或 'down'。"""
    if turn == "right":
        body = ('<path d="M12 {a} L12 {b}" stroke-width="0.7"/><path d="M12 12 L{e} 12" stroke-width="0.25"/>'
                '<path d="M{e} 12 l-3 -0.6 l0 1.2 z" fill="#000" stroke="none"/>').format(
                    a=12 - STROKE / 2, b=12 + STROKE / 2, e=12 + ARROW)
        tx, ty = 8.5, 13.8
    elif turn == "up":                               # 横着的剖切位置，往上看
        body = ('<path d="M{a} 12 L{b} 12" stroke-width="0.7"/><path d="M12 12 L12 {e}" stroke-width="0.25"/>'
                '<path d="M12 {e} l-0.6 3 l1.2 0 z" fill="#000" stroke="none"/>').format(
                    a=12 - STROKE / 2, b=12 + STROKE / 2, e=12 - ARROW)
        tx, ty = 12, 17.6
    else:
        body = ('<path d="M{a} 12 L{b} 12" stroke-width="0.7"/><path d="M12 12 L12 {e}" stroke-width="0.25"/>'
                '<path d="M12 {e} l-0.6 -3 l1.2 0 z" fill="#000" stroke="none"/>').format(
                    a=12 - STROKE / 2, b=12 + STROKE / 2, e=12 + ARROW)
        tx, ty = 12, 9.5
    return ('<?xml version="1.0" encoding="UTF-8"?><svg xmlns="http://www.w3.org/2000/svg" width="24mm" height="24mm" '
            'viewBox="0 0 24 24"><g fill="none" stroke="#000">{}</g><text x="{}" y="{}" font-size="5" font-family="osifont" '
            'text-anchor="middle" fill="#000">{}</text></svg>').format(body, tx, ty, letter)


def add_removed_section(view, along=None, distance=None, scale=None, letter=None, xy=None):
    """在 view 上 distance（从左端 / 下端量，零件 mm）处切一刀。返回断面视图。"""
    from . import cosmetic, drawviews

    doc = view.Document
    page = drawviews._page_of(view)
    a0, d0 = default_cut(view)
    along = along or a0
    distance = d0 if distance is None else float(distance)
    u, v, n, shape, (u0, u1), (v0, v1) = _frame(view)
    letter = letter or next_letter(page)
    k = drawviews._scale_of(view)
    scale = float(scale or k)
    c = shape.BoundBox.Center
    if along == "u":     # 从左往右看（第一角左视图的看法），断面里的上还是上
        point, normal, xdir = c + u * (u0 + distance - c.dot(u)), u * -1, n
    else:                # 从上往下看
        point, normal, xdir = c + v * (v0 + distance - c.dot(v)), v, u
    if not slice_faces(shape, point, normal):
        raise ValueError(tr("剖切面没切到零件", "the cutting plane misses the part"))
    sl = doc.addObject("Part::FeaturePython", "SectionSlice")
    SectionSlice(sl)
    if FreeCAD.GuiUp:
        sl.ViewObject.Proxy = 0
    sl.Sources, sl.Point, sl.Normal = list(view.Source), point, normal
    sl.Label = tr("断面 {}—{}", "Section {}-{}").format(letter, letter)
    doc.recompute()
    if FreeCAD.GuiUp:
        sl.ViewObject.Visibility = False
    cut = doc.addObject("TechDraw::DrawViewPart", "RemovedSection")
    cut.addProperty("App::PropertyString", "WQSectionLetter", "WenQuest", tr("断面字母", "Section letter"))
    cut.WQSectionLetter = letter
    page.addView(cut)
    cut.Source = [sl]
    cut.Direction, cut.XDirection = normal, xdir
    cut.ScaleType, cut.Scale = "Custom", scale
    cut.Label = tr("移出断面 {}—{}", "Removed Section {}-{}").format(letter, letter)
    bx, by = drawviews._page_xy(view)
    H = _span(sl.Shape, v if along == "u" else n)
    size = (H[1] - H[0]) * scale
    if xy is None:
        W = _span(sl.Shape, n if along == "u" else u)
        xy = _free_place(page, view, cut, along, (W[1] - W[0]) * scale, size,
                         bx + (u0 + distance - (u0 + u1) / 2) * k if along == "u" else bx,
                         by + (v0 + distance - (v0 + v1) / 2) * k if along == "v" else by)
    cut.X, cut.Y = xy
    doc.recompute()
    cosmetic._geometry_ready(cut)
    drawviews.hatch(cut)
    drawviews.watch()
    _quadrants(cut)
    _centre_cross(cut)
    # 标题
    cap = doc.addObject("TechDraw::DrawViewAnnotation", "SectionCaption")
    cap.Text = ["{0}—{0}  {1}".format(letter, _ratio(scale)) if abs(scale - k) > 1e-9 else "{0}—{0}".format(letter)]
    page.addView(cap)
    cap.TextSize = 5.0
    cap.Owner = cut
    cap.X, cap.Y = 0.0, size / 2 + 8.0
    # 剖切符号，挂在原视图上
    for i in (0, 1):
        s = doc.addObject("TechDraw::DrawViewSymbol", "CutMark")
        s.Label = tr("剖切符号 {}", "Cut mark {}").format(letter)
        s.Symbol = _mark_svg(letter, "right" if along == "u" else "down")
        page.addView(s)
        s.Owner = view
        off = OUT + STROKE / 2
        if along == "u":
            s.X = (u0 + distance - (u0 + u1) / 2) * k
            s.Y = ((v1 - v0) / 2 * k + off) * (1 if i == 0 else -1)
        else:
            s.Y = (v0 + distance - (v0 + v1) / 2) * k
            s.X = ((u1 - u0) / 2 * k + off) * (1 if i == 0 else -1)
    doc.recompute()
    return cut


CLEAR = 12.0     # 断面和别的视图之间至少留多少（图纸 mm）；原视图周围还有尺寸，多留


def _view_boxes(page, skip):
    """图纸上各零件视图占的矩形（左, 下, 右, 上）。"""
    from . import cosmetic, drawviews

    out = []
    for v in cosmetic._part_views(page):
        if v == skip or not v.Source:
            continue
        try:
            _u, _v, _n, _s, (a0, a1), (b0, b1) = _frame(v)
            k = drawviews._scale_of(v)
            x, y = drawviews._page_xy(v)
        except Exception:
            continue
        w, h = (a1 - a0) * k / 2, (b1 - b0) * k / 2
        out.append((v, x - w, y - h, x + w, y + h))
    return out


def _free_place(page, view, cut, along, w, h, x, y):
    """放在剖切位置的延长线上（GB/T 4458.6），从原视图往下（或往右）找第一处不压别的视图的地方；没有就往上（往左）找。"""
    boxes = _view_boxes(page, cut)
    base = next(b for b in boxes if b[0] == view)
    W, H = float(page.PageWidth), float(page.PageHeight)
    half = (h if along == "u" else w) / 2
    limit = (30.0, (H if along == "u" else W) - 20.0)

    from . import bom

    corner = bom._titleblock_top(page)

    def free(px, py):
        if corner is not None and px + w / 2 > corner[0] - 5.0 and py - h / 2 < corner[1] + 5.0:
            return False                              # 标题栏
        for v, l, b, r, t in boxes:
            m = 25.0 if v == view else CLEAR
            if px + w / 2 > l - m and px - w / 2 < r + m and py + h / 2 + 12.0 > b - m and py - h / 2 < t + m:
                return False
        return True

    for sign in ((-1, 1) if along == "u" else (1, -1)):
        pos = (base[2] if sign < 0 else base[4]) if along == "u" else (base[1] if sign < 0 else base[3])
        pos += sign * (25.0 + half)
        while limit[0] + half <= pos <= limit[1] - half:
            p = (x, pos) if along == "u" else (pos, y)
            if free(*p):
                return p
            pos += sign * 5.0
    return (x, base[2] - 40.0 - half) if along == "u" else (base[3] + 40.0 + half, y)


def _ratio(s):
    return "{:g}:1".format(round(s, 4)) if s >= 1 else "1:{:g}".format(round(1 / s, 4))


def _circles(shape):
    return [e for e in shape.Edges if e.Curve.TypeId == "Part::GeomCircle"]


def _quadrants(view):
    """圆弧上的上下左右四点（弧上确实有的）加装饰点：标“平面到圆底 9.5”这类尺寸要用。"""
    import Part

    if VTX not in view.PropertiesList:
        view.addProperty("App::PropertyStringList", VTX, "WenQuest", tr("圆的象限点", "Circle quadrant points"))
        view.setEditorMode(VTX, 2)
    for t in getattr(view, VTX):
        try:
            view.removeCosmeticVertex(t)
        except Exception:
            pass
    from . import drawviews, modelitems

    u, v, _n = drawviews._axes(view.Direction, view.XDirection)
    vmap = modelitems.ViewMap(view, view.Source[0].Shape)
    tags, done = [], []
    for e in _circles(view.Source[0].Shape):
        for d in (u, u * -1, v, v * -1):
            p = e.Curve.Center + d * e.Curve.Radius
            if e.distToShape(Part.Vertex(p))[0] < 1e-6 and vmap.vertex(p)[0] is None \
                    and all((p - q).Length > 1e-6 for q in done):
                done.append(p)                       # makeCosmeticVertex3d 的 y 是反的（FreeCAD 1.1.4），用平面坐标
                tags.append(view.makeCosmeticVertex(vmap.to_view(p)))
    setattr(view, VTX, [t for t in tags if t])
    return tags


def _centre_cross(view):
    """最大的那个圆画十字细点画线。"""
    from . import axislines, drawviews

    cs = _circles(view.Source[0].Shape)
    if not cs:
        return 0
    e = max(cs, key=lambda x: x.Curve.Radius)
    whole = sum(x.LastParameter - x.FirstParameter for x in cs             # 同一个圆常被接缝分成几段
                if abs(x.Curve.Radius - e.Curve.Radius) < 1e-6 and (x.Curve.Center - e.Curve.Center).Length < 1e-6)
    if whole < axislines.MIN_ANGLE:
        return 0
    if axislines.TAGS not in view.PropertiesList:
        view.addProperty("App::PropertyStringList", axislines.TAGS, "WenQuest", tr("问渠画的轴线", "WenQuest axis lines"))
        view.setEditorMode(axislines.TAGS, 2)
    k = float(view.Scale)
    u, v, _n = drawviews._axes(view.Direction, view.XDirection)
    r = e.Curve.Radius + CENTER_OVER / k
    tags = []
    for d in (u, v):
        tags += axislines._draw(view, e.Curve.Center - d * r, e.Curve.Center + d * r, k)
    setattr(view, axislines.TAGS, [t for t in tags if t])
    return len(tags)


def _picked():
    """选中的视图和其中的边 / 点。"""
    import FreeCADGui as Gui

    for s in Gui.Selection.getSelectionEx():
        o = s.Object
        if o.isDerivedFrom("TechDraw::DrawViewPart") and not o.isDerivedFrom("TechDraw::DrawViewSection"):
            return o, next((x for x in s.SubElementNames if x.startswith(("Edge", "Vertex"))), None)
    return None, None


class RemovedSectionDialog:
    SCALES = (0.5, 1.0, 2.0, 2.5, 4.0, 5.0, 10.0)

    def __init__(self, view, sub=None):
        import FreeCADGui as Gui

        from . import drawviews

        try:
            from PySide import QtWidgets
        except ImportError:
            from PySide import QtGui as QtWidgets

        _u, _v, _n, _s, (u0, u1), (v0, v1) = _frame(view)
        self.len = {"u": u1 - u0, "v": v1 - v0}
        along, dist = default_cut(view, sub)
        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_RemovedSectionDialog")
        d.setWindowTitle(tr("移出断面", "Removed Section"))
        f = QtWidgets.QFormLayout(d)
        self.along = QtWidgets.QComboBox()
        self.along.addItem(tr("横着量（从左端）", "Along the width, from the left"), "u")
        self.along.addItem(tr("竖着量（从下端）", "Along the height, from the bottom"), "v")
        self.along.setCurrentIndex(0 if along == "u" else 1)
        f.addRow(tr("剖切位置", "Position"), self.along)
        self.dist = QtWidgets.QDoubleSpinBox()
        self.dist.setDecimals(3)
        self.dist.setRange(0.0, max(self.len.values()))
        self.dist.setSuffix(" mm")
        self.dist.setValue(dist)
        f.addRow(tr("离端面", "Distance"), self.dist)
        self.scale = QtWidgets.QComboBox()
        k = drawviews._scale_of(view)
        for s in sorted(set(self.SCALES) | {k}):
            self.scale.addItem(_ratio(s), s)
        self.scale.setCurrentIndex(self.scale.findData(k))
        f.addRow(tr("断面比例", "Scale"), self.scale)
        self.letter = QtWidgets.QLineEdit(next_letter(drawviews._page_of(view)))
        self.letter.setMaxLength(1)
        f.addRow(tr("字母", "Letter"), self.letter)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("确定", "OK"))
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)

    def values(self):
        return {"along": self.along.currentData(), "distance": self.dist.value(), "scale": self.scale.currentData(),
                "letter": self.letter.text().strip().upper() or None}


class RemovedSectionCommand:
    def GetResources(self):
        return {"MenuText": tr("移出断面", "Removed Section"),
                "ToolTip": tr("选一个视图（或其中一条边），再点：在这里切一刀，只画切到的面，带剖面线和 A—A 标题",
                              "Select a view, or an edge in it: cut there and draw only the cut face, hatched and labelled"),
                "Pixmap": "TechDraw_SectionView"}

    def IsActive(self):
        return _picked()[0] is not None

    def Activated(self):
        view, sub = _picked()
        if view is None:
            return None
        dlg = RemovedSectionDialog(view, sub)

        def done(result):
            if not result:
                return
            doc = view.Document
            doc.openTransaction(tr("移出断面", "Removed Section"))
            try:
                add_removed_section(view, **dlg.values())
                doc.commitTransaction()
            except ValueError as e:
                doc.abortTransaction()
                FreeCAD.Console.PrintError(str(e) + "\n")

        dlg.dlg.finished.connect(done)
        dlg.dlg.open()
        return dlg
