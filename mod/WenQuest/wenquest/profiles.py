"""型材库（细则-对标SW-6 第 1 步，对标表 8.3）。

两类数据：
1. FreeCAD 自带的 BIM 型材表（Mod/BIM/Presets/profiles.csv，LGPL，随 FreeCAD 发行）：不手抄、不改、不补。
   截面画法和 FreeCAD 的 ArchProfile 一样；表里没有圆角、没有斜翼缘，界面上注明“截面无圆角”。
2. 国标 GB/T 706-2026 热轧型钢（细则-对标SW-24）：从国家标准全文公开系统的原文逐行抄进 profile_data/*.csv，
   工字钢（翼缘内斜 1:6）、斜腿槽钢（1:10）、平行腿槽钢、等边角钢、不等边角钢，带内圆角 r1 和腿端圆角 r2
   （角钢 r2 = t/3，标准截面图注）。截面积对标准表差 < 0.5 %（测试逐行核）。

截面放在型材自己的 XY 平面里，外框中心在原点；Y 向是“高”。
"""

import math
import os

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector

# 表里的截面类 → 类型（中文、英文）；木材、T 型槽铝型材不放（不是焊件用的钢型材）
KINDS = [
    ("H", "工字钢 / H 型钢", "I / H beams"),
    ("U", "槽钢", "Channels"),
    ("L", "角钢", "Angles"),
    ("T", "T 型钢", "Tees"),
    ("RH", "矩形管 / 方管", "Rectangular / square tubes"),
    ("C", "圆管", "Round tubes"),
]
SKIP_CATEGORIES = {"Eurocode timber", "North America Lumber"}
FIELDS = {"H": ("width", "height", "web", "flange"), "U": ("width", "height", "web", "flange"),
          "T": ("width", "height", "web", "flange"), "L": ("width", "height", "thickness"),
          "RH": ("width", "height", "thickness"), "C": ("diameter", "thickness")}

_CACHE = None

GB = "GB/T 706-2026"
# 国标表 → (类型, 分类名, 名字前缀)
GB_TABLES = [("gbt706_2026_A1.csv", "H", GB + " 工字钢", "I"),
             ("gbt706_2026_A2.csv", "U", GB + " 斜腿槽钢", "["),
             ("gbt706_2026_A3.csv", "U", GB + " 平行腿槽钢", "PC"),
             ("gbt706_2026_A4.csv", "L", GB + " 等边角钢", "∠"),
             ("gbt706_2026_A5.csv", "L", GB + " 不等边角钢", "∠")]


def gb_load():
    out = []
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profile_data")
    for fn, cls, cat, pre in GB_TABLES:
        lines = [x for x in open(os.path.join(here, fn), encoding="utf-8") if x.strip() and not x.startswith("#")]
        keys = lines[0].strip().split(",")
        for line in lines[1:]:
            f = dict(zip(keys, line.strip().split(",")))
            d = {k: float(v) for k, v in f.items() if k != "spec" and v != ""}
            table = fn[-6:-4]
            if table == "A1":
                name, dims = pre + f["spec"], {"width": d["B"], "height": d["H"], "web": d["tw"], "flange": d["tf"],
                                                "r1": d["r1"], "r2": d["r2"], "slope": 1 / 6.0}
            elif table == "A2":
                name, dims = pre + f["spec"], {"width": d["H"], "height": d["B"], "web": d["tw"], "flange": d["tf"],
                                                "r1": d["r1"], "r2": d["r2"], "slope": 0.1}
            elif table == "A3":
                name, dims = pre + f["spec"], {"width": d["H"], "height": d["B"], "web": d["tw"], "flange": d["tf"],
                                                "r1": d["r"], "r2": 0.0, "slope": 0.0}
            elif table == "A4":
                name = "∠{:g}×{:g}".format(d["B"], d["t"])
                dims = {"width": d["B"], "height": d["B"], "thickness": d["t"], "r1": d["r1"], "r2": d["t"] / 3}
            else:
                name = "∠{:g}×{:g}×{:g}".format(d["BL"], d["BS"], d["t"])
                dims = {"width": d["BS"], "height": d["BL"], "thickness": d["t"], "r1": d["r1"], "r2": d["t"] / 3}
            out.append({"category": cat, "name": name, "cls": cls, "dims": dims, "gb": table,
                        "A_cm2": d["A"], "m_kgm": d.get("m")})
    return out


def csv_path():
    for base in (FreeCAD.getResourceDir(), FreeCAD.getHomePath()):
        p = os.path.join(base, "Mod", "BIM", "Presets", "profiles.csv")
        if os.path.isfile(p):
            return p
    return None


def load():
    """[{category, name, cls, dims{…}}]，照表的顺序。"""
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    out = []
    path = csv_path()
    if path:
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            f = [x.strip() for x in line.split(",")]
            if len(f) < 4 or f[0] in SKIP_CATEGORIES or f[2] not in FIELDS:
                continue
            names = FIELDS[f[2]]
            try:
                vals = [float(x) for x in f[3:3 + len(names)]]
            except ValueError:
                continue
            if len(vals) != len(names):
                continue
            out.append({"category": f[0], "name": f[1], "cls": f[2], "dims": dict(zip(names, vals))})
    _CACHE = gb_load() + out
    return out


def kinds():
    have = {p["cls"] for p in load()}
    return [(k, z, e) for k, z, e in KINDS if k in have]


def categories(cls):
    seen = []
    for p in load():
        if p["cls"] == cls and p["category"] not in seen:
            seen.append(p["category"])
    return seen


def sizes(cls, category):
    return [p["name"] for p in load() if p["cls"] == cls and p["category"] == category]


def find(name, category=None):
    for p in load():
        if p["name"] == name and (category is None or p["category"] == category):
            return p
    raise KeyError(name)


def _fillet_poly(pts, radii):
    """多边形 pts（逆 / 顺时针都行），radii[i] > 0 的角倒成相切圆弧 → Part.Face。"""
    import Part

    n = len(pts)
    P = [V(x, y, 0) for x, y in pts]
    segs = []  # 每个角：(进切点, 圆弧中点或 None, 出切点)
    for i in range(n):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        r = radii[i]
        if r <= 0:
            segs.append((b, None, b))
            continue
        u1 = (a - b).normalize()
        u2 = (c - b).normalize()
        th = math.acos(max(-1.0, min(1.0, u1.dot(u2)))) / 2
        dd = r / math.tan(th)
        bis = (u1 + u2).normalize()
        cen = b + bis * (r / math.sin(th))
        segs.append((b + u1 * dd, cen - bis * r, b + u2 * dd))
    edges = []
    for i in range(n):
        t_in, mid, t_out = segs[i]
        if mid is not None:
            edges.append(Part.Arc(t_in, mid, t_out).toShape())
        nxt = segs[(i + 1) % n][0]
        if (nxt - t_out).Length > 1e-9:
            edges.append(Part.LineSegment(t_out, nxt).toShape())
    return Part.Face(Part.Wire(edges))


def gb_face(p):
    """国标型钢截面：外框中心在原点，摆法同 BIM 表的同类（工字钢翼缘水平；槽钢腹板在下、两腿朝上；角钢竖腿在左）。"""
    d, c = p["dims"], p["cls"]
    W, H = d["width"], d["height"]
    w, h = W / 2, H / 2
    if c == "H":  # 工字钢：翼缘内斜 1:6，平均腿厚 tf 量在 (B − tw)/4 处（腿伸出部分中点）
        tw, tf, s = d["web"], d["flange"], d["slope"]
        xm = (W + tw) / 4  # 量厚处的 x
        def yin(x):  # 上翼缘内面的 y（越靠腹板越厚）
            return h - tf - (xm - x) * s
        q = [(w, h), (-w, h), (-w, yin(w)), (-tw / 2, yin(tw / 2)), (-tw / 2, -yin(tw / 2)), (-w, -yin(w)),
             (-w, -h), (w, -h), (w, -yin(w)), (tw / 2, -yin(tw / 2)), (tw / 2, yin(tw / 2)), (w, yin(w))]
        r1, r2 = d["r1"], d["r2"]
        return _fillet_poly(q, [0, 0, r2, r1, r1, r2, 0, 0, r2, r1, r1, r2])
    if c == "U":  # 槽钢：腹板沿 x（长 = 高度 H）在下，两腿朝上（腿宽 B）；斜腿 1:10，tf 量在 (B − tw)/2 处
        tw, tf, s = d["web"], d["flange"], d["slope"]
        ym = -h + tw + (H - tw) / 2  # 量厚处
        def xin(y):  # 右腿内面的 x（越靠腹板越厚）
            return w - tf - (ym - y) * s
        q = [(-w, -h), (w, -h), (w, h), (xin(h), h), (xin(-h + tw), -h + tw), (-xin(-h + tw), -h + tw),
             (-xin(h), h), (-w, h)]
        r1, r2 = d["r1"], d["r2"]
        return _fillet_poly(q, [0, 0, 0, r2, r1, r1, r2, 0])
    if c == "L":  # 角钢：竖腿在左（高 = 长边），横腿在下；内角 r1，两腿端内侧 r2
        t = d["thickness"]
        q = [(-w, h), (-w, -h), (w, -h), (w, -h + t), (-w + t, -h + t), (-w + t, h)]
        r1, r2 = d["r1"], d["r2"]
        return _fillet_poly(q, [0, 0, 0, r2, r1, r2])
    raise ValueError(c)


def face(p):
    """截面（Part.Face），外框中心在原点。BIM 表画法同 FreeCAD ArchProfile；国标型钢见 gb_face。"""
    import Part

    if p.get("gb"):
        return gb_face(p)
    d, c = p["dims"], p["cls"]
    if c == "C":
        R = d["diameter"] / 2
        outer = Part.Face(Part.Wire(Part.makeCircle(R)))
        inner = Part.Face(Part.Wire(Part.makeCircle(R - d["thickness"])))
        return outer.cut(inner).Faces[0]
    W, H = d["width"], d["height"]
    w, h = W / 2, H / 2
    if c == "RH":
        t = d["thickness"]
        o = Part.Face(Part.makePolygon([V(-w, -h, 0), V(w, -h, 0), V(w, h, 0), V(-w, h, 0), V(-w, -h, 0)]))
        i = Part.Face(Part.makePolygon([V(-w + t, -h + t, 0), V(w - t, -h + t, 0), V(w - t, h - t, 0),
                                        V(-w + t, h - t, 0), V(-w + t, -h + t, 0)]))
        return o.cut(i).Faces[0]
    if c == "H":
        tw, tf = d["web"], d["flange"]
        pts = [(-w, -h), (w, -h), (w, -h + tf), (tw / 2, -h + tf), (tw / 2, h - tf), (w, h - tf), (w, h), (-w, h),
               (-w, h - tf), (-tw / 2, h - tf), (-tw / 2, -h + tf), (-w, -h + tf)]
    elif c == "U":  # ArchProfile：宽（腹板）在下，厚 = web；两翼竖着，厚 = flange
        tw, tf = d["web"], d["flange"]
        pts = [(-w, -h), (w, -h), (w, h), (w - tf, h), (w - tf, tw - h), (-w + tf, tw - h), (-w + tf, h), (-w, h)]
    elif c == "L":
        t = d["thickness"]
        pts = [(-w, h), (-w, -h), (w, -h), (w, -h + t), (-w + t, -h + t), (-w + t, h)]
    elif c == "T":
        tw, tf = d["web"], d["flange"]
        pts = [(tw / 2, -h), (tw / 2, h - tf), (w, h - tf), (w, h), (-w, h), (-w, h - tf), (-tw / 2, h - tf),
               (-tw / 2, -h)]
    else:
        raise ValueError(c)
    vs = [V(x, y, 0) for x, y in pts]
    return Part.Face(Part.makePolygon(vs + [vs[0]]))


def area(p):
    return face(p).Area


def label(p):
    if p.get("gb"):
        return "{}（{}）".format(p["name"], GB)
    return "{}（{}）".format(p["name"], tr("截面无圆角", "no fillets"))


def kind_name(cls):
    for k, z, e in KINDS:
        if k == cls:
            return tr(z, e)
    return cls


def math_area(p):
    """手算截面积（测试对照用；和 face() 是两条独立的路）。国标型钢：GB/T 706-2026 表 5 的公式
    （平行腿槽钢表 5 印的是 1.57r²，但标准表 A.3 的截面积按两个内圆角 2(1 − π/4)r² ≈ 0.43r² 算，这里照表 A.3）。"""
    d, c = p["dims"], p["cls"]
    if p.get("gb"):
        g = p["gb"]
        if g in ("A1", "A2"):
            H, B = (d["height"], d["width"]) if g == "A1" else (d["width"], d["height"])
            k = 0.577 if g == "A1" else 0.339
            return H * d["web"] + 2 * d["flange"] * (B - d["web"]) + k * (d["r1"] ** 2 - d["r2"] ** 2)
        if g == "A3":
            return d["width"] * d["web"] + 2 * d["flange"] * (d["height"] - d["web"]) + 2 * (1 - math.pi / 4) * d["r1"] ** 2
        t = d["thickness"]
        return t * (d["width"] + d["height"] - t) + 0.215 * (d["r1"] ** 2 - 2 * d["r2"] ** 2)
    if c == "C":
        return math.pi / 4 * (d["diameter"] ** 2 - (d["diameter"] - 2 * d["thickness"]) ** 2)
    if c == "RH":
        t = d["thickness"]
        return d["width"] * d["height"] - (d["width"] - 2 * t) * (d["height"] - 2 * t)
    if c == "H":
        return 2 * d["width"] * d["flange"] + (d["height"] - 2 * d["flange"]) * d["web"]
    if c == "U":
        return d["width"] * d["web"] + 2 * (d["height"] - d["web"]) * d["flange"]
    if c == "L":
        return d["width"] * d["thickness"] + (d["height"] - d["thickness"]) * d["thickness"]
    if c == "T":
        return d["width"] * d["flange"] + (d["height"] - d["flange"]) * d["web"]
    raise ValueError(c)
