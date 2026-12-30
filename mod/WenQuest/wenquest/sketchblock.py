"""草图块（细则-对标SW-20，对标表 2.8）。

SolidWorks 的块：把草图里一组几何存成一个整体，可以插到多处；改了块的定义，所有插入处一起变。
FreeCAD 草图里的“固定”（Block 约束）只是把几何钉死，不是这个意思。问渠的做法：

- 块定义：文档里一个对象（WQSketchBlock），记着几何（直线、圆、圆弧、点），坐标相对块的插入点。
- 插入：在草图里放一个构造点当插入点，块里每个几何点到它的横向 / 纵向距离用约束定死
  （圆再定半径、圆弧再定圆心角）——拖插入点，整块一起平移，形状不变；插入时可以转一个角度。
- 改定义：在任意一处插入上改（例如改圆的半径约束），选上这一处的几何点“保存块”，
  定义更新，文档里所有草图的所有插入处重新放一遍（位置、角度不变）。
插入记录存在草图的 WQBlocks 属性里（JSON）。
"""

import json
import math

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector


# ---------------------------------------------------------------- 几何 ↔ 记录
def _rot(x, y, ang):
    c, s = math.cos(ang), math.sin(ang)
    return x * c - y * s, x * s + y * c


def items_from_geometry(geos, base):
    """草图几何 → 块记录（相对 base 的坐标）。"""
    import Part

    out = []
    bx, by = base.x, base.y
    for g, constr in geos:
        if isinstance(g, Part.LineSegment):
            a, b = g.StartPoint, g.EndPoint
            out.append({"t": "line", "p": [a.x - bx, a.y - by, b.x - bx, b.y - by], "c": constr})
        elif isinstance(g, Part.ArcOfCircle):
            c = g.Location
            out.append({"t": "arc", "p": [c.x - bx, c.y - by, g.Radius, g.FirstParameter, g.LastParameter], "c": constr})
        elif isinstance(g, Part.Circle):
            c = g.Location
            out.append({"t": "circle", "p": [c.x - bx, c.y - by, g.Radius], "c": constr})
        elif isinstance(g, Part.Point):
            out.append({"t": "point", "p": [g.X - bx, g.Y - by], "c": constr})
        else:
            raise ValueError(tr("块里只能放直线、圆、圆弧、点", "blocks can hold lines, circles, arcs and points only"))
    return out


class SketchBlock:
    TYPE = "WQSketchBlock"

    def __init__(self, obj):
        obj.addProperty("App::PropertyString", "Data", "Block", tr("块里的几何（JSON）", "Block geometry (JSON)"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.setEditorMode("Data", 1)
        obj.Proxy = self

    def execute(self, obj):
        pass

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def items_of(block):
    return json.loads(block.Data or "[]")


def blocks(doc):
    return [o for o in doc.Objects if getattr(o, "WQType", "") == SketchBlock.TYPE]


def new_block(doc, items, name=None):
    o = doc.addObject("App::FeaturePython", "SketchBlock")
    SketchBlock(o)
    o.Data = json.dumps(items)
    o.Label = name or tr("块", "Block")
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
    return o


# ---------------------------------------------------------------- 草图里的插入记录
def _records(sk):
    if "WQBlocks" not in sk.PropertiesList:
        return []
    return json.loads(sk.WQBlocks or "[]")


def _save_records(sk, recs):
    if "WQBlocks" not in sk.PropertiesList:
        sk.addProperty("App::PropertyString", "WQBlocks", "WenQuest", tr("草图块的插入记录", "Block instances"))
        sk.setEditorMode("WQBlocks", 2)
    sk.WQBlocks = json.dumps(recs)


def instances(sk, block=None):
    return [r for r in _records(sk) if block is None or r["block"] == block.Name]


def _dxdy(sk, a, g, pos, x, y):
    import Sketcher

    sk.addConstraint(Sketcher.Constraint("DistanceX", a, 1, g, pos, float(x)))
    sk.addConstraint(Sketcher.Constraint("DistanceY", a, 1, g, pos, float(y)))


def _place(sk, items, at, ang):
    """把块记录放进草图：插入点在 at、转 ang（弧度）。返回 (插入点几何号, [几何号…])。"""
    import Part
    import Sketcher

    a = sk.addGeometry(Part.Point(V(at.x, at.y, 0)), True)
    ids = []
    for it in items:
        p, constr = it["p"], bool(it.get("c"))
        if it["t"] == "line":
            x1, y1 = _rot(p[0], p[1], ang)
            x2, y2 = _rot(p[2], p[3], ang)
            g = sk.addGeometry(Part.LineSegment(V(at.x + x1, at.y + y1, 0), V(at.x + x2, at.y + y2, 0)), constr)
            _dxdy(sk, a, g, 1, x1, y1)
            _dxdy(sk, a, g, 2, x2, y2)
        elif it["t"] == "circle":
            cx, cy = _rot(p[0], p[1], ang)
            g = sk.addGeometry(Part.Circle(V(at.x + cx, at.y + cy, 0), V(0, 0, 1), p[2]), constr)
            _dxdy(sk, a, g, 3, cx, cy)
            sk.addConstraint(Sketcher.Constraint("Radius", g, float(p[2])))
        elif it["t"] == "arc":
            cx, cy = _rot(p[0], p[1], ang)
            r, t0, t1 = p[2], p[3] + ang, p[4] + ang
            g = sk.addGeometry(Part.ArcOfCircle(Part.Circle(V(at.x + cx, at.y + cy, 0), V(0, 0, 1), r), t0, t1), constr)
            _dxdy(sk, a, g, 3, cx, cy)
            _dxdy(sk, a, g, 1, cx + r * math.cos(t0), cy + r * math.sin(t0))
            sk.addConstraint(Sketcher.Constraint("Angle", g, float(t1 - t0)))
        elif it["t"] == "point":
            x, y = _rot(p[0], p[1], ang)
            g = sk.addGeometry(Part.Point(V(at.x + x, at.y + y, 0)), constr)
            _dxdy(sk, a, g, 1, x, y)
        ids.append(g)
    return a, ids


def insert(sk, block, x, y, angle_deg=0.0):
    """在草图 sk 里插入块：插入点 (x, y)，转 angle_deg 度。返回插入记录。"""
    a, ids = _place(sk, items_of(block), V(x, y, 0), math.radians(angle_deg))
    rec = {"block": block.Name, "anchor": a, "geos": ids, "angle": float(angle_deg)}
    recs = _records(sk) + [rec]
    _save_records(sk, recs)
    sk.Document.recompute()
    return rec


def anchor_point(sk, rec):
    return sk.getPoint(rec["anchor"], 1)


def _renumber(recs, deleted):
    dl = sorted(deleted)

    def shift(i):
        return i - sum(1 for d in dl if d < i)

    for r in recs:
        r["anchor"] = shift(r["anchor"])
        r["geos"] = [shift(g) for g in r["geos"]]
    return recs


def refresh(sk, block):
    """块定义改了：把这个草图里这个块的每一处插入删掉重放（插入点位置、角度不变）。"""
    recs = _records(sk)
    mine = [r for r in recs if r["block"] == block.Name]
    if not mine:
        return 0
    spots = [(anchor_point(sk, r), r["angle"]) for r in mine]
    dead = sorted({g for r in mine for g in [r["anchor"]] + r["geos"]}, reverse=True)
    sk.delGeometries(dead)
    rest = _renumber([r for r in recs if r["block"] != block.Name], dead)
    items = items_of(block)
    for at, ang in spots:
        a, ids = _place(sk, items, at, math.radians(ang))
        rest.append({"block": block.Name, "anchor": a, "geos": ids, "angle": ang})
    _save_records(sk, rest)
    return len(spots)


def refresh_all(block):
    doc = block.Document
    n = 0
    for sk in [o for o in doc.Objects if o.TypeId == "Sketcher::SketchObject"]:
        n += refresh(sk, block)
    doc.recompute()
    return n


def make_block(sk, geo_ids, base=None, name=None):
    """把草图 sk 里的几何 geo_ids 做成块：原来的几何换成一处插入（插入点 = base，缺省取包围盒中心）。"""
    geos = [(sk.Geometry[i], sk.getConstruction(i)) for i in geo_ids]
    if base is None:
        import Part

        bb = Part.makeCompound([g.toShape() for g, _c in geos]).BoundBox
        base = V(bb.Center.x, bb.Center.y, 0)
    blk = new_block(sk.Document, items_from_geometry(geos, base), name)
    recs = _renumber(_records(sk), list(geo_ids))
    sk.delGeometries(sorted(geo_ids, reverse=True))
    _save_records(sk, recs)
    insert(sk, blk, base.x, base.y, 0.0)
    return blk


def save_from_instance(sk, rec):
    """用草图里这一处插入现在的样子（转回 0°、相对插入点）更新块定义，再刷新所有插入处。"""
    blk = sk.Document.getObject(rec["block"])
    at = anchor_point(sk, rec)
    ang = -math.radians(rec["angle"])
    geos = [(sk.Geometry[i], sk.getConstruction(i)) for i in rec["geos"]]
    items = items_from_geometry(geos, at)
    for it in items:  # 转回块自己的方向
        p = it["p"]
        if it["t"] == "line":
            p[0], p[1] = _rot(p[0], p[1], ang)
            p[2], p[3] = _rot(p[2], p[3], ang)
        elif it["t"] in ("circle", "point"):
            p[0], p[1] = _rot(p[0], p[1], ang)
        elif it["t"] == "arc":
            p[0], p[1] = _rot(p[0], p[1], ang)
            p[3], p[4] = p[3] + ang, p[4] + ang
    blk.Data = json.dumps(items)
    refresh_all(blk)
    return blk


# ---------------------------------------------------------------- 命令
def _editing_sketch():
    import FreeCADGui as Gui

    d = Gui.ActiveDocument
    o = d.getInEdit() if d else None
    o = o.Object if o is not None and hasattr(o, "Object") else o
    return o if o is not None and o.TypeId == "Sketcher::SketchObject" else None


def _selected_geos(sk):
    import FreeCADGui as Gui

    ids = set()
    for s in Gui.Selection.getSelectionEx("", 0):
        for sub in s.SubElementNames or []:
            # 真鼠标在编辑中的草图里点出来的未解析名是 "Sketch.;g1.edge1"（小写），addSelection 给的是 "Edge1"：都认
            leaf = sub.split(".")[-1]
            leaf = leaf[:1].upper() + leaf[1:]
            if leaf.startswith("Edge"):
                ids.add(int(leaf[4:]) - 1)
            elif leaf.startswith("Vertex"):
                try:
                    g, _pos = sk.getGeoVertexIndex(int(leaf[6:]) - 1)
                    if g >= 0:
                        ids.add(g)
                except Exception:
                    pass
    return sorted(ids)


def _sketch_and_geos():
    sk = _editing_sketch()
    if sk is None:
        return None, []
    return sk, _selected_geos(sk)


class MakeBlockCommand:
    def GetResources(self):
        return {"MenuText": tr("制作块", "Make Block"),
                "ToolTip": tr("编辑草图时选几何：存成块（整块一起移动，改块所有插入处一起变）",
                              "Select sketch geometry: save it as a block")}

    def IsActive(self):
        sk, ids = _sketch_and_geos()
        return bool(sk is not None and ids)

    def Activated(self):
        sk, ids = _sketch_and_geos()
        return make_block(sk, ids)


def _pick_block(doc):
    bs = blocks(doc)
    if not bs:
        return None
    if len(bs) == 1:
        return bs[0]
    from . import pdfeature

    vals = pdfeature.ASK["numbers"](tr("插入哪个块", "Which block"),
                                    [("1–{}：{}".format(len(bs), "、".join(b.Label for b in bs)), 1.0, "", 1, len(bs))])
    return bs[int(round(vals[0])) - 1] if vals else None


class InsertBlockCommand:
    def GetResources(self):
        return {"MenuText": tr("插入块", "Insert Block"),
                "ToolTip": tr("编辑草图时：把块插到 (x, y)，可转一个角度", "Insert a block at (x, y) with a rotation")}

    def IsActive(self):
        sk = _editing_sketch()
        return bool(sk is not None and blocks(sk.Document))

    def Activated(self):
        from . import pdfeature

        sk = _editing_sketch()
        blk = _pick_block(sk.Document)
        if blk is None:
            return None
        vals = pdfeature.ASK["numbers"](tr("插入块", "Insert Block"),
                                        [("x", 0.0, "mm", -1e6, 1e6), ("y", 0.0, "mm", -1e6, 1e6),
                                         (tr("转角", "Angle"), 0.0, "°", -360, 360)])
        if vals is None:
            return None
        return insert(sk, blk, vals[0], vals[1], vals[2])


class SaveBlockCommand:
    def GetResources(self):
        return {"MenuText": tr("保存块", "Save Block"),
                "ToolTip": tr("在一处插入上改好后，选上它的几何：更新块定义，所有插入处跟着变",
                              "After editing one instance, select its geometry: update the block and every instance")}

    def _rec(self):
        sk, ids = _sketch_and_geos()
        if sk is None or not ids:
            return None, None
        for r in _records(sk):
            if set(ids) & set(r["geos"] + [r["anchor"]]):
                return sk, r
        return sk, None

    def IsActive(self):
        _sk, r = self._rec()
        return r is not None

    def Activated(self):
        sk, r = self._rec()
        return save_from_instance(sk, r)
