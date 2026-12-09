"""设计表（细则-对标SW-16，对标表 4.2；SolidWorks 的 Design Table）。

第四轮的配置已经存在一张“配置表”里（configs.py：每行一个配置、每列一个被管的尺寸或压缩状态），这张表
本身就是设计表。这里补上 SolidWorks 设计表的用法：
- 一个窗口把整张表摊开（行 = 配置、列 = 尺寸 / 压缩），哪格都能直接改，改了零件立刻按当前配置重算；
- 导出 CSV（UTF-8 带 BOM，Excel 直接打开）、导入 CSV：表头第一格是“配置”，后面每列是“对象名.属性”
  （例如 Pad.Length、Pocket.Suppressed）；导入时表是准的——表里有、零件没有的配置就加，零件有、表里没有的就删，
  没管过的列就加进来管。压缩状态写 0 / 1。
"""

import csv
import io

import FreeCAD

from . import configs
from .i18n import tr


def table(body):
    """(表头, 行)：表头 = ['配置', 'Pad.Length', …]；行 = [[配置名, 值, …], …]（值是数字）。"""
    names, paths = configs.configs(body), configs.params(body)
    rows = [[n] + [configs.value(body, n, p) for p in paths] for n in names]
    return [tr("配置", "Configuration")] + paths, rows


def _num(s, path):
    s = (s or "").strip()
    try:
        return float(s)
    except ValueError:
        raise ValueError(tr("不是数：", "not a number: ") + "{} = {!r}".format(path, s))


def apply(body, header, rows):
    """按一张表设置配置：header = ['配置', 'Obj.Prop', …]，rows = [[配置名, 值, …], …]。表是准的。"""
    doc = body.Document
    if not rows:
        raise ValueError(tr("表里没有配置", "the table has no configurations"))
    paths = [h.strip() for h in header[1:]]
    names = [str(r[0]).strip() for r in rows]
    if len(set(names)) != len(names) or not all(names):
        raise ValueError(tr("配置名不能重复或为空", "configuration names must be unique and non-empty"))
    configs.setup(body, names[0])
    for p in paths:
        if p in configs.params(body):
            continue
        objname, _dot, prop = p.partition(".")
        obj = doc.getObject(objname)
        if obj is None or prop not in obj.PropertiesList:
            raise ValueError(tr("零件里没有这个属性：", "no such property: ") + p)
        configs.add_param(body, obj, prop)
    have = configs.configs(body)
    for n in names:
        if n not in have:
            configs.add_config(body, n, have[0])
    for n in list(configs.configs(body)):
        if n not in names:
            configs.delete_config(body, n)
    for r in rows:
        for p, v in zip(paths, r[1:]):
            configs.set_value(body, str(r[0]).strip(), p, _num(str(v), p))
    cur = configs.active(body)
    configs.activate(body, cur if cur in names else names[0])


def to_csv(body):
    header, rows = table(body)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow([r[0]] + ["{:.10g}".format(v) for v in r[1:]])
    return buf.getvalue()


def from_csv(body, text):
    text = text.lstrip("﻿")
    data = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if len(data) < 2:
        raise ValueError(tr("CSV 至少要表头和一行配置", "the CSV needs a header and at least one row"))
    apply(body, data[0], data[1:])


def export_csv(body, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(to_csv(body))
    return path


def import_csv(body, path):
    with open(path, encoding="utf-8-sig") as f:
        from_csv(body, f.read())


# ---------------------------------------------------------------- 界面
def _W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


class DesignTableDialog:
    """整张设计表：行 = 配置，列 = 尺寸 / 压缩；直接改格子；导出 / 导入 CSV。"""

    def __init__(self, body):
        import FreeCADGui as Gui

        W = _W()
        self.body = body
        self.dlg = W.QDialog(Gui.getMainWindow())
        self.dlg.setWindowTitle(tr("设计表", "Design Table"))
        self.dlg.resize(720, 360)
        lay = W.QVBoxLayout(self.dlg)
        self.info = W.QLabel(tr("每行一个配置，每列一个尺寸或压缩状态（0 / 1）；改了格子零件立刻按当前配置重算。",
                                "One row per configuration, one column per dimension or suppression state (0/1)."))
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.grid = W.QTableWidget()
        lay.addWidget(self.grid)
        row = W.QHBoxLayout()
        self.b_add = W.QPushButton(tr("添加配置", "Add Configuration"))
        self.b_export = W.QPushButton(tr("导出 CSV…", "Export CSV…"))
        self.b_import = W.QPushButton(tr("导入 CSV…", "Import CSV…"))
        self.b_close = W.QPushButton(tr("关闭", "Close"))
        for b in (self.b_add, self.b_export, self.b_import):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.b_close)
        lay.addLayout(row)
        self.b_add.clicked.connect(self._add)
        self.b_export.clicked.connect(self._export)
        self.b_import.clicked.connect(self._import)
        self.b_close.clicked.connect(self.dlg.accept)
        self.grid.itemChanged.connect(self._edited)
        self._filling = False
        self.refresh()

    def _refresh_later(self):
        """改格子的信号里不能当场重建表格：正在发信号的格子会被删掉，程序崩（12-09 CI 段错误）。等信号处理完再重建。"""
        from PySide import QtCore

        QtCore.QTimer.singleShot(0, self.refresh)

    def refresh(self):
        W = _W()
        self._filling = True
        header, rows = table(self.body)
        doc = self.body.Document
        labels = [header[0]]
        for p in header[1:]:
            o, _d, prop = p.partition(".")
            obj = doc.getObject(o)
            labels.append("{}.{}".format(obj.Label if obj else o, prop))
        self.grid.clear()
        self.grid.setColumnCount(len(header))
        self.grid.setRowCount(len(rows))
        self.grid.setHorizontalHeaderLabels(labels)
        for i, r in enumerate(rows):
            for j, v in enumerate(r):
                it = W.QTableWidgetItem(v if j == 0 else "{:.10g}".format(v))
                self.grid.setItem(i, j, it)
        self.paths = header[1:]
        self.names = [r[0] for r in rows]
        self._filling = False

    def _edited(self, item):
        if self._filling:
            return
        i, j = item.row(), item.column()
        try:
            if j == 0:
                configs.rename_config(self.body, self.names[i], item.text().strip())
            else:
                configs.set_value(self.body, self.names[i], self.paths[j - 1], _num(item.text(), self.paths[j - 1]))
                configs.activate(self.body, configs.active(self.body))
        except Exception as e:      # noqa: BLE001 — 写错了提示、还原
            FreeCAD.Console.PrintError("{}\n".format(e))
        self._refresh_later()

    def _add(self):
        W = _W()
        name, ok = W.QInputDialog.getText(self.dlg, tr("添加配置", "Add Configuration"), tr("配置名：", "Name:"))
        if ok and name.strip():
            configs.setup(self.body)
            configs.add_config(self.body, name.strip())
            self.refresh()

    def _export(self):
        path = ASK["save"](self.dlg)
        if path:
            export_csv(self.body, path)

    def _import(self):
        path = ASK["open"](self.dlg)
        if path:
            import_csv(self.body, path)
            self.refresh()


def _ask_save(parent):
    W = _W()
    p = W.QFileDialog.getSaveFileName(parent, tr("导出设计表", "Export Design Table"), "", "CSV (*.csv)")
    return p[0] if isinstance(p, tuple) else p


def _ask_open(parent):
    W = _W()
    p = W.QFileDialog.getOpenFileName(parent, tr("导入设计表", "Import Design Table"), "", "CSV (*.csv)")
    return p[0] if isinstance(p, tuple) else p


ASK = {"save": _ask_save, "open": _ask_open}
LAST = None


class DesignTableCommand:
    def GetResources(self):
        return {"MenuText": tr("设计表", "Design Table"),
                "ToolTip": tr("一张表管多个配置：每行一个配置、每列一个尺寸或压缩状态；能导出 / 导入 CSV（Excel 打开）",
                              "One table drives several configurations; export / import CSV")}

    def _body(self):
        from . import pdfeature

        return pdfeature.active_body()

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None and self._body() is not None

    def Activated(self):
        global LAST
        body = self._body()
        configs.setup(body)
        LAST = DesignTableDialog(body)
        LAST.dlg.show()
        return LAST
