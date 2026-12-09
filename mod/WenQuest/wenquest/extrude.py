"""拉伸补缺（细则-对标SW-15，对标表 3.1）：成形到顶点、薄壁特征。

FreeCAD 的凸台已经有：给定深度、两侧对称（Midplane）、成形到下一面 / 最远面 / 面（带“离面距离” Offset）/ 实体；
缺的两样在这里做成零件设计的 Python 特征（和第四轮的筋一样，在实体里、可编辑、改尺寸重算）：
- 成形到顶点（Up To Vertex）：拉到“过所选顶点、平行于草图平面”的那个面；
- 薄壁特征（Thin Feature）：轮廓不填实，按壁厚做成一圈壁：闭合轮廓向内 / 向外 / 两侧，开口轮廓侧 1 / 侧 2 / 两侧，
  拐角按斜接（和 SolidWorks 一样尖角）。
"""

import FreeCAD

from . import pdfeature
from .i18n import tr

V = FreeCAD.Vector
THIN_SIDES = ["Inside", "Outside", "Both"]   # 闭合轮廓：向内 / 向外 / 两侧对称；开口轮廓：侧 1 / 侧 2 / 两侧对称


def sketch_normal(sk):
    return sk.Placement.Rotation.multVec(V(0, 0, 1))


def profile_faces(sk):
    """草图里闭合的线围成的面（有孔的按外圈减内圈）。草图形体在实体局部坐标里。"""
    import Part

    wires = [w for w in sk.Shape.Wires if w.isClosed()]
    if not wires:
        raise ValueError(tr("草图里没有闭合的轮廓", "the sketch has no closed profile"))
    faces = [Part.Face(w) for w in wires]
    faces.sort(key=lambda f: -f.Area)
    out = []
    for f in faces:
        host = next((o for o in out if o.isInside(f.CenterOfMass, 1e-7, True)), None)
        if host is not None:
            out[out.index(host)] = host.cut(f)
        else:
            out.append(f)
    return out


def _vertex_point(obj, body):
    """所选顶点在实体局部坐标里的位置。"""
    link = obj.Vertex
    if not link:
        raise ValueError(tr("没选顶点", "no vertex selected"))
    o, subs = link[0], link[1]
    sub = subs[0] if subs else ""
    p = V(o.Shape.getElement(sub).Point) if sub else V(o.Shape.Vertexes[0].Point)
    if body is not None and pdfeature.body_of(o) is not body:
        # 实体外的对象：形体是全局坐标，换到实体局部
        p = body.Placement.inverse().multVec(p)
    return p


class PadToVertex(pdfeature.Feature):
    TYPE = "WQPadToVertex"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyLink", "Profile", "Extrude", tr("草图", "Sketch"))
        obj.addProperty("App::PropertyLinkSub", "Vertex", "Extrude", tr("成形到的顶点", "Up-to vertex"))
        obj.addProperty("App::PropertyLength", "Length", "Extrude", tr("算出的深度（只读）", "Resulting depth (read-only)"))
        obj.setEditorMode("Length", 1)

    def compute(self, obj):
        sk = obj.Profile
        if sk is None:
            raise ValueError(tr("没有草图", "no sketch"))
        body = pdfeature.body_of(obj)
        n = sketch_normal(sk)
        p = _vertex_point(obj, body)
        h = (p - sk.Placement.Base).dot(n)
        if abs(h) < 1e-9:
            raise ValueError(tr("顶点在草图平面上，拉不出厚度", "the vertex lies on the sketch plane"))
        obj.Length = abs(h)
        tool = [f.extrude(n * h) for f in profile_faces(sk)]
        base = pdfeature.base_shape(obj)
        return tool[0].fuse(tool[1:]) if base.isNull() else base.fuse(tool)


def thin_faces(sk, t, side="Inside"):
    """薄壁的截面（草图平面上的面）。"""
    import Part

    out = []
    for w in sk.Shape.Wires:
        if w.isClosed():
            f0 = Part.Face(w)
            if side == "Inside":
                out.append(f0.cut(Part.Face(w.makeOffset2D(-t, join=2))))
            elif side == "Outside":
                out.append(Part.Face(w.makeOffset2D(t, join=2)).cut(f0))
            else:
                out.append(Part.Face(w.makeOffset2D(t / 2.0, join=2)).cut(Part.Face(w.makeOffset2D(-t / 2.0, join=2))))
        else:
            d = {"Inside": [t], "Outside": [-t], "Both": [t / 2.0, -t / 2.0]}[side]
            parts = [w.makeOffset2D(x, join=2, fill=True, openResult=True) for x in d]
            out.append(parts[0] if len(parts) == 1 else parts[0].fuse(parts[1:]).removeSplitter())
    if not out:
        raise ValueError(tr("草图是空的", "the sketch is empty"))
    return out


class ThinPad(pdfeature.Feature):
    TYPE = "WQThinPad"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyLink", "Profile", "Extrude", tr("草图（闭合或开口）", "Sketch (closed or open)"))
        obj.addProperty("App::PropertyLength", "Length", "Extrude", tr("深度", "Depth"))
        obj.addProperty("App::PropertyBool", "Midplane", "Extrude", tr("两侧对称", "Mid plane"))
        obj.addProperty("App::PropertyBool", "Reversed", "Extrude", tr("反向", "Reversed"))
        obj.addProperty("App::PropertyLength", "Thickness", "Thin", tr("壁厚", "Wall thickness"))
        obj.addProperty("App::PropertyEnumeration", "ThinSide", "Thin",
                        tr("壁厚方向：向内（侧 1）/ 向外（侧 2）/ 两侧对称", "Thickness side: inside / outside / both"))
        obj.ThinSide = THIN_SIDES
        obj.Length, obj.Thickness = 10.0, 1.0

    def compute(self, obj):
        sk = obj.Profile
        if sk is None:
            raise ValueError(tr("没有草图", "no sketch"))
        n = sketch_normal(sk) * (-1.0 if obj.Reversed else 1.0)
        L = float(obj.Length)
        tool = []
        for f in thin_faces(sk, float(obj.Thickness), obj.ThinSide):
            if obj.Midplane:
                f = f.copy()
                f.translate(n * (-L / 2.0))
            tool.append(f.extrude(n * L))
        base = pdfeature.base_shape(obj)
        return tool[0].fuse(tool[1:]) if base.isNull() else base.fuse(tool)


def pad_to_vertex(body, sketch, obj, sub):
    f = pdfeature.new_feature(body, "PartDesign::FeaturePython", "PadToVertex", PadToVertex,
                              tr("成形到顶点", "Up To Vertex"), {"Profile": sketch, "Vertex": (obj, [sub])})
    if FreeCAD.GuiUp:
        sketch.ViewObject.Visibility = False
    return f


def thin_pad(body, sketch, length, thickness, side="Inside", midplane=False):
    f = pdfeature.new_feature(body, "PartDesign::FeaturePython", "ThinPad", ThinPad, tr("薄壁拉伸", "Thin Extrude"),
                              {"Profile": sketch, "Length": length, "Thickness": thickness, "ThinSide": side,
                               "Midplane": midplane})
    if FreeCAD.GuiUp:
        sketch.ViewObject.Visibility = False
    return f


# ---------------------------------------------------------------- 命令

def _sel():
    """选择里的草图和顶点：(草图, (对象, "VertexN")）；没有的给 None。"""
    import FreeCADGui as Gui

    sk, vert = None, None
    for s in Gui.Selection.getSelectionEx():
        o = s.Object
        subs = [x for x in (s.SubElementNames or []) if x]
        if o.TypeId == "Sketcher::SketchObject" and not any(x.startswith("Vertex") for x in subs):
            sk = o
            continue
        for sub in subs:
            if sub.startswith("Vertex"):
                vert = (o, sub)
    return sk, vert


class PadToVertexCommand:
    def GetResources(self):
        return {"MenuText": tr("成形到顶点", "Extrude Up To Vertex"),
                "ToolTip": tr("先选草图，再按住 Ctrl 选一个顶点：拉伸到过这个顶点、平行于草图的面",
                              "Select a sketch and a vertex: extrude up to the plane through the vertex")}

    def IsActive(self):
        sk, v = _sel()
        return sk is not None and v is not None

    def Activated(self):
        sk, (o, leaf) = _sel()
        body = pdfeature.body_of(sk) or pdfeature.active_body()
        return pad_to_vertex(body, sk, o, leaf)


class ThinPadCommand:
    def GetResources(self):
        return {"MenuText": tr("薄壁拉伸", "Thin Extrude"),
                "ToolTip": tr("选草图（闭合或开口线）：按壁厚拉出一圈壁（向内 / 向外 / 两侧）",
                              "Select a sketch: extrude it as a thin wall")}

    def IsActive(self):
        return _sel()[0] is not None

    def Activated(self):
        sk, _v = _sel()
        body = pdfeature.body_of(sk) or pdfeature.active_body()
        vals = pdfeature.ASK["numbers"](tr("薄壁拉伸", "Thin Extrude"),
                                        [(tr("深度", "Depth"), 10.0, "mm", 0.001, 1e5),
                                         (tr("壁厚", "Thickness"), 1.0, "mm", 0.001, 1e4)])
        if not vals:
            return None
        side = ASK["side"](sk)
        if side is None:
            return None
        return thin_pad(body, sk, vals[0], vals[1], side)


def _ask_side(sk):
    from PySide import QtGui

    import FreeCADGui as Gui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    closed = all(w.isClosed() for w in sk.Shape.Wires)
    items = [tr("向内", "Inside"), tr("向外", "Outside"), tr("两侧对称", "Both sides")] if closed else \
        [tr("侧 1", "Side 1"), tr("侧 2", "Side 2"), tr("两侧对称", "Both sides")]
    s, ok = W.QInputDialog.getItem(Gui.getMainWindow(), tr("薄壁拉伸", "Thin Extrude"), tr("壁厚方向：", "Thickness:"),
                                   items, 0, False)
    return THIN_SIDES[items.index(s)] if ok else None


ASK = {"side": _ask_side}
