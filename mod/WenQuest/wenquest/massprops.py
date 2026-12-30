"""质量属性（细则-对标SW-4 第 1 步，对标表 4.5；SolidWorks 的“质量属性”对话框）。

零件：体积、表面积、质量、质心、惯性张量（质心处、坐标原点处）、主惯性矩和主轴。
装配：各零件实例按世界坐标算，惯性张量用平行轴定理移到总质心再相加。
数值都由 OCCT 算（Shape.Volume / Area / CenterOfMass / MatrixOfInertia，单位密度的体积惯量），不估。
密度取零件材料卡片（drawing.material_of）；没有材料或材料里没写密度：质量、惯量为“未知”（None），不当 0。

内部单位：mm、g、g·mm²。
"""

import math

import FreeCAD

from .i18n import tr
from .fcapi import global_placement

_LAST_DIALOG = None  # 测试用


# ---------------------------------------------------------------- 计算（纯函数，可在无界面下测）
def _zeros():
    return [[0.0] * 3 for _ in range(3)]


def _tensor(shape):
    """单位密度、对质心的体积惯性张量（mm⁵）。逐个实体算，再按平行轴定理合到总体积的质心。"""
    sols = shape.Solids
    if not sols:
        return None, None, 0.0
    vol = sum(s.Volume for s in sols)
    if vol <= 0:
        return None, None, 0.0
    c = FreeCAD.Vector()
    for s in sols:
        c += s.CenterOfMass * s.Volume
    c = c * (1.0 / vol)
    T = _zeros()
    for s in sols:
        M = s.MatrixOfInertia
        m = [[M.A11, M.A12, M.A13], [M.A21, M.A22, M.A23], [M.A31, M.A32, M.A33]]
        _add_shifted(T, m, s.Volume, s.CenterOfMass - c)
    return T, c, vol


def _add_shifted(T, Ic, m, d):
    """T += Ic + m·((d·d)E − d dᵀ)：平行轴定理，Ic 是对自身质心的张量，d 是自身质心相对新点的位置。"""
    dd = [d.x, d.y, d.z]
    n2 = d.x * d.x + d.y * d.y + d.z * d.z
    for i in range(3):
        for j in range(3):
            T[i][j] += Ic[i][j] + m * ((n2 if i == j else 0.0) - dd[i] * dd[j])


def _principal(T):
    """对称 3×3 矩阵的特征值（主惯性矩，小到大）和特征向量（雅可比旋转）。"""
    a = [row[:] for row in T]
    v = [[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)]
    for _ in range(100):
        p, q, big = 0, 1, 0.0
        for i in range(3):
            for j in range(i + 1, 3):
                if abs(a[i][j]) > big:
                    p, q, big = i, j, abs(a[i][j])
        scale = max(abs(a[0][0]), abs(a[1][1]), abs(a[2][2]), 1e-300)
        if big <= 1e-15 * scale:
            break
        th = 0.5 * math.atan2(2 * a[p][q], a[q][q] - a[p][p])
        c, s = math.cos(th), math.sin(th)
        for k in range(3):
            akp, akq = a[k][p], a[k][q]
            a[k][p], a[k][q] = c * akp - s * akq, s * akp + c * akq
        for k in range(3):
            apk, aqk = a[p][k], a[q][k]
            a[p][k], a[q][k] = c * apk - s * aqk, s * apk + c * aqk
        for k in range(3):
            vkp, vkq = v[k][p], v[k][q]
            v[k][p], v[k][q] = c * vkp - s * vkq, s * vkp + c * vkq
    pairs = sorted(((a[i][i], FreeCAD.Vector(v[0][i], v[1][i], v[2][i])) for i in range(3)), key=lambda t: t[0])
    return [p[0] for p in pairs], [p[1] for p in pairs]


class Body:
    """一个参与计算的零件（实例）：名字、世界坐标下的形体、密度 g/mm³（None = 没有材料或没写密度）。"""

    def __init__(self, label, shape, rho, material=None):
        self.label = label
        self.shape = shape
        self.rho = rho
        self.material = material


def compute(bodies):
    """返回 dict：volume、area（mm³、mm²）、mass（g）、com（体积质心或质量质心，mm）、
    I_com、I_origin（g·mm² 的 3×3 列表）、moments（主惯性矩，g·mm²）、axes（主轴，单位向量）、
    unknown（没有密度的零件名）、parts（每个零件自己的结果）。有零件没密度时 mass 和各惯量为 None。"""
    parts = []
    for b in bodies:
        T, c, vol = _tensor(b.shape)
        if T is None:
            continue
        area = b.shape.Area
        if b.rho is not None:
            mass = vol * b.rho
            Ic = [[x * b.rho for x in row] for row in T]
        else:
            mass, Ic = None, None
        parts.append({"label": b.label, "material": b.material, "volume": vol, "area": area, "com": c,
                      "mass": mass, "I_com": Ic})
    out = {"parts": parts, "unknown": [p["label"] for p in parts if p["mass"] is None]}
    out["volume"] = sum(p["volume"] for p in parts)
    out["area"] = sum(p["area"] for p in parts)
    if not parts:
        out.update(mass=None, com=None, I_com=None, I_origin=None, moments=None, axes=None)
        return out
    if out["unknown"]:
        # 质量不知道：只给体积质心，不给质量、惯量
        c = FreeCAD.Vector()
        for p in parts:
            c += p["com"] * p["volume"]
        out.update(mass=None, com=c * (1.0 / out["volume"]), com_is_volume=True,
                   I_com=None, I_origin=None, moments=None, axes=None)
        return out
    mass = sum(p["mass"] for p in parts)
    c = FreeCAD.Vector()
    for p in parts:
        c += p["com"] * p["mass"]
    c = c * (1.0 / mass)
    Icom = _zeros()
    for p in parts:
        _add_shifted(Icom, p["I_com"], p["mass"], p["com"] - c)
    Iorig = _zeros()
    _add_shifted(Iorig, Icom, mass, c)
    moments, axes = _principal(Icom)
    out.update(mass=mass, com=c, com_is_volume=False, I_com=Icom, I_origin=Iorig, moments=moments, axes=axes)
    return out


# ---------------------------------------------------------------- 从文档取零件
def _rho_g_per_mm3(obj):
    from .drawing import material_of

    name, rho = material_of(obj)
    return name, (rho * 1000.0 if rho is not None else None)  # kg/mm³ → g/mm³


def bodies_of_document(doc, selection=None):
    """装配文档：装配里所有零件实例（或选中的）；零件文档：选中的实体（Body / 有形体的对象），没选就全部可见实体。"""
    from . import interference

    asm = interference.assembly_of(doc)
    out = []
    if asm is not None:
        items = interference.items_of(asm)
        names = set(selection or [])
        if names:
            chosen = [it for it in items if it.obj.Name in names or any(it.sub.startswith(n + ".") for n in names)]
            items = chosen or items
        for it in items:
            target = it.obj.getLinkedObject(True) if hasattr(it.obj, "getLinkedObject") else it.obj
            mat, rho = _rho_g_per_mm3(target)
            if rho is None and target is not it.obj:
                mat, rho = _rho_g_per_mm3(it.obj)
            out.append(Body(it.label, it.shape, rho, mat))
        return out
    objs = []
    if selection:
        objs = [doc.getObject(n) for n in selection if doc.getObject(n) is not None]
    if not objs:
        objs = [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]
        if not objs:
            objs = [o for o in doc.Objects if hasattr(o, "Shape") and o.Shape.Solids and not o.InList
                    and getattr(o, "Visibility", True)]
    for o in objs:
        if not hasattr(o, "Shape") or not o.Shape.Solids:
            continue
        mat, rho = _rho_g_per_mm3(o)
        shape = o.Shape.copy()
        try:
            shape.Placement = global_placement(o)
        except Exception:
            pass
        out.append(Body(o.Label, shape, rho, mat))
    return out


# ---------------------------------------------------------------- 文字报告
UNITS = {
    # 键: (质量单位, 换算, 长度单位, 换算, 惯量单位, 换算) —— 从 g、mm、g·mm² 换过去
    "g-mm": ("g", 1.0, "mm", 1.0, "g·mm²", 1.0),
    "kg-mm": ("kg", 1e-3, "mm", 1.0, "kg·mm²", 1e-3),
    "kg-m": ("kg", 1e-3, "m", 1e-3, "kg·m²", 1e-9),
}


def _f(x):
    return "{:.6g}".format(x) if abs(x) >= 1e6 or (x != 0 and abs(x) < 1e-3) else "{:.3f}".format(x)


def report(res, units="g-mm"):
    mu, mk, lu, lk, iu, ik = UNITS[units]
    L = []
    unknown = tr("未知", "unknown")
    if res["unknown"]:
        L.append(tr("下列零件没有材料（或材料里没有密度），质量和惯量算不出：",
                    "No material (or no density) for: ") + "、".join(res["unknown"]))
        L.append("")
    L.append(tr("质量 = ", "Mass = ") + (_f(res["mass"] * mk) + " " + mu if res["mass"] is not None else unknown))
    L.append(tr("体积 = ", "Volume = ") + _f(res["volume"] * lk ** 3) + " " + lu + "³")
    L.append(tr("表面积 = ", "Surface area = ") + _f(res["area"] * lk ** 2) + " " + lu + "²")
    c = res["com"]
    if c is not None:
        name = tr("体积中心", "Center of volume") if res.get("com_is_volume") else tr("质心", "Center of mass")
        L.append("{} ({}) : X = {}  Y = {}  Z = {}".format(name, lu, _f(c.x * lk), _f(c.y * lk), _f(c.z * lk)))
    if res["I_com"] is None:
        L.append(tr("惯性张量 = ", "Inertia tensor = ") + unknown)
        return "\n".join(L)
    ax = "XYZ"
    L.append("")
    L.append(tr("主惯性矩（在质心，{}）与主轴：", "Principal moments at the center of mass ({}) and axes:").format(iu))
    for k in range(3):
        a = res["axes"][k]
        L.append("  P{} = {}   ({}, {}, {})".format(k + 1, _f(res["moments"][k] * ik), _f(a.x), _f(a.y), _f(a.z)))
    for key, title in (("I_com", tr("惯性张量（在质心，与坐标轴平行，{}）：", "Inertia tensor at the center of mass, "
                                     "aligned with the output coordinate system ({}):")),
                       ("I_origin", tr("惯性张量（在坐标原点，{}）：", "Inertia tensor at the output coordinate "
                                       "system origin ({}):"))):
        L.append("")
        L.append(title.format(iu))
        T = res[key]
        for i in range(3):
            L.append("  " + "   ".join("I{}{} = {}".format(ax[i], ax[j], _f(T[i][j] * ik)) for j in range(3)))
    return "\n".join(L)


# ---------------------------------------------------------------- 对话框
class MassPropertiesDialog:
    def __init__(self, doc, selection=None):
        from PySide import QtGui

        try:
            from PySide import QtWidgets
        except ImportError:
            QtWidgets = QtGui
        import FreeCADGui as Gui

        global _LAST_DIALOG
        self.doc = doc
        self.selection = selection
        self.dlg = QtWidgets.QDialog(Gui.getMainWindow())
        self.dlg.setObjectName("WQ_MassPropertiesDialog")
        self.dlg.setWindowTitle(tr("质量属性", "Mass Properties"))
        lay = QtWidgets.QVBoxLayout(self.dlg)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(tr("单位：", "Units:")))
        self.units = QtWidgets.QComboBox()
        self.units.setObjectName("WQ_MassUnits")
        for k in UNITS:
            m, _a, l, _b, i, _c = UNITS[k]
            self.units.addItem("{}, {}, {}".format(m, l, i), k)
        row.addWidget(self.units)
        row.addStretch(1)
        self.recalc = QtWidgets.QPushButton(tr("重算", "Recalculate"))
        self.copy = QtWidgets.QPushButton(tr("复制", "Copy"))
        row.addWidget(self.recalc)
        row.addWidget(self.copy)
        lay.addLayout(row)
        self.parts = QtWidgets.QLabel()
        self.parts.setWordWrap(True)
        lay.addWidget(self.parts)
        self.text = QtWidgets.QPlainTextEdit()
        self.text.setObjectName("WQ_MassText")
        self.text.setReadOnly(True)
        f = self.text.font()
        f.setFamily("Consolas")
        self.text.setFont(f)
        lay.addWidget(self.text)
        self.dlg.resize(640, 480)
        self.units.currentIndexChanged.connect(lambda *_: self.show())
        self.recalc.clicked.connect(self.run)
        self.copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(self.text.toPlainText()))
        _LAST_DIALOG = self
        self.run()

    def run(self):
        self.result = compute(bodies_of_document(self.doc, self.selection))
        names = ["{}（{}）".format(p["label"], p["material"] or tr("无材料", "no material")) for p in self.result["parts"]]
        self.parts.setText(tr("参与计算：", "Included: ") + "、".join(names))
        self.show()

    def show(self):
        self.text.setPlainText(report(self.result, self.units.currentData()))
        self.dlg.show()


class MassPropertiesCommand:
    def GetResources(self):
        return {"MenuText": tr("质量属性", "Mass Properties"),
                "ToolTip": tr("质量、体积、表面积、质心、惯性张量、主惯性矩（选了零件就只算选中的）",
                              "Mass, volume, surface area, center of mass, inertia tensor and principal moments")}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        import FreeCADGui as Gui

        sel = [s.Object.Name for s in Gui.Selection.getSelectionEx("", 0)]
        subs = []
        for s in Gui.Selection.getSelectionEx("", 0):
            for sub in s.SubElementNames or []:
                if sub:
                    subs.append(sub.split(".")[0])
        MassPropertiesDialog(FreeCAD.ActiveDocument, subs or sel or None)
