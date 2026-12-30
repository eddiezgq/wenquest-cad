"""在 3D 里拖箭头改尺寸（细则-对标SW-19，对标表 1.6；SolidWorks 的 Instant3D）。

命令区“拖动改尺寸”打开后：选中一个拉伸凸台 / 拉伸切除，它的顶面（终止面）中心出一个箭头；选中一个圆角，
圆角面中间出一个箭头。鼠标按住箭头拖：
- 拉伸：沿法向拖多少，深度就加多少；
- 圆角：沿箭头方向拖多少，半径就加多少；
松开时吸附到 0.5 mm、重算。拖动量按“箭头方向在屏幕上每毫米多少像素”换算，和视角无关。
鼠标用 Qt 事件过滤器接，按在箭头上的那一下整个吞掉，视图不会跟着转、也不会改选择。再点一次命令关掉。
"""

import FreeCAD

from .i18n import tr
from .fcapi import global_placement, is_geo

V = FreeCAD.Vector
SNAP = 0.5
PICK_PX = 14
STATE = {"on": False, "handle": None}


def _normal(f):
    u0, u1, v0, v1 = f.ParameterRange
    return f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)


def handle_for(obj):
    """(箭头起点, 方向, 属性名)；不支持的特征返回 None。"""
    t = obj.TypeId
    if t in ("PartDesign::Pad", "PartDesign::Pocket"):
        prof = obj.Profile[0] if isinstance(obj.Profile, tuple) else obj.Profile
        pl = global_placement(prof) if is_geo(prof) else prof.Placement
        n = pl.Rotation.multVec(V(0, 0, 1))
        if getattr(obj, "Reversed", False):
            n = -n
        if t == "PartDesign::Pocket":
            n = -n
        c = prof.Shape.BoundBox.Center
        depth = float(obj.Length)
        return c + n * depth, n, "Length"
    if t == "PartDesign::Fillet":
        base = obj.Base[0]
        e = base.Shape.getElement(obj.Base[1][0])
        mid = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
        faces = [f for f in obj.Shape.Faces if "Cylinder" in f.Surface.TypeId
                 and abs(f.Surface.Radius - float(obj.Radius)) < 1e-6]
        if not faces:
            return None
        f = min(faces, key=lambda x: x.distToShape(__import__("Part").Vertex(mid))[0])
        s = f.Surface
        axis_pt = s.Center + s.Axis * (mid - s.Center).dot(s.Axis)
        d = axis_pt - mid
        d.normalize()                                    # 从棱边指向圆角圆心：拖向里半径变大
        p = axis_pt - d * float(obj.Radius)
        return p, d, "Radius"
    return None


def snap(x):
    return round(x / SNAP) * SNAP


class Handle:
    """一个箭头：画在场景里，接鼠标事件。"""

    def __init__(self, view, obj):
        from pivy import coin

        self.view, self.obj = view, obj
        self.start = None
        self.root = coin.SoSeparator()
        self.xf = coin.SoTransform()
        mat = coin.SoMaterial()
        mat.diffuseColor = (0.1, 0.4, 1.0)
        self.root.addChild(mat)
        self.root.addChild(self.xf)
        shaft = coin.SoSeparator()
        t1 = coin.SoTranslation()
        t1.translation = (0, 5, 0)
        cyl = coin.SoCylinder()
        cyl.radius, cyl.height = 0.4, 10
        shaft.addChild(t1)
        shaft.addChild(cyl)
        tip = coin.SoSeparator()
        t2 = coin.SoTranslation()
        t2.translation = (0, 11.5, 0)
        cone = coin.SoCone()
        cone.bottomRadius, cone.height = 1.2, 3
        tip.addChild(t2)
        tip.addChild(cone)
        self.root.addChild(shaft)
        self.root.addChild(tip)
        view.getSceneGraph().addChild(self.root)
        self.place()
        # 鼠标用 Qt 事件过滤器接：比三维场景里的选择、导航都先拿到，按在箭头上就整个吞掉
        # （场景里的事件回调排在选择节点后面，按在零件上时选择先处理了，12-09 本机测试圆角箭头拖不动）
        self.widget = _viewport()
        self.filter = _Filter(self)
        if self.widget is not None:
            self.widget.installEventFilter(self.filter)

    def place(self):
        h = handle_for(self.obj)
        if h is None:
            return
        self.p, self.n, self.prop = h
        rot = FreeCAD.Rotation(V(0, 1, 0), self.n)
        self.xf.translation = (self.p.x, self.p.y, self.p.z)
        q = rot.Q
        self.xf.rotation.setValue(q[0], q[1], q[2], q[3])

    def tip_screen(self):
        return self.view.getPointOnViewport(self.p + self.n * 8)

    def _px_per_mm(self):
        a = self.view.getPointOnViewport(self.p)
        b = self.view.getPointOnViewport(self.p + self.n)
        return (b[0] - a[0], b[1] - a[1])

    def press(self, sx, sy):
        """视口坐标（Coin：原点在左下，像素）。按在箭头上返回 True。"""
        hits = [self.view.getPointOnViewport(self.p + self.n * k) for k in (2, 5, 8, 11)]
        if min((h[0] - sx) ** 2 + (h[1] - sy) ** 2 for h in hits) <= PICK_PX ** 2:
            self.start = (sx, sy, float(getattr(self.obj, self.prop)))
            return True
        return False

    def release(self, sx, sy):
        if self.start is None:
            return False
        new = self._value(sx, sy)
        self.start = None
        self.apply(new)
        return True

    def _value(self, sx, sy):
        x0, y0, v0 = self.start
        dx, dy = self._px_per_mm()
        k = dx * dx + dy * dy
        if k < 1e-12:
            return v0
        mm = ((sx - x0) * dx + (sy - y0) * dy) / k
        return max(SNAP, snap(v0 + mm))

    def apply(self, value):
        setattr(self.obj, self.prop, value)
        self.obj.Document.recompute()
        self.place()

    def remove(self):
        try:
            if self.widget is not None and self.filter is not None:
                self.widget.removeEventFilter(self.filter)
        except Exception:
            pass
        # 拆掉 手柄↔过滤器 的互相引用，否则这对对象（含一个 Qt 对象）要等垃圾回收器来收，
        # Windows 上回收 Qt 对象会访问违例。过滤器可能正处在自己的事件处理里，先放进 _RETIRED，
        # 下一次移除时再真正放掉。
        f, self.filter = self.filter, None
        if f is not None:
            f.h = None
            del _RETIRED[:-1]
            _RETIRED.append(f)
        try:
            self.view.getSceneGraph().removeChild(self.root)
        except Exception:
            pass


def _viewport():
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    vs = [w for w in Gui.getMainWindow().findChildren(W.QGraphicsView)
          if w.metaObject().className() == "Gui::View3DInventorViewer" and w.isVisible()]
    if not vs:
        return None
    v = vs[-1]
    return v.viewport() if hasattr(v, "viewport") else v


def _make_filter_class():
    from PySide import QtCore

    class Filter(QtCore.QObject):
        def __init__(self, handle):
            super().__init__()
            self.h = handle

        def _coin(self, w, ev):
            p = ev.position() if hasattr(ev, "position") else ev.pos()
            r = w.devicePixelRatioF() if hasattr(w, "devicePixelRatioF") else 1.0
            return p.x() * r, (w.height() - p.y()) * r

        def eventFilter(self, w, ev):
            if self.h is None:
                return False
            t = ev.type()
            try:
                if t == QtCore.QEvent.MouseButtonPress and ev.button() == QtCore.Qt.LeftButton:
                    return self.h.press(*self._coin(w, ev))
                if t == QtCore.QEvent.MouseMove and self.h.start is not None:
                    return True
                if t == QtCore.QEvent.MouseButtonRelease and ev.button() == QtCore.Qt.LeftButton:
                    return self.h.release(*self._coin(w, ev))
            except Exception:                  # noqa: BLE001 — 不让过滤器的错挡住鼠标
                if self.h is not None:
                    self.h.start = None
            return False

    return Filter


_FILTER_CLS = []
_RETIRED = []  # 已移除、等下一次再放掉的过滤器


def _Filter(handle):
    if not _FILTER_CLS:
        _FILTER_CLS.append(_make_filter_class())
    return _FILTER_CLS[0](handle)


class _SelObserver:
    def addSelection(self, doc, obj, sub, pnt):
        _refresh()

    def removeSelection(self, doc, obj, sub):
        _refresh()

    def setSelection(self, doc):
        _refresh()

    def clearSelection(self, doc):
        _refresh()


_OBS = _SelObserver()


def _target():
    import FreeCADGui as Gui

    for o in Gui.Selection.getSelection():
        if handle_for_safe(o) is not None:
            return o
    return None


def handle_for_safe(o):
    try:
        return handle_for(o)
    except Exception:
        return None


def _refresh():
    import FreeCADGui as Gui

    if not STATE["on"]:
        return
    o = _target()
    h = STATE["handle"]
    if h is not None and (o is None or h.obj is not o):
        h.remove()
        STATE["handle"] = None
    if o is not None and STATE["handle"] is None:
        v = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
        if v is not None and hasattr(v, "getSceneGraph"):
            STATE["handle"] = Handle(v, o)


def set_on(on):
    import FreeCADGui as Gui

    if on and not STATE["on"]:
        Gui.Selection.addObserver(_OBS)
        STATE["on"] = True
        _refresh()
    elif not on and STATE["on"]:
        Gui.Selection.removeObserver(_OBS)
        STATE["on"] = False
        if STATE["handle"] is not None:
            STATE["handle"].remove()
            STATE["handle"] = None
    return STATE["on"]


class Instant3DCommand:
    def GetResources(self):
        return {"MenuText": tr("拖动改尺寸", "Instant3D"),
                "ToolTip": tr("开 / 关：选中拉伸或圆角，在 3D 里按住箭头拖，深度 / 半径跟着变（吸附 0.5 mm）",
                              "Toggle: drag the arrow on a selected extrude or fillet to change its size")}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        return set_on(not STATE["on"])
