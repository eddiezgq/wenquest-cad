"""评估：检查、拔模分析、厚度分析、底切分析、对称检查（细则-对标SW-8，对标表 10.1、10.2）。

都是问渠自己算（Part 几何 + numpy），结果只在视图里另挂一层上色（用第七轮 surfeval 的那一层），不改模型；
每个分析同时给出“按面”的结果表，可以导出成 CSV。
"""

import csv
import math

import FreeCAD

from . import surfeval
from .i18n import tr

V = FreeCAD.Vector
EPS_ANG = 1e-7  # 度
DEFLECTION = 0.5

GREEN, RED, YELLOW, PURPLE, BLUE, GRAY = (0.1, 0.75, 0.2), (0.9, 0.1, 0.1), (0.95, 0.8, 0.1), (0.6, 0.2, 0.8), \
    (0.15, 0.35, 0.95), (0.7, 0.7, 0.7)


# ---------------------------------------------------------------- 公用：面 → 网格（带面号、法向）
def face_mesh(shape, deflection=DEFLECTION):
    """{points, tris, face_of (每个顶点属于第几面，0 起), normals}。"""
    pts, tris, fo, nors = [], [], [], []
    for i, f in enumerate(shape.Faces):
        p, t = surfeval.mesh(f, deflection)
        base = len(pts)
        pts += p
        tris += [(a + base, b + base, c + base) for a, b, c in t]
        fo += [i] * len(p)
        nors += [_normal(f, q) for q in p]
    return {"points": pts, "tris": tris, "face_of": fo, "normals": nors}


def _normal(f, p):
    try:
        return surfeval.normal(f, p)
    except Exception:  # 奇点（锥顶等）：取面中间的法向
        u0, u1, v0, v1 = f.ParameterRange
        return f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)


# ---------------------------------------------------------------- 10.1 检查
def min_radius(face, n=7):
    """面上最小曲率半径（取 n × n 个参数点里 |主曲率| 最大的）；平面返回 None。"""
    t = face.Surface.TypeId
    if t == "Part::GeomPlane":
        return None
    if t in ("Part::GeomCylinder", "Part::GeomSphere"):
        return face.Surface.Radius
    u0, u1, v0, v1 = face.ParameterRange
    kmax = 0.0
    s = face.Surface
    for i in range(n):
        for j in range(n):
            u = u0 + (u1 - u0) * i / (n - 1)
            v = v0 + (v1 - v0) * j / (n - 1)
            try:
                a, b = surfeval._curv(s, face, u, v)
            except Exception:
                continue
            kmax = max(kmax, abs(a), abs(b))
    return 1.0 / kmax if kmax > 1e-12 else None


def _degenerated(e):
    return bool(getattr(e, "Degenerated", False)) or e.Length < 1e-12


def _is_seam(e, f, delta=1e-4):
    """只属于一张面的边是不是这张面自己的接缝（圆柱、球的那条缝）：边两侧都还在面上。"""
    import Part

    try:
        u = (e.FirstParameter + e.LastParameter) / 2
        m = e.valueAt(u)
        t = e.tangentAt(u)
        uv = f.Surface.parameter(m)
        n = f.normalAt(*uv)
        side = t.cross(n)
        if side.Length < 1e-12:
            return False
        side.normalize()
        return all(f.distToShape(Part.Vertex(m + side * (delta * k)))[0] < 1e-6 for k in (1, -1))
    except Exception:
        return False


def free_edges(shape):
    """只属于一张面的边（实体、壳都适用；不算面自己的接缝和退化边）。"""
    import Part

    out = []
    for i, e in enumerate(shape.Edges):
        if _degenerated(e):
            continue
        anc = shape.ancestorsOfType(e, Part.Face)
        if len(anc) < 2 and not (anc and _is_seam(e, anc[0])):
            out.append((i, e))
    return out


def check(shape, short=0.1):
    """检查：返回 [(类别键, 中文, 英文, 子元素名 或 '', 数值 或 None, 说明)]，没问题的类别写一行“0”。"""
    rows = []
    # 不合法：整体、各面、各边
    bad = []
    for i, f in enumerate(shape.Faces):
        if not f.isValid():
            bad.append(("Face%d" % (i + 1), tr("面不合法", "invalid face")))
    for i, e in enumerate(shape.Edges):
        if not e.isValid():
            bad.append(("Edge%d" % (i + 1), tr("边不合法", "invalid edge")))
    if not shape.isValid() and not bad:
        bad.append(("", tr("形状不合法", "invalid shape")))
    rows += [("invalid", sub, None, msg) for sub, msg in bad] or [("invalid", "", 0, "")]
    # 自相交 / 布尔检查（FreeCAD 的 check(True)：OCC BRepCheck + 布尔检查）
    msgs = []
    try:
        shape.check(True)
    except Exception as ex:  # noqa: BLE001 — check 用抛异常报问题
        msgs = [m.strip() for m in str(ex).splitlines() if m.strip()]
    selfx = [m for m in msgs if "intersect" in m.lower()]
    rows += [("selfint", "", None, m) for m in selfx] or [("selfint", "", 0, "")]
    other = [m for m in msgs if m not in selfx]
    rows += [("other", "", None, m) for m in other]
    # 开放边
    fe = free_edges(shape)
    if fe:
        total = sum(e.Length for _i, e in fe)
        for i, e in fe:
            rows.append(("open", "Edge%d" % (i + 1), e.Length, tr("开放边，共 {} 条、总长 {:.6g}", "open edge, {} in all, total {:.6g}")
                         .format(len(fe), total)))
    else:
        rows.append(("open", "", 0, ""))
    pieces = (shape.Solids or shape.Shells or shape.Faces) if shape.ShapeType == "Compound" else []
    if len(pieces) > 1:
        gap = max(min(a.distToShape(b)[0] for j, b in enumerate(pieces) if j != i) for i, a in enumerate(pieces))
        rows.append(("gap", "", gap, tr("分成 {} 块，没缝上，缝隙最大 {:.6g} mm", "{} separate pieces, max gap {:.6g} mm")
                     .format(len(pieces), gap)))
    # 最短边
    real = [(i, e) for i, e in enumerate(shape.Edges) if not _degenerated(e)]
    if real:
        i, e = min(real, key=lambda x: x[1].Length)
        rows.append(("short", "Edge%d" % (i + 1), e.Length,
                     tr("最短边（短于 {} 算问题）", "shortest edge (problem below {})").format(short)))
    # 最小曲率半径
    best = None
    for i, f in enumerate(shape.Faces):
        r = min_radius(f)
        if r is not None and (best is None or r < best[1]):
            best = (i, r)
    if best is not None:
        rows.append(("radius", "Face%d" % (best[0] + 1), best[1], tr("最小曲率半径", "minimum radius of curvature")))
    return rows


KIND_NAMES = {"invalid": ("不合法", "Invalid"), "selfint": ("自相交", "Self-intersection"),
              "other": ("其他问题", "Other"), "open": ("开放边", "Open edges"), "gap": ("缝隙", "Gap"),
              "short": ("最短边", "Shortest edge"), "radius": ("最小曲率半径", "Min radius")}


def problems(rows, short=0.1):
    """真正的问题行（不含“0”行、最短边不短、最小半径）。"""
    out = []
    for r in rows:
        k, _sub, val, _msg = r
        if k in ("invalid", "selfint", "other", "open", "gap") and val != 0:
            out.append(r)
        elif k == "short" and val is not None and val < short:
            out.append(r)
    return out


# ---------------------------------------------------------------- 10.2 拔模
def draft_angle(n, d):
    """拔模角（度）= 90° − ∠(n, d)。"""
    c = max(-1.0, min(1.0, n.dot(d) / (n.Length * d.Length)))
    return 90.0 - math.degrees(math.acos(c))


DRAFT_CLASSES = [("positive", GREEN, "正拔模", "Positive draft"), ("negative", RED, "负拔模", "Negative draft"),
                 ("requires", YELLOW, "拔模不够", "Requires draft"), ("straddle", PURPLE, "跨立面", "Straddle")]


def draft_class(lo, hi, req):
    if lo < -EPS_ANG and hi > EPS_ANG and (hi >= req - EPS_ANG or lo <= -req + EPS_ANG):
        return "straddle"
    if lo >= req - EPS_ANG:
        return "positive"
    if hi <= -req + EPS_ANG:
        return "negative"
    return "requires"


def draft_analysis(shape, d, req=1.0, deflection=DEFLECTION):
    d = V(d).normalize()
    m = face_mesh(shape, deflection)
    ang = [draft_angle(n, d) for n in m["normals"]]
    faces = []
    for i, f in enumerate(shape.Faces):
        a = [ang[k] for k, fi in enumerate(m["face_of"]) if fi == i]
        # 面上再取参数网格点（顶点只在边界上的平面 / 柱面也算准）
        a += [draft_angle(f.normalAt(u, v), d) for u, v in _uv_grid(f)]
        faces.append({"face": "Face%d" % (i + 1), "class": draft_class(min(a), max(a), req), "min": min(a), "max": max(a)})
    col = dict((k, c) for k, c, _z, _e in DRAFT_CLASSES)
    m["colors"] = [col[faces[fi]["class"]] for fi in m["face_of"]]
    m["faces"] = faces
    return m


def _uv_grid(f, n=5):
    u0, u1, v0, v1 = f.ParameterRange
    out = []
    for i in range(n):
        for j in range(n):
            u = u0 + (u1 - u0) * (i + 0.5) / n
            v = v0 + (v1 - v0) * (j + 0.5) / n
            try:
                if f.isPartOfDomain(u, v):
                    out.append((u, v))
            except Exception:
                out.append((u, v))
    return out


# ---------------------------------------------------------------- 射线（numpy，Möller–Trumbore）
class Rays:
    def __init__(self, shape, deflection=0.2):
        import numpy as np

        pts, tris = shape.tessellate(deflection)
        P = np.array([(p.x, p.y, p.z) for p in pts], dtype=float)
        T = np.array(tris, dtype=int)
        self.v0, self.v1, self.v2 = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
        self.e1, self.e2 = self.v1 - self.v0, self.v2 - self.v0
        self.np = np

    def hit(self, o, d, tmin=1e-6):
        """射线 o + t·d（t > tmin）碰到网格的最近 t；没碰到返回 None。"""
        np = self.np
        o = np.array((o.x, o.y, o.z))
        d = np.array((d.x, d.y, d.z))
        h = np.cross(d, self.e2)
        a = np.einsum("ij,ij->i", self.e1, h)
        ok = np.abs(a) > 1e-14
        f = np.zeros_like(a)
        f[ok] = 1.0 / a[ok]
        s = o - self.v0
        u = f * np.einsum("ij,ij->i", s, h)
        q = np.cross(s, self.e1)
        v = f * (q @ d)
        t = f * np.einsum("ij,ij->i", self.e2, q)
        tol = 1e-9
        m = ok & (u >= -tol) & (v >= -tol) & (u + v <= 1 + tol) & (t > tmin)
        if not m.any():
            return None
        return float(t[m].min())


def _refine(shape, p, dirv, t, it=3):
    """网格上量到的 t 落回真实几何：找离 p + t·dir 最近的面，沿射线迭代到面上。"""
    import Part

    for _ in range(it):
        x = p + dirv * t
        dmin, best = None, None
        for f in shape.Faces:
            dd, pairs, _info = f.distToShape(Part.Vertex(x))
            if dmin is None or dd < dmin:
                dmin, best = dd, pairs[0][0]
        t2 = (best - p).dot(dirv)
        if abs(t2 - t) < 1e-12:
            break
        t = t2
    return t


# ---------------------------------------------------------------- 10.2 厚度
def thickness_at(rays, shape, p, n, exact=True):
    """面上一点沿法向反方向射进实体，到对面的距离。"""
    dirv = V(-n.x, -n.y, -n.z)
    t = rays.hit(p + dirv * 1e-6, dirv)
    if t is None:
        return None
    t += 1e-6
    return _refine(shape, p, dirv, t) if exact else t


def thickness_analysis(shape, tmin=1.0, deflection=DEFLECTION, exact=True):
    m = face_mesh(shape, deflection)
    rays = Rays(shape)
    vals = [thickness_at(rays, shape, p, n, exact) for p, n in zip(m["points"], m["normals"])]
    good = [v for v in vals if v is not None]
    lo, hi = (min(good), max(good)) if good else (None, None)
    cols = []
    for v in vals:
        if v is None:
            cols.append(GRAY)
        elif v < tmin - 1e-9:
            cols.append(RED)
        else:
            t = 0.5 if hi - lo < 1e-12 else (v - lo) / (hi - lo)
            cols.append(surfeval.colormap(0.0 + 0.7 * (1 - t)))  # 厚的蓝、越薄越偏黄；红只留给“薄于最小厚度”
    faces = []
    for i in range(len(shape.Faces)):
        fv = [vals[k] for k, fi in enumerate(m["face_of"]) if fi == i and vals[k] is not None]
        faces.append({"face": "Face%d" % (i + 1), "min": min(fv) if fv else None, "max": max(fv) if fv else None,
                      "thin": bool(fv) and min(fv) < tmin - 1e-9})
    m.update(values=vals, colors=cols, lo=lo, hi=hi, faces=faces, tmin=tmin)
    return m


# ---------------------------------------------------------------- 10.2 底切
UNDERCUT_CLASSES = [("free", GREEN, "不是底切", "No undercut"), ("dir1", BLUE, "只能从上方看到", "Visible from direction only"),
                    ("dir2", YELLOW, "只能从下方看到", "Visible from opposite only"),
                    ("undercut", RED, "底切（上下都看不到）", "Undercut (occluded both ways)")]


def visible(rays, p, n, d, eps=1e-3):
    """从 d 方向能不能看到这一点：面朝着 d（或和 d 平行），且沿 d 射出去不碰零件。"""
    if n.dot(d) < -1e-9:
        return False
    return rays.hit(p + n * eps, d) is None


def undercut_at(rays, p, n, d):
    up, down = visible(rays, p, n, d), visible(rays, p, n, V(-d.x, -d.y, -d.z))
    if up and down:
        return "free"
    if up:
        return "dir1"
    if down:
        return "dir2"
    return "undercut"


def undercut_analysis(shape, d, deflection=DEFLECTION, grid=8):
    d = V(d).normalize()
    m = face_mesh(shape, deflection)
    rays = Rays(shape)
    cls = [undercut_at(rays, p, n, d) for p, n in zip(m["points"], m["normals"])]
    col = dict((k, c) for k, c, _z, _e in UNDERCUT_CLASSES)
    m["colors"] = [col[c] for c in cls]
    m["classes"] = cls
    faces = []
    for i, f in enumerate(shape.Faces):
        uv = _uv_grid(f, grid)
        cs = [undercut_at(rays, f.valueAt(u, v), f.normalAt(u, v), d) for u, v in uv]
        frac = sum(1 for c in cs if c == "undercut") / len(cs) if cs else 0.0
        faces.append({"face": "Face%d" % (i + 1), "undercut": frac})
    m["faces"] = faces
    return m


# ---------------------------------------------------------------- 10.2 对称
SYM_CLASSES = [("symmetric", GREEN, "对称", "Symmetric"), ("asymmetric", RED, "不对称", "Asymmetric"),
               ("unique", YELLOW, "只有一边有", "Unique")]


def _samples(f, n=4):
    pts = [v.Point for v in f.Vertexes]
    pts += [f.valueAt(u, v) for u, v in _uv_grid(f, n)]
    return pts


def _same(a, b, tol=1e-6):
    import Part

    if a.Surface.TypeId != b.Surface.TypeId or abs(a.Area - b.Area) > tol * max(1.0, a.Area):
        return False
    return all(b.distToShape(Part.Vertex(p))[0] < tol for p in _samples(a)) and \
        all(a.distToShape(Part.Vertex(p))[0] < tol for p in _samples(b))


def symmetry_check(shape, base, normal, deflection=DEFLECTION):
    normal = V(normal).normalize()
    faces = []
    for i, f in enumerate(shape.Faces):
        mf = f.mirror(V(base), normal)
        cls = "unique"
        if any(_same(mf, g) for g in shape.Faces):
            cls = "symmetric"
        else:
            c = mf.CenterOfMass
            r = 0.25 * mf.BoundBox.DiagonalLength
            if any(g.Surface.TypeId == mf.Surface.TypeId and (g.CenterOfMass - c).Length <= r for g in shape.Faces):
                cls = "asymmetric"
        faces.append({"face": "Face%d" % (i + 1), "class": cls})
    m = face_mesh(shape, deflection)
    col = dict((k, c) for k, c, _z, _e in SYM_CLASSES)
    m["colors"] = [col[faces[fi]["class"]] for fi in m["face_of"]]
    m["faces"] = faces
    return m


# ---------------------------------------------------------------- 导出、显示
def export_csv(path, faces):
    keys = list(faces[0].keys()) if faces else ["face"]
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in faces:
            w.writerow(r)
    return path


def _ask_save():
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    p, _f = W.QFileDialog.getSaveFileName(Gui.getMainWindow(), tr("导出表格", "Export table"), "", "CSV (*.csv)")
    return p or None


ASK_SAVE = {"fn": _ask_save}


def show(obj, mode, data, title, items):
    def export():
        p = ASK_SAVE["fn"]()
        if p:
            export_csv(p, data["faces"])

    return surfeval.show(obj, None, mode, data=data, legend=(title, items), export=export)


def legend_for(classes, data):
    counts = {}
    for f in data["faces"]:
        counts[f.get("class")] = counts.get(f.get("class"), 0) + 1
    return [(c, "{}：{} 面".format(tr(z, e), counts.get(k, 0))) for k, c, z, e in classes]


def show_draft(obj, d, req):
    data = draft_analysis(obj.Shape, d, req)
    title = tr("拔模分析（要求 {}°）", "Draft analysis (≥ {}°)").format(req)
    return show(obj, "draft", data, title, legend_for(DRAFT_CLASSES, data))


def show_thickness(obj, tmin):
    data = thickness_analysis(obj.Shape, tmin)
    items = [(RED, tr("薄于 {} mm", "thinner than {} mm").format(tmin)),
             (surfeval.colormap(0.7), tr("最薄 {:.6g} mm", "min {:.6g} mm").format(data["lo"] or 0)),
             (surfeval.colormap(0.0), tr("最厚 {:.6g} mm", "max {:.6g} mm").format(data["hi"] or 0))]
    return show(obj, "thickness", data, tr("厚度分析", "Thickness analysis"), items)


def show_undercut(obj, d):
    data = undercut_analysis(obj.Shape, d)
    n = sum(1 for f in data["faces"] if f["undercut"] > 0)
    items = [(c, tr(z, e)) for _k, c, z, e in UNDERCUT_CLASSES] + [(GRAY, tr("有底切的面：{}", "faces with undercut: {}").format(n))]
    return show(obj, "undercut", data, tr("底切分析", "Undercut analysis"), items)


def show_symmetry(obj, base, normal):
    data = symmetry_check(obj.Shape, base, normal)
    return show(obj, "symmetry", data, tr("对称检查", "Symmetry check"), legend_for(SYM_CLASSES, data))


# ---------------------------------------------------------------- 命令
DIRS = [("+Z", V(0, 0, 1)), ("-Z", V(0, 0, -1)), ("+X", V(1, 0, 0)), ("-X", V(-1, 0, 0)), ("+Y", V(0, 1, 0)),
        ("-Y", V(0, -1, 0))]


def _sel():
    import FreeCADGui as Gui

    return Gui.Selection.getSelectionEx()


def _target():
    for s in _sel():
        o = s.Object
        if hasattr(o, "Shape") and o.Shape.Faces and o.TypeId != "Sketcher::SketchObject":
            return o
    return None


def picked_direction():
    """选中的平面（法向）或直线边（方向）；没选就是 None。"""
    for s in _sel():
        for n, sub in zip(s.SubElementNames, s.SubObjects):
            if n.startswith("Face") and sub.Surface.TypeId == "Part::GeomPlane":
                return sub.normalAt(0, 0), sub.CenterOfMass
            if n.startswith("Edge") and sub.Curve.TypeId == "Part::GeomLine":
                return (sub.Vertexes[-1].Point - sub.Vertexes[0].Point).normalize(), sub.Vertexes[0].Point
    return None


def _ask_form(title, fields):
    """fields: [(键, 标签, 类型 'dir'|'num', 默认)] → {键: 值} 或 None。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    dlg = W.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = W.QFormLayout(dlg)
    ws = {}
    for k, label, typ, dflt in fields:
        if typ == "dir":
            w = W.QComboBox()
            w.addItems(dflt)
        else:
            w = W.QDoubleSpinBox()
            w.setDecimals(3)
            w.setRange(0.0, 1e6)
            w.setValue(dflt)
        ws[k] = (typ, w)
        lay.addRow(label, w)
    bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    if not dlg.exec_() if hasattr(dlg, "exec_") else not dlg.exec():
        return None
    return {k: (w.currentIndex() if t == "dir" else w.value()) for k, (t, w) in ws.items()}


ASK = {"form": _ask_form}


def _dir_choices():
    pick = picked_direction()
    items = ([tr("选中的面 / 边", "Selected face / edge")] if pick else []) + [n for n, _v in DIRS]
    return items, pick


def _dir_from(idx, pick):
    if pick:
        if idx == 0:
            return pick[0]
        idx -= 1
    return DIRS[idx][1]


class _ACmd:
    MODE = ZH = EN = TIP_ZH = TIP_EN = ICON = ""

    def GetResources(self):
        r = {"MenuText": tr(self.ZH, self.EN), "ToolTip": tr(self.TIP_ZH, self.TIP_EN)}
        if self.ICON:
            r["Pixmap"] = surfeval.icon(self.ICON)
        return r

    def IsActive(self):
        import FreeCADGui as Gui

        return Gui.ActiveDocument is not None and (bool(surfeval.active(self.MODE)) or _target() is not None)

    def Activated(self):
        if surfeval.active(self.MODE):
            surfeval.hide_all(self.MODE)
            return None
        o = _target()
        return self.run(o) if o is not None else None


class DraftCmd(_ACmd):
    MODE, ZH, EN, ICON = "draft", "拔模分析", "Draft Analysis", "WQ_DraftAnalysis"
    TIP_ZH = "选零件（可再选一个平面或一条直边当拔模方向）：按拔模角给面分颜色；再点一次关掉"
    TIP_EN = "Color faces by draft angle; click again to turn off"

    def run(self, o):
        items, pick = _dir_choices()
        r = ASK["form"](tr(self.ZH, self.EN), [("dir", tr("拔模方向", "Pull direction"), "dir", items),
                                               ("angle", tr("要求的拔模角（°）", "Required draft (°)"), "num", 1.0)])
        return show_draft(o, _dir_from(r["dir"], pick), r["angle"]) if r else None


class ThicknessCmd(_ACmd):
    MODE, ZH, EN, ICON = "thickness", "厚度分析", "Thickness Analysis", "WQ_ThicknessAnalysis"
    TIP_ZH = "选零件：按壁厚上色，薄于“最小厚度”的标红；再点一次关掉"
    TIP_EN = "Color by wall thickness, red below the minimum; click again to turn off"

    def run(self, o):
        r = ASK["form"](tr(self.ZH, self.EN), [("tmin", tr("最小厚度（mm）", "Minimum thickness (mm)"), "num", 1.0)])
        return show_thickness(o, r["tmin"]) if r else None


class UndercutCmd(_ACmd):
    MODE, ZH, EN, ICON = "undercut", "底切分析", "Undercut Analysis", "WQ_UndercutAnalysis"
    TIP_ZH = "选零件（可再选平面或直边当开模方向）：上下两个方向都看不到的面标红；再点一次关掉"
    TIP_EN = "Faces hidden from both pull directions are undercuts; click again to turn off"

    def run(self, o):
        items, pick = _dir_choices()
        r = ASK["form"](tr(self.ZH, self.EN), [("dir", tr("开模方向", "Pull direction"), "dir", items)])
        return show_undercut(o, _dir_from(r["dir"], pick)) if r else None


SYM_PLANES = [("YZ", V(1, 0, 0)), ("XZ", V(0, 1, 0)), ("XY", V(0, 0, 1))]


class SymmetryCmd(_ACmd):
    MODE, ZH, EN, ICON = "symmetry", "对称检查", "Symmetry Check", "WQ_SymmetryCheck"
    TIP_ZH = "选零件（可再选一个平面当对称面）：面分对称、不对称、只有一边有；再点一次关掉"
    TIP_EN = "Symmetric / asymmetric / unique faces about a plane; click again to turn off"

    def run(self, o):
        pick = picked_direction()
        items = ([tr("选中的平面", "Selected plane")] if pick else []) + [n for n, _v in SYM_PLANES]
        r = ASK["form"](tr(self.ZH, self.EN), [("plane", tr("对称面", "Plane"), "dir", items)])
        if not r:
            return None
        i = r["plane"]
        if pick and i == 0:
            return show_symmetry(o, pick[1], pick[0])
        return show_symmetry(o, V(0, 0, 0), SYM_PLANES[i - (1 if pick else 0)][1])


# ---------------------------------------------------------------- 检查：表格面板
_CHECK = {"panel": None}


def check_panel(obj, rows, short):
    """检查结果表（停靠在左边）：点一行在 3D 里选中那个面 / 边。"""
    import FreeCADGui as Gui
    from PySide import QtCore, QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    mw = Gui.getMainWindow()
    old = _CHECK["panel"]
    if old is not None:
        try:
            old.close()
            old.deleteLater()
        except Exception:
            pass
    dock = W.QDockWidget(tr("检查", "Check"), mw)
    dock.setObjectName("WQ_CheckPanel")
    tab = W.QTableWidget(len(rows), 4)
    tab.setObjectName("WQ_CheckTable")
    tab.setHorizontalHeaderLabels([tr("项目", "Item"), tr("位置", "Where"), tr("数值", "Value"), tr("说明", "Note")])
    bad = {id(r) for r in problems(rows, short)}
    for i, r in enumerate(rows):
        k, sub, val, msg = r
        cells = [tr(*KIND_NAMES[k]), sub, "" if val is None else "{:.6g}".format(val), msg]
        for j, c in enumerate(cells):
            it = W.QTableWidgetItem(c)
            if id(r) in bad:
                it.setForeground(QtGui.QColor(200, 20, 20))
            tab.setItem(i, j, it)
    tab.resizeColumnsToContents()

    def pick(row, _col):
        sub = rows[row][1]
        Gui.Selection.clearSelection()
        if sub:
            Gui.Selection.addSelection(obj.Document.Name, obj.Name, sub)

    tab.cellClicked.connect(pick)
    dock.setWidget(tab)
    mw.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)
    # 浮在视图左下角，够大能看全一张表（可以拖回停靠区）
    dock.setFloating(True)
    w = min(640, max(480, tab.horizontalHeader().length() + 40))
    h = min(420, 60 + 30 * (len(rows) + 1))
    g = mw.geometry()
    dock.setGeometry(g.x() + 280, g.y() + g.height() - h - 80, w, h)
    dock.show()
    dock.rows, dock.table, dock.obj = rows, tab, obj
    _CHECK["panel"] = dock
    return dock


class CheckCmd:
    def GetResources(self):
        return {"Pixmap": surfeval.icon("WQ_Check"), "MenuText": tr("检查", "Check"),
                "ToolTip": tr("选零件：列出不合法、自相交、开放边、最短边、最小曲率半径；点一行在模型上选中",
                              "List invalid geometry, self-intersections, open edges, shortest edge, minimum radius")}

    def IsActive(self):
        return _target() is not None

    def Activated(self):
        o = _target()
        r = ASK["form"](tr("检查", "Check"), [("short", tr("短于多少算短边（mm）", "Short edge below (mm)"), "num", 0.1)])
        if not r:
            return None
        return check_panel(o, check(o.Shape, r["short"]), r["short"])


def register():
    import FreeCADGui as Gui

    Gui.addCommand("WQ_Check", CheckCmd())
    Gui.addCommand("WQ_DraftAnalysis", DraftCmd())
    Gui.addCommand("WQ_ThicknessAnalysis", ThicknessCmd())
    Gui.addCommand("WQ_UndercutAnalysis", UndercutCmd())
    Gui.addCommand("WQ_SymmetryCheck", SymmetryCmd())
