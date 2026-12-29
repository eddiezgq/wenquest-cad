"""认轴（细则-对标SW-36）：每段直径和起止、台肩、键槽、铣平面、横孔、轴端孔、退刀槽、倒角、圆角。只读形状，不画图。

位置都是沿轴线量的坐标 t（点乘主轴方向）。part 是 autotol.read() 的结果，kind == "shaft"。
"""

import math

import FreeCAD

from . import autotol
from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-3
GROOVE_W, GROOVE_K = 6.0, 0.3               # 退刀槽、越程槽：不宽于 6 mm，也不宽于直径的 0.3 倍；再宽的是一段轴
HOLLOW = 0.3                                # 内孔通到底、不小于最大直径的 0.3 倍：空心轴，主视图画全剖


def _coaxial(c, m):
    return abs(c["axis"].dot(m["axis"])) > 1 - 1e-9 and (c["p"] - m["p"]).Length < TOL


def _radial(d, ax):
    return d - ax * d.dot(ax)


def _at(e, ax):
    return [q.dot(ax) for q in autotol._points(e, 9)]


def read(part):
    """{"axis", "p", "t0", "t1", "segs", "marks", "grooves", "slots", "cross", "ends", "bores", "hollow", "chamfers", "fillets"}

    segs：[{d, t0, t1, a, b}]，t0/t1 是圆柱面的起止，a/b 是到台肩（标长度用的）；marks：台肩、端面的位置。"""
    m, shape = part["main"], part["shape"]
    ax = m["axis"]
    ts = [t for e in shape.Edges for t in _at(e, ax)]
    lo, hi = min(ts), max(ts)
    cyl = sorted((dict(c) for c in part["cyls"] if not c["hole"] and _coaxial(c, m)), key=lambda c: c["t0"])
    grooves = [c for i, c in enumerate(cyl) if 0 < i < len(cyl) - 1 and c["d"] < min(cyl[i - 1]["d"], cyl[i + 1]["d"]) - TOL
               and c["t1"] - c["t0"] <= min(GROOVE_W, GROOVE_K * c["d"])]
    segs = [c for c in cyl if c not in grooves]
    walls = [p["n"].dot(ax) * p["h"] for p in part["planes"] if abs(p["n"].dot(ax)) > 1 - 1e-9]
    marks = [lo]
    for a, b in zip(segs, segs[1:]):
        g = next((g for g in grooves if a["t1"] - TOL < g["t0"] and g["t1"] < b["t0"] + TOL), None)
        # 台肩在直径变的地方：两段圆柱面之间的平面；有退刀槽的，取大直径那一侧（槽算在小直径那一段里）
        got = [t for t in walls if a["t1"] - TOL <= t <= b["t0"] + TOL]
        if g is not None:
            t = max(got, default=b["t0"]) if b["d"] >= a["d"] else min(got, default=a["t1"])
        else:
            t = got[0] if got else a["t1"] if a["d"] >= b["d"] else b["t0"]       # 没有平面的是锥面：取大头
        marks.append(t)
    marks.append(hi)
    for s, a, b in zip(segs, marks, marks[1:]):
        s["a"], s["b"] = a, b
    out = {"axis": ax, "p": m["p"], "t0": lo, "t1": hi, "segs": segs, "marks": marks, "grooves": grooves}
    for g in grooves:                                     # 槽宽量到两边的台肩
        near = [t for t in walls if g["t0"] - 1.5 < t < g["t1"] + 1.5]
        g["a"], g["b"] = (min(near), max(near)) if len(near) > 1 else (g["t0"], g["t1"])
    out["slots"] = _slots(part, out)
    out["cross"] = [{"d": c["d"], "t": c["p"].dot(ax) if abs(c["axis"].dot(ax)) < 1e-9 else 0.0, "n": c["axis"], "c": c}
                    for c in part["cyls"] if c["hole"] and abs(c["axis"].dot(ax)) < 1e-6]
    inner = [c for c in part["cyls"] if c["hole"] and _coaxial(c, m)]
    out["bores"] = sorted(inner, key=lambda c: c["t0"])
    out["hollow"] = bool(inner) and max(c["d"] for c in inner) >= HOLLOW * m["d"] and _open(inner, lo, hi)
    out["ends"] = [] if out["hollow"] else _ends(inner, lo, hi)
    out["chamfers"], out["fillets"] = _edges(shape, m, out)
    return out


def _open(inner, lo, hi):
    """这些同轴的孔首尾相接，从一头通到另一头"""
    at = lo
    for c in sorted(inner, key=lambda c: c["t0"]):
        if c["t0"] > at + 3.0:                            # 中间隔的是倒角、圆角那点长度就算接着
            return False
        at = max(at, c["t1"])
    return at > hi - 3.0


def _ends(inner, lo, hi):
    """轴端的孔（螺纹孔、中心孔）：[{"side": -1 或 1, "holes": [孔…]}]"""
    out = []
    for side, face in ((-1, lo), (1, hi)):
        hs = [c for c in inner if abs((c["t0"] if side < 0 else c["t1"]) - face) < 0.35 * c["d"] + TOL]
        if hs:
            out.append({"side": side, "holes": hs})
    return out


def seg_at(sh, t):
    return next((s for s in sh["segs"] if s["a"] - TOL <= t <= s["b"] + TOL), None)


def _slots(part, sh):
    """键槽、铣平面：底是和轴线平行、朝外的平面。[{"kind": "key"/"flat", "n", "h"（底到轴心）, "t0", "t1", "w", "seg", "open"}]"""
    ax, p0, shape = sh["axis"], sh["p"], part["shape"]
    side, out = [], []
    for q in part["planes"]:
        if abs(q["n"].dot(ax)) > 1e-6:
            continue
        h = q["h"] - p0.dot(q["n"])
        f = shape.Faces[q["face"] - 1]
        ts = [t for e in f.Edges for t in _at(e, ax)]
        side.append((q["n"], h, min(ts), max(ts)))
    for n, h, a, b in side:
        s = seg_at(sh, (a + b) / 2)
        if s is None or not TOL < h < s["d"] / 2 - TOL:
            continue
        u = ax.cross(n)
        wall = [(abs(k), k) for q, k, c, d in side if abs(abs(q.dot(u)) - 1) < 1e-6 and k < -TOL and min(b, d) - max(a, c) > 0.2 * (b - a)]
        # 两个侧壁的法向都朝槽里（朝着轴心那边），所以离轴心的距离是负的
        if len({round(k, 4) for _a, k in wall}) and len(wall) >= 2:
            w = 2 * wall[0][0]
            out.append({"kind": "key", "n": n, "h": h, "t0": a, "t1": b, "w": w, "seg": s})
        else:
            out.append({"kind": "flat", "n": n, "h": h, "t0": a, "t1": b, "w": 2 * math.sqrt(max((s["d"] / 2) ** 2 - h * h, 0.0)), "seg": s})
    for q in out:
        q["open"] = [abs(q[k] - q["seg"][j]) < TOL or not q["seg"]["a"] < q[k] < q["seg"]["b"] for k, j in (("t0", "a"), ("t1", "b"))]
    return sorted(out, key=lambda q: (q["t0"], q["kind"]))


def same(a, b):
    """两条槽的断面一样（同一段直径、同样的宽和深）"""
    return a["kind"] == b["kind"] and abs(a["w"] - b["w"]) < TOL and abs(a["h"] - b["h"]) < TOL and abs(a["seg"]["d"] - b["seg"]["d"]) < TOL


def _edges(shape, m, sh):
    """倒角 [(C 几, 角度是不是 45°, 所在轴段直径)]、圆角 [(R 几, 所在轴段直径)]；只看和轴线同轴的外面那些"""
    ax, cham, fil = m["axis"], [], []
    for f in shape.Faces:
        s = f.Surface
        if s.TypeId not in ("Part::GeomCone", "Part::GeomToroid"):
            continue
        c = V(s.Center) if s.TypeId == "Part::GeomToroid" else V(s.Apex)
        if abs(abs(V(s.Axis).dot(ax)) - 1) > 1e-6 or _radial(c - m["p"], ax).Length > TOL:
            continue
        pts = [q for e in f.Edges for q in autotol._points(e, 9)]
        ts, rs = [q.dot(ax) for q in pts], [_radial(q - m["p"], ax).Length for q in pts]
        L, R = max(ts) - min(ts), max(rs) - min(rs)
        u0, u1, v0, v1 = f.ParameterRange
        q = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
        if f.normalAt((u0 + u1) / 2, (v0 + v1) / 2).dot(_radial(q - m["p"], ax)) < 0 and s.TypeId == "Part::GeomCone":
            continue                                      # 孔口的倒角
        if s.TypeId == "Part::GeomCone":
            if L <= 3.0 + TOL and R <= 3.0 + TOL:         # 长的是锥面，不是倒角
                cham.append((round(L, 3), abs(L - R) < 1e-3, round(2 * max(rs), 3)))
        elif min(rs) > TOL:
            fil.append((round(s.MinorRadius, 3), round(2 * min(rs), 3)))
    return sorted(set(cham)), sorted(set(fil))


def edge_notes(sh):
    """倒角、圆角写进技术要求：{"chamfer": 一句, "fillet": 一句}，没有的是空。大小不一样的，最多的写“未注”，别的写明在哪一段。"""
    def say(items, whole, part):
        """items：[(写法, 直径)]"""
        sizes = {}
        for t, d in items:
            sizes.setdefault(t, set()).add(d)
        if not sizes:
            return ""
        big = max(sizes, key=lambda t: (len(sizes[t]), t))
        more = [part.format("{:g}".format(d), t) for t in sorted(sizes) if t != big for d in sorted(sizes[t])]
        return tr("；", "; ").join([whole.format(big)] + more) + tr("。", ".")

    return {"chamfer": say([("C{:g}".format(c), d) for c, sq, d in sh["chamfers"] if sq], tr("未注倒角 {}", "Unspecified chamfers {}"), tr("Ø{} 段倒角 {}", "chamfers on Ø{}: {}")),
            "fillet": say([("R{:g}".format(r), d) for r, d in sh["fillets"]], tr("未注圆角 {}", "Unspecified fillets {}"), tr("Ø{} 段根部圆角 {}", "root fillets on Ø{}: {}"))}
