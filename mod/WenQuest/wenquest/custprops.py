"""自定义属性（细则-对标SW-16，对标表 4.4；SolidWorks 文件属性里的“自定义”页）。

零件（实体，或实体所在的 App::Part；装配就是装配对象）上一组属性，放在属性组 CustomProperties：
- 零件号（PartNumber）、名称（Description）、设计（DrawnBy）、备注（Comment）：文字，手填；
- 材料：就是零件的材料（ShapeMaterial，从 FreeCAD 材料库选），这里只显示、可换；
- 重量：按 体积 × 材料密度 自动算（kg），材料库里没写密度就不算（不估）。
工程图标题栏（drawing.title_values）和材料明细表（bom.rows_of）都从这里取：零件号 → 图号 / 代号，名称 → 图名 / 名称，
设计 → 标题栏“设计”。官方 FreeCAD 打开文件照样能看到这些属性。
"""

import FreeCAD

from .i18n import tr

GROUP = "CustomProperties"
TEXT = [("PartNumber", ("零件号", "Part Number")), ("Description", ("名称", "Description")),
        ("DrawnBy", ("设计", "Drawn By")), ("Comment", ("备注", "Comment")),
        # 检验特性（细则-质量特性-38c）要的两项：图纸版次、没写公差的尺寸按哪个一般公差（如 ISO 2768-m）
        ("Revision", ("版次", "Revision")), ("GeneralTolerance", ("一般公差", "General Tolerance"))]


def owner(obj):
    """属性放在哪个对象上：实体在 App::Part 里就放 App::Part 上（装配插的是它）。"""
    if obj is None:
        return None
    if obj.TypeId == "PartDesign::Body":
        for o in obj.InList:
            if o.TypeId == "App::Part":
                return o
    return obj


def ensure(obj):
    o = owner(obj)
    for name, (zh, en) in TEXT:
        if name not in o.PropertiesList:
            o.addProperty("App::PropertyString", name, GROUP, tr(zh, en))
    return o


def get(obj):
    """{PartNumber, Description, DrawnBy, Comment, Revision, GeneralTolerance, Material, Weight}：没填的不给。"""
    from . import drawing

    o = owner(obj)
    out = {}
    for name, _l in TEXT:
        v = getattr(o, name, None)
        if isinstance(v, str) and v.strip():
            out[name] = v.strip()
    src = _shape_holder(o)
    mat, rho = drawing.material_of(src)
    if mat:
        out["Material"] = mat
        try:
            vol = src.Shape.Volume
        except Exception:
            vol = 0.0
        if rho and vol > 0:
            out["Weight"] = vol * rho    # kg
    return out


def _shape_holder(o):
    """带材料、带形体的那个对象（App::Part 里的实体）。"""
    if getattr(o, "ShapeMaterial", None) is not None and getattr(o, "ShapeMaterial").Name not in ("", "Default"):
        return o
    if o.TypeId == "App::Part":
        for c in o.Group:
            if c.TypeId == "PartDesign::Body":
                return c
    return o


def set_text(obj, **vals):
    o = ensure(obj)
    for k, v in vals.items():
        if k not in dict(TEXT):
            raise ValueError(tr("没有这个属性：", "no such property: ") + k)
        setattr(o, k, v or "")
    o.Document.recompute()
    _refresh_drawings(o.Document)


def set_material(obj, name):
    """按名字从 FreeCAD 材料库给零件设材料。"""
    import Materials

    mm = Materials.MaterialManager()
    for uuid, m in mm.Materials.items():
        if m.Name == name:
            _shape_holder(owner(obj)).ShapeMaterial = mm.getMaterial(uuid)
            obj.Document.recompute()
            _refresh_drawings(obj.Document)
            return
    raise ValueError(tr("材料库里没有：", "not in the material library: ") + name)


def _refresh_drawings(doc):
    """属性改了：本文档的工程图标题栏、明细表跟着更新。"""
    from . import bom, drawing

    for p in doc.Objects:
        if p.TypeId != "TechDraw::DrawPage":
            continue
        try:
            drawing.autofill_title_block(p)
            bom.refresh(p)
        except Exception:     # noqa: BLE001 — 没有明细表的图纸照常
            pass


# ---------------------------------------------------------------- 界面
def _W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


class CustomPropertiesDialog:
    def __init__(self, obj):
        import FreeCADGui as Gui

        W = _W()
        self.obj = owner(obj)
        ensure(self.obj)
        self.dlg = W.QDialog(Gui.getMainWindow())
        self.dlg.setWindowTitle(tr("自定义属性", "Custom Properties") + " — " + self.obj.Label)
        lay = W.QFormLayout(self.dlg)
        self.edits = {}
        for name, (zh, en) in TEXT:
            e = W.QLineEdit(getattr(self.obj, name, ""))
            lay.addRow(tr(zh, en), e)
            self.edits[name] = e
        self.mat = W.QComboBox()
        self.mat.setEditable(True)
        self.mat.addItems(_material_names())
        cur = get(self.obj)
        self.mat.setCurrentText(cur.get("Material", ""))
        lay.addRow(tr("材料", "Material"), self.mat)
        self.weight = W.QLabel()
        lay.addRow(tr("重量", "Weight"), self.weight)
        bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.dlg.reject)
        lay.addRow(bb)
        self._show_weight()

    def _show_weight(self):
        w = get(self.obj).get("Weight")
        self.weight.setText("{:.4g} kg".format(w) if w is not None else
                            tr("（材料没写密度或没选材料，不算）", "(no material density)"))

    def _ok(self):
        set_text(self.obj, **{k: e.text() for k, e in self.edits.items()})
        m = self.mat.currentText().strip()
        if m and m != get(self.obj).get("Material"):
            set_material(self.obj, m)
        self._show_weight()
        self.dlg.accept()


def _material_names():
    try:
        import Materials

        from . import gbmaterials

        names = {m.Name for m in Materials.MaterialManager().Materials.values()}
        gb = [g for g in gbmaterials.GRADES if g in names]      # 国标牌号排在最前面
        return gb + sorted(names - set(gb))
    except Exception:
        return []


LAST = None


def _target():
    import FreeCADGui as Gui

    from . import pdfeature

    sel = Gui.Selection.getSelection()
    if sel:
        o = sel[0]
        b = pdfeature.body_of(o)
        return b or o
    return pdfeature.active_body()


class CustomPropertiesCommand:
    def GetResources(self):
        return {"MenuText": tr("自定义属性", "Custom Properties"),
                "ToolTip": tr("零件号、名称、材料、重量（自动算）、设计、备注；工程图标题栏和明细表从这里取",
                              "Part number, description, material, weight (computed) … used by title block and BOM")}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None and _target() is not None

    def Activated(self):
        global LAST
        LAST = CustomPropertiesDialog(_target())
        LAST.dlg.show()
        return LAST
