"""自动排尺寸（细则-对标SW-27 第 7 项，平缝机卡点 15）：把图上的尺寸、公差框、粗糙度排开，文字框两两不压。

排法（GB/T 4458.4 的习惯）：直径在轮廓上方（轴竖放时在左边），长度在下方，一段一段排成一行、总长在最外；
板类的竖向尺寸在右边；圆的尺寸引到轮廓外面。公差框、粗糙度用指引线竖着引到上方空处。
基准符号、剖切符号、断面标题不动，别的让开它们。基准贴着的那段圆柱，直径尺寸线和基准三角对齐
（基准是轴线，GB/T 1182）；公差框指表面的，指引线和尺寸线错开；指轴线、孔心的（带 ⌀ 的公差带、位置度、同轴度、
对称度），指引线和直径尺寸线对齐，从没有字的那一头接出来（GB/T 1182，细则-对标SW-28 第 8 项）。

每样东西列一串候选位置，挑“不压字、少交叉、离得近”的一个；排好的当障碍，再排下一样。
坐标：图纸 mm、视图中心为原点、y 向上。
"""

import json
import math

import FreeCAD

from . import fitcmd, gdt, roughness
from .i18n import tr

HALF = 3.4          # 尺寸文字半高（字高 5）
LEVEL = 10.0        # 尺寸线一层一层往外的距离
FIRST = 10.0        # 第一层离轮廓
PAD = 0.8           # 文字框之间至少留的空
V = FreeCAD.Vector
BIG = 1e5


def _k(view):
    return float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)


# ---------------------------------------------------------------- 几何
def _hit(a, b, pad=0.0):
    return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad


def _cross(s, t):
    """两段相交（不算端点碰上）。"""
    def side(a, b, p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

    d1, d2 = side(s[0], s[1], t[0]), side(s[0], s[1], t[1])
    d3, d4 = side(t[0], t[1], s[0]), side(t[0], t[1], s[1])
    return d1 * d2 < -1e-9 and d3 * d4 < -1e-9


def _close(s, t, gap):
    """两条平行的横线（竖线）离得不到 gap、又重叠一截。"""
    for i, j in ((0, 1), (1, 0)):
        if abs(s[0][i] - s[1][i]) < 1e-6 and abs(t[0][i] - t[1][i]) < 1e-6 and abs(s[0][i] - t[0][i]) < gap:
            a0, a1 = sorted((s[0][j], s[1][j]))
            b0, b1 = sorted((t[0][j], t[1][j]))
            if min(a1, b1) - max(a0, b0) > 1.0:
                return True
    return False


def _through(s, box):
    """线段穿过框。"""
    (x0, y0), (x1, y1) = s
    t0, t1 = 0.0, 1.0
    for p, d, lo, hi in ((x0, x1 - x0, box[0], box[2]), (y0, y1 - y0, box[1], box[3])):
        if abs(d) < 1e-9:
            if p <= lo or p >= hi:
                return False
            continue
        a, b = sorted(((lo - p) / d, (hi - p) / d))
        t0, t1 = max(t0, a), min(t1, b)
    return t1 - t0 > 1e-6


def _shift(b, x, y):
    return b[0] + x, b[1] + y, b[2] + x, b[3] + y


# ---------------------------------------------------------------- 图上已有的文字框
def _subs(dim):
    out = []
    for _v, s in dim.References2D:
        out += [s] if isinstance(s, str) else list(s)
    return out


def _dim_view(dim):
    return dim.References2D[0][0] if dim.References2D else None


def _dim_boxes(dim, x=None, y=None):
    """尺寸文字框（视图坐标）。圆的尺寸字沿尺寸线斜着写，分成几个小框，免得一个大外接框占太多空。"""
    x = float(dim.X) if x is None else x
    y = float(dim.Y) if y is None else y
    if dim.Type not in ("Diameter", "Radius"):
        return [_dim_box(dim, x, y)]
    e = _dim_view(dim).getEdgeByIndex(int(_subs(dim)[0][4:]))
    k = _k(_dim_view(dim))
    dx, dy = x - e.Curve.Center.x * k, y - e.Curve.Center.y * k
    L = math.hypot(dx, dy)
    t = math.atan2(dy, dx)                          # 字中心离尺寸线 off：线的方向要扣掉这个角
    if L > 1e-6:
        t -= math.asin(max(-1.0, min(1.0, _font(dim) / L))) * (1 if math.cos(t) >= 0 else -1)
    ux, uy = math.cos(t), math.sin(t)
    h, v = _len(dim) / 2, HALF * _font(dim) / 5.0
    n = max(1, int(math.ceil(h / v)))
    g = v * (abs(ux) + abs(uy)) * 0.92
    return [(x + ux * c - g, y + uy * c - g, x + ux * c + g, y + uy * c + g)
            for c in ((-h + h / n) + 2 * h / n * i for i in range(n))]


def _dim_box(dim, x, y):
    """一般尺寸的文字框。竖向尺寸的字转 90°；其余横写。"""
    h = _len(dim) / 2
    v = HALF * _font(dim) / 5.0
    if dim.Type == "DistanceY":
        return x - v, y - h, x + v, y + h
    if dim.Type == "Distance":                    # 斜的：按外接框算
        a, b = _ends(dim)
        t = math.atan2(b[1] - a[1], b[0] - a[0])
        c, s = abs(math.cos(t)), abs(math.sin(t))
        w, g = h * c + v * s, h * s + v * c
        return x - w, y - g, x + w, y + g
    return x - h, y - v, x + h, y + v


def _len(dim):
    """文字框的长：fitcmd 的估计按平均字宽，这里放宽 15%（带 h、⌀ 的字宽些），宁可大一点（对着 PDF 量过）。"""
    return fitcmd._text_len(dim) * 1.15 + 0.5


def _font(dim):
    try:
        return float(dim.ViewObject.Fontsize)
    except Exception:
        return 5.0


def _dim_points(dim):
    """尺寸两端在视图里的点。"""
    view = _dim_view(dim)
    k = _k(view)
    out = []
    for s in _subs(dim):
        i = int(s.lstrip("VertexEdge"))
        if s.startswith("Vertex"):
            p = view.getVertexByIndex(i).Point
            out.append((p.x * k, p.y * k))
        else:
            vs = view.getEdgeByIndex(i).Vertexes
            out += [(p.Point.x * k, p.Point.y * k) for p in (vs[0], vs[-1])]
    return out


def _ends(dim):
    """“距离”尺寸量的两个点：点到线取垂足，两条线取第一条的中点到第二条的垂足（智能尺寸选两条线就是这样）。"""
    subs = _subs(dim)
    p = _dim_points(dim)
    if len(p) == 2:
        return p
    edges = [k for k, s in enumerate(subs) if s.startswith("Edge")]
    if len(subs) == 2 and len(edges) == 1:             # 一点一线：点在前，线的两端在后（或反过来）
        q, a, b = (p[2], p[0], p[1]) if edges[0] == 0 else p
    else:
        q, a, b = ((p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2), p[2], p[3]
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / max(dx * dx + dy * dy, 1e-12)
    return [q, (a[0] + dx * t, a[1] + dy * t)]


def _square(dims):
    """智能尺寸标出来的横、竖距离记作“距离”（Distance），不进行列；量的方向正好水平或竖直的，改成水平 / 竖直距离，数值不变。"""
    for d in dims:
        if d.Type != "Distance":
            continue
        try:
            (x0, y0), (x1, y1) = _ends(d)
        except Exception:                              # 三维参照等别的情形：不动
            continue
        t = "DistanceX" if abs(y0 - y1) < 1e-4 < abs(x0 - x1) else "DistanceY" if abs(x0 - x1) < 1e-4 < abs(y0 - y1) else None
        if t is None:
            continue
        old = float(d.getRawValue())
        d.Type = t
        d.recompute()
        if abs(float(d.getRawValue()) - old) > 1e-6:
            d.Type = "Distance"
            d.recompute()


def _svg_size(sym):
    import re

    m = re.search(r'<svg[^>]*?width="([0-9.]+)mm"[^>]*?height="([0-9.]+)mm"', sym.Symbol)
    k = _k(sym) if sym.ScaleType == "Custom" else 1.0
    return (float(m.group(1)) * k, float(m.group(2)) * k) if m else None


def _symbol_box(sym):
    """符号里“字”占的框（相对符号中心）。带指引线的只算框格，不算指引线。"""
    label = sym.Name
    if label.startswith("CutMark"):
        if "L{} 12".format(12 + 6.0) in sym.Symbol:
            return -5.5, -3.0, 6.5, 3.0
        return -3.0, -6.5, 3.0, 6.5
    for prop in ("WQGeomTol", roughness.PROP):
        if prop in sym.PropertiesList:
            f = json.loads(getattr(sym, prop)).get("frame")
            if f:
                return f["dx"], f["dy"] - f["h"] / 2, f["dx"] + f["w"], f["dy"] + f["h"] / 2
    s = _svg_size(sym)
    return (-s[0] / 2, -s[1] / 2, s[0] / 2, s[1] / 2) if s else None


def _symbol_boxes(sym):
    """同上，基准符号分成方框和三角、短线两块（方框旁边、三角两侧的空处可以用）。"""
    b = _symbol_box(sym)
    if b is None:
        return []
    if "WQGeomTol" in sym.PropertiesList and json.loads(sym.WQGeomTol)["data"][0] == "datum":
        w, h = b[2], b[3]
        i, half = (1, h) if h > w else (0, w)
        away = 1 if float((sym.X, sym.Y)[i]) >= 0 else -1            # 方框在离视图中心远的一头
        far, near = away * (half - 0.5), away * (half - 0.5 - gdt.H)
        a0, a1 = sorted((far, near))
        c0, c1 = sorted((near, -away * half))
        g = gdt.H / 2
        out = [(-g, a0, g, a1), (-1.5, c0, 1.5, c1)]
        return out if i == 1 else [(y0, x0, y1, x1) for x0, y0, x1, y1 in out]
    return [b]


def _note_box(a):
    """注释（技术要求、断面标题）：X、Y 是整块的中心。"""
    from . import techreq

    fs = float(a.TextSize)
    w, h = techreq.width(a.Text, fs), techreq.height(a.Text, fs)
    return -w / 2, -h / 2, w / 2, h / 2


def text_boxes(page):
    """图上每个文字框：[(对象, 框)]，图纸坐标。明细表、标题栏也算。"""
    from . import bom

    out = []
    for o in page.Views:
        t = o.TypeId
        if t == "TechDraw::DrawViewDimension" and o.References2D:
            v = _dim_view(o)
            vx, vy = gdt._view_xy(v)
            if o.Type in ("Angle", "Angle3Pt"):
                x, y = float(o.X), float(o.Y)
                out.append((o, _shift((x - 6, y - HALF, x + 6, y + HALF), vx, vy)))
            else:
                out += [(o, _shift(b, vx, vy)) for b in _dim_boxes(o)]
        elif t == "TechDraw::DrawViewSymbol":
            out += [(o, _shift(b, *gdt.page_xy(o))) for b in _symbol_boxes(o)]
        elif t == "TechDraw::DrawViewAnnotation":
            out.append((o, _shift(_note_box(o), *gdt.page_xy(o))))
        elif t == "TechDraw::DrawViewBalloon":
            vx, vy = gdt._view_xy(o.SourceView)
            k = _k(o.SourceView)
            x, y = float(o.X) * k + vx, float(o.Y) * k + vy
            out.append((o, (x - 7, y - 7, x + 7, y + 7)))
    top = bom._titleblock_top(page)
    if top is not None:
        out.append((page.Template, (top[0], 0.0, float(page.PageWidth), top[1])))
    return out


def overlaps(page):
    """互相压着的文字框：[(名字, 名字)]。"""
    bs = text_boxes(page)
    return sorted({(a.Name, b.Name) for i, (a, x) in enumerate(bs) for b, y in bs[i + 1:] if a != b and _hit(x, y, -0.05)})


def _line_at(dim):
    """尺寸线在哪（视图坐标）：竖的给 X，横的给 Y"""
    return float(dim.X) + _font(dim) if dim.Type == "DistanceY" else float(dim.Y) - _font(dim)


def _on_axis(o, dim):
    """基准三角本来就立在这个直径的尺寸界线上（指的是它的轴线），不算压字"""
    if "WQGeomTol" not in o.PropertiesList:
        return False
    t = json.loads(o.WQGeomTol)
    if t["data"][0] != "datum" or getattr(o, "Owner", None) != _dim_view(dim) or not _is_dia(dim):
        return False
    return t["edge"] in _subs(dim) or abs((float(o.X) if dim.Type == "DistanceY" else float(o.Y)) - _line_at(dim)) < 0.5


def struck(page):
    """字压在别的长度尺寸的尺寸线上：[(字, 尺寸线)]，都是名字。overlaps 只查字和字。"""
    lines = []
    for d in page.Views:
        if d.TypeId != "TechDraw::DrawViewDimension" or d.Type not in ("DistanceX", "DistanceY") or not d.References2D:
            continue
        i = 0 if d.Type == "DistanceX" else 1
        ps, half = [p[i] for p in _dim_points(d)], _len(d) / 2
        at = (float(d.X), float(d.Y))
        c = at[1] - _font(d) if i == 0 else at[0] + _font(d)          # 字中心到尺寸线：横的在线上方，竖的在线左边
        lo, hi = min(ps + [at[i] - half]), max(ps + [at[i] + half])
        a, b = ((lo, c), (hi, c)) if i == 0 else ((c, lo), (c, hi))
        vx, vy = gdt._view_xy(_dim_view(d))
        lines.append((d, ((a[0] + vx, a[1] + vy), (b[0] + vx, b[1] + vy))))
    return sorted({(o.Name, d.Name) for o, b in text_boxes(page) for d, s in lines if o != d and _through(s, b) and not _on_axis(o, d)})


# ---------------------------------------------------------------- 一个视图里排
class _Place:
    """一个候选位置：代价、文字框、线段（种类, 段）、落实的动作。"""

    __slots__ = ("cost", "boxes", "segs", "do", "end")

    def __init__(self, cost, boxes, segs, do, end=None):
        self.cost, self.boxes, self.segs, self.do = cost, boxes, segs, do
        self.end = end                              # 直径：尺寸线没有字的那一头（点、往外的方向）


class _Sheet:
    """一个视图的场地：轮廓、别处的文字框、图框，和已经排好的东西。"""

    def __init__(self, page, view, others):
        self.page, self.view = page, view
        self.k = _k(view)
        self.clear()
        vx, vy = gdt._view_xy(view)
        self.area = (27.0 - vx, 12.0 - vy, float(page.PageWidth) - 12.0 - vx, float(page.PageHeight) - 12.0 - vy)
        self.far = [_shift(b, -vx, -vy) for b in others]
        self.radii, self.cone = None, False
        self.cols = {}                            # 轮廓：每 1 mm 一列，记上下沿
        self.lines = []
        i = 0
        while True:
            try:
                e = view.getEdgeByIndex(i)
            except Exception:
                break
            i += 1
            line = e.Curve.TypeId == "Part::GeomLine"
            pts = [p.Point for p in (e.Vertexes[0], e.Vertexes[-1])] if line else e.discretize(25)
            pts = [(p.x * self.k, p.y * self.k) for p in pts]
            self.lines.append((i - 1, e, pts))
            for a, b in zip(pts, pts[1:]):
                n = max(1, int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 2))
                for j in range(n + 1):
                    x, y = a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n
                    c = self.cols.setdefault(int(math.floor(x)), [y, y])
                    c[0], c[1] = min(c[0], y), max(c[1], y)
        xs = [p[0] for _i, _e, ps in self.lines for p in ps]
        ys = [p[1] for _i, _e, ps in self.lines for p in ps]
        b = _view_box(view)
        self.end = (b[2] - b[0]) / 2 if b else 1e9       # 零件最外两个端面离视图中心多远（轴线还要伸出去一点）
        self.box = (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)

    def clear(self):
        self.boxes, self.segs, self.acts, self.frames = [], [], [], {}
        self.total = 0.0
        self.last = None
        self.dia = []                               # 排好的直径：(两条轮廓边, 尺寸线竖着？, 位置)

    def on_part(self, b):
        return any(c in self.cols and self.cols[c][0] < b[3] - 0.3 and self.cols[c][1] > b[1] + 0.3
                   for c in range(int(math.floor(b[0] + 0.3)), int(math.floor(b[2] - 0.3)) + 1))

    def pierces(self, s):
        """竖的指引线从零件上穿过去（只碰到起点不算）。"""
        c = self.cols.get(int(math.floor(s[0][0])))
        lo, hi = sorted((s[0][1], s[1][1]))
        return c is not None and min(c[1], hi) - max(c[0], lo) > 2.0

    def _round(self, ps):
        """这条边上下翻过去还是不是同一个面。竖的端面是；横的、斜的只有绕横轴的圆柱、圆锥才是——板的上面和下面不是同一个面
        （2026-12-28 查到：板底面的粗糙度、平面度被排到了顶面上）。"""
        (x0, y0), (x1, y1) = ps[0], ps[-1]
        if abs(x0 - x1) < 2e-3:
            return True
        if self.radii is None:
            from . import drawviews

            u = drawviews.view_axes(self.view)[0]
            self.radii, self.cone = set(), False
            for f in drawviews._source_shape(self.view.Source).Faces:
                s = f.Surface
                if s.TypeId in ("Part::GeomCylinder", "Part::GeomCone") and abs(abs(V(s.Axis).dot(u)) - 1) < 1e-6:
                    if s.TypeId == "Part::GeomCone":
                        self.cone = True
                    else:
                        self.radii.add(round(s.Radius * self.k, 2))
        if abs(y0 - y1) > 2e-3:
            return self.cone
        return any(abs(abs(y0) - r) < 0.02 for r in self.radii)

    def mirror(self, sub):
        """回转体：同一个面在轴线另一侧的那条边（没有返回 None）。"""
        i = int(sub[4:])
        e0, p0 = next((e, ps) for j, e, ps in self.lines if j == i)
        if e0.Curve.TypeId != "Part::GeomLine" or not self._round(p0):
            return None
        want = sorted((round(x, 3), round(-y, 3)) for x, y in p0)
        for j, e, ps in self.lines:
            if j != i and e.Curve.TypeId == "Part::GeomLine" and \
                    all(abs(a - b) < 2e-3 for p, q in zip(sorted((round(x, 3), round(y, 3)) for x, y in ps), want)
                        for a, b in zip(p, q)):
                return "Edge{}".format(j)
        return None

    def price(self, p, limit):
        cost = p.cost
        for b in p.boxes:
            if b[0] < self.area[0] or b[1] < self.area[1] or b[2] > self.area[2] or b[3] > self.area[3]:
                cost += BIG
            if self.on_part(b):
                cost += BIG
            for o in self.boxes:
                cost += BIG if _hit(b, o, PAD) else 0
            for o in self.far:
                cost += BIG if _hit(b, o, PAD) else 0
            if cost >= limit:
                return cost
            for o in self.boxes:                     # 挨着别的字：能离远点就离远点
                cost += 2.0 if _hit(b, o, 5.0) else 0
            for _kind, s in self.segs:
                cost += 300.0 if _through(s, b) else 0
        for kind, s in p.segs:
            if kind == "lead" and abs(s[0][0] - s[1][0]) < 1e-6 and self.pierces(s):
                cost += 400.0
            for o in self.boxes:
                cost += 300.0 if _through(s, o) else 0
                if kind == "lead" and _through(s, (o[0] - 0.8, o[1] - 0.4, o[2] + 0.8, o[3] + 0.4)):
                    cost += 60.0                    # 指引线贴着别的框边走
            for o in self.far:
                cost += (300.0 if kind == "dim" else 60.0) if _through(s, o) else 0       # 尺寸线穿过别的视图的字：和穿过自己的字一样不行
            if cost >= limit:
                return cost
            for kind2, t in self.segs:
                if kind == kind2 == "ext":
                    continue
                if _close(s, t, 2.3):
                    cost += 150.0 if _close(s, t, 1.5) else 5.0
                elif _cross(s, t):
                    cost += 8.0
        return cost

    def put(self, places):
        """挑最便宜的记下来（最后一起落实）。返回它的代价（>= BIG 说明没有不压字的位置）。"""
        best, low = None, float("inf")
        for p in sorted(places, key=lambda q: q.cost):
            if p.cost >= low:
                break
            c = self.price(p, low)
            if c < low:
                best, low = p, c
        if best is None:
            return 0.0
        self.acts.append(best.do)
        self.boxes += best.boxes
        self.segs += best.segs
        self.total += low
        self.last = best
        return low


def _thin(sh):
    """剖视图是薄盘（轴向不到径向的一半）：返回轴的方向 "x" / "y"，不是返回空。"""
    w, h = sh.box[2] - sh.box[0], sh.box[3] - sh.box[1]
    return "x" if w < h / 2 else "y" if h < w / 2 else ""


def _span(dim):
    p = _dim_points(dim)
    a = 1 if dim.Type == "DistanceY" else 0
    return max(q[a] for q in p) - min(q[a] for q in p)


def _set(o, x, y):
    def do():
        o.X, o.Y = x, y
    return do


def _is_dia(dim):
    """圆柱在侧视图里的直径：前面带 ⌀。没有 ⌀ 的，量两条线也只是长度（两个平面、两个台肩之间）。"""
    return dim.Type in ("DistanceX", "DistanceY") and dim.FormatSpec.startswith(("⌀", "Ø", "φ"))


def _dia_span(dim):
    """这段圆柱沿轴线的起止（两条轮廓线都有的那一截）和径向的起止。"""
    p = _dim_points(dim)
    up = dim.Type == "DistanceY"
    a = 0 if up else 1                              # 沿轴线的坐标
    es = [sorted(q[a] for q in p[i:i + 2]) for i in range(0, len(p) - 1, 2)] if len(p) >= 4 else [sorted(q[a] for q in p)]
    lo, hi = max(e[0] for e in es), min(e[1] for e in es)
    if hi < lo:
        lo, hi = es[0]
    return lo, hi, min(q[1 - a] for q in p), max(q[1 - a] for q in p)


def _dia_whole(dim):
    """两条轮廓线里长的那条沿轴线的起止：一边铣了平面时，尺寸线也可以落在平面那一段（界线从剩下的轮廓延长过去）。"""
    p = _dim_points(dim)
    a = 0 if dim.Type == "DistanceY" else 1
    es = [sorted(q[a] for q in p[i:i + 2]) for i in range(0, len(p) - 1, 2)] if len(p) >= 4 else [sorted(q[a] for q in p)]
    return max(es, key=lambda e: e[1] - e[0])


def _dia_places(sh, dim, only=None):
    """直径：字在轮廓上方（轴竖放在左边），尺寸线落在这段圆柱上。only = (哪里, 抬高多少)：指定位置。"""
    lo, hi, r0, r1 = _dia_span(dim)
    up = dim.Type == "DistanceY"
    off = _font(dim)                                # 数字中心到尺寸线
    half = _len(dim) / 2
    ts = (only[0],) if only else (0.5, 0.35, 0.65, 0.2, 0.8, 0.1, 0.9)
    cs = [(lo + (hi - lo) * t, 12.0 * abs(t - 0.5)) for t in ts]
    w0, w1 = _dia_whole(dim)
    if only is None and w1 - w0 > hi - lo + 1.0:
        cs += [(c, 6.0) for c in (w0 + (w1 - w0) * t for t in (0.5, 0.35, 0.65, 0.2, 0.8)) if not lo <= c <= hi]
    out = []
    for c, far in cs:
        for n in range(14):
            d = 5.0 + 3.0 * n + half + (only[1] if only else 0.0)
            for side in (0, 1):
                cost = 3.0 * n + far + 40.0 * side
                if up:
                    x, y = c - off, (sh.box[3] + d if side == 0 else sh.box[1] - d)
                    ends = (r0, y + half) if side == 0 else (y - half, r1)
                    seg = ((c, ends[0]), (c, ends[1]))
                    end = ((c, r0), (0, -1)) if side == 0 else ((c, r1), (0, 1))
                else:
                    x, y = (sh.box[0] - d if side == 0 else sh.box[2] + d), c + off
                    ends = (x - half, r1) if side == 0 else (r0, x + half)
                    seg = ((ends[0], c), (ends[1], c))
                    end = ((r1, c), (1, 0)) if side == 0 else ((r0, c), (-1, 0))
                out.append(_Place(cost, [_dim_box(dim, x, y)], [("dim", seg)], _set(dim, x, y), end))
    return out


def _straight(e):
    """直线，或者侧着看成一条直线的圆（TechDraw 给的是样条）。"""
    if e.Curve.TypeId == "Part::GeomLine":
        return True
    a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
    L = (b - a).Length
    return L > 1e-6 and all((q - a).cross(b - a).Length / L < 1e-4 for q in e.discretize(9))


def _targets(sh, sub):
    """箭头可以指的地方：[(加价, at, 点, 上 / 下, [折线离边多远])]。
    横的边：指引线竖着下来；台肩、端面：从空的一边水平指过去；圆弧：上下的竖着指，左右的水平指。"""
    e = sh.view.getEdgeByIndex(int(sub[4:]))
    a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
    out = []

    def at_(t):
        p, d = gdt._edge_point(sh.view, sub, t)
        return (p.x * sh.k, p.y * sh.k), d

    if (b - a).Length < 1e-9:                        # 整圆：只有正上方那一点
        p, _d = at_(0.5)
        out = [(0.0, 0.5, p, 1, [0.0])]
        for t, f, edge in ((0.25, 1, sh.box[2]), (0.75, -1, sh.box[0])):     # 从左右两边水平引到零件外面再拐：不用穿过整个零件
            q, _d = at_(t)
            far = (edge - q[0]) * f
            if 0.0 <= far < 0.4 * (sh.box[2] - sh.box[0]):
                out += [(4.0 + 0.3 * far, t, q, up, [f * (far + m) for m in (3.0, 8.0, 14.0)]) for up in (1, -1)]
        return out
    if _straight(e) and abs(a.x - b.x) < 1e-6:
        for f in (1, -1):                           # 空的一边：这一侧 1.6 mm 处没有材料的那几段
            c = None if abs(a.x * sh.k - f * sh.end) < 0.05 else sh.cols.get(int(math.floor(a.x * sh.k + f * 1.6)))    # 最外的端面，外面只有轴线
            free = []
            for n in range(101):
                p, _d = at_(n / 100.0)
                if c is None or p[1] < c[0] - 0.2 or p[1] > c[1] + 0.2:
                    free.append((n / 100.0, p))
            for up in (1, -1):
                part = [q for q in free if (q[1][1] >= 0) == (up > 0)]
                if part and (c is not None or abs(a.x * sh.k - f * sh.end) < 0.05 or sh.box[0] + 1 > a.x * sh.k or a.x * sh.k > sh.box[2] - 1):
                    t, p = part[len(part) // 2]
                    out.append((0.0 if up > 0 else 4.0, t, p, up, [q * f for q in (2.6, 3.5, 5.0, 7.0, 13.0, 25.0, 31.0)]))
        if not out:                                 # 藏在里面的端面（沉孔底、止口底）：水平引到零件外面再拐
            for n, t in enumerate((0.5, 0.3, 0.7)):
                p, _d = at_(t)
                for f, edge in ((1, sh.box[2]), (-1, sh.box[0])):
                    far = (edge - p[0]) * f
                    out += [(4.0 + 0.6 * far + n, t, p, up, [f * (far + m) for m in (3.0, 7.0, 12.0)]) for up in (1, -1)]
        return out
    for n, t in enumerate((0.5, 0.3, 0.7, 0.2, 0.8, 0.1, 0.9)):
        p, d = at_(t)
        up = 1 if p[1] >= -1e-6 else -1
        if _straight(e) or abs(d.x) >= abs(d.y):
            out.append((1.0 * n, t, p, up, [0.0]))
        else:
            f = 1 if p[0] > e.Curve.Center.x * sh.k else -1
            out += [(1.0 * n, t, p, u, [4.0 * f, 8.0 * f, 14.0 * f, 20.0 * f]) for u in (1, -1)]
    return out


def _callout_places(sh, sub0, w, h, base, stand, draw):
    """公差框、粗糙度：框 w × h，框底离指引线高度 base（公差框的指引线在框的半高）。
    stand：能不能直接立在边上（粗糙度）。draw(边, offset, at, elbow) 落实。回转体上下两条边是同一个面，两边都能标。"""
    out = []
    for extra, sub in ((0.0, sub0), (4.0, sh.mirror(sub0))):
        if sub is None:
            continue
        e = sh.view.getEdgeByIndex(int(sub[4:]))
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        flat = (b - a).Length > 1e-9 and _straight(e) and abs(a.y - b.y) < 1e-6
        for more, at, (px, py), up, elbows in _targets(sh, sub):
            if stand is not None and flat and up > 0:
                box = (px - stand, py + 0.3, px - stand + w, py + h)
                out.append(_Place(extra + more * 0.5, [box], [], lambda sub=sub, at=at: draw(sub, None, at, 0.0)))
            edge = sh.box[3] if up > 0 else sh.box[1]
            for row in range(50):
                y = edge + up * ((base if up > 0 else h - base) + 1.2 + 1.5 * row)
                if abs(y - py) < 4.0:
                    continue                        # 箭头放不下
                for side in (1, -1):
                    for e2 in elbows:
                        kx = px + e2
                        x0 = kx + side * 3.0        # 框的近端
                        box = (x0 if side > 0 else x0 - w, y - base, x0 + w if side > 0 else x0, y - base + h)
                        segs = [("lead", ((kx, py), (kx, y))), ("lead", ((kx, y), (x0, y)))]
                        if e2:
                            segs.append(("lead", ((px, py), (kx, py))))
                        cost = 14.0 + extra + more + 1.0 * row + abs(e2) * 0.4
                        out.append(_Place(cost, [box], segs, lambda sub=sub, o=(x0 - px, y - py), at=at, e2=e2:
                                          draw(sub, o, at, e2)))
    if stand is not None and sub0 in sh.frames:  # 同一个面有公差框：站在框上（GB/T 131-2006 6.2）
        f = sh.frames[sub0]
        t = _targets(sh, sub0)[0]
        for sx in (0.0, -2.2, f[2] - f[0] - w):
            box = (f[0] + sx, f[3] + PAD + 0.1, f[0] + sx + w, f[3] + h)
            if f[0] < box[0] + stand < f[2]:
                out.append(_Place(3.0 - 0.2 * sx if sx <= 0 else 4.0, [box], [],
                                  lambda sub=sub0, o=(box[0] + stand - t[2][0], f[3] - t[2][1]), at=t[1]: draw(sub, o, at, None)))
    return out


def _callouts(sh, syms):
    todo = []
    for sym in syms:
        if "WQGeomTol" in sym.PropertiesList:
            tag = json.loads(sym.WQGeomTol)
            data = tag["data"]
            if data[0] == "datum":
                continue
            w, h = gdt.frame_svg(*data)[1:3]
            f = tag.get("frame") or {}
            w = f.get("w", w)

            def draw(sub, o, at, elbow, sym=sym, data=data):
                gdt.layout_tolerance(sym, sh.view, sub, data, o, at, elbow)

            todo.append((0, sym, tag["edge"], w, gdt.H, gdt.H / 2, None, draw))
        elif roughness.PROP in sym.PropertiesList:
            tag = json.loads(getattr(sym, roughness.PROP))
            w, h, left = roughness.size(tag["value"])

            def draw(sub, o, at, elbow, sym=sym, tag=tag):
                roughness.layout(sym, sh.view, sub, tag["value"], o, at, elbow)

            todo.append((1, sym, tag["edge"], w, h, 0.0, left, draw))
    return todo


def _keep_off(sh, sub, places):
    """指表面的公差框：箭头离这段圆柱的直径尺寸线不到 4 mm 就加价——对齐了就成了指轴线（GB/T 1182）。"""
    for subs, up, c in sh.dia:
        if sub in subs or sh.mirror(sub) in subs:
            for p in places:
                a, b = (p.segs[2] if len(p.segs) == 3 else p.segs[0])[1]
                i = 0 if up else 1
                if abs(a[i] - b[i]) < 1e-6 and abs(a[i] - c) < 4.0:
                    p.cost += 60.0 + 60.0 * (1 - abs(a[i] - c) / 4.0)
    return places


def _of_axis(call):
    """公差框管的是轴线、孔心，不是表面。"""
    if call[0] != 0:
        return False
    key, _v, dia = json.loads(call[1].WQGeomTol)["data"][:3]
    return bool(dia) or key in ("position", "coaxiality", "symmetry")


def _axis_places(sh, call, end):
    """指轴线的公差框：箭头指在直径尺寸线没有字的那一头，指引线是尺寸线的延长。"""
    _k0, _sym, sub0, w, h, base, _st, draw = call
    (px, py), (ux, uy) = end
    sub = at = None
    for s in (sub0, sh.mirror(sub0)):
        if s is None:
            continue
        e = sh.view.getEdgeByIndex(int(s[4:]))
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        if (b - a).Length < 1e-9:                    # 整圆
            c = e.Curve.Center
            t = math.degrees(math.atan2(py - c.y * sh.k, px - c.x * sh.k))
            sub, at = s, 0.5 + math.remainder(t - 90.0, 360.0) / 360.0
            break
        i = 0 if ux == 0 else 1                     # 沿轴线的坐标
        lo, hi = sorted((a[i] * sh.k, b[i] * sh.k))
        if abs(a[1 - i] * sh.k - (px, py)[1 - i]) < 0.05 and hi - lo > 1e-6:
            sub, at = s, ((px, py)[i] - lo) / (hi - lo)
            break
    if sub is None:
        return []
    out = []
    for n in range(60):
        L = 7.0 + 1.5 * n
        kx, ky = px + ux * L, py + uy * L
        for side in (1, -1):
            if (ux * L + side * 3.0) * side <= 0.5:  # 框要在箭头的外侧，不然引线折回来
                continue
            x0 = kx + side * 3.0
            m = 2.0 if ux else 0.0                  # 孔的框在尺寸界线中间，界线还要伸出尺寸线一截：多留一点
            box = (x0 - m if side > 0 else x0 - w - m, ky - base - m, x0 + w + m if side > 0 else x0 + m, ky - base + h + m)
            segs = [("lead", ((px, py), (kx, ky))), ("lead", ((kx, ky), (x0, ky)))]
            out.append(_Place(1.0 * n + (0.0 if side > 0 else 0.5), [box], segs,
                              lambda o=(x0 - px, ky - py): draw(sub, o, at, 0.0)))
    return out


def _groups(dims, a):
    """同向的长度尺寸分层：短的在里，首尾相接、互不重叠的排在同一行。返回 [[(尺寸, 起, 止)]]。"""
    items = []
    for d in dims:
        p = _dim_points(d)
        c = sorted(q[a] for q in p)
        items.append((d, c[0], c[-1]))
    items.sort(key=lambda t: t[2] - t[1])
    rows = []
    for it in items:
        for row in rows[-1:]:                       # 只看最外一行：里面的行外头已经有东西了
            if all(it[1] >= o[2] - 1e-6 or it[2] <= o[1] + 1e-6 for o in row):
                row.append(it)
                break
        else:
            rows.append([it])
    return [sorted(r, key=lambda t: t[1]) for r in rows]


def _row_places(sh, row, a):
    """一行长度尺寸一起放。a = 0：横的，在下方；a = 1：竖的，在右边。"""
    out = []
    for n in range(24):
        for side in (0, 1):
            d = FIRST + LEVEL / 2 * n
            if a == 0:
                line = sh.box[1] - d if side == 0 else sh.box[3] + d
            else:
                line = sh.box[2] + d if side == 0 else sh.box[0] - d
            # 字挤不下两条界线之间的，挪到旁边：先都居中，再把挤的往外挪
            for out_ in (0, 1, -1, 2) if len(row) > 1 else (0, 1, -1):    # 2：两头的字各往外挪（8±0.1、10±0.1 挨着时）
                boxes, segs, acts = [], [], []
                for j_, (dim, c0, c1) in enumerate(row):
                    off, h = _font(dim), _len(dim) / 2
                    c = (c0 + c1) / 2
                    seg0, seg1 = c0, c1
                    way = out_ if out_ != 2 else -1 if j_ == 0 else 1 if j_ == len(row) - 1 else 0
                    if way and 2 * h > c1 - c0:
                        c = c1 + h + 1.5 if way > 0 else c0 - h - 1.5
                        seg0, seg1 = min(c0, c - h), max(c1, c + h)
                    x, y = (c, line + off) if a == 0 else (line - off, c)
                    boxes.append(_dim_box(dim, x, y))
                    pts = _dim_points(dim)
                    if a == 0:
                        segs.append(("dim", ((seg0, line), (seg1, line))))
                        for q in pts:             # 界线从零件外沿算起（贴着轮廓线的那一截不算）
                            col = sh.cols.get(int(math.floor(q[0])), (q[1], q[1]))
                            y0 = min(q[1], col[0]) - 0.5 if side == 0 else max(q[1], col[1]) + 0.5
                            segs.append(("ext", ((q[0], y0), (q[0], line))))
                    else:
                        segs.append(("dim", ((line, seg0), (line, seg1))))
                        for q in pts:
                            x0 = q[0] if (q[0] > 0) == (side == 0) else (sh.box[2] if side == 0 else sh.box[0])
                            segs.append(("ext", ((x0 + (0.5 if side == 0 else -0.5), q[1]), (line, q[1]))))
                    acts.append(_set(dim, x, y))
                own = sum(1 for i, b in enumerate(boxes) for c_ in boxes[i + 1:] if _hit(b, c_, PAD))
                own_s = sum(1 for i, b in enumerate(boxes) for j, s in enumerate(segs) if s[0] == "ext" and _through(s[1], b))
                cost = 4.0 * n + 60.0 * side + (6.0 if out_ else 0.0) + BIG * own + 40.0 * own_s

                def do(acts=acts):
                    for f in acts:
                        f()

                out.append(_Place(cost, boxes, segs, do))
    return out


def _circle_places(sh, dim):
    """圆、圆弧的直径 / 半径：引到轮廓外面。"""
    e = sh.view.getEdgeByIndex(int(_subs(dim)[0][4:]))
    c, r = e.Curve.Center, e.Curve.Radius * sh.k
    cx, cy = c.x * sh.k, c.y * sh.k
    half, off = _len(dim) / 2, _font(dim)
    full = e.LastParameter - e.FirstParameter > 2 * math.pi - 1e-3
    mid = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
    amid = math.atan2(mid.y - c.y, mid.x - c.x)
    out = []
    for n in range(24):
        t = math.radians(45 + 15 * n)
        if dim.Type == "Radius" and not full and abs(math.remainder(t - amid, 2 * math.pi)) > (e.LastParameter - e.FirstParameter) / 2 - 0.05:
            continue
        ux, uy = math.cos(t), math.sin(t)
        if abs(ux) < 0.2:                           # 字竖起来不好读
            continue
        slant = abs(math.remainder(t - math.radians(45), math.pi / 2))
        s = 1 if ux > 0 else -1                     # 字在线的上方
        for m in range(40):
            d = r + 5.0 + half + 4.0 * m
            x, y = cx + ux * d - uy * s * off, cy + uy * d + ux * s * off
            tail = r + 6.0 if dim.Type == "Diameter" else 0.0
            seg = ((cx + ux * (d + half), cy + uy * (d + half)), (cx - ux * tail, cy - uy * tail))
            end = ((cx - ux * r, cy - uy * r), (-ux, -uy)) if dim.Type == "Diameter" and full else None
            out.append(_Place(1.5 * m + 10.0 * slant, _dim_boxes(dim, x, y), [("dim", seg)], _set(dim, x, y), end))
    return out


def _aligned_datum(sh, syms, dim):
    """贴在这段圆柱轮廓线上的基准符号（没有返回 None）。"""
    edges = set(_subs(dim))
    i = 1 if dim.Type == "DistanceY" else 0
    rims = [q[i] for q in _dim_points(dim)] if _is_dia(dim) and all(q.startswith("Vertex") for q in edges) else []     # 选两条边标的，认边就够：同样粗的两段轴不能认错
    for s in syms:
        if "WQGeomTol" in s.PropertiesList:
            t = json.loads(s.WQGeomTol)
            if t["data"][0] != "datum":
                continue
            if t["edge"] in edges:
                return s
            ps = next((q for j, _e, q in sh.lines if j == int(t["edge"][4:])), [])      # 直径是从两个角点量的：贴在同一条轮廓线上也算
            if len(ps) == 2 and abs(ps[0][i] - ps[1][i]) < 0.01 and any(abs(ps[0][i] - r) < 0.01 for r in rims):
                return s
    return None


def _crowded(sh, dim, calls):
    """这段圆柱短（图上不到 25 mm），又标着公差框或粗糙度。"""
    lo, hi, _a, _b = _dia_span(dim)
    return hi - lo < 25.0 and any(c[2] in _subs(dim) for c in calls)


def arrange_view(page, view, others):
    """排一个视图。others：别的视图、标题栏等在图纸上的框。返回 (没找到空位的对象名, 尺寸线在图纸上占的细框)。"""
    sh = _Sheet(page, view, others)
    if not sh.lines:
        return [], []
    dims = [o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension" and _dim_view(o) == view]
    syms = [o for o in page.Views if o.TypeId == "TechDraw::DrawViewSymbol" and getattr(o, "Owner", None) == view]
    calls = _callouts(sh, syms)
    move = {c[1].Name for c in calls}
    still = []                                        # 不动的：剖切符号、断面标题、别的
    for s in syms:
        if s.Name not in move:
            still += [(s, _shift(b, float(s.X), float(s.Y))) for b in _symbol_boxes(s)]
    still += [(q, b) for q in page.Views if q.TypeId == "TechDraw::DrawViewSection" and getattr(q, "BaseView", None) == view
              for b in _cut_marks(sh, q)]
    still += [(q, (float(q.X) * sh.k - 7, float(q.Y) * sh.k - 7, float(q.X) * sh.k + 7, float(q.Y) * sh.k + 7))
              for q in page.Views if q.TypeId == "TechDraw::DrawViewBalloon" and q.SourceView == view]       # 零件序号
    for a in page.Views:
        if a.TypeId == "TechDraw::DrawViewAnnotation" and getattr(a, "Owner", None) == view:
            still.append((a, _shift(_note_box(a), float(a.X), float(a.Y))))
    cut = view.isDerivedFrom("TechDraw::DrawViewSection") or any(getattr(o, "WQType", "") == "WQAlignedCut" for o in view.Source)
    flat = _thin(sh)
    if not cut and not any(_is_dia(d) and d.Type == ("DistanceY" if flat == "x" else "DistanceX") for d in dims):
        flat = ""                                     # 没剖开的视图：薄的那个方向上标着直径，才是侧着看的盘
    disc = [d for d in dims if flat and _is_dia(d) and d.Type == ("DistanceY" if flat == "x" else "DistanceX")]   # 盘类：直径像长度一样一层层排在两侧
    dia = [d for d in dims if _is_dia(d) and d not in disc]
    rnd = [d for d in dims if d.Type in ("Diameter", "Radius")]
    rows = {0: [d for d in dims if d.Type == "DistanceX" and d not in dia + disc],
            1: [d for d in dims if d.Type == "DistanceY" and d not in dia + disc]}
    for d in dims:                                    # 斜的、角度：不动
        if d not in dia + disc and d not in rnd and d not in rows[0] and d not in rows[1]:
            still += [(d, b) for b in _dim_boxes(d)]
    datum = {d.Name: _aligned_datum(sh, syms, d) for d in dia}
    ring = {d.Name: _aligned_datum(sh, syms, d) for d in disc}
    datum.update(ring)
    moving = {x.Name for x in datum.values() if x is not None}
    fixed = [b for o, b in still if o.Name not in moving]
    short = [d for d in dia if datum[d.Name] is not None or _crowded(sh, d, calls)]

    def room(c):                                      # 台肩、短边先放：能去的地方少；公差框先于粗糙度（粗糙度可以站在框上）
        b = view.getEdgeByIndex(int(c[2][4:]))
        p, q = b.Vertexes[0].Point, b.Vertexes[-1].Point
        return b.Length * sh.k > 60, abs(p.x - q.x) > 1e-6, c[0], b.Length

    axial = {}                                        # 直径尺寸 → 指它轴线的公差框
    for c in calls:
        if _of_axis(c):
            own = {c[2], sh.mirror(c[2])}
            d = next((d for d in dia + [q for q in rnd if q.Type == "Diameter"] if own & set(_subs(d))), None)
            if d is not None:
                axial.setdefault(d.Name, []).append(c)
    tied = {c[1].Name for cs in axial.values() for c in cs}
    order = sorted((c for c in calls if c[1].Name not in tied), key=room)
    layers = [_groups(rows[a], a) for a in (0, 1)]

    def lay(choice):
        """按 choice 摆短轴段的直径，再摆别的。返回 (总代价, 没空位的)。"""
        sh.clear()
        sh.boxes = list(fixed)
        bad = []

        def put(names, places):
            if sh.put(places) >= BIG:
                bad.extend(names)

        def put_dia(d, places):
            put([d.Name], places)
            end = sh.last.end if sh.last else None
            if sh.last and _is_dia(d):
                (a, _b), = [q for _kind, q in sh.last.segs]
                up = d.Type == "DistanceY"
                sh.dia.append((set(_subs(d)), up, a[0] if up else a[1]))
            for c in axial.get(d.Name, []):
                _o, sym, sub, w, h, base, stand, draw = c
                loose = _callout_places(sh, sub, w, h, base, stand, draw)
                for q in loose:
                    q.cost += 200.0                 # 对齐的地方实在放不下才错开
                put([sym.Name], (_axis_places(sh, c, end) if end else []) + loose)

        def put_rows():
            for a in (0, 1):
                for row in layers[a]:
                    put([d.Name for d, _p, _q in row], _row_places(sh, row, a))

        if flat:                                      # 盘类：厚度就在盘的正下方，先占住；粗糙度、公差框让它
            put_rows()
        for d in sorted(disc, key=lambda q: _span(q)):
            a = 1 if d.Type == "DistanceY" else 0
            c = sorted(q[a] for q in _dim_points(d))
            ps = _row_places(sh, [(d, c[0], c[-1])], a)
            near = sum(q[1 - a] for q in _dim_points(d)) / len(_dim_points(d))      # 从近的那一侧引出，界线不穿过零件
            mid = (sh.box[1 - a] + sh.box[3 - a]) / 2
            for p in ps:
                line = p.segs[0][1][0][1 - a]
                p.cost += 80.0 if (line > mid) != (near > mid) else 0.0
            put([d.Name], ps)
            s = ring[d.Name]
            if s is not None and sh.last:             # 基准是这个圆柱的轴线：三角放在尺寸界线上，和尺寸线对齐
                line = sh.last.segs[0][1][0][1 - a]
                x, y = (line, float(s.Y)) if a == 1 else (float(s.X), line)
                sh.boxes += [_shift(b, x, y) for b in _symbol_boxes(s)]
                sh.acts.append(_set(s, x, y))
        for d in short + [d for d in dia if d not in short]:
            put_dia(d, _dia_places(sh, d, choice.get(d.Name)))
            s = datum[d.Name]
            if s is not None:                         # 基准三角跟着尺寸线走，两者对齐
                lo, hi, _a, _b = _dia_span(d)
                c = lo + (hi - lo) * choice[d.Name][0]
                x, y = (c, float(s.Y)) if d.Type == "DistanceY" else (float(s.X), c)
                sh.boxes += [_shift(b, x, y) for b in _symbol_boxes(s)]
                sh.acts.append(_set(s, x, y))
        for _o, sym, sub, w, h, base, stand, draw in order:
            n = len(sh.boxes)
            places = _callout_places(sh, sub, w, h, base, stand, draw)
            put([sym.Name], _keep_off(sh, sub, places) if stand is None else places)
            if stand is None and len(sh.boxes) > n:
                sh.frames[sub] = sh.boxes[-1]
        if not flat:
            put_rows()
        for d in rnd:
            put_dia(d, _circle_places(sh, d))
        return sh.total, bad

    choice = {d.Name: (0.5, 0.0) for d in short}
    if order:                                         # 短轴段上挤着好几样：直径往左 / 往右让一让、抬高一点，挑整体最好的
        best = lay(choice)[0]
        for d in short:
            for t in (0.5, 0.25, 0.75):
                for lift in (0.0, 6.0, 12.0, 18.0):
                    trial = dict(choice)
                    trial[d.Name] = (t, lift)
                    c = lay(trial)[0] + 6.0 * abs(t - 0.5) + lift * 0.5
                    if c < best - 0.5:
                        best, choice = c, trial
    _c, bad = lay(choice)
    for f in sh.acts:
        f()
    vx, vy = gdt._view_xy(view)
    thin = [_shift((min(a[0], b[0]) - 0.3, min(a[1], b[1]) - 0.3, max(a[0], b[0]) + 0.3, max(a[1], b[1]) + 0.3), vx, vy)
            for _kind, (a, b) in sh.segs if abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6]
    return bad, thin


def _cut_marks(sh, sec):
    """FreeCAD 剖视图在原视图两端画的剖切符号（粗短线、箭头、字母）占的框：不是图上的对象，要自己算。"""
    from . import drawviews

    u, v, _n = drawviews.view_axes(sh.view)
    look = V(sec.SectionNormal) * -1
    dx, dy = look.dot(u), look.dot(v)
    if min(abs(dx), abs(dy)) > 1e-6 or abs(dx) + abs(dy) < 1e-6:
        return []                                       # 斜着剖的不管
    c = drawviews._source_shape(sh.view.Source)
    lo, hi = drawviews._extent(c, u if abs(dx) > 0.5 else v)
    o = V(sec.SectionOrigin)
    if abs(dx) > 0.5:
        x = (o.dot(u) - (lo + hi) / 2) * sh.k
        return [(x - 16.0, y0, x + 16.0, y0 + 14.0) for y0 in (sh.box[3] + 1.0, sh.box[1] - 15.0)]
    y = (o.dot(v) - (lo + hi) / 2) * sh.k
    return [(x0, y - 16.0, x0 + 14.0, y + 16.0) for x0 in (sh.box[2] + 1.0, sh.box[0] - 15.0)]


def _view_box(view):
    from . import removedsection

    try:
        _u, _v, _n, _s, (a0, a1), (b0, b1) = removedsection._frame(view)
    except Exception:
        return None
    k, (x, y) = _k(view), gdt._view_xy(view)
    w, h = (a1 - a0) * k / 2, (b1 - b0) * k / 2
    return x - w, y - h, x + w, y + h


def _owner_view(o):
    if o.TypeId == "TechDraw::DrawViewDimension":
        return _dim_view(o)
    if o.TypeId == "TechDraw::DrawViewBalloon":
        return o.SourceView
    return getattr(o, "Owner", None)


def _removed(v):
    """移出断面：可以挪开让位。装配全剖视要和原视图对正，不挪。"""
    return bool(getattr(v, "WQSectionLetter", "")) and not any(getattr(q, "WQType", "") == "WQAsmSection" for q in v.Source)


def _step_aside(page, view, views, lines):
    """移出断面让开别的视图和它们的尺寸：带着自己的字整体往外挪，挪到不压为止。"""
    boxes = text_boxes(page)
    mine = [b for o, b in boxes if _owner_view(o) == view] + [_view_box(view)]
    rest = [b for o, b in boxes if _owner_view(o) != view] + [_view_box(v) for v in views if v != view]
    rest = [b for b in rest if b] + lines
    own = (min(b[0] for b in mine), min(b[1] for b in mine), max(b[2] for b in mine), max(b[3] for b in mine))
    W, H = float(page.PageWidth), float(page.PageHeight)
    steps = sorted(((abs(i) + abs(j) * 1.5, i * 4.0, j * 4.0) for i in range(-70, 71) for j in range(-70, 71)))
    for _c, dy, dx in steps:                         # 先上下（留在剖切位置的延长线上），再左右
        b = _shift(own, dx, dy)
        if b[0] < 27 or b[1] < 12 or b[2] > W - 12 or b[3] > H - 12:
            continue
        if not any(_hit(b, o, 3.0) for o in rest):
            if dx or dy:
                view.X, view.Y = float(view.X) + dx, float(view.Y) + dy
            return True
    return False


def _spread(page, views, lines):
    """投影组里两个视图之间放不下尺寸：把视图间距拉大。动了返回 True。"""
    grew = False
    boxes = text_boxes(page)
    for g in page.Views:
        if g.TypeId != "TechDraw::DrawProjGroup" or not getattr(g, "AutoDistribute", False):
            continue
        need = {"spacingX": 0.0, "spacingY": 0.0}
        mine = [v for v in g.Views if v in views]
        for v in mine:
            stuff = [b for o, b in boxes if _owner_view(o) == v] + lines.get(v.Name, [])
            a = _view_box(v)
            for w in mine:
                b = _view_box(w)
                if w == v or a is None or b is None:
                    continue
                for q in stuff:
                    if not _hit(q, b, 4.0):
                        continue
                    if b[3] <= a[1] or b[1] >= a[3]:
                        n = b[3] + 4.0 - q[1] if b[3] <= a[1] else q[3] + 4.0 - b[1]
                        need["spacingY"] = max(need["spacingY"], n)
                    else:
                        n = b[2] + 4.0 - q[0] if b[2] <= a[0] else q[2] + 4.0 - b[0]
                        need["spacingX"] = max(need["spacingX"], n)
        old = {k: getattr(g, k) for k in need}
        for k, n in need.items():
            if n > 0.1:
                setattr(g, k, float(old[k]) + min(n, 40.0) + 0.5)
        if max(need.values()) <= 0.1:
            continue
        g.recompute()
        W, H = float(page.PageWidth), float(page.PageHeight)
        if any(b and (b[0] < 27 or b[1] < 12 or b[2] > W - 12 or b[3] > H - 12) for b in map(_view_box, mine)):
            for k, n in old.items():                  # 图纸放不下：退回去
                setattr(g, k, n)
            g.recompute()
            continue
        grew = True
    return grew


def _once(page, views, loose, settled=False, keep=False):
    """每个视图排一遍。loose：同一投影组里别的视图先不管（随后把视图间距拉开）。settled：已经排过一遍，后面视图的字也要让。keep：技术要求不挪，尺寸让它。返回 (没空位的, {视图: 尺寸线占的细框})。"""
    from . import cosmetic, techreq

    note = techreq.find(page)
    bad, lines = [], {}
    for v in views:
        cosmetic._geometry_ready(v, 2.0)
        sect = _removed(v)
        fixed = []
        mates = [x for g in v.InList if loose and g.TypeId == "TechDraw::DrawProjGroup" and getattr(g, "AutoDistribute", False)
                 for x in g.Views]
        for o, b in text_boxes(page):
            own = _owner_view(o)
            if o == note and not keep:
                continue                              # 技术要求可以挪：尺寸先排，排完它再让
            if own == v or own in mates or (_removed(own) and not sect):
                continue                              # 断面后面会自己让开，主视图不迁就它
            if own in views and own.Name not in lines and own != v and not settled:
                continue                              # 还没排到的视图：它的字等会儿才动
            fixed.append(b if o != note else (b[0] - 4.0, b[1] - 1.0, b[2] + 4.0, b[3] + 1.0))      # 汉字宽度是估的，两边多留一点
        fixed += [_view_box(o) for o in views if o != v and o not in mates and (sect or not _removed(o))]
        fixed += [b for o in views if o != v and o not in mates and o.Name in lines for b in lines[o.Name]]    # 排好的视图的尺寸线：字也不压
        b_, seg = arrange_view(page, v, [b for b in fixed if b])
        bad += b_
        if sect and not _step_aside(page, v, views, [b for q in lines.values() for b in q]):
            bad.append(v.Name)
        lines[v.Name] = seg
    return bad, lines


def arrange(page):
    """排整张图。返回没找到空位的对象名（空的就是全排开了）。"""
    from . import cosmetic, modelitems

    doc = page.Document
    views = [v for v in cosmetic._part_views(page) if v.Source and not v.isDerivedFrom("TechDraw::DrawViewSection")]
    views += [v for v in cosmetic._part_views(page) if v not in views and getattr(v, "Source", None)]
    views.sort(key=_removed)
    for v in views:
        cosmetic._geometry_ready(v, 2.0)
    _square([o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension" and o.References2D])
    for n in range(5):
        bad, lines = _once(page, views, n == 0)
        if not _spread(page, views, lines) and n:
            break
    doc.recompute()
    ours = {v.Name for v in views}
    if any(all(getattr(_owner_view(page.Document.getObject(n)), "Name", "") in ours for n in q) for q in overlaps(page) + struck(page)):
        bad, lines = _once(page, views, False, settled=True)      # 先排的视图没料到后排的视图要占哪里：再排一遍
        doc.recompute()
    from . import techreq

    note = techreq.find(page)
    if note is not None:
        home = float(note.X), float(note.Y)
        techreq.clear_of(page, note, [b for q in lines.values() for b in q])
        if any(note.Name in q for q in overlaps(page)):          # 图挤，技术要求没地方让：放回原处，反过来尺寸让它（12-28 减速箱箱体）
            note.X, note.Y = home
            techreq.clear_of(page, note, still=True)
            bad, lines = _once(page, views, False, settled=True, keep=True)
            doc.recompute()
    modelitems._nudge([o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension"])
    return bad


class ArrangeCommand:
    def GetResources(self):
        return {"MenuText": tr("自动排尺寸", "Arrange Dimensions"),
                "ToolTip": tr("把这张图的尺寸、公差框、粗糙度排开：直径在上、长度在下、总长在外，字和字不压",
                              "Lay out dimensions, tolerance frames and roughness marks so that no text overlaps"),
                "Pixmap": "TechDraw_ExtensionPosVertChainDimension"}

    def IsActive(self):
        from . import drawing

        return drawing.active_page() is not None

    def Activated(self):
        from . import drawing

        page = drawing.active_page()
        if page is None:
            return None
        doc = page.Document
        doc.openTransaction(tr("自动排尺寸", "Arrange Dimensions"))
        bad = arrange(page)
        doc.commitTransaction()
        if bad:
            FreeCAD.Console.PrintWarning(tr("自动排尺寸：{} 处没有空位，要手工拖一下：{}\n",
                                            "Arrange Dimensions: no free place for {}, move by hand: {}\n")
                                         .format(len(bad), ", ".join(doc.getObject(n).Label for n in bad)))
        else:
            FreeCAD.Console.PrintMessage(tr("自动排尺寸：排好了，没有互相压着的字\n", "Arrange Dimensions: done, no text overlaps\n"))
        return bad
