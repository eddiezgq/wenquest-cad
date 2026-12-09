"""检查草图、修复草图（细则-对标SW-15，对标表 2.6；SolidWorks 的“检查草图合法性”和“修复草图”）。

检查：按要做的特征（拉伸 / 旋转的轮廓、扫描轮廓、扫描路径）查出
- 开口：线头没接上（报缺口多大，在修复公差以内的标“可修复”）；
- 零长度线；
- 重叠：两条线有一段重合（含完全重复）；
- 自相交：两条线在中间交叉（不是在端点相接）。
修复：删零长度线、删被别的线整条盖住的重复线、把小于公差的缺口补上（端点挪到一起，加重合约束）。
构造线不算。
"""

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-6          # 端点算“接上”的距离
GAP = 0.01          # 修复：小于这个的缺口自动补（mm）
KINDS = [("extrude", "拉伸 / 旋转的轮廓", "Extrude / revolve profile"),
         ("sweep_profile", "扫描轮廓", "Sweep profile"),
         ("sweep_path", "扫描路径", "Sweep path")]


def _edges(sk):
    """[(几何号, 边)]：只算实线（不算构造线、点）。"""
    out = []
    for i, g in enumerate(sk.Geometry):
        if sk.getConstruction(i) or g.TypeId == "Part::GeomPoint":
            continue
        out.append((i, g.toShape()))
    return out


def _ends(sk):
    """[(几何号, 1 起点 / 2 终点, 坐标)]：开着的线的两个端点（整圆、整椭圆没有）。"""
    out = []
    for i, e in _edges(sk):
        if e.isClosed():
            continue
        g = sk.Geometry[i]
        out.append((i, 1, V(g.StartPoint)))
        out.append((i, 2, V(g.EndPoint)))
    return out


def check(sk, kind="extrude", gap=GAP):
    """返回问题列表：[{"type": open/zero/overlap/cross/branch/multi, "geo": [几何号], "where": 坐标, "size": 缺口}]。"""
    issues = []
    edges = _edges(sk)
    for i, e in edges:
        if e.Length < TOL:
            issues.append({"type": "zero", "geo": [i], "where": e.Vertexes[0].Point})
    good = [(i, e) for i, e in edges if e.Length >= TOL]
    # 重叠、自相交
    for a in range(len(good)):
        ia, ea = good[a]
        for b in range(a + 1, len(good)):
            ib, eb = good[b]
            ba, bb = FreeCAD.BoundBox(ea.BoundBox), eb.BoundBox
            ba.enlarge(TOL)
            if not ba.intersect(bb):
                continue
            d, pts, _info = ea.distToShape(eb)
            if d > TOL:
                continue
            com = ea.common(eb)
            if com.Length > TOL:
                issues.append({"type": "overlap", "geo": [ia, ib], "where": com.Edges[0].Vertexes[0].Point
                               if com.Edges else pts[0][0], "size": com.Length})
                continue
            ends = [v.Point for v in ea.Vertexes] + [v.Point for v in eb.Vertexes]
            for p, _q in pts:
                if min((p - x).Length for x in ends) > TOL:
                    issues.append({"type": "cross", "geo": [ia, ib], "where": p})
                    break
    # 端点：每个端点数一数接了几条
    ends = [x for x in _ends(sk) if sk.Geometry[x[0]].toShape().Length >= TOL]
    deg = []
    for k, (i, pos, p) in enumerate(ends):
        n = sum(1 for m, (j, _q, r) in enumerate(ends) if m != k and (r - p).Length <= TOL)
        deg.append(n)
    loose = [k for k, n in enumerate(deg) if n == 0]
    branch = [k for k, n in enumerate(deg) if n >= 2]
    want_closed = kind in ("extrude", "sweep_profile")
    if want_closed or kind == "sweep_path":
        for k in loose:
            i, pos, p = ends[k]
            others = [(r - p).Length for m, (j, _q, r) in enumerate(ends) if m != k and j != i]
            others = [x for x in others if x > TOL]
            g = min(others) if others else None
            if want_closed:
                issues.append({"type": "open", "geo": [i], "where": p, "size": g, "fixable": g is not None and g <= gap})
            elif g is not None and g <= gap:  # 路径可以是开的，但两段之间的小缺口也报
                issues.append({"type": "open", "geo": [i], "where": p, "size": g, "fixable": True})
    for k in branch:
        i, _pos, p = ends[k]
        issues.append({"type": "branch", "geo": [i], "where": p})
    if kind in ("sweep_profile", "sweep_path"):
        import Part

        try:
            n = len(Part.Shape([e for _i, e in good]).Wires) if good else 0
            groups = len(Part.sortEdges([e for _i, e in good])) if good else 0
        except Exception:
            n = groups = 0
        if max(n, groups) > 1:
            issues.append({"type": "multi", "geo": [], "where": V(), "size": max(n, groups)})
    # 同一缺口两头都会报一次：按位置去重
    out = []
    for it in issues:
        if it["type"] == "open" and any(o["type"] == "open" and (o["where"] - it["where"]).Length <= (it.get("size") or 0) + TOL
                                        and o.get("size") == it.get("size") for o in out):
            continue
        out.append(it)
    return out


NAMES = {"open": ("开口", "Open end"), "zero": ("零长度线", "Zero-length edge"), "overlap": ("重叠", "Overlap"),
         "cross": ("自相交", "Self-intersection"), "branch": ("分叉（一个端点接了三条以上的线）", "Branch"),
         "multi": ("不止一条连通的线", "More than one chain")}


def report(issues):
    if not issues:
        return tr("没有问题：这个草图可以用来做所选的特征。", "No problems: the sketch can be used for this feature.")
    lines = []
    for it in issues:
        zh, en = NAMES[it["type"]]
        p = it["where"]
        extra = ""
        if it["type"] == "open" and it.get("size") is not None:
            extra = tr("，缺口 {:.4g} mm{}", ", gap {:.4g} mm{}").format(
                it["size"], tr("（可修复）", " (repairable)") if it.get("fixable") else "")
        lines.append("{}：({:.4g}, {:.4g}){}".format(tr(zh, en), p.x, p.y, extra))
    return "\n".join(lines)


def repair(sk, gap=GAP):
    """修复：返回 {"zero": 删的零长度线数, "dup": 删的重复线数, "gap": 补的缺口数}。"""
    import Sketcher

    done = {"zero": 0, "dup": 0, "gap": 0}
    # 1 零长度线、被别的线整条盖住的线（从后往前删，几何号不乱）
    drop = set()
    edges = _edges(sk)
    for i, e in edges:
        if e.Length < TOL:
            drop.add(i)
            done["zero"] += 1
    good = [(i, e) for i, e in edges if i not in drop]
    for a in range(len(good)):
        ia, ea = good[a]
        if ia in drop:
            continue
        for b in range(len(good)):
            ib, eb = good[b]
            if ib == ia or ib in drop:
                continue
            com = ea.common(eb)
            if com.Length > TOL and abs(com.Length - ea.Length) <= TOL and (ea.Length < eb.Length - TOL or ia > ib):
                drop.add(ia)
                done["dup"] += 1
                break
    if drop:
        sk.delGeometries(sorted(drop))
    sk.Document.recompute()
    # 2 小缺口：最近的两个散端点挪到中点，加重合约束
    ends = _ends(sk)

    def connected(k):
        i, pos, p = ends[k]
        return any(m != k and (r - p).Length <= TOL for m, (_j, _q, r) in enumerate(ends))

    used = set()
    for k in range(len(ends)):
        if k in used or connected(k):
            continue
        i, pos, p = ends[k]
        best, bd = None, None
        for m in range(len(ends)):
            if m == k or m in used or connected(m):
                continue
            j, q, r = ends[m]
            if j == i and q == pos:
                continue
            d = (r - p).Length
            if TOL < d <= gap and (bd is None or d < bd):
                best, bd = m, d
        if best is None:
            continue
        j, q, r = ends[best]
        mid = (p + r) * 0.5
        sk.moveGeometry(i, pos, mid, False)
        sk.moveGeometry(j, q, mid, False)
        sk.addConstraint(Sketcher.Constraint("Coincident", i, pos, j, q))
        used.update((k, best))
        done["gap"] += 1
    sk.Document.recompute()
    return done


# ---------------------------------------------------------------- 命令

ASK = {}


def _sketch():
    import FreeCADGui as Gui

    try:
        vp = Gui.ActiveDocument.getInEdit() if Gui.ActiveDocument else None
        if vp is not None and vp.Object.TypeId == "Sketcher::SketchObject":
            return vp.Object
    except Exception:
        pass
    for o in Gui.Selection.getSelection():
        if o.TypeId == "Sketcher::SketchObject":
            return o
    return None


def _ask_kind():
    from PySide import QtGui

    import FreeCADGui as Gui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    items = [tr(z, e) for _k, z, e in KINDS]
    s, ok = W.QInputDialog.getItem(Gui.getMainWindow(), tr("检查草图", "Check Sketch"), tr("用来做：", "Used for:"), items, 0, False)
    return KINDS[items.index(s)][0] if ok else None


def _info(text):
    from PySide import QtGui

    import FreeCADGui as Gui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    W.QMessageBox.information(Gui.getMainWindow(), tr("草图", "Sketch"), text)


ASK.update(kind=_ask_kind, info=_info)


def _highlight(sk, issues):
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    for it in issues:
        for g in it["geo"]:
            try:
                Gui.Selection.addSelection(sk, "Edge{}".format(g + 1))
            except Exception:
                pass


class CheckCommand:
    def GetResources(self):
        return {"MenuText": tr("检查草图", "Check Sketch for Feature"),
                "ToolTip": tr("按要做的特征（拉伸、旋转、扫描）查开口、重叠、自相交、零长度线，问题处选中",
                              "Check the sketch for open ends, overlaps, self-intersections and zero-length edges")}

    def IsActive(self):
        return _sketch() is not None

    def Activated(self):
        sk = _sketch()
        kind = ASK["kind"]()
        if not kind:
            return
        issues = check(sk, kind)
        if FreeCAD.GuiUp:
            _highlight(sk, issues)
        ASK["info"](report(issues))
        return issues


class RepairCommand:
    def GetResources(self):
        return {"MenuText": tr("修复草图", "Repair Sketch"),
                "ToolTip": tr("删掉零长度线和重复线，补上小于 {} mm 的缺口".format(GAP),
                              "Delete zero-length and duplicate edges, close gaps below {} mm".format(GAP))}

    def IsActive(self):
        return _sketch() is not None

    def Activated(self):
        sk = _sketch()
        sk.Document.openTransaction(tr("修复草图", "Repair Sketch"))
        d = repair(sk)
        sk.Document.commitTransaction()
        ASK["info"](tr("删掉零长度线 {} 条、重复线 {} 条，补上缺口 {} 处",
                       "Removed {} zero-length and {} duplicate edges, closed {} gaps").format(d["zero"], d["dup"], d["gap"]))
        return d
