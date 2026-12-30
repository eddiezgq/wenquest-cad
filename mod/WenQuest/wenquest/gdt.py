"""形位公差框格、基准符号（细则-对标SW-2 第 3 步，对标表 6.6；SolidWorks 的“形位公差”“基准特征”）。

按 GB/T 1182-2018：框格分格——第一格是特征项目符号，第二格是公差值（圆、圆柱形公差带前加 Φ，
后面可加 Ⓜ Ⓛ Ⓔ 等要求），后面各格是基准字母。框格高 = 2 倍字高（字高 3.5 → 框高 7 mm），符号格是正方形。
基准符号：方框里写大写字母，细实线连到涂黑（或空白）三角形，三角形贴在被测要素上。
符号大小：GB/T 1182-2018 附录 F（12-03 Eddie 给的原文）图 F.1、F.4、F.5 的方格图上量得——框高 F 时，
⊥ 宽 0.73F、高 0.71F，∠ 宽 0.71F、高 0.69F（斜边约 45°），⌓ 宽 0.75F、高 0.39F（半圆），上下各留约 0.15F；
这几个照量出来的画，线轮廓度 ⌒ 用 ⌓ 的弧。其余符号的比例标准 5 章注说见 ISO 7083（GB/T 18594），原文没拿到，
照表 1 的图样画，待核。

框格、基准都用 TechDraw 的符号对象（DrawViewSymbol，内容是这里生成的 SVG，框格的引线和箭头也画在里面），
挂在所选的视图上（Owner），视图挪动跟着走。
"""

import math
from xml.sax.saxutils import escape

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
H = 7.0  # 框格高（mm）
FONT_H = 3.5
LW = 0.35  # 线宽
FONT = "osifont"      # Qt 的 SVG 不认“字体, 备用字体”的写法，写成一串会退成宋体

# 特征项目：键 → (中文, 英文, 有无基准)。顺序照 GB/T 1182 表 1
CHARACTERISTICS = [
    ("straightness", "直线度", "Straightness", False),
    ("flatness", "平面度", "Flatness", False),
    ("circularity", "圆度", "Circularity", False),
    ("cylindricity", "圆柱度", "Cylindricity", False),
    ("profile_line", "线轮廓度", "Profile of a line", None),
    ("profile_surface", "面轮廓度", "Profile of a surface", None),
    ("parallelism", "平行度", "Parallelism", True),
    ("perpendicularity", "垂直度", "Perpendicularity", True),
    ("angularity", "倾斜度", "Angularity", True),
    ("position", "位置度", "Position", None),
    ("coaxiality", "同轴度", "Coaxiality", True),
    ("symmetry", "对称度", "Symmetry", True),
    ("circular_runout", "圆跳动", "Circular runout", True),
    ("total_runout", "全跳动", "Total runout", True),
]
KEYS = [c[0] for c in CHARACTERISTICS]
MODIFIERS = {"": "", "M": "Ⓜ", "L": "Ⓛ", "E": "Ⓔ", "P": "Ⓟ"}


def symbol_paths(key, x, y, s):
    """特征项目符号：画在左上角 (x, y)、边长 s 的方格中间。返回 SVG 片段。"""
    c = (x + s / 2, y + s / 2)
    r = s * 0.28
    st = 'fill="none" stroke="#000" stroke-width="{}" stroke-linecap="round"'.format(LW)
    L, R, T, B = x + s * 0.2, x + s * 0.8, y + s * 0.25, y + s * 0.75

    def line(x1, y1, x2, y2):
        return '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f}" {}/>'.format(x1, y1, x2, y2, st)

    def circ(cx, cy, rr):
        return '<circle cx="{:.3f}" cy="{:.3f}" r="{:.3f}" {}/>'.format(cx, cy, rr, st)

    if key == "straightness":
        return line(L, c[1], R, c[1])
    if key == "flatness":
        d = s * 0.12
        return '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f} L {:.3f},{:.3f} L {:.3f},{:.3f} Z" {}/>'.format(
            L, B - d, L + s * 0.15, T + d, R, T + d, R - s * 0.15, B - d, st)
    if key == "circularity":
        return circ(c[0], c[1], r)
    if key == "cylindricity":
        rr = r * 0.8
        return circ(c[0], c[1], rr) + line(c[0] - rr - s * 0.12, B, c[0] - rr + s * 0.12 + s * 0.1, T) + \
            line(c[0] + rr - s * 0.12 - s * 0.1, B, c[0] + rr + s * 0.12, T)
    if key in ("profile_line", "profile_surface"):  # 附录 F 图 F.5：宽 0.75F 的半圆，上下居中
        pr = s * 0.375
        by = y + s * (0.5 + 0.39 / 2)
        return '<path d="M {:.3f},{:.3f} A {:.3f},{:.3f} 0 0 1 {:.3f},{:.3f}{}" {}/>'.format(
            c[0] - pr, by, pr, pr, c[0] + pr, by, " Z" if key == "profile_surface" else "", st)
    if key == "parallelism":
        return line(L + s * 0.12, B, L + s * 0.32, T) + line(R - s * 0.32, B, R - s * 0.12, T)
    if key == "perpendicularity":  # 图 F.1：宽 0.73F、高 0.71F
        pl, pr_, pt, pb = c[0] - s * 0.365, c[0] + s * 0.365, y + s * 0.14, y + s * 0.85
        return line(pl, pb, pr_, pb) + line(c[0], pb, c[0], pt)
    if key == "angularity":  # 图 F.4：宽 0.71F、高 0.69F
        al, ar, at, ab = c[0] - s * 0.355, c[0] + s * 0.355, y + s * 0.155, y + s * 0.845
        return line(al, ab, ar, ab) + line(al, ab, ar, at)
    if key == "position":
        return circ(c[0], c[1], r * 0.75) + line(L, c[1], R, c[1]) + line(c[0], T - s * 0.05, c[0], B + s * 0.05)
    if key == "coaxiality":
        return circ(c[0], c[1], r) + circ(c[0], c[1], r * 0.5)
    if key == "symmetry":
        return line(L + s * 0.1, c[1] - s * 0.14, R - s * 0.1, c[1] - s * 0.14) + line(L, c[1], R, c[1]) + \
            line(L + s * 0.1, c[1] + s * 0.14, R - s * 0.1, c[1] + s * 0.14)
    if key in ("circular_runout", "total_runout"):
        out = line(L + s * 0.1, B, R - s * 0.1, T) + _arrow_head(R - s * 0.1, T, L + s * 0.1, B, s * 0.18)
        if key == "total_runout":
            out = line(L, B, L + s * 0.25, T) + _arrow_head(L + s * 0.25, T, L, B, s * 0.18) + \
                line(L + s * 0.3, B, R, T) + _arrow_head(R, T, L + s * 0.3, B, s * 0.18) + line(L, B, L + s * 0.3, B)
        return out
    raise KeyError(key)


def _arrow_head(tx, ty, fx, fy, size):
    """从 (fx, fy) 指向 (tx, ty) 的实心箭头。"""
    import math

    a = math.atan2(ty - fy, tx - fx)
    p1 = (tx - size * math.cos(a - 0.35), ty - size * math.sin(a - 0.35))
    p2 = (tx - size * math.cos(a + 0.35), ty - size * math.sin(a + 0.35))
    return '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f} L {:.3f},{:.3f} Z" fill="#000" stroke="none"/>'.format(
        tx, ty, p1[0], p1[1], p2[0], p2[1])


def _text_w(text):
    """估一个字串在 3.5 号字下的宽度（mm）：数字、字母约 0.6 倍字高，Ⓜ 这类圈字母约 1 倍。"""
    w = 0.0
    for ch in text:
        w += FONT_H * (1.0 if ord(ch) > 0x2000 else 0.62)
    return w


def frame_svg(key, value, diameter=False, modifier="", datums=(), leader=None, elbow=0.0):
    """形位公差框格的 SVG（单位 mm）。返回 (svg, 宽, 高)；给了 leader=(dx, dy)（从框格左端中点到被测边的
    图纸 mm，y 向上）时连引线和箭头一起画，返回 (svg, 宽, 高, cx, cy)：cx、cy 是包围盒中心相对框格左端中点的位置
    （cx 向右、cy 向下）。elbow 不为 0：箭头水平指向竖直的边（台肩），引线在离它 elbow 处转成竖直的。"""
    if key not in KEYS:
        raise KeyError(key)
    tol = ("Φ" if diameter else "") + str(value) + MODIFIERS.get(modifier, modifier)
    cells = [H, max(H, _text_w(tol) + 3.0)] + [max(H, _text_w(d) + 3.0) for d in datums]
    w = sum(cells)
    parts = ['<rect x="0" y="0" width="{:.3f}" height="{:.3f}" fill="#fff" stroke="#000" stroke-width="{}"/>'
             .format(w, H, LW)]
    x = 0.0
    for cw in cells[:-1]:
        x += cw
        parts.append('<path d="M {:.3f},0 L {:.3f},{:.3f}" stroke="#000" stroke-width="{}"/>'.format(x, x, H, LW))
    parts.append(symbol_paths(key, 0, 0, H))
    texts = [tol] + list(datums)
    x = H
    for t, cw in zip(texts, cells[1:]):
        parts.append('<text x="{:.3f}" y="{:.3f}" font-size="{}" font-family="{}" text-anchor="middle">{}</text>'
                     .format(x + cw / 2, H / 2 + FONT_H * 0.36, FONT_H, FONT, escape(t)))
        x += cw
    if leader is None:
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="{w:.3f}mm" height="{h:.3f}mm" '
               'viewBox="0 0 {w:.3f} {h:.3f}">{body}</svg>').format(w=w, h=H, body="".join(parts))
        return svg, w, H
    dx, dy = leader
    body, sx, tx, ty, knee = leader_svg(w, H / 2, dx, dy, elbow)
    parts.append(body)
    pad = 1.5
    x0, x1 = min(0.0, tx, knee) - pad, max(w, tx, knee) + pad
    y0, y1 = min(0.0, ty) - pad, max(H, ty) + pad
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="{bw:.3f}mm" height="{bh:.3f}mm" '
           'viewBox="{x0:.3f} {y0:.3f} {bw:.3f} {bh:.3f}">{body}</svg>').format(
        bw=x1 - x0, bh=y1 - y0, x0=x0, y0=y0, body="".join(parts))
    cx, cy = (x0 + x1) / 2 - sx, (y0 + y1) / 2 - H / 2
    return svg, w, H, cx, cy


def leader_svg(w, y, dx, dy, elbow=0.0):
    """从宽 w 的框（在 SVG 里从 x=0 到 w、引线高度 y）引到目标的引线和箭头。(dx, dy) 是从框的近端到目标（y 向上）。
    返回 (svg 片段, 近端 x, 目标 x, 目标 y, 转折处 x)。"""
    right = dx + elbow <= 0                      # 框在目标右边：引线从框的左端出来
    sx = 0.0 if right else w
    tx, ty = sx + dx, y - dy  # SVG 里 y 向下
    if elbow:
        knee = tx + elbow
        pts, frm = [(sx, y), (knee, y), (knee, ty), (tx, ty)], (knee, ty)
    else:
        knee = sx + (-3.0 if right else 3.0)
        pts, frm = [(sx, y), (knee, y), (tx, ty)], (knee, y)
    d = "M " + " L ".join("{:.3f},{:.3f}".format(*p) for p in pts)
    body = '<path d="{}" fill="none" stroke="#000" stroke-width="{}"/>'.format(d, LW * 0.7)
    return body + _arrow_head(tx, ty, frm[0], frm[1], 2.5), sx, tx, ty, knee


def datum_svg(letter, direction=(0.0, 1.0)):
    """基准符号：涂黑三角（底边贴被测要素）+ 细实线 + 方框（7×7，字母正立）。

    direction 是从被测要素指向方框的方向（图纸上，y 向上），缺省朝上。
    返回 (svg, 宽, 高, cx, cy)：cx、cy 是包围盒中心相对三角底边中点的位置（图纸 mm，y 向上）。"""
    import math

    s = H
    stem = 4.0
    tri = 3.0
    th = tri * 0.866
    dx, dy = direction
    ln = math.hypot(dx, dy) or 1.0
    dx, dy = dx / ln, -dy / ln  # 换成 SVG 的 y 向下
    px, py = -dy, dx  # 垂直方向
    apex = (dx * th, dy * th)
    b1 = (px * tri / 2, py * tri / 2)
    b2 = (-px * tri / 2, -py * tri / 2)
    stem_end = (dx * (th + stem), dy * (th + stem))
    # 方框中心：沿方向再走半个方框（方框对角方向也要让开，按方向在 x、y 上各走半边）
    bc = (stem_end[0] + dx * s / 2, stem_end[1] + dy * s / 2)
    if abs(dx) > abs(dy):
        bc = (stem_end[0] + math.copysign(s / 2, dx), stem_end[1])
    else:
        bc = (stem_end[0], stem_end[1] + math.copysign(s / 2, dy))
    bx, by = bc[0] - s / 2, bc[1] - s / 2
    parts = [
        '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f} L {:.3f},{:.3f} Z" fill="#000" stroke="none"/>'.format(
            apex[0], apex[1], b1[0], b1[1], b2[0], b2[1]),
        '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f}" stroke="#000" stroke-width="{}"/>'.format(
            apex[0], apex[1], stem_end[0], stem_end[1], LW * 0.7),
        '<rect x="{:.3f}" y="{:.3f}" width="{:.3f}" height="{:.3f}" fill="none" stroke="#000" stroke-width="{}"/>'
        .format(bx, by, s, s, LW),
        '<text x="{:.3f}" y="{:.3f}" font-size="{}" font-family="{}" text-anchor="middle">{}</text>'.format(
            bc[0], bc[1] + FONT_H * 0.36, FONT_H, FONT, escape(letter)),
    ]
    pad = 0.5
    xs = [b1[0], b2[0], apex[0], bx, bx + s]
    ys = [b1[1], b2[1], apex[1], by, by + s]
    x0, x1, y0, y1 = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="{bw:.3f}mm" height="{bh:.3f}mm" '
           'viewBox="{x0:.3f} {y0:.3f} {bw:.3f} {bh:.3f}">{body}</svg>').format(
        bw=x1 - x0, bh=y1 - y0, x0=x0, y0=y0, body="".join(parts))
    return svg, x1 - x0, y1 - y0, (x0 + x1) / 2, -(y0 + y1) / 2


# ---------------------------------------------------------------- 放到图纸上
def _edge_point(view, sub, at=0.5):
    """所选边在视图里 at 处（0 = 左 / 下端，1 = 右 / 上端，缺省中点）的点和方向（零件 mm、视图中心为原点，y 向上）。
    整圆：0.5 是正上方，逆时针转一圈是 1。"""
    i = int(sub[4:])
    e = view.getEdgeByIndex(i)
    a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
    if (b - a).Length < 1e-9:  # 整圆：缺省取圆心正上方那一点
        c = e.Curve
        t = 2 * math.pi * (at - 0.5)
        return V(c.Location.x - c.Radius * math.sin(t), c.Location.y + c.Radius * math.cos(t), 0), V(math.cos(t), math.sin(t), 0)
    if e.Curve.TypeId != "Part::GeomLine":        # 圆弧：取弧上的点，不取弦的中点
        t = e.FirstParameter + (e.LastParameter - e.FirstParameter) * at
        p, d = e.valueAt(t), e.tangentAt(t)
        return V(p.x, p.y, 0), V(d.x, d.y, 0)
    if (a.x, a.y) > (b.x, b.y):
        a, b = b, a
    return V(a.x + (b.x - a.x) * at, a.y + (b.y - a.y) * at, 0), V(b.x - a.x, b.y - a.y, 0)


def _view_xy(view):
    """视图在图纸上的位置（投影组里的视图 = 组的位置 + 自己的偏移）。"""
    x, y = float(view.X), float(view.Y)
    groups = {o.Name: o for o in view.InList if o.TypeId == "TechDraw::DrawProjGroup"}  # 主视图被组引用两次（Views、Anchor）
    for o in groups.values():
        x += float(o.X)
        y += float(o.Y)
    return x, y


def add_tolerance(view, sub, key, value, diameter=False, modifier="", datums=(), offset=(15.0, 12.0)):
    """在 view 的边 sub（"EdgeN"）上标形位公差：框格 + 带箭头的引线（画在同一个符号里）。返回符号对象。"""
    doc = view.Document
    page = view.findParentPage()
    p, _t = _edge_point(view, sub)
    ox, oy = offset
    if p.x < 0:  # 边在视图左半边：框格放左边
        ox = -ox
    sym = doc.addObject("TechDraw::DrawViewSymbol", "GeomTolerance")
    page.addView(sym)
    layout_tolerance(sym, view, sub, [key, value, diameter, modifier, list(datums)], (ox, oy))
    if key == "position":
        _exact(page, view, sub)
    doc.recompute()
    return sym


def _exact(page, view, sub):
    """标了位置度的孔，它所在的分布圆直径是理论正确尺寸，加方框（GB/T 1182）。"""
    c = view.getEdgeByIndex(int(sub[4:])).Curve
    if not hasattr(c, "Radius"):
        return
    for d in page.Views:
        if d.TypeId != "TechDraw::DrawViewDimension" or d.Type != "Diameter" or d.References2D[0][0] != view:
            continue
        s = d.References2D[0][1]
        q = view.getEdgeByIndex(int((s if isinstance(s, str) else s[0])[4:])).Curve
        if hasattr(q, "Radius") and abs((q.Location - c.Location).Length - q.Radius) < 1e-3 and "TheoreticalExact" in d.PropertiesList:
            d.TheoreticalExact = True


def layout_tolerance(sym, view, sub, data, offset, at=0.5, elbow=0.0):
    """（重）画形位公差符号：框格近端在目标点 + offset（图纸 mm，y 向上）处。"""
    key, value, diameter, modifier, datums = data
    k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    p, _t = _edge_point(view, sub, at)
    vx, vy = _view_xy(view)
    ox, oy = offset
    if elbow is None:                                     # 框直接放在孔标注的横线下面，共用它的引线（GB/T 1182）：offset 是框左端中点
        svg, w, h = frame_svg(key, value, diameter, modifier, datums)
        sym.Symbol = svg
        _own(sym, view, vx + p.x * k + ox + w / 2, vy + p.y * k + oy)
        _tag(sym, view, sub, key, value, diameter, modifier, list(datums), frame={"w": w, "h": h, "dx": -w / 2, "dy": 0.0})
        return
    svg, w, h, cx, cy = frame_svg(key, value, diameter, modifier, datums, leader=(-ox, -oy), elbow=elbow)
    sym.Symbol = svg
    # 框格近端中点 = 目标点 + (ox, oy)；符号的 X/Y 是整个符号包围盒的中心
    _own(sym, view, vx + p.x * k + ox + cx, vy + p.y * k + oy - cy)
    left = -cx if ox - elbow >= 0 else -cx - w            # 框格左端中点相对符号中心的位置（检验气泡指到框格上）
    _tag(sym, view, sub, key, value, diameter, modifier, list(datums), frame={"w": w, "h": h, "dx": left, "dy": cy, "lead": [at, ox, oy, elbow]})


def add_datum(view, sub, letter, offset=12.0, toward=None):
    """在 view 的边 sub 上放基准符号（三角贴边、方框朝外）。toward：指定方框朝哪边（视图方向）。返回符号对象。"""
    doc = view.Document
    page = view.findParentPage()
    k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    p, t = _edge_point(view, sub)
    vx, vy = _view_xy(view)
    # 方向：边的法向里朝视图外的那一侧（离视图中心远的方向）
    n = V(-t.y, t.x, 0)
    if n.Length < 1e-9:
        n = V(0, -1, 0)
    n.normalize()
    if n.dot(p if toward is None else V(toward[0], toward[1], 0)) < 0:
        n = -n
    svg, w, h, cx, cy = datum_svg(letter, (n.x, n.y))
    sym = doc.addObject("TechDraw::DrawViewSymbol", "Datum" + letter)
    sym.Symbol = svg
    page.addView(sym)
    foot = V(vx + p.x * k, vy + p.y * k, 0)  # 三角底边中点贴在边的中点
    _own(sym, view, foot.x + cx, foot.y + cy)
    _tag(sym, view, sub, "datum", letter)
    doc.recompute()
    return sym


def _own(sym, view, x, y):
    """符号挂在视图上（Owner），位置记成相对视图：视图挪动、投影组重排时跟着走。x、y 是图纸上的位置。"""
    vx, vy = _view_xy(view)
    try:                                              # 视图的面是不透明的：符号叠在它上面，指到孔上的箭头才看得见
        sym.ViewObject.StackOrder = max(sym.ViewObject.StackOrder, 500)
    except Exception:
        pass
    try:
        sym.Owner = view
        sym.X, sym.Y = x - vx, y - vy
    except Exception:  # 没有 Owner 的老版本：放在图纸上
        sym.X, sym.Y = x, y


def page_xy(sym):
    """符号在图纸上的位置（挂在视图上的加上视图位置）。"""
    x, y = float(sym.X), float(sym.Y)
    owner = getattr(sym, "Owner", None)
    if owner is not None:
        vx, vy = _view_xy(owner)
        x, y = x + vx, y + vy
    return x, y


def _tag(sym, view, sub, *data, frame=None):
    import json

    if "WQGeomTol" not in sym.PropertiesList:
        sym.addProperty("App::PropertyString", "WQGeomTol", "WenQuest", "问渠形位公差的参数（JSON）")
    tag = {"view": view.Name, "edge": sub, "data": list(data)}
    if frame:
        tag["frame"] = frame
    sym.WQGeomTol = json.dumps(tag, ensure_ascii=False)


# ---------------------------------------------------------------- 命令
def _selected_edge():
    import FreeCADGui as Gui

    for s in Gui.Selection.getSelectionEx():
        o = s.Object
        if o.isDerivedFrom("TechDraw::DrawViewPart"):
            for n in s.SubElementNames:
                if n.startswith("Edge"):
                    return o, n
    return None, None


class GeomToleranceDialog:
    def __init__(self, datum_only=False):
        from PySide import QtGui

        try:
            from PySide import QtWidgets
        except ImportError:
            QtWidgets = QtGui
        import FreeCADGui as Gui

        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_GeomTolDialog")
        d.setWindowTitle(tr("基准特征", "Datum Feature") if datum_only else tr("形位公差", "Geometric Tolerance"))
        form = QtWidgets.QFormLayout(d)
        self.datum_only = datum_only
        if datum_only:
            self.letter = QtWidgets.QLineEdit("A")
            self.letter.setMaxLength(2)
            form.addRow(tr("基准字母", "Letter"), self.letter)
        else:
            self.kind = QtWidgets.QComboBox()
            for key, zh, en, _ in CHARACTERISTICS:
                self.kind.addItem(tr(zh, en), key)
            self.value = QtWidgets.QLineEdit("0.02")
            self.dia = QtWidgets.QCheckBox(tr("公差带是圆柱（Φ）", "Cylindrical zone (Φ)"))
            self.mod = QtWidgets.QComboBox()
            for k, t in [("", tr("无", "None")), ("M", "Ⓜ " + tr("最大实体要求", "MMR")),
                         ("L", "Ⓛ " + tr("最小实体要求", "LMR")), ("E", "Ⓔ " + tr("包容要求", "Envelope"))]:
                self.mod.addItem(t, k)
            self.datums = [QtWidgets.QLineEdit() for _ in range(3)]
            form.addRow(tr("项目", "Characteristic"), self.kind)
            form.addRow(tr("公差值", "Tolerance"), self.value)
            form.addRow("", self.dia)
            form.addRow(tr("要求", "Modifier"), self.mod)
            for i, e in enumerate(self.datums):
                e.setMaxLength(5)                     # 公共基准写作 A-B
                form.addRow(tr("第 {} 基准", "Datum {}").format(i + 1), e)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("确定", "OK"))
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)

    def values(self):
        if self.datum_only:
            return {"letter": self.letter.text().strip().upper() or "A"}
        return {"key": self.kind.currentData(), "value": self.value.text().strip(),
                "diameter": self.dia.isChecked(), "modifier": self.mod.currentData(),
                "datums": tuple(e.text().strip().upper() for e in self.datums if e.text().strip())}


class GeomToleranceCommand:
    datum_only = False

    def GetResources(self):
        if self.datum_only:
            return {"MenuText": tr("基准特征", "Datum Feature"),
                    "ToolTip": tr("先选视图里的一条边，再点：放基准符号（GB/T 1182）",
                                  "Select an edge in a view, then place a datum symbol (GB/T 1182)"),
                    "Pixmap": "TechDraw_Annotation"}
        return {"MenuText": tr("形位公差", "Geometric Tolerance"),
                "ToolTip": tr("先选视图里的一条边，再点：放形位公差框格和引线（GB/T 1182）",
                              "Select an edge in a view, then place a tolerance frame with a leader (GB/T 1182)"),
                "Pixmap": "TechDraw_Annotation"}

    def IsActive(self):
        return _selected_edge()[0] is not None

    def Activated(self):
        view, sub = _selected_edge()
        if view is None:
            return None
        dlg = GeomToleranceDialog(self.datum_only)

        def done(result):
            if not result:
                return
            v = dlg.values()
            if self.datum_only:
                add_datum(view, sub, v["letter"])
            else:
                add_tolerance(view, sub, v["key"], v["value"], v["diameter"], v["modifier"], v["datums"])

        dlg.dlg.finished.connect(done)
        dlg.dlg.open()
        return dlg


class DatumCommand(GeomToleranceCommand):
    datum_only = True
