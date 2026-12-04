"""圆角补缺（细则-对标SW-4 第 2 步，对标表 3.5）：变半径、面圆角、完整圆角、圆角专家。

- 变半径：OCCT 变半径圆角（Shape.makeFillet(r1, r2, edges)），边的起点半径 r1、终点半径 r2。
- 面圆角：两组面，对两组之间的公共边倒同一个半径的圆角；两组面不相邻就报错，不硬做。
- 完整圆角：侧面 1、中间面、侧面 2；两侧面是平行平面、中间面是和它们垂直的平面时，中间面换成半径 = 两侧面
  距离一半的半圆柱面（切掉中间面下 r 深的一层，再补上半圆柱）；不是这种情况就报错。
- 圆角专家：列出实体里所有等半径圆角（FreeCAD 的圆角和问渠的面圆角），按半径分组，一组一起改。
"""

import FreeCAD

from . import pdfeature
from .i18n import tr

TOL = 1e-7


def _elements(shape, names):
    return [shape.getElement(n) for n in names]


# ---------------------------------------------------------------- 变半径
class VariableFillet(pdfeature.Feature):
    TYPE = "WQVariableFillet"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyStringList", "Edges", "Fillet", tr("要倒圆角的边（前一个特征上的名字）", "Edges"))
        obj.addProperty("App::PropertyLength", "RadiusStart", "Fillet", tr("边起点的半径", "Radius at edge start"))
        obj.addProperty("App::PropertyLength", "RadiusEnd", "Fillet", tr("边终点的半径", "Radius at edge end"))
        obj.RadiusStart, obj.RadiusEnd = 1.0, 2.0

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        edges = _elements(base, obj.Edges)
        return base.makeFillet(float(obj.RadiusStart), float(obj.RadiusEnd), edges)


def variable_fillet(body, edges, r1, r2):
    obj = pdfeature.new_feature(body, "PartDesign::FeaturePython", "VariableFillet", VariableFillet,
                                tr("变半径圆角", "Variable Fillet"),
                                {"Edges": list(edges), "RadiusStart": r1, "RadiusEnd": r2})
    body.Document.recompute()
    return obj


# ---------------------------------------------------------------- 面圆角
def shared_edges(shape, faces_a, faces_b):
    """两组面之间的公共边名。"""
    fa = [shape.getElement(n) for n in faces_a]
    fb = [shape.getElement(n) for n in faces_b]
    out = []
    for i, e in enumerate(shape.Edges, 1):
        if any(e.isSame(x) for f in fa for x in f.Edges) and any(e.isSame(x) for f in fb for x in f.Edges):
            out.append("Edge{}".format(i))
    return out


class FaceFillet(pdfeature.Feature):
    TYPE = "WQFaceFillet"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyStringList", "Faces1", "Fillet", tr("第一组面", "Face set 1"))
        obj.addProperty("App::PropertyStringList", "Faces2", "Fillet", tr("第二组面", "Face set 2"))
        obj.addProperty("App::PropertyLength", "Radius", "Fillet", tr("半径", "Radius"))
        obj.Radius = 1.0

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        names = shared_edges(base, obj.Faces1, obj.Faces2)
        if not names:
            raise ValueError(tr("这两组面不相交（没有公共边），做不了面圆角", "the two face sets do not meet"))
        return base.makeFillet(float(obj.Radius), _elements(base, names))


def face_fillet(body, faces1, faces2, r):
    obj = pdfeature.new_feature(body, "PartDesign::FeaturePython", "FaceFillet", FaceFillet,
                                tr("面圆角", "Face Fillet"),
                                {"Faces1": list(faces1), "Faces2": list(faces2), "Radius": r})
    body.Document.recompute()
    return obj


# ---------------------------------------------------------------- 完整圆角
def _plane(face):
    s = face.Surface
    if s.__class__.__name__ != "Plane":
        return None
    n = face.normalAt(*face.Surface.parameter(face.CenterOfMass))
    return face.CenterOfMass, n


def full_round_tools(base, side1, center, side2):
    """完整圆角的切除块和补上的半圆柱。不是“两侧面平行、中间面与它们垂直”的平面时抛 ValueError。"""
    import Part

    s1 = _plane(base.getElement(side1))
    s2 = _plane(base.getElement(side2))
    cf = base.getElement(center)
    c = _plane(cf)
    if not (s1 and s2 and c):
        raise ValueError(tr("完整圆角只支持平面：两侧面平行、中间面和它们垂直", "full round needs planar faces"))
    (p1, m1), (p2, m2), (pc, n) = s1, s2, c
    if abs(abs(m1.dot(m2)) - 1) > 1e-9 or abs(n.dot(m1)) > 1e-9:
        raise ValueError(tr("完整圆角只支持：两侧面平行、中间面和它们垂直", "side faces must be parallel"))
    m = FreeCAD.Vector(m1).normalize()
    w = abs((p2 - p1).dot(m))
    if w < TOL:
        raise ValueError(tr("两侧面重合", "side faces coincide"))
    r = w / 2.0
    n = FreeCAD.Vector(n).normalize()  # 中间面朝外的法向
    a = m.cross(n).normalize()  # 圆柱轴向（a、m、n 成右手系）
    ts = [v.Point.dot(a) for v in cf.Vertexes]
    t0, t1 = min(ts), max(ts)
    lo = min(p1.dot(m), p2.dot(m))  # 两侧面沿 m 的范围
    hc = pc.dot(n)  # 中间面沿 n 的位置
    # 局部坐标：x = a，y = m，z = n
    rot = FreeCAD.Rotation(FreeCAD.Matrix(a.x, m.x, n.x, 0, a.y, m.y, n.y, 0, a.z, m.z, n.z, 0, 0, 0, 0, 1))
    origin = a * t0 + m * lo + n * (hc - r)
    box = Part.makeBox(t1 - t0, w, r + 1.0)  # 往外多 1 mm（外面没有材料）
    box.Placement = FreeCAD.Placement(origin, rot)
    cyl = Part.makeCylinder(r, t1 - t0, FreeCAD.Vector(0, r, 0), FreeCAD.Vector(1, 0, 0))
    cyl.Placement = FreeCAD.Placement(origin, rot)
    return box, cyl.common(box), r


class FullRoundFillet(pdfeature.Feature):
    TYPE = "WQFullRoundFillet"

    def __init__(self, obj):
        super().__init__(obj)
        obj.addProperty("App::PropertyString", "Side1", "Fillet", tr("侧面 1", "Side face 1"))
        obj.addProperty("App::PropertyString", "Center", "Fillet", tr("中间面", "Center face"))
        obj.addProperty("App::PropertyString", "Side2", "Fillet", tr("侧面 2", "Side face 2"))
        obj.addProperty("App::PropertyLength", "Radius", "Fillet", tr("半径（由两侧面距离定）", "Radius (from sides)"))
        obj.setEditorMode("Radius", 1)

    def compute(self, obj):
        base = pdfeature.base_shape(obj)
        box, half, r = full_round_tools(base, obj.Side1, obj.Center, obj.Side2)
        if abs(float(obj.Radius) - r) > 1e-9:
            obj.Radius = r
        return base.cut(box).fuse(half)


def full_round(body, side1, center, side2):
    obj = pdfeature.new_feature(body, "PartDesign::FeaturePython", "FullRoundFillet", FullRoundFillet,
                                tr("完整圆角", "Full Round Fillet"),
                                {"Side1": side1, "Center": center, "Side2": side2})
    body.Document.recompute()
    return obj


# ---------------------------------------------------------------- 圆角专家
def fillets_of(body):
    """实体里的等半径圆角：[(对象, 半径)]，按模型树顺序。"""
    out = []
    for o in body.Group:
        if o.TypeId == "PartDesign::Fillet":
            out.append((o, float(o.Radius)))
        elif getattr(o, "WQType", "") == "WQFaceFillet":
            out.append((o, float(o.Radius)))
    return out


def groups(body):
    """按半径分组：[(半径, [对象…])]，半径从小到大。"""
    g = {}
    for o, r in fillets_of(body):
        g.setdefault(round(r, 6), []).append(o)
    return sorted(g.items())


def set_group_radius(body, old_r, new_r):
    """把半径为 old_r 的一组圆角都改成 new_r，重算。返回改了几个。"""
    doc = body.Document
    doc.openTransaction(tr("圆角专家", "FilletXpert"))
    n = 0
    for o, r in fillets_of(body):
        if abs(r - old_r) < 1e-6:
            o.Radius = new_r
            n += 1
    doc.recompute()
    doc.commitTransaction()
    return n


# ---------------------------------------------------------------- 命令
def _tip_and_body():
    body = pdfeature.active_body()
    return body, (body.Tip if body else None)


class VariableFilletCommand:
    def GetResources(self):
        return {"MenuText": tr("变半径圆角", "Variable Size Fillet"),
                "ToolTip": tr("先选边：边的起点、终点各填一个半径", "Select edges, then give the start and end radius")}

    def IsActive(self):
        return pdfeature.active_body() is not None and any(s[2].startswith("Edge") for s in pdfeature.selected_subs())

    def Activated(self):
        body, _tip = _tip_and_body()
        edges = [leaf for _o, _s, leaf in pdfeature.selected_subs() if leaf.startswith("Edge")]
        vals = pdfeature.ASK["numbers"](tr("变半径圆角", "Variable Size Fillet"),
                                        [(tr("起点半径", "Start radius"), 1.0, "mm", 0.001, 1e4),
                                         (tr("终点半径", "End radius"), 2.0, "mm", 0.001, 1e4)])
        if vals:
            variable_fillet(body, edges, vals[0], vals[1])


class FaceFilletCommand:
    def GetResources(self):
        return {"MenuText": tr("面圆角", "Face Fillet"),
                "ToolTip": tr("选两个（或更多）面：第一个选的面是第一组，其余是第二组；在它们相交处倒圆角",
                              "Select faces: the first is set 1, the rest are set 2")}

    def IsActive(self):
        return pdfeature.active_body() is not None and \
            len([s for s in pdfeature.selected_subs() if s[2].startswith("Face")]) >= 2

    def Activated(self):
        body, _tip = _tip_and_body()
        faces = [leaf for _o, _s, leaf in pdfeature.selected_subs() if leaf.startswith("Face")]
        vals = pdfeature.ASK["numbers"](tr("面圆角", "Face Fillet"), [(tr("半径", "Radius"), 2.0, "mm", 0.001, 1e4)])
        if vals:
            face_fillet(body, faces[:1], faces[1:], vals[0])


class FullRoundCommand:
    def GetResources(self):
        return {"MenuText": tr("完整圆角", "Full Round Fillet"),
                "ToolTip": tr("按顺序选三个面：侧面 1、中间面、侧面 2；中间面变成半圆柱面",
                              "Select side face 1, the center face, side face 2")}

    def IsActive(self):
        return pdfeature.active_body() is not None and \
            len([s for s in pdfeature.selected_subs() if s[2].startswith("Face")]) == 3

    def Activated(self):
        body, _tip = _tip_and_body()
        f = [leaf for _o, _s, leaf in pdfeature.selected_subs() if leaf.startswith("Face")]
        full_round(body, f[0], f[1], f[2])


_LAST_EXPERT = None


class FilletExpert:
    """圆角专家面板：按半径分组的表，选一组、填新半径、点“改这一组”。"""

    def __init__(self, body):
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        global _LAST_EXPERT
        self.body = body
        self.form = QtWidgets.QWidget()
        self.form.setObjectName("WQ_FilletExpert")
        self.form.setWindowTitle(tr("圆角专家", "FilletXpert"))
        lay = QtWidgets.QVBoxLayout(self.form)
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("半径", "Radius"), tr("个数", "Count"), tr("圆角", "Fillets")])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        lay.addWidget(self.table)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(tr("新半径", "New radius")))
        self.radius = QtWidgets.QDoubleSpinBox()
        self.radius.setDecimals(4)
        self.radius.setRange(0.001, 1e4)
        self.radius.setSuffix(" mm")
        row.addWidget(self.radius)
        self.apply = QtWidgets.QPushButton(tr("改这一组", "Change this group"))
        row.addWidget(self.apply)
        lay.addLayout(row)
        self.apply.clicked.connect(self.change_selected)
        self.table.itemSelectionChanged.connect(self._picked)
        _LAST_EXPERT = self
        self.refresh()

    def refresh(self):
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        self.groups = groups(self.body)
        self.table.setRowCount(len(self.groups))
        for i, (r, objs) in enumerate(self.groups):
            for j, text in enumerate(("{:g}".format(r), str(len(objs)), "、".join(o.Label for o in objs))):
                self.table.setItem(i, j, QtWidgets.QTableWidgetItem(text))
        self.table.resizeColumnsToContents()

    def _picked(self):
        rows = sorted({i.row() for i in self.table.selectedItems()})
        if rows:
            self.radius.setValue(self.groups[rows[0]][0])

    def change(self, row, new_r):
        old_r = self.groups[row][0]
        n = set_group_radius(self.body, old_r, new_r)
        self.refresh()
        return n

    def change_selected(self):
        rows = sorted({i.row() for i in self.table.selectedItems()})
        if rows:
            self.change(rows[0], self.radius.value())

    def accept(self):
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        return True

    def reject(self):
        return self.accept()

    def getStandardButtons(self):
        return 0x00200000  # 关闭


class FilletExpertCommand:
    def GetResources(self):
        return {"MenuText": tr("圆角专家", "FilletXpert"),
                "ToolTip": tr("列出零件里所有圆角，按半径分组，一组一起改", "List fillets by radius and change a group")}

    def IsActive(self):
        return pdfeature.active_body() is not None

    def Activated(self):
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        Gui.Control.showDialog(FilletExpert(pdfeature.active_body()))
