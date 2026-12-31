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

import math
import re

import FreeCAD

from .i18n import tr
from .fcapi import global_placement, is_geo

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


def view_axes(view):
    """图纸上的 (右, 上, 朝观察者) 对应的三维方向：剖视图常常转过角度（Rotation），算在里面。"""
    u, v, n = _axes(view.Direction, view.XDirection)
    a = math.radians(float(getattr(view, "Rotation", 0.0)))
    return (u * math.cos(a) - v * math.sin(a), u * math.sin(a) + v * math.cos(a), n) if a else (u, v, n)


def view_origin(view, center):
    """视图坐标的 (0, 0) 是三维里哪一点：一般是形体中心 center；26.3 的剖视图是剖切原点 SectionOrigin
    （26 以前存的旧图除外：46 号补丁让它们照旧以零件中心定位，免得在图上挪位）。"""
    if int(FreeCAD.Version()[0]) >= 26 and view.isDerivedFrom("TechDraw::DrawViewSection") \
            and getattr(view, "ProjectionStrategy", "Offset") == "Offset" and getattr(view, "CenterOnOrigin", True):
        return V(view.SectionOrigin)
    return center


def _source_shape(srcs):
    import Part

    shapes = []
    for s in srcs:
        t = s.getLinkedObject(True) if hasattr(s, "getLinkedObject") else s
        sh = t.Shape.copy()
        if is_geo(s) and t is s:
            sh.Placement = global_placement(s)
        shapes.append(sh)
    return shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)


def _extent(shape, d):
    """形体沿方向 d 的最小、最大投影。"""
    vs = [p.Point.dot(d) for p in shape.Vertexes]
    bb = shape.BoundBox
    corners = [V(x, y, z) for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax) for z in (bb.ZMin, bb.ZMax)]
    vs += [c.dot(d) for c in corners]
    return min(vs), max(vs)


def _extent_exact(face, d):
    """圆柱面沿自己轴线的起止：只看边上的点，不看包围盒。"""
    vs = [p.dot(d) for e in face.Edges for p in e.discretize(9)]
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


def first_angle(page):
    """这张图用第一角画法？有投影组的看投影组，没有的看图框（国标、ISO 是第一角，ANSI / ASME 是第三角）。"""
    kind = projection_of(page)
    if kind in ("First angle", "Third angle"):
        return kind == "First angle"
    name = str(getattr(page.Template, "Template", "")).replace("\\", "/").rsplit("/", 1)[-1]
    return not name.upper().startswith(("ANSI", "ASME", "US_"))


SECTION_GAP = (45.0, 35.0, 25.0, 15.0)               # 两个视图轮廓之间留的空（放尺寸），图纸放不下就收小


def place_section(page, sec):
    """剖视图放到原视图旁边：第一角放在箭头指的那一侧，第三角放在另一侧；另一个方向和原视图对齐。"""
    base = sec.BaseView
    u, v, _n = view_axes(base)
    look = V(sec.SectionNormal) * -1                  # 箭头：观察者看过去的方向
    dx, dy = look.dot(u), look.dot(v)
    L = math.hypot(dx, dy)
    if L < 1e-9:
        return False
    k = 1.0 if first_angle(page) else -1.0
    dx, dy = k * dx / L, k * dy / L
    shape = _source_shape(base.Source)
    kb, ks = _scale_of(base), float(sec.getScale()) if hasattr(sec, "getScale") else float(sec.Scale)

    def half(view, scale, d):
        """轮廓在图纸方向 d 上的半宽"""
        a, b, _c = view_axes(view)
        (a0, a1), (b0, b1) = _extent(shape, a), _extent(shape, b)
        return (abs(d[0]) * (a1 - a0) + abs(d[1]) * (b1 - b0)) / 2 * scale
    reach = half(base, kb, (dx, dy)) + half(sec, ks, (dx, dy))
    # 对齐：剖视图的中心是留下那一半的中心，原视图的中心是整个零件的中心，沿剖切线方向差多少就补多少
    t = V(u) * -dy + V(v) * dx
    lo, hi = _extent(shape, t)
    n = V(sec.SectionNormal).normalize()
    keep = _behind(shape, V(sec.SectionOrigin), n)
    shift = 0.0
    if keep is not None:
        a, b = _extent(keep, t)
        shift = ((a + b) - (lo + hi)) / 2 * kb
    x0, y0 = _page_xy(base)
    W_, H = float(page.PageWidth), float(page.PageHeight)
    hw, hh = half(sec, ks, (1, 0)), half(sec, ks, (0, 1))
    for gap in SECTION_GAP:
        d = reach + gap
        x, y = x0 + dx * d - dy * shift, y0 + dy * d + dx * shift
        if hw + 27 <= x <= W_ - 12 - hw and hh + 12 <= y <= H - 12 - hh:
            break
    sec.X, sec.Y = x, y
    return True


def _behind(shape, origin, normal):
    """剖切面后面留下的那一部分（剖不成返回 None）。"""
    import Part

    try:
        big = shape.BoundBox.DiagonalLength * 2 + 10
        box = Part.makeBox(big, big, big, V(-big / 2, -big / 2, -big))
        box.Placement = FreeCAD.Placement(origin, FreeCAD.Rotation(V(0, 0, 1), normal)).multiply(box.Placement)
        out = shape.common(box)
        return out if out.Vertexes else None
    except Exception:
        return None


SEAMS = "WQHiddenSeams"
_seen = {}


def _hide_seams(sec):
    """圆柱面的接缝不是零件上的棱。FreeCAD 剖开以后有的接缝变成了实线（孔中间多一条线）：藏起来。
    零件、剖切位置变了，边号会变：等形体稳定下来（连着两次看到一样）重新找一遍。"""
    key = (sec.Document.Name, sec.Name)
    sign = (tuple(s.Shape.hashCode() for s in sec.Source if hasattr(s, "Shape")), tuple(sec.SectionNormal), tuple(sec.SectionOrigin),
            float(sec.Rotation), float(sec.getScale()))
    old = _seen.get(key)
    if old != (sign, 0):
        if old != (sign, 1):
            _seen[key] = (sign, 0)                      # 头一次看到：下一次再动
        return 0
    if not sec.getVisibleEdges():
        return 0
    _seen[key] = (sign, 1)
    from . import modelitems

    if SEAMS not in sec.PropertiesList:
        sec.addProperty("App::PropertyIntegerList", SEAMS, "WenQuest", tr("藏起来的接缝线", "Hidden seam lines"))
        sec.setEditorMode(SEAMS, 2)
    shape = _source_shape(sec.Source)
    lines = []
    m = None
    n = V(sec.SectionNormal).normalize()
    for f in shape.Faces:
        if "Cylinder" not in f.Surface.TypeId and "Cone" not in f.Surface.TypeId:
            continue
        for e in f.Edges:
            if e.isSeam(f) and e.Curve.TypeId == "Part::GeomLine" and all((p.Point - V(sec.SectionOrigin)).dot(n) < -1e-6 for p in e.Vertexes):
                m = m or modelitems.ViewMap(sec, shape)
                a, b = (m.to_view(p.Point) for p in (e.Vertexes[0], e.Vertexes[-1]))
                if (a - b).Length > 1e-6:
                    lines.append((a, b))
    hide = []
    for i, e in enumerate(m.edges if m else []):
        if e.Curve.TypeId == "Part::GeomLine":
            p, q = e.Vertexes[0].Point, e.Vertexes[-1].Point
            if any(_on(p, a, b) and _on(q, a, b) for a, b in lines):
                hide.append(i)
    was = list(getattr(sec, SEAMS))
    if hide == was:
        return 0
    for i in was:
        if i not in hide:
            sec.formatGeometricEdge(i, 1, 0.7, (0.0, 0.0, 0.0, 0.0), True)
    for i in hide:
        sec.formatGeometricEdge(i, 1, 0.7, (0.0, 0.0, 0.0, 0.0), False)
    setattr(sec, SEAMS, hide)
    return len(hide)


def _on(p, a, b):
    """p 在线段 ab 上"""
    d = b - a
    t = (p - a).dot(d) / d.dot(d)
    return -1e-3 < t < 1 + 1e-3 and (p - a - d * t).Length < 2e-3


def _caption(page, sec):
    """剖视图上方写“A—A”（GB/T 4458.6）。字母改了跟着改。"""
    c = str(sec.SectionSymbol)
    want = ["{0}—{0}".format(c)]
    cap = next((o for o in page.Views if o.TypeId == "TechDraw::DrawViewAnnotation" and getattr(o, "Owner", None) == sec
                and o.Name.startswith("SectionCaption")), None)
    if not c or (cap is not None and list(cap.Text) == want):
        return 0
    if cap is None:
        cap = page.Document.addObject("TechDraw::DrawViewAnnotation", "SectionCaption")
        cap.Label = tr("剖视图名称", "Section Name")
        page.addView(cap)
        cap.TextSize = 5.0
        cap.Owner = sec
        lo, hi = _extent(_source_shape(sec.BaseView.Source), view_axes(sec)[1])
        cap.X, cap.Y = 0.0, (hi - lo) / 2 * float(sec.getScale()) + 8.0
    cap.Text = want
    return 1


def place_sections(page):
    """刚建好、还压在原视图正中的剖视图放到旁边；人拖过的（不在正中）不动。命令区每 3 秒看一次，标尺寸前也看。"""
    n = 0
    for sec in page.Views:
        if sec.TypeId != "TechDraw::DrawViewSection" or getattr(sec, "BaseView", None) is None:
            continue
        x, y = _page_xy(sec.BaseView)
        if abs(float(sec.X) - x) < 1e-6 and abs(float(sec.Y) - y) < 1e-6:
            n += bool(place_section(page, sec))
        n += _caption(page, sec)
        _hide_seams(sec)
    if n:
        page.Document.recompute()
    return n


def settle():
    """工程图在后台线程里找视图的面；这时候重算同一个视图，FreeCAD 会把线程正在读的数据删掉，偶尔崩溃
    （2026-12-28 自动出图连跑 5 次崩 1 次，extractFaces）。重算前先等后台的活干完。"""
    if not FreeCAD.GuiUp:
        return
    try:
        from PySide6 import QtCore
    except ImportError:
        from PySide2 import QtCore
    # 线程算完，还有一条“算完了”的通知排着队：消隐线的通知一到，才开始找面。只送这一种通知，不处理别的事件（免得界面定时器插进来）
    pool, kind = QtCore.QThreadPool.globalInstance(), QtCore.QEvent.Type.FutureCallOut
    for _ in range(12):                                 # 剖视图要走三段：剖切、消隐、找面
        pool.waitForDone(10000)
        QtCore.QCoreApplication.sendPostedEvents(None, kind)
        if pool.activeThreadCount() == 0:
            break


class _Observer:
    """文档重算完：剖切形体重算过的，重画对应视图的剖面线（零件改了剖面线跟着变）。
    出图、放半剖 / 断裂剖视时才挂上，只用“要重算了”“重算完”“要删了”三种通知。"""

    busy = False

    def slotBeforeRecomputeDocument(self, doc):
        settle()

    def slotDeletedDocument(self, doc):                 # 关文件、删视图（撤销也算）时后台还在找面，一样会崩
        settle()

    def slotDeletedObject(self, obj):
        if obj.TypeId.startswith("TechDraw::DrawView"):
            settle()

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
    r = r_page = e.Curve.Radius                         # 视图里的边是零件尺寸，没乘比例（1:2 的图上除一次就找不到孔）
    circles, i = [], 0                                  # 按编号取：getVisibleEdges 给的是乘过比例的
    while True:
        try:
            x = view.getEdgeByIndex(i)
        except Exception:
            break
        if x is None:
            break
        i += 1
        if hasattr(x.Curve, "Radius") and x.Closed:
            c0 = x.Curve.Location
            if not any(abs(q.Curve.Radius - x.Curve.Radius) < 1e-6 and (q.Curve.Location - c0).Length < 1e-6 for q in circles):
                circles.append(x)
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
        a0, a1, b0, b1 = f.ParameterRange
        q = f.valueAt((a0 + a1) / 2, (b0 + b1) / 2) - V(s.Center)
        if (q - dn * q.dot(dn)).dot(f.normalAt((a0 + a1) / 2, (b0 + b1) / 2)) > 0:
            continue                                    # 凸台、外圆：不是孔，不写 THRU
        lo, hi = _extent(f, dn)
        if deepest is None or (hi - lo) > deepest[1] - deepest[0]:
            deepest = (lo, hi, V(s.Center))
    if deepest is None:
        raise ValueError(tr("零件里没找到这个孔", "no matching hole in the part"))
    c = V(deepest[2])
    c = c - dn * c.dot(dn)
    # 孔心和靠近孔壁的四点都通才算穿透：沉孔底下接着小孔，孔心是空的，可它自己有深度（2026-12-28 平缝机轴承座标成了“4× Ø10 THRU”）
    pts = [c] + [c + q * (0.97 * r) for q in (u, u * -1, vv, vv * -1)]
    through = all(_open(shape, p + dn * deepest[1], dn, nmax) and _open(shape, p + dn * deepest[0], dn * -1, -nmin) for p in pts)
    return 2 * r, n, None if through else deepest[1] - deepest[0]


def _open(shape, p, d, far):
    """从孔口 p 沿 d 一直到零件外面都没有料"""
    import Part

    L = far - p.dot(d)
    if L < 1e-6:
        return True
    return Part.makeLine(p + d * 1e-4, p + d * (L + 1.0)).common(shape).Length < 1e-4


def hole_thread(view, d):
    """这个直径的孔是孔向导做的螺纹底孔：返回规格（如 M5；细牙带螺距），不是返回空。"""
    size = set()
    for s in view.Source:
        t = s.getLinkedObject(True) if hasattr(s, "getLinkedObject") else s
        for f in getattr(t, "Group", []) if t.TypeId == "PartDesign::Body" else []:
            if f.TypeId == "PartDesign::Hole" and abs(float(f.Diameter) - d) < 1e-6:
                size.add(thread_size(f))
    if len(size) > 1:                                   # 同一个直径既有螺纹孔又有光孔：不猜
        FreeCAD.Console.PrintWarning(tr("孔标注：直径 {} 的孔有几种（{}），只标了直径，规格请自己核对\n",
                                        "Hole Callout: holes of diameter {} are of several kinds ({}); only the diameter is shown, check the thread\n")
                                     .format(_num(d), tr("、", ", ").join(sorted(x or tr("光孔", "plain") for x in size))))
        return ""
    return size.pop() if size else ""


def thread_size(f):
    """孔特征的螺纹规格；没攻丝的是空。粗牙只写公称直径（GB/T 197），细牙写螺距。"""
    if not getattr(f, "Threaded", False) or str(getattr(f, "ThreadType", "None")) == "None":
        return ""
    t = str(f.ThreadSize)
    t = t.split("x")[0] if "Fine" not in str(f.ThreadType) and "细" not in str(f.ThreadType) else t
    c = str(getattr(f, "ThreadClass", ""))              # 螺纹公差带，如 6H（GB/T 197）
    return t + "-" + c if re.match(r"^\d[A-Za-z]$", c) else t


def _num(x):
    return ("{:.3f}".format(x)).rstrip("0").rstrip(".")


def callout_text(d, n, depth, thread=""):
    head = "{}× ".format(n) if n > 1 else ""
    tail = " THRU" if depth is None else " ↧" + _num(depth)
    return head + (thread + tail + " (⌀" + _num(d) + ")" if thread else "⌀" + _num(d) + tail)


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
    th = hole_thread(view, d)
    dim.FormatSpec = head + (th + tail + " (⌀%.4w)" if th else "⌀%.4w" + tail)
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

