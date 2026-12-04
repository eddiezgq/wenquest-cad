"""拖动时碰撞检测（细则-对标SW-3 第 2 步，对标表 5.7；SolidWorks“移动零部件”里的“碰撞检查”）。

打开“碰撞检测”后，问渠盯着装配里零件的放置（Placement）：拖动零件时 FreeCAD 每走一步改一次放置，
问渠在这一步里把动了的零件和其余零件比一遍（先比包围盒，再求布尔交）：
- 碰上了：两边碰到的面做成红色临时对象标出来；
- “碰上就停”打开时：把这一步动了的零件退回去，并在上一个没碰的位置和这一步之间二分 12 次，停在刚好接触的地方
  （误差 = 这一步的长度 / 4096）。
拖动本身是 FreeCAD 内核（C++）管的；问渠只改属性，不碰内核。
"""

import FreeCAD

from . import interference
from .i18n import tr

PARAM = "User parameter:BaseApp/Preferences/Mod/WenQuest/Collision"
HIT_GROUP = "WQ_CollisionHits"
BISECT = 12
EPS_VOL = 1e-6  # 交出来的体积大于它算碰上（mm³）


def _param():
    return FreeCAD.ParamGet(PARAM)


def stop_at_collision():
    return _param().GetBool("StopAtCollision", True)


def set_stop_at_collision(on):
    _param().SetBool("StopAtCollision", bool(on))


def _interp(p0, p1, t):
    """两个放置之间按 t ∈ [0, 1] 插值（平移线性、转动球面插值）。"""
    base = p0.Base + (p1.Base - p0.Base) * t
    try:
        rot = p0.Rotation.slerp(p1.Rotation, t)
    except Exception:
        rot = p1.Rotation if t > 0.5 else p0.Rotation
    return FreeCAD.Placement(base, rot)


class Watcher:
    """一个装配体的碰撞检测。装在文档观察者上：零件放置一变，就在下一轮事件循环里检查一次。"""

    def __init__(self, asm):
        self.asm = asm
        self.doc = asm.Document
        self.good = {}  # 对象名 → 上一个没碰的放置
        self.pending = set()
        self.busy = False
        self.hits = []  # 最近一次碰上的零件对 [(a 标签, b 标签)]
        self.force = False  # 测试用：不看鼠标，每次放置变化都检查
        self.last_drag = 0.0
        self.items = interference.items_of(asm)
        self._snapshot_all()

    # ------------------------------------------------------------ 状态
    def _movables(self):
        """会被拖动的对象：装配体直接下面的零件实例和子装配。"""
        return [o for o in self.asm.Group if hasattr(o, "Placement") and not interference._is_joint(o)
                and not o.TypeId.startswith("App::Origin")]

    def _snapshot_all(self):
        for o in self._movables():
            self.good[o.Name] = FreeCAD.Placement(o.Placement)

    def _refresh_items(self):
        self.items = interference.items_of(self.asm)

    def _moved_items(self, names):
        return [it for it in self.items if it.sub.split(".")[0] in names]

    # ------------------------------------------------------------ 检查
    def colliding_pairs(self, names):
        """动了的零件（对象名集合）和其余零件：碰上的 [(a, b, 交)]。"""
        moved = self._moved_items(names)
        rest = [it for it in self.items if it not in moved]
        out = []
        for a in moved:
            ba = a.shape.BoundBox
            for b in rest:
                if not ba.intersect(b.shape.BoundBox):
                    continue
                try:
                    c = interference._solid(a.shape).common(interference._solid(b.shape))
                except Exception:
                    continue
                if not c.isNull() and c.Volume > EPS_VOL:
                    out.append((a, b, c))
        return out

    def _set(self, placements):
        self.busy = True
        try:
            for name, pl in placements.items():
                o = self.doc.getObject(name)
                if o is not None:
                    o.Placement = pl
        finally:
            self.busy = False
        self._refresh_items()

    def check(self, names=None):
        """检查这一步。返回碰上的零件对 [(a 标签, b 标签)]。"""
        names = set(names or self.pending)
        self.pending = set()
        try:
            if self.doc.Name not in FreeCAD.listDocuments():
                return []
        except Exception:  # 文档已关
            return []
        if not names:
            return []
        self._refresh_items()
        hits = self.colliding_pairs(names)
        if not hits:
            for n in names:
                o = self.doc.getObject(n)
                if o is not None:
                    self.good[n] = FreeCAD.Placement(o.Placement)
            if self.hits and stop_at_collision() and self._still_touching(names):
                return self.hits  # 停住后鼠标接着往里拖：零件留在接触处，红色不闪掉
            clear_hits(self.doc)
            self.hits = []
            return []
        clear_hits(self.doc)
        if stop_at_collision():
            now = {n: FreeCAD.Placement(self.doc.getObject(n).Placement) for n in names if self.doc.getObject(n)}
            before = {n: self.good.get(n, now[n]) for n in now}
            lo, hi = 0.0, 1.0  # lo 没碰、hi 碰上
            for _ in range(BISECT):
                mid = (lo + hi) / 2
                self._set({n: _interp(before[n], now[n], mid) for n in now})
                if self.colliding_pairs(names):
                    hi = mid
                else:
                    lo = mid
            self._set({n: _interp(before[n], now[n], lo) for n in now})
            for n in now:
                self.good[n] = FreeCAD.Placement(self.doc.getObject(n).Placement)
            # 停在接触处：标出接触的面（这时交的体积为 0，用最近距离找面）
            show_contact(self.doc, self._moved_items(names), [it for it in self.items
                                                              if it not in self._moved_items(names)])
        else:
            show_hits(self.doc, hits)
        self.hits = [(a.label, b.label) for a, b, _c in hits]
        return self.hits

    def _still_touching(self, names):
        """动的零件还贴着别的零件（最近距离 < 0.01 mm）：上一步碰上停住后才问，平时不算。"""
        moved = self._moved_items(names)
        others = [it for it in self.items if it not in moved]
        for a in moved:
            box = FreeCAD.BoundBox(a.shape.BoundBox)
            box.enlarge(0.01)
            for b in others:
                if not box.intersect(b.shape.BoundBox):
                    continue
                try:
                    if a.shape.distToShape(b.shape)[0] < 0.01:
                        return True
                except Exception:
                    continue
        return False

    # ------------------------------------------------------------ 观察者
    def changed(self, obj, prop):
        """只在拖动时检查（鼠标左键按着，或刚松开 0.5 s 内——松开时 FreeCAD 还会再放一次位置）；
        建配合、求解装配时零件挪动不管（SolidWorks 也只在移动零部件时检查）。"""
        import time

        if self.busy or prop != "Placement" or obj.Document is not self.doc:
            return
        now = time.time()
        if self.force or _left_button_down():
            self.last_drag = now
        elif now - self.last_drag > 0.5:
            return
        if obj.Name not in [o.Name for o in self._movables()]:
            return
        first = not self.pending
        self.pending.add(obj.Name)
        if first:
            try:
                from PySide import QtCore

                QtCore.QTimer.singleShot(0, self.check)
            except Exception:
                self.check()


def _left_button_down():
    try:
        from PySide import QtCore, QtGui

        app = QtGui.QGuiApplication if hasattr(QtGui, "QGuiApplication") else QtGui.QApplication
        return bool(app.mouseButtons() & QtCore.Qt.LeftButton)
    except Exception:
        return False


def clear_hits(doc):
    g = doc.getObject(HIT_GROUP)
    if g is None:
        return
    for o in list(g.Group):
        doc.removeObject(o.Name)
    doc.removeObject(g.Name)


def _hit_feature(doc, shape):
    g = doc.getObject(HIT_GROUP)
    if g is None:
        g = doc.addObject("App::DocumentObjectGroup", HIT_GROUP)
        g.Label = tr("碰撞（临时）", "Collisions (temporary)")
    o = doc.addObject("Part::Feature", "WQ_Hit")
    o.Shape = shape
    g.addObject(o)
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.ShapeColor = (1.0, 0.0, 0.0)
        vo.LineColor = (1.0, 0.0, 0.0)
        vo.LineWidth = 3
    return o


def _samples(face, n=5):
    """面内部的采样点（参数域 0.1–0.9，不取边上的点：只碰到边的侧面不算碰到）。"""
    u0, u1, v0, v1 = face.ParameterRange
    pts = []
    for i in range(n):
        for j in range(n):
            u = u0 + (u1 - u0) * (0.1 + 0.8 * i / (n - 1))
            v = v0 + (v1 - v0) * (0.1 + 0.8 * j / (n - 1))
            if face.isInside(face.valueAt(u, v), 1e-7, True):
                pts.append(face.valueAt(u, v))
    return pts


def _faces_near(shape, other, tol, inside=False):
    """shape 上碰到 other 的面：面内部有采样点离 other 不超过 tol（inside=True 时：采样点在 other 实体里）。"""
    import Part

    ob = other.BoundBox
    solid = interference._solid(other)
    out = []
    for f in shape.Faces:
        bb = f.BoundBox
        gap = max(bb.XMin - ob.XMax, ob.XMin - bb.XMax, bb.YMin - ob.YMax, ob.YMin - bb.YMax,
                  bb.ZMin - ob.ZMax, ob.ZMin - bb.ZMax, 0.0)
        if gap > tol:
            continue
        for p in _samples(f):
            try:
                hit = solid.isInside(p, tol, True) if inside else \
                    solid.distToShape(Part.Vertex(p))[0] <= tol
            except Exception:
                hit = False
            if hit:
                out.append(f)
                break
    return out


def show_hits(doc, hits):
    """碰上（有重叠）：两边碰到的面标红。"""
    import Part

    faces = []
    for a, b, _c in hits:
        faces += _faces_near(a.shape, b.shape, 1e-6, True) + _faces_near(b.shape, a.shape, 1e-6, True)
    if faces:
        _hit_feature(doc, Part.makeCompound(faces))


def show_contact(doc, moved, rest, tol=0.05):
    """停在接触处：距离 < tol 的面标红。"""
    import Part

    faces = []
    for a in moved:
        for b in rest:
            try:
                if a.shape.distToShape(b.shape)[0] > tol:
                    continue
            except Exception:
                continue
            faces += _faces_near(a.shape, b.shape, tol) + _faces_near(b.shape, a.shape, tol)
    if faces:
        _hit_feature(doc, Part.makeCompound(faces))


# ---------------------------------------------------------------- 开关
_WATCHERS = {}
_OBSERVER = None


class _Observer:
    def slotChangedObject(self, obj, prop):
        if prop != "Placement":
            return
        try:
            w = _WATCHERS.get(obj.Document.Name)
        except Exception:
            return
        if w is None and enabled():
            w = watch(obj.Document)
        if w is not None:
            w.changed(obj, prop)

    def slotDeletedDocument(self, doc):
        _WATCHERS.pop(doc.Name, None)


def enabled():
    return _param().GetBool("Enabled", False)


def enable(on=True):
    """打开 / 关掉碰撞检测（对所有打开的装配文档）。"""
    global _OBSERVER
    _param().SetBool("Enabled", bool(on))
    if on:
        if _OBSERVER is None:
            _OBSERVER = _Observer()
            FreeCAD.addDocumentObserver(_OBSERVER)
        for doc in FreeCAD.listDocuments().values():
            watch(doc)
    else:
        if _OBSERVER is not None:
            FreeCAD.removeDocumentObserver(_OBSERVER)
            _OBSERVER = None
        for name in list(_WATCHERS):
            doc = FreeCAD.listDocuments().get(name)
            if doc is not None:
                clear_hits(doc)
        _WATCHERS.clear()


def watch(doc):
    """给一个文档装上（文档里有装配体才装）。返回 Watcher 或 None。"""
    asm = interference.assembly_of(doc)
    if asm is None:
        return None
    w = _WATCHERS.get(doc.Name)
    if w is None or w.asm is not asm:
        w = Watcher(asm)
        _WATCHERS[doc.Name] = w
    return w


def watcher(doc):
    return _WATCHERS.get(doc.Name)


class CollisionCommand:
    """命令区开关：碰撞检测。"""

    def GetResources(self):
        return {"MenuText": tr("碰撞检测", "Collision Detection"),
                "ToolTip": tr("拖动零件时检查碰撞：碰到的面标红；“碰上就停”打开时停在刚好接触的地方",
                              "Check collisions while dragging components; stop at contact"),
                "Checkable": enabled()}

    def IsActive(self):
        doc = FreeCAD.ActiveDocument
        return bool(doc and interference.assembly_of(doc))

    def Activated(self, checked=None):
        on = (not enabled()) if checked is None else bool(checked)
        enable(on)
        if on and FreeCAD.ActiveDocument is not None:
            watch(FreeCAD.ActiveDocument)


class StopAtCollisionCommand:
    def GetResources(self):
        return {"MenuText": tr("碰上就停", "Stop at Collision"),
                "ToolTip": tr("碰撞检测时，碰上就停在刚好接触的地方（关掉则只标红）",
                              "Stop the dragged component at contact (otherwise only highlight)"),
                "Checkable": stop_at_collision()}

    def IsActive(self):
        return enabled()

    def Activated(self, checked=None):
        set_stop_at_collision((not stop_at_collision()) if checked is None else bool(checked))
