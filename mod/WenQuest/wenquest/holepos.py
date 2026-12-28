"""自动出图里孔的位置尺寸（细则-对标SW-34 第 3 步，原乙4）：没有位置尺寸，孔打在哪儿不知道，图没法加工。

从基准侧面（自动标公差用的 B、C）量起：每组孔第一行、第一列从基准面标，其余从第一行、第一列标间距；
圆周均布的画分布圆、标分布圆直径，圆心按一个孔算。标过位置度以后这些尺寸是理论正确尺寸（加方框）。
"""

import FreeCAD

from . import autotol

V = FreeCAD.Vector
TOL = 1e-3


def _circle(ps):
    """三个以上的孔在同一个圆上、均匀分布：(圆心, 直径)；四孔矩形排列的按行列标，不算。"""
    if len(ps) < 3:
        return None
    c = V()
    for p in ps:
        c = c + p
    c = c * (1.0 / len(ps))
    rs = [(p - c).Length for p in ps]
    if max(rs) - min(rs) > TOL or rs[0] < TOL:
        return None
    near = [sorted((p - q).Length for q in ps if q is not p)[:2] for p in ps]              # 每个孔到左右两个邻孔一样远
    flat = [x for n in near for x in n]
    return (c, 2 * rs[0]) if max(flat) - min(flat) < TOL else None


def _distinct(xs):
    out = []
    for x in sorted(xs):
        if not out or x - out[-1] > TOL:
            out.append(x)
    return out


def add(page, views, src, threads=None, clear=lambda d: None):
    """给 views（按先后）里正对着看的孔标位置。返回新尺寸。只管块类零件；盘类的孔在分布圆上，圆心就是外圆的圆心，标分布圆直径。"""
    from . import autotolcmd, cosmetic, drawviews, modelitems, partdraw

    part = autotol.read(src.Shape, threads, clear)
    if part["kind"] == "shaft" or not part["groups"]:
        return []
    disc = part["kind"] == "disc"
    base = autotol.choose(part)
    doc = page.Document
    jobs, seen = [], set()
    for v in views:                                        # 先画分布圆、孔心点，再标尺寸：后加的线、点排在后面，前面的号不变
        ax = v and drawviews.view_axes(v)
        if not ax:
            continue
        for k, g in enumerate(part["groups"]):
            if k in seen or abs(g["axis"].dot(ax[2])) < 1 - 1e-6:
                continue
            seen.add(k)
            if g["role"] == "cbore":
                continue                                   # 沉孔和里面的小孔同心，不重复标
            ps, up = [], g["axis"] * max(h["t1"] for h in g["holes"])
            for h in g["holes"]:                           # 前后两面对着的孔，正面看是一个点
                if not any((h["p"] + up - q).Length < TOL for q in ps):
                    ps.append(h["p"] + up)
            ring = _circle(ps)
            square = len(ps) == 4 and all(len(_distinct([p.dot(d) for p in ps])) == 2 for d in ax[:2])
            if ring and not square:
                partdraw.pitch_circle3d(v, *ring)
            pts = [ring[0]] if ring and not square else ps
            if not disc:
                partdraw.mark_points(v, pts)
            jobs.append((v, ax, pts, ring if not square else None))
    if not jobs:
        return []
    doc.recompute()
    for v in {id(j[0]): j[0] for j in jobs}.values():
        cosmetic._geometry_ready(v, 10)
    sheet = autotolcmd.Sheet(page, src)
    out, done = [], set()

    def dim(v, typ, subs, key):
        if key in done:
            return
        done.add(key)
        out.append(modelitems._dimension(doc, page, v, typ, [(v, s) for s in subs]))

    for v, ax, pts, ring in jobs:
        m = sheet.maps.get(v.Name)
        if m is None:
            continue
        if ring:
            i = m.circle(ring[0], ring[1] / 2)
            if i is not None:
                dim(v, "Diameter", ["Edge%d" % i], (v.Name, "pcd", round(ring[1], 3)))
                out[-1].FormatSpec = "⌀%.4w"
        if disc:
            continue
        for d, a, typ in ((ax[0], "x", "DistanceX"), (ax[1], "y", "DistanceY")):
            face = next((b for b in base[1:] + base[:1] if b is not None and abs(b["n"].dot(d)) > 1 - 1e-6), None)
            if face is None:
                continue
            i0, _p = m.level(src.Shape.Faces[face["face"] - 1].Vertexes[0].Point, a)
            h0 = face["n"].dot(d) * face["h"]
            near = lambda x: min((p for p in pts if abs(p.dot(d) - x) < TOL), key=lambda p: p.dot(ax[1] if a == "x" else ax[0] * -1))
            xs = sorted(_distinct([p.dot(d) for p in pts]), key=lambda x: abs(x - h0))
            if i0 is None:
                continue
            first = m.vertex(near(xs[0]))[0]
            if first is None:
                continue
            if abs(xs[0] - h0) > TOL:
                dim(v, typ, ["Vertex%d" % i0, "Vertex%d" % first], (v.Name, a, round(h0, 3), round(xs[0], 3)))
            for x in xs[1:]:
                i = m.vertex(near(x))[0]
                if i is not None:
                    dim(v, typ, ["Vertex%d" % first, "Vertex%d" % i], (v.Name, a, round(xs[0], 3), round(x, 3)))
    doc.recompute()
    return out


def round_part(dims, part):
    """盘、轴的外形：竖着横着各标了一遍同一个外径，留一个、加 ⌀。返回留下的尺寸。"""
    from . import drawviews

    m = part["main"]
    if m is None or not any(c is m or (not c["hole"] and c["d"] == m["d"]) for c in part["cyls"]):
        return dims
    if dims:
        dims[0].Document.recompute()                       # 新建的尺寸还没算出数
    keep, got = [], False
    for d in dims:
        if d.Type in ("DistanceX", "DistanceY") and abs(abs(float(d.getRawValue())) - m["d"]) < TOL:
            u, w, _n = drawviews.view_axes(d.References2D[0][0])
            if abs((u if d.Type == "DistanceX" else w).dot(m["axis"])) < 1e-6:
                if got:
                    d.Document.removeObject(d.Name)
                    continue
                got = True
                d.FormatSpec = "⌀" + d.FormatSpec
        keep.append(d)
    return keep
