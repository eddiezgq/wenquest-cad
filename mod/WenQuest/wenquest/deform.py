"""包覆、圆顶、弯曲、变形（细则-对标SW-20，对标表 3.14）。

- 包覆：草图轮廓（画在和圆柱轴平行的平面上）绕到圆柱面上：凸起 / 凹进一个厚度，或只在面上划线。
  草图里的横向长度 = 圆柱面上的弧长，纵向 = 沿轴长度（和 SolidWorks 一样）。轮廓的边换成圆柱参数空间里的
  二维曲线，在圆柱面上做出面，再加厚。
- 圆顶：圆形（或椭圆）平面上鼓起一个球冠（椭圆时把圆的球冠沿短轴压扁）。
- 弯曲：伸展、锥削、扭转、折弯（中性层长度不变）。沿实体包围盒的一个轴（缺省最长的轴）从头到尾。
- 变形（点变形）：把一个点沿面法向拉出 d，半径 R 内平滑跟着动（权重 (1 − (r/R)²)²），R 外不动。
弯曲和变形是非线性的：把实体转成样条曲面（NURBS），升到三次、按长度加密节点，然后挪控制点；
相邻面的公共边加密得一样，挪完还能缝成实体。只支持每个面都是完整的四边面（方块、条、板这类），
带孔、修剪过的面报错（不给出不对的结果）。
"""

import math

import FreeCAD

from . import pdfeature
from .i18n import tr
from .fcapi import global_placement

V = FreeCAD.Vector


# ---------------------------------------------------------------- 挪控制点
def _row_len(s, along_u):
    nu, nv = s.NbUPoles, s.NbVPoles
    if along_u:
        return sum((s.getPole(i + 1, 1) - s.getPole(i, 1)).Length for i in range(1, nu))
    return sum((s.getPole(1, j + 1) - s.getPole(1, j)).Length for j in range(1, nv))


def _refine(s, h):
    if s.UDegree < 3 or s.VDegree < 3:
        s.increaseDegree(max(3, s.UDegree), max(3, s.VDegree))
    u0, u1, v0, v1 = s.bounds()
    nu = max(2, int(math.ceil(_row_len(s, True) / h - 1e-9)))
    nv = max(2, int(math.ceil(_row_len(s, False) / h - 1e-9)))
    for k in range(1, nu):
        s.insertUKnot(u0 + (u1 - u0) * k / nu, 1, 1e-9)
    for k in range(1, nv):
        s.insertVKnot(v0 + (v1 - v0) * k / nv, 1, 1e-9)
    return s


def map_shape(shape, f, h=None):
    """实体 → 每个控制点 p 换成 f(p) 的实体。h：加密后控制点间距（缺省包围盒对角线 / 40）。"""
    import Part

    nb = shape.toNurbs()
    if h is None:
        h = shape.BoundBox.DiagonalLength / 40.0
    faces = []
    for face in nb.Faces:
        s = face.Surface
        if not isinstance(s, Part.BSplineSurface) or len(face.Wires) != 1:
            raise ValueError(tr("只支持每个面都是完整四边面的实体（带孔或修剪过的面不行）",
                                "only solids whose faces are untrimmed four-sided patches are supported"))
        fr = face.ParameterRange
        sb = s.bounds()
        if max(abs(a - b) for a, b in zip(fr, sb)) > 1e-7 * max(1.0, max(abs(x) for x in sb)):
            raise ValueError(tr("只支持每个面都是完整四边面的实体（带孔或修剪过的面不行）",
                                "only solids whose faces are untrimmed four-sided patches are supported"))
        s = _refine(s.copy(), h)
        for i in range(1, s.NbUPoles + 1):
            for j in range(1, s.NbVPoles + 1):
                s.setPole(i, j, f(s.getPole(i, j)))
        faces.append(Part.Face(s))
    sewn = Part.makeCompound(faces)
    sewn.sewShape()
    shells = [x for x in sewn.Shells if x.isClosed()]
    if not shells:
        raise ValueError(tr("变形后缝不成封闭实体", "the deformed faces do not close"))
    sol = Part.Solid(shells[0])
    if sol.Volume < 0:
        sol.reverse()
    return sol


# ---------------------------------------------------------------- 弯曲
AXES = {"X": V(1, 0, 0), "Y": V(0, 1, 0), "Z": V(0, 0, 1)}


def _longest(bb):
    return max((("X", bb.XLength), ("Y", bb.YLength), ("Z", bb.ZLength)), key=lambda t: t[1])[0]


def flex_map(bb, axis, mode, value, toward):
    """返回点映射 f。axis：沿哪个轴；toward：折弯往哪个轴的正向弯。"""
    a = AXES[axis]
    b = AXES[toward]
    c = a.cross(b)
    lo = V(bb.XMin, bb.YMin, bb.ZMin).dot(a)
    L = V(bb.XLength, bb.YLength, bb.ZLength).dot(a)
    ctr = bb.Center
    cb, cc = ctr.dot(b), ctr.dot(c)

    def split(p):
        return p.dot(a), p.dot(b), p.dot(c)

    def join(x, y, z):
        return a * x + b * y + c * z

    if mode == "Stretch":
        k = float(value)
        return lambda p: join(lo + (split(p)[0] - lo) * k, split(p)[1], split(p)[2])
    if mode == "Taper":
        k = float(value)

        def f(p):
            x, y, z = split(p)
            s = 1 + (k - 1) * (x - lo) / L
            return join(x, cb + (y - cb) * s, cc + (z - cc) * s)
        return f
    if mode == "Twist":
        th = math.radians(float(value))

        def f(p):
            x, y, z = split(p)
            t = th * (x - lo) / L
            dy, dz = y - cb, z - cc
            return join(x, cb + dy * math.cos(t) - dz * math.sin(t), cc + dy * math.sin(t) + dz * math.cos(t))
        return f
    if mode == "Bend":
        th = math.radians(float(value))
        if abs(th) < 1e-12:
            return lambda p: V(p)
        rho = L / th  # 中性层（包围盒中心线）半径

        def f(p):
            x, y, z = split(p)
            al = (x - lo) / rho
            r = rho - (y - cb)
            return join(lo + r * math.sin(al), cb + rho - r * math.cos(al), z)
        return f
    raise ValueError(mode)


class Flex(pdfeature.Feature):
    TYPE = "WQFlex"
    REFINE = False

    def __init__(self, obj):
        obj.addProperty("App::PropertyEnumeration", "Mode", "Flex", tr("方式", "Mode"))
        obj.Mode = ["Bend", "Twist", "Taper", "Stretch"]
        obj.addProperty("App::PropertyFloat", "Value", "Flex",
                        tr("折弯 / 扭转：角度（度）；锥削：末端比例；伸展：倍数", "Angle (deg) or factor"))
        obj.addProperty("App::PropertyEnumeration", "Axis", "Flex", tr("沿哪个轴", "Along axis"))
        obj.Axis = ["Auto", "X", "Y", "Z"]
        obj.addProperty("App::PropertyEnumeration", "Toward", "Flex", tr("折弯朝哪个轴弯", "Bend toward axis"))
        obj.Toward = ["Auto", "X", "Y", "Z"]
        super().__init__(obj)

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        if base.isNull():
            raise ValueError(tr("先要有实体", "no solid to flex"))
        bb = base.BoundBox
        axis = _longest(bb) if obj.Axis == "Auto" else obj.Axis
        toward = obj.Toward
        if toward == "Auto" or toward == axis:
            toward = {"X": "Y", "Y": "Z", "Z": "X"}[axis]
        return map_shape(base, flex_map(bb, axis, obj.Mode, obj.Value, toward))


# ---------------------------------------------------------------- 点变形
def point_map(center, normal, d, radius):
    n = V(normal)
    n.normalize()
    R = float(radius)

    def f(p):
        r = (p - center).Length / R
        if r >= 1:
            return V(p)
        w = (1 - r * r) ** 2
        return p + n * (d * w)
    return f


class PointDeform(pdfeature.Feature):
    TYPE = "WQPointDeform"
    REFINE = False

    def __init__(self, obj):
        obj.addProperty("App::PropertyVector", "Point", "Deform", tr("变形点（实体坐标）", "Deform point"))
        obj.addProperty("App::PropertyVector", "Direction", "Deform", tr("方向", "Direction"))
        obj.addProperty("App::PropertyDistance", "Distance", "Deform", tr("拉出距离", "Distance"))
        obj.addProperty("App::PropertyLength", "Radius", "Deform", tr("影响半径", "Radius of influence"))
        super().__init__(obj)

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        if base.isNull():
            raise ValueError(tr("先要有实体", "no solid to deform"))
        h = min(base.BoundBox.DiagonalLength / 40.0, float(obj.Radius) / 15.0)
        return map_shape(base, point_map(V(obj.Point), V(obj.Direction), float(obj.Distance), obj.Radius), h)


# ---------------------------------------------------------------- 圆顶
def dome_solid(face, h):
    """平面 face（圆或椭圆）上的球冠，高 h（往面外法向）。"""
    import Part

    if len(face.Edges) != 1:
        raise ValueError(tr("圆顶只做圆形或椭圆平面", "dome needs a circular or elliptical planar face"))
    g = face.Edges[0].Curve
    n = face.normalAt(*face.Surface.parameter(face.CenterOfMass)) if hasattr(face.Surface, "parameter") else face.normalAt(0, 0)
    if isinstance(g, Part.Circle):
        a, b, ctr, xax = g.Radius, g.Radius, g.Location, None
    elif isinstance(g, Part.Ellipse):
        a, b, ctr, xax = g.MajorRadius, g.MinorRadius, g.Location, V(g.XAxis)
    else:
        raise ValueError(tr("圆顶只做圆形或椭圆平面", "dome needs a circular or elliptical planar face"))
    h = float(h)
    rho = (a * a + h * h) / (2 * h)
    sph = Part.makeSphere(rho, ctr - n * (rho - h))
    circ = Part.Face(Part.Wire(Part.makeCircle(a, ctr, n)))
    cap = sph.common(circ.extrude(n * (h + 1e-3)))
    if xax is not None and abs(a - b) > 1e-12:
        yax = n.cross(xax)
        rot = FreeCAD.Placement(ctr, FreeCAD.Rotation(xax, yax, n, "ZXY"))
        m = rot.toMatrix()
        mi = rot.inverse().toMatrix()
        s = FreeCAD.Matrix()
        s.scale(V(1, b / a, 1))
        cap = cap.transformGeometry(m.multiply(s).multiply(mi))
    return cap


class Dome(pdfeature.Feature):
    TYPE = "WQDome"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkSub", "Face", "Dome", tr("鼓起的面", "Face"))
        obj.addProperty("App::PropertyLength", "Height", "Dome", tr("高度", "Height")).Height = 5
        super().__init__(obj)

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        src, subs = obj.Face
        face = src.Shape.getElement(subs[0])
        return base.fuse(dome_solid(face, obj.Height))


# ---------------------------------------------------------------- 包覆
def _cyl_of(face):
    import Part

    s = face.Surface
    if not isinstance(s, Part.Cylinder):
        raise ValueError(tr("包覆只做圆柱面", "wrap needs a cylindrical face"))
    return V(s.Center), V(s.Axis), s.Radius


def wrap_faces(sketch_shape, cyl_face):
    """草图里的封闭轮廓 → 圆柱面上的面（半径 R），以及圆柱参数。"""
    import Part

    C, A, R = _cyl_of(cyl_face)
    A.normalize()
    sk_pl = sketch_shape.Faces[0] if sketch_shape.Faces else Part.Face(sketch_shape.Wires[0])
    n0 = sk_pl.Surface.Axis if hasattr(sk_pl.Surface, "Axis") else sk_pl.normalAt(0, 0)
    n0 = V(n0)
    n0 = n0 - A * n0.dot(A)
    if n0.Length < 1e-9:
        raise ValueError(tr("草图平面要和圆柱轴平行", "the sketch plane must be parallel to the cylinder axis"))
    n0.normalize()
    pc = sketch_shape.BoundBox.Center
    if (pc - C).dot(n0) < 0:  # 法向朝着草图那一侧
        n0 = n0 * -1
    T = A.cross(n0)
    # 参数 u = 0 在 n0 方向（圆柱的 XAxis）
    pl = FreeCAD.Placement(C, FreeCAD.Rotation(n0, T, A, "ZXY"))
    cyl = Part.Cylinder()
    cyl.Radius = R
    cyl.transform(pl.toMatrix())

    def uv(p):
        d = p - C
        return FreeCAD.Base.Vector2d(d.dot(T) / R, d.dot(A))

    def edge2d(e):
        g = e.Curve
        if isinstance(g, Part.Line) or e.Curve.TypeId == "Part::GeomLine":
            a, b = uv(e.Vertexes[0].Point), uv(e.Vertexes[-1].Point)
            return Part.Geom2d.Line2dSegment(a, b).toShape(cyl)
        pts = [uv(p) for p in e.discretize(Deflection=1e-4)]
        bs = Part.Geom2d.BSplineCurve2d()
        bs.interpolate(pts)
        return bs.toShape(cyl)

    faces = []
    src_faces = sketch_shape.Faces or [Part.Face(w) for w in sketch_shape.Wires if w.isClosed()]
    for f in src_faces:
        wires = []
        for w in f.Wires:
            es = [edge2d(e) for e in w.OrderedEdges]
            ww = Part.Wire(es)
            wires.append(ww)
        face = Part.Face(cyl, wires[0])
        face.validate()
        if len(wires) > 1:  # 轮廓里的孔
            holes = [Part.Face(cyl, hw) for hw in wires[1:]]
            face = face.cut(Part.makeCompound(holes)).Faces[0]
        faces.append(face)
    return faces, (C, A, R)


def _sketch_faces(obj):
    import Part

    sh = obj.Shape
    if sh.Faces:
        return sh
    ws = [w for w in sh.Wires if w.isClosed()]
    if not ws:
        raise ValueError(tr("草图里没有封闭轮廓", "the sketch has no closed profile"))
    try:
        return Part.makeFace(ws, "Part::FaceMakerBullseye")
    except Exception:
        return Part.makeCompound([Part.Face(w) for w in ws])


class Wrap(pdfeature.Feature):
    TYPE = "WQWrap"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Sketch", "Wrap", tr("草图", "Sketch"))
        obj.addProperty("App::PropertyLinkSub", "Face", "Wrap", tr("圆柱面", "Cylindrical face"))
        obj.addProperty("App::PropertyEnumeration", "Mode", "Wrap", tr("方式", "Mode"))
        obj.Mode = ["Emboss", "Deboss", "Scribe"]
        obj.addProperty("App::PropertyLength", "Thickness", "Wrap", tr("厚度", "Thickness")).Thickness = 1
        super().__init__(obj)

    def execute(self, obj):
        pdfeature.set_result(obj, self.compute(obj), obj.Mode != "Scribe")

    def compute(self, obj):
        import Part

        base = pdfeature.base_shape(obj)
        src, subs = obj.Face
        cyl_face = src.Shape.getElement(subs[0])
        faces, _cyl = wrap_faces(_sketch_faces(obj.Sketch), cyl_face)
        t = float(obj.Thickness)
        if obj.Mode == "Scribe":
            res = base.generalFuse(faces)[0]
            sols = res.Solids
            if not sols:
                raise ValueError(tr("划线失败", "scribe failed"))
            return sols[0]
        tools = []
        for f in faces:
            off = f.makeOffsetShape(t if obj.Mode == "Emboss" else -t, 1e-6, fill=True)
            tools += off.Solids
        tool = Part.makeCompound(tools)
        return base.fuse(tool) if obj.Mode == "Emboss" else base.cut(tool)


# ---------------------------------------------------------------- 建特征
def _hide(objs):
    if FreeCAD.GuiUp:
        for o in objs:
            try:
                o.ViewObject.Visibility = False
            except Exception:
                pass


def make_flex(body, mode, value, axis="Auto", toward="Auto"):
    return pdfeature.new_feature(body, "PartDesign::FeaturePython", "Flex", Flex, tr("弯曲", "Flex"),
                                 {"Mode": mode, "Value": float(value), "Axis": axis, "Toward": toward})


def make_point_deform(body, point, direction, distance, radius):
    return pdfeature.new_feature(body, "PartDesign::FeaturePython", "Deform", PointDeform, tr("变形", "Deform"),
                                 {"Point": V(point), "Direction": V(direction), "Distance": float(distance),
                                  "Radius": float(radius)})


def make_dome(body, feat, sub, height):
    return pdfeature.new_feature(body, "PartDesign::FeatureAdditivePython", "Dome", Dome, tr("圆顶", "Dome"),
                                 {"Face": (feat, [sub]), "Height": float(height)})


def make_wrap(body, sketch, feat, sub, mode="Emboss", thickness=1.0):
    typ = "PartDesign::FeatureSubtractivePython" if mode == "Deboss" else (
        "PartDesign::FeatureAdditivePython" if mode == "Emboss" else "PartDesign::FeaturePython")
    o = pdfeature.new_feature(body, typ, "Wrap", Wrap, tr("包覆", "Wrap"),
                              {"Sketch": sketch, "Face": (feat, [sub]), "Mode": mode, "Thickness": float(thickness)})
    _hide([sketch])
    return o


# ---------------------------------------------------------------- 命令
def _sel_face():
    """选中的一个面：(实体里的特征, 子元素名, 面, 点)。"""
    import FreeCADGui as Gui

    for s in Gui.Selection.getSelectionEx("", 0):
        for sub, pt in zip(s.SubElementNames or [], s.PickedPoints or [None] * len(s.SubElementNames or [])):
            leaf = sub.split(".")[-1]
            if not leaf.startswith("Face"):
                continue
            try:
                o = s.Object.getSubObjectList(sub)[-1]
            except Exception:
                o = s.Object
            if o.TypeId == "PartDesign::Body":
                o = o.Tip
            return o, leaf, o.Shape.getElement(leaf), pt
    return None


def _sel_sketch():
    import FreeCADGui as Gui

    for o in Gui.Selection.getSelection():
        if o.TypeId == "Sketcher::SketchObject" or getattr(o, "WQType", "") == "WQSketchText":
            return o
    return None


class DomeCommand:
    def GetResources(self):
        return {"MenuText": tr("圆顶", "Dome"),
                "ToolTip": tr("选一个圆形 / 椭圆平面：鼓起球冠", "Select a circular or elliptical planar face: add a dome")}

    def IsActive(self):
        s = _sel_face()
        return bool(s is not None and len(s[2].Edges) == 1)

    def Activated(self):
        o, leaf, _f, _p = _sel_face()
        vals = pdfeature.ASK["numbers"](tr("圆顶", "Dome"), [(tr("高度", "Height"), 5.0, "mm", 0.001, 1e5)])
        if vals is None:
            return None
        return make_dome(pdfeature.body_of(o), o, leaf, vals[0])


class WrapCommand:
    def GetResources(self):
        return {"MenuText": tr("包覆", "Wrap"),
                "ToolTip": tr("选草图和圆柱面：轮廓绕到圆柱面上，凸起 / 凹进 / 划线",
                              "Select a sketch and a cylindrical face: emboss, deboss or scribe")}

    def IsActive(self):
        import Part

        s = _sel_face()
        return bool(s is not None and isinstance(s[2].Surface, Part.Cylinder) and _sel_sketch() is not None)

    def Activated(self):
        o, leaf, _f, _p = _sel_face()
        sk = _sel_sketch()
        vals = pdfeature.ASK["numbers"](tr("包覆", "Wrap"),
                                        [(tr("方式（0 凸起 / 1 凹进 / 2 划线）", "Mode (0 emboss / 1 deboss / 2 scribe)"),
                                          0.0, "", 0, 2),
                                         (tr("厚度", "Thickness"), 1.0, "mm", 0.001, 1e4)])
        if vals is None:
            return None
        mode = ["Emboss", "Deboss", "Scribe"][int(round(vals[0]))]
        return make_wrap(pdfeature.body_of(o), sk, o, leaf, mode, vals[1])


class FlexCommand:
    def GetResources(self):
        return {"MenuText": tr("弯曲", "Flex"),
                "ToolTip": tr("整个实体沿最长的方向：折弯、扭转、锥削、伸展", "Bend, twist, taper or stretch the body")}

    def IsActive(self):
        b = pdfeature.active_body()
        return b is not None and b.Tip is not None

    def Activated(self):
        b = pdfeature.active_body()
        vals = pdfeature.ASK["numbers"](tr("弯曲", "Flex"),
                                        [(tr("方式（0 折弯 / 1 扭转 / 2 锥削 / 3 伸展）",
                                             "Mode (0 bend / 1 twist / 2 taper / 3 stretch)"), 0.0, "", 0, 3),
                                         (tr("角度（度）或比例", "Angle (deg) or factor"), 90.0, "", -1e4, 1e4)])
        if vals is None:
            return None
        mode = ["Bend", "Twist", "Taper", "Stretch"][int(round(vals[0]))]
        return make_flex(b, mode, vals[1])


class DeformCommand:
    def GetResources(self):
        return {"MenuText": tr("变形", "Deform"),
                "ToolTip": tr("在面上点一点：沿法向拉出 d，半径 R 内平滑跟着动",
                              "Click a point on a face: pull it out along the normal, smoothly within radius R")}

    def IsActive(self):
        return _sel_face() is not None

    def Activated(self):
        o, _leaf, face, pt = _sel_face()
        body = pdfeature.body_of(o)
        p = V(pt) if pt is not None else face.CenterOfMass
        inv = global_placement(body).inverse()
        p = inv.multVec(p)
        uvp = face.Surface.parameter(p)
        n = face.normalAt(*uvp)
        vals = pdfeature.ASK["numbers"](tr("变形", "Deform"),
                                        [(tr("距离", "Distance"), 10.0, "mm", -1e5, 1e5),
                                         (tr("影响半径", "Radius"), 30.0, "mm", 0.001, 1e5)])
        if vals is None:
            return None
        return make_point_deform(body, p, n, vals[0], vals[1])
