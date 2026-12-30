# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 WenQuest
"""平板型式、折弯表、平板型式进工程图、导出 DXF（细则-对标SW-5 第 3 步，对标表 7.2、7.3）。

展开用钣金插件的新展开器（SheetMetalNewUnfolder.unfold），这里只把结果放成“平放”：
选的面朝上、贴着 XY 平面（上表面 z = 0，板向 −Z），这样平板型式视图、DXF 的坐标就是展开图本身的坐标；
每道折弯记下折弯线（在上表面上）、方向（向上 / 向下，相对选的面）、角度和内半径。
"""

import math

import FreeCAD

from . import bendcalc

V = FreeCAD.Vector
TABLE_HEADER = ["材料", "厚度 mm", "内半径 mm", "K 因子", "折弯扣除 mm（90°）", "折弯余量 mm（90°）"]
BEND_STYLE = 4  # TechDraw 线型：ISO 128 的 04 细点画线
THIN = 0.25


def tr(cn, en):
    from .commands import tr as _tr

    return _tr(cn, en)


# ---------------------------------------------------------------- 展开
def unfold(base, face_name, k):
    """展开 base 的 face_name 所在的板。返回 (实体, 板厚, [折弯])，折弯是 dict：line（两端点）、up、angle（度）、radius。"""
    import Part
    import SheetMetalNewUnfolder as NU

    from . import compat

    compat.install()
    bac = NU.BendAllowanceCalculator.from_single_value(k, "ansi")
    shp = base.Shape.transformed(base.Placement.toMatrix().inverse())
    root = shp.findSubShape(shp.getElement(face_name))[1] - 1
    lines, infos = NU.unfold(shp, root, bac)
    move = NU.SketchExtraction.move_to_origin(Part.makeCompound(lines), shp.Faces[root])
    thick = NU.EstimateThickness.using_best_method(shp, root)
    lines = [e.transformed(move) for e in lines]
    wires = NU.Edge2DCleanup.clean_and_structure_geometry(lines)
    flat = Part.makeFace(wires, "Part::FaceMakerBullseye")
    solid = flat.extrude(V(0, 0, -thick)).removeSplitter()  # 折弯区和直板在同一平面上：合成一个面，轮廓不断开
    bends = []
    for bi in infos:
        e = bi.line.transformed(move)
        p, q = e.Vertexes[0].Point, e.Vertexes[-1].Point
        # 插件记的角度：(180 − 弯过的角) × (向上 +1 / 向下 −1)
        bends.append({"line": (V(p.x, p.y, 0), V(q.x, q.y, 0)), "up": bi.angle > 0,
                      "angle": 180.0 - abs(bi.angle), "radius": float(bi.radius)})
    return solid, thick, bends


def note(b):
    """折弯注释：向上 90° R2。"""
    up = tr("向上", "UP") if b["up"] else tr("向下", "DOWN")
    return "{} {:g}° R{:g}".format(up, round(b["angle"], 2), round(b["radius"], 3))


class FlatPattern:
    TYPE = "WQFlatPattern"

    def __init__(self, obj, base, face):
        obj.addProperty("App::PropertyLinkSub", "baseObject", "FlatPattern", "钣金零件和基准面（平板型式里朝上的面）")
        obj.baseObject = (base, [face])
        obj.addProperty("App::PropertyEnumeration", "BendRule", "FlatPattern", "折弯计算按什么填：K 因子 / 折弯扣除 / 折弯余量")
        obj.BendRule = list(bendcalc.RULES)
        obj.addProperty("App::PropertyFloat", "KFactor", "FlatPattern", "K 因子（ANSI）").KFactor = 0.5
        obj.addProperty("App::PropertyLength", "BendDeduction", "FlatPattern", "折弯扣除（90° 折弯）")
        obj.addProperty("App::PropertyLength", "BendAllowance", "FlatPattern", "折弯余量（90° 折弯）")
        obj.addProperty("App::PropertyLength", "Radius", "FlatPattern", "内半径：折弯扣除 / 余量换 K 用；不填（0）就用零件上量出来的")
        obj.addProperty("App::PropertyFloat", "UsedKFactor", "Result", "实际用的 K 因子")
        obj.addProperty("App::PropertyLength", "Thickness", "Result", "板厚")
        obj.addProperty("App::PropertyStringList", "BendNotes", "Result", "折弯注释")
        obj.addProperty("App::PropertyVectorList", "BendLines", "Result", "折弯线（每两个点一条，在上表面 z = 0）")
        for p in ("UsedKFactor", "Thickness", "BendNotes", "BendLines"):
            obj.setEditorMode(p, 1)
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self

    def execute(self, obj):
        base, subs = obj.baseObject
        if obj.BendRule == "K":
            k = bendcalc.k_factor("K", obj.KFactor, 1.0, 1.0)
        else:
            # 板厚、内半径先展开一次量出来（K 不影响它们）；Radius 填了就用填的
            _s, T, b0 = unfold(base, subs[0], 0.5)
            R = obj.Radius.Value or (b0[0]["radius"] if b0 else 0.0)
            val = obj.BendDeduction.Value if obj.BendRule == "BD" else obj.BendAllowance.Value
            k = bendcalc.k_factor(obj.BendRule, val, R, T)
        solid, T, bends = unfold(base, subs[0], k)
        obj.UsedKFactor = k
        obj.Thickness = T
        obj.BendNotes = [note(b) for b in bends]
        obj.BendLines = [p for b in bends for p in b["line"]]
        self.bends = bends
        obj.Shape = solid

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def bends_of(flat):
    """从属性读回折弯（不重算）：[(p, q, 注释)]。"""
    pts = list(flat.BendLines)
    return [(pts[2 * i], pts[2 * i + 1], n) for i, n in enumerate(flat.BendNotes)]


def flat_pattern(base, face, rule="K", value=0.5, radius=None, table=None):
    doc = base.Document
    obj = doc.addObject("Part::FeaturePython", "FlatPattern")
    FlatPattern(obj, base, face)
    obj.BendRule = rule
    if rule == "K":
        obj.KFactor = value
    elif rule == "BD":
        obj.BendDeduction = value
    else:
        obj.BendAllowance = value
    if radius is not None:
        obj.Radius = radius
    obj.Label = tr("平板型式", "Flat Pattern")
    if table is not None:
        bind_table(table, [obj])
    if FreeCAD.GuiUp:
        obj.ViewObject.Proxy = 0
    doc.recompute()
    return obj


# ---------------------------------------------------------------- 折弯表
class BendTable:
    """折弯表：电子表格里一行一种“材料 + 厚度”，给内半径和 K 因子（或 90° 的折弯扣除 / 余量）。
    这个对象按选的行（Material）算出 Thickness、Radius、KFactor，零件和平板型式用表达式连到它。"""

    TYPE = "WQBendTable"

    def __init__(self, obj, sheet):
        obj.addProperty("App::PropertyLink", "Table", "BendTable", "折弯表（电子表格）").Table = sheet
        obj.addProperty("App::PropertyEnumeration", "Material", "BendTable", "用哪一行（材料 + 厚度）")
        obj.addProperty("App::PropertyLength", "Thickness", "Result", "板厚")
        obj.addProperty("App::PropertyLength", "Radius", "Result", "内半径")
        obj.addProperty("App::PropertyFloat", "KFactor", "Result", "K 因子（ANSI）")
        for p in ("Thickness", "Radius", "KFactor"):
            obj.setEditorMode(p, 1)
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 1)
        obj.Proxy = self
        self.refresh(obj)

    @staticmethod
    def rows(sheet):
        """读表：[(显示名, 厚度, 内半径, 填法, 值)]；没填全的行跳过。"""
        out = []
        r = 2
        while True:
            name = _cell(sheet, "A", r)
            if name in (None, ""):
                break
            T, R = _num(sheet, "B", r), _num(sheet, "C", r)
            rule = None
            for col, ru in (("D", "K"), ("E", "BD"), ("F", "BA")):
                v = _num(sheet, col, r)
                if v is not None:
                    rule = (ru, v)
                    break
            if T is not None and R is not None and rule:
                out.append(("{} {:g} mm".format(name, T), T, R, rule[0], rule[1]))
            r += 1
        return out

    def refresh(self, obj):
        names = [x[0] for x in self.rows(obj.Table)]
        keep = obj.Material if obj.Material in names else None
        obj.Material = names or [""]
        if keep:
            obj.Material = keep

    def execute(self, obj):
        self.refresh(obj)
        row = [x for x in self.rows(obj.Table) if x[0] == obj.Material]
        if not row:
            raise ValueError(tr("折弯表里没有能用的行（要填材料、厚度、内半径，和 K 因子 / 折弯扣除 / 折弯余量其中一项）",
                                "Bend table has no complete row"))
        _n, T, R, rule, val = row[0]
        obj.Thickness, obj.Radius = T, R
        obj.KFactor = bendcalc.k_factor(rule, val, R, T)

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _cell(sheet, col, row):
    try:
        return sheet.get("{}{}".format(col, row))
    except Exception:  # 空格子
        return None


def _num(sheet, col, row):
    v = _cell(sheet, col, row)
    if v in (None, ""):
        return None
    if hasattr(v, "Value"):
        return float(v.Value)
    return float(v)


def new_table(doc, rows=()):
    """新建折弯表：表头 + rows（[(材料, 厚度, 内半径, K, BD, BA)]，不填的给 None）。不带缺省数据（不编数值）。"""
    sheet = doc.addObject("Spreadsheet::Sheet", "BendTableSheet")
    sheet.Label = tr("折弯表数据", "Bend Table Data")
    for i, h in enumerate(TABLE_HEADER):
        sheet.set("{}1".format("ABCDEF"[i]), h)
    for r, row in enumerate(rows, 2):
        for i, v in enumerate(row):
            if v is not None:
                sheet.set("{}{}".format("ABCDEF"[i], r), str(v))
    doc.recompute()
    obj = doc.addObject("App::FeaturePython", "BendTable")
    BendTable(obj, sheet)
    obj.Label = tr("折弯表", "Bend Table")
    doc.recompute()
    return obj


def bind_table(table, objs):
    """把零件（板厚、内半径）和平板型式（K 因子）用表达式连到折弯表。返回连上的“对象.属性”。"""
    done = []
    for o in objs:
        pl = o.PropertiesList
        if getattr(o, "WQType", "") == FlatPattern.TYPE:
            o.BendRule = "K"
            o.setExpression("KFactor", "{}.KFactor".format(table.Name))
            o.setExpression("Radius", "{}.Radius".format(table.Name))
            done += [o.Name + ".KFactor", o.Name + ".Radius"]
            continue
        for p, src in (("Thickness", "Thickness"), ("thickness", "Thickness"), ("Radius", "Radius"), ("radius", "Radius")):
            if p in pl:
                o.setExpression(p, "{}.{}".format(table.Name, src))
                done.append(o.Name + "." + p)
    return done


# ---------------------------------------------------------------- 工程图
def flat_view(page, flat, x=None, y=None, scale=None):
    """图纸上放平板型式视图：俯视，折弯线细点画线，每道折弯旁写注释（向上 90° R2）。返回 (视图, [注释])。"""
    import time

    doc = page.Document
    v = doc.addObject("TechDraw::DrawViewPart", "FlatPatternView")
    page.addView(v)
    v.Source = [flat]
    v.Direction, v.XDirection = V(0, 0, 1), V(1, 0, 0)
    v.Label = tr("平板型式", "Flat Pattern")
    if scale is not None:
        v.ScaleType = "Custom"
        v.Scale = scale
    if x is not None:
        v.X, v.Y = x, y
    doc.recompute()
    end = time.time() + 20
    while not v.getVisibleEdges() and time.time() < end:  # 消隐在后台线程里算
        _pump()
    notes = []
    s = float(v.Scale)
    for p, q, text in bends_of(flat):
        ce = v.getCosmeticEdge(v.makeCosmeticLine3D(p, q, BEND_STYLE, THIN))
        # 装饰线存的是视图坐标（以视图中心为原点、未乘比例、Y 向上），图纸位置 = 视图位置 + 坐标 × 比例
        mp = (ce.Start + ce.End) * 0.5
        d = ce.End - ce.Start
        ang = math.degrees(math.atan2(d.y, d.x))
        if ang > 90:
            ang -= 180
        elif ang <= -90:
            ang += 180
        a = doc.addObject("TechDraw::DrawViewAnnotation", "BendNote")
        page.addView(a)
        a.Text = [text]
        a.TextSize = 3.5
        off = 2.5 + float(a.TextSize)  # 文字放在线旁边，不压线
        n = V(-math.sin(math.radians(ang)), math.cos(math.radians(ang)), 0)
        a.X = float(v.X) + mp.x * s + n.x * off
        a.Y = float(v.Y) + mp.y * s + n.y * off
        a.Rotation = ang
        a.Label = text
        notes.append(a)
    doc.recompute()
    return v, notes


def _pump():
    try:
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        QtWidgets.QApplication.processEvents()
    except Exception:
        pass


# ---------------------------------------------------------------- DXF
def _dxf_edge(e, layer):
    """一条边写成 DXF R12 实体（直线、圆、圆弧；别的曲线折成小段直线）。"""
    c = e.Curve.__class__.__name__
    out = []
    if c == "Line":
        p, q = e.Vertexes[0].Point, e.Vertexes[-1].Point
        out.append(("LINE", layer, [(10, p.x), (20, p.y), (30, 0.0), (11, q.x), (21, q.y), (31, 0.0)]))
    elif c == "Circle" and e.isClosed():
        cc = e.Curve.Location
        out.append(("CIRCLE", layer, [(10, cc.x), (20, cc.y), (30, 0.0), (40, e.Curve.Radius)]))
    elif c == "Circle":
        cc = e.Curve.Location
        a0 = math.degrees(math.atan2(e.Vertexes[0].Point.y - cc.y, e.Vertexes[0].Point.x - cc.x))
        a1 = math.degrees(math.atan2(e.Vertexes[-1].Point.y - cc.y, e.Vertexes[-1].Point.x - cc.x))
        if e.Curve.Axis.z < 0:  # DXF 圆弧逆时针
            a0, a1 = a1, a0
        out.append(("ARC", layer, [(10, cc.x), (20, cc.y), (30, 0.0), (40, e.Curve.Radius), (50, a0), (51, a1)]))
    else:
        pts = e.discretize(Deflection=0.01)
        for p, q in zip(pts, pts[1:]):
            out.append(("LINE", layer, [(10, p.x), (20, p.y), (30, 0.0), (11, q.x), (21, q.y), (31, 0.0)]))
    return out


def dxf_entities(flat):
    """平板型式的 DXF 内容：上表面的轮廓（OUTLINE 层）+ 折弯线（BEND 层）。"""
    import Part

    top = [f for f in flat.Shape.Faces if f.Surface.__class__.__name__ == "Plane"
           and abs(f.BoundBox.ZMax) < 1e-6 and f.BoundBox.ZLength < 1e-9]
    ents = []
    for f in top:
        for e in f.Edges:
            ents += _dxf_edge(e, "OUTLINE")
    for p, q, _n in bends_of(flat):
        ents += _dxf_edge(Part.makeLine(p, q), "BEND")
    return ents


def export_dxf(flat, path):
    """平板型式导出 DXF（R12 文本格式，CAM、激光切割软件都认）。返回写了几个实体。"""
    ents = dxf_entities(flat)
    lines = ["0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70", "2"]
    for name, color in (("OUTLINE", 7), ("BEND", 1)):
        lines += ["0", "LAYER", "2", name, "70", "0", "62", str(color), "6", "CONTINUOUS"]
    lines += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for kind, layer, codes in ents:
        lines += ["0", kind, "8", layer]
        for c, val in codes:
            lines += [str(c), "{:.6f}".format(val)]
    lines += ["0", "ENDSEC", "0", "EOF"]
    with open(path, "w", encoding="ascii") as f:
        f.write("\n".join(lines) + "\n")
    return len(ents)
