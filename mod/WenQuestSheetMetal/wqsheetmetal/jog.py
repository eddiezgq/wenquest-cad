# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 WenQuest
"""转折（Jog，对标 SolidWorks；细则-对标SW-5 第 2 步）。

钣金插件没有转折。做法：用钣金插件的“沿线折弯”（SheetMetalFoldCmd.smFold）在板面上连折两次 90°、方向相反：
先在离基准线 D 远的第二条线上往下（或往上）折，再在基准线上往上（或往下）折，得到 Z 形；
转折量 H（两段平行板面之间的距离）和 D 近似是一次关系，按割线法迭代 D，直到 H 等于给定值（误差 < 1e-7 mm）。
选的面是板的一个大平面；草图里一条直线，就是基准线（第一道折弯的位置）。
"""

import FreeCAD

TOL = 1e-7


class _Shape:
    """传给 smFold 的轻量对象：只要 Shape 和 Label。"""

    def __init__(self, shape, label):
        self.Shape = shape
        self.Label = label
        self.Name = label


def _fold(**kw):
    """调用钣金插件的 smFold；它会去隐藏界面里的对象，这里临时换成不做事（不改插件文件）。"""
    import SheetMetalFoldCmd
    import SheetMetalTools

    keep = SheetMetalTools.smHideObjects
    SheetMetalTools.smHideObjects = lambda *a, **k: None
    try:
        return SheetMetalFoldCmd.smFold(**kw)
    finally:
        SheetMetalTools.smHideObjects = keep


def _face_containing(shape, plane_pt, normal, pt):
    """shape 上与 normal 同向、过 plane_pt 所在平面、并且包含点 pt 的平面名。"""
    for i, f in enumerate(shape.Faces, 1):
        if f.Surface.__class__.__name__ != "Plane":
            continue
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        if n.dot(normal) < 1 - 1e-9:
            continue
        if abs((f.CenterOfMass - plane_pt).dot(normal)) > 1e-6:
            continue
        if f.isInside(pt, 1e-6, True):
            return f"Face{i}"
    return None


def _offset(shape, face_pt, normal):
    """同向平面里离基准面最远的那一层到基准面的距离（带符号）。"""
    best = 0.0
    for f in shape.Faces:
        if f.Surface.__class__.__name__ != "Plane":
            continue
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        if n.dot(normal) < 1 - 1e-9:
            continue
        d = (f.CenterOfMass - face_pt).dot(normal)
        if abs(d) > abs(best):
            best = d
    return best


def make_jog(shape, face_name, line_edge, offset, radius, kfactor=0.5, down=False, position="forward", flags=None):
    """在 shape 的 face_name 面上沿 line_edge 做转折，转折量 offset。返回 (形体, 两线距离 D)。"""
    import Part

    face = shape.getElement(face_name)
    normal = face.normalAt(*face.Surface.parameter(face.CenterOfMass))
    p0 = line_edge.Vertexes[0].Point
    p1 = line_edge.Vertexes[-1].Point
    t = (p1 - p0).normalize()
    side = t.cross(normal).normalize()  # 第二条线（和动的那一段）在基准线的这一侧：沿线方向的右手边
    mid = (p0 + p1) * 0.5
    target = float(offset)

    def build(D):
        l2 = line_edge.copy()
        l2.translate(side * D)
        ib1, fl1, ib2, fl2 = flags or (False, not down, True, down)
        s1 = _fold(bendR=radius, bendA=90.0, kfactor=kfactor, invertbend=ib1, flipped=fl1,
                   position=position, bendlinesketch=_Shape(Part.Wire([l2]), "JogLine2"), selFaceNames=[face_name],
                   MainObject=_Shape(shape, "JogBase"))
        f1 = _face_containing(s1, face.CenterOfMass, normal, mid - side * 1e-3) or \
            _face_containing(s1, face.CenterOfMass, normal, mid + side * 1e-3)
        if f1 is None:
            raise ValueError("转折：第一道折弯后找不到基准线所在的面")
        s2 = _fold(bendR=radius, bendA=90.0, kfactor=kfactor, invertbend=ib2, flipped=fl2,
                   position=position, bendlinesketch=_Shape(Part.Wire([line_edge.copy()]), "JogLine1"),
                   selFaceNames=[f1], MainObject=_Shape(s1, "JogStep1"))
        return s2, abs(_offset(s2, face.CenterOfMass, normal))

    D0 = target
    s, H0 = build(D0)
    D1 = D0 + (target - H0)
    for _ in range(6):
        s, H1 = build(D1)
        if abs(H1 - target) < TOL:
            return s, D1
        if abs(H1 - H0) < 1e-12:
            break
        D0, H0, D1 = D1, H1, D1 + (target - H1) * (D1 - D0) / (H1 - H0)
    raise ValueError(f"转折：算不出给定的转折量（{target:.4f}）")


class Jog:
    TYPE = "WQJog"

    def __init__(self, obj, base, face, sketch):
        obj.addProperty("App::PropertyLinkSub", "baseObject", "Jog", "板面").baseObject = (base, [face])
        obj.addProperty("App::PropertyLink", "BendLine", "Jog", "基准线（草图里一条直线）").BendLine = sketch
        obj.addProperty("App::PropertyLength", "Offset", "Jog", "转折量：两段平行板面之间的距离").Offset = 10.0
        obj.addProperty("App::PropertyLength", "Radius", "Jog", "折弯内半径").Radius = 1.0
        obj.addProperty("App::PropertyFloatConstraint", "KFactor", "Jog", "K 因子").KFactor = (0.5, 0.0, 1.0, 0.01)
        obj.addProperty("App::PropertyBool", "Down", "Jog", "往下转折").Down = False
        obj.addProperty("App::PropertyBool", "FlipSide", "Jog", "动另一侧").FlipSide = False
        obj.addProperty("App::PropertyDistance", "LineSpacing", "Jog", "两道折弯线的距离（算出来的）")
        obj.setEditorMode("LineSpacing", 1)
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def execute(self, obj):
        base, subs = obj.baseObject
        edges = [e for e in obj.BendLine.Shape.Edges if e.Curve.__class__.__name__ == "Line"]
        if len(edges) != 1:
            raise ValueError("转折的草图里要画一条直线")
        e = edges[0]
        if getattr(obj, "FlipSide", False):
            import Part

            e = Part.makeLine(e.Vertexes[-1].Point, e.Vertexes[0].Point)
        flip = bool(getattr(obj, "FlipSide", False))
        # 钣金插件按线的方向决定动哪一侧；反过来时第一道折弯也要换侧（12-04 逐个组合试出来的）
        shape, D = make_jog(base.Shape, subs[0], e, obj.Offset.Value, obj.Radius.Value, obj.KFactor, obj.Down,
                            flags=(flip, not obj.Down, True, obj.Down))
        obj.LineSpacing = D
        obj.Shape = shape

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def jog(base, face, sketch, offset, radius, kfactor=0.5, down=False):
    doc = base.Document
    obj = doc.addObject("Part::FeaturePython", "Jog")
    Jog(obj, base, face, sketch)
    obj.Offset, obj.Radius, obj.KFactor, obj.Down = offset, radius, kfactor, down
    obj.Label = "转折"
    if FreeCAD.GuiUp:
        try:
            import SheetMetalTools

            SheetMetalTools.SMViewProviderTree(obj.ViewObject)
        except Exception:
            obj.ViewObject.Proxy = 0
        base.ViewObject.Visibility = False
        sketch.ViewObject.Visibility = False
    doc.recompute()
    return obj
