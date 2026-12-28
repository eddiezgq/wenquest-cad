"""技术要求命令（细则-对标SW-27 第 5 项）：勾选常用条目、改数值，自动编号放到标题栏左边。再点一次改原来那条。

条目里的数值都能在对话框里改；缺省值只是常用写法，不代表这个零件就该这么定。
"""

import json
import re

from .i18n import lang, tr, using

PROP = "WQTechReq"
# 键, 中文, 英文, 缺省勾选
ITEMS = [
    ("size_tol", "未注尺寸公差按 GB/T 1804-m。", "General tolerances for sizes: ISO 2768-m.", True),
    # 英文那句缺省不勾：和 GB/T 1184-K 对应的 ISO 2768-2 已在 2021 年作废，代替它的 ISO 22081 没有 H、K、L 等级，数值要自己定
    ("geo_tol", "未注几何公差按 GB/T 1184-K。", "General geometrical tolerances ISO 22081: surface profile 0.2.", True),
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


OFF_IN_ENGLISH = ("geo_tol",)


def ticked(key, on):
    """缺省勾不勾（按图纸语言）。"""
    return on and not (key in OFF_IN_ENGLISH and lang() == "en")


def defaults():
    return {k: tr(zh, en) for k, zh, en, _on in ITEMS}


def lines(texts):
    """编号后的各行。只有一条时不编号。"""
    texts = [t.strip().replace("⌀", "Ø") for t in texts if t and t.strip()]
    if len(texts) == 1:
        return [tr("技术要求", "Technical requirements"), texts[0]]
    out = [tr("技术要求", "Technical requirements")]
    for i, t in enumerate(texts, 1):
        out += _wrap("{}. {}".format(i, t))
    return out


WRAP, WRAP_EN = 95.0, 160.0         # 一行最宽（图纸 mm），再长就折行


def _wrap(text):
    """太长的一条折成几行。汉字在哪里都能断（不让标点落到行首），英文在空格处断。"""
    out, line = [], ""
    limit = WRAP if any(ord(c) > 0x2E80 for c in text) else WRAP_EN
    for part in re.findall(r"（?[^\u2e80-\uffff\s]+\s*|\s+|（?[\u2e80-\uffff]", text):
        if line.strip() and width([line + part]) > limit and part not in "，。；：、）”":
            out.append(line.rstrip())
            line = ""
        line += part
    return out + [line.rstrip()]


def find(page):
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewAnnotation" and PROP in o.PropertiesList:
            return o
    return None


def width(text, size=TEXT_SIZE):
    """最长一行大约多宽（图纸 mm，对着 PDF 量，12-25）：仿宋汉字 1.35 个字高、西文 0.75；纯英文的 osifont 0.58，按 0.6。文字以注释的 X 为中心。"""
    wide = any(ord(c) > 0x2E80 for t in text for c in t)
    return max((sum(1.35 if ord(c) > 0x2E80 else (0.75 if wide else 0.6) for c in t) for t in text), default=0) * size


def height(text, size=TEXT_SIZE):
    """整块大约多高（图纸 mm）。行距对着 PDF 量：仿宋 1.86 个字高，纯英文的 osifont 2.23 个（12-25；原来都按 1.6，英文图最后一行压到图框）。"""
    return len(text) * size * (1.86 if any(ord(c) > 0x2E80 for t in text for c in t) else 2.23)


MARK = 12.0          # 对中符号伸进图框里的长度（ISO 图框 10 mm）加一点空


def _place(page, note):
    """放在标题栏左边、下边和标题栏对齐；左边不够宽（A4 竖放）就放到标题栏上面。不压图框下边中间的对中符号。"""
    from . import gbsheets

    h = height(note.Text)
    w = width(note.Text)
    W, H = float(page.PageWidth), float(page.PageHeight)
    left, right, bottom, th = 10.0, W - 10.0 - gbsheets.TB_W, 10.0, gbsheets.TB_H
    g = gbsheets.geometry_of(page)
    if g is not None:
        left, right, th = g["frame"][0], g["titleblock"][0], g["titleblock"][3]
        bottom = H - (g["frame"][1] + g["frame"][3])
    if right - left - 2 * GAP >= w:
        low = MARK if g is not None and right - GAP > W / 2 > right - GAP - w else GAP
        note.X, note.Y = right - GAP - w / 2, bottom + low + h / 2
    else:
        note.X, note.Y = left + GAP + w / 2, bottom + th + GAP + h / 2


def clear_of(page, obj, lines=(), still=False):
    """still：只让开不会动的（视图、标题栏上的粗糙度、表），视图上的尺寸、符号不管——它们随后来让它。
    注释、表压着别的字、表、视图或尺寸线（lines）时，换个空地方：左上角 → 右上角 → 压着的那几个上面。都不空就在全图找最近的空位；还没有就留在原处。"""
    from . import arrange, gbsheets

    doc = page.Document

    def taken():
        """别的字、表、视图占的框"""
        others = [b for o, b in arrange.text_boxes(page) if o != obj and not (still and arrange._owner_view(o) is not None)] + list(lines)
        for v in page.Views:
            for w in (v.Views if v.TypeId == "TechDraw::DrawProjGroup" else [v]):
                if w.isDerivedFrom("TechDraw::DrawViewPart"):
                    try:
                        others.append(arrange._view_box(w))
                    except Exception:                      # 视图还没算出边
                        pass
        return others

    def look():
        mine = next((b for o, b in arrange.text_boxes(page) if o == obj), None)
        return mine, [b for b in taken() if b and arrange._hit(mine, b)] if mine is not None else []

    mine, hit = look()
    if mine is None or not (hit or still):
        return
    home = float(obj.X), float(obj.Y)
    g = gbsheets.geometry_of(page)
    x0, y0, x1, y1 = (g["frame"][0], g["height"] - g["frame"][1] - g["frame"][3], g["frame"][0] + g["frame"][2], g["height"] - g["frame"][1]) if g \
        else (10.0, 10.0, float(page.PageWidth) - 10.0, float(page.PageHeight) - 10.0)
    up = max((b[3] for b in hit), default=0.0) + GAP - mine[1]
    for dx, dy in () if still else ((x0 + GAP - mine[0], y1 - GAP - mine[3]), (x1 - GAP - mine[2], y1 - GAP - mine[3]), (0.0, up)):
        obj.X, obj.Y = home[0] + dx, home[1] + dy
        doc.recompute()
        now, bad = look()
        if not bad and now[1] >= y0 and now[3] <= y1:
            return
    # 三个备选都不空：全图按 10 mm 一格找离原处最近、什么都不压的位置
    obj.X, obj.Y = home
    doc.recompute()
    mine, _hit = look()
    w, h = mine[2] - mine[0], mine[3] - mine[1]
    others = [b for b in taken() if b]
    spots = [(x0 + GAP + 10 * i, y0 + GAP + 10 * j) for i in range(int((x1 - x0 - 2 * GAP - w) // 10) + 1) for j in range(int((y1 - y0 - 2 * GAP - h) // 10) + 1)]
    free = [(x, y) for x, y in spots if not any(arrange._hit((x - 2, y - 2, x + w + 2, y + h + 2), b) for b in others)]
    if free:
        room = lambda q: min((max(b[0] - q[0] - w, q[0] - b[2], b[1] - q[1] - h, q[1] - b[3]) for b in others), default=0.0)
        if still:                                          # 离视图越远越好：空出来的地方留给尺寸
            x, y = max(free, key=lambda q: (round(min(room(q), 40.0)), q[0]))
        else:
            x, y = min(free, key=lambda q: (q[0] - mine[0]) ** 2 + (q[1] - mine[1]) ** 2)
        obj.X, obj.Y = home[0] + x - mine[0], home[1] + y - mine[1]
        doc.recompute()


def put(page, texts, state=None):
    """放（或改）技术要求。返回注释对象；一条都没有就删掉原来的，返回 None。"""
    from . import fonts

    doc = page.Document
    note = find(page)
    from . import gbsheets

    with using(gbsheets.page_lang(page)):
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
    if any(ord(c) > 0x2E80 for c in "".join(body)):          # 纯英文的用 ISO 工程字体（osifont），不套中文字体
        note.Font = fonts.cjk_font("".join(body)) or note.Font
    setattr(note, PROP, json.dumps(state or {}, ensure_ascii=False))
    if new:
        _place(page, note)
        doc.recompute()
        clear_of(page, note)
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
        from . import gbsheets

        self.lang = gbsheets.page_lang(page)            # 条目用图纸的语言：国标图中文，ISO 图英文
        with using(self.lang):
            texts = defaults()
            on_now = {k: ticked(k, on) for k, _zh, _en, on in ITEMS}
        texts.update(old.get("text", {}))
        self.rows = {}
        for i, (key, _zh, _en, _on) in enumerate(ITEMS):
            box, edit = QtWidgets.QCheckBox(), QtWidgets.QLineEdit(texts[key])
            box.setChecked(key in old["on"] if "on" in old else on_now[key])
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
        with using(self.lang):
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
