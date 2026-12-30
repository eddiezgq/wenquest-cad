# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 WenQuest
"""成形工具（细则-对标SW-5 第 4 步，对标表 7.4）：圆凸台、百叶窗、长条加强筋、翻边孔。

形状是问渠按参数画的“冲头”（工具体）；冲形用钣金插件的成形算法（SheetMetalFormingCmd.makeforming）：
冲头贴着选的板面放（冲头的“接触面”和板面重合，冲头往板里、往外伸），板上挖掉冲头占的那块，
冲头除接触面、剪切面以外的面向外加厚一个板厚，就是冲出来的材料。剪切面（百叶窗开口那一边、翻边孔的底）不加厚，是开口。

尺寸约定（都沿“冲的方向”，即选的面的反法向）：
- 圆凸台：直径 D = 板面上的内径；高度 H = 凸出板另一面的高度；拔模角（0 = 直壁）。
- 百叶窗：长 L、宽 W（开口宽）、高 H（开口处凸出板另一面的高度）。
- 长条加强筋：长 L（两端半球中心之间）、半径 r（内半径；凸出高度 = r）。
- 翻边孔：孔径 D（内径）、翻边高度 H（凸出板另一面的高度）。
"""

import math

import FreeCAD

V = FreeCAD.Vector
KINDS = ["Dimple", "Louver", "Rib", "FlangedHole"]
NAMES = {"Dimple": ("圆凸台", "Dimple"), "Louver": ("百叶窗", "Louver"), "Rib": ("长条加强筋", "Rib"),
         "FlangedHole": ("翻边孔", "Extruded Flange Hole")}


def tr(cn, en):
    from .commands import tr as _tr

    return _tr(cn, en)


def tool_shape(kind, T, D=10.0, H=3.0, L=30.0, W=8.0, r=3.0, draft=0.0):
    """冲头：接触面在 z = 0，体在 z ≤ 0。返回 (形体, 接触面中心)。"""
    import Part

    if kind == "Dimple":
        if draft:
            rb = D / 2 - (H + 0.0) * math.tan(math.radians(draft))
            if rb <= 0:
                raise ValueError(tr("拔模角太大：凸台底部收成了一个点", "Draft too large"))
            s = Part.makeCone(rb, D / 2, H, V(0, 0, -H))
        else:
            s = Part.makeCylinder(D / 2, H, V(0, 0, -H))
    elif kind == "Louver":
        prof = Part.makePolygon([V(-L / 2, -W / 2, 0), V(-L / 2, W / 2, 0), V(-L / 2, W / 2, -H), V(-L / 2, -W / 2, 0)])
        s = Part.Face(prof).extrude(V(L, 0, 0))
    elif kind == "Rib":
        cyl = Part.makeCylinder(r, L, V(-L / 2, 0, 0), V(1, 0, 0))
        cap = cyl.fuse([Part.makeSphere(r, V(-L / 2, 0, 0)), Part.makeSphere(r, V(L / 2, 0, 0))])
        half = Part.makeBox(L + 4 * r, 4 * r, 2 * r, V(-L / 2 - 2 * r, -2 * r, -2 * r))
        s = cap.common(half).removeSplitter()
    elif kind == "FlangedHole":
        s = Part.makeCylinder(D / 2, H + T, V(0, 0, -(H + T)))
    else:
        raise ValueError(kind)
    return s


def contact_and_shear(kind, s):
    """冲头的接触面（z = 0 的平面）和剪切面。"""
    contact, shear = None, []
    for f in s.Faces:
        bb = f.BoundBox
        if f.Surface.__class__.__name__ != "Plane":
            continue
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        if abs(bb.ZMax) < 1e-9 and bb.ZLength < 1e-9:
            contact = f
        elif kind == "Louver" and abs(n.y - 1) < 1e-9:
            shear.append(f)  # 开口那一边
        elif kind == "FlangedHole" and abs(n.z + 1) < 1e-9:
            shear.append(f)  # 冲穿的底
    if contact is None:
        raise ValueError(kind)
    return contact, shear


def form(base_shape, face, kind, T, positions, angle=0.0, **params):
    """在 base_shape 的面 face 上冲形。positions：相对面中心的偏移（全局坐标）。"""
    import SheetMetalFormingCmd

    tool = tool_shape(kind, T, **params)
    contact, shear = contact_and_shear(kind, tool)
    out = base_shape
    for p in positions:
        if kind == "Louver":
            out = _louver(out, face, T, tool, contact, p, angle, params["L"], params["W"], params["H"])
        else:
            out = SheetMetalFormingCmd.makeforming(tool, out, face, T, [contact] + shear, p, angle)
        if out.isNull() or not out.Solids:
            raise ValueError(tr("冲形失败（工具太大，或位置超出板面）", "Forming failed"))
    return out


def _louver(base, face, T, cavity, contact, p, angle, L, W, H):
    """百叶窗：插件的加厚算法在折线处（铰边）会失败，这里直接画出“冲出来的材料”，和插件的规则一样：
    冲头的斜面、两端向外加厚一个板厚，开口那一边不加厚。截面（YZ，板面 z = 0，板向 −Z）：
    A 铰边、C 开口上沿、B 百叶片内表面边沿、B' = B 沿斜面外法向走 T、A'' = 斜面外表面和板另一面的交点。"""
    import Part
    import SheetMetalFormingCmd

    norm = math.hypot(W, H)
    d = V(0, W / norm, -H / norm)  # 斜面方向（从铰边往开口）
    n = V(0, -H / norm, -W / norm)  # 斜面外法向（背着冲头）
    A, C, B = V(0, -W / 2, 0), V(0, W / 2, 0), V(0, W / 2, -H)
    B1 = B + n * T
    if B1.z >= -T:
        raise ValueError(tr("百叶窗高度太小：百叶片没伸出板的另一面", "Louver height too small"))
    t = (-T - B1.z) / (H / norm)
    A2 = B1 - d * t
    prof = Part.Face(Part.makePolygon([A, C, B, B1, A2, A]))
    outer = prof.translated(V(-L / 2 - T, 0, 0)).extrude(V(L + 2 * T, 0, 0))
    outer = SheetMetalFormingCmd.transform_tool(outer, face, contact, p, angle)
    cav = SheetMetalFormingCmd.transform_tool(cavity.copy(), face, contact, p, angle)
    return base.fuse(outer).cut(cav).removeSplitter()


class Forming:
    TYPE = "WQForming"

    def __init__(self, obj, base, face, kind):
        obj.addProperty("App::PropertyLinkSub", "baseObject", "Forming", "板面").baseObject = (base, [face])
        obj.addProperty("App::PropertyEnumeration", "Tool", "Forming", "成形工具").Tool = KINDS
        obj.Tool = kind
        obj.addProperty("App::PropertyLength", "Diameter", "Forming", "直径（圆凸台：板面上的内径；翻边孔：孔径）").Diameter = 10.0
        obj.addProperty("App::PropertyLength", "Height", "Forming", "凸出板另一面的高度").Height = 3.0
        obj.addProperty("App::PropertyLength", "Length", "Forming", "长（百叶窗、加强筋）").Length = 30.0
        obj.addProperty("App::PropertyLength", "Width", "Forming", "宽（百叶窗开口宽）").Width = 8.0
        obj.addProperty("App::PropertyLength", "RibRadius", "Forming", "加强筋内半径（凸出高度）").RibRadius = 3.0
        obj.addProperty("App::PropertyAngle", "Draft", "Forming", "圆凸台拔模角（0 = 直壁）").Draft = 0.0
        obj.addProperty("App::PropertyDistance", "OffsetX", "Position", "离面中心 X").OffsetX = 0.0
        obj.addProperty("App::PropertyDistance", "OffsetY", "Position", "离面中心 Y").OffsetY = 0.0
        obj.addProperty("App::PropertyAngle", "Angle", "Position", "绕面法向转").Angle = 0.0
        obj.addProperty("App::PropertyLink", "Points", "Position", "草图里的点 / 圆心：每处冲一个（不填就冲在偏移处）")
        obj.addProperty("App::PropertyLength", "Thickness", "Result", "板厚（量出来的）")
        obj.setEditorMode("Thickness", 1)
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def execute(self, obj):
        import SheetMetalTools

        base, subs = obj.baseObject
        shape = base.Shape
        face = shape.getElement(subs[0])
        T = SheetMetalTools.smGetThickness(shape, face)
        obj.Thickness = T
        c = face.CenterOfMass
        if obj.Points:
            pts = []
            sk = obj.Points.Shape
            for e in sk.Edges:
                if e.Curve.__class__.__name__ == "Circle":
                    pts.append(e.Curve.Location - c)
            for v in sk.Vertexes:
                if not sk.ancestorsOfType(v, __import__("Part").Edge):
                    pts.append(v.Point - c)
            if not pts:
                raise ValueError(tr("草图里没有点或圆", "No points or circles in the sketch"))
        else:
            pts = [V(obj.OffsetX.Value, obj.OffsetY.Value, 0)]
        obj.Shape = form(shape, face, obj.Tool, T, pts, obj.Angle.Value, D=obj.Diameter.Value, H=obj.Height.Value,
                         L=obj.Length.Value, W=obj.Width.Value, r=obj.RibRadius.Value, draft=obj.Draft.Value)

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def forming(base, face, kind, **props):
    doc = base.Document
    obj = doc.addObject("Part::FeaturePython", "Forming")
    Forming(obj, base, face, kind)
    for k, v in props.items():
        setattr(obj, k, v)
    obj.Label = tr(*NAMES[kind])
    if FreeCAD.GuiUp:
        obj.ViewObject.Proxy = 0
        base.ViewObject.Visibility = False
    doc.recompute()
    return obj
