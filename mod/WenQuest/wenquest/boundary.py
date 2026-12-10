"""边界凸台 / 边界切除（细则-对标SW-20，对标表 3.4）。

和放样的区别：可以用第二个方向的曲线（引导线）控制两轮廓之间的形状。
- 没有引导线：几个封闭轮廓之间光滑过渡（同放样）。
- 有引导线（两个轮廓、边数相同）：每根引导线连两轮廓上对应的顶点；轮廓第 i 条边、对应的另一条边、
  两端的两根引导线围成一块面（四边填充），各块面 + 两端轮廓面缝成实体。
轮廓用草图（或问渠文字之类的二维对象）；引导线用 3D 草图（“断开”分成几根）或草图。
"""

import FreeCAD

from . import pdfeature
from .i18n import tr

V = FreeCAD.Vector


def _wire(obj):
    w = obj.Shape.Wires
    if not w:
        raise ValueError(tr("{} 里没有封闭轮廓", "{} has no closed profile").format(obj.Label))
    return max(w, key=lambda x: x.BoundBox.DiagonalLength)


def _guide_edges(objs):
    """引导线对象 → 每根引导线一条线（一条线由若干边连成）。"""
    import Part

    out = []
    for o in objs:
        for w in o.Shape.Wires:
            out.append(w)
        if not o.Shape.Wires:
            out += [Part.Wire(e) for e in o.Shape.Edges]
    return out


def _near(p, q, tol):
    return (p - q).Length <= tol


def boundary_solid(profiles, guides=(), tol=1e-4):
    """profiles：[线]；guides：[线]。返回实体。"""
    import Part

    if len(profiles) < 2:
        raise ValueError(tr("至少两个轮廓", "at least two profiles"))
    if not guides:
        return Part.makeLoft(profiles, True, False)
    if len(profiles) != 2:
        raise ValueError(tr("带引导线时只支持两个轮廓", "with guide curves, use exactly two profiles"))
    w1, w2 = profiles
    e1 = Part.Wire(w1.OrderedEdges).OrderedEdges
    e2 = w2.OrderedEdges
    if len(e1) != len(e2):
        raise ValueError(tr("两个轮廓边数不同（{} 和 {}）", "profiles have different edge counts ({} and {})")
                         .format(len(e1), len(e2)))
    v1 = [e.Vertexes[0].Point for e in Part.Wire(e1).OrderedEdges]
    # 每个顶点 → 从它出发的引导线和它在第二个轮廓上的对应点
    gmap = []
    for p in v1:
        hit = None
        for g in guides:
            a, b = g.Vertexes[0].Point, g.Vertexes[-1].Point
            if _near(a, p, tol):
                hit = (g, b)
            elif _near(b, p, tol):
                hit = (g, a)
            if hit:
                break
        if hit is None:
            raise ValueError(tr("轮廓顶点 ({:.3f}, {:.3f}, {:.3f}) 上没有引导线",
                                "no guide curve starts at profile vertex ({:.3f}, {:.3f}, {:.3f})").format(p.x, p.y, p.z))
        gmap.append(hit)
    faces = []
    n = len(v1)
    for i in range(n):
        ga, qa = gmap[i]
        gb, qb = gmap[(i + 1) % n]
        e_far = [e for e in e2 if {(_near(e.Vertexes[0].Point, qa, tol), _near(e.Vertexes[-1].Point, qb, tol)),
                                    (_near(e.Vertexes[0].Point, qb, tol), _near(e.Vertexes[-1].Point, qa, tol))}
                 & {(True, True)}]
        if not e_far:
            raise ValueError(tr("引导线没把两个轮廓的对应边连起来", "guide curves do not join matching edges"))
        edges = [e1[i]] + list(gb.Edges) + [e_far[0]] + list(ga.Edges)
        faces.append(Part.makeFilledFace(Part.Wire(Part.__sortEdges__(edges)).OrderedEdges))
    faces += [Part.Face(w1), Part.Face(w2)]
    sewn = Part.makeCompound(faces)
    sewn.sewShape()
    shells = [sh for sh in sewn.Shells if sh.isClosed()]
    if not shells:
        raise ValueError(tr("围不成封闭的实体", "the faces do not close into a solid"))
    s = Part.Solid(shells[0])
    if s.Volume < 0:
        s.reverse()
    return s


class Boundary(pdfeature.Feature):
    TYPE = "WQBoundary"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkList", "Profiles", "Boundary", tr("轮廓（按顺序）", "Profiles (in order)"))
        obj.addProperty("App::PropertyLinkList", "Guides", "Boundary", tr("引导线（方向 2）", "Guide curves (direction 2)"))
        obj.addProperty("App::PropertyBool", "Cut", "Boundary", tr("切除（否 = 凸台）", "Cut (false = boss)"))
        super().__init__(obj)

    def compute(self, obj):
        tool = boundary_solid([_wire(p) for p in obj.Profiles], _guide_edges(obj.Guides))
        base = pdfeature.base_shape(obj)
        if base.isNull():
            if obj.Cut:
                raise ValueError(tr("切除前先要有实体", "nothing to cut"))
            return tool
        return base.cut(tool) if obj.Cut else base.fuse(tool)


def make(body, profiles, guides=(), cut=False):
    typ = "PartDesign::FeatureSubtractivePython" if cut else "PartDesign::FeatureAdditivePython"
    o = pdfeature.new_feature(body, typ, "BoundaryCut" if cut else "Boundary", Boundary,
                              tr("边界切除", "Boundary Cut") if cut else tr("边界凸台", "Boundary Boss"),
                              {"Profiles": list(profiles), "Guides": list(guides), "Cut": cut})
    if FreeCAD.GuiUp:
        for p in list(profiles) + list(guides):
            p.ViewObject.Visibility = False
    return o


def _is_curve_obj(o):
    return o.TypeId == "Sketcher::SketchObject" or getattr(o, "WQType", "") in ("WQSketch3D", "WQSketchText")


def _sel():
    """选择顺序：先选轮廓（封闭的草图），再选引导线（3D 草图或不封闭的草图）。"""
    import FreeCADGui as Gui

    profs, guides = [], []
    for o in Gui.Selection.getSelection():
        if not _is_curve_obj(o):
            continue
        closed = bool(o.Shape.Wires) and all(w.isClosed() for w in o.Shape.Wires)
        (profs if closed and getattr(o, "WQType", "") != "WQSketch3D" else guides).append(o)
    return profs, guides


class _Cmd:
    CUT = False

    def GetResources(self):
        if self.CUT:
            return {"MenuText": tr("边界切除", "Boundary Cut"),
                    "ToolTip": tr("先选两个以上轮廓，再选引导线（可不选）：围成的实体从零件里切掉",
                                  "Select profiles, then optional guide curves: cut the bounded solid")}
        return {"MenuText": tr("边界凸台", "Boundary Boss"),
                "ToolTip": tr("先选两个以上轮廓，再选引导线（可不选）：围成实体",
                              "Select profiles, then optional guide curves: build the bounded solid")}

    def IsActive(self):
        profs, _g = _sel()
        return len(profs) >= 2 and pdfeature.body_of(profs[0]) is not None

    def Activated(self):
        profs, guides = _sel()
        return make(pdfeature.body_of(profs[0]), profs, guides, self.CUT)


class BoundaryBossCommand(_Cmd):
    CUT = False


class BoundaryCutCommand(_Cmd):
    CUT = True
