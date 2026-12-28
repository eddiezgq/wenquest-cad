"""设计树的回退棒和文件夹（细则-对标SW-4b，对标表 1.2）。全用问渠界面层做，不改 FreeCAD 的 C++。

文件夹：零件设计实体只收几类对象，其中有二维对象（Part::Part2DObject），它有 Python 版。问渠的文件夹是一个
空的 Python 二维对象，插在第一个成员前面，在模型树里“认领”成员；实体在树里不重复显示被别的成员认领的对象，
所以成员只显示在文件夹下面。官方 FreeCAD 打开时文件夹是个空对象，特征回到实体下面，形体不变。

回退棒：在模型树的视口上盖一层透明画布（不接鼠标），在实体结尾特征（Tip）那一行下面画蓝色横条，结尾以后的
特征行涂灰。视口上装事件过滤器：在横条上按下左键就开始拖，松手时把结尾设成横条上面那个特征（FreeCAD 的
“设为结尾”），再重算；右键横条有“回退到上一步”“退回到结尾”。树的条目一个不动。
条目和对象按标签对应（同一文档里标签不重复）。
"""

import FreeCAD

from .i18n import tr

_INSTALLED = []  # [RollbackBar]


# ================================================================ 文件夹
class Folder:
    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkList", "Members", "Folder", tr("文件夹里的特征", "Features in the folder"))
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "")
        obj.WQType = "WQFolder"
        obj.setEditorMode("WQType", 1)

    def execute(self, obj):
        pass

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderFolder:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def claimChildren(self):
        return list(getattr(self.Object, "Members", []) or [])

    def getIcon(self):
        return ":/icons/folder.svg"

    def onDelete(self, vobj, subelements):
        """删文件夹 = 解散：特征留在实体里。"""
        vobj.Object.Members = []
        return True

    def canDragObjects(self):
        return False

    def canDropObjects(self):
        return False

    def dumps(self):
        return None

    def loads(self, state):
        return None


def body_of(obj):
    for o in getattr(obj, "InList", []):
        if o.TypeId == "PartDesign::Body":
            return o
    return None


def solid_features(body):
    """实体里的零件设计特征（按顺序，不含草图、基准、文件夹）。"""
    return [o for o in body.Group if o.isDerivedFrom("PartDesign::Feature")]


def folders_of(body):
    return [o for o in body.Group if getattr(o, "WQType", "") == "WQFolder"]


def folder_of(feature):
    b = body_of(feature)
    for f in folders_of(b) if b else []:
        if feature in f.Members:
            return f
    return None


def new_folder(features, name=None):
    """把相邻的几个特征收进新文件夹。不相邻、不在同一个实体、已经在别的文件夹里：抛 ValueError。"""
    feats = [f for f in features if f.isDerivedFrom("PartDesign::Feature")]
    if not feats:
        raise ValueError(tr("要选零件设计特征", "select PartDesign features"))
    body = body_of(feats[0])
    if body is None or any(body_of(f) is not body for f in feats):
        raise ValueError(tr("要选同一个实体里的特征", "features must be in the same body"))
    order = solid_features(body)
    idx = sorted(order.index(f) for f in feats)
    if idx != list(range(idx[0], idx[-1] + 1)):
        raise ValueError(tr("文件夹里的特征要挨着", "the features must be consecutive"))
    if any(folder_of(f) is not None for f in feats):
        raise ValueError(tr("有特征已经在别的文件夹里", "a feature is already in a folder"))
    doc = body.Document
    doc.openTransaction(tr("加到新文件夹", "Add to New Folder"))
    obj = doc.addObject("Part::Part2DObjectPython", "Folder")
    Folder(obj)
    if FreeCAD.GuiUp:
        ViewProviderFolder(obj.ViewObject)
    n = len(folders_of(body)) + 1
    obj.Label = name or tr("文件夹{}", "Folder{}").format(n)
    first = order[idx[0]]
    body.insertObject(obj, first, False)  # 插在第一个成员前面，树里位置对
    obj.Members = [order[i] for i in idx]
    doc.commitTransaction()
    doc.recompute()
    return obj


def dissolve(folder):
    """解散文件夹：特征留在实体里原来的位置，文件夹删掉。"""
    doc = folder.Document
    doc.openTransaction(tr("解散文件夹", "Dissolve Folder"))
    folder.Members = []
    body = body_of(folder)
    if body is not None:
        body.removeObject(folder)
    doc.removeObject(folder.Name)
    doc.commitTransaction()
    doc.recompute()


def set_folder_suppressed(folder, on):
    doc = folder.Document
    doc.openTransaction(tr("压缩文件夹", "Suppress Folder"))
    for f in folder.Members:
        if "Suppressed" in f.PropertiesList:
            f.Suppressed = bool(on)
    doc.commitTransaction()
    doc.recompute()


def set_tip(body, feature):
    """回退到 feature（FreeCAD 的“设为结尾”）。"""
    if feature is body.Tip:
        return
    doc = body.Document
    doc.openTransaction(tr("回退", "Rollback"))
    old = body.Tip
    body.Tip = feature
    doc.commitTransaction()
    doc.recompute()
    if FreeCAD.GuiUp:
        try:
            if old is not None:
                old.ViewObject.Visibility = False
            feature.ViewObject.Visibility = True
        except Exception:
            pass


def roll_previous(body):
    order = solid_features(body)
    if body.Tip in order and order.index(body.Tip) > 0:
        set_tip(body, order[order.index(body.Tip) - 1])


def roll_to_end(body):
    order = solid_features(body)
    if order:
        set_tip(body, order[-1])


# ================================================================ 回退棒
def _qt():
    from PySide import QtCore, QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    return QtCore, QtGui, QtWidgets


def _items(tree):
    """树里所有条目（深度优先）。"""
    # 用 QTreeWidgetItemIterator 逐个取：child()、itemFromIndex() 取到的包装挂在父条目、树的包装下——父包装一释放子包装就作废
    # （"already deleted"），条目被树删掉后子包装又还登记着；原来的递归闭包自己成环，拖到垃圾回收时才放，Windows 上回收器碰到
    # 就访问违例（2026-12-09 服务器实测崩溃）。迭代器取的包装各自独立。
    # “itr += 1”每次多留一个引用，迭代器自己不会释放，要当场删：不删，回退棒每 0.4 秒留一个，设计树每删一行都要把它们
    # 挨个碰一遍（12-27 实测 15 条测试留下 1451 个）。
    from shiboken6 import Shiboken

    _QtCore, _QtGui, QtWidgets = _qt()
    out = []
    itr = QtWidgets.QTreeWidgetItemIterator(tree)
    try:
        while itr.value() is not None:
            out.append(itr.value())
            itr += 1
    finally:
        Shiboken.delete(itr)
    return out


def _under(item, top):
    p = item
    while p is not None:
        if p is top:
            return True
        p = p.parent()
    return False


class _Overlay:
    """盖在树视口上的透明画布。"""

    def __init__(self, bar):
        QtCore, QtGui, QtWidgets = _qt()
        owner = bar

        class W(QtWidgets.QWidget):
            def paintEvent(self, ev):  # noqa: N802
                owner.paint(self)

        self.w = W(bar.tree.viewport())
        self.w.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.w.setAttribute(QtCore.Qt.WA_NoSystemBackground, True)
        self.w.setObjectName("WQ_RollbackOverlay")
        self.w.resize(bar.tree.viewport().size())
        self.w.show()


class RollbackBar:
    """一棵模型树上的回退棒。geometry() 返回每个实体的横条位置，测试也用它。"""

    GRAB = 5  # 横条上下几个像素内按下算抓住

    def __init__(self, tree):
        QtCore, _QtGui, _QtWidgets = _qt()
        self.tree = tree
        self.drag = None  # (body, y)
        self.overlay = _Overlay(self)
        tree.viewport().installEventFilter(_filter(self))
        self.timer = QtCore.QTimer(tree)
        self.timer.timeout.connect(self.update)
        self.timer.start(400)
        tree.verticalScrollBar().valueChanged.connect(lambda *_: self.update())
        tree.itemExpanded.connect(lambda *_: self.update())
        tree.itemCollapsed.connect(lambda *_: self.update())

    # ---------------- 位置
    def geometry(self):
        """[(实体, 横条 y, 横条 x0, x1, [灰行 rect…], {特征名: 行底 y})]，只算当前文档里展开着的实体。
        特征在收起的文件夹里时用文件夹那一行。按对象名对应（同一个对象每次取到的 Python 包装不一定是同一个）。"""
        out = []
        docs = {d.Label: d for d in FreeCAD.listDocuments().values()}
        for i in range(self.tree.topLevelItemCount()):
            dit = self.tree.topLevelItem(i)
            doc = docs.get(dit.text(0))
            if doc is not None:
                out += self._geometry_doc(doc, dit)
        return out

    def _geometry_doc(self, doc, dit):
        out = []
        by_label = {}
        for it in _items(self.tree):
            if _under(it, dit):
                by_label.setdefault(it.text(0), []).append(it)
        for body in [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]:
            tops = by_label.get(body.Label, [])
            tip = body.Tip
            if not tops or tip is None:
                continue
            top = tops[0]
            if not top.isExpanded() or not self._visible(top):
                continue
            rows = {}
            for f in solid_features(body):
                for it in by_label.get(f.Label, []):
                    if not _under(it, top):
                        continue
                    shown = it
                    while shown is not None and shown is not top and not self._visible(shown):
                        shown = shown.parent()  # 收起的文件夹：用文件夹那一行
                    if shown is None or shown is top:
                        continue
                    r = self.tree.visualItemRect(shown)
                    if r.height() > 0:
                        rows[f.Name] = r
            if tip.Name not in rows:
                continue
            order = [f.Name for f in solid_features(body)]
            k = order.index(tip.Name)
            tip_bottom = rows[tip.Name].bottom()
            grey = [rows[n] for n in order[k + 1:] if n in rows and rows[n].bottom() > tip_bottom]
            x0 = self.tree.visualItemRect(top).left()
            out.append((body, tip_bottom + 1, x0, self.tree.viewport().width() - 4, grey,
                        {n: r.bottom() + 1 for n, r in rows.items()}))
        return out

    def _visible(self, it):
        p = it.parent()
        while p is not None:
            if not p.isExpanded():
                return False
            p = p.parent()
        return not it.isHidden()

    def update(self):
        try:
            w = self.overlay.w
            vp = self.tree.viewport()
            if w.size() != vp.size():
                w.resize(vp.size())
            w.raise_()
            w.update()
        except RuntimeError:  # 树没了
            self.timer.stop()

    def paint(self, w):
        QtCore, QtGui, _QtWidgets = _qt()
        p = QtGui.QPainter(w)
        try:
            for body, y, x0, x1, grey, _rows in self.geometry():
                for r in grey:
                    p.fillRect(r.adjusted(0, 0, 0, 0), QtGui.QColor(255, 255, 255, 150))
                if self.drag and self.drag[0].Name == body.Name:
                    y = self.drag[1]
                pen = QtGui.QPen(QtGui.QColor(30, 90, 200))
                pen.setWidth(4)
                p.setPen(pen)
                p.drawLine(x0, y, x1, y)
        finally:
            p.end()

    # ---------------- 鼠标
    def bar_at(self, y):
        for g in self.geometry():
            if abs(g[1] - y) <= self.GRAB:
                return g
        return None

    def target(self, body, y):
        """松手处：横条上面最近的那个特征（行底不低于松手处的最下面一个）。"""
        geo = [g for g in self.geometry() if g[0].Name == body.Name]
        if not geo:
            return None
        rows = geo[0][5]
        best = None
        for name in [f.Name for f in solid_features(body)]:  # 按顺序；同一行（收起的文件夹）取最后一个
            if name not in rows:
                continue
            d = abs(rows[name] - y)
            if best is None or d <= best[0]:
                best = (d, name)
        return body.Document.getObject(best[1]) if best else None

    def event(self, ev):
        QtCore, _QtGui, QtWidgets = _qt()
        t = ev.type()
        if t == QtCore.QEvent.MouseButtonPress and ev.button() == QtCore.Qt.LeftButton:
            g = self.bar_at(ev.position().y())
            if g is not None:
                self.drag = (g[0], g[1])
                self.overlay.w.update()
                return True
        elif t == QtCore.QEvent.MouseMove:
            if self.drag:
                self.drag = (self.drag[0], ev.position().y())
                self.overlay.w.update()
                return True
            self.tree.viewport().setCursor(QtCore.Qt.SplitVCursor if self.bar_at(ev.position().y())
                                           else QtCore.Qt.ArrowCursor)
        elif t == QtCore.QEvent.MouseButtonRelease and self.drag:
            body = self.drag[0]
            f = self.target(body, ev.position().y())
            self.drag = None
            if f is not None:
                set_tip(body, f)
            self.update()
            return True
        elif t == QtCore.QEvent.ContextMenu:
            g = self.bar_at(ev.pos().y())
            if g is not None:
                self.menu(g[0], ev.globalPos())  # 右键事件（QContextMenuEvent）没有 globalPosition（12-04 Eddie 电脑上实测发现）
                return True
        return False

    def menu(self, body, pos, run=True):
        _QtCore, _QtGui, QtWidgets = _qt()
        m = QtWidgets.QMenu(self.tree)
        m.setObjectName("WQ_RollbackMenu")
        m.addAction(tr("回退到上一步", "Roll Back One Step"), lambda: roll_previous(body))
        m.addAction(tr("退回到结尾", "Roll to End"), lambda: roll_to_end(body))
        if run:
            m.popup(pos)  # 不阻塞，测试能拿到菜单
            self.last_menu = m
        return m


def _filter(bar):
    QtCore, _QtGui, _QtWidgets = _qt()

    class F(QtCore.QObject):
        def eventFilter(self, obj, ev):  # noqa: N802
            try:
                return bar.event(ev)
            except Exception as e:  # 回退棒出错不能把树弄坏
                FreeCAD.Console.PrintWarning("WenQuest rollback bar: {}\n".format(e))
                return False

    f = F(bar.tree)
    bar._filter = f
    return f


def model_trees():
    """FreeCAD 的模型树控件（Gui::TreeWidget，Python 里是 QTreeWidget）。"""
    import FreeCADGui as Gui

    _QtCore, _QtGui, QtWidgets = _qt()
    mw = Gui.getMainWindow()
    out = []
    for t in mw.findChildren(QtWidgets.QTreeWidget):
        if t.metaObject().className() == "Gui::TreeWidget":
            out.append(t)
    return out


def install():
    """给每棵模型树装回退棒（装过的跳过）。"""
    for t in model_trees():
        if any(b.tree is t for b in _INSTALLED):
            continue
        _INSTALLED.append(RollbackBar(t))
    return _INSTALLED


def bar_of(tree=None):
    install()
    for b in _INSTALLED:
        if tree is None or b.tree is tree:
            try:
                if b.tree.isVisible():
                    return b
            except RuntimeError:
                continue
    return _INSTALLED[0] if _INSTALLED else None


# ================================================================ 命令
def _selected_features():
    import FreeCADGui as Gui

    return [o for o in Gui.Selection.getSelection() if o.isDerivedFrom("PartDesign::Feature")]


def _selected_folder():
    import FreeCADGui as Gui

    for o in Gui.Selection.getSelection():
        if getattr(o, "WQType", "") == "WQFolder":
            return o
    return None


def _warn(text):
    import FreeCADGui as Gui

    _QtCore, _QtGui, QtWidgets = _qt()
    FreeCAD.Console.PrintWarning(text + "\n")
    QtWidgets.QMessageBox.information(Gui.getMainWindow(), tr("文件夹", "Folder"), text)


LAST_WARNING = []
WARN = [_warn]  # 测试里换掉（不弹对话框）


class NewFolderCommand:
    def GetResources(self):
        return {"MenuText": tr("加到新文件夹", "Add to New Folder"),
                "ToolTip": tr("把选中的几个相邻特征收进一个文件夹", "Put the selected consecutive features in a folder")}

    def IsActive(self):
        return bool(_selected_features())

    def Activated(self):
        try:
            new_folder(_selected_features())
        except ValueError as e:
            LAST_WARNING.append(str(e))
            WARN[0](str(e))


class DissolveFolderCommand:
    def GetResources(self):
        return {"MenuText": tr("解散文件夹", "Dissolve Folder"),
                "ToolTip": tr("特征放回实体里原来的位置，删掉文件夹", "Move the features out and delete the folder")}

    def IsActive(self):
        return _selected_folder() is not None

    def Activated(self):
        dissolve(_selected_folder())


class SuppressFolderCommand:
    def GetResources(self):
        return {"MenuText": tr("压缩 / 解除压缩文件夹", "Suppress / Unsuppress Folder"),
                "ToolTip": tr("文件夹里的特征一起压缩或解除压缩", "Suppress or unsuppress all features in the folder")}

    def IsActive(self):
        return _selected_folder() is not None

    def Activated(self):
        f = _selected_folder()
        on = not all(getattr(m, "Suppressed", False) for m in f.Members)
        set_folder_suppressed(f, on)


class _TreeMenu:
    """模型树右键菜单里加文件夹的三个命令（所有工作台都有）。"""

    def modifyContextMenu(self, recipient):  # noqa: N802
        if recipient != "Tree":
            return []
        import FreeCADGui as Gui

        sel = Gui.Selection.getSelection()
        out = []
        if any(o.isDerivedFrom("PartDesign::Feature") for o in sel):
            out.append({"append": "WQ_NewFolder", "menuItem": "Std_ToggleVisibility"})
        if any(getattr(o, "WQType", "") == "WQFolder" for o in sel):
            out += [{"append": "WQ_SuppressFolder", "menuItem": "Std_ToggleVisibility"},
                    {"append": "WQ_DissolveFolder", "menuItem": "Std_ToggleVisibility"}]
        return out


_MANIP = []


def setup_gui():
    """启动后：装回退棒、右键菜单。"""
    import FreeCADGui as Gui

    install()
    if not _MANIP:
        _MANIP.append(_TreeMenu())
        try:
            Gui.addWorkbenchManipulator(_MANIP[0])
        except Exception as e:
            FreeCAD.Console.PrintWarning("WenQuest tree menu: {}\n".format(e))
