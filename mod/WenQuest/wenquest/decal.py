"""贴图（细则-对标SW-25，对标表 1.12；SolidWorks 的“贴图 Decal”）。

选零件的一个面，贴一张图片（PNG / JPG；PNG 透明的地方透出零件本色）：
- 位置：面上的局部坐标（平面：面的形心为原点、面的 u / v 方向；圆柱：面的中间、沿圆周和沿轴向，单位都是 mm）；
  宽度 Width（高度按图片比例），旋转 Angle（度，只对平面）。
- 存成一个问渠对象（App::FeaturePython，不改实体几何、不影响质量属性），3D 视图里用 Coin 的纹理画在面上
  （离面 0.01 mm，并用多边形偏移防闪烁），跟着零件动；
- 渲染时（render.build）交给 LuxCore：带透明通道的图片纹理（matte 材料，transparency 取图片的 alpha）。
网格：平面 1 × 1 个四边形；圆柱沿圆周按 3° 一格分。
自由曲面（细则-对标SW-28 第 7 项）：沿所选点（AnchorU / AnchorV）的法向投影，取面自己的三角网格、按图片的四条边裁开；
面外面的、背着投影方向的、隔着别的地方才连得上的不画。曲面弯得厉害时图会拉伸，和 SolidWorks 的投影贴图一样。
"""

import math
import os

import FreeCAD

from .i18n import tr
from .fcapi import global_placement, is_geo

V = FreeCAD.Vector
TAG = "WQDecal"
LIFT = 0.01  # mm（3D 显示）
RENDER_LIFT = 0.1  # mm：LuxCore 场景用米，自交容差约 1e-5 m，贴图离面要大于它，否则透明处发黑


def is_planar(face, tol=1e-6):
    """平面，或者其实是平的面：铸件、拉伸出来的面常是“拉伸曲面”（SurfaceOfExtrusion，轮廓是直线时就是平面）。
    平缝机实战卡点 25：WQ-LS 机壳立柱正面 2.3 万 mm² 是这种面，原来只认 Plane，贴不上。"""
    if face.Surface.__class__.__name__ == "Plane":
        return True
    try:
        return face.findPlane(tol) is not None
    except Exception:
        return False


def _support_frame(obj):
    """(面 face（全局坐标）, 全局位置)。"""
    src, subs = obj.Support
    face = src.Shape.getElement(subs[0]).copy()
    pl = FreeCAD.Placement()
    body = None
    for o in src.InList:
        if o.TypeId == "PartDesign::Body":
            body = o
    if src.TypeId == "PartDesign::Body":
        body = src
    if body is not None:
        pl = global_placement(body)
    elif is_geo(src):
        pl = global_placement(src).multiply(src.Placement.inverse())
    face.transformShape(pl.toMatrix())
    return face


def image_size_px(path):
    try:
        from PySide import QtGui

        im = QtGui.QImage(path)
        if not im.isNull():
            return im.width(), im.height()
    except Exception:
        pass
    try:  # 没有界面时读 PNG 头
        with open(path, "rb") as f:
            h = f.read(24)
        if h[:8] == b"\x89PNG\r\n\x1a\n":
            import struct

            return struct.unpack(">II", h[16:24])
    except Exception:
        pass
    return (1, 1)


def _anchor(obj, face):
    """投影的中心：面上的点（按参数范围的比例存，零件改尺寸、挪动都跟着走）。"""
    u0, u1, v0, v1 = face.ParameterRange
    u = u0 + (u1 - u0) * getattr(obj, "AnchorU", 0.5)
    v = v0 + (v1 - v0) * getattr(obj, "AnchorV", 0.5)
    if not face.isPartOfDomain(u, v):                # 修剪掉的地方：挪到面上最近的点
        import Part

        p = face.distToShape(Part.Vertex(face.valueAt(u, v)))[1][0][0]
        u, v = face.Surface.parameter(p)
    return u, v


def anchor_of(face, point):
    """面上的点 → (AnchorU, AnchorV)。"""
    u0, u1, v0, v1 = face.ParameterRange
    u, v = face.Surface.parameter(point)
    if face.Surface.isUPeriodic():
        while u < u0 - 1e-9:
            u += face.Surface.UPeriod()
        while u > u1 + 1e-9:
            u -= face.Surface.UPeriod()
    return tuple(min(1.0, max(0.0, t)) for t in ((u - u0) / (u1 - u0), (v - v0) / (v1 - v0)))


def _clip(poly, axis, lim, sign):
    """凸多边形按 sign·x[axis] ≤ sign·lim 裁一刀。点是 (x, y, 位置, 法向)。"""
    out = []
    for i, q in enumerate(poly):
        p = poly[i - 1]
        a, b = sign * (p[axis] - lim), sign * (q[axis] - lim)
        if (a > 0) != (b > 0):
            t = a / (a - b)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, p[2] + (q[2] - p[2]) * t, p[3] + (q[3] - p[3]) * t))
        if b <= 0:
            out.append(q)
    return out


def _view_deflection(src):
    """3D 视图给这个零件分网格用的弦高（ViewProviderPart：外形尺寸平均值 × Deviation %）。"""
    b = src.Shape.BoundBox
    dev = 0.5
    if FreeCAD.GuiUp and hasattr(src.ViewObject, "Deviation"):
        dev = float(src.ViewObject.Deviation)
    return (b.XLength + b.YLength + b.ZLength) / 300.0 * dev


def _project(obj, face, w, h, lift, deflection):
    uu, vv = _anchor(obj, face)
    c, n = face.valueAt(uu, vv), face.normalAt(uu, vv)
    xa = V(face.derivative1At(uu, vv)[0])
    xa = xa - n * xa.dot(n)
    xa.normalize()
    ya = n.cross(xa)
    a = math.radians(float(obj.Angle))
    xr = xa * math.cos(a) + ya * math.sin(a)
    yr = n.cross(xr)
    o = c + xa * float(obj.OffsetU) + ya * float(obj.OffsetV)
    P, T = face.tessellate(deflection)
    key, first, ids = {}, [], []                    # 接缝两边的点合成一个
    for p in P:
        k = (round(p.x, 5), round(p.y, 5), round(p.z, 5))
        ids.append(key.setdefault(k, len(key)))
        if ids[-1] == len(first):
            first.append(p)
    flat = [((p - o).dot(xr), (p - o).dot(yr)) for p in first]
    keep, nor = [], [V() for _p in first]
    for t in T:
        i, j, k = (ids[q] for q in t)
        if len({i, j, k}) < 3:
            continue
        g = (first[j] - first[i]).cross(first[k] - first[i])
        if g.dot(face.normalAt(*face.Surface.parameter((first[i] + first[j] + first[k]) * (1 / 3)))) < 0:
            g = g * -1
            j, k = k, j
        for q in (i, j, k):
            nor[q] += g
        if g.dot(n) <= 1e-3 * g.Length:              # 背着投影方向、侧立着的
            continue
        xs, ys = [flat[q][0] for q in (i, j, k)], [flat[q][1] for q in (i, j, k)]
        if max(xs) <= -w / 2 or min(xs) >= w / 2 or max(ys) <= -h / 2 or min(ys) >= h / 2:
            continue
        keep.append((i, j, k))
    for q in nor:
        if q.Length > 0:
            q.normalize()
    if not keep:
        return [], [], [], []
    root = list(range(len(first)))                  # 只留和图片中心连着的那一片

    def find(q):
        while root[q] != q:
            root[q] = root[root[q]]
            q = root[q]
        return q

    for i, j, k in keep:
        root[find(i)] = find(j)
        root[find(j)] = find(k)

    def far(t):                                     # 图片中心到三角形（投影）的远近；落在里面按离投影起点的高度分先后
        p = [flat[q] for q in t]
        s = [(p[m][0] - p[m - 1][0]) * -p[m - 1][1] + (p[m][1] - p[m - 1][1]) * p[m - 1][0] for m in range(3)]
        inside = all(x >= -1e-9 for x in s) or all(x <= 1e-9 for x in s)
        g = (first[t[0]] + first[t[1]] + first[t[2]]) * (1 / 3) - o
        return (0, abs(g.dot(n))) if inside else (1, math.hypot(g.dot(xr), g.dot(yr)) + abs(g.dot(n)))

    home = find(min(keep, key=far)[0])
    pts, tris, uvs, nors = [], [], [], []
    for t in keep:
        if find(t[0]) != home:
            continue
        poly = [(flat[q][0], flat[q][1], first[q], nor[q]) for q in t]
        for axis, lim, sign in ((0, w / 2, 1), (0, -w / 2, -1), (1, h / 2, 1), (1, -h / 2, -1)):
            poly = _clip(poly, axis, lim, sign) if poly else poly
        if len(poly) < 3:
            continue
        b = len(pts)
        for x, y, p, m in poly:
            m = V(m)
            m.normalize()
            pts.append(p + m * lift)
            nors.append(m)
            uvs.append((x / w + 0.5, y / h + 0.5))
        tris += [(b, b + i, b + i + 1) for i in range(1, len(poly) - 1)]
    return pts, tris, uvs, nors


def mesh(obj, lift=LIFT, deflection=None):
    """贴图网格（全局坐标，mm）：(点, 三角形, uv, 法向)。uv 的 (0,0) 是图片左下角。"""
    face = _support_frame(obj)
    w = float(obj.Width)
    px = image_size_px(obj.ImageFile)
    h = w * px[1] / float(px[0])
    s = face.Surface
    name = s.__class__.__name__
    u0, u1, v0, v1 = face.ParameterRange
    if name == "Plane" or (name != "Cylinder" and is_planar(face)):
        c = face.CenterOfMass
        uu, vv = s.parameter(c)
        n = face.normalAt(uu, vv)
        xa = V(face.derivative1At(uu, vv)[0])
        xa = xa - n * xa.dot(n)
        xa.normalize()
        ya = n.cross(xa)
        a = math.radians(float(obj.Angle))
        xr = xa * math.cos(a) + ya * math.sin(a)
        yr = n.cross(xr)
        o = c + xa * float(obj.OffsetU) + ya * float(obj.OffsetV) + n * lift
        pts = [o - xr * (w / 2) - yr * (h / 2), o + xr * (w / 2) - yr * (h / 2),
               o + xr * (w / 2) + yr * (h / 2), o - xr * (w / 2) + yr * (h / 2)]
        return pts, [(0, 1, 2), (0, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)], [n] * 4
    if name == "Cylinder":
        r = s.Radius
        um, vm = (u0 + u1) / 2, (v0 + v1) / 2
        rev = face.Orientation == "Reversed"
        sgn = -1.0 if rev else 1.0
        ang_c = um + float(obj.OffsetU) / r
        vc = vm + float(obj.OffsetV)
        span = w / r
        nseg = max(2, int(math.ceil(math.degrees(span) / 3.0)))
        pts, uvs, nors, tris = [], [], [], []
        for i in range(nseg + 1):
            t = i / float(nseg)
            ang = ang_c + sgn * (t - 0.5) * span
            for j, vv in enumerate((vc - h / 2, vc + h / 2)):
                p = s.value(ang, vv)
                nn = face.normalAt(ang, vv)
                pts.append(p + nn * lift)
                nors.append(nn)
                uvs.append((t, float(j)))
        for i in range(nseg):
            a, b, c2, d = 2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1
            tris += [(a, b, c2), (a, c2, d)]
        return pts, tris, uvs, nors
    return _project(obj, face, w, h, lift, deflection or _view_deflection(obj.Support[0]))


class Decal:
    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkSub", "Support", "Decal", tr("贴在哪个面", "Face"))
        obj.addProperty("App::PropertyFile", "ImageFile", "Decal", tr("图片", "Image"))
        obj.addProperty("App::PropertyLength", "Width", "Decal", tr("宽度（高度按图片比例）", "Width"))
        obj.addProperty("App::PropertyDistance", "OffsetU", "Decal", tr("沿面横向移动", "Offset U"))
        obj.addProperty("App::PropertyDistance", "OffsetV", "Decal", tr("沿面纵向移动", "Offset V"))
        obj.addProperty("App::PropertyAngle", "Angle", "Decal", tr("旋转（圆柱面不用）", "Rotation (not for cylinders)"))
        self.anchors(obj)
        obj.addProperty("App::PropertyInteger", "Stamp", "Decal", "")
        obj.addProperty("App::PropertyString", "WQType", "Decal", "")
        obj.WQType = TAG
        for p in ("Stamp", "WQType"):
            obj.setEditorMode(p, 2)

    @staticmethod
    def anchors(obj):
        for p, t in (("AnchorU", tr("自由曲面：投影中心在面上的位置（0–1）", "Free-form face: projection centre along U (0–1)")),
                     ("AnchorV", tr("自由曲面：投影中心在面上的位置（0–1）", "Free-form face: projection centre along V (0–1)"))):
            if p not in obj.PropertiesList:
                obj.addProperty("App::PropertyFloat", p, "Decal", t)
                setattr(obj, p, 0.5)

    def execute(self, obj):
        obj.Stamp = (obj.Stamp + 1) % 1000000  # 让 3D 显示跟着零件重画

    def onDocumentRestored(self, obj):
        obj.Proxy = self
        self.anchors(obj)

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderDecal:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        from pivy import coin

        self.obj = vobj.Object
        self.root = coin.SoSeparator()
        off = coin.SoPolygonOffset()
        off.factor.setValue(-2.0)
        off.units.setValue(-2.0)
        self.tex = coin.SoTexture2()
        self.tex.model = coin.SoTexture2.REPLACE
        self.tex.wrapS = coin.SoTexture2.CLAMP          # 不然图片一边的颜色从对边渗出一条细线
        self.tex.wrapT = coin.SoTexture2.CLAMP
        self.tc = coin.SoTextureCoordinate2()
        self.co = coin.SoCoordinate3()
        self.fs = coin.SoIndexedFaceSet()
        hints = coin.SoShapeHints()
        hints.vertexOrdering = coin.SoShapeHints.UNKNOWN_ORDERING
        for n in (off, hints, self.tex, self.tc, self.co, self.fs):
            self.root.addChild(n)
        vobj.addDisplayMode(self.root, "Decal")
        self._rebuild()

    def _rebuild(self):
        o = getattr(self, "obj", None)
        if o is None or not getattr(o, "Support", None) or not o.ImageFile:
            return
        try:
            pts, tris, uvs, _n = mesh(o)
        except Exception as e:
            FreeCAD.Console.PrintWarning("WenQuest decal: {}\n".format(e))
            return
        self.tex.filename = str(o.ImageFile)
        self.co.point.setValues(0, len(pts), [(p.x, p.y, p.z) for p in pts])
        self.co.point.setNum(len(pts))
        self.tc.point.setValues(0, len(uvs), uvs)
        self.tc.point.setNum(len(uvs))
        idx = []
        for t in tris:
            idx += [t[0], t[1], t[2], -1]
        self.fs.coordIndex.setValues(0, len(idx), idx)
        self.fs.coordIndex.setNum(len(idx))
        self.fs.textureCoordIndex.setValues(0, len(idx), idx)
        self.fs.textureCoordIndex.setNum(len(idx))

    def updateData(self, obj, prop):
        if prop in ("Stamp", "ImageFile", "Width", "OffsetU", "OffsetV", "Angle", "Support", "AnchorU", "AnchorV"):
            self._rebuild()

    def onChanged(self, vobj, prop):
        pass

    def getDisplayModes(self, vobj):
        return ["Decal"]

    def getDefaultDisplayMode(self):
        return "Decal"

    def setDisplayMode(self, mode):
        return mode

    def getIcon(self):
        return ":/icons/Std_ViewScreenShot.svg"

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make(feature, face, image, width=40.0, offset=(0.0, 0.0), angle=0.0, point=None):
    """point：点在面上的位置（全局坐标），自由曲面从这里沿法向投影；不给就用面的中间。"""
    doc = feature.Document
    obj = doc.addObject("App::FeaturePython", "Decal")
    Decal(obj)
    obj.Support = (feature, [face])
    obj.ImageFile = image
    obj.Width = width
    obj.OffsetU, obj.OffsetV = offset
    obj.Angle = angle
    if point is not None:
        obj.AnchorU, obj.AnchorV = anchor_of(_support_frame(obj), point)
    obj.Label = tr("贴图 ", "Decal ") + os.path.basename(image)
    if FreeCAD.GuiUp:
        ViewProviderDecal(obj.ViewObject)
    doc.recompute()
    return obj


def decals_of(doc):
    return [o for o in doc.Objects if getattr(o, "WQType", "") == TAG]


def _visible(o):
    try:
        return bool(o.ViewObject.isVisible()) if FreeCAD.GuiUp else bool(getattr(o, "Visibility", True))
    except Exception:
        return bool(getattr(o, "Visibility", True))


def render_meshes(doc, scale=0.001, deflection=None):
    """渲染用：[(名, 点(m), 三角形, 法向, uv, 材料描述行)]。"""
    out = []
    for i, o in enumerate(decals_of(doc)):
        if not _visible(o) or not o.ImageFile or not os.path.isfile(o.ImageFile):
            continue
        try:
            pts, tris, uvs, nors = mesh(o, RENDER_LIFT, deflection)
        except Exception:
            continue
        if not tris:
            continue
        uvs = [(u, 1.0 - v) for u, v in uvs]  # LuxCore 的图片 v 从上往下
        name = "decal{}".format(i)
        t = "scene.textures.{}_tex".format(name)
        ta = "scene.textures.{}_alpha".format(name)
        m = "scene.materials.{}_mat".format(name)
        f = str(o.ImageFile).replace("\\", "/")
        lines = ["{}.type = imagemap".format(t), '{}.file = "{}"'.format(t, f), "{}.gamma = 2.2".format(t),
                 "{}.mapping.type = uvmapping2d".format(t),
                 "{}.wrap = clamp".format(t), "{}.wrap = clamp".format(ta),      # 不从对边渗色
                 "{}.type = imagemap".format(ta), '{}.file = "{}"'.format(ta, f), "{}.gamma = 1.0".format(ta),
                 "{}.channel = alpha".format(ta), "{}.mapping.type = uvmapping2d".format(ta),
                 "{}.type = matte".format(m), "{}.kd = {}_tex".format(m, name),
                 "{}.transparency = {}_alpha".format(m, name)]
        out.append((name, [(p.x * scale, p.y * scale, p.z * scale) for p in pts], tris,
                    [(n.x, n.y, n.z) for n in nors], uvs, lines))
    return out


ASK = {}  # 测试替换：ASK["file"]() → 路径；ASK["numbers"](...) → [宽, u, v, 角]


def _ask_file():
    from PySide import QtGui

    path, _f = QtGui.QFileDialog.getOpenFileName(None, tr("贴图", "Decal"), "",
                                                 tr("图片", "Images") + " (*.png *.jpg *.jpeg)")
    return path or None


class DecalCommand:
    def GetResources(self):
        return {"MenuText": tr("贴图", "Decal"),
                "ToolTip": tr("选零件的一个面，贴一张图片（标志、铭牌、警示标签）：3D 里看得到，渲染时带上；自由曲面从点选的地方沿法向投影",
                              "Put a picture (logo, label) on a face; shown in 3D and in renders. On a free-form face it is projected along the normal at the picked point")}

    def _pick(self):
        import FreeCADGui as Gui

        for s in Gui.Selection.getSelectionEx():
            for i, n in enumerate(s.SubElementNames):
                if n.startswith("Face"):
                    f = s.Object.Shape.getElement(n)
                    free = f.Surface.__class__.__name__ != "Cylinder" and not is_planar(f)
                    pts = s.PickedPoints
                    return s.Object, n, (pts[i] if free and i < len(pts) else None)
        return None

    def IsActive(self):
        return FreeCAD.GuiUp and self._pick() is not None

    def Activated(self):
        from . import pdfeature

        obj, face, point = self._pick()
        path = ASK.get("file", _ask_file)()
        if not path:
            return
        vals = ASK.get("numbers", pdfeature.ASK["numbers"])(
            tr("贴图", "Decal"), [(tr("宽度", "Width"), 40.0, "mm", 0.01, 1e5),
                                  (tr("横向移动", "Offset U"), 0.0, "mm", -1e5, 1e5),
                                  (tr("纵向移动", "Offset V"), 0.0, "mm", -1e5, 1e5),
                                  (tr("旋转", "Rotation"), 0.0, "°", -360, 360)])
        if vals:
            make(obj, face, path, vals[0], (vals[1], vals[2]), vals[3], point)
