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
CHAMFER_STEP = 0.3   # Ø10 → Ø12 台阶外缘：台阶只宽 1，里面 R0.5 圆角、外面再倒 C0.5 就没有台阶面了（倒角失败），取 C0.3（示意）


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
    # 台阶圆角 R0.5（33.11：“前轴承两侧各有一个台阶，都只有 r = 0.5 的圆角”）：Ø12 → Ø16 两处、Ø10 → Ø12 两处内角
    # （轴向导的轴线是 x）。12-21 有限元时才发现 Ø10 → Ø12 两处原来漏了（截面 I 成了尖角）
    fil = body.newObject("PartDesign::Fillet", "StepFillet")
    fil.Base = (rev, _edges(rev.Shape, lambda e: _circle_at(e, z[2], 6) or _circle_at(e, z[3], 6)
                            or _circle_at(e, z[1], 5) or _circle_at(e, z[4], 5)))
    fil.Radius = FILLET
    doc.recompute()
    # 倒角 C0.5：两端外缘；Ø10 → Ø12 台阶外缘 C0.3（轴承从前端装进去的导入角）
    ch = body.newObject("PartDesign::Chamfer", "Chamfers")
    sh = fil.Shape
    ch.Base = (fil, _edges(sh, lambda e: _circle_at(e, 0, 5) or _circle_at(e, z[5], 5)))
    ch.Size = CHAMFER
    doc.recompute()
    ch2 = body.newObject("PartDesign::Chamfer", "StepChamfers")
    ch2.Base = (ch, _edges(ch.Shape, lambda e: _circle_at(e, z[1], 6) or _circle_at(e, z[4], 6)))
    ch2.Size = CHAMFER_STEP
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
    want = (v0 + 2 * _fillet_vol(6, FILLET) + 2 * _fillet_vol(5, FILLET) - 2 * _chamfer_vol(5, CHAMFER) - 2 * _chamfer_vol(6, CHAMFER_STEP)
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
    """上轴部件：轴承座接地；上轴、两个 6201（GB/T 276）、曲柄盘、M4 紧定螺钉（GB/T 78-2007，细则-对标SW-28 第 4 项加的，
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
    ss = stdparts.insert(doc, "GB78", "M4", 16, placement=Placement(Vector(2 + CR["t"] / 2, 0, 4.5 + 16), Rotation()),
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
    # 细则-对标SW-28 第 3 项：① 归到“螺纹联接（名义）”，不再当干涉；②③ 仍是真干涉
    real, nominal = interference.split_threads(interference.interferences(items))
    assert [frozenset((a.obj.Name, b.obj.Name)) for a, b, _v, _c in nominal] == [frozenset((n["Crank"], ss))]
    assert {frozenset((a.obj.Name, b.obj.Name)) for a, b, _v, _c in real} == want - {frozenset((n["Crank"], ss))}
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

    return lambda e: (e.Curve.TypeId == "Part::GeomCircle" and (e.Curve.Location - Vector(x, 0, 0)).Length < 1e-5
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


def add_joints(asm, links):
    """全部用问渠“就地配合”接（细则-对标SW-28 第 1 项），零件一个都不挪：轴承座接地；6201 外圈固定在座孔里；上轴在 6201
    内圈里转；曲柄盘、后 6201、紧定螺钉跟上轴锁定；连杆套在曲柄销上；针杆沿 y 滑（导套在机壳上，这里借轴承座当机架），
    连杆下端套在针杆上。驱动：上轴的转动配合加“转角驱动”。"""
    import test_assembly_gui as T

    from wenquest import holdmates as HM

    Lk = links
    H, S, C, R, B1, B2, SS, NB = (Lk[k] for k in ("Housing", "Shaft", "Crank", "Rod", "Bearing1", "Bearing2", "SetScrew", "NeedleBar"))
    nb = max((i for i, f in enumerate(NB.Shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder" and abs(abs(f.Surface.Axis.y) - 1) < 1e-6),
             key=lambda i: NB.Shape.Faces[i].Area)
    nb = "Face%d" % (nb + 1)
    plan = [("Fixed", H, _sub(H, _circle(32, 16)), B1, _sub(B1, _circle(32, 6.6))),
            ("Revolute", B1, _sub(B1, _circle(32, 6.6)), S, _sub(S, _circle(32, 6.5))),
            ("Fixed", S, _sub(S, _circle(0.5, 5)), C, _sub(C, _circle(2, 5))),
            ("Fixed", S, _sub(S, _circle(257)), B2, _sub(B2, _circle(257, 6.6))),
            ("Fixed", C, _sub(C, _circle(2, 5)), SS, "Face1"),
            ("Cylindrical", C, _sub(C, _cyl(CR["pin_d"] / 2), "Face"), R, _sub(R, _cyl(3.3), "Face")),
            ("Slider", NB, nb, H, _sub(H, _circle(32, 16))),
            ("Revolute", R, _sub(R, _cyl(2.4), "Face"), NB, nb)]
    T._ground(asm, H)
    plc0 = {k: o.Placement for k, o in Lk.items()}
    js = [HM.join_here(asm, T._ref(asm, a.Name + "." + sa), T._ref(asm, b.Name + "." + sb), t) for t, a, sa, b, sb in plan]
    drive = HM.add_drive(asm, js[1])
    for k, o in Lk.items():
        assert o.Placement.isSame(plc0[k], 1e-6), k          # 接配合时一个零件都没挪
    return drive


def x_needle(theta_deg):
    """曲柄滑块：针杆从上止点下降量 xN = r(1 − cosφ) − l(1 − √(1 − (λ sinφ)²))，λ = r / l（书第 3 章、虚拟样机 xN）"""
    f = math.radians(theta_deg)
    lam = CR["pin_r"] / ROD_L
    return CR["pin_r"] * (1 - math.cos(f)) - ROD_L * (1 - math.sqrt(1 - (lam * math.sin(f)) ** 2))


def test_s3_upper_assembly_turns():
    """细则-对标SW-28 验收 1：针杆、紧定螺钉都接进装配，曲柄从上止点转满 360°。曲柄销在 R15.5 的圆上、转角等于驱动值，
    针杆位移和曲柄滑块公式差 < 1e-6；紧定螺钉跟着转；轴承座不动，两个 6201 留在轴承位上。
    （12-21 做不到：角度关节 0° / 180° 附近方向定不下来、偏移留不住，见卡点 5、6、7。）"""
    pytest.importorskip("FastenersCmd")
    from FreeCAD import Vector

    from wenquest import holdmates as HM

    doc = new_doc("UpperShaftTurn")
    asm, links = build_upper_assembly(doc)
    d = add_joints(asm, links)
    C, NB, SS = links["Crank"], links["NeedleBar"], links["SetScrew"]
    H0, y_top = links["Housing"].Placement, NB.Placement.Base.y
    rel = C.Placement.inverse() * SS.Placement
    pin0 = C.Placement.multVec(Vector(-4, CR["pin_r"], 0))
    start = math.atan2(pin0.z, pin0.y)
    sign, worst = 0, [0.0, 0.0]
    for a in range(5, 361, 5):
        assert HM.turn_to(d, a), (a, d.Proxy.wq_torn)
        pc = C.Placement.multVec(Vector(-4, CR["pin_r"], 0))
        assert abs(math.hypot(pc.y, pc.z) - CR["pin_r"]) < 1e-6, (a, pc)
        turned = math.degrees(math.atan2(pc.z, pc.y) - start)
        sign = sign or (1 if turned > 0 else -1)
        worst[0] = max(worst[0], abs((sign * turned - a + 180) % 360 - 180))
        worst[1] = max(worst[1], abs(y_top - NB.Placement.Base.y - x_needle(a)))
        assert (C.Placement.inverse() * SS.Placement).isSame(rel, 1e-6), a
        if a in (90, 180, 270, 360):
            for o in doc.Objects:                             # 配合的小坐标架不上图
                if "JointType" in o.PropertiesList:
                    o.ViewObject.Visibility = False
            _shot("s3_upper_assembly_%ddeg" % a)
    print("LS-100 转满一圈：曲柄角最大差 %.2e°，针杆位移最大差 %.2e mm" % tuple(worst))
    assert worst[0] < 1e-6 and worst[1] < 1e-6, worst
    assert links["Housing"].Placement.isSame(H0, 1e-9)
    for k in ("Bearing1", "Bearing2"):
        assert abs(links[k].Shape.BoundBox.XMin - X_BRG[int(k[-1]) - 1]) < 1e-6, (k, links[k].Shape.BoundBox)


# ---------------------------------------------------------------- 第 4 步：上轴零件图（A3 国标图框）
# 公差取值：轴承位 Ø12j5——GB/T 275 深沟球轴承、正常负荷、轴径 ≤ 18 取 j5（GB/T 1800.2：j5 在 10–18 为 +0.005 / −0.003）；
# 轴承位圆柱度 0.003、轴肩端面圆跳动 0.008——GB/T 275 表 7（0 级轴承、10–18 档）；Ø10h6（0 / −0.009）是曲柄、带轮座的设计取值；
# 粗糙度 Ra0.8（轴承位）、Ra1.6（其余配合面）为示意（GB/T 275 表 8 公开资料读不全，待核）。
FITS = {12: ("j5", 0.005, -0.003), 10: ("h6", 0.0, -0.009)}


def _vertex_at(view, x, y, tol=1e-3):
    i = 0
    while True:
        try:
            v = view.getVertexByIndex(i)
        except Exception:
            v = None
        if v is None:
            if i > 400:
                break
            i += 1
            continue
        if abs(v.Point.x - x) < tol and abs(v.Point.y - y) < tol:
            return "Vertex%d" % i
        i += 1
    raise LookupError((view.Name, x, y))


def _material(name):
    import Materials

    mm = Materials.MaterialManager()
    for uuid, m in mm.Materials.items():
        if m.Name == name:
            return mm.getMaterial(uuid)
    raise LookupError(name)


def _fem_card(m):
    """有限元材料对象要的那张表：名字 → 带单位的文字。m.Properties 在 27.2 取消，从 PropertyObjects 取。"""
    return {"Name": m.Name, "CardName": m.Name, **{k: str(p.Value) for k, p in m.PropertyObjects.items() if not p.Empty}}


def _vertex_low(view, x, tol=1e-3):
    """视图里 x 处、轴下沿最低的那个顶点（段界：端面、台阶）。"""
    best = None
    for i in range(400):
        try:
            p = view.getVertexByIndex(i)
        except Exception:
            continue
        if p is not None and abs(p.Point.x - x) < tol and (best is None or p.Point.y < best[1]):
            best = (i, p.Point.y)
    if best is None:
        raise LookupError((view.Name, x))
    return "Vertex%d" % best[0]


def _edge_where(view, pred):
    for i in range(400):
        try:
            e = view.getEdgeByIndex(i)
        except Exception:
            continue
        if e is not None and pred(e):
            return "Edge%d" % i
    raise LookupError(view.Name)


def _dim(view, typ, refs, fmt, over=None, under=None, name="Dim"):
    doc = view.Document
    d = doc.addObject("TechDraw::DrawViewDimension", name)
    d.Type = typ
    d.References2D = [(view, refs)]
    d.MeasureType = "Projected"
    view.findParentPage().addView(d)
    d.FormatSpec = fmt
    if over is not None:
        # 和 FreeCAD“孔轴配合”命令写法一样（它的表里没有 j5，卡点 9，只能手填偏差）
        d.EqualTolerance = False
        d.OverTolerance, d.UnderTolerance = over, under
        d.FormatSpecOverTolerance = _tol_fmt(over)
        d.FormatSpecUnderTolerance = _tol_fmt(under)
    doc.recompute()
    return d


def make_shaft_drawing(doc, body):
    """主视图 1:1（轴线水平、铣平面朝上）+ A-A 移出断面（曲柄座平面）；尺寸、公差、基准、形位公差、粗糙度、技术要求、标题栏。"""
    import FreeCAD
    import TechDraw  # noqa: F401

    # 问渠缺省第 4 版（卡点 10、11 的修法）：mm 显示、ISO 128 线型。服务器上是新装，启动时已写；本机测试环境照样补一次
    from wenquest import commands as _cmds
    from wenquest import defaults as _defs

    _cmds._apply_units_now(_defs.apply(FreeCAD.ParamGet, None))
    assert FreeCAD.Units.getSchema() == 6

    from wenquest import custprops, drawing, gdt, newdoc

    custprops.set_text(body, Description="上轴", PartNumber="LS-101")
    body.ShapeMaterial = _material("Steel-1C45")            # 卡点 14：材料库没有国标牌号“45”，只能选等同的欧标 1C45
    _d, page = newdoc.new_drawing("GB_A3_Landscape_NoBinding.svg", doc=doc)
    pump(0.3)
    v = doc.addObject("TechDraw::DrawViewPart", "Main")
    page.addView(v)
    v.Source = [body]
    v.Direction, v.XDirection = FreeCAD.Vector(0, -1, 0), FreeCAD.Vector(1, 0, 0)
    v.ScaleType, v.Scale = "Custom", 1.0
    v.X, v.Y = 205.0, 200.0
    doc.recompute()
    pump(0.5)
    half = sum(L for _d, L in SEGS) / 2                      # 视图坐标原点在轴的中点
    xs = [-half]
    for _d_, L in SEGS:
        xs.append(xs[-1] + L)                              # 段界：0、22、32、247、257、297（相对轴端）
    dims = {}
    # 总长、链式长度（下方一排）
    lx = {k: _vertex_low(v, x) for k, x in enumerate(xs)}
    dims["L297"] = _dim(v, "DistanceX", [lx[0], lx[5]], "%.0f", name="L297")
    dims["L297"].X, dims["L297"].Y = 0.0, -34.0            # 界面里拖到轮廓下面：总长在外、分段在里（GB/T 4458.4）
    for k, (a, b) in enumerate(((0, 1), (1, 2), (3, 4), (4, 5))):
        dims["L%d" % k] = _dim(v, "DistanceX", [lx[a], lx[b]], "%.0f", name="L%d" % k)
        dims["L%d" % k].X, dims["L%d" % k].Y = (xs[a] + xs[b]) / 2, -22.0
    # 直径（带配合代号与偏差）
    # 曲柄座 Ø10 段上面被铣平面占了（2–20），左边又挤着剖切符号和跳动框：Ø10h6 标到 A-A 断面上（见下）
    for nm, x, d in (("D_brg1", xs[1] + 7.5, 12), ("D_body", 0.0, 16),
                     ("D_brg2", xs[3] + 5, 12), ("D_pulley", xs[4] + 12, 10)):
        top = _edge_where(v, lambda e, x=x, r=d / 2: e.Curve.TypeId == "Part::GeomLine" and abs(e.Vertexes[0].Point.y - r) < 1e-6
                          and min(e.Vertexes[0].Point.x, e.Vertexes[-1].Point.x) < x < max(e.Vertexes[0].Point.x, e.Vertexes[-1].Point.x))
        bot = _edge_where(v, lambda e, x=x, r=d / 2: e.Curve.TypeId == "Part::GeomLine" and abs(e.Vertexes[0].Point.y + r) < 1e-6
                          and min(e.Vertexes[0].Point.x, e.Vertexes[-1].Point.x) < x < max(e.Vertexes[0].Point.x, e.Vertexes[-1].Point.x))
        fit = FITS.get(d)
        fmt = "⌀%.0f" + (fit[0] if fit else "")
        dims[nm] = _dim(v, "DistanceY", [top, bot], fmt, *(fit[1:] if fit else (None, None)), name=nm)
        dims[nm].X, dims[nm].Y = x, 22.0                   # 尺寸线落在该段上、数字拖到轮廓上方
    # 基准、形位公差（GB/T 275 表 7）
    brg1_bot = dims["D_brg1"].References2D[0][1][1]
    brg2_bot = dims["D_brg2"].References2D[0][1][1]
    syms = [gdt.add_datum(v, brg1_bot, "A"), gdt.add_datum(v, brg2_bot, "B")]
    syms.append(gdt.add_tolerance(v, dims["D_brg1"].References2D[0][1][0], "cylindricity", "0.003", offset=(18.0, 30.0)))
    syms.append(gdt.add_tolerance(v, dims["D_brg2"].References2D[0][1][0], "cylindricity", "0.003", offset=(40.0, 30.0)))
    # 轴肩端面（Ø16 两端的台阶面）对 A-B 的轴向圆跳动 0.008
    for x0, off in ((xs[2], (30.0, 24.0)), (xs[3], (30.0, 14.0))):   # 左边的框再往上挪，让开剖切符号
        sh = _edge_where(v, lambda e, x0=x0: abs(e.Vertexes[0].Point.x - x0) < 1e-6 and abs(e.Vertexes[-1].Point.x - x0) < 1e-6
                         and abs(abs(e.Vertexes[0].Point.y) - 8) < 1e-6)
        syms.append(gdt.add_tolerance(v, sh, "circular_runout", "0.008", datums=("A-B",), offset=off))
    # A-A 移出断面：曲柄座铣平面中部（距轴端 11），按 GB/T 4458.6 画在剖切位置下方
    sec = doc.addObject("TechDraw::DrawViewSection", "SectionA")
    page.addView(sec)
    sec.BaseView, sec.Source = v, [body]
    sec.SectionNormal = FreeCAD.Vector(-1, 0, 0)
    sec.Direction = FreeCAD.Vector(-1, 0, 0)
    sec.XDirection = FreeCAD.Vector(0, -1, 0)               # 视线 −x、水平 −y：断面图里上方是 z（铣平面朝上）
    sec.SectionOrigin = FreeCAD.Vector(11, 0, 0)
    sec.SectionSymbol = "A"
    sec.ScaleType, sec.Scale = "Custom", 2.0               # 小断面放大 2:1 才看得清
    sec.X, sec.Y = 70.0, 135.0
    doc.recompute()
    pump(0.5)
    # FreeCAD 的剖视图把剖切面后面看得见的 Ø12、Ø16 轮廓也画上了（GB/T 4458.6 叫“剖视”）；移出断面只画切到的那块。
    # TechDraw 没有“只画断面”的开关（卡点 12）：照用户能做的办法——零件 → 截面切一片，单独出视图再打剖面线；
    # 剖视图本身留着（藏起来）只为主视图上的剖切符号“A ↔ A”
    import Part

    face = Part.Face(Part.Wire(body.Shape.slice(FreeCAD.Vector(1, 0, 0), 11.0)[0]))
    slice_ = doc.addObject("Part::Feature", "SliceA")
    slice_.Shape = face
    slice_.Visibility = False
    cut = doc.addObject("TechDraw::DrawViewPart", "CutA")
    page.addView(cut)
    cut.Source = [slice_]
    cut.Direction, cut.XDirection = sec.Direction, sec.XDirection
    cut.ScaleType, cut.Scale = "Custom", 2.0
    cut.X, cut.Y = sec.X, sec.Y
    sec.X = -400.0                                         # 藏到图框外（Visibility=False 会连剖切符号一起藏掉）
    doc.recompute()
    doc.recompute()
    pump(0.5)
    sec = cut
    # 断面里铣平面到对面圆周 9.5：圆的最低点不是顶点，加一个装饰点（卡点 12）
    import FreeCAD as _F

    # 视图原点在这片截面图形的中心，不在轴线上：用截面里唯一那条直线（铣平面）反推轴线位置
    flat = _edge_where(sec, lambda e: e.Curve.TypeId == "Part::GeomLine")
    cz = 4.5 - sec.getEdgeByIndex(int(flat[4:])).Vertexes[0].Point.y
    cv = sec.makeCosmeticVertex(_F.Vector(0, -5.0 - cz, 0))
    dims["Flat"] = _dim(sec, "DistanceY", [flat, "Vertex%d" % _cosmetic_index(sec, cv)], "%.1f", name="Flat")
    dims["Flat"].X = 22.0                                  # 数字挪出圆外
    # 剖面线：45° 细实线、间距 1.2（图上 2.4），GB/T 4457.5 金属。只有截面一片的视图 TechDraw 认不出“面”，
    # 剖面线（SVG 的、几何的都试了）挂不上（卡点 12）：按圆 r5、铣平面 z=4.5 算出每条线的两端，画成装饰线
    import math as _m

    step = 1.2 * _m.sqrt(2)
    k = -7.0
    while k < 7.0:
        disc = 50.0 - k * k
        if disc > 0:
            x1, x2 = (-k - _m.sqrt(disc)) / 2, (-k + _m.sqrt(disc)) / 2
            x2 = min(x2, 4.5 - k)
            if x2 - x1 > 0.05:
                sec.makeCosmeticLine(_F.Vector(x1, x1 + k - cz, 0), _F.Vector(x2, x2 + k - cz, 0), 1, 0.18)
        k += step
    doc.recompute()
    # 断面里的 Ø10h6：截面那段圆弧（断面视图还多画了后面 Ø12、Ø16 的圆，卡点 12）——挑半径最小的
    arcs = [(i, e) for i in range(200) for e in [_edge_or_none(sec, i)]
            if e is not None and "Circle" in e.Curve.TypeId and e.Curve.Radius > 1.0]
    i_arc = min(arcs, key=lambda t: t[1].Curve.Radius)[0]
    dims["D_crank"] = _dim(sec, "Diameter", ["Edge%d" % i_arc], "⌀%.0f" + FITS[10][0], *FITS[10][1:], name="D_crank")
    dims["D_crank"].X, dims["D_crank"].Y = -27.0, 20.0
    dims["Flat"].X, dims["Flat"].Y = 12.0, 0.0
    import FreeCAD as _F  # noqa: F811

    # 轴线（细点画线，GB/T 4457.4 / ISO 128 04 号线），两端伸出轮廓 3 mm。FreeCAD 的“两线中心线”只盖住所选两条线、
    # 伸出量两头对称，“两点中心线”画成竖线；装饰线的线型 Python 设不了（卡点 11）：按国标尺寸一段段画（长划 18、间隔 2.5、点 0.5）
    _chain(v, (-(half + 3.0), 0.0), (half + 3.0, 0.0), 1.0)
    # 断面的十字中心线：只有截面这一片时“面中心线”命令报错（卡点 11），同样画两条装饰线，伸出圆 2 mm
    for a, b in (((-7.0, -cz), (7.0, -cz)), ((0.0, -cz - 7.0), (0.0, -cz + 7.0))):
        _chain(sec, a, b, 2.0, dash=5.0)                   # 小圆的十字线：长划短一些，交点落在长划上
    # 表面粗糙度（GB/T 131）：两轴承座 Ra0.8、曲柄座和带轮座 Ra1.6，其余 Ra3.2 写在标题栏上方。
    # 取值是课程设计常用值（示意）：GB/T 275 表 8 公开渠道读不到原表
    # 轴承座两边紧挨 Ø16 台阶，符号放不下：按 GB/T 131-2006 标在 Ø12 尺寸线上（转 90°，从右读）
    # 带轮座同理（右边轮廓上是跳动框）
    finishes = [_finish(v, "Ra0.8", 0, 0), _finish(v, "Ra0.8", 0, 0), _finish(v, "Ra1.6", 0, 0), _finish(v, "Ra1.6", 0, 0)]
    for f, nm in zip(finishes[:2] + finishes[3:], ("D_brg1", "D_brg2", "D_pulley")):
        dims[nm].Y = 44.0                                  # 数字再往上拖，腾出尺寸线
        _put_tip(f, (float(dims[nm].X) + 5.0, 15.0), 90.0)  # 尺寸数字在线的左边约 5 mm，尖端顶到尺寸线上
    # 曲柄座 Ø10：主视图上面是铣平面、左边是剖切符号，放不下——在 A-A 断面上用带箭头的指引线引出（GB/T 131-2006 6.2）
    lead = doc.addObject("TechDraw::DrawLeaderLine", "FinishLeader")
    page.addView(lead)
    lead.LeaderParent = sec
    r45 = 5.0 * 0.7071                                     # 圆弧左下 45° 那一点（零件 mm；指引线的坐标跟着视图比例 2:1 放大）
    lead.X, lead.Y = -r45, -r45 - cz
    lead.WayPoints = [_F.Vector(0, 0, 0), _F.Vector(-4, 4, 0), _F.Vector(-28, 4, 0)]   # 折点 y 向下为正（Qt 坐标，卡点 15）
    doc.recompute()
    finishes[2].Owner = sec
    # 指引线起点跟着视图比例放大、折点不放大（卡点 15）；横线在 x −11…−35、y = 2(−r45−cz)−4（图纸 mm）
    _put_tip(finishes[2], (2 * -r45 - 26.0, 2 * (-r45 - cz) - 4.0))
    rest = _finish(v, "Ra3.2", 0, 0)                       # 其余表面：标题栏附近（GB/T 131-2006 6.4）
    _put_tip(rest, (185.0, -115.0))
    # 断面上方“A-A 2:1”（TechDraw 剖视图自带的标签不按国标写，卡点 12）
    cap = doc.addObject("TechDraw::DrawViewAnnotation", "SectionCaption")
    cap.Text = ["A-A  2:1"]
    page.addView(cap)
    cap.X, cap.Y = float(sec.X), float(sec.Y) + 22.0
    # 技术要求
    note = doc.addObject("TechDraw::DrawViewAnnotation", "TechReq")
    note.Text = ["技术要求", "1. 调质处理 220～250 HBW（45 钢，《机械设计》33.11）。", "2. 未注倒角 C0.5（轴颈前缘 C0.3）；台阶圆角 R0.5。",
                 "3. 未注尺寸公差按 GB/T 1804-m。", "4. 紧定螺钉平面深 0.5（示意）。"]
    page.addView(note)
    note.X, note.Y = 115.0, 80.0
    for a in (note, cap):                                   # 中文统一一种字体（缺省 osifont 没有汉字，逐字回退成两种字形，卡点 13）
        a.Font = _cjk_font()
        a.TextSize = 3.5
    doc.recompute()
    drawing.autofill_title_block(page)
    doc.recompute()
    return page, v, dims, syms + finishes + [rest]


FIN_SCALE = 2.0            # 对话框出的符号字高约 1.8 mm；放大 2 倍到 3.5 号字（GB/T 131 附录：h = 3.5）
FIN_TIP = (-12.6, -6.4)     # 符号尖端相对符号中心（mm，放大后，未旋转）：SVG 150×64 px，尖端在 (12, 64)


def _put_tip(sym, tip, rot=0.0):
    """把粗糙度符号的尖端放到 tip（视图坐标），rot=90 时符号从右往左读、尖端朝右（标在竖直尺寸线上）。"""
    import math as _m

    dx, dy = FIN_TIP
    c, s_ = _m.cos(_m.radians(rot)), _m.sin(_m.radians(rot))
    ox, oy = c * dx - s_ * dy, s_ * dx + c * dy
    sym.ScaleType, sym.Scale, sym.Rotation = "Custom", FIN_SCALE, rot
    sym.X, sym.Y = tip[0] - ox, tip[1] - oy
    sym.Document.recompute()


def _finish(view, ra, x, y):
    """像用户一样：选视图 → 命令区“表面粗糙度” → 下拉框挑 Ra → 确定；再拖到 (x, y)。"""
    import FreeCADGui as Gui
    from PySide import QtGui
    from test_round15b_gui import _click, _task_ok

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    doc = view.Document
    before = {o.Name for o in doc.Objects}
    def ra_combos():
        out = []
        for w in W.QApplication.allWidgets():
            try:
                if isinstance(w, W.QComboBox) and any(w.itemText(i).startswith("Ra") for i in range(w.count())):
                    out.append(w)
            except RuntimeError:
                pass
        return out

    try:
        import shiboken6 as _sb
    except ImportError:
        import shiboken2 as _sb

    def key(w):
        return _sb.getCppPointer(w)[0]                 # Python 包装的 id 会被复用，认 C++ 地址

    old = {key(w) for w in ra_combos()}
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, view.Name)
    _click("annotate", "TechDraw_SurfaceFinishSymbols")
    pump(1.0)
    assert Gui.Control.activeDialog()
    combos = [w for w in ra_combos() if key(w) not in old]   # 上一个对话框的下拉框还没销毁：只认新的；第一个是 Ra 上限
    cb = combos[0]
    cb.setCurrentIndex([i for i in range(cb.count()) if cb.itemText(i).replace(" ", "").replace(",", ".") == ra][0])
    pump(0.3)
    _task_ok()
    pump(4.0)                                      # 问渠命令区把写法改成 ISO 的“Ra 0,8”
    sym = [o for o in doc.Objects if o.Name not in before and o.TypeId == "TechDraw::DrawViewSymbol"][0]
    sym.X, sym.Y = x, y
    doc.recompute()
    return sym


def _chain(view, a, b, scale, dash=18.0, gap=2.5, dot=0.5):
    """细点画线：图纸上长划 dash、间隔 gap、点 dot（mm）；a、b 是视图坐标（零件 mm），scale 是视图比例。
    两头都是长划，中点落在长划中间。"""
    import math as _m

    import FreeCAD as _F

    L = _m.hypot(b[0] - a[0], b[1] - a[1]) * scale        # 图纸长度
    period = dash + 2 * gap + dot
    n = max(1, round((L - dash) / period))
    d = (L - n * (2 * gap + dot)) / (n + 1)               # 把长划拉匀，正好铺满
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L          # 每图纸 mm 对应的零件坐标增量
    t = 0.0
    for k in range(2 * n + 1):
        seg = d if k % 2 == 0 else dot
        if k % 2 == 1:
            t += gap
        p1 = _F.Vector(a[0] + ux * t, a[1] + uy * t, 0)
        p2 = _F.Vector(a[0] + ux * (t + seg), a[1] + uy * (t + seg), 0)
        view.makeCosmeticLine(p1, p2, 1, 0.25)
        t += seg + (gap if k % 2 == 1 else 0.0)
    view.Document.recompute()


def _tol_fmt(t):
    # 和 FreeCAD“孔轴配合”命令（TaskHoleShaftFit.py）一字不差；单位制是“标准”时 0.005 mm 印成“+5”，问渠缺省第 4 版改成 mm 后正常（卡点 10）
    return "(+%-0.6w)" if t > 0 else ("(%-0.6w)" if t < 0 else "( %-0.6w)")


def _cjk_font():
    """有仿宋用仿宋（GB/T 14691 长仿宋体；Windows 自带 FangSong），没有就用 Noto Sans CJK SC。"""
    try:
        from PySide import QtGui

        fams = set(QtGui.QFontDatabase().families()) if hasattr(QtGui, "QFontDatabase") else set()
    except Exception:
        fams = set()
    for f in ("FangSong", "仿宋", "SimSun", "宋体", "Microsoft YaHei", "Noto Sans CJK SC", "Noto Serif CJK SC"):
        if f in fams:
            return f
    return "Noto Sans CJK SC"


def _edge_or_none(view, i):
    try:
        return view.getEdgeByIndex(i)
    except Exception:
        return None


def _cosmetic_index(view, tag):
    """装饰点在视图顶点表里的编号（它排在模型顶点后面）。"""
    p = view.getCosmeticVertex(tag).Point
    best = None
    for i in range(400):
        try:
            q = view.getVertexByIndex(i)
        except Exception:
            continue
        if q is not None and (q.Point - p).Length < 1e-6:
            best = i
    if best is None:
        raise LookupError(tag)
    return best


def test_s4_upper_shaft_drawing():
    """上轴零件图：每段长度、直径都标上且数值和模型一致；轴承位 Ø12j5（+0.005 / −0.003）、Ø10h6（0 / −0.009）；
    基准 A、B，圆柱度 0.003 × 2，轴肩轴向圆跳动 0.008 × 2（对 A-B）；标题栏图名“上轴”、代号 LS-101、比例 1:1；导出 PDF、DXF。"""
    doc = new_doc("LS101Drawing")
    body = make_upper_shaft(doc)
    page, v, dims, syms = make_shaft_drawing(doc, body)
    want = {"L297": 297, "L0": 22, "L1": 10, "L2": 10, "L3": 40, "D_crank": 10, "D_brg1": 12, "D_body": 16, "D_brg2": 12,
            "D_pulley": 10, "Flat": 9.5}
    got = {k: round(float(d.getRawValue()), 6) for k, d in dims.items()}
    assert got == want, got
    assert (dims["D_brg1"].OverTolerance.Value, dims["D_brg1"].UnderTolerance.Value) == (0.005, -0.003)
    assert "j5" in dims["D_brg1"].FormatSpec and "h6" in dims["D_crank"].FormatSpec
    assert not dims["D_brg1"].EqualTolerance                    # 不是 ±，而是 (+0.005)/(-0.003)
    sec = page.Document.getObject("CutA")
    # 轴线 1 条；断面：十字 2 条 + 剖面线（r5、间距 1.2 → 9 条）。线型是 ISO 线号，Python 读不到，看导出的图
    assert len(v.CosmeticEdges) >= 25 and len(sec.CosmeticEdges) >= 9 + 6, (len(v.CosmeticEdges), len(sec.CosmeticEdges))
    assert len(syms) == 11 and all(s.isValid() for s in syms)
    ras = sorted(s.Symbol.split(">Ra ")[1].split("<")[0] for s in syms[6:])
    assert ras == ["0,8", "0,8", "1,6", "1,6", "3,2"], ras
    et = page.Template.EditableTexts
    assert (et["title"], et.get("drawing_number"), et["scale"].replace(" ", "")) == ("上轴", "LS-101", "1:1"), et
    import TechDraw
    import TechDrawGui

    os.makedirs(OUT, exist_ok=True)
    pdf, dxf = os.path.join(OUT, "LS-101_上轴.pdf"), os.path.join(OUT, "LS-101_上轴.dxf")
    TechDrawGui.exportPageAsPdf(page, pdf)
    from wenquest import dxfout

    dxfout.export(page, dxf)                                   # 带上下偏差（卡点 16，细则-对标SW-27 第 8 项）
    with open(dxf, encoding="ascii") as f:
        got = f.read()
    assert "j5{\\H0.7x;\\S+0.005^-0.003;}" in got and "\n+0.005\n" in got and "\n-0.003\n" in got
    assert os.path.getsize(pdf) > 10000 and os.path.getsize(dxf) > 10000
    # 图上印出来的字（卡点 10 的回归）：先读 PDF；Windows 把 osifont 的尺寸导成轮廓线、提不出字（12-21 服务器），那时读图纸场景
    # （场景在 CI 的 Linux conda 环境里取不到：Failed to wrap object）
    import shutil
    import subprocess

    txt = ""
    if shutil.which("pdftotext"):
        txt = subprocess.run(["pdftotext", pdf, "-"], capture_output=True).stdout.decode("utf-8", "replace")
    if "0.005" not in txt:
        scene = TechDrawGui.getSceneForPage(page)
        txt = " ".join(i.toPlainText() for i in scene.items() if hasattr(i, "toPlainText"))
    assert "(+0.005)" in txt and "(-0.003)" in txt and "(-0.009)" in txt and "A-A" in txt, txt[:600]
    _save(doc, "LS-101_drawing")


def shaft_drawing_by_commands(doc, body):
    """同一张 LS-101，只用命令出图（细则-对标SW-27 验收 1）：模型项目 → 轴线 → 配合公差 → 移出断面 → 基准、公差框、
    粗糙度 → 技术要求 → 自动排尺寸 → 标题栏。只有主视图的比例和位置是插入视图时给的；没有一处手工拖尺寸。"""
    import FreeCAD

    from wenquest import (arrange, axislines, custprops, drawing, fitcmd, gdt, modelitems, newdoc, removedsection, roughness,
                          techreq)

    custprops.set_text(body, Description="上轴", PartNumber="LS-101")
    body.ShapeMaterial = _material("45")                       # 国标材料（第 6 项）
    _d, page = newdoc.new_drawing("GB_A3_Landscape_NoBinding.svg", doc=doc)
    pump(0.3)
    v = doc.addObject("TechDraw::DrawViewPart", "Main")
    page.addView(v)
    v.Source = [body]
    v.Direction, v.XDirection = FreeCAD.Vector(0, -1, 0), FreeCAD.Vector(1, 0, 0)
    v.ScaleType, v.Scale = "Custom", 1.0
    v.X, v.Y = 215.0, 200.0
    doc.recompute()
    pump(0.5)
    dims, missed = modelitems.insert_model_items(page, body)
    assert not missed, missed
    axislines.annotate_view(v)
    # 直径按左右分开：曲柄座 Ø10、前轴承 Ø12、Ø16、后轴承 Ø12、带轮座 Ø10
    half = sum(L for _d2, L in SEGS) / 2

    def edges_x(d):
        return [v.getEdgeByIndex(int(s[4:])).BoundBox.Center.x for s in d.References2D[0][1]] if arrange._is_dia(d) else []

    dia = sorted((d for d in dims if arrange._is_dia(d)), key=lambda d: edges_x(d)[0])
    assert [round(float(d.getRawValue())) for d in dia] == [10, 12, 16, 12, 10]
    for d in (dia[1], dia[3]):
        fitcmd.apply(d, "j5")
    fitcmd.apply(dia[4], "h6")
    # 曲柄座 Ø10h6 和平面到圆底 9.5 标在断面上（主视图上这一段被平面切掉一截）
    doc.removeObject(dia[0].Name)
    cut = removedsection.add_removed_section(v, along="u", distance=11.0, scale=2.0)
    flat = _edge_where(cut, lambda e: e.Curve.TypeId == "Part::GeomLine" and e.Length > 3)
    arc = _edge_where(cut, lambda e: "Circle" in e.Curve.TypeId and e.Curve.Radius > 4.9)
    low = _vertex_low(cut, 0.0)
    d95 = _dim(cut, "DistanceY", [flat, low], "%.1f", name="Flat")
    d10 = _dim(cut, "Diameter", [arc], "⌀%.0f", name="D_crank")
    fitcmd.apply(d10, "h6")
    top = {k: next(s for s in d.References2D[0][1] if v.getEdgeByIndex(int(s[4:])).BoundBox.Center.y > 0)
           for k, d in (("brg1", dia[1]), ("brg2", dia[3]), ("pulley", dia[4]))}
    bot = {k: next(s for s in d.References2D[0][1] if v.getEdgeByIndex(int(s[4:])).BoundBox.Center.y < 0)
           for k, d in (("brg1", dia[1]), ("brg2", dia[3]))}
    syms = [gdt.add_datum(v, bot["brg1"], "A"), gdt.add_datum(v, bot["brg2"], "B")]
    for k in ("brg1", "brg2"):
        syms.append(gdt.add_tolerance(v, top[k], "cylindricity", "0.003"))
    for x0 in (32.0 - half, 247.0 - half):
        sh = _edge_where(v, lambda e, x0=x0: abs(e.Vertexes[0].Point.x - x0) < 1e-6 and abs(e.Vertexes[-1].Point.x - x0) < 1e-6
                         and max(e.Vertexes[0].Point.y, e.Vertexes[-1].Point.y) > 7.9)
        syms.append(gdt.add_tolerance(v, sh, "circular_runout", "0.008", datums=("A-B",)))
    for k, ra in (("brg1", "0.8"), ("brg2", "0.8"), ("pulley", "1.6")):
        syms.append(roughness.add(v, top[k], ra))
    syms.append(roughness.add(cut, arc, "1.6"))
    syms.append(roughness.add_rest(page, "3.2"))
    techreq.put(page, ["调质处理 220～250 HBW。", "未注倒角 C0.5（轴颈前缘 C0.3）；台阶圆角 R0.5。", "未注尺寸公差按 GB/T 1804-m。",
                       "4. 紧定螺钉平面深 0.5（示意）。"[3:]])
    bad = arrange.arrange(page)
    drawing.autofill_title_block(page)
    doc.recompute()
    pump(1.0)
    return page, v, cut, dims, d95, d10, syms, bad


def test_s4_upper_shaft_drawing_by_commands_only():
    """细则-对标SW-27 验收 1：同样的尺寸、偏差、公差框、粗糙度，一处都不手工拖，任意两个文字框不重叠。"""
    import TechDrawGui

    from wenquest import arrange, charlist

    doc = new_doc("LS101Commands")
    body = make_upper_shaft(doc)
    page, v, cut, _dims, d95, d10, syms, bad = shaft_drawing_by_commands(doc, body)
    os.makedirs(OUT, exist_ok=True)
    pdf = os.path.join(OUT, "LS-101_上轴_只用命令.pdf")
    TechDrawGui.exportPageAsPdf(page, pdf)
    _save(doc, "LS-101_by_commands")
    assert bad == [], bad
    assert arrange.overlaps(page) == []
    ds = [o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension"]
    got = sorted(round(float(d.getRawValue()), 3) for d in ds)
    assert got == sorted([297, 22, 10, 10, 40, 10, 12, 16, 12, 10, 9.5]), got
    lim = sorted((float(d.OverTolerance), float(d.UnderTolerance)) for d in ds if "j5" in d.FormatSpec or "h6" in d.FormatSpec)
    assert lim == [(0.0, -0.009), (0.0, -0.009), (0.005, -0.003), (0.005, -0.003)], lim
    chars = charlist.characteristics(page) if hasattr(charlist, "characteristics") else None
    if chars is not None:
        assert len(chars) >= 11 + 4
    assert len(syms) == 11 and page.Template.EditableTexts["title"] == "上轴"


def test_s4_upper_assembly_drawing():
    """上轴部件装配图：俯视（看得见针杆、连杆、曲柄、上轴、两个 6201）、自动零件序号、GB/T 10609.2 明细栏、标题栏；
    导出 PDF。明细栏的行和装配里的零件一一对上（同一种零件合并、数量对）。"""
    pytest.importorskip("FastenersCmd")
    import FreeCAD

    from wenquest import bom, custprops, drawing, newdoc

    doc = new_doc("UpperAsmDrawing")
    asm, links = build_upper_assembly(doc)
    parts = {k: links[k].getLinkedObject(True) for k in ("Housing", "Shaft", "Crank", "Rod")}
    custprops.set_text(parts["Shaft"], Description="上轴", PartNumber="LS-101")
    custprops.set_text(parts["Crank"], Description="曲柄盘", PartNumber="LS-102")
    custprops.set_text(parts["Rod"], Description="针杆连杆", PartNumber="N-02")
    custprops.set_text(parts["Housing"], Description="机壳（前轴承座局部）", PartNumber="F-01")
    parts["Shaft"].ShapeMaterial = _material("Steel-1C45")
    if "NeedleBar" in links:                                   # STEP 导进来名字是 COMPOUND：改名（用户也得这么做）
        custprops.set_text(links["NeedleBar"].getLinkedObject(True), Description="针杆（虚拟样机）")
    custprops.set_text(asm, Description="上轴部件", PartNumber="LS-100")
    doc.recompute()
    _d, page = newdoc.new_drawing("GB_A3_Landscape_NoBinding.svg", doc=doc)
    v = doc.addObject("TechDraw::DrawViewPart", "AsmTop")
    page.addView(v)
    v.Source = [asm]
    v.Direction, v.XDirection = FreeCAD.Vector(0, 0, 1), FreeCAD.Vector(1, 0, 0)   # 俯视：上轴水平、针杆竖直
    v.ScaleType, v.Scale = "Custom", 1.0
    v.X, v.Y = 215.0, 185.0
    doc.recompute()
    pump(1.0)
    sym, rows = bom.place_bom(page, asm)
    balloons = bom.place_balloons(page, asm, v)
    for i, a in enumerate(balloons):                           # 指引线两两不交叉（细则-对标SW-27 第 9 项）
        for b in balloons[i + 1:]:
            assert not bom._cross((float(a.OriginX), float(a.OriginY)), (float(a.X), float(a.Y)),
                                  (float(b.OriginX), float(b.OriginY)), (float(b.X), float(b.Y))), (a.Text, b.Text)
    drawing.autofill_title_block(page)
    doc.recompute()
    pump(1.0)
    got = [(r["no"], r["code"], r["name"], r["qty"], r["material"]) for r in rows]
    want = [(1, "F-01", "机壳（前轴承座局部）", 1, ""), (2, "LS-101", "上轴", 1, "Steel-1C45"), (3, "LS-102", "曲柄盘", 1, ""),
            (4, "N-02", "针杆连杆", 1, ""), (5, "GB/T 276-2013", "深沟球轴承 6201", 2, ""), (6, "GB/T 78-2007", "内六角锥端紧定螺钉 M4×16", 1, "")]
    if "NeedleBar" in links:
        want.append((7, "", "针杆（虚拟样机）", 1, ""))
    assert got == want, got                                    # 两颗 6201 合成一行、数量 2（卡点 17）
    assert rows[1]["unit"] == "0.3923"
    assert sorted(int(b.Text) for b in balloons) == list(range(1, len(want) + 1))
    et = page.Template.EditableTexts
    assert (et["title"], et.get("drawing_number")) == ("上轴部件", "LS-100"), et
    os.makedirs(OUT, exist_ok=True)
    import TechDrawGui

    pdf = os.path.join(OUT, "LS-100_上轴部件.pdf")
    TechDrawGui.exportPageAsPdf(page, pdf)
    assert os.path.getsize(pdf) > 10000
    # 全剖视（细则-对标SW-27 第 10 项）：过上轴轴线切，上轴、紧定螺钉不画剖面线，机壳、曲柄盘、轴承画
    from wenquest import asmsection

    page2 = newdoc.new_drawing("GB_A3_Landscape_NoBinding.svg", doc=doc)[1]
    v2 = doc.addObject("TechDraw::DrawViewPart", "AsmTop2")
    page2.addView(v2)
    v2.Source = [asm]
    v2.Direction, v2.XDirection = FreeCAD.Vector(0, 0, 1), FreeCAD.Vector(1, 0, 0)
    v2.ScaleType, v2.Scale = "Custom", 0.5                      # 俯视 + 全剖两张图，A3 上放 1:2
    v2.X, v2.Y = 215.0, 205.0
    doc.recompute()
    pump(1.0)
    cut = asmsection.add_asm_section(v2)
    sec = cut.Source[0]
    n = asmsection.hatch(cut)
    pump(1.0)
    drawing.autofill_title_block(page2)
    from wenquest import arrange

    a, b = arrange._view_box(v2), arrange._view_box(cut)
    assert not arrange._hit(a, b) and b[0] > 25 and b[1] > 10
    assert all(not arrange._hit(b, q) for o, q in arrange.text_boxes(page2) if o == page2.Template)      # 不压标题栏
    pdf = os.path.join(OUT, "LS-100_上轴部件_全剖.pdf")
    TechDrawGui.exportPageAsPdf(page2, pdf)
    assert abs(sec.At) < 1e-6 and links["Shaft"].Name in sec.Uncut and links["SetScrew"].Name in sec.Uncut
    assert links["Shaft"].Name not in n and links["SetScrew"].Name not in n, n
    assert all(n.get(links[k].Name, 0) > 5 for k in ("Housing", "Crank", "Bearing1", "Bearing2")), n
    _save(doc, "LS-100_assembly_drawing")


# ---------------------------------------------------------------- 第 5 步：上轴有限元（对《机械设计》33.11）
F_CRANK = 424.1686800559085     # 33.11：5 000 r/min 时曲柄对上轴的最大力（上止点，Fy），ex33_11 的 F_max
X_BRG_MID = (27.0, 252.0)       # 两个轴承位中点（简支点，33.11 梁模型）


def beam_freqs(segs, supports, E, rho, h=1.0, n=3):
    """阶梯轴欧拉梁（不计剪切、转动惯量），在 supports（x，mm）简支，E MPa、rho t/mm³ → 前 n 阶频率 Hz。
    和 33.7 节 / 33.11 的梁单元同一种算法；E = 206 GPa、ρ = 7.85 时一阶 627.55 Hz（书里 nc0 = 37653 r/min）。"""
    import numpy as np

    L = sum(l for _d, l in segs)
    xs = sorted({round(v, 9) for v in list(np.arange(0, L + 1e-9, h)) + list(supports)})

    def d_at(x):
        z = 0.0
        for d, l in segs:
            if z - 1e-9 <= x <= z + l + 1e-9:
                return d
            z += l
        return segs[-1][0]

    N = len(xs)
    K, M = np.zeros((2 * N, 2 * N)), np.zeros((2 * N, 2 * N))
    for e in range(N - 1):
        le, d = xs[e + 1] - xs[e], d_at((xs[e] + xs[e + 1]) / 2)
        I, A = math.pi * d ** 4 / 64, math.pi * d ** 2 / 4
        k = E * I / le ** 3 * np.array([[12, 6 * le, -12, 6 * le], [6 * le, 4 * le ** 2, -6 * le, 2 * le ** 2],
                                         [-12, -6 * le, 12, -6 * le], [6 * le, 2 * le ** 2, -6 * le, 4 * le ** 2]])
        m = rho * A * le / 420 * np.array([[156, 22 * le, 54, -13 * le], [22 * le, 4 * le ** 2, 13 * le, -3 * le ** 2],
                                            [54, 13 * le, 156, -22 * le], [-13 * le, -3 * le ** 2, -22 * le, 4 * le ** 2]])
        ix = [2 * e, 2 * e + 1, 2 * e + 2, 2 * e + 3]
        K[np.ix_(ix, ix)] += k
        M[np.ix_(ix, ix)] += m
    fixed = {2 * xs.index(round(s, 9)) for s in supports}
    free = [i for i in range(2 * N) if i not in fixed]
    Lc = np.linalg.cholesky(M[np.ix_(free, free)])
    Li = np.linalg.inv(Lc)
    w2 = np.sort(np.linalg.eigvalsh(Li @ K[np.ix_(free, free)] @ Li.T))
    return [math.sqrt(max(v, 0.0)) / (2 * math.pi) for v in w2[:n]]


def _split_for_bearing_bands(doc, body):
    """FreeCAD 的有限元没有“轴承支承（铰支）”（卡点 20）：照用户能做的办法，用平面在两个轴承位中点把轴切开
    （拆分成复合实体，网格在切面上是连着的），切出的那一圈棱边当铰支：只限这圈的径向（y、z），轴能在轴承里转。
    限 1 mm 宽一圈面（书里“仿真与分析”的做法）时，面上两条边沿轴向不能错开，FreeCAD 里轴身弯矩比梁理论小 25 %（12-21 实测）。"""
    import BOPTools.SplitAPI as S
    import FreeCAD
    import Part

    planes = [Part.Plane(FreeCAD.Vector(x, 0, 0), FreeCAD.Vector(1, 0, 0)).toShape(-50, 50, -50, 50) for x in X_BRG_MID]
    sh = S.slice(body.Shape, planes, "CompSolid")
    obj = doc.addObject("Part::Feature", "ShaftFEA")
    obj.Shape = sh
    doc.recompute()
    rings = []
    for xc in X_BRG_MID:
        rings.append(["Edge%d" % (i + 1) for i, e in enumerate(sh.Edges)
                      if e.Curve.TypeId == "Part::GeomCircle" and abs(e.Curve.Radius - 6) < 1e-6
                      and abs(e.BoundBox.XMin - xc) < 1e-6 and abs(e.BoundBox.XMax - xc) < 1e-6])
    assert all(len(r) >= 1 for r in rings), rings
    return obj, rings


def _shaft_fea(kind, n_modes=4, size=2.0, by_hand=False):
    """上轴 LS-101：两个轴承位中点一圈棱边铰支（前圈一个点再限轴向），45 钢（材料库 Steel-1C45）；
    static：曲柄座 Ø10 外圆上加 33.11 的最大曲柄力 424.17 N（沿铣平面法向）；modal：前 n 阶。
    支承用问渠“轴承支承”（细则-对标SW-28 第 5 项）；by_hand=True 是 12-21 手工切圈的老办法，拿来对比。"""
    import ObjectsFem
    from femmesh.gmshtools import GmshTools
    from femtools import ccxtools

    doc = new_doc("ShaftFea_" + kind)
    body = make_upper_shaft(doc)
    body.Visibility = False
    if by_hand:
        obj, bands = _split_for_bearing_bands(doc, body)
    an = ObjectsFem.makeAnalysis(doc, "Analysis")
    sol = ObjectsFem.makeSolverCalculiXCcxTools(doc, "Solver")
    sol.AnalysisType = "static" if kind == "static" else "frequency"
    if kind == "modal":
        sol.EigenmodesCount = n_modes
    an.addObject(sol)
    mat = ObjectsFem.makeMaterialSolid(doc, "Steel45")
    mat.Material = _fem_card(_material("Steel-1C45"))
    an.addObject(mat)
    if by_hand:
        for i, refs in enumerate(bands):
            c = ObjectsFem.makeConstraintDisplacement(doc, "Bearing%d" % (i + 1))
            c.References = [(obj, tuple(refs))]
            c.yFree = c.zFree = False
            c.yDisplacement = c.zDisplacement = 0.0
            an.addObject(c)
        # 轴向只限一个点（前圈接缝上的顶点）：整圈都限轴向，圈的上下两边就不能沿轴向错开，轴在轴承里转不动，
        # 简支成了固支——静力时轴身弯矩只剩 3 %（12-21 第一次就是这样）
        e0 = obj.Shape.getElement(bands[0][0])
        vx = min(range(len(obj.Shape.Vertexes)), key=lambda k: (obj.Shape.Vertexes[k].Point - e0.Vertexes[0].Point).Length)
        c = ObjectsFem.makeConstraintDisplacement(doc, "Axial")
        c.References = [(obj, ("Vertex%d" % (vx + 1),))]
        c.xFree, c.xDisplacement = False, 0.0
        an.addObject(c)
    else:
        from wenquest import fembearing

        seats = []
        for xc, kind_ in zip(X_BRG_MID, ("fixed", "floating")):
            n = next(i for i, f in enumerate(body.Shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder"
                     and abs(f.Surface.Radius - 6) < 1e-6 and f.BoundBox.XMin < xc < f.BoundBox.XMax)
            seats.append((body, "Face%d" % (n + 1), kind_))
        obj, _cons = fembearing.add_bearings(seats, an)
    if kind == "static":
        seat = ["Face%d" % (i + 1) for i, f in enumerate(obj.Shape.Faces)
                if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - 5) < 1e-6 and f.BoundBox.XMax <= 22 + 1e-6]
        flat = ["Face%d" % (i + 1) for i, f in enumerate(obj.Shape.Faces)
                if f.Surface.TypeId == "Part::GeomPlane" and abs(f.BoundBox.ZMin - 4.5) < 1e-6 and f.BoundBox.XMax <= 22]
        f = ObjectsFem.makeConstraintForce(doc, "CrankForce")
        f.References = [(obj, tuple(seat))]
        f.Force = "%.10g N" % F_CRANK    # 只写数字时 FreeCAD 按 mN（内部单位 mm·kg/s²）——小了 1000 倍（卡点 21）
        f.Direction = (obj, [flat[0]])
        an.addObject(f)
    mesh = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    mesh.Shape = obj
    mesh.ElementOrder = "2nd"
    mesh.CharacteristicLengthMax = size
    an.addObject(mesh)
    doc.recompute()
    err = GmshTools(mesh).create_mesh()
    assert not err, err
    fea = ccxtools.FemToolsCcx(an, sol)
    fea.update_objects()
    fea.setup_working_dir()
    fea.setup_ccx()
    assert not fea.check_prerequisites(), fea.check_prerequisites()
    fea.purge_results()
    fea.write_inp_file()
    with open(fea.inp_file_name, encoding="utf-8") as fh:
        assert "SOLVER=SPOOLES" in fh.read()                   # 卡点 27：求解器“缺省”时问渠补写 SPOOLES
    rc = fea.ccx_run()
    assert rc == 0, ("ccx", rc, str(fea.ccx_stderr)[-800:], str(fea.ccx_stdout)[-1500:])
    fea.load_results()
    res = [o for o in an.Group if o.isDerivedFrom("Fem::FemResultObject")]
    assert res
    info = {"nodes": mesh.FemMesh.NodeCount, "volumes": mesh.FemMesh.VolumeCount,
            "seat_x": [f.CenterOfMass.x for f in obj.Shape.Faces if f.Surface.TypeId == "Part::GeomCylinder"
                       and abs(f.Surface.Radius - 5) < 1e-6 and f.BoundBox.XMax <= 22 + 1e-6] if kind == "static" else None}
    return doc, res, info


@pytest.mark.parametrize("name, kind", [("F-01_bearing_seat", "block"), ("crank_disc", "disc")])
def test_s4_auto_drawing_and_tolerances(name, kind):
    """第 34 轮验收 4：平缝机里一个板类（前轴承座）、一个盘类（曲柄盘），自动出图 → 自动标公差。
    认得出 M5 沉孔和螺钉孔；轴承孔 Ø32（6201）、过轴孔、曲柄轴孔这些没有依据的都问人，不给数。"""
    import FreeCAD as App
    import TechDrawGui
    import walkui as U
    from test_round34_gui import _look
    from wenquest import arrange, autotolcmd, drawcheck, drawtables

    f = os.path.join(OUT, name + ".FCStd")
    if not os.path.exists(f):
        pytest.skip("先做第 1 步")
    doc = App.openDocument(f)
    pump(0.5)
    b = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    page, _v, _d = drawtables.auto_drawing(b)
    pump(0.5)
    U.LOG.part("4 " + name)
    dlg = autotolcmd.ask(page)
    assert dlg.part["kind"] == kind
    asked = [r["what"] for r in dlg.shown if r["ask"]]
    if os.environ.get("WQ_UI_SHOTS"):
        dlg.dlg.grab().save(os.path.join(os.environ["WQ_UI_SHOTS"], "w34_table_{}.png".format(name)))
    U.ok(dlg.dlg)
    pump(1.0)
    dims, geo, let, ra = _look(page)
    said = {k: v[0][0] for k, v in dims.items()}
    if os.environ.get("WQ_UI_SHOTS"):
        TechDrawGui.exportPageAsPdf(page, os.path.join(os.environ["WQ_UI_SHOTS"], "w34_{}.pdf".format(name)))
    if kind == "block":
        assert len(asked) == 2 and "32" in "".join(asked) and "20" in "".join(asked), asked
        assert said[5.5] == "4× ⌀%.4wH13 THRU" and said[32.0] == "⌀%.2w" and sorted(x[0] for x in dims[10.0]) == ["%.2w", "4× ⌀%.4wH13 ↧5.7"] and said[2.5] == "3× M3-6H ↧6 (⌀%.4w)", said
        assert [g[:2] for g in geo] == [("flatness", "0.03"), ("parallelism", "0.04"), ("position", "0.2"), ("position", "0.25")] and let == ["A", "B", "C"], (geo, let)
        assert all(q[3] for v in (7.0, 56.0, 36.0, 38.0, 35.0, 25.0) for q in dims[v]), dims              # 孔的定位尺寸、分布圆都加方框
    else:
        assert any("10" in x for x in asked) and said[10.0] == "⌀%.2w" and said[6.4] == "⌀%.2w" and 15.5 in said and {22.0, 30.0} <= set(said), (asked, said)
        assert said[3.3].startswith("M4") and len(dims[9.0]) == 2, dims
        assert not dlg.foot.text(), dlg.foot.text()                       # 第 35 轮：没有“图上没有、标不了的”
        assert [g[:2] for g in geo] == [("flatness", "0.03"), ("parallelism", "0.04")] and let == ["A"], (geo, let)          # 没有孔组要用 B：不标
    assert ra == ["3.2", "3.2", "6.3"]
    assert arrange.overlaps(page) == [] and arrange.struck(page) == [], (arrange.overlaps(page), arrange.struck(page))
    n = len(arrange.crossings(page))                                          # 第 35 轮：线穿过线，第 34 轮是 12 处、1 处（那时曲柄盘只有 4 个尺寸）
    assert n <= (4 if kind == "block" else 2), arrange.crossings(page)
    assert {k for k, _s in drawcheck.check(page)} <= {"material", "general"}


def test_s5_beam_model_matches_book():
    """对照用的梁模型和书里 33.11 同一种算法：E 206 GPa、ρ 7.85 光轴一阶 627.55 Hz（ex33_11：nc0 37653 r/min）。"""
    f = beam_freqs(SEGS, X_BRG_MID, 206000.0, 7.85e-9)
    assert abs(f[0] - 627.549) < 0.01 and abs(f[1] - 2331.87) < 0.1, f


def test_s5_upper_shaft_static_and_modal():
    """静力：两轴承铰支、曲柄座加 424.17 N，轴身 x = 60 处表面弯曲应力对梁理论 M/W（≤ 5 %）；
    模态：一阶频率对阶梯梁（同一 E、ρ）≤ 5 %（书里同样的铰支圈有限元高约 4 %）。"""
    if _ccx_path() is None:
        pytest.skip("没有 CalculiX（ccx）")
    import numpy as np

    # ---- 静力
    doc, res, info = _shaft_fea("static")
    r = res[0]
    xc = sum(info["seat_x"]) / len(info["seat_x"])             # 曲柄座受力面的形心（倒角让它偏离 11 一点）
    xa, xb = X_BRG_MID
    RB = -F_CRANK * (xc - xa) / (xb - xa)
    RA = -F_CRANK - RB

    def M_at(x):
        return F_CRANK * max(x - xc, 0.0) + RA * max(x - xa, 0.0)

    x0 = 60.0
    sig_hand = abs(M_at(x0)) * 32 / (math.pi * 16 ** 3)
    nodes = r.Mesh.FemMesh.Nodes
    sxx = dict(zip(r.NodeNumbers, r.NodeStressXX))
    top = [sxx[n] for n, p in nodes.items() if abs(p.x - x0) < 1.0 and p.z > 7.95]
    bot = [sxx[n] for n, p in nodes.items() if abs(p.x - x0) < 1.0 and p.z < -7.95]
    assert top and bot
    s_fe = (np.mean(top) - np.mean(bot)) / 2
    scale = 1.0                                                 # 结果里应力是 MPa、位移是 mm
    s_fe = abs(s_fe)
    err_s = (s_fe - sig_hand) / sig_hand
    vm_max = max(r.vonMises) * scale
    n_max = r.NodeNumbers[list(r.vonMises).index(max(r.vonMises))]
    p_max = nodes[n_max]
    # 最大应力在前轴承两侧的台阶圆角上：截面 I（x = 22，Ø10 → Ø12）或截面 II（x = 32，Ø12 → Ø16）
    assert 20.5 < p_max.x < 22.5 or 31.0 < p_max.x < 33.0, p_max
    sig_I = abs(M_at(22.0)) * 32 / (math.pi * 10 ** 3)          # 截面 I 名义弯曲应力
    dmax = max(v.Length for v in r.DisplacementVectors)
    print("FEA static: nodes %d, x_c %.3f, sigma(60) FE %.3f hand %.3f MPa (%.2f %%), vM max %.2f MPa, umax %.4g"
          % (info["nodes"], xc, s_fe, sig_hand, err_s * 100, vm_max, dmax))
    print("FEA static: peak vM at x = %.2f, nominal sigma at section I %.2f MPa -> Kt(FE) %.2f" % (p_max.x, sig_I, vm_max / sig_I))
    STATS["static"] = dict(nodes=info["nodes"], x_c=xc, sigma_fe=s_fe, sigma_hand=sig_hand, err=err_s, vm_max=vm_max,
                           x_peak=p_max.x, sigma_I=sig_I)
    assert abs(err_s) <= 0.05, (s_fe, sig_hand)
    # 细则-对标SW-28 第 6 项：支反力和外载平衡
    txt = [t for an in doc.Objects if an.TypeId == "Fem::FemAnalysis" for t in an.Group if t.Name.startswith("WQLoadCheck")][0].Text
    assert "424.1" in txt and ("平衡" in txt or "in balance" in txt) and "不平衡" not in txt and "NOT" not in txt, txt
    print("FEA static: " + txt.split("\n")[-1])
    if not os.environ.get("WQ_SKIP_HAND_FEA"):
        # 第 5 项：“轴承支承”和手工切圈的结果差 < 1 %
        close_all()
        _d, res2, _i = _shaft_fea("static", by_hand=True)
        r2 = res2[0]
        nd = r2.Mesh.FemMesh.Nodes
        s2 = dict(zip(r2.NodeNumbers, r2.NodeStressXX))
        a = [s2[n] for n, p in nd.items() if abs(p.x - x0) < 1.0 and p.z > 7.95]
        b = [s2[n] for n, p in nd.items() if abs(p.x - x0) < 1.0 and p.z < -7.95]
        old = abs((np.mean(a) - np.mean(b)) / 2)
        print("FEA static: bearing support %.3f MPa, rings cut by hand %.3f MPa" % (s_fe, old))
        assert abs(s_fe - old) / old < 0.01, (s_fe, old)
    close_all()
    # ---- 模态
    doc, res, info = _shaft_fea("modal")
    fs = sorted(o.EigenmodeFrequency for o in res)
    m = _fem_card(_material("Steel-1C45"))
    import FreeCAD

    E = FreeCAD.Units.Quantity(m["YoungsModulus"]).getValueAs("MPa").Value
    rho = FreeCAD.Units.Quantity(m["Density"]).getValueAs("kg/mm^3").Value * 1e-3   # → t/mm³
    fb = beam_freqs(SEGS, X_BRG_MID, E, rho)
    err_f = (fs[0] - fb[0]) / fb[0]
    print("FEA modal: nodes %d, f = %s Hz, beam %s Hz, f1 err %.2f %%" % (info["nodes"], [round(f, 1) for f in fs],
                                                                       [round(f, 1) for f in fb], err_f * 100))
    STATS["modal"] = dict(nodes=info["nodes"], f=fs, beam=fb, err=err_f)
    assert abs(err_f) <= 0.05, (fs, fb)
    _save(doc, "LS-101_fea_modal")


STATS = {}


def _ccx_path():
    from test_round19_gui import _ccx

    return _ccx()


# ---------------------------------------------------------------- 第 6 步：加工（问渠CAM，freecad-ai-parts）
FAP_DIR = os.environ.get("WQ_FAP_DIR", "")      # 问渠CAM 源码（安装包里随 AI 工作台装好；本机测试指到 freecad-ai-parts）


def _cam():
    import sys

    import FreeCAD

    lib = FAP_DIR or os.path.join(FreeCAD.getHomePath(), "Mod", "FreeCADAIParts", "lib")   # 安装版：AI 工作台自带
    if os.path.isdir(lib) and lib not in sys.path:
        sys.path.insert(0, lib)
    try:
        from analysis import cam  # noqa: F401
        from freecad_addon.core import cam_study
        from freecad_addon.fc import cam_doc
    except ImportError as e:
        pytest.skip("没有问渠CAM：%s" % e)
    return cam_study, cam_doc


def _shaft_for_lathe(body):
    """车削件要轴线沿 Z、过原点，右端 Z 最大（问渠CAM 约定）：上轴 x → z（带轮端在右）。"""
    import FreeCAD

    sh = body.Shape.copy()
    sh.rotate(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 1, 0), -90)
    return sh


def _shaft_true_r(n=200):
    """上轴外圆的真轮廓（解析，不经 CAD 也不经 CAM）：[(x, r)]，含 R0.5 台阶圆角（每个分 n 段）、C0.5 / C0.3 倒角；
    铣平面不算（不是车出来的）。"""
    def fillet(x, r, sgn):                                   # 台阶在 x、小径半径 r；sgn = 1 台阶在右
        return [(x - sgn * FILLET * (1 - math.sin(a)), r + FILLET * (1 - math.cos(a)))
                for a in [math.pi / 2 * k / n for k in range(n + 1)]]

    def end(x0, seat, sgn):                                  # 一端：轴头 Ø10 长 seat → Ø12 长 10 → Ø16
        f = lambda t: x0 + sgn * t                           # noqa: E731
        return ([(x0, 5 - CHAMFER), (f(CHAMFER), 5.0)] + fillet(f(seat), 5.0, sgn)
                + [(f(seat), 6 - CHAMFER_STEP), (f(seat + CHAMFER_STEP), 6.0)] + fillet(f(seat + 10), 6.0, sgn) + [(f(seat + 10), 8.0)])

    return end(0.0, 22.0, 1) + end(297.0, 40.0, -1)[::-1]


def _max_dist(points, line):
    """points 里每一点到折线 line 的最大距离"""
    def d(p, a, b):
        ux, uy = b[0] - a[0], b[1] - a[1]
        q = ux * ux + uy * uy
        t = 0.0 if q == 0 else min(1.0, max(0.0, ((p[0] - a[0]) * ux + (p[1] - a[1]) * uy) / q))
        return math.hypot(p[0] - a[0] - t * ux, p[1] - a[1] - t * uy)

    return max(min(d(p, a, b) for a, b in zip(line, line[1:])) for p in points)


def test_s6_upper_shaft_turning():
    """上轴车削（问渠CAM，示例数控车床 EX-LATHE、FANUC）：按模型截面轮廓（含圆角、倒角）编右端、调头左端两个程序，一夹一顶；
    编程轮廓对解析真轮廓、仿真车出的轮廓对编程轮廓，两段误差加起来 ≤ 0.01 mm；整机仿真通过、出正式程序。"""
    S, cam_doc = _cam()
    doc = new_doc("LS101Cam")
    body = make_upper_shaft(doc)
    sh = _shaft_for_lathe(body)
    ft = cam_doc.turn_features(sh)
    assert ft.get("profile")                                 # 有圆角：问渠CAM 按截面轮廓编（界面里也是用它，不是用 segments）
    true = _shaft_true_r()
    # 用问渠CAM 自己读的轮廓（原卡点 22、61：每 0.05 mm 取一点，台阶面是斜的，要另给准确轮廓才放行；ADR-0309 改成截面真顶点）；
    # 仿真是和编程轮廓比，所以这里另拿解析轮廓核编程轮廓
    prof = ft["profile"]
    line = [(t, d / 2) for t, d in prof]
    e_prog = max(_max_dist(line, true), _max_dist(true, line))
    part = S.turn_part(item="上轴 LS-101", segments=", ".join("%gx%g" % (d, L) for d, L in SEGS), chamfer=CHAMFER,
                       machine="EX-LATHE", kienzle="C45E")
    part["profile"] = prof
    st = S.draft(part)["setup"]
    st["post"] = "fanuc"
    st["machine_sim"]["chuck"] = {"jaw_len": 15.0, "jaw_d": 80.0}
    st["tailstock"] = True                                   # Ø16 × 297 细长轴（长径比 19）：一夹一顶（问渠CAM 自己提示的）
    r = S.run(st)
    ids = [u["id"] for u in S.unconfirmed(r)]
    if ids:                                                  # 未知项逐条看过（都列在结果里），确认后再算：写进程序头
        r = S.run({**st, "ack_unknowns": ids})
    data = r["data"]
    print("CAM turn points", len(prof), "profile vs true %.4f" % e_prog, data["verdict"], round(data["total_time_s"], 1),
          [p["sim"] for p in data["programs"]], [bool(p.get("release")) for p in data["programs"]])
    assert e_prog <= 0.005, e_prog
    assert data["verdict"] != "error"
    os.makedirs(OUT, exist_ok=True)
    progs = []
    for p in data["programs"]:
        sim, rel = p["sim"], p["release"]
        assert sim["dev_min_mm"] >= -0.005, sim              # 过切
        e_cut = max(abs(sim["dev_max_mm"]), abs(sim["dev_min_mm"]))
        assert e_prog + e_cut <= 0.01, (e_prog, sim)         # 车出来的形状对模型（验收第 4 条）
        assert rel and rel.get("text") and not p.get("not_for_machine")
        fn = os.path.join(OUT, "LS-101_O%04d_%s.nc" % (p["number"], "right" if "右" in p["title"] else "left"))
        with open(fn, "w", encoding="utf-8") as f:
            f.write(rel["text"])
        progs.append(fn)
    assert len(progs) == 2
    STATS["turn"] = dict(time_s=data["total_time_s"], dev=[p["sim"]["dev_max_mm"] for p in data["programs"]], files=progs)


def test_s6_housing_milling():
    """机壳前轴承座局部铣削（问渠CAM，示例立式加工中心 EX-VMC、FANUC）：毛坯是铸件本身（只铣加工面），
    轴承孔 Ø32 × 10、通孔 Ø20、M5 柱头孔 × 4、M3 底孔 × 3 从凸台一侧一次装夹；平口钳夹底板两侧。"""
    S, cam_doc = _cam()
    from analysis.cam import machines
    from analysis.cam import tools as TL
    from freecad_addon.fc import cam_fc

    doc = new_doc("F01Cam")
    hb = make_housing(doc)
    shape = hb.Shape.copy()
    bb = shape.BoundBox
    print("CAM housing bbox", bb)
    lib = TL.load()
    # 示例刀具库没有 Ø16 立铣刀、Ø5.5 / Ø2.5 钻头（卡点 23）：按库里同类示例刀抄一份、只改直径，标“示例（虚构）”——
    # 和示例库本身一样只作演示；正式加工换成车间自己的刀具库
    import copy
    import json

    base = {t["id"]: t for t in lib["tools"]}
    extra = []
    for src, nid, dia, num in (("EM10", "EM16", 16.0, 31), ("DR6.6", "DR5.5", 5.5, 32), ("DR6.6", "DR2.5", 2.5, 33)):
        t = copy.deepcopy(base[src])
        t.update(id=nid, number=num, diameter_mm=dia, name="Ø%g %s（示例，虚构，按 %s 抄）" % (dia, "立铣刀" if "EM" in src else "钻头", src))
        if "shank_diameter_mm" in t:
            t["shank_diameter_mm"] = dia
        if t.get("holder"):
            t["holder"]["profile_mm"][0][0] = max(t["holder"]["profile_mm"][0][0], dia / 2 + 2)
            t["holder"]["profile_mm"][1][0] = t["holder"]["profile_mm"][0][0]
        t["source"] = {"kind": "example", "ref": "虚构示例（平缝机实战补，按 %s 抄）" % src}
        extra.append(t)
    lib = {**lib, "tools": lib["tools"] + extra}
    os.makedirs(OUT, exist_ok=True)
    lib_path = os.path.join(OUT, "tools_ls_demo.json")
    with open(lib_path, "w", encoding="utf-8") as f:
        json.dump(lib, f, ensure_ascii=False, indent=1)
    lib = TL.load(lib_path)
    plan = cam_doc.mill_plan(shape, lib, "K", profile=False, max_rpm=float(machines.get("EX-VMC")["max_rpm"]))
    # 毛坯 = 铸件（ADR-0286 毛坯模型）：轴承孔、通孔铸成 Ø16 通孔，其余孔不铸、全部实心；底面是铸件面不加工
    import FreeCAD
    import Part

    zt = bb.ZMax
    fill = Part.makeCylinder(HB["bore"] / 2, zt, FreeCAD.Vector(0, 0, 0))
    for sx in (-1, 1):
        for sy in (-1, 1):
            fill = fill.fuse(Part.makeCylinder(5.0, HB["bt"], FreeCAD.Vector(sx * HB["bolt"][0], sy * HB["bolt"][1], 0)))
    for k in range(3):
        a = math.radians(90 + 120 * k)
        fill = fill.fuse(Part.makeCylinder(1.5, zt, FreeCAD.Vector(HB["pcd"] / 2 * math.cos(a), HB["pcd"] / 2 * math.sin(a), 0)))
    casting = shape.fuse(fill.common(Part.makeBox(200, 200, zt, FreeCAD.Vector(-100, -100, 0)).common(
        shape.fuse(fill).removeSplitter()))).removeSplitter()
    casting = casting.cut(Part.makeCylinder(8.0, zt + 1, FreeCAD.Vector(0, 0, -0.5))).removeSplitter()
    print("CAM casting volume", casting.Volume, "part", shape.Volume)
    print("CAM plan ops", [(o.get("type"), o.get("title"), (o.get("tool") or {}).get("id")) for o in plan["ops"]])
    print("CAM plan notes", plan["notes"])
    # 工序顺序：问渠CAM 把同轴的 Ø32 沉孔排在 Ø20 螺旋铣孔后面，螺旋铣孔快移下到 Ø32 孔底就扎进还没铣的料里
    # （整机仿真报“快移撞到工件 9.5 mm”，卡点 24）——像用户在加工树里拖一下，把 Ø32 沉孔挪到 Ø20 前面
    ops = list(plan["ops"])
    big = [o for o in ops if o.get("type") == "cbore" and "Ø32" in (o.get("title") or "")]
    hel = [o for o in ops if o.get("type") == "helix"]
    print("CAM mill order", [(o.get("type"), o.get("title")) for o in plan["ops"]])
    if big and hel and ops.index(big[0]) > ops.index(hel[0]):
        ops.remove(big[0])
        ops.insert(ops.index(hel[0]), big[0])
    prog, stock = cam_fc.program(shape, ops, stock_shape=casting)
    print("CAM stock", stock)
    lengths = {o["tool"]["id"]: 120.0 for o in plan["ops"]}
    ms = {"work_offset_mm": [0.0, 0.0, 40.0], "fixtures": S.vise_jaws(stock, 8, jaw_t=3.0, parallel_h=20.0), "tool_library": lib_path,   # 垫铁 3 mm 薄板：让开四角 M5 通孔 "tool_library": lib_path,
          "tools": {str(o["number"]): {"tool": o["tool"]["id"], "length_mm": lengths[o["tool"]["id"]]} for o in ops}}
    from freecad_addon.fc import cam_objects as CO

    stock = {**stock, "top_triangles": CO._part_triangles(casting, zt)}   # 界面里“毛坯模型”同样这样传（cam_objects）
    setup = {"mode": "program", "machine": "EX-VMC", "item": "机壳前轴承座局部 F-01", "kienzle": "GJL250", "program": prog,
             "stock": stock, "machine_sim": ms, "post": "fanuc", "target_triangles": CO._part_triangles(shape, zt)}
    r = S.run(setup)
    ids = [u["id"] for u in S.unconfirmed(r)]
    if ids:
        r = S.run({**setup, "ack_unknowns": ids})
    data = r["data"]
    print("CAM mill verdict", data["verdict"], "time", round(data["total_time_s"], 1), "unknowns", data.get("unknowns"))
    assert data["verdict"] != "error"
    p = data["programs"][0]
    sim = p["sim"]
    print("CAM mill sim", sim, [(c["level"], c["text"][:120]) for c in p["checks"] if c["level"] in ("error", "warn")])
    assert sim["over_cells"] == 0                            # 没有过切
    # 三个 M3 盲孔底：FreeCAD 1.1 起孔特征缺省带 118° 钻尖锥底，和钻头钻出来的一样，没有残留（原来 1.0 的模型是平底，
    # 那时残留是 Ø2.5 钻尖的高 1.25 / tan59° = 0.751 mm）。先核对模型真有这三个锥底，再要求残留为 0
    tips = [f for f in shape.Faces if f.Surface.TypeId == "Part::GeomCone" and abs(abs(math.degrees(f.Surface.SemiAngle)) - 59) < 1e-6]
    assert len(tips) == 3 and all(abs(f.BoundBox.ZLength - 1.25 / math.tan(math.radians(59))) < 1e-3 for f in tips)
    assert abs(sim["dev_max_mm"]) < 0.01 and abs(sim["dev_min_mm"]) < 0.01 and sim["under_cells"] == 0, sim
    rel = p["release"]
    assert rel and rel.get("text") and not p.get("not_for_machine")
    fn = os.path.join(OUT, "F-01_O%04d_mill.nc" % p["number"])
    with open(fn, "w", encoding="utf-8") as f:
        f.write(rel["text"])
    kinds = [o.get("type") for o in ops]
    assert kinds.count("drill") == 2 and "helix" in kinds and kinds.count("cbore") == 2 and "pocket" in kinds, kinds
    STATS["mill"] = dict(time_s=data["total_time_s"], ops=[(o.get("type"), o["tool"]["id"]) for o in ops], file=fn, sim=sim)


# ---------------------------------------------------------------- 第 7 步：整机产品图（问渠渲染，LuxCoreRender）
WQLS_DIR = os.environ.get("WQ_WQLS_DIR", "")    # WQ-LS 整机 STEP（WenQuest factory/digital/web/public/wqls/step，机床坐标、已装好）
LOGO_SVG = ('<svg viewBox="0 0 32 32" xmlns="http://www.w3.org/2000/svg"><rect width="32" height="32" rx="7" fill="#1c9c8f"/>'
            '<path d="M5 11c4 0 6-3 11-3s7 3 11 3" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/>'
            '<path d="M5 21c4 0 6 3 11 3s7-3 11-3" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/>'
            '<circle cx="9" cy="16" r="1.8" fill="#e8a50b"/><circle cx="16" cy="16" r="1.8" fill="#fff"/>'
            '<circle cx="23" cy="16" r="1.8" fill="#fff"/></svg>')    # 官网 site/cn/assets/logo.svg


def _logo_png(path, h=320):
    """问渠标（官网 logo.svg）+ “问渠 WenQuest” 字样，透明底 PNG。"""
    from PySide import QtCore, QtGui

    try:
        from PySide import QtSvg
    except ImportError:
        from PySide6 import QtSvg
    f = QtGui.QFont(_cjk_font())
    f.setPixelSize(int(h * 0.56))
    f.setBold(True)
    text = "问渠 WenQuest"
    tw = QtGui.QFontMetrics(f).horizontalAdvance(text) if hasattr(QtGui.QFontMetrics(f), "horizontalAdvance") \
        else QtGui.QFontMetrics(f).width(text)
    w = int(h * 1.18 + tw + h * 0.12)                     # 按字的实际宽度定图宽（第一版定死 4.6 h，“WenQuest”被截成“WenQue”）
    img = QtGui.QImage(w, h, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    QtSvg.QSvgRenderer(QtCore.QByteArray(LOGO_SVG.encode())).render(p, QtCore.QRectF(0, 0, h, h))
    p.setFont(f)
    p.setPen(QtGui.QColor("#1d2a30"))
    p.drawText(QtCore.QRectF(h * 1.18, 0, w - h * 1.18, h), int(QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft), text)
    p.end()
    img.save(path)
    return path


def build_machine_scene(doc):
    """WQ-LS 整机：机壳上件、下件（油盘）、上轴、下轴、针杆等，按机床坐标原样放；外观按零件；机臂正面贴问渠标。"""
    import glob

    import Part

    from wenquest import decal, render

    objs = {}
    for f in sorted(glob.glob(os.path.join(WQLS_DIR, "*.step"))):
        name = os.path.splitext(os.path.basename(f))[0].replace("-", "_")
        o = doc.addObject("Part::Feature", name)
        o.Shape = Part.read(f)
        objs[name] = o
    doc.recompute()
    paint = (0.86, 0.85, 0.81)                                  # 机壳暖白漆
    for k, o in objs.items():
        if k == "HSG_LS_U":
            render.set_appearance(o, "car_paint", paint)
        elif k == "HSG_LS_L":
            render.set_appearance(o, "plastic_matte", (0.10, 0.11, 0.12))
        else:
            render.set_appearance(o, "chrome")
    hu = objs["HSG_LS_U"]
    # 立柱正面（朝前 −y 的最大平面；铸件上它是“拉伸曲面”，卡点 25 修好后才贴得上）贴标
    cands = []
    for i, f in enumerate(hu.Shape.Faces):
        if f.Area > 5000 and decal.is_planar(f):
            u, v = f.Surface.parameter(f.CenterOfMass)
            if f.normalAt(u, v).y < -0.99:
                cands.append((f.Area, i))
    area, fi = max(cands)
    logo = _logo_png(os.path.join(OUT, "wenquest_logo_decal.png"))
    dc = decal.make(hu, "Face%d" % (fi + 1), logo, width=float(os.environ.get("WQ_LOGO_W", "100")),
                    angle=float(os.environ.get("WQ_LOGO_ANGLE", "0")))
    doc.recompute()
    # 面的形心靠立柱右边圆角，标的右半截落到转角后面（12-21 第一张图“WenQue”被切）：挪到立柱平直段中间
    f = hu.Shape.Faces[fi]
    pts = decal.mesh(dc)[0]
    xs = [p.x for p in pts]
    want = f.BoundBox.XMin + 0.45 * (f.BoundBox.XMax - f.BoundBox.XMin)
    du = want - (min(xs) + max(xs)) / 2
    ux = pts[1] - pts[0]
    dc.OffsetU = float(dc.OffsetU) + du * (1 if ux.x >= 0 else -1)
    doc.recompute()
    pts = decal.mesh(dc)[0]
    assert f.BoundBox.XMin + 5 < min(p.x for p in pts) and max(p.x for p in pts) < f.BoundBox.XMax - 5
    return objs, dc


def test_s7_decal_on_the_curved_arm(tmp_path):
    """平缝机机壳上件机臂正面（自由曲面）贴标：投影完整、都贴着面、朝外；渲染用的网格位置和视图一致（差 < 0.2 mm）；
    装了渲染引擎时再真渲一张，绿、蓝两块的中心和 3D 视图差 < 3 像素。细则-对标SW-28 第 7 项。"""
    import FreeCAD
    import Part
    from test_round25_gui import _decal_png

    from wenquest import decal

    step = os.path.join(WQLS_DIR or "", "HSG-LS-U.step")
    if not os.path.isfile(step):
        pytest.skip("没有 WQ-LS 机壳 STEP（WQ_WQLS_DIR）")
    doc = new_doc("DecalArm")
    o = doc.addObject("Part::Feature", "Arm")
    o.Shape = Part.read(step)
    doc.recompute()
    best = None
    for i, f in enumerate(o.Shape.Faces):
        if f.Area < 2000 or f.Surface.TypeId != "Part::GeomBSplineSurface" or f.BoundBox.XLength < 80:   # 沿机臂走的过渡曲面
            continue
        c = f.valueAt(*decal._anchor(type("A", (), {})(), f))
        n = f.normalAt(*f.Surface.parameter(c))
        if n.y < -0.6 and (best is None or f.Area > best[0]):
            best = (f.Area, i + 1, c)
    assert best, "没找到机臂正面的自由曲面"
    print("ARM face", best, o.Shape.Faces[best[1] - 1].Surface.TypeId)
    f = o.Shape.Faces[best[1] - 1]
    d = decal.make(o, "Face%d" % best[1], _decal_png(tmp_path), width=20.0, point=best[2])
    a = decal.mesh(d, deflection=0.1)
    b = decal.mesh(d, decal.RENDER_LIFT, 1.0)
    for pts, tris, _uv, nors in (a, b):
        assert pts and all(n.y < 0 for n in nors)
        assert max(f.distToShape(Part.Vertex(p))[0] for p in pts) < 1.1
        flat = sum(((pts[j] - pts[i]).cross(pts[k] - pts[i])).Length / 2 for i, j, k in tris)
        assert 200 * 0.98 < flat < 200 * 1.6, flat            # 20 × 10 投影上去，斜的地方面积变大
    box = [FreeCAD.BoundBox(min(p.x for p in q), min(p.y for p in q), min(p.z for p in q),
                            max(p.x for p in q), max(p.y for p in q), max(p.z for p in q)) for q in (a[0], b[0])]
    assert (box[0].Center - box[1].Center).Length < 0.2 and abs(box[0].DiagonalLength - box[1].DiagonalLength) < 0.4, box
    from wenquest import render

    if not render.available():
        return
    import FreeCADGui as Gui
    import numpy as np
    from PySide import QtGui

    v = Gui.ActiveDocument.ActiveView
    v.setCameraType("Orthographic")
    n = f.normalAt(*f.Surface.parameter(best[2]))
    z = FreeCAD.Vector(0, 0, 1)
    x = z.cross(n).normalize()
    v.setCameraOrientation(FreeCAD.Rotation(x, n.cross(x), n, "ZXY").Q)
    pump(1.5)                                                 # 转视角有动画，转完再摆相机
    cam = v.getCameraNode()
    p = best[2] + n * 300
    cam.position.setValue(p.x, p.y, p.z)
    cam.height.setValue(40)
    cam.nearDistance.setValue(1)
    cam.farDistance.setValue(900)
    pump(0.5)
    shot = str(tmp_path / "arm.png")
    v.saveImage(shot, 400, 320, "White")
    im = QtGui.QImage(shot)
    view = np.array([[(lambda c: (c.red(), c.green(), c.blue()))(im.pixelColor(i, j)) for i in range(400)] for j in range(320)], float)
    cfg, _i = render.build(render.scene_items(doc), render.camera_from_view(v), 400, 320, "furnace", "preview", False, False, spp=48)
    r = render.Render(cfg, 400, 320).start().wait(300)
    r.save(os.path.join(OUT, "decal_arm_render.png"))
    ren = np.asarray(r.image(), float)[:, :, :3]
    r.stop()

    def centre(a, main, other):                               # 主色比别的两色都高出一截的像素
        m = (a[:, :, main] > a[:, :, other] + 50) & (a[:, :, main] > a[:, :, 0] + 50)
        assert m.sum() > 1000, m.sum()
        q = np.argwhere(m)
        return q.mean(0)

    for main, other in ((1, 2), (2, 1)):
        a, b = centre(view, main, other), centre(ren, main, other)
        print("DECAL arm: view", a, "render", b)
        assert np.abs(a - b).max() < 3, (a, b)


def _machine_camera(bb, az=-34.0, el=12.0, dist=2.9, fov=28.0):
    import FreeCAD

    c = bb.Center - FreeCAD.Vector(0, 0, 0.12 * (bb.ZMax - bb.ZMin))     # 往下看一点：底座整块入画
    r = bb.DiagonalLength / 2
    a, e = math.radians(az), math.radians(el)
    d = FreeCAD.Vector(math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))   # 从前偏左上方看
    pos = c + d * (r * dist)
    return {"type": "perspective", "pos": pos, "dir": (c - pos).normalize(), "up": FreeCAD.Vector(0, 0, 1), "fov": fov}


def test_s7_machine_render():
    if not WQLS_DIR or not os.path.isdir(WQLS_DIR):
        pytest.skip("没有 WQ-LS 整机 STEP（WQ_WQLS_DIR）")
    from wenquest import render

    if not render.available():
        pytest.skip("没装渲染引擎 pyluxcore")
    doc = new_doc("WQLSRender")
    objs, dc = build_machine_scene(doc)
    items = render.scene_items(doc)
    bb = render.bbox(items)
    w, h = int(os.environ.get("WQ_RENDER_W", "960")), int(os.environ.get("WQ_RENDER_H", "540"))
    spp = int(os.environ.get("WQ_RENDER_SPP", "48"))
    cam = _machine_camera(bb)
    cfg, info = render.build(items, cam, w, h, os.environ.get("WQ_RENDER_SCENE", "studio"), "high", True, True,
                             spp=spp, seconds=int(os.environ.get("WQ_RENDER_SECONDS", "900")))
    r = render.Render(cfg, w, h).start().wait(timeout=1800)
    out = os.path.join(OUT, "WQ-LS_render.png")
    r.save(out)
    img = r.image()
    print("RENDER", w, h, spp, info, "mean", img.mean(), "file", out)
    assert img.mean() > 20 and img.std() > 10                    # 不是全黑 / 全白
    _save(doc, "WQ-LS_render_scene")


def test_s7_decal_on_planar_extrusion_face():
    """卡点 25：直线轮廓拉出来的“拉伸曲面”其实是平面，贴图要贴得上（铸件机壳的立柱正面就是这种面）。"""
    import FreeCAD
    import Part

    from wenquest import decal

    doc = new_doc("DecalExtr")
    bs = Part.BSplineCurve()
    bs.interpolate([FreeCAD.Vector(x, 0, 0) for x in (0, 30, 70, 100)])   # 轮廓是 B 样条（导进来的铸件常这样），其实是直的
    face = bs.toShape().extrude(FreeCAD.Vector(0, 0, 60))
    assert face.Surface.__class__.__name__ == "SurfaceOfExtrusion" and decal.is_planar(face)
    o = doc.addObject("Part::Feature", "Wall")
    o.Shape = face
    doc.recompute()
    os.makedirs(OUT, exist_ok=True)
    logo = _logo_png(os.path.join(OUT, "logo_t.png"), h=64)
    dc = decal.make(o, "Face1", logo, width=40.0)
    pts, tris, uvs, nors = decal.mesh(dc)
    assert len(pts) == 4 and all(abs(p.y) < 0.02 for p in pts)          # 贴在 y = 0 的面上（离面 0.01）
    assert abs((pts[1] - pts[0]).Length - 40.0) < 1e-6


# ---------------------------------------------------------------- 第 8 步：交付包
PKG_FILES = {   # 交付包里的文件：(放进哪个文件夹, 说明)
    "LS-101_upper_shaft.FCStd": ("1_零件 Parts", "上轴 LS-101 / upper shaft"),
    "N-02_needle_rod.FCStd": ("1_零件 Parts", "针杆连杆 N-02 / needle rod"),
    "crank_disc.FCStd": ("1_零件 Parts", "曲柄盘 LS-102 / crank disc"),
    "F-01_bearing_seat.FCStd": ("1_零件 Parts", "机壳前轴承座局部 F-01 / bearing seat"),
    "upper_shaft_assembly.FCStd": ("2_装配 Assembly", "上轴部件 LS-100（关节可转）/ upper shaft assembly"),
    "LS-101_上轴.pdf": ("3_图纸 Drawings", "上轴零件图 / part drawing"),
    "LS-101_上轴.dxf": ("3_图纸 Drawings", "上轴零件图 DXF（带偏差；不含形位公差框、粗糙度）/ part drawing DXF"),
    "LS-101_drawing.FCStd": ("3_图纸 Drawings", "零件图源文件 / drawing source"),
    "LS-100_上轴部件.pdf": ("3_图纸 Drawings", "装配图 / assembly drawing"),
    "LS-100_assembly_drawing.FCStd": ("3_图纸 Drawings", "装配图源文件 / drawing source"),
    "LS-101_O1001_right.nc": ("5_加工 NC", "上轴车削 右端（示例车床，FANUC）/ turning, right end"),
    "LS-101_O1002_left.nc": ("5_加工 NC", "上轴车削 调头左端 / turning, left end"),
    "F-01_O6001_mill.nc": ("5_加工 NC", "轴承座铣削（示例加工中心，FANUC）/ bearing seat milling"),
    "tools_ls_demo.json": ("5_加工 NC", "示例刀具库（虚构）/ demo tool library (fictional)"),
    "WQ-LS_render.png": ("6_渲染 Render", "WQ-LS 整机产品图 / product render"),
}
STEP_OF = {"LS-101_upper_shaft.FCStd": "LS-101_上轴.step", "N-02_needle_rod.FCStd": "N-02_针杆连杆.step",
           "crank_disc.FCStd": "LS-102_曲柄盘.step", "F-01_bearing_seat.FCStd": "F-01_轴承座.step",
           "upper_shaft_assembly.FCStd": "LS-100_上轴部件.step"}


def _solids_of(doc):
    """文档里要导出的形体：实体（Body）的结果；装配时取装配体整体。"""
    asm = [o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject"]
    if asm:
        return [asm[0]]
    bodies = [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]
    return bodies[-1:] if bodies else [o for o in doc.Objects if hasattr(o, "Shape") and o.Shape.Solids][-1:]


def test_s8_delivery_package():
    """交付包：零件 / 装配 FCStd 与 STEP、图纸 PDF / DXF、明细表 Excel、分析报告、G 代码、渲染图、说明；
    逐个打开查：FCStd 能打开、重算无错；STEP 读回体积对原件（≤ 0.01 %）；Excel 能读、行数对；G 代码有程序头。"""
    import shutil
    import zipfile

    import FreeCAD
    import Import
    import Part

    missing = [f for f in PKG_FILES if not os.path.exists(os.path.join(OUT, f))]
    if missing:
        pytest.skip("前面几步的产出还没有：%s（先跑 test_s1…s7）" % missing)
    pkg = os.path.join(OUT, "LS-walk-delivery")
    shutil.rmtree(pkg, ignore_errors=True)
    rows = []
    for f, (sub, what) in PKG_FILES.items():
        os.makedirs(os.path.join(pkg, sub), exist_ok=True)
        shutil.copy2(os.path.join(OUT, f), os.path.join(pkg, sub, f))
        rows.append((sub, f, what))
    # STEP：每个零件、上轴部件各一个；读回比体积
    vols = {}
    for f, step in STEP_OF.items():
        doc = FreeCAD.openDocument(os.path.join(OUT, f), True)
        doc.recompute()
        bad = [o.Name for o in doc.Objects if hasattr(o, "isValid") and not o.isValid()
               and o.TypeId.startswith(("PartDesign", "Part::"))]
        assert not bad, (f, bad)
        objs = _solids_of(doc)
        sub = PKG_FILES[f][0]
        path = os.path.join(pkg, sub, step)
        Import.export(objs, path)
        v0 = sum(s.Volume for o in objs for s in o.Shape.Solids)
        v1 = sum(s.Volume for s in Part.read(path).Solids)
        assert v0 > 0 and abs(v1 - v0) / v0 < 1e-4, (f, v0, v1)
        vols[step] = v0
        rows.append((sub, step, "STEP（%.0f mm³）" % v0))
        FreeCAD.closeDocument(doc.Name)
    # 明细表 Excel（和装配图上的明细栏同一份数据）
    from wenquest import bom

    doc = FreeCAD.openDocument(os.path.join(OUT, "LS-100_assembly_drawing.FCStd"), True)
    asm = bom.assembly_of(doc)
    brows = bom.rows_of(asm)
    FreeCAD.closeDocument(doc.Name)
    try:
        import openpyxl
    except ImportError:
        openpyxl = None
    xlsx = os.path.join(pkg, "4_明细表 BOM", "LS-100_明细表.xlsx")
    os.makedirs(os.path.dirname(xlsx), exist_ok=True)
    head = ["序号 No.", "代号 Code", "名称 Name", "数量 Qty", "材料 Material", "单件质量 kg", "总计 kg", "备注 Note"]
    if openpyxl is not None:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "LS-100"
        ws.append(head)
        for r in brows:
            ws.append([r["no"], r["code"], r["name"], r["qty"], r["material"],
                       float(r["unit"]) if r["unit"] else None, float(r["total"]) if r["total"] else None, r["note"]])
        for col, wd in zip("ABCDEFGH", (8, 16, 22, 8, 14, 12, 10, 12)):
            ws.column_dimensions[col].width = wd
        wb.save(xlsx)
        assert openpyxl.load_workbook(xlsx).active.max_row == len(brows) + 1
    else:                                                    # 没有 openpyxl 时出 CSV（Excel 能直接打开）
        import csv

        xlsx = xlsx[:-5] + ".csv"
        with open(xlsx, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(head)
            for r in brows:
                w.writerow([r["no"], r["code"], r["name"], r["qty"], r["material"], r["unit"], r["total"], r["note"]])
    rows.append(("4_明细表 BOM", os.path.basename(xlsx), "明细表 %d 行 / BOM" % len(brows)))
    # G 代码：有程序头、示例机床标记
    for f in ("LS-101_O1001_right.nc", "LS-101_O1002_left.nc", "F-01_O6001_mill.nc"):
        text = open(os.path.join(OUT, f), encoding="utf-8").read()
        assert text.startswith("%") and "WENQUEST CAM" in text and "EXAMPLE MACHINE" in text and text.rstrip().endswith("%"), f
    # 分析报告、说明
    rep = os.path.join(pkg, "分析报告 Analysis.md")
    with open(rep, "w", encoding="utf-8") as fh:
        fh.write(ANALYSIS_MD)
    with open(os.path.join(pkg, "README.md"), "w", encoding="utf-8") as fh:
        fh.write(README_HEAD)
        fh.write("| 文件夹 Folder | 文件 File | 内容 Contents |\n| --- | --- | --- |\n")
        for sub, f, what in rows:
            fh.write("| %s | %s | %s |\n" % (sub, f, what))
        fh.write(README_TAIL)
    z = os.path.join(OUT, "LS-walk-delivery.zip")
    if os.path.exists(z):
        os.remove(z)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _d, files in os.walk(pkg):
            for f in files:
                p = os.path.join(root, f)
                zf.write(p, os.path.relpath(p, OUT))
    with zipfile.ZipFile(z) as zf:
        names = zf.namelist()
        assert zf.testzip() is None
    print("PKG", z, os.path.getsize(z), len(names), "files")
    assert len(names) == len(PKG_FILES) + len(STEP_OF) + 3


README_HEAD = """# 平缝机上轴部件 · 问渠 CAD 全流程实战交付包 / Lockstitch upper-shaft unit — WenQuest CAD end-to-end delivery

一个工程师拿到《机械设计》33.11 的上轴 LS-101，在问渠 CAD 里从草图一路做到加工程序和产品图的全部产出。
Everything an engineer produced in WenQuest CAD for the LS-101 upper shaft of *Machine Design* 33.11 — from sketches to NC programs and a product render.

- 打开 FCStd 用问渠 CAD（或 FreeCAD 1.1）；STEP 任何 CAD 都能读；图纸看 PDF（DXF 有上下偏差，没有形位公差框和粗糙度符号）。
  Open FCStd with WenQuest CAD (or FreeCAD 1.1); STEP opens in any CAD; read drawings from the PDF (the DXF has the limits but no tolerance frames or surface finish symbols).
- **G 代码是示例机床、示例刀具库编的，参数虚构，不能直接上机床**；换成自己的机床、刀具重算。
  **NC programs were made for a fictional example machine and tool library — do not run them on a real machine**; recompute with your own machine and tools.
- 装配里的紧定螺钉是紧固件插件（Fasteners）对象：问渠 CAD 自带；纯 FreeCAD 没装插件时它显示不出来，看 STEP 即可。
  The set screw in the assembly is a Fasteners add-on object (bundled with WenQuest CAD); in plain FreeCAD without the add-on, use the STEP.
- 只有上轴写了材料（45 钢，书里给的）和重量；其余零件书里没给材料，明细表空着，不编。
  Only the shaft has a material (C45, from the book) and mass; other materials are not given in the book and are left blank.
- 数据出处：尺寸、载荷取自《机械设计》33.11；轴承尺寸 GB/T 276；配合 GB/T 1800 / GB/T 275；标“示意”的是书里没给、按常用值取的。
  Sources: dimensions and loads from *Machine Design* 33.11; bearing GB/T 276; fits GB/T 1800 / GB/T 275; items marked “示意 (indicative)” are common values where the book gives none.

"""
README_TAIL = """
详细过程、27 个卡点及修法见 wenquest-cad 仓库 `docs/细则-平缝机全流程实战.md`。
Full record and the 27 issues found (with fixes) are in `docs/细则-平缝机全流程实战.md` of the wenquest-cad repository.
"""
ANALYSIS_MD = """# 分析报告 / Analysis report — 上轴 LS-101

## 1 有限元（CalculiX，二阶四面体，约 11.6 万节点）/ FEA
| 项目 Item | 问渠 CAD | 对照 Reference | 差 Diff |
| --- | --- | --- | --- |
| 轴身 x = 60 表面弯曲应力 / bending stress at x = 60 | 14.37 MPa | 梁理论 M/W 14.40 MPa | −0.2 % |
| 一阶固有频率 / 1st natural frequency | 626.7 Hz | 阶梯梁（E 210 GPa、ρ 7800）635.6 Hz | −1.4 % |
| 最大等效应力 / peak von Mises | 91.6 MPa @ 截面 I（Ø10→Ø12 圆角，x = 21.7） | 名义 47.5 MPa → Kt ≈ 1.93 | — |

载荷：5000 r/min 上止点曲柄力 424.17 N（33.11），加在曲柄座外圆；支承：两个轴承位中点一圈棱边铰支、轴向限一点。
Load: crank force 424.17 N at TDC, 5000 r/min (33.11) on the crank seat; supports: hinge rings at the two bearing mid-planes, one point fixed axially.

## 2 加工仿真（问渠CAM）/ Machining simulation
| 程序 Program | 机床 Machine | 时间 Time | 结果 Result |
| --- | --- | --- | --- |
| O1001 / O1002 上轴车削 | 示例数控车床（虚构），一夹一顶 | 90 s | 无过切，车出形状对模型 ≤ 0.0011 mm（含圆角、倒角；两处铣平面没加工） |
| O6001 轴承座铣削 | 示例立式加工中心（虚构），平口钳 | 260 s | 无过切、无残留（和模型最大差 0.0004 mm） |

## 3 装配 / Assembly
上轴部件 7 种零件：转动 0–176° 曲柄销始终在 R15.5 圆上；干涉只有已知三处（螺纹名义重叠；虚拟样机针杆与连杆同平面——教材模型问题，已报 WenQuest）。
Seven part types; crank turns 0–176° with the pin on the R15.5 circle; interferences only at the three known spots.
"""


# 上轴自动出图该有的数：11 个手工图上的（两处铣平面一样，断面只剖一处写 2×），加两处平面的长和位置
UPPER = sorted([297, 22, 10, 10, 40, 10, 12, 16, 12, 10, 9.5] + [18, 2, 20, 7])


def _upper_drawing(b, tag, page="features"):
    """点“自动出图”→ 公差表 → 全部标上。返回 (图纸, 表里的行, 点击数)"""
    import TechDrawGui
    import walkui as U
    from wenquest import drawing

    U.LOG.part("36 " + tag)
    U.pick(b)
    U.button(page, "WQ_AutoDrawing")
    d = U.dialog("WQ_AutoToleranceDialog")
    page = drawing.active_page()
    TechDrawGui.exportPageAsPdf(page, os.path.join(OUT, "LS-101_自动出图_{}.pdf".format(tag)))
    rows = [(d.findChild(U.W().QTableWidget).item(i, 0).text(), d.findChild(U.W().QTableWidget).item(i, 1).text()) for i in range(d.findChild(U.W().QTableWidget).rowCount())]
    if os.environ.get("WQ_UI_SHOTS"):
        d.grab().save(os.path.join(os.environ["WQ_UI_SHOTS"], "w36_table_{}.png".format(tag)))
    U.ok(d)
    pump(1.0)
    TechDrawGui.exportPageAsPdf(page, os.path.join(OUT, "LS-101_自动标公差_{}.pdf".format(tag)))
    if os.environ.get("WQ_UI_SHOTS"):
        TechDrawGui.exportPageAsPdf(page, os.path.join(os.environ["WQ_UI_SHOTS"], "w36_ls_{}.pdf".format(tag)))
    return page, rows


@pytest.mark.parametrize("assembled", [True, False])
def test_s4_shaft_auto_drawing(assembled):
    """第 36 轮验收 1、3、4、6：上轴一次出图、标公差。打开装配时两个 6201 自动认成轴承位；没打开时列成“请您定”，不给数。"""
    import walkui as U
    from test_round34_gui import _look
    from wenquest import arrange, custprops, drawcheck

    if assembled:
        pytest.importorskip("FastenersCmd")            # 上轴部件里有国标螺钉；推送检查的机器没装插件，服务器实测有
    doc = new_doc("LS101Auto")
    if assembled:
        _asm, links = build_upper_assembly(doc)
        b = links["Shaft"].LinkedObject
    else:
        b = make_upper_shaft(doc)
    custprops.set_text(b, Description="上轴", PartNumber="LS-101")
    # 装配开着：在装配里点上轴，用“装配体”页的按钮（这里原来没有“自动出图”）
    page, rows = _upper_drawing(links["Shaft"], "assembly", "assembly") if assembled else _upper_drawing(b, "alone")
    clicks = sum(v for v in U.LOG.now.values() if isinstance(v, int))
    print("CLICKS", assembled, clicks, flush=True)
    assert clicks <= 12, clicks                                                 # 第 36 轮验收 3：从选零件到图画完
    dims, geo, let, ra = _look(page)
    got = sorted(round(abs(float(d.getRawValue())), 3) for d in page.Views if d.TypeId == "TechDraw::DrawViewDimension")
    assert got == UPPER, (got, UPPER)
    ask = [w for w, v in rows if not v]
    seats = sorted(x[1:3] for x in dims[12.0])
    if assembled:
        assert seats == [(0.004, -0.004)] * 2 and all("js5" in x[0] for x in dims[12.0]), dims[12.0]
        assert let == ["A", "B"] and [g[:2] for g in geo] == [("circular_runout", "0.003")] * 2 + [("cylindricity", "0.0025")] * 2, (let, geo)
        assert ra == ["0.8", "0.8", "6.3"] and all(g[4] == "['A-B']" for g in geo[:2]), (ra, geo)
        assert {k for k, _t in drawcheck.check(page)} <= {"material", "general", "fit"}, drawcheck.check(page)
        assert all("10" in w for w in ask) and len(ask) == 6, ask              # 装曲柄盘、装带轮的两段：配合、跳动、粗糙度请人定
    else:
        assert seats == [(0.0, 0.0)] * 2 and not let and not geo and ra == ["6.3"], (seats, let, geo, ra)
        assert sum("12" in w for w in ask) == 2, ask
    assert arrange.overlaps(page) == [] and arrange.struck(page) == []
    assert len(arrange.crossings(page)) <= 2, arrange.crossings(page)
    _save(doc, "LS-101_auto_" + ("assembly" if assembled else "alone"))
