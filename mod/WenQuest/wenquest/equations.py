"""方程式与全局变量（细则-对标SW-16，对标表 4.3；SolidWorks 的“方程式、整体变量及尺寸”窗口）。

存在 FreeCAD 自己的机制里：
- 全局变量 = 文档里一个变量集（App::VarSet，名 GlobalVariables、标签“全局变量”），每个变量是它的一个属性；
  公式里写 GlobalVariables.D（或标签写法 <<全局变量>>.D）。
- 方程式 = 各对象属性上的表达式（ExpressionEngine）。
窗口把两样集中列出来，能加、改、删；改完整个文档重算。官方 FreeCAD 打开文件照样能用。
"""

import FreeCAD

from .i18n import tr

VARSET = "GlobalVariables"


def varset(doc, create=False):
    o = doc.getObject(VARSET)
    if o is None and create:
        o = doc.addObject("App::VarSet", VARSET)
        o.Label = tr("全局变量", "Global Variables")
    return o


def _own_props(vs):
    return [p for p in vs.PropertiesList if vs.getGroupOfProperty(p) == "Variables"]


def variables(doc):
    """{名: 值}（数值，长度按 mm、角度按 °）。"""
    vs = varset(doc)
    if vs is None:
        return {}
    out = {}
    for p in _own_props(vs):
        v = getattr(vs, p)
        out[p] = float(v.Value) if hasattr(v, "Value") else float(v)
    return out


def set_variable(doc, name, value, unit="Length"):
    """加或改一个全局变量。unit：Length（mm）、Angle（°）或 Float（无量纲）。"""
    if not name.isidentifier():
        raise ValueError(tr("变量名只能用字母、数字、下划线，不能以数字开头", "invalid variable name"))
    vs = varset(doc, True)
    if name not in vs.PropertiesList:
        # 长度用 Distance（允许负值）
        typ = {"Length": "App::PropertyDistance", "Angle": "App::PropertyAngle"}.get(unit, "App::PropertyFloat")
        vs.addProperty(typ, name, "Variables", tr("全局变量", "Global variable"))
    setattr(vs, name, value)
    doc.recompute()


def delete_variable(doc, name):
    vs = varset(doc)
    users = [e for e in equations(doc) if (VARSET + "." + name) in e[2]]
    if users:
        raise ValueError(tr("还有方程式在用这个变量：", "still used by: ") +
                         ", ".join("{}.{}".format(o.Label, p) for o, p, _e, _v in users))
    vs.removeProperty(name)
    doc.recompute()


def _value(obj, prop):
    try:
        v = obj.getPropertyByName(prop.split(".")[0])
    except Exception:
        return None
    if hasattr(v, "Value"):
        return float(v.Value)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    return None


def equations(doc):
    """[(对象, 属性, 公式, 现在的值)]：文档里所有带公式的数值属性（配置表、变量集自己的绑定不算）。"""
    out = []
    for o in doc.Objects:
        if o.TypeId in ("Spreadsheet::Sheet",) or o.Name == VARSET:
            continue
        for prop, expr in getattr(o, "ExpressionEngine", []) or []:
            if prop.startswith(".") or prop.endswith(".Enum"):
                continue
            out.append((o, prop, expr, _value(o, prop)))
    return out


def set_equation(obj, prop, expr):
    """给 obj.prop 设公式（空串 = 删掉公式、保留现在的值）。"""
    obj.setExpression(prop, expr or None)
    obj.Document.recompute()
    if expr and obj.isValid() is False:
        raise ValueError(tr("重算出错：", "recompute failed: ") + obj.Label)


# ---------------------------------------------------------------- 界面
def _W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


class EquationsDialog:
    def __init__(self, doc):
        import FreeCADGui as Gui

        W = _W()
        self.doc = doc
        self.dlg = W.QDialog(Gui.getMainWindow())
        self.dlg.setWindowTitle(tr("方程式、全局变量", "Equations and Global Variables"))
        self.dlg.resize(760, 460)
        lay = W.QVBoxLayout(self.dlg)
        lay.addWidget(W.QLabel(tr("全局变量（公式里写 GlobalVariables.名字）", "Global variables (use GlobalVariables.Name)")))
        self.vars = W.QTableWidget(0, 2)
        self.vars.setHorizontalHeaderLabels([tr("名称", "Name"), tr("值", "Value")])
        lay.addWidget(self.vars)
        r1 = W.QHBoxLayout()
        self.b_addvar = W.QPushButton(tr("添加变量", "Add Variable"))
        self.b_delvar = W.QPushButton(tr("删除变量", "Delete Variable"))
        r1.addWidget(self.b_addvar)
        r1.addWidget(self.b_delvar)
        r1.addStretch(1)
        lay.addLayout(r1)
        lay.addWidget(W.QLabel(tr("方程式（尺寸 = 公式）", "Equations (dimension = formula)")))
        self.eqs = W.QTableWidget(0, 3)
        self.eqs.setHorizontalHeaderLabels([tr("尺寸", "Dimension"), tr("公式", "Formula"), tr("值", "Value")])
        lay.addWidget(self.eqs)
        r2 = W.QHBoxLayout()
        self.b_close = W.QPushButton(tr("关闭", "Close"))
        r2.addStretch(1)
        r2.addWidget(self.b_close)
        lay.addLayout(r2)
        self.b_addvar.clicked.connect(self._add_var)
        self.b_delvar.clicked.connect(self._del_var)
        self.b_close.clicked.connect(self.dlg.accept)
        self.vars.itemChanged.connect(self._var_edited)
        self.eqs.itemChanged.connect(self._eq_edited)
        self._filling = False
        self.refresh()

    def _refresh_later(self):
        """改格子的信号里不能当场重建表格：正在发信号的格子会被删掉，程序崩（12-09 CI 段错误）。等信号处理完再重建。"""
        from PySide import QtCore

        QtCore.QTimer.singleShot(0, self.refresh)

    def refresh(self):
        W = _W()
        self._filling = True
        vs = variables(self.doc)
        self.var_names = sorted(vs)
        self.vars.setRowCount(len(self.var_names))
        for i, n in enumerate(self.var_names):
            a = W.QTableWidgetItem(n)
            a.setFlags(a.flags() & ~_editable())
            self.vars.setItem(i, 0, a)
            self.vars.setItem(i, 1, W.QTableWidgetItem("{:.10g}".format(vs[n])))
        self.eq_rows = equations(self.doc)
        self.eqs.setRowCount(len(self.eq_rows))
        for i, (o, p, e, v) in enumerate(self.eq_rows):
            a = W.QTableWidgetItem("{}.{}".format(o.Label, p))
            a.setFlags(a.flags() & ~_editable())
            self.eqs.setItem(i, 0, a)
            self.eqs.setItem(i, 1, W.QTableWidgetItem(e))
            c = W.QTableWidgetItem("" if v is None else "{:.10g}".format(v))
            c.setFlags(c.flags() & ~_editable())
            self.eqs.setItem(i, 2, c)
        self._filling = False

    def _var_edited(self, item):
        if self._filling or item.column() != 1:
            return
        try:
            set_variable(self.doc, self.var_names[item.row()], float(item.text()))
        except Exception as e:      # noqa: BLE001
            FreeCAD.Console.PrintError("{}\n".format(e))
        self._refresh_later()

    def _eq_edited(self, item):
        if self._filling or item.column() != 1:
            return
        o, p, _e, _v = self.eq_rows[item.row()]
        try:
            set_equation(o, p, item.text().strip())
        except Exception as e:      # noqa: BLE001
            FreeCAD.Console.PrintError("{}\n".format(e))
        self._refresh_later()

    def _add_var(self):
        vals = ASK["var"](self.dlg)
        if vals:
            set_variable(self.doc, vals[0], vals[1])
            self.refresh()

    def _del_var(self):
        r = self.vars.currentRow()
        if 0 <= r < len(self.var_names):
            try:
                delete_variable(self.doc, self.var_names[r])
            except Exception as e:  # noqa: BLE001
                FreeCAD.Console.PrintError("{}\n".format(e))
            self.refresh()


def _editable():
    from PySide import QtCore

    return QtCore.Qt.ItemIsEditable


def _ask_var(parent):
    W = _W()
    name, ok = W.QInputDialog.getText(parent, tr("添加变量", "Add Variable"), tr("变量名：", "Name:"))
    if not ok or not name.strip():
        return None
    val, ok = W.QInputDialog.getDouble(parent, tr("添加变量", "Add Variable"), tr("值：", "Value:"), 0.0, -1e9, 1e9, 4)
    return (name.strip(), val) if ok else None


ASK = {"var": _ask_var}
LAST = None


class EquationsCommand:
    def GetResources(self):
        return {"MenuText": tr("方程式", "Equations"),
                "ToolTip": tr("全局变量和所有带公式的尺寸集中在一个窗口里：加、改、删，改完立刻重算",
                              "Global variables and all formula-driven dimensions in one place")}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        global LAST
        LAST = EquationsDialog(FreeCAD.ActiveDocument)
        LAST.dlg.show()
        return LAST
