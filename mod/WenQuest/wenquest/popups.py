"""关联工具栏、S 键快捷栏、鼠标笔势（细则 1.4、1.5，第三节表 2）。

- 关联工具栏：选中面 / 边 / 草图 / 特征 / 装配里的零件后，鼠标旁弹出半透明小工具栏；鼠标移开就收起。
- S 键快捷栏：3D 视图或工程图里按 S，在鼠标处弹出；零件 / 草图 / 装配 / 工程图四种场合各一套，可自定义（存参数）。
- 鼠标笔势：3D 视图里按住右键往 8 个方向拖，松开执行对应命令；拖动时显示方向盘；只点右键照旧弹右键菜单。
"""

import math

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtGui

try:
    from PySide import QtWidgets
except ImportError:
    QtWidgets = QtGui

from . import PARAM_PATH, terms
from .i18n import tr


def _run(cmd):
    from . import taskpanel

    taskpanel.run(cmd)


# ---------------------------------------------------------------- 表 2：选中什么弹什么
# 一项：命令名，或 (命令名, 中文, 英文) 覆盖显示文字，或 ("下拉", 中文, 英文, 图标命令, [命令…])
CONTEXT = {
    "face": ["PartDesign_NewSketch", "Std_AlignToSelection", "PartDesign_Pad", "PartDesign_Pocket",
             "PartDesign_Thickness", "Std_Measure"],
    "edge": ["PartDesign_Fillet", "PartDesign_Chamfer", "Std_Measure"],
    "sketch": [("Std_Edit", "编辑草图", "Edit Sketch"), "PartDesign_Pad", "PartDesign_Pocket",
               "PartDesign_Revolution", "Std_ToggleVisibility"],
    "feature": [("Std_Edit", "编辑特征", "Edit Feature"), "PartDesign_MoveTip", "WQ_ToggleSuppress",
                "Std_ToggleVisibility"],
    "component": [("下拉", "配合", "Mate", "Assembly_CreateJointFixed",
                   ["Assembly_CreateJointFixed", "Assembly_CreateJointRevolute", "Assembly_CreateJointCylindrical",
                    "Assembly_CreateJointSlider", "Assembly_CreateJointBall", "Assembly_CreateJointDistance",
                    "Assembly_CreateJointParallel", "Assembly_CreateJointPerpendicular",
                    "Assembly_CreateJointAngle"]),
                  "Std_ToggleVisibility", "WQ_OpenPart", "Std_TransformManip"],
}

# ---------------------------------------------------------------- S 键快捷栏缺省
SBAR_DEFAULT = {
    "part": ["PartDesign_NewSketch", "PartDesign_Pad", "PartDesign_Pocket", "PartDesign_Revolution",
             "PartDesign_Fillet", "PartDesign_Chamfer", "PartDesign_Hole", "PartDesign_Thickness",
             "PartDesign_Mirrored", "PartDesign_LinearPattern", "Std_Measure", "Std_AlignToSelection"],
    "sketch": ["Sketcher_CreateLine", "Sketcher_CreateRectangle", "Sketcher_CreateCircle", "Sketcher_CreateArc",
               "Sketcher_CreateSlot", "Sketcher_Dimension", "Sketcher_Trimming", "Sketcher_Offset",
               "Sketcher_Projection", "Sketcher_Symmetry", "Sketcher_LeaveSketch"],
    "assembly": ["Assembly_Insert", "Assembly_CreateJointFixed", "Assembly_CreateJointRevolute",
                 "Assembly_CreateJointSlider", "Assembly_ToggleGrounded", "Assembly_SolveAssembly",
                 "Assembly_CreateView", "Std_Measure"],
    "drawing": ["TechDraw_View", "WQ_Standard3View", "TechDraw_SectionView", "TechDraw_DetailView",
                "TechDraw_Dimension", "TechDraw_Annotation", "TechDraw_Balloon", "TechDraw_SurfaceFinishSymbols"],
}
SBAR_TITLES = {"part": ("零件", "Part"), "sketch": ("草图", "Sketch"), "assembly": ("装配体", "Assembly"),
               "drawing": ("工程图", "Drawing")}

# ---------------------------------------------------------------- 鼠标笔势缺省（方向：0 右，逆时针每 45°）
DIRS = ["right", "up-right", "up", "up-left", "left", "down-left", "down", "down-right"]
GESTURES = {
    "part": {"up": "Std_ViewTop", "down": "Std_ViewBottom", "left": "Std_ViewLeft", "right": "Std_ViewRight",
             "up-left": "Std_ViewFront", "up-right": "Std_ViewIsometric", "down-left": "Std_ViewRear",
             "down-right": "Std_AlignToSelection"},
    "sketch": {"up": "Sketcher_CreateLine", "down": "Sketcher_Dimension", "left": "Sketcher_CreateCircle",
               "right": "Sketcher_CreateRectangle", "up-left": "Sketcher_CreateArc", "up-right": "Sketcher_CreateSlot",
               "down-left": "Sketcher_Trimming", "down-right": "Sketcher_LeaveSketch"},
}
GESTURES["assembly"] = dict(GESTURES["part"])
GESTURE_MIN = 30  # 像素：拖这么远才算笔势


def param():
    return FreeCAD.ParamGet(PARAM_PATH + "/SBar")


def sbar_commands(ctx):
    """这个场合的 S 键栏命令（用户自定义过就用自定义的）。"""
    s = param().GetString(ctx, "")
    cmds = [c for c in s.split(",") if c] if s else list(SBAR_DEFAULT[ctx])
    return cmds


def set_sbar_commands(ctx, cmds):
    param().SetString(ctx, ",".join(cmds))


def reset_sbar(ctx):
    param().RemString(ctx)


# ---------------------------------------------------------------- 场合
def context():
    """'sketch' | 'drawing' | 'assembly' | 'part'。"""
    from . import ribbon

    if ribbon.editing_sketch():
        return "sketch"
    return ribbon.doc_kind()


def selection_kind():
    """当前选中的东西属于表 2 的哪一类；不属于返回 None。"""
    sel = Gui.Selection.getSelectionEx("", 0)
    if not sel:
        return None
    s = sel[0]
    obj = s.Object
    subs = [n for n in s.SubElementNames if n]
    leaf = subs[0].split(".")[-1] if subs else ""
    try:
        target = obj.getSubObject(subs[0], retType=1) if subs else obj
    except Exception:
        target = obj
    in_asm = any(o.TypeId == "Assembly::AssemblyObject" for o in obj.Document.Objects) if obj.Document else False
    if in_asm and (obj.TypeId == "Assembly::AssemblyObject" and subs):
        return "component"
    if leaf.startswith("Face"):
        try:
            face = obj.getSubObject(subs[0])
            if face.Surface.TypeId == "Part::GeomPlane" or "Plane" in face.Surface.__class__.__name__:
                return "face"
        except Exception:
            return "face"
        return None
    if leaf.startswith("Edge"):
        return "edge"
    t = target if target is not None else obj
    tid = getattr(t, "TypeId", "")
    if tid == "Sketcher::SketchObject":
        return "sketch"
    if tid.startswith("PartDesign::") and tid not in ("PartDesign::Body",):
        return "feature"
    if in_asm and tid in ("App::Link", "App::Part", "PartDesign::Body", "Part::Feature"):
        return "component"
    return None


# ---------------------------------------------------------------- 按钮
def _action(item, parent):
    from . import ribbon

    if isinstance(item, tuple) and item[0] == "下拉":
        return ribbon._group_button(item, parent, True)[0]
    if isinstance(item, tuple):
        cmd, zh, en = item
    else:
        cmd, zh, en = item, None, None
    a = ribbon.command_action(cmd, parent)
    if a is None:
        return None
    if zh:
        a.setText(tr(zh, en))
    try:
        a.setEnabled(Gui.Command.get(cmd).isActive())
    except Exception:
        pass
    b = QtWidgets.QToolButton()
    b.setDefaultAction(a)
    b.setAutoRaise(True)
    b.setIconSize(QtCore.QSize(24, 24))
    b.setToolTip(a.text())
    b.setObjectName("wqbtn:" + cmd)
    return b


class Popup(QtWidgets.QFrame):
    """鼠标旁边的小工具栏（关联工具栏、S 键栏共用）。"""

    def __init__(self, name, items, title=None, columns=6, fade=True, parent=None):
        super().__init__(parent or Gui.getMainWindow(), QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
        self.setObjectName(name)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating, True)
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.setStyleSheet("QFrame#%s { background: rgba(250, 252, 255, 235); border: 1px solid #9fb6d3;"
                           " border-radius: 6px; }" % name)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(4, 3, 4, 3)
        v.setSpacing(2)
        if title:
            lab = QtWidgets.QLabel(title)
            lab.setObjectName("title")
            f = lab.font()
            f.setPointSizeF(f.pointSizeF() * 0.9)
            lab.setFont(f)
            v.addWidget(lab)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(1)
        v.addLayout(grid)
        self.buttons = []
        for it in items:
            b = _action(it, self)
            if b is None:
                continue
            n = len(self.buttons)
            grid.addWidget(b, n // columns, n % columns)
            self.buttons.append(b)
            if b.defaultAction() is not None:
                b.defaultAction().triggered.connect(self.close)
        self.extra = QtWidgets.QHBoxLayout()
        v.addLayout(self.extra)
        self._fade = fade
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._check)

    def commands(self):
        out = []
        for b in self.buttons:
            a = b.defaultAction()
            out.append(a.property("wq_command") if a is not None else None)
        return out

    def popup_at(self, pos):
        self.adjustSize()
        scr = QtGui.QGuiApplication.screenAt(pos) or QtGui.QGuiApplication.primaryScreen()
        r = scr.availableGeometry()
        x = min(max(r.left(), pos.x() + 14), r.right() - self.width())
        y = min(max(r.top(), pos.y() - self.height() - 10), r.bottom() - self.height())
        self.move(x, y)
        self.setWindowOpacity(0.92)
        self.show()
        self._timer.start()

    def _check(self):
        """鼠标离开小工具栏太远就收起（SolidWorks 的关联工具栏会淡出）。"""
        if not self._fade:
            return
        p = QtGui.QCursor.pos()
        g = self.frameGeometry().adjusted(-60, -60, 60, 60)
        if not g.contains(p):
            self.close()


# ---------------------------------------------------------------- 关联工具栏
_current = {"context": None, "sbar": None}


def _close(key):
    w = _current.get(key)
    if w is not None:
        try:
            w.close()
        except RuntimeError:
            pass
    _current[key] = None


def show_context_bar(pos=None):
    """按当前选择弹出关联工具栏；返回弹出的窗口（不弹返回 None）。"""
    _close("context")
    kind = selection_kind()
    if kind is None:
        return None
    w = Popup("WQ_ContextBar", CONTEXT[kind], columns=len(CONTEXT[kind]))
    if not w.buttons:
        w.deleteLater()
        return None
    w.kind = kind
    w.popup_at(pos or QtGui.QCursor.pos())
    _current["context"] = w
    return w


class SelectionObserver:
    """选中东西后（不在任务面板里时）弹关联工具栏。"""

    def __init__(self):
        self.enabled = True

    def _later(self):
        QtCore.QTimer.singleShot(0, self._show)

    def _show(self):
        from . import WORKBENCH

        if not self.enabled:
            return
        try:
            if Gui.activeWorkbench().name() != WORKBENCH:
                return
            if Gui.Control.activeDialog():
                return
        except Exception:
            return
        show_context_bar()

    def addSelection(self, doc, obj, sub, pnt):
        self._later()

    def setSelection(self, doc):
        self._later()

    def clearSelection(self, doc):
        _close("context")


_observer = None


def watch_selection(on=True):
    global _observer
    if on and _observer is None:
        _observer = SelectionObserver()
        Gui.Selection.addObserver(_observer)
    elif not on and _observer is not None:
        Gui.Selection.removeObserver(_observer)
        _observer = None
        _close("context")


# ---------------------------------------------------------------- S 键快捷栏
def show_sbar(ctx=None, pos=None):
    _close("sbar")
    _close("context")
    ctx = ctx or context()
    zh, en = SBAR_TITLES[ctx]
    w = Popup("WQ_ShortcutBar", sbar_commands(ctx), title=tr("快捷栏 · ", "Shortcut Bar · ") + tr(zh, en),
              columns=6, fade=False)
    w.ctx = ctx
    b = QtWidgets.QToolButton()
    b.setText(tr("自定义…", "Customize…"))
    b.setObjectName("WQ_SBarCustomize")
    b.setAutoRaise(True)
    b.clicked.connect(lambda: (w.close(), customize(ctx)))
    w.extra.addStretch(1)
    w.extra.addWidget(b)
    w.popup_at(pos or QtGui.QCursor.pos())
    _current["sbar"] = w
    QtWidgets.QApplication.instance().installEventFilter(_SBarCloser(w))
    return w


class _SBarCloser(QtCore.QObject):
    """S 键栏：在别处点鼠标或按 Esc 就关。"""

    def __init__(self, w):
        super().__init__(w)
        self.w = w

    def eventFilter(self, obj, ev):
        t = ev.type()
        try:
            if t == QtCore.QEvent.MouseButtonPress and not self.w.frameGeometry().contains(QtGui.QCursor.pos()):
                self.w.close()
            elif t == QtCore.QEvent.KeyPress and ev.key() == QtCore.Qt.Key_Escape:
                self.w.close()
                return True
        except RuntimeError:
            QtWidgets.QApplication.instance().removeEventFilter(self)
        return False


def customize(ctx):
    dlg = SBarDialog(ctx, Gui.getMainWindow())
    dlg.open()
    return dlg


class SBarDialog(QtWidgets.QDialog):
    """自定义 S 键栏：左边全部命令（命令区里的），右边快捷栏里的；加、去、上移、下移、恢复缺省。"""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        from . import layout

        self.ctx = ctx
        self.setObjectName("WQ_SBarDialog")
        zh, en = SBAR_TITLES[ctx]
        self.setWindowTitle(tr("自定义快捷栏 · ", "Customize Shortcut Bar · ") + tr(zh, en))
        h = QtWidgets.QHBoxLayout(self)
        self.all = QtWidgets.QListWidget()
        self.all.setObjectName("all")
        self.chosen = QtWidgets.QListWidget()
        self.chosen.setObjectName("chosen")
        pool = []
        for c in layout.all_commands() + ["Std_Measure", "Std_AlignToSelection"]:
            if c not in pool and Gui.Command.get(c) is not None:
                pool.append(c)
        for c in pool:
            self._item(self.all, c)
        for c in sbar_commands(ctx):
            if Gui.Command.get(c) is not None:
                self._item(self.chosen, c)
        mid = QtWidgets.QVBoxLayout()
        for name, zh_, en_, fn in [("add", "加入 →", "Add →", self.add), ("remove", "← 去掉", "← Remove", self.remove),
                                   ("up", "上移", "Up", lambda: self.move(-1)), ("down", "下移", "Down", lambda: self.move(1)),
                                   ("reset", "恢复缺省", "Reset", self.reset)]:
            b = QtWidgets.QPushButton(tr(zh_, en_))
            b.setObjectName(name)
            b.clicked.connect(fn)
            mid.addWidget(b)
        mid.addStretch(1)
        h.addWidget(self.all, 2)
        h.addLayout(mid)
        right = QtWidgets.QVBoxLayout()
        right.addWidget(self.chosen, 1)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("确定", "OK"))  # Qt 自带的按钮字没有中文翻译
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        right.addWidget(box)
        h.addLayout(right, 2)
        self.resize(640, 420)

    def _item(self, lst, cmd):
        it = QtWidgets.QListWidgetItem(terms.label(cmd))
        it.setData(QtCore.Qt.UserRole, cmd)
        try:
            it.setIcon(Gui.Command.get(cmd).getAction()[0].icon())
        except Exception:
            pass
        lst.addItem(it)
        return it

    def chosen_commands(self):
        return [self.chosen.item(i).data(QtCore.Qt.UserRole) for i in range(self.chosen.count())]

    def add(self):
        for it in self.all.selectedItems():
            c = it.data(QtCore.Qt.UserRole)
            if c not in self.chosen_commands():
                self._item(self.chosen, c)

    def remove(self):
        for it in self.chosen.selectedItems():
            self.chosen.takeItem(self.chosen.row(it))

    def move(self, d):
        r = self.chosen.currentRow()
        if r < 0 or not (0 <= r + d < self.chosen.count()):
            return
        it = self.chosen.takeItem(r)
        self.chosen.insertItem(r + d, it)
        self.chosen.setCurrentRow(r + d)

    def reset(self):
        self.chosen.clear()
        for c in SBAR_DEFAULT[self.ctx]:
            if Gui.Command.get(c) is not None:
                self._item(self.chosen, c)

    def accept(self):
        cmds = self.chosen_commands()
        if cmds == SBAR_DEFAULT[self.ctx]:
            reset_sbar(self.ctx)
        else:
            set_sbar_commands(self.ctx, cmds)
        super().accept()


# ---------------------------------------------------------------- 鼠标笔势
def direction(dx, dy):
    """屏幕位移 → 8 个方向之一（屏幕 y 向下）。"""
    ang = math.degrees(math.atan2(-dy, dx)) % 360
    return DIRS[int((ang + 22.5) // 45) % 8]


def gesture_command(ctx, d):
    return GESTURES.get(ctx, {}).get(d)


class GestureGuide(QtWidgets.QWidget):
    """拖动右键时显示的方向盘：8 个方向写着命令名，当前方向高亮。"""

    R = 95

    def __init__(self, ctx, center):
        super().__init__(Gui.getMainWindow(), QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
        self.setObjectName("WQ_GestureGuide")
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.ctx = ctx
        self.current = None
        size = 2 * self.R + 160
        self.resize(size, 2 * self.R + 60)
        self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)

    def set_current(self, d):
        if d != self.current:
            self.current = d
            self.update()

    def paintEvent(self, ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        c = QtCore.QPointF(self.width() / 2, self.height() / 2)
        p.setPen(QtGui.QPen(QtGui.QColor("#6d8fb8"), 1.5))
        p.setBrush(QtGui.QColor(255, 255, 255, 120))
        p.drawEllipse(c, 10, 10)
        for i, d in enumerate(DIRS):
            cmd = gesture_command(self.ctx, d)
            if not cmd:
                continue
            ang = math.radians(i * 45)
            pt = QtCore.QPointF(c.x() + self.R * math.cos(ang), c.y() - self.R * 0.55 * math.sin(ang) * 1.6)
            text = terms.label(cmd)
            fm = p.fontMetrics()
            w = fm.horizontalAdvance(text) + 14
            rect = QtCore.QRectF(pt.x() - w / 2, pt.y() - 11, w, 22)
            on = d == self.current
            p.setPen(QtGui.QPen(QtGui.QColor("#1f5fa8" if on else "#9fb6d3"), 1))
            p.setBrush(QtGui.QColor("#1f5fa8") if on else QtGui.QColor(255, 255, 255, 225))
            p.drawRoundedRect(rect, 5, 5)
            p.setPen(QtGui.QColor("white" if on else "#1f3f66"))
            p.drawText(rect, QtCore.Qt.AlignCenter, text)
        p.end()


class ViewHook(QtCore.QObject):
    """装在 3D 视图（和工程图页）上：S 键栏、鼠标笔势。"""

    def __init__(self, view_widget, viewport, kind, parent=None):
        super().__init__(parent)
        self.view = view_widget
        self.viewport = viewport
        self.kind = kind  # "3d" | "drawing"
        self.press = None
        self.press_event = None
        self.replaying = False
        self.guide = None
        self.last_gesture = None

    @staticmethod
    def _global(ev):
        return ev.globalPosition().toPoint() if hasattr(ev, "globalPosition") else ev.globalPos()

    def _replay_press(self, target):
        if self.press_event is None:
            return
        t, local, button, buttons, mods = self.press_event
        self.press_event = None
        gl = QtCore.QPointF(target.mapToGlobal(local.toPoint()))
        ev = QtGui.QMouseEvent(t, local, gl, button, buttons, mods)
        self.replaying = True
        try:
            QtWidgets.QApplication.sendEvent(target, ev)
        finally:
            self.replaying = False

    def _owner_view(self):
        try:
            return Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
        except Exception:
            return None

    def eventFilter(self, obj, ev):
        from . import WORKBENCH

        t = ev.type()
        try:
            if Gui.activeWorkbench().name() != WORKBENCH:
                return False
        except Exception:
            return False
        if t in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress) and ev.key() == QtCore.Qt.Key_S \
                and ev.modifiers() in (QtCore.Qt.NoModifier, QtCore.Qt.KeypadModifier) and not ev.isAutoRepeat():
            if t == QtCore.QEvent.ShortcutOverride:
                ev.accept()  # S 归快捷栏，不给装配“滑动”、草图“对称”这些全局快捷键
                return True
            show_sbar("drawing" if self.kind == "drawing" else None)
            return True
        if self.kind != "3d":
            return False
        if self.replaying:
            return False
        if t == QtCore.QEvent.MouseButtonPress and ev.button() == QtCore.Qt.RightButton:
            # 先扣下右键按下：拖成笔势就不交给 FreeCAD；没拖就在松开前补发，右键菜单照常
            # （草图编辑时右键菜单是草图自己在松开时弹的，只靠关菜单开关挡不住，所以按下也要扣）
            self.press = self._global(ev)
            self.press_event = (ev.type(), QtCore.QPointF(ev.position() if hasattr(ev, "position") else ev.localPos()),
                                ev.button(), ev.buttons(), ev.modifiers())
            return True
        if t == QtCore.QEvent.MouseMove and self.press is not None and (ev.buttons() & QtCore.Qt.RightButton):
            gp = self._global(ev)
            dx, dy = gp.x() - self.press.x(), gp.y() - self.press.y()
            if self.guide is None and math.hypot(dx, dy) >= GESTURE_MIN:
                self.guide = GestureGuide(context(), self.press)
                self.guide.show()
            if self.guide is not None:
                self.guide.set_current(direction(dx, dy) if math.hypot(dx, dy) >= GESTURE_MIN else None)
                return True
            return False
        if t == QtCore.QEvent.MouseButtonRelease and ev.button() == QtCore.Qt.RightButton and self.press is not None:
            guide, self.guide = self.guide, None
            self.press = None
            if guide is None:
                self._replay_press(obj)  # 只点了右键：补发按下，松开照常交给 FreeCAD（弹右键菜单）
                return False
            d = guide.current
            ctx = guide.ctx
            guide.close()
            guide.deleteLater()
            cmd = gesture_command(ctx, d) if d else None
            self.last_gesture = (d, cmd)
            if cmd:
                QtCore.QTimer.singleShot(0, lambda c=cmd: _run(c))
            return True
        return False


def hook_active_view():
    """给当前的 3D 视图 / 工程图页装上 S 键栏、笔势（装过的不再装）。返回装上的 ViewHook。"""
    mw = Gui.getMainWindow()
    mdi = mw.findChild(QtWidgets.QMdiArea)
    sub = mdi.activeSubWindow() if mdi else None
    w = sub.widget() if sub else None
    if w is None or not isinstance(w, QtWidgets.QWidget):
        # PySide 偶尔把刚删掉的对象地址上的旧包装（例如 QTreeWidgetItem）还回来（12-09 服务器日志）：这一轮跳过
        return None
    old = w.findChild(ViewHook)
    if old is not None:
        return old
    cls = w.metaObject().className()
    if cls == "Gui::View3DInventor":
        gv = None
        for child in w.findChildren(QtWidgets.QGraphicsView):
            if child.metaObject().className() == "Gui::View3DInventorViewer":
                gv = child
                break
        if gv is None:
            return None
        h = ViewHook(gv, gv.viewport(), "3d", w)
        gv.installEventFilter(h)
        gv.viewport().installEventFilter(h)
    elif "TechDraw" in cls:
        views = w.findChildren(QtWidgets.QGraphicsView)
        if not views:
            return None
        h = ViewHook(views[0], views[0].viewport(), "drawing", w)
        for v in views:
            v.installEventFilter(h)
    else:
        return None
    return h
