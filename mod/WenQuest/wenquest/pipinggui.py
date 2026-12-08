"""管路（细则-对标SW-12；对标 SolidWorks Routing 的 Piping / Tubing）：FreeCAD 这一层。

计算在 piping.py（纯 Python）；这里：管路库对象、管道路径、硬管 / 弯管对象（实体）、检查、管段图、导出、命令。
路径沿用第十一轮的路径对象（electrical.Route），只是类型标成 WQPipeRoute。
"""

import json
import math

import FreeCAD

from . import electrical as E
from . import piping as P
from .i18n import tr

ASK = {}
PIPE_COLOR = (0.55, 0.6, 0.65)
FIT_COLOR = (0.35, 0.45, 0.6)


def _ask_choice(title, label, items):
    v, ok = E._W().QInputDialog.getItem(E._main(), title, label, items, 0, False)
    return v if ok else None


ASK.update(text=E._ask_text, number=E._ask_number, open=E._ask_open, folder=E._ask_folder, warn=E._warn,
           info=E._info, choice=_ask_choice)


def V(p):
    return FreeCAD.Vector(*p)


# ---------------------------------------------------------------- 管路库（文档里一个对象存 CSV）

def library_obj(doc, create=False):
    for o in doc.Objects:
        if getattr(o, "WQType", "") == "WQPipeLibrary":
            return o
    if not create:
        return None
    o = doc.addObject("App::FeaturePython", "PipeLibrary")
    o.addProperty("App::PropertyString", "Text", "Library", "管路库 CSV")
    o.addProperty("App::PropertyString", "WQType", "WenQuest", "")
    o.WQType = "WQPipeLibrary"
    o.setEditorMode("WQType", 2)
    o.Label = tr("管路库", "Piping library")
    o.Text = P.LIB_TEMPLATE
    return o


def library(doc):
    o = library_obj(doc)
    return P.load_library(o.Text if o else "")


# ---------------------------------------------------------------- 路径

def make_route(doc, points, label=None):
    o = E.make_route(doc, points, None, label or tr("管道路径", "Pipe route"))
    o.WQType = "WQPipeRoute"
    if FreeCAD.GuiUp:
        o.ViewObject.LineColor = (0.1, 0.35, 0.8)
    return o


def routes_of(doc):
    return [o for o in doc.Objects if getattr(o, "WQType", "") == "WQPipeRoute"]


# ---------------------------------------------------------------- 实体

def _hollow_cyl(a, b, D, d):
    import Part

    v = V(b) - V(a)
    L = v.Length
    if L < 1e-9:
        return None
    o = Part.makeCylinder(D / 2, L, V(a), v)
    if d:
        o = o.cut(Part.makeCylinder(d / 2, L, V(a), v))
    return o


def _arc_wire(prev, at, nxt, R):
    import Part

    th = math.radians(P.turn_deg(prev, at, nxt))
    t = R * math.tan(th / 2)
    u = (V(prev) - V(at)).normalize()
    w = (V(nxt) - V(at)).normalize()
    T1, T2 = V(at) + u * t, V(at) + w * t
    bis = (u + w).normalize()
    center = V(at) + bis * (R / math.sin((math.pi - th) / 2))
    mid = center - bis * R
    return Part.Wire([Part.Arc(T1, mid, T2).toShape()])


def _hollow_sweep(wire, D, d):
    o = E._tube(wire, D / 2)
    if d:
        o = o.cut(E._tube(wire, d / 2))
    return o


def hard_solids(lay):
    """硬管的实体：[(种类, 实体)]，种类 pipe / elbow / tee / flange。"""
    pipe = lay.get("pipe") or {}
    D, d = pipe.get("od_mm"), P.bore(pipe)
    out = []
    if D is None:
        return out
    for p in lay["pipes"]:
        if p["length"] <= 1e-9:
            continue
        a, b = V(p["a"]), V(p["b"])
        u = (b - a).normalize()
        s = _hollow_cyl(a + u * p["cut"][0], b - u * p["cut"][1], D, d)
        if s is not None:
            out.append(("pipe", s))
    for e in lay["elbows"]:
        out.append(("elbow", _hollow_sweep(_arc_wire(e["prev"], e["at"], e["next"], e["R"]), D, d)))
    for t in lay["tees"]:
        at = V(t["at"])
        dirs = []
        for p in lay["pipes"]:
            for here, there in ((p["a"], p["b"]), (p["b"], p["a"])):
                if (V(here) - at).Length < 1e-6:
                    dirs.append((V(there) - at).normalize())
        import Part

        outer = None
        for u in dirs:
            c = Part.makeCylinder(D / 2, t["c"], at, u)
            outer = c if outer is None else outer.fuse(c)
        if outer is None:
            continue
        if d:
            for u in dirs:
                outer = outer.cut(Part.makeCylinder(d / 2, t["c"], at, u))
        out.append(("tee", outer.removeSplitter()))
    for f in lay["flanges"]:
        if f.get("od") is None:
            continue
        u = (V(f["toward"]) - V(f["at"])).normalize()
        out.append(("flange", _hollow_cyl(V(f["at"]), V(f["at"]) + u * f["t"], f["od"], d)))
    return out


def tube_solid(points, lay):
    tube = lay.get("tube") or {}
    D, d = tube.get("od_mm"), P.bore(tube)
    if D is None:
        return None
    w = E.chain_wire([tuple(p) for p in points], [0.0] + [lay["R"]] * (len(points) - 2) + [0.0])
    return _hollow_sweep(w, D, d)


class Piping:
    """一套硬管或一根弯管。Mode = Hard / Tube。"""

    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkList", "Routes", "Piping", "用哪些管道路径（弯管只用第一条）")
        obj.addProperty("App::PropertyEnumeration", "Mode", "Piping", "硬管（弯头、三通）/ 弯管")
        obj.Mode = ["Hard", "Tube"]
        obj.addProperty("App::PropertyString", "Spec", "Piping", "管子规格（管路库里的 spec）")
        obj.addProperty("App::PropertyBool", "FlangeStart", "Piping", "起点加法兰")
        obj.addProperty("App::PropertyBool", "FlangeEnd", "Piping", "终点加法兰")
        obj.addProperty("App::PropertyString", "Result", "Piping", "布置结果（JSON）")
        obj.addProperty("App::PropertyString", "Status", "Piping", "")
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "")
        for p in ("Result", "Status"):
            obj.setEditorMode(p, 1)
        obj.WQType = "WQPiping"
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        import Part

        lay = compute(obj)
        kinds = []
        shapes = []
        if obj.Mode == "Hard":
            for k, s in hard_solids(lay):
                kinds.append(k)
                shapes.append(s)
        elif obj.Routes and not lay["errors"]:
            s = tube_solid(obj.Routes[0].Points, lay)
            if s is not None:
                kinds.append("tube")
                shapes.append(s)
        lay["kinds"] = kinds
        obj.Result = json.dumps(_jsonable(lay), ensure_ascii=False)
        obj.Status = "；".join(e[0] for e in lay["errors"]) or tr("布置完成", "Laid out")
        obj.Shape = Part.makeCompound(shapes) if shapes else Part.Shape()
        if FreeCAD.GuiUp and obj.ViewObject is not None:
            try:
                cols = []
                for k, s in zip(kinds, shapes):
                    cols += [PIPE_COLOR if k in ("pipe", "tube") else FIT_COLOR] * len(s.Faces)
                obj.ViewObject.ShapeColor = PIPE_COLOR
                if len(cols) == len(obj.Shape.Faces):
                    obj.ViewObject.DiffuseColor = cols
            except Exception:
                pass

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if hasattr(x, "tolist"):
        return x.tolist()
    if isinstance(x, float) or isinstance(x, (int, str, bool)) or x is None:
        return x
    try:
        return float(x)
    except Exception:
        return str(x)


def compute(obj):
    lib = library(obj.Document)
    polys = [[tuple(p) for p in r.Points] for r in obj.Routes]
    if obj.Mode == "Hard":
        lay = P.hard_layout(polys, lib, obj.Spec, (obj.FlangeStart, obj.FlangeEnd))
        pipe = lay.get("pipe")
        cut_total = sum(p["length"] for p in lay.get("pipes", []))
        arc = sum(e["R"] * math.radians(e["angle"]) for e in lay.get("elbows", []))
        lay["straight_total"] = cut_total
        # 管内容积、质量：直管截断长度之和 + 弯头中心线弧长（三通、法兰不算）
        lay["volume"], lay["mass"] = P.volume_mass(pipe, cut_total + arc) if pipe else (None, None)
        lay["bom"] = P.fittings_bom(lay)
        return lay
    if not polys:
        return {"errors": [(tr("没有路径", "No route"), "No route")], "ybc": []}
    lay = P.tube_layout(polys[0], lib, obj.Spec)
    if not lay["errors"]:
        lay["volume"], lay["mass"] = P.volume_mass(lay["tube"], lay["centerline"])
    return lay


def make_piping(doc, routes, spec, mode="Hard", flanges=(False, False), label=None):
    o = doc.addObject("Part::FeaturePython", "Piping")
    Piping(o)
    o.Label = label or (tr("硬管", "Pipe") if mode == "Hard" else tr("弯管", "Tube"))
    o.Routes = routes
    o.Mode = mode
    o.Spec = spec
    o.FlangeStart, o.FlangeEnd = flanges
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
    for r in routes:
        if FreeCAD.GuiUp:
            r.ViewObject.Visibility = False
    doc.recompute()
    return o


def result(obj):
    try:
        return json.loads(obj.Result or "{}")
    except ValueError:
        return {}


def pipings_of(doc):
    return [o for o in doc.Objects if getattr(o, "WQType", "") == "WQPiping"]


# ---------------------------------------------------------------- 检查

def check(obj):
    """干涉：管子 / 管件实体和文档（或装配）里别的零件求交；弯管：弯曲半径、最短直段。"""
    from . import interference

    doc = obj.Document
    asm = interference.assembly_of(doc)
    skip = ("WQPiping", "WQPipeRoute", "WQHarness", "WQHarnessRoute")
    items = interference.items_of(asm) if asm is not None else \
        [interference.Item(o, o.Label, o.Shape) for o in doc.Objects
         if o.isDerivedFrom("Part::Feature") and getattr(o, "WQType", "") not in skip
         and o.Shape.Solids and o.Visibility and o is not obj]
    res = result(obj)
    clash = []
    sols = obj.Shape.Solids
    kinds = res.get("kinds", [])
    for i, s in enumerate(sols):
        for it in items:
            if not s.BoundBox.intersect(it.shape.BoundBox):
                continue
            try:
                v = s.common(it.shape).Volume
            except Exception:
                continue
            if v > 1e-3:
                clash.append((kinds[i] if i < len(kinds) else "?", it.label, v))
    checks = res.get("checks", [])
    if obj.Mode == "Tube" and res.get("tube"):
        checks = checks + [("radius", 0, res.get("R"), res["tube"].get("min_bend_radius_mm"),
                            P.tube_check_radius(res.get("R") or 0, res["tube"]))]
    return {"clash": clash, "checks": checks, "errors": res.get("errors", [])}


# ---------------------------------------------------------------- 管段图

def tables_svg(obj, width=270.0):
    res = result(obj)
    out = []
    y = 0.0
    if obj.Mode == "Hard":
        rows = [[str(i + 1), obj.Spec, "{:.1f}".format(p["length"])] for i, p in enumerate(res.get("pipes", []))
                if p["length"] > 1e-9]
        y = E._table(out, 0, y, [("序号", 16), ("规格", 40), ("切管长度 mm", 34)], rows) + 4
        brows = [[b["item"], str(b["count"])] for b in res.get("bom", [])]
        E._table(out, 100, 0, [("管件", 60), ("数量", 20)], brows)
        y = max(y, 7 * (len(brows) + 1) + 4)
    else:
        rows = [[str(i + 1), "{:.2f}".format(Y), "{:.2f}".format(B), "{:.2f}".format(C)]
                for i, (Y, B, C) in enumerate(res.get("ybc", []))]
        rows.append([str(len(rows) + 1), "{:.2f}".format(res.get("last_y", 0)), "", ""])
        y = E._table(out, 0, y, [("段", 14), ("Y 直段 mm", 30), ("B 转角 °", 26), ("C 弯曲角 °", 28)], rows) + 4
    vol, mass = res.get("volume"), res.get("mass")
    tot = [tr("中心线 {:.1f} mm", "Centerline {:.1f} mm").format(
        res.get("centerline", 0) if obj.Mode == "Tube" else res.get("centerline", 0)),
        tr("管内容积 {}", "Volume {}").format("{:.3f} L".format(vol / 1e6) if vol is not None else "unknown"),
        tr("质量 {}", "Mass {}").format("{:.3f} kg".format(mass) if mass is not None else "unknown")]
    for i, t in enumerate(tot):
        out.append('<text x="0" y="{:.2f}" font-size="3.5">{}</text>'.format(y + 5 + i * 5, E._esc(t)))
    H_ = y + 5 + len(tot) * 5 + 2
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}mm" height="{h:g}mm" viewBox="0 0 {w:g} {h:g}">'
           '{b}</svg>').format(w=width, h=H_, b="".join(out))
    return svg, width, H_


def spool_page(obj):
    """管段图：A3 横放，轴测视图 + 切管表 / 管件 BOM（硬管）或 YBC 表（弯管）+ 容积、质量。返回 (图纸, 视图, 表)。"""
    from . import newdoc

    doc = obj.Document
    _d, page = newdoc.new_drawing(doc=doc)
    page.Label = tr("管段图", "Spool") + " " + obj.Label
    view = doc.addObject("TechDraw::DrawViewPart", "SpoolView")
    page.addView(view)
    view.Source = [obj]
    view.Direction = FreeCAD.Vector(1, -1, 1)
    view.XDirection = FreeCAD.Vector(1, 1, 0)
    # 比例：轴测投影后的大小（按包围盒对角线估）放得进图纸右上大约 240 × 160 的区域，取常用比例里最大的
    bb = obj.Shape.BoundBox
    diag = max(math.sqrt(bb.XLength ** 2 + bb.YLength ** 2 + bb.ZLength ** 2), 1e-6)
    scale = 1.0
    for den in (1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 500, 1000):
        scale = 1.0 / den
        if diag * scale <= 200:
            break
    view.ScaleType = "Custom"
    view.Scale = scale
    view.X, view.Y = 270, 200
    svg, w, h = tables_svg(obj)
    sym = doc.addObject("TechDraw::DrawViewSymbol", "SpoolTables")
    sym.Symbol = svg
    page.addView(sym)
    sym.X, sym.Y = 15 + w / 2, 15 + 65 + h / 2
    doc.recompute()
    return page, view, sym


def export_csv(obj, folder):
    import csv
    import os

    res = result(obj)
    paths = []
    if obj.Mode == "Hard":
        p1 = os.path.join(folder, "pipe_cutlist.csv")
        with open(p1, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["no", "spec", "length_mm"])
            n = 0
            for p in res.get("pipes", []):
                if p["length"] > 1e-9:
                    n += 1
                    w.writerow([n, obj.Spec, "{:.2f}".format(p["length"])])
        p2 = os.path.join(folder, "pipe_fittings.csv")
        with open(p2, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["item", "count"])
            for b in res.get("bom", []):
                w.writerow([b["item"], b["count"]])
        paths = [p1, p2]
    else:
        p1 = os.path.join(folder, "tube_ybc.csv")
        with open(p1, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["bend", "Y_mm", "B_deg", "C_deg"])
            for i, (Y, B, C) in enumerate(res.get("ybc", [])):
                w.writerow([i + 1, "{:.3f}".format(Y), "{:.3f}".format(B), "{:.3f}".format(C)])
            w.writerow(["end", "{:.3f}".format(res.get("last_y", 0)), "", ""])
        paths = [p1]
    return paths


# ---------------------------------------------------------------- 命令

def _err(fn):
    return E._err(fn)


def cmd_library():
    def go():
        doc = FreeCAD.ActiveDocument
        f = ASK["open"](tr("管路库（CSV）", "Piping library (CSV)"), "CSV (*.csv)")
        if not f:
            return None
        with open(f, encoding="utf-8-sig") as fh:
            text = fh.read()
        lib = P.load_library(text)
        if not lib:
            raise ValueError(tr("管路库是空的或表头不对", "Empty library or wrong header"))
        o = library_obj(doc, create=True)
        o.Text = text
        for p in pipings_of(doc):
            p.touch()
        doc.recompute()
        ASK["info"](tr("管路库：{} 行（管子、弯头、三通、法兰、弯管）", "Piping library: {} rows").format(len(lib)))
        return o
    return _err(go)


def cmd_route():
    def go():
        import FreeCADGui as Gui

        pts = [tuple(pp) for s in Gui.Selection.getSelectionEx("", 0) for pp in s.PickedPoints]
        if len(pts) < 2:
            raise ValueError(tr("依次点选至少两个点（Ctrl 多选），管道沿这些点走", "Pick at least two points in order"))
        return make_route(FreeCAD.ActiveDocument, pts)
    return _err(go)


def _specs(doc, kind):
    return sorted({r["spec"] for r in library(doc) if r["kind"] == kind})


def _sel_routes(doc):
    import FreeCADGui as Gui

    sel = [s.Object for s in Gui.Selection.getSelectionEx() if getattr(s.Object, "WQType", "") == "WQPipeRoute"]
    return sel or routes_of(doc)


def cmd_hard():
    def go():
        doc = FreeCAD.ActiveDocument
        specs = _specs(doc, "pipe")
        if not specs:
            raise ValueError(tr("管路库里没有管子（kind = pipe）：先导入管路库", "No pipes in the library"))
        spec = ASK["choice"](tr("硬管", "Pipe"), tr("管子规格：", "Pipe spec:"), specs)
        if not spec:
            return None
        routes = _sel_routes(doc)
        if not routes:
            raise ValueError(tr("先画管道路径", "Draw a pipe route first"))
        o = make_piping(doc, routes, spec, "Hard")
        if result(o).get("errors"):
            ASK["warn"]("\n".join(e[0] for e in result(o)["errors"]))
        return o
    return _err(go)


def cmd_tube():
    def go():
        doc = FreeCAD.ActiveDocument
        specs = _specs(doc, "tube")
        if not specs:
            raise ValueError(tr("管路库里没有弯管（kind = tube）：先导入管路库", "No tubes in the library"))
        spec = ASK["choice"](tr("弯管", "Tube"), tr("弯管规格：", "Tube spec:"), specs)
        if not spec:
            return None
        routes = _sel_routes(doc)
        if not routes:
            raise ValueError(tr("先画管道路径", "Draw a pipe route first"))
        o = make_piping(doc, routes[:1], spec, "Tube")
        if result(o).get("errors"):
            ASK["warn"]("\n".join(e[0] for e in result(o)["errors"]))
        return o
    return _err(go)


def _the(doc):
    import FreeCADGui as Gui

    sel = [s.Object for s in Gui.Selection.getSelectionEx() if getattr(s.Object, "WQType", "") == "WQPiping"]
    ps = sel or pipings_of(doc)
    if not ps:
        raise ValueError(tr("还没有管路：先生成硬管或弯管", "No piping yet"))
    return ps[-1]


def cmd_check():
    def go():
        o = _the(FreeCAD.ActiveDocument)
        r = check(o)
        bad = [c for c in r["checks"] if c[4] == "fail"]
        unk = [c for c in r["checks"] if c[4] == "unknown"]
        lines = [tr("检查：{} 项合格、{} 项不够、{} 项 unknown", "Checks: {} ok, {} failed, {} unknown").format(
            len(r["checks"]) - len(bad) - len(unk), len(bad), len(unk)),
            tr("干涉：{} 处", "Clashes: {}").format(len(r["clash"]))]
        for k, lab, v in r["clash"]:
            lines.append("  {} × {}（{:.1f} mm³）".format(k, lab, v))
        for e in r["errors"]:
            lines.append("  " + e[0])
        (ASK["warn"] if (bad or r["clash"] or r["errors"]) else ASK["info"])("\n".join(lines))
        return r
    return _err(go)


def cmd_drawing():
    return _err(lambda: spool_page(_the(FreeCAD.ActiveDocument)))


def cmd_export():
    def go():
        o = _the(FreeCAD.ActiveDocument)
        d = ASK["folder"](tr("导出切管表 / 管件 / 弯管数据到文件夹", "Export tables"))
        return export_csv(o, d) if d else None
    return _err(go)


COMMANDS = [
    ("WQ_PipeLibrary", "管路库", "Piping Library", "导入管路库 CSV：管子、弯头、三通、法兰、弯管",
     "Import the piping library CSV", cmd_library),
    ("WQ_PipeRoute", "管道路径", "Pipe Route", "依次点选几个点，画一条三维管道中心线（可分支）",
     "Pick points to draw a 3D pipe centerline", cmd_route),
    ("WQ_PipeHard", "硬管", "Pipe", "沿管道路径布硬管：拐角放弯头、分支放三通、直管自动截断",
     "Lay pipe with elbows and tees along the routes", cmd_hard),
    ("WQ_PipeTube", "弯管", "Tube", "沿管道路径做一根弯管（按弯曲半径弯），出弯管机 YBC 数据",
     "Bent tube along the route with YBC data", cmd_tube),
    ("WQ_PipeCheck", "管路检查", "Piping Check", "干涉、弯曲半径、最短直段", "Clash, bend radius, min straight", cmd_check),
    ("WQ_PipeDrawing", "管段图", "Spool Drawing", "新开一张图纸：轴测视图 + 切管表 / 管件 BOM 或 YBC 表",
     "New sheet with isometric view and tables", cmd_drawing),
    ("WQ_PipeExport", "导出管表", "Export Tables", "切管表、管件 BOM、弯管 YBC 导出成 CSV", "Export tables to CSV",
     cmd_export),
]


def register():
    import FreeCADGui as Gui

    for name, zh, en, tz, te, fn in COMMANDS:
        Gui.addCommand(name, E.Cmd(name, zh, en, tz, te, fn))
