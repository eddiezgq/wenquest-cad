"""关节模组产品图用的“展示外形”：电机、减速器在零件库里只有外形包络（方块、圆柱），直接渲染像积木。

照样本画的：外形尺寸、安装孔（孔数、孔径、分布圆）、止口、轴径、键槽、输出端螺孔——都从零件库读，不另编数。
示意的：倒角、外壳分段的缝、散热筋、插头和电缆、标牌。只用来看，不进装配、不进图纸、不用来算。"""

import math

import FreeCAD as App
import Part

V = App.Vector
Z = V(0, 0, 1)


def _v(x):
    return x.get("value", x.get("nominal")) if isinstance(x, dict) else x


def _port(c, name):
    return {k: _v(x) for k, x in next(p for p in c["ports"] if p["id"] == name)["spec"].items()}


def _env(c, label):
    return {k: _v(x) for k, x in next(p for p in c["envelope"]["parts"] if p["label"] == label).items()}


def _cyl(r, h, z=0.0, x=0.0, y=0.0):
    return Part.makeCylinder(r, h, V(x, y, z))


def _ring(n, pcd, a0=0.0):
    return [(pcd / 2 * math.cos(math.radians(a0 + 360 * i / n)), pcd / 2 * math.sin(math.radians(a0 + 360 * i / n))) for i in range(n)]


def _holes(s, pts, r, z, h):
    return s.cut(Part.makeCompound([_cyl(r, h, z, x, y) for x, y in pts]))


def _groove(s, r, z, w=1.2, d=1.0):
    return s.cut(_cyl(r + 1, w, z).cut(_cyl(r - d, w, z)))


def _box(w, z0, z1, r):
    """w × w 的方柱，四条竖边倒圆 r"""
    b = Part.makeBox(w, w, z1 - z0, V(-w / 2, -w / 2, z0))
    return b.makeFillet(r, [e for e in b.Edges if abs(e.BoundBox.ZLength - (z1 - z0)) < 1e-6])


def motor(c):
    """→ [(名称, 形体, 外观, 颜色)]，坐标同零件库：Z0 = 安装面，轴朝 +Z"""
    b, sh, m, ax = _env(c, "body"), _env(c, "shaft"), _port(c, "mount_flange"), _port(c, "shaft")
    w, z0 = b["width_mm"], b["z_start_mm"]
    fl = _box(w, -8.0, 0.0, 4.0)
    fl = _holes(fl, _ring(m["hole_count"], m["pcd_mm"], 45), m["hole_diameter_mm"] / 2, -9, 10)
    fl = fl.fuse(_cyl(m["pilot_diameter_mm"] / 2, 3.0)).removeSplitter()
    shaft = _cyl(sh["diameter_mm"] / 2, sh["length_mm"] - 0.5).fuse(Part.makeCone(sh["diameter_mm"] / 2, sh["diameter_mm"] / 2 - 0.5, 0.5, V(0, 0, sh["length_mm"] - 0.5)))
    k = ax["key_width_mm"]
    shaft = shaft.cut(Part.makeBox(k, 10, 16, V(-k / 2, sh["diameter_mm"] / 2 - 3, sh["length_mm"] - 20)))
    zc = -40.0                                        # 定子段 / 编码器罩的分界（示意）
    st = _box(w - 2, zc, -8.0, 5.0)
    for i in range(6):                                # 散热筋（示意）
        y = -20 + 8 * i
        for s in (-1, 1):
            st = st.cut(Part.makeBox(1.6, 3.2, -8.0 - zc, V(s * (w / 2 - 1) - 0.8 - s * 0.6, y - 1.6, zc)))
            st = st.cut(Part.makeBox(3.2, 1.6, -8.0 - zc, V(y - 1.6, s * (w / 2 - 1) - 0.8 - s * 0.6, zc)))
    cap = _box(w - 3, z0, zc - 0.8, 7.0)
    top = [e for e in cap.Edges if abs(e.BoundBox.ZMin - z0) < 1e-6 and e.BoundBox.ZLength < 1e-6]
    cap = cap.makeFillet(3.0, top).fuse(_box(w - 6, zc - 0.8, zc, 6.0))
    # 插头、电缆（示意）：从 −Y 面出来往后走
    plug = _box(16, 0, 9, 2.5)
    plug = plug.makeFillet(1.2, [e for e in plug.Edges if abs(e.BoundBox.ZMin - 9) < 1e-6])
    plug.rotate(V(0, 0, 0), V(1, 0, 0), 90)
    plug.translate(V(0, -(w - 3) / 2 + 0.5, -55))
    cab = []
    for x, r in ((-3.6, 2.9), (3.8, 2.4)):
        y = -(w - 3) / 2 - 5
        p = Part.BSplineCurve()
        p.interpolate([V(x, y, -62), V(x, y - 1.5, -74), V(x * 1.4, y - 3, -95), V(x * 2.4, y + 4, -125), V(x * 3, y + 16, -150)])
        wire = Part.Wire(p.toShape())
        t = wire.Edges[0].tangentAt(wire.Edges[0].FirstParameter)
        cab.append(wire.makePipeShell([Part.Wire(Part.makeCircle(r, V(x, y, -62), t))], True, True))
    return [("motor flange", fl, "steel", (0.74, 0.75, 0.77)), ("motor shaft", shaft, "steel", None), ("motor stator", st, "car_paint", (0.035, 0.038, 0.042)),
            ("motor cap", cap, "plastic_matte", (0.045, 0.047, 0.05)), ("motor plug", plug, "plastic_matte", (0.02, 0.02, 0.022)),
            ("motor cables", Part.makeCompound(cab), "rubber", (0.03, 0.03, 0.032))]


def reducer(c):
    """→ 同上；Z0 = 电机侧，输出端面在 z = 长度处"""
    b, o, h, i = _env(c, "body"), _port(c, "output_flange"), _port(c, "housing_mount"), _port(c, "input_bore")
    R, L = b["diameter_mm"] / 2, b["length_mm"]
    od = 43.0                                         # 输出盘外圆 Φ86（样本 h7 圆）
    hs = _cyl(R, L)
    hs = hs.makeChamfer(1.0, [e for e in hs.Edges if type(e.Curve).__name__ == "Circle"])
    hs = _groove(_groove(hs, R, 14.0), R, 31.0)       # 端盖、刚轮、输出轴承三段的缝（示意）
    hs = _holes(hs, _ring(h["hole_count"], h["pcd_mm"], 0), h["hole_diameter_mm"] / 2, -1, L + 2)
    hs = hs.cut(_cyl(od + 0.4, 10, L - 9)).cut(_cyl(20, L - 8, -1))
    disc = _cyl(od, 9.0, L - 9)
    disc = disc.makeChamfer(0.6, [e for e in disc.Edges if type(e.Curve).__name__ == "Circle" and abs(e.BoundBox.ZMin - L) < 1e-6])
    disc = _holes(disc, _ring(o["hole_count"], o["pcd_mm"], 0), 3.4, L - 9.5, 12)
    disc = disc.cut(_cyl(8, 12, L - 10))
    hub = _cyl(19.5, 12, 4).cut(_cyl(i["diameter_mm"] / 2, 20, 0))
    return [("reducer housing", hs, "steel", (0.74, 0.75, 0.77)), ("reducer output", disc, "steel", None), ("reducer hub", hub, "steel", None)]


STEP_OUT = {"motor": -150, "reducer": -45, "J3 seat": 35, "custom_part": 95, "screw": 150}      # 爆炸图：各件沿轴线挪多少


def parts(lib, module, explode=False):
    """模组的展示件 → [(组, 名称, 形体, 外观, 颜色)]。自制件、螺钉用装配体里的真形体，电机、减速器用上面的展示外形；
    轴线放平、输出端朝左。lib(id) → 零件数据；module：打开着的 J3-module 文档。"""
    out = [("motor", *q) for q in motor(lib("servo_motor.yaskawa-electric-corporation.sgm7j-02a-6"))]
    out += [("reducer", *q) for q in reducer(lib("reducer.harmonic-drive-llc.csf-25-100-2uh"))]
    for o in module.Objects:
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not sh.Solids or o.TypeId == "Assembly::AssemblyObject":
            continue
        if o.Label in ("custom_part", "J3 seat"):
            out.append((o.Label, "flange" if o.Label == "custom_part" else "seat", sh, "steel", None))
        elif o.Name.startswith("GB70_1"):
            out.append(("screw", o.Name, sh, "steel", (0.06, 0.06, 0.065)))
    rot = App.Placement(V(), App.Rotation(V(0, 1, 0), -90))
    res = []
    for g, n, sh, k, c in out:
        sh = sh.copy()
        if explode:
            sh.translate(V(0, 0, STEP_OUT[g]))
        sh.Placement = rot.multiply(sh.Placement)
        res.append((g, n, sh, k, c))
    return res


def camera(bb, az=-38.0, el=16.0, dist=6.2, fov=13.0):
    """长焦，从输出端一侧、略高处看"""
    a, e = math.radians(az), math.radians(el)
    q = V(math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))
    pos = bb.Center + q * (bb.DiagonalLength / 2 * dist)
    return {"type": "perspective", "pos": pos, "dir": (bb.Center - pos).normalize(), "up": V(0, 0, 1), "fov": fov}
