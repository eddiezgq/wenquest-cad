"""轴的公差取值（细则-对标SW-36 第三节）：轴承位、键槽按标准和轴承样本给数，写明依据；没有依据的列成“请您定”。

轴承位：NSK 样本 CAT. No. E1103c Part A，第 A164 页表 8.3（球轴承、内圈转、正常载荷 P/Cr 0.05–0.12，只适用于实心钢轴）、
第 A270 页表 13.1（圆柱度 IT4/2、轴肩跳动 IT3、Ra 0.8）。和 AI 出的阶梯轴图（freecad-ai-parts assist/shaft_tolerance.py）同一套，测试锁住。
键槽：GB/T 1095、ISO 773 正常连接，轴槽宽 N9；槽深偏差换算到 d − t1。
"""

import re

import FreeCAD

from . import autotol, shaftread
from .i18n import tr

V = FreeCAD.Vector
TOL = 1e-3
SOURCE = "NSK CAT. No. E1103c Part A"
# 正常载荷：(直径下限（含）, 上限（不含）, 轴公差带)。上限到 140：再大的先问人
FITS = ((0, 18, "js5"), (18, 100, "k5"), (100, 140, "m5"))
RA_SEAT, RA_KEY = "0.8", "3.2"
# (直径上限（含）, IT3, IT4) µm，ISO 286-1
IT = ((3, 2, 3), (6, 2.5, 4), (10, 2.5, 4), (18, 3, 5), (30, 4, 6), (50, 4, 7), (80, 5, 8), (120, 6, 10), (180, 8, 12), (250, 10, 14))
# (轴径大于, 到（含）, 键宽 b, 轴槽深 t1, t1 的上偏差)
KEYS = ((6, 8, 2, 1.2, 0.1), (8, 10, 3, 1.8, 0.1), (10, 12, 4, 2.5, 0.1), (12, 17, 5, 3.0, 0.1), (17, 22, 6, 3.5, 0.1), (22, 30, 8, 4.0, 0.2),
        (30, 38, 10, 5.0, 0.2), (38, 44, 12, 5.0, 0.2), (44, 50, 14, 5.5, 0.2), (50, 58, 16, 6.0, 0.2), (58, 65, 18, 7.0, 0.2), (65, 75, 20, 7.5, 0.2),
        (75, 85, 22, 9.0, 0.2), (85, 95, 25, 9.0, 0.2), (95, 110, 28, 10.0, 0.2), (110, 130, 32, 11.0, 0.2))


def fit(d):
    return next((c for a, b, c in FITS if a <= d < b), None)


def it_um(d, grade):
    return next(({3: x, 4: y}[grade] for top, x, y in IT if 0 < d <= top), None)


def _mm(um):
    return "{:g}".format(round(um / 1000.0, 5))


# ---------------------------------------------------------------- 每段轴干什么用
def mates(src, sh):
    """装配里套在每段轴上的：([{"seg", "name", "code"（轴承代号）, "d", "t0", "t1", "part"}], 有没有打开用到它的装配)"""
    import Part

    from . import bom, interference

    out, found = [], False
    for doc in FreeCAD.listDocuments().values():
        asm = bom.assembly_of(doc)
        items = interference.items_of(asm) if asm is not None else []
        part = lambda it: it.obj.getLinkedObject(True)
        at = lambda it: Part.getShape(it.root, it.sub, needSubElement=False, transform=True)
        own = next((it for it in items if part(it) == src), None)
        if own is None:
            continue
        found = True
        back = src.Shape.Placement.multiply(at(own).Placement.inverse())      # 装配坐标 → 零件自己的坐标
        for it in items:
            p = part(it)
            if p == src:
                continue
            s = at(it).copy()
            s.Placement = back.multiply(s.Placement)
            m = re.search(r"(\d{4,5}).*GB/T 276", getattr(p, "WQStandardPart", ""))
            for c in autotol.cylinders(s):
                if not c["hole"] or abs(c["axis"].dot(sh["axis"])) < 1 - 1e-6 or (c["p"] - sh["p"]).Length > 0.01:
                    continue
                for g in sh["segs"]:
                    over = min(c["t1"], g["b"]) - max(c["t0"], g["a"])
                    if abs(c["d"] - g["d"]) < TOL and over > 0.3 * min(c["t1"] - c["t0"], g["b"] - g["a"]):
                        out.append({"seg": g, "name": bom.part_name(p), "code": m.group(1) if m else "", "d": c["d"], "t0": c["t0"], "t1": c["t1"], "part": p})
    return out, found


def shoulders(sh, s):
    """这段轴两头的台肩（旁边那段更粗的）：[t…]；隔着退刀槽也算"""
    i = sh["segs"].index(s)
    out = []
    if i > 0 and sh["segs"][i - 1]["d"] > s["d"] + TOL:
        out.append(s["a"])
    if i + 1 < len(sh["segs"]) and sh["segs"][i + 1]["d"] > s["d"] + TOL:
        out.append(s["b"])
    return out


def maybe(sh):
    """没打开装配：直径和轴承内径一样、旁边有台肩、没有键槽、放得下最窄的那种轴承的轴段"""
    from . import bearings

    out = []
    for s in sh["segs"]:
        wide = [p["B"] for p in bearings.load().values() if abs(p["d"] - s["d"]) < TOL]
        if wide and s["b"] - s["a"] > 0.75 * min(wide) and shoulders(sh, s) and not any(q["seg"] is s for q in sh["slots"]):
            out.append(s)
    return out


def _name(sh, s):
    same = [q for q in sh["segs"] if abs(q["d"] - s["d"]) < TOL]
    n = sh["segs"].index(s) + 1
    return "Ø{:g}".format(s["d"]) + (tr("（左起第 {} 段）", " (segment {} from the left)").format(n) if len(same) > 1 else "")


def partner(part, d):
    """对方零件图上这个孔标的公差带，没有是空"""
    from . import autotolcmd, drawcheck, drawing

    for doc in FreeCAD.listDocuments().values():
        for page in doc.Objects:
            if page.TypeId == "TechDraw::DrawPage" and drawing.page_source(page) == part:
                for q in drawcheck._dims(page):
                    m = autotolcmd._CODE.search(q.FormatSpec)
                    if m and m.group(1)[0].isupper() and abs(abs(float(q.getRawValue())) - d) < 1e-4:
                        return m.group(1)
    return ""


def standard_key(d):
    return next((k for k in KEYS if k[0] < d <= k[1]), None)


# ---------------------------------------------------------------- 取值表
def propose(part, sh, src, seats=(), values=None):
    """返回 (行, 装配里认出的轴承位, 像轴承位的)。seats：人勾了“是轴承位”的轴段号（从 0 起）。行的写法同 autotol.propose。"""
    v = dict(autotol.defaults(), **(values or {}))
    rows = []

    def row(rid, what, value, basis, do, ask=False, key=""):
        rows.append({"id": rid, "what": what, "value": value, "basis": basis, "on": bool(value) and not ask, "ask": ask, "note": False, "do": do, "default": key})

    on, assembled = mates(src, sh)
    segs = sh["segs"]
    known = {}
    for m in on:
        if m["code"]:
            known.setdefault(segs.index(m["seg"]), m)
    guess = [] if assembled else [segs.index(s) for s in maybe(sh)]
    sure = sorted(set(known) | set(seats))
    letters = ["A", "B"][:len(sure)] if len(sure) <= 2 else ["A", "B"]
    base = [sure[0], sure[-1]] if len(sure) > 1 else sure             # 两个以上的，取两头的两个
    refs = ["-".join(letters)] if len(base) > 1 else letters[:1]
    for i in sure:
        s = segs[i]
        nm, d = _name(sh, s), s["d"]
        who = known[i]["code"] if i in known else ""
        why = tr("轴承 {}：", "bearing {}: ").format(who) if who else ""
        code = None if sh["hollow"] else fit(d)
        if code:
            row("fit:%d" % i, tr("轴承位 {}", "Bearing seat {}").format(nm), code,
                why + tr("球轴承、内圈转、正常载荷，{} 表 8.3；载荷重或轻请改", "ball bearing, rotating inner ring, normal load, {} table 8.3; change it for heavy or light loads").format(SOURCE), ("dseg", d, s))
        else:
            row("fit:%d" % i, tr("轴承位 {}", "Bearing seat {}").format(nm), "",
                why + (tr("空心轴，样本的表只管实心轴，由您定", "hollow shaft: the catalogue table is for solid shafts only, yours to choose") if sh["hollow"]
                       else tr("超出取值表的直径范围，由您定", "outside the diameter range of the table, yours to choose")), ("dseg", d, s), ask=True)
    for i in guess:
        if i not in sure:
            s = segs[i]
            row("fit:%d" % i, tr("像轴承位 {}", "Possible bearing seat {}").format(_name(sh, s)), "",
                tr("和滚动轴承内径一样、旁边有台肩。是轴承位就在上面勾上，自动取值；不是就空着", "same as a bearing bore, next to a shoulder. If it is a bearing seat tick it above; otherwise leave it blank"),
                ("dseg", s["d"], s), ask=True)
    for i, k in zip(base, "AB"):
        row("datum:" + k, tr("基准 {}", "Datum {}").format(k), k, tr("轴承位 {} 的轴线", "axis of bearing seat {}").format(_name(sh, segs[i])), ("datum", k, segs[i]))
    for i in sure:
        s, nm = segs[i], _name(sh, segs[i])
        t4, t3 = it_um(s["d"], 4), it_um(s["d"], 3)
        if t4:
            row("cyl:%d" % i, tr("圆柱度，轴承位 {}", "Cylindricity, bearing seat {}").format(nm), _mm(t4 / 2), tr("IT4 ÷ 2，{} 表 13.1", "IT4 ÷ 2, {} table 13.1").format(SOURCE), ("geo", "cylindricity", s, []))
        if t3:
            for t in shoulders(sh, s):
                f = next((p for p in part["planes"] if abs(abs(p["n"].dot(sh["axis"])) - 1) < 1e-9 and abs(p["n"].dot(sh["axis"]) * p["h"] - t) < TOL
                          and p["n"].dot(sh["axis"]) * (1 if t == s["b"] else -1) < 0), None)
                if f is not None:
                    row("shoulder:%d:%g" % (i, round(t, 3)), tr("轴肩端面跳动，挨着 {}", "Shoulder run-out next to {}").format(nm), _mm(t3),
                        tr("IT3，{} 表 13.1，对 {}", "IT3, {} table 13.1, to {}").format(SOURCE, refs[0]), ("geo", "circular_runout", f, refs))
    if sure:
        row("ra:seat", tr("粗糙度 Ra，{} 个轴承位", "Roughness Ra, {} bearing seats").format(len(sure)), RA_SEAT, tr("{} 表 13.1", "{} table 13.1").format(SOURCE), ("ra", [segs[i] for i in sure]))
    # ---- 装齿轮、带轮、联轴器的
    for i, s in enumerate(segs):
        fitted = [m for m in on if m["seg"] is s and not m["code"]]
        if i in sure or not (fitted or any(q["seg"] is s for q in sh["slots"])):
            continue
        nm = _name(sh, s)
        code = next((c for c in (partner(m["part"], s["d"]) for m in fitted) if c), "")
        who = "、".join(sorted({m["name"] for m in fitted}))
        why = (tr("装配里套着 {}", "carries {}").format(who) if who else tr("有键槽或铣平面，是装齿轮、带轮、联轴器的", "has a keyway or flat: carries a gear, pulley or coupling")) + \
            (tr("，对方孔标了 {}", ", whose bore is {}").format(code) if code else "")
        row("fit:%d" % i, tr("配合段 {}", "Hub seat {}").format(nm), "", why + tr("；间隙还是过盈由您定", "; clearance or interference is yours to choose"), ("dseg", s["d"], s), ask=True)
        if refs:
            row("run:%d" % i, tr("径向跳动，{}，对 {}", "Radial run-out, {}, to {}").format(nm, refs[0]), "", tr("看转速和装的零件的精度，由您定", "depends on speed and the accuracy of the mounted part: yours to choose"),
                ("geo", "circular_runout", s, refs), ask=True)
        row("ra:%d" % i, tr("粗糙度 Ra，{}", "Roughness Ra, {}").format(nm), "", tr("配合面，跟着配合的等级定", "fit surface: follows the grade of the fit"), ("ra", [s]), ask=True)
    # ---- 键槽
    done = []
    for q in (q for q in sh["slots"] if q["kind"] == "key"):
        if any(shaftread.same(q, x) for x in done):
            continue
        done.append(q)
        d, w, t1 = q["seg"]["d"], q["w"], q["seg"]["d"] / 2 - q["h"]
        rid, k = "key:{:g}:{:g}".format(round(d, 3), round(w, 3)), standard_key(d)
        nm = "Ø{:g}".format(d)
        std = next((x for x in KEYS if abs(x[2] - w) < TOL), None)
        note = ""
        if k and abs(k[2] - w) > TOL:
            note = tr("；注意：{} 的标准键宽是 {:g}", "; note: the standard key width for {} is {:g}").format(nm, k[2])
        if std is None:
            row(rid + ":w", tr("键槽宽 {:g}（{}）", "Keyway width {:g} ({})").format(w, nm), "", tr("不是标准键宽，由您定", "not a standard key width: yours to choose") + note, ("slot", w, "w", q), ask=True)
        else:
            row(rid + ":w", tr("键槽宽 {:g}（{}）", "Keyway width {:g} ({})").format(w, nm), "N9", tr("GB/T 1095（ISO 773）正常连接；要紧就改 P9", "ISO 773 normal fit; use P9 for a tight fit") + note, ("slot", w, "w", q))
            if abs(std[3] - t1) > TOL:
                note = tr("；注意：标准槽深是 {:g}，模型里是 {:g}", "; note: the standard depth is {:g}, the model has {:g}").format(std[3], round(t1, 3))
            else:
                note = ""
            row(rid + ":h", tr("键槽深，d − t1 = {:g}", "Keyway depth, d - t1 = {:g}").format(round(d - t1, 3)), "0/-{:g}".format(std[4]),
                tr("GB/T 1095（ISO 773）槽深 t1 的 +{:g} 换算过来", "converted from +{:g} on t1, ISO 773").format(std[4]) + note, ("slot", d - t1, "h", q))
        row(rid + ":ra", tr("粗糙度 Ra，键槽 {:g} 侧面", "Roughness Ra, sides of keyway {:g}").format(w), RA_KEY, tr("设计取值", "design choice"), ("ra", [{"slot": q}]))
        if refs:
            row(rid + ":sym", tr("对称度，键槽 {:g}，对 {}", "Symmetry, keyway {:g}, to {}").format(w, refs[0]), "",
                tr("没查到能引用的标准数值，由您定", "no citable standard value found: yours to choose"), ("geo", "symmetry", {"slot": q}, refs), ask=True)
    row("ra:rest", tr("粗糙度 Ra，其余表面", "Roughness Ra, all other surfaces"), v["ra_rest"], tr("设计取值", "design choice") + tr("；键槽底也是这个", "; keyway floors included") if done else tr("设计取值", "design choice"), ("rest",), key="ra_rest")
    return rows, known, guess
