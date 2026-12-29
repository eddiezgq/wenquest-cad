"""轴类自动出图（细则-对标SW-36）：一个横放的主视图，键槽朝着看图的人；每处键槽、铣平面、横孔一个移出断面；
轴端有孔的加端面视图；空心轴主视图换全剖。各段直径、长度、键槽的长宽深和位置一次标全。确定性规则，不调 AI。"""

import FreeCAD

from . import autoviews, drawing, drawviews, shaftread
from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-3
SIDE = 26.0                                  # 主视图左右各留给尺寸、公差框的（图纸 mm）
SEC_MAX = 45.0                               # 断面画多大（图纸 mm）
SEC_SCALES = (10.0, 5.0, 4.0, 2.5, 2.0, 1.0, 0.5, 0.2, 0.1)


def facing(sh):
    """主视图朝观察者的方向：键槽、铣平面、横孔朝哪边就从哪边看，多的优先"""
    dirs = []
    for q in sorted(sh["slots"], key=lambda q: q["kind"] != "key") + sh["cross"]:
        for d in dirs:
            if d[0].dot(q["n"]) > 1 - 1e-6:
                d[1] += 1
                break
        else:
            dirs.append([V(q["n"]), 1])
    return max(dirs, key=lambda d: d[1])[0] if dirs else autoviews._square(sh["axis"]).cross(sh["axis"])


def main_views(page, src, part, sh):
    """返回 {"Front", "End…", …}；空心轴是 {"Round", "Section"}。"Main" 一直指画轴身的那个视图。"""
    from . import cosmetic, partdraw

    if sh["hollow"]:
        out = autoviews.disc_views(page, src, part)
        iso = out.pop("FrontTopRight", None)
        if iso is not None:
            page.Document.removeObject(iso.Name)          # 断面放完再找地方
        out["Main"] = out["Section"]
        return out
    ax, D, L = sh["axis"], part["main"]["d"], sh["t1"] - sh["t0"]
    n = facing(sh)
    W, H = float(page.PageWidth), float(page.PageHeight)
    room = W - 39.0 - SIDE
    need = lambda s: s * L + len(sh["ends"]) * (s * D + 40.0)
    k = next((s for s in drawing.GB_SCALES if need(s) <= room and s * D <= 75.0), drawing.GB_SCALES[-1])
    left = right = 0.0
    first = drawviews.first_angle(page)
    where = {}
    for e in sh["ends"]:                                  # 第一角：从左边看的图放在右边
        at = -e["side"] if first else e["side"]
        where[e["side"]] = at
        if at > 0:
            right += k * D + 40.0
        else:
            left += k * D + 40.0
    x = 27.0 + (W - 39.0 - left - right) / 2 + left
    y = H - 12.0 - 72.0 - D * k / 2
    v = partdraw.plain_view(page, src, n, ax, x, y, k, "Main")
    v.Label = tr("主视图", "Front")
    out = {"Main": v, "Front": v}
    for e in sh["ends"]:
        d = ax * e["side"]
        up = n.cross(ax)
        at = where[e["side"]]
        q = partdraw.plain_view(page, src, d, up.cross(d), x + at * (k * L / 2 + 40.0 + k * D / 2), y, k, "EndView")
        q.Label = tr("端面视图", "End View")
        out["End%+d" % e["side"]] = q
    page.Document.recompute()
    for q in out.values():
        cosmetic._geometry_ready(q, 10)
    return out


# ---------------------------------------------------------------- 主视图上的尺寸
def _marked(page, view, src, pts):
    """这些三维点在视图里都要有顶点可标：没有的补装饰点。返回对准了的映射。"""
    from . import cosmetic

    vm = autoviews._map(page, view, src)
    miss = [p for p in pts if vm.vertex(p)[0] is None]
    if miss:
        for p in miss:
            view.makeCosmeticVertex(vm.to_view(p))        # 平面坐标：makeCosmeticVertex3d 的 y 是反的
        view.Document.recompute()
        cosmetic._geometry_ready(view, 10)
        vm._read()
    return vm


def _square_to(view, ax):
    """视图平面里和轴线垂直的方向"""
    d = drawviews.view_axes(view)[2].cross(ax)
    d.normalize()
    return d


def main_dims(page, view, sh, src):
    """各段直径、长度链（最长的一段空着，总长在外）、键槽的长和位置、横孔的位置、退刀槽。"""
    from . import modelitems

    doc, ax, p0 = page.Document, sh["axis"], sh["p"]
    m = {"p": p0, "axis": ax}
    at = lambda t, off=V(): p0 + ax * t + off
    pts, spans = [], []                                   # spans：(起点, 止点) 键槽长、位置
    pin = lambda q: q["n"] * q.get("h", 0.0)
    for q in sh["slots"]:
        ends = [at(q["t0"], pin(q)), at(q["t1"], pin(q))]
        pts += ends
        spans.append((q["t0"], ends[0], q["t1"], ends[1]))
        if not any(q["open"]):
            s = q["seg"]
            a, b = q["t0"] - s["a"], s["b"] - q["t1"]     # 离近的那个台肩标
            spans.append((s["a"], None, q["t0"], ends[0]) if a <= b else (q["t1"], ends[1], s["b"], None))
    for c in sh["cross"]:
        s = shaftread.seg_at(sh, c["t"])
        pts.append(at(c["t"]))
        if s is not None:
            spans.append((s["a"], None, c["t"], pts[-1]) if c["t"] - s["a"] <= s["b"] - c["t"] else (c["t"], pts[-1], s["b"], None))
    vm = _marked(page, view, src, pts)
    out, seen, stack = [], set(), {(view.Name, a): 0 for a in "xy"}

    def put(it):
        got = modelitems._place_rev(doc, page, view, vm, it, seen, stack)
        if got not in (None, True):
            out.append(got)
            return got
        return None

    def end_dia(t, d):
        """锥面一头的直径：量那一头轮廓上的两个角"""
        w = _square_to(view, ax) * (d / 2)
        i, j = vm.vertex(at(t, w))[0], vm.vertex(at(t, w * -1))[0]
        if None in (i, j):
            return
        horiz = vm._axis_frame(autoviews._rev("rlen", m, 0, 1, 1))[2]
        q = modelitems._dimension(doc, page, view, "DistanceY" if horiz else "DistanceX", [(view, "Vertex%d" % i), (view, "Vertex%d" % j)])
        q.FormatSpec = "⌀" + q.FormatSpec
        p = vm.to_view(at(t)) * vm.k
        q.X, q.Y = p.x + 12.0, p.y
        out.append(q)

    for s in sh["segs"]:
        put(autoviews._rev("rdia", s, s["t0"], s["t1"], s["d"], s["d"] / 2))
    for s in (s for s in sh["zones"] if s.get("kind") == "cone"):      # 锥面：大小头里没有圆柱段接着的那头，标直径
        for t, d, q in ((s["a"], s["d0"], -1), (s["b"], s["d1"], 1)):
            if d > TOL and not any(abs(o["d"] - d) < TOL and abs(o["b" if q < 0 else "a"] - t) < TOL for o in sh["segs"]):
                end_dia(t, d)
    said = set()
    for c in sh["bores"] if view.isDerivedFrom("TechDraw::DrawViewSection") else []:
        if c["d"] not in said:
            said.add(c["d"])
            put(autoviews._rev("rdia", c, c["t0"], c["t1"], c["d"], c["d"] / 2))
    if said:                                              # 内孔的台阶：短的那几段标深度
        for c in sorted(sh["bores"], key=lambda c: c["t1"] - c["t0"])[:-1]:
            put(autoviews._rev("rlen", m, c["t0"], c["t1"], c["t1"] - c["t0"]))
    chain = [(s["a"], s["b"]) for s in sh["zones"]]
    if len(chain) > 1:
        chain.remove(max(chain, key=lambda q: q[1] - q[0]))
        chain.append((sh["t0"], sh["t1"]))
    for a, b in chain:
        put(autoviews._rev("rlen", m, a, b, b - a))
    for a, pa, b, pb in spans:
        if b - a < TOL:
            continue
        subs = [vm.vertex(p)[0] if p is not None else vm.rev_vertex(autoviews._rev("rlen", m, a, b, b - a), t) for t, p in ((a, pa), (b, pb))]
        fr = vm._axis_frame(autoviews._rev("rlen", m, a, b, b - a))
        key = (round(a, 3), round(b, 3))
        if key in {(round(x, 3), round(y, 3)) for x, y in chain}:
            continue                                      # 整段都是平面（六角头）：长度已经标在分段里了
        if None in subs or fr is None or key in seen:
            continue
        seen.add(key)
        d = modelitems._dimension(doc, page, view, "DistanceX" if fr[2] else "DistanceY", [(view, "Vertex%d" % i) for i in subs])
        mid = (fr[0] + fr[1] * ((a + b) / 2)) * vm.k
        d.X, d.Y = mid.x, vm.k * vm.bbox[1] - 12.0
        out.append(d)
    for g in sh["grooves"]:                               # 退刀槽：宽 × 直径
        d = put(autoviews._rev("rlen", m, g["a"], g["b"], g["b"] - g["a"]))
        if d is not None:
            d.FormatSpec = "%.2w×⌀{:g}".format(g["d"])
    return out


# ---------------------------------------------------------------- 移出断面
def cuts(sh):
    """切哪几处：[{"t", "slots", "cross", "n"（同样的有几处）}]。同一处圆周上的几个平面、槽切一刀；断面一样的只切第一处。"""
    out = []
    for q in sh["slots"]:
        t = (q["t0"] + q["t1"]) / 2
        g = next((g for g in out if any(x["t0"] - TOL < t < x["t1"] + TOL and x["seg"] is q["seg"] for x in g["slots"])), None)
        if g is not None:
            g["slots"].append(q)
        else:
            out.append({"t": t, "slots": [q], "cross": [], "n": 1})
    for c in sh["cross"]:
        g = next((g for g in out if any(abs(x["t"] - c["t"]) < TOL for x in g["cross"])), None)
        if g is not None:
            g["cross"].append(c)
        else:
            out.append({"t": c["t"], "slots": [], "cross": [c], "n": 1})
    keep = []
    for g in out:
        twin = next((k for k in keep if not k["cross"] and not g["cross"] and len(k["slots"]) == len(g["slots"])
                     and all(any(shaftread.same(a, b) for b in k["slots"]) for a in g["slots"])), None)
        if twin is not None:
            twin["n"] += 1
        else:
            keep.append(g)
    return sorted(keep, key=lambda g: g["t"])


def sections(page, view, sh, src):
    """放移出断面并标宽、深。返回 [(断面视图, 切的哪一处)]、尺寸"""
    from . import removedsection

    out, dims = [], []
    k = drawviews._scale_of(view)
    u = drawviews.view_axes(view)[0]
    along = u.dot(sh["axis"]) > 0
    vx, vy = drawviews._page_xy(view)
    L, D = sh["t1"] - sh["t0"], max(s["d"] for s in sh["segs"])
    x_ = 27.0
    for g in cuts(sh) if along else cuts(sh)[::-1]:
        s = shaftread.seg_at(sh, g["t"])
        if s is None:
            continue
        dist = g["t"] - sh["t0"] if along else sh["t1"] - g["t"]
        ks = next((q for q in SEC_SCALES if q * s["d"] <= SEC_MAX), SEC_SCALES[-1])
        half = ks * s["d"] / 2
        x = max(vx + (dist - L / 2) * k, x_ + half + 22.0)          # 在剖切位置下方；挨得近的往右错开
        x_ = x + half + 16.0
        cut = removedsection.add_removed_section(view, along="u", distance=dist, scale=ks, xy=(x, vy - D * k / 2 - 62.0 - half))
        out.append((cut, g))
        dims += section_dims(page, cut, sh, g)
    return out, dims


def section_dims(page, cut, sh, g):
    """断面上：键槽宽 b、槽底到对面 d − t1；铣平面到对面圆周（对着的两个平面标对边）；横孔直径。"""
    from . import modelitems

    doc, ax = page.Document, sh["axis"]
    vm = modelitems.ViewMap(cut, cut.Source[0].Shape)
    u, v, _n = drawviews.view_axes(cut)
    s = shaftread.seg_at(sh, g["t"])
    R, c = s["d"] / 2, sh["p"] + ax * g["t"]
    head = "{}× ".format(g["n"]) if g["n"] > 1 else ""
    out, done, lost = [], [], []

    def put(a, b, d, spec):
        """沿 d 方向标 a、b 两点的距离"""
        i, j = vm.vertex(a)[0], vm.vertex(b)[0]
        if None in (i, j):
            lost.append(cut.Label)
            return
        typ = "DistanceX" if abs(d.dot(u)) > 1 - 1e-6 else "DistanceY" if abs(d.dot(v)) > 1 - 1e-6 else "Distance"
        q = modelitems._dimension(doc, page, cut, typ, [(cut, "Vertex%d" % i), (cut, "Vertex%d" % j)])
        q.FormatSpec = spec
        qa, qb = vm.to_view(a) * vm.k, vm.to_view(b) * vm.k
        q.X, q.Y = (qa.x + qb.x) / 2, (qa.y + qb.y) / 2 - R * vm.k - 8.0
        out.append(q)

    flats = [q for q in g["slots"] if q["kind"] == "flat"]
    if len(flats) > 4 and all(abs(q["h"] - flats[0]["h"]) < TOL for q in flats):       # 六角、八角：对边只标一个，挑横平竖直的
        q = next((q for q in flats if max(abs(q["n"].dot(u)), abs(q["n"].dot(v))) > 1 - 1e-6), flats[0])
        flats = [o for o in flats if abs(o["n"].dot(q["n"])) > 1 - 1e-6]
    for q in [q for q in g["slots"] if q["kind"] == "key"] + flats:
        n, w = q["n"], ax.cross(q["n"])
        rim = lambda x: (max(R * R - x * x, 0.0)) ** 0.5
        if q["kind"] == "key":
            put(c + n * rim(q["hi"]) + w * q["hi"], c + n * rim(q["lo"]) + w * q["lo"], w, head + "%.2w")
        if any(n.dot(o["n"]) < -1 + 1e-6 for o in done):
            continue                                      # 对边已经标了
        done.append(q)
        o = next((o for o in g["slots"] if o["n"].dot(n) < -1 + 1e-6), None)
        a = c + n * q["h"] + w * q["hi"]
        put(a, c - n * R if o is None else c - n * o["h"] + w * (o["w"] / 2), n, head + "%.2w")
    for q in g["cross"]:
        n = q["n"]
        w, r = ax.cross(n), q["d"] / 2
        rim = (R * R - r * r) ** 0.5
        lo, hi = q["c"]["t0"] - c.dot(n), q["c"]["t1"] - c.dot(n)
        far = n if hi > 0 else n * -1                     # 从开口的那一头标
        put(c + far * rim + w * r, c + far * rim - w * r, w, head + "⌀%.2w")
        if lo > -rim + 0.2 and hi > rim - 0.2:            # 不通的：孔底到对面
            put(c + n * lo + w * r, c - n * R, n, head + "%.2w")
        elif hi < rim - 0.2 and lo < -rim + 0.2:
            put(c + n * hi + w * r, c + n * R, n, head + "%.2w")
    if lost:                                              # 标不上的要说，不能悄悄漏
        FreeCAD.Console.PrintWarning(tr("自动出图：{} 上有 {} 个尺寸没标上，请手工补\n", "Auto Drawing: {} is missing {} dimensions, please add them by hand\n").format(lost[0], len(lost)))
    return out


# ---------------------------------------------------------------- 整张图
def notes(page, sh):
    """倒角、圆角写进技术要求；“技术要求”对话框里跟着勾上"""
    from . import gbsheets, techreq
    from .i18n import using

    with using(gbsheets.page_lang(page)):
        said = shaftread.edge_notes(sh)
        on = [k for k, _z, _e, o in techreq.ITEMS if techreq.ticked(k, o) and k != "chamfer"]
    if not (said["chamfer"] or said["fillet"]):
        return
    text = {k: t for k, t in said.items() if t}
    techreq.put(page, list(text.values()), {"on": [k for k in techreq.KEYS if k in on or k in text], "text": text, "extra": ""})


def draw(page, src, part):
    """视图、断面、尺寸都放上（不排开）。返回 (视图们, 尺寸)"""
    from . import axislines

    sh = shaftread.read(part)
    views = main_views(page, src, part, sh)
    main = views["Main"]
    dims = main_dims(page, main, sh, src)
    axislines.annotate_view(main)
    secs, more = sections(page, main, sh, src)
    dims += more
    for i, (cut, _g) in enumerate(secs):
        views["Cut%d" % (i + 1)] = cut
    for k, v in views.items():
        if k.startswith("End") or k == "Round":
            dims += end_dims(v, sh, part)
            axislines.annotate_view(v)
    notes(page, sh)
    return views, dims


def end_dims(view, sh, part):
    """端面视图：轴端的孔用孔标注；不同轴的孔也在这里标"""
    from . import drawtables

    out, done = [], {round(c["d"], 6) for c in part["cyls"] if not c["hole"]} | ({round(c["d"], 6) for c in sh["bores"]} if sh["hollow"] else set())
    holes = {round(c["d"], 6) for c in part["cyls"] if c["hole"]}
    for i, e in enumerate(drawtables._edges(view)):
        c = e.Curve
        if not (hasattr(c, "Radius") and e.Closed) or round(2 * c.Radius, 6) in done or round(2 * c.Radius, 6) not in holes:
            continue
        try:
            out.append(drawviews.hole_callout(view, "Edge{}".format(i)))
            done.add(round(2 * c.Radius, 6))
        except Exception:
            pass
    return out


def add_iso(page, src, part, sh=None):
    """排完以后，图面还有空地方就加一个轴测图；没有就不加。"""
    from . import arrange, bom, partdraw

    import math

    bb = src.Shape.BoundBox
    W, H = float(page.PageWidth), float(page.PageHeight)
    boxes = [b for _o, b in arrange.text_boxes(page) if b] + [b for b in map(arrange._view_box, [o for o in page.Views if o.isDerivedFrom("TechDraw::DrawViewPart")]) if b]
    for _o, _k0, s in arrange.lines_of(page):
        boxes.append((min(s[0][0], s[1][0]), min(s[0][1], s[1][1]), max(s[0][0], s[1][0]), max(s[0][1], s[1][1])))
    corner = bom._titleblock_top(page)
    if corner is not None:
        boxes.append((corner[0], 0.0, W, corner[1]))
    x = V(1, 1, 0) * (1 / math.sqrt(2))
    y = V(1, -1, 1).cross(x) * (1 / math.sqrt(3))
    pts = [V(a, b, c) for a in (bb.XMin, bb.XMax) for b in (bb.YMin, bb.YMax) for c in (bb.ZMin, bb.ZMax)]
    w0, h0 = (max(p.dot(d) for p in pts) - min(p.dot(d) for p in pts) for d in (x, y))
    main = next(o for o in page.Views if o.isDerivedFrom("TechDraw::DrawViewPart"))
    top = drawviews._scale_of(main)
    for k in [s for s in drawing.GB_SCALES if s <= top + 1e-9]:
        w, h = w0 * k + 8.0, h0 * k + 8.0
        if max(w, h) < 30.0:
            return None
        cy = 15.0 + h / 2
        while cy < H - 15.0 - h / 2:
            cx = W - 15.0 - w / 2
            while cx > 30.0 + w / 2:
                b = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
                if not any(arrange._hit(b, q, 2.0) for q in boxes):
                    v = partdraw.plain_view(page, src, V(1, -1, 1), V(1, 1, 0), cx, cy, k, "Isometric")
                    v.Label = tr("轴测图", "Isometric")
                    page.Document.recompute()
                    return v
                cx -= 6.0
            cy += 6.0
    return None
