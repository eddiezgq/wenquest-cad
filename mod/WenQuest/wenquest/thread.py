"""螺纹特征（细则-对标SW-4 第 5 步，对标表 3.13；SolidWorks 的“螺纹线”）。

选圆柱（外螺纹）或孔（内螺纹）的一条圆边，选规格，填长度、起点偏移、右旋 / 左旋，切出真实螺纹。
- 规格：FreeCAD 自带的 ISO 普通螺纹粗牙、细牙表（孔特征里的规格名，如 M10x1.5：大径 10、螺距 1.5），
  名字照 ISO 写（12-04 Eddie：GB 原文拿不到，先用国际标准，到时候补国标）。
- 牙型：普通螺纹基本牙型（H = √3/2·P；外螺纹牙底在 d − 5H/4、牙顶平台 P/8，牙底平台 P/4；内螺纹牙顶在
  D1 = D − 5H/4、平台 P/4，牙底在 D、平台 P/8），不带公差带。
- 做法：牙槽截面沿螺旋线扫出（副法向沿轴线），截在螺纹长度范围内，从实体上切掉。
  牙槽截面在实体表面外多伸一段（宽度不再变大，相邻两圈不相交），和实体表面相交在牙侧上，不在棱上。
"""

import math
import re

import FreeCAD

from . import pdfeature
from .i18n import tr

T30 = math.tan(math.radians(30))
_SIZES = {}


def sizes(fine=False):
    """FreeCAD 孔特征里 ISO 普通螺纹的规格名（粗牙 / 细牙）。"""
    key = "fine" if fine else "coarse"
    if key not in _SIZES:
        doc = FreeCAD.newDocument("WQThreadSizes", hidden=True)
        try:
            body = doc.addObject("PartDesign::Body", "B")
            h = body.newObject("PartDesign::Hole", "H")
            h.ThreadType = "ISOMetricFineProfile" if fine else "ISOMetricProfile"
            _SIZES[key] = list(h.getEnumerationsOfProperty("ThreadSize"))
        finally:
            FreeCAD.closeDocument(doc.Name)
    return _SIZES[key]


def parse(size):
    """'M10x1.5' → (10.0, 1.5)。"""
    m = re.match(r"^M([0-9.]+)x([0-9.]+)$", size)
    if not m:
        raise ValueError(tr("不认识的规格：", "unknown size: ") + size)
    return float(m.group(1)), float(m.group(2))


def basic(d, P):
    """基本牙型的几个尺寸：H、小径 d1 = d − 5H/4、中径 d2 = d − 3H/4。"""
    H = math.sqrt(3) / 2 * P
    return {"H": H, "d": d, "d1": d - 5 * H / 4, "d2": d - 3 * H / 4, "P": P}


def groove_profile(d, P, internal, extra):
    """牙槽截面（在 XZ 平面，x = 半径，z = 轴向，以 z = 0 为中心），要从实体上去掉的部分。extra：伸到实体外的长度。"""
    import Part

    V = FreeCAD.Vector
    b = basic(d, P)
    r1, rmaj = b["d1"] / 2, d / 2
    dl = 0.05 * P  # 牙侧越过实体表面一点再折，交线不在棱上
    if not internal:
        # 外螺纹：牙槽底在 r1（宽 P/4），到 rmaj 宽 7P/8，再往外
        hw_in, hw_out = P / 8, 7 * P / 16 + dl * T30
        r_out = rmaj + dl
        pts = [V(r1, 0, -hw_in), V(r_out, 0, -hw_out), V(rmaj + extra, 0, -hw_out),
               V(rmaj + extra, 0, hw_out), V(r_out, 0, hw_out), V(r1, 0, hw_in)]
    else:
        # 内螺纹：牙槽底在 rmaj（宽 P/8），到 r1 宽 3P/4，再往里（孔里）
        hw_out, hw_in = P / 16, 3 * P / 8 + dl * T30
        r_in = r1 - dl
        pts = [V(rmaj, 0, -hw_out), V(r_in, 0, -hw_in), V(max(r1 - extra, 0.05 * r1), 0, -hw_in),
               V(max(r1 - extra, 0.05 * r1), 0, hw_in), V(r_in, 0, hw_in), V(rmaj, 0, hw_out)]
    return Part.makePolygon(pts + [pts[0]])


def removed_area_per_length(d, P, internal):
    """手算：牙槽在实体里的截面积 × 2π × 形心半径 / P，即沿轴每单位长度去掉的体积（mm³/mm）。"""
    b = basic(d, P)
    r1, rmaj = b["d1"] / 2, d / 2
    h = rmaj - r1
    a, c = (P / 4, 7 * P / 8) if not internal else (3 * P / 4, P / 8)  # r1 处宽、rmaj 处宽
    A = h * (a + c) / 2
    rc = r1 + h * (a + 2 * c) / (3 * (a + c))
    return A * 2 * math.pi * rc / P


def thread_tool(d, P, length, internal=False, left=False):
    """局部坐标（轴 = z，从 z = 0 到 length）里的牙槽实体，已截在 [0, length]。"""
    import Part

    V = FreeCAD.Vector
    extra = 0.3 * P + 0.5
    z0 = -2 * P
    ht = length + 4 * P
    r_h = basic(d, P)["d1"] / 2
    helix = Part.makeLongHelix(P, ht, r_h, 0, left)  # 每圈一段（FreeCAD 孔特征的螺纹也这样）：一整条长螺旋面显示时三角化会失败
    helix.translate(V(0, 0, z0))
    prof = groove_profile(d, P, internal, extra)
    prof.translate(V(0, 0, z0))
    ps = Part.BRepOffsetAPI.MakePipeShell(Part.Wire(helix))
    ps.setBiNormalMode(V(0, 0, 1))
    ps.add(Part.Wire(prof))
    ps.build()
    ps.makeSolid()
    sweep = ps.shape()
    if sweep.Volume < 0:
        sweep.reverse()
    slab = Part.makeCylinder(d / 2 + extra + 1, length)
    return sweep.common(slab)


def edge_frame(shape, edge_name):
    """选的圆边：(圆心, 指向实体里的轴向, 半径, 是否内螺纹)。"""
    e = shape.getElement(edge_name)
    if e.Curve.__class__.__name__ != "Circle":
        raise ValueError(tr("要选圆柱或孔的圆边", "select a circular edge"))
    c = FreeCAD.Vector(e.Curve.Location)
    ax = FreeCAD.Vector(e.Curve.Axis).normalize()
    r = e.Curve.Radius
    cyl = None
    for f in shape.ancestorsOfType(e, __import__("Part").Face):
        if f.Surface.__class__.__name__ == "Cylinder":
            cyl = f
            break
    if cyl is None:
        raise ValueError(tr("这条边不在圆柱面上", "the edge is not on a cylindrical face"))
    m = cyl.BoundBox.Center
    if (m - c).dot(ax) < 0:
        ax = -ax
    p = e.valueAt(e.FirstParameter)
    radial = p - c
    radial = radial - ax * radial.dot(ax)
    u, v = cyl.Surface.parameter(p)
    nrm = cyl.normalAt(u, v)
    internal = nrm.dot(radial) < 0  # 孔壁的法向朝轴线
    return c, ax, r, internal


def default_size(r, internal):
    """按圆边直径挑最接近的粗牙规格：外螺纹比大径，内螺纹比小径。"""
    best = None
    for s in sizes(False):
        d, P = parse(s)
        ref = basic(d, P)["d1"] if internal else d
        k = abs(ref - 2 * r)
        if best is None or k < best[0]:
            best = (k, s)
    return best[1]


class Thread(pdfeature.Feature):
    TYPE = "WQThread"
    REFINE = False

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyString", "Edge", "Thread", tr("圆边（前一个特征上的名字）", "Circular edge"))
        obj.addProperty("App::PropertyBool", "Fine", "Thread", tr("细牙", "Fine pitch"))
        obj.addProperty("App::PropertyString", "Size", "Thread", tr("规格（ISO，如 M10x1.5）", "Size, e.g. M10x1.5"))
        obj.addProperty("App::PropertyLength", "Length", "Thread", tr("螺纹长度", "Thread length"))
        obj.addProperty("App::PropertyDistance", "Offset", "Thread", tr("起点离所选边的距离", "Start offset"))
        obj.addProperty("App::PropertyBool", "LeftHanded", "Thread", tr("左旋", "Left-handed"))
        obj.addProperty("App::PropertyBool", "Internal", "Thread", tr("内螺纹（由所选边判断）", "Internal thread"))
        obj.setEditorMode("Internal", 1)
        obj.Length = 10.0

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        c, ax, r, internal = edge_frame(base, obj.Edge)
        if obj.Internal != internal:
            obj.Internal = internal
        d, P = parse(obj.Size)
        tool = thread_tool(d, P, float(obj.Length), internal, obj.LeftHanded)
        rot = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), ax)
        tool.Placement = FreeCAD.Placement(c + ax * float(obj.Offset), rot)
        return base.cut(tool)


def thread(body, edge, size=None, length=10.0, offset=0.0, left=False, fine=False):
    base = body.Tip.Shape
    _c, _ax, r, internal = edge_frame(base, edge)
    size = size or default_size(r, internal)
    return pdfeature.new_feature(body, "PartDesign::FeaturePython", "Thread", Thread, tr("螺纹", "Thread"),
                                 {"Edge": edge, "Size": size, "Fine": fine, "Length": length, "Offset": offset,
                                  "LeftHanded": left})


class ThreadCommand:
    def GetResources(self):
        return {"MenuText": tr("螺纹线", "Thread"),
                "ToolTip": tr("选圆柱（外螺纹）或孔（内螺纹）的一条圆边，按 ISO 普通螺纹切出真实螺纹",
                              "Select a circular edge of a shaft or hole to cut a modeled thread")}

    def IsActive(self):
        return pdfeature.active_body() is not None and any(s[2].startswith("Edge") for s in pdfeature.selected_subs())

    def Activated(self):
        body = pdfeature.active_body()
        edge = [leaf for _o, _s, leaf in pdfeature.selected_subs() if leaf.startswith("Edge")][0]
        _c, _ax, r, internal = edge_frame(body.Tip.Shape, edge)
        size = default_size(r, internal)
        vals = pdfeature.ASK["numbers"](tr("螺纹线 ", "Thread ") + size,
                                        [(tr("长度", "Length"), 10.0, "mm", 0.001, 1e4),
                                         (tr("起点偏移", "Offset"), 0.0, "mm", 0.0, 1e4)])
        if vals:
            thread(body, edge, size, vals[0], vals[1])
