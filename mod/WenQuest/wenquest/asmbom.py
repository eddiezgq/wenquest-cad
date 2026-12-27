"""装配体材料明细表的三种类型（细则-对标SW-16，对标表 5.11；SolidWorks 的“仅限顶层 / 仅限零件 / 缩进”）。

- 仅限顶层：只列总装下面直接放的东西（零件和子装配各算一行），数量按总装里的实例数；
- 仅限零件：子装配全展开，只列零件，数量 = 各层数量连乘后加起来；
- 缩进：顶层一行一行列，子装配下面缩进列它自己的零件（数量是“每个子装配里”的数量，和 SolidWorks 一样），层号 1、1.1……
同一个零件 / 子装配（链接指向同一个对象）合并成一行。名称、零件号取自定义属性（4.4），没填用零件名。
后面四栏是标准号、材料、单重、总重（细则-对标SW-30 卡点 72）：和图纸明细表同一套取法（bom.py、drawing.material_of），
没设材料的写“未知”，不猜；子装配的单重 = 里面零件加起来，有一个未知就是未知。
结果做成一张电子表格（“装配体 BOM”），改了装配再点一次就重算。
"""

import FreeCAD

from .i18n import tr

KINDS = ("top", "parts", "indented")
KIND_NAMES = {"top": ("仅限顶层", "Top-level only"), "parts": ("仅限零件", "Parts only"), "indented": ("缩进", "Indented")}
SKIP = ("Assembly::JointGroup", "Assembly::ViewGroup", "Assembly::BomGroup", "Assembly::SimulationGroup",
        "Assembly::BomObject")


def _target(o):
    if o.TypeId == "Assembly::AssemblyLink":
        return getattr(o, "LinkedObject", None) or o
    if hasattr(o, "getLinkedObject"):
        return o.getLinkedObject(True) or o
    return o


def _is_assembly(t):
    return t.TypeId in ("Assembly::AssemblyObject", "Assembly::AssemblyLink")


def _children(container):
    """[(实例, 目标对象, 是不是子装配)]。"""
    out = []
    for o in getattr(container, "Group", []):
        if o.TypeId in SKIP or o.TypeId.startswith("Assembly::Joint") or o.TypeId == "App::DocumentObjectGroup":
            continue
        t = _target(o)
        if t is None:
            continue
        if _is_assembly(t):
            out.append((o, t, True))
        elif t.TypeId == "App::Part" or (hasattr(t, "Shape") and not t.Shape.isNull()):
            out.append((o, t, False))
    return out


def _sub_container(inst, target):
    """子装配的内容在哪：AssemblyLink 自己的 Group（柔性时是它自己的副本），否则目标装配。"""
    if inst.TypeId == "Assembly::AssemblyLink" and getattr(inst, "Group", None):
        return inst
    return target


def _info(target):
    from . import bom, custprops

    cp, lib = custprops.get(target), bom._library(target)      # 零件库放进来的：型号、名称照库里写（和图纸明细表一样）
    return cp.get("Description", lib.get("name") or bom.part_name(target)), cp.get("PartNumber", "") or lib.get("code", "")


def _grouped(container):
    """直接下级合并：[(目标, 是子装配, 数量, 第一个实例)]，按第一次出现排序。"""
    order, count, first = [], {}, {}
    from . import bom

    for inst, t, sub in _children(container):
        std = "" if sub else bom.standard_name(t)
        k = ("std", std) if std else (t.Document.Name, t.Name)   # 同规格标准件各是一个对象：按规格合并
        if k not in count:
            order.append((k, t, sub))
            count[k], first[k] = 0, inst
        count[k] += 1
    return [(t, sub, count[k], first[k]) for k, t, sub in order]


def _weight(inst, target, sub):
    """(材料名, 单重 kg)；不知道的是 None。"""
    from . import drawing

    if sub or target.TypeId == "App::Part":
        tot = 0.0
        for q, t, s in _children(_sub_container(inst, target)):
            kg = _weight(q, t, s)[1]
            if kg is None:
                return None, None
            tot += kg
        return None, tot or None
    from . import bom

    lib = bom._library(target)
    mat, rho = drawing.material_of(target)
    if not (mat and rho):                                       # 外购件：库里给的材料、重量
        return mat or lib.get("material"), lib.get("mass")
    shape = inst.Shape if hasattr(inst, "Shape") and not inst.Shape.isNull() else target.Shape      # 配置不同，形体不同
    return mat, shape.Volume * rho


def _more(row, inst, target, sub):
    """补上标准号、材料、单重、总重；标准件的名称栏去掉标准号（和图纸明细表一样）。"""
    from . import bom, custprops

    std = "" if sub else bom.standard_name(target)
    code, rest = bom.split_standard(std)
    if code and "Description" not in custprops.get(target):
        from . import stdparts

        row["name"] = ((stdparts.gb_name(code) or "") + " " + stdparts.shown_name(rest)).strip()
    mat, kg = _weight(inst, target, sub)
    row.update(standard=code, material=mat, unit=kg, total=None if kg is None else kg * row["qty"])
    return row


def rows(asm, kind="indented"):
    """[{level: '1' / '1.2', depth, name, number, qty, assembly, standard, material, unit, total}]。"""
    from . import bom

    if kind not in KINDS:
        raise ValueError(kind)
    out = []
    if kind == "parts":
        tot, order, tgt, ins = {}, [], {}, {}

        def walk(c, mult):
            for t, sub, n, inst in _grouped(c):
                if sub:
                    walk(_sub_container(inst, t), mult * n)
                else:
                    std = bom.standard_name(t)
                    k = ("std", std) if std else (t.Document.Name, t.Name)
                    if k not in tot:
                        order.append(k)
                        tot[k], tgt[k], ins[k] = 0, t, inst
                    tot[k] += mult * n

        walk(asm, 1)
        walk = None  # 拆掉递归闭包的自引用环，不把零件对象留给垃圾回收
        for i, k in enumerate(order):
            name, num = _info(tgt[k])
            out.append(_more({"level": str(i + 1), "depth": 0, "name": name, "number": num, "qty": tot[k], "assembly": False}, ins[k], tgt[k], False))
        return out

    def walk(c, prefix, depth):
        for i, (t, sub, n, inst) in enumerate(_grouped(c)):
            lv = "{}{}".format(prefix, i + 1)
            name, num = _info(t)
            out.append(_more({"level": lv, "depth": depth, "name": name, "number": num, "qty": n, "assembly": sub}, inst, t, sub))
            if sub and kind == "indented":
                walk(_sub_container(inst, t), lv + ".", depth + 1)

    walk(asm, "", 0)
    walk = None
    return out


def make_sheet(asm, kind="indented"):
    """把 BOM 写进文档里的一张表（已有就覆盖）。返回表。"""
    doc = asm.Document
    name = "WQ_BOM"
    sh = doc.getObject(name)
    if sh is None:
        sh = doc.addObject("Spreadsheet::Sheet", name)
    sh.clearAll()
    zh, en = KIND_NAMES[kind]
    sh.Label = tr("装配体 BOM（{}）", "Assembly BOM ({})").format(tr(zh, en))
    heads = [tr("项目号", "Item"), tr("零件号", "Part Number"), tr("名称", "Description"), tr("数量", "Qty"),
             tr("标准号", "Standard"), tr("材料", "Material"), tr("单重 kg", "Unit kg"), tr("总重 kg", "Total kg")]
    no = tr("未知", "unknown")
    for c, h in zip("ABCDEFGH", heads):
        sh.set(c + "1", h)
    for r, row in enumerate(rows(asm, kind), start=2):
        sh.set("A{}".format(r), "'" + row["level"])
        sh.set("B{}".format(r), "'" + row["number"] if row["number"] else "")
        sh.set("C{}".format(r), "'" + "    " * row["depth"] + row["name"])
        sh.set("D{}".format(r), str(row["qty"]))
        sh.set("E{}".format(r), "'" + row["standard"] if row["standard"] else "")
        sh.set("F{}".format(r), "" if row["assembly"] else "'" + (row["material"] or no))
        for c, k in (("G", "unit"), ("H", "total")):
            sh.set("{}{}".format(c, r), "'" + no if row[k] is None else "{:.4g}".format(row[k]))
    doc.recompute()
    return sh


def top_assembly(doc):
    """总装：没被别的装配引用的那个装配（子装配也是装配对象，不能拿第一个）。"""
    asms = [o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject"]
    tops = [a for a in asms if not any(_is_assembly(p) or p.TypeId == "App::Link" for p in a.InList)]
    return (tops or asms or [None])[0]


# ---------------------------------------------------------------- 命令
def _ask_kind():
    from PySide import QtGui

    import FreeCADGui as Gui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    items = [tr(*KIND_NAMES[k]) for k in KINDS]
    s, ok = W.QInputDialog.getItem(Gui.getMainWindow(), tr("装配体 BOM", "Assembly BOM"), tr("类型：", "Type:"),
                                   items, 2, False)
    return KINDS[items.index(s)] if ok else None


ASK = {"kind": _ask_kind}


class AssemblyBomCommand:
    def GetResources(self):
        return {"MenuText": tr("装配体 BOM", "Assembly BOM"),
                "ToolTip": tr("材料明细表：仅限顶层 / 仅限零件 / 缩进三种，子装配的数量逐层乘好",
                              "Bill of materials: top-level only, parts only or indented")}

    def _asm(self):
        doc = FreeCAD.ActiveDocument
        return top_assembly(doc) if doc else None

    def IsActive(self):
        return self._asm() is not None

    def Activated(self):
        kind = ASK["kind"]()
        if kind is None:
            return None
        sh = make_sheet(self._asm(), kind)
        try:
            import FreeCADGui as Gui

            Gui.ActiveDocument.setEdit(sh.Name)
        except Exception:     # noqa: BLE001
            pass
        return sh
