"""有限元“扭矩”（细则-对标SW-33 甲9；SolidWorks Simulation 的“扭矩”）。

FreeCAD 的有限元只有力和压力；圆零件上没有直边，连用力凑一个扭矩都指不了方向。
做法：选一圈孔的孔壁（同样大小、轴线平行、在同一个分布圆上、均匀分布），每个孔加一个切向力 T /（孔数 × 分布圆半径）——
螺钉传扭就是这样把力压在孔壁上的。正的扭矩按右手定则绕孔的轴线。单个轴面加扭矩这里不做。
"""

import math

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TYPE = "WQTorque"


def ring(faces):
    """[(零件, "FaceN")] → (分布圆圆心, 轴向, 半径, [各孔中心])；不成一圈就说明原因。"""
    cs, axis, rad = [], None, None
    for o, n in faces:
        f = o.Shape.getElement(n)
        s = f.Surface
        if s.TypeId != "Part::GeomCylinder":
            raise ValueError(tr("扭矩要选孔壁（圆柱面）", "Select hole walls (cylindrical faces)"))
        a = V(s.Axis)
        a.normalize()
        if axis is None:
            axis = a if a[max(range(3), key=lambda k: abs(a[k]))] > 0 else -a      # 轴向统一朝坐标正向
            rad = s.Radius
        if abs(abs(a.dot(axis)) - 1) > 1e-6 or abs(s.Radius - rad) > 1e-4:
            raise ValueError(tr("要选同一圈孔：孔径一样、轴线平行", "Select one ring of holes: same size, parallel axes"))
        ts = [(p.Point - s.Center).dot(a) for p in f.Vertexes]
        cs.append(s.Center + a * ((min(ts) + max(ts)) / 2))
    keep = []
    for (o, n), c in zip(faces, cs):                                       # 一个孔壁分成两半的，只留一半的编号会让力加倍
        if any((c - q).cross(axis).Length < 1e-4 for q in keep):
            raise ValueError(tr("同一个孔选了两次", "The same hole is picked twice"))
        keep.append(c)
    if len(cs) < 2:
        raise ValueError(tr("至少选两个孔", "Select at least two holes"))
    mid = V()
    for c in cs:
        mid += c * (1.0 / len(cs))
    r = [((c - mid) - axis * (c - mid).dot(axis)).Length for c in cs]
    if min(r) < 1e-3 or max(r) - min(r) > 1e-3:
        raise ValueError(tr("这些孔不是均匀分布的一圈（整圈都要选上）", "These holes are not one evenly spaced ring (pick the whole ring)"))
    return mid, axis, sum(r) / len(r), cs


def add_torque(faces, torque_nm, analysis=None):
    """返回 [力]：每个孔一个切向力。"""
    import ObjectsFem

    from .fembearing import analysis_of

    if not torque_nm:
        raise ValueError(tr("扭矩不能是 0", "The torque must not be zero"))
    mid, axis, r, cs = ring(faces)
    doc = faces[0][0].Document
    an = analysis or analysis_of(doc)
    group = doc.addObject("App::DocumentObjectGroup", "TorqueHelpers")
    group.Label = tr("扭矩 {:g} N·m 的方向线", "Direction lines of torque {:g} N·m").format(torque_nm)
    out = []
    for k, ((o, n), c) in enumerate(zip(faces, cs), 1):
        t = axis.cross((c - mid) - axis * (c - mid).dot(axis))
        t.normalize()
        if torque_nm < 0:
            t = -t
        line = doc.addObject("Part::Line", "TorqueDir")
        line.X1, line.Y1, line.Z1 = c
        line.X2, line.Y2, line.Z2 = c + t * 10
        line.Visibility = False
        group.addObject(line)
        f = ObjectsFem.makeConstraintForce(doc, "TorqueForce")
        f.addProperty("App::PropertyString", "WQType", "Base", "")
        f.WQType = TYPE
        f.setEditorMode("WQType", 2)
        f.addProperty("App::PropertyFloat", "TorqueShare", "WenQuest", tr("这个孔分到的扭矩 N·m", "Torque carried by this hole, N·m"))
        f.TorqueShare = torque_nm / len(cs)
        f.References = [(o, (n,))]
        f.Force = FreeCAD.Units.Quantity("{!r} N".format(abs(torque_nm) * 1000.0 / (len(cs) * r)))
        f.Direction = (line, ("Edge1",))
        f.Reversed = False
        f.Label = tr("扭矩 {:g} N·m（{}/{}）", "Torque {:g} N·m ({}/{})").format(torque_nm, k, len(cs))
        an.addObject(f)
        out.append(f)
    group.Visibility = False
    doc.recompute()
    for f, c in zip(out, cs):
        want = axis.cross((c - mid) - axis * (c - mid).dot(axis)) * (1 if torque_nm > 0 else -1)
        if f.DirectionVector.dot(want) < 0:
            f.Reversed = True
    doc.recompute()
    return out


# ---------------------------------------------------------------- 命令
class TorqueDialog:
    def __init__(self, faces):
        import FreeCADGui as Gui

        try:
            from PySide import QtWidgets
        except ImportError:
            from PySide import QtGui as QtWidgets

        _mid, axis, r, cs = ring(faces)
        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_TorqueDialog")
        d.setWindowTitle(tr("扭矩", "Torque"))
        f = QtWidgets.QFormLayout(d)
        f.addRow(QtWidgets.QLabel(tr("{} 个孔，分布圆 Ø{:.4g}，轴向 ({:g}, {:g}, {:g})", "{} holes on PCD Ø{:.4g}, axis ({:g}, {:g}, {:g})")
                                  .format(len(cs), 2 * r, *(round(x, 4) + 0.0 for x in axis))))
        self.value = QtWidgets.QDoubleSpinBox()
        self.value.setObjectName("WQ_TorqueValue")
        self.value.setDecimals(3)
        self.value.setRange(-1e7, 1e7)
        self.value.setSuffix(" N·m")
        f.addRow(tr("扭矩（右手定则，反向填负数）", "Torque (right-hand rule, negative to reverse)"), self.value)
        self.each = QtWidgets.QLabel("")
        f.addRow(tr("每个孔的切向力", "Tangential force per hole"), self.each)
        self.value.valueChanged.connect(lambda t: self.each.setText("{:.1f} N".format(abs(t) * 1000 / (len(cs) * r))))
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("确定", "OK"))
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)


class TorqueCommand:
    def GetResources(self):
        return {"MenuText": tr("扭矩", "Torque"),
                "ToolTip": tr("先选一圈孔的孔壁（整圈），再点：填 N·m，按切向力加在每个孔上",
                              "Select the walls of one full ring of holes, then run: enter N·m, applied as a tangential force on each hole"),
                "Pixmap": "FEM_ConstraintForce"}

    def IsActive(self):
        from .fembearing import _picked

        return len(_picked()) > 1

    def Activated(self):
        from . import mates
        from .fembearing import _picked

        faces = _picked()
        try:
            dlg = TorqueDialog(faces)
        except ValueError as e:
            mates._message(str(e))
            return None

        def done(result):
            if not result:
                return
            doc = faces[0][0].Document
            doc.openTransaction(tr("扭矩", "Torque"))
            try:
                add_torque(faces, dlg.value.value())
                doc.commitTransaction()
            except ValueError as e:
                doc.abortTransaction()
                mates._message(str(e))

        dlg.dlg.finished.connect(done)
        dlg.dlg.open()
        return dlg
