"""平缝机全流程“真点界面”（细则-对标SW-29）用的手：点命令区按钮、在三维视图里点鼠标、往输入框里打字、点确定，边做边数步数。

规矩（细则第二节）：开命令只点按钮；填数只往输入框里打；选面、选边用程序选中（等同鼠标点选），每次算一步。
做不到、只好绕路的地方调 detour(说明)，不混在“通过”里。"""

import os
import re

from fcutil import pump
from wenquest.fcapi import global_placement


def W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


def QT():
    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    return QtTest.QTest


def core():
    from PySide import QtCore

    return QtCore


class Log:
    """步数表：每件事记一行。"""

    def __init__(self):
        self.rows, self.now = {}, None

    def part(self, name):
        self.now = self.rows.setdefault(name, {"按钮": 0, "鼠标": 0, "填数": 0, "选择": 0, "确定": 0, "绕路": []})
        self.name = name

    def add(self, k, n=1):
        self.now[k] += n

    def detour(self, text):
        self.now["绕路"].append(text)
        print("DETOUR", self.name, text, flush=True)

    def table(self):
        out = ["| 做什么 | 点按钮 | 视图里点鼠标 | 填数 | 选面选边 | 点确定 | 合计 | 绕路 |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for n, r in self.rows.items():
            k = [r[x] for x in ("按钮", "鼠标", "填数", "选择", "确定")]
            out.append("| {} | {} | {} | {} |".format(n, " | ".join(map(str, k)), sum(k), "；".join(r["绕路"]) or "无"))
        return "\n".join(out)


LOG = Log()


def gui():
    from PySide import QtGui

    return QtGui


def gui_view():
    """现在最前面的窗口"""
    import FreeCADGui as Gui

    return Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None


def shot(name):
    """整个问渠窗口的截图（看得见面板）。"""
    import FreeCADGui as Gui

    d = os.environ.get("WQ_UI_SHOTS")
    if d:
        os.makedirs(d, exist_ok=True)
        Gui.getMainWindow().grab().save(os.path.join(d, name + ".png"))


# ---------------------------------------------------------------- 按钮
def button(page, cmd):
    """点命令区 page 页的 cmd 按钮（在下拉里的，点下拉菜单项）。灰的就报错——人也点不动。"""
    from wenquest import ribbon

    r = ribbon.ribbon()
    r.poll()
    pump(0.2)
    r.select(page)
    pump(0.6)
    LOG.add("按钮")
    btns = [b for b in r.page(page).findChildren(W().QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    if btns and btns[0].isVisible():
        assert btns[0].isEnabled(), cmd + " 是灰的"
        QT().mouseClick(btns[0], core().Qt.LeftButton)
        pump(0.6)
        return
    QA = getattr(W(), "QAction", None) or __import__("PySide").QtGui.QAction
    acts = [a for a in r.page(page).findChildren(QA) if a.objectName() == "wq:" + cmd]
    assert acts, "{} 页没有 {}".format(page, cmd)
    assert acts[0].isEnabled(), cmd + " 是灰的"
    LOG.add("按钮")                                     # 展开下拉也算一下
    acts[0].trigger()
    pump(0.6)


# ---------------------------------------------------------------- 面板、对话框
def _type(w, value):
    """清空输入框，一个字一个字打进去，按 Tab。"""
    q = QT()
    edit = w if isinstance(w, W().QLineEdit) else (w.findChild(W().QLineEdit) or w)
    if not w.window().isActiveWindow():               # 测试机没有窗口管理器：窗口不会自己变成“当前窗口”，焦点就进不去
        w.window().activateWindow()
        W().QApplication.setActiveWindow(w.window())
        pump(0.1)
    w.setFocus()
    edit.selectAll() if hasattr(edit, "selectAll") else None
    if str(value).isascii():
        q.keyClicks(edit, str(value))
    else:                                             # 汉字：和输入法一样，一次上屏
        from PySide import QtGui

        e = QtGui.QInputMethodEvent()
        e.setCommitString(str(value))
        W().QApplication.sendEvent(edit, e)
    q.keyClick(edit, core().Qt.Key_Tab)
    pump(0.25)
    LOG.add("填数")


def visible(cls, name=None, root=None):
    import FreeCADGui as Gui

    root = root or Gui.getMainWindow()
    # 有名字就让 Qt 按名字找：不给主窗口里每个控件都造一个 Python 包装（taskpanel.controls 的说明）
    return [w for w in (root.findChildren(cls, name) if name else root.findChildren(cls)) if w.isVisible()]


def fill(name, value, root=None, nth=0):
    """往名字叫 name 的输入框里填数。"""
    ws = visible(W().QWidget, name, root)
    assert ws, "面板里没有 " + name + "；有：" + ", ".join(sorted({w.objectName() for w in visible(W().QAbstractSpinBox, None, root)}))
    assert ws[nth].isEnabled(), name + " 是灰的"
    _type(ws[nth], value)
    return ws[nth]


def choose(name, text, root=None, nth=0):
    """下拉框选一项（文字或包含的文字）。"""
    ws = visible(W().QComboBox, name, root)
    assert ws, "面板里没有下拉框 " + name + "；有：" + ", ".join(w.objectName() for w in visible(W().QComboBox, None, root))
    c = ws[nth]
    assert c.isEnabled(), name + " 是灰的"
    items = [c.itemText(i) for i in range(c.count())]
    i = next((k for k, t in enumerate(items) if t == text), None)
    if i is None:
        i = next((k for k, t in enumerate(items) if re.search(text, t)), None)
    assert i is not None, (name, text, items)
    c.setFocus()
    c.setCurrentIndex(i)
    c.activated.emit(i)
    pump(0.4)
    LOG.add("选择")


def check(name, on=True, root=None):
    ws = visible(W().QAbstractButton, name, root)
    assert ws, "面板里没有 " + name
    if ws[0].isChecked() != on:
        QT().mouseClick(ws[0], core().Qt.LeftButton, core().Qt.NoModifier, core().QPoint(8, ws[0].height() // 2))
        pump(0.4)
        LOG.add("选择")
    assert ws[0].isChecked() == on, name


MESSAGES = []


def _surprise():
    """点“确定”以后跳出提示框：记下写了什么，关掉，免得测试卡死。"""
    w = W().QApplication.activeModalWidget()
    if isinstance(w, W().QMessageBox):
        MESSAGES.append(w.text())
        print("MESSAGE", w.windowTitle(), "|", w.text(), flush=True)
        shot("message")
        w.accept()


def ok(root=None):
    """点看得见的“确定”。"""
    core().QTimer.singleShot(1500, _surprise)
    B = W().QDialogButtonBox
    for b in visible(W().QPushButton, "WQ_TaskOK", root):
        if b.isEnabled():
            QT().mouseClick(b, core().Qt.LeftButton)
            pump(0.8)
            LOG.add("确定")
            return
    for bb in visible(B, None, root):
        for k in (B.Ok, B.Save, B.Apply):
            b = bb.button(k)
            if b is not None and b.isVisible() and b.isEnabled():
                QT().mouseClick(b, core().Qt.LeftButton)
                pump(0.7)
                LOG.add("确定")
                return
    raise AssertionError("没有能点的“确定”")


def soon(fn, ms=700, over=None):
    """按钮要弹模态对话框时：过一会儿由 fn(对话框) 来填、来点。出错记下来，外面再查。"""
    box = {"done": False, "err": None}

    def go(n=[0]):
        w = W().QApplication.activeModalWidget()
        n[0] += 1
        if w is None or w is over:                   # over：从这个对话框里再弹一个
            if n[0] < 20:
                core().QTimer.singleShot(300, go)
            return
        try:
            fn(w)
            box["done"] = True
        except Exception as e:                       # noqa: BLE001
            box["err"] = e
            w.reject()

    core().QTimer.singleShot(ms, go)
    return box


# ---------------------------------------------------------------- 草图
class Sketch:
    """在命令区点“草图绘制” → 选面 → 在图上点鼠标画 → 智能尺寸填数 → 退出草图。坐标是草图坐标。"""

    PLANES = {"XY": 0, "XZ": 1, "YZ": 2}

    def __init__(self, plane=None, face=None):
        import FreeCAD
        import FreeCADGui as Gui

        self.doc = doc = FreeCAD.ActiveDocument
        had = {o.Name for o in doc.Objects}
        if face is not None:
            pick(*face)
        button("sketch", "PartDesign_NewSketch")
        if face is None and visible(W().QListWidget, "listOfModes"):      # 26.3：没有列表，三维里显示基准面，点一个
            self._pick_plane(plane)
            ok()
        elif face is None:
            lw = visible(W().QListWidget, "listWidget")[0]
            # 按行号取位置，不用 lw.item()：那个包装挂在列表的包装下，面板关掉后还登记着（wrapwatch.py）
            row = lw.visualRect(lw.model().index(self.PLANES[plane], 0))
            QT().mouseClick(lw.viewport(), core().Qt.LeftButton, core().Qt.NoModifier, row.center())
            LOG.add("选择")
            pump(0.4)
            ok()
        pump(0.8)
        self.sk = [o for o in doc.Objects if o.Name not in had and o.TypeId == "Sketcher::SketchObject"][-1]
        assert Gui.ActiveDocument.getInEdit() is not None, "没进草图"
        self.pl = global_placement(self.sk)
        from test_round15_gui import Pointer

        self.p = Pointer()

    def _pick_plane(self, plane):
        """三维里点 plane 基准面：挑没被别的基准面挡住的位置，鼠标移过去亮的是它才点。"""
        import FreeCAD
        import FreeCADGui as Gui
        from test_round15_gui import Pointer

        p = Pointer(top=False)
        for s in (18, 14, 10, 7, 5, 30, 50):
            for a, b in ((.9, .5), (.5, .9), (.7, .7), (.9, .2), (.2, .9)):
                at = {"XY": (a * s, b * s, 0), "XZ": (a * s, 0, b * s), "YZ": (0, a * s, b * s)}[plane]
                p.move(*at)
                on = Gui.Selection.getPreselection()
                try:
                    name = getattr(on.Object, "Name", "")
                except RuntimeError:                      # 26.3：上一个文件里亮过的东西已经删了
                    name = ""
                if (plane + "_Plane") in "{} {}".format(name, " ".join(on.SubElementNames)):
                    p.click(at[0], at[1], z=at[2])
                    LOG.add("选择")
                    pump(0.4)
                    return
        raise AssertionError("三维里点不到 {} 基准面".format(plane))

    def view(self, cx, cy, height):
        """缩放、平移到要画的地方（滚轮，不计步）。"""
        import FreeCAD

        q = self.pl.Rotation.Q
        c = self.pl.multVec(FreeCAD.Vector(cx, cy, 200))
        r = FreeCAD.Rotation(*q)
        self.p.v.setCamera("#Inventor V2.1 ascii\nOrthographicCamera {{\n position {} {} {}\n orientation {} {} {} {}\n"
                           " nearDistance 1\n farDistance 1000\n aspectRatio 1\n focalDistance 200\n height {}\n}}\n"
                           .format(c.x, c.y, c.z, r.Axis.x, r.Axis.y, r.Axis.z, r.Angle, height))
        pump(0.3)

    def tap(self, x, y):
        self.p.click(x, y, local=self.pl)
        LOG.add("鼠标")

    def draw(self, cmd, pts):
        """画一个实体。返回新几何的编号。"""
        n0 = len(self.sk.Geometry)
        button("sketch", cmd)
        for q in pts:
            self.tap(*q)
        self.p.end_tool()
        return list(range(n0, len(self.sk.Geometry)))

    def at(self, what, f=0.3):
        """要点的地方（草图坐标，按草图现在的样子算）：("e", 几何号[, 沿线几分之几]) 线上一点；("v", 几何号, 1 / 2 / 3) 端点、圆心；
        "O" 原点；"H"、"V" 两根轴上离图形远一点的地方；(x, y) 直接给坐标。"""
        import math

        if what == "O":
            return 0.0, 0.0
        if what in ("H", "V"):
            return what
        if what[0] == "v":
            p = self.sk.getPoint(what[1], what[2])
            return p.x, p.y
        if what[0] == "e":
            g = self.sk.Geometry[what[1]]
            if len(what) > 2:
                f = what[2]
            if g.TypeId == "Part::GeomCircle":
                a = 2 * math.pi * f
                return g.Location.x + g.Radius * math.cos(a), g.Location.y + g.Radius * math.sin(a)
            if g.TypeId == "Part::GeomArcOfCircle":
                p = g.value(g.FirstParameter + (g.LastParameter - g.FirstParameter) * f)
            else:
                p = g.StartPoint + (g.EndPoint - g.StartPoint) * f
            return p.x, p.y
        return what

    def _aim(self, q):
        """点线之前先看亮没亮：紧挨着约束图标的地方点到的是图标（Windows 上图标大一点），线不亮，人会沿线挪开再点。"""
        import FreeCADGui as Gui

        if not (isinstance(q, tuple) and q[0] == "e"):
            return q
        for t in (q, *[("e", q[1], f / 100) for k in range(0, 40, 3) for f in (26 + k, 74 - k, 26 - k, 74 + k) if 5 < f < 95]):
            self.p.move(*self.at(t), local=self.pl)
            if any("Edge" in x for x in getattr(Gui.Selection.getPreselection(), "SubElementNames", [])):      # 亮的是端点也不行
                return t
        return q

    def _seen(self, q):
        """点完以后软件认为鼠标下、选中的是什么；真鼠标在视图的哪里（Windows 会自己发真鼠标的移动消息）。"""
        import FreeCADGui as Gui
        from PySide import QtGui

        c = self.p.vp.mapFromGlobal(QtGui.QCursor.pos())
        t = self.p.scr(*self.at(q), 0.0, self.pl)
        return (q, "鼠标下", list(getattr(Gui.Selection.getPreselection(), "SubElementNames", [])),
                "选中", [list(x.SubElementNames) for x in Gui.Selection.getSelectionEx("", 0)], "点在", (t.x(), t.y()), "真鼠标", (c.x(), c.y()),
                "约束", len(self.sk.Constraints))

    def dim(self, value, *what, put):
        """智能尺寸：点要标的线 / 点，再点放尺寸的地方，填数。put 是草图坐标。"""
        n0 = len(self.sk.Constraints)

        def go(w):
            es = visible(W().QLineEdit, None, w)
            assert es, "尺寸对话框里没有输入框"
            if os.environ.get("WQ_UI_DEBUG"):
                print("DIM", what, [(c.Type, c.First, c.FirstPos, c.Second, c.SecondPos, c.Value) for c in self.sk.Constraints[n0:]], flush=True)
                shot("dim")
            _type(es[0], value)
            ok(w)

        button("sketch", "Sketcher_Dimension")
        seen = []
        for q in what:
            q = self._aim(q)
            self.tap(*self.at(q))
            seen.append(self._seen(q))
        b = soon(go, 500)
        self.tap(*put)
        pump(1.0)
        new = self.sk.Constraints[n0:]
        if b["err"] is not None or not b["done"] or len(new) != 1:         # 没标上：留一张图、把屏幕上的对话框记下来（服务器上才看得出原因）
            shot("dim_failed_%s" % str(value).replace(".", "_"))
            print("DIM SEEN", seen, self._seen(put))
            print("DIM FAILED", value, what, put, b, [(w.objectName(), w.windowTitle(), [e.text() for e in w.findChildren(W().QLineEdit)],
                                                       [(x.text(), x.isEnabled(), x.isVisible()) for x in w.findChildren(W().QPushButton)])
                                                      for w in W().QApplication.topLevelWidgets() if w.isVisible() and isinstance(w, W().QDialog)],
                  [(c.Type, c.First, c.FirstPos, c.Second, c.SecondPos, c.Value) for c in self.sk.Constraints], flush=True)
        self.p.end_tool()
        assert b["err"] is None, b["err"]
        assert b["done"] and len(new) == 1, ("尺寸没标上", what, value, [(c.Type, c.Value) for c in new])
        return new[0]

    def vtx(self, geo, pos):
        """端点在草图里的名字。"""
        i = 1
        while True:
            try:
                if self.sk.getGeoVertexIndex(i - 1) == (geo, pos):
                    return "Vertex%d" % i
            except Exception:
                raise LookupError((geo, pos))
            i += 1

    def relate(self, cmd, *subs):
        """几何关系：选中，再点关系按钮。"""
        def now():
            return [(c.Type, c.First, c.FirstPos, c.Second, c.SecondPos) for c in self.sk.Constraints]

        was = now()
        pick(self.sk, *[self.vtx(*q[1:]) if q[0] == "v" else "Edge%d" % (q[1] + 1) if q[0] == "e" else q for q in subs])
        button("sketch", cmd)
        assert now() != was, (cmd, subs, "没加上")          # 26.3 会顺手去掉被它代替的旧关系，总数可能不变

    def done(self):
        """退出前看草图是不是完全定义（面板上写着）。"""
        self.free = self.sk.solve(), getattr(self.sk, "DoF", None), self.sk.FullyConstrained
        button("sketch", "Sketcher_LeaveSketch")
        pump(0.5)
        return self.sk


def push(name, root=None):
    """点面板里叫 name 的按钮。"""
    for _i in range(16):                               # 面板可能还没出来（测试机忙）：最多等 8 秒，人也会等
        ws = visible(W().QAbstractButton, name, root)
        if ws:
            break
        pump(0.5)
    if not ws:
        shot("no_" + name)
    assert ws, "面板里没有按钮 " + name
    assert ws[0].isEnabled(), name + " 是灰的"
    QT().mouseClick(ws[0], core().Qt.LeftButton)
    LOG.add("按钮")
    pump(0.4)


def numbers(*vals):
    """问渠的填数对话框：依次填，点确定。"""
    def go(w):
        es = visible(W().QAbstractSpinBox, None, w)
        assert len(es) >= len(vals), ("输入框不够", len(es), vals)
        for e, v in zip(es, vals):
            if v is not None:
                _type(e, v)
        shot("numbers")
        ok(w)
    return soon(go)


# ---------------------------------------------------------------- 选择
def pick(obj, *subs, add=False):
    import FreeCADGui as Gui

    if not add:
        Gui.Selection.clearSelection()
    for s in subs or ("",):
        if s:
            Gui.Selection.addSelection(obj.Document.Name, obj.Name, s)
        else:
            Gui.Selection.addSelection(obj.Document.Name, obj.Name)
        LOG.add("选择")
    pump(0.7)


def dump(root=None):
    """调试用：看得见的面板控件。"""
    for w in visible(W().QWidget, None, root):
        if w.objectName() and isinstance(w, (W().QAbstractSpinBox, W().QComboBox, W().QAbstractButton, W().QLineEdit)):
            v = w.text() if hasattr(w, "text") else w.currentText() if hasattr(w, "currentText") else ""
            print("W", type(w).__name__, w.metaObject().className(), w.objectName(), repr(v), w.isEnabled(), flush=True)


def chinese(root=None):
    """英文界面里看得见的中文（窗口、面板、下拉框、列表、表格）"""
    import re

    Q, out = W(), []
    for w in visible(Q.QWidget, None, root):
        if isinstance(w, Q.QComboBox):
            out += [w.itemText(i) for i in range(w.count())]
        elif isinstance(w, Q.QListWidget):
            out += [w.item(i).text() for i in range(w.count())]
        elif isinstance(w, Q.QTableWidget):
            out += [w.item(r, c).text() for r in range(w.rowCount()) for c in range(w.columnCount()) if w.item(r, c)]
        elif isinstance(w, (Q.QLabel, Q.QAbstractButton)):
            out.append(w.text())
        elif isinstance(w, Q.QGroupBox):
            out.append(w.title())
    return sorted({t for t in out if re.search("[\u4e00-\u9fff]", t or "")})


def front(doc):
    """点文件的标签页，把它的三维窗口切到最前面。"""
    import FreeCAD
    import FreeCADGui as Gui

    FreeCAD.setActiveDocument(doc.Name)
    mdi = Gui.getMainWindow().findChild(W().QMdiArea)
    for sub in mdi.subWindowList():
        w = sub.widget()
        if w is not None and w.metaObject().className() == "Gui::View3DInventor" and sub.windowTitle().startswith(doc.Label):
            mdi.setActiveSubWindow(sub)
            pump(0.5)
            LOG.add("鼠标")
            return
    raise AssertionError("没有 {} 的三维窗口：{}".format(doc.Label, [s.windowTitle() for s in mdi.subWindowList()]))


def dialog(name=None, title=None):
    """问渠的非模态对话框（按名字或标题里的字找）。"""
    import re as _re

    for w in W().QApplication.topLevelWidgets():
        if w.isVisible() and isinstance(w, W().QDialog) and (name is None or w.objectName() == name) and (
                title is None or _re.search(title, w.windowTitle())):
            return w
    raise AssertionError((name, title, [(w.objectName(), w.windowTitle()) for w in W().QApplication.topLevelWidgets() if w.isVisible()]))


def form(dlg):
    """问渠对话框里从上到下的输入控件（表单排法）。"""
    f = dlg.findChild(W().QFormLayout) or dlg.layout()
    out = []
    for i in range(f.rowCount()):
        it = f.itemAt(i, W().QFormLayout.FieldRole) or f.itemAt(i, W().QFormLayout.SpanningRole)
        w = it.widget() if it else None
        if isinstance(w, (W().QLineEdit, W().QAbstractSpinBox, W().QComboBox, W().QCheckBox)):
            out.append(w)
    return out


def put(w, value):
    """往对话框的一个控件里填：输入框打字，下拉框选，勾选框点。"""
    import re as _re

    if isinstance(w, W().QCheckBox):
        if w.isChecked() != value:
            QT().mouseClick(w, core().Qt.LeftButton, core().Qt.NoModifier, core().QPoint(8, w.height() // 2))
            LOG.add("选择")
            pump(0.2)
        assert w.isChecked() == value
    elif isinstance(w, W().QComboBox):
        i = next((k for k in range(w.count()) if w.itemText(k) == value), None)
        if i is None and not w.isEditable():
            i = next((k for k in range(w.count()) if _re.search(value, w.itemText(k))), None)
        if i is None:
            assert w.isEditable(), (value, [w.itemText(k) for k in range(w.count())])
            _type(w.lineEdit(), value)
        else:
            w.setCurrentIndex(i)
            w.activated.emit(i)
            LOG.add("选择")
            pump(0.2)
    else:
        _type(w, value)


def none():
    """在空白处点一下，什么都不选。"""
    import FreeCADGui as Gui

    Gui.Selection.clearSelection()
    LOG.add("鼠标")
    pump(0.3)


def key(name):
    """在当前窗口按一个键。"""
    import FreeCADGui as Gui

    mw = Gui.getMainWindow()
    W().QApplication.setActiveWindow(mw)
    w = mw.findChild(W().QMdiArea).activeSubWindow().widget()
    w = w.findChild(W().QGraphicsView) or w
    w.setFocus()
    QT().keyClick(w, getattr(core().Qt, "Key_" + name))
    LOG.add("按钮")
    pump(0.6)


def sheet_view():
    import FreeCADGui as Gui

    w = Gui.getMainWindow().findChild(W().QMdiArea).activeSubWindow().widget()
    return w.findChild(W().QGraphicsView) or w


def sheet_click(x, y):
    """在图纸上点一下。x、y 是图纸坐标（mm，左下角起）。看不见就先挪过去（滚动，不计步）。"""
    g = sheet_view()
    p = core().QPointF(x * 10.0, -y * 10.0)                # TechDraw 的场景：1 mm = 10
    g.centerOn(p)
    pump(0.2)
    q = g.mapFromScene(p)
    vp = g.viewport()
    for k in (12, 6, 0):                                    # 鼠标移过去，尺寸跟着走
        at = core().QPoint(q.x() + k, q.y() + k)
        QT().mouseMove(vp, at)
        pump(0.2)
        # Windows 服务器上没有真桌面，上面只挪光标、不发事件：补发一个
        N = core().Qt.NoButton
        ev = gui().QMouseEvent(core().QEvent.MouseMove, core().QPointF(at), core().QPointF(vp.mapToGlobal(at)), N, N, core().Qt.NoModifier)
        W().QApplication.sendEvent(vp, ev)
    if os.environ.get("WQ_UI_DEBUG"):
        print("SHEET", (x, y), q, vp.rect(), flush=True)
        shot("sheet_click")
    QT().mouseClick(vp, core().Qt.LeftButton, core().Qt.NoModifier, q)
    LOG.add("鼠标")
    pump(0.5)


def material(name):
    """材料面板：点开材料树，找到 name 点一下。"""
    mw = next(w for w in visible(W().QWidget) if "MaterialTree" in w.metaObject().className())
    b = [w for w in mw.findChildren(W().QPushButton) if w.isVisible()][0]
    QT().mouseClick(b, core().Qt.LeftButton)
    LOG.add("按钮")
    pump(0.6)
    t = mw.findChild(W().QTreeView)
    m = t.model()

    def walk(parent):
        for r in range(m.rowCount(parent)):
            i = m.index(r, 0, parent)
            if m.data(i) == name and not m.hasChildren(i):
                return i
            j = walk(i)
            if j is not None:
                return j
        return None

    i = walk(core().QModelIndex())
    assert i is not None, "材料树里没有 " + name
    p, n = i.parent(), 0
    while p.isValid():
        if not t.isExpanded(p):
            t.expand(p)
            n += 1
        p = p.parent()
    LOG.add("鼠标", n)
    t.scrollTo(i)
    pump(0.3)
    QT().mouseClick(t.viewport(), core().Qt.LeftButton, core().Qt.NoModifier, t.visualRect(i).center())
    LOG.add("选择")
    pump(0.5)


def apply_():
    """点面板上的“应用”（Apply）。"""
    B = W().QDialogButtonBox
    for bb in visible(B):
        b = bb.button(B.Apply)
        if b is not None and b.isVisible():
            assert b.isEnabled()
            QT().mouseClick(b, core().Qt.LeftButton)
            LOG.add("确定")
            pump(0.5)
            return
    raise AssertionError("没有“应用”")


def until(cond, seconds, what):
    """等后台算完（界面照常刷新）。"""
    import time

    t = time.time()
    while time.time() - t < seconds:
        pump(0.5)
        if cond():
            return time.time() - t
    raise AssertionError("等了 {} 秒，{} 还没好".format(seconds, what))


def close_panel():
    """关掉只看结果、没有“确定”的面板（点它的关闭 / 取消）。"""
    B = W().QDialogButtonBox
    for bb in visible(B):
        for k in (B.Close, B.Cancel):
            b = bb.button(k)
            if b is not None and b.isVisible():
                QT().mouseClick(b, core().Qt.LeftButton)
                LOG.add("确定")
                pump(0.5)
                return
    raise AssertionError("没有“关闭”")


def panel_row(label, root=None):
    """任务面板里“标签：输入框”那一行的输入框（按标签文字找）。"""
    for f in visible(W().QWidget, None, root):
        lay = f.layout()
        for fl in ([lay] if isinstance(lay, W().QFormLayout) else f.findChildren(W().QFormLayout) if lay else []):
            for i in range(fl.rowCount()):
                a, b = fl.itemAt(i, W().QFormLayout.LabelRole), fl.itemAt(i, W().QFormLayout.FieldRole)
                if a and b and a.widget() and b.widget() and b.widget().isVisible() and re.search(label, a.widget().text()):
                    return b.widget()
    raise AssertionError("面板里没有这一行：" + label)


def press(text, root=None):
    """点面板或对话框里写着 text 的按钮。"""
    ws = [w for w in visible(W().QPushButton, None, root) if re.search(text, w.text())]
    assert ws, "没有按钮 {}；有：{}".format(text, [w.text() for w in visible(W().QPushButton, None, root)])
    assert ws[0].isEnabled(), text + " 是灰的"
    QT().mouseClick(ws[0], core().Qt.LeftButton)
    LOG.add("按钮")
    pump(0.6)


def dbl(obj):
    """在模型树里双击一个对象。"""
    import FreeCADGui as Gui

    px = getattr(obj.ViewObject, "Proxy", None)
    if hasattr(px, "doubleClicked"):                  # 程序对象自己接双击（问渠CAM 的作业、工序）
        px.doubleClicked(obj.ViewObject)
    else:
        Gui.getDocument(obj.Document.Name).setEdit(obj.Name)
    LOG.add("选择")
    pump(0.8)


def message(act, ms=400):
    """做 act()，中间弹出的提示框点掉，返回提示框里的字（没弹就是空）。"""
    out = []
    t = core().QTimer()

    def look():
        w = W().QApplication.activeModalWidget()
        if isinstance(w, W().QMessageBox):
            out.append(w.text())
            shot("message")
            w.accept()
            LOG.add("确定")

    t.timeout.connect(look)
    t.start(ms)
    try:
        act()
    finally:
        t.stop()
    return "\n".join(out)


def menu(cmd):
    """点菜单里的一项（命令区没有的，如“编辑 → 位置…”）。"""
    import FreeCADGui as Gui

    a = Gui.Command.get(cmd).getAction()[0]
    assert a.isEnabled(), cmd + " 是灰的"
    a.trigger()
    LOG.add("鼠标")
    LOG.add("按钮")
    pump(0.8)
