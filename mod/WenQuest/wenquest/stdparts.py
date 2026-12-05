"""标准件库（细则-对标SW-5 第 5 步，对标表 5.13）。

用紧固件插件（FreeCAD Fasteners，LGPL-2.1，随安装包带）的 ISO、DIN 表和建模：按“类型 → 标准 → 规格 → 长度”选，插进装配。
尺寸全来自插件的表（FsData），问渠不抄、不改数值；界面照 ISO、DIN 的名字显示，不写 GB（国标原文拿不到，12-04 Eddie）。
轴承：紧固件插件没有；问渠 AI 零件库里核过来源的轴承数据接进来之前不放（5.13 保持“半”）。
插件没装时，这个模块的函数报“没带紧固件插件”，命令灰掉。
"""

import FreeCAD

from .i18n import tr

# 类型 → 插件里的分组（FastenersCmd 里的组名，英文原名）
CATEGORIES = [
    ("bolt", "螺栓 / 螺钉", "Bolts / Screws",
     ["Hex head", "Hexagon socket", "Hexalobular socket", "Slotted", "H cross", "Grub/Set screws"]),
    ("nut", "螺母", "Nuts", ["Nut"]),
    ("washer", "垫圈", "Washers", ["Washer"]),
    ("pin", "销", "Pins", ["Pins"]),
]
PREFIXES = ("ISO", "DIN")


def available():
    try:
        import FastenersCmd  # noqa: F401
    except Exception:
        return False
    return True


def _cmds():
    import FastenersCmd

    return FastenersCmd


def standards(category):
    """某类的标准：[(类型码 ISO4017, 显示名 “ISO 4017 Hex head screw - …”)]，按标准号排。"""
    fc = _cmds()
    groups = [g for k, _z, _e, g in CATEGORIES if k == category][0]
    out = []
    for typ, row in fc.FSScrewCommandTable.items():
        if not typ.startswith(PREFIXES):
            continue
        if row[fc.CMD_GROUP] not in groups:
            continue
        if not _table(typ):
            continue
        out.append((typ, "{} {}".format(pretty(typ), row[fc.CMD_HELP])))

    def key(t):
        import re

        m = re.match(r"([A-Z]+)(\d+)(.*)", t[0])
        return (m.group(1), int(m.group(2)), m.group(3)) if m else (t[0], 0, "")

    return sorted(out, key=key)


def pretty(typ):
    """ISO4017 → ISO 4017。"""
    import re

    m = re.match(r"([A-Z]+)(\d.*)", typ)
    return "{} {}".format(m.group(1), m.group(2)) if m else typ


def _table(typ):
    from FastenerBase import FsData

    for suffix in ("def", "head"):
        if typ + suffix in FsData:
            return FsData[typ + suffix]
    return None


def table_row(typ, size):
    """插件表里这一规格的一行：{列名: 值}。"""
    from FastenerBase import FsData, FsTitles

    for suffix in ("def", "head"):
        name = typ + suffix
        if name in FsData and size in FsData[name]:
            return dict(zip(FsTitles[name], FsData[name][size]))
    raise KeyError((typ, size))


def sizes(typ):
    """规格（M8 …），照插件表的顺序。"""
    return [s for s in (_table(typ) or {})]


def lengths(typ, size):
    """标准长度（mm 字符串）；没有长度的（螺母、垫圈）返回 []。"""
    import ScrewMaker

    try:
        return ScrewMaker.Instance.GetAllLengths(typ, size, False)
    except Exception:
        return []


def label(typ, size, length=None):
    return "{} {}{}".format(pretty(typ), size, "×{}".format(length) if length else "")


def insert(doc, typ, size, length=None, placement=None, container=None):
    """建一颗标准件（紧固件插件的对象），放进 container（装配体），返回对象。"""
    import FastenersCmd

    a = doc.addObject("Part::FeaturePython", typ)
    if container is not None:
        container.addObject(a)
    FastenersCmd.FSScrewObject(a, typ, None)
    a.Diameter = size
    doc.recompute()
    if length is not None:
        a.Length = str(length)
    if placement is not None:
        a.Placement = placement
    # 名字由插件每次重算时自己起（如 M8x30-Screw）；问渠另记一份标准件名，清单、明细表用
    a.addProperty("App::PropertyString", "WQStandardPart", "WenQuest", "标准件").WQStandardPart = label(typ, size, length)
    a.setEditorMode("WQStandardPart", 1)
    if FreeCAD.GuiUp:
        try:
            FastenersCmd.FSViewProviderTree(a.ViewObject)
        except Exception:
            pass
    doc.recompute()
    return a


def active_assembly(doc):
    try:
        import FreeCADGui as Gui

        a = Gui.ActiveDocument.ActiveView.getActiveObject("assembly")
        if a is not None:
            return a
    except Exception:
        pass
    asm = [o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject"]
    return asm[0] if asm else None


# ---------------------------------------------------------------- 选择对话框
def ask_part():
    """“类型 → 标准 → 规格 → 长度”四级下拉。返回 (类型码, 规格, 长度或 None, 数量) 或 None。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    dlg = W.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(tr("标准件库", "Standard Parts"))
    lay = W.QFormLayout(dlg)
    cat, std, size, length = W.QComboBox(), W.QComboBox(), W.QComboBox(), W.QComboBox()
    count = W.QSpinBox()
    count.setRange(1, 100)
    for k, z, e, _g in CATEGORIES:
        cat.addItem(tr(z, e), k)
    lay.addRow(tr("类型", "Type"), cat)
    lay.addRow(tr("标准", "Standard"), std)
    lay.addRow(tr("规格", "Size"), size)
    lay.addRow(tr("长度", "Length"), length)
    lay.addRow(tr("数量", "Count"), count)

    def fill_std():
        std.clear()
        for typ, name in standards(cat.currentData()):
            std.addItem(name, typ)
        fill_size()

    def fill_size():
        size.clear()
        typ = std.currentData()
        if typ:
            size.addItems(sizes(typ))
            i = size.findText("M8")
            if i >= 0:
                size.setCurrentIndex(i)
        fill_len()

    def fill_len():
        length.clear()
        typ, s = std.currentData(), size.currentText()
        ls = lengths(typ, s) if typ and s else []
        length.addItems(ls)
        length.setEnabled(bool(ls))

    cat.currentIndexChanged.connect(lambda *_a: fill_std())
    std.currentIndexChanged.connect(lambda *_a: fill_size())
    size.currentIndexChanged.connect(lambda *_a: fill_len())
    fill_std()
    bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    ask_part.dialog = dlg  # 测试里拿来操作
    ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
    if not ok or not std.currentData():
        return None
    return std.currentData(), size.currentText(), (length.currentText() if length.isEnabled() else None), count.value()


ASK = {"part": ask_part}


class StandardPartsCommand:
    def GetResources(self):
        return {"MenuText": tr("标准件库", "Standard Parts"),
                "ToolTip": tr("螺栓、螺钉、螺母、垫圈、销（ISO、DIN 表，来自紧固件插件）：按类型 → 标准 → 规格 → 长度选，插进装配",
                              "Bolts, nuts, washers, pins (ISO, DIN): pick and insert into the assembly")}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None and available()

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        pick = ASK["part"]()
        if not pick:
            return
        typ, size, length, n = pick
        asm = active_assembly(doc)
        doc.openTransaction(tr("插入标准件", "Insert standard part"))
        made = []
        for i in range(n):
            pl = FreeCAD.Placement(FreeCAD.Vector(30.0 * i, 0, 0), FreeCAD.Rotation())
            made.append(insert(doc, typ, size, length, pl, asm))
        doc.commitTransaction()
        return made
