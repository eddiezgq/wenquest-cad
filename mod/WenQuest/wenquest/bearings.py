"""深沟球轴承 GB/T 276-2013（细则-对标SW-24，对标表 5.13）。

外形尺寸 d、D、B、r_smin 从国家标准全文公开系统（openstd.samr.gov.cn）的原文表 6、7、8
（10、02、03 尺寸系列，60000 型）逐行抄进 stdparts_data/gbt276_2013_*.csv。
GB/T 276 只规定外形尺寸；套圈壁厚、钢球直径和个数是示意值（下面 _inner 里的经验比例），
只用于看图和干涉检查，不用于强度、寿命计算。
"""

import math
import os

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stdparts_data")
STD = "GB/T 276-2013"
SERIES = (("10", "10 系列（60xx）"), ("02", "02 系列（62xx）"), ("03", "03 系列（63xx）"))


def load():
    """{代号: {"d","D","B","r","series"}}，按 10、02、03 系列和表里的顺序。"""
    out = {}
    for s, _n in SERIES:
        lines = [x.strip() for x in open(os.path.join(HERE, "gbt276_2013_{}.csv".format(s)), encoding="utf-8")
                 if x.strip() and not x.startswith("#")]
        for ln in lines[1:]:
            code, d, D, B, r = ln.split(",")
            out[code] = {"d": float(d), "D": float(D), "B": float(B), "r": float(r), "series": s}
    return out


def designations():
    return list(load())


def label(code):
    return "深沟球轴承 {} {}".format(code, STD)


def _inner(p):
    """示意内部尺寸：钢球直径 Dw≈0.3(D−d)，节圆 dm=(d+D)/2，钢球个数按间距 ≥1.2Dw 取整。"""
    d, D = p["d"], p["D"]
    Dw = 0.3 * (D - d)
    dm = (d + D) / 2.0
    z = max(6, int(math.pi * dm / (1.2 * Dw)))
    return Dw, dm, z


def shape(code):
    """轴承实体（内圈 + 外圈 + 钢球），轴线 Z，端面在 z=0 和 z=B。"""
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    p = load()[code]
    d, D, B, r = p["d"], p["D"], p["B"], p["r"]
    Dw, dm, z = _inner(p)
    t_in = dm / 2.0 - Dw * 0.35      # 内圈外半径（挡边）
    t_out = dm / 2.0 + Dw * 0.35     # 外圈内半径（挡边）

    def ring(r1, r2, chamfer_in, chamfer_out):
        c = Part.makeCylinder(r2, B).cut(Part.makeCylinder(r1, B))
        edges = [e for e in c.Edges if e.Curve.__class__.__name__ == "Circle"
                 and abs(e.Curve.Radius - (r1 if chamfer_in else r2)) < 1e-6]
        rr = min(r, (r2 - r1) / 3.0, B / 3.0)
        if rr > 0 and edges:
            try:
                c = c.makeFillet(rr, edges)
            except Exception:
                pass
        return c

    inner = ring(d / 2.0, t_in, True, False)
    outer = ring(t_out, D / 2.0, False, True)
    groove = Part.makeTorus(dm / 2.0, Dw / 2.0 * 1.02, V(0, 0, B / 2.0))
    inner = inner.cut(groove)
    outer = outer.cut(groove)
    balls = [Part.makeSphere(Dw / 2.0, V(dm / 2.0 * math.cos(2 * math.pi * i / z),
                                          dm / 2.0 * math.sin(2 * math.pi * i / z), B / 2.0))
             for i in range(z)]
    return Part.makeCompound([inner, outer] + balls)


def insert(doc, code, placement=None, container=None):
    import FreeCAD

    obj = doc.addObject("Part::Feature", "Bearing_" + code.replace("/", "_"))
    obj.Shape = shape(code)
    # 名字不以数字结尾：FreeCAD 给重名的标签末尾数字加 1，第二颗会变成“GB/T 276-2014”（平缝机实战卡点 17）
    obj.Label = "{}（{}）".format(code, STD)
    p = load()[code]
    for k, tip in (("d", "内径"), ("D", "外径"), ("B", "宽度")):
        obj.addProperty("App::PropertyLength", "WQ_" + k, "WenQuest", tip)
        setattr(obj, "WQ_" + k, p[k])
        obj.setEditorMode("WQ_" + k, 1)
    obj.addProperty("App::PropertyString", "WQStandardPart", "WenQuest", "标准件").WQStandardPart = label(code)
    obj.setEditorMode("WQStandardPart", 1)
    if placement is not None:
        obj.Placement = placement
    if container is not None:
        container.addObject(obj)
    doc.recompute()
    if FreeCAD.GuiUp:
        try:
            obj.ViewObject.ShapeColor = (0.75, 0.77, 0.80)
        except Exception:
            pass
    return obj
