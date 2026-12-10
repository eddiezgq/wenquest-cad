"""机械配合（细则-对标SW-19，对标表 5.4）：凸轮、铰链、槽口。齿轮 / 皮带、齿条小齿轮、螺旋 FreeCAD 原有。

- 铰链：FreeCAD 的转动副（同轴 + 端面贴合）加转角上下限（求解器自带的限位），默认 0–90°。
- 槽口：选销的圆边和槽两头的两条圆弧边：用 FreeCAD 的滑动副，把两个连接坐标系定成“z 轴沿槽方向”（Detach + 自定 Placement），
  再加行程上下限 = 两头圆弧圆心（销心只能在两圆心之间走、到头停）。
- 凸轮：FreeCAD 求解器没有凸轮副。做成一个“凸轮从动关系”对象：从动件沿一条直线（从凸轮转动中心指向从动件尖端）
  直动，凸轮转到哪儿，就把从动件挪到“这条线和凸轮轮廓最外的交点”上（尖底从动件）。凸轮的位置一改、文档重算，
  从动件跟着走；从动件只记名字，不连依赖，免得互相触发。
"""

import FreeCAD

from . import mates
from .i18n import tr

V = FreeCAD.Vector


# ---------------------------------------------------------------- 铰链
def hinge(asm, ref1, ref2, amin=0.0, amax=90.0):
    j = mates.new_joint(asm, "Revolute", ref1, ref2, tr("铰链", "Hinge"))
    j.EnableAngleMin = True
    j.EnableAngleMax = True
    j.AngleMin = amin
    j.AngleMax = amax
    _tag(j, "Hinge")
    asm.Document.recompute()
    asm.solve()
    return j


def _tag(j, kind):
    if "WQMate" not in j.PropertiesList:
        j.addProperty("App::PropertyString", "WQMate", "WenQuest", tr("问渠配合类型", "WenQuest mate"))
    j.WQMate = kind


# ---------------------------------------------------------------- 槽口
def _edge_world(asm, ref):
    return mates.face_world(asm, mates.ref_path(asm, ref))


def _part_of(asm, ref):
    """引用里的零件（链接）对象：引用是 [零件, [元素, 元素]]。"""
    return ref[0]


def slot(asm, pin_ref, end1_ref, end2_ref):
    """pin_ref：销的圆边；end1_ref、end2_ref：槽两头的圆弧边。返回滑动副。"""
    pin_e = _edge_world(asm, pin_ref)
    e1, e2 = _edge_world(asm, end1_ref), _edge_world(asm, end2_ref)
    c1, c2 = V(e1.Curve.Center), V(e2.Curve.Center)
    axis = c2 - c1
    L = axis.Length
    if L < 1e-9:
        raise ValueError(tr("槽两头的圆弧圆心重合", "slot end arcs share a centre"))
    axis.normalize()
    n = V(e1.Curve.Axis)
    pc = V(pin_e.Curve.Center)
    # 销心投到槽所在的平面上（销的那条圆边可能在别的高度）
    plane_off = (pc - c1).dot(n)
    rot = FreeCAD.Rotation(axis.cross(n), n, axis, "ZXY")    # z 沿槽方向、y 沿槽平面法向
    mid = (c1 + c2) * 0.5
    slot_part = _part_of(asm, end1_ref)
    pin_part = _part_of(asm, pin_ref)
    g1 = slot_part.getGlobalPlacement() if hasattr(slot_part, "getGlobalPlacement") else slot_part.Placement
    g2 = pin_part.getGlobalPlacement() if hasattr(pin_part, "getGlobalPlacement") else pin_part.Placement
    j = mates.new_joint(asm, "Slider", end1_ref, pin_ref, tr("槽口", "Slot"))
    j.Detach1 = True
    j.Detach2 = True
    j.Placement1 = g1.inverse().multiply(FreeCAD.Placement(mid + n * plane_off, rot))
    j.Placement2 = g2.inverse().multiply(FreeCAD.Placement(pc, rot))
    j.EnableLengthMin = True
    j.EnableLengthMax = True
    j.LengthMin = -L / 2
    j.LengthMax = L / 2
    _tag(j, "Slot")
    asm.Document.recompute()
    asm.solve()
    return j


# ---------------------------------------------------------------- 凸轮
def cam_contact(cam_shape, origin, direction):
    """直线 origin + t·direction（t ≥ 0）和凸轮轮廓最外的交点的 t。"""
    import Part

    d = V(direction)
    d.normalize()
    R = cam_shape.BoundBox.DiagonalLength + (origin - cam_shape.BoundBox.Center).Length + 10
    line = Part.makeLine(origin, origin + d * R)
    sec = cam_shape.section(line)
    ts = [(v.Point - origin).dot(d) for v in sec.Vertexes]
    ts = [t for t in ts if t >= -1e-9]
    if not ts:
        raise ValueError(tr("从动件的线碰不到凸轮", "the follower line misses the cam"))
    return max(ts)


class CamFollower:
    TYPE = "WQCamFollower"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Cam", "Cam", tr("凸轮（零件）", "Cam part"))
        obj.addProperty("App::PropertyString", "Follower", "Cam", tr("从动件（对象名，不连依赖）", "Follower name"))
        obj.addProperty("App::PropertyVector", "Origin", "Cam", tr("凸轮转动中心", "Cam centre"))
        obj.addProperty("App::PropertyVector", "Direction", "Cam", tr("从动件运动方向", "Follower direction"))
        obj.addProperty("App::PropertyPlacement", "FollowerStart", "Cam", tr("从动件的起始位置", "Follower start"))
        obj.addProperty("App::PropertyFloat", "TipStart", "Cam", tr("起始时尖端在线上的位置", "Tip parameter at start"))
        obj.addProperty("App::PropertyFloat", "Lift", "Cam", tr("现在尖端在线上的位置（mm）", "Current tip position"))
        obj.setEditorMode("Lift", 1)
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        f = obj.Document.getObject(obj.Follower)
        if f is None or obj.Cam is None:
            return
        d = V(obj.Direction)
        d.normalize()
        t = cam_contact(obj.Cam.Shape, V(obj.Origin), d)
        obj.Lift = t
        pl = FreeCAD.Placement(obj.FollowerStart)
        pl.Base = pl.Base + d * (t - obj.TipStart)
        if (f.Placement.Base - pl.Base).Length > 1e-12:
            f.Placement = pl

    def dumps(self):
        return None

    def loads(self, state):
        return None


def cam(asm, cam_part, follower_part):
    """凸轮从动关系：从动件尖端 = 从动件上离凸轮转动中心最近的点；方向 = 转动中心 → 尖端。"""
    doc = asm.Document
    origin = V(cam_part.Placement.Base)
    fshape = follower_part.Shape
    tip = min((V(v.Point) for v in fshape.Vertexes), key=lambda p: (p - origin).Length)
    d = tip - origin
    axis = cam_part.Placement.Rotation.multVec(V(0, 0, 1))
    d = d - axis * d.dot(axis)                                  # 在凸轮转动的平面里
    if d.Length < 1e-9:
        raise ValueError(tr("从动件尖端在凸轮中心上", "the follower tip is on the cam centre"))
    d.normalize()
    o = doc.addObject("App::FeaturePython", "CamFollower")
    CamFollower(o)
    o.Cam = cam_part
    o.Follower = follower_part.Name
    o.Origin = origin
    o.Direction = d
    o.FollowerStart = follower_part.Placement
    o.TipStart = (tip - origin).dot(d)
    o.Label = tr("凸轮", "Cam") + " — " + follower_part.Label
    doc.recompute()
    return o


# ---------------------------------------------------------------- 命令
class HingeCommand(mates._MateCommand):
    KIND = "Hinge"
    NEED = 2
    MENU = ("铰链", "Hinge")
    TIP = ("选两个圆边（或圆柱面）：同轴、端面贴合，能转，转角限在 0–90°（可在属性里改）",
           "Select two circular edges: a revolute joint with 0–90° limits")

    def make(self, asm, refs):
        return hinge(asm, refs[0], refs[1])


class SlotCommand(mates._MateCommand):
    KIND = "Slot"
    NEED = 3
    MENU = ("槽口", "Slot")
    TIP = ("先选销的圆边，再选槽两头的两条圆弧边：销只能沿槽走，到头停",
           "Select the pin's circular edge, then the slot's two end arcs")

    def make(self, asm, refs):
        return slot(asm, refs[0], refs[1], refs[2])


class CamCommand:
    def GetResources(self):
        return {"MenuText": tr("凸轮", "Cam"),
                "ToolTip": tr("先选凸轮，再选从动件：从动件沿“凸轮中心 → 尖端”的直线跟着凸轮轮廓走（尖底直动）",
                              "Select the cam, then the follower: the follower rides on the cam profile")}

    def _sel(self):
        import FreeCADGui as Gui

        objs = []
        for s in Gui.Selection.getSelectionEx("", 0):
            for sub in s.SubElementNames or [""]:
                part = _top_part(s.Object, sub)
                if part is not None and part not in objs:
                    objs.append(part)
        return objs

    def IsActive(self):
        return len(self._sel()) == 2 and mates.assembly_of(FreeCAD.ActiveDocument) is not None

    def Activated(self):
        a, b = self._sel()
        return cam(mates.assembly_of(FreeCAD.ActiveDocument), a, b)


def _top_part(obj, sub):
    """选择 (装配, 'A.Face3') → 装配里的链接 A；直接选了链接就是它。"""
    if obj.TypeId == "Assembly::AssemblyObject" and sub:
        first = sub.split(".")[0]
        return obj.Document.getObject(first)
    if obj.TypeId == "App::Link" or hasattr(obj, "Shape"):
        return obj
    return None
