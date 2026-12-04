"""求解器原生的高级配合（细则-对标SW-3b）：只限距离、只限夹角、对称（双向）、宽度、路径、线性耦合。

问渠 CAD 的求解器补丁（patches/ondsel、patches/30-wq3b-*）认识装配“配合”组里带 WQMateType 属性的对象：
- LimitDistance：Reference1、2 两个面，只给求解器“距离上下限”（不建滑动配合，零件其他方向照样能动）。
- LimitAngle：Reference1、2 两个面，只给“两面法向夹角上下限”（不要求转动配合）。
- Symmetric：Reference1 对称面，Reference2、3 两个面（位置关于对称面对称、法向镜像）；拖哪个都行。
- Width：Reference1、2 槽的两个面，Reference3、4 凸台的两个面，凸台在槽里居中。
- LinearCoupler：Reference1 零件 A 上沿移动方向的边（或法向沿移动方向的面），Reference2 A 的参考零件；
  Reference3、4 同样给 B；B 相对参考件走的距离 = Ratio × A 走的距离。
- Path：Reference1 零件上的点（顶点或圆边的圆心），Reference2 路径（一条或几条相连的边）；
  点沿曲线走；PathDrive 时按沿路径距离 PathDistance 驱动；FollowPath 时零件的 z 方向跟着切线。
这些对象不是 FreeCAD 的配合（没有 setJointConnectors），官方 FreeCAD 打开文件时不认识、不求解，也不会把它们
当成别的配合乱解。
"""

import math

import FreeCAD

from . import mates
from .i18n import tr

V = FreeCAD.Vector
KINDS = ("LimitDistance", "LimitAngle", "Symmetric", "Width", "LinearCoupler", "Path")
NREFS = {"LimitDistance": 2, "LimitAngle": 2, "Symmetric": 3, "Width": 4, "LinearCoupler": 4, "Path": 2}
NAMES = {"LimitDistance": ("限制距离", "Limit Distance"), "LimitAngle": ("限制角度", "Limit Angle"),
         "Symmetric": ("对称", "Symmetric"), "Width": ("宽度", "Width"),
         "LinearCoupler": ("线性耦合", "Linear Coupler"), "Path": ("路径配合", "Path Mate")}
PATH_TOL = 1e-4  # 路径取点：分段三次曲线和 OCCT 曲线的偏差上限（mm）


def supported():
    """这个问渠 CAD 的求解器认不认识原生高级配合（打了 3b 补丁的才认识）。"""
    try:
        import AssemblyApp

        return bool(getattr(AssemblyApp, "WQ_MATES", 0))
    except ImportError:
        return False


def is_mate(obj):
    return obj is not None and hasattr(obj, "WQMateType")


def mates_of(asm):
    return [o for o in mates.joint_group(asm).Group if is_mate(o)]


# ---------------------------------------------------------------- 对象
class WQMateObject:
    """装配“配合”组里的问渠高级配合。没有 setJointConnectors：FreeCAD 自己的配合流程不碰它。"""

    def __init__(self, obj, kind):
        obj.Proxy = self
        obj.addProperty("App::PropertyString", "WQMateType", "WenQuest", "Mate type").WQMateType = kind
        obj.setEditorMode("WQMateType", 1)
        obj.addProperty("App::PropertyBool", "Suppressed", "WenQuest", "Suppressed")
        for i in range(1, NREFS[kind] + 1):
            obj.addProperty("App::PropertyXLinkSubHidden", "Reference%d" % i, "WenQuest", "Reference")
            obj.addProperty("App::PropertyPlacement", "Placement%d" % i, "WenQuest", "Coordinate system of the reference")
            obj.setEditorMode("Placement%d" % i, 1)
        if kind == "LimitDistance":
            obj.addProperty("App::PropertyFloat", "LengthMin", "WenQuest", "Minimum distance (mm)")
            obj.addProperty("App::PropertyFloat", "LengthMax", "WenQuest", "Maximum distance (mm)")
        elif kind == "LimitAngle":
            obj.addProperty("App::PropertyFloat", "AngleMin", "WenQuest", "Minimum angle (deg)")
            obj.addProperty("App::PropertyFloat", "AngleMax", "WenQuest", "Maximum angle (deg)")
        elif kind == "LinearCoupler":
            obj.addProperty("App::PropertyFloat", "Ratio", "WenQuest", "B travel / A travel").Ratio = 1.0
        elif kind == "Path":
            for name in ("PathS", "PathP", "PathT"):
                obj.addProperty("App::PropertyFloatList", name, "WenQuest", "Path samples")
                obj.setEditorMode(name, 2)
            obj.addProperty("App::PropertyBool", "PathClosed", "WenQuest", "Closed path")
            obj.setEditorMode("PathClosed", 1)
            obj.addProperty("App::PropertyFloat", "PathLength", "WenQuest", "Path length (mm)")
            obj.setEditorMode("PathLength", 1)
            obj.addProperty("App::PropertyBool", "PathDrive", "WenQuest", "Drive along the path")
            obj.addProperty("App::PropertyFloat", "PathDistance", "WenQuest", "Distance along the path (mm)")
            obj.addProperty("App::PropertyBool", "FollowPath", "WenQuest", "Part z follows the tangent")

    def onChanged(self, obj, prop):
        if prop in ("LengthMin", "LengthMax", "AngleMin", "AngleMax", "Ratio", "PathDrive", "PathDistance",
                    "FollowPath", "Suppressed") and getattr(self, "_ready", False):
            asm = _assembly_of_mate(obj)
            if asm is not None:
                asm.solve()

    def onDocumentRestored(self, obj):
        self._ready = True

    def dumps(self):
        return None

    def loads(self, state):
        self._ready = True
        return None


class ViewProviderWQMate:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        import os

        here = os.path.dirname(os.path.dirname(__file__))
        icon = os.path.join(here, "icons", "WQMate.svg")
        return icon if os.path.exists(icon) else ""

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _assembly_of_mate(obj):
    for p in obj.InList:
        for q in p.InList:
            if q.TypeId == "Assembly::AssemblyObject":
                return q
    return mates.assembly_of(obj.Document)


# ---------------------------------------------------------------- 坐标系
def _element(ref):
    import UtilsAssembly

    obj = UtilsAssembly.getObject(ref)
    name = UtilsAssembly.getElementName(ref[1][0])
    return obj, (obj.Shape.getElement(name) if obj is not None and name else None)


def jcs(ref, face_only=False):
    """引用的坐标系（相对所在对象，同 FreeCAD 配合）：面 → 面中心、z = 法向；直线边 → 中点、z = 边方向；
    圆边 → 圆心、z = 轴；顶点 → 顶点。"""
    import UtilsAssembly

    obj, el = _element(ref)
    if el is not None and el.ShapeType == "Edge" and "Line" in el.Curve.TypeId:
        p0, p1 = el.Vertexes[0].Point, el.Vertexes[-1].Point
        inv = obj.Placement.inverse()
        mid, d = inv.multVec((p0 + p1) * 0.5), inv.Rotation.multVec(p1 - p0)
        return FreeCAD.Placement(mid, FreeCAD.Rotation(V(0, 0, 1), d))
    return UtilsAssembly.findPlacement(ref, True)


def world(ref, plc):
    import UtilsAssembly

    return UtilsAssembly.getJcsGlobalPlc(plc, ref)


def _flip(plc):
    """坐标系转 180°（绕 x）：z 反向。"""
    return plc.multiply(FreeCAD.Placement(V(), FreeCAD.Rotation(V(1, 0, 0), 180)))


def _set_refs(obj, refs):
    for i, r in enumerate(refs, 1):
        setattr(obj, "Reference%d" % i, [r[0], r[1]])


def _new(asm, kind, refs, label=None):
    import FreeCADGui

    doc = asm.Document
    obj = doc.addObject("App::FeaturePython", "WQMate")
    WQMateObject(obj, kind)
    if FreeCAD.GuiUp and FreeCADGui.ActiveDocument is not None:
        ViewProviderWQMate(obj.ViewObject)
    mates.joint_group(asm).addObject(obj)
    obj.Label = label or tr("问渠{}", "WQ {}").format(tr(*NAMES[kind]))
    _set_refs(obj, refs)
    for i, r in enumerate(refs, 1):
        setattr(obj, "Placement%d" % i, jcs(r))
    return obj


def _done(asm, obj):
    obj.Proxy._ready = True
    asm.solve()
    asm.Document.recompute()
    return obj


# ---------------------------------------------------------------- 各种配合
def limit_distance(asm, ref1, ref2, dmin, dmax):
    """只限距离：第二个面到第一个面（沿第一个面的法向，指向第二个面那边为正）的距离在 [dmin, dmax]。"""
    obj = _new(asm, "LimitDistance", [ref1, ref2])
    w1, w2 = world(ref1, obj.Placement1), world(ref2, obj.Placement2)
    if w1.Rotation.multVec(V(0, 0, 1)).dot(w2.Base - w1.Base) < 0:
        obj.Placement1 = _flip(obj.Placement1)
    obj.LengthMin, obj.LengthMax = min(dmin, dmax), max(dmin, dmax)
    _clamp_into_range(asm, obj)
    return _done(asm, obj)


def signed_distance(obj):
    w1, w2 = world(obj.Reference1, obj.Placement1), world(obj.Reference2, obj.Placement2)
    return w1.Rotation.multVec(V(0, 0, 1)).dot(w2.Base - w1.Base)


def angle_between(obj):
    w1, w2 = world(obj.Reference1, obj.Placement1), world(obj.Reference2, obj.Placement2)
    c = w1.Rotation.multVec(V(0, 0, 1)).dot(w2.Rotation.multVec(V(0, 0, 1)))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _clamp_into_range(asm, obj):
    """建好时零件不在范围里：沿第一个面的法向挪进来（拖动时求解器才管上下限，求解一次不会挪）。"""
    import UtilsAssembly

    d = signed_distance(obj)
    target = min(max(d, obj.LengthMin), obj.LengthMax)
    if abs(target - d) < 1e-12:
        return
    part = UtilsAssembly.getMovingPart(obj.Reference2)
    if part is None or asm.isPartGrounded(part):
        return
    n = world(obj.Reference1, obj.Placement1).Rotation.multVec(V(0, 0, 1))
    plc = part.Placement
    plc.Base = plc.Base + n * (target - d)
    part.Placement = plc


def limit_angle(asm, ref1, ref2, amin, amax):
    """只限夹角：两面法向的夹角（0–180°）在 [amin, amax]。"""
    obj = _new(asm, "LimitAngle", [ref1, ref2])
    obj.AngleMin, obj.AngleMax = min(amin, amax), max(amin, amax)
    return _done(asm, obj)


def symmetric(asm, plane_ref, ref1, ref2):
    return _done(asm, _new(asm, "Symmetric", [plane_ref, ref1, ref2]))


def width(asm, groove_refs, tab_refs):
    return _done(asm, _new(asm, "Width", list(groove_refs) + list(tab_refs)))


def linear_coupler(asm, a_ref, a_base, b_ref, b_base, ratio):
    """A、B 的移动方向取 a_ref、b_ref（直线边的方向或平面的法向）；参考件上放一个和它重合的坐标系。"""
    import UtilsAssembly

    obj = _new(asm, "LinearCoupler", [a_ref, a_base, b_ref, b_base])
    for k, (r, base) in enumerate(((a_ref, a_base), (b_ref, b_base))):
        w = world(r, getattr(obj, "Placement%d" % (2 * k + 1)))
        setattr(obj, "Placement%d" % (2 * k + 2), UtilsAssembly.getGlobalPlacement(base).inverse() * w)
    obj.Ratio = float(ratio)
    return _done(asm, obj)


def path(asm, point_ref, path_refs, drive=None, follow=False):
    """路径配合。path_refs：路径上的一条或几条边（同一个对象上、首尾相连）。drive：沿路径距离（mm）或 None。"""
    obj = _new(asm, "Path", [point_ref, path_refs[0]])
    obj.Placement2 = FreeCAD.Placement()  # 曲线取点用对象自己的坐标
    if len(path_refs) > 1:  # 几条边：存在 Reference2 的子元素里，取点时连起来
        subs = [r[1][0] for r in path_refs]
        obj.Reference2 = [path_refs[0][0], subs]
    sample_path(obj)
    if follow:
        obj.FollowPath = True
        _turn_to_tangent(asm, obj)
    if drive is not None:
        obj.PathDrive, obj.PathDistance = True, float(drive)
    return _done(asm, obj)


def _path_edges(obj):
    """路径的边（所在对象自己的坐标），按首尾相连排好；返回 (边列表, 是否闭合)。"""
    import Part
    import UtilsAssembly

    ref = obj.Reference2
    o = UtilsAssembly.getObject([ref[0], [ref[1][0]]])
    inv = o.Placement.inverse()
    edges = []
    for sub in dict.fromkeys(ref[1]):  # 一条边时引用里同一个子元素写两遍（FreeCAD 配合的格式）
        name = UtilsAssembly.getElementName(sub)
        e = o.Shape.getElement(name) if name else None
        if e is not None and e.ShapeType == "Edge":
            e = e.copy()
            e.transformShape(inv.toMatrix())
            edges.append(e)
    if not edges:
        raise ValueError(tr("路径要选边", "Select edges for the path"))
    if len(edges) > 1:
        edges = Part.__sortEdges__(edges)
    w = Part.Wire(edges) if len(edges) > 1 else None
    closed = bool(w.isClosed()) if w is not None else bool(edges[0].isClosed())
    return edges, closed


def sample_path(obj):
    """按弧长等距取点和单位切线，间距逐次减半，直到分段三次曲线和 OCCT 曲线在段中点的偏差 < PATH_TOL。"""
    edges, closed = _path_edges(obj)
    total = sum(e.Length for e in edges)
    n = max(16, int(total / 2.0) + 1)
    for _ in range(12):
        S, P, T = _samples(edges, n)
        if _max_midpoint_error(edges, S, P, T) < PATH_TOL:
            break
        n *= 2
    else:
        raise ValueError(tr("路径取点达不到精度", "Path sampling did not reach the accuracy"))
    obj.PathS, obj.PathP, obj.PathT = S, P, T
    obj.PathClosed, obj.PathLength = closed, total


def _point_at(edges, s):
    """弧长 s 处的点和单位切线（边已排好）。"""
    for e in edges:
        if s <= e.Length + 1e-12 or e is edges[-1]:
            u = e.getParameterByLength(max(0.0, min(s, e.Length)))
            t = e.tangentAt(u)
            return e.valueAt(u), t * (1.0 / t.Length)
        s -= e.Length


def _samples(edges, n_total):
    S, P, T = [], [], []
    acc = 0.0
    for k, e in enumerate(edges):
        m = max(2, int(round(n_total * e.Length / sum(x.Length for x in edges))))
        for i in range(0 if k == 0 else 1, m + 1):
            s = e.Length * i / m
            u = e.getParameterByLength(s)
            p, t = e.valueAt(u), e.tangentAt(u)
            t = t * (1.0 / t.Length)
            S.append(acc + s)
            P += [p.x, p.y, p.z]
            T += [t.x, t.y, t.z]
        acc += e.Length
    return S, P, T


def _hermite(S, P, T, i, x):
    h = S[i + 1] - S[i]
    x2, x3 = x * x, x * x * x
    h00, h10, h01, h11 = 2 * x3 - 3 * x2 + 1, x3 - 2 * x2 + x, -2 * x3 + 3 * x2, x3 - x2
    return V(*[h00 * P[3 * i + c] + h10 * h * T[3 * i + c] + h01 * P[3 * i + 3 + c] + h11 * h * T[3 * i + 3 + c]
               for c in range(3)])


def _max_midpoint_error(edges, S, P, T):
    err = 0.0
    for i in range(len(S) - 1):
        q, _t = _point_at(edges, 0.5 * (S[i] + S[i + 1]))
        err = max(err, (_hermite(S, P, T, i, 0.5) - q).Length)
    return err


def _turn_to_tangent(asm, obj):
    """跟随路径：建好时先把零件转到位（零件的 z 对着最近点的切线），免得求解从 90° 外开始。"""
    import UtilsAssembly

    part = UtilsAssembly.getMovingPart(obj.Reference1)
    if part is None or asm.isPartGrounded(part):
        return
    p_world = world(obj.Reference1, obj.Placement1)
    cframe = world(obj.Reference2, obj.Placement2)
    q = cframe.inverse().multVec(p_world.Base)
    S, P, T = obj.PathS, obj.PathP, obj.PathT
    best = min(range(len(S)), key=lambda i: (V(P[3 * i], P[3 * i + 1], P[3 * i + 2]) - q).Length)
    t_world = cframe.Rotation.multVec(V(T[3 * best], T[3 * best + 1], T[3 * best + 2]))
    z_now = p_world.Rotation.multVec(V(0, 0, 1))
    if z_now.dot(t_world) < 0:
        t_world = t_world * -1
    turn = FreeCAD.Rotation(z_now, t_world)
    pivot = p_world.Base
    plc = part.Placement
    part.Placement = FreeCAD.Placement(pivot, turn).multiply(FreeCAD.Placement(pivot * -1, FreeCAD.Rotation())).multiply(plc)


def refresh(asm):
    """零件改了形状：重算各配合的坐标系和路径取点（引用的元素没变，位置、方向可能变了）。"""
    changed = False
    for obj in mates_of(asm):
        kind = obj.WQMateType
        try:
            if kind == "LinearCoupler":
                continue  # 参考件上的坐标系是建配合时定的，不跟着形状变
            n = NREFS[kind]
            for i in range(1, n + 1):
                if kind == "Path" and i == 2:
                    continue
                ref = getattr(obj, "Reference%d" % i)
                new = jcs(ref)
                old = getattr(obj, "Placement%d" % i)
                if kind == "LimitDistance" and i == 1 and old.Rotation.multVec(V(0, 0, 1)).dot(
                        new.Rotation.multVec(V(0, 0, 1))) < 0:
                    new = _flip(new)
                if not new.isSame(old, 1e-9):
                    setattr(obj, "Placement%d" % i, new)
                    changed = True
            if kind == "Path":
                old = list(obj.PathS)
                sample_path(obj)
                changed = changed or list(obj.PathS) != old
        except Exception as e:  # 引用的元素没了：提示，不中断
            FreeCAD.Console.PrintWarning("{}: {}\n".format(obj.Label, e))
    return changed


# ---------------------------------------------------------------- 第三轮的宽度、对称换成原生
def migrate(asm):
    """第三轮用“距离配合 + 程序重算”做的宽度、对称，换成求解器原生的（位置不变）。返回换了几个。"""
    if not supported():
        return 0
    n = 0
    for j in list(mates._joints(asm)):
        data = mates.mate_data(j)
        if not data or data.get("kind") not in ("width", "symmetric"):
            continue
        refs = [mates.ref_of(asm, asm, p) for p in data.get("faces", [])]
        if None in refs:
            continue
        label = j.Label
        asm.Document.removeObject(j.Name)
        if data["kind"] == "width" and len(refs) == 4:
            width(asm, refs[:2], refs[2:]).Label = label
        elif data["kind"] == "symmetric" and len(refs) == 3:
            symmetric(asm, refs[0], refs[1], refs[2]).Label = label
        n += 1
    return n
