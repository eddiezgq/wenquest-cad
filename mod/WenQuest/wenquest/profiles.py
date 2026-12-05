"""型材库（细则-对标SW-6 第 1 步，对标表 8.3）。

数据只用 FreeCAD 自带的 BIM 型材表（Mod/BIM/Presets/profiles.csv，LGPL，随 FreeCAD 发行）：不手抄、不改、不补。
截面画法和 FreeCAD 的 ArchProfile 一样（表里同一组数，两边画出来一样）；表里没有圆角、没有斜翼缘，
所以截面积、重量比真实型材略大（界面上注明“截面无圆角”）。国标原文拿不到，界面不写 GB（12-04 Eddie）。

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
    _CACHE = out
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


def face(p):
    """截面（Part.Face），外框中心在原点。画法同 FreeCAD ArchProfile。"""
    import Part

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
    return "{}（{}）".format(p["name"], tr("截面无圆角", "no fillets"))


def kind_name(cls):
    for k, z, e in KINDS:
        if k == cls:
            return tr(z, e)
    return cls


def math_area(p):
    """手算截面积（测试对照用；和 face() 是两条独立的路）。"""
    d, c = p["dims"], p["cls"]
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
