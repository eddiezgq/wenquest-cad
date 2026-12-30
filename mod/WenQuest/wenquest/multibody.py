"""多实体（细则-对标SW-19，对标表 3.15）：分割实体、移动 / 复制实体。组合、相交（布尔）FreeCAD 原有。

- 分割实体：用一个平面（基准面、坐标平面或某个平面）把一个零件切成两块，每块是一个独立的零件
  （Part 的形体对象，记着源零件和切面，源零件改了重算），源零件藏起来。
- 移动 / 复制实体：把整个零件平移 (dx, dy, dz)、再绕自身包围盒中心的 z 轴转 θ；“复制”时原件不动、
  新建一个跟着源零件更新的副本，“移动”时直接改零件的位置。
"""

import FreeCAD

from .i18n import tr
from .fcapi import global_placement

V = FreeCAD.Vector


def _plane(obj, sub=None):
    from . import directedit

    if obj.TypeId == "App::Plane":                   # 原点里的 XY / XZ / YZ 平面
        pl = global_placement(obj)
        return V(pl.Base), pl.Rotation.multVec(V(0, 0, 1))
    return directedit.plane_of(obj, sub)


def split_shape(shape, point, normal):
    """(正侧, 负侧)：两块实体。"""
    import Part

    n = V(normal)
    n.normalize()
    big = shape.BoundBox.DiagonalLength * 4 + 10
    a = V(1, 0, 0) if abs(n.x) < 0.9 else V(0, 1, 0)
    u = n.cross(a)
    u.normalize()
    w = n.cross(u)
    half = Part.makeBox(2 * big, 2 * big, big)
    half.Placement = FreeCAD.Placement(point - u * big - w * big, FreeCAD.Rotation(u, w, n, "ZXY"))
    pos, neg = shape.common(half), shape.cut(half)
    if pos.Volume < 1e-9 or neg.Volume < 1e-9:
        raise ValueError(tr("这个平面没穿过零件", "the plane does not cut the part"))
    return pos, neg


class SplitPart:
    TYPE = "WQSplitPart"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Source", "Split", tr("被分割的零件", "Source part"))
        obj.addProperty("App::PropertyLinkSub", "Plane", "Split", tr("切面", "Cutting plane"))
        obj.addProperty("App::PropertyEnumeration", "Side", "Split", tr("要哪一侧", "Which side"))
        obj.Side = ["Positive", "Negative"]
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        p, sub = obj.Plane
        pt, n = _plane(p, sub[0] if sub else None)
        src = obj.Source
        shape = src.Shape.copy()
        pos, neg = split_shape(shape, pt, n)
        obj.Shape = pos if obj.Side == "Positive" else neg

    def dumps(self):
        return None

    def loads(self, state):
        return None


def split(source, plane, sub=None):
    """返回 (正侧零件, 负侧零件)。"""
    doc = source.Document
    out = []
    for side in ("Positive", "Negative"):
        o = doc.addObject("Part::FeaturePython", "Split")
        SplitPart(o)
        o.Source = source
        o.Plane = (plane, [sub] if sub else [])
        o.Side = side
        o.Label = "{}-{}".format(source.Label, 1 if side == "Positive" else 2)
        if FreeCAD.GuiUp:
            o.ViewObject.Proxy = 0
        out.append(o)
    doc.recompute()
    if FreeCAD.GuiUp:
        source.ViewObject.Visibility = False
    return tuple(out)


def _transform(shape_bbox_center, move, angle):
    """平移 move、再绕（平移后的）包围盒中心的 z 轴转 angle（度）。"""
    c = shape_bbox_center + move
    rot = FreeCAD.Placement(V(), FreeCAD.Rotation(V(0, 0, 1), angle), c)
    return rot.multiply(FreeCAD.Placement(move, FreeCAD.Rotation()))


class MovedCopy:
    TYPE = "WQMovedCopy"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Source", "Copy", tr("源零件", "Source part"))
        obj.addProperty("App::PropertyVector", "Move", "Copy", tr("平移", "Translation"))
        obj.addProperty("App::PropertyAngle", "Angle", "Copy", tr("绕 z 转（度）", "Rotation about z"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        s = obj.Source.Shape.copy()
        pl = _transform(s.BoundBox.Center, V(obj.Move), float(obj.Angle))
        # 把变换烤进几何（transformShape 对刚体变换只改形体的位置，赋给对象时会被对象自己的 Placement 盖掉）
        obj.Shape = s.transformGeometry(pl.toMatrix())

    def dumps(self):
        return None

    def loads(self, state):
        return None


def copy(source, move, angle=0.0):
    doc = source.Document
    o = doc.addObject("Part::FeaturePython", "MovedCopy")
    MovedCopy(o)
    o.Source = source
    o.Move = V(*move)
    o.Angle = angle
    o.Label = source.Label + tr("-复制", "-Copy")
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
    doc.recompute()
    return o


def move(obj, move_vec, angle=0.0):
    """直接挪零件（改 Placement）。"""
    c = obj.Shape.BoundBox.Center
    pl = _transform(c, V(*move_vec), angle)
    obj.Placement = pl.multiply(obj.Placement)
    obj.Document.recompute()
    return obj


# ---------------------------------------------------------------- 命令
def _ask(title, fields):
    from . import pdfeature

    return pdfeature.ASK["numbers"](title, fields)


ASK = {"numbers": _ask}


def _solid_obj(o):
    from . import pdfeature

    return pdfeature.body_of(o) or o


class SplitCommand:
    def GetResources(self):
        return {"MenuText": tr("分割实体", "Split Body"),
                "ToolTip": tr("先选零件，再选切面（基准面、坐标平面或一个平面）：切成两个独立的零件",
                              "Select a part and a cutting plane: split it into two parts")}

    def _sel(self):
        import FreeCADGui as Gui

        src, plane, sub = None, None, None
        for s in Gui.Selection.getSelectionEx("", 0):
            o = s.Object
            leaf = [x.split(".")[-1] for x in s.SubElementNames if x]
            if o.TypeId in ("PartDesign::Plane", "App::Plane"):
                plane = o
            elif src is None and hasattr(o, "Shape") and o.Shape.Solids and not leaf:
                src = _solid_obj(o)
            elif leaf and leaf[0].startswith("Face") and src is not None:
                plane, sub = o, leaf[0]
            elif src is None and hasattr(o, "Shape") and o.Shape.Solids:
                src = _solid_obj(o)
        return src, plane, sub

    def IsActive(self):
        s, p, _sub = self._sel()
        return s is not None and p is not None

    def Activated(self):
        s, p, sub = self._sel()
        return split(s, p, sub)


class MoveCopyCommand:
    def GetResources(self):
        return {"MenuText": tr("移动 / 复制实体", "Move / Copy Body"),
                "ToolTip": tr("选零件：平移 dx、dy、dz 再绕 z 转；“复制”留下原件",
                              "Select a part: translate and rotate it, optionally as a copy")}

    def _sel(self):
        import FreeCADGui as Gui

        objs = [o for o in Gui.Selection.getSelection() if hasattr(o, "Shape") and o.Shape.Solids]
        return _solid_obj(objs[0]) if objs else None

    def IsActive(self):
        return self._sel() is not None

    def Activated(self):
        o = self._sel()
        vals = ASK["numbers"](tr("移动 / 复制实体", "Move / Copy Body"),
                              [("dx", 0.0, "mm", -1e6, 1e6), ("dy", 0.0, "mm", -1e6, 1e6), ("dz", 0.0, "mm", -1e6, 1e6),
                               (tr("绕 z 转", "Rotate z"), 0.0, "°", -360, 360),
                               (tr("复制（1 = 复制，0 = 移动）", "Copy (1 = copy, 0 = move)"), 1.0, "", 0, 1)])
        if vals is None:
            return None
        if vals[4] >= 0.5:
            return copy(o, vals[:3], vals[3])
        return move(o, vals[:3], vals[3])
