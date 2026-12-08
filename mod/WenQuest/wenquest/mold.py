"""模具工具（细则-对标SW-13；对标 SolidWorks 的 Mold Tools）：缩放、分型线、关闭曲面、分型面、型芯 / 型腔、侧抽、模具清单。

做法（开模方向 d）：
- 面按法向分“朝上”（n·d > −容差，竖直面算朝上，归型腔）和“朝下”（n·d < −容差）；一个面上两种都有的是跨立面。
  跨立面的“轮廓线”（n·d = 0 的点）都在一个垂直于 d 的平面上时（球、轴线垂直于 d 的圆柱……），用那个平面去截这个面，
  截出来的线就是它那一段分型线；不在一个平面上的报出来，请人先分割那个面。
- 朝上面和朝下面之间的边 + 跨立面的轮廓线，连成一个个闭环：围的面积最大的那个是分型线，其余的是要“关闭”的开口。
- 分型面：这一轮只做“分型线在一个垂直于 d 的平面上”的情况（平分型）：那个平面上，外面一个大方框、中间挖掉分型线围的区域。
  分型线不平的报出来（偏差记在细则）。
- 型芯 / 型腔：模块 = 零件包围盒各边留边；（模块 − 零件）用分型面 + 关闭曲面切开，伸到分型面上方的块 = 型腔，其余 = 型芯。
"""

import math

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-6
ASK = {}


# ---------------------------------------------------------------- 缩放

def scaled_shape(shape, s, sx=None, sy=None, sz=None):
    """按收缩率放大（%）：绕重心缩放；sx/sy/sz 给了就分方向（None = 用 s）。"""
    fx, fy, fz = [1 + (x if x is not None else s) / 100.0 for x in (sx, sy, sz)]
    sols = shape.Solids
    if len(sols) == 1:
        c = sols[0].CenterOfMass
    elif sols:  # 几块：按体积加权的重心
        tot = sum(x.Volume for x in sols)
        c = V()
        for x in sols:
            c += x.CenterOfMass * (x.Volume / tot)
    else:
        c = shape.BoundBox.Center
    m = FreeCAD.Matrix()
    m.move(-c)
    k = FreeCAD.Matrix()
    k.scale(fx, fy, fz)
    m = k.multiply(m)
    t = FreeCAD.Matrix()
    t.move(c)
    m = t.multiply(m)
    if abs(fx - fy) < 1e-15 and abs(fy - fz) < 1e-15:
        out = shape.copy()
        out.scale(fx, c)  # 等比例：保持解析曲面（圆柱还是圆柱），体积精确
    else:
        out = shape.transformGeometry(m)  # 三个方向不同：曲面变成 B 样条（偏差见细则）
    if len(out.Solids) == 1:
        out = out.Solids[0]
    return out


# ---------------------------------------------------------------- 面分类、分型线

def _frame(d):
    """以 d 为 z 轴的局部坐标系（Rotation）。"""
    d = V(d).normalize()
    return FreeCAD.Rotation(V(0, 0, 1), d)


def _face_normals(f, n=7):
    out = []
    u0, u1, v0, v1 = f.ParameterRange
    for i in range(n):
        for j in range(n):
            u = u0 + (u1 - u0) * (i + 0.5) / n
            v = v0 + (v1 - v0) * (j + 0.5) / n
            try:
                if f.isPartOfDomain(u, v):
                    out.append((u, v, f.normalAt(u, v)))
            except Exception:
                pass
    for vx in f.Vertexes:
        try:
            u, v = f.Surface.parameter(vx.Point)
            out.append((u, v, f.normalAt(u, v)))
        except Exception:
            pass
    return out


def classify(shape, d, tol=1e-6):
    """每个面：up / down / straddle。返回 [(面, 类别, 样本)]。"""
    d = V(d).normalize()
    out = []
    for f in shape.Faces:
        smp = _face_normals(f)
        vals = [n.dot(d) for _u, _v, n in smp]
        if not vals:
            out.append((f, "up", smp))
            continue
        if min(vals) > -tol:
            c = "up"
        elif max(vals) < tol:
            c = "down"
        else:
            c = "straddle"
        out.append((f, c, smp))
    return out


def _silhouette_height(f, d, smp):
    """跨立面上 n·d = 0 的点（参数网格里相邻两点变号处二分）沿 d 的高度；都相同就返回它，否则 None。"""
    d = V(d).normalize()
    hs = []
    pts = sorted(smp, key=lambda x: (x[0], x[1]))
    for (u1, v1, n1) in pts:
        for (u2, v2, n2) in pts:
            if (u1, v1) >= (u2, v2):
                continue
            a, b = n1.dot(d), n2.dot(d)
            if a * b < 0 and (abs(u1 - u2) < 1e-12 or abs(v1 - v2) < 1e-12):
                lo, hi = (u1, v1), (u2, v2)
                fa = a
                for _ in range(60):
                    m = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2)
                    fm = f.normalAt(*m).dot(d)
                    if fm * fa > 0:
                        lo, fa = m, fm
                    else:
                        hi = m
                p = f.valueAt(*lo)
                hs.append(p.dot(d))
    if not hs:
        return None
    if max(hs) - min(hs) > 1e-4 * max(1.0, abs(max(hs))):
        return None
    return sum(hs) / len(hs)


def parting(shape, d, tol=1e-6):
    """分型线和开口。返回 {"loops": [Wire…]（按围的面积从大到小）, "parting": Wire 或 None, "openings": [Wire…],
    "height": 分型线所在高度（平的时候）或 None, "straddle": [不能自动处理的跨立面名], "errors": [...]}。"""
    import Part

    d = V(d).normalize()
    cls = classify(shape, d, tol)
    kind = {}
    for (f, c, _s) in cls:
        kind[f.hashCode()] = c
    edges = []
    straddle_bad = []
    for i, (f, c, smp) in enumerate(cls):
        if c != "straddle":
            continue
        h = _silhouette_height(f, d, smp)
        if h is None:
            straddle_bad.append("Face%d" % (i + 1))
            continue
        big = 10 * shape.BoundBox.DiagonalLength + 10
        pl = Part.makePlane(2 * big, 2 * big, d * h + _perp(d)[0] * (-big) + _perp(d)[1] * (-big), d, _perp(d)[0])
        sec = f.section(pl)
        edges += list(sec.Edges)
    for e in shape.Edges:
        fs = shape.ancestorsOfType(e, Part.Face)
        ks = {kind.get(x.hashCode()) for x in fs}
        if "up" in ks and "down" in ks:
            edges.append(e)
    out = {"loops": [], "parting": None, "openings": [], "height": None, "straddle": straddle_bad, "errors": []}
    if straddle_bad:
        out["errors"].append((tr("跨立面 {}：轮廓线不在一个平面上，先用分割线把它分成上下两块",
                                 "Straddle faces {}: split them first").format("、".join(straddle_bad)),
                              "straddle"))
    if not edges:
        out["errors"].append((tr("找不到分型线（零件所有面都朝一个方向？）", "No parting line found"), "none"))
        return out
    loops = []
    for grp in Part.sortEdges(edges):
        try:
            w = Part.Wire(grp)
        except Exception:
            continue
        if not w.isClosed():
            out["errors"].append((tr("有一段分型线没闭合（{} 条边）", "Open parting chain ({} edges)").format(len(grp)), "open"))
            continue
        loops.append(w)
    loops.sort(key=lambda w: -_proj_area(w, d))
    out["loops"] = loops
    if loops:
        out["parting"] = loops[0]
        out["openings"] = loops[1:]
        hs = [v.Point.dot(d) for v in loops[0].Vertexes] + [loops[0].Edges[0].valueAt(
            loops[0].Edges[0].FirstParameter).dot(d)]
        # 平不平：环上取点看沿 d 的高度
        ps = [p.dot(d) for e in loops[0].Edges for p in e.discretize(9)]
        if max(ps) - min(ps) < 1e-6 * max(1.0, max(abs(x) for x in ps)):
            out["height"] = sum(ps) / len(ps)
        _ = hs
    return out


def _perp(d):
    r = _frame(d)
    return r.multVec(V(1, 0, 0)), r.multVec(V(0, 1, 0))


def _proj_area(w, d):
    """闭环在垂直于 d 的平面上投影围的面积（鞋带公式）。"""
    u, v = _perp(d)
    pts = [p for e in w.Edges for p in e.discretize(40)[:-1]]
    if len(pts) < 3:
        return 0.0
    xy = [(p.dot(u), p.dot(v)) for p in pts]
    # 按环的顺序：Wire 的边已排好，但每条边方向可能相反；用 OrderedVertexes 取顺序更稳
    try:
        pts = []
        for e in w.OrderedEdges:
            ps = e.discretize(40)
            pts += ps[:-1]
        xy = [(p.dot(u), p.dot(v)) for p in pts]
    except Exception:
        pass
    a = 0.0
    for i in range(len(xy)):
        x1, y1 = xy[i]
        x2, y2 = xy[(i + 1) % len(xy)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def shutoff_faces(openings):
    """开口补面：平的用平面，不平的用填充曲面。"""
    import Part

    out = []
    for w in openings:
        try:
            out.append(Part.Face(w))
            continue
        except Exception:
            pass
        try:
            out.append(Part.makeFilledFace(w.Edges))
        except Exception:
            pass
    return out


def parting_surface(loop, d, h, reach):
    """平分型：在高度 h 的平面上，以分型线中心为中心、边长 2·reach 的方框，挖掉分型线围的区域。"""
    import Part

    d = V(d).normalize()
    u, v = _perp(d)
    c = loop.BoundBox.Center
    c = c - d * (c.dot(d) - h)
    corners = [c + u * sx * reach + v * sy * reach for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    outer = Part.Face(Part.makePolygon(corners + [corners[0]]))
    inner = Part.Face(loop)
    return outer.cut(inner).Faces[0]


def block_for(shape, d, margin):
    """模块：零件在以 d 为 z 轴的局部坐标系里的包围盒，各边留 margin。"""
    import Part

    r = _frame(d)
    inv = r.inverted()
    loc = shape.copy()
    loc.Placement = FreeCAD.Placement(V(), inv).multiply(loc.Placement)
    bb = loc.BoundBox
    box = Part.makeBox(bb.XLength + 2 * margin, bb.YLength + 2 * margin, bb.ZLength + 2 * margin,
                       V(bb.XMin - margin, bb.YMin - margin, bb.ZMin - margin))
    box.Placement = FreeCAD.Placement(V(), r).multiply(box.Placement)
    return box


def split_core_cavity(part, d, margin=20.0):
    """型芯 / 型腔。返回 {"core", "cavity", "block", "parting_face", "shutoffs", "parting", "errors"}。"""
    import Part
    from BOPTools import SplitAPI

    d = V(d).normalize()
    pr = parting(part, d)
    out = {"core": None, "cavity": None, "block": None, "parting_face": None, "shutoffs": [], "parting": pr,
           "errors": list(pr["errors"])}
    if pr["parting"] is None:
        return out
    if pr["height"] is None:
        out["errors"].append((tr("分型线不在一个垂直于开模方向的平面上：这一轮只做平分型", "Non-planar parting line"),
                              "nonplanar"))
        return out
    block = block_for(part, d, margin)
    reach = block.BoundBox.DiagonalLength
    pf = parting_surface(pr["parting"], d, pr["height"], reach)
    so = shutoff_faces(pr["openings"])
    body = block.cut(part)
    pieces = SplitAPI.slice(body, [pf] + so, "Split")
    up, dn = [], []
    for s in pieces.Solids:
        # 伸到分型面上方的块是型腔（不能看重心：碗的内腔深，型腔那块的重心可能在分型面下面）
        top = max(v.Point.dot(d) for v in s.Vertexes)
        (up if top > pr["height"] + 1e-6 * max(1.0, abs(pr["height"])) else dn).append(s)

    def merge(ss):
        if not ss:
            return None
        r = ss[0]
        for s in ss[1:]:
            r = r.fuse(s)
        try:
            r = r.removeSplitter()
        except Exception:
            pass
        return r if len(r.Solids) != 1 else r.Solids[0]

    out.update(core=merge(dn), cavity=merge(up), block=block, parting_face=pf, shutoffs=so)
    _ = Part
    return out


def side_core(piece, sketch_shape, direction, length):
    """侧抽：草图面沿 direction 拉 length 成工具体，和型芯 / 型腔求交 = 侧抽；返回 (侧抽, 剩下的那块)。"""
    import Part

    faces = sketch_shape.Faces
    if not faces:
        w = Part.Wire(sketch_shape.Edges)
        faces = [Part.Face(w)]
    tool = faces[0].extrude(V(direction).normalize() * length)
    side = piece.common(tool)
    rest = piece.cut(tool)
    return side, rest


# ---------------------------------------------------------------- 参数化对象

class _Base:
    def __init__(self, obj, wqtype):
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "")
        obj.WQType = wqtype
        obj.setEditorMode("WQType", 2)
        obj.addProperty("App::PropertyString", "Status", "Mold", "")
        obj.setEditorMode("Status", 1)
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


class Scale(_Base):
    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Base", "Mold", "要缩放的零件")
        obj.addProperty("App::PropertyFloat", "Shrink", "Mold", "收缩率 %（三个方向一样）")
        for a in "XYZ":
            obj.addProperty("App::PropertyFloat", "Shrink" + a, "Mold", "{} 方向收缩率 %（0 = 用上面那个）".format(a))
        _Base.__init__(self, obj, "WQMoldScale")

    def execute(self, obj):
        if obj.Base is None:
            return
        sx, sy, sz = [getattr(obj, "Shrink" + a) or None for a in "XYZ"]
        obj.Shape = scaled_shape(obj.Base.Shape, obj.Shrink, sx, sy, sz)


class Mold(_Base):
    """一套型芯 / 型腔：Part（要做模具的零件，通常是缩放后的）、开模方向、模块留边。
    形体 = 型芯 + 型腔；分型线、关闭曲面、分型面存在属性里，并各有一个显示对象（Part::Feature，重算时更新）。"""

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Part", "Mold", "要做模具的零件（一般是缩放后的）")
        obj.addProperty("App::PropertyVector", "Direction", "Mold", "开模方向（型腔往这边走）")
        obj.Direction = V(0, 0, 1)
        obj.addProperty("App::PropertyLength", "Margin", "Mold", "模块在零件外各边留多少")
        obj.Margin = 20.0
        obj.addProperty("App::PropertyLinkList", "SideCores", "Mold", "侧抽（从型芯 / 型腔里扣掉）")
        obj.addProperty("Part::PropertyPartShape", "CoreShape", "Mold", "")
        obj.addProperty("Part::PropertyPartShape", "CavityShape", "Mold", "")
        obj.addProperty("Part::PropertyPartShape", "PartingLine", "Mold", "")
        obj.addProperty("Part::PropertyPartShape", "ShutOffs", "Mold", "")
        obj.addProperty("Part::PropertyPartShape", "PartingFace", "Mold", "")
        for p in ("CoreShape", "CavityShape", "PartingLine", "ShutOffs", "PartingFace"):
            obj.setEditorMode(p, 2)
        _Base.__init__(self, obj, "WQMold")

    def execute(self, obj):
        import Part

        if obj.Part is None:
            return
        r = split_core_cavity(obj.Part.Shape, obj.Direction, float(obj.Margin))
        pr = r["parting"]
        obj.PartingLine = Part.makeCompound(pr["loops"][:1]) if pr["loops"] else Part.Shape()
        obj.ShutOffs = Part.makeCompound(r["shutoffs"]) if r["shutoffs"] else Part.Shape()
        obj.PartingFace = r["parting_face"] if r["parting_face"] is not None else Part.Shape()
        core, cav = r["core"], r["cavity"]
        for sc in obj.SideCores:
            t = getattr(sc, "Tool", None)
            if t is None or t.isNull():
                continue
            if core is not None:
                core = core.cut(t)
            if cav is not None:
                cav = cav.cut(t)
        obj.CoreShape = core if core is not None else Part.Shape()
        obj.CavityShape = cav if cav is not None else Part.Shape()
        obj.Shape = Part.makeCompound([s for s in (core, cav) if s is not None]) if (core or cav) else Part.Shape()
        obj.Status = "；".join(e[0] for e in r["errors"]) or tr("型芯、型腔已分开", "Core and cavity split")


class SideCore(_Base):
    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Mold", "Mold", "哪一套模具")
        obj.addProperty("App::PropertyLink", "Sketch", "Mold", "侧抽截面（草图或平面）")
        obj.addProperty("App::PropertyVector", "Direction", "Mold", "拉伸方向（往零件里）")
        obj.addProperty("App::PropertyLength", "Length", "Mold", "拉多长")
        obj.addProperty("Part::PropertyPartShape", "Tool", "Mold", "")
        obj.setEditorMode("Tool", 2)
        _Base.__init__(self, obj, "WQMoldSideCore")

    def execute(self, obj):
        import Part

        if obj.Mold is None or obj.Sketch is None:
            return
        faces = obj.Sketch.Shape.Faces or [Part.Face(Part.Wire(obj.Sketch.Shape.Edges))]
        tool = faces[0].extrude(V(obj.Direction).normalize() * float(obj.Length))
        obj.Tool = tool
        m = obj.Mold
        pieces = [s for s in (m.Proxy and _raw(m)) if s is not None]
        side = None
        for p in pieces:
            c = p.common(tool)
            if c.Volume > 1e-9:
                side = c if side is None else side.fuse(c)
        obj.Shape = side if side is not None else Part.Shape()
        obj.Status = tr("侧抽体积 {:.3f}", "Side core volume {:.3f}").format(side.Volume if side else 0.0)


def _raw(m):
    """型芯、型腔（没扣侧抽之前的）：重新算一遍分割。"""
    r = split_core_cavity(m.Part.Shape, m.Direction, float(m.Margin))
    return [r["core"], r["cavity"]]


def _vp(o, color, transparency=0, lw=None):
    if not FreeCAD.GuiUp:
        return
    o.ViewObject.Proxy = 0
    try:
        o.ViewObject.ShapeColor = color
        o.ViewObject.Transparency = transparency
        if lw:
            o.ViewObject.LineWidth = lw
    except Exception:
        pass


def make_scale(doc, base, shrink, sx=0.0, sy=0.0, sz=0.0):
    o = doc.addObject("Part::FeaturePython", "MoldScale")
    Scale(o)
    o.Label = tr("缩放", "Scale") + " " + base.Label
    o.Base, o.Shrink, o.ShrinkX, o.ShrinkY, o.ShrinkZ = base, shrink, sx, sy, sz
    _vp(o, (0.8, 0.8, 0.85))
    if FreeCAD.GuiUp:
        base.ViewObject.Visibility = False
    doc.recompute()
    return o


def make_mold(doc, part, direction=(0, 0, 1), margin=20.0):
    o = doc.addObject("Part::FeaturePython", "Mold")
    Mold(o)
    o.Label = tr("模具", "Mold")
    o.Part, o.Direction, o.Margin = part, V(*direction), margin
    _vp(o, (0.55, 0.65, 0.8), 60)
    doc.recompute()
    return o


def make_side_core(doc, mold, sketch, direction, length):
    o = doc.addObject("Part::FeaturePython", "SideCore")
    SideCore(o)
    o.Label = tr("侧抽", "Side core")
    o.Mold, o.Sketch, o.Direction, o.Length = mold, sketch, V(*direction), length
    _vp(o, (0.85, 0.55, 0.2))
    doc.recompute()
    mold.SideCores = list(mold.SideCores) + [o]
    doc.recompute()
    return o


def mold_list(mold):
    """模具清单：[(名字, 长, 宽, 高, 体积)]。"""
    rows = []
    for name, s in ((tr("型腔", "Cavity"), mold.CavityShape), (tr("型芯", "Core"), mold.CoreShape)):
        if s is not None and not s.isNull():
            bb = s.BoundBox
            rows.append((name, bb.XLength, bb.YLength, bb.ZLength, s.Volume))
    for sc in mold.SideCores:
        if not sc.Shape.isNull():
            bb = sc.Shape.BoundBox
            rows.append((sc.Label, bb.XLength, bb.YLength, bb.ZLength, sc.Shape.Volume))
    return rows


def export_csv(mold, folder):
    import csv
    import os

    p = os.path.join(folder, "mold_list.csv")
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "x_mm", "y_mm", "z_mm", "volume_mm3"])
        for r in mold_list(mold):
            w.writerow([r[0]] + ["{:.3f}".format(x) for x in r[1:]])
    return p


def show_parts(mold):
    """把分型线、关闭曲面、分型面、型芯、型腔各放一个显示对象（Part::Feature，不参数化，重做时替换）。"""
    doc = mold.Document
    for o in list(doc.Objects):
        if getattr(o, "WQMoldView", "") == mold.Name:
            doc.removeObject(o.Name)
    out = {}
    for key, label, shape, col in (("parting_line", tr("分型线", "Parting line"), mold.PartingLine, (0.9, 0.1, 0.1)),
                                   ("shutoff", tr("关闭曲面", "Shut-off"), mold.ShutOffs, (0.95, 0.7, 0.1)),
                                   ("parting_face", tr("分型面", "Parting surface"), mold.PartingFace, (0.2, 0.7, 0.3)),
                                   ("cavity", tr("型腔", "Cavity"), mold.CavityShape, (0.6, 0.7, 0.9)),
                                   ("core", tr("型芯", "Core"), mold.CoreShape, (0.85, 0.75, 0.55))):
        if shape is None or shape.isNull():
            continue
        o = doc.addObject("Part::Feature", "Mold_" + key)
        o.addProperty("App::PropertyString", "WQMoldView", "WenQuest", "")
        o.WQMoldView = mold.Name
        o.Shape = shape
        o.Label = label
        if FreeCAD.GuiUp:
            o.ViewObject.ShapeColor = col
            if key == "parting_line":
                o.ViewObject.LineColor = col
                o.ViewObject.LineWidth = 4
            if key in ("parting_face",):
                o.ViewObject.Transparency = 60
        out[key] = o
    if FreeCAD.GuiUp:
        mold.ViewObject.Visibility = False
    doc.recompute()
    return out


# ---------------------------------------------------------------- 命令

def _ask_number(title, label, value, unit):
    from . import electrical as E

    return E._ask_number(title, label, value, unit)


def _ask_choice(title, label, items):
    from . import pipinggui as G

    return G._ask_choice(title, label, items)


def _info(t):
    from . import electrical as E

    E._info(t)


def _warn(t):
    from . import electrical as E

    E._warn(t)


def _folder(t):
    from . import electrical as E

    return E._ask_folder(t)


ASK.update(number=_ask_number, choice=_ask_choice, info=_info, warn=_warn, folder=_folder)


def _err(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        ASK["warn"](str(e))
        FreeCAD.Console.PrintWarning("WenQuest mold: {}\n".format(e))
        return None


def _sel_objs():
    import FreeCADGui as Gui

    return [s.Object for s in Gui.Selection.getSelectionEx()]


def _part_of_sel(kinds=None):
    for o in _sel_objs():
        if hasattr(o, "Shape") and o.Shape.Solids and (kinds is None or getattr(o, "WQType", "") in kinds):
            return o
    raise ValueError(tr("先选零件", "Select a part first"))


def _the_mold(doc):
    ms = [o for o in _sel_objs() if getattr(o, "WQType", "") == "WQMold"] or \
        [o for o in doc.Objects if getattr(o, "WQType", "") == "WQMold"]
    if not ms:
        raise ValueError(tr("还没有模具：先点“型芯 / 型腔”", "No mold yet"))
    return ms[-1]


DIRS = [("+Z", (0, 0, 1)), ("−Z", (0, 0, -1)), ("+X", (1, 0, 0)), ("−X", (-1, 0, 0)), ("+Y", (0, 1, 0)),
        ("−Y", (0, -1, 0))]


def _ask_dir():
    s = ASK["choice"](tr("开模方向", "Pull direction"), tr("型腔往哪边走：", "Cavity moves toward:"),
                      [k for k, _v in DIRS])
    return dict(DIRS).get(s) if s else None


def cmd_scale():
    def go():
        p = _part_of_sel()
        s = ASK["number"](tr("缩放（收缩率）", "Scale (shrinkage)"), tr("收缩率", "Shrinkage"), 0.5, "%")
        return make_scale(p.Document, p, s) if s is not None else None
    return _err(go)


def cmd_parting_line():
    def go():
        p = _part_of_sel()
        d = _ask_dir()
        if d is None:
            return None
        pr = parting(p.Shape, d)
        if pr["errors"] and pr["parting"] is None:
            raise ValueError("\n".join(e[0] for e in pr["errors"]))
        doc = p.Document
        import Part

        o = doc.addObject("Part::Feature", "PartingLine")
        o.Shape = Part.makeCompound([pr["parting"]] + pr["openings"])
        o.Label = tr("分型线", "Parting line")
        if FreeCAD.GuiUp:
            o.ViewObject.LineColor = (0.9, 0.1, 0.1)
            o.ViewObject.LineWidth = 4
        msg = tr("分型线一圈 {:.3f} mm；另有 {} 个开口要关闭", "Parting line {:.3f} mm; {} openings").format(
            pr["parting"].Length, len(pr["openings"]))
        if pr["errors"]:
            msg += "\n" + "\n".join(e[0] for e in pr["errors"])
        ASK["info"](msg)
        doc.recompute()
        return pr
    return _err(go)


def cmd_shutoff():
    def go():
        p = _part_of_sel()
        d = _ask_dir()
        if d is None:
            return None
        pr = parting(p.Shape, d)
        fs = shutoff_faces(pr["openings"])
        doc = p.Document
        import Part

        if not fs:
            ASK["info"](tr("没有要关闭的开口", "No openings to shut off"))
            return []
        o = doc.addObject("Part::Feature", "ShutOff")
        o.Shape = Part.makeCompound(fs)
        o.Label = tr("关闭曲面", "Shut-off surfaces")
        if FreeCAD.GuiUp:
            o.ViewObject.ShapeColor = (0.95, 0.7, 0.1)
        doc.recompute()
        ASK["info"](tr("补了 {} 个开口，面积 {}", "{} openings, areas {}").format(
            len(fs), "、".join("{:.3f}".format(f.Area) for f in fs)))
        return fs
    return _err(go)


def cmd_core_cavity():
    def go():
        p = _part_of_sel()
        d = _ask_dir()
        if d is None:
            return None
        m = ASK["number"](tr("型芯 / 型腔", "Core / cavity"), tr("模块在零件外各边留", "Block margin"), 20.0, "mm")
        if m is None:
            return None
        mold = make_mold(p.Document, p, d, m)
        if mold.CoreShape.isNull() or mold.CavityShape.isNull():
            ASK["warn"](mold.Status)
        else:
            show_parts(mold)
        return mold
    return _err(go)


def cmd_side_core():
    def go():
        doc = FreeCAD.ActiveDocument
        mold = _the_mold(doc)
        sk = [o for o in _sel_objs() if o.TypeId == "Sketcher::SketchObject" or
              (hasattr(o, "Shape") and o.Shape.Faces and not o.Shape.Solids)]
        if not sk:
            raise ValueError(tr("先选侧抽的截面草图", "Select the side-core sketch"))
        d = _ask_dir()
        if d is None:
            return None
        L = ASK["number"](tr("侧抽", "Side core"), tr("拉多长", "Length"), 30.0, "mm")
        if L is None:
            return None
        sc = make_side_core(doc, mold, sk[0], d, L)
        show_parts(mold)
        ASK["info"](sc.Status)
        return sc
    return _err(go)


def cmd_list():
    def go():
        mold = _the_mold(FreeCAD.ActiveDocument)
        rows = mold_list(mold)
        ASK["info"]("\n".join("{}：{:.1f} × {:.1f} × {:.1f} mm，体积 {:.1f} mm³".format(*r) for r in rows))
        d = ASK["folder"](tr("模具清单导出到文件夹（取消 = 不导出）", "Export mold list (cancel = skip)"))
        if d:
            export_csv(mold, d)
        return rows
    return _err(go)


COMMANDS = [
    ("WQ_MoldScale", "缩放", "Scale", "按收缩率把零件放大（生成模具用零件，原零件不动）", "Scale by shrinkage", cmd_scale),
    ("WQ_PartingLine", "分型线", "Parting Lines", "给开模方向，自动找出分型线（朝上面和朝下面的分界）",
     "Find the parting line for a pull direction", cmd_parting_line),
    ("WQ_ShutOff", "关闭曲面", "Shut-off Surfaces", "把贯穿的开口补上曲面", "Close through openings", cmd_shutoff),
    ("WQ_CoreCavity", "型芯 / 型腔", "Tooling Split", "分型面 + 关闭曲面把模块切成型芯、型腔",
     "Split the mold block into core and cavity", cmd_core_cavity),
    ("WQ_SideCore", "侧抽", "Core", "选侧抽截面草图，从型芯 / 型腔里切出侧抽", "Cut a side core from a sketch", cmd_side_core),
    ("WQ_MoldList", "模具清单", "Mold List", "型腔、型芯、侧抽的外形尺寸和体积，可导出 CSV", "Mold component list", cmd_list),
]


def register():
    import FreeCADGui as Gui

    from . import electrical as E

    for name, zh, en, tz, te, fn in COMMANDS:
        Gui.addCommand(name, E.Cmd(name, zh, en, tz, te, fn))
