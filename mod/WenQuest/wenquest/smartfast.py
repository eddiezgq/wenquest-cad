"""智能扣件（细则-对标SW-5 第 6 步，对标表 5.14；SolidWorks 2026 的 Smart Fasteners）。

选装配（或几个零件）：找出贯穿几层板的直孔，按孔径认规格，算夹紧厚度，配“螺栓 + 垫圈 + 螺母”，先列清单，确认后才装。
- 孔：零件上的内圆柱面（法向朝轴线），沿轴线一根线和零件不相交 = 通孔；几个零件上同一根轴线的通孔是一叠。
- 规格：光孔按 ISO 273 通孔表反查（精装、中等、粗装三列，孔径等于哪一列就是哪个规格；表取自 FreeCAD 孔特征内置的 ISO 273 表）；
  一叠里各孔认出的规格要一样，不一样的标出来不装。盲孔、螺纹孔、沉孔这一轮不处理，列清单时标出来。
- 夹紧厚度 = 这一叠从第一块板到最后一块板沿轴线的长度；最短长度 = 夹紧厚度 + 垫圈厚 + 螺母高 + 2 个螺距，
  取紧固件插件里第一个不短于它的标准长度。垫圈厚、螺母高、螺距都从插件的表里读。
- 装：螺栓头在轴线朝上（+Z，竖直时）那一端，垫圈、螺母在另一端；每件和孔加一个转动配合（同轴 + 贴合），解算后位置不变。
"""

import FreeCAD

from . import stdparts
from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-6
BOLT, WASHER, NUT = "ISO4017", "ISO7089", "ISO4032"
FITS = ("Medium", "Fine", "Coarse")  # 认规格时先认中等
FIT_NAMES = {"Medium": ("中等", "medium"), "Fine": ("精装", "fine"), "Coarse": ("粗装", "coarse")}

_ISO273 = None


def iso273():
    """ISO 273 通孔表：{规格: {Fine/Medium/Coarse: 孔径}}，从 FreeCAD 孔特征（PartDesign::Hole）读。"""
    global _ISO273
    if _ISO273 is None:
        prev = FreeCAD.ActiveDocument
        try:
            doc = FreeCAD.newDocument("WQ_ISO273_tmp", hidden=True, temp=True)
        except TypeError:
            doc = FreeCAD.newDocument("WQ_ISO273_tmp")
        try:
            b = doc.addObject("PartDesign::Body", "Body")
            h = b.newObject("PartDesign::Hole", "Hole")
            h.ThreadType = "ISOMetricProfile"
            h.Threaded = False
            table = {}
            for size in h.getEnumerationsOfProperty("ThreadSize"):
                h.ThreadSize = size
                row = {}
                for fit in FITS:
                    h.ThreadFit = fit
                    row[fit] = round(h.Diameter.Value, 6)
                table[size.split("x")[0]] = row
            _ISO273 = table
        finally:
            FreeCAD.closeDocument(doc.Name)
            if prev is not None and prev.Name in FreeCAD.listDocuments():
                FreeCAD.setActiveDocument(prev.Name)
    return _ISO273


def size_from_clearance(d):
    """孔径 → [(规格, 配合)]，先中等后精装、粗装。"""
    out = []
    for fit in FITS:
        for size, row in iso273().items():
            if abs(row[fit] - d) < TOL:
                out.append((size, fit))
    return out


# ---------------------------------------------------------------- 找孔
def _hole_faces(shape):
    """零件上的孔：{(轴点, 方向, 半径): [面…]}。"""
    groups = []
    for i, f in enumerate(shape.Faces, 1):
        s = f.Surface
        if s.__class__.__name__ != "Cylinder":
            continue
        u0, u1, v0, v1 = f.ParameterRange
        p = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
        n = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        c, d = s.Center, V(s.Axis).normalize()
        foot = c + d * (p - c).dot(d)
        if n.dot(foot - p) <= 0:
            continue  # 外圆柱面（轴），不是孔
        for g in groups:
            gc, gd, gr = g["key"]
            if abs(abs(gd.dot(d)) - 1) < 1e-9 and abs(gr - s.Radius) < TOL and \
                    ((c - gc) - gd * (c - gc).dot(gd)).Length < TOL:
                g["faces"].append("Face%d" % i)
                break
        else:
            groups.append({"key": (c, d, s.Radius), "faces": ["Face%d" % i]})
    return groups


def holes(comp, shape=None):
    """一个零件上的孔：[{comp, point, dir, r, t0, t1, through, faces}]，t 沿 dir 从 point 量。"""
    import Part

    shape = shape or comp.Shape
    out = []
    for g in _hole_faces(shape):
        c, d, r = g["key"]
        if d.z < -1e-12 or (abs(d.z) < 1e-12 and (d.y < -1e-12 or (abs(d.y) < 1e-12 and d.x < 0))):
            d = -d  # 统一方向：朝上（竖直时 +Z）
        ts = []
        for fn in g["faces"]:
            for vx in shape.getElement(fn).Vertexes:
                ts.append((vx.Point - c).dot(d))
        t0, t1 = min(ts), max(ts)
        axis = Part.makeLine(c + d * (t0 - 1.0), c + d * (t1 + 1.0))
        through = axis.common(shape).Length < 1e-9
        out.append({"comp": comp, "point": c, "dir": d, "r": r, "t0": t0, "t1": t1, "through": through,
                    "faces": g["faces"]})
    return out


def components(asm):
    """装配里的零件（不含配合、紧固件插件建的标准件）。"""
    out = []
    for o in getattr(asm, "Group", []):
        if o.TypeId.startswith("Assembly::") or "Joint" in o.Name:
            continue
        if getattr(o, "WQSmartFastener", False) or (hasattr(o, "Proxy") and o.TypeId == "Part::FeaturePython"
                                                    and hasattr(o, "Diameter") and hasattr(o, "Type")):
            continue
        try:
            sh = o.Shape
        except Exception:
            continue
        if sh is None or sh.isNull() or not sh.Solids:
            continue
        out.append(o)
    return out


def stacks(comps):
    """几个零件上同一根轴线的通孔叠在一起：[{holes: [...]（沿轴线排）, point, dir, t0, t1}]；盲孔单列。"""
    allh = [h for c in comps for h in holes(c)]
    result, blind = [], []
    for h in allh:
        if not h["through"]:
            blind.append(h)
            continue
        for st in result:
            p, d = st["point"], st["dir"]
            q = h["point"]
            if abs(abs(d.dot(h["dir"])) - 1) < 1e-9 and ((q - p) - d * (q - p).dot(d)).Length < TOL:
                off = (q - p).dot(d)
                st["holes"].append(dict(h, t0=h["t0"] + off, t1=h["t1"] + off))
                break
        else:
            result.append({"point": h["point"], "dir": h["dir"], "holes": [h]})
    for st in result:
        st["holes"].sort(key=lambda x: x["t0"])
        st["t0"] = st["holes"][0]["t0"]
        st["t1"] = st["holes"][-1]["t1"]
        gaps = [b["t0"] - a["t1"] for a, b in zip(st["holes"], st["holes"][1:])]
        st["gap"] = max([0.0] + gaps)
    return result, blind


# ---------------------------------------------------------------- 配件
def plan(asm, bolt=BOLT, washer=WASHER, nut=NUT, comps=None):
    """提议：[{stack, size, fit, clamp, min_length, length, ok, why}]。不改文档。"""
    comps = comps if comps is not None else components(asm)
    sts, blind = stacks(comps)
    out = []
    for st in sts:
        item = {"stack": st, "point": st["point"] + st["dir"] * st["t1"], "dir": st["dir"], "ok": False}
        sizes = [size_from_clearance(round(2 * h["r"], 6)) for h in st["holes"]]
        common = None
        for s in sizes:
            names = {x[0] for x in s}
            common = names if common is None else common & names
        if not common:
            item["why"] = tr("孔径不在 ISO 273 通孔表里，或几层孔径对不上", "Hole diameters do not match ISO 273")
            item["diameters"] = sorted({round(2 * h["r"], 4) for h in st["holes"]})
            out.append(item)
            continue
        size = [x for x in sizes[0] if x[0] in common][0]
        item["size"], item["fit"] = size
        if size[0] not in stdparts.sizes(bolt) or size[0] not in stdparts.sizes(nut) \
                or size[0] not in stdparts.sizes(washer):
            item["why"] = tr("紧固件插件的表里没有 {}", "No {} in the fastener tables").format(size[0])
            out.append(item)
            continue
        clamp = st["t1"] - st["t0"]
        P = float(stdparts.table_row(bolt, size[0])["P"])
        h = float(stdparts.table_row(washer, size[0])["h"])
        m = float(stdparts.table_row(nut, size[0])["m"])
        need = clamp + h + m + 2 * P
        item.update(clamp=clamp, pitch=P, washer_h=h, nut_m=m, min_length=need, gap=st["gap"])
        lens = [x for x in stdparts.lengths(bolt, size[0]) if float(x) >= need - 1e-9]
        if not lens:
            item["why"] = tr("插件里没有够长的标准长度（要 ≥ {:.2f}）", "No standard length >= {:.2f}").format(need)
            out.append(item)
            continue
        item["length"] = lens[0]
        item["ok"] = True
        item["types"] = (bolt, washer, nut)
        out.append(item)
    for h in blind:
        out.append({"stack": None, "point": h["point"], "dir": h["dir"], "ok": False, "comp": h["comp"],
                    "why": tr("盲孔（没打穿），这一轮不处理", "Blind hole: not handled")})
    return out


def describe(item):
    """清单里的一行。"""
    p = item["point"]
    where = "({:.2f}, {:.2f}, {:.2f})".format(p.x, p.y, p.z)
    if not item["ok"]:
        return "{}  {}".format(where, item["why"])
    return tr("{}  {}（{}）夹紧 {:.2f} → {} {}×{} + {} {} + {} {}",
              "{}  {} ({}) grip {:.2f} -> {} {}x{} + {} {} + {} {}").format(
        where, item["size"], tr(*FIT_NAMES[item["fit"]]), item["clamp"], stdparts.pretty(item["types"][0]),
        item["size"], item["length"], stdparts.pretty(item["types"][1]), item["size"],
        stdparts.pretty(item["types"][2]), item["size"])


def _circle_edge(shape, center, axis, r=None):
    """shape 上圆心在 center、轴线和 axis 平行的整圆边（取 r 指定的半径，或最小的那个）。"""
    best = None
    for i, e in enumerate(shape.Edges, 1):
        c = e.Curve
        if c.__class__.__name__ != "Circle" or not e.isClosed():
            continue
        if (c.Location - center).Length > 1e-5 or abs(abs(V(c.Axis).normalize().dot(axis)) - 1) > 1e-9:
            continue
        if r is not None and abs(c.Radius - r) > 1e-5:
            continue
        if best is None or c.Radius < best[1]:
            best = ("Edge%d" % i, c.Radius)
    return best[0] if best else None


def apply(asm, items):
    """按清单装：每套 螺栓 + 垫圈 + 螺母，放好位置，加配合，解算。返回装上的 [(螺栓, 垫圈, 螺母)]。"""
    from . import mates

    doc = asm.Document
    made = []
    doc.openTransaction(tr("智能扣件", "Smart Fasteners"))
    try:
        for it in items:
            if not it["ok"]:
                continue
            bolt_t, washer_t, nut_t = it["types"]
            d = it["dir"]
            top = it["point"]
            st = it["stack"]
            bottom = st["point"] + d * st["t0"]
            up = FreeCAD.Rotation(V(0, 0, 1), d)
            down = FreeCAD.Rotation(V(0, 0, 1), -d)
            b = stdparts.insert(doc, bolt_t, it["size"], it["length"], FreeCAD.Placement(top, up), asm)
            w = stdparts.insert(doc, washer_t, it["size"], None, FreeCAD.Placement(bottom, down), asm)
            n = stdparts.insert(doc, nut_t, it["size"], None, FreeCAD.Placement(bottom - d * it["washer_h"], down), asm)
            for o in (b, w, n):
                o.addProperty("App::PropertyBool", "WQSmartFastener", "WenQuest", "智能扣件装的").WQSmartFastener = True
                o.setEditorMode("WQSmartFastener", 2)
            doc.recompute()
            first, last = st["holes"][0], st["holes"][-1]
            # 配合：螺栓头下的圆 ↔ 最上面一块板的孔口；垫圈 ↔ 最下面一块板的孔口；螺母 ↔ 垫圈另一面
            pairs = [
                (b, _circle_edge(b.Shape, top, d), last["comp"], _circle_edge(last["comp"].Shape, top, d, last["r"])),
                (w, _circle_edge(w.Shape, bottom, d), first["comp"],
                 _circle_edge(first["comp"].Shape, bottom, d, first["r"])),
                (n, _circle_edge(n.Shape, bottom - d * it["washer_h"], d), w,
                 _circle_edge(w.Shape, bottom - d * it["washer_h"], d)),
            ]
            keep = {o.Name: FreeCAD.Placement(o.Placement) for o in (b, w, n)}
            for part, e_part, other, e_other in pairs:
                if not e_part or not e_other:
                    continue
                ref_other = mates.ref_of(asm, asm, "{}.{}".format(other.Name, e_other))
                ref_part = mates.ref_of(asm, asm, "{}.{}".format(part.Name, e_part))
                j = mates.new_joint(asm, "Revolute", ref_other, ref_part,
                                    tr("智能扣件 · {}", "Smart Fastener · {}").format(part.WQStandardPart))
                asm.solve()
                if (part.Placement.Base - keep[part.Name].Base).Length > 1e-6 or \
                        abs(abs(part.Placement.Rotation.multVec(V(0, 0, 1)).dot(
                            keep[part.Name].Rotation.multVec(V(0, 0, 1)))) - 1) > 1e-9 or \
                        part.Placement.Rotation.multVec(V(0, 0, 1)).dot(keep[part.Name].Rotation.multVec(V(0, 0, 1))) < 0:
                    j.Proxy.flipOnePart(j)
                    asm.solve()
            made.append((b, w, n))
        doc.recompute()
    finally:
        doc.commitTransaction()
    return made


# ---------------------------------------------------------------- 命令
def ask_confirm(items):
    """列清单，点“装上”返回 True。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    dlg = W.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(tr("智能扣件", "Smart Fasteners"))
    lay = W.QVBoxLayout(dlg)
    ok_n = sum(1 for it in items if it["ok"])
    lay.addWidget(W.QLabel(tr("找到 {} 处孔，能装 {} 套（螺栓 + 垫圈 + 螺母）：",
                              "{} hole stacks, {} sets can be added:").format(len(items), ok_n)))
    lst = W.QListWidget()
    for it in items:
        lst.addItem(("✓ " if it["ok"] else "✗ ") + describe(it))
    lay.addWidget(lst)
    bb = W.QDialogButtonBox()
    go = bb.addButton(tr("装上", "Add"), W.QDialogButtonBox.AcceptRole)
    go.setEnabled(ok_n > 0)
    bb.addButton(W.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    dlg.resize(720, 360)
    ask_confirm.dialog = dlg
    return bool(dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec())


ASK = {"confirm": ask_confirm}


class SmartFastenersCommand:
    def GetResources(self):
        return {"MenuText": tr("智能扣件", "Smart Fasteners"),
                "ToolTip": tr("找出贯穿几层板的孔，按孔径配螺栓 + 垫圈 + 螺母（长度取标准长度），先列清单，点“装上”才装",
                              "Find through holes and propose bolts, washers and nuts; add them after you confirm")}

    def IsActive(self):
        doc = FreeCAD.ActiveDocument
        return doc is not None and stdparts.available() and any(o.TypeId == "Assembly::AssemblyObject"
                                                                 for o in doc.Objects)

    def Activated(self):
        import FreeCADGui as Gui

        doc = FreeCAD.ActiveDocument
        asm = stdparts.active_assembly(doc)
        sel = [o for o in Gui.Selection.getSelection() if o in components(asm)]
        items = plan(asm, comps=sel or None)
        if ASK["confirm"](items):
            return apply(asm, items)
        return None
