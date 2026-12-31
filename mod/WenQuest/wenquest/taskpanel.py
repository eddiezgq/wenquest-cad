"""任务面板统一样式（细则 1.3，SolidWorks 的属性管理器）：

每个命令的参数面板，顶上一条：左边命令名（SolidWorks 叫法），右边绿 ✓（确定）、红 ✗（取消）。
FreeCAD 1.1 的任务面板按钮本来就在顶上（TaskDialog::North），Enter = 确定、Esc = 取消也是它自带的；
这里只统一标题、图标和样式，不改各命令自己的面板内容。
"""

import time

import FreeCADGui as Gui
from PySide import QtCore, QtGui

try:
    from PySide import QtWidgets
except ImportError:
    QtWidgets = QtGui

from . import terms
from .i18n import tr

OK_COLOR = "#2e8b3a"
CANCEL_COLOR = "#c62828"
BAND = "#e8f0fa"
MARK = "wq_decorated"

# 正在编辑的对象类型 → 命令（面板标题用这个命令的 SolidWorks 叫法）
TYPE_TO_CMD = {
    "PartDesign::Pad": "PartDesign_Pad",
    "PartDesign::Pocket": "PartDesign_Pocket",
    "PartDesign::Revolution": "PartDesign_Revolution",
    "PartDesign::Groove": "PartDesign_Groove",
    "PartDesign::AdditivePipe": "PartDesign_AdditivePipe",
    "PartDesign::SubtractivePipe": "PartDesign_SubtractivePipe",
    "PartDesign::AdditiveLoft": "PartDesign_AdditiveLoft",
    "PartDesign::SubtractiveLoft": "PartDesign_SubtractiveLoft",
    "PartDesign::AdditiveHelix": "PartDesign_AdditiveHelix",
    "PartDesign::SubtractiveHelix": "PartDesign_SubtractiveHelix",
    "PartDesign::Fillet": "PartDesign_Fillet",
    "PartDesign::Chamfer": "PartDesign_Chamfer",
    "PartDesign::Draft": "PartDesign_Draft",
    "PartDesign::Thickness": "PartDesign_Thickness",
    "PartDesign::LinearPattern": "PartDesign_LinearPattern",
    "PartDesign::PolarPattern": "PartDesign_PolarPattern",
    "PartDesign::Mirrored": "PartDesign_Mirrored",
    "PartDesign::MultiTransform": "PartDesign_MultiTransform",
    "PartDesign::Hole": "PartDesign_Hole",
    "PartDesign::Plane": "PartDesign_Plane",
    "PartDesign::Line": "PartDesign_Line",
    "PartDesign::Point": "PartDesign_Point",
    "PartDesign::CoordinateSystem": "PartDesign_CoordinateSystem",
    "PartDesign::Boolean": "PartDesign_Boolean",
}


def _mark_icon(kind, size=20):
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor(OK_COLOR if kind == "ok" else CANCEL_COLOR))
    pen.setWidthF(size * 0.16)
    pen.setCapStyle(QtCore.Qt.RoundCap)
    pen.setJoinStyle(QtCore.Qt.RoundJoin)
    p.setPen(pen)
    s = float(size)
    if kind == "ok":
        p.drawPolyline([QtCore.QPointF(s * 0.18, s * 0.55), QtCore.QPointF(s * 0.42, s * 0.78), QtCore.QPointF(s * 0.84, s * 0.24)])
    else:
        p.drawLine(QtCore.QPointF(s * 0.24, s * 0.24), QtCore.QPointF(s * 0.76, s * 0.76))
        p.drawLine(QtCore.QPointF(s * 0.76, s * 0.24), QtCore.QPointF(s * 0.24, s * 0.76))
    p.end()
    return QtGui.QIcon(pm)


_LAST = {"cmd": None, "t": 0.0}
LAST_FRESH_S = 3.0  # 命令区点了命令后几秒内弹出的面板算这个命令的


def run(cmd):
    """命令区、搜索框、快捷栏、笔势都走这里：记下是哪个命令，面板标题用它的 SolidWorks 叫法
    （例如“草图”先弹选基准面的面板，这时还没有正在编辑的对象）。"""
    _LAST["cmd"], _LAST["t"] = cmd, time.monotonic()
    from .ribbon import _switch_state

    state = _switch_state(cmd)
    if state is not None:  # 开关命令（搜索框里点“碰撞检测”）：切换，不是总传 0（= 关）
        Gui.runCommand(cmd, 0 if state else 1)
        return
    Gui.runCommand(cmd)
    if cmd == "PartDesign_Hole":
        _watch_hole()


def last_command():
    if _LAST["cmd"] and time.monotonic() - _LAST["t"] <= LAST_FRESH_S:
        return _LAST["cmd"]
    return None


def editing_command():
    """正在编辑的对象对应的命令名；不知道返回 None。"""
    try:
        vp = Gui.ActiveDocument.getInEdit() if Gui.ActiveDocument else None
        return TYPE_TO_CMD.get(vp.Object.TypeId) if vp else None
    except Exception:
        return None


def title_text(fallback=True):
    """面板标题：正在编辑的特征 → 它的 SolidWorks 叫法；否则刚从命令区点的命令；都不知道用“参数”。
    fallback=False 时不知道就返回 None（已经加过的标题不要被冲掉）。"""
    cmd = editing_command()
    if cmd:
        return terms.label(cmd)
    try:
        vp = Gui.ActiveDocument.getInEdit() if Gui.ActiveDocument else None
        if vp is not None:
            return vp.Object.Label
    except Exception:
        pass
    cmd = last_command()
    if cmd:
        return terms.label(cmd)
    return tr("参数", "Parameters") if fallback else None


def controls():
    """主窗口里所有任务面板的按钮条（FreeCAD 的 TaskEditControl）。

    只找按钮盒再看它的上一级。不要 findChildren(QWidget)：那会给主窗口里每个控件都建一个 Python 对象，面板关掉后这些对象
    还占着地址，新面板的控件正好落在同一地址时 PySide 认错类型（“QWidget 没有 addItems”），配合面板打不开，偶尔直接崩
    （2026-12-24，细则-对标SW-29 卡点 74：连跑 24 遍坏 3 遍）。"""
    out = []
    for box in Gui.getMainWindow().findChildren(QtWidgets.QDialogButtonBox):
        try:
            w = box.parentWidget()
            if w is not None and w.metaObject().className() == "Gui::TaskView::TaskEditControl":
                out.append(w)
        except RuntimeError:
            pass
    return out


DOCK_LAYOUT = 2  # 1：只搬任务面板；2：模型树在浮层里也搬出来（12-03 Eddie 本机：模型树浮在 3D 视图上）


def in_overlay(dock):
    """停靠窗口是不是在 FreeCAD 1.1 的浮层（OverlayTabWidget）里。"""
    w = dock.parentWidget() if dock is not None else None
    while w is not None:
        if "Overlay" in w.metaObject().className():
            return True
        w = w.parentWidget()
    return False


def dock_left(raise_tasks=True):
    """任务面板放到左边、和模型树叠在一起（SolidWorks 的属性管理器在设计树的位置）。

    只在第一次做（参数 DockLayout）；以后用户自己挪到哪儿就在哪儿，FreeCAD 会记住。
    老用户的模型树常在左边浮层里（浮在 3D 视图上），任务面板就单独占一列、空着：先把浮层取消。
    """
    import FreeCAD

    from . import PARAM_PATH

    p = FreeCAD.ParamGet(PARAM_PATH)
    mw = Gui.getMainWindow()
    tasks = mw.findChild(QtWidgets.QDockWidget, "Tasks")
    if tasks is None:
        return False
    left = QtCore.Qt.LeftDockWidgetArea
    if p.GetInt("DockLayout", 0) < DOCK_LAYOUT:
        model = mw.findChild(QtWidgets.QDockWidget, "Model")
        if in_overlay(model) or in_overlay(tasks):
            # 有浮层时这个命令 = 全部取消浮层（OverlayManager::ToggleAll → DisableAll），停靠窗口回到普通停靠区
            Gui.runCommand("Std_DockOverlayAll")
        tasks.setFloating(False)
        mw.addDockWidget(left, tasks)
        if model is not None:
            if mw.dockWidgetArea(model) != left or model.isFloating():
                model.setFloating(False)
                mw.addDockWidget(left, model)
            model.show()
            mw.tabifyDockWidget(model, tasks)
            if not raise_tasks:
                model.raise_()
        p.SetInt("DockLayout", DOCK_LAYOUT)
    if raise_tasks and mw.dockWidgetArea(tasks) == left:
        tasks.show()
        tasks.raise_()
    return mw.dockWidgetArea(tasks) == left


_hole_plain = set()


def _watch_hole():
    """刚点“孔”新建的：选了螺纹就马上换缺省公差带，不等 0.3 秒一次的查看（选得快时赶不上，12-27 服务器抓到）。"""
    vp = Gui.ActiveDocument.getInEdit() if Gui.ActiveDocument else None
    o = getattr(vp, "Object", None)
    if o is None or o.TypeId != "PartDesign::Hole" or o.Threaded:
        return
    _hole_plain.add(o.Name)
    for name in ("ThreadType", "HoleType", "ThreadSize"):
        for w in Gui.getMainWindow().findChildren(QtWidgets.QComboBox, name):
            if w.isVisible():
                w.currentIndexChanged.connect(lambda *_a: QtCore.QTimer.singleShot(0, hole_class))


def hole_class():
    """新攻丝的孔，螺纹公差带缺省给 6H（中等精度，GB/T 197 推荐的内螺纹公差带）。FreeCAD 缺省是单子里的第一个 4G，
    不改就会标到图上去。只在这次面板里刚选了螺纹的孔上改；打开时已经有螺纹的不动。"""
    e = getattr(Gui, "ActiveDocument", None)
    vp = e.getInEdit() if e else None
    o = getattr(vp, "Object", None)
    if o is None or o.TypeId != "PartDesign::Hole":
        _hole_plain.clear()
        return
    if not o.Threaded and str(o.ThreadType) == "None":
        _hole_plain.add(o.Name)
        return
    if o.Name not in _hole_plain or not o.Threaded:
        return
    # 不能要求“看得见”：26.3 里先选规格、后选“底孔 / 攻丝”，螺纹那组选项还没展开，框是藏着的，但照样按它写（12-31）
    box = next((w for w in Gui.getMainWindow().findChildren(QtWidgets.QComboBox, "ThreadClass") if w.isEnabled() and w.findText("6H") >= 0), None)
    if box is None:
        return
    _hole_plain.discard(o.Name)
    i = box.findText("6H")
    if i >= 0 and box.currentIndex() != i:
        box.setCurrentIndex(i)
        box.activated.emit(i)


def decorate():
    """给当前的任务面板加标题、✓ ✗。已经加过的不重复加。返回加了几个。"""
    try:
        dock_left()
    except Exception:
        pass
    n = 0
    for ctl in controls():
        if not ctl.isVisible():
            continue
        box = ctl.findChild(QtWidgets.QDialogButtonBox)
        if box is None:
            continue
        title = ctl.findChild(QtWidgets.QLabel, "WQ_TaskTitle")
        if ctl.property(MARK) and title is not None:
            text = title_text(fallback=False)
            if text:
                title.setText(text)
            continue
        lay = ctl.layout()
        title = QtWidgets.QLabel(title_text(), ctl)
        title.setObjectName("WQ_TaskTitle")
        f = title.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.15)
        title.setFont(f)
        lay.insertWidget(0, title, 1)
        box.setCenterButtons(False)
        for b in box.buttons():
            role = box.buttonRole(b)
            if role == QtWidgets.QDialogButtonBox.AcceptRole:
                b.setText(tr("确定", "OK"))
                b.setIcon(_mark_icon("ok"))
                b.setToolTip(tr("确定（Enter）", "OK (Enter)"))
                b.setObjectName("WQ_TaskOK")
            elif role == QtWidgets.QDialogButtonBox.RejectRole:
                b.setText(tr("取消", "Cancel"))
                b.setIcon(_mark_icon("cancel"))
                b.setToolTip(tr("取消（Esc）", "Cancel (Esc)"))
                b.setObjectName("WQ_TaskCancel")
            b.setIconSize(QtCore.QSize(20, 20))
        ctl.setStyleSheet(
            "Gui--TaskView--TaskEditControl {{ background: {0}; border-bottom: 1px solid #b9cbe3; }}"
            " QLabel#WQ_TaskTitle {{ color: #1f3f66; padding: 2px 6px; }}".format(BAND))
        ctl.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        ctl.setProperty(MARK, True)
        n += 1
    return n
