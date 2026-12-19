"""草图里插入图片描图（细则-对标SW-25，对标表 2.9；SolidWorks 的“草图图片”）。

- 草图编辑时“插入图片”：用 FreeCAD 的图片平面（Image::ImagePlane）铺在草图平面上。图片自己的位置
  （在草图里的平移、旋转）存在动态属性 WQ_Local 里，全局位置用表达式绑成
  “上级容器的位置 × 草图位置 × WQ_Local”，所以草图（或它所在的实体）移动，图片跟着走。
- “图片定比例”：在草图里沿图上一段已知尺寸画一条线（构造线也行），选中这条线，输入实际长度：
  图片以线的起点为不动点按比例缩放，线的终点也跟着移到缩放后的位置，所以线和图仍然对齐，长度就是输入值。
- 透明度、锁定（不能选中）在图片的属性里；只是显示，不改草图、不改实体。
"""

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TAG = "WQSketchImage"


def _containers(sk):
    """草图往上的容器链（实体、零件），外层在前。"""
    out = []
    o = sk.getParentGeoFeatureGroup() if hasattr(sk, "getParentGeoFeatureGroup") else None
    while o is not None:
        out.insert(0, o)
        o = o.getParentGeoFeatureGroup() if hasattr(o, "getParentGeoFeatureGroup") else None
    return out


def _bind(img, sk):
    chain = " * ".join("<<{}>>.Placement".format(o.Name) for o in _containers(sk) + [sk])
    img.setExpression("Placement", chain + " * WQ_Local")


def image_size_px(path):
    try:
        from PySide import QtGui

        im = QtGui.QImage(path)
        if not im.isNull():
            return im.width(), im.height()
    except Exception:
        pass
    return None


def insert(sk, path, width=100.0, center=(0.0, 0.0), angle=0.0):
    """在草图 sk 的平面上放图片 path，宽 width（mm，高按图片比例），中心在草图坐标 center，旋转 angle（度）。"""
    doc = sk.Document
    img = doc.addObject("Image::ImagePlane", "SketchImage")
    img.ImageFile = path
    px = image_size_px(path) or (4, 3)
    img.XSize = width
    img.YSize = width * px[1] / float(px[0])
    img.addProperty("App::PropertyPlacement", "WQ_Local", "WenQuest", "图片在草图里的位置")
    img.addProperty("App::PropertyLinkGlobal", "WQ_Sketch", "WenQuest", "所在草图")
    img.addProperty("App::PropertyString", "WQType", "WenQuest", "问渠对象类型")
    img.WQType = TAG
    img.WQ_Sketch = sk
    img.WQ_Local = FreeCAD.Placement(V(center[0], center[1], 0), FreeCAD.Rotation(V(0, 0, 1), angle))
    img.setEditorMode("WQType", 2)
    img.Label = tr("草图图片 ", "Sketch picture ") + sk.Label
    _bind(img, sk)
    doc.recompute()
    if FreeCAD.GuiUp:
        try:
            img.ViewObject.Transparency = 30
        except Exception:
            pass
    return img


def images_of(sk):
    return [o for o in sk.Document.Objects if getattr(o, "WQType", "") == TAG and o.WQ_Sketch == sk]


def to_sketch(img, p):
    """图片平面上的点（图片自己的局部坐标，原点在图片中心）→ 草图坐标。"""
    return img.WQ_Local.multVec(p)


def calibrate(img, p0, p1, real):
    """图上 p0→p1（草图坐标）实际长 real mm：以 p0 为不动点缩放图片。返回比例 k。"""
    cur = (p1 - p0).Length
    if cur < 1e-9 or real <= 0:
        raise ValueError(tr("线太短或长度不对", "Line too short or bad length"))
    k = real / cur
    loc = FreeCAD.Placement(img.WQ_Local)
    c = loc.Base
    loc.Base = p0 + (c - p0) * k
    img.WQ_Local = loc
    img.XSize = img.XSize.Value * k
    img.YSize = img.YSize.Value * k
    img.Document.recompute()
    return k


def calibrate_with_line(img, sk, geo_index, real):
    """用草图里第 geo_index 条线定比例；线的终点跟着移到缩放后的位置（线长变成 real）。"""
    g = sk.Geometry[geo_index]
    p0, p1 = V(g.StartPoint), V(g.EndPoint)
    k = calibrate(img, p0, p1, real)
    newp1 = p0 + (p1 - p0) * k
    try:
        sk.moveGeometry(geo_index, 2, newp1, False)
    except Exception:
        pass
    sk.Document.recompute()
    return k


def set_locked(img, locked=True):
    if FreeCAD.GuiUp:
        img.ViewObject.Selectable = not locked


def _sketch_in_edit():
    import FreeCADGui as Gui

    d = Gui.ActiveDocument
    vp = d.getInEdit() if d else None
    o = getattr(vp, "Object", None)
    return o if o is not None and o.TypeId.startswith("Sketcher::") else None


ASK = {}  # 测试替换：ASK["file"]() → 路径；ASK["number"](标题, 缺省) → 数


def _ask_file():
    from PySide import QtGui

    path, _f = QtGui.QFileDialog.getOpenFileName(None, tr("插入图片", "Insert Picture"), "",
                                                 tr("图片", "Images") + " (*.png *.jpg *.jpeg *.bmp)")
    return path or None


def _ask_number(title, default):
    from . import pdfeature

    vals = pdfeature.ASK["numbers"](title, [(tr("实际长度", "Real length"), default, "mm", 0.001, 1e6)])
    return vals[0] if vals else None


class InsertCommand:
    def GetResources(self):
        return {"MenuText": tr("草图图片", "Sketch Picture"),
                "ToolTip": tr("在正在编辑的草图平面上插入一张图片，用来描图（之后可选一条线定比例）",
                              "Insert a picture on the plane of the sketch being edited, for tracing")}

    def IsActive(self):
        return FreeCAD.GuiUp and _sketch_in_edit() is not None

    def Activated(self):
        sk = _sketch_in_edit()
        path = ASK.get("file", _ask_file)()
        if sk is not None and path:
            insert(sk, path)


class CalibrateCommand:
    def GetResources(self):
        return {"MenuText": tr("图片定比例", "Scale Picture"),
                "ToolTip": tr("沿图上已知尺寸画一条线并选中，输入实际长度：图片按比例缩放",
                              "Select a sketch line drawn along a known length on the picture, enter the real length")}

    def _pick(self):
        import FreeCADGui as Gui

        sk = _sketch_in_edit()
        if sk is None or not images_of(sk):
            return None
        for s in Gui.Selection.getSelectionEx():
            for n in s.SubElementNames:
                if n.startswith("Edge"):
                    i = int(n[4:]) - 1
                    if 0 <= i < len(sk.Geometry) and sk.Geometry[i].TypeId == "Part::GeomLineSegment":
                        return sk, i
        return None

    def IsActive(self):
        return FreeCAD.GuiUp and self._pick() is not None

    def Activated(self):
        sk, i = self._pick()
        g = sk.Geometry[i]
        real = ASK.get("number", _ask_number)(tr("图片定比例", "Scale Picture"),
                                              round((V(g.EndPoint) - V(g.StartPoint)).Length, 3))
        if real:
            calibrate_with_line(images_of(sk)[-1], sk, i, real)
