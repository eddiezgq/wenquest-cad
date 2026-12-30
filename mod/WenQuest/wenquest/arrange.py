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
CROSS = 30.0        # 线穿过线一处，抵得上往外挪多少
OUTSIDE = 7.0       # 短尺寸的箭头画在尺寸界线外面，伸出多少
INSIDE = 12.0       # 字放在轮廓里面的空处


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


def _overlay(s, t):
    """两段斜线叠在同一条直线上（两个同心圆的直径标在同一个方向）。"""
    dx, dy = s[1][0] - s[0][0], s[1][1] - s[0][1]
    L = math.hypot(dx, dy)
    if L < 1.0 or min(abs(dx), abs(dy)) < 1e-6 * L:
        return False
    if any(abs((q[0] - s[0][0]) * dy - (q[1] - s[0][1]) * dx) > 0.5 * L for q in t):
        return False
    a, b = sorted(((q[0] - s[0][0]) * dx + (q[1] - s[0][1]) * dy) / L for q in t)
    return min(b, L) - max(a, 0.0) > 1.0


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
    if dim.Type not in ("Diameter", "Radius") or _shelf(dim):
        return [_dim_box(dim, x, y)]
    return _slant_boxes(dim, x, y)


def _slant_boxes(dim, x, y, center=None):
    """沿尺寸线斜着写的字"""
    if center is None:
        e = _dim_view(dim).getEdgeByIndex(int(_subs(dim)[0][4:]))
        k = _k(_dim_view(dim))
        center = e.Curve.Location.x * k, e.Curve.Location.y * k
    dx, dy = x - center[0], y - center[1]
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


def _shelf(dim):
    """圆的尺寸画成“孔边一根引线 + 横线，字平着写在横线上”，不穿过圆心"""
    vo = getattr(dim, "ViewObject", None)
    return dim.Type == "Diameter" and str(getattr(vo, "RenderingExtent", "")) == "Confined" and str(getattr(vo, "StandardAndStyle", "")) == "ISO Referencing"


def _shelf_segs(x, y, half, off, cx, cy, r):
    """横线、引线两段：字中心在 (x, y)，圆心 (cx, cy)、半径 r"""
    s = 1 if x >= cx else -1
    k = x - s * half, y - off
    L = max(math.hypot(k[0] - cx, k[1] - cy), 1e-9)
    return [((k[0], k[1]), (x + s * half, k[1])), (k, (cx + (k[0] - cx) * r / L, cy + (k[1] - cy) * r / L))]


def lines_of(page):
    """图上每条尺寸线、尺寸界线、指引线：[(对象, 种类, 段)]，图纸坐标。种类 dim / ext / lead。"""
    out, cols = [], {}
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewDimension" and o.References2D:
            v = _dim_view(o)
            x, y, half = float(o.X), float(o.Y), _len(o) / 2
            segs = []
            if o.Type in ("DistanceX", "DistanceY"):
                i = 0 if o.Type == "DistanceX" else 1
                ps, c = _dim_points(o), _line_at(o)
                at = (x, y)[i]
                lo, hi = min(p[i] for p in ps), max(p[i] for p in ps)
                if not lo + half <= at <= hi - half:
                    lo, hi = (lo - OUTSIDE, hi + OUTSIDE) if 2 * half + 1.0 > hi - lo and lo < at < hi else (min(lo, at - half), max(hi, at + half))
                xy = (lambda along, across: (along, across)) if i == 0 else (lambda along, across: (across, along))
                segs.append(("dim", (xy(lo, c), xy(hi, c))))
                if v.Name not in cols:
                    cols[v.Name] = _Sheet(page, v, [])
                sh = cols[v.Name]
                if all(q.startswith("Edge") for q in _subs(o)):       # 选两条边标的：尺寸线落在边的中间没有界线，落在外面从近的那头引
                    es = [sorted(ps[j:j + 2], key=lambda q: q[1 - i]) for j in range(0, len(ps) - 1, 2)]
                    ps = [min(e, key=lambda q: abs(q[1 - i] - c)) for e in es if not e[0][1 - i] - 0.05 <= c <= e[1][1 - i] + 0.05]
                for p in ps:                              # 界线从零件外沿算起（贴着轮廓线的那一截不算）
                    near = sh.leave(p, i, 1 if c > p[1 - i] else -1)
                    if abs(near - c) > 1.0:
                        s = 0.5 if c > near else -0.5
                        segs.append(("ext", (xy(p[i], near + s), xy(p[i], c))))
            elif o.Type in ("Diameter", "Radius"):
                e = v.getEdgeByIndex(int(_subs(o)[0][4:]))
                k = _k(v)
                cx, cy, r = e.Curve.Location.x * k, e.Curve.Location.y * k, e.Curve.Radius * k
                L = math.hypot(x - cx, y - cy)
                if _shelf(o):
                    segs = [("dim", s) for s in _shelf_segs(x, y, half, _font(o), cx, cy, r)]
                    L = 0.0
                t = math.atan2(y - cy, x - cx)
                if L > 1e-6:
                    t -= math.asin(max(-1.0, min(1.0, _font(o) / L))) * (1 if math.cos(t) >= 0 else -1)
                ux, uy = math.cos(t), math.sin(t)
                near = 0.0 if o.Type == "Radius" else -r - 6.0
                if not segs:
                    segs.append(("dim", ((cx + ux * (L + half), cy + uy * (L + half)), (cx + ux * near, cy + uy * near))))
        elif o.TypeId == "TechDraw::DrawViewSymbol":
            tag = next((json.loads(getattr(o, q)) for q in ("WQGeomTol", roughness.PROP) if q in o.PropertiesList), {})
            lead, v = (tag.get("frame") or {}).get("lead"), getattr(o, "Owner", None)
            if not lead or v is None:
                continue
            at, ox, oy, elbow = lead
            p, _t = gdt._edge_point(v, tag["edge"], at)
            px, py = p.x * _k(v), p.y * _k(v)
            ps = [(px, py), (px + elbow, py), (px + elbow, py + oy), (px + ox, py + oy)] if elbow else \
                [(px, py), (px + ox - math.copysign(3.0, ox), py + oy), (px + ox, py + oy)]
            segs = [("lead", s) for s in zip(ps, ps[1:]) if math.dist(*s) > 1e-6]
        else:
            continue
        vx, vy = gdt._view_xy(v)
        out += [(o, kind, ((a[0] + vx, a[1] + vy), (b[0] + vx, b[1] + vy))) for kind, (a, b) in segs]
    return out


def crossings(page):
    """线穿过线、斜线叠着斜线的地方：[(名字, 名字)]，一处一条。两条尺寸界线相交不算（GB/T 4458.4 允许），共用同一条界线也不算。"""
    ls = lines_of(page)
    own = {}                                          # 每个尺寸自己的界线
    for o, k, q in ls:
        if k == "ext":
            own.setdefault(o.Name, []).append(q)

    def shared(o, k, ext):
        """o 的尺寸线碰到别人的界线，可它自己的界线就在同一个位置：几个尺寸从同一个台肩引出，不是交叉"""
        if k != "dim":
            return False
        i = 0 if abs(ext[0][0] - ext[1][0]) < 0.05 else 1
        return any(abs(q[0][i] - q[1][i]) < 0.05 and abs(q[0][i] - ext[0][i]) < 0.05 for q in own.get(o.Name, []))

    return [(a.Name, b.Name) for i, (a, ka, s) in enumerate(ls) for b, kb, t in ls[i + 1:]
            if a != b and not ka == kb == "ext" and (_cross(s, t) or _overlay(s, t))
            and not (kb == "ext" and shared(a, ka, t)) and not (ka == "ext" and shared(b, kb, s))]


# ---------------------------------------------------------------- 一个视图里排
class _Place:
    """一个候选位置：代价、文字框、线段（种类, 段）、落实的动作。"""

    __slots__ = ("cost", "boxes", "segs", "do", "end", "sub", "inside", "shelf", "over")

    def __init__(self, cost, boxes, segs, do, end=None, sub=None, inside=False, shelf=None):
        self.cost, self.boxes, self.segs, self.do = cost, boxes, segs, do
        self.end = end                              # 直径：尺寸线没有字的那一头（点、往外的方向）
        self.sub = sub                              # 圆：标在哪一个圆上
        self.over = None
        self.inside = inside                        # 可以放在轮廓里面没有线的空处
        self.shelf = shelf                          # 引线加横线的孔标注（公差框已经挂在横线下面）


_memo = {}                                           # 一次“自动排尺寸”里不变的东西（视图的线、大小）；用完清空


class _Sheet:
    """一个视图的场地：轮廓、别处的文字框、图框，和已经排好的东西。"""

    def __init__(self, page, view, others, wires=()):
        self.page, self.view = page, view
        self.k = _k(view)
        self.clear()
        vx, vy = gdt._view_xy(view)
        self.area = (27.0 - vx, 12.0 - vy, float(page.PageWidth) - 12.0 - vx, float(page.PageHeight) - 12.0 - vy)
        self.far = [_shift(b, -vx, -vy) for b in others]
        self.wires = [((a[0] - vx, a[1] - vy), (b[0] - vx, b[1] - vy)) for a, b in wires]      # 别的视图的尺寸线、引线
        kept = _memo.get(("sheet", view.Name))
        if kept is not None:                         # 同一次“自动排尺寸”里视图的线不会变：不重复读
            self.__dict__.update(kept)
            return
        self.radii, self.cone, self.flats = None, False, {}
        self.cells, self.cut = None, False
        self.straight = {0: [], 1: []}               # 竖的、横的轮廓线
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
            pts = [p.Point for p in (e.Vertexes[0], e.Vertexes[-1])] if line else e.discretize(max(25, min(121, int(e.Length * self.k / 2))))      # 大圆多分几段，弦才贴着弧
            pts = [(p.x * self.k, p.y * self.k) for p in pts]
            self.lines.append((i - 1, e, pts))
            for a, b in zip(pts, pts[1:]):
                n = max(1, int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 2))
                for j in range(n + 1):
                    x, y = a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n
                    c = self.cols.setdefault(int(math.floor(x)), [y, y])
                    c[0], c[1] = min(c[0], y), max(c[1], y)
        for _i, _e, ps in self.lines:
            for a in (0, 1):
                if abs(ps[0][a] - ps[-1][a]) < 0.01 and all(abs(q[a] - ps[0][a]) < 0.01 for q in ps):
                    self.straight[a].append((ps[0], ps[-1]))
        xs = [p[0] for _i, _e, ps in self.lines for p in ps]
        ys = [p[1] for _i, _e, ps in self.lines for p in ps]
        b = _view_box(view)
        self.end = (b[2] - b[0]) / 2 if b else 1e9       # 零件最外两个端面离视图中心多远（轴线还要伸出去一点）
        self.box = (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)
        if _memo:
            self.busy((0, 0, 0, 0))
            _memo[("sheet", view.Name)] = {k: getattr(self, k) for k in ("radii", "cone", "flats", "cells", "cut", "straight", "cols", "lines", "end", "box")}

    def clear(self):
        self.boxes, self.segs, self.acts, self.frames = [], [], [], {}
        self.total = 0.0
        self.ride = set()                           # 基准三角：本来就立在尺寸界线上，不算压线
        self.last = None
        self.dia = {}                               # 排好的直径：(两条轮廓边, 尺寸线竖着？, 位置)

    def leave(self, p, a, way):
        """尺寸界线从点 p 出发往尺寸线走（a = 0 是竖着走，way 往上 1 / 往下 −1），和轮廓线重合的那一截不算：返回离开轮廓的位置。"""
        at, moved = p[1 - a], True
        while moved:
            moved = False
            for q0, q1 in self.straight[a]:
                lo, hi = sorted((q0[1 - a], q1[1 - a]))
                if abs(q0[a] - p[a]) < 0.05 and lo - 0.05 < at < hi + 0.05:
                    far = hi if way > 0 else lo
                    if (far - at) * way > 0.05:
                        at, moved = far, True
        return at

    def point_at(self, sub):
        """一条边的中点（图纸 mm，相对视图）；边号不对的返回 None"""
        ps = next((q for j, _e, q in self.lines if j == int(sub[4:])), None)
        return None if not ps else ((ps[0][0] + ps[-1][0]) / 2, (ps[0][1] + ps[-1][1]) / 2)

    def point(self, sub):
        p = self.view.getVertexByIndex(int(sub[6:])).Point
        return p.x * self.k, p.y * self.k

    def levels(self, a):
        """侧着看成一条线的平面：[(起, 止, [(角点名, 点)])]，a = 0 是竖线（量横的尺寸用），a = 1 是横线"""
        if a in self.flats:
            return self.flats[a]
        from . import drawviews, modelitems

        out = self.flats[a] = []
        shape = drawviews._source_shape(self.view.Source)
        m = modelitems.ViewMap(self.view, shape)
        if not getattr(m, "vx", None):
            return out
        d = drawviews.view_axes(self.view)[a]
        vs = [("Vertex{}".format(i), (p.x * self.k, p.y * self.k)) for i, p in enumerate(m.vx)]
        ends = {(round(q[0], 2), round(q[1], 2)) for _i, _e, ps in self.lines for q in (ps[0], ps[-1])}      # 图上看得见的线的端点（孔心点不算）
        for f in shape.Faces:
            if f.Surface.TypeId != "Part::GeomPlane" or not f.Vertexes or abs(abs(V(f.Surface.Axis).dot(d)) - 1) > 1e-9:
                continue
            qs = [m.to_view(v.Point) for v in f.Vertexes]
            at = (qs[0].x, qs[0].y)[a] * self.k
            cs = [(q.x, q.y)[1 - a] * self.k for q in qs]
            hit = [(n, p) for n, p in vs if abs(p[a] - at) < 0.05 and min(cs) - 0.05 < p[1 - a] < max(cs) + 0.05 and (round(p[0], 2), round(p[1], 2)) in ends]
            if len(hit) > 1:
                out.append((min(cs), max(cs), hit))
        return out

    def busy(self, b):
        """框里有没有零件的线（四周留 1 mm）"""
        if self.cells is None:
            self.cells = set()
            for _i, _e, ps in self.lines:
                for p, q in zip(ps, ps[1:]):
                    n = max(1, int(max(abs(q[0] - p[0]), abs(q[1] - p[1])) * 2))
                    self.cells |= {(int(math.floor(p[0] + (q[0] - p[0]) * j / n)), int(math.floor(p[1] + (q[1] - p[1]) * j / n))) for j in range(n + 1)}
        return any((x, y) in self.cells for x in range(int(math.floor(b[0] - 1.0)), int(math.floor(b[2] + 1.0)) + 1)
                   for y in range(int(math.floor(b[1] - 1.0)), int(math.floor(b[3] + 1.0)) + 1))

    def siblings(self, sub):
        """竖的面被孔、凸起断成几段：同一个平面在图上的另外几段"""
        i = int(sub[4:])
        ps = next((q for j, _e, q in self.lines if j == i), None)
        if ps is None or abs(ps[0][0] - ps[-1][0]) > 0.01:
            return []
        lo, hi = sorted((ps[0][1], ps[-1][1]))
        out = []
        for a, b, hit in self.levels(0):
            if abs(hit[0][1][0] - ps[0][0]) > 0.05 or a > lo + 0.05 or b < hi - 0.05:
                continue
            for j, e, q in self.lines:
                n = "Edge{}".format(j)
                c, d = sorted((q[0][1], q[-1][1]))
                if j != i and n not in out and _straight(e) and abs(q[0][0] - ps[0][0]) < 0.01 and abs(q[-1][0] - ps[0][0]) < 0.01 and d - c > 3.0 \
                        and c > a - 0.05 and d < b + 0.05 and len(out) < 4:
                    out.append(n)
        return out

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
        if p.over is None:                           # 压不压零件：和别的字无关，只算一次
            p.over = sum(BIG if self.busy(b) else INSIDE if self.on_part(b) else 0.0 for b in p.boxes) if p.inside else BIG * sum(self.on_part(b) for b in p.boxes)
        cost = p.cost + p.over
        for b in p.boxes:
            if b[0] < self.area[0] or b[1] < self.area[1] or b[2] > self.area[2] or b[3] > self.area[3]:
                cost += BIG
            for o in self.boxes:
                cost += BIG if _hit(b, o, PAD) else 0
            for o in self.far:
                cost += BIG if _hit(b, o, PAD) else 0
            if cost >= limit:
                return cost
            for o in self.boxes:                     # 挨着别的字：能离远点就离远点
                cost += 2.0 if _hit(b, o, 5.0) else 0
            wide = b[0] - 0.4, b[1] - 0.4, b[2] + 0.4, b[3] + 0.4      # 框边正好落在线上也算压
            for _kind, s in self.segs:
                cost += 300.0 if _through(s, wide if _kind == "dim" else b) else 0
            for s in self.wires:
                cost += 300.0 if _through(s, b) else 0
        for kind, s in p.segs:
            if kind == "lead" and abs(s[0][0] - s[1][0]) < 1e-6 and self.pierces(s):
                cost += 400.0
            for o in self.boxes:
                cost += 300.0 if _through(s, o) else 0
                if kind == "lead" and _through(s, (o[0] - 0.8, o[1] - 0.4, o[2] + 0.8, o[3] + 0.4)):
                    cost += 60.0                    # 指引线贴着别的框边走
            for o in self.far:
                cost += (300.0 if kind == "dim" else 200.0 if kind == "ext" else 60.0) if _through(s, o) else 0       # 尺寸线穿过别的视图的字：和穿过自己的字一样不行
            if cost >= limit:
                return cost
            for t in self.wires if kind != "ext" else ():
                cost += CROSS if _cross(s, t) else 0
            for kind2, t in self.segs:
                if kind == kind2 == "ext":
                    continue
                if _close(s, t, 2.3):
                    cost += 150.0 if _close(s, t, 1.5) else 5.0
                elif _cross(s, t) or _overlay(s, t):
                    cost += CROSS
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

    def add(self, boxes, do):
        """跟着别的东西一起放的（基准三角）：不挑位置，记下来"""
        p = _Place(0.0, boxes, [], do)
        self.acts.append(do)
        self.boxes += boxes
        self.ride |= {id(b) for b in boxes}
        return p

    def blocked(self, pts, a, line):
        """直径（两条轮廓边）的尺寸界线引到 line，路上碰不碰零件的线"""
        self.busy((0, 0, 0, 0))
        for i in range(0, len(pts) - 1, 2):
            e = pts[i:i + 2]
            at, start = e[0][a], min((q[1 - a] for q in e), key=lambda q: abs(q - line))
            lo, hi = sorted((start, line))
            for q in range(int(math.floor(lo + (1.5 if lo == start else 0))), int(math.floor(hi - (1.5 if hi == start else 0))) + 1):
                if ((q, int(math.floor(at))) if a == 1 else (int(math.floor(at)), q)) in self.cells:
                    return True
        return False

    def drop(self, p):
        """拿掉排好的一个（准备重排）"""
        for all_, mine in ((self.boxes, p.boxes), (self.segs, p.segs), (self.acts, [p.do])):
            gone = {id(x) for x in mine}
            all_[:] = [x for x in all_ if id(x) not in gone]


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
        if not out:                                 # 台肩夹在两处凸起中间：外面还是空的，水平引到零件外面再拐
            for f in (1, -1):
                part = [q for q in _side_points(sh, sub) if q[2] == f]
                if part:
                    t, p, _f = part[len(part) // 2]
                    far = ((sh.box[2] if f > 0 else sh.box[0]) - p[0]) * f
                    out += [(1.0, t, p, up, [f * m for m in (3.0, 7.0, far + 3.0, far + 8.0, far + 14.0, far + 22.0)]) for up in (1, -1)]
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
            f = 1 if p[0] > e.Curve.Location.x * sh.k else -1
            out += [(1.0 * n, t, p, u, [4.0 * f, 8.0 * f, 14.0 * f, 20.0 * f]) for u in (1, -1)]
    return out


def _side_points(sh, sub):
    """竖直的面旁边空着的点：[(at, 点, 朝哪边)]"""
    e = sh.view.getEdgeByIndex(int(sub[4:]))
    a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
    if (b - a).Length < 1e-9 or not _straight(e) or abs(a.x - b.x) > 1e-6:
        return []
    sh.busy((0, 0, 0, 0))
    out = []
    for n in range(1, 20):
        p, _d = gdt._edge_point(sh.view, sub, n / 20.0)
        x, y = p.x * sh.k, p.y * sh.k
        for f in (1, -1):
            edge = sh.box[2] if f > 0 else sh.box[0]
            lo, hi = sorted((x + 1.5 * f, edge))
            if (edge - x) * f < 1.5 or not any((q, int(math.floor(y))) in sh.cells for q in range(int(math.floor(lo)), int(math.floor(hi)) + 1)):
                out.append((n / 20.0, (x, y), f))
    return out


def _callout_places(sh, sub0, w, h, base, stand, draw):
    """公差框、粗糙度：框 w × h，框底离指引线高度 base（公差框的指引线在框的半高）。
    stand：能不能直接立在边上（粗糙度）。draw(边, offset, at, elbow) 落实。回转体上下两条边是同一个面，两边都能标。"""
    out = []
    for extra, sub in [(0.0, sub0), (4.0, sh.mirror(sub0))] + [(2.0, q) for q in sh.siblings(sub0)]:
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
        for t, (px, py), f in _side_points(sh, sub):   # 竖的面：指引线从空的一边水平引出，框就在同一高度
            for L in (8.0, 12.0, 17.0, 23.0, 30.0, 38.0, 47.0, 57.0, 68.0, 80.0):
                x0 = px + f * L
                box = (x0 if f > 0 else x0 - w, py - base, x0 + w if f > 0 else x0, py - base + h)
                out.append(_Place(10.0 + extra + 6.0 * abs(t - 0.5) + 0.4 * L, [box], [("lead", ((px, py), (x0, py)))],
                                  lambda sub=sub, o=(x0 - px, 0.0), t=t: draw(sub, o, t, 0.0)))
    return out


def _on_frame(sh, sub0, w, h, stand, draw):
    """同一个面有公差框：粗糙度站在框上（GB/T 131-2006 6.2）"""
    out = []
    if sub0 in sh.frames:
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
    for subs, up, c in sh.dia.values():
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
            c = e.Curve.Location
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


def _near_side(sh, dim, a, side):
    """尺寸界线从离尺寸线近的那个角点引出，不横穿整个零件。只在同一个平面的角点之间换，换了以后数值不变。返回要换的参照（不用换是 None）。"""
    subs = _subs(dim)
    if len(subs) != 2 or not all(s.startswith("Vertex") for s in subs) or dim.TheoreticalExact:
        return None
    far = (-1 if side == 0 else 1) if a == 0 else (1 if side == 0 else -1)      # 尺寸线在哪一头
    new = []
    for s, p in zip(subs, _dim_points(dim)):
        best = (p[1 - a] * far, s)
        for lo, hi, group in sh.levels(a):
            if abs(p[a] - group[0][1][a]) < 1e-3 and lo - 1e-2 < p[1 - a] < hi + 1e-2 and any(q == s for q, _p in group):
                best = max([best] + [(q[1 - a] * far, n) for n, q in group], key=lambda t: t[0])
        new.append(best[1])
    return new if new != subs else None


def _repoint(dim, view, new):
    old, was = abs(float(dim.getRawValue())), dim.References2D
    dim.References2D = [(view, s) for s in new]
    dim.recompute()
    if abs(abs(float(dim.getRawValue())) - old) > 1e-6:
        dim.References2D = was
        dim.recompute()


def _row_places(sh, row, a):
    """一行长度尺寸一起放。a = 0：横的，在下方；a = 1：竖的，在右边。"""
    out = []
    near = {(side, dim.Name): _near_side(sh, dim, a, side) for side in (0, 1) for dim, _p, _q in row}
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
                    elif 2 * h + 1.0 > c1 - c0:       # 箭头画在界线外面，两头各伸出一截
                        seg0, seg1 = c0 - OUTSIDE, c1 + OUTSIDE
                    x, y = (c, line + off) if a == 0 else (line - off, c)
                    boxes.append(_dim_box(dim, x, y))
                    pts = _dim_points(dim)
                    new = near[(side, dim.Name)]
                    if new:
                        pts = [sh.point(s) for s in new]
                        acts.append(lambda dim=dim, new=new: _repoint(dim, sh.view, new))
                    if a == 0:
                        segs.append(("dim", ((seg0, line), (seg1, line))))
                        for q in pts:             # 界线从零件外沿算起（贴着轮廓线的那一截不算）
                            y0 = sh.leave(q, 0, -1 if side == 0 else 1) + (-0.5 if side == 0 else 0.5)
                            segs.append(("ext", ((q[0], y0), (q[0], line))))
                    else:
                        segs.append(("dim", ((line, seg0), (line, seg1))))
                        for q in pts:
                            x0 = sh.leave(q, 1, 1 if side == 0 else -1)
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


def _tangle(sh):
    """排好的线互相穿过几处"""
    ls = sh.segs
    return sum(_cross(s, t) or _overlay(s, t) for i, (a, s) in enumerate(ls) for b, t in ls[i + 1:] if not a == b == "ext")


def _strikes(sh):
    """字压在线上几处（一样东西自己的字和线不算）"""
    bs = [b for b in sh.boxes if id(b) not in sh.ride]
    return sum(_through(t, b) for b in bs for _k0, t in sh.segs) + sum(_through(t, b) for b in bs for t in sh.wires)


def _mess(sh, jobs):
    """现在排得多乱：各自的代价 + 交叉 + 压线"""
    return sum(min(p.cost, 90.0) for _f, ps in jobs for p in ps) + 2 * CROSS * (_tangle(sh) + sum(_cross(s, t) for k, s in sh.segs if k != "ext" for t in sh.wires)) + 300.0 * _strikes(sh)


def _hole_note(dim):
    """孔标注（4× ⌀6.6 THRU、⌀10 ↧6、M5-6H…）：从孔边往外引一根线，不用两头带箭头"""
    return any(q in dim.FormatSpec for q in ("×", "THRU", "↧", "(⌀"))


def _twins(sh, dim, tied):
    """同一视图里和它一样大的圆（一组孔里标哪一个都行）。tied：挂着位置度的，盘类只在同一个分布圆上换。"""
    sub = _subs(dim)[0]
    e = sh.view.getEdgeByIndex(int(sub[4:]))
    out = [(sub, e)]
    if "×" not in dim.FormatSpec or not e.Closed:
        return out
    mid = (sh.box[0] + sh.box[2]) / 2 / sh.k, (sh.box[1] + sh.box[3]) / 2 / sh.k
    far = lambda q: math.hypot(q.Curve.Location.x - mid[0], q.Curve.Location.y - mid[1])
    whole = max(sh.box[2] - sh.box[0], sh.box[3] - sh.box[1]) / 2 / sh.k
    tied = tied and any(q.Curve.TypeId == "Part::GeomCircle" and q.Curve.Radius > 0.98 * whole for _i, q, _ps in sh.lines)      # 盘类才看分布圆
    seen = [e.Curve.Location]
    for i, q, _ps in sh.lines:
        if not (q.Closed and q.Curve.TypeId == "Part::GeomCircle" and abs(q.Curve.Radius - e.Curve.Radius) < 1e-6) \
                or any((q.Curve.Location - c).Length < 1e-6 for c in seen) or (tied and abs(far(q) - far(e)) > 0.05):
            continue
        seen.append(q.Curve.Location)
        out.append(("Edge{}".format(i), q))
    return out


def _circle_places(sh, dim, hang=()):
    """圆、圆弧的直径 / 半径：引到轮廓外面。孔标注从孔边往外一根引线，一组孔里挑最顺的那个；大圆可以两头带箭头，也可以一根引线。
    hang：指这个孔轴线的公差框。"""
    half, off = _len(dim) / 2, _font(dim)
    out = []
    note = _hole_note(dim)
    frames = [(c[3], c[4], c[7]) for c in hang]     # 位置度框挂在横线下面，左端对齐，共用一根引线
    for sub, e in _twins(sh, dim, bool(hang)):
        c, r = e.Curve.Location, e.Curve.Radius * sh.k
        cx, cy = c.x * sh.k, c.y * sh.k
        full = e.LastParameter - e.FirstParameter > 2 * math.pi - 1e-3
        mid = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
        amid = math.atan2(mid.y - c.y, mid.x - c.x)
        for n in range(24):
            t = math.radians(45 + 15 * n)
            on = full or abs(math.remainder(t - amid, 2 * math.pi)) <= (e.LastParameter - e.FirstParameter) / 2 - 0.05      # 这个方向上有没有弧
            if dim.Type == "Radius" and not on:
                continue
            ux, uy = math.cos(t), math.sin(t)
            if abs(ux) < 0.2:                       # 字竖起来不好读
                continue
            slant = abs(math.remainder(t - math.radians(45), math.pi / 2))
            s = 1 if ux > 0 else -1                 # 字在线的上方
            flush = None                            # 尺寸线和零件的边重在一条线上（半圆孔的分合面）：看不清
            if dim.Type == "Diameter" and note and on:
                continue                            # 孔标注：下面的引线加横线
            for m in range(40):
                d = r + 5.0 + half + 4.0 * m
                x, y = cx + ux * d - uy * s * off, cy + uy * d + ux * s * off
                if dim.Type == "Diameter" and abs(uy) < 1e-6 and flush is None:
                    flush = 40.0 if any(len(ps) == 2 and abs(ps[0][1] - cy) < 0.5 and abs(ps[1][1] - cy) < 0.5 for _i, _e, ps in sh.lines) else 0.0
                tail = 0.0 if dim.Type == "Radius" else r + 6.0
                seg = ((cx + ux * (d + half), cy + uy * (d + half)), (cx - ux * tail, cy - uy * tail))
                end = ((cx - ux * r, cy - uy * r), (-ux, -uy)) if dim.Type == "Diameter" and full else None
                out.append(_Place(1.5 * m + 10.0 * slant + (6.0 if dim.Type == "Diameter" else 0.0) + (flush or 0.0), _slant_boxes(dim, x, y, (cx, cy)), [("dim", seg)],
                                  _set_circle(dim, sh.view, sub, dim.Type == "Diameter" and "Normal", x, y), end, sub))
        if dim.Type != "Diameter":
            continue
        for n in range(24):                         # 引线从孔边往外一根，字平着写在横线上
            t = math.radians(15 * n)
            if not (full or abs(math.remainder(t - amid, 2 * math.pi)) <= (e.LastParameter - e.FirstParameter) / 2 - 0.05):
                continue
            ux, uy = math.cos(t), math.sin(t)
            for side in (1, -1):
                if ux * side < 0.2:
                    continue
                for m in range(40):
                    d = r + 6.0 + 3.0 * m
                    kx, ky = cx + ux * d, cy + uy * d
                    x, y = kx + side * half, ky + off
                    segs = [("dim", q) for q in _shelf_segs(x, y, half, off, cx, cy, r)]
                    x0, x1 = sorted((kx, kx + side * 2 * half))
                    boxes, acts = [(x0, ky, x1, y + HALF * off / 5.0)], [_set_circle(dim, sh.view, sub, "Confined", x, y)]
                    yb = ky
                    for w, h, draw in frames:
                        yb -= 0.6 + h
                        boxes.append((x0, yb, x0 + w, yb + h))
                        acts.append(lambda draw=draw, sub=sub, o=(x0 - cx, yb + h / 2 - cy - r): draw(sub, o, 0.5, None))
                    out.append(_Place(1.5 * m + 4.0 * abs(math.remainder(t - math.radians(45), math.pi / 2)),
                                      boxes, segs, lambda acts=acts: [f() for f in acts],
                                      ((cx - ux * r, cy - uy * r), (-ux, -uy)) if full else None, sub, not sh.cut, True))
    return out


def _set_circle(dim, view, sub, extent, x, y):
    def do():
        if _subs(dim)[0] != sub:
            dim.References2D = [(view, sub)]
        if extent:
            try:
                dim.ViewObject.RenderingExtent = extent
                dim.ViewObject.StandardAndStyle = "ISO Referencing" if extent == "Confined" else "ISO Oriented"
            except Exception:                         # 没有界面、老版本：照两头带箭头的画
                pass
        dim.X, dim.Y = x, y
    return do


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


def arrange_view(page, view, others, wires=(), polish=True):
    """排一个视图。others：别的视图、标题栏等在图纸上的框。返回 (没找到空位的对象名, 尺寸线在图纸上占的细框)。"""
    sh = _Sheet(page, view, others, wires)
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
            b = _note_box(a)
            still.append((a, _shift((b[0] - 3.0, b[1], b[2] + 3.0, b[3]), float(a.X), float(a.Y))))      # “A—A”两边多留一点，别和别的字连成一串
    cut = view.isDerivedFrom("TechDraw::DrawViewSection") or any(getattr(o, "WQType", "") == "WQAlignedCut" for o in view.Source)
    sh.cut = cut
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
            d = next((d for d in dia + [q for q in rnd if q.Type == "Diameter"] if own & set(_subs(d))), None) \
                or next((d for d in rnd if d.Type == "Diameter" and c[2] in [q for q, _e in _twins(sh, d, True)]), None)      # 框挂在同组的另一个孔上
            if d is not None:
                axial.setdefault(d.Name, []).append(c)
    tied = {c[1].Name for cs in axial.values() for c in cs}
    order = sorted((c for c in calls if c[1].Name not in tied), key=room)
    layers = [_groups(rows[a], a) for a in (0, 1)]

    known = {}

    def same(key, f):
        """候选位置和先后顺序无关的，只算一次"""
        if key not in known:
            known[key] = f()
        return known[key]

    def lay(choice, polish=None, lean=None, over=False):
        """按 choice 摆短轴段的直径，再摆别的。返回 (总代价, 没空位的)。"""
        sh.clear()
        sh.boxes = list(fixed)
        bad = {}
        jobs, mine = [], []                           # 能重排的：[(怎么排, 排好的几个)]

        def put(names, places):
            low = sh.put(places)
            for n in names:
                bad[n] = low >= BIG
            if low and sh.last:
                mine.append(sh.last)

        def job(f):
            del mine[:]
            f()
            jobs.append((f, list(mine)))

        def put_dia(d, places):
            put([d.Name], places)
            end = sh.last.end if sh.last else None
            sub1 = sh.last.sub if sh.last else None
            if sh.last and sh.last.shelf:             # 框跟着孔标注一起放好了
                bad.update({c[1].Name: False for c in axial.get(d.Name, [])})
                return
            if sh.last and _is_dia(d):
                (a, _b), = [q for _kind, q in sh.last.segs]
                up = d.Type == "DistanceY"
                sh.dia[d.Name] = (set(_subs(d)), up, a[0] if up else a[1])
            for c in axial.get(d.Name, []):
                _o, sym, sub, w, h, base, stand, draw = c
                if sub1 is not None and sub1 != sub:  # 换了一个孔标：公差框跟过去
                    sub = sub1
                    c = c[:2] + (sub,) + c[3:]
                loose = _callout_places(sh, sub, w, h, base, stand, draw)
                for q in loose:
                    q.cost += 200.0                 # 对齐的地方实在放不下才错开
                put([sym.Name], (_axis_places(sh, c, end) if end else []) + loose)

        def put_rows():
            for a in (0, 1):
                for row in layers[a]:
                    ps = _row_places(sh, row, a) if over else same(("row", row[0][0].Name), lambda: _row_places(sh, row, a))
                    for p in ps if over and a == (0 if flat == "x" else 1) else ():       # 厚度改放到盘的另一头
                        line = p.segs[0][1][0][1 - a]
                        p.cost -= 120.0 if (line > (sh.box[1 - a] + sh.box[3 - a]) / 2) == (a == 0) else 0.0
                    put([d.Name for d, _p, _q in row], ps)

        if flat:                                      # 盘类：厚度就在盘的正下方，先占住；粗糙度、公差框让它
            put_rows()
        def put_disc(d, ps, a):
            put([d.Name], ps)
            s = ring[d.Name]
            if s is not None and sh.last:             # 基准是这个圆柱的轴线：三角放在尺寸界线上，和尺寸线对齐
                line = sh.last.segs[0][1][0][1 - a]
                x, y = (line, float(s.Y)) if a == 1 else (float(s.X), line)
                mine.append(sh.add([_shift(b, x, y) for b in _symbol_boxes(s)], _set(s, x, y)))

        for d in sorted(disc, key=lambda q: _span(q)):
            a = 1 if d.Type == "DistanceY" else 0
            c = sorted(q[a] for q in _dim_points(d))
            ps = _row_places(sh, [(d, c[0], c[-1])], a)
            for p in ps:                              # 从界线不穿过零件的那一侧引出
                line = p.segs[0][1][0][1 - a]
                p.cost += (80.0 if sh.blocked(_dim_points(d), a, line) else 0.0) + (200.0 if lean is not None and (line > (sh.box[1 - a] + sh.box[3 - a]) / 2) != lean else 0.0)
                p.cost -= 54.0 if (line > (sh.box[1 - a] + sh.box[3 - a]) / 2) != (a == 1) else 0.0      # 直径两侧都行，不像长度那样偏一边
            job(lambda d=d, ps=ps, a=a: put_disc(d, ps, a))
        for d in short + [d for d in dia if d not in short]:
            s = datum[d.Name]
            ps = _dia_places(sh, d, choice.get(d.Name))
            if s is not None:                         # 基准贴在哪一边，直径的数字就去另一边：不然尺寸线从字母中间穿过去
                r = sh.point_at(json.loads(s.WQGeomTol)["edge"])
                for q in ps:
                    if q.end and r is not None:
                        (x, y), (ux, uy) = q.end
                        q.cost += 60.0 if (r[0] - x) * ux + (r[1] - y) * uy < -1.0 else 0.0
            if s is None and d.Name not in axial:
                job(lambda d=d, ps=ps: put_dia(d, ps))
                continue
            put_dia(d, ps)
            if s is not None:                         # 基准三角跟着尺寸线走，两者对齐
                lo, hi, _a, _b = _dia_span(d)
                c = lo + (hi - lo) * choice[d.Name][0]
                x, y = (c, float(s.Y)) if d.Type == "DistanceY" else (float(s.X), c)
                sh.boxes += [_shift(b, x, y) for b in _symbol_boxes(s)]
                sh.acts.append(_set(s, x, y))
        def put_call(c, places):
            sub, stand = c[2], c[6]
            put([c[1].Name], places + (_on_frame(sh, *c[2:5], c[6], c[7]) if stand is not None else []))
            if stand is None and sh.last:
                sh.frames[sub] = sh.last.boxes[0]

        for c in order:
            ps = _callout_places(sh, *c[2:]) if c[6] is None else same(("ra", c[1].Name), lambda: _callout_places(sh, *c[2:]))
            job(lambda c=c, ps=_keep_off(sh, c[2], ps) if c[6] is None else ps: put_call(c, ps))
        if not flat:
            put_rows()
        for d in sorted(rnd, key=lambda q: abs(float(q.getRawValue()))):        # 小孔先放：能去的地方少
            job(lambda d=d, ps=same(("dia", d.Name), lambda: _circle_places(sh, d, axial.get(d.Name, []))): put_dia(d, ps))
        if polish is not None:                        # 先放的没料到后放的：按 polish 的顺序拿起来重放，直到不再变好
            todo = polish(list(range(len(jobs))))
            for _n in range(4):
                was = _mess(sh, jobs)
                for i in todo:
                    f, old = jobs[i]
                    for p in old:
                        sh.drop(p)
                    del mine[:]
                    f()
                    jobs[i] = (f, list(mine))
                if _mess(sh, jobs) >= was - 1e-6:
                    break
            sh.total = _mess(sh, jobs) + BIG * sum(bad.values())
        return sh.total, [n for n, b in bad.items() if b]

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
    if not polish:
        _c, bad = lay(choice)
    else:                                             # 换几种先后顺序各排一遍，留最好的
        keep, back = (lambda q: q), (lambda q: q[::-1])
        ways = [(keep, None), (back, None)] + ([(keep, False), (keep, True), (keep, None, True), (back, None, True)] if disc else [(lambda q: q[len(q) // 2:] + q[:len(q) // 2], None)])      # 盘类：直径偏左、偏右，厚度换到另一头，各试一次
        best = None
        for w in ways:
            c, b = lay(choice, *w)
            if best is None or c < best[0] - 1e-6:
                best = c, b, list(sh.acts), list(sh.segs)
            if _tangle(sh) == 0 and _strikes(sh) == 0:
                break
        _c, bad, sh.acts, sh.segs = best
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
    from . import autotol, drawviews, removedsection

    size = _memo.get(("size", view.Name))
    if size is None:
        try:
            u, v, _n, shape, (a0, a1), (b0, b1) = removedsection._frame(view)
        except Exception:
            return None
        size = (a0 - a1) / 2, (b0 - b1) / 2, (a1 - a0) / 2, (b1 - b0) / 2
        if max(abs(q) for q in u) < 0.99 or max(abs(q) for q in v) < 0.99:      # 轴测图：圆弧上的点也要算，只看角点会小一半
            c = shape.BoundBox.Center
            ps = [p - c for e in shape.Edges for p in autotol._points(e, 9)]
            xs, ys = [p.dot(u) for p in ps], [p.dot(v) for p in ps]
            size = min(xs), min(ys), max(xs), max(ys)
        c = shape.BoundBox.Center
        off = c - drawviews.view_origin(view, c)                                 # 26.3 的剖视图不以零件中心为中心
        if off.Length > 1e-9:
            du, dv = off.dot(u), off.dot(v)
            size = size[0] + du, size[1] + dv, size[2] + du, size[3] + dv
        if _memo:
            _memo[("size", view.Name)] = size
    k, (x, y) = _k(view), gdt._view_xy(view)
    return x + size[0] * k, y + size[1] * k, x + size[2] * k, y + size[3] * k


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
    from . import drawviews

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
        drawviews.settle()
        g.recompute()
        W, H = float(page.PageWidth), float(page.PageHeight)
        if any(b and (b[0] < 27 or b[1] < 12 or b[2] > W - 12 or b[3] > H - 12) for b in map(_view_box, mine)):
            for k, n in old.items():                  # 图纸放不下：退回去
                setattr(g, k, n)
            drawviews.settle()
            g.recompute()
            continue
        grew = True
    return grew


def _once(page, views, loose, settled=False, keep=False, polish=True):
    """每个视图排一遍。loose：同一投影组里别的视图先不管（随后把视图间距拉开）。settled：已经排过一遍，后面视图的字也要让。keep：技术要求不挪，尺寸让它。polish：排完再逐个拿起来重放，减少交叉。返回 (没空位的, {视图: 尺寸线占的细框})。"""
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
        wires = [s for o, _k0, s in lines_of(page) if _owner_view(o) != v and _owner_view(o) not in mates and (_owner_view(o) not in views or settled or _owner_view(o).Name in lines)
                 and not (_removed(_owner_view(o)) and not sect)]
        b_, seg = arrange_view(page, v, [b for b in fixed if b], wires, polish)
        bad += b_
        if sect and not _step_aside(page, v, views, [b for q in lines.values() for b in q]):
            bad.append(v.Name)
        lines[v.Name] = seg
    return bad, lines


def arrange(page):
    """排整张图。返回没找到空位的对象名（空的就是全排开了）。"""
    _memo.clear()
    _memo["on"] = True
    try:
        return _arrange(page)
    finally:
        _memo.clear()
        from . import drawviews

        drawviews.settle()                          # 交还界面前后台的活先干完


def _arrange(page):
    from . import cosmetic, drawviews, modelitems

    drawviews.watch()
    doc = page.Document
    views = [v for v in cosmetic._part_views(page) if v.Source and not v.isDerivedFrom("TechDraw::DrawViewSection")]
    views += [v for v in cosmetic._part_views(page) if v not in views and getattr(v, "Source", None)]
    views.sort(key=_removed)
    for v in views:
        cosmetic._geometry_ready(v, 2.0)
    _square([o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension" and o.References2D])
    for n in range(5):
        bad, lines = _once(page, views, n == 0, polish=False)
        if not _spread(page, views, lines) and n:
            break
    doc.recompute()
    bad, lines = _once(page, views, False, settled=True)          # 间距定了：看着别的视图的字和线，再排一遍
    doc.recompute()
    if any(_owner_view(doc.getObject(a)) != _owner_view(doc.getObject(b)) for a, b in overlaps(page) + struck(page) + crossings(page)):
        bad, lines = _once(page, views, False, settled=True)      # 先排的视图没料到后排的视图占了哪里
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
