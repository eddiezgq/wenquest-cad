"""智能尺寸：选好两个对象以后，点哪儿放哪儿（细则-对标SW-30 卡点 48）。

FreeCAD 的智能尺寸点到边、顶点时，一律当成“再选一个对象”。已经选了两个还这样，尺寸就换了量法或者放不下去，按 Esc 便没了。
改成和 SolidWorks 一样：选了两个对象以后，点在线上也是放下。做法：这一下点击转到最近的空白处，放下后再把尺寸挪回鼠标的位置。
只选了一个时照旧（点第二条边就是量两条边之间），状态栏写明下一步。"""

import FreeCAD as App

HINT = ("点一下放下尺寸；点同一个视图里的另一条边或顶点，就量两者之间。Esc 取消",
        "Click to place the dimension; click another edge or vertex of the same view to measure between the two. Esc cancels")
HINT2 = ("点一下放下尺寸。Esc 取消", "Click to place the dimension. Esc cancels")
REACH = 12       # 离鼠标多少像素以内的线会抢点击
FAR = 400        # 最远找到多少像素以外

_st = {"timer": None, "filter": None, "vp": None, "hint": None}


def _say(pair):
    import FreeCADGui as Gui
    from .i18n import tr

    bar = Gui.getMainWindow().statusBar()
    if pair is None:
        if _st["hint"]:
            bar.clearMessage()
        _st["hint"] = None
        return
    text = tr(*pair)
    if bar.currentMessage() != text:
        bar.showMessage(text)
    _st["hint"] = text


def active():
    """智能尺寸正拖着一个还没放下的尺寸。"""
    t = App.getActiveTransaction()
    return bool(t) and "dimension" in t[0].lower()


def picked():
    import FreeCADGui as Gui

    return sum(len(s.SubElementNames) for s in Gui.Selection.getSelectionEx())


def _page():
    import FreeCADGui as Gui

    v = Gui.activeView()
    if v is None or not hasattr(v, "getPage"):
        return None
    return v.getPage()


def _dims(page):
    return [o for o in page.Document.Objects if o.isDerivedFrom("TechDraw::DrawViewDimension")]


def _busy(g, q):
    """这个位置附近有没有能选的线或点。"""
    from PySide import QtCore, QtWidgets

    r = QtCore.QRect(q.x() - REACH, q.y() - REACH, 2 * REACH + 1, 2 * REACH + 1)
    F = QtWidgets.QGraphicsItem.ItemIsSelectable
    return any(i.flags() & F and i.zValue() >= 0 and not i.childItems() for i in g.items(r))


def _blank(g, q):
    """离 q 最近的空白处（视口坐标）。"""
    import math

    from PySide import QtCore

    rect = g.viewport().rect().adjusted(2, 2, -2, -2)
    for d in range(REACH, FAR, 6):
        n = max(8, int(d / 4))
        for k in range(n):
            p = QtCore.QPoint(round(q.x() + d * math.cos(2 * math.pi * k / n)), round(q.y() + d * math.sin(2 * math.pi * k / n)))
            if rect.contains(p) and not _busy(g, p):
                return p
    return None


def _place(g, q, p):
    """在空白处 p 替用户点一下，再把尺寸挪到 q。"""
    from PySide import QtCore, QtGui, QtWidgets

    vp = g.viewport()
    page = _page()
    before = {o.Name: (o.X.Value, o.Y.Value) for o in _dims(page)} if page else {}
    L, N = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
    _st["own"] = True
    try:
        for typ, b, bs in ((QtCore.QEvent.MouseMove, N, N), (QtCore.QEvent.MouseButtonPress, L, L), (QtCore.QEvent.MouseButtonRelease, L, N)):
            QtWidgets.QApplication.sendEvent(vp, QtGui.QMouseEvent(typ, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)), b, bs, QtCore.Qt.NoModifier))
    finally:
        _st["own"] = False
    if page is None:
        return
    a, b = g.mapToScene(p), g.mapToScene(q)
    dx, dy = (b.x() - a.x()) / 10.0, -(b.y() - a.y()) / 10.0

    def shift(tries=10):
        """FreeCAD 晚一拍才写下位置，等它写完再挪。"""
        try:
            moved = [o for o in _dims(page) if before.get(o.Name) != (o.X.Value, o.Y.Value) and (o.X.Value or o.Y.Value)]
        except ReferenceError:                          # 图纸已经关了
            return
        if not moved:
            if tries:
                QtCore.QTimer.singleShot(50, lambda: shift(tries - 1))
            return
        o = moved[-1]
        o.X, o.Y = o.X.Value + dx, o.Y.Value + dy
        t = App.getActiveTransaction()
        if t:                                           # FreeCAD 已经为下一个尺寸开了事务，按 Esc 会连这次挪动一起撤掉：先单独提交
            App.closeActiveTransaction()
            App.setActiveTransaction(t[0])

    QtCore.QTimer.singleShot(50, shift)


def _make_filter():
    from PySide import QtCore

    class Filter(QtCore.QObject):
        spot = None

        def eventFilter(self, vp, e):
            t = e.type()
            if t not in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonRelease) or _st.get("own") or e.button() != QtCore.Qt.LeftButton:
                return False
            if t == QtCore.QEvent.MouseButtonRelease:
                if self.spot is None:
                    return False
                (g, q, p), self.spot = self.spot, None
                QtCore.QTimer.singleShot(0, lambda: _place(g, q, p))
                return True
            self.spot = None
            if not active() or picked() < 2:
                return False
            g, q = vp.parent(), e.pos()
            if not _busy(g, q):
                return False
            p = _blank(g, q)
            if p is None:
                return False
            self.spot = (g, q, p)
            return True

    return Filter()


def _tick():
    from PySide import QtWidgets

    import FreeCADGui as Gui

    vp = None
    if active():
        w = Gui.getMainWindow().findChild(QtWidgets.QMdiArea).activeSubWindow()
        g = w.widget().findChild(QtWidgets.QGraphicsView) if w and w.widget() else None
        vp = g.viewport() if g else None
    if vp is None:
        _say(None)
        return
    if _st["vp"] is not vp:
        if _st["filter"] is None:
            _st["filter"] = _make_filter()
        vp.installEventFilter(_st["filter"])           # 同一个装两次，Qt 只算一次
        _st["vp"] = vp
    _say(HINT2 if picked() > 1 else HINT)


def install():
    from PySide import QtCore

    import FreeCADGui as Gui

    if _st["timer"] is None:
        _st["timer"] = t = QtCore.QTimer(Gui.getMainWindow())
        t.setInterval(200)
        t.timeout.connect(_tick)
        t.start()
