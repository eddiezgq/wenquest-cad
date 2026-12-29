"""自动标公差（细则-对标SW-34）：取值表（autotol.py）列给人看，改完点一次“确定”，全部标到图上并排开。

已经标过的不动：有公差的尺寸、有的基准字母、同一处的公差框和粗糙度都跳过，所以重复点不会标两遍。一次撤销全退回。
图上没有的尺寸不替人加（先点“模型项目”“孔标注”），在表下面写出来。
"""

import json
import re

import FreeCAD

from . import autotol
from .i18n import tr

V = FreeCAD.Vector
NEAR = 1e-3


# ---------------------------------------------------------------- 从图纸读零件
def threads_of(src):
    """{底孔直径: 规格}，如 {4.2: "M5-6H"}；同一个直径既有螺纹孔又有光孔的不认。"""
    from . import drawviews

    t = src.getLinkedObject(True) if hasattr(src, "getLinkedObject") else src
    size = {}
    for f in getattr(t, "Group", []) if t.TypeId == "PartDesign::Body" else []:
        if f.TypeId == "PartDesign::Hole":
            size.setdefault(round(float(f.Diameter), 6), set()).add(drawviews.thread_size(f))
    return {d: next(iter(s)) for d, s in size.items() if len(s) == 1 and next(iter(s))}


_CALL = re.compile(r"(M\d+(?:\.\d+)?(?:x[\d.]+)?)(-\d[A-Za-z])?(?![\d.])")


def threads_on(page):
    """孔标注里写着的螺纹：{底孔直径: 规格}。AI 出的、导入的零件没有孔特征，规格只在图上。"""
    out = {}
    for d in page.Views:
        if d.TypeId == "TechDraw::DrawViewDimension" and d.Type == "Diameter" and "(⌀" in d.FormatSpec:
            m = _CALL.search(d.FormatSpec)
            if m:
                out[round(abs(float(d.getRawValue())), 6)] = m.group(1) + (m.group(2) or "")
    return out


def _screw(d):
    from . import smartfast

    got = [s for s, fit in smartfast.size_from_clearance(round(d, 6)) if fit == "Medium"]
    return float(got[0].lstrip("M")) if got else None


def _through(nominal):
    from . import smartfast

    row = smartfast.iso273().get("M{:g}".format(nominal))
    return row["Medium"] if row else None


_CODE = re.compile(r"w([A-Za-z]{1,2}\d{1,2})(?:\D|$)")


def mates_of(src):
    """装配里和它配合的：({(直径, 是孔): 对方图上标的公差带，没有是 ""}, 有没有打开用到它的装配)"""
    from . import bom, drawcheck, drawing

    out, found = {}, False
    own = drawcheck.cylinders(src.Shape)
    pages = [p for d in FreeCAD.listDocuments().values() for p in d.Objects if p.TypeId == "TechDraw::DrawPage"]
    for doc in FreeCAD.listDocuments().values():
        asm = bom.assembly_of(doc)
        parts = [p for _o, p in bom._instances(asm)] if asm is not None else []
        if src not in parts:
            continue
        found = True
        for p in parts:
            if p == src or getattr(p, "WQStandardPart", "") or not hasattr(p, "Shape"):
                continue
            other = drawcheck.cylinders(p.Shape)
            for d, hole in own:
                if (d, not hole) not in other:
                    continue
                code = ""
                for page in pages:
                    if drawing.page_source(page) == p:
                        for q in drawcheck._dims(page):
                            m = _CODE.search(q.FormatSpec)
                            if m and abs(abs(float(q.getRawValue())) - d) < 1e-4 and m.group(1)[0].isupper() != hole:
                                code = m.group(1)
                out[(d, hole)] = out.get((d, hole)) or code
    return out, found


def part_of(page):
    """这张图画的零件；装配图、没有视图的返回 None。"""
    from . import drawing

    src = drawing.page_source(page)
    if src is None or "Assembly" in src.TypeId or src.TypeId == "App::Part" or not hasattr(src, "Shape") or src.Shape.isNull() or not src.Shape.Solids:
        return None
    return src


# ---------------------------------------------------------------- 三维 → 图上
def _straight(e):
    """图上这条边是直的就返回两头的点：圆的端面侧着看，TechDraw 给的是压扁的样条，也是直线。不直返回 None。"""
    c = e.Curve.TypeId
    if c == "Part::GeomLine":
        return e.Vertexes[0].Point, e.Vertexes[-1].Point
    if c == "Part::GeomCircle":
        return None
    try:
        ps = e.discretize(9)
    except Exception:
        return None
    a = min(ps, key=lambda p: (round(p.x, 6), p.y))
    b = max(ps, key=lambda p: (round(p.x, 6), p.y))
    d = b - a
    L = d.Length
    if L < 1e-6 or any(abs((p.x - a.x) * d.y - (p.y - a.y) * d.x) > 1e-5 * L for p in ps):
        return None
    return a, b


class Sheet:
    """图上的视图、尺寸、符号，和三维的面、孔对上。"""

    def __init__(self, page, src):
        from . import drawviews, modelitems

        self.page, self.src, self.shaft = page, src, None       # shaft：shaftread.read() 的结果，轴才有
        views = [v for v in modelitems._views(page) if v.Source and self._same(v)]
        self.views = sorted(views, key=lambda v: not v.isDerivedFrom("TechDraw::DrawViewSection"))      # 剖视图里看得见里面的面：先挑
        self.maps = {v.Name: modelitems.ViewMap(v, src.Shape) for v in self.views}
        self.axes = {v.Name: drawviews.view_axes(v) for v in self.views}
        for v in self.views:
            self._align(v)
        self.dims = [o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension" and o.References2D]

    def _align(self, v):
        """带曲面的零件，视图的原点和按包围盒算的差百分之几毫米：横、竖各拿“和视线平行的平面”去对图上的直线，对上最多的那个平移就是真的。"""
        m, ax = self.maps[v.Name], self.axes[v.Name]
        if not getattr(m, "vx", None):
            return
        for a, d, attr in (("x", ax[0], "cx"), ("y", ax[1], "cy")):
            want = []
            for f in self.src.Shape.Faces:
                if f.Surface.TypeId == "Part::GeomPlane" and f.Vertexes and abs(V(f.Surface.Axis).dot(d)) > 1 - 1e-9:
                    want.append(getattr(m.to_view(f.Vertexes[0].Point), a))
            have = []
            for e in m.edges:
                ends = _straight(e)
                if ends:
                    p, q = getattr(ends[0], a), getattr(ends[1], a)
                    if abs(p - q) < 1e-5:
                        have.append(p)
            shifts = {round(h - w, 5) for h in have for w in want if abs(h - w) < 0.1}
            if not shifts:
                continue
            score = lambda s: (sum(any(abs(w + s - h) < 1e-4 for h in have) for w in set(want)), -abs(s))
            best = max(shifts | {0.0}, key=score)
            if score(best)[0] > score(0.0)[0]:
                setattr(m, attr, getattr(m, attr) + best)

    def _same(self, v):
        s = v.Source[0]
        t = s.getLinkedObject(True) if hasattr(s, "getLinkedObject") else s
        return t == self.src or s == self.src or getattr(s, "WQType", "") == "WQAlignedCut"

    # ---- 尺寸
    def dia_dims(self, d):
        """标这个直径的尺寸；螺纹孔标注括号里的底孔直径不算"""
        out = []
        for q in self.dims:
            round_ = q.Type == "Diameter" or "⌀" in q.FormatSpec or "Ø" in q.FormatSpec
            if round_ and abs(abs(float(q.getRawValue())) - d) < NEAR and "(⌀" not in q.FormatSpec and not q.TheoreticalExact:
                out.append(q)
        return out

    def thread_dims(self, g):
        """螺纹孔的孔标注，公差带不是要的那个（M3-4G、M3）"""
        size = g["thread"].split("-")[0]
        return [q for q in self.dims if q.Type == "Diameter" and "(⌀" in q.FormatSpec and abs(abs(float(q.getRawValue())) - g["d"]) < NEAR
                and re.search(re.escape(size) + r"(?![\d.])", q.FormatSpec)]

    def len_dims(self, L, n):
        out = []
        for q in self.dims:
            if q.Type not in ("DistanceX", "DistanceY") or "⌀" in q.FormatSpec or "Ø" in q.FormatSpec or q.TheoreticalExact:
                continue
            ax = self.axes.get(q.References2D[0][0].Name)
            if ax and abs(abs(float(q.getRawValue())) - L) < NEAR and abs((ax[0] if q.Type == "DistanceX" else ax[1]).dot(n)) > 1 - 1e-6:
                out.append(q)
        return out

    # ---- 面、孔的边
    def plane_edges(self, plane):
        """[(视图, 边号, 长度, 中点)]：这个平面侧着看成一条线的那些边。剖视图里按剖切面上的点核对是不是这个面，不是同一高度的别的面。"""
        import Part

        f = self.src.Shape.Faces[plane["face"] - 1]
        out = []
        for v in self.views:
            u, w, n = self.axes[v.Name]
            m = self.maps[v.Name]
            if abs(plane["n"].dot(n)) > 1e-6 or not getattr(m, "vx", None):
                continue
            pts = [m.to_view(p) for e in f.Edges for p in e.discretize(9)]
            du, dw = plane["n"].dot(u), plane["n"].dot(w)
            at = pts[0].x * du + pts[0].y * dw
            lo, hi = min(-p.x * dw + p.y * du for p in pts), max(-p.x * dw + p.y * du for p in pts)
            cut = v.isDerivedFrom("TechDraw::DrawViewSection")
            o = m.to_view(V(0, 0, 0))
            for i, e in enumerate(m.edges):
                ends = _straight(e)
                if not ends:
                    continue
                p, q = ends
                if abs(p.x * du + p.y * dw - at) > NEAR or abs(q.x * du + q.y * dw - at) > NEAR:
                    continue
                c = (p + q) * 0.5
                t = -c.x * dw + c.y * du
                if not lo - NEAR < t < hi + NEAR:
                    continue
                if not cut and any(not lo - 0.05 < -x.x * dw + x.y * du < hi + 0.05 for x in (p, q)):
                    continue                               # 线比这个面长：是同一高度的别的面（凸圈里面的台面从外面看不见）
                if cut:
                    s = V(v.SectionOrigin)
                    g = u * (c.x - o.x) + w * (c.y - o.y) + n * s.dot(n)
                    if f.distToShape(Part.Vertex(g))[0] > 0.01:
                        continue
                out.append((v, "Edge%d" % i, (p - q).Length, c))
        return out

    def rim_edges(self, cyl):
        """圆柱面的轮廓线（侧着看），上面、右边的先"""
        out = []
        for v in self.views:
            u, w, n = self.axes[v.Name]
            m = self.maps[v.Name]
            if abs(cyl["axis"].dot(n)) > 1e-6 or not getattr(m, "vx", None):
                continue
            a, b = m.to_view(cyl["p"] + cyl["axis"] * cyl["t0"]), m.to_view(cyl["p"] + cyl["axis"] * cyl["t1"])
            d = b - a
            if d.Length < 1e-6:
                continue
            L = d.Length
            d = d * (1 / L)
            for i, e in enumerate(m.edges):
                if e.Curve.TypeId != "Part::GeomLine":
                    continue
                p, q = [V(x.Point.x, x.Point.y, 0) - a for x in (e.Vertexes[0], e.Vertexes[-1])]
                off = [x.x * -d.y + x.y * d.x for x in (p, q)]
                if abs(off[0] - off[1]) < NEAR and abs(abs(off[0]) - cyl["d"] / 2) < NEAR and all(-NEAR < x.dot(d) < L + NEAR for x in (p, q)):
                    out.append((v, "Edge%d" % i, (p - q).Length, (p + q) * 0.5 + a))
        return out

    def edges_of(self, x):
        """平面、圆柱面、键槽侧壁在图上的边"""
        return self.plane_edges(x) if "face" in x else self.slot_edges(x["slot"]) if "slot" in x else self.rim_edges(x)

    # ---- 轴：键槽在移出断面里（第 36 轮）
    def slot_views(self, q):
        """剖到这条槽的移出断面：[(视图, 断面形状的映射)]；同样的槽只剖了一处的，剖的是另一条也算"""
        from . import modelitems, shaftread

        t = q["seg"]
        out = []
        for v in self.page.Views:
            s = v.Source[0] if getattr(v, "Source", None) else None
            if s is None or getattr(s, "WQType", "") != "WQSectionSlice" or self.src not in s.Sources or not self.shaft:
                continue
            at = V(s.Point).dot(self.shaft["axis"])
            hit = [o for o in self.shaft["slots"] if shaftread.same(o, q) and o["t0"] < at < o["t1"] and o["seg"]["d"] == t["d"]]
            if hit and abs(V(s.Normal).dot(self.shaft["axis"])) > 1 - 1e-6:
                out.append((v, modelitems.ViewMap(v, s.Shape), hit[0], at))
        return out

    def slot_edges(self, q):
        """键槽的一个侧壁（断面里的那条线）"""
        out = []
        for v, m, o, at in self.slot_views(q):
            c = self.shaft["p"] + self.shaft["axis"] * at
            w = self.shaft["axis"].cross(o["n"]) * (o["w"] / 2)
            rim = o["n"] * ((o["seg"]["d"] / 2) ** 2 - o["w"] ** 2 / 4) ** 0.5
            for k in (1, -1):
                a, b = m.to_view(c + o["n"] * o["h"] + w * k), m.to_view(c + rim + w * k)
                for i, e in enumerate(m.edges):
                    p, r = [V(x.Point.x, x.Point.y, 0) for x in (e.Vertexes[0], e.Vertexes[-1])]
                    if min((p - a).Length + (r - b).Length, (p - b).Length + (r - a).Length) < 2 * NEAR:
                        out.append((v, "Edge%d" % i, (p - r).Length, (p + r) * 0.5))
        return out

    def slot_dims(self, size, what, q):
        """断面上键槽的宽（what = "w"）、槽底到对面（"h"）"""
        from . import drawviews

        out = []
        for v, _m, o, _at in self.slot_views(q):
            u, w, _n = drawviews.view_axes(v)
            d = self.shaft["axis"].cross(o["n"]) if what == "w" else o["n"]
            for x in self.dims:
                if x.References2D[0][0] == v and "⌀" not in x.FormatSpec and abs(abs(float(x.getRawValue())) - size) < NEAR \
                        and (x.Type == "Distance" or abs((u if x.Type == "DistanceX" else w).dot(d)) > 1 - 1e-6):
                    out.append(x)
        return out

    def seg_dims(self, s):
        """标在这一段轴上的直径（同一个直径的两段，用处可能不一样）"""
        rim = {(e[0].Name, e[1]) for e in self.rim_edges(s)}
        out = []
        for q in self.dia_dims(s["d"]):
            v, subs = q.References2D[0]
            if any((v.Name, x) in rim for x in ([subs] if isinstance(subs, str) else subs)):
                out.append(q)
        return out

    def ring_edges(self, g):
        """孔组在正对着看的视图里的圆：[(视图, 边号, 圆心)]"""
        out = []
        for v in self.views:
            m = self.maps[v.Name]
            if abs(g["axis"].dot(self.axes[v.Name][2])) < 1 - 1e-6 or not getattr(m, "vx", None):
                continue
            cs = [m.to_view(h["p"]) for h in g["holes"]]
            for i, e in enumerate(m.edges):
                if e.Closed and abs(getattr(e.Curve, "Radius", 0) - g["d"] / 2) < NEAR and any(
                        abs(e.Curve.Center.x - c.x) < NEAR and abs(e.Curve.Center.y - c.y) < NEAR for c in cs):
                    out.append((v, "Edge%d" % i, V(e.Curve.Center.x, e.Curve.Center.y, 0)))
        return out

    # ---- 已经标了的
    def marks(self):
        """[(种类, 视图名, 边号)]：公差框 "geo:项目"、基准 "datum:字母"、粗糙度 "ra" """
        from . import roughness

        out = []
        for o in self.page.Views:
            if "WQGeomTol" in o.PropertiesList:
                t = json.loads(o.WQGeomTol)
                d = t["data"]
                out.append(("datum:" + d[1] if d[0] == "datum" else "geo:" + d[0], t["view"], t["edge"]))
            elif roughness.PROP in o.PropertiesList:
                t = json.loads(getattr(o, roughness.PROP))
                out.append(("ra", t.get("view", ""), t.get("edge", "")))
        return out


def _upper(edges):
    """同一个面的几段里挑一段：上半边的、长的"""
    if not edges:
        return None
    first = edges[0][0]
    es = [e for e in edges if e[0] == first]                 # 只用最先挑中的视图
    top = [e for e in es if e[3].y > -NEAR] or es
    return max(top, key=lambda e: (round(e[2], 3), e[3].y))


SIZES = ("dia", "len", "dseg", "slot")                          # 给尺寸加公差带、偏差的行


def target(sheet, row, marks=None):
    """这一行标在图上哪里。返回 (状态, 东西)：
    "todo"（要标，东西是尺寸列表或 [(视图, 边)]）、"done"（已经标了）、"none"（图上没有这个尺寸、看不到这个面）。"""
    from . import drawcheck, roughness

    do = row["do"]
    marks = sheet.marks() if marks is None else marks
    if do[0] in SIZES:
        dims = sheet.dia_dims(do[1]) if do[0] == "dia" else sheet.len_dims(do[1], do[2]) if do[0] == "len" else \
            sheet.seg_dims(do[2]) if do[0] == "dseg" else sheet.slot_dims(*do[1:])
        bare = [d for d in dims if not drawcheck.has_tolerance(d)]
        return ("todo", bare) if bare else ("done" if dims else "none", dims)
    if do[0] == "thread":
        dims = sheet.thread_dims(do[1])
        return ("todo" if dims else "none"), dims
    if do[0] == "rest":
        return ("done", []) if roughness.rest_of(sheet.page) is not None else ("todo", [])
    if do[0] == "datum":
        if any(k == "datum:" + do[1] for k, _v, _e in marks):
            return "done", []
        e = _upper(sheet.plane_edges(do[2]) if "face" in do[2] else sheet.rim_edges(do[2]))
        if sheet.shaft and e is not None:                      # 轴：直径的数字在上面，基准放下面的轮廓线
            low = [q for q in sheet.rim_edges(do[2]) if q[0] == e[0] and q[3].y < 0]
            e = max(low, key=lambda q: q[2]) if low else e
        if e is None and "d" in do[2]:                         # 没有剖视、孔的轮廓看不见：贴在正对着看的那个圆上
            e = next(iter(sheet.ring_edges({"axis": do[2]["axis"], "d": do[2]["d"], "holes": [do[2]]})), None)
        return ("todo", [e[:2]]) if e else ("none", [])
    if do[0] in ("geo", "ra"):
        todo, seen = [], False
        for p in ([do[2]] if do[0] == "geo" else do[1]):
            es = sheet.edges_of(p)
            key = "geo:" + do[1] if do[0] == "geo" else "ra"
            seen |= bool(es)
            if es and not any(k == key and (v, s) in {(x[0].Name, x[1]) for x in es} for k, v, s in marks):
                todo.append(_upper(es)[:2])
        return ("todo", todo) if todo else ("done" if seen else "none", [])
    rings = sheet.ring_edges(do[1])                            # 位置度
    if not rings:
        return "none", []
    if any(k == "geo:position" and (v, s) in {(r[0].Name, r[1]) for r in rings} for k, v, s in marks):
        return "done", []
    v = rings[0][0]
    r = min((r for r in rings if r[0] == v), key=lambda r: (round(r[2].x, 3), -r[2].y))      # 最左边的一个孔
    return "todo", [r[:2]]


def marked(sheet, part):
    """图上已经标了的基准，对应零件的哪个面、哪根轴线：[A, B, C]，没标的、对不上的是 None"""
    out = [None, None, None]
    ch = autotol.datum_choices(part)
    for k, v, e in sheet.marks():
        if k not in ("datum:A", "datum:B", "datum:C"):
            continue
        i = "ABC".index(k[-1])
        for x in ch["ABC"[i]]:
            es = sheet.plane_edges(x) if "face" in x else sheet.rim_edges(x)
            if any(q[0].Name == v and q[1] == e for q in es):
                out[i] = x
                break
    return out


def _states(sheet, rows, strict=False):
    """每行标在哪；没有公差框用到的基准字母不标（strict：等人定的框不算用到）"""
    marks = sheet.marks()
    used = {q for r in rows if not (strict and r["ask"]) for q in _refs(r)}
    out = []
    for r in rows:
        if r["do"][0] == "datum" and r["do"][1] not in used:
            continue
        r["state"], r["where"] = target(sheet, r, marks)
        out.append(r)
    used = {q for r in out if not (strict and r["ask"]) for q in _refs(r) if r["state"] == "todo"}       # 框都标过了、只剩基准没人用：也不补
    return [r for r in out if r["do"][0] != "datum" or r["state"] != "todo" or r["do"][1] in used]


def _refs(r):
    got = r["do"][3] if r["do"][0] == "geo" else r["do"][2] if r["do"][0] == "pos" else []
    return [k for q in got for k in q.split("-")]             # 公共基准 A-B


def plan(page, a=None, b=None, c=None, values=None, strict=False, seats=()):
    """这张图要标的：(行（带 "state" "where"）, 零件, (A, B, C), 图)；不是零件图返回 None。"""
    src = part_of(page)
    if src is None:
        return None
    part = autotol.read(src.Shape, {**threads_on(page), **threads_of(src)}, _screw)
    sheet = Sheet(page, src)
    if part["kind"] == "shaft":
        from . import shaftread, shafttol

        sheet.shaft = sh = shaftread.read(part)
        if strict:                                            # AI 出的阶梯轴图有自己的取值（assist/shaft_tolerance.py），知道载荷
            return [], part, (None, None, None), sheet
        rows, part["seats"], part["maybe"] = shafttol.propose(part, sh, src, seats, values)
        return _states(sheet, rows), part, (None, None, None), sheet
    was = marked(sheet, part)
    base = autotol.choose(part, *[x or y for x, y in zip((a, b, c), was)])
    mates, assembled = mates_of(src)
    rows = autotol.propose(part, base, mates, assembled, _through, values, strict)
    return _states(sheet, rows, strict), part, base, sheet


def fill(page):
    """不问人，把有依据的都标上（AI 出的图用）。返回 (标了的 ["标在哪 取值：依据"], 要人定的 ["标在哪：为什么"])。"""
    from . import arrange

    got = plan(page, strict=True)
    if got is None:
        return [], []
    rows, _part, _base, sheet = got
    todo = [r for r in rows if r["state"] == "todo"]
    if put(sheet, [r for r in todo if not r["ask"]]):
        arrange.arrange(page)
    return (["{} {}：{}".format(r["what"], r["value"], r["basis"]) for r in todo if not r["ask"] and r["on"] and r["do"][0] != "datum"],
            ["{}：{}".format(r["what"], r["basis"]) for r in todo if r["ask"]])


# ---------------------------------------------------------------- 标上
def check_value(row, text):
    """填的值行不行；不行返回一句话。"""
    from . import fitcmd, fits

    text = text.strip()
    if row["do"][0] in SIZES:
        size = abs(float(row["do"][1]))
        if fitcmd.deviations(text) is None and fits.limits(round(size, 6), text) is None:
            return tr("“{}”不是公差带也不是偏差（如 H7、±0.1、+0.02/0）", "\"{}\" is neither a tolerance class nor limits (e.g. H7, ±0.1, +0.02/0)").format(text)
    elif row["do"][0] == "thread":
        if not re.match(r"^\d[GH]$", text):
            return tr("“{}”不是内螺纹公差带（如 6H）", "\"{}\" is not an internal thread class (e.g. 6H)").format(text)
    elif row["do"][0] != "datum":
        try:
            if float(text) <= 0:
                raise ValueError
        except ValueError:
            return tr("“{}”要填大于 0 的数", "\"{}\" must be a number above 0").format(text)
    return ""


def _exact_dims(sheet, g):
    """有位置度的孔，从基准面到孔心、孔和孔之间的定位尺寸是理论正确尺寸（GB/T 1182）：加方框。"""
    from . import arrange, holepos

    for v, _s, _c in sheet.ring_edges(g):
        k = arrange._k(v)
        ps = [h["p"] for h in g["holes"]]
        ring = holepos._circle(ps) if len(ps) != 4 else None                             # 四孔的按行列标，中心不用
        cs = [sheet.maps[v.Name].to_view(p) for p in ps + ([ring[0]] if ring else [])]      # 分布圆的圆心也是
        for d in sheet.dims:
            if d.References2D[0][0] != v or d.Type not in ("DistanceX", "DistanceY") or "⌀" in d.FormatSpec:
                continue
            i = 0 if d.Type == "DistanceX" else 1
            ps = arrange._dim_points(d)
            if len(ps) == 2 and any(abs(p[0] / k - c.x) < NEAR and abs(p[1] / k - c.y) < NEAR for p in ps for c in cs) and abs(ps[0][i] - ps[1][i]) > NEAR:
                d.TheoreticalExact = True


def _thread_class(src, d, val):
    """模型里孔特征的螺纹公差带跟着改：下次再标孔，写的还是这个"""
    t = src.getLinkedObject(True) if hasattr(src, "getLinkedObject") else src
    for f in getattr(t, "Group", []):
        if f.TypeId == "PartDesign::Hole" and abs(float(f.Diameter) - d) < 1e-6 and getattr(f, "Threaded", False) \
                and val in (f.getEnumerationsOfProperty("ThreadClass") or []):
            f.ThreadClass = val


def put(sheet, rows):
    """把勾上的行标到图上（不排开）。返回标了几处。"""
    from . import fitcmd, gdt, roughness

    n = 0
    for r in rows:
        if not r["on"] or r["state"] != "todo":
            continue
        do, val = r["do"], r["value"].strip()
        if do[0] in SIZES:
            for d in r["where"]:
                fitcmd.apply(d, val)
                n += 1
        elif do[0] == "thread":
            size = do[1]["thread"].split("-")[0]
            for d in r["where"]:
                d.FormatSpec = re.sub(re.escape(size) + r"(-\d[A-Za-z])?(?![\d.])", size + "-" + val, d.FormatSpec, count=1)
                n += 1
            _thread_class(sheet.src, do[1]["d"], val)
        elif do[0] == "rest":
            roughness.add_rest(sheet.page, val)
            n += 1
        else:
            for v, sub in r["where"]:
                if do[0] == "datum":
                    gdt.add_datum(v, sub, do[1])
                elif do[0] == "geo":
                    gdt.add_tolerance(v, sub, do[1], val, datums=do[3])
                elif do[0] == "pos":
                    gdt.add_tolerance(v, sub, "position", val, True, datums=do[2])
                    _exact_dims(sheet, do[1])
                else:
                    roughness.add(v, sub, val)
                n += 1
    return n


def run(sheet, rows):
    """标上、排开，一次撤销全退。返回 (标了几处, 没排开的)。"""
    from . import arrange

    doc = sheet.page.Document
    doc.openTransaction(tr("自动标公差", "Auto Tolerance"))
    try:
        n = put(sheet, rows)
        bad = arrange.arrange(sheet.page) if n else []
    except Exception:
        doc.abortTransaction()
        raise
    doc.commitTransaction()
    return n, bad


# ---------------------------------------------------------------- 对话框
def _wide(part, x):
    if "d" in x:
        return tr("Ø{:g} {}的轴线", "Axis of Ø{:g} {}").format(x["d"], tr("孔", "bore") if x["hole"] else tr("外圆", "outside"))
    n = x["n"]
    k = max(range(3), key=lambda i: abs(n[i]))
    name = "+-"[n[k] < 0] + "XYZ"[k] if abs(n[k]) > 0.999 else tr("斜", "oblique")
    return tr("{} 面，位置 {:g}，{:.0f} mm²", "{} face at {:g}, {:.0f} mm²").format(name, round(x["h"] * (1 if n[k] > 0 else -1), 3) + 0.0, x["area"])


class AutoTolDialog:
    WHAT, VALUE, BASIS = 0, 1, 2

    def __init__(self, page):
        import FreeCADGui as Gui

        try:
            from PySide import QtCore, QtGui, QtWidgets
        except ImportError:
            from PySide import QtCore, QtGui
            QtWidgets = QtGui
        self.q = QtCore, QtGui, QtWidgets
        self.page = page
        self.values = None
        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_AutoToleranceDialog")
        d.setWindowTitle(tr("自动标公差", "Auto Tolerance"))
        lay = QtWidgets.QVBoxLayout(d)
        self.head = QtWidgets.QLabel()
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        form = QtWidgets.QFormLayout()
        lay.addLayout(form)
        self.rows, self.part, self.base, self.sheet = plan(page)
        choices = autotol.datum_choices(self.part) if self.part["kind"] != "shaft" else {"A": [], "B": [], "C": []}
        self.pick, self.seats = {}, {}
        if self.part.get("maybe"):                            # 轴：没打开装配，哪几段是轴承位由人勾
            from . import shafttol

            box = QtWidgets.QHBoxLayout()
            for i in self.part["maybe"]:
                cb = self.seats[i] = QtWidgets.QCheckBox(shafttol._name(self.sheet.shaft, self.sheet.shaft["segs"][i]))
                cb.setObjectName("seat%d" % i)
                cb.toggled.connect(self._reseat)
                box.addWidget(cb)
            box.addStretch(1)
            form.addRow(tr("是轴承位的勾上", "Tick the bearing seats"), box)
        for k in "ABC":
            if not choices[k] or (k != "A" and self.base["ABC".index(k)] is None):
                continue
            cb = QtWidgets.QComboBox()
            cb.setObjectName("datum" + k)
            self.pick[k] = (cb, choices[k][:20])
            for x in choices[k][:20]:
                cb.addItem(_wide(self.part, x))
            form.addRow(tr("基准 {}", "Datum {}").format(k), cb)
        self._show_base()
        for cb, _xs in self.pick.values():
            cb.activated.connect(self._rebase)
        self.table = t = QtWidgets.QTableWidget(0, 3)
        t.setObjectName("rows")
        t.setHorizontalHeaderLabels([tr("标在哪", "Where"), tr("取值", "Value"), tr("依据", "Basis")])
        t.verticalHeader().hide()
        t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        t.setWordWrap(True)
        lay.addWidget(t, 1)
        self.foot = QtWidgets.QLabel()
        self.foot.setWordWrap(True)
        lay.addWidget(self.foot)
        self.keep = QtWidgets.QCheckBox(tr("把改过的“设计取值”存成公司缺省，以后都按新的来", "Save changed design choices as the company defaults"))
        self.keep.setObjectName("keep")
        lay.addWidget(self.keep)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self.ok = bb.button(QtWidgets.QDialogButtonBox.Ok)
        self.ok.setText(tr("全部标上", "Place All"))
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        bb.accepted.connect(self._accept)
        bb.rejected.connect(d.reject)
        lay.addWidget(bb)
        self._fill()
        t.itemChanged.connect(self._changed)
        d.resize(760, 640)

    def _show_base(self):
        for k, (cb, xs) in self.pick.items():
            x = self.base["ABC".index(k)]
            i = next((i for i, q in enumerate(xs) if q is x), None)
            if i is None and x is not None:
                i = next((i for i, q in enumerate(xs) if q.get("face") == x.get("face") and q.get("d") == x.get("d") and q.get("hole") == x.get("hole")), 0)
            cb.setCurrentIndex(i or 0)

    def _reseat(self, *_a):
        """勾了哪几段是轴承位：重新算一遍"""
        self.rows, self.part, self.base, self.sheet = plan(self.page, seats=[i for i, cb in self.seats.items() if cb.isChecked()])
        self._fill()

    def _rebase(self, *_a):
        """换基准：重新算一遍；B、C 和新的 A 不垂直的自动换"""
        want = [self.pick[k][1][self.pick[k][0].currentIndex()] if k in self.pick else None for k in "ABC"]
        part = self.part
        base = autotol.choose(part, *want)
        mates, assembled = mates_of(self.sheet.src)
        self.rows = _states(self.sheet, autotol.propose(part, base, mates, assembled, _through))
        self.base = base
        self._show_base()
        self._fill()

    def _fill(self):
        QtCore, QtGui, QtWidgets = self.q
        t = self.table
        t.blockSignals(True)
        self.shown = [r for r in self.rows if r["state"] == "todo"]
        self.shown.sort(key=lambda r: not r["ask"])            # “请您定”的放最上面
        t.setRowCount(len(self.shown))
        for i, r in enumerate(self.shown):
            a, b, c = [QtWidgets.QTableWidgetItem(x) for x in ((tr("请您定：", "Your call: ") if r["ask"] else "") + r["what"], r["value"], r["basis"])]
            a.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsUserCheckable)
            a.setCheckState(QtCore.Qt.Checked if r["on"] else QtCore.Qt.Unchecked)
            if r["do"][0] == "datum":
                b.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
            c.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
            if r["ask"] or r["note"]:
                for x in (a, b, c):
                    x.setBackground(QtGui.QColor("#fff0c8" if r["ask"] else "#fbf8ea"))
                    x.setForeground(QtGui.QColor("#000000"))
            for k, x in enumerate((a, b, c)):
                t.setItem(i, k, x)
        t.setColumnWidth(0, 250)
        t.setColumnWidth(1, 90)
        t.horizontalHeader().setStretchLastSection(True)
        t.resizeRowsToContents()
        t.blockSignals(False)
        ask = sum(r["ask"] for r in self.shown)
        if not self.shown:
            self.head.setText(tr("该标的都标过了。", "Everything is already marked."))
        else:
            self.head.setText(tr("共 {} 项。取值可以直接改，不要的去掉勾。", "{} items. Edit any value, untick what you do not want.").format(len(self.shown))
                              + (tr("有 {} 项没有依据，软件不猜，请您填；不填就不标。", " {} have no basis and are left to you; blank ones are not placed.").format(ask) if ask else ""))
        lost = [r["what"] for r in self.rows if r["state"] == "none" and r["do"][0] != "len"]
        self.foot.setText(tr("图上没有、标不了的：{}。先点“模型项目”“孔标注”，或者加一个看得到它的视图。",
                             "Not on the sheet: {}. Add them with Model Items or Hole Callout, or add a view that shows them.").format("、".join(lost)) if lost else "")
        self.foot.setVisible(bool(lost))
        self.ok.setEnabled(bool(self.shown))

    def _changed(self, item):
        """填了值就勾上，清空就去掉勾"""
        QtCore = self.q[0]
        if item.column() != self.VALUE:
            return
        self.table.blockSignals(True)
        self.table.item(item.row(), self.WHAT).setCheckState(QtCore.Qt.Checked if item.text().strip() else QtCore.Qt.Unchecked)
        self.table.blockSignals(False)

    def read(self):
        """表里现在的样子写回各行。有填得不对的返回 (行号, 说明)。"""
        QtCore = self.q[0]
        for i, r in enumerate(self.shown):
            r["on"] = self.table.item(i, self.WHAT).checkState() == QtCore.Qt.Checked
            new = self.table.item(i, self.VALUE).text().strip()
            r["edited"], r["value"] = new != r["value"] or r.get("edited", False), new
            if r["on"]:
                why = check_value(r, new) if new else tr("没有填取值", "no value given")
                if why:
                    return i, why
        return None

    def _accept(self):
        QtWidgets = self.q[2]
        bad = self.read()
        if bad:
            i, why = bad
            self.table.setCurrentCell(i, self.VALUE)
            QtWidgets.QMessageBox.warning(self.dlg, self.dlg.windowTitle(), "{}：{}".format(self.shown[i]["what"], why))
            return
        if self.keep.isChecked():
            autotol.save_defaults(dict(autotol.defaults(), **company(self.rows)))
        self.dlg.accept()


def company(rows):
    """改过的行里，哪些对应公司缺省表的哪一项"""
    out = {}
    for r in rows:
        if not r.get("edited") or not r["on"] or r["ask"]:
            continue
        if r["default"]:
            out[r["default"]] = r["value"]
    return out


class AutoToleranceCommand:
    def GetResources(self):
        return {"MenuText": tr("自动标公差", "Auto Tolerance"),
                "ToolTip": tr("按每个尺寸、每个面起什么作用列出公差、基准、几何公差、粗糙度和依据，改完一次标上（盘类、板类、轴类零件图）",
                              "List tolerances, datums, geometric tolerances and roughness with the reason for each; edit, then place them all at once"),
                "Pixmap": "TechDraw_HoleShaftFit"}

    def IsActive(self):
        from . import drawing

        return drawing.active_page() is not None

    def Activated(self):
        from . import drawing

        page = drawing.active_page()
        if page is None:
            return None
        if part_of(page) is None:
            import FreeCADGui as Gui

            from PySide import QtWidgets

            QtWidgets.QMessageBox.information(Gui.getMainWindow(), tr("自动标公差", "Auto Tolerance"),
                                              tr("这张图上没有零件视图。先放零件的视图和尺寸；装配图不标零件公差。",
                                                 "No part view on this sheet. Place views and dimensions of a part first; assembly drawings carry no part tolerances."))
            return None
        return ask(page)


def ask(page, after=None):
    """开对话框；点“全部标上”就标。after：标完（或取消）以后接着做的事。"""
    d = AutoTolDialog(page)

    def done(result):
        if result:
            n, bad = run(d.sheet, d.rows)
            if bad:
                doc = page.Document
                FreeCAD.Console.PrintWarning(tr("自动标公差：标了 {} 处，{} 处没有空位，要手工拖一下：{}\n", "Auto Tolerance: {} placed, no free place for {}: {}\n")
                                             .format(n, len(bad), ", ".join(doc.getObject(x).Label for x in bad)))
            else:
                FreeCAD.Console.PrintMessage(tr("自动标公差：标了 {} 处，都排开了\n", "Auto Tolerance: {} placed, no text overlaps\n").format(n))
        if after is not None:
            after()

    d.dlg.finished.connect(done)
    d.dlg.open()
    return d
