"""“新建”对话框（细则 1.10，SolidWorks 的“新建 SOLIDWORKS 文件”）：零件 / 装配体 / 工程图。

- 零件：新文档，建好实体（Body，带原点）并设为当前实体
- 装配体：新文档，建好装配
- 工程图：在当前文档里加一张图纸（没有文档就新建），模板缺省 A3：中文界面国标、英文界面 ISO；可选 20 张国标图、10 张 ISO 图纸
Ctrl+N 打开本对话框（SolidWorks 的用法）；原来的“新建空文档”仍在文件菜单里。
"""

import os

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtGui

try:
    from PySide import QtWidgets
except ImportError:
    QtWidgets = QtGui

from . import gbsheets, isosheets
from .i18n import tr

TECHDRAW_FILES = "User parameter:BaseApp/Preferences/Mod/TechDraw/Files"


def _count(prefix):
    n = 1
    names = {FreeCAD.getDocument(d).Label for d in FreeCAD.listDocuments()}
    while "{}{}".format(prefix, n) in names:
        n += 1
    return "{}{}".format(prefix, n)


def new_part():
    doc = FreeCAD.newDocument()
    doc.Label = _count(tr("零件", "Part"))
    body = doc.addObject("PartDesign::Body", "Body")
    doc.recompute()
    try:
        Gui.ActiveDocument.ActiveView.setActiveObject("pdbody", body)
        Gui.ActiveDocument.ActiveView.viewIsometric()
    except Exception:
        pass
    return doc


def new_assembly():
    doc = FreeCAD.newDocument()
    doc.Label = _count(tr("装配体", "Assembly"))
    Gui.runCommand("Assembly_CreateAssembly")
    return doc


def template_choices():
    """[(显示名, 文件名)]。中文界面先列国标、英文界面先列 ISO，缺省那张排第一；两种都能选。"""
    out = []
    for size in isosheets.SIZES:
        for third in (False, True):
            out.append(("ISO {} {}".format(size, tr("第三角（英文）", "third angle") if third else tr("第一角（英文）", "first angle")),
                        isosheets.name(size, third)))
    for size in gbsheets.SIZES:
        for land in (True, False):
            for bind in (False, True):
                f = gbsheets.name(size, land, bind)
                text = "GB {} {} {}{}".format(size, tr("横放", "landscape") if land else tr("竖放", "portrait"),
                                            tr("留装订边", "with binding margin") if bind else tr("不留装订边", "no binding margin"),
                                              tr("", " (Chinese)"))
                out.append((text, f))
    best = gbsheets.default_name()
    out.sort(key=lambda t: (t[1] != best, t[1][:3] != best[:3]))
    return out


def new_drawing(template=None, doc=None):
    """加一张工程图图纸。返回 (文档, 图纸)。"""
    doc = doc or FreeCAD.ActiveDocument
    if doc is None:
        doc = FreeCAD.newDocument()
        doc.Label = _count(tr("工程图", "Drawing"))
    if FreeCAD.GuiUp:
        from . import fonts

        fonts.map_svg_fonts()         # 标题栏模板写的一串备用字体，先告诉 Qt 是哪一种
    page = doc.addObject("TechDraw::DrawPage", "Page")
    page.Label = tr("图纸", "Sheet")
    tmpl = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
    page.Template = tmpl  # 先挂到图纸上再读模板：自动填写“第几张”时要找得到所在图纸（否则填 0）
    tmpl.Template = gbsheets.path(template)
    if "ThirdAngle" in os.path.basename(tmpl.Template):
        page.ProjectionType = "Third angle"
    doc.recompute()
    _gb_fields(tmpl)
    _sheet_count(doc)
    try:
        page.ViewObject.show()
        _activate_page(page)
    except Exception:
        pass
    return doc, page


def _gb_fields(tmpl):
    """国标标题栏里的日期写成 2026-12-03（FreeCAD 缺省跟系统写法，如 3 Dec 2026）；“共 张 第 张”补齐。"""
    import datetime

    try:
        et = dict(tmpl.EditableTexts)
    except Exception:
        return
    if "designer_date" in et:
        et["designer_date"] = datetime.date.today().isoformat()
    for f in ("sheet_count", "sheet_number"):
        if f in et and not et[f].strip().isdigit():
            et[f] = "1"
    if "language_code" in et and not et["language_code"].strip():
        et["language_code"] = "en"
    tmpl.EditableTexts = et


def _sheet_count(doc):
    """加了一张图纸：前面几张“共 几 张”也跟着改（只改还等于原来张数的，手填成别的不动）。"""
    ts = [o.Template for o in doc.Objects if o.TypeId == "TechDraw::DrawPage" and o.Template is not None]
    for t in ts[:-1]:
        et = dict(getattr(t, "EditableTexts", {}))
        if et.get("sheet_count", "").strip() == str(len(ts) - 1):
            et["sheet_count"] = str(len(ts))
            t.EditableTexts = et


def _activate_page(page):
    """把这张图纸的窗口切到前面（开始页等别的标签页可能还在前面）。"""
    mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    if mdi is None:
        return False
    for sub in reversed(mdi.subWindowList()):
        w = sub.widget()
        if w is not None and "TechDraw" in w.metaObject().className() and page.Label in sub.windowTitle():
            mdi.setActiveSubWindow(sub)
            return True
    return False


def set_default_template():
    """“新建图纸”（TechDraw_PageDefault）缺省用问渠的 A3（中文界面国标、英文界面 ISO）：参数里没设、或设的是本模块的模板时才改。"""
    p = FreeCAD.ParamGet(TECHDRAW_FILES)
    cur = p.GetString("TemplateFile", "")
    if not cur or (os.sep + "WenQuest" + os.sep) in cur.replace("/", os.sep) or not os.path.exists(cur):
        p.SetString("TemplateFile", gbsheets.path())
        return True
    return False


class NewDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent or Gui.getMainWindow())
        self.setObjectName("WQ_NewDialog")
        self.setWindowTitle(tr("新建问渠 CAD 文件", "New WenQuest CAD Document"))
        self.choice = None
        v = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        self.buttons = {}
        for key, zh, en, icon_cmd in [("part", "零件", "Part", "PartDesign_Body"),
                                      ("assembly", "装配体", "Assembly", "Assembly_CreateAssembly"),
                                      ("drawing", "工程图", "Drawing", "TechDraw_PageDefault")]:
            b = QtWidgets.QToolButton()
            b.setObjectName("new_" + key)
            b.setText(tr(zh, en))
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QtCore.QSize(48, 48))
            b.setMinimumSize(110, 96)
            try:
                b.setIcon(Gui.Command.get(icon_cmd).getAction()[0].icon())
            except Exception:
                pass
            b.clicked.connect(lambda checked=False, k=key: self._pick(k))
            b.setProperty("wq_kind", key)
            row.addWidget(b)
            self.buttons[key] = b
        v.addLayout(row)
        self.template = QtWidgets.QComboBox()
        self.template.setObjectName("template")
        for text, f in template_choices():
            self.template.addItem(text, f)
        self.tlabel = QtWidgets.QLabel(tr("图纸模板：", "Sheet template:"))
        h = QtWidgets.QHBoxLayout()
        h.addWidget(self.tlabel)
        h.addWidget(self.template, 1)
        v.addLayout(h)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("确定", "OK"))  # Qt 自带的按钮字没有中文翻译
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        v.addWidget(box)
        self.buttons["part"].setChecked(True)
        self._pick("part")

    def _pick(self, key):
        self.choice = key
        on = key == "drawing"
        self.template.setEnabled(on)
        self.tlabel.setEnabled(on)

    def accept(self):
        super().accept()
        QtCore.QTimer.singleShot(0, self.create)

    def create(self):
        if self.choice == "part":
            return new_part()
        if self.choice == "assembly":
            return new_assembly()
        return new_drawing(self.template.currentData())


class NewCommand:
    def GetResources(self):
        return {"MenuText": tr("新建…", "New…"),
                "ToolTip": tr("新建零件、装配体或工程图（国标或 ISO 图纸）", "New part, assembly or drawing (ISO or GB sheets)"),
                "Pixmap": "document-new"}

    def IsActive(self):
        return True

    def Activated(self):
        dlg = NewDialog()
        dlg.open()
        return dlg
