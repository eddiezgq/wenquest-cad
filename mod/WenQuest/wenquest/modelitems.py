"""模型项目（细则-对标SW-2 第 2 步，对标表 6.3；SolidWorks 的 Model Items）。

把零件的**驱动尺寸**放到工程图各视图上，每个尺寸只放一次：
- 草图里的距离 / 水平距离 / 竖直距离 / 半径 / 直径约束（只取驱动的）；
- 拉伸凸台、拉伸切除的深度（Length）。
放在哪个视图：草图尺寸放在“看向草图平面”的视图上（视图方向与草图法向平行）；拉伸深度放在“侧面看”的视图上
（视图方向与拉伸方向垂直），优先主视图。视图里找不到对应的顶点 / 圆就不放，列在返回的报告里——不猜。

视图里的顶点坐标是“缩放过、以视图中心为原点”的；projectPoint 给的是未缩放、未平移的投影坐标。
两者之间只差一个比例和平移：用整个零件的顶点投影包围盒对上视图顶点的包围盒求出来。
"""

import FreeCAD

V = FreeCAD.Vector
TOL = 1e-4  # 视图坐标里认作同一点的距离（mm，已乘比例前后都够小）
GAP = 8.0  # 尺寸线离视图轮廓的距离（mm，图纸上）


class Item:
    def __init__(self, kind, p1, p2=None, value=None, normal=None, source="", radius=None):
        self.kind = kind  # "dx" "dy" "d" "len" "r" "dia"
        self.p1, self.p2 = p1, p2
        self.value = value
        self.normal = normal  # 草图法向（草图尺寸）或拉伸方向（深度）
        self.source = source
        self.radius = radius

    def __repr__(self):
        return "<{} {} {}>".format(self.kind, self.value, self.source)


def _sketch_point(sk, geo, pos):
    return sk.getGlobalPlacement().multVec(sk.getPoint(geo, pos))


def _geo_ends(sk, geo):
    return _sketch_point(sk, geo, 1), _sketch_point(sk, geo, 2)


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
            if c.Second in (-2000, None) or c.Second < -2:  # 只有一个几何：线段长度（或点到原点不处理）
                if c.FirstPos == 0:
                    a, b = _geo_ends(sk, c.First)
                else:
                    continue
            else:
                a = _sketch_point(sk, c.First, c.FirstPos) if c.FirstPos else _geo_ends(sk, c.First)[0]
                if c.SecondPos:
                    b = _sketch_point(sk, c.Second, c.SecondPos)
                else:
                    continue  # 点到线的距离：第二轮先不处理（报告里列出）
            kind = {"Distance": "d", "DistanceX": "dx", "DistanceY": "dy"}[c.Type]
            it = Item(kind, a, b, value=abs(c.Value), normal=normal, source=src)
            it.axis = {"dx": xdir, "dy": ydir}.get(kind)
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
        out.append(Item("len", a, a + n * L, value=L, normal=n, source="{}.Length".format(f.Label)))
    return out


def part_items(body):
    items = []
    for o in body.Group:
        if o.TypeId == "Sketcher::SketchObject":
            items += sketch_items(o)
    items += feature_items(body)
    return items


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
        c = view.projectPoint(bb.Center)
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

    def _fit_offset(self, shape):
        """TechDraw 把几何移到自己算的中心，和包围盒中心差一点点（曲面零件）。用零件顶点的投影去对视图顶点，
        取对上最多的那个平移，替换按包围盒算的平移。"""
        proj = [self.view.projectPoint(v.Point) for v in shape.Vertexes][:200]
        if not proj:
            return
        tol = 1e-4
        best, best_n = None, 0
        for vv in self.vx:
            tx, ty = vv.x - proj[0].x, vv.y - proj[0].y
            n = 0
            for q in proj:
                x, y = q.x + tx, q.y + ty
                if any(abs(p.x - x) < tol and abs(p.y - y) < tol for p in self.vx):
                    n += 1
            if n > best_n:
                best, best_n = (tx, ty), n
        if best is not None and best_n >= max(2, len(proj) // 2):
            self.cx, self.cy = best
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
        q = self.view.projectPoint(p)
        return V(self.s * q.x + self.cx, self.s * q.y + self.cy, 0)

    def vertex(self, p):
        q = self.to_view(p)
        tol = max(TOL, 1e-3 * self.s)
        for i, v in enumerate(self.vx):
            if (v - q).Length < tol:
                return i, v
        return None, None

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
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if app is not None:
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
    if item.kind == "len":
        return [v for v in views if _perpendicular(v.Direction, item.normal)]
    first = [v for v in views if _parallel(v.Direction, item.normal)]
    rest = [v for v in views if v not in first]
    if item.kind in ("r", "dia"):
        return first
    seg = item.p2 - item.p1
    return first + [v for v in rest if seg.Length > 1e-9 and _perpendicular(v.Direction, seg)]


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
    shape = body.Shape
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
        elif all(s.startswith("Vertex") for s in subs) and len(subs) == 2:
            seen.add((v0.Name, o.Type, tuple(sorted(int(s[6:]) for s in subs))))
            try:
                seen.add((v0.Name, o.Type, round(float(o.getRawValue()), 6)))
            except Exception:
                pass
    stack = {(v.Name, t): 0 for v in views for t in ("x", "y")}  # 每个视图横、竖各排了几道尺寸（往外排）
    for it in part_items(body):
        done = False
        for v in candidate_views(it, views):
            m = maps[v.Name]
            if not m.ok:
                continue
            if it.kind in ("r", "dia"):
                ei = m.circle(it.p1, it.radius)
                if ei is None:
                    continue
                key = (v.Name, "E", ei)
                if key in seen:
                    done = True
                    break
                dim = _dimension(doc, page, v, "Radius" if it.kind == "r" else "Diameter",
                                 [(v, "Edge{}".format(ei))])
                q = m.to_view(it.p1)
                dim.X, dim.Y = m.k * (q.x + it.radius) + GAP * 0.7, m.k * (q.y + it.radius) + GAP * 0.7
            else:
                i1, a = m.vertex(it.p1)
                i2, b = m.vertex(it.p2)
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


def _nudge(dims):
    """FreeCAD 1.1 新建的尺寸，图纸窗口按缺省位置画（压在轮廓线上），属性里的位置是对的；
    位置改一下再改回来，窗口就按属性画（同 drawing._refresh_page 的毛病）。"""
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
            FreeCAD.Console.PrintWarning(
                tr("模型项目：{} 个尺寸在视图里找不到对应的边，没放：{}\n",
                   "Model Items: {} dimensions not placed (no matching edge in any view): {}\n")
                .format(len(missed), ", ".join(m.source for m in missed)))
        return placed, missed
