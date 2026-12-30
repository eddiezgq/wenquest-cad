"""电气：线束布线（细则-对标SW-11；对标 SolidWorks Routing 的电气布线）。

计算在 harness.py（纯 Python）；这里接 FreeCAD：连接点、线束路径、线束对象（按接线表布线、每段直径、
显示成管子）、布线检查、展平图、导出表格，以及命令区“电气”页的命令。

坐标：连接点存在零件“自己的”坐标里（不含零件的 Placement），装配里按实例的变换算到世界坐标；
所以同一个接插件零件放几次，每个实例的连接点各自跟着走。
"""

import json
import math

import FreeCAD

from . import harness as H
from .i18n import tr
from .fcapi import global_placement, is_geo

CP_PROP = "WQConnPoints"  # 零件上：连接点（JSON 一行一个：pin、pos、dir，零件自身坐标）
CN_PROP = "WQConnectorName"
HARNESS_COLOR = (0.15, 0.15, 0.15)  # 线束管子；检查时不合格的段标红  # 零件上：接插件名（空 = 用实例的名字）

# 测试把这些换掉（不弹真对话框）
ASK = {}


def _W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


def _main():
    import FreeCADGui as Gui

    return Gui.getMainWindow()


def _ask_text(title, label, text=""):
    v, ok = _W().QInputDialog.getText(_main(), title, label, text=text)
    return v if ok else None


def _ask_number(title, label, value, unit):
    v, ok = _W().QInputDialog.getDouble(_main(), title, "{} ({})".format(label, unit), value, 0, 1e6, 3)
    return v if ok else None


def _ask_open(title, filt):
    f, _x = _W().QFileDialog.getOpenFileName(_main(), title, "", filt)
    return f or None


def _ask_folder(title):
    return _W().QFileDialog.getExistingDirectory(_main(), title) or None


def _warn(text):
    _W().QMessageBox.warning(_main(), tr("电气", "Electrical"), text)


def _info(text):
    _W().QMessageBox.information(_main(), tr("电气", "Electrical"), text)


ASK.update(text=_ask_text, number=_ask_number, open=_ask_open, folder=_ask_folder, warn=_warn, info=_info)


# ---------------------------------------------------------------- 连接点

def _vec(v):
    return FreeCAD.Vector(*v)


def point_from_sub(obj, sub):
    """选中的面或圆边 → (位置, 方向)，都在文档坐标里。面：面的形心、形心处法向（朝外）；圆边：圆心、圆的轴向
    （取和相邻面法向同向的那一头，让方向朝外）。"""
    shp = obj.Shape.getElement(sub)
    if sub.startswith("Face"):
        c = shp.CenterOfMass
        u, v = shp.Surface.parameter(c)
        n = shp.normalAt(u, v)
        return c, n
    if sub.startswith("Edge") and hasattr(shp.Curve, "Axis"):
        c = shp.Curve.Location
        n = FreeCAD.Vector(shp.Curve.Axis)
        # 朝外：看连着这条边的面，形心在哪一侧
        faces = obj.Shape.ancestorsOfType(shp, __import__("Part").Face)
        if faces:
            if (faces[0].CenterOfMass - c).dot(n) > 0:
                n = -n
        return c, n
    raise ValueError(tr("连接点要选一个面或一条圆边", "Pick a face or a circular edge"))


def add_connection_point(obj, sub, pin, connector=None):
    """给零件加一个连接点（针号 pin）。存在零件自己的坐标里。返回这个连接点（局部坐标）。"""
    pos, d = point_from_sub(obj, sub)
    inv = obj.Placement.inverse()
    lp = inv.multVec(pos)
    ld = inv.Rotation.multVec(d)
    if CP_PROP not in obj.PropertiesList:
        obj.addProperty("App::PropertyStringList", CP_PROP, "WenQuest", "问渠电气：连接点（针号、位置、出线方向）")
    if CN_PROP not in obj.PropertiesList:
        obj.addProperty("App::PropertyString", CN_PROP, "WenQuest", "问渠电气：接插件名（空 = 用零件 / 实例名）")
    if connector:
        setattr(obj, CN_PROP, connector)
    pts = [p for p in local_points(obj) if p["pin"] != str(pin)]
    pts.append({"pin": str(pin), "pos": [lp.x, lp.y, lp.z], "dir": [ld.x, ld.y, ld.z], "sub": sub})
    setattr(obj, CP_PROP, [json.dumps(p, ensure_ascii=False) for p in pts])
    return pts[-1]


def local_points(obj):
    out = []
    for s in getattr(obj, CP_PROP, []) or []:
        try:
            out.append(json.loads(s))
        except ValueError:
            pass
    return out


def connector_name(obj, instance_label=None):
    return (getattr(obj, CN_PROP, "") or "").strip() or instance_label or obj.Label


def all_points(doc):
    """文档里所有连接点（世界坐标）：{(接插件名, 针号): (位置元组, 方向元组)}。
    有装配：按装配里每个实例；同一个零件放了几次，接插件名用实例名区分。没有装配：文档里带连接点的零件。"""
    import Part

    from . import interference

    out = {}
    asm = interference.assembly_of(doc)
    if asm is not None:
        g = global_placement(asm).toMatrix()
        for it in interference.items_of(asm):
            target = it.obj.getLinkedObject(True) if hasattr(it.obj, "getLinkedObject") else it.obj
            pts = local_points(target)
            if not pts:
                continue
            try:
                m = Part.getShape(asm, it.sub, needSubElement=False, transform=True, retType=1)[1]
            except Exception:
                continue
            M = g.multiply(m)
            name = connector_name(target, it.label if it.obj is not target else None)
            for p in pts:
                pos = M.multVec(_vec(p["pos"]))
                d = M.submatrix(3).multVec(_vec(p["dir"]))
                out[(name, p["pin"])] = (tuple(pos), tuple(d))
        return out
    for o in doc.Objects:
        pts = local_points(o)
        if not pts:
            continue
        pl = global_placement(o) if is_geo(o) else o.Placement
        for p in pts:
            out[(connector_name(o), p["pin"])] = (tuple(pl.multVec(_vec(p["pos"]))),
                                                  tuple(pl.Rotation.multVec(_vec(p["dir"]))))
    return out


# ---------------------------------------------------------------- 线束路径

def chain_wire(pts, radii):
    """折线 + 圆角 → Part.Wire（直线段 + 圆弧）。"""
    import Part

    P = [_vec(p) for p in pts]
    n = len(P)
    edges = []
    cur = P[0]
    for i in range(1, n - 1):
        R = radii[i] if i < len(radii) else 0.0
        t, th, _arc = H.fillet_info(pts[i - 1], pts[i], pts[i + 1], R)
        if t <= 0:
            if (P[i] - cur).Length > 1e-9:
                edges.append(Part.LineSegment(cur, P[i]).toShape())
            cur = P[i]
            continue
        u = (P[i - 1] - P[i]).normalize()
        w = (P[i + 1] - P[i]).normalize()
        T1, T2 = P[i] + u * t, P[i] + w * t
        bis = (u + w).normalize()
        inner = math.pi - th
        center = P[i] + bis * (R / math.sin(inner / 2))
        mid = center - bis * R
        if (T1 - cur).Length > 1e-9:
            edges.append(Part.LineSegment(cur, T1).toShape())
        edges.append(Part.Arc(T1, mid, T2).toShape())
        cur = T2
    if (P[-1] - cur).Length > 1e-9:
        edges.append(Part.LineSegment(cur, P[-1]).toShape())
    return Part.Wire(edges)


class Route:
    """线束路径：三维折线（Points），每个点的圆角半径（Radii，两端不用）。"""

    def __init__(self, obj):
        obj.addProperty("App::PropertyVectorList", "Points", "Route", "折线的点（mm）")
        obj.addProperty("App::PropertyFloatList", "Radii", "Route", "每个点的圆角半径（mm，两端不用）")
        obj.addProperty("App::PropertyLength", "Length", "Route", "路径总长（含圆弧）")
        obj.setEditorMode("Length", 1)
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "")
        obj.WQType = "WQHarnessRoute"
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        pts = [tuple(p) for p in obj.Points]
        if len(pts) < 2:
            return
        radii = list(obj.Radii) + [0.0] * max(0, len(pts) - len(obj.Radii))
        obj.Shape = chain_wire(pts, radii)
        obj.Length = H.Network([H.Polyline(pts, radii[:len(pts)])]).total_length()

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make_route(doc, points, radii=None, label=None):
    o = doc.addObject("Part::FeaturePython", "HarnessRoute")
    Route(o)
    o.Label = label or tr("线束路径", "Harness route")
    o.Points = [_vec(p) for p in points]
    o.Radii = list(radii) if radii is not None else [0.0] * len(points)
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
        o.ViewObject.LineColor = (0.85, 0.45, 0.0)
        o.ViewObject.LineWidth = 3.0
    doc.recompute()
    return o


def routes_of(doc):
    return [o for o in doc.Objects if getattr(o, "WQType", "") == "WQHarnessRoute"]


def network_of(routes):
    pls = []
    for r in routes:
        pts = [tuple(p) for p in r.Points]
        radii = list(r.Radii) + [0.0] * max(0, len(pts) - len(r.Radii))
        pls.append(H.Polyline(pts, radii[:len(pts)], r.Label))
    return H.Network(pls)


# ---------------------------------------------------------------- 线束

class Harness:
    """线束：用哪些路径、接线表、导线库、余量；重算时布线、算每段直径，形体是每段一根管子。"""

    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkList", "Routes", "Harness", "用哪些线束路径")
        obj.addProperty("App::PropertyString", "WireList", "Harness", "接线表 CSV：wire, from, to, type")
        obj.addProperty("App::PropertyString", "Library", "Harness", "导线库 CSV：type, area_mm2, od_mm, color, min_bend_factor, note")
        obj.addProperty("App::PropertyFloat", "ExtraMM", "Harness", "每根线加的余量（mm）")
        obj.addProperty("App::PropertyFloat", "ExtraPct", "Harness", "每根线再按长度加的余量（%）")
        obj.addProperty("App::PropertyString", "Result", "Harness", "布线结果（JSON）")
        obj.addProperty("App::PropertyString", "Status", "Harness", "")
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "")
        for p in ("Result", "Status"):
            obj.setEditorMode(p, 1)
        obj.WQType = "WQHarness"
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        import Part

        res = compute(obj)
        obj.Result = json.dumps(res, ensure_ascii=False)
        obj.Status = "；".join(e[1] for e in res["errors"]) or tr("布线完成：{} 根线", "Routed {} wires").format(
            len(res["wires"]))
        tubes = []
        net = network_of(obj.Routes)
        for k, e in enumerate(net.edges):
            if str(k) not in res["edges"]:
                continue
            D = res["diameters"].get(str(k))
            r = (D / 2) if D else 0.5
            try:
                w = chain_wire(e["pts"], _radii_of(net, e))
                tubes.append(_tube(w, r))
            except Exception:
                pass
        obj.Shape = Part.makeCompound(tubes) if tubes else Part.Shape()
        if FreeCAD.GuiUp and obj.ViewObject is not None:
            try:  # 重算后去掉上次检查标的红色（再查一次会重新标）
                obj.ViewObject.ShapeColor = HARNESS_COLOR
            except Exception:
                pass

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _radii_of(net, e):
    poly = [p for p in net.polys if p.name == e["poly"]]
    if not poly:
        return [0.0] * len(e["pts"])
    i0, i1 = e["span"]
    return poly[0].radii[i0:i1 + 1]


def _tube(wire, r):
    import Part

    e0 = wire.Edges[0]
    p0 = e0.valueAt(e0.FirstParameter)
    t0 = e0.tangentAt(e0.FirstParameter)
    circ = Part.Wire(Part.makeCircle(r, p0, t0))
    ps = Part.BRepOffsetAPI.MakePipeShell(wire)
    ps.setFrenetMode(True)
    ps.add(circ)
    ps.build()
    ps.makeSolid()
    return ps.shape()


def compute(h):
    """布线 + 每段直径 + 弯曲检查。返回能存成 JSON 的结果。"""
    doc = h.Document
    lib = H.load_library(h.Library or "")
    net = network_of(h.Routes)
    pts = all_points(doc)
    wl = H.load_wirelist(h.WireList or "")
    res = H.route(net, pts, wl, lib, {"mm": h.ExtraMM, "pct": h.ExtraPct})
    D = H.bundle(res["edges"], res["wires"], lib)
    bends = H.bend_check(net, res["edges"], res["wires"], lib, D)
    return {
        "wires": [{k: w[k] for k in ("wire", "from", "to", "type", "color", "length", "route_length", "lead", "path",
                                    "line")} for w in res["wires"]],
        "errors": res["errors"],
        "edges": {str(k): v for k, v in res["edges"].items()},
        "diameters": {str(k): v[0] for k, v in D.items()},
        "edge_lengths": {str(k): e["length"] for k, e in enumerate(net.edges)},
        "bends": [{"edge": k, "point": list(p), "R": R, "need": need, "result": r} for k, p, R, need, r in bends],
        "bom": H.bom(res["wires"], lib),
    }


def result(h):
    try:
        return json.loads(h.Result or "{}")
    except ValueError:
        return {}


def make_harness(doc, wirelist, library, routes=None, extra_mm=0.0, extra_pct=0.0, label=None):
    o = doc.addObject("Part::FeaturePython", "Harness")
    Harness(o)
    o.Label = label or tr("线束", "Harness")
    o.Routes = routes if routes is not None else routes_of(doc)
    o.WireList = wirelist
    o.Library = library
    o.ExtraMM = extra_mm
    o.ExtraPct = extra_pct
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
        o.ViewObject.ShapeColor = HARNESS_COLOR
    doc.recompute()
    return o


def harnesses_of(doc):
    return [o for o in doc.Objects if getattr(o, "WQType", "") == "WQHarness"]


# ---------------------------------------------------------------- 检查

def check(h):
    """布线检查：弯曲半径（结果里已有）+ 每段管子和装配里别的零件干涉。
    返回 {"bends": [...], "clash": [(边号, 零件名, 体积)]}；干涉的段在 3D 里标红。"""
    from . import interference

    doc = h.Document
    res = result(h)
    net = network_of(h.Routes)
    asm = interference.assembly_of(doc)
    items = interference.items_of(asm) if asm is not None else \
        [interference.Item(o, o.Label, o.Shape) for o in doc.Objects
         if o.isDerivedFrom("Part::Feature") and getattr(o, "WQType", "") not in ("WQHarness", "WQHarnessRoute")
         and o.Shape.Solids and o.Visibility]
    clash = []
    for k, e in enumerate(net.edges):
        if str(k) not in res.get("edges", {}):
            continue
        D = res["diameters"].get(str(k)) or 1.0
        try:
            tube = _tube(chain_wire(e["pts"], _radii_of(net, e)), D / 2)
        except Exception:
            continue
        for it in items:
            if not tube.BoundBox.intersect(it.shape.BoundBox):
                continue
            try:
                v = tube.common(it.shape).Volume
            except Exception:
                continue
            if v > 1e-3:
                clash.append((k, it.label, v))
    bad = {k for k, _l, _v in clash} | {b["edge"] for b in res.get("bends", []) if b["result"] == "fail"}
    if FreeCAD.GuiUp:
        try:
            cols = []
            used = [k for k in range(len(net.edges)) if str(k) in res.get("edges", {})]
            for k in used:
                n = len(h.Shape.Solids[used.index(k)].Faces) if used.index(k) < len(h.Shape.Solids) else 0
                c = (0.85, 0.1, 0.1) if k in bad else HARNESS_COLOR
                cols += [c] * n
            if cols and len(cols) == len(h.Shape.Faces):
                h.ViewObject.DiffuseColor = cols
        except Exception:
            pass
    return {"bends": res.get("bends", []), "clash": clash}


# ---------------------------------------------------------------- 展平图

def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def flatten_svg(h, width=380.0, height=150.0):
    """展平图 SVG：每段按真实长度画直、标段长和直径；接插件写在端点上；下面是接线表和 BOM。
    返回 (svg, 宽, 高, 信息)；信息里有展平坐标（mm，未缩放）和缩放比例，测试用。"""
    net = network_of(h.Routes)
    res = result(h)
    used = [k for k in range(len(net.edges)) if str(k) in res.get("edges", {})]
    f = H.flatten(net)
    xs = [p[0] for p in f["nodes"].values()] or [0]
    ys = [p[1] for p in f["nodes"].values()] or [0]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
    s = min((width - 40) / max(max(xs) - min(xs), 1e-9), (height - 30) / max(max(ys) - min(ys), 1e-9), 1.0) \
        if span > 0 else 1.0
    ox, oy = 20 - min(xs) * s, 15 + max(ys) * s

    def T(p):
        return ox + p[0] * s, oy - p[1] * s

    out = []
    for k, (a, b) in f["edges"].items():
        (x0, y0), (x1, y1) = T(a), T(b)
        D = res.get("diameters", {}).get(str(k))
        lw = 1.2 if k in used else 0.35
        out.append('<path d="M {:.3f},{:.3f} L {:.3f},{:.3f}" stroke="#000" stroke-width="{}" fill="none"/>'.format(
            x0, y0, x1, y1, lw))
        L = math.hypot(x1 - x0, y1 - y0) or 1.0
        nx, ny = -(y1 - y0) / L, (x1 - x0) / L  # 标注放在线的一侧（垂直方向偏 2.5 mm）
        if ny > 0:
            nx, ny = -nx, -ny
        mx, my = (x0 + x1) / 2 + nx * 2.5, (y0 + y1) / 2 + ny * 2.5
        lab = "{:.1f}".format(net.edges[k]["length"]) + ("  Ø{:.1f}".format(D) if D else ("  Ø?" if k in used else ""))
        anchor = "middle" if abs(nx) < 0.3 else ("end" if nx < 0 else "start")  # 斜线：字往离开线的一侧排
        out.append('<text x="{:.3f}" y="{:.3f}" font-size="3" text-anchor="{}">{}</text>'.format(
            mx, my + 1, anchor, _esc(lab)))
    # 接插件名：连到端点的连接点
    pts = all_points(h.Document)
    names = {}
    for (c, _p), (pos, _d) in pts.items():
        n, d = net.nearest_end(pos)
        if n is not None:
            names.setdefault(n, set()).add(c)
    for n, cs in names.items():
        if n in f["nodes"]:
            x, y = T(f["nodes"][n])
            out.append('<circle cx="{:.3f}" cy="{:.3f}" r="1.5" fill="#000"/>'.format(x, y))
            out.append('<text x="{:.3f}" y="{:.3f}" font-size="3.5">{}</text>'.format(x + 2, y + 5,
                                                                                     _esc("、".join(sorted(cs)))))
    # 表：接线表 + BOM
    cols = [("线号", 18), ("从", 30), ("到", 30), ("线型", 34), ("颜色", 16), ("长度 mm", 24)]
    y0 = oy - min(ys) * s + 15  # 图下面接着放表
    rows = [[w["wire"], w["from"], w["to"], w["type"], w["color"], "{:.1f}".format(w["length"])]
            for w in res.get("wires", [])]
    y = _table(out, 0, y0, cols, rows)
    bcols = [("线型", 34), ("颜色", 16), ("根数", 16), ("总长 mm", 26)]
    brows = [[b["type"], b["color"], str(b["count"]), "{:.1f}".format(b["length"])] for b in res.get("bom", [])]
    _table(out, 170, y0, bcols, brows)
    H_ = max(y, y0 + 7 * (len(brows) + 1)) + 2
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}mm" height="{h:g}mm" viewBox="0 0 {w:g} {h:g}">'
           '{b}</svg>').format(w=width, h=H_, b="".join(out))
    info = {"scale": s, "nodes": {str(k): v for k, v in f["nodes"].items()},
            "edges": {str(k): v for k, v in f["edges"].items()}, "skipped": f["skipped"]}
    return svg, width, H_, info


def _table(out, x0, y0, cols, rows, rh=7.0):
    W = sum(c[1] for c in cols)
    nrow = len(rows) + 1
    st = 'stroke="#000" stroke-width="0.35" fill="none"'
    out.append('<rect x="{:g}" y="{:g}" width="{:g}" height="{:g}" {}/>'.format(x0, y0, W, rh * nrow, st))
    for r in range(1, nrow):
        out.append('<path d="M {:g},{:g} L {:g},{:g}" {}/>'.format(x0, y0 + r * rh, x0 + W, y0 + r * rh, st))
    x = x0
    for i, (name, cw) in enumerate(cols):
        if i:
            out.append('<path d="M {:g},{:g} L {:g},{:g}" {}/>'.format(x, y0, x, y0 + rh * nrow, st))
        out.append('<text x="{:g}" y="{:g}" font-size="3" text-anchor="middle">{}</text>'.format(
            x + cw / 2, y0 + rh * 0.65, _esc(name)))
        for j, row in enumerate(rows):
            out.append('<text x="{:g}" y="{:g}" font-size="3" text-anchor="middle">{}</text>'.format(
                x + cw / 2, y0 + rh * (j + 1.65), _esc(row[i])))
        x += cw
    return y0 + rh * nrow


def flatten_page(h):
    """新开一张 A3 横放的工程图，放展平图 + 接线表 + BOM。返回 (图纸, 符号, 信息)。"""
    from . import newdoc

    doc = h.Document
    _d, page = newdoc.new_drawing(doc=doc)
    svg, w, hh, info = flatten_svg(h)
    sym = doc.addObject("TechDraw::DrawViewSymbol", "HarnessFlat")
    sym.addProperty("App::PropertyString", "WQFlatten", "WenQuest", "问渠电气：展平坐标（JSON）")
    sym.WQFlatten = json.dumps(info)
    sym.Symbol = svg
    page.addView(sym)
    sym.X, sym.Y = 15 + w / 2, 287 - 15 - hh / 2
    page.Label = tr("线束展平图", "Harness flat")
    doc.recompute()
    return page, sym, info


def export_csv(h, folder):
    """导出接线表和 BOM（CSV，UTF-8 带 BOM 头，Excel 直接打开不乱码）。返回两个文件路径。"""
    import csv
    import os

    res = result(h)
    p1 = os.path.join(folder, "wirelist.csv")
    with open(p1, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["wire", "from", "to", "type", "color", "length_mm"])
        for x in res.get("wires", []):
            w.writerow([x["wire"], x["from"], x["to"], x["type"], x["color"], "{:.2f}".format(x["length"])])
    p2 = os.path.join(folder, "harness_bom.csv")
    with open(p2, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["type", "color", "count", "total_length_mm"])
        for b in res.get("bom", []):
            w.writerow([b["type"], b["color"], b["count"], "{:.2f}".format(b["length"])])
    return p1, p2


# ---------------------------------------------------------------- 命令

def _sel():
    import FreeCADGui as Gui

    return Gui.Selection.getSelectionEx("", 0)


def _target(sel):
    """选择里的零件和子元素：装配里点的是实例的子路径，取到最里面的零件对象和它的面 / 边名。"""
    obj, sub = sel.Object, sel.SubElementNames[0] if sel.SubElementNames else ""
    if sub and "." in sub:
        so = obj.getSubObject(sub, retType=1)
        leaf = sub.split(".")[-1]
        path = sub[:-len(leaf)]
        o2 = obj.getSubObject(path, retType=1)
        o2 = o2[0] if isinstance(o2, tuple) else o2
        if o2 is not None:
            o2 = o2.getLinkedObject(True) if hasattr(o2, "getLinkedObject") else o2
            return o2, leaf
        _ = so
    return (obj.getLinkedObject(True) if hasattr(obj, "getLinkedObject") else obj), sub


def _err(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        ASK["warn"](str(e))
        FreeCAD.Console.PrintWarning("WenQuest electrical: {}\n".format(e))
        return None


def cmd_conn_point():
    def go():
        sel = [s for s in _sel() if s.SubElementNames]
        if not sel:
            raise ValueError(tr("先在零件上选一个面或圆边", "Select a face or circular edge first"))
        obj, sub = _target(sel[0])
        n = len(local_points(obj)) + 1
        pin = ASK["text"](tr("连接点", "Connection point"), tr("针号：", "Pin:"), str(n))
        if pin is None:
            return None
        name = getattr(obj, CN_PROP, "") or ""
        p = add_connection_point(obj, sub, pin, name or None)
        obj.Document.recompute()
        return p
    return _err(go)


def cmd_route():
    def go():
        import FreeCADGui as Gui

        pts = []
        for s in Gui.Selection.getSelectionEx("", 0):
            for pp in s.PickedPoints:
                pts.append(tuple(pp))
        if len(pts) < 2:
            raise ValueError(tr("依次点选至少两个点（Ctrl 多选），路径沿这些点走", "Pick at least two points in order"))
        R = ASK["number"](tr("线束路径", "Harness route"), tr("拐角圆角半径", "Corner radius"), 20.0, "mm")
        if R is None:
            return None
        radii = [0.0] + [R] * (len(pts) - 2) + [0.0]
        return make_route(FreeCAD.ActiveDocument, pts, radii)
    return _err(go)


def _the_harness(doc, create=False):
    hs = harnesses_of(doc)
    if hs:
        return hs[0]
    if create:
        return make_harness(doc, "", H.LIB_TEMPLATE)
    raise ValueError(tr("还没有线束：先“导入接线表”", "No harness yet: import a wire list first"))


def cmd_library():
    def go():
        doc = FreeCAD.ActiveDocument
        f = ASK["open"](tr("导线库（CSV）", "Wire library (CSV)"), "CSV (*.csv)")
        if not f:
            return None
        with open(f, encoding="utf-8-sig") as fh:
            text = fh.read()
        lib = H.load_library(text)
        if not lib:
            raise ValueError(tr("导线库是空的或表头不对（要 type, area_mm2, od_mm, color, min_bend_factor, note）",
                                "Empty library or wrong header"))
        h = _the_harness(doc, create=True)
        h.Library = text
        doc.recompute()
        miss = [t for t, r in lib.items() if r.get("od_mm") is None]
        ASK["info"](tr("导线库：{} 种线型", "Library: {} wire types").format(len(lib)) + (
            tr("；缺外径（线束直径会是 unknown）：", "; missing OD: ") + "、".join(miss) if miss else ""))
        return h
    return _err(go)


def cmd_wirelist():
    def go():
        doc = FreeCAD.ActiveDocument
        f = ASK["open"](tr("导入接线表（CSV：wire, from, to, type）", "Import wire list"), "CSV (*.csv)")
        if not f:
            return None
        with open(f, encoding="utf-8-sig") as fh:
            text = fh.read()
        h = _the_harness(doc, create=True)
        h.Routes = routes_of(doc)
        h.WireList = text
        doc.recompute()
        res = result(h)
        if res.get("errors"):
            ASK["warn"]("\n".join(e[1] for e in res["errors"]))
        return h
    return _err(go)


def cmd_check():
    def go():
        h = _the_harness(FreeCAD.ActiveDocument)
        r = check(h)
        bad_b = [b for b in r["bends"] if b["result"] == "fail"]
        unk = [b for b in r["bends"] if b["result"] == "unknown"]
        lines = [tr("弯曲：{} 处合格、{} 处不够、{} 处 unknown", "Bends: {} ok, {} too tight, {} unknown").format(
            len(r["bends"]) - len(bad_b) - len(unk), len(bad_b), len(unk))]
        for b in bad_b:
            lines.append(tr("  R{:.2f} < 要求 {:.2f}", "  R{:.2f} < required {:.2f}").format(b["R"], b["need"]))
        lines.append(tr("干涉：{} 处", "Clashes: {}").format(len(r["clash"])))
        for k, lab, v in r["clash"]:
            lines.append(tr("  第 {} 段 穿过 {}（{:.1f} mm³）", "  segment {} hits {} ({:.1f} mm³)").format(k + 1, lab, v))
        (ASK["warn"] if (bad_b or r["clash"]) else ASK["info"])("\n".join(lines))
        return r
    return _err(go)


def cmd_flatten():
    return _err(lambda: flatten_page(_the_harness(FreeCAD.ActiveDocument)))


def cmd_export():
    def go():
        h = _the_harness(FreeCAD.ActiveDocument)
        d = ASK["folder"](tr("导出接线表、线束 BOM 到文件夹", "Export wire list and BOM"))
        if not d:
            return None
        return export_csv(h, d)
    return _err(go)


def _icon(name):
    from . import surfeval

    return surfeval.icon(name)


class Cmd:
    def __init__(self, name, zh, en, tz, te, fn):
        self.name, self.zh, self.en, self.tz, self.te, self.fn = name, zh, en, tz, te, fn

    def GetResources(self):
        return {"Pixmap": _icon(self.name), "MenuText": tr(self.zh, self.en), "ToolTip": tr(self.tz, self.te)}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        return self.fn()


COMMANDS = [
    ("WQ_ConnPoint", "连接点", "Connection Point", "在零件上选一个面或圆边，加一个连接点（针号、出线方向）",
     "Add a connection point (pin) on a face or circular edge", cmd_conn_point),
    ("WQ_HarnessRoute", "线束路径", "Harness Route", "依次点选几个点，画一条三维线束路径（拐角倒圆角）",
     "Pick points to draw a 3D harness route with corner radii", cmd_route),
    ("WQ_WireLibrary", "导线库", "Wire Library", "导入导线库 CSV：线型、截面积、外径、颜色、最小弯曲倍数",
     "Import the wire library CSV", cmd_library),
    ("WQ_HarnessWireList", "导入接线表", "Import Wire List", "导入接线表 CSV（线号、从、到、线型），每根线沿路径自动布",
     "Import the From–To list and route every wire", cmd_wirelist),
    ("WQ_HarnessCheck", "布线检查", "Route Check", "弯曲半径够不够、线束和零件有没有干涉",
     "Bend radius and clash check", cmd_check),
    ("WQ_HarnessFlatten", "线束展平图", "Flatten Harness", "新开一张图纸：展平的线束、接线表、线束 BOM",
     "New sheet with the flattened harness, wire list and BOM", cmd_flatten),
    ("WQ_HarnessExport", "导出线表", "Export Lists", "接线表、线束 BOM 导出成 CSV", "Export wire list and BOM to CSV",
     cmd_export),
]


def register():
    import FreeCADGui as Gui

    for name, zh, en, tz, te, fn in COMMANDS:
        Gui.addCommand(name, Cmd(name, zh, en, tz, te, fn))
