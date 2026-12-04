"""配置（细则-对标SW-4 第 7 步，对标表 4.1；SolidWorks 的“配置”与 ConfigurationManager）。

用 FreeCAD 自带的“配置表”机制（电子表格 DlgSheetConf 的做法），不另起一套存储：
- 零件里一张表“Configurations”（标签“配置表”）：第 1 行是“当前配置”的值（绑定），第 2 行是表头（管的是哪个属性），
  第 3 行起每行一个配置：A 列配置名，后面各列是值（尺寸按 mm / °，压缩状态 0 / 1）。
- 零件（实体，或实体所在的 App::Part）上加一个枚举属性 Configuration，选项绑定到 A 列的配置名，属性带
  CopyOnChange 状态；表的第 1 行用 hiddenref(…Configuration) 取当前配置那一行（hiddenref 不建依赖，没有循环）。
- 被管的属性用表达式指向第 1 行的别名，所以切配置 = 改 Configuration 再重算。
- 装配里同一个零件插两次：链接打开“各自带参数”（LinkCopyOnChange = Enabled），每个链接各选各的 Configuration，
  FreeCAD 自动给不同配置的链接做一份副本。官方 FreeCAD 打开文件照样能用。
"""

import re

import FreeCAD

from .i18n import tr

SHEET = "Configurations"
PROP = "Configuration"
HEADER_ROW, FIRST_ROW = 2, 3


def _col(i):
    """0 → A、1 → B …… 26 → AA。"""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def owner_of(body):
    """放 Configuration 属性的对象：实体在 App::Part 里就放在 App::Part 上（装配插入的是它），否则放在实体上。"""
    for o in body.InList:
        if o.TypeId == "App::Part":
            return o
    return body


def sheet_of(body):
    doc = body.Document
    for o in doc.Objects:
        if o.TypeId == "Spreadsheet::Sheet" and getattr(o, "WQConfigOwner", "") == owner_of(body).Name:
            return o
    return None


def _cell(sheet, addr):
    try:
        v = sheet.getContents(addr)
    except Exception:
        return ""
    return v[1:] if v.startswith("'") else v


def configs(body):
    sh = sheet_of(body)
    if sh is None:
        return []
    out = []
    r = FIRST_ROW
    while True:
        name = _cell(sh, "A{}".format(r))
        if not name:
            return out
        out.append(name)
        r += 1


def params(body):
    """被管的属性：['Box.Height', 'Chamfer.Suppressed', …]（表头那一行）。"""
    sh = sheet_of(body)
    if sh is None:
        return []
    out = []
    c = 1
    while True:
        h = _cell(sh, "{}{}".format(_col(c), HEADER_ROW))
        if not h:
            return out
        out.append(h)
        c += 1


def active(body):
    o = owner_of(body)
    return getattr(o, PROP, None) if PROP in o.PropertiesList else None


def _alias(path):
    return "wq_" + re.sub(r"[^A-Za-z0-9_]", "_", path)


def _rebind(body):
    """配置名列、当前行的绑定按现在的行数、列数重设。"""
    sh = sheet_of(body)
    o = owner_of(body)
    n, m = len(configs(body)), len(params(body))
    full = "{}.{}".format(o.Name, PROP)
    o.setExpression(PROP + ".Enum", "{}.cells[<<A{}:A{}>>]".format(sh.Name, FIRST_ROW, FIRST_ROW + max(n, 1) - 1))
    o.touch()
    body.Document.recompute()  # 先让选项生效，再绑当前行（FreeCAD 配置表对话框也是这个顺序）
    for k in list(sh.ExpressionEngine):
        if k[0].startswith(".cells.Bind."):
            sh.setExpression(k[0], None)
    sh.set("A1", "=hiddenref({}.String)".format(full))
    if m:
        last = _col(m)
        parts = ", ".join("<<{}>> + str(hiddenref({}) + {})".format(_col(c), full, FIRST_ROW) for c in (1, m))
        sh.setExpression(".cells.Bind.B1.{}1".format(last), "tuple(.cells, {})".format(parts))
    body.Document.recompute()


def setup(body, first="Default"):
    """建配置表、加 Configuration 属性（已经有了就直接返回表）。"""
    sh = sheet_of(body)
    if sh is not None:
        return sh
    doc = body.Document
    o = owner_of(body)
    sh = doc.addObject("Spreadsheet::Sheet", SHEET)
    sh.Label = tr("配置表", "Configurations")
    sh.addProperty("App::PropertyString", "WQConfigOwner", "WenQuest", "")
    sh.WQConfigOwner = o.Name
    sh.set("A{}".format(HEADER_ROW), tr("配置", "Configuration"))
    sh.set("A{}".format(FIRST_ROW), first)
    if PROP not in o.PropertiesList:
        o.addProperty("App::PropertyEnumeration", PROP, "WenQuest", tr("当前配置", "Active configuration"))
    o.setPropertyStatus(PROP, "CopyOnChange")
    doc.recompute()
    _rebind(body)
    return sh


def _value_of(obj, prop):
    v = getattr(obj, prop)
    if isinstance(v, bool):
        return "1" if v else "0"
    if hasattr(v, "Value"):
        return repr(float(v.Value))
    return repr(float(v))


def add_param(body, obj, prop):
    """让配置管 obj.prop：加一列，各配置先填现在的值；属性改成指向当前行。"""
    sh = setup(body)
    path = "{}.{}".format(obj.Name, prop)
    if path in params(body):
        return path
    c = len(params(body)) + 1
    col = _col(c)
    val = _value_of(obj, prop)
    sh.set("{}{}".format(col, HEADER_ROW), path)
    for r in range(FIRST_ROW, FIRST_ROW + len(configs(body))):
        sh.set("{}{}".format(col, r), val)
    sh.setAlias("{}1".format(col), _alias(path))
    _rebind(body)
    obj.setExpression(prop, "{}.{}".format(sh.Name, _alias(path)))
    body.Document.recompute()
    return path


def add_suppression(body, feature):
    return add_param(body, feature, "Suppressed")


def add_config(body, name, copy_from=None):
    """新配置：一行，值从 copy_from（缺省当前配置）抄过来。"""
    sh = setup(body)
    names = configs(body)
    if name in names:
        raise ValueError(tr("已经有这个配置名", "configuration exists"))
    src = names.index(copy_from or active(body) or names[0])
    r = FIRST_ROW + len(names)
    sh.set("A{}".format(r), name)
    for c in range(1, len(params(body)) + 1):
        sh.set("{}{}".format(_col(c), r), _cell(sh, "{}{}".format(_col(c), FIRST_ROW + src)))
    _rebind(body)
    return name


def rename_config(body, old, new):
    sh = sheet_of(body)
    names = configs(body)
    if new in names:
        raise ValueError(tr("已经有这个配置名", "configuration exists"))
    was = active(body)
    sh.set("A{}".format(FIRST_ROW + names.index(old)), new)
    _rebind(body)
    if was == old:
        activate(body, new)


def delete_config(body, name):
    sh = sheet_of(body)
    names = configs(body)
    if len(names) <= 1:
        raise ValueError(tr("至少要留一个配置", "keep at least one configuration"))
    i = names.index(name)
    m = len(params(body))
    keep = active(body) if active(body) != name else names[0 if i else 1]
    for r in range(FIRST_ROW + i, FIRST_ROW + len(names) - 1):
        for c in range(0, m + 1):
            sh.set("{}{}".format(_col(c), r), _cell(sh, "{}{}".format(_col(c), r + 1)))
    for c in range(0, m + 1):
        sh.set("{}{}".format(_col(c), FIRST_ROW + len(names) - 1), "")
    _rebind(body)
    activate(body, keep)


def set_value(body, config, path, value):
    sh = sheet_of(body)
    r = FIRST_ROW + configs(body).index(config)
    c = params(body).index(path) + 1
    sh.set("{}{}".format(_col(c), r), repr(float(value)))
    body.Document.recompute()


def value(body, config, path):
    sh = sheet_of(body)
    r = FIRST_ROW + configs(body).index(config)
    c = params(body).index(path) + 1
    return float(_cell(sh, "{}{}".format(_col(c), r)))


def activate(body, name):
    o = owner_of(body)
    setattr(o, PROP, name)
    body.Document.recompute()


# ---------------------------------------------------------------- 装配：实例选配置
def config_of_link(link):
    return getattr(link, PROP, None) if PROP in link.PropertiesList else None


def set_link_config(link, name):
    """装配里的一个实例用某个配置（打开“各自带参数”）。"""
    link.LinkCopyOnChange = "Enabled"
    link.Document.recompute()
    if PROP not in link.PropertiesList:
        raise ValueError(tr("这个零件没有配置", "this part has no configurations"))
    setattr(link, PROP, name)
    link.Document.recompute()


def source_of(link):
    """实例的原零件（各自带参数时，链接指向副本；原件在 LinkCopyOnChangeSource）。"""
    src = getattr(link, "LinkCopyOnChangeSource", None)
    if src is not None:
        return src
    return link.getLinkedObject(True) if hasattr(link, "getLinkedObject") else link


# ---------------------------------------------------------------- 界面：配置管理器
_LAST_MANAGER = None


class ConfigurationManager:
    """配置管理器（模型树旁边一页）：上面是配置列表（双击切换），下面是表（行 = 被管的尺寸和压缩状态，
    列 = 配置），可以直接改值；按钮：新建、改名、删除、把选中的特征的尺寸 / 压缩状态加进来。"""

    def __init__(self, body):
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        import FreeCADGui as Gui

        global _LAST_MANAGER
        self.body = body
        self.dock = QtWidgets.QDockWidget(tr("配置管理器", "ConfigurationManager"), Gui.getMainWindow())
        self.dock.setObjectName("WQ_ConfigurationManager")
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        self.list = QtWidgets.QListWidget()
        self.list.setObjectName("WQ_ConfigList")
        lay.addWidget(self.list)
        row = QtWidgets.QHBoxLayout()
        self.btn_new = QtWidgets.QPushButton(tr("新建", "Add"))
        self.btn_ren = QtWidgets.QPushButton(tr("改名", "Rename"))
        self.btn_del = QtWidgets.QPushButton(tr("删除", "Delete"))
        for b in (self.btn_new, self.btn_ren, self.btn_del):
            row.addWidget(b)
        lay.addLayout(row)
        row2 = QtWidgets.QHBoxLayout()
        self.btn_dim = QtWidgets.QPushButton(tr("加选中特征的尺寸", "Add dimensions of selection"))
        self.btn_sup = QtWidgets.QPushButton(tr("加选中特征的压缩状态", "Add suppression of selection"))
        row2.addWidget(self.btn_dim)
        row2.addWidget(self.btn_sup)
        lay.addLayout(row2)
        self.table = QtWidgets.QTableWidget()
        self.table.setObjectName("WQ_ConfigTable")
        lay.addWidget(self.table)
        self.dock.setWidget(w)
        mw = Gui.getMainWindow()
        from PySide import QtCore

        mw.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self.dock)
        for d in mw.findChildren(QtWidgets.QDockWidget):  # 和模型树叠在一起
            if d is not self.dock and d.objectName() in ("Combo View", "Model", "Tree view"):
                mw.tabifyDockWidget(d, self.dock)
                break
        self.dock.show()
        self.dock.raise_()
        self.list.itemDoubleClicked.connect(lambda it: self.activate(it.text()))
        self.btn_new.clicked.connect(self._new)
        self.btn_ren.clicked.connect(self._rename)
        self.btn_del.clicked.connect(self._delete)
        self.btn_dim.clicked.connect(self.add_selected_dimensions)
        self.btn_sup.clicked.connect(self.add_selected_suppression)
        self.table.itemChanged.connect(self._edited)
        _LAST_MANAGER = self
        setup(body)
        self.refresh()

    def refresh(self):
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        self._filling = True
        self.list.clear()
        cur = active(self.body)
        for n in configs(self.body):
            it = QtWidgets.QListWidgetItem(n)
            if n == cur:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.list.addItem(it)
        ps, cs = params(self.body), configs(self.body)
        self.table.setRowCount(len(ps))
        self.table.setColumnCount(len(cs))
        self.table.setVerticalHeaderLabels(ps)
        self.table.setHorizontalHeaderLabels(cs)
        for i, p in enumerate(ps):
            for j, c in enumerate(cs):
                self.table.setItem(i, j, QtWidgets.QTableWidgetItem("{:g}".format(value(self.body, c, p))))
        self._filling = False

    def activate(self, name):
        activate(self.body, name)
        self.refresh()

    def _edited(self, item):
        if getattr(self, "_filling", False):
            return
        try:
            v = float(item.text())
        except ValueError:
            self.refresh()
            return
        set_value(self.body, configs(self.body)[item.column()], params(self.body)[item.row()], v)

    def _ask_name(self, title, default=""):
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        text, ok = QtWidgets.QInputDialog.getText(self.dock, title, tr("配置名", "Name"), text=default)
        return text.strip() if ok and text.strip() else None

    def _new(self):
        n = self._ask_name(tr("新建配置", "Add Configuration"))
        if n:
            add_config(self.body, n)
            self.refresh()

    def _rename(self):
        it = self.list.currentItem()
        if it is None:
            return
        n = self._ask_name(tr("改名", "Rename"), it.text())
        if n:
            rename_config(self.body, it.text(), n)
            self.refresh()

    def _delete(self):
        it = self.list.currentItem()
        if it is not None:
            delete_config(self.body, it.text())
            self.refresh()

    def add_selected_dimensions(self):
        """选中的特征：长度、角度类的属性都加进来（零件设计特征的尺寸）。"""
        import FreeCADGui as Gui

        for o in Gui.Selection.getSelection():
            for p in o.PropertiesList:
                t = o.getTypeIdOfProperty(p)
                if t in ("App::PropertyLength", "App::PropertyDistance", "App::PropertyAngle") and \
                        o.getGroupOfProperty(p) not in ("Base", "Attachment") and not o.getEditorMode(p):
                    add_param(self.body, o, p)
        self.refresh()

    def add_selected_suppression(self):
        import FreeCADGui as Gui

        for o in Gui.Selection.getSelection():
            if "Suppressed" in o.PropertiesList:
                add_suppression(self.body, o)
        self.refresh()


class ConfigurationManagerCommand:
    def GetResources(self):
        return {"MenuText": tr("配置管理器", "ConfigurationManager"),
                "ToolTip": tr("同一个零件存多套尺寸和压缩状态，双击切换", "Several sets of dimensions in one part")}

    def IsActive(self):
        from . import pdfeature

        return pdfeature.active_body() is not None

    def Activated(self):
        from . import pdfeature

        ConfigurationManager(pdfeature.active_body())


class ComponentConfigurationCommand:
    """装配里选一个零件实例：选它用哪个配置。"""

    def GetResources(self):
        return {"MenuText": tr("零部件配置", "Component Configuration"),
                "ToolTip": tr("选装配里的一个零件，选它用哪个配置（同一零件的不同实例可以用不同配置）",
                              "Pick the configuration of the selected component")}

    def _link(self):
        import FreeCADGui as Gui

        for s in Gui.Selection.getSelectionEx("", 0):
            for sub in s.SubElementNames or [""]:
                name = sub.split(".")[0] if sub else ""
                o = s.Object.Document.getObject(name) if name else s.Object
                if o is not None and o.TypeId == "App::Link":
                    return o
        return None

    def IsActive(self):
        return self._link() is not None

    def Activated(self):
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        import FreeCADGui as Gui

        link = self._link()
        src = source_of(link)
        names = []
        for o in [src] + list(getattr(src, "OutListRecursive", [])):
            if PROP in o.PropertiesList:
                names = o.getEnumerationsOfProperty(PROP)
                break
        if not names:
            return
        name, ok = QtWidgets.QInputDialog.getItem(Gui.getMainWindow(), tr("零部件配置", "Component Configuration"),
                                                  link.Label, names, 0, False)
        if ok:
            set_link_config(link, name)
