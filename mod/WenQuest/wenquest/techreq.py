"""技术要求命令（细则-对标SW-27 第 5 项）：勾选常用条目、改数值，自动编号放到标题栏左边。再点一次改原来那条。

条目里的数值都能在对话框里改；缺省值只是常用写法，不代表这个零件就该这么定。
"""

import json

from .i18n import tr

PROP = "WQTechReq"
# 键, 中文, 英文, 缺省勾选
ITEMS = [
    ("size_tol", "未注尺寸公差按 GB/T 1804-m。", "Untoleranced dimensions to GB/T 1804-m.", True),
    ("geo_tol", "未注几何公差按 GB/T 1184-K。", "General geometrical tolerances to GB/T 1184-K.", True),
    ("chamfer", "未注倒角 C0.5。", "Unspecified chamfers C0.5.", True),
    ("fillet", "未注圆角 R0.5。", "Unspecified fillets R0.5.", False),
    ("deburr", "去除毛刺，锐边倒钝。", "Remove burrs, break sharp edges.", True),
    ("qt", "调质处理 220～250 HBW。", "Quench and temper to 220-250 HBW.", False),
    ("harden", "表面淬火 48～53 HRC。", "Surface harden to 48-53 HRC.", False),
    ("carburize", "渗碳淬火，有效硬化层深 0.8～1.2，表面 58～62 HRC。",
     "Carburize and harden, case depth 0.8-1.2, surface 58-62 HRC.", False),
    ("blacken", "表面发蓝处理。", "Black oxide finish.", False),
    ("cast_age", "铸件须经时效处理。", "Castings shall be stress relieved.", False),
    ("cast_defect", "铸件不得有气孔、砂眼、裂纹等缺陷。", "Castings shall be free of blowholes, sand holes and cracks.", False),
    ("cast_radius", "未注铸造圆角 R3～R5。", "Unspecified cast fillets R3-R5.", False),
    ("paint", "非加工表面涂防锈漆。", "Paint unmachined surfaces with anti-rust primer.", False),
    ("clean", "装配前所有零件清洗干净。", "Clean all parts before assembly.", False),
    ("turn", "装配后转动灵活，无卡滞。", "After assembly the mechanism shall turn freely.", False),
    ("grease", "轴承装配时加注润滑脂。", "Grease the bearings on assembly.", False),
]
KEYS = [i[0] for i in ITEMS]
TEXT_SIZE = 3.5
GAP = 5.0


def defaults():
    return {k: tr(zh, en) for k, zh, en, _on in ITEMS}


def lines(texts):
    """编号后的各行。只有一条时不编号。"""
    texts = [t.strip().replace("⌀", "Ø") for t in texts if t and t.strip()]
    if len(texts) == 1:
        return [tr("技术要求", "Technical requirements"), texts[0]]
    return [tr("技术要求", "Technical requirements")] + ["{}. {}".format(i, t) for i, t in enumerate(texts, 1)]


def find(page):
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewAnnotation" and PROP in o.PropertiesList:
            return o
    return None


def width(text):
    """最长一行大约多宽（图纸 mm）：汉字 1.35 个字高，西文约一半。"""
    return max(sum(1.0 if ord(c) > 255 else 0.55 for c in t) for t in text) * TEXT_SIZE * 1.35


def _place(page, note):
    """放在标题栏左边、下边和标题栏对齐；左边不够宽（A4 竖放）就放到标题栏上面。"""
    from . import gbsheets

    n = len(note.Text)
    h = n * TEXT_SIZE * 1.6
    w = width(note.Text)
    W, H = float(page.PageWidth), float(page.PageHeight)
    left, right, bottom = 10.0, W - 10.0 - gbsheets.TB_W, 10.0
    try:
        import os

        name = os.path.basename(page.Template.Template)
        size, land, bind = name.split("_")[1], "_Landscape_" in name, name.endswith("_Binding.svg")
        g = gbsheets.geometry(size, land, bind)
        left = g["frame"][0]
        right = g["titleblock"][0]
        bottom = H - (g["frame"][1] + g["frame"][3])
    except Exception:
        pass
    if right - left - 2 * GAP >= w:
        note.X, note.Y = right - GAP - w / 2, bottom + GAP + h / 2
    else:
        note.X, note.Y = left + GAP + w / 2, bottom + gbsheets.TB_H + GAP + h / 2


def put(page, texts, state=None):
    """放（或改）技术要求。返回注释对象；一条都没有就删掉原来的，返回 None。"""
    from . import fonts

    doc = page.Document
    note = find(page)
    body = lines(texts)
    if len(body) == 1:
        if note is not None:
            doc.removeObject(note.Name)
            doc.recompute()
        return None
    new = note is None
    if new:
        note = doc.addObject("TechDraw::DrawViewAnnotation", "TechReq")
        note.Label = body[0]
        note.addProperty("App::PropertyString", PROP, "WenQuest", tr("技术要求的勾选记录", "Technical requirement choices"))
        note.setEditorMode(PROP, 2)
        page.addView(note)
    note.Text = body
    note.TextSize = TEXT_SIZE
    note.Font = fonts.cjk_font("".join(body)) or note.Font
    setattr(note, PROP, json.dumps(state or {}, ensure_ascii=False))
    if new:
        _place(page, note)
    doc.recompute()
    return note


class TechReqDialog:
    def __init__(self, page):
        import FreeCADGui as Gui

        try:
            from PySide import QtWidgets
        except ImportError:
            from PySide import QtGui as QtWidgets

        self.page = page
        note = find(page)
        try:
            old = json.loads(getattr(note, PROP)) if note is not None else {}
        except ValueError:
            old = {}
        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_TechReqDialog")
        d.setWindowTitle(tr("技术要求", "Technical Requirements"))
        d.resize(520, 640)
        lay = QtWidgets.QVBoxLayout(d)
        lay.addWidget(QtWidgets.QLabel(tr("勾选要写的条目，文字和数值可以直接改：", "Tick the items; the wording and values can be edited:")))
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        inner = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(inner)
        texts = defaults()
        texts.update(old.get("text", {}))
        self.rows = {}
        for i, (key, _zh, _en, on) in enumerate(ITEMS):
            box, edit = QtWidgets.QCheckBox(), QtWidgets.QLineEdit(texts[key])
            box.setChecked(key in old["on"] if "on" in old else on)
            grid.addWidget(box, i, 0)
            grid.addWidget(edit, i, 1)
            self.rows[key] = (box, edit)
        area.setWidget(inner)
        lay.addWidget(area)
        lay.addWidget(QtWidgets.QLabel(tr("其他要求（一行一条）：", "Other requirements, one per line:")))
        self.extra = QtWidgets.QPlainTextEdit(old.get("extra", ""))
        self.extra.setMaximumHeight(90)
        lay.addWidget(self.extra)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("确定", "OK"))
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lay.addWidget(bb)

    def values(self):
        """(各条文字, 勾选记录)"""
        on = [k for k in KEYS if self.rows[k][0].isChecked()]
        extra = self.extra.toPlainText()
        std = defaults()
        text = {k: self.rows[k][1].text() for k in KEYS if self.rows[k][1].text() != std[k]}
        return [self.rows[k][1].text() for k in on] + extra.split("\n"), {"on": on, "text": text, "extra": extra}


class TechReqCommand:
    def GetResources(self):
        return {"MenuText": tr("技术要求", "Technical Requirements"),
                "ToolTip": tr("勾选常用条目（未注公差、倒角、热处理、铸件……），自动编号放到标题栏左边；再点一次修改",
                              "Tick common notes (general tolerances, chamfers, heat treatment, castings); they are "
                              "numbered and placed beside the title block. Run again to edit"),
                "Pixmap": "TechDraw_Annotation"}

    def IsActive(self):
        from . import drawing

        return drawing.active_page() is not None

    def Activated(self):
        from . import drawing

        page = drawing.active_page()
        if page is None:
            return None
        dlg = TechReqDialog(page)

        def done(result):
            if result:
                doc = page.Document
                doc.openTransaction(tr("技术要求", "Technical Requirements"))
                put(page, *dlg.values())
                doc.commitTransaction()

        dlg.dlg.finished.connect(done)
        dlg.dlg.open()
        return dlg
