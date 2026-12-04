"""筋（细则-对标SW-4 第 3 步，对标表 3.8；SolidWorks 的“筋”）。

草图里画开放线（一段或多段），给厚度，筋长到和实体接上为止：
- 线的两端沿端点切线延长到实体外（线画短了也行）。
- 方向“平行于草图”：材料在草图平面内从线往实体那边长，厚度沿草图法向（两侧各一半 / 只在一侧）。
- 方向“垂直于草图”：材料沿草图法向从线长到实体，厚度在草图平面内（线的两侧 / 一侧）。
做法：把可能的区域做成一块大板，减去实体，剩下的块里只留“接着草图线、而且四周被实体围住（不伸到大板外沿）”的，
并到实体上。一块都留不下（筋接不到实体）就报错，不硬做。
"""

import FreeCAD

from . import pdfeature
from .i18n import tr

SIDES = ["Both", "Side1", "Side2"]
DIRECTIONS = ["ParallelToSketch", "NormalToSketch"]
TOL = 1e-6


def _extended(wire, L):
    """开放线两端沿切线各延长 L。"""
    import Part

    edges = wire.OrderedEdges
    e0, e1 = edges[0], edges[-1]
    p0 = wire.OrderedVertexes[0].Point
    p1 = wire.OrderedVertexes[-1].Point
    t0 = e0.tangentAt(e0.FirstParameter) if (e0.Vertexes[0].Point - p0).Length < TOL else -e0.tangentAt(e0.LastParameter)
    t1 = e1.tangentAt(e1.LastParameter) if (e1.Vertexes[-1].Point - p1).Length < TOL else -e1.tangentAt(e1.FirstParameter)
    t0, t1 = FreeCAD.Vector(t0).normalize(), FreeCAD.Vector(t1).normalize()
    return Part.Wire([Part.makeLine(p0 - t0 * L, p0)] + list(edges) + [Part.makeLine(p1, p1 + t1 * L)])


def _fuse_all(solids):
    if len(solids) == 1:
        return solids[0]
    return solids[0].multiFuse(solids[1:]).removeSplitter()


def rib_tool(base, wire, normal, thickness, side="Both", direction="ParallelToSketch"):
    """筋要加的材料（不含实体）。base、wire 都在实体局部坐标里。"""
    import Part

    n = FreeCAD.Vector(normal).normalize()
    bb = FreeCAD.BoundBox(base.BoundBox)
    bb.add(wire.BoundBox)
    L = 2.0 * bb.DiagonalLength + 10.0
    wx = _extended(wire, L)
    t = float(thickness)
    regions = []  # 线的每一侧分开算（两侧连在一起时，开放那一侧会把整块带成不封闭）
    if direction == "ParallelToSketch":
        p0 = wire.OrderedVertexes[0].Point
        p1 = wire.OrderedVertexes[-1].Point
        chord = p1 - p0
        if chord.Length < TOL:
            chord = wire.OrderedEdges[0].tangentAt(wire.OrderedEdges[0].FirstParameter)
        d = n.cross(chord).normalize()  # 草图平面内、垂直于线的方向
        lo = {"Both": -t / 2.0, "Side1": 0.0, "Side2": -t}[side]
        for s in (1.0, -1.0):
            sheet = wx.extrude(d * (s * L))
            sheet.translate(n * lo)
            regions.append(_fuse_all([f.extrude(n * t) for f in sheet.Faces]))
    else:
        # 沿法向拉成片，再按厚度往片的一侧 / 两侧加厚（直线没有确定的平面，不能用二维偏移）
        offs = {"Both": [t / 2.0, -t / 2.0], "Side1": [t], "Side2": [-t]}[side]
        # 草图平面内只在实体包围盒的范围里长（不然从实体旁边漏过去，整块不封闭）；沿法向不限
        b0 = base.BoundBox
        ax = max(range(3), key=lambda i: abs([n.x, n.y, n.z][i]))
        lo_ = [b0.XMin, b0.YMin, b0.ZMin]
        size = [b0.XLength, b0.YLength, b0.ZLength]
        lo_[ax] -= 2 * L
        size[ax] += 4 * L
        clip = Part.makeBox(size[0], size[1], size[2], FreeCAD.Vector(*lo_))
        for s in (1.0, -1.0):
            sheet = wx.extrude(n * (s * L))
            parts = [sheet.makeOffsetShape(o, 1e-7, inter=False, self_inter=False, offsetMode=0, join=2, fill=True)
                     for o in offs]
            regions.append(_fuse_all(parts).common(clip))
    keep = []
    lim = FreeCAD.BoundBox(bb)
    lim.enlarge(1e-4)
    for region in regions:
        for piece in region.cut(base).Solids:
            if piece.Volume < 1e-9 or piece.distToShape(wire)[0] > 1e-5:
                continue
            pb = piece.BoundBox
            if not (lim.isInside(FreeCAD.Vector(pb.XMin, pb.YMin, pb.ZMin)) and
                    lim.isInside(FreeCAD.Vector(pb.XMax, pb.YMax, pb.ZMax))):
                continue
            keep.append(piece)
    if not keep:
        raise ValueError(tr("筋接不到实体：线的两边都没有被实体围住的区域", "the rib does not reach the body"))
    return keep


class Rib(pdfeature.Feature):
    TYPE = "WQRib"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyLink", "Profile", "Rib", tr("筋的草图（开放线）", "Rib sketch (open profile)"))
        obj.addProperty("App::PropertyLength", "Thickness", "Rib", tr("厚度", "Thickness"))
        obj.addProperty("App::PropertyEnumeration", "ThicknessSide", "Rib", tr("厚度方向：两侧 / 侧 1 / 侧 2", "Side"))
        obj.addProperty("App::PropertyEnumeration", "Direction", "Rib",
                        tr("拉伸方向：平行于草图 / 垂直于草图", "Extrusion direction"))
        obj.ThicknessSide = SIDES
        obj.Direction = DIRECTIONS
        obj.Thickness = 4.0

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        sk = obj.Profile
        if sk is None:
            raise ValueError(tr("没有草图", "no sketch"))
        shape = sk.Shape.copy()
        wires = [w for w in shape.Wires if not w.isClosed()]
        if not wires:
            raise ValueError(tr("筋的草图要画开放线", "the rib sketch needs an open profile"))
        normal = sk.Placement.Rotation.multVec(FreeCAD.Vector(0, 0, 1))  # 草图放在实体里，局部坐标
        pieces = []
        for w in wires:
            pieces += rib_tool(base, w, normal, obj.Thickness, obj.ThicknessSide, obj.Direction)
        res = base.fuse(pieces)
        return res


def rib(body, sketch, thickness, side="Both", direction="ParallelToSketch"):
    obj = pdfeature.new_feature(body, "PartDesign::FeaturePython", "Rib", Rib, tr("筋", "Rib"),
                                {"Profile": sketch, "Thickness": thickness, "ThicknessSide": side,
                                 "Direction": direction})
    if FreeCAD.GuiUp:
        sketch.ViewObject.Visibility = False
    body.Document.recompute()
    return obj


class RibCommand:
    def GetResources(self):
        return {"MenuText": tr("筋", "Rib"),
                "ToolTip": tr("先选一个画了开放线的草图：给厚度，筋自动延伸到实体",
                              "Select a sketch with an open profile; the rib extends to the body")}

    def _sketch(self):
        import FreeCADGui as Gui

        for o in Gui.Selection.getSelection():
            if o.TypeId == "Sketcher::SketchObject":
                return o
        return None

    def IsActive(self):
        return pdfeature.active_body() is not None and self._sketch() is not None

    def Activated(self):
        sk = self._sketch()
        body = pdfeature.body_of(sk) or pdfeature.active_body()
        vals = pdfeature.ASK["numbers"](tr("筋", "Rib"), [(tr("厚度", "Thickness"), 4.0, "mm", 0.001, 1e4)])
        if vals:
            rib(body, sk, vals[0])
