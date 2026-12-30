"""有限元“轴承支承”（细则-对标SW-28 第 5 项，平缝机卡点 20；SolidWorks Simulation 的“轴承夹具”）。

FreeCAD 的有限元只有“固定”“位移”约束。把整个轴承位圆柱面限死，轴就转不动、弯不了，简支成了固支，应力能差几十倍。
做法（轴在滚动轴承里能微微摆动 = 铰支）：在轴承位中点把轴切一刀（只切有限元用的副本，网格在切面上仍是连着的），
切出来的那一圈棱边限住径向；“固定端”再在圈上取一个点限住轴向——整圈都限轴向，圈的上下两边不能沿轴向错开，又成了固支。
副本跟着零件走：零件尺寸改了，副本、切口、约束引用一起更新。
限制：轴线要平行于坐标轴（FreeCAD 的位移约束按整体坐标给）；轴承当刚性，不算轴承刚度。
"""

import json

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TYPE = "WQFemCopy"
AX = "xyz"


def _seat(face):
    """圆柱面 → (中点, 轴向单位向量, 半径)。"""
    s = face.Surface
    if s.TypeId != "Part::GeomCylinder":
        raise ValueError(tr("轴承支承要选圆柱面（轴承位）", "Select cylindrical faces (bearing seats)"))
    a = V(s.Axis)
    a.normalize()
    ts = [(p.Point - s.Center).dot(a) for p in face.Vertexes]
    return s.Center + a * ((min(ts) + max(ts)) / 2), a, s.Radius


def _axis_index(a):
    i = max(range(3), key=lambda k: abs(a[k]))
    if abs(abs(a[i]) - 1) > 1e-6:
        raise ValueError(tr("轴线要平行于 x、y 或 z 轴：先把零件摆正再分析", "The shaft axis must be parallel to x, y or z: align the part first"))
    return i


class FemCopy:
    """有限元用的零件副本：在每个轴承位中点切开（复合实体，网格相连）。"""

    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkSubList", "Seats", "WenQuest", tr("轴承位圆柱面", "Bearing seat faces"))
        obj.addProperty("App::PropertyLink", "Source", "WenQuest", tr("原零件", "Part"))
        obj.addProperty("App::PropertyString", "Supports", "WenQuest", tr("约束（JSON）", "Supports (JSON)"))
        obj.setEditorMode("Supports", 2)
        obj.addProperty("App::PropertyString", "WQType", "Base", "")
        obj.WQType = TYPE
        obj.setEditorMode("WQType", 2)
        obj.Supports = "[]"

    def seats(self, obj):
        out = []
        for o, subs in obj.Seats:
            out += [_seat(o.Shape.getElement(s)) for s in ([subs] if isinstance(subs, str) else subs)]
        return out

    def execute(self, obj):
        import Part
        from BOPTools import SplitAPI

        src = obj.Source.Shape
        L = src.BoundBox.DiagonalLength + 10
        planes = []
        for c, a, _r in self.seats(obj):
            planes.append(Part.Plane(c, a).toShape(-L, L, -L, L))
        obj.Shape = SplitAPI.slice(src, planes, "CompSolid") if planes else src.copy()
        self.link(obj)

    def link(self, obj):
        """约束重新指到切出来的那几圈棱边上。"""
        doc = obj.Document
        for (c, a, r), names in zip(self.seats(obj), json.loads(obj.Supports)):
            ring = ring_edges(obj.Shape, c, a, r)
            if not ring:
                raise ValueError(tr("轴承位切出来的圈不完整", "The bearing ring could not be cut"))
            rad, axial = doc.getObject(names[0]), doc.getObject(names[1]) if names[1] else None
            if rad is not None:
                rad.References = [(obj, tuple("Edge%d" % i for i in ring))]
            if axial is not None:
                p = obj.Shape.Edges[ring[0] - 1].Vertexes[0].Point
                n = min(range(len(obj.Shape.Vertexes)), key=lambda k: (obj.Shape.Vertexes[k].Point - p).Length)
                axial.References = [(obj, ("Vertex%d" % (n + 1),))]

    def dumps(self):
        return None

    def loads(self, state):
        return None


def ring_edges(shape, c, a, r):
    """切面上半径 r 的那一圈棱边号。"""
    return [i + 1 for i, e in enumerate(shape.Edges)
            if e.Curve.TypeId == "Part::GeomCircle" and abs(e.Curve.Radius - r) < 1e-6 and (e.Curve.Location - c).Length < 1e-6
            and abs(abs(e.Curve.Axis.dot(a)) - 1) < 1e-9]


def analysis_of(doc):
    """当前分析；没有就新建一个（带 CalculiX 求解器）。"""
    if FreeCAD.GuiUp:
        import FemGui

        a = FemGui.getActiveAnalysis()
        if a is not None and a.Document == doc:
            return a
    a = next((o for o in doc.Objects if o.TypeId == "Fem::FemAnalysis"), None)
    if a is None:
        import ObjectsFem

        a = ObjectsFem.makeAnalysis(doc, "Analysis")
        a.addObject(ObjectsFem.makeSolverCalculiXCcxTools(doc, "SolverCcxTools"))
    if FreeCAD.GuiUp:
        import FemGui

        FemGui.setActiveAnalysis(a)
    return a


def add_bearings(seats, analysis=None):
    """seats = [(零件, "FaceN", "fixed" | "floating")]，同一个零件。返回 (副本, [约束])。"""
    import ObjectsFem

    part = seats[0][0]
    if any(o != part for o, _f, _k in seats):
        raise ValueError(tr("一次选同一个零件上的轴承位", "Select seats on one part at a time"))
    if not any(k == "fixed" for _o, _f, k in seats):
        raise ValueError(tr("至少一个“固定端”：都是游动端，轴会沿轴向跑掉", "At least one fixed bearing, or the shaft floats axially"))
    idx = [_axis_index(_seat(part.Shape.getElement(f))[1]) for _o, f, _k in seats]
    doc = part.Document
    an = analysis or analysis_of(doc)
    copy = doc.addObject("Part::FeaturePython", "FemCopy")
    FemCopy(copy)
    copy.Label = tr("{}（有限元副本）", "{} (FEM copy)").format(part.Label)
    copy.Source = part
    copy.Seats = [(part, (f,)) for _o, f, _k in seats]
    if FreeCAD.GuiUp:
        copy.ViewObject.Proxy = 0
    made, names = [], []
    for n, ((_o, f, kind), i) in enumerate(zip(seats, idx)):
        row = []
        for part_ in ("radial", "axial"):
            if part_ == "axial" and kind != "fixed":
                row.append("")
                continue
            c = ObjectsFem.makeConstraintDisplacement(doc, "Bearing" + part_.capitalize())
            c.Label = tr("轴承{} {}", "Bearing {} {}").format(n + 1, tr("径向", "radial") if part_ == "radial" else tr("轴向", "axial"))
            for k in range(3):
                hold = (k != i) if part_ == "radial" else (k == i)
                setattr(c, AX[k] + "Free", not hold)
                setattr(c, AX[k] + "Displacement", 0.0)
            an.addObject(c)
            made.append(c)
            row.append(c.Name)
        names.append(row)
    copy.Supports = json.dumps(names)
    for m in an.Group:                                # 网格画在原零件上的，改到副本上
        if getattr(m, "Shape", None) == part or getattr(m, "Part", None) == part:
            setattr(m, "Shape" if hasattr(m, "Shape") else "Part", copy)
    doc.recompute()
    if FreeCAD.GuiUp:
        part.ViewObject.Visibility = False
    return copy, made


# ---------------------------------------------------------------- 命令
def _picked():
    import FreeCADGui as Gui

    out = []
    for s in Gui.Selection.getSelectionEx():
        for n, sh in zip(s.SubElementNames, s.SubObjects):
            if n.startswith("Face") and sh.Surface.TypeId == "Part::GeomCylinder":
                out.append((s.Object, n))
    return out


class BearingDialog:
    def __init__(self, faces):
        import FreeCADGui as Gui

        try:
            from PySide import QtWidgets
        except ImportError:
            from PySide import QtGui as QtWidgets

        self.faces = faces
        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_BearingSupportDialog")
        d.setWindowTitle(tr("轴承支承", "Bearing Support"))
        f = QtWidgets.QFormLayout(d)
        self.kinds = []
        for i, (o, n) in enumerate(faces):
            c, _a, r = _seat(o.Shape.getElement(n))
            box = QtWidgets.QComboBox()
            box.addItem(tr("固定端（限径向和轴向）", "Fixed (radial and axial)"), "fixed")
            box.addItem(tr("游动端（只限径向）", "Floating (radial only)"), "floating")
            box.setCurrentIndex(0 if i == 0 else 1)
            f.addRow(tr("Ø{:g}，中点 ({:.4g}, {:.4g}, {:.4g})", "Ø{:g}, centre ({:.4g}, {:.4g}, {:.4g})").format(2 * r, c.x, c.y, c.z), box)
            self.kinds.append(box)
        note = QtWidgets.QLabel(tr("轴在轴承里能微微摆动（铰支）；轴承当刚性。", "The shaft can tilt in the bearing (pinned); the bearing is rigid."))
        note.setWordWrap(True)
        f.addRow(note)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("确定", "OK"))
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)

    def seats(self):
        return [(o, n, b.currentData()) for (o, n), b in zip(self.faces, self.kinds)]


class BearingSupportCommand:
    def GetResources(self):
        return {"MenuText": tr("轴承支承", "Bearing Support"),
                "ToolTip": tr("先选轴上的轴承位圆柱面（可以一次选几个）再点：按铰支加约束，一端固定、其余游动",
                              "Select the bearing seats on the shaft, then run: pinned supports, one fixed and the others floating"),
                "Pixmap": "FEM_ConstraintBearing"}

    def IsActive(self):
        return bool(_picked())

    def Activated(self):
        faces = _picked()
        if not faces:
            return None
        dlg = BearingDialog(faces)

        def done(result):
            if not result:
                return
            doc = faces[0][0].Document
            doc.openTransaction(tr("轴承支承", "Bearing Support"))
            try:
                add_bearings(dlg.seats())
                doc.commitTransaction()
            except ValueError as e:
                doc.abortTransaction()
                from . import mates

                mates._message(str(e))

        dlg.dlg.finished.connect(done)
        dlg.dlg.open()
        return dlg
