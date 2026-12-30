"""高级配合（细则-对标SW-3 第 3 步，对标表 5.3；SolidWorks 的“高级配合”）：限制距离、限制角度、宽度、对称。

FreeCAD 1.1 的装配求解器（OndselSolver）有滑动、圆柱配合的移动限位和转动、圆柱配合的转角限位（拖动时生效），
没有宽度、对称配合。问渠这样做：
- 限制距离：选两个平行的平面。两个零件之间已有滑动或圆柱配合、且滑动方向垂直于这两个面时，把“两面距离在
  [最小, 最大]”换算成那个配合的移动限位；没有这样的配合就新建一个滑动配合（滑动方向 = 第一个面的法向）。
- 限制角度：选两个平面。两个零件之间已有转动或圆柱配合、两面都平行于转轴时，把“两面夹角在 [最小, 最大]”
  换算成那个配合的转角限位；没有就提示先建转动配合（转轴定不下来，不乱建）。
- 宽度：选槽的两个面、再选凸台的两个面，凸台在槽里居中：建一个“距离”配合（槽面 1 到凸台面），
  距离 = (槽宽 − 凸台宽) / 2，由程序按几何算；零件尺寸改了，重算时跟着改。
- 对称：选对称面、再选两个零件上的面，两个面关于对称面对称：建一个“距离”配合（对称面到第二个面），
  距离 = 第一个面到对称面的距离，第一个零件挪了就跟着改（第一个面是主动、第二个面跟着走）。
宽度、对称配合在配合属性里记着“问渠宽度 / 问渠对称”和所用的面（WQMate），不冒充求解器原生配合。
"""

import json

import FreeCAD

from .i18n import tr
from .fcapi import global_placement

V = FreeCAD.Vector
TAG = "WQMate"


# ---------------------------------------------------------------- 引用与几何
def assembly_of(doc):
    for o in doc.Objects:
        if o.TypeId == "Assembly::AssemblyObject":
            return o
    return None


def ref_of(asm, root, sub):
    """选择（根对象 + 子路径）→ FreeCAD 配合用的引用 [零件, [元素, 元素]]。"""
    import UtilsAssembly

    comp, new_sub = UtilsAssembly.getComponentReference(asm, root, sub)
    if comp is None:
        return None
    return [comp, [new_sub, new_sub]]


def ref_path(asm, ref):
    """引用 → 装配体下的子路径（"零件.Face6"），存盘用。"""
    comp, subs = ref
    return _comp_path(asm, comp) + subs[0]


def _comp_path(asm, comp):
    def walk(container, prefix):
        for o in getattr(container, "Group", []):
            if o is comp:
                return prefix + o.Name + "."
            target = o.getLinkedObject(True) if hasattr(o, "getLinkedObject") else o
            if target is not None and target.TypeId in ("Assembly::AssemblyObject", "App::Part"):
                r = walk(target, prefix + o.Name + ".")
                if r:
                    return r
        return None

    r = walk(asm, "") or comp.Name + "."
    walk = None  # 拆掉递归闭包的自引用环（同 interference.items_of）
    return r


def face_world(asm, path):
    """装配体下的子路径 → 世界坐标下的面。"""
    import Part

    f = Part.getShape(asm, path, needSubElement=True, transform=True)
    f = f.copy()
    f.transformShape(global_placement(asm).toMatrix())
    return f


def plane_of(face):
    """平面的 (中心, 单位法向)；不是平面返回 None。法向是面的外法向（朝向材料外）。"""
    try:
        surf = face.Surface
        if "Plane" not in surf.TypeId:
            return None
    except Exception:
        return None
    u0, u1, v0, v1 = face.ParameterRange
    n = face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
    return face.CenterOfMass, FreeCAD.Vector(n).normalize()


def _parallel(n1, n2, tol=1e-6):
    return abs(abs(n1.dot(n2)) - 1.0) < tol


def plane_gap(f1, f2):
    """两个平行平面之间的距离。"""
    c1, n1 = plane_of(f1)
    c2, n2 = plane_of(f2)
    if not _parallel(n1, n2):
        raise ValueError(tr("两个面不平行", "The faces are not parallel"))
    return abs((c2 - c1).dot(n1))


# ---------------------------------------------------------------- 配合
def _f(q):
    """FreeCAD 的量（Quantity）或数 → float（mm、度）。"""
    return float(q.Value) if hasattr(q, "Value") else float(q)


def joint_group(asm):
    import UtilsAssembly

    return UtilsAssembly.getJointGroup(asm)


def _joints(asm):
    jg = joint_group(asm)
    return [j for j in jg.Group if hasattr(j, "JointType") and hasattr(j, "Reference1")]


def _moving(ref):
    import UtilsAssembly

    return UtilsAssembly.getMovingPart(ref)


def joints_between(asm, ref1, ref2, types):
    """两个零件之间已有的某几类配合。"""
    p1, p2 = _moving(ref1), _moving(ref2)
    out = []
    for j in _joints(asm):
        if j.JointType not in types or getattr(j, "Suppressed", False):
            continue
        a, b = _moving(j.Reference1), _moving(j.Reference2)
        if {a, b} == {p1, p2}:
            out.append(j)
    return out


def new_joint(asm, type_name, ref1, ref2, label=None):
    import JointObject

    jg = joint_group(asm)
    j = jg.newObject("App::FeaturePython", "Joint")
    JointObject.Joint(j, JointObject.JointTypes.index(type_name))
    if FreeCAD.GuiUp and getattr(j, "ViewObject", None) is not None:
        JointObject.ViewProviderJoint(j.ViewObject)
    if label:
        j.Label = label
    j.Proxy.setJointConnectors(j, [ref1, ref2])
    return j


def _jcs(j, k):
    import UtilsAssembly

    ref = j.Reference1 if k == 0 else j.Reference2
    plc = j.Placement1 if k == 0 else j.Placement2
    return UtilsAssembly.getJcsGlobalPlc(plc, ref)


def joint_offset(j):
    """配合现在的移动量 s（第二个坐标系原点沿第一个坐标系 z 的位置）和转角 φ（度，绕第一个 z，第一个 x 到第二个 x）。"""
    import math

    p1, p2 = _jcs(j, 0), _jcs(j, 1)
    z1 = p1.Rotation.multVec(V(0, 0, 1))
    x1 = p1.Rotation.multVec(V(1, 0, 0))
    y1 = p1.Rotation.multVec(V(0, 1, 0))
    x2 = p2.Rotation.multVec(V(1, 0, 0))
    s = (p2.Base - p1.Base).dot(z1)
    phi = math.degrees(math.atan2(x2.dot(y1), x2.dot(x1)))
    return s, phi, z1


def _signed(asm, path1, path2):
    f1, f2 = face_world(asm, path1), face_world(asm, path2)
    c1, n1 = plane_of(f1)
    c2, n2 = plane_of(f2)
    return (c2 - c1).dot(n1), n1, n2


def limit_distance(asm, ref1, ref2, dmin, dmax):
    """限制距离：两平行平面之间的距离限在 [dmin, dmax]。返回 (配合, 新建了没有)。"""
    path1, path2 = ref_path(asm, ref1), ref_path(asm, ref2)
    if plane_of(face_world(asm, path1)) is None or plane_of(face_world(asm, path2)) is None:
        raise ValueError(tr("限制距离要选两个平面", "Select two planar faces"))
    d, n1, n2 = _signed(asm, path1, path2)
    if not _parallel(n1, n2):
        raise ValueError(tr("两个面不平行", "The faces are not parallel"))
    if dmin > dmax:
        dmin, dmax = dmax, dmin
    j = None
    for cand in joints_between(asm, ref1, ref2, ("Slider", "Cylindrical")):
        _s, _phi, z1 = joint_offset(cand)
        if _parallel(z1, n1):
            j = cand
            break
    created = False
    if j is None:
        j = new_joint(asm, "Slider", ref1, ref2, tr("限制距离", "Limit distance"))
        created = True
        d, n1, n2 = _signed(asm, path1, path2)
    s, _phi, z1 = joint_offset(j)
    if _moving(j.Reference1) is _moving(ref2):  # 配合的第二个零件是 ref1 那边：移动方向反过来
        k = -z1.dot(n1)
    else:
        k = z1.dot(n1)
    sigma = 1.0 if d >= 0 else -1.0
    s_a = s + (sigma * dmin - d) / k
    s_b = s + (sigma * dmax - d) / k
    j.EnableLengthMin = j.EnableLengthMax = True
    j.LengthMin, j.LengthMax = min(s_a, s_b), max(s_a, s_b)
    _tag(j, "limit_distance", [path1, path2], {"min": dmin, "max": dmax})
    _clamp_length(asm, j)
    return j, created


def limit_angle(asm, ref1, ref2, amin, amax):
    """限制角度：两平面的夹角（度，绕已有转动 / 圆柱配合的转轴量，带方向）限在 [amin, amax]。返回配合。"""
    import math

    path1, path2 = ref_path(asm, ref1), ref_path(asm, ref2)
    p1, p2 = plane_of(face_world(asm, path1)), plane_of(face_world(asm, path2))
    if p1 is None or p2 is None:
        raise ValueError(tr("限制角度要选两个平面", "Select two planar faces"))
    n1, n2 = p1[1], p2[1]
    j = None
    for cand in joints_between(asm, ref1, ref2, ("Revolute", "Cylindrical")):
        _s, _phi, z1 = joint_offset(cand)
        if abs(z1.dot(n1)) < 1e-6 and abs(z1.dot(n2)) < 1e-6:
            j = cand
            break
    if j is None:
        raise LookupError(tr("这两个零件之间先要有一个转动（或圆柱）配合，转轴和两个面都平行",
                             "Create a revolute (or cylindrical) joint between the two parts first"))
    _s, phi, z1 = joint_offset(j)
    theta = math.degrees(math.atan2(n1.cross(n2).dot(z1), n1.dot(n2)))  # 绕转轴，面 1 法向到面 2 法向
    k = 1.0 if _moving(j.Reference2) is _moving(ref2) else -1.0  # 第二个零件转 +φ，面 2 法向也转 +φ
    if amin > amax:
        amin, amax = amax, amin
    a = phi + (amin - theta) / k
    b = phi + (amax - theta) / k
    j.EnableAngleMin = j.EnableAngleMax = True
    j.AngleMin, j.AngleMax = min(a, b), max(a, b)
    _tag(j, "limit_angle", [path1, path2], {"min": amin, "max": amax})
    return j


def _clamp_length(asm, j):
    """零件现在不在限位里：沿滑动方向挪进来（求解器只在拖动时管限位）。"""
    s, _phi, z1 = joint_offset(j)
    target = min(max(s, _f(j.LengthMin)), _f(j.LengthMax))
    if abs(target - s) < 1e-9:
        return
    import UtilsAssembly

    part = UtilsAssembly.getMovingPart(j.Reference2)
    sign = 1.0
    if asm.isPartGrounded(part):
        part = UtilsAssembly.getMovingPart(j.Reference1)
        sign = -1.0
    part.Placement = FreeCAD.Placement(z1 * ((target - s) * sign), FreeCAD.Rotation()).multiply(part.Placement)
    asm.solve()


def _tag(j, kind, paths, extra=None):
    if not hasattr(j, TAG):
        j.addProperty("App::PropertyString", TAG, "WenQuest", "问渠高级配合：类型和所用的面")
        j.setEditorMode(TAG, 1)
    data = {"kind": kind, "faces": paths}
    data.update(extra or {})
    setattr(j, TAG, json.dumps(data, ensure_ascii=False))


def mate_data(j):
    try:
        return json.loads(getattr(j, TAG, "") or "{}")
    except ValueError:
        return {}


def width_value(asm, groove1, groove2, tab1, tab2):
    return (plane_gap(face_world(asm, groove1), face_world(asm, groove2))
            - plane_gap(face_world(asm, tab1), face_world(asm, tab2))) / 2.0


def _facing(asm, g1, t_paths):
    """凸台两个面里和槽面 1 相对（法向相反）的那个。"""
    _c, ng = plane_of(face_world(asm, g1))
    for t in t_paths:
        _c2, nt = plane_of(face_world(asm, t))
        if nt.dot(ng) < -0.5:
            return t
    return t_paths[0]


def width_mate(asm, groove_refs, tab_refs):
    """宽度：凸台在槽里居中。groove_refs、tab_refs 各两个面。返回配合。"""
    g = [ref_path(asm, r) for r in groove_refs]
    t = [ref_path(asm, r) for r in tab_refs]
    for p in g + t:
        if plane_of(face_world(asm, p)) is None:
            raise ValueError(tr("宽度配合要选平面", "Width mate needs planar faces"))
    value = width_value(asm, g[0], g[1], t[0], t[1])
    if value < -1e-9:
        raise ValueError(tr("凸台比槽宽，放不进去", "The tab is wider than the groove"))
    t1 = _facing(asm, g[0], t)
    t2 = t[1] if t1 == t[0] else t[0]
    r_t1 = tab_refs[t.index(t1)]
    install()
    j = new_joint(asm, "Distance", groove_refs[0], r_t1, tr("宽度", "Width"))
    j.Distance = value
    _tag(j, "width", [g[0], g[1], t1, t2])
    asm.solve()
    return j


def symmetric_mate(asm, plane_ref, ref1, ref2):
    """对称：ref1、ref2 两个面关于 plane_ref 对称（ref1 主动，ref2 跟着）。返回配合。"""
    s, p1, p2 = ref_path(asm, plane_ref), ref_path(asm, ref1), ref_path(asm, ref2)
    for p in (s, p1, p2):
        if plane_of(face_world(asm, p)) is None:
            raise ValueError(tr("对称配合要选平面", "Symmetric mate needs planar faces"))
    install()
    j = new_joint(asm, "Distance", plane_ref, ref2, tr("对称", "Symmetric"))
    _tag(j, "symmetric", [s, p1, p2])
    update(asm, [j])
    return j


def symmetric_value(asm, s, p1, p2):
    """对称面到第二个面的距离值：和第一个面到对称面的距离一样大、在另一边（按距离配合的正负号约定）。"""
    cs, ns = plane_of(face_world(asm, s))
    c1, _n1 = plane_of(face_world(asm, p1))
    c2, _n2 = plane_of(face_world(asm, p2))
    d1 = (c1 - cs).dot(ns)  # 第一个面在对称面哪一边、多远
    side2 = (c2 - cs).dot(ns)
    return d1, side2


def update(asm, joints=None):
    """宽度、对称配合：按现在的几何重算距离值。返回改了的配合。"""
    changed = []
    for j in joints if joints is not None else _joints(asm):
        data = mate_data(j)
        kind = data.get("kind")
        try:
            if kind == "width":
                v = width_value(asm, *data["faces"])
            elif kind == "symmetric":
                d1, _side2 = symmetric_value(asm, *data["faces"])
                v = _distance_for_side(j, asm, data["faces"][0], -d1)
            else:
                continue
        except Exception:
            continue
        cur = _f(j.Distance)
        if abs(cur - v) > 1e-7:
            j.Distance = v
            changed.append(j)
    if changed:
        asm.solve()
    return changed


def _distance_for_side(j, asm, s_path, signed_target):
    """距离配合的值 → 第二个面落在对称面法向上 signed_target 的位置。FreeCAD 的平面距离配合：距离沿第一个面
    （对称面）的坐标系 z 量；对称面坐标系的 z 可能和面的外法向同向或反向，这里换算一下。"""
    _cs, ns = plane_of(face_world(asm, s_path))
    p1 = _jcs(j, 0)
    z1 = p1.Rotation.multVec(V(0, 0, 1))
    return signed_target * (1.0 if z1.dot(ns) >= 0 else -1.0)


# ---------------------------------------------------------------- 自动重算
class _Updater:
    """文档重算完、零件挪了以后：宽度、对称配合按几何重算距离值。"""

    def __init__(self):
        self.busy = False

    def _run(self, doc):
        if self.busy:
            return
        asm = assembly_of(doc)
        if asm is None:
            return
        from . import nativemates

        if nativemates.supported():
            # 3b：宽度、对称在求解器里；第三轮的旧配合换成原生的，零件形状改了重算坐标系和路径
            self.busy = True
            try:
                nativemates.migrate(asm)
                if nativemates.mates_of(asm) and nativemates.refresh(asm):
                    asm.solve()
            finally:
                self.busy = False
            return
        if not any(mate_data(j).get("kind") in ("width", "symmetric") for j in _joints(asm)):
            return
        self.busy = True
        try:
            update(asm)
        finally:
            self.busy = False

    def _later(self, doc):
        try:
            if doc.Name not in FreeCAD.listDocuments():
                return
        except Exception:  # 文档已关
            return
        self._run(doc)

    def slotRecomputedDocument(self, doc):
        self._run(doc)

    def slotChangedObject(self, obj, prop):
        if prop != "Placement" or self.busy:
            return
        try:
            doc = obj.Document
        except Exception:
            return
        if obj.TypeId.startswith("Assembly::") or not hasattr(obj, "LinkedObject"):
            return
        try:
            from PySide import QtCore

            QtCore.QTimer.singleShot(0, lambda d=doc: self._later(d))
        except Exception:
            self._run(doc)


class _RecomputeOnly(_Updater):
    """打了 3b 补丁的求解器：宽度、对称在求解器里，拖动不用这边跟；只听“文档重算完”。
    不挂“每个属性改动”的通知——那个通知每改一次属性就进一次 Python，服务器上三次崩在它里面
    （垃圾回收时 GIL 不在：bench 48349656082、48442333314、48446027398 都崩在第四轮那段）。"""

    slotChangedObject = None


_UPDATER = None


def install():
    global _UPDATER
    if _UPDATER is None:
        from . import nativemates

        _UPDATER = _RecomputeOnly() if nativemates.supported() else _Updater()
        FreeCAD.addDocumentObserver(_UPDATER)


# ---------------------------------------------------------------- 命令
def _selected_refs():
    import FreeCADGui as Gui

    doc = FreeCAD.ActiveDocument
    asm = assembly_of(doc) if doc else None
    sel = Gui.Selection.getSelectionEx("", 0)
    # 文档里有几个装配时，用选中的那个（不是文档里第一个）
    picked = [s.Object for s in sel if s.Object.TypeId == "Assembly::AssemblyObject"]
    if picked:
        asm = picked[0]
    refs = []
    if asm is None:
        return None, refs
    for s in sel:
        for sub in s.SubElementNames:
            r = ref_of(asm, s.Object, sub)
            if r is not None:
                refs.append(r)
    return asm, refs


def _message(text):
    try:
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        import FreeCADGui as Gui

        QtWidgets.QMessageBox.information(Gui.getMainWindow(), tr("高级配合", "Advanced Mate"), text)
    except Exception:
        FreeCAD.Console.PrintMessage(text + "\n")


def _ask_range(title, unit, now):
    """问最小、最大值：返回 (最小, 最大) 或 None。"""
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = QtWidgets.QFormLayout(dlg)
    lay.addRow(QtWidgets.QLabel(tr("现在：{:.3f} {}", "Now: {:.3f} {}").format(now, unit)))
    lo, hi = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
    for w, v in ((lo, now), (hi, now)):
        w.setDecimals(3)
        w.setRange(-1e6, 1e6)
        w.setValue(v)
        w.setSuffix(" " + unit)
    lay.addRow(tr("最小", "Minimum"), lo)
    lay.addRow(tr("最大", "Maximum"), hi)
    box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    box.accepted.connect(dlg.accept)
    box.rejected.connect(dlg.reject)
    lay.addRow(box)
    if not dlg.exec_() if hasattr(dlg, "exec_") else not dlg.exec():
        return None
    return lo.value(), hi.value()


class _MateCommand:
    KIND = ""
    NEED = 2
    MENU = ("", "")
    TIP = ("", "")

    def GetResources(self):
        return {"MenuText": tr(*self.MENU), "ToolTip": tr(*self.TIP)}

    def IsActive(self):
        doc = FreeCAD.ActiveDocument
        return bool(doc and assembly_of(doc))

    def Activated(self):
        asm, refs = _selected_refs()
        if asm is None:
            return
        if len(refs) != self.NEED:
            _message(tr(*self.TIP))
            return
        doc = asm.Document
        doc.openTransaction(tr(*self.MENU))
        try:
            self.make(asm, refs)
            doc.commitTransaction()
        except (ValueError, LookupError) as e:
            doc.abortTransaction()
            _message(str(e))


class LimitDistanceCommand(_MateCommand):
    MENU = ("限制距离", "Limit Distance")
    TIP = ("先选两个零件上互相平行的两个平面，再点此命令，填两面距离的最小、最大值",
           "Select two parallel planar faces on two parts, then set the minimum and maximum distance")

    def make(self, asm, refs):
        p1, p2 = ref_path(asm, refs[0]), ref_path(asm, refs[1])
        if plane_of(face_world(asm, p1)) is None or plane_of(face_world(asm, p2)) is None:
            raise ValueError(tr("限制距离要选两个平面", "Select two planar faces"))
        now = abs(_signed(asm, p1, p2)[0])
        r = _ask_range(tr("限制距离", "Limit Distance"), "mm", now)
        if r is None:
            return
        from . import nativemates

        if nativemates.supported():  # 3b：只限距离，不建滑动配合
            nativemates.limit_distance(asm, refs[0], refs[1], *r)
        else:
            limit_distance(asm, refs[0], refs[1], *r)


class LimitAngleCommand(_MateCommand):
    MENU = ("限制角度", "Limit Angle")
    TIP = ("先选两个零件上的两个平面（两个零件之间要有转动配合），再点此命令，填夹角的最小、最大值",
           "Select two planar faces on two parts joined by a revolute joint, then set the angle range")

    def make(self, asm, refs):
        import math

        p1, p2 = ref_path(asm, refs[0]), ref_path(asm, refs[1])
        a, b = plane_of(face_world(asm, p1)), plane_of(face_world(asm, p2))
        if a is None or b is None:
            raise ValueError(tr("限制角度要选两个平面", "Select two planar faces"))
        now = math.degrees(a[1].getAngle(b[1]))
        r = _ask_range(tr("限制角度", "Limit Angle"), "°", now)
        if r is None:
            return
        from . import nativemates

        if nativemates.supported():  # 3b：只限夹角，不要求转动配合
            nativemates.limit_angle(asm, refs[0], refs[1], *r)
        else:
            limit_angle(asm, refs[0], refs[1], *r)


class WidthCommand(_MateCommand):
    NEED = 4
    MENU = ("宽度", "Width")
    TIP = ("依次选槽的两个面、凸台的两个面（四个平面），再点此命令：凸台在槽里居中",
           "Select the two groove faces, then the two tab faces; the tab is centred in the groove")

    def make(self, asm, refs):
        from . import nativemates

        if nativemates.supported():  # 3b：居中写进求解器，拖槽、拖凸台都行
            for r in refs:
                if plane_of(face_world(asm, ref_path(asm, r))) is None:
                    raise ValueError(tr("宽度配合要选平面", "Width mate needs planar faces"))
            nativemates.width(asm, refs[:2], refs[2:])
        else:
            width_mate(asm, refs[:2], refs[2:])


class SymmetricCommand(_MateCommand):
    NEED = 3
    MENU = ("对称", "Symmetric")
    TIP = ("依次选对称面、第一个零件的面、第二个零件的面（三个平面），再点此命令：第二个面跟着第一个面对称",
           "Select the symmetry plane, then a face on each of two parts")

    def make(self, asm, refs):
        from . import nativemates

        if nativemates.supported():  # 3b：双向对称
            for r in refs:
                if plane_of(face_world(asm, ref_path(asm, r))) is None:
                    raise ValueError(tr("对称配合要选平面", "Symmetric mate needs planar faces"))
            nativemates.symmetric(asm, refs[0], refs[1], refs[2])
        else:
            symmetric_mate(asm, refs[0], refs[1], refs[2])


def _ask_number(title, label, value, unit="", decimals=4):
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = QtWidgets.QFormLayout(dlg)
    box = QtWidgets.QDoubleSpinBox()
    box.setDecimals(decimals)
    box.setRange(-1e6, 1e6)
    box.setValue(value)
    if unit:
        box.setSuffix(" " + unit)
    lay.addRow(label, box)
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    if not (dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()):
        return None
    return box.value()


def _ask_path(length):
    """路径配合的选项：是否按沿路径距离驱动、距离多少；零件的 z 是否跟随切线。返回 (距离或 None, 跟随) 或 None。"""
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(tr("路径配合", "Path Mate"))
    lay = QtWidgets.QFormLayout(dlg)
    lay.addRow(QtWidgets.QLabel(tr("路径长 {:.3f} mm", "Path length {:.3f} mm").format(length)))
    drive = QtWidgets.QCheckBox(tr("按沿路径距离驱动", "Drive by distance along the path"))
    dist = QtWidgets.QDoubleSpinBox()
    dist.setDecimals(3)
    dist.setRange(0.0, max(length, 0.0))
    dist.setSuffix(" mm")
    pct = QtWidgets.QDoubleSpinBox()
    pct.setDecimals(2)
    pct.setRange(0.0, 100.0)
    pct.setSuffix(" %")
    dist.valueChanged.connect(lambda v: pct.blockSignals(True) or pct.setValue(100.0 * v / length if length else 0)
                              or pct.blockSignals(False))
    pct.valueChanged.connect(lambda v: dist.blockSignals(True) or dist.setValue(length * v / 100.0)
                             or dist.blockSignals(False))
    follow = QtWidgets.QCheckBox(tr("姿态跟随路径（零件的 z 方向沿切线）", "Follow the path (part z along the tangent)"))
    lay.addRow(drive)
    lay.addRow(tr("沿路径距离", "Distance along path"), dist)
    lay.addRow(tr("百分比", "Percent"), pct)
    lay.addRow(follow)
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    if not (dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()):
        return None
    return (dist.value() if drive.isChecked() else None), follow.isChecked()


class PathCommand(_MateCommand):
    NEED = 2
    MENU = ("路径配合", "Path Mate")
    TIP = ("先选零件上的一个点（顶点或圆边的圆心），再选路径（一条或几条相连的边），再点此命令",
           "Select a point on the part (vertex or circular edge), then the path edges")

    def IsActive(self):
        from . import nativemates

        return _MateCommand.IsActive(self) and nativemates.supported()

    def Activated(self):
        from . import nativemates

        asm, refs = _selected_refs()
        if asm is None:
            return
        if len(refs) < 2:
            _message(tr(*self.TIP))
            return
        doc = asm.Document
        doc.openTransaction(tr(*self.MENU))
        try:
            obj = nativemates.path(asm, refs[0], refs[1:])
            opts = _ask_path(obj.PathLength)
            if opts is None:
                doc.abortTransaction()
                return
            drive, follow = opts
            if follow:
                obj.FollowPath = True
                nativemates._turn_to_tangent(asm, obj)
            if drive is not None:
                obj.PathDrive, obj.PathDistance = True, drive
            asm.solve()
            doc.commitTransaction()
        except (ValueError, LookupError) as e:
            doc.abortTransaction()
            _message(str(e))


class LinearCouplerCommand(_MateCommand):
    NEED = 4
    MENU = ("线性耦合", "Linear Coupler")
    TIP = ("依次选：零件 A 上沿移动方向的边（或法向沿移动方向的面）、A 的参考零件上任意一个元素、"
           "零件 B 上沿移动方向的边或面、B 的参考零件上任意一个元素，再点此命令，填比例",
           "Select A's direction edge, any element of A's reference part, B's direction edge, any element "
           "of B's reference part, then set the ratio")

    def IsActive(self):
        from . import nativemates

        return _MateCommand.IsActive(self) and nativemates.supported()

    def make(self, asm, refs):
        from . import nativemates

        r = _ask_number(tr("线性耦合", "Linear Coupler"), tr("比例（B 走的 / A 走的）", "Ratio (B / A)"), 1.0)
        if r is not None:
            nativemates.linear_coupler(asm, refs[0], refs[1], refs[2], refs[3], r)
