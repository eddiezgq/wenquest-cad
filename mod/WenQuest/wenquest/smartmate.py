"""智能配合（细则-对标SW-3 第 4 步，对标表 5.5；SolidWorks 的 SmartMates：按住 Alt 拖到另一零件上自动配合）。

两个元素的几何类型查表定配合（认不出的不建，提示手动选）：
- 圆边 + 圆边           → 转动（销入孔：两圆心重合、轴线重合，FreeCAD 的转动配合）
- 圆柱面 + 圆柱面       → 圆柱（同轴）
- 圆柱面 + 圆边         → 圆柱（同轴）
- 平面 + 平面           → 距离 0（两面重合、法向相反）
- 点 + 点               → 球
用法：在三维视图里按住 Alt，左键按在一个零件的面 / 边上，拖到另一个零件的面 / 边上松开；
或者先选好两个元素，再点“智能配合”。
"""

import FreeCAD

from . import mates
from .i18n import tr

KIND_NAMES = {"Revolute": ("转动", "Revolute"), "Cylindrical": ("同轴", "Concentric"),
              "Distance": ("重合", "Coincident"), "Ball": ("球", "Ball")}


def element_kind(asm, ref):
    """元素的几何类型：'plane'、'cylinder'、'circle'、'point'、'line' 或 None。"""
    path = mates.ref_path(asm, ref)
    import Part

    try:
        el = Part.getShape(asm, path, needSubElement=True, transform=True)
    except Exception:
        return None
    if el.isNull():
        return None
    if el.ShapeType == "Vertex":
        return "point"
    if el.ShapeType == "Edge":
        c = el.Curve
        if "Circle" in c.TypeId:
            return "circle"
        if "Line" in c.TypeId:
            return "line"
        return None
    if el.ShapeType == "Face":
        t = el.Surface.TypeId
        if "Plane" in t:
            return "plane"
        if "Cylinder" in t:
            return "cylinder"
    return None


RULES = {
    ("circle", "circle"): "Revolute",
    ("cylinder", "cylinder"): "Cylindrical",
    ("circle", "cylinder"): "Cylindrical",
    ("cylinder", "circle"): "Cylindrical",
    ("plane", "plane"): "Distance",
    ("point", "point"): "Ball",
}


def infer(asm, ref1, ref2):
    """两个元素 → 配合类型（FreeCAD 的 JointType 名），认不出返回 None。"""
    return RULES.get((element_kind(asm, ref1), element_kind(asm, ref2)))


def _normals_opposite(asm, ref1, ref2):
    a = mates.plane_of(mates.face_world(asm, mates.ref_path(asm, ref1)))
    b = mates.plane_of(mates.face_world(asm, mates.ref_path(asm, ref2)))
    return a is not None and b is not None and a[1].dot(b[1]) < 0


def smart_mate(asm, ref1, ref2):
    """建智能配合，返回 (配合, 类型名)；认不出返回 (None, None)。ref2 那个零件动（拖过去的是第一个）。"""
    kind = infer(asm, ref1, ref2)
    if kind is None:
        return None, None
    if mates._moving(ref1) is mates._moving(ref2):
        return None, None
    # FreeCAD 配合让第二个引用的零件去贴第一个：拖过去的零件（第一个）放在后面
    j = mates.new_joint(asm, kind, ref2, ref1, tr("智能配合 · {}", "SmartMate · {}").format(tr(*KIND_NAMES[kind])))
    if kind == "Distance":
        j.Distance = 0.0
        asm.solve()
        if not _normals_opposite(asm, ref1, ref2):  # 两面要“贴上”而不是同向叠在一起
            j.Proxy.flipOnePart(j)
            asm.solve()
    return j, kind


# ---------------------------------------------------------------- Alt 拖动
def _make_filter():
    from PySide import QtCore

    class _Filter(QtCore.QObject):
        """视口的鼠标事件过滤：Alt + 左键按下记第一个元素，松开取第二个；按住 Alt 时把事件吃掉，不让视图转动或框选。"""

        def __init__(self, owner):
            super().__init__()
            self.owner = owner

        def eventFilter(self, obj, ev):
            t = ev.type()
            if t not in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonRelease, QtCore.QEvent.MouseMove):
                return False
            alt = bool(ev.modifiers() & QtCore.Qt.AltModifier)
            if t == QtCore.QEvent.MouseButtonPress and ev.button() == QtCore.Qt.LeftButton and alt:
                return self.owner.press(obj, ev)
            if t == QtCore.QEvent.MouseMove and self.owner.first is not None:
                return True
            if t == QtCore.QEvent.MouseButtonRelease and ev.button() == QtCore.Qt.LeftButton \
                    and self.owner.first is not None:
                return self.owner.release(obj, ev)
            return False

    return _Filter


class AltDrag:
    """三维视图里按住 Alt 拖：按下时记第一个元素，松开时取第二个元素，建智能配合。"""

    def __init__(self, view, viewport):
        self.view = view
        self.vp = viewport
        self.first = None
        self.filter = None
        self.last = None  # 测试用：最近一次 (配合, 类型)

    def install(self):
        self.filter = _make_filter()(self)
        self.vp.installEventFilter(self.filter)

    def remove(self):
        if self.filter is not None:
            try:
                self.vp.removeEventFilter(self.filter)
            except Exception:
                pass
            self.filter = None

    def _pick(self, widget, ev):
        """Qt 坐标（左上原点）→ 三维视图的拾取坐标（左下原点）；高分屏再按设备像素试一次。"""
        p = ev.position() if hasattr(ev, "position") else ev.pos()
        x, y = p.x(), widget.height() - p.y()
        info = self.view.getObjectInfo((int(x), int(y)))
        if not info:
            r = widget.devicePixelRatio() if hasattr(widget, "devicePixelRatio") else 1.0
            if r != 1.0:
                info = self.view.getObjectInfo((int(x * r), int(y * r)))
        if not info:
            return None
        doc = FreeCAD.ActiveDocument
        asm = mates.assembly_of(doc) if doc else None
        if asm is None:
            return None
        root = info.get("ParentObject") or doc.getObject(info["Object"])
        sub = info.get("SubName") or info.get("Component")
        if root is None or not sub:
            return None
        ref = mates.ref_of(asm, root, sub)
        return (asm, ref) if ref else None

    def press(self, widget, ev):
        self.first = self._pick(widget, ev)
        return self.first is not None  # 按在零件上才接管，按在空白处照常

    def release(self, widget, ev):
        first, self.first = self.first, None
        got = self._pick(widget, ev)
        if not got:
            return True
        asm, ref1 = first
        doc = asm.Document
        doc.openTransaction(tr("智能配合", "SmartMate"))
        j, kind = smart_mate(asm, ref1, got[1])
        if j is None:
            doc.abortTransaction()
            mates._message(tr("认不出这两个元素该怎么配合，请手动选配合类型",
                              "Cannot infer a mate for these two elements; choose the mate type manually"))
        else:
            doc.commitTransaction()
        self.last = (j, kind)
        return True


_ALT = {}


def install_alt_drag(view=None):
    """给当前三维视图装上 Alt 拖动智能配合（每个视口装一次）。"""
    import FreeCADGui as Gui

    view = view or (Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None)
    if view is None or not hasattr(view, "getObjectInfo"):
        return None
    vp = None
    try:
        from PySide import QtWidgets
    except ImportError:
        from PySide import QtGui as QtWidgets
    try:
        gl = view.graphicsView() if hasattr(view, "graphicsView") else None
        vp = gl.viewport() if gl is not None and hasattr(gl, "viewport") else gl
    except Exception:
        vp = None
    if vp is None:
        mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
        sub = mdi.activeSubWindow() if mdi else None
        root = sub.widget() if sub else Gui.getMainWindow()
        cands = [w for w in root.findChildren(QtWidgets.QGraphicsView)
                 if w.metaObject().className() == "Gui::View3DInventorViewer"]
        if not cands:
            return None
        vp = cands[-1].viewport() if hasattr(cands[-1], "viewport") else cands[-1]
    key = id(vp)
    if key not in _ALT:
        h = AltDrag(view, vp)
        h.install()
        _ALT[key] = h
    return _ALT[key]


class SmartMateCommand:
    def GetResources(self):
        return {"MenuText": tr("智能配合", "SmartMates"),
                "ToolTip": tr("先选两个零件上的面 / 边 / 点，再点此命令，自动认配合类型（也可在三维视图里按住 Alt "
                              "把一个零件的面或边拖到另一个零件上）",
                              "Select two elements and run, or Alt-drag one element onto another, to mate automatically")}

    def IsActive(self):
        doc = FreeCAD.ActiveDocument
        return bool(doc and mates.assembly_of(doc))

    def Activated(self):
        install_alt_drag()
        asm, refs = mates._selected_refs()
        if asm is None or len(refs) != 2:
            mates._message(tr("先选两个零件上的面、边或点（或者在三维视图里按住 Alt 拖）",
                              "Select two elements first (or Alt-drag in the 3D view)"))
            return
        doc = asm.Document
        doc.openTransaction(tr("智能配合", "SmartMate"))
        j, _kind = smart_mate(asm, refs[0], refs[1])
        if j is None:
            doc.abortTransaction()
            mates._message(tr("认不出这两个元素该怎么配合，请手动选配合类型",
                              "Cannot infer a mate for these two elements; choose the mate type manually"))
        else:
            doc.commitTransaction()
