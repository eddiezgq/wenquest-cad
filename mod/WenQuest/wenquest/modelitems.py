"""模型项目（细则-对标SW-2 第 2 步，对标表 6.3；SolidWorks 的 Model Items）。

把零件的**驱动尺寸**放到工程图各视图上，每个尺寸只放一次：
- 草图里的距离 / 水平距离 / 竖直距离 / 半径 / 直径约束（只取驱动的）；
- 拉伸凸台、拉伸切除的深度（Length）；
- 旋转凸台 / 旋转切除（细则-对标SW-27 第 1 项）：不照搬草图里的半径，按国标轴类习惯给——每段圆柱标**直径** ⌀，
  长度按台肩排成链、最长一段空着不标（GB/T 4458.4 不注成封闭尺寸链），外面再标总长。
- 数值为 0 的约束（只起定位作用）不标。
放在哪个视图：草图尺寸放在“看向草图平面”的视图上（视图方向与草图法向平行）；拉伸深度放在“侧面看”的视图上
（视图方向与拉伸方向垂直），优先主视图。视图里找不到对应的顶点 / 圆就不放，列在返回的报告里——不猜。

从草图原点、坐标轴量起的尺寸（细则-对标SW-30 卡点 47）：图上原点那里不一定有顶点。横、竖尺寸只看一个方向的坐标，
就取图上这个坐标相同的顶点（比如轴的左端面正好过原点，就从左端面量）；另一头必须正好是图上的顶点。
一个也没有的不放，弹框写明是哪几个。

视图里的顶点坐标是“缩放过、以视图中心为原点”的；projectPoint 给的是未缩放、未平移的投影坐标。
两者之间只差一个比例和平移：用整个零件的顶点投影包围盒对上视图顶点的包围盒求出来。
"""

import math

import FreeCAD

V = FreeCAD.Vector
TOL = 1e-4  # 视图坐标里认作同一点的距离（mm，已乘比例前后都够小）
LINE_OFF = 1.0  # 数字中心到尺寸线 ÷ 字高（量导出的 PDF 得）
DIA_PITCH = 16.0  # 直径尺寸沿轴向靠得比这近（图纸 mm）就错开一层
GAP = 8.0  # 尺寸线离视图轮廓的距离（mm，图纸上）


class Item:
    def __init__(self, kind, p1, p2=None, value=None, normal=None, source="", radius=None):
        self.kind = kind  # "dx" "dy" "d" "len" "r" "dia"
        self.p1, self.p2 = p1, p2
        self.value = value
        self.normal = normal  # 草图法向（草图尺寸）或拉伸方向（深度）
        self.source = source
        self.radius = radius
        self.round = False
        self.loose = None  # 0 / 1：p1 / p2 是草图原点、坐标轴或垂足，图上不一定有这个顶点

    def __repr__(self):
        return "<{} {} {}>".format(self.kind, self.value, self.source)


def _sketch_point(sk, geo, pos):
    return sk.getGlobalPlacement().multVec(sk.getPoint(geo, pos))


def _geo_ends(sk, geo):
    return _sketch_point(sk, geo, 1), _sketch_point(sk, geo, 2)


def _line(sk, pl, geo):
    """草图里的直线、坐标轴（-1 横轴，-2 竖轴）：(线上一点, 单位方向)；不是直线返回 (None, None)。"""
    if geo in (-1, -2):
        return pl.multVec(V()), pl.Rotation.multVec(V(1, 0, 0) if geo == -1 else V(0, 1, 0))
    if geo < 0 or not sk.Geometry[geo].TypeId.startswith("Part::GeomLine"):
        return None, None
    a, b = _geo_ends(sk, geo)
    return a, (b - a).normalize()


def sketch_items(sk):
    out = []
    pl = sk.getGlobalPlacement()
    normal = pl.Rotation.multVec(V(0, 0, 1))
    xdir = pl.Rotation.multVec(V(1, 0, 0))
    ydir = pl.Rotation.multVec(V(0, 1, 0))
    for i, c in enumerate(sk.Constraints):
        if not c.Driving or c.Type not in ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter"):
            continue
        src = "{}.{}".format(sk.Label, c.Name or "Constraint{}".format(i + 1))
        try:
            if c.Type in ("Radius", "Diameter"):
                g = sk.Geometry[c.First]
                center = pl.multVec(g.Center)
                out.append(Item("r" if c.Type == "Radius" else "dia", center, value=c.Value, normal=normal,
                                source=src, radius=g.Radius))
                continue
            if c.Second in (-2000, None) or c.Second < -2000:  # 只有一个几何：线段长度，或一点到草图原点
                if c.FirstPos == 0:
                    a, b = _geo_ends(sk, c.First)
                else:
                    a, b = pl.multVec(V()), _sketch_point(sk, c.First, c.FirstPos)
            elif c.SecondPos == 0:                              # 点到线（或到坐标轴）的垂直距离
                if c.Type != "Distance" or not c.FirstPos:
                    continue
                a, b = _sketch_point(sk, c.First, c.FirstPos), None
                p, d = _line(sk, pl, c.Second)
                if p is None:
                    continue
                b = p + d * (a - p).dot(d)
            else:
                a = _sketch_point(sk, c.First, c.FirstPos) if c.FirstPos else _geo_ends(sk, c.First)[0]
                b = _sketch_point(sk, c.Second, c.SecondPos)
            kind = {"Distance": "d", "DistanceX": "dx", "DistanceY": "dy"}[c.Type]
            it = Item(kind, a, b, value=abs(c.Value), normal=normal, source=src)
            it.axis = {"dx": xdir, "dy": ydir}.get(kind)
            if c.Type != "Distance" or c.SecondPos == 0:                    # 哪一头是原点、坐标轴、垂足：图上不一定有顶点
                it.loose = 0 if c.First in (-1, -2) else 0 if c.FirstPos and c.Second <= -2000 else 1 if c.SecondPos == 0 and c.Second > -2000 else None
            elif -1 in (c.First, c.Second):
                it.loose = 0 if c.First == -1 else 1
            out.append(it)
        except Exception:
            continue
    return out


def feature_items(body):
    """拉伸类特征的深度。"""
    out = []
    for f in body.Group:
        if f.TypeId not in ("PartDesign::Pad", "PartDesign::Pocket"):
            continue
        if getattr(f, "Type", "Length") not in ("Length", 0) or getattr(f, "Midplane", False):
            continue
        prof = f.Profile[0] if isinstance(f.Profile, tuple) else f.Profile
        if prof is None or not hasattr(prof, "getGlobalPlacement"):
            continue
        pl = prof.getGlobalPlacement()
        n = pl.Rotation.multVec(V(0, 0, 1))
        if getattr(f, "Reversed", False):
            n = -n
        if f.TypeId == "PartDesign::Pocket":
            n = -n
        try:
            a = prof.Shape.Vertexes[0].Point
        except Exception:
            continue
        L = float(f.Length)
        it = Item("len", a, a + n * L, value=L, normal=n, source="{}.Length".format(f.Label))
        it.round = all("Circle" in e.Curve.TypeId for e in prof.Shape.Edges)   # 圆没有角点：两头平面上随便哪个点都能量
        out.append(it)
    return out


def circle_patterns(body):
    """圆周阵列的孔：[(Item "pcd", 草图名)]。中心从阵列轴（草图法向轴、原点轴）来，直径 = 2 × 草图里那个点（圆心）到轴的距离。"""
    out = []
    for f in body.Group:
        if f.TypeId != "PartDesign::PolarPattern" or not f.Originals or not f.Axis or f.Axis[0] is None:
            continue
        sk = _profile(f.Originals[0]) if f.Originals[0].TypeId in ("PartDesign::Hole", "PartDesign::Pocket", "PartDesign::Pad") else None
        ref, sub = f.Axis[0], (list(f.Axis[1]) or [""])[0]
        if sk is None or sk.TypeId != "Sketcher::SketchObject":
            continue
        if ref.TypeId == "Sketcher::SketchObject" and sub in ("N_Axis", ""):
            d = V(0, 0, 1)
        elif ref.TypeId == "App::Line":                 # 原点的 Z 轴等：沿自己的 X 方向（FreeCAD 1.1 沿 Z，按名字认）
            d = None
        else:
            continue
        pl = ref.getGlobalPlacement()
        base = pl.multVec(V())
        axis = pl.Rotation.multVec(d) if d else V(*[1.0 if q in ref.Name[:2] else 0.0 for q in "XYZ"])
        if axis.Length < 0.5:
            continue
        spl = sk.getGlobalPlacement()
        pts = [spl.multVec(V(g.X, g.Y, 0)) if g.TypeId == "Part::GeomPoint" else spl.multVec(g.Center)
               for i, g in enumerate(sk.Geometry) if g.TypeId in ("Part::GeomPoint", "Part::GeomCircle") and not sk.getConstruction(i)]
        if len(pts) != 1:
            continue
        w = pts[0] - base
        c = base + axis * w.dot(axis)
        r = (pts[0] - c).Length
        if r < 1e-6:
            continue
        it = Item("pcd", c, value=2 * r, normal=axis, source="{}.⌀{:g}".format(f.Label, round(2 * r, 4)), radius=r)
        n, whole = int(f.Occurrences), abs(float(f.Angle) - 360.0) < 1e-6
        step = float(f.Angle) / (n if whole else max(1, n - 1)) * (-1 if f.Reversed else 1)
        it.centers = [c + FreeCAD.Rotation(axis, step * i).multVec(pts[0] - c) for i in range(n)]
        out.append((it, sk.Name))
    return out


def _profile(f):
    prof = f.Profile[0] if isinstance(f.Profile, tuple) else f.Profile
    return prof if prof is not None and hasattr(prof, "getGlobalPlacement") else None


class RevItem:
    """回转体的一个尺寸：kind = "rdia"（一段圆柱的直径）或 "rlen"（两个轴向位置之间的长度）。
    轴向位置 t 从 base 沿 axis 量。"""

    def __init__(self, kind, base, axis, t0, t1, value, source, radius=None, total=False):
        self.kind, self.base, self.axis = kind, base, axis
        self.t0, self.t1, self.value, self.source = t0, t1, value, source
        self.radius, self.total = radius, total

    def at(self, t):
        return self.base + self.axis * t

    def __repr__(self):
        return "<{} {} {}>".format(self.kind, self.value, self.source)


REV_TYPES = ("PartDesign::Revolution", "PartDesign::Groove")
CONE_MIN = 3.0  # 锥面轴向长过这个数才在两头分段（短的当倒角，不进长度链）


def revolve_items(body):
    """旋转特征：每段圆柱的直径、台肩之间的长度链、总长。"""
    out = []
    bpl = body.getGlobalPlacement()
    for f in body.Group:
        if f.TypeId not in REV_TYPES or _profile(f) is None:
            continue
        base, axis = bpl.multVec(V(f.Base)), bpl.Rotation.multVec(V(f.Axis))
        if axis.Length < 1e-9:
            continue
        axis.normalize()
        prof = _profile(f)
        pl = prof.getGlobalPlacement().multiply(prof.Placement.inverse())  # 草图形体已含自己的位置
        cyl, cuts, ts = [], set(), []

        def tr_(p):
            d = pl.multVec(p) - base
            t = d.dot(axis)
            return t, (d - axis * t).Length

        for e in prof.Shape.Edges:
            (ta, ra), (tb, rb) = tr_(e.Vertexes[0].Point), tr_(e.Vertexes[-1].Point)
            ts += [ta, tb]
            if e.Curve.TypeId != "Part::GeomLine":
                continue
            if abs(ra - rb) < 1e-6 and abs(ta - tb) > 1e-6:
                if ra > 1e-6:
                    cyl.append((min(ta, tb), max(ta, tb), ra))
            elif abs(ta - tb) < 1e-6 or abs(ta - tb) > CONE_MIN:
                cuts.update((round(ta, 6), round(tb, 6)))
        if not ts:
            continue
        for t0, t1, rad in sorted(cyl):
            out.append(RevItem("rdia", base, axis, t0, t1, 2 * rad, "{}.⌀{:g}".format(f.Label, round(2 * rad, 4)), rad))
        cuts.update((round(min(ts), 6), round(max(ts), 6)))
        cuts = sorted(cuts)
        segs = list(zip(cuts, cuts[1:]))
        if len(segs) > 1:
            skip = max(segs, key=lambda s_: s_[1] - s_[0])  # 最长一段空着：不注成封闭尺寸链
            for a, b in segs:
                if (a, b) != skip:
                    out.append(RevItem("rlen", base, axis, a, b, b - a, "{}.L{:g}".format(f.Label, round(b - a, 4))))
        out.append(RevItem("rlen", base, axis, cuts[0], cuts[-1], cuts[-1] - cuts[0],
                           "{}.L{:g}".format(f.Label, round(cuts[-1] - cuts[0], 4)), total=True))
    return out


def part_items(body):
    items = []
    revolved = {_profile(f).Name for f in body.Group if f.TypeId in REV_TYPES and _profile(f) is not None}
    rings = circle_patterns(body)
    for o in body.Group:
        if o.TypeId == "Sketcher::SketchObject":
            found = sketch_items(o)
            for it, name in rings:                      # 分布圆直径代替“到圆心多远”
                if name == o.Name:
                    found = [i for i in found if not (i.kind in ("d", "dx", "dy") and i.loose is not None and abs(i.value - it.radius) < 1e-6)]
            if o.Name in revolved:  # 轮廓里的长度、半径由 revolve_items 按直径和段长给；圆弧半径照旧
                found = [i for i in found if i.kind in ("r", "dia")]
            items += found
    items += [it for it, _name in rings] + feature_items(body)
    items = [i for i in items if i.value is None or abs(i.value) > 1e-6]
    return items + revolve_items(body)


class ViewMap:
    """3D 点 → 某个视图里的顶点 / 圆。"""

    def __init__(self, view, shape):
        self.view = view
        # 视图里的顶点坐标以零件包围盒中心的投影为原点，单位是零件的 mm（没乘视图比例）；
        # 尺寸的放置位置是图纸上的 mm，要乘视图比例 self.k
        try:  # 曲面零件的 BoundBox 会多留一点余量，中心偏一点：用紧包围盒
            bb = shape.optimalBoundingBox()
        except Exception:
            bb = shape.BoundBox
        self.turn = math.radians(float(getattr(view, "Rotation", 0.0)))
        from . import drawviews

        c = self._proj(drawviews.view_origin(view, bb.Center))
        self.s = 1.0
        self.k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
        self.cx, self.cy = -c.x, -c.y
        # 消隐线计算在后台线程里做：等视图的顶点算出来、两次读到的一样（最多约 3 秒）
        last = None
        for _ in range(30):
            self._read()
            sig = [(round(p.x, 6), round(p.y, 6)) for p in self.vx]
            if self.vx and sig == last:
                break
            last = sig
            _wait(0.1)
        if self.vx:
            xs = [p.x for p in self.vx]
            ys = [p.y for p in self.vx]
            self.bbox = (min(xs), min(ys), max(xs), max(ys))
            self._fit_offset(shape)

    def _proj(self, p):
        """投影坐标；视图转过角度的（剖视图常见），图上的坐标是转过以后的"""
        q = self.view.projectPoint(p)
        if not self.turn:
            return q
        c, s = math.cos(self.turn), math.sin(self.turn)
        return V(q.x * c - q.y * s, q.x * s + q.y * c, 0)

    def _fit_offset(self, shape):
        """TechDraw 把几何移到自己算的中心，和包围盒中心差一点点（曲面零件）。用零件顶点的投影去对视图顶点，
        取对上最多的那个平移，替换按包围盒算的平移。"""
        proj = [self._proj(v.Point) for v in shape.Vertexes][:200]
        if not proj:
            return
        tol = 1e-4
        best, best_n = None, 0
        section = self.view.isDerivedFrom("TechDraw::DrawViewSection")
        for vv in self.vx:
            tx, ty = vv.x - proj[0].x, vv.y - proj[0].y
            if section and abs(tx - self.cx) + abs(ty - self.cy) > 0.05:
                continue                                # 剖视图切掉了一半的点，离得远的平移也能凑上不少：只信包围盒附近的
            n = 0
            for q in proj:
                x, y = q.x + tx, q.y + ty
                if any(abs(p.x - x) < tol and abs(p.y - y) < tol for p in self.vx):
                    n += 1
            off = abs(tx - self.cx) + abs(ty - self.cy)
            if n > best_n or (n == best_n and best is not None and off < abs(best[0] - self.cx) + abs(best[1] - self.cy) - 1e-6):
                best, best_n = (tx, ty), n              # 一样多的取离包围盒近的：光轴的顶点全在接缝那一侧，偏一个直径也对得上
        if best is not None and best_n >= max(2, len(proj) // 2):
            self.cx, self.cy = best
        elif section:
            # 剖视图里圆的接缝点大多切掉了，对不上：横、竖各看两头——总宽一样、只差一点点平移的，按两头对齐
            for a in "xy":
                c = "c" + a
                have, want = [getattr(p, a) for p in self.vx], [getattr(q, a) + getattr(self, c) for q in proj]
                d0, d1 = min(have) - min(want), max(have) - max(want)
                if abs(d0 - d1) < 1e-5 and abs(d0) < 0.05:
                    setattr(self, c, getattr(self, c) + d0)
        self.ok = bool(self.vx)

    def _read(self):
        self.vx, self.edges = [], []
        i = 0
        while True:
            try:
                self.vx.append(self.view.getVertexByIndex(i).Point)
            except Exception:
                break
            i += 1
        i = 0
        while True:
            try:
                self.edges.append(self.view.getEdgeByIndex(i))
            except Exception:
                break
            i += 1

    def to_view(self, p):
        q = self._proj(p)
        return V(self.s * q.x + self.cx, self.s * q.y + self.cy, 0)

    def vertex(self, p):
        q = self.to_view(p)
        tol = max(TOL, 1e-3 * self.s)
        for i, v in enumerate(self.vx):
            if (v - q).Length < tol:
                return i, v
        return None, None

    def level(self, p, axis):
        """没有正好落在 p 上的顶点时：横向（axis = "x"）或竖向坐标相同的顶点里，取最靠下（竖尺寸取最靠右）的一个。"""
        q = self.to_view(p)
        tol = max(TOL, 1e-3 * self.s)
        hit = [(v.y if axis == "x" else -v.x, i) for i, v in enumerate(self.vx) if abs(getattr(v, axis) - getattr(q, axis)) < tol]
        if not hit:
            return None, None
        i = min(hit)[1]
        return i, self.vx[i]

    def _axis_frame(self, it):
        """回转体的轴在视图里的（原点, 单位方向, 横放?）；斜着或正对着看返回 None。"""
        a, b = self.to_view(it.base), self.to_view(it.base + it.axis * 100)
        d = b - a
        if abs(d.Length - 100 * self.s) > 1e-3:
            return None
        d.normalize()
        if min(abs(d.x), abs(d.y)) > 1e-6:
            return None
        return a, d, abs(d.x) > 0.5

    def rev_edges(self, it):
        """这段圆柱在侧视图里的上、下两条轮廓线的号；被别的特征切掉一截的，取落在这一段里的那一条。"""
        fr = self._axis_frame(it)
        if fr is None:
            return None
        o, d, _h = fr
        n = V(-d.y, d.x, 0)
        found = {}
        for i, e in enumerate(self.edges):
            if e.Curve.TypeId != "Part::GeomLine":
                continue
            p, q = [V(v.Point.x, v.Point.y, 0) - o for v in (e.Vertexes[0], e.Vertexes[-1])]
            if abs(p.dot(n) - q.dot(n)) > 1e-4 or abs(abs(p.dot(n)) - it.radius) > 1e-3:
                continue
            t0, t1 = sorted((p.dot(d), q.dot(d)))
            if t0 < it.t0 - 1e-3 or t1 > it.t1 + 1e-3:
                continue
            side = 1 if p.dot(n) > 0 else -1
            if side not in found or t1 - t0 > found[side][1]:
                found[side] = (i, t1 - t0)
        return (found[1][0], found[-1][0]) if len(found) == 2 else None

    def rev_vertex(self, it, t):
        """轴向位置 t 处、图上最靠下（轴竖放时最靠右）的顶点：长度尺寸从这里引出。"""
        fr = self._axis_frame(it)
        if fr is None:
            return None
        o, d, horiz = fr
        hit = [(v.y if horiz else -v.x, i) for i, v in enumerate(self.vx)
               if abs((V(v.x, v.y, 0) - o).dot(d) - t) < 1e-3]
        return min(hit)[1] if hit else None

    def circle(self, center, radius):
        q = self.to_view(center)
        tol = max(TOL, 1e-3 * self.s)
        for i, e in enumerate(self.edges):
            c = e.Curve
            if c.__class__.__name__ in ("Circle", "ArcOfCircle") and abs(c.Radius - radius * self.s) < tol \
                    and (V(c.Center.x, c.Center.y, 0) - q).Length < tol:
                return i
        return None


def _wait(sec):
    import time

    try:
        from PySide import QtCore

        app = QtCore.QCoreApplication.instance()
    except Exception:
        app = None
    from . import drawviews

    end = time.monotonic() + sec
    while time.monotonic() < end:
        if app is not None:
            drawviews.settle()                      # 工程图的后台线程先收尾，再处理别的事件：两样撞上会崩（细则-对标SW-35）
            app.processEvents()
        time.sleep(0.01)


def _parallel(a, b):
    return abs(abs(a.normalize().dot(b.normalize())) - 1) < 1e-6


def _perpendicular(a, b):
    return abs(a.normalize().dot(b.normalize())) < 1e-6


def _views(page):
    out = []
    for v in page.Views:
        if v.TypeId == "TechDraw::DrawProjGroup":
            out += list(v.Views)
        elif v.isDerivedFrom("TechDraw::DrawViewPart") and getattr(v, "Source", None):
            out.append(v)
    order = {"Front": 0, "Top": 1, "Left": 2, "Right": 3}
    return sorted(out, key=lambda v: order.get(getattr(v, "Type", ""), 9))


def candidate_views(item, views):
    """先放的视图在前。"""
    if item.kind in ("rdia", "rlen"):
        side = [v for v in views if _perpendicular(V(v.Direction), V(item.axis))]
        return side + ([v for v in views if _parallel(V(v.Direction), V(item.axis))] if item.kind == "rdia" else [])
    if item.kind == "pcd":
        return [v for v in views if _parallel(v.Direction, item.normal) and not v.isDerivedFrom("TechDraw::DrawViewSection")]
    if item.kind == "len":
        return [v for v in views if _perpendicular(v.Direction, item.normal)]
    first = [v for v in views if _parallel(v.Direction, item.normal)]
    rest = [v for v in views if v not in first]
    if item.kind in ("r", "dia"):
        return first
    seg = item.p2 - item.p1
    return first + [v for v in rest if seg.Length > 1e-9 and _perpendicular(v.Direction, seg)]


def _on_section(it, views, axes):
    """盘、套类零件的直径标在非圆的剖视图上，不在圆视图里交叉（同轴的圆多了看不清）：换成回转体的写法。"""
    if it.kind != "dia" or it.radius is None:
        return None
    ax = next((a for a in axes if a.outer and a.same(it.p1, V(it.normal))), None)
    if ax is None or len(ax.radii()) < 2:
        return None
    side = [v for v in views if v.isDerivedFrom("TechDraw::DrawViewSection") and _perpendicular(V(v.Direction), V(it.normal))]
    return (RevItem("rdia", V(ax.p), V(ax.d), ax.t0, ax.t1, it.value, it.source, it.radius), side) if side else None


def _pitch_circles(views, items):
    """圆周阵列的分布圆和过圆心的短中心线。先画线、后标尺寸：后面加线，前面的边号不变。返回 {项目: 视图}。"""
    from . import axislines, cosmetic, partdraw

    todo = {}
    for it in items:
        v = next(iter(candidate_views(it, views)), None)
        if v is not None and it.source not in list(getattr(v, partdraw.PCD_TAGS, [])):
            todo.setdefault(v.Name, (v, []))[1].append(it)
    for v, its in todo.values():
        had = [t for t in (axislines.TAGS, cosmetic.TAGS) if list(getattr(v, t, []))]
        for t in had:                                   # 已有的轴线、螺纹线拿掉，画完分布圆再画回来
            for q in getattr(v, t):
                try:
                    v.removeCosmeticEdge(q)
                except Exception:
                    pass
            setattr(v, t, [])
        partdraw.pitch_circles_of(v, its)
        v.Document.recompute()
        if axislines.TAGS in had:
            axislines.annotate_view(v)
        if cosmetic.TAGS in had:
            cosmetic.annotate_page(_page_of(v))


def _page_of(view):
    from . import drawviews

    return drawviews._page_of(view)


def insert_model_items(page, body=None):
    """放模型尺寸。返回 (放好的尺寸对象列表, 没放上的项目列表)。"""
    doc = page.Document
    views = _views(page)
    if not views:
        return [], []
    if body is None:
        src = views[0].Source[0]
        body = src if src.TypeId == "PartDesign::Body" else None
    if body is None:
        return [], []
    from . import axislines, drawviews

    drawviews.place_sections(page)
    shape = body.Shape
    todo, axes = part_items(body), axislines.axes_of(shape)
    _pitch_circles(views, [it for it in todo if it.kind == "pcd"])
    maps = {v.Name: ViewMap(v, shape) for v in views}
    placed, missed, seen = [], [], set()
    for o in page.Views:  # 已经在图上的尺寸不再放（再点一次“模型项目”不重复）
        if o.TypeId != "TechDraw::DrawViewDimension" or not o.References2D:
            continue
        v0 = o.References2D[0][0]
        subs = []
        for _v, s in o.References2D:
            subs += [s] if isinstance(s, str) else list(s)
        if o.Type in ("Radius", "Diameter") and subs and subs[0].startswith("Edge"):
            seen.add((v0.Name, "E", int(subs[0][4:])))
        elif len(subs) == 2 and all(s.startswith("Edge") for s in subs):  # 回转体直径：两条轮廓线
            seen.add((v0.Name, o.Type, tuple(sorted(subs))))
        elif all(s.startswith("Vertex") for s in subs) and len(subs) == 2:
            seen.add((v0.Name, o.Type, tuple(sorted(subs))))
            seen.add((v0.Name, o.Type, tuple(sorted(int(s[6:]) for s in subs))))
            try:
                seen.add((v0.Name, o.Type, round(float(o.getRawValue()), 6)))
            except Exception:
                pass
    stack = {(v.Name, t): 0 for v in views for t in ("x", "y")}  # 每个视图横、竖各排了几道尺寸（往外排）
    for it in todo:
        done = False
        rev = _on_section(it, views, axes)
        for v in (rev[1] if rev else []) + candidate_views(it, views):
            m = maps[v.Name]
            if not m.ok:
                continue
            if rev and v in rev[1]:
                got = _place_rev(doc, page, v, m, rev[0], seen, stack)
                if got is None:
                    continue
                if got is not True:
                    placed.append(got)
                done = True
                break
            if it.kind in ("rdia", "rlen") and _perpendicular(V(v.Direction), V(it.axis)):
                got = _place_rev(doc, page, v, m, it, seen, stack)
                if got is None:
                    continue
                if got is not True:
                    placed.append(got)
                done = True
                break
            if it.kind in ("r", "dia", "rdia", "pcd"):
                ei = m.circle(it.at(it.t0) if it.kind == "rdia" else it.p1, it.radius)
                if ei is None:
                    continue
                key = (v.Name, "E", ei)
                if key in seen:
                    done = True
                    break
                dim = _dimension(doc, page, v, "Radius" if it.kind == "r" else "Diameter",
                                 [(v, "Edge{}".format(ei))])
                q = m.to_view(it.at(it.t0) if it.kind == "rdia" else it.p1)
                dim.X, dim.Y = m.k * (q.x + it.radius) + GAP * 0.7, m.k * (q.y + it.radius) + GAP * 0.7
            else:
                i1, a = m.vertex(it.p1)
                i2, b = m.vertex(it.p2)
                if it.kind == "len" and it.round and None in (i1, i2):
                    q1, q2 = m.to_view(it.p1), m.to_view(it.p2)
                    flat = "x" if abs(q1.y - q2.y) < 1e-6 else "y" if abs(q1.x - q2.x) < 1e-6 else ""
                    if not flat:
                        continue
                    (i1, a), (i2, b) = m.level(it.p1, flat), m.level(it.p2, flat)
                    if i1 is not None and i2 is not None:
                        a, b = V(a), V(b)
                        setattr(a, "y" if flat == "x" else "x", getattr(b, "y" if flat == "x" else "x"))
                if (i1 is None) != (i2 is None) and it.loose == (0 if i1 is None else 1):
                    q1, q2 = m.to_view(it.p1), m.to_view(it.p2)
                    flat = "x" if it.kind == "dx" or abs(q1.y - q2.y) < 1e-6 else "y" if it.kind == "dy" or abs(q1.x - q2.x) < 1e-6 else ""
                    # “水平 / 竖直距离”是草图里的方向：视图转过来看的，按投影后真正变化的那个方向
                    if it.kind in ("dx", "dy") and getattr(it, "axis", None) is not None:
                        e = m.to_view(it.axis * 100) - m.to_view(V())
                        flat = "x" if abs(e.y) < 1e-6 and abs(e.x) > 1 else "y" if abs(e.x) < 1e-6 and abs(e.y) > 1 else ""
                    if not flat or abs(abs(getattr(q1, flat) - getattr(q2, flat)) - it.value) > 1e-3:
                        continue
                    if i1 is None:
                        i1, a = m.level(it.p1, flat)
                    if i2 is None:
                        i2, b = m.level(it.p2, flat)
                    if i1 is not None and i2 is not None:
                        a, b = V(a), V(b)
                        setattr(a, "y" if flat == "x" else "x", getattr(b, "y" if flat == "x" else "x"))   # 只比这一个方向
                if i1 is None or i2 is None or i1 == i2:
                    continue
                d = b - a
                if it.kind == "dx" or (it.kind in ("d", "len") and abs(d.y) < 1e-6):
                    typ = "DistanceX"
                elif it.kind == "dy" or (it.kind in ("d", "len") and abs(d.x) < 1e-6):
                    typ = "DistanceY"
                else:
                    typ = "Distance"
                key = (v.Name, typ, tuple(sorted((i1, i2))))
                key2 = (v.Name, typ, round(it.value, 6))
                if key in seen or key2 in seen:
                    done = True
                    break
                seen.add(key2)
                dim = _dimension(doc, page, v, typ, [(v, "Vertex{}".format(i1)), (v, "Vertex{}".format(i2))])
                k = stack[(v.Name, "y" if typ == "DistanceY" else "x")]
                stack[(v.Name, "y" if typ == "DistanceY" else "x")] += 1
                x0, y0, x1, y1 = [m.k * c for c in m.bbox]
                mid = (a + b) * (0.5 * m.k)
                if typ == "DistanceX":
                    dim.X, dim.Y = mid.x, y0 - GAP * (1 + k)
                elif typ == "DistanceY":
                    dim.X, dim.Y = x1 + GAP * (1 + k), mid.y
                else:
                    dim.X, dim.Y = mid.x + GAP, mid.y + GAP
            seen.add(key)
            placed.append(dim)
            done = True
            break
        if not done:
            missed.append(it)
    doc.recompute()
    _nudge(placed)
    return placed, missed


def _line_off(dim):
    """数字写在尺寸线上方：数字中心到尺寸线的距离（图纸 mm）。按它挪数字，尺寸线才落在这段圆柱中间。"""
    try:
        return float(dim.ViewObject.Fontsize) * LINE_OFF
    except Exception:
        return 0.0


def _place_rev(doc, page, v, m, it, seen, stack):
    """回转体的直径 / 长度放到侧视图上。返回尺寸对象；True = 图上已有；None = 这个视图里找不到对应的边。"""
    fr = m._axis_frame(it)
    if fr is None:
        return None
    o, d, horiz = fr
    x0, y0, x1, y1 = [m.k * c for c in m.bbox]
    mid = (o + d * ((it.t0 + it.t1) / 2)) * m.k
    if it.kind == "rdia":
        pair = m.rev_edges(it)
        if pair is None:
            return None
        typ, refs = "DistanceY" if horiz else "DistanceX", ["Edge{}".format(i) for i in pair]
    else:
        pair = (m.rev_vertex(it, it.t0), m.rev_vertex(it, it.t1))
        if None in pair:
            return None
        typ, refs = "DistanceX" if horiz else "DistanceY", ["Vertex{}".format(i) for i in pair]
    key = (v.Name, typ, tuple(sorted(refs)))
    if key in seen:
        return True
    seen.add(key)
    dim = _dimension(doc, page, v, typ, [(v, r) for r in refs])
    if it.kind == "rdia":
        dim.FormatSpec = "⌀" + dim.FormatSpec
        used = stack.setdefault((v.Name, "rdia"), [])  # 直径在轮廓上方；离得近的往外错一层
        pos = mid.x if horiz else mid.y
        lev = 0
        while any(lv == lev and abs(p - pos) < DIA_PITCH for p, lv in used):
            lev += 1
        used.append((pos, lev))
        if horiz:
            dim.X, dim.Y = mid.x - _line_off(dim), y1 + GAP * (1 + lev)
        else:
            dim.X, dim.Y = x0 - GAP * (1 + lev), mid.y + _line_off(dim)
    else:
        axk = "x" if horiz else "y"  # 分段在里一排、总长在外一排
        if it.total:
            k = stack[(v.Name, axk)] + (1 if stack.pop((v.Name, "chain"), None) else 0)
            stack[(v.Name, axk)] = k + 1
        else:
            stack[(v.Name, "chain")] = True
            k = stack[(v.Name, axk)]
        if horiz:
            dim.X, dim.Y = mid.x, y0 - GAP * (1 + k)
        else:
            dim.X, dim.Y = x1 + GAP * (1 + k), mid.y
    return dim


def _nudge(dims):
    """FreeCAD 1.1 新建的尺寸，图纸窗口按缺省位置画（压在轮廓线上），属性里的位置是对的；
    位置改一下再改回来，窗口就按属性画（同 drawing._refresh_page 的毛病）。"""
    from . import drawviews

    if not dims:
        return
    doc = dims[0].Document
    names = [d.Name for d in dims]
    for d in dims:
        d.X, d.Y = float(d.X) + 0.001, float(d.Y) + 0.001
    doc.recompute()

    def back():  # 窗口画过一次以后再改回去（同一轮事件里改两次，窗口看不到变化）
        try:
            for n in names:
                d = doc.getObject(n)
                if d is not None:
                    d.X, d.Y = float(d.X) - 0.001, float(d.Y) - 0.001
            doc.recompute()
            drawviews.settle()
        except Exception:  # 文档已经关了
            pass

    try:
        from PySide import QtCore

        QtCore.QTimer.singleShot(200, back)
    except Exception:
        back()


def _dimension(doc, page, view, typ, refs):
    dim = doc.addObject("TechDraw::DrawViewDimension", "Dimension")
    dim.Type = typ
    dim.References2D = refs
    dim.MeasureType = "Projected"
    page.addView(dim)
    return dim


class ModelItems:
    def GetResources(self):
        from .i18n import tr

        return {"MenuText": tr("模型项目", "Model Items"),
                "ToolTip": tr("把零件的设计尺寸（草图尺寸、拉伸深度、孔径）放到工程图视图上，每个只放一次",
                              "Insert the part's driving dimensions (sketch dimensions, extrusion depths, "
                              "hole diameters) into the drawing views, each once"),
                "Pixmap": "TechDraw_LengthDimension"}

    def IsActive(self):
        from . import drawing

        p = drawing.active_page()
        return p is not None and bool(_views(p))

    def Activated(self):
        from . import drawing
        from .i18n import tr

        page = drawing.active_page()
        placed, missed = insert_model_items(page)
        FreeCAD.Console.PrintMessage(tr("模型项目：放了 {} 个尺寸\n", "Model Items: {} dimensions inserted\n")
                                     .format(len(placed)))
        if missed:
            text = tr("模型项目：{} 个尺寸在视图里找不到对应的边，没放：{}",
                      "Model Items: {} dimensions not placed (no matching edge in any view): {}").format(
                len(missed), ", ".join("{} = {:g}".format(m.source, round(m.value, 4)) for m in missed))
            FreeCAD.Console.PrintWarning(text + "\n")
            from .loadcheck import _boxed                     # 不挡操作的提示框

            _boxed(tr("模型项目", "Model Items"), [text, tr("要标的，用“智能尺寸”自己放。", "Use Smart Dimension for the ones you need.")], "WQ_ModelItemsMissed")
        return placed, missed
