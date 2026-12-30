"""装配体：零部件阵列、镜像零部件、替换零部件、装配特征（细则-对标SW-21，对标表 5.10、5.15）。

- 零部件阵列：线性（方向 + 间距）/ 圆周（绕装配体原点的 x / y / z 轴 + 角度）；副本是指向同一个零件的链接，
  位置 = 第 k 个变换 × 源零部件的位置，源零部件动了副本跟着动（阵列对象重算时摆）。
- 镜像零部件：源零部件（装配体坐标里的形体）对一个平面镜像，出一个新零件（反手件）放进装配体。
- 替换零部件：链接改指向另一个零件；配合引用的是“链接 + 面名”，新零件同名的面还在就照样求解。
- 装配特征（孔、拉伸切除）：只在装配体里切——被切的零部件藏起来，装配体里放一个“切过的样子”；
  零件文件不变。“传到零件”打开时，在零件（零件设计的实体）里也加一个同样的切除特征。
"""

import FreeCAD

from . import pdfeature
from .i18n import tr
from .fcapi import global_placement

V = FreeCAD.Vector
AXES = {"X": V(1, 0, 0), "Y": V(0, 1, 0), "Z": V(0, 0, 1)}


def _hide(o):
    o.Visibility = False


def global_shape(asm, link):
    """零部件在装配体（世界）坐标里的形体。"""
    import Part

    s = Part.getShape(asm, link.Name + ".", needSubElement=False, transform=True).copy()
    s.transformShape(global_placement(asm).toMatrix())
    return s


# ---------------------------------------------------------------- 零部件阵列
def _part_of(comp):
    """零部件背后的零件：链接取它指向的；标准件是直接放进装配里的，就是它自己（细则-对标SW-33：螺钉阵列不出来）"""
    return comp.LinkedObject if comp.TypeId == "App::Link" else comp


class ComponentPattern:
    TYPE = "WQComponentPattern"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Assembly", "Pattern", tr("装配体", "Assembly"))
        obj.addProperty("App::PropertyLink", "Source", "Pattern", tr("源零部件", "Seed component"))
        obj.addProperty("App::PropertyEnumeration", "Mode", "Pattern", tr("方式", "Mode"))
        obj.Mode = ["Linear", "Circular"]
        obj.addProperty("App::PropertyInteger", "Count", "Pattern", tr("个数（含源）", "Count (incl. seed)")).Count = 2
        obj.addProperty("App::PropertyVector", "Direction", "Pattern", tr("线性方向", "Linear direction"))
        obj.Direction = V(1, 0, 0)
        obj.addProperty("App::PropertyDistance", "Spacing", "Pattern", tr("间距", "Spacing")).Spacing = 20
        obj.addProperty("App::PropertyEnumeration", "Axis", "Pattern", tr("圆周轴（过原点）", "Circular axis"))
        obj.Axis = ["Z", "X", "Y"]
        obj.addProperty("App::PropertyAngle", "Angle", "Pattern", tr("相邻夹角", "Angle step")).Angle = 60
        obj.addProperty("App::PropertyLinkList", "Instances", "Pattern", tr("副本", "Instances"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.setEditorMode("Instances", 1)
        obj.Proxy = self

    def transform(self, obj, k):
        if obj.Mode == "Linear":
            d = V(obj.Direction)
            d.normalize()
            return FreeCAD.Placement(d * (float(obj.Spacing) * k), FreeCAD.Rotation())
        return FreeCAD.Placement(V(), FreeCAD.Rotation(AXES[obj.Axis], float(obj.Angle) * k))

    def sync(self, obj):
        """副本个数跟 Count 对上（多删少补）。"""
        asm, src = obj.Assembly, obj.Source
        insts = [i for i in obj.Instances if i is not None]
        want = max(0, int(obj.Count) - 1)
        while len(insts) > want:
            dead = insts.pop()
            asm.Document.removeObject(dead.Name)
        while len(insts) < want:
            k = asm.newObject("App::Link", src.Name + "_P")
            k.LinkedObject = _part_of(src)
            k.Label = "{}<{}>".format(src.Label, len(insts) + 2)
            insts.append(k)
        obj.Instances = insts

    def execute(self, obj):
        for k, inst in enumerate(obj.Instances, start=1):
            pl = self.transform(obj, k).multiply(obj.Source.Placement)
            if not inst.Placement.isSame(pl, 1e-12):
                inst.Placement = pl
            part = _part_of(obj.Source)
            if inst.LinkedObject is not part:
                inst.LinkedObject = part

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def pattern(asm, source, mode="Linear", count=2, spacing=20.0, direction=(1, 0, 0), axis="Z", angle=60.0):
    doc = asm.Document
    o = asm.newObject("App::FeaturePython", "ComponentPattern")
    p = ComponentPattern(o)
    o.Assembly, o.Source, o.Mode, o.Count = asm, source, mode, int(count)
    o.Spacing, o.Direction, o.Axis, o.Angle = float(spacing), V(*direction), axis, float(angle)
    o.Label = tr("零部件阵列", "Component Pattern")
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
    p.sync(o)
    doc.recompute()
    return o


def set_count(pat, n):
    pat.Count = int(n)
    pat.Proxy.sync(pat)
    pat.Document.recompute()


# ---------------------------------------------------------------- 镜像零部件
class MirroredPart:
    TYPE = "WQMirroredPart"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Assembly", "Mirror", tr("装配体", "Assembly"))
        obj.addProperty("App::PropertyLink", "Source", "Mirror", tr("源零部件", "Source component"))
        obj.addProperty("App::PropertyVector", "PlanePoint", "Mirror", tr("镜像平面上的点", "Plane point"))
        obj.addProperty("App::PropertyVector", "PlaneNormal", "Mirror", tr("镜像平面法向", "Plane normal"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        s = global_shape(obj.Assembly, obj.Source)
        m = s.mirror(V(obj.PlanePoint), V(obj.PlaneNormal))
        obj.Shape = m
        obj.Placement = m.Placement  # 形体自带的位置（赋给对象时会被对象的 Placement 盖掉，这里写回去）

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def mirror(asm, source, point, normal):
    """返回 (镜像出的零件, 装配体里指向它的链接)。"""
    doc = asm.Document
    part = doc.addObject("Part::FeaturePython", "Mirrored")
    MirroredPart(part)
    part.Assembly, part.Source = asm, source
    part.PlanePoint, part.PlaneNormal = V(point), V(normal)
    part.Label = tr("{}（镜像）", "{} (mirrored)").format(source.Label)
    if FreeCAD.GuiUp:
        part.ViewObject.Proxy = 0
    doc.recompute()
    k = asm.newObject("App::Link", "MirrorLink")
    k.LinkedObject = part
    k.Label = part.Label
    _hide(part)
    doc.recompute()
    return part, k


# ---------------------------------------------------------------- 替换零部件
def replace(asm, link, new_part):
    """零部件换成另一个零件；配合保留、重新求解。返回求解结果（0 = 成功）。"""
    link.LinkedObject = new_part
    _hide(new_part)
    asm.Document.recompute()
    try:
        r = asm.solve()
    except Exception:
        r = -1
    asm.Document.recompute()
    return r


# ---------------------------------------------------------------- 装配特征
class AsmCut:
    TYPE = "WQAsmCut"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Assembly", "AsmFeature", tr("装配体", "Assembly"))
        obj.addProperty("App::PropertyEnumeration", "Kind", "AsmFeature", tr("类型", "Kind"))
        obj.Kind = ["Hole", "Extrude"]
        obj.addProperty("App::PropertyVector", "Point", "AsmFeature", tr("孔的起点", "Hole start point"))
        obj.addProperty("App::PropertyVector", "Direction", "AsmFeature", tr("钻进方向", "Drill direction"))
        obj.addProperty("App::PropertyLength", "Diameter", "AsmFeature", tr("孔径", "Diameter")).Diameter = 10
        obj.addProperty("App::PropertyLink", "Sketch", "AsmFeature", tr("切除草图", "Cut sketch"))
        obj.addProperty("App::PropertyLength", "Depth", "AsmFeature", tr("深度（0 = 穿透）", "Depth (0 = through)"))
        obj.addProperty("App::PropertyLinkList", "Targets", "AsmFeature", tr("被切的零部件", "Affected components"))
        obj.addProperty("App::PropertyLinkList", "Results", "AsmFeature", tr("切过的样子", "Results"))
        obj.addProperty("App::PropertyBool", "PropagateToParts", "AsmFeature", tr("传到零件", "Propagate to parts"))
        obj.addProperty("Part::PropertyPartShape", "ToolShape", "AsmFeature", tr("刀具形体", "Tool shape"))
        obj.addProperty("App::PropertyLinkList", "PartFeatures", "AsmFeature", tr("传到零件里的特征", "Propagated features"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        for p in ("WQType", "ToolShape", "Results"):
            obj.setEditorMode(p, 2 if p != "Results" else 1)
        obj.Proxy = self

    def tool(self, obj):
        import Part

        asm = obj.Assembly
        big = 0.0
        for o in asm.Group:
            if o.TypeId == "App::Link":
                try:
                    big = max(big, global_shape(asm, o).BoundBox.DiagonalLength)
                except Exception:
                    pass
        big = 2 * big + 10
        if obj.Kind == "Hole":
            d = V(obj.Direction)
            d.normalize()
            L = float(obj.Depth) or big
            return Part.makeCylinder(float(obj.Diameter) / 2, L, V(obj.Point), d)
        sk = obj.Sketch
        faces = sk.Shape.Faces or [Part.Face(w) for w in sk.Shape.Wires if w.isClosed()]
        if not faces:
            raise ValueError(tr("草图里没有封闭轮廓", "the sketch has no closed profile"))
        face = Part.makeCompound(faces)
        n = faces[0].normalAt(0, 0)
        c = face.BoundBox.Center
        ac = V()
        for o in asm.Group:
            if o.TypeId == "App::Link":
                try:
                    ac = global_shape(asm, o).BoundBox.Center
                    break
                except Exception:
                    pass
        if (ac - c).dot(n) < 0:  # 朝零件那边切
            n = n * -1
        L = float(obj.Depth) or big
        return face.extrude(n * L)

    def execute(self, obj):
        obj.ToolShape = self.tool(obj)
        for pf in getattr(obj, "PartFeatures", []):  # 传到零件的：刀具跟着更新
            comp = [t for t in obj.Targets if t.LinkedObject is pdfeature.body_of(pf)]
            if comp:
                pf.ToolShape = _tool_in_body(obj, comp[0], pdfeature.body_of(pf))

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


class AsmCutResult:
    TYPE = "WQAsmCutResult"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Feature", "AsmFeature", tr("装配特征", "Assembly feature"))
        obj.addProperty("App::PropertyLink", "Target", "AsmFeature", tr("零部件", "Component"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        f = obj.Feature
        s = global_shape(f.Assembly, obj.Target)
        r = s.cut(f.ToolShape)
        obj.Shape = r
        obj.Placement = r.Placement  # 同上：形体自带的位置写回对象

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


class PartCutFromAssembly(pdfeature.Feature):
    """“传到零件”：零件的实体里加一个切除。实体里的特征不能链接实体外的对象（零件设计的规矩），
    所以刀具形体（已换到实体坐标）存在特征自己身上，装配特征重算时更新它。"""

    TYPE = "WQPartCutFromAssembly"

    def __init__(self, obj):
        obj.addProperty("Part::PropertyPartShape", "ToolShape", "AsmFeature", tr("刀具（实体坐标）", "Tool (body coords)"))
        obj.addProperty("App::PropertyString", "AsmFeature", "AsmFeature", tr("来自哪个装配特征", "From assembly feature"))
        obj.setEditorMode("ToolShape", 2)
        obj.setEditorMode("AsmFeature", 1)
        super().__init__(obj)

    def compute(self, obj):
        return pdfeature.base_shape(obj).cut(obj.ToolShape)


def _tool_in_body(feat, comp, body):
    # 装配体坐标 → 零件实体坐标：去掉装配体、链接、实体自己的位置
    pl = global_placement(feat.Assembly).multiply(comp.Placement).multiply(body.Placement)
    tool = feat.ToolShape.copy()
    tool.transformShape(pl.inverse().toMatrix())
    return tool


def _hits(asm, tool):
    out = []
    for o in asm.Group:
        if o.TypeId != "App::Link" or getattr(o, "WQType", ""):
            continue
        try:
            s = global_shape(asm, o)
        except Exception:
            continue
        if s.Solids and s.common(tool).Volume > 1e-9:
            out.append(o)
    return out


def asm_cut(asm, kind, targets=None, point=None, direction=None, diameter=10.0, sketch=None, depth=0.0,
            propagate=False):
    doc = asm.Document
    o = asm.newObject("App::FeaturePython", "AsmCut")
    AsmCut(o)
    o.Assembly, o.Kind = asm, kind
    if kind == "Hole":
        o.Point, o.Direction, o.Diameter = V(point), V(direction), float(diameter)
    else:
        o.Sketch = sketch
    o.Depth = float(depth)
    o.Label = tr("装配体孔", "Assembly Hole") if kind == "Hole" else tr("装配体切除", "Assembly Cut")
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
    doc.recompute()
    targets = list(targets) if targets else _hits(asm, o.ToolShape)
    o.Targets = targets
    res = []
    for t in targets:
        r = asm.newObject("Part::FeaturePython", "AsmCutResult")
        AsmCutResult(r)
        r.Feature, r.Target = o, t
        r.Label = tr("{}（装配体切）", "{} (assembly cut)").format(t.Label)
        if FreeCAD.GuiUp:
            r.ViewObject.Proxy = 0
        res.append(r)
        _hide(t)
    o.Results = res
    if sketch is not None:
        _hide(sketch)
    doc.recompute()
    if propagate:
        propagate_to_parts(o)
    return o


def propagate_to_parts(feat):
    """把装配特征传到零件里（零件是零件设计的实体）。返回加上的特征。"""
    out = []
    feat.PropagateToParts = True
    for t in feat.Targets:
        body = t.LinkedObject
        if body is None or body.TypeId != "PartDesign::Body":
            continue
        if any(o in feat.PartFeatures for o in body.Group):
            continue
        out.append(pdfeature.new_feature(body, "PartDesign::FeatureSubtractivePython", "AsmCut",
                                         PartCutFromAssembly, tr("装配体切除", "Assembly Cut"),
                                         {"ToolShape": _tool_in_body(feat, t, body), "AsmFeature": feat.Label}))
    feat.PartFeatures = list(feat.PartFeatures) + out
    feat.Document.recompute()
    return out


# ---------------------------------------------------------------- 选择、命令
def _sel():
    """[(装配体, 零部件链接, 子元素名, 点击点)]；零件 / 草图 / 平面另外返回。"""
    import FreeCADGui as Gui

    from . import mates

    comps, others = [], []
    for s in Gui.Selection.getSelectionEx("", 0):
        subs = s.SubElementNames or [""]
        pts = list(s.PickedPoints or []) + [None] * len(subs)
        for sub, pt in zip(subs, pts):
            asm = None
            if s.Object.TypeId == "Assembly::AssemblyObject":
                asm = s.Object
            if asm is not None and sub:
                try:
                    leaf_obj = s.Object.getSubObjectList(sub)[-1]
                except Exception:
                    leaf_obj = None
                if leaf_obj is not None and leaf_obj.TypeId in ("App::Plane", "App::Line"):
                    others.append((leaf_obj, "", pt))  # 装配体原点里的基准面 / 轴
                    continue
                ref = mates.ref_of(asm, s.Object, sub)
                if ref is not None:
                    comps.append((asm, ref[0], sub.split(".")[-1], pt))
                    continue
            others.append((s.Object, sub.split(".")[-1] if sub else "", pt))
    return comps, others


class ComponentPatternCommand:
    def GetResources(self):
        return {"MenuText": tr("零部件阵列", "Component Pattern"),
                "ToolTip": tr("选一个零部件：线性或圆周阵列，跟着源零部件走",
                              "Select a component: linear or circular pattern that follows the seed")}

    def IsActive(self):
        c, _o = _sel()
        return bool(c)

    def Activated(self):
        c, _o = _sel()
        asm, link = c[0][0], c[0][1]
        vals = pdfeature.ASK["numbers"](tr("零部件阵列", "Component Pattern"),
                                        [(tr("方式（0 线性 / 1 圆周）", "Mode (0 linear / 1 circular)"), 0.0, "", 0, 1),
                                         (tr("个数（含源）", "Count (incl. seed)"), 4.0, "", 2, 1000),
                                         (tr("间距 / 相邻夹角", "Spacing / angle"), 30.0, "", -1e5, 1e5),
                                         (tr("方向 / 轴（0 x / 1 y / 2 z）", "Direction / axis (0 x / 1 y / 2 z)"),
                                          0.0, "", 0, 2)])
        if vals is None:
            return None
        ax = "XYZ"[int(round(vals[3]))]
        if vals[0] < 0.5:
            return pattern(asm, link, "Linear", int(round(vals[1])), vals[2], tuple(AXES[ax]))
        return pattern(asm, link, "Circular", int(round(vals[1])), axis=ax, angle=vals[2])


class MirrorComponentCommand:
    def GetResources(self):
        return {"MenuText": tr("镜像零部件", "Mirror Components"),
                "ToolTip": tr("选零部件和一个平面（基准面、坐标平面或平的面）：镜像出反手件",
                              "Select a component and a plane: create the opposite-hand part")}

    def _plane(self, comps, others):
        for o, sub, _pt in others:
            if o.TypeId == "App::Plane":
                pl = global_placement(o)
                return V(pl.Base), pl.Rotation.multVec(V(0, 0, 1))
        import Part

        for asm, link, leaf, _pt in comps[1:]:
            if leaf.startswith("Face"):
                face = Part.getShape(asm, link.Name + "." + leaf, needSubElement=True, transform=True)
                u0, u1, v0, v1 = face.ParameterRange
                return face.CenterOfMass, face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        return None

    def IsActive(self):
        c, o = _sel()
        return bool(c) and self._plane(c, o) is not None

    def Activated(self):
        c, o = _sel()
        p, n = self._plane(c, o)
        return mirror(c[0][0], c[0][1], p, n)


class ReplaceComponentCommand:
    def GetResources(self):
        return {"MenuText": tr("替换零部件", "Replace Components"),
                "ToolTip": tr("先选装配体里的零部件，再在模型树里选新零件：换掉，配合保留",
                              "Select a component, then the new part: replace it and keep the mates")}

    def _new(self, others):
        for o, sub, _pt in others:
            if not sub and hasattr(o, "Shape") and o.TypeId not in ("Assembly::AssemblyObject", "App::Link"):
                return o
        return None

    def IsActive(self):
        c, o = _sel()
        return bool(c) and self._new(o) is not None

    def Activated(self):
        c, o = _sel()
        return replace(c[0][0], c[0][1], self._new(o))


class AsmHoleCommand:
    def GetResources(self):
        return {"MenuText": tr("装配体孔", "Assembly Hole"),
                "ToolTip": tr("在零部件的面上点一点：从这里垂直钻孔，穿过碰到的零部件（只改装配体）",
                              "Click a point on a component face: drill through the components (assembly only)")}

    def IsActive(self):
        c, _o = _sel()
        return any(leaf.startswith("Face") for _a, _l, leaf, _p in c)

    def Activated(self):
        import Part

        c, _o = _sel()
        asm, link, leaf, pt = [x for x in c if x[2].startswith("Face")][0]
        face = Part.getShape(asm, link.Name + "." + leaf, needSubElement=True, transform=True)
        p = V(pt) if pt is not None else face.CenterOfMass
        u, v = face.Surface.parameter(p)
        n = face.normalAt(u, v)
        vals = pdfeature.ASK["numbers"](tr("装配体孔", "Assembly Hole"),
                                        [(tr("孔径", "Diameter"), 10.0, "mm", 0.01, 1e4),
                                         (tr("深度（0 = 穿透）", "Depth (0 = through)"), 0.0, "mm", 0, 1e5)])
        if vals is None:
            return None
        return asm_cut(asm, "Hole", point=p + n * 1e-3, direction=n * -1, diameter=vals[0], depth=vals[1])


class AsmCutCommand:
    def GetResources(self):
        return {"MenuText": tr("装配体切除", "Assembly Cut"),
                "ToolTip": tr("选装配体和一个草图：拉伸切除穿过碰到的零部件（只改装配体）",
                              "Select an assembly sketch: extrude-cut through the components (assembly only)")}

    def _args(self):
        import FreeCADGui as Gui

        from . import mates

        sel = Gui.Selection.getSelection()
        sks = [o for o in sel if o.TypeId == "Sketcher::SketchObject"]
        asm = mates.assembly_of(FreeCAD.ActiveDocument) if FreeCAD.ActiveDocument else None
        return asm, (sks[0] if sks else None)

    def IsActive(self):
        asm, sk = self._args()
        return asm is not None and sk is not None

    def Activated(self):
        asm, sk = self._args()
        vals = pdfeature.ASK["numbers"](tr("装配体切除", "Assembly Cut"),
                                        [(tr("深度（0 = 穿透）", "Depth (0 = through)"), 0.0, "mm", 0, 1e5)])
        if vals is None:
            return None
        return asm_cut(asm, "Extrude", sketch=sk, depth=vals[0])
