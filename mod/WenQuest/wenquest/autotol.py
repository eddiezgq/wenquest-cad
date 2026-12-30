"""公差取值（细则-对标SW-34）：看零件每个尺寸、每个面起什么作用，给出公差、基准、几何公差、粗糙度，写明依据。

只算不画：读形状、孔的规格、装配里的对方，返回一张表；标到图上在 autotolcmd.py。
“设计取值”的那几个存成公司缺省表，和 AI 出的法兰图（freecad-ai-parts assist/part_tolerances.py）同一套，测试锁住两边相等。
没有依据的不给数：列成“请您定”（ask），由人填。
"""

import json
import math
import os

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-4
# 公司缺省表（Eddie 2026-12-28 确认）
DEFAULTS = {"datum_od": "h8", "od": "h11", "bore": "H11", "thick": "±0.1", "clear": "H13", "thread": "6H",
            "flat": "0.03", "parallel": "0.04", "ra": "3.2", "ra_rest": "6.3"}


def path():
    return os.path.join(FreeCAD.getUserAppDataDir(), "WenQuest", "tolerance_defaults.json")


def defaults():
    """公司缺省表：存过的盖在出厂值上；读不出来就用出厂值。"""
    out = dict(DEFAULTS)
    try:
        with open(path(), encoding="utf-8") as f:
            out.update({k: str(v) for k, v in json.load(f).items() if k in DEFAULTS and str(v).strip()})
    except (OSError, ValueError, AttributeError):
        pass
    return out


def save_defaults(values):
    os.makedirs(os.path.dirname(path()), exist_ok=True)
    with open(path(), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in values.items() if k in DEFAULTS}, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- 读形状
def _unit(d):
    d = V(d)
    d.normalize()
    for c in (d.z, d.y, d.x):
        if abs(c) > 1e-9:
            return d if c > 0 else d * -1
    return d


def _points(e, n):
    try:
        return e.discretize(n)
    except Exception:                                      # 退化的边（锥尖、导入件里的坏边）
        return [v.Point for v in e.Vertexes]


def cylinders(shape, least=0.55):
    """整圆柱面，同轴同径的并在一起：[{d, hole, p（轴上离原点最近的点）, axis, t0, t1}]。圆角、圆弧槽那种不满半圈的不要。"""
    out = []
    for f in shape.Faces:
        s = f.Surface
        if s.TypeId != "Part::GeomCylinder":
            continue
        u0, u1, v0, v1 = f.ParameterRange
        ax = _unit(s.Axis)
        c = V(s.Center)
        p = c - ax * c.dot(ax)
        q = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
        r = q - p
        r = r - ax * r.dot(ax)
        ts = [x.dot(ax) for e in f.Edges for x in _points(e, 5)]
        hole = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2).dot(r) < 0
        g = {"d": round(2 * s.Radius, 6), "hole": hole, "p": p, "axis": ax, "t0": min(ts), "t1": max(ts), "area": f.Area}
        for q in [q for q in out if q["hole"] == hole and abs(q["d"] - g["d"]) < TOL and abs(q["axis"].dot(ax)) > 1 - 1e-9 and (q["p"] - p).Length < TOL
                  and q["t0"] < g["t1"] + TOL and g["t0"] < q["t1"] + TOL]:       # 首尾相接才并；箱体前后两面对着的盲孔中间隔着空腔，是两个孔
            out.remove(q)
            g["t0"], g["t1"], g["area"] = min(g["t0"], q["t0"]), max(g["t1"], q["t1"]), g["area"] + q["area"]
        out.append(g)
    # 展开面积够半圈的才算：键槽切掉一条、横孔打穿的轴段也算
    return [g for g in out if g["area"] > least * math.pi * g["d"] * max(g["t1"] - g["t0"], 1e-9)]


def planes(shape):
    """平面：[{face（号，从 1 起）, n（朝外）, h（沿 n 的位置）, area}]"""
    out = []
    for i, f in enumerate(shape.Faces, 1):
        if f.Surface.TypeId == "Part::GeomPlane":
            u0, u1, v0, v1 = f.ParameterRange
            n = V(f.normalAt((u0 + u1) / 2, (v0 + v1) / 2))
            n.normalize()
            out.append({"face": i, "n": n, "h": f.Vertexes[0].Point.dot(n) if f.Vertexes else f.CenterOfMass.dot(n), "area": f.Area})
    return out


def _off_axis(c, main):
    """和主轴平行但不同轴的孔"""
    return abs(c["axis"].dot(main["axis"])) > 1 - 1e-9 and (c["p"] - main["p"]).Length > TOL


def kind_of(shape, cyls=None):
    """"disc"（盘、套：外圆就是最大轮廓，长度不超过直径）、"shaft"（同样是回转体，但比直径长）、"block"（板、块、支架）。返回 (类, 主外圆)"""
    cyls = cylinders(shape) if cyls is None else cyls
    outer = [c for c in cyls if not c["hole"]]
    whole = max((c["d"] for c in outer), default=0.0)
    outer += [c for c in cylinders(shape, 0.35) if not c["hole"] and c["d"] > whole + TOL]      # 扇形配重的曲柄盘：外圆只有小半圈，也是盘
    if outer:
        m = max(outer, key=lambda c: c["d"])
        pts = [x for e in shape.Edges for x in _points(e, 7)]
        far = max((((q - m["p"]) - m["axis"] * (q - m["p"]).dot(m["axis"])).Length for q in pts), default=0.0)
        ts = [q.dot(m["axis"]) for q in pts]
        if far <= m["d"] / 2 * 1.02:
            return ("disc" if max(ts) - min(ts) <= m["d"] else "shaft"), m
    return "block", None


def groups(cyls, main=None):
    """孔组：同直径、同方向的一组孔（和孔标注的“n×”一个数法）；盘类还要在同一个分布圆上。[{d, axis, holes, pcd}]"""
    out = []
    for c in cyls:
        side = main is not None and abs(c["axis"].dot(main["axis"])) < 1 - 1e-9           # 横孔（径向的紧定螺孔、油孔）
        if not c["hole"] or (main is not None and not side and not _off_axis(c, main)):
            continue
        r = None if main is None else 0.0 if side else (c["p"] - main["p"]).Length
        for g in out:
            q = g["holes"][0]
            if abs(g["d"] - c["d"]) < TOL and abs(q["axis"].dot(c["axis"])) > 1 - 1e-9 and (r is None or abs(g["pcd"] / 2 - r) < TOL):
                g["holes"].append(c)
                break
        else:
            out.append({"d": c["d"], "axis": c["axis"], "holes": [c], "pcd": 2 * r if r is not None else 0.0})
    return out


def _mouths(shape, plane, grp):
    """这一组孔有几个口开在这个平面上"""
    f = shape.Faces[plane["face"] - 1]
    n = 0
    for w in f.Wires:
        for e in w.Edges:
            c = e.Curve
            if c.TypeId == "Part::GeomCircle" and e.Closed and any(
                    (c.Location - h["p"] - h["axis"] * c.Location.dot(h["axis"])).Length < TOL and c.Radius < h["d"] for h in grp["holes"]):
                n += 1
    return n


def read(shape, threads=None, clear=lambda d: None):
    """认零件。threads：{直径: "M5-6H"}（孔特征里读的，只有底孔直径、没有规格的认不出是螺纹）；
    clear(直径) → 螺钉公称直径（GB/T 5277 表里有的），没有返回 None。"""
    cyls = cylinders(shape)
    kind, main = kind_of(shape, cyls)
    gs = groups(cyls, main if kind == "disc" else None)
    for g in gs:
        g["thread"] = next((t for d, t in (threads or {}).items() if abs(d - g["d"]) < TOL), "")
        # 螺钉孔成组；单个的只有小的才算（单个 Ø20 是过轴、轴承旁的孔，不是 M18 的螺钉孔——2026-12-28 平缝机轴承座上认错过）
        g["screw"] = None if g["thread"] or (len(g["holes"]) < 2 and g["d"] > 14) else clear(g["d"])
        if g["thread"]:
            g["screw"] = float(g["thread"].split("-")[0].split("x")[0].lstrip("Mm"))
        g["role"] = "thread" if g["thread"] else "clear" if g["screw"] else "other"
    for g in gs:                                          # 沉孔：和通孔、螺纹孔同轴、更大（M6 的沉孔 Ø11 正好也是 M10 的通孔：看同轴的小孔，不看表）
        for q in gs:
            if g["role"] in ("other", "clear") and q["screw"] and 1.5 * q["screw"] < g["d"] < 2.8 * q["screw"] and len(g["holes"]) == len(q["holes"]) \
                    and all(any((a["p"] - b["p"]).Length < TOL for b in q["holes"]) for a in g["holes"]):
                g["role"] = "cbore"
    return {"shape": shape, "kind": kind, "main": main, "cyls": cyls, "planes": planes(shape), "groups": gs}


def bearing_od(d):
    """和哪些深沟球轴承（GB/T 276）的外径一样大：["6002", …]"""
    from . import bearings

    return [k for k, p in bearings.load().items() if abs(p["D"] - d) < TOL]


# ---------------------------------------------------------------- 选基准
def datum_choices(part):
    """能当基准的：{"A": [平面…], "B": […], "C": […]}，第一个是缺省。盘类的 B 是外圆 / 内孔的轴线；块类的 B、C 是侧面。"""
    if part["kind"] == "disc":
        m = part["main"]
        ends = sorted((p for p in part["planes"] if abs(p["n"].dot(m["axis"])) > 1 - 1e-9), key=lambda p: -p["area"])
        ax = [c for c in part["cyls"] if not _off_axis(c, m) and abs(c["axis"].dot(m["axis"])) > 1 - 1e-9]
        full = any(c["d"] == m["d"] and not c["hole"] for c in ax)       # 外圆不满一圈：夹不住、量不准，基准用中间的孔
        return {"A": ends, "B": sorted(ax, key=lambda c: (c["hole"] == full, -c["d"])), "C": []}
    ps = sorted(part["planes"], key=lambda p: -p["area"])
    return {"A": ps, "B": ps, "C": ps}


def choose(part, a=None, b=None, c=None):
    """定下 (A, B, C)。没指定的取缺省：块类 B 是和 A 垂直的最大侧面，C 是和 A、B 都垂直的最大侧面。"""
    ch = datum_choices(part)
    a = a or (ch["A"][0] if ch["A"] else None)
    if part["kind"] == "disc":
        return a, b or (ch["B"][0] if ch["B"] else None), None
    if a is None:
        return None, None, None
    vs = [x.Point for x in part["shape"].Vertexes]
    outer = [p for p in ch["B"] if p["h"] > max(q.dot(p["n"]) for q in vs) - 0.05]      # 只用最外面的侧面：里面的腔壁量不着
    square = lambda *q: next((p for p in outer if all(abs(p["n"].dot(x["n"])) < 1e-9 for x in q)), None)
    b = b if b is not None and abs(b["n"].dot(a["n"])) < 1e-9 else square(a)
    if b is None:
        return a, None, None
    c = c if c is not None and abs(c["n"].dot(a["n"])) < 1e-9 and abs(c["n"].dot(b["n"])) < 1e-9 else square(a, b)
    return a, b, c


def mounted(part, plane, roles=("thread", "clear", "cbore")):
    """这个面上有没有螺钉孔的口：有就是要装别的零件的面"""
    return any(_mouths(part["shape"], plane, g) for g in part["groups"] if g["role"] in roles)


def opposite(part, a, strict=False):
    """A 对面的贴合面（平行度标在它上面）：朝向相反的平面里，先挑有螺纹孔口的（要拧上别的零件），再挑面积最大的。
    块类只认最外面的那个（底板上面放螺钉头的台面不算）；strict：没有螺钉孔口的也不认（没有人看着表的时候用）。"""
    ps = [p for p in part["planes"] if p["n"].dot(a["n"]) < -1 + 1e-9]
    if part["kind"] != "disc" and ps:
        top = max(p["h"] for p in ps)
        far = max(v.Point.dot(a["n"] * -1) for v in part["shape"].Vertexes)
        ps = [p for p in ps if p["h"] > top - TOL and p["h"] > far - 0.05]
    best = None
    for p in ps:
        if strict and not mounted(part, p):
            continue
        key = (mounted(part, p, ("thread",)), p["area"])
        if best is None or key > best[0]:
            best = (key, p)
    return best[1] if best else None


# ---------------------------------------------------------------- 给取值
def partner_code(code, hole):
    """对方标了公差带，本件（hole：是不是孔）取什么。对方是轴：本件取基准孔 H，比轴低一级（轴 6 级配孔 7 级）；
    对方是孔：间隙还是过盈看用途，不替人定，返回空。"""
    import re

    m = re.match(r"^([A-Za-z]{1,2})(\d{1,2})$", code or "")
    if m is None or not hole or not m.group(1).islower():
        return ""
    g = int(m.group(2))
    return "H{}".format(g + 1 if g <= 6 else g)


def position_value(g):
    """孔组位置度：（通孔 − 螺钉）÷ 2，GB/T 13319 固定紧固件，间隙两件各分一半。g 要有 screw、gap。"""
    return "{:g}".format(round((g["through"] - g["screw"]) / 2, 3))


def _g(x):
    return "{:g}".format(round(x, 4))


def propose(part, base=None, mates=None, assembled=False, through=None, values=None, strict=False):
    """给取值。返回行的列表，每行：
      {"id", "what"（标在哪）, "value", "basis", "on", "ask", "do": (动作, …)}
    动作：("dia", 直径) ("len", 长度, 方向) ("datum", 字母, 平面或圆柱) ("geo", 项目, 平面, 基准) ("pos", 孔组, 基准们) ("ra", [平面]) ("rest",)
    base：choose() 的结果；mates：{(直径, 是孔): 对方的公差带或 ""}；assembled：有没有打开用到它的装配；
    through(规格直径) → 中等装配通孔直径；strict：只留有依据的，AI 出图用（没有人当场看表）。"""
    v = dict(defaults(), **(values or {}))
    a, b, c = base or choose(part)
    mates = mates or {}
    design = tr("设计取值", "design choice")
    rows, disc = [], part["kind"] == "disc"

    def row(rid, what, value, basis, do, ask=False, note=False, key=""):
        rows.append({"id": rid, "what": what, "value": value, "basis": basis, "on": bool(value) and not ask, "ask": ask, "note": note, "do": do, "default": key})

    def mate(rid, what, d, hole):
        """和别的零件配合的：有对方的公差就配，没有就问"""
        code = mates.get((round(d, 4), hole))
        if code is None:
            return False
        own = partner_code(code, hole)
        if own:
            row(rid, what, own, tr("装配里对方标了 {}，按基孔制配", "the mating part is {}; hole-basis fit").format(code), ("dia", d))
        else:
            row(rid, what, "", (tr("装配里对方标了 {}，间隙还是过盈由您定", "the mating part is {}; clearance or interference is yours to choose").format(code) if code
                                else tr("和装配里别的零件同直径，对方没标公差", "same diameter as a mating part whose tolerance is not given")), ("dia", d), ask=True)
        return True

    free = tr("不和别的零件配合", "not a fit") if assembled else tr("没打开装配，先按不配合取；要配合请改", "no assembly is open: taken as not a fit, change it if it is")
    seen = set()
    for q in sorted(part["cyls"], key=lambda q: (q["hole"], -q["d"])):
        if any(q in g["holes"] for g in part["groups"]) or (q["d"], q["hole"]) in seen:
            continue
        seen.add((q["d"], q["hole"]))
        what = (tr("孔 Ø{}", "Bore Ø{}") if q["hole"] else tr("外圆 Ø{}", "Outside Ø{}")).format(_g(q["d"]))
        rid = "dia:{}:{}".format(_g(q["d"]), "H" if q["hole"] else "s")
        if mate(rid, what, q["d"], q["hole"]):
            continue
        if not disc and not q["hole"]:
            continue                                       # 板、块上的凸台：不配合就按未注公差（常常是铸出来的）
        if disc and (_off_axis(q, part["main"]) or abs(q["axis"].dot(part["main"]["axis"])) < 1 - 1e-9):
            row(rid, what, "", tr("偏心的销、凸台：装什么由您定", "eccentric pin or boss: what fits it is yours to choose"), ("dia", q["d"]), ask=True)
        elif disc and b is q and q["hole"]:
            row(rid, what, "", tr("作基准 B 的孔，多半和轴配合：配合由您定", "datum bore, most likely a fit with a shaft: yours to choose"), ("dia", q["d"]), ask=True)
        elif disc and b is not None and q["d"] == b["d"] and q["hole"] == b["hole"]:
            row(rid, what, v["datum_od"], design + tr("：一次装夹车出，作基准 B", ": turned in one setting, datum B"), ("dia", q["d"]), key="datum_od")
        elif q["hole"]:
            row(rid, what, v["bore"], design + tr("：", ": ") + free, ("dia", q["d"]), note=not assembled, key="bore")
        else:
            row(rid, what, v["od"], design + tr("：", ": ") + free, ("dia", q["d"]), note=not assembled, key="od")
    for g in part["groups"]:
        n = len(g["holes"])
        head = "{}× ".format(n) if n > 1 else ""
        rid = "hole:{}:{}".format(_g(g["d"]), _g(g["pcd"]))
        if g["role"] == "clear":
            row(rid, tr("通孔 {}Ø{}", "Clearance hole {}Ø{}").format(head, _g(g["d"])), v["clear"],
                tr("GB/T 5277 中等装配，螺钉 M{}", "ISO 273 medium series, screw M{}").format(_g(g["screw"])), ("dia", g["d"]))
        elif g["role"] == "thread":
            size, _s, cls = g["thread"].partition("-")
            if cls != v["thread"]:
                row(rid, tr("螺纹孔 {}{}", "Threaded hole {}{}").format(head, size), v["thread"],
                    (tr("GB/T 197 推荐，中等精度；模型里是 {}（软件缺省），一起改", "ISO 965 medium quality; the model says {} (software default) and is changed too").format(cls)
                     if cls else tr("GB/T 197 推荐，中等精度", "ISO 965 medium quality")), ("thread", g), key="thread")
        elif g["role"] == "cbore":
            row(rid, tr("沉孔 {}Ø{}", "Counterbore {}Ø{}").format(head, _g(g["d"])), v["clear"], tr("GB/T 152.3 沉孔", "counterbore for screw heads"), ("dia", g["d"]))
        elif g["role"] == "other":
            what = tr("孔 {}Ø{}", "Hole {}Ø{}").format(head, _g(g["d"]))
            od = bearing_od(g["d"]) if n == 1 else []
            if mate(rid, what, g["d"], True):
                pass
            elif od:
                row(rid, what, "", tr("和滚动轴承 {} 的外径一样大：是轴承孔的话按载荷选，由您定",
                                      "same as the outside diameter of bearing {}: if it seats a bearing, choose by load").format("、".join(od[:3])), ("dia", g["d"]), ask=True)
            else:
                row(rid, what, "", tr("不在螺钉通孔表里，也认不出是螺纹：销孔、轴承孔还是让位孔，由您定",
                                      "neither a clearance hole nor a known thread: dowel, bearing or relief hole is yours to choose"), ("dia", g["d"]), ask=True)
    if a is not None:
        hs = sorted({round(p["n"].dot(a["n"]) * p["h"], 4) for p in part["planes"] if abs(p["n"].dot(a["n"])) > 1 - 1e-9})
        lens = sorted({round(y - x, 4) for i, x in enumerate(hs) for y in hs[i + 1:]}, reverse=True)
        o = opposite(part, a, strict)
        if not disc:                                       # 块类只管两个贴合面之间，别的台阶按未注公差
            lens = [round(-o["h"] - a["h"], 4)] if o is not None else []
            lens = [abs(x) for x in lens]
        for L in lens:
            row("len:" + _g(L), tr("厚度、台阶高 {}", "Thickness or step {}").format(_g(L)), v["thick"],
                design + tr("：两个平行端面之间", ": between two parallel faces"), ("len", L, a["n"]), key="thick")
        row("datum:A", tr("基准 A", "Datum A"), "A", (tr("最大的端面", "largest end face") if disc else tr("最大的平面", "largest face"))
            if a is datum_choices(part)["A"][0] else tr("您选的面", "chosen face"), ("datum", "A", a))
        if b is not None:
            row("datum:B", tr("基准 B", "Datum B"), "B", tr("Ø{} 的轴线", "axis of Ø{}").format(_g(b["d"])) if disc else tr("和 A 垂直的最大侧面", "largest side face square to A"), ("datum", "B", b))
        if c is not None:
            row("datum:C", tr("基准 C", "Datum C"), "C", tr("和 A、B 都垂直的侧面", "side face square to A and B"), ("datum", "C", c))
        row("geo:flat", tr("平面度，A 面", "Flatness, face A"), v["flat"], design + tr("：贴合面", ": mounting face"), ("geo", "flatness", a, []), key="flat")
        if o is not None:
            row("geo:par", tr("平行度，A 的对面", "Parallelism, face opposite A"), v["parallel"], design + tr("，对 A", ", to A"), ("geo", "parallelism", o, ["A"]), key="parallel")
        refs = ["A"] + (["B"] if b is not None else []) + (["C"] if c is not None else [])
        for g in part["groups"]:
            if g["role"] not in ("thread", "clear") or len(g["holes"]) < 2 and disc is False and b is None:
                continue
            hole = through(g["screw"]) if through and g["role"] == "thread" else g["d"]
            n = len(g["holes"])
            name = g["thread"].split("-")[0] if g["thread"] else "Ø" + _g(g["d"])
            what = tr("位置度，{}{}", "Position, {}{}").format("{}× ".format(n) if n > 1 else "", name)
            if abs(g["axis"].dot(a["n"])) < 1 - 1e-9:      # 不朝 A 的孔：第一基准是它穿过的那个面
                k = next((k for k, p in (("B", b), ("C", c)) if not disc and p is not None and abs(g["axis"].dot(p["n"])) > 1 - 1e-9), None)
                if k is None:
                    continue
                order = [k, "A"]
                if strict:
                    row("pos:{}:{}".format(_g(g["d"]), _g(g["pcd"])), what, "",
                        tr("不朝基准 A 的孔：基准用端面还是用旁边孔的轴线，看装什么，由您定", "holes not facing datum A: end face or a bore axis as datum is yours to choose"),
                        ("pos", g, order), ask=True)
                    continue
            else:
                order = refs
            if not hole:
                row("pos:{}:{}".format(_g(g["d"]), _g(g["pcd"])), what, "", tr("GB/T 5277 里没有这个规格的通孔", "no ISO 273 hole for this size"), ("pos", g, order), ask=True)
                continue
            row("pos:{}:{}".format(_g(g["d"]), _g(g["pcd"])), what, position_value({"through": hole, "screw": g["screw"]}),
                tr("（通孔 {} − 螺钉 {}）÷ 2，GB/T 13319 固定紧固件", "(hole {} - screw {}) / 2, fixed fastener").format(_g(hole), _g(g["screw"])), ("pos", g, order))
        side = b if not disc and b is not None and mounted(part, b) else None
        if side is not None:
            row("geo:perp", tr("垂直度，B 面（装别的零件）", "Perpendicularity, face B (mounting face)"), "",
                tr("看装上去的东西要多正，没有依据，由您定", "depends on how square the mounted part must sit: yours to choose"), ("geo", "perpendicularity", side, ["A"]), ask=True)
        fs = [p for p in (a, o, side) if p is not None]
        row("ra:face", tr("粗糙度 Ra，{} 个贴合面", "Roughness Ra, {} mounting faces").format(len(fs)) if len(fs) > 1 else tr("粗糙度 Ra，A 面", "Roughness Ra, face A"),
            v["ra"], design, ("ra", fs), key="ra")
    row("ra:rest", tr("粗糙度 Ra，其余表面", "Roughness Ra, all other surfaces"), v["ra_rest"], design, ("rest",), key="ra_rest")
    return rows
