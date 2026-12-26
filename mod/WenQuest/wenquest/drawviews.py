"""工程图补缺（细则-对标SW-17，对标表 6.1、6.2、6.4）：第一角 / 第三角切换、半剖视图、断裂剖视、孔标注。

- 第一角 / 第三角（ISO 128-30 / ISO 5456-2）：改图纸上投影组的投影方式。第一角是主、俯（下）、左（右）；
  第三角是主、俯（上）、右（右），切换时左视图换成右视图（SolidWorks 的标准三视图也是这样）。
- 半剖视图、断裂剖视（ISO 128-40 / 128-44）：FreeCAD 的剖视图只能整个剖开。这里在零件上做一个“剖切后的形体”对象
  （不改零件），按选的视图挖掉一块：半剖挖掉朝观察者那一半的右边一半（到对称面）；断裂剖视挖掉视图里一个矩形区域、
  从最前面挖到给定深度。再用这个形体出一个同方向、同比例、同位置的视图替掉原视图，剖到的面打 45° 细实线剖面线
  （ISO 128-50，图纸上间距 3 mm）。零件改了，形体和剖面线跟着重算。
- 孔标注（ISO 129-1）：选视图里一个圆，数视图里同直径的圆有几个，看零件里这个孔是不是穿透，标“2× ⌀8 THRU”
  或“⌀8 ↧10”（深度）。
"""

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
HATCH_MM = 3.0          # 剖面线在图纸上的间距
THIN = 0.25
HATCH_TAGS = "WQHatchTags"


# ---------------------------------------------------------------- 第一角 / 第三角
def proj_groups(page):
    return [v for v in page.Views if v.TypeId == "TechDraw::DrawProjGroup"]


def set_projection(page, kind):
    """kind：'First angle' 或 'Third angle'。第三角把左视图换成右视图，第一角反过来。"""
    if kind not in ("First angle", "Third angle"):
        raise ValueError(kind)
    doc = page.Document
    for g in proj_groups(page):
        g.ProjectionType = kind
        have = {v.Type: v for v in g.Views}
        old, new = ("Left", "Right") if kind == "Third angle" else ("Right", "Left")
        if old in have and new not in have:
            g.removeProjection(old)
            g.addProjection(new)
    try:
        page.ProjectionType = kind
    except Exception:
        pass
    _swap_symbol(page, kind)
    doc.recompute()
    return kind


def _swap_symbol(page, kind):
    """ISO 图框上印着投影符号：换投影方式时换成另一张模板，填好的字留着。"""
    from . import gbsheets

    t = page.Template
    old = gbsheets._base(page)
    new = old.replace("FirstAngle", "ThirdAngle") if kind == "Third angle" else old.replace("ThirdAngle", "FirstAngle")
    if not old.startswith("ISO_") or new == old:
        return
    texts = dict(t.EditableTexts)
    t.Template = gbsheets.path(new)
    page.Document.recompute()
    t.EditableTexts = {k: texts.get(k, v) for k, v in dict(t.EditableTexts).items()}


def projection_of(page):
    gs = proj_groups(page)
    return gs[0].ProjectionType if gs else None


class ProjectionAngleCommand:
    def GetResources(self):
        return {"MenuText": tr("第一角 / 第三角", "First / Third Angle"),
                "ToolTip": tr("切换图纸的投影方式：第一角（俯视在下、左视在右）↔ 第三角（俯视在上、右视在右）",
                              "Switch the sheet between first-angle and third-angle projection")}

    def IsActive(self):
        from . import drawing

        p = drawing.active_page()
        return p is not None and bool(proj_groups(p))

    def Activated(self):
        from . import drawing

        p = drawing.active_page()
        cur = projection_of(p)
        return set_projection(p, "Third angle" if cur == "First angle" else "First angle")


# ---------------------------------------------------------------- 半剖、断裂剖视
def _axes(direction, xdir):
    """视图的 (右 u, 上 v, 朝观察者 n)。"""
    n = V(direction)
    n.normalize()
    u = V(xdir)
    u = u - n * u.dot(n)
    u.normalize()
    v = n.cross(u)
    return u, v, n


def _source_shape(srcs):
    import Part

    shapes = []
    for s in srcs:
        t = s.getLinkedObject(True) if hasattr(s, "getLinkedObject") else s
        sh = t.Shape.copy()
        if hasattr(s, "getGlobalPlacement") and t is s:
            sh.Placement = s.getGlobalPlacement()
        shapes.append(sh)
    return shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)


def _extent(shape, d):
    """形体沿方向 d 的最小、最大投影。"""
    vs = [p.Point.dot(d) for p in shape.Vertexes]
    bb = shape.BoundBox
    corners = [V(x, y, z) for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax) for z in (bb.ZMin, bb.ZMax)]
    vs += [c.dot(d) for c in corners]
    return min(vs), max(vs)


def cut_tool(shape, direction, xdir, mode, region=None, depth=None):
    """要挖掉的那块（一个盒子）。mode：'Half'（右半、朝观察者那一半，到对称面）或 'BrokenOut'
    （region = (u0, u1, v0, v1) 视图坐标里的矩形，从最前面挖深 depth）。"""
    import Part

    u, v, n = _axes(direction, xdir)
    big = shape.BoundBox.DiagonalLength * 2 + 10
    c = shape.BoundBox.Center
    nmin, nmax = _extent(shape, n)
    if mode == "Half":
        u0, u1 = c.dot(u), c.dot(u) + big
        v0, v1 = c.dot(v) - big, c.dot(v) + big
        n0, n1 = c.dot(n), nmax + 1
    elif mode == "BrokenOut":
        u0, u1, v0, v1 = region
        n0, n1 = nmax - depth, nmax + 1
    else:
        raise ValueError(mode)
    org = u * u0 + v * v0 + n * n0
    box = Part.makeBox(u1 - u0, v1 - v0, n1 - n0)
    box.Placement = FreeCAD.Placement(org, FreeCAD.Rotation(u, v, n, "ZXY"))
    return box


class CutShape:
    """剖切后的形体（工程图用，不改零件）。"""

    TYPE = "WQCutShape"

    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkList", "Sources", "Section", tr("被剖的零件", "Parts"))
        obj.addProperty("App::PropertyEnumeration", "Mode", "Section", tr("半剖 / 断裂剖视", "Half / broken-out"))
        obj.Mode = ["Half", "BrokenOut"]
        obj.addProperty("App::PropertyVector", "Direction", "Section", tr("视图方向（朝观察者）", "View direction"))
        obj.addProperty("App::PropertyVector", "XDirection", "Section", tr("视图的右方向", "View x direction"))
        obj.addProperty("App::PropertyFloatList", "Region", "Section",
                        tr("断裂剖视的区域 u0, u1, v0, v1（视图坐标，mm）", "Broken-out region u0,u1,v0,v1"))
        obj.addProperty("App::PropertyDistance", "Depth", "Section", tr("断裂剖视从最前面挖多深", "Broken-out depth"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "")
        obj.WQType = self.TYPE
        obj.setEditorMode("WQType", 2)

    def execute(self, obj):
        shape = _source_shape(obj.Sources)
        tool = cut_tool(shape, obj.Direction, obj.XDirection, obj.Mode,
                        tuple(obj.Region) if obj.Mode == "BrokenOut" else None,
                        float(obj.Depth) if obj.Mode == "BrokenOut" else None)
        obj.Shape = shape.cut(tool)
        for v in obj.InList:                     # 视图跟着重画剖面线
            if v.isDerivedFrom("TechDraw::DrawViewPart") and HATCH_TAGS in v.PropertiesList:
                _pending.add((v.Document.Name, v.Name))

    def dumps(self):
        return None

    def loads(self, state):
        return None


_pending = set()


def cut_faces(view):
    """剖到的、朝观察者的面（三维）：在剖切形体上、法向是视图方向、但不在原零件表面上的平面。"""
    cut = view.Source[0]
    if getattr(cut, "WQType", "") == "WQSectionSlice":      # 移出断面：整片都是切到的面
        return list(cut.Shape.Faces)
    src = _source_shape(cut.Sources)
    u, v, n = _axes(view.Direction, view.XDirection)
    out = []
    for f in cut.Shape.Faces:
        if "Plane" not in f.Surface.TypeId:
            continue
        nf = f.normalAt(*_mid(f))
        if abs(abs(nf.dot(n)) - 1) > 1e-9:
            continue
        c = _inner_point(f)
        if src.distToShape(_vertex(c))[0] < 1e-7 and _on_surface(src, c):
            continue
        out.append(f)
    return out


def _mid(f):
    u0, u1, v0, v1 = f.ParameterRange
    return (u0 + u1) / 2, (v0 + v1) / 2


def _inner_point(f):
    """面里面的一点。形心不行：L 形、带大孔的面形心落在面外，会把原来的侧面当成剖出来的面打上剖面线。"""
    pts, tris = f.tessellate(1.0)
    if not tris:
        return f.CenterOfMass
    a, b, c = max(tris, key=lambda t: (pts[t[1]] - pts[t[0]]).cross(pts[t[2]] - pts[t[0]]).Length)
    return (pts[a] + pts[b] + pts[c]) * (1.0 / 3)


def _vertex(p):
    import Part

    return Part.Vertex(p)


def _on_surface(shape, p):
    """p 是不是在原零件的某个面上（不是剖出来的面）。"""
    for f in shape.Faces:
        if f.distToShape(_vertex(p))[0] < 1e-7:
            return True
    return False


def hatch(view):
    """给视图里剖到的面打剖面线（45° 细实线，图纸上间距 3 mm）。返回三维线段 [(p, q)]。"""
    import Part

    from . import cosmetic

    if getattr(view.Source[0], "WQType", "") == "WQAsmSection":
        from . import asmsection

        return asmsection.hatch(view)
    if HATCH_TAGS not in view.PropertiesList:
        view.addProperty("App::PropertyStringList", HATCH_TAGS, "WenQuest", tr("问渠画的剖面线", "WenQuest hatch lines"))
        view.setEditorMode(HATCH_TAGS, 2)
    for t in getattr(view, HATCH_TAGS):
        try:
            view.removeCosmeticEdge(t)
        except Exception:
            pass
    if not cosmetic._geometry_ready(view):
        return []
    u, v, n = _axes(view.Direction, view.XDirection)
    faces = cut_faces(view)
    size = max((f.BoundBox.DiagonalLength for f in faces), default=0.0) * float(view.Scale)
    step = (HATCH_MM if size > 40 else HATCH_MM / 2) / float(view.Scale)   # 小断面打密一点，不然只有几条线
    d1 = (u + v)
    d1.normalize()
    perp = (u - v)
    perp.normalize()
    segs, tags = [], []
    for f in faces:
        bb = f.BoundBox
        c = f.CenterOfMass
        R = bb.DiagonalLength
        k = int(R / step) + 1
        for i in range(-k, k + 1):
            p = c + perp * (i * step)
            line = Part.makeLine(p - d1 * R, p + d1 * R)
            com = f.common(line)
            for e in com.Edges:
                a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
                if (b - a).Length < 1e-6:
                    continue
                segs.append((a, b))
                tags.append(view.makeCosmeticLine3D(a, b, 1, THIN))
    setattr(view, HATCH_TAGS, [t for t in tags if t])
    view.Document.recompute()
    return segs


def section_view(base, mode, region=None, depth=None):
    """在 base 视图位置放一个半剖 / 断裂剖视视图（原视图藏起来）。返回 (视图, 剖切形体)。"""
    doc = base.Document
    page = _page_of(base)
    cut = doc.addObject("Part::FeaturePython", "HalfSectionShape" if mode == "Half" else "BrokenOutShape")
    CutShape(cut)
    if FreeCAD.GuiUp:
        cut.ViewObject.Proxy = 0
    cut.Sources = list(base.Source)
    cut.Mode = mode
    cut.Direction = base.Direction
    cut.XDirection = base.XDirection
    if mode == "BrokenOut":
        cut.Region = list(region)
        cut.Depth = depth
    cut.Label = tr("半剖形体", "Half-section shape") if mode == "Half" else tr("断裂剖视形体", "Broken-out shape")
    doc.recompute()
    if FreeCAD.GuiUp:
        cut.ViewObject.Visibility = False
    view = doc.addObject("TechDraw::DrawViewPart", "HalfSection" if mode == "Half" else "BrokenOutSection")
    page.addView(view)
    view.Source = [cut]
    view.Direction = base.Direction
    view.XDirection = base.XDirection
    view.ScaleType = "Custom"
    view.Scale = _scale_of(base)
    x, y = _page_xy(base)
    view.X, view.Y = x, y
    view.Label = tr("半剖视图", "Half Section") if mode == "Half" else tr("断裂剖视", "Broken-out Section")
    doc.recompute()
    base.Visibility = False
    hatch(view)
    watch()
    return view, cut


def _page_of(view):
    for o in view.InList:
        if o.TypeId == "TechDraw::DrawPage":
            return o
        if o.TypeId == "TechDraw::DrawProjGroup":
            return _page_of(o)
    raise ValueError(tr("视图不在图纸上", "the view is not on a sheet"))


def _scale_of(view):
    for o in view.InList:
        if o.TypeId == "TechDraw::DrawProjGroup":
            return float(o.Scale)
    return float(view.Scale)


def _page_xy(view):
    x, y = float(view.X), float(view.Y)
    for o in view.InList:
        if o.TypeId == "TechDraw::DrawProjGroup":
            return float(o.X) + x, float(o.Y) + y
    return x, y


class _Observer:
    """文档重算完：剖切形体重算过的，重画对应视图的剖面线（零件改了剖面线跟着变）。
    只在放了半剖 / 断裂剖视之后才挂上，只用“文档重算完”这一个通知。"""

    busy = False

    def slotRecomputedDocument(self, doc):
        if _Observer.busy or not _pending:
            return
        _Observer.busy = True
        try:
            refresh_pending()
        finally:
            _Observer.busy = False


def fix_roughness_text(svg):
    import re

    return re.sub(r">Ra(\d+), (\d+)<", r">Ra \1,\2<", re.sub(r">Ra(\d+)<", r">Ra \1<", svg))


def fix_page_symbols(page):
    """FreeCAD 的表面粗糙度符号（ISO）把 Ra 3,2 写成“Ra3, 2”（逗号后多一个空格、Ra 后少一个空格）：
    改成 ISO 21920-1 / 1302 的写法“Ra 3,2”。命令区每 3 秒一次（和标题栏自动填一起）、放符号后也调。
    （不用文档观察者盯每次属性改动：12-09 服务器上装了全局观察者后程序崩了。）"""
    n = 0
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewSymbol":
            fixed = fix_roughness_text(o.Symbol)
            if fixed != o.Symbol:
                o.Symbol = fixed
                n += 1
    return n


_OBS = None


def watch():
    global _OBS
    if _OBS is None:
        _OBS = _Observer()
        FreeCAD.addDocumentObserver(_OBS)


def refresh_pending():
    """剖切形体重算后，重画对应视图的剖面线。"""
    done = list(_pending)
    _pending.clear()
    for dn, vn in done:
        doc = FreeCAD.getDocument(dn) if dn in FreeCAD.listDocuments() else None
        v = doc.getObject(vn) if doc else None
        if v is not None:
            hatch(v)
            if getattr(v.Source[0], "WQType", "") == "WQSectionSlice":
                from . import removedsection

                removedsection._quadrants(v)
    return len(done)


def _selected_view():
    import FreeCADGui as Gui

    for o in Gui.Selection.getSelection():
        if o.isDerivedFrom("TechDraw::DrawViewPart") and not o.isDerivedFrom("TechDraw::DrawViewSection"):
            return o
    return None


def _ask_broken(view):
    """断裂剖视：问区域（视图坐标里的矩形，mm）和深度。"""
    from PySide import QtGui

    import FreeCADGui as Gui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    txt, ok = W.QInputDialog.getText(
        Gui.getMainWindow(), tr("断裂剖视", "Broken-out Section"),
        tr("区域 左, 右, 下, 上（视图里的零件坐标，mm），深度（从最前面挖多深）：",
           "Region left, right, bottom, top (mm in the view), depth:"), text="0, 20, 0, 10, 10")
    if not ok:
        return None
    vals = [float(x) for x in txt.replace("，", ",").split(",")]
    return tuple(vals[:4]), vals[4]


ASK = {"broken": _ask_broken}


class HalfSectionCommand:
    def GetResources(self):
        return {"MenuText": tr("半剖视图", "Half Section"),
                "ToolTip": tr("选一个视图：对称零件剖开右边一半（到对称面），剖到的面打剖面线",
                              "Select a view: section the right half up to the plane of symmetry")}

    def IsActive(self):
        return _selected_view() is not None

    def Activated(self):
        return section_view(_selected_view(), "Half")[0]


class BrokenOutCommand:
    def GetResources(self):
        return {"MenuText": tr("断裂剖视", "Broken-out Section"),
                "ToolTip": tr("选一个视图：在一块矩形区域里从最前面往里挖到给定深度，露出里面，剖到的面打剖面线",
                              "Select a view: cut away a rectangular region to a depth")}

    def IsActive(self):
        return _selected_view() is not None

    def Activated(self):
        v = _selected_view()
        a = ASK["broken"](v)
        if a is None:
            return None
        return section_view(v, "BrokenOut", a[0], a[1])[0]


# ---------------------------------------------------------------- 孔标注
def _source_solid(view):
    return _source_shape(view.Source)


def hole_info(view, edge_name):
    """(直径, 同径孔个数, 深度或 None=穿透)：按视图里这个圆找零件里的孔。"""
    e = view.getEdgeBySelection(edge_name)
    r_page = e.Curve.Radius
    scale = float(_scale_of(view))
    r = r_page / scale
    circles = [x for x in view.getVisibleEdges() if hasattr(x.Curve, "Radius") and x.Closed]
    n = sum(1 for x in circles if abs(x.Curve.Radius - r_page) < 1e-6)
    shape = _source_solid(view)
    u, vv, dn = _axes(view.Direction, view.XDirection)
    nmin, nmax = _extent(shape, dn)
    deepest = None
    for f in shape.Faces:
        s = f.Surface
        if "Cylinder" not in s.TypeId or abs(s.Radius - r) > 1e-6:
            continue
        if abs(abs(V(s.Axis).dot(dn)) - 1) > 1e-9:
            continue
        lo, hi = _extent(f, dn)
        if deepest is None or (hi - lo) > deepest[1] - deepest[0]:
            deepest = (lo, hi)
    if deepest is None:
        raise ValueError(tr("零件里没找到这个孔", "no matching hole in the part"))
    through = abs(deepest[0] - nmin) < 1e-6 and abs(deepest[1] - nmax) < 1e-6
    return 2 * r, n, None if through else deepest[1] - deepest[0]


def _num(x):
    return ("{:.3f}".format(x)).rstrip("0").rstrip(".")


def callout_text(d, n, depth):
    t = ("{}× ".format(n) if n > 1 else "") + "⌀" + _num(d)
    return t + (" THRU" if depth is None else " ↧" + _num(depth))


def hole_callout(view, edge_name):
    """在视图里那个圆上标孔标注（直径尺寸 + 个数 + 穿透 / 深度）。返回尺寸对象。"""
    import TechDraw  # noqa: F401

    d, n, depth = hole_info(view, edge_name)
    doc = view.Document
    dim = doc.addObject("TechDraw::DrawViewDimension", "HoleCallout")
    dim.Type = "Diameter"
    dim.References2D = [(view, edge_name)]
    head = ("{}× ".format(n) if n > 1 else "")
    tail = " THRU" if depth is None else " ↧" + _num(depth)
    dim.FormatSpec = head + "⌀%.4w" + tail
    page = _page_of(view)
    page.addView(dim)
    dim.Label = tr("孔标注", "Hole Callout")
    doc.recompute()
    return dim


class HoleCalloutCommand:
    def GetResources(self):
        return {"MenuText": tr("孔标注", "Hole Callout"),
                "ToolTip": tr("选视图里孔的一个圆：标“个数 × 直径 穿透 / 深度”（同直径的孔数一起）",
                              "Select a hole circle in a view: count × diameter, THRU or depth")}

    def _sel(self):
        import FreeCADGui as Gui

        for s in Gui.Selection.getSelectionEx():
            if s.Object.isDerivedFrom("TechDraw::DrawViewPart"):
                for sub in s.SubElementNames:
                    if sub.startswith("Edge"):
                        return s.Object, sub
        return None

    def IsActive(self):
        return self._sel() is not None

    def Activated(self):
        v, e = self._sel()
        return hole_callout(v, e)

