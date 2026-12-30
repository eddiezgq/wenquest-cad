"""直接编辑（细则-对标SW-19，对标表 3.16）：移动面、替换面。删除面 FreeCAD 原有（去特征）。

- 移动面：选零件上一个或几个平面，沿各自的外法向挪距离 d（正 = 往外长肉，负 = 往里削）。
  做法：平面沿法向拉出一块，正的并上、负的减掉——相邻面和它垂直（方块、台阶这种）时就是 SolidWorks 的“移动面”结果。
- 替换面：选一个平面和一个目标平面（基准面或别的零件的平面，要和它平行），把这个面挪到目标平面上（距离自动算）。
都做成零件设计的 Python 特征，记着选的面和距离 / 目标，前面的特征改了照样重算。
"""

import FreeCAD

from . import pdfeature
from .i18n import tr
from .fcapi import global_placement, is_geo

V = FreeCAD.Vector


def _normal(f):
    u0, u1, v0, v1 = f.ParameterRange
    return f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)


def move_faces(base, faces, d):
    """base：实体；faces：它上面的平面；d：沿外法向挪多远。"""
    out = base
    for f in faces:
        if "Plane" not in f.Surface.TypeId:
            raise ValueError(tr("只能移动平面", "only plane faces can be moved"))
        n = _normal(f)
        if abs(d) < 1e-12:
            continue
        slab = f.extrude(n * d)
        out = out.fuse(slab) if d > 0 else out.cut(slab)
    return out.removeSplitter()


def plane_of(shape_or_obj, sub=None):
    """(点, 法向)：基准面对象或某个平面。"""
    o = shape_or_obj
    if sub:
        f = o.Shape.getElement(sub)
        return V(f.CenterOfMass), _normal(f)
    if o.TypeId in ("PartDesign::Plane", "App::Plane"):
        pl = global_placement(o) if is_geo(o) else o.Placement
        return V(pl.Base), pl.Rotation.multVec(V(0, 0, 1))
    f = o.Shape.Faces[0]
    return V(f.CenterOfMass), _normal(f)


def distance_to(face, target_point, target_normal):
    """面沿外法向到目标平面的有向距离（两平面要平行）。"""
    n = _normal(face)
    tn = V(target_normal)
    tn.normalize()
    if abs(abs(n.dot(tn)) - 1) > 1e-9:
        raise ValueError(tr("目标平面和这个面不平行", "the target plane is not parallel to the face"))
    return (target_point - face.CenterOfMass).dot(n)


def _faces(obj):
    out = []
    for o, subs in obj.Faces or []:
        for s in subs:
            out.append(o.Shape.getElement(s))
    return out


class MoveFace(pdfeature.Feature):
    TYPE = "WQMoveFace"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkSubList", "Faces", "MoveFace", tr("要挪的平面", "Faces to move"))
        obj.addProperty("App::PropertyDistance", "Distance", "MoveFace", tr("沿外法向挪多远（负 = 往里）", "Offset"))

    def compute(self, obj):
        return move_faces(pdfeature.base_shape(obj), _faces(obj), float(obj.Distance))


class ReplaceFace(pdfeature.Feature):
    TYPE = "WQReplaceFace"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkSubList", "Faces", "ReplaceFace", tr("要替换的平面", "Faces to replace"))
        obj.addProperty("App::PropertyLinkSub", "Target", "ReplaceFace", tr("目标平面（基准面或平面）", "Target plane"))
        obj.addProperty("App::PropertyDistance", "Distance", "ReplaceFace", tr("算出来的距离", "Computed offset"))
        obj.setEditorMode("Distance", 1)

    def compute(self, obj):
        t, subs = obj.Target
        p, n = plane_of(t, subs[0] if subs else None)
        out = pdfeature.base_shape(obj)
        faces = _faces(obj)
        ds = [distance_to(f, p, n) for f in faces]
        if ds:
            obj.Distance = ds[0]
        for f, d in zip(faces, ds):
            out = move_faces(out, [f], d)
        return out


def move_face(body, refs, d):
    return pdfeature.new_feature(body, "PartDesign::FeaturePython", "MoveFace", MoveFace,
                                 tr("移动面", "Move Face"), {"Faces": refs, "Distance": d})


def replace_face(body, refs, target):
    return pdfeature.new_feature(body, "PartDesign::FeaturePython", "ReplaceFace", ReplaceFace,
                                 tr("替换面", "Replace Face"), {"Faces": refs, "Target": target})


def _sel_faces():
    """选中的平面（按对象归组）和别的东西（基准面、另一个零件的面）。"""
    picked = pdfeature.selected_subs()
    import FreeCADGui as Gui

    faces = []
    for o, sub, leaf in picked:
        if not leaf.startswith("Face"):
            continue
        path = sub[: -len(leaf)]
        if path:                    # 从实体选进来是“Box.Face6”：引用要落到真正的特征上（落在实体上会自己依赖自己）
            o = (o.getSubObjectList(path) or [o])[-1]
        if o.TypeId == "PartDesign::Body":
            o = o.Tip
        faces.append((o, leaf))
    planes = []
    for s in Gui.Selection.getSelectionEx("", 0):
        subs = [x for x in (s.SubElementNames or []) if x] or [""]
        for sub in subs:
            o = (s.Object.getSubObjectList(sub) or [s.Object])[-1] if sub else s.Object   # 实体里的基准面：选进来是“Body.DatumZ13.”
            if o is not None and o.TypeId in ("PartDesign::Plane", "App::Plane") and o not in planes:
                planes.append(o)
    return faces, planes


def _group(faces):
    out = {}
    for o, leaf in faces:
        out.setdefault(o, []).append(leaf)
    return list(out.items())


class MoveFaceCommand:
    def GetResources(self):
        return {"MenuText": tr("移动面", "Move Face"),
                "ToolTip": tr("选零件上的平面：沿外法向挪一个距离（正往外、负往里）",
                              "Select plane faces: move them along their normal")}

    def IsActive(self):
        return bool(_sel_faces()[0])

    def Activated(self):
        faces, _p = _sel_faces()
        refs = _group(faces)
        vals = pdfeature.ASK["numbers"](tr("移动面", "Move Face"), [(tr("距离", "Distance"), 5.0, "mm", -1e4, 1e4)])
        if vals is None:
            return None
        body = pdfeature.body_of(refs[0][0]) or pdfeature.active_body()
        return move_face(body, refs, vals[0])


class ReplaceFaceCommand:
    def GetResources(self):
        return {"MenuText": tr("替换面", "Replace Face"),
                "ToolTip": tr("先选零件上的平面，再选目标（基准面或另一个平面，要平行）：把面挪到目标上",
                              "Select a plane face, then a parallel target plane")}

    def IsActive(self):
        faces, planes = _sel_faces()
        return bool((faces and planes) or len(faces) >= 2)

    def Activated(self):
        faces, planes = _sel_faces()
        if planes:
            target = (planes[0], [])
            src = faces
        else:
            src, last = faces[:-1], faces[-1]
            target = (last[0], [last[1]])
        refs = _group(src)
        body = pdfeature.body_of(refs[0][0]) or pdfeature.active_body()
        return replace_face(body, refs, target)
