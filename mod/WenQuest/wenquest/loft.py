"""放样补缺（细则-对标SW-16，对标表 3.3）：引导线放样、中心线放样。

FreeCAD 的放样（PartDesign Loft）只按截面插值，没有引导线和中心线；这里做成零件设计的 Python 特征：
- 引导线放样：两个截面（草图）+ 1～n 条引导线。沿两截面中心的连线取许多站，每站先按截面点线性插值，
  再在站平面里做一个线性变换，让截面上挂引导线的那几个点落到引导线上（1 条：相似变换＝缩放 + 转；
  2 条：一般线性变换；更多条：最小二乘），然后把各站截面连成实体（OCCT makeLoft）。
  截面要“对得上”：都是 n 边形（顶点数相同），或都是圆 / 光滑闭合线（按弧长取点）。
- 中心线放样：两个以上截面沿一条中心线走，截面始终垂直于中心线（OCCT 的 MakePipeShell，Frenet 标架）。
"""

import FreeCAD

from . import pdfeature
from .i18n import tr

V = FreeCAD.Vector
SAMPLES = 64   # 光滑截面按弧长取的点数


def _wire(sk):
    ws = sk.Shape.Wires
    if len(ws) != 1 or not ws[0].isClosed():
        raise ValueError(tr("截面草图要正好一条闭合线：", "each section needs exactly one closed wire: ") + sk.Label)
    return ws[0]


def _is_polygon(w):
    return all(e.Curve.TypeId == "Part::GeomLine" for e in w.Edges)


def _points(w, start=None):
    """截面上的点（按走向）：多边形取顶点，光滑线按弧长取 SAMPLES 个点；start 给了就从离它最近的点开始。"""
    if _is_polygon(w):
        pts = [V(v.Point) for v in w.OrderedVertexes]
    else:
        pts = [V(p) for p in w.discretize(SAMPLES + 1)][:-1]
    if start is not None:
        k = min(range(len(pts)), key=lambda i: (pts[i] - start).Length)
        pts = pts[k:] + pts[:k]
    return pts


def _centroid(pts):
    c = V(0, 0, 0)
    for p in pts:
        c += p
    return c * (1.0 / len(pts))


def _frame(d):
    """垂直于 d 的两条单位向量 (u, v)。"""
    a = V(1, 0, 0) if abs(d.x) < 0.9 else V(0, 1, 0)
    u = d.cross(a)
    u.normalize()
    v = d.cross(u)
    v.normalize()
    return u, v


def _guide_at(edges, c0, d, s):
    """引导线和“过 c0 + s·d、法向 d”的平面的交点（引导线沿 d 单调）。"""
    best = None
    for e in edges:
        f = lambda u: (e.valueAt(u) - c0).dot(d) - s  # noqa: E731
        a, b = e.FirstParameter, e.LastParameter
        fa, fb = f(a), f(b)
        if fa * fb > 0:
            if best is None or min(abs(fa), abs(fb)) < best[0]:
                best = (min(abs(fa), abs(fb)), e.valueAt(a if abs(fa) < abs(fb) else b))
            continue
        for _ in range(80):
            m = 0.5 * (a + b)
            fm = f(m)
            if fa * fm <= 0:
                b = m
            else:
                a, fa = m, fm
        return e.valueAt(0.5 * (a + b))
    if best is not None and best[0] < 1e-6:
        return best[1]
    raise ValueError(tr("引导线没有穿过两个截面之间", "a guide curve does not span the sections"))


def _solve_map(A, B):
    """平面里的线性变换 M（2×2），让 M·a_k ≈ b_k。1 对：相似变换；2 对：精确；更多：最小二乘。"""
    if len(A) == 1:
        (ax, ay), (bx, by) = A[0], B[0]
        n = ax * ax + ay * ay
        if n < 1e-24:
            raise ValueError(tr("引导线挂在截面中心上", "guide attached at the section centre"))
        p, q = (ax * bx + ay * by) / n, (ax * by - ay * bx) / n   # b = (p + iq)·a
        return ((p, -q), (q, p))
    sxx = sxy = syy = 0.0
    r = [[0.0, 0.0], [0.0, 0.0]]
    for (ax, ay), (bx, by) in zip(A, B):
        sxx += ax * ax
        sxy += ax * ay
        syy += ay * ay
        r[0][0] += bx * ax
        r[0][1] += bx * ay
        r[1][0] += by * ax
        r[1][1] += by * ay
    det = sxx * syy - sxy * sxy
    if abs(det) < 1e-18:
        raise ValueError(tr("两条引导线挂在截面上同一个方向", "guide curves are attached in the same direction"))
    inv = ((syy / det, -sxy / det), (-sxy / det, sxx / det))
    return tuple(tuple(r[i][0] * inv[0][j] + r[i][1] * inv[1][j] for j in range(2)) for i in range(2))


def guide_loft_shape(w0, w1, guides, stations=40):
    """w0、w1：两个截面（同一坐标系）；guides：每条引导线的边列表。返回实体。"""
    import Part

    g0 = [_end_near(g, w0) for g in guides]
    p0 = _points(w0, g0[0] if g0 else None)
    p1 = _points(w1, _end_near(guides[0], w1) if guides else None)
    if len(p0) != len(p1):
        raise ValueError(tr("两个截面的顶点数不同", "the two sections have different vertex counts"))
    poly = _is_polygon(w0) and _is_polygon(w1)
    c0, c1 = _centroid(p0), _centroid(p1)
    d = c1 - c0
    L = d.Length
    if L < 1e-9:
        raise ValueError(tr("两个截面重合", "the sections coincide"))
    d.normalize()
    u, v = _frame(d)
    att = [min(range(len(p0)), key=lambda i: (p0[i] - g).Length) for g in g0]   # 挂引导线的截面点

    def loc(p, c):
        q = p - c
        return (q.dot(u), q.dot(v))

    wires = []
    for k in range(stations + 1):
        t = k / float(stations)
        pts = [a * (1 - t) + b * t for a, b in zip(p0, p1)]
        c = c0 * (1 - t) + c1 * t
        if guides and 0 < k < stations:
            A = [loc(pts[i], c) for i in att]
            B = [loc(_guide_at(g, c0, d, t * L), c) for g in guides]
            M = _solve_map(A, B)
            new = []
            for p in pts:
                x, y = loc(p, c)
                X, Y = M[0][0] * x + M[0][1] * y, M[1][0] * x + M[1][1] * y
                new.append(c + u * X + v * Y + d * (p - c).dot(d))
            pts = new
        if poly:
            wires.append(Part.makePolygon(pts + [pts[0]]))
        else:
            bs = Part.BSplineCurve()
            bs.interpolate(pts, PeriodicFlag=True)
            wires.append(Part.Wire(bs.toShape()))
    if not poly:          # 光滑截面：两头用原来的截面线（中间站是按点插出来的）
        wires[0], wires[-1] = w0, w1
    sol = Part.makeLoft(wires, True, False, False)   # 光滑地连过各站（直纹连接误差是站距的平方）
    if sol.Volume < 0:
        sol.reverse()
    return sol


def _end_near(edges, w):
    """引导线挨着截面 w 的那一头。"""
    ends = [V(e.Vertexes[0].Point) for e in edges] + [V(e.Vertexes[-1].Point) for e in edges]
    import Part

    return min(ends, key=lambda p: w.distToShape(Part.Vertex(p))[0])


def centerline_loft_shape(sections, spine):
    """sections：截面线（按沿中心线的顺序）；spine：中心线（Wire）。截面垂直于中心线走。"""
    import Part

    ps = Part.BRepOffsetAPI.MakePipeShell(spine)
    ps.setFrenetMode(True)
    for w in sections:
        ps.add(w, False, False)
    ps.build()
    ps.makeSolid()
    sol = ps.shape()
    if sol.ShapeType != "Solid" and sol.Solids:
        sol = sol.Solids[0]
    if sol.Volume < 0:
        sol.reverse()
    return sol


def _edges_of(links):
    """LinkSubList → 边（实体局部坐标）。整个草图就取它的全部边。"""
    out = []
    for o, subs in links or []:
        subs = [s for s in (subs or []) if s]
        if subs:
            out += [o.Shape.getElement(s) for s in subs]
        else:
            out += list(o.Shape.Edges)
    return out


class GuideLoft(pdfeature.Feature):
    TYPE = "WQGuideLoft"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkList", "Sections", "Loft", tr("两个截面草图", "Two section sketches"))
        obj.addProperty("App::PropertyLinkSubList", "Guides", "Loft", tr("引导线（草图或边）", "Guide curves"))
        obj.addProperty("App::PropertyIntegerConstraint", "Stations", "Loft",
                        tr("沿途取的截面数（越多越准）", "Intermediate sections"))
        obj.Stations = (40, 2, 400, 1)

    def compute(self, obj):
        secs = list(obj.Sections)
        if len(secs) != 2:
            raise ValueError(tr("引导线放样要两个截面", "a guided loft needs two sections"))
        guides = []
        for o, subs in obj.Guides or []:
            guides.append(_edges_of([(o, subs)]))
        tool = guide_loft_shape(_wire(secs[0]), _wire(secs[1]), guides, int(obj.Stations))
        base = pdfeature.base_shape(obj)
        return tool if base.isNull() else base.fuse(tool)


class CenterlineLoft(pdfeature.Feature):
    TYPE = "WQCenterlineLoft"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkList", "Sections", "Loft", tr("截面草图（按顺序）", "Section sketches"))
        obj.addProperty("App::PropertyLinkSub", "Centerline", "Loft", tr("中心线（草图或边）", "Centerline"))

    def compute(self, obj):
        import Part

        secs = [_wire(s) for s in obj.Sections]
        if len(secs) < 2:
            raise ValueError(tr("中心线放样至少两个截面", "a centerline loft needs two sections"))
        if obj.Centerline is None:
            raise ValueError(tr("没选中心线", "no centerline"))
        edges = _edges_of([obj.Centerline])
        spine = Part.Wire(Part.__sortEdges__(edges))
        tool = centerline_loft_shape(secs, spine)
        base = pdfeature.base_shape(obj)
        return tool if base.isNull() else base.fuse(tool)


def guide_loft(body, sections, guides, stations=40):
    """guides：[(对象, [子元素])] 或对象。"""
    g = [x if isinstance(x, tuple) else (x, []) for x in guides]
    # 链接列表里子元素为空的项存不住：整条线就写全部边
    g = [(o, list(subs) or ["Edge%d" % (i + 1) for i in range(len(o.Shape.Edges))]) for o, subs in g]
    f = pdfeature.new_feature(body, "PartDesign::FeaturePython", "GuideLoft", GuideLoft,
                              tr("放样（引导线）", "Loft (Guide Curves)"),
                              {"Sections": list(sections), "Guides": g, "Stations": stations})
    _hide(sections, [x[0] for x in g])
    return f


def centerline_loft(body, sections, centerline):
    c = centerline if isinstance(centerline, tuple) else (centerline, [])
    f = pdfeature.new_feature(body, "PartDesign::FeaturePython", "CenterlineLoft", CenterlineLoft,
                              tr("放样（中心线）", "Loft (Centerline)"),
                              {"Sections": list(sections), "Centerline": c})
    _hide(sections, [c[0]])
    return f


def _hide(*groups):
    if not FreeCAD.GuiUp:
        return
    for g in groups:
        for o in g:
            try:
                o.ViewObject.Visibility = False
            except Exception:
                pass


# ---------------------------------------------------------------- 命令

def _sketches_in_order():
    """按选择顺序：[(对象, [子元素])]。"""
    import FreeCADGui as Gui

    out = []
    for s in Gui.Selection.getSelectionEx():
        subs = [x.split(".")[-1] for x in (s.SubElementNames or []) if x]
        out.append((s.Object, [x for x in subs if x.startswith("Edge")]))
    return out


def _closed(o):
    try:
        ws = o.Shape.Wires
        return len(ws) == 1 and ws[0].isClosed()
    except Exception:
        return False


class GuideLoftCommand:
    def GetResources(self):
        return {"MenuText": tr("放样（引导线）", "Loft with Guide Curves"),
                "ToolTip": tr("按顺序选：第一个截面草图、第二个截面草图，再选一条或几条引导线（草图或边）",
                              "Select two section sketches, then one or more guide curves")}

    def IsActive(self):
        sel = _sketches_in_order()
        return len(sel) >= 3 and _closed(sel[0][0]) and _closed(sel[1][0])

    def Activated(self):
        sel = _sketches_in_order()
        body = pdfeature.body_of(sel[0][0]) or pdfeature.active_body()
        return guide_loft(body, [sel[0][0], sel[1][0]], sel[2:])


class CenterlineLoftCommand:
    def GetResources(self):
        return {"MenuText": tr("放样（中心线）", "Loft with Centerline"),
                "ToolTip": tr("按顺序选截面草图（两个以上），最后选中心线（草图或边）：截面沿中心线走、始终垂直于它",
                              "Select the section sketches in order, then the centerline")}

    def IsActive(self):
        sel = _sketches_in_order()
        return len(sel) >= 3 and all(_closed(o) for o, _ in sel[:-1]) and not _closed(sel[-1][0])

    def Activated(self):
        sel = _sketches_in_order()
        body = pdfeature.body_of(sel[0][0]) or pdfeature.active_body()
        return centerline_loft(body, [o for o, _ in sel[:-1]], sel[-1])

