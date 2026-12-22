"""标准件库（细则-对标SW-5 第 5 步，对标表 5.13）。

用紧固件插件（FreeCAD Fasteners，LGPL-2.1，随安装包带）的 ISO、DIN 表和建模：按“类型 → 标准 → 规格 → 长度”选，插进装配。
ISO、DIN 的尺寸全来自插件的表（FsData），问渠不改。

国标（细则-对标SW-24，12-18）：
- 紧固件 GB/T 5782-2025、5783-2025、6170-2015、97.1-2002、70.1-2008：这几本修改/等效采用 ISO，
  国家标准全文公开系统不给看原文（“涉及版权保护”），尺寸取自公开的紧固件标准数据库 164580.com（易紧通）
  的 GB 页，转成插件的列格式放在 stdparts_data/gb*def.csv（转换脚本、原表留档在 docs/对标实测/国标/）。
  GB 表里没有、插件建模又要的列（如 70.1 的 b、lf、v）用插件 ISO 表的值，见 GB_SUPPLEMENTED。
  建模借用对应 ISO 件的建模函数（GB 和 ISO 的结构相同），尺寸用 GB 表。
- 轴承 GB/T 276-2013 深沟球轴承：外形尺寸从国家标准全文公开系统原文抄的，见 bearings.py。
插件没装时，紧固件函数报“没带紧固件插件”；轴承不靠插件。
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
    ("bearing", "轴承", "Bearings", []),
    ("enterprise", "企业零件库", "Enterprise library", []),
]
FAM = "FAM:"  # 企业零件库系列的类型码前缀（wenquest/families，细则-企业零件库-气管插管）
PREFIXES = ("GB", "ISO", "DIN")
# 插件加载时把分组名翻成界面语言（中文界面 “Hex head” → 中文），所以按插件里的变量取翻译后的名字，不能直接比英文
GROUP_VARS = {"Hex head": "HexHeadGroup", "Hexagon socket": "HexagonSocketGroup",
              "Hexalobular socket": "HexalobularSocketGroup", "Slotted": "SlottedGroup", "H cross": "HCrossGroup",
              "Grub/Set screws": "SetScrewGroup", "Nut": "NutGroup", "Washer": "WasherGroup", "Pins": "PinGroup"}

# GB 类型码: (借用建模的 ISO 类型, 标准号, 名称, 数据文件)
GB = {
    "GB5782": ("ISO4014", "GB/T 5782-2025", "六角头螺栓 A级和B级", "gb5782def.csv"),
    "GB5783": ("ISO4017", "GB/T 5783-2025", "六角头螺栓 全螺纹 A级和B级", "gb5783def.csv"),
    "GB70.1": ("ISO4762", "GB/T 70.1-2008", "内六角圆柱头螺钉", "gb70_1def.csv"),
    "GB6170": ("ISO4032", "GB/T 6170-2015", "1型六角螺母", "gb6170def.csv"),
    "GB97.1": ("ISO7089", "GB/T 97.1-2002", "平垫圈 A级", "gb97_1def.csv"),
}
# GB 表里没有、用插件 ISO 表补的列（规格超出 GB 给出范围的“/”格也用 ISO 值）
GB_SUPPLEMENTED = {"GB5782": ["b3（M16、M18 等表里为“/”的格）", "b1、b2（M56、M64 表里为“/”的格）"],
                   "GB70.1": ["b", "lf", "r", "v", "dw"]}
BEARING = "GB276"
_registered = []


def available():
    try:
        import FastenersCmd  # noqa: F401
    except Exception:
        return False
    return True


def _cmds():
    import FastenersCmd

    register_gb()
    return FastenersCmd


def _gb_maker(name):
    """建模：临时把 baseType 换成对应的 ISO 类型，调插件的 ISO 建模函数；dimTable 已经是 GB 表的行。"""
    import ScrewMaker

    def make(self, fa):
        gb = fa.baseType
        if name == "designator":
            length = getattr(fa, "calc_len", None)
            return "{} {}{}".format(GB[gb][1], fa.Diameter,
                                    "×{:g}".format(float(length)) if length and float(length) > 0 else "")
        iso = GB[gb][0]
        fn = ScrewMaker.screwTables[iso][1]
        if not hasattr(self, fn):
            import importlib

            setattr(type(self), fn, getattr(importlib.import_module("FsFunctions.FS" + fn), fn))
        fa.baseType = iso
        try:
            return getattr(self, fn)(fa)
        finally:
            fa.baseType = gb

    return make


def register_gb():
    """把 GB 表登记进紧固件插件（FsData、建模表、命令表、图标），只做一次。"""
    if _registered:
        return
    import os
    import re

    import FastenerBase
    import FastenersCmd
    import FSAliases
    import FSutils
    import ScrewMaker

    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stdparts_data")
    for typ, (iso, std, name, fn) in GB.items():
        tables = FSutils.csv2dict(os.path.join(here, fn), typ + "def", fieldsnamed=True)
        for tn, tab in tables.items():
            if tn == "titles":
                FastenerBase.FsTitles.update(tab)
            else:
                FastenerBase.FsData[tn] = tab
        # 长度系列、长度范围：GB/T 5782、5783、70.1 的长度系列与 ISO 相同（GB/T 3106 = ISO 888），用插件的
        for k in list(FastenerBase.FsData):
            m = re.fullmatch(iso + r"([a-z]+)", k)
            if m and m.group(1) != "def" and typ + m.group(1) not in FastenerBase.FsData:
                FastenerBase.FsData[typ + m.group(1)] = FastenerBase.FsData[k]
                if k in FastenerBase.FsTitles:
                    FastenerBase.FsTitles[typ + m.group(1)] = FastenerBase.FsTitles[k]
        mk, ds = "wqGBmake_" + typ.replace(".", "_"), "wqGBdesig_" + typ.replace(".", "_")
        setattr(ScrewMaker.FSScrewMaker, mk, _gb_maker("make"))
        setattr(ScrewMaker.FSScrewMaker, ds, _gb_maker("designator"))
        fam = ScrewMaker.screwTables[iso][0]
        ScrewMaker.screwTables[typ] = (fam, mk, ds)
        row = list(FastenersCmd.FSScrewCommandTable[iso])
        row[FastenersCmd.CMD_HELP] = name
        FastenersCmd.FSScrewCommandTable[typ] = tuple(row)
        FSAliases.FSIconAliases[typ] = FSAliases.FSIconAliases.get(iso, iso)
    _registered.append(True)


def _family(typ):
    from . import families

    for fam, _d, _err in families.families():
        if fam is not None and FAM + fam.key == typ:
            return fam
    raise KeyError(typ)


def standards(category):
    """某类的标准：[(类型码 ISO4017, 显示名 “ISO 4017 Hex head screw - …”)]，按标准号排。"""
    if category == "enterprise":
        from . import families

        out = []
        for fam, d, err in families.families():
            if fam is None:
                FreeCAD.Console.PrintWarning("企业零件库 {} 用不了：{}\n".format(d, err))
                continue
            out.append((FAM + fam.key, tr(fam.name, fam.name_en)))
        return out
    if category == "bearing":
        from . import bearings

        return [(BEARING, "{} 深沟球轴承 60000 型（10、02、03 系列）".format(bearings.STD))]
    fc = _cmds()
    groups = {getattr(fc, GROUP_VARS[g], g) for g in [g for k, _z, _e, g in CATEGORIES if k == category][0]}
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
        return (PREFIXES.index(m.group(1)) if m.group(1) in PREFIXES else 9, int(m.group(2)), m.group(3)) \
            if m else (9, 0, t[0])

    return sorted(out, key=key)


def pretty(typ):
    """ISO4017 → ISO 4017；GB5782 → GB/T 5782-2025。"""
    import re

    if typ in GB:
        return GB[typ][1]
    if typ == BEARING:
        from . import bearings

        return bearings.STD
    m = re.match(r"([A-Z]+)(\d.*)", typ)
    return "{} {}".format(m.group(1), m.group(2)) if m else typ


def _table(typ):
    if typ == BEARING:
        from . import bearings

        return bearings.load()
    register_gb()
    from FastenerBase import FsData

    for suffix in ("def", "head"):
        if typ + suffix in FsData:
            return FsData[typ + suffix]
    return None


def table_row(typ, size):
    """插件表里这一规格的一行：{列名: 值}（轴承：d、D、B、r）。"""
    if typ == BEARING:
        from . import bearings

        return dict(bearings.load()[size])
    register_gb()
    from FastenerBase import FsData, FsTitles

    for suffix in ("def", "head"):
        name = typ + suffix
        if name in FsData and size in FsData[name]:
            return dict(zip(FsTitles[name], FsData[name][size]))
    raise KeyError((typ, size))


def sizes(typ):
    """规格（M8 …），照插件表的顺序。"""
    if typ.startswith(FAM):
        return _family(typ).sizes()
    return [s for s in (_table(typ) or {})]


def lengths(typ, size):
    """标准长度（mm 字符串）；没有长度的（螺母、垫圈、轴承）返回 []。"""
    if typ == BEARING:
        return []
    if typ.startswith(FAM):  # 企业零件库：第四级是型式（带囊 / 无囊……）
        fam = _family(typ)
        return [tr(*fam.gen.VARIANTS[v]) for v in fam.variants()]
    register_gb()
    import ScrewMaker

    try:
        return ScrewMaker.Instance.GetAllLengths(typ, size, False)
    except Exception:
        return []


def label(typ, size, length=None):
    if typ.startswith(FAM):
        fam = _family(typ)
        return "{} {} {}".format(fam.name, size, length or "").strip()
    if typ == BEARING:
        from . import bearings

        return bearings.label(size)
    return "{} {}{}".format(pretty(typ), size, "×{}".format(length) if length else "")


def insert(doc, typ, size, length=None, placement=None, container=None):
    """建一颗标准件（紧固件插件的对象；轴承是问渠自己建的实体），放进 container（装配体），返回对象。"""
    if typ == BEARING:
        from . import bearings

        return bearings.insert(doc, size, placement, container)
    if typ.startswith(FAM):
        from . import families

        fam = _family(typ)
        names = {}
        for v in fam.variants():  # 型式可以给中文名、英文名或键（界面语言不同，下拉框里显示的不同）
            names.update({v: v, fam.gen.VARIANTS[v][0]: v, fam.gen.VARIANTS[v][1]: v})
        if length and length not in names:
            raise KeyError("{} 没有型式 {}".format(fam.name, length))
        variant = names[length] if length else fam.variants()[0]
        return families.insert(doc, fam, size, variant, placement, container)
    register_gb()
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
    len_label = lay.labelForField(length)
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
            i = size.findText("6204") if typ == BEARING else size.findText("7.5") if typ.startswith(FAM) \
                else size.findText("M8")
            if i >= 0:
                size.setCurrentIndex(i)
        fill_len()

    def fill_len():
        length.clear()
        typ, s = std.currentData(), size.currentText()
        if len_label is not None:
            len_label.setText(tr("型式", "Variant") if typ and typ.startswith(FAM) else tr("长度", "Length"))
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
                "ToolTip": tr("螺栓、螺钉、螺母、垫圈、销（GB、ISO、DIN）和深沟球轴承（GB/T 276）：按类型 → 标准 → 规格 → 长度选，插进装配",
                              "Bolts, nuts, washers, pins (GB, ISO, DIN) and deep groove ball bearings (GB/T 276): pick and insert")}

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
