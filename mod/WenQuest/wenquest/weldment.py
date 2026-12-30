"""焊件（细则-对标SW-6，对标表 8.1、8.2）：结构构件、拐角、剪裁 / 延伸、焊缝、切割清单。

- 结构构件：一组草图线 + 一种型材 → 每条线一根杆（一个实体）。型材截面放法：截面的 Y（高）沿草图平面的法向，
  X（宽）在草图平面里；“穿透点”决定截面上哪一点落在线上；可绕杆转角度、可镜像。
- 拐角：两条线首尾相接处——斜接（按两根杆方向的角平分面切）、对接 1（两根里长的那根到头，短的切齐；一样长按先列的）、
  对接 2（反过来）。
  只连一根的线端平切。
- 剪裁 / 延伸：杆的一端剪到或延伸到一个平面（另一根杆的侧面、底面……）；“贴面”沿那个平面切，“平切”垂直杆切。
- 焊缝：两根杆相接处的一条直边，按焊脚尺寸做角焊缝（三角形截面，沿边长）。
- 切割清单：焊件里所有杆按“型材 + 长度 + 两端切角”归组；焊缝单列（条数、总长）；存成电子表格，模型改了跟着改。
"""

import math

import FreeCAD

from . import profiles
from .i18n import tr
from .fcapi import global_placement, is_geo

V = FreeCAD.Vector
TOL = 1e-6
CORNERS = ["Miter", "Butt1", "Butt2"]
CORNER_NAMES = {"Miter": ("斜接", "Miter"), "Butt1": ("对接 1（长的到头）", "Butt 1 (longer runs through)"),
                "Butt2": ("对接 2（短的到头）", "Butt 2 (shorter runs through)")}
PIERCE = ["Center", "TopLeft", "TopCenter", "TopRight", "MiddleLeft", "MiddleRight", "BottomLeft", "BottomCenter",
          "BottomRight"]
MEMBER_TYPES = ("WQStructuralMember", "WQTrimExtend")


# ---------------------------------------------------------------- 几何小工具
def _unit(v):
    return V(v).normalize()


def _perp_basis(n):
    n = _unit(n)
    a = V(1, 0, 0) if abs(n.x) < 0.9 else V(0, 1, 0)
    u = _unit(a - n * a.dot(n))
    return u, n.cross(u)


def cut_halfspace(shape, point, normal, size):
    """去掉 (x − point)·normal > 0 那一侧。"""
    import Part

    u, v = _perp_basis(normal)
    n = _unit(normal)
    corner = point - u * size - v * size
    pl = Part.makePlane(2 * size, 2 * size, corner, n, u)
    return shape.cut(pl.extrude(n * size))


def extent(face, point, w):
    """面（已放到全局）在方向 w 上离 point 最远多少（圆边按圆算，不离散）。"""
    w = _unit(w)
    best = -1e30
    for e in face.Edges:
        c = e.Curve
        if c.__class__.__name__ == "Circle":
            a = _unit(c.Axis)
            k = math.sqrt(max(0.0, 1 - a.dot(w) ** 2))
            best = max(best, (c.Location - point).dot(w) + c.Radius * k)
        else:
            for vx in e.Vertexes:
                best = max(best, (vx.Point - point).dot(w))
    return best


def frame(start, end, normal, angle=0.0, mirror=False):
    """杆的截面坐标系：原点在 start，Z 沿杆，Y 沿草图法向（垂直杆的部分），X = Y × Z。返回 Placement。"""
    z = _unit(end - start)
    n = V(normal)
    y = n - z * n.dot(z)
    if y.Length < 1e-9:
        y = V(1, 0, 0) - z * z.x
        if y.Length < 1e-9:
            y = V(0, 1, 0) - z * z.y
    y = _unit(y)
    x = y.cross(z)
    if mirror:
        x = -x
    rot = FreeCAD.Rotation(x, y, z, "ZYX")
    if angle:
        rot = rot.multiply(FreeCAD.Rotation(V(0, 0, 1), angle))
    return FreeCAD.Placement(start, rot)


def pierce_offset(face, pierce):
    """穿透点在截面局部坐标里的位置（外框的中心 / 四角 / 边中点）。"""
    bb = face.BoundBox
    xs = {"Left": bb.XMin, "Center": (bb.XMin + bb.XMax) / 2, "Right": bb.XMax}
    ys = {"Top": bb.YMax, "Middle": (bb.YMin + bb.YMax) / 2, "Bottom": bb.YMin}
    if pierce == "Center":
        return V(xs["Center"], ys["Middle"], 0)
    for yk in ("Top", "Middle", "Bottom"):
        if pierce.startswith(yk):
            return V(xs[pierce[len(yk):]], ys[yk], 0)
    raise ValueError(pierce)


def section(prof, plc, pierce="Center"):
    """型材截面放到全局：截面局部的穿透点落在 plc 的原点上。"""
    f = profiles.face(prof)
    f.translate(-pierce_offset(f, pierce))
    return f.transformed(plc.toMatrix())


# ---------------------------------------------------------------- 结构构件
def member_lines(links):
    """[(草图, [边名…])] → [(起点, 终点, 草图法向)]；没给边名就用草图里所有直线。"""
    out = []
    for obj, subs in links:
        sh = obj.Shape
        n = global_placement(obj).Rotation.multVec(V(0, 0, 1)) if is_geo(obj) else V(0, 0, 1)
        subs = [s for s in (subs or []) if s]
        edges = [sh.getElement(s) for s in subs if s.startswith("Edge")] if subs else list(sh.Edges)
        for e in edges:
            if e.Curve.__class__.__name__ not in ("Line", "LineSegment"):
                continue
            out.append((e.Vertexes[0].Point, e.Vertexes[-1].Point, n))
    return out


def _joints(lines):
    """每条线两端各连着哪条线（只认正好两条线交于一点的拐角）：{(i, 端 0/1): (j, 端)}。"""
    ends = []
    for i, (a, b, _n) in enumerate(lines):
        ends.append((i, 0, a))
        ends.append((i, 1, b))
    out = {}
    for i, k, p in ends:
        hit = [(j, m) for j, m, q in ends if j != i and (q - p).Length < TOL]
        if len(hit) == 1:
            out[(i, k)] = hit[0]
    return out


def build_members(prof, lines, corner="Miter", pierce="Center", angle=0.0, mirror=False):
    """[(实体, Placement)]：一条线一根杆，拐角按 corner 处理。Placement 是截面外框中心的坐标系（Z 沿杆）。"""
    import Part

    f0 = profiles.face(prof)
    dim = max(f0.BoundBox.XLength, f0.BoundBox.YLength)
    plcs = [frame(a, b, n, angle, mirror) for a, b, n in lines]
    secs = [section(prof, plc, pierce) for plc in plcs]
    joints = _joints(lines)
    total = sum((b - a).Length for a, b, _n in lines) + 10 * dim
    big = 10 * total
    out = []
    for i, (a, b, _n) in enumerate(lines):
        z = _unit(b - a)
        L = (b - a).Length
        ext = 2 * dim
        sec = secs[i].copy()
        sec.translate(-z * ext)
        solid = sec.extrude(z * (L + 2 * ext))
        for k, (q, o) in enumerate(((a, -z), (b, z))):  # 端点、往外的方向
            j = joints.get((i, k))
            if j is None:
                solid = cut_halfspace(solid, q, o, big)
                continue
            jj, jk = j
            ja, jb, _jn = lines[jj]
            u_other = _unit((jb - ja) if jk == 0 else (ja - jb))  # 从拐点沿另一根杆往外
            u_self = -o  # 从拐点沿本杆往里
            if corner == "Miter":
                nrm = u_other - u_self  # 角平分面法向：指向另一根杆那边
                if nrm.Length < 1e-9:
                    solid = cut_halfspace(solid, q, o, big)
                else:
                    solid = cut_halfspace(solid, q, nrm, big)
                continue
            # 对接 1：两根里长的那根到头（一样长按先列的）；对接 2：短的那根到头
            li, lj = L, (jb - ja).Length
            longer = li > lj + TOL or (abs(li - lj) <= TOL and i < jj)
            first = longer if corner == "Butt1" else not longer
            other_sec = _section_at(prof, lines[jj], plcs[jj], q, pierce)
            if first:  # 到头：到另一根杆的外侧
                s = extent(other_sec, q, o)
            else:  # 切齐：到另一根杆朝着本杆这一侧
                s = -extent(other_sec, q, -o)
            solid = cut_halfspace(solid, q + o * s, o, big)
        # 存的坐标系把穿透点的偏移算进去：截面外框中心在原点（剪裁 / 延伸按“中心”放截面就对得上）
        off = pierce_offset(f0, pierce)
        out.append((solid, plcs[i].multiply(FreeCAD.Placement(-off, FreeCAD.Rotation()))))
    return out


def _section_at(prof, line, plc, q, pierce):
    """杆 line 在点 q（它的一个端点）处的截面。"""
    p2 = FreeCAD.Placement(q, plc.Rotation)
    return section(prof, p2, pierce)


def measure(solid, plc):
    """杆的长度（沿杆的最大投影长）和两端切角（端面法向和杆轴的夹角，平切 0°、斜接 45°）。"""
    z = plc.Rotation.multVec(V(0, 0, 1))
    o = plc.Base
    ts = []
    for e in solid.Edges:
        if e.Curve.__class__.__name__ == "Line":
            ts += [(vx.Point - o).dot(z) for vx in e.Vertexes]
        else:
            ts += [(p - o).dot(z) for p in e.discretize(Deflection=1e-4)]
    t0, t1 = min(ts), max(ts)
    ends = {0: [], 1: []}
    for f in solid.Faces:
        if f.Surface.__class__.__name__ != "Plane":
            continue
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        if abs(n.dot(z)) < 1e-9:
            continue
        c = (f.CenterOfMass - o).dot(z)
        ends[0 if abs(c - t0) < abs(c - t1) else 1].append(math.degrees(math.acos(min(1.0, abs(n.dot(z))))))
    ang = [round(max(ends[k]) if ends[k] else 0.0, 4) for k in (0, 1)]
    return t1 - t0, ang


class StructuralMember:
    TYPE = "WQStructuralMember"

    def __init__(self, obj, links, prof):
        obj.addProperty("App::PropertyLinkSubList", "Path", "Member", "草图（或草图里的线）")
        obj.Path = [(o, list(s) if s else [""]) for o, s in links]  # 空的子元素表要写成 [""]，否则整条被丢掉
        obj.addProperty("App::PropertyString", "Profile", "Member", "型材（BIM 型材表里的名字）").Profile = prof["name"]
        obj.addProperty("App::PropertyString", "ProfileCategory", "Member", "型材分类").ProfileCategory = prof["category"]
        obj.addProperty("App::PropertyEnumeration", "Corner", "Member", "拐角处理").Corner = CORNERS
        obj.addProperty("App::PropertyEnumeration", "Pierce", "Member", "穿透点").Pierce = PIERCE
        obj.addProperty("App::PropertyAngle", "Rotation", "Member", "截面绕杆转").Rotation = 0.0
        obj.addProperty("App::PropertyBool", "Mirror", "Member", "截面镜像").Mirror = False
        _result_props(obj)
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def execute(self, obj):
        import Part

        prof = profiles.find(obj.Profile, obj.ProfileCategory or None)
        lines = member_lines([(o, list(s)) for o, s in obj.Path])
        mem = build_members(prof, lines, obj.Corner, obj.Pierce, obj.Rotation.Value, obj.Mirror)
        _store(obj, [m[0] for m in mem], [m[1] for m in mem], [obj.Profile] * len(mem))

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _result_props(obj):
    obj.addProperty("App::PropertyPlacementList", "MemberFrames", "Result", "每根杆的截面坐标系")
    obj.addProperty("App::PropertyStringList", "MemberProfiles", "Result", "每根杆的型材")
    obj.addProperty("App::PropertyFloatList", "MemberLengths", "Result", "每根杆的长度 mm")
    obj.addProperty("App::PropertyStringList", "MemberAngles", "Result", "每根杆两端切角（度）")
    for p in ("MemberFrames", "MemberProfiles", "MemberLengths", "MemberAngles"):
        obj.setEditorMode(p, 1)


def _store(obj, solids, plcs, profs):
    import Part

    lens, angs = [], []
    for s, p in zip(solids, plcs):
        L, a = measure(s, p)
        lens.append(L)
        angs.append("{:g}/{:g}".format(*a))
    obj.MemberFrames = plcs
    obj.MemberProfiles = profs
    obj.MemberLengths = lens
    obj.MemberAngles = angs
    obj.Shape = Part.makeCompound(solids)


def structural_member(doc, links, prof, corner="Miter", pierce="Center", rotation=0.0, mirror=False):
    obj = doc.addObject("Part::FeaturePython", "StructuralMember")
    StructuralMember(obj, links, prof)
    obj.Corner, obj.Pierce, obj.Rotation, obj.Mirror = corner, pierce, rotation, mirror
    obj.Label = tr("结构构件 ", "Structural Member ") + prof["name"]
    if FreeCAD.GuiUp:
        obj.ViewObject.Proxy = 0
        for o, _s in links:
            o.ViewObject.Visibility = False
    doc.recompute()
    return obj


# ---------------------------------------------------------------- 剪裁 / 延伸
class TrimExtend:
    TYPE = "WQTrimExtend"

    def __init__(self, obj, base, index, boundary):
        obj.addProperty("App::PropertyLink", "Base", "Trim", "杆所在的结构构件（或上一次剪裁）").Base = base
        obj.addProperty("App::PropertyInteger", "Member", "Trim", "第几根杆（从 0 数）").Member = index
        obj.addProperty("App::PropertyLinkSub", "Boundary", "Trim", "边界平面").Boundary = boundary
        obj.addProperty("App::PropertyEnumeration", "Mode", "Trim", "贴面：沿边界面切；平切：垂直杆切，切在最先碰到边界面的地方（不重叠）")
        obj.Mode = ["Face", "Square"]
        _result_props(obj)
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def execute(self, obj):
        base = obj.Base
        solids = list(base.Shape.Solids)
        plcs = list(base.MemberFrames)
        profs = list(base.MemberProfiles)
        i = obj.Member
        bobj, bsub = obj.Boundary
        bface = bobj.Shape.getElement(bsub[0])
        if bface.Surface.__class__.__name__ != "Plane":
            raise ValueError(tr("边界要选一个平面", "Boundary must be a planar face"))
        pp = bface.Surface.Position if hasattr(bface.Surface, "Position") else bface.CenterOfMass
        pn = _unit(bface.normalAt(*bface.Surface.parameter(bface.CenterOfMass)))
        solids[i] = trim_extend(solids[i], plcs[i], profiles.find(profs[i]), pp, pn, obj.Mode)
        _store(obj, solids, plcs, profs)

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def trim_extend(solid, plc, prof, pp, pn, mode="Face"):
    """把杆的一端剪到 / 延伸到平面 (pp, pn)。改离平面近的那一端；另一端不动。"""
    z = plc.Rotation.multVec(V(0, 0, 1))
    o = plc.Base
    if abs(z.dot(pn)) < 1e-9:
        raise ValueError(tr("杆和边界面平行，碰不到", "Member is parallel to the boundary"))
    t_hit = (pp - o).dot(pn) / z.dot(pn)  # 杆轴和平面的交点
    ts = [(vx.Point - o).dot(z) for vx in solid.Vertexes] or [0.0]
    t0, t1 = min(ts), max(ts)
    sign = 1.0 if abs(t_hit - t1) <= abs(t_hit - t0) else -1.0  # 改哪一端：+1 末端，-1 起端
    keep_t = t0 if sign > 0 else t1
    size = 10 * (abs(t1 - t0) + abs(t_hit - keep_t) + 1000)
    side = pn if (o + z * keep_t - pp).dot(pn) < 0 else -pn  # 要去掉的一侧（不含保留端的那侧）
    # 延伸部分：从原来那一端往外，截面拉到过平面
    sec = section(prof, FreeCAD.Placement(o, plc.Rotation))
    end_t = t1 if sign > 0 else t0
    f0 = profiles.face(prof)
    dim = max(f0.BoundBox.XLength, f0.BoundBox.YLength)
    far_t = t_hit + sign * (2 * dim + abs(t_hit - end_t))
    a, b = (end_t, far_t) if sign > 0 else (far_t, end_t)
    if b > a:
        ext = sec.copy()
        ext.translate(z * a)
        piece = ext.extrude(z * (b - a))
        solid = solid.fuse(piece).removeSplitter()
    if mode == "Face":
        return cut_halfspace(solid, pp, side, size).removeSplitter()
    # 平切：垂直杆切，切在截面最先碰到平面的位置（杆和边界不重叠，斜面那边留出焊缝的空）
    sec_hit = section(prof, FreeCAD.Placement(o + z * t_hit, plc.Rotation))
    reach = [((pp - p).dot(pn)) / z.dot(pn) for p in [vx.Point for vx in sec_hit.Vertexes]] or [0.0]
    t_cut = t_hit + (min(reach) if sign > 0 else max(reach))
    return cut_halfspace(solid, o + z * t_cut, z * sign, size).removeSplitter()


def trim_extend_member(base, index, boundary_obj, boundary_sub, mode="Face"):
    doc = base.Document
    obj = doc.addObject("Part::FeaturePython", "TrimExtend")
    TrimExtend(obj, base, index, (boundary_obj, [boundary_sub]))
    obj.Mode = mode
    obj.Label = tr("剪裁 / 延伸", "Trim / Extend")
    if FreeCAD.GuiUp:
        obj.ViewObject.Proxy = 0
        base.ViewObject.Visibility = False
    if hasattr(base, "ShapeMaterial"):
        obj.ShapeMaterial = base.ShapeMaterial
    doc.recompute()
    return obj


# ---------------------------------------------------------------- 焊缝
def leaves(doc):
    """焊件里“最后”的杆对象（没被剪裁 / 延伸当底的）。"""
    objs = [o for o in doc.Objects if getattr(o, "WQType", "") in MEMBER_TYPES]
    used = {o.Base.Name for o in objs if getattr(o, "WQType", "") == TrimExtend.TYPE and o.Base}
    return [o for o in objs if o.Name not in used]


def member_of_point(doc, p, exclude=None):
    out = []
    import Part

    v = Part.Vertex(p)
    for o in leaves(doc):
        for k, s in enumerate(o.Shape.Solids):
            if exclude is not None and (o.Name, k) == exclude:
                continue
            if s.distToShape(v)[0] < 1e-6:
                out.append((o, k, s))
    return out


def weld_bead_shape(doc, obj, edge_name, size):
    """角焊缝：obj 上的一条直边（两根杆相接处），焊脚 size。"""
    import Part

    e = obj.Shape.getElement(edge_name)
    if e.Curve.__class__.__name__ != "Line":
        raise ValueError(tr("焊缝这一轮只做直边", "Weld beads need a straight edge"))
    p0, p1 = e.Vertexes[0].Point, e.Vertexes[-1].Point
    ed = _unit(p1 - p0)
    mid = (p0 + p1) * 0.5
    own = [(k, s) for k, s in enumerate(obj.Shape.Solids) if s.distToShape(Part.Vertex(mid))[0] < 1e-6]
    if not own:
        raise ValueError(edge_name)
    k1, s1 = own[0]
    # 另一根杆上，过这条边的平面
    f2 = None
    for o, k, s in member_of_point(doc, mid, exclude=(obj.Name, k1)):
        for f in s.Faces:
            if f.Surface.__class__.__name__ != "Plane":
                continue
            n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
            if abs(n.dot(ed)) < 1e-9 and abs((mid - f.CenterOfMass).dot(n)) < 1e-6 and f.isInside(mid, 1e-6, True):
                f2 = f
                break
        if f2:
            break
    if f2 is None:
        raise ValueError(tr("这条边不在两根杆相接的地方", "Edge is not on a joint between two members"))
    n2 = _unit(f2.normalAt(*f2.Surface.parameter(f2.CenterOfMass)))
    f1 = None
    for f in s1.Faces:
        if f.Surface.__class__.__name__ != "Plane":
            continue
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        if abs(abs(n.dot(n2)) - 1) < 1e-9 or abs(n.dot(ed)) > 1e-9:
            continue
        if abs((mid - f.CenterOfMass).dot(n)) < 1e-6 and f.isInside(mid, 1e-6, True):
            f1 = f
            break
    if f1 is None:
        raise ValueError(edge_name)
    n1 = _unit(f1.normalAt(*f1.Surface.parameter(f1.CenterOfMass)))
    d1 = _unit(n2 - n1 * n2.dot(n1) - ed * n2.dot(ed))  # 沿杆 1 的面、离开边
    d2 = _unit(n1 - n2 * n1.dot(n2) - ed * n1.dot(ed))  # 沿杆 2 的面、离开杆 1
    tri = Part.Face(Part.makePolygon([p0, p0 + d1 * size, p0 + d2 * size, p0]))
    return tri.extrude(p1 - p0), (p1 - p0).Length


class WeldBead:
    TYPE = "WQWeldBead"

    def __init__(self, obj, edges, size):
        obj.addProperty("App::PropertyLinkSubList", "Edges", "Weld", "两根杆相接处的边").Edges = edges
        obj.addProperty("App::PropertyLength", "Size", "Weld", "焊脚尺寸").Size = size
        obj.addProperty("App::PropertyFloatList", "BeadLengths", "Result", "每条焊缝长 mm")
        obj.setEditorMode("BeadLengths", 1)
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def execute(self, obj):
        import Part

        shapes, lens = [], []
        for o, subs in obj.Edges:
            for s in subs:
                sh, L = weld_bead_shape(obj.Document, o, s, obj.Size.Value)
                shapes.append(sh)
                lens.append(L)
        obj.BeadLengths = lens
        obj.Shape = Part.makeCompound(shapes)

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def weld_bead(doc, edges, size):
    obj = doc.addObject("Part::FeaturePython", "WeldBead")
    WeldBead(obj, edges, size)
    obj.Label = tr("角焊缝", "Fillet Weld")
    if FreeCAD.GuiUp:
        obj.ViewObject.Proxy = 0
        obj.ViewObject.ShapeColor = (0.75, 0.45, 0.2)
    doc.recompute()
    return obj


# ---------------------------------------------------------------- 切割清单
def _density(obj):
    from .drawing import material_of

    _n, rho = material_of(obj)
    return rho  # kg/mm³ 或 None


def cut_list(doc):
    """[{profile, length, angles, qty, unit_kg (或 None)}]（按型材、长度排）和焊缝 (条数, 总长)。"""
    groups = {}
    for o in leaves(doc):
        rho = _density(o)
        for k, s in enumerate(o.Shape.Solids):
            L = round(o.MemberLengths[k], 2)
            ang = o.MemberAngles[k]
            a = sorted(float(x) for x in ang.split("/"))
            key = (o.MemberProfiles[k], L, round(a[0], 2), round(a[1], 2))
            g = groups.setdefault(key, {"profile": key[0], "length": L, "angles": (key[2], key[3]), "qty": 0,
                                        "unit_kg": None, "volume": s.Volume})
            g["qty"] += 1
            if rho is not None:
                g["unit_kg"] = s.Volume * rho
    rows = sorted(groups.values(), key=lambda g: (g["profile"], -g["length"]))
    welds = [L for o in doc.Objects if getattr(o, "WQType", "") == WeldBead.TYPE for L in o.BeadLengths]
    return rows, (len(welds), sum(welds))


def header():
    return [tr("序号", "No."), tr("型材", "Profile"), tr("长度 mm", "Length mm"), tr("切角 1", "Angle 1"),
            tr("切角 2", "Angle 2"), tr("数量", "Qty"), tr("单重 kg", "Unit kg"), tr("总重 kg", "Total kg")]


class CutList:
    """切割清单：依赖焊件里的杆和焊缝，重算时重写电子表格。"""

    TYPE = "WQCutList"

    def __init__(self, obj, sheet):
        obj.addProperty("App::PropertyLink", "Table", "CutList", "切割清单表").Table = sheet
        obj.addProperty("App::PropertyLinkList", "Members", "CutList", "焊件里的杆和焊缝（跟着它们重算）")
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def execute(self, obj):
        doc = obj.Document
        obj.Members = leaves(doc) + [o for o in doc.Objects if getattr(o, "WQType", "") == WeldBead.TYPE]
        rows, (nw, lw) = cut_list(doc)
        sh = obj.Table
        sh.clearAll()
        for c, h in zip("ABCDEFGH", header()):
            sh.set("{}1".format(c), h)
        r = 2
        for i, g in enumerate(rows, 1):
            unknown = tr("未知", "unknown")
            vals = [str(i), g["profile"], "{:.2f}".format(g["length"]), "{:g}°".format(g["angles"][0]),
                    "{:g}°".format(g["angles"][1]), str(g["qty"]),
                    "{:.3f}".format(g["unit_kg"]) if g["unit_kg"] is not None else unknown,
                    "{:.3f}".format(g["unit_kg"] * g["qty"]) if g["unit_kg"] is not None else unknown]
            for c, v in zip("ABCDEFGH", vals):
                sh.set("{}{}".format(c, r), "'" + v)
            r += 1
        if nw:
            sh.set("A{}".format(r), "'" + tr("焊缝", "Welds"))
            sh.set("B{}".format(r), "'" + tr("{} 条，总长 {:.2f} mm", "{} beads, total {:.2f} mm").format(nw, lw))
        sh.recompute()

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make_cut_list(doc):
    for o in doc.Objects:
        if getattr(o, "WQType", "") == CutList.TYPE:
            doc.recompute()
            return o
    sheet = doc.addObject("Spreadsheet::Sheet", "CutListTable")
    sheet.Label = tr("切割清单表", "Cut List Table")
    obj = doc.addObject("App::FeaturePython", "CutList")
    CutList(obj, sheet)
    obj.Label = tr("切割清单", "Cut List")
    doc.recompute()
    return obj


def cut_list_rows(sheet):
    """读回表（测试、工程图用）：[[格…]]。"""
    out = []
    r = 1
    while True:
        try:
            a = sheet.getContents("A{}".format(r))
        except Exception:
            a = ""
        if not a:
            break
        out.append([sheet.getContents("{}{}".format(c, r)).lstrip("'") for c in "ABCDEFGH"])
        r += 1
    return out


def cut_list_to_page(page, cutlist, x=None, y=None):
    """工程图里放切割清单表（TechDraw 的电子表格视图）。"""
    doc = page.Document
    v = doc.addObject("TechDraw::DrawViewSpreadsheet", "CutListView")
    page.addView(v)
    v.Source = cutlist.Table
    rows = cut_list_rows(cutlist.Table)
    v.CellEnd = "H{}".format(max(1, len(rows)))
    if x is not None:
        v.X, v.Y = x, y
    v.Label = tr("切割清单", "Cut List")
    doc.recompute()
    return v


# ---------------------------------------------------------------- 命令
def ask_member():
    """型材（类型 → 标准 → 规格）+ 拐角 + 穿透点 + 转角。返回 dict 或 None。测试里替换 ASK["member"]。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    dlg = W.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(tr("结构构件", "Structural Member"))
    lay = W.QFormLayout(dlg)
    kind, cat, size, corner, pierce = W.QComboBox(), W.QComboBox(), W.QComboBox(), W.QComboBox(), W.QComboBox()
    rot = W.QDoubleSpinBox()
    rot.setRange(-360, 360)
    rot.setSuffix(" °")
    mirror = W.QCheckBox(tr("截面镜像", "Mirror profile"))
    for k, z, e in profiles.kinds():
        kind.addItem(tr(z, e), k)
    for c in CORNERS:
        corner.addItem(tr(*CORNER_NAMES[c]), c)
    for p in PIERCE:
        pierce.addItem(p, p)
    note = W.QLabel(tr("型材来自 FreeCAD 自带的 BIM 型材表；截面无圆角，重量略大于实际。",
                       "Profiles from FreeCAD's BIM table; no fillets, so weights are slightly high."))
    note.setWordWrap(True)
    for lab, w in ((tr("类型", "Type"), kind), (tr("标准", "Standard"), cat), (tr("规格", "Size"), size),
                   (tr("拐角", "Corner"), corner), (tr("穿透点", "Pierce point"), pierce), (tr("转角", "Rotation"), rot)):
        lay.addRow(lab, w)
    lay.addRow(mirror)
    lay.addRow(note)

    def fill_cat():
        cat.clear()
        cat.addItems(profiles.categories(kind.currentData()))
        fill_size()

    def fill_size():
        size.clear()
        if kind.currentData() and cat.currentText():
            size.addItems(profiles.sizes(kind.currentData(), cat.currentText()))

    kind.currentIndexChanged.connect(lambda *_a: fill_cat())
    cat.currentIndexChanged.connect(lambda *_a: fill_size())
    fill_cat()
    bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    ask_member.dialog = dlg
    ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
    if not ok or not size.currentText():
        return None
    return {"profile": profiles.find(size.currentText(), cat.currentText()), "corner": corner.currentData(),
            "pierce": pierce.currentData(), "rotation": rot.value(), "mirror": mirror.isChecked()}


def _ask_number(title, label, value, unit):
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    v, ok = W.QInputDialog.getDouble(Gui.getMainWindow(), title, "{} ({})".format(label, unit), value, 0.0, 1e6, 3)
    return v if ok else None


def _ask_mode():
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    items = [tr("贴面（沿边界面切）", "Face (cut along the boundary)"),
             tr("平切（垂直杆切，不重叠）", "Square (perpendicular, no overlap)")]
    s, ok = W.QInputDialog.getItem(Gui.getMainWindow(), tr("剪裁 / 延伸", "Trim / Extend"), tr("切法", "Cut"), items, 0,
                                   False)
    return (["Face", "Square"][items.index(s)]) if ok else None


ASK = {"member": ask_member, "number": _ask_number, "mode": _ask_mode}


def _solid_index(obj, sub):
    import Part

    el = obj.Shape.getElement(sub)
    p = el.CenterOfMass if hasattr(el, "CenterOfMass") else el.Point
    for k, s in enumerate(obj.Shape.Solids):
        if s.distToShape(Part.Vertex(p))[0] < 1e-6:
            return k
    return None


class StructuralMemberCommand:
    def GetResources(self):
        return {"MenuText": tr("结构构件", "Structural Member"),
                "ToolTip": tr("选草图（或草图里的几条线）：选型材，每条线生成一根杆；拐角斜接或对接",
                              "Select sketches or sketch lines: pick a profile; one member per line")}

    def IsActive(self):
        import FreeCADGui as Gui

        return any(s.Object.TypeId == "Sketcher::SketchObject" for s in Gui.Selection.getSelectionEx())

    def Activated(self):
        import FreeCADGui as Gui

        links = [(s.Object, [n for n in s.SubElementNames if n.startswith("Edge")])
                 for s in Gui.Selection.getSelectionEx() if s.Object.TypeId == "Sketcher::SketchObject"]
        a = ASK["member"]()
        if not a:
            return
        doc = links[0][0].Document
        doc.openTransaction(tr("结构构件", "Structural Member"))
        structural_member(doc, links, a["profile"], a["corner"], a["pierce"], a["rotation"], a["mirror"])
        doc.commitTransaction()


class TrimExtendCommand:
    def GetResources(self):
        return {"MenuText": tr("剪裁 / 延伸", "Trim / Extend"),
                "ToolTip": tr("先选要改的杆（点它的一个面），再选边界平面（另一根杆的面或零件的面）：杆端剪到或延伸到边界",
                              "Pick the member, then a planar boundary face")}

    def _pick(self):
        import FreeCADGui as Gui

        picks = [(s.Object, n) for s in Gui.Selection.getSelectionEx() for n in s.SubElementNames]
        if len(picks) < 2 or getattr(picks[0][0], "WQType", "") not in MEMBER_TYPES:
            return None
        return picks[0], picks[-1]

    def IsActive(self):
        return self._pick() is not None

    def Activated(self):
        (mobj, msub), (bobj, bsub) = self._pick()
        k = _solid_index(mobj, msub)
        mode = ASK["mode"]()
        if k is None or not mode:
            return
        trim_extend_member(mobj, k, bobj, bsub, mode)


class WeldBeadCommand:
    def GetResources(self):
        return {"MenuText": tr("焊缝", "Weld Bead"),
                "ToolTip": tr("选两根杆相接处的直边：按焊脚尺寸做角焊缝", "Select joint edges: fillet weld bead")}

    def IsActive(self):
        import FreeCADGui as Gui

        return any(getattr(s.Object, "WQType", "") in MEMBER_TYPES and any(n.startswith("Edge") for n in s.SubElementNames)
                   for s in Gui.Selection.getSelectionEx())

    def Activated(self):
        import FreeCADGui as Gui

        edges = [(s.Object, [n for n in s.SubElementNames if n.startswith("Edge")]) for s in Gui.Selection.getSelectionEx()
                 if getattr(s.Object, "WQType", "") in MEMBER_TYPES]
        a = ASK["number"](tr("焊缝", "Weld Bead"), tr("焊脚尺寸", "Leg size"), 4.0, "mm")
        if a:
            weld_bead(edges[0][0].Document, edges, a)


class CutListCommand:
    def GetResources(self):
        return {"MenuText": tr("切割清单", "Cut List"),
                "ToolTip": tr("焊件里的杆按型材、长度、切角归组，列数量和重量；焊缝单列。模型改了跟着改",
                              "Group members by profile, length and end cuts")}

    def IsActive(self):
        doc = FreeCAD.ActiveDocument
        return doc is not None and bool(leaves(doc))

    def Activated(self):
        cl = make_cut_list(FreeCAD.ActiveDocument)
        if FreeCAD.GuiUp:
            import FreeCADGui as Gui

            from . import WORKBENCH

            before = Gui.activeWorkbench().name()
            cl.Table.ViewObject.doubleClicked()
            # 打开电子表格窗口时 FreeCAD 会切到“电子表格”工作台，问渠命令区就没了，切回三维视图也回不来
            # （12-11 录帮助第 23 课查出）：原来在问渠里就切回问渠
            if before == WORKBENCH and Gui.activeWorkbench().name() != WORKBENCH:
                Gui.activateWorkbench(WORKBENCH)
        return cl


class CutListDrawingCommand:
    def GetResources(self):
        return {"MenuText": tr("切割清单表", "Cut List Table"),
                "ToolTip": tr("工程图里放切割清单（先选一张图纸；没选就新建一张）", "Place the cut list on a drawing")}

    def IsActive(self):
        doc = FreeCAD.ActiveDocument
        return doc is not None and bool(leaves(doc))

    def Activated(self):
        import os

        import FreeCADGui as Gui

        doc = FreeCAD.ActiveDocument
        cl = make_cut_list(doc)
        pages = [o for o in Gui.Selection.getSelection() if o.TypeId == "TechDraw::DrawPage"]
        if not pages:  # 在工程图窗口里点（第二十一轮：工程图页“表格”下拉）：放在当前图纸上
            from . import drawing

            p = drawing.active_page()
            if p is not None and p.Document is doc:
                pages = [p]
        if pages:
            page = pages[0]
        else:
            page = doc.addObject("TechDraw::DrawPage", "CutListPage")
            tm = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
            tm.Template = os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Templates", "ISO",
                                       "A4_Landscape_blank.svg")
            page.Template = tm
            doc.recompute()
        return cut_list_to_page(page, cl, 150, 120)


def register():
    import FreeCADGui as Gui

    Gui.addCommand("WQ_StructuralMember", StructuralMemberCommand())
    Gui.addCommand("WQ_TrimExtend", TrimExtendCommand())
    Gui.addCommand("WQ_WeldBead", WeldBeadCommand())
    Gui.addCommand("WQ_CutList", CutListCommand())
    Gui.addCommand("WQ_CutListDrawing", CutListDrawingCommand())
