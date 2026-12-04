"""问渠的零件设计特征的公用部分（细则-对标SW-4）。

问渠新特征（变半径圆角、面圆角、完整圆角、筋、三种阵列、螺纹）都是 FreeCAD 零件设计的 Python 特征
（PartDesign::FeaturePython 等），放在实体（Body）里，所以模型树、回退（设为结尾）、压缩、重排都和自带特征一样。
特征的形体在实体的局部坐标里：在前一个特征（BaseFeature）的形体上做运算。
"""

import FreeCAD

from .i18n import tr


def body_of(obj):
    import PartDesign  # noqa: F401  # 载入零件设计模块

    for o in getattr(obj, "InList", []):
        if o.TypeId == "PartDesign::Body":
            return o
    if obj is not None and obj.TypeId == "PartDesign::Body":
        return obj
    return None


def active_body():
    """当前在编辑的实体；没有就取文档里唯一的实体。"""
    try:
        import FreeCADGui as Gui

        v = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
        b = v.getActiveObject("pdbody") if v else None
        if b is not None:
            return b
    except Exception:
        pass
    doc = FreeCAD.ActiveDocument
    bodies = [o for o in doc.Objects if o.TypeId == "PartDesign::Body"] if doc else []
    return bodies[0] if len(bodies) == 1 else None


def base_shape(obj):
    """特征的输入形体：前一个特征的形体（实体局部坐标）。没有前一个特征时返回空形体。"""
    import Part

    b = getattr(obj, "BaseFeature", None)
    if b is None or b.Shape.isNull():
        return Part.Shape()
    return b.Shape.copy()  # 形体自带的 Placement 就是它在实体里的位置（零件设计的基本体特征靠它定位），不能清掉


def new_feature(body, typ, name, proxy, label=None, props=None):
    """在实体结尾加一个问渠 Python 特征。typ：PartDesign::FeaturePython / FeatureAdditivePython /
    FeatureSubtractivePython。proxy 是特征类（构造时加属性）。"""
    doc = body.Document
    prev = body.Tip
    obj = body.newObject(typ, name)
    proxy(obj)
    if label:
        obj.Label = label
    for k, v in (props or {}).items():  # 先填好属性再重算（不然第一次重算会报缺东西）
        setattr(obj, k, v)
    if FreeCAD.GuiUp:
        ViewProvider(obj.ViewObject)
    doc.recompute()
    if FreeCAD.GuiUp:
        if prev is not None and prev is not obj:
            prev.ViewObject.Visibility = False
        obj.ViewObject.Visibility = True
    return obj


def set_result(obj, shape, refine=True):
    """特征结果：只留实体；空了或不合法报错，不写进模型（FreeCAD 会把特征标红）。
    refine：合并共面的面（removeSplitter）；螺旋面上会把形体弄坏（体积变、切不出截面），螺纹不用。"""
    import Part

    sols = shape.Solids
    if not sols:
        raise ValueError(tr("结果里没有实体", "the result has no solid"))
    res = sols[0] if len(sols) == 1 else Part.makeCompound(sols)
    if refine:
        try:
            res = res.removeSplitter()
        except Exception:
            pass
    if not res.isValid():
        res.fix(1e-7, 1e-7, 1e-7)
    obj.Shape = res


class Feature:
    """问渠特征的基类：子类定义 TYPE（存盘用）和 compute(obj) → 形体。"""

    TYPE = "WQFeature"
    REFINE = True

    def __init__(self, obj):
        obj.Proxy = self
        if "WQType" not in obj.PropertiesList:
            obj.addProperty("App::PropertyString", "WQType", "WenQuest", tr("问渠特征类型", "WenQuest feature type"))
            obj.setEditorMode("WQType", 1)
        obj.WQType = self.TYPE

    def execute(self, obj):
        set_result(obj, self.compute(obj), self.REFINE)

    def compute(self, obj):
        return base_shape(obj)

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProvider:
    ICON = "PartDesign_Fillet"

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        icons = {"WQVariableFillet": "PartDesign_Fillet", "WQFaceFillet": "PartDesign_Fillet",
                 "WQFullRoundFillet": "PartDesign_Fillet", "WQRib": "PartDesign_AdditiveWedge",
                 "WQCurvePattern": "PartDesign_PolarPattern", "WQSketchPattern": "PartDesign_LinearPattern",
                 "WQFillPattern": "PartDesign_LinearPattern", "WQThread": "PartDesign_SubtractiveHelix"}
        name = icons.get(getattr(self.Object, "WQType", ""), self.ICON)
        try:
            import FreeCADGui as Gui

            return Gui.Command.get(name).getInfo().get("pixmap", "") or ""
        except Exception:
            return ""

    def dumps(self):
        return None

    def loads(self, state):
        return None


def selected_subs():
    """当前选择：[(对象, 子元素名)]；子元素名去掉路径前缀（只留 Face3、Edge5 这种）。"""
    import FreeCADGui as Gui

    out = []
    for s in Gui.Selection.getSelectionEx("", 0):
        for sub in s.SubElementNames or []:
            leaf = sub.split(".")[-1]
            if leaf:
                out.append((s.Object, sub, leaf))
    return out


def ask_numbers(title, fields):
    """模态对话框，fields = [(标签, 缺省值, 单位, 最小, 最大)]；取消返回 None。测试里可替换成别的函数。"""
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = QtWidgets.QFormLayout(dlg)
    boxes = []
    for label, val, unit, lo, hi in fields:
        box = QtWidgets.QDoubleSpinBox()
        box.setDecimals(4)
        box.setRange(lo, hi)
        box.setValue(val)
        if unit:
            box.setSuffix(" " + unit)
        lay.addRow(label, box)
        boxes.append(box)
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    if not (dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()):
        return None
    return [b.value() for b in boxes]


ASK = {"numbers": ask_numbers}  # 测试替换 ASK["numbers"]
