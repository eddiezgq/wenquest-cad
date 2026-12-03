"""命令搜索（细则 1.8）：命令区右上角的搜索框，Ctrl+F 也能唤出。

认 SolidWorks 叫法、FreeCAD 原中文名、英文名、命令名、别名；选中回车就执行。
还没加载的工作台的命令不知道名字，所以工作台本身也列进来（“工作台：BIM”），选了就加载。
"""

import FreeCADGui as Gui
from PySide import QtCore, QtGui

try:
    from PySide import QtWidgets
except ImportError:
    QtWidgets = QtGui

from . import terms
from .i18n import tr

ROLE_CMD = QtCore.Qt.UserRole + 1
ROLE_KEYS = QtCore.Qt.UserRole + 2
WB_PREFIX = "workbench:"


def entries():
    """[(显示文字, 命令名或 workbench:名, 搜索用的全部名字)]。"""
    out = []
    for cmd in sorted(Gui.listCommands()):
        if cmd.startswith(("Std_Workbench", "Std_Macro", "Std_Recent")):
            continue
        try:
            info = Gui.Command.get(cmd).getInfo()
        except Exception:
            continue
        if not info.get("menuText"):
            continue
        names = terms.names(cmd)
        lab = terms.label(cmd)
        orig = terms.freecad_text(cmd)
        text = lab if orig == lab else "{}（{}）".format(lab, orig)
        out.append((text, cmd, names))
    for key, wb in sorted(Gui.listWorkbenches().items()):
        title = getattr(wb, "MenuText", key)
        out.append((tr("工作台：", "Workbench: ") + title, WB_PREFIX + key, [title, key]))
    return out


def find(query, items=None, limit=50):
    """按名字找：先完全一样，再开头一样，再包含。返回命令名列表。"""
    q = query.strip().lower()
    if not q:
        return []
    items = items if items is not None else entries()
    exact, start, inside = [], [], []
    for _text, cmd, names in items:
        low = [n.lower() for n in names]
        if q in low:
            exact.append(cmd)
        elif any(n.startswith(q) for n in low):
            start.append(cmd)
        elif any(q in n for n in low):
            inside.append(cmd)
    return (exact + start + inside)[:limit]


def run(cmd):
    """执行搜索结果：命令 → 执行；工作台 → 加载（然后回问渠）。"""
    from . import WORKBENCH

    if cmd.startswith(WB_PREFIX):
        Gui.activateWorkbench(cmd[len(WB_PREFIX):])
        return True
    c = Gui.Command.get(cmd)
    if c is None:
        return False
    if not c.isActive():
        Gui.getMainWindow().statusBar().showMessage(
            tr("“{}”现在用不了：先选好对象或打开文档", "“{}” is not available now: select something or open a document first")
            .format(terms.label(cmd)), 5000)
        return False
    from . import taskpanel

    taskpanel.run(cmd)
    return True


class SearchBox(QtWidgets.QLineEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("WQ_CommandSearch")
        self.setPlaceholderText(tr("搜索命令（Ctrl+F）", "Search commands (Ctrl+F)"))
        self.setClearButtonEnabled(True)
        self.setMinimumWidth(220)
        self.model = QtGui.QStandardItemModel(self)
        self.popup = QtWidgets.QListView()
        self.popup.setObjectName("WQ_CommandSearchPopup")
        self.popup.setWindowFlags(QtCore.Qt.ToolTip)
        self.popup.setModel(self.model)
        self.popup.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.popup.clicked.connect(self._pick)
        self.textEdited.connect(self._update)
        self.returnPressed.connect(self._enter)
        self._items = None

    def _all(self):
        if self._items is None or len(self._items) < 10:
            self._items = entries()
        return self._items

    def refresh(self):
        self._items = None

    def _update(self, text):
        self.model.clear()
        items = {c: (t, c) for t, c, _n in self._all()}
        for cmd in find(text, self._all(), limit=15):
            t, c = items[cmd]
            it = QtGui.QStandardItem(t)
            it.setData(c, ROLE_CMD)
            if not c.startswith(WB_PREFIX):
                try:
                    a = Gui.Command.get(c).getAction()
                    if a:
                        it.setIcon(a[0].icon())
                except Exception:
                    pass
            self.model.appendRow(it)
        if self.model.rowCount():
            w = max(self.width(), 320)
            self.popup.setFixedWidth(w)
            self.popup.setFixedHeight(min(15, self.model.rowCount()) * 24 + 6)
            self.popup.move(self.mapToGlobal(QtCore.QPoint(self.width() - w, self.height())))
            self.popup.setCurrentIndex(self.model.index(0, 0))
            self.popup.show()
        else:
            self.popup.hide()

    def keyPressEvent(self, ev):
        if self.popup.isVisible() and ev.key() in (QtCore.Qt.Key_Down, QtCore.Qt.Key_Up):
            r = self.popup.currentIndex().row() + (1 if ev.key() == QtCore.Qt.Key_Down else -1)
            r = max(0, min(self.model.rowCount() - 1, r))
            self.popup.setCurrentIndex(self.model.index(r, 0))
            return
        if ev.key() == QtCore.Qt.Key_Escape:
            self.popup.hide()
            self.clear()
            return
        super().keyPressEvent(ev)

    def focusOutEvent(self, ev):
        QtCore.QTimer.singleShot(150, self.popup.hide)
        super().focusOutEvent(ev)

    def _enter(self):
        idx = self.popup.currentIndex() if self.popup.isVisible() else None
        if idx is not None and idx.isValid():
            self._pick(idx)

    def _pick(self, idx):
        cmd = idx.data(ROLE_CMD)
        self.popup.hide()
        self.clear()
        self.clearFocus()
        if cmd:
            QtCore.QTimer.singleShot(0, lambda: run(cmd))


class FocusSearch:
    """Ctrl+F：光标跳到命令区的搜索框。"""

    def GetResources(self):
        return {"MenuText": tr("搜索命令", "Search Commands"),
                "ToolTip": tr("在命令区的搜索框里输入命令名", "Type a command name in the CommandManager search box"),
                "Accel": "Ctrl+F"}

    def IsActive(self):
        return True

    def Activated(self):
        from . import WORKBENCH, ribbon

        if Gui.activeWorkbench().name() != WORKBENCH:
            Gui.activateWorkbench(WORKBENCH)
        box = ribbon.ribbon().search
        box.setFocus()
        box.selectAll()
