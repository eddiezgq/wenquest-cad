"""3D 草图（细则-对标SW-20，对标表 2.7）。

FreeCAD 的草图只能画在平面上。问渠的“3D 草图”是实体里的一个曲线对象：空间里一串点，
连成直线（拐角可以统一倒圆）或过点样条；“断开”把点分成几条互不相连的线（例如边界凸台的几根引导线）。
点可以引用已有的顶点（零件的顶点、别的草图的点），被引用的东西动了，3D 草图跟着动。
零件设计的扫描（附加管道 / 减料管道）直接拿它当路径。
不做空间约束求解：点用坐标或引用顶点定。
"""

import math

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector


def fillet_polyline(pts, r):
    """折线拐角倒圆 r：返回边的列表（直线 + 圆弧）。拐角两边比 r·tan(θ/2) 短就报错。"""
    import Part

    if r <= 0 or len(pts) < 3:
        return [Part.LineSegment(pts[i], pts[i + 1]).toShape() for i in range(len(pts) - 1)]
    edges = []
    start = V(pts[0])
    for i in range(1, len(pts) - 1):
        a, b, c = V(pts[i - 1]), V(pts[i]), V(pts[i + 1])
        d1 = b - a
        d2 = c - b
        l2 = d2.Length
        d1.normalize()
        d2.normalize()
        cosang = max(-1.0, min(1.0, d1.dot(d2)))
        theta = math.acos(cosang)  # 转角
        if theta < 1e-9:
            continue
        t = r * math.tan(theta / 2)
        if t > (b - start).Length + 1e-9 or t > l2 + 1e-9:
            raise ValueError(tr("第 {} 个拐角放不下 R{}", "corner {} is too short for R{}").format(i, r))
        p1 = b - d1 * t
        p2 = b + d2 * t
        bis = d2 - d1
        bis.normalize()
        mid = b + bis * (r / math.cos(theta / 2) - r)
        if (p1 - start).Length > 1e-9:
            edges.append(Part.LineSegment(start, p1).toShape())
        edges.append(Part.Arc(p1, mid, p2).toShape())
        start = p2
    if (V(pts[-1]) - start).Length > 1e-9:
        edges.append(Part.LineSegment(start, V(pts[-1])).toShape())
    return edges


def chain_shape(pts, kind, radius):
    import Part

    if len(pts) < 2:
        raise ValueError(tr("至少两个点", "at least two points"))
    if kind == "Spline":
        bs = Part.BSplineCurve()
        bs.interpolate([V(p) for p in pts])
        return Part.Wire([bs.toShape()])
    return Part.Wire(fillet_polyline([V(p) for p in pts], float(radius)))


class Sketch3D:
    TYPE = "WQSketch3D"

    def __init__(self, obj):
        obj.addProperty("App::PropertyVectorList", "Points", "Sketch3D", tr("点（实体坐标）", "Points (body coordinates)"))
        obj.addProperty("App::PropertyEnumeration", "Kind", "Sketch3D", tr("线型", "Kind"))
        obj.Kind = ["Lines", "Spline"]
        obj.addProperty("App::PropertyLength", "Radius", "Sketch3D", tr("拐角倒圆", "Corner radius"))
        obj.addProperty("App::PropertyIntegerList", "Breaks", "Sketch3D",
                        tr("从这些点号起另起一条线（点号从 0 数）", "Start a new chain at these point indices"))
        obj.addProperty("App::PropertyLinkSubList", "Refs", "Sketch3D", tr("引用的顶点", "Referenced vertices"))
        obj.addProperty("App::PropertyIntegerList", "RefIndex", "Sketch3D",
                        tr("引用顶点替换的点号（和“引用的顶点”一一对应）", "Point index for each referenced vertex"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def points(self, obj):
        pts = [V(p) for p in obj.Points]
        refs = []
        for o, subs in obj.Refs:
            for s in subs or [""]:
                refs.append((o, s))
        for (o, s), k in zip(refs, obj.RefIndex):
            if 0 <= k < len(pts) and s.startswith("Vertex"):
                pts[k] = V(o.Shape.Vertexes[int(s[6:]) - 1].Point)  # 形体自带位置：已是实体坐标
        return pts

    def execute(self, obj):
        import Part

        pts = self.points(obj)
        cuts = sorted({b for b in obj.Breaks if 0 < b < len(pts)})
        chains, s = [], 0
        for b in cuts + [len(pts)]:
            chains.append(pts[s:b])
            s = b
        wires = [chain_shape(c, obj.Kind, obj.Radius) for c in chains if len(c) >= 2]
        obj.Shape = wires[0] if len(wires) == 1 else Part.makeCompound(wires)

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProvider3D:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        try:
            import FreeCADGui as Gui

            return Gui.Command.get("Sketcher_CreatePolyline").getInfo().get("pixmap", "") or ""
        except Exception:
            return ""

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make(body, points, kind="Lines", radius=0.0, breaks=None):
    doc = body.Document
    o = doc.addObject("Part::Part2DObjectPython", "Sketch3D")
    Sketch3D(o)
    o.Points = [V(*p) if not isinstance(p, FreeCAD.Vector) else p for p in points]
    o.Kind = kind
    o.Radius = radius
    o.Breaks = list(breaks or [])
    body.addObject(o)
    o.Label = tr("3D 草图", "3D Sketch")
    if FreeCAD.GuiUp:
        ViewProvider3D(o.ViewObject)
        o.ViewObject.LineWidth = 2
    doc.recompute()
    return o


def length(obj):
    return sum(e.Length for e in obj.Shape.Edges)


# ---------------------------------------------------------------- 命令
def ask_points(title, pts, kind, radius):
    """点表对话框：每行 x y z；线型；倒圆；空行 = 断开。返回 (点, 线型, 倒圆, 断开) 或 None。测试替换 ASK["points"]。"""
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = QtWidgets.QFormLayout(dlg)
    ed = QtWidgets.QPlainTextEdit("\n".join("{:g} {:g} {:g}".format(p.x, p.y, p.z) for p in pts))
    ed.setMinimumHeight(160)
    k = QtWidgets.QComboBox()
    k.addItems([tr("直线", "Lines"), tr("过点样条", "Spline")])
    k.setCurrentIndex(1 if kind == "Spline" else 0)
    r = QtWidgets.QDoubleSpinBox()
    r.setRange(0, 1e5)
    r.setValue(radius)
    r.setSuffix(" mm")
    lay.addRow(tr("点（每行 x y z，空行另起一条线）", "Points (x y z per line; blank line = new chain)"), ed)
    lay.addRow(tr("线型", "Kind"), k)
    lay.addRow(tr("拐角倒圆", "Corner radius"), r)
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
    out = None
    if ok:
        out_pts, breaks = [], []
        for line in ed.toPlainText().splitlines():
            vals = line.replace(",", " ").split()
            if not vals:
                if out_pts and (not breaks or breaks[-1] != len(out_pts)):
                    breaks.append(len(out_pts))
                continue
            out_pts.append(V(*[float(x) for x in vals[:3]]))
        out = (out_pts, "Spline" if k.currentIndex() == 1 else "Lines", r.value(), breaks)
    dlg.deleteLater()
    return out


ASK = {"points": ask_points}


class Sketch3DCommand:
    def GetResources(self):
        return {"MenuText": tr("3D 草图", "3D Sketch"),
                "ToolTip": tr("在空间里点点连线（直线 / 样条，拐角可倒圆）；能当扫描路径、引导线",
                              "Points in space joined by lines or a spline; usable as a sweep path or guide")}

    def IsActive(self):
        from . import pdfeature

        return FreeCAD.ActiveDocument is not None and pdfeature.active_body() is not None

    def Activated(self):
        import FreeCADGui as Gui

        from . import pdfeature

        body = pdfeature.active_body()
        sel = [o for o in Gui.Selection.getSelection() if getattr(o, "WQType", "") == Sketch3D.TYPE]
        if sel:  # 选着一个 3D 草图：编辑它
            o = sel[0]
            vals = ASK["points"](tr("编辑 3D 草图", "Edit 3D Sketch"), list(o.Points), o.Kind, float(o.Radius))
            if vals is None:
                return None
            o.Points, o.Kind, o.Radius, o.Breaks = vals[0], vals[1], vals[2], vals[3]
            o.Document.recompute()
            return o
        vals = ASK["points"](tr("3D 草图", "3D Sketch"), [V(0, 0, 0), V(100, 0, 0), V(100, 80, 0)], "Lines", 0.0)
        if vals is None:
            return None
        return make(body, vals[0], vals[1], vals[2], vals[3])
