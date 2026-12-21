"""贴图（细则-对标SW-25，对标表 1.12；SolidWorks 的“贴图 Decal”）。

选零件的一个平面或圆柱面，贴一张图片（PNG / JPG；PNG 透明的地方透出零件本色）：
- 位置：面上的局部坐标（平面：面的形心为原点、面的 u / v 方向；圆柱：面的中间、沿圆周和沿轴向，单位都是 mm）；
  宽度 Width（高度按图片比例），旋转 Angle（度，只对平面）。
- 存成一个问渠对象（App::FeaturePython，不改实体几何、不影响质量属性），3D 视图里用 Coin 的纹理画在面上
  （离面 0.01 mm，并用多边形偏移防闪烁），跟着零件动；
- 渲染时（render.build）交给 LuxCore：带透明通道的图片纹理（matte 材料，transparency 取图片的 alpha）。
网格：平面 1 × 1 个四边形；圆柱沿圆周按 3° 一格分。
"""

import math
import os

import FreeCAD

from .i18n import tr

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
        pl = body.getGlobalPlacement()
    elif hasattr(src, "getGlobalPlacement"):
        pl = src.getGlobalPlacement().multiply(src.Placement.inverse())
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


def mesh(obj, lift=LIFT):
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
    raise ValueError(tr("贴图只支持平面和圆柱面", "Decals support planar and cylindrical faces only"))


class Decal:
    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkSub", "Support", "Decal", tr("贴在哪个面", "Face"))
        obj.addProperty("App::PropertyFile", "ImageFile", "Decal", tr("图片", "Image"))
        obj.addProperty("App::PropertyLength", "Width", "Decal", tr("宽度（高度按图片比例）", "Width"))
        obj.addProperty("App::PropertyDistance", "OffsetU", "Decal", tr("沿面横向移动", "Offset U"))
        obj.addProperty("App::PropertyDistance", "OffsetV", "Decal", tr("沿面纵向移动", "Offset V"))
        obj.addProperty("App::PropertyAngle", "Angle", "Decal", tr("旋转（平面）", "Rotation (planar)"))
        obj.addProperty("App::PropertyInteger", "Stamp", "Decal", "")
        obj.addProperty("App::PropertyString", "WQType", "Decal", "")
        obj.WQType = TAG
        for p in ("Stamp", "WQType"):
            obj.setEditorMode(p, 2)

    def execute(self, obj):
        obj.Stamp = (obj.Stamp + 1) % 1000000  # 让 3D 显示跟着零件重画

    def onDocumentRestored(self, obj):
        obj.Proxy = self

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
        if prop in ("Stamp", "ImageFile", "Width", "OffsetU", "OffsetV", "Angle", "Support"):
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


def make(feature, face, image, width=40.0, offset=(0.0, 0.0), angle=0.0):
    doc = feature.Document
    obj = doc.addObject("App::FeaturePython", "Decal")
    Decal(obj)
    obj.Support = (feature, [face])
    obj.ImageFile = image
    obj.Width = width
    obj.OffsetU, obj.OffsetV = offset
    obj.Angle = angle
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


def render_meshes(doc, scale=0.001):
    """渲染用：[(名, 点(m), 三角形, 法向, uv, 材料描述行)]。"""
    out = []
    for i, o in enumerate(decals_of(doc)):
        if not _visible(o) or not o.ImageFile or not os.path.isfile(o.ImageFile):
            continue
        try:
            pts, tris, uvs, nors = mesh(o, RENDER_LIFT)
        except Exception:
            continue
        uvs = [(u, 1.0 - v) for u, v in uvs]  # LuxCore 的图片 v 从上往下
        name = "decal{}".format(i)
        t = "scene.textures.{}_tex".format(name)
        ta = "scene.textures.{}_alpha".format(name)
        m = "scene.materials.{}_mat".format(name)
        f = str(o.ImageFile).replace("\\", "/")
        lines = ["{}.type = imagemap".format(t), '{}.file = "{}"'.format(t, f), "{}.gamma = 2.2".format(t),
                 "{}.mapping.type = uvmapping2d".format(t),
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
                "ToolTip": tr("选零件的平面或圆柱面，贴一张图片（标志、铭牌、警示标签）：3D 里看得到，渲染时带上",
                              "Put a picture (logo, label) on a planar or cylindrical face; shown in 3D and in renders")}

    def _pick(self):
        import FreeCADGui as Gui

        for s in Gui.Selection.getSelectionEx():
            for n in s.SubElementNames:
                if n.startswith("Face"):
                    f = s.Object.Shape.getElement(n)
                    if f.Surface.__class__.__name__ == "Cylinder" or is_planar(f):
                        return s.Object, n
        return None

    def IsActive(self):
        return FreeCAD.GuiUp and self._pick() is not None

    def Activated(self):
        from . import pdfeature

        obj, face = self._pick()
        path = ASK.get("file", _ask_file)()
        if not path:
            return
        vals = ASK.get("numbers", pdfeature.ASK["numbers"])(
            tr("贴图", "Decal"), [(tr("宽度", "Width"), 40.0, "mm", 0.01, 1e5),
                                  (tr("横向移动", "Offset U"), 0.0, "mm", -1e5, 1e5),
                                  (tr("纵向移动", "Offset V"), 0.0, "mm", -1e5, 1e5),
                                  (tr("旋转", "Rotation"), 0.0, "°", -360, 360)])
        if vals:
            make(obj, face, path, vals[0], (vals[1], vals[2]), vals[3])
