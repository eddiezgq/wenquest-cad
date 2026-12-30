"""自动出图选视图（细则-对标SW-35）：里面的台阶要看得见，才标得上。

- 盘、套：A—A 全剖视 + 正对轴线的圆视图。剖切面过轴线，有偏心销、螺钉孔的转一下让剖切面剖到它。
  直径、台阶、厚度标在剖视图上，孔和分布圆标在圆视图上。
- 板、块：有沉孔、盲孔、台阶孔的，左视图换成 A—A 全剖视，剖过最大的那个。只有通孔的不变。
- 轴在 shaftviews.py（第 36 轮）。确定性规则，不调 AI。
"""

import FreeCAD

from . import autotol, drawing, drawviews
from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-3
DISC_W, DISC_H = 250.0, 205.0                         # A3 上给剖视图加圆视图留的地方（图纸 mm，尺寸和轴测图另占）


def _square(d):
    """和 d 垂直的一个方向：先用坐标轴"""
    d = V(d)
    d.normalize()
    for q in (V(0, 0, 1), V(0, 1, 0), V(1, 0, 0)):
        if abs(q.dot(d)) < 1e-6:
            return q
    u = d.cross(V(0, 0, 1) if abs(d.z) < 0.9 else V(1, 0, 0))
    u.normalize()
    return u


def _off(c, main):
    """圆柱的轴线离主轴多远、朝哪边"""
    r = c["p"] - main["p"]
    return r - main["axis"] * r.dot(main["axis"])


# ---------------------------------------------------------------- 盘、套
def disc_frame(part):
    """圆视图和剖视图怎么摆：{"n": 圆视图朝观察者的方向, "up": 圆视图向上（也在剖切面里）, "cut": 剖切面法向（朝观察者）}"""
    m = part["main"]
    ax = m["axis"]
    side = lambda s: sum(p["n"].dot(ax) * s > 1 - 1e-9 for p in part["planes"])
    n = ax * (-1 if side(-1) > side(1) else 1)            # 从台阶多的那一头看
    off = lambda c: abs(c["axis"].dot(ax)) > 1 - 1e-9 and _off(c, m).Length > TOL
    want = [c for c in part["cyls"] if not c["hole"] and off(c)]                          # 偏心销、凸台：剖到它才标得上
    if not want:                                          # 沉孔先于通孔；已经在横竖中心线上的不用转
        gs = sorted((g for g in part["groups"] if off(g["holes"][0])), key=lambda g: ({"cbore": 0, "clear": 1, "thread": 2}.get(g["role"], 3), -g["d"]))
        want = gs[0]["holes"] if gs else []
    up = _square(n)
    if want:
        dirs = [_off(c, m) for c in want]
        for d in dirs:
            d.normalize()
        up = next((d for d in dirs if abs(abs(d.dot(up)) - 1) < 1e-6), None) or max(dirs, key=lambda d: d.dot(up))
        up = up if up.dot(_square(n)) >= -1e-6 else up * -1
    cut = up.cross(n)
    for g in part["groups"]:                              # 横孔（径向的紧定螺孔）正对着剖视图：留下有孔的那一半
        h = g["holes"][0]
        if abs(h["axis"].dot(cut)) > 1 - 1e-6:
            mid = (h["p"] + h["axis"] * ((h["t0"] + h["t1"]) / 2) - m["p"]).dot(cut)
            cut = cut * (-1 if mid > 0 else 1)
            break
    return {"n": n, "up": up, "cut": cut}


def _section(page, base, src, origin, normal, up, scale):
    doc = page.Document
    s = doc.addObject("TechDraw::DrawViewSection", "Section")
    page.addView(s)
    s.BaseView, s.Source, s.SectionSymbol = base, [src], "A"
    s.SectionNormal, s.Direction, s.XDirection = normal, normal, up.cross(normal)
    c = src.Shape.BoundBox.Center                         # 剖切面上离零件中心最近的点：26.3 以它为视图中心，投影才和原视图对齐
    s.SectionOrigin = c - normal * ((c - origin).dot(normal) / normal.dot(normal))
    s.ScaleType, s.Scale = "Custom", scale
    x, y = drawviews._page_xy(base)                       # 先放在原视图正中，place_sections 按投影法挪到旁边并写上 A—A
    s.X, s.Y = x, y
    s.Label = tr("剖视图 A—A", "Section A—A")
    return s


def disc_views(page, src, part):
    """返回 {"Round", "Section", "FrontTopRight"}"""
    from . import cosmetic, partdraw

    doc, m, fr = page.Document, part["main"], disc_frame(part)
    at = [q.dot(m["axis"]) for e in src.Shape.Edges for q in autotol._points(e, 7)]
    lo, hi = min(at), max(at)
    t, D = hi - lo, m["d"]
    k = next((s for s in drawing.GB_SCALES if s * (t + D) <= DISC_W and s * D <= DISC_H), drawing.GB_SCALES[-1])
    W, H = float(page.PageWidth), float(page.PageHeight)
    left = drawviews.first_angle(page) == (fr["cut"].dot(fr["up"].cross(fr["n"])) > 0)      # 剖视图在圆视图左边还是右边
    gap = 45.0
    x0 = 27.0 + 42.0
    x = x0 + t * k + gap + D * k / 2 if left else x0 - 15.0 + D * k / 2
    y = H - 12.0 - 38.0 - D * k / 2
    v = partdraw.plain_view(page, src, fr["n"], fr["up"].cross(fr["n"]), x, y, k, "RoundView")
    v.Label = tr("圆视图", "End View")
    doc.recompute()
    cosmetic._geometry_ready(v, 10)
    s = _section(page, v, src, m["p"] + m["axis"] * ((lo + hi) / 2), fr["cut"], fr["up"], k)
    doc.recompute()
    cosmetic._geometry_ready(s, 10)
    drawviews.place_sections(page)
    # 放在哪按盘的真实大小算：转过方向的零件，包围盒会大一圈，按它放会挤到图框边上
    s.X, s.Y = x + (-1 if left else 1) * (D * k / 2 + gap + t * k / 2), y
    cap = next((q for q in page.Views if q.TypeId == "TechDraw::DrawViewAnnotation" and getattr(q, "Owner", None) == s), None)
    if cap is not None:
        cap.X, cap.Y = 0.0, D * k / 2 + 8.0
    right = max(x + D * k / 2, float(s.X) + t * k / 2) + 18.0
    out = {"Round": v, "Section": s}
    room = min(W - 14.0 - right, H - 80.0)
    q = next((s_ for s_ in drawing.GB_SCALES if s_ <= k and s_ * D * 1.1 <= room), None)
    if q is not None:                                     # 放不下轴测图就不放
        iso = partdraw.plain_view(page, src, V(1, -1, 1), V(1, 1, 0), W - 14.0 - D * q * 0.55, H - 25.0 - D * q * 0.55, q, "Isometric")
        iso.Label = tr("轴测图", "Isometric")
        out["FrontTopRight"] = iso
    doc.recompute()
    return out


# ---------------------------------------------------------------- 板、块
def stepped(part):
    """同轴的孔一组一组看，有台阶的、不通的：[{"axis", "p", "holes"}]，大的在前。"""
    out = []
    for c in (q for q in part["cyls"] if q["hole"]):
        for g in out:
            if abs(g["axis"].dot(c["axis"])) > 1 - 1e-9 and (g["p"] - c["p"]).Length < TOL:
                g["holes"].append(c)
                break
        else:
            out.append({"axis": c["axis"], "p": c["p"], "holes": [c]})
    keep = []
    for g in out:
        big = max(g["holes"], key=lambda c: c["d"])
        g["blind"] = [c for c in g["holes"] if not _through(part["shape"], c)]
        if len({c["d"] for c in g["holes"]}) > 1 or g["blind"]:
            g["d"] = big["d"]
            keep.append(g)
    return sorted(keep, key=lambda g: (-g["d"], g["p"].x, g["p"].y, g["p"].z))


def _through(shape, c):
    """从这段孔的两头往外都没有料：孔心和靠近孔壁的四点都通（沉孔底下接着小孔，孔心是空的，可它自己有深度）"""
    ax = c["axis"]
    lo, hi = drawviews._extent(shape, ax)
    u = _square(ax)
    w = ax.cross(u)
    return all(drawviews._open(shape, c["p"] + q * (0.485 * c["d"]) + ax * c["t1"], ax, hi)
               and drawviews._open(shape, c["p"] + q * (0.485 * c["d"]) + ax * c["t0"], ax * -1, -lo) for q in (V(), u, u * -1, w, w * -1))


def block_cut(part):
    """左视图换成剖视，剖过哪一组孔；不用剖、不能剖（孔朝左右，剖了反而看不见）的返回 None"""
    if any(abs(c["axis"].x) > 1 - 1e-6 for c in part["cyls"] if c["hole"]):
        return None
    return next((g for g in stepped(part) if abs(g["axis"].x) < 1e-6), None)


def block_section(page, views, src, g):
    """把左（右）视图换成 A—A：views 是投影组里的 {类型: 视图}，返回剖视图。"""
    from . import cosmetic

    doc, front = page.Document, views["Front"]
    side = "Left" if "Left" in views else "Right"
    look = V(views[side].Direction)
    grp = next(o for o in front.InList if o.TypeId == "TechDraw::DrawProjGroup")
    grp.removeProjection(side)
    views.pop(side)
    doc.recompute()
    s = _section(page, front, src, g["p"] + g["axis"] * ((g["holes"][0]["t0"] + g["holes"][0]["t1"]) / 2), look, V(0, 0, 1), float(grp.Scale))
    doc.recompute()
    cosmetic._geometry_ready(s, 10)
    drawviews.place_sections(page)
    doc.recompute()
    views["Section"] = s
    iso = views.get("FrontTopRight")
    if iso is not None:                                   # 剖视图两边都要标尺寸：轴测图小一档，往右上让
        iso.Scale = next((q for q in drawing.GB_SCALES if q < float(iso.Scale) - 1e-9), float(iso.Scale))
        iso.X, iso.Y = 0.87 * float(page.PageWidth), 0.78 * float(page.PageHeight)
        doc.recompute()
    return s


# ---------------------------------------------------------------- 剖视图上的尺寸
def _rev(kind, c, t0, t1, value, radius=None):
    from . import modelitems

    return modelitems.RevItem(kind, c["p"], c["axis"], t0, t1, value, "", radius)


def _map(page, view, src):
    """零件的点 → 视图里的点；带曲面的零件视图原点差百分之几毫米，要对准（autotolcmd.Sheet）"""
    from . import autotolcmd

    return autotolcmd.Sheet(page, src).maps[view.Name]


def levels(part):
    """盘类沿轴线的端面、台阶面的位置（孔底、沉孔底不算）"""
    m = part["main"]
    holes = [h for g in part["groups"] for h in g["holes"]]
    out = []
    for p in part["planes"]:
        if abs(p["n"].dot(m["axis"])) < 1 - 1e-9:
            continue
        f = part["shape"].Faces[p["face"] - 1]
        c = f.OuterWire.Edges[0].Curve if len(f.OuterWire.Edges) == 1 else None
        if c is not None and c.TypeId == "Part::GeomCircle" and any(
                abs(c.Radius - h["d"] / 2) < TOL and (c.Location - h["p"] - h["axis"] * c.Location.dot(h["axis"])).Length < TOL for h in holes):
            continue
        out.append(p["h"] * p["n"].dot(m["axis"]))
    from . import holepos

    return holepos._distinct(out)




def disc_dims(page, sec, part, src):
    """剖视图上的直径（每种一个）、台阶和厚度。两段的各标各的；三段以上标总厚，最长的一段空着（不注成封闭尺寸链）。"""
    from . import modelitems

    m, out, seen, stack = part["main"], [], set(), {(sec.Name, a): 0 for a in "xy"}
    vm = _map(page, sec, src)
    grouped = [id(h) for g in part["groups"] for h in g["holes"]]
    done = set()
    items = []
    for c in sorted(part["cyls"], key=lambda c: -c["d"]):
        if id(c) in grouped or abs(c["axis"].dot(m["axis"])) < 1 - 1e-9 or (c["d"], c["hole"]) in done:
            continue
        done.add((c["d"], c["hole"]))
        items.append(_rev("rdia", c, c["t0"], c["t1"], c["d"], c["d"] / 2))
    ts = levels(part)
    segs = list(zip(ts, ts[1:]))
    if len(segs) > 2:
        segs.remove(max(segs, key=lambda q: q[1] - q[0]))
        segs.append((ts[0], ts[-1]))
    items += [_rev("rlen", m, a, b, b - a) for a, b in segs]
    for it in items:
        got = modelitems._place_rev(page.Document, page, sec, vm, it, seen, stack)
        if got not in (None, True):
            out.append(got)
    return out


def step_dims(page, sec, part, g, src):
    """剖到的台阶孔（只此一个的）：每段直径，不通的一段标深度。返回 (尺寸, 标了的直径)"""
    from . import modelitems

    vm = _map(page, sec, src)
    out, seen, stack, said = [], set(), {(sec.Name, a): 0 for a in "xy"}, set()
    for c in g["holes"]:
        if sum(q["hole"] and abs(q["d"] - c["d"]) < TOL for q in part["cyls"]) > 1:
            continue                                      # 一组同样的孔：在正对着的视图里标“4× ⌀11 ↧6”，不在这里重复
        got = modelitems._place_rev(page.Document, page, sec, vm, _rev("rdia", c, c["t0"], c["t1"], c["d"], c["d"] / 2), seen, stack)
        if got in (None, True):
            continue
        out.append(got)
        said.add(round(c["d"], 6))
        if c in g["blind"]:
            q = modelitems._place_rev(page.Document, page, sec, vm, _rev("rlen", c, c["t0"], c["t1"], c["t1"] - c["t0"]), seen, stack)
            if q not in (None, True):
                out.append(q)
    return out, said


def round_dims(page, view, part, src):
    """圆视图上：不满一圈的外圆（扇形配重）标直径或半径，偏心的销、单个孔标到中心的距离，两个孔的画分布圆。"""
    import math

    from . import cosmetic, modelitems, partdraw

    doc, m, out = page.Document, part["main"], []
    off = [c for c in part["cyls"] if abs(c["axis"].dot(m["axis"])) > 1 - 1e-9 and _off(c, m).Length > TOL]
    lone = [c for c in off if not c["hole"]] + [g["holes"][0] for g in part["groups"] if len(g["holes"]) == 1 and g["holes"][0] in off]
    pair = [g for g in part["groups"] if len(g["holes"]) == 2 and g["holes"][0] in off]
    zero = m["p"]
    partdraw.mark_points(view, ([zero] if lone else []) + [c["p"] for c in lone])
    for g in pair:
        partdraw.pitch_circle3d(view, zero, g["pcd"])
    doc.recompute()
    cosmetic._geometry_ready(view, 10)
    vm = _map(page, view, src)
    mid, seen = vm.to_view(zero), set()
    for i, e in enumerate(vm.edges):
        c = e.Curve
        if c.TypeId != "Part::GeomCircle" or e.Closed or (V(c.Location.x, c.Location.y, 0) - mid).Length > 0.01 or round(c.Radius, 3) in seen:
            continue
        sweep = e.LastParameter - e.FirstParameter
        if sweep < math.pi / 3 or any(abs(2 * c.Radius - q["d"]) < TOL and q["p"].isEqual(zero, TOL) for q in part["cyls"]):
            continue                                      # 整圆的已经标在剖视图上（被别的线断开的）
        seen.add(round(c.Radius, 3))
        dia = sweep > math.pi + 1e-3                      # 大于半圆标直径，不大于半圆标半径（GB/T 4458.4）
        d = modelitems._dimension(doc, page, view, "Diameter" if dia else "Radius", [(view, "Edge%d" % i)])
        d.FormatSpec = ("⌀" if dia else "R") + "%.4w"
        out.append(d)
    a = vm.vertex(zero)[0]
    for c in lone:
        b, q = vm.vertex(c["p"])[0], vm.to_view(c["p"]) - mid
        typ = "DistanceY" if abs(q.x) < 1e-3 else "DistanceX" if abs(q.y) < 1e-3 else ""
        if None not in (a, b) and typ:
            out.append(modelitems._dimension(doc, page, view, typ, [(view, "Vertex%d" % a), (view, "Vertex%d" % b)]))
    for g in pair:
        i = vm.circle(zero, g["pcd"] / 2)
        if i is not None:
            d = modelitems._dimension(doc, page, view, "Diameter", [(view, "Edge%d" % i)])
            d.FormatSpec = "⌀%.4w"
            out.append(d)
    return out
