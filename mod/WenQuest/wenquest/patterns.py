"""三种阵列（细则-对标SW-4 第 4 步，对标表 3.11）：曲线驱动、草图驱动、填充。

取被阵列特征加上或去掉的那部分形体（AddSubShape，放到实体坐标：特征的 Placement × AddSubShape），
按算好的变换复制，全部副本拼在一起一次性并上（加料特征）或切掉（减料特征）。
- 曲线驱动：沿草图里的曲线，从种子最近的那一点起按弧长放 N 个；“等距”时在整条曲线上均分（闭合曲线不重复首尾）；
  “跟随曲线”时副本随切线转（平面曲线绕曲线所在平面的法向转）。
- 草图驱动：草图里每个点、每个圆 / 圆弧的圆心各放一个，平移量 = 点 − 种子的参考点（种子工具形体的质心）。
- 填充：在一个平面里按方格（两个方向的间距）或同心圆（圈距、圈上间距）从种子位置排开；
  副本和面的截面全部落在“面往里缩边距”的范围内才放，压边的不放。
"""

import math

import FreeCAD

from . import pdfeature
from .i18n import tr

TOL = 1e-6
ADD = ("PartDesign::Pad", "PartDesign::Revolution", "PartDesign::AdditivePipe", "PartDesign::AdditiveLoft",
       "PartDesign::AdditiveHelix")
SUB = ("PartDesign::Pocket", "PartDesign::Groove", "PartDesign::Hole", "PartDesign::SubtractivePipe",
       "PartDesign::SubtractiveLoft", "PartDesign::SubtractiveHelix")


def _kind(obj):
    t = obj.TypeId
    if t in ADD or t.startswith("PartDesign::Additive"):
        return "add"
    if t in SUB or t.startswith("PartDesign::Subtractive"):
        return "sub"
    raise ValueError(tr("{} 不是加料或减料特征，不能阵列", "{} cannot be patterned").format(obj.Label))


def seed_tools(originals):
    """[(“add”/“sub”, 实体坐标下的工具形体)]"""
    out = []
    for o in originals:
        s = o.AddSubShape.copy()
        s.Placement = o.Placement.multiply(s.Placement)
        out.append((_kind(o), s))
    return out


def apply(base, tools, transforms):
    """把每个工具按每个变换复制，加料的并上、减料的切掉。"""
    import Part

    add, sub = [], []
    for kind, t in tools:
        for T in transforms:
            c = t.copy()
            c.Placement = T.multiply(c.Placement)
            (add if kind == "add" else sub).append(c)
    res = base
    if add:
        res = res.fuse(add)
    if sub:
        res = res.cut(Part.makeCompound(sub))
    return res


# ---------------------------------------------------------------- 曲线
class Curve:
    """按弧长取点的曲线（草图的第一条线：可以多段，可以闭合）。"""

    def __init__(self, wire):
        self.wire = wire
        self.edges = []
        start = wire.OrderedVertexes[0].Point
        p = start
        for e in wire.OrderedEdges:
            fwd = (e.valueAt(e.FirstParameter) - p).Length < 1e-5
            self.edges.append((e, fwd, e.Length))
            p = e.valueAt(e.LastParameter if fwd else e.FirstParameter)
        self.length = sum(x[2] for x in self.edges)
        self.closed = wire.isClosed()

    def _at(self, s):
        if self.closed:
            s = s % self.length
        s = min(max(s, 0.0), self.length)
        acc = 0.0
        for e, fwd, L in self.edges:
            if s <= acc + L + 1e-12 or e is self.edges[-1][0]:
                d = s - acc
                if not fwd:
                    d = L - d
                u = e.getParameterByLength(min(max(d, 0.0), L))
                t = FreeCAD.Vector(e.tangentAt(u))
                return e.valueAt(u), (t if fwd else -t)
            acc += L
        raise ValueError("curve")

    def point(self, s):
        return self._at(s)[0]

    def tangent(self, s):
        return self._at(s)[1]

    def nearest(self, p):
        """离 p 最近的点的弧长。"""
        import Part

        best = None
        acc = 0.0
        v = Part.Vertex(p)
        for e, fwd, L in self.edges:
            d, pts, _info = e.distToShape(v)
            q = pts[0][0]
            u = e.Curve.parameter(q)
            u = min(max(u, e.FirstParameter), e.LastParameter)
            sl = e.Curve.length(e.FirstParameter, u) if u > e.FirstParameter else 0.0
            s = acc + (sl if fwd else L - sl)
            if best is None or d < best[0] - 1e-12:
                best = (d, s)
            acc += L
        return best[1]

    def plane_normal(self):
        try:
            pl = self.wire.findPlane()
        except Exception:
            pl = None
        return FreeCAD.Vector(pl.Axis) if pl is not None else None


def curve_transforms(curve, ref, count, spacing=None, align=False):
    """种子在 ref（取曲线上最近点）。spacing=None：在整条曲线上均分 count 个；否则按间距。返回副本的变换（不含种子）。"""
    s0 = curve.nearest(ref)
    if spacing is None:
        spacing = curve.length / count if curve.closed else curve.length / max(count - 1, 1)
    p0, t0 = curve.point(s0), curve.tangent(s0)
    n = curve.plane_normal() if align else None
    out = []
    for i in range(1, int(count)):
        s = s0 + i * spacing
        if not curve.closed and s > curve.length + 1e-9:
            break
        p, t = curve.point(s), curve.tangent(s)
        rot = FreeCAD.Rotation()
        if align:
            if n is not None:
                a = math.atan2(t0.cross(t).dot(n), t0.dot(t))
                rot = FreeCAD.Rotation(n, math.degrees(a))
            else:
                rot = FreeCAD.Rotation(t0, t)
        T = FreeCAD.Placement(p, FreeCAD.Rotation()).multiply(FreeCAD.Placement(FreeCAD.Vector(), rot)).multiply(
            FreeCAD.Placement(-p0, FreeCAD.Rotation()))
        out.append(T)
    return out


def _sketch_wire(sk):
    import Part

    sh = sk.Shape
    if sh.Wires:
        return sh.Wires[0]
    if sh.Edges:
        return Part.Wire(sh.Edges)
    raise ValueError(tr("草图里没有曲线", "the sketch has no curve"))


def _ref_point(tools):
    import Part

    return Part.makeCompound([t for _k, t in tools]).BoundBox.Center if len(tools) > 1 else tools[0][1].CenterOfMass


class _PatternBase(pdfeature.Feature):
    def _common(self, obj):
        obj.addProperty("App::PropertyLinkList", "Originals", "Pattern", tr("被阵列的特征", "Features to pattern"))

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        tools = seed_tools(obj.Originals)
        if not tools:
            raise ValueError(tr("没有选被阵列的特征", "no feature to pattern"))
        T = self.transforms(obj, tools)
        obj.InstanceCount = len(T) + 1
        return apply(base, tools, T)

    def _count_prop(self, obj):
        obj.addProperty("App::PropertyInteger", "InstanceCount", "Pattern", tr("实际放了几个（含种子）", "Instances"))
        obj.setEditorMode("InstanceCount", 1)


class CurvePattern(_PatternBase):
    TYPE = "WQCurvePattern"

    def __init__(self, obj):
        super().__init__(obj)
        self._common(obj)
        obj.addProperty("App::PropertyLink", "Curve", "Pattern", tr("沿哪条曲线（草图）", "Curve (sketch)"))
        obj.addProperty("App::PropertyInteger", "Count", "Pattern", tr("个数（含种子）", "Number of instances"))
        obj.addProperty("App::PropertyBool", "EqualSpacing", "Pattern", tr("等距：在整条曲线上均分", "Equal spacing"))
        obj.addProperty("App::PropertyLength", "Spacing", "Pattern", tr("间距（不等距时）", "Spacing"))
        obj.addProperty("App::PropertyBool", "AlignToCurve", "Pattern", tr("跟随曲线转", "Align to curve"))
        self._count_prop(obj)
        obj.Count, obj.EqualSpacing, obj.Spacing = 4, True, 10.0

    def transforms(self, obj, tools):
        c = Curve(_sketch_wire(obj.Curve))
        return curve_transforms(c, _ref_point(tools), obj.Count, None if obj.EqualSpacing else float(obj.Spacing),
                                obj.AlignToCurve)


def sketch_points(sk):
    """草图里的点、圆 / 圆弧圆心（实体坐标），去掉重复的。"""
    pts = []
    for g in sk.Geometry:
        n = g.__class__.__name__
        if n == "Point":
            p = FreeCAD.Vector(g.X, g.Y, g.Z)
        elif n in ("Circle", "ArcOfCircle", "Ellipse", "ArcOfEllipse"):
            p = FreeCAD.Vector(g.Location)
        else:
            continue
        p = sk.Placement.multVec(p)
        if not any((p - q).Length < TOL for q in pts):
            pts.append(p)
    return pts


class SketchPattern(_PatternBase):
    TYPE = "WQSketchPattern"

    def __init__(self, obj):
        super().__init__(obj)
        self._common(obj)
        obj.addProperty("App::PropertyLink", "Sketch", "Pattern", tr("草图（点、圆心）", "Sketch with points"))
        self._count_prop(obj)

    def transforms(self, obj, tools):
        ref = _ref_point(tools)
        out = []
        for p in sketch_points(obj.Sketch):
            # 沿草图法向的差不算（点在草图平面里，种子可能在实体表面上）
            nrm = obj.Sketch.Placement.Rotation.multVec(FreeCAD.Vector(0, 0, 1))
            d = p - ref
            d = d - nrm * d.dot(nrm)
            if d.Length < TOL:
                continue
            out.append(FreeCAD.Placement(d, FreeCAD.Rotation()))
        return out


# ---------------------------------------------------------------- 填充
def fill_positions(face, seed, layout="Square", d1=10.0, d2=10.0, margin=0.0, direction=None):
    """面上的候选位置（不含种子本身），按方格或同心圆。只管位置；压边的在 FillPattern 里按截面判断。"""
    bb = face.BoundBox
    R = bb.DiagonalLength
    pl = face.Surface
    n = FreeCAD.Vector(pl.Axis).normalize()
    if direction is None:
        lines = [e for e in face.OuterWire.Edges if e.Curve.__class__.__name__ == "Line"]
        direction = (lines[0].Vertexes[1].Point - lines[0].Vertexes[0].Point) if lines else n.cross(FreeCAD.Vector(
            0, 0, 1) if abs(n.z) < 0.9 else FreeCAD.Vector(1, 0, 0))
    u = FreeCAD.Vector(direction)
    u = (u - n * u.dot(n)).normalize()
    v = n.cross(u).normalize()
    out = []
    if layout == "Square":
        ni, nj = int(R / d1) + 1, int(R / d2) + 1
        for i in range(-ni, ni + 1):
            for j in range(-nj, nj + 1):
                if i == 0 and j == 0:
                    continue
                out.append(seed + u * (i * d1) + v * (j * d2))
    else:  # Circular：圈距 d1，圈上间距 d2
        k = 1
        while k * d1 <= R:
            r = k * d1
            m = int(math.floor(2 * math.pi * r / d2 + 1e-9))
            for i in range(m):
                a = 2 * math.pi * i / m
                out.append(seed + u * (r * math.cos(a)) + v * (r * math.sin(a)))
            k += 1
    return out


def _footprint_inside(tool, face, inner):
    """工具和面所在平面的截面，全部落在 inner 里。"""
    import Part

    pl = face.Surface
    big = Part.makePlane(4 * face.BoundBox.DiagonalLength + 4 * tool.BoundBox.DiagonalLength,
                         4 * face.BoundBox.DiagonalLength + 4 * tool.BoundBox.DiagonalLength)
    big.Placement = FreeCAD.Placement(pl.Position, FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), pl.Axis))
    big.translate(-(big.BoundBox.Center - pl.Position))
    sec = tool.section(big)
    if not sec.Edges:
        return False
    for e in sec.Edges:
        for p in e.discretize(24):
            if not inner.isInside(p, 1e-7, True):
                return False
    return True


class FillPattern(_PatternBase):
    TYPE = "WQFillPattern"

    def __init__(self, obj):
        super().__init__(obj)
        self._common(obj)
        obj.addProperty("App::PropertyLinkSub", "FillFace", "Pattern", tr("在哪个面里排", "Fill boundary face"))
        obj.addProperty("App::PropertyEnumeration", "Layout", "Pattern", tr("方格 / 同心圆", "Square / Circular"))
        obj.addProperty("App::PropertyLength", "Spacing1", "Pattern",
                        tr("方格：方向 1 间距；同心圆：圈距", "Square: spacing 1; circular: ring spacing"))
        obj.addProperty("App::PropertyLength", "Spacing2", "Pattern",
                        tr("方格：方向 2 间距；同心圆：圈上间距", "Square: spacing 2; circular: spacing on ring"))
        obj.addProperty("App::PropertyLength", "Margin", "Pattern", tr("离边的距离", "Boundary margin"))
        self._count_prop(obj)
        obj.Layout = ["Square", "Circular"]
        obj.Spacing1, obj.Spacing2, obj.Margin = 10.0, 10.0, 5.0

    def transforms(self, obj, tools):
        src, subs = obj.FillFace
        face = src.Shape.getElement(subs[0])
        if face.Surface.__class__.__name__ != "Plane":
            raise ValueError(tr("填充阵列要选平面", "the fill boundary must be planar"))
        if len(face.Wires) > 1:
            # 面上已经有孔（常见：选的就是种子孔所在特征的面，种子孔本身就在面上）：边界只看外圈
            import Part
            face = Part.Face(face.OuterWire)
        inner = face.makeOffset2D(-float(obj.Margin)) if float(obj.Margin) > 0 else face
        if inner.ShapeType != "Face":
            inner = inner.Faces[0]
        ref = _ref_point(tools)
        n = FreeCAD.Vector(face.Surface.Axis).normalize()
        seed = ref - n * (ref - face.Surface.Position).dot(n)
        out = []
        for p in fill_positions(face, seed, obj.Layout, float(obj.Spacing1), float(obj.Spacing2)):
            T = FreeCAD.Placement(p - seed, FreeCAD.Rotation())
            if all(_footprint_inside(self._moved(t, T), face, inner) for _k, t in tools):
                out.append(T)
        return out

    @staticmethod
    def _moved(t, T):
        c = t.copy()
        c.Placement = T.multiply(c.Placement)
        return c


# ---------------------------------------------------------------- 建特征
def _new(body, cls, name, label, props):
    return pdfeature.new_feature(body, "PartDesign::FeaturePython", name, cls, label, props)


def curve_pattern(body, originals, sketch, count, equal=True, spacing=10.0, align=False):
    obj = _new(body, CurvePattern, "CurvePattern", tr("曲线驱动的阵列", "Curve Driven Pattern"),
               {"Originals": list(originals), "Curve": sketch, "Count": int(count), "EqualSpacing": equal,
                "Spacing": spacing, "AlignToCurve": align})
    if FreeCAD.GuiUp:
        sketch.ViewObject.Visibility = False
    return obj


def sketch_pattern(body, originals, sketch):
    obj = _new(body, SketchPattern, "SketchPattern", tr("草图驱动的阵列", "Sketch Driven Pattern"),
               {"Originals": list(originals), "Sketch": sketch})
    if FreeCAD.GuiUp:
        sketch.ViewObject.Visibility = False
    return obj


def fill_pattern(body, originals, face_obj, face_name, layout="Square", s1=10.0, s2=10.0, margin=5.0):
    return _new(body, FillPattern, "FillPattern", tr("填充阵列", "Fill Pattern"),
                {"Originals": list(originals), "FillFace": (face_obj, [face_name]), "Layout": layout,
                 "Spacing1": s1, "Spacing2": s2, "Margin": margin})


# ---------------------------------------------------------------- 命令
def _pick():
    """选择里的：特征（被阵列的）、草图、面 (对象, 名字)。

    用未解析的选择（getSelectionEx("", 0)）逐条看：设计树里点了孔、再按 Ctrl 在三维里点同一个孔的上表面，
    解析后的选择会并成一条“孔.Face5”，整特征那一条丢了（帮助第二版录屏时发现）；未解析的是两条：“孔.”和“孔.…Face5”。"""
    import FreeCADGui as Gui

    feats, sketches, faces = [], [], []
    for s in Gui.Selection.getSelectionEx("", 0):
        for sub in (s.SubElementNames or ("",)):
            try:
                o = s.Object.getSubObject(sub, 1) if sub else s.Object
            except Exception:
                o = None
            if o is None:
                continue
            leaf = sub.split(".")[-1] if sub else ""
            if o.TypeId == "Sketcher::SketchObject":
                if o not in sketches:
                    sketches.append(o)
            elif leaf.startswith("Face"):
                faces.append((o, leaf))
            elif not leaf or leaf == o.Name:
                try:
                    _kind(o)
                    if o not in feats:
                        feats.append(o)
                except ValueError:
                    pass
    return feats, sketches, faces


class CurvePatternCommand:
    def GetResources(self):
        return {"MenuText": tr("曲线驱动的阵列", "Curve Driven Pattern"),
                "ToolTip": tr("选要阵列的特征和一个画了曲线的草图：沿曲线排", "Select features and a sketch curve")}

    def IsActive(self):
        f, s, _ = _pick()
        return bool(f and s)

    def Activated(self):
        f, s, _ = _pick()
        vals = pdfeature.ASK["numbers"](tr("曲线驱动的阵列", "Curve Driven Pattern"),
                                        [(tr("个数（含种子）", "Instances"), 4, "", 2, 1000)])
        if vals:
            curve_pattern(pdfeature.body_of(f[0]), f, s[0], int(round(vals[0])), equal=True, align=True)


class SketchPatternCommand:
    def GetResources(self):
        return {"MenuText": tr("草图驱动的阵列", "Sketch Driven Pattern"),
                "ToolTip": tr("选要阵列的特征和一个画了点的草图：每个点（圆心）放一个", "Select features and a sketch")}

    def IsActive(self):
        f, s, _ = _pick()
        return bool(f and s)

    def Activated(self):
        f, s, _ = _pick()
        sketch_pattern(pdfeature.body_of(f[0]), f, s[0])


class FillPatternCommand:
    def GetResources(self):
        return {"MenuText": tr("填充阵列", "Fill Pattern"),
                "ToolTip": tr("选要阵列的特征和一个平面：在面里按方格排满，离边留边距",
                              "Select features and a planar face to fill")}

    def IsActive(self):
        f, _s, faces = _pick()
        return bool(f and faces)

    def Activated(self):
        f, _s, faces = _pick()
        vals = pdfeature.ASK["numbers"](tr("填充阵列", "Fill Pattern"),
                                        [(tr("间距 1", "Spacing 1"), 10.0, "mm", 0.001, 1e4),
                                         (tr("间距 2", "Spacing 2"), 10.0, "mm", 0.001, 1e4),
                                         (tr("边距", "Margin"), 5.0, "mm", 0.0, 1e4)])
        if vals:
            fill_pattern(pdfeature.body_of(f[0]), f, faces[0][0], faces[0][1], "Square", vals[0], vals[1], vals[2])
