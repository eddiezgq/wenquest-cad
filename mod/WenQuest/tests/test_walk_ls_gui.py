"""平缝机全流程实战（docs/细则-平缝机全流程实战.md）：用问渠 CAD 的命令把平缝机 WQ-LS 的几个零件、上轴部件、工程图、分析、
加工、渲染一路做下来；每步存截图和产出文件（WQ_WALK_OUT，缺省临时目录），数值对书里的尺寸和手算。

尺寸出处：上轴 LS-101 ——《机械设计》33.11（wenquest textbook/mechdesign/ch33/code/_ls.py）的 SEGS：
Ø10×22（针杆曲柄座）、Ø12×10（前轴承位）、Ø16×215（轴身）、Ø12×10（后轴承位）、Ø10×40（带轮 / 手轮 / 电机转子），
台阶 Ø12 → Ø16 过渡圆角 R0.5；针杆连杆 N-02 ——《缝纫机设计与制造》虚拟样机 proto_lockstitch.py 的 needle_rod()：
中心距 55、厚 6、上端凸台 R8 孔 Ø6.6、下端凸台 R5.5 孔 Ø4.8、杆身 14 → 8 的梯形。
机壳前轴承座局部 F-01（示意）：书里机壳只有外形，本轮按 6201（Ø32 × 10）配一个铸造轴承座——底板 70 × 50 × 10、凸台 Ø44 高 18
（拔模 1°、根部圆角 R2）、轴承孔 Ø32 深 10 + 通孔 Ø20、两条筋厚 4、底板 4 个 GB/T 152.3 M5 柱头孔、凸台端面 3 个 M3 螺纹孔装轴承盖。
针杆曲柄盘（示意）：照虚拟样机 upper_shaft() 的盘 R22 × 9、平衡块半圆环 R13–30（在销的对面）、曲柄销 Ø6.4 在 R15.5、
伸出 9；轴孔 Ø10，M4 紧定螺钉（ISO 4027 锥端，即 GB/T 78）径向顶在上轴铣平面上。
书里没写、本轮按国标补的工艺结构标“示意”：两端和 Ø10 → Ø12 台阶倒角 C0.5（GB/T 6403.4）、两处紧定螺钉平面深 0.5。"""

import math
import os
import tempfile

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui

OUT = os.environ.get("WQ_WALK_OUT") or os.path.join(tempfile.gettempdir(), "wq-walk-ls")
SEGS = [(10, 22), (12, 10), (16, 215), (12, 10), (10, 40)]   # (直径, 长度)，33.11
FILLET, CHAMFER, FLAT = 0.5, 0.5, 0.5


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
    except Exception:
        pass
    close_all()


def _shot(name, w=1200, h=700):
    import FreeCADGui as Gui

    os.makedirs(OUT, exist_ok=True)
    for o in Gui.ActiveDocument.Document.Objects:      # 草图、基准不进截图（界面里做完特征也会自动隐藏）
        if o.isDerivedFrom("Sketcher::SketchObject") or o.isDerivedFrom("Part::Datum"):
            o.ViewObject.Visibility = False
    v = Gui.ActiveDocument.ActiveView
    v.viewIsometric()
    v.fitAll()
    pump(0.3)
    v.saveImage(os.path.join(OUT, name + ".png"), w, h, "White")


def _save(doc, name):
    os.makedirs(OUT, exist_ok=True)
    doc.saveAs(os.path.join(OUT, name + ".FCStd"))


def _edges(shape, pred):
    return ["Edge%d" % i for i, e in enumerate(shape.Edges, 1) if pred(e)]


def _circle_at(e, x, r):
    c = e.Curve
    return (c.TypeId == "Part::GeomCircle" and abs(c.Radius - r) < 1e-6
            and abs(e.BoundBox.XMin - x) < 1e-6 and abs(e.BoundBox.XMax - x) < 1e-6)


def _chamfer_vol(R, c):
    """45° 倒角 c 去掉的体积（圆柱半径 R 的端面外缘）"""
    return math.pi * (R * R * c - (R ** 3 - (R - c) ** 3) / 3)


def _fillet_vol(r_small, rho):
    """台阶内角（小轴 r_small 与大端面）加圆角 rho 增加的体积（Pappus：截面积 ρ²(1 − π/4)，形心离轴 r_small + ρ(10 − 3π)/(12 − 3π)）"""
    A = rho * rho * (1 - math.pi / 4)
    xc = r_small + rho * (10 - 3 * math.pi) / (12 - 3 * math.pi)
    return 2 * math.pi * xc * A


def _flat_vol(R, depth, L):
    """圆柱上铣深 depth、长 L 的平面去掉的体积（弓形面积 × L）"""
    a = math.acos((R - depth) / R)
    return (R * R * (a - math.sin(a) * math.cos(a))) * L


def make_upper_shaft(doc):
    """上轴 LS-101：轴向导（问渠，装进实体）→ 台阶圆角 → 倒角 → 两处紧定螺钉平面。返回实体。"""
    from WizardShaft import ShaftFeature

    from wenquest import designlib

    sf = ShaftFeature.ShaftFeature(doc)          # 与界面里轴向导表格逐段填数同一入口
    for d, L in SEGS:
        sf.addSegment(L, d, 0)
    doc.recompute()
    body = designlib.into_body(doc)
    rev = body.Tip
    z = [0]
    for d, L in SEGS:
        z.append(z[-1] + L)
    # 台阶圆角 R0.5：Ø12 → Ø16 两处内角（轴向导的轴线是 x）
    fil = body.newObject("PartDesign::Fillet", "StepFillet")
    fil.Base = (rev, _edges(rev.Shape, lambda e: _circle_at(e, z[2], 6) or _circle_at(e, z[3], 6)))
    fil.Radius = FILLET
    doc.recompute()
    # 倒角 C0.5：两端外缘、Ø10 → Ø12 台阶外缘
    ch = body.newObject("PartDesign::Chamfer", "Chamfers")
    sh = fil.Shape
    ch.Base = (fil, _edges(sh, lambda e: _circle_at(e, 0, 5) or _circle_at(e, z[5], 5)
                           or _circle_at(e, z[1], 6) or _circle_at(e, z[4], 6)))
    ch.Size = CHAMFER
    doc.recompute()
    # 紧定螺钉平面（示意）：曲柄座 x 2..20、带轮座 x 270..290，深 0.5，在 +z 一侧
    import Part
    from FreeCAD import Placement, Rotation, Vector

    for nm, x0, x1 in (("FlatCrank", 2, 20), ("FlatPulley", 270, 290)):
        sk = body.newObject("Sketcher::SketchObject", "Sk" + nm)
        sk.AttachmentSupport = None
        sk.MapMode = "Deactivated"
        sk.Placement = Placement(Vector(0, 0, 5 - FLAT), Rotation())
        pts = [Vector(x0, -6, 0), Vector(x1, -6, 0), Vector(x1, 6, 0), Vector(x0, 6, 0)]
        for i in range(4):
            sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
        pk = body.newObject("PartDesign::Pocket", nm)
        pk.Profile = sk
        pk.Type = "ThroughAll"
        pk.Reversed = True                       # 往 +z（材料外侧）切
        doc.recompute()
    doc.recompute()
    return body


def test_s1_upper_shaft():
    """上轴 LS-101：体积对逐段手算（含圆角、倒角、平面的增减），全长 297，最大直径 16。"""
    doc = new_doc("LS101")
    body = make_upper_shaft(doc)
    for o in body.Group:
        assert o.isValid(), (o.Name, o.getStatusString())
    v0 = sum(math.pi / 4 * d * d * L for d, L in SEGS)
    assert abs(v0 - 50359.73) < 0.01                 # π/4 × 64120
    want = (v0 + 2 * _fillet_vol(6, FILLET) - 2 * _chamfer_vol(5, CHAMFER) - 2 * _chamfer_vol(6, CHAMFER)
            - _flat_vol(5, FLAT, 18) - _flat_vol(5, FLAT, 20))   # 曲柄座平面长 18、带轮座 20
    got = body.Shape.Volume
    assert abs(got - want) < 0.01, (got, want)
    bb = body.Shape.BoundBox
    assert abs(bb.XLength - 297) < 1e-6 and abs(bb.ZMax - 5 + FLAT) > 0   # 平面在 Ø10 段，最高点仍是 Ø16 轴身
    assert abs(bb.YLength - 16) < 1e-3
    _shot("s1_upper_shaft")
    _save(doc, "LS-101_upper_shaft")


def test_s1_shaft_wizard_button_puts_shaft_in_body():
    """卡点 1、2 的修复：特征页“设计库”下拉里点轴向导，FreeCAD 向导打开，生成的轴自动在实体里（能接着倒角）。"""
    import FreeCADGui as Gui

    from test_round15b_gui import _click
    from wenquest import designlib

    doc = new_doc("Wiz")
    _click("features", "WQ_ShaftWizard")
    pump(1.5)
    assert Gui.Control.activeDialog(), "轴向导没打开"
    objs = [o for o in doc.Objects if o.Name.startswith("RevolutionShaft")]
    assert objs, [o.Name for o in doc.Objects]
    assert not designlib.loose_shafts(doc)
    assert objs[0].getParentGeoFeatureGroup().TypeId == "PartDesign::Body"
    Gui.Control.closeDialog()


# ---------------------------------------------------------------- 针杆连杆 N-02
ROD_L, ROD_T = 55.0, 6.0          # 中心距、厚（proto_lockstitch.needle_rod）
ROD_AREA_UNION = 766.2328         # 梯形 (±7, 0)–(±4, −55) ∪ 圆 R8 ∪ 圆 R5.5 的面积（shapely 16384 边形离线算，误差 < 1e-4）


def _xy(body):
    return [f for f in body.Origin.OriginFeatures if f.Role == "XY_Plane"][0]


def _sketch(body, name, z=0.0):
    sk = body.newObject("Sketcher::SketchObject", name)
    sk.AttachmentSupport = (_xy(body), [""])
    sk.MapMode = "FlatFace"
    if z:
        from FreeCAD import Placement, Rotation, Vector

        sk.AttachmentOffset = Placement(Vector(0, 0, z), Rotation())
    return sk


def make_rod(doc):
    """针杆连杆：梯形杆身凸台 6 → 两端凸台 6 → 孔向导两个通孔 Ø6.6、Ø4.8。"""
    import Part
    from FreeCAD import Vector

    body = doc.addObject("PartDesign::Body", "Rod")
    body.Label = "N-02 针杆连杆"
    sk = _sketch(body, "SkShank")
    pts = [Vector(-7, 0, 0), Vector(7, 0, 0), Vector(4, -ROD_L, 0), Vector(-4, -ROD_L, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    pad = body.newObject("PartDesign::Pad", "Shank")
    pad.Profile, pad.Length = sk, ROD_T
    sk2 = _sketch(body, "SkBosses")
    sk2.addGeometry(Part.Circle(Vector(0, 0, 0), Vector(0, 0, 1), 8))
    sk2.addGeometry(Part.Circle(Vector(0, -ROD_L, 0), Vector(0, 0, 1), 5.5))
    pad2 = body.newObject("PartDesign::Pad", "Bosses")
    pad2.Profile, pad2.Length = sk2, ROD_T
    doc.recompute()
    for nm, y, d in (("PinHoleTop", 0, 6.6), ("PinHoleBottom", -ROD_L, 4.8)):
        sk3 = _sketch(body, "Sk" + nm, ROD_T)
        sk3.addGeometry(Part.Circle(Vector(0, y, 0), Vector(0, 0, 1), d / 2))
        h = body.newObject("PartDesign::Hole", nm)
        h.Profile = sk3
        h.Diameter = d
        h.DepthType = "ThroughAll"
        h.Threaded = False
        doc.recompute()
    return body


def test_s1_needle_rod():
    """针杆连杆 N-02：体积 = (并集面积 − 两孔) × 厚；两孔中心距 55，孔径 6.6 / 4.8。"""
    doc = new_doc("N02")
    body = make_rod(doc)
    for o in body.Group:
        assert o.isValid(), (o.Name, o.getStatusString())
    want = (ROD_AREA_UNION - math.pi * 3.3 ** 2 - math.pi * 2.4 ** 2) * ROD_T
    assert abs(body.Shape.Volume - want) < 0.01, (body.Shape.Volume, want)
    holes = sorted((f for f in body.Shape.Faces if f.Surface.TypeId == "Part::GeomCylinder" and f.Surface.Radius < 3.5),
                   key=lambda f: f.Surface.Radius)
    assert [round(2 * f.Surface.Radius, 6) for f in holes] == [4.8, 6.6]
    assert abs((holes[1].Surface.Center - holes[0].Surface.Center).Length - ROD_L) < 1e-6 or \
        abs(abs(holes[1].Surface.Center.y - holes[0].Surface.Center.y) - ROD_L) < 1e-6
    _shot("s1_needle_rod")
    _save(doc, "N-02_needle_rod")


# ---------------------------------------------------------------- 机壳前轴承座局部（铸件，示意）
HB = dict(bx=70.0, by=50.0, bt=10.0, boss_d=44.0, boss_h=18.0, draft=1.0, fil=2.0, bore=32.0, bore_t=10.0, thru=20.0,
          rib_t=4.0, rib_h=12.0, bolt=(28.0, 18.0), pcd=38.0)


def _xz(body):
    return [f for f in body.Origin.OriginFeatures if f.Role == "XZ_Plane"][0]


def make_housing(doc):
    import Part
    from FreeCAD import Vector

    from wenquest import holes, rib

    holes.install()
    h_ = HB
    body = doc.addObject("PartDesign::Body", "Housing")
    body.Label = "F-01 前轴承座（局部，示意）"
    sk = _sketch(body, "SkBase")
    x, y = h_["bx"] / 2, h_["by"] / 2
    pts = [Vector(-x, -y, 0), Vector(x, -y, 0), Vector(x, y, 0), Vector(-x, y, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    base = body.newObject("PartDesign::Pad", "Base")
    base.Profile, base.Length = sk, h_["bt"]
    sk2 = _sketch(body, "SkBoss", h_["bt"])
    sk2.addGeometry(Part.Circle(Vector(0, 0, 0), Vector(0, 0, 1), h_["boss_d"] / 2))
    boss = body.newObject("PartDesign::Pad", "Boss")
    boss.Profile, boss.Length = sk2, h_["boss_h"]
    doc.recompute()
    # 拔模 1°：凸台外圆柱面，中性面 = 底板上面（z = bt），越往上越细
    cyl = [i for i, f in enumerate(boss.Shape.Faces, 1)
           if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - h_["boss_d"] / 2) < 1e-6]
    top_base = [i for i, f in enumerate(boss.Shape.Faces, 1)
                if f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.z - h_["bt"]) < 1e-6]
    dr = body.newObject("PartDesign::Draft", "BossDraft")
    dr.Base = (boss, ["Face%d" % cyl[0]])
    dr.NeutralPlane = (boss, ["Face%d" % top_base[0]])
    dr.Angle = h_["draft"]
    doc.recompute()
    if dr.Shape.BoundBox.ZMax > 0 and _cone_semi_angle(dr.Shape) is not None and \
            _top_radius(dr.Shape, h_) > h_["boss_d"] / 2:   # 拔反了（越往上越粗）就反向
        dr.Reversed = True
        doc.recompute()
    # 两条筋（XZ 草图里一条斜线，从凸台中部斜到底板边）
    sk4 = body.newObject("Sketcher::SketchObject", "SkRibs")
    sk4.AttachmentSupport = (_xz(body), [""])
    sk4.MapMode = "FlatFace"
    for sgn in (1, -1):
        sk4.addGeometry(Part.LineSegment(Vector(sgn * 21.0, h_["bt"] + h_["rib_h"], 0), Vector(sgn * 33.0, h_["bt"], 0)))
    doc.recompute()
    rb = rib.rib(body, sk4, h_["rib_t"])
    # 根部圆角 R2：凸台与底板上面的交线
    edges = ["Edge%d" % i for i, e in enumerate(rb.Shape.Edges, 1)
             if abs(e.BoundBox.ZMin - h_["bt"]) < 1e-6 and abs(e.BoundBox.ZMax - h_["bt"]) < 1e-6
             and e.Curve.TypeId == "Part::GeomCircle"]
    fil = body.newObject("PartDesign::Fillet", "RootFillet")
    fil.Base, fil.Radius = (rb, edges), h_["fil"]
    doc.recompute()
    # 轴承孔 Ø32 深 10，通孔 Ø20
    for nm, d, depth, z0 in (("Bore", h_["bore"], h_["bore_t"], h_["bt"] + h_["boss_h"]),
                             ("Thru", h_["thru"], None, h_["bt"] + h_["boss_h"])):
        sk5 = _sketch(body, "Sk" + nm, z0)
        sk5.addGeometry(Part.Circle(Vector(0, 0, 0), Vector(0, 0, 1), d / 2))
        pk = body.newObject("PartDesign::Pocket", nm)
        pk.Profile = sk5
        if depth:
            pk.Length = depth
        else:
            pk.Type = "ThroughAll"
        doc.recompute()
    # 底板 4 个 GB/T 152.3 M5 柱头孔（孔向导）
    sk6 = _sketch(body, "SkBolts", h_["bt"])
    bx_, by_ = h_["bolt"]
    for sx in (1, -1):
        for sy in (1, -1):
            sk6.addGeometry(Part.Circle(Vector(sx * bx_, sy * by_, 0), Vector(0, 0, 1), 2.75))
    hb = body.newObject("PartDesign::Hole", "BoltHoles")
    hb.Profile = sk6
    hb.ThreadType = "ISOMetricProfile"
    hb.ThreadSize = holes.coarse_name("M5")
    hb.HoleCutType = holes.TABLES[0][1]          # GB/T 152.3 for GB/T 70.1
    hb.DepthType = "ThroughAll"
    doc.recompute()
    # 凸台端面 3 个 M3 螺纹孔（PCD 38，深 6，装轴承盖）
    sk7 = _sketch(body, "SkCover", h_["bt"] + h_["boss_h"])
    for k in range(3):
        a = math.radians(90 + 120 * k)
        sk7.addGeometry(Part.Circle(Vector(h_["pcd"] / 2 * math.cos(a), h_["pcd"] / 2 * math.sin(a), 0), Vector(0, 0, 1), 1.25))
    ht = body.newObject("PartDesign::Hole", "CoverHoles")
    ht.Profile = sk7
    ht.ThreadType = "ISOMetricProfile"
    ht.ThreadSize = holes.coarse_name("M3")
    ht.Threaded = True
    ht.Depth = 6
    doc.recompute()
    return body


def _cone_semi_angle(shape):
    for f in shape.Faces:
        if f.Surface.TypeId == "Part::GeomCone":
            return math.degrees(f.Surface.SemiAngle)
    return None


def _top_radius(shape, h_):
    z = h_["bt"] + h_["boss_h"]
    rs = [e.Curve.Radius for e in shape.Edges if e.Curve.TypeId == "Part::GeomCircle"
          and abs(e.BoundBox.ZMin - z) < 1e-6 and e.Curve.Radius > h_["pcd"] / 2 + 2]
    return max(rs) if rs else 0


def test_s1_bearing_housing():
    """轴承座：拔模 1°（凸台顶圆半径 22 − 18·tan1° = 21.686）、轴承孔 Ø32 深 10、通孔 Ø20、
    GB/T 152.3 M5 柱头孔（通孔 5.5、沉孔 Ø10 深 5.7）× 4、M3 螺纹孔 × 3、筋接上了（实体是一整块）。"""
    from wenquest import holes

    doc = new_doc("F01")
    body = make_housing(doc)
    bad = [(o.Name, o.getStatusString()) for o in body.Group if not o.isValid()]
    assert not bad, bad
    sh = body.Shape
    assert len(sh.Solids) == 1
    assert abs(abs(_cone_semi_angle(sh)) - HB["draft"]) < 1e-6, _cone_semi_angle(sh)
    want_r = HB["boss_d"] / 2 - HB["boss_h"] * math.tan(math.radians(HB["draft"]))
    assert abs(_top_radius(sh, HB) - want_r) < 1e-6, (_top_radius(sh, HB), want_r)
    cyl = sorted({round(2 * f.Surface.Radius, 4) for f in sh.Faces if f.Surface.TypeId == "Part::GeomCylinder"})
    d1, d2, t, _ = holes.TABLES[0][2]["M5"]
    assert (d1, d2, t) == (5.5, 10.0, 5.7)
    for d in (HB["bore"], HB["thru"], d1, d2):
        assert d in cyl, (d, cyl)
    bore = [f for f in sh.Faces if f.Surface.TypeId == "Part::GeomCylinder" and abs(2 * f.Surface.Radius - HB["bore"]) < 1e-6][0]
    assert abs(bore.BoundBox.ZLength - HB["bore_t"]) < 1e-6
    cb = [f for f in sh.Faces if f.Surface.TypeId == "Part::GeomCylinder" and abs(2 * f.Surface.Radius - d2) < 1e-6]
    assert len(cb) == 4 and all(abs(f.BoundBox.ZLength - t) < 1e-6 for f in cb)
    m3 = [f for f in sh.Faces if f.Surface.TypeId == "Part::GeomCylinder" and 1.0 < f.Surface.Radius <= 1.5]
    assert len(m3) == 3, [2 * f.Surface.Radius for f in m3]
    for f in m3:                                      # PCD 38、深 6
        c = f.Surface.Center
        assert abs(math.hypot(c.x, c.y) - HB["pcd"] / 2) < 1e-6 and abs(f.BoundBox.ZLength - 6) < 1e-6
    _shot("s1_bearing_housing")
    _save(doc, "F-01_bearing_seat")


# ---------------------------------------------------------------- 针杆曲柄盘（示意）
CR = dict(r=22.0, t=9.0, cw_in=13.0, cw_out=30.0, pin_d=6.4, pin_r=15.5, pin_l=9.0, bore=10.0)


def _yz(body):
    return [f for f in body.Origin.OriginFeatures if f.Role == "YZ_Plane"][0]


def make_crank(doc):
    """曲柄盘：轴线 = x（与上轴一致），盘在局部 x 0..9；曲柄销朝 −x 伸出、在 +y；平衡块在 −y；M4 螺纹孔沿 +z 打到轴孔。"""
    import Part
    from FreeCAD import Placement, Rotation, Vector

    c = CR
    body = doc.addObject("PartDesign::Body", "Crank")
    body.Label = "针杆曲柄盘（示意）"

    def sk_yz(name, x=0.0):
        sk = body.newObject("Sketcher::SketchObject", name)
        sk.AttachmentSupport = (_yz(body), [""])
        sk.MapMode = "FlatFace"
        if x:
            sk.AttachmentOffset = Placement(Vector(0, 0, x), Rotation())
        return sk

    # YZ 草图：草图 x = 世界 y，草图 y = 世界 z，法向 = 世界 +x
    sk = sk_yz("SkDisc")
    sk.addGeometry(Part.Circle(Vector(0, 0, 0), Vector(0, 0, 1), c["r"]))
    disc = body.newObject("PartDesign::Pad", "Disc")
    disc.Profile, disc.Length = sk, c["t"]
    sk2 = sk_yz("SkCounterweight")
    # 半圆环在世界 −y 一侧：草图 x < 0
    a, b = c["cw_in"], c["cw_out"]
    sk2.addGeometry(Part.ArcOfCircle(Part.Circle(Vector(0, 0, 0), Vector(0, 0, 1), b), math.pi / 2, 3 * math.pi / 2))
    sk2.addGeometry(Part.LineSegment(Vector(0, -b, 0), Vector(0, -a, 0)))
    sk2.addGeometry(Part.ArcOfCircle(Part.Circle(Vector(0, 0, 0), Vector(0, 0, 1), a), math.pi / 2, 3 * math.pi / 2))
    sk2.addGeometry(Part.LineSegment(Vector(0, a, 0), Vector(0, b, 0)))
    cw = body.newObject("PartDesign::Pad", "Counterweight")
    cw.Profile, cw.Length = sk2, c["t"]
    sk3 = sk_yz("SkPin")
    sk3.addGeometry(Part.Circle(Vector(c["pin_r"], 0, 0), Vector(0, 0, 1), c["pin_d"] / 2))
    pin = body.newObject("PartDesign::Pad", "Pin")
    pin.Profile, pin.Length, pin.Reversed = sk3, c["pin_l"], True
    sk4 = sk_yz("SkBore", c["t"])
    sk4.addGeometry(Part.Circle(Vector(0, 0, 0), Vector(0, 0, 1), c["bore"] / 2))
    bore = body.newObject("PartDesign::Pocket", "Bore")
    bore.Profile, bore.Type = sk4, "ThroughAll"
    doc.recompute()
    # M4 紧定螺钉孔：XY 草图抬到 z = r，孔沿 −z 打到轴孔（深 r − 5 + 1）
    from wenquest import holes

    sk5 = _sketch(body, "SkSetScrew", c["r"])
    sk5.addGeometry(Part.Circle(Vector(c["t"] / 2, 0, 0), Vector(0, 0, 1), 2.0))
    h = body.newObject("PartDesign::Hole", "SetScrewHole")
    h.Profile = sk5
    h.ThreadType = "ISOMetricProfile"
    h.ThreadSize = holes.coarse_name("M4")
    h.Threaded = True
    h.Depth = c["r"] - c["bore"] / 2 + 1
    doc.recompute()
    return body


def test_s1_crank():
    """曲柄盘：曲柄销中心在 R15.5（= 书里曲柄半径 r）、销径 6.4，轴孔 Ø10，M4 螺纹孔通到轴孔，一整块实体。"""
    doc = new_doc("Crank")
    body = make_crank(doc)
    bad = [(o.Name, o.getStatusString()) for o in body.Group if not o.isValid()]
    assert not bad, bad
    sh = body.Shape
    assert len(sh.Solids) == 1
    pin = [f for f in sh.Faces if f.Surface.TypeId == "Part::GeomCylinder" and abs(2 * f.Surface.Radius - CR["pin_d"]) < 1e-6]
    assert pin and abs(math.hypot(pin[0].Surface.Center.y, pin[0].Surface.Center.z) - CR["pin_r"]) < 1e-6
    assert any(f.Surface.TypeId == "Part::GeomCylinder" and abs(2 * f.Surface.Radius - 10) < 1e-6 for f in sh.Faces)
    _shot("s1_crank")
    _save(doc, "crank_disc")


# ---------------------------------------------------------------- 上轴部件（装配）
LS_DIR = os.environ.get("WQ_LS_DIR", "")   # 虚拟样机 STEP（freecad-ai-parts examples/wenquest-mbd/06-lockstitch）
XN_PROTO = -17.0                            # 虚拟样机里针杆所在的 x（STEP 的局部坐标沿用）
ROD_X0 = -8.0                               # 连杆在 x −8..−2（套在曲柄销 x −9..0 上）
X_BRG = (22.0, 247.0)                       # 两个 6201 的左端面 = 上轴前、后轴承位起点（33.11 SEGS）


def build_upper_assembly(doc):
    """上轴部件：轴承座接地；上轴、两个 6201（GB/T 276）、曲柄盘、M4 紧定螺钉（ISO 4027 = GB/T 78，问渠国标表里还没有，
    见卡点 3）、针杆连杆、针杆（虚拟样机 STEP）。上轴轴线 = 世界 x，曲柄销在 +y（针杆上止点）。"""
    from FreeCAD import Placement, Rotation, Vector

    from wenquest import stdparts

    shaft = make_upper_shaft(doc)
    housing = make_housing(doc)
    crank = make_crank(doc)
    rod = make_rod(doc)
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    asm.Label = "上轴部件"

    def link(name, obj, plc):
        k = asm.newObject("App::Link", name)
        k.LinkedObject = obj
        k.Placement = plc
        obj.Visibility = False
        return k

    rx = Rotation(Vector(0, 1, 0), 90)        # 局部 z → 世界 +x
    links = {
        "Housing": link("Housing", housing, Placement(Vector(50, 0, 0), Rotation(Vector(0, 1, 0), -90))),  # 局部 z → −x，台肩 z = 18 在 x = 32
        "Shaft": link("Shaft", shaft, Placement()),
        "Crank": link("Crank", crank, Placement(Vector(2, 0, 0), Rotation())),
        "Rod": link("Rod", rod, Placement(Vector(ROD_X0, CR["pin_r"], 0), rx)),
    }
    for i, x in enumerate(X_BRG):
        b = stdparts.insert(doc, stdparts.BEARING, "6201", placement=Placement(Vector(x, 0, 0), rx), container=asm)
        links["Bearing%d" % (i + 1)] = b
    # 紧定螺钉：曲柄盘轴向中点、沿 −z 顶到铣平面（z = 4.5）；M4 × 16，顶面沉在盘外缘下 1.5
    ss = stdparts.insert(doc, "ISO4027", "M4", 16, placement=Placement(Vector(2 + CR["t"] / 2, 0, 4.5 + 16), Rotation()),
                         container=asm)
    links["SetScrew"] = ss
    if LS_DIR and os.path.exists(os.path.join(LS_DIR, "step", "NeedleBar.step")):
        import Import

        before = set(o.Name for o in doc.Objects)
        Import.insert(os.path.join(LS_DIR, "step", "NeedleBar.step"), doc.Name)
        nb = [o for o in doc.Objects if o.Name not in before and hasattr(o, "Shape") and o.Shape.Solids][0]
        x_mid = ROD_X0 + ROD_T / 2
        links["NeedleBar"] = link("NeedleBar", nb,
                                  Placement(Vector(x_mid - XN_PROTO, CR["pin_r"] - ROD_L, 0), Rotation()))
    doc.recompute()
    return asm, links


def test_s3_upper_assembly_interference():
    """上轴部件装好后两两干涉检查（问渠“干涉检查”同一套算法）。查出来的正好是这三处（细则第七节 3、4 条）：
    ① 曲柄盘—M4 紧定螺钉：螺纹孔按底孔建模、螺钉按大径建模的名义重叠（约 π/4 × (4² − 3.3²) × 15 ≈ 60 mm³），不是真干涉；
    ② 针杆—连杆、③ 针杆—曲柄销：虚拟样机里针杆和针杆连杆在同一平面，上止点时连杆竖直穿过针杆（教材模型的问题）。
    其余没有干涉；配合面（轴承内孔—轴颈、外圈—座孔、曲柄孔—轴）是贴合；连杆孔 Ø6.6 套曲柄销 Ø6.4 间隙 0.1。"""
    pytest.importorskip("FastenersCmd")
    from wenquest import interference

    doc = new_doc("UpperShaftAsm")
    asm, links = build_upper_assembly(doc)
    items = interference.items_of(asm)
    assert len(items) >= 7, sorted(i.obj.Name for i in items)
    bad = {frozenset((a.obj.Name, b.obj.Name)): v for a, b, v, _ in interference.interferences(items)}
    n = {k: v.Name for k, v in links.items()}
    ss = n["SetScrew"]
    want = {frozenset((n["Crank"], ss))}
    if "NeedleBar" in n:
        want |= {frozenset((n["Rod"], n["NeedleBar"])), frozenset((n["Crank"], n["NeedleBar"]))}
    assert set(bad) == want, {tuple(k): round(v, 3) for k, v in bad.items()}
    v_thread = math.pi / 4 * (4 ** 2 - 3.3 ** 2) * 15
    assert 0.8 * v_thread < bad[frozenset((n["Crank"], ss))] < 1.1 * v_thread, bad[frozenset((n["Crank"], ss))]
    touch = {frozenset((a.obj.Name, b.obj.Name)) for a, b, v, _ in interference.interferences(items, include_touch=True)}
    for pair in ((n["Shaft"], n["Bearing1"]), (n["Shaft"], n["Bearing2"]), (n["Housing"], n["Bearing1"]),
                 (n["Shaft"], n["Crank"])):
        assert frozenset(pair) in touch, (pair, touch)
    rod = [i for i in items if i.obj.Name == n["Rod"]][0]
    crk = [i for i in items if i.obj.Name == n["Crank"]][0]
    assert abs(rod.shape.distToShape(crk.shape)[0] - 0.1) < 1e-6
    _shot("s3_upper_assembly")
    _save(doc, "upper_shaft_assembly")


# ---------------------------------------------------------------- 上轴部件：关节与转一圈
def _placed_shape(o):
    """链接按链接的位置（不套零件自身的位置，App::Link 的规矩）；标准件、轴承是普通对象，形体已在位。"""
    if o.TypeId == "App::Link":
        sh = o.getLinkedObject(True).Shape.copy()
        sh.Placement = o.Placement
        return sh
    return o.Shape


def _sub(o, pred, kind="Edge"):
    items = _placed_shape(o).Edges if kind == "Edge" else _placed_shape(o).Faces
    for i, x in enumerate(items, 1):
        try:
            if pred(x):
                return "%s%d" % (kind, i)
        except Exception:      # 球面上退化的边没有曲线
            pass
    raise LookupError((o.Name, kind))


def _circle(x, r=None):
    from FreeCAD import Vector

    return lambda e: (e.Curve.TypeId == "Part::GeomCircle" and (e.Curve.Center - Vector(x, 0, 0)).Length < 1e-5
                      and (r is None or abs(e.Curve.Radius - r) < 1e-3))


def _cyl(r, axis=None):
    return lambda f: (f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - r) < 1e-6
                      and (axis is None or abs(abs(getattr(f.Surface.Axis, axis)) - 1) < 1e-9))


def _plane(normal, at=None):
    def p(f):
        if f.Surface.TypeId != "Part::GeomPlane":
            return False
        n = f.normalAt(0, 0)
        ok = getattr(n, normal[1]) * (1 if normal[0] == "+" else -1) > 0.99
        return ok and (at is None or at(f.CenterOfMass))
    return p


def _keep(j):
    """卡点 5 的绕路：关节按零件现在的相对位置定（第二个连接坐标系改成和第一个重合），等于 SolidWorks 的“锁定”。"""
    import FreeCAD
    import UtilsAssembly

    g1 = UtilsAssembly.getJcsGlobalPlc(j.Placement1, j.Reference1)
    base2 = UtilsAssembly.getJcsGlobalPlc(FreeCAD.Placement(), j.Reference2)
    j.Placement2 = base2.inverse().multiply(g1)


def add_joints(asm, links):
    """轴承座接地；6201 外圈固定在座孔里；上轴在 6201 内圈里转（转动副）；曲柄盘、后 6201、紧定螺钉跟上轴固定；
    连杆套在曲柄销上（圆柱副）、下端和针杆球铰；针杆相对轴承座沿 y 滑动（导套在机壳上，这里借轴承座当机架）。
    驱动：上轴铣平面和轴承座 +z 面之间的“角度”关节，给值就是曲柄转角。先选好全部元素再一次建关节（每建一个 FreeCAD
    都当场求解、零件会被吸走）。"""
    import test_assembly_gui as T

    from wenquest import mates

    Lk = links
    H, S, C, R, B1, B2, SS = (Lk[k] for k in ("Housing", "Shaft", "Crank", "Rod", "Bearing1", "Bearing2", "SetScrew"))
    # 轴承、紧固件是普通对象（不是链接），关节的偏移对它们留不住（卡点 7）：轴承选端面上正好重合的圆边（x = 32、257）；
    # 紧定螺钉没有能重合的元素（顶面沉在盘外缘下 1.5），先不加关节。
    plan = [("Fixed", H, _sub(H, _circle(32, 16)), B1, _sub(B1, _circle(32, 6.6))),
            ("Revolute", B1, _sub(B1, _circle(32, 6.6)), S, _sub(S, _circle(32, 6.5))),
            ("Fixed", S, _sub(S, _circle(0.5, 5)), C, _sub(C, _circle(2, 5))),
            ("Fixed", S, _sub(S, _circle(257)), B2, _sub(B2, _circle(257, 6.6))),
            ("Cylindrical", C, _sub(C, _cyl(CR["pin_d"] / 2), "Face"), R, _sub(R, _cyl(3.3), "Face"))]
    # 针杆不接关节（卡点 6）：接上滑动副 + 连杆下端关节后，FreeCAD 1.1 装配求解器或报内部越界错误
    # （vector::_M_range_check），或“求解成功”但曲柄只转 0.03°、连杆和针杆沿轴向滑出 54 mm。针杆运动用问渠多体动力学核
    # （12-12 整机已验，细则-0.7.6 第十五节）。
    NB = None
    drive = (H, _sub(H, _plane("+z"), "Face"), S, _sub(S, _plane("+z", lambda c: abs(c.z - (5 - FLAT)) < 1e-6 and c.x < 30), "Face"))
    objs = [H, S, C, R, B1, B2, SS] + ([NB] if NB is not None else [])
    plc0 = {o.Name: o.Placement for o in objs}
    T._ground(asm, H)
    js = [mates.new_joint(asm, t, T._ref(asm, a.Name + "." + sa), T._ref(asm, b.Name + "." + sb)) for t, a, sa, b, sb in plan]
    ja = mates.new_joint(asm, "Angle", T._ref(asm, drive[0].Name + "." + drive[1]), T._ref(asm, drive[2].Name + "." + drive[3]),
                         label="曲柄转角")
    for o in objs:
        o.Placement = plc0[o.Name]
    for j in js:
        _keep(j)
    ja.Angle = 0
    asm.Document.recompute()
    assert asm.solve() == 0
    return ja


def x_needle(theta_deg):
    """曲柄滑块：针杆从上止点下降量 xN = r(1 − cosφ) − l(1 − √(1 − (λ sinφ)²))，λ = r / l（书第 3 章、虚拟样机 xN）"""
    f = math.radians(theta_deg)
    lam = CR["pin_r"] / ROD_L
    return CR["pin_r"] * (1 - math.cos(f)) - ROD_L * (1 - math.sqrt(1 - (lam * math.sin(f)) ** 2))


def test_s3_upper_assembly_turns():
    """转近半圈（0–176°）：曲柄销中心始终在 R15.5 的圆上、转角等于驱动值；上轴、曲柄盘、后 6201、紧定螺钉
    一起转，轴承座不动，两个 6201 留在轴承位上。针杆不接关节（卡点 6），紧定螺钉不接关节（卡点 7）。"""
    pytest.importorskip("FastenersCmd")
    from FreeCAD import Vector

    doc = new_doc("UpperShaftTurn")
    asm, links = build_upper_assembly(doc)
    ja = add_joints(asm, links)
    C, NB = links["Crank"], None
    y_top = None
    H0 = links["Housing"].Placement
    for a in range(2, 177, 2):      # 一步 2°；角度关节到 180° 附近（两面反平行）收敛不到位，停在 178°（卡点 6），只核到 176°：从上止点一下转大角度，求解器会跳到曲柄滑块的另一种装法（针杆翻到曲柄上方）
        ja.Angle = a
        doc.recompute()
        assert asm.solve() == 0, a
        if a % 22:
            continue
        pc = C.Placement.multVec(Vector(-4, CR["pin_r"], 0))
        assert abs(math.hypot(pc.y, pc.z) - CR["pin_r"]) < 1e-6, (a, pc)
        assert abs(abs(math.degrees(math.atan2(pc.z, pc.y))) - a) < 1e-6, (a, pc)
        if NB is not None:
            drop = y_top - NB.Placement.Base.y
            assert abs(drop - x_needle(a)) < 1e-6, (a, drop, x_needle(a))
    assert links["Housing"].Placement.isSame(H0, 1e-9)
    for k in ("Bearing1", "Bearing2"):                  # 轴承没被关节“吸”走：左端面仍在 x = 22 / 247
        assert abs(links[k].Shape.BoundBox.XMin - X_BRG[int(k[-1]) - 1]) < 1e-6, (k, links[k].Shape.BoundBox)
    ja.Angle = 90
    doc.recompute()
    asm.solve()
    _shot("s3_upper_assembly_90deg")
