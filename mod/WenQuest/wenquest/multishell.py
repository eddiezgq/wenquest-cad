"""多厚度抽壳（细则-对标SW-15，对标表 3.7；SolidWorks 抽壳的“多厚度设定”）。

选要去掉的面（开口），给默认壁厚，再给几张面各自的壁厚。做法：
先按所有壁厚里最小的那个整体向内抽壳，得到“内腔”；再对每张壁厚比最小值大的面，从内腔里切掉
“从这张面往里 t 那么厚的一层”（面沿内法向拉伸 t），最后用零件减内腔。
要单独给厚度的面必须是平面（曲面上“往里 t 那一层”不是简单拉伸，这一轮不做）；默认壁厚比最小值大时，
其余的面也要是平面。
"""

import FreeCAD

from . import pdfeature
from .i18n import tr

V = FreeCAD.Vector


def _face(base, name):
    return base.getElement(name)


def multi_shell(base, open_faces, t0, special):
    """base：实体；open_faces：要去掉的面名；t0：默认壁厚；special：{面名: 壁厚}。返回抽壳后的实体。"""
    import Part

    tmin = min([t0] + list(special.values()))
    opened = [_face(base, n) for n in open_faces]
    inner = base.makeThickness(opened, -tmin, 1e-6, False, False, 0, 2)   # join=2：尖角（和 SolidWorks 一样）
    cavity = base.cut(inner)
    names = [n for n in ("Face%d" % (i + 1) for i in range(len(base.Faces))) if n not in open_faces]
    thick = {n: special.get(n, t0) for n in names}
    for n, t in thick.items():
        if t <= tmin + 1e-12:
            continue
        f = _face(base, n)
        if not isinstance(f.Surface, Part.Plane):
            raise ValueError(tr("{} 不是平面：单独给壁厚的面要是平面", "{} is not planar").format(n))
        u0, u1, v0, v1 = f.ParameterRange
        nrm = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        if f.Orientation == "Reversed":
            pass  # normalAt 已按面的朝向给出（朝外）
        cavity = cavity.cut(f.extrude(nrm * -t))
    return base.cut(cavity)


class MultiShell(pdfeature.Feature):
    TYPE = "WQMultiShell"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkSubList", "OpenFaces", "Shell", tr("要去掉的面（开口）", "Faces to remove"))
        obj.addProperty("App::PropertyLength", "Thickness", "Shell", tr("默认壁厚", "Default thickness"))
        obj.addProperty("App::PropertyStringList", "Faces", "Shell", tr("单独给壁厚的面", "Faces with own thickness"))
        obj.addProperty("App::PropertyFloatList", "Thicknesses", "Shell", tr("这些面的壁厚（mm）", "Their thicknesses"))
        obj.Thickness = 2.0

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        if base.isNull():
            raise ValueError(tr("前面没有实体", "nothing to shell"))
        open_faces = [sub for _o, subs in obj.OpenFaces for sub in subs]
        if len(obj.Faces) != len(obj.Thicknesses):
            raise ValueError(tr("面和壁厚个数不一样", "faces and thicknesses differ in number"))
        return multi_shell(base, open_faces, float(obj.Thickness), dict(zip(obj.Faces, obj.Thicknesses)))


def make(body, base_feature, open_faces, thickness, special):
    """special：{面名: 壁厚}（面名按 base_feature 的形体）。"""
    f = pdfeature.new_feature(body, "PartDesign::FeaturePython", "MultiShell", MultiShell,
                              tr("多厚度抽壳", "Multi-thickness Shell"),
                              {"OpenFaces": [(base_feature, list(open_faces))], "Thickness": thickness,
                               "Faces": list(special), "Thicknesses": [float(x) for x in special.values()]})
    return f


class MultiShellCommand:
    """先选要去掉的面（开口），按住 Ctrl 再选要单独给壁厚的面（第二次选的面）：
    对话框里先给默认壁厚，再逐张给单独壁厚。"""

    def GetResources(self):
        return {"MenuText": tr("多厚度抽壳", "Multi-thickness Shell"),
                "ToolTip": tr("选要去掉的面，再选要单独给壁厚的面：默认壁厚 + 各面壁厚",
                              "Select faces to remove, then faces with their own thickness")}

    def IsActive(self):
        try:
            return pdfeature.active_body() is not None and any(
                leaf.startswith("Face") for _o, _s, leaf in pdfeature.selected_subs())
        except Exception:
            return False

    def Activated(self):
        import FreeCADGui as Gui

        subs = pdfeature.selected_subs()
        if not subs:
            return None
        body = pdfeature.active_body() or pdfeature.body_of(subs[0][0])
        feat = body.Tip
        faces = [leaf for _o, _s, leaf in subs if leaf.startswith("Face")]
        n_open = ASK["open_count"](faces)
        if n_open is None:
            return None
        open_faces, others = faces[:n_open], faces[n_open:]
        fields = [(tr("默认壁厚", "Default thickness"), 2.0, "mm", 0.001, 1e4)] + \
            [(tr("{} 的壁厚", "Thickness of {}").format(n), 2.0, "mm", 0.001, 1e4) for n in others]
        vals = pdfeature.ASK["numbers"](tr("多厚度抽壳", "Multi-thickness Shell"), fields)
        if not vals:
            return None
        Gui.Selection.clearSelection()
        return make(body, feat, open_faces, vals[0], dict(zip(others, vals[1:])))


def _ask_open_count(faces):
    """选中的面里前几张是“要去掉的面”（缺省 1）。"""
    from PySide import QtGui

    import FreeCADGui as Gui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    n, ok = W.QInputDialog.getInt(Gui.getMainWindow(), tr("多厚度抽壳", "Multi-thickness Shell"),
                                  tr("选中的 {} 张面里，前几张是要去掉的面（开口）？", "How many of the {} selected faces are removed?")
                                  .format(len(faces)), 1, 0, len(faces))
    return n if ok else None


ASK = {"open_count": _ask_open_count}
