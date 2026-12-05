"""曲面（细则-对标SW-7，对标表 9.1、9.2）。

9.1 造型曲面：拉伸、旋转、扫描、放样曲面用 FreeCAD Part 的拉伸 / 旋转 / 扫描 / 放样（“实体”关掉），
边界曲面用 Surface 的 GeomFillSurface，平面区域用 Part 的面；对象都是 FreeCAD 原来的参数化对象，只换名字。
9.2 曲面编辑：填充、延伸用 Surface 工作台原样；等距、剪裁、缝合、加厚是问渠的参数化对象（Part::FeaturePython）。
全是 Python，不改 FreeCAD 源码。
"""

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-7
WQ_TYPES = ("WQOffsetSurface", "WQTrimSurface", "WQKnitSurface", "WQThicken")


def _hide(*objs):
    if FreeCAD.GuiUp:
        for o in objs:
            try:
                o.ViewObject.Visibility = False
            except Exception:
                pass


def _show_surface(obj):
    if FreeCAD.GuiUp:
        try:
            obj.ViewObject.Proxy = 0
        except Exception:
            pass


def _mark(obj, zh, en):
    obj.Label = tr(zh, en)
    return obj


def sketch_normal(sk):
    return sk.Placement.Rotation.multVec(V(0, 0, 1))


# ---------------------------------------------------------------- 9.1 造型曲面
def extruded_surface(doc, sketch, length, reverse=False):
    """拉伸曲面：沿草图法向拉 length（不封面）。"""
    o = doc.addObject("Part::Extrusion", "ExtrudedSurface")
    o.Base = sketch
    o.DirMode = "Normal"
    o.LengthFwd = length
    o.Reversed = reverse
    o.Solid = False
    _mark(o, "拉伸曲面", "Extruded Surface")
    _hide(sketch)
    doc.recompute()
    return o


def revolved_surface(doc, sketch, angle=360.0, axis_link=None):
    """旋转曲面：绕选的直线（axis_link=(对象, 'EdgeN')）转；没选时绕草图的竖轴（草图 Y 轴，过草图原点）。"""
    o = doc.addObject("Part::Revolution", "RevolvedSurface")
    o.Source = sketch
    if axis_link is not None:
        o.AxisLink = axis_link
    else:
        o.Base = sketch.Placement.Base
        o.Axis = sketch.Placement.Rotation.multVec(V(0, 1, 0))
    o.Angle = angle
    o.Solid = False
    _mark(o, "旋转曲面", "Revolved Surface")
    _hide(sketch)
    doc.recompute()
    return o


def swept_surface(doc, profile, path, path_edges=None):
    o = doc.addObject("Part::Sweep", "SweptSurface")
    o.Sections = [profile]
    o.Spine = (path, list(path_edges or []))
    o.Solid = False
    o.Frenet = True
    _mark(o, "扫描曲面", "Swept Surface")
    _hide(profile, path)
    doc.recompute()
    return o


def lofted_surface(doc, sections, ruled=False):
    o = doc.addObject("Part::Loft", "LoftedSurface")
    o.Sections = list(sections)
    o.Solid = False
    o.Ruled = ruled
    _mark(o, "放样曲面", "Lofted Surface")
    _hide(*sections)
    doc.recompute()
    return o


class BoundaryEdges:
    """边界曲面用的边：圆弧、椭圆等换成同样形状的有理 B 样条（精确，不近似）再交给 Surface 的 GeomFillSurface——
    直接给圆弧时 FreeCAD 会先近似，曲面边界离原来的边差 2e-4 mm（12-05 实测）。"""

    TYPE = "WQBoundaryEdges"

    def __init__(self, obj, edges):
        obj.addProperty("App::PropertyLinkSubList", "Edges", "Surface", "边界的边（按顺序）")
        obj.Edges = [(o, [sub]) for o, sub in edges]
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def execute(self, obj):
        import Part

        out = []
        for o, subs in obj.Edges:
            for sub in subs:
                e = o.Shape.getElement(sub)
                c = e.Curve
                if c.TypeId not in ("Part::GeomBSplineCurve", "Part::GeomBezierCurve"):
                    c = c.toBSpline(e.FirstParameter, e.LastParameter)
                out.append(Part.Edge(c))
        obj.Shape = Part.makeCompound(out)

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def boundary_surface(doc, edges):
    """边界曲面：2–4 条边围成（edges = [(对象, 'EdgeN'), …]）。"""
    import Surface  # noqa: F401  （载入 Surface 模块的对象类型）

    be = doc.addObject("Part::FeaturePython", "BoundaryEdges")
    BoundaryEdges(be, edges)
    _mark(be, "边界曲面的边", "Boundary Surface Edges")
    _show_surface(be)
    doc.recompute()
    _hide(be)
    o = doc.addObject("Surface::GeomFillSurface", "BoundarySurface")
    o.BoundaryList = [(be, ["Edge%d" % (i + 1)]) for i in range(len(edges))]
    _mark(o, "边界曲面", "Boundary Surface")
    doc.recompute()
    return o


def planar_surface(doc, sketches):
    o = doc.addObject("Part::Face", "PlanarSurface")
    o.Sources = list(sketches)
    _mark(o, "平面区域", "Planar Surface")
    _hide(*sketches)
    doc.recompute()
    return o


# ---------------------------------------------------------------- 9.2 填充、延伸（Surface 工作台原样）
def filled_surface(doc, edges):
    import Surface  # noqa: F401

    o = doc.addObject("Surface::Filling", "FilledSurface")
    o.BoundaryEdges = [(ob, sub) for ob, sub in edges]
    _mark(o, "填充曲面", "Filled Surface")
    doc.recompute()
    return o


def extend_surface(doc, obj, face, length=10.0):
    import Surface  # noqa: F401

    o = doc.addObject("Surface::Extend", "ExtendSurface")
    o.Face = (obj, [face])
    o.ExtendUNeg = o.ExtendUPos = o.ExtendVNeg = o.ExtendVPos = length
    _mark(o, "延伸曲面", "Extend Surface")
    _hide(obj)
    doc.recompute()
    return o


# ---------------------------------------------------------------- 9.2 问渠的参数化对象
def faces_of(links):
    """[(对象, ['FaceN', …] 或 [''])] → 面列表（全局坐标）。子元素空 = 整个对象的面。"""
    out = []
    for o, subs in links:
        subs = [s for s in (subs or []) if s]
        if subs:
            out += [o.Shape.getElement(s).copy() for s in subs]
        else:
            out += [f.copy() for f in o.Shape.Faces]
    return out


def _sheet(faces):
    """几张面 → 一张面或一个壳（相接的缝起来）。"""
    import Part

    if len(faces) == 1:
        return faces[0]
    c = Part.makeCompound(faces)
    c.sewShape()
    return c.Shells[0] if len(c.Shells) == 1 else c


def offset_shape(faces, distance):
    return _sheet(faces).makeOffsetShape(distance, TOL)


def thicken_shape(faces, t, side="Outside"):
    """加厚：Outside 向面法向一侧、Inside 反向、Both 两边各 t/2。出实体。"""
    import Part

    s = _sheet(faces)
    if side == "Inside":
        r = s.makeOffsetShape(-t, TOL, fill=True)
    elif side == "Both":
        r = s.makeOffsetShape(-t / 2, TOL).makeOffsetShape(t, TOL, fill=True)
    else:
        r = s.makeOffsetShape(t, TOL, fill=True)
    if r.ShapeType != "Solid" and r.Solids:
        r = r.Solids[0]
    if r.ShapeType == "Solid" and r.Volume < 0:
        r.reverse()
    return r if r.ShapeType == "Solid" else Part.Solid(Part.Shell(r.Faces))


def cutting_tool(obj, span=1e4):
    """剪刀：曲面直接用；草图把线沿草图法向两边各拉 span 成一圈面（像 SolidWorks 用草图剪裁）。"""
    if obj.TypeId == "Sketcher::SketchObject":
        n = sketch_normal(obj)
        import Part

        faces = []
        for w in obj.Shape.Wires:
            w2 = w.copy()
            w2.translate(n * -span)
            faces += w2.extrude(n * (2 * span)).Faces
        return Part.makeCompound(faces)
    return obj.Shape


def trim_pieces(faces, tool_shape):
    """被剪开的各块（Part 的 slice，Split 模式只返回原面上的块）。"""
    import BOPTools.SplitAPI as SA

    return SA.slice(_sheet(faces), [tool_shape], "Split").Faces


def keep_piece(pieces, point, keep=True):
    """留下离 point 最近的那块（keep=False：去掉那块，留其余）。"""
    import Part

    v = Part.Vertex(point)
    k = min(range(len(pieces)), key=lambda i: pieces[i].distToShape(v)[0])
    if keep:
        return pieces[k]
    rest = [p for i, p in enumerate(pieces) if i != k]
    return _sheet(rest) if rest else Part.Shape()


def knit(faces):
    """缝合：返回 (形状, 块数, 自由边数, 封闭否)。用 FreeCAD 的 sewShape（OCC 缝合，默认公差 1e-6 mm；
    12-05 试过传更大的公差，结果不变，所以不设“公差”参数，缝不上就照实报缝隙）。"""
    import Part

    c = Part.makeCompound(faces)
    c.sewShape()
    pieces = list(c.Shells) + [f for f in c.Faces if not any(f.isSame(g) for sh in c.Shells for g in sh.Faces)]
    if len(pieces) == 1:
        sh = pieces[0]
        sh = sh if sh.ShapeType == "Shell" else Part.Shell([sh])
        return sh, 1, len(free_edges(sh)), sh.isClosed()
    return Part.makeCompound(pieces), len(pieces), None, False


def free_edges(shell):
    """只属于一张面的边。"""
    out = []
    for e in shell.Edges:
        n = sum(1 for f in shell.Faces for fe in f.Edges if fe.isSame(e))
        if n < 2:
            out.append(e)
    return out


def max_gap(pieces):
    """缝不上的几块：每块到离它最近的另一块的距离，取最大（就是没缝上的缝隙）。"""
    gap = 0.0
    for i, a in enumerate(pieces):
        gap = max(gap, min(a.distToShape(b)[0] for j, b in enumerate(pieces) if j != i))
    return gap


class _Base:
    TYPE = ""

    def _common(self, obj):
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _links(obj):
    return [(o, list(s)) for o, s in obj.Faces]


class OffsetSurface(_Base):
    TYPE = "WQOffsetSurface"

    def __init__(self, obj, links, d):
        obj.addProperty("App::PropertyLinkSubList", "Faces", "Surface", "要等距的面（或整个曲面）")
        obj.Faces = [(o, list(s) if s else [""]) for o, s in links]
        obj.addProperty("App::PropertyDistance", "Distance", "Surface", "等距距离").Distance = d
        obj.addProperty("App::PropertyBool", "Reverse", "Surface", "反向").Reverse = False
        self._common(obj)

    def execute(self, obj):
        d = obj.Distance.Value * (-1 if obj.Reverse else 1)
        obj.Shape = offset_shape(faces_of(_links(obj)), d)


class TrimSurface(_Base):
    TYPE = "WQTrimSurface"

    def __init__(self, obj, links, tool, point):
        obj.addProperty("App::PropertyLinkSubList", "Faces", "Surface", "被剪的曲面")
        obj.Faces = [(o, list(s) if s else [""]) for o, s in links]
        obj.addProperty("App::PropertyLink", "Tool", "Surface", "剪刀：另一张曲面或草图").Tool = tool
        obj.addProperty("App::PropertyVector", "Pick", "Surface", "点在哪一块上").Pick = point
        obj.addProperty("App::PropertyEnumeration", "Mode", "Surface", "Keep：留下点的那块；Remove：去掉点的那块")
        obj.Mode = ["Keep", "Remove"]
        obj.addProperty("App::PropertyInteger", "Pieces", "Result", "剪开成几块")
        obj.setEditorMode("Pieces", 1)
        self._common(obj)

    def execute(self, obj):
        pieces = trim_pieces(faces_of(_links(obj)), cutting_tool(obj.Tool))
        obj.Pieces = len(pieces)
        obj.Shape = keep_piece(pieces, obj.Pick, obj.Mode == "Keep")


class KnitSurface(_Base):
    TYPE = "WQKnitSurface"

    def __init__(self, obj, links):
        obj.addProperty("App::PropertyLinkSubList", "Faces", "Surface", "要缝合的曲面")
        obj.Faces = [(o, list(s) if s else [""]) for o, s in links]
        obj.addProperty("App::PropertyBool", "MakeSolid", "Surface", "封闭时生成实体").MakeSolid = False
        obj.addProperty("App::PropertyString", "Status", "Result", "缝合结果")
        obj.addProperty("App::PropertyInteger", "Pieces", "Result", "缝完几块")
        obj.addProperty("App::PropertyInteger", "FreeEdges", "Result", "自由边条数（缝成一块时）")
        obj.addProperty("App::PropertyBool", "Closed", "Result", "封闭")
        obj.addProperty("App::PropertyFloat", "Gap", "Result", "缝不上时的最大缝隙 mm")
        for p in ("Status", "Pieces", "FreeEdges", "Closed", "Gap"):
            obj.setEditorMode(p, 1)
        self._common(obj)

    def execute(self, obj):
        import Part

        sh, n, nfree, closed = knit(faces_of(_links(obj)))
        obj.Pieces, obj.FreeEdges, obj.Closed = n, nfree if nfree is not None else -1, closed
        obj.Gap = max_gap(sh.childShapes()) if n > 1 else 0.0
        if n > 1:
            obj.Status = tr("缝不上：缝完还是 {} 块，缝隙最大 {:.4g} mm",
                            "Not knitted: {} pieces, max gap {:.4g} mm").format(n, obj.Gap)
            obj.Shape = sh
            return
        if obj.MakeSolid and not closed:
            obj.Status = tr("没封闭，不能生成实体：自由边 {} 条", "Not closed, no solid: {} free edges").format(nfree)
            obj.Shape = sh
            return
        if obj.MakeSolid:
            s = Part.Solid(sh)
            if s.Volume < 0:
                s.reverse()
            obj.Status = tr("实体", "Solid")
            obj.Shape = s
            return
        obj.Status = tr("一张曲面（封闭）", "One closed surface") if closed else \
            tr("一张曲面，自由边 {} 条", "One surface, {} free edges").format(nfree)
        obj.Shape = sh


class Thicken(_Base):
    TYPE = "WQThicken"

    def __init__(self, obj, links, t):
        obj.addProperty("App::PropertyLinkSubList", "Faces", "Surface", "要加厚的曲面")
        obj.Faces = [(o, list(s) if s else [""]) for o, s in links]
        obj.addProperty("App::PropertyDistance", "Thickness", "Surface", "厚度").Thickness = t
        obj.addProperty("App::PropertyEnumeration", "Side", "Surface", "Outside：沿面法向；Inside：反向；Both：两边各一半")
        obj.Side = ["Outside", "Inside", "Both"]
        self._common(obj)

    def execute(self, obj):
        obj.Shape = thicken_shape(faces_of(_links(obj)), obj.Thickness.Value, obj.Side)


def _make(doc, cls, name, zh, en, links, *args, hide=True):
    obj = doc.addObject("Part::FeaturePython", name)
    cls(obj, links, *args)
    _mark(obj, zh, en)
    _show_surface(obj)
    if hide:
        _hide(*[o for o, _s in links])
    doc.recompute()
    return obj


def offset_surface(doc, links, d, reverse=False):
    o = _make(doc, OffsetSurface, "OffsetSurface", "等距曲面", "Offset Surface", links, d, hide=False)
    if reverse:
        o.Reverse = True
        doc.recompute()
    return o


def trim_surface(doc, links, tool, point, mode="Keep"):
    o = _make(doc, TrimSurface, "TrimSurface", "剪裁曲面", "Trim Surface", links, tool, point)
    _hide(tool)
    if mode != "Keep":
        o.Mode = mode
        doc.recompute()
    return o


def knit_surface(doc, links, make_solid=False):
    o = _make(doc, KnitSurface, "KnitSurface", "缝合曲面", "Knit Surface", links)
    o.MakeSolid = make_solid
    doc.recompute()
    return o


def thicken(doc, links, t, side="Outside"):
    o = _make(doc, Thicken, "Thicken", "加厚", "Thicken", links, t)
    if side != "Outside":
        o.Side = side
        doc.recompute()
    return o


# ---------------------------------------------------------------- 命令
def _ask_number(title, label, value, unit, lo=-1e6):
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    v, ok = W.QInputDialog.getDouble(Gui.getMainWindow(), title, "{} ({})".format(label, unit), value, lo, 1e6, 3)
    return v if ok else None


def _ask_choice(title, label, items):
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    s, ok = W.QInputDialog.getItem(Gui.getMainWindow(), title, label, [z for _k, z in items], 0, False)
    return [k for k, z in items if z == s][0] if ok else None


ASK = {"number": _ask_number, "choice": _ask_choice}


def _sel():
    import FreeCADGui as Gui

    return Gui.Selection.getSelectionEx()


def _sketches():
    return [s.Object for s in _sel() if s.Object.TypeId == "Sketcher::SketchObject"]


def _edges():
    return [(s.Object, n) for s in _sel() for n in s.SubElementNames if n.startswith("Edge")]


def _face_links():
    out = []
    for s in _sel():
        if s.Object.TypeId == "Sketcher::SketchObject":
            continue
        faces = [n for n in s.SubElementNames if n.startswith("Face")]
        if faces or (hasattr(s.Object, "Shape") and s.Object.Shape.Faces):
            out.append((s.Object, faces))
    return out


def _pick_point():
    import FreeCADGui as Gui

    for s in Gui.Selection.getSelectionEx():
        for p in s.PickedPoints:
            return p
    return None


def _edit(obj):
    """建好后在左边面板改参数（属性栏）。"""
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj)


class _Cmd:
    ZH = EN = TIP_ZH = TIP_EN = ""

    def GetResources(self):
        return {"MenuText": tr(self.ZH, self.EN), "ToolTip": tr(self.TIP_ZH, self.TIP_EN)}

    def _done(self, doc, obj):
        doc.commitTransaction()
        if obj is not None and FreeCAD.GuiUp:
            _edit(obj)
        return obj

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        doc.openTransaction(tr(self.ZH, self.EN))
        try:
            obj = self.make(doc)
        except Exception:
            doc.abortTransaction()
            raise
        if obj is None:
            doc.abortTransaction()
            return None
        return self._done(doc, obj)


class ExtrudedSurfaceCmd(_Cmd):
    ZH, EN = "拉伸曲面", "Extruded Surface"
    TIP_ZH, TIP_EN = "选草图：沿草图法向拉出曲面（不封口）", "Select a sketch: extrude it into a surface"

    def IsActive(self):
        return len(_sketches()) >= 1

    def make(self, doc):
        h = ASK["number"](tr(self.ZH, self.EN), tr("深度", "Depth"), 20.0, "mm")
        return extruded_surface(doc, _sketches()[0], abs(h), h < 0) if h else None


class RevolvedSurfaceCmd(_Cmd):
    ZH, EN = "旋转曲面", "Revolved Surface"
    TIP_ZH, TIP_EN = ("选草图（可再选一条直线当旋转轴，不选绕草图竖轴）：转出曲面",
                      "Select a sketch (and optionally an axis line): revolve into a surface")

    def IsActive(self):
        return len(_sketches()) >= 1

    def make(self, doc):
        sk = _sketches()[0]
        axis = [(o, n) for o, n in _edges() if o is not sk]
        a = ASK["number"](tr(self.ZH, self.EN), tr("角度", "Angle"), 360.0, "°", 0.0)
        if not a:
            return None
        return revolved_surface(doc, sk, a, (axis[0][0], [axis[0][1]]) if axis else None)


class SweptSurfaceCmd(_Cmd):
    ZH, EN = "扫描曲面", "Swept Surface"
    TIP_ZH, TIP_EN = "先选轮廓草图，再选路径草图：沿路径扫出曲面", "Select profile sketch, then path sketch"

    def IsActive(self):
        return len(_sketches()) >= 2

    def make(self, doc):
        sk = _sketches()
        return swept_surface(doc, sk[0], sk[1])


class LoftedSurfaceCmd(_Cmd):
    ZH, EN = "放样曲面", "Lofted Surface"
    TIP_ZH, TIP_EN = "按顺序选两个以上的截面草图：放样出曲面", "Select two or more section sketches in order"

    def IsActive(self):
        return len(_sketches()) >= 2

    def make(self, doc):
        return lofted_surface(doc, _sketches())


class BoundarySurfaceCmd(_Cmd):
    ZH, EN = "边界曲面", "Boundary Surface"
    TIP_ZH, TIP_EN = "选 2–4 条首尾相接的边：围成曲面", "Select 2–4 connected edges"

    def IsActive(self):
        return 2 <= len(_edges()) <= 4

    def make(self, doc):
        return boundary_surface(doc, _edges())


class PlanarSurfaceCmd(_Cmd):
    ZH, EN = "平面区域", "Planar Surface"
    TIP_ZH, TIP_EN = "选封闭的草图：生成平面", "Select a closed sketch: planar region"

    def IsActive(self):
        return len(_sketches()) >= 1

    def make(self, doc):
        return planar_surface(doc, _sketches())


class OffsetSurfaceCmd(_Cmd):
    ZH, EN = "等距曲面", "Offset Surface"
    TIP_ZH, TIP_EN = "选面或曲面：按距离等距（负数反向）", "Select faces: offset by a distance (negative = reverse)"

    def IsActive(self):
        return bool(_face_links())

    def make(self, doc):
        d = ASK["number"](tr(self.ZH, self.EN), tr("距离", "Distance"), 5.0, "mm")
        if not d:
            return None
        return offset_surface(doc, _face_links(), abs(d), d < 0)


class TrimSurfaceCmd(_Cmd):
    ZH, EN = "剪裁曲面", "Trim Surface"
    TIP_ZH, TIP_EN = ("先点被剪曲面上要留下的那一块，再选剪刀（另一张曲面或草图）",
                      "Click the piece to keep on the surface, then select the trim tool (surface or sketch)")

    def _parts(self):
        sel = _sel()
        if len(sel) < 2 or not sel[0].PickedPoints:
            return None
        return sel[0], sel[-1].Object

    def IsActive(self):
        return self._parts() is not None

    def make(self, doc):
        s, tool = self._parts()
        mode = ASK["choice"](tr(self.ZH, self.EN), tr("点的那一块", "Picked piece"),
                             [("Keep", tr("留下", "Keep")), ("Remove", tr("去掉", "Remove"))])
        if not mode:
            return None
        faces = [n for n in s.SubElementNames if n.startswith("Face")]
        return trim_surface(doc, [(s.Object, faces if len(s.Object.Shape.Faces) > 1 else [])], tool,
                            s.PickedPoints[0], mode)


class KnitSurfaceCmd(_Cmd):
    ZH, EN = "缝合曲面", "Knit Surface"
    TIP_ZH, TIP_EN = "选几张相接的曲面：缝成一张；封闭的可以生成实体", "Select adjacent surfaces: knit into one"

    def IsActive(self):
        return len(_face_links()) >= 2 or sum(len(f) for _o, f in _face_links()) >= 2

    def make(self, doc):
        mode = ASK["choice"](tr(self.ZH, self.EN), tr("结果", "Result"),
                             [("surface", tr("一张曲面", "Surface")), ("solid", tr("封闭时生成实体", "Try to form solid"))])
        if not mode:
            return None
        return knit_surface(doc, _face_links(), mode == "solid")


class ThickenCmd(_Cmd):
    ZH, EN = "加厚", "Thicken"
    TIP_ZH, TIP_EN = "选曲面：给厚度，出实体（负数向另一侧）", "Select a surface: thicken into a solid"

    def IsActive(self):
        return bool(_face_links())

    def make(self, doc):
        t = ASK["number"](tr(self.ZH, self.EN), tr("厚度", "Thickness"), 2.0, "mm")
        if not t:
            return None
        return thicken(doc, _face_links(), abs(t), "Outside" if t > 0 else "Inside")


COMMANDS = {"WQ_ExtrudedSurface": ExtrudedSurfaceCmd, "WQ_RevolvedSurface": RevolvedSurfaceCmd,
            "WQ_SweptSurface": SweptSurfaceCmd, "WQ_LoftedSurface": LoftedSurfaceCmd,
            "WQ_BoundarySurface": BoundarySurfaceCmd, "WQ_PlanarSurface": PlanarSurfaceCmd,
            "WQ_OffsetSurface": OffsetSurfaceCmd, "WQ_TrimSurface": TrimSurfaceCmd,
            "WQ_KnitSurface": KnitSurfaceCmd, "WQ_Thicken": ThickenCmd}


def register():
    import FreeCADGui as Gui

    try:
        import SurfaceGui  # noqa: F401  （填充曲面、延伸曲面用 Surface 工作台的命令）
    except Exception:
        pass
    for name, cls in COMMANDS.items():
        Gui.addCommand(name, cls())
