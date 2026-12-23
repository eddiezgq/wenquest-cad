"""就地配合（锁定）和转角驱动（细则-对标SW-28 第 1、2 项，平缝机卡点 5、6、7）。

FreeCAD 建关节时会把两个零件的元素对齐，零件被“吸”过去；写进去的偏移每次重算又按元素重新算，留不住。
关节自带“分离”（Detach）开关：打开后连接坐标就是写进去的那个。这里都用它：
- 就地配合：连接坐标取第一个元素的位置和方向，第二个零件的连接坐标定在同一处——零件一动不动，相对位置就此定下。
  类型是“锁定”（SolidWorks 的 Lock）时两个零件焊在一起；也可以是转动、滑动、圆柱、球铰（轴线取第一个元素的）。
- 转角驱动：给一个转动（圆柱）配合定转角，转整圈。FreeCAD 的“角度”关节量的是两个 z 轴的夹角，0°、180° 时方向定不下来，
  求解器会卡住还报“成功”。做法：两个连接坐标的 z 都垂直于转轴，参考的那个跟着目标角转，让关节始终工作在 90°；
  大角度分成不超过 10° 的小步走；每走一步量一遍真实转角，没转到就报出来。
"""

import json
import math

import FreeCAD

from . import mates
from .i18n import tr

V = FreeCAD.Vector
LOCK = "WQHere"
DRIVE = "WQAngleDrive"
STEP = 10.0
TOL = 1e-4                       # 度
KINDS = ("Fixed", "Revolute", "Slider", "Cylindrical", "Ball")


# ---------------------------------------------------------------- 就地配合
def _parts(asm):
    return [o for o in asm.Group if hasattr(o, "Placement") and not o.TypeId.startswith("Assembly::")]


def _bare_joint(asm, kind, ref1, ref2, label):
    """建关节但不求解、不挪零件。"""
    import JointObject
    import UtilsAssembly

    j = mates.joint_group(asm).newObject("App::FeaturePython", "Joint")
    JointObject.Joint(j, JointObject.JointTypes.index(kind))
    if FreeCAD.GuiUp and getattr(j, "ViewObject", None) is not None:
        JointObject.ViewProviderJoint(j.ViewObject)
    if label:
        j.Label = label
    j.Detach1 = j.Detach2 = True
    j.Reference1, j.Reference2 = ref1, ref2
    j.Placement1 = UtilsAssembly.findPlacement(ref1)
    put(j, UtilsAssembly.getJcsGlobalPlc(j.Placement1, ref1))
    return j


def put(j, world1, world2=None):
    """两个连接坐标放到世界坐标的 world1、world2（缺省同一处）。"""
    import UtilsAssembly

    here = FreeCAD.Placement()
    j.Placement1 = UtilsAssembly.getJcsGlobalPlc(here, j.Reference1).inverse() * world1
    j.Placement2 = UtilsAssembly.getJcsGlobalPlc(here, j.Reference2).inverse() * (world2 or world1)


def _name(ref):
    p = mates._moving(ref)
    return p.Label if p is not None else "?"


def join_here(asm, ref1, ref2, kind="Fixed"):
    """按现在的位置接上。kind = Fixed 就是锁定。"""
    if mates._moving(ref1) is None or mates._moving(ref1) == mates._moving(ref2):
        raise ValueError(tr("要选两个不同零件上的元素", "Select elements on two different parts"))
    names = {"Fixed": tr("锁定", "Lock"), "Revolute": tr("就地转动", "Revolute in place"),
             "Slider": tr("就地滑动", "Slider in place"), "Cylindrical": tr("就地圆柱", "Cylindrical in place"),
             "Ball": tr("就地球铰", "Ball in place")}
    j = _bare_joint(asm, kind, ref1, ref2, "{} {} - {}".format(names[kind], _name(ref1), _name(ref2)))
    j.addProperty("App::PropertyString", LOCK, "WenQuest", tr("问渠就地配合：相对位置按装上时的", "WenQuest: mated in place"))
    setattr(j, LOCK, kind)
    j.setEditorMode(LOCK, 1)
    asm.Document.recompute()
    if asm.solve() != 0:
        raise ValueError(tr("和已有的配合冲突，求解不出来", "Conflicts with existing mates: cannot be solved"))
    return j


def locks_between(asm, ref1, ref2):
    return [j for j in mates.joints_between(asm, ref1, ref2, ("Fixed",)) if getattr(j, LOCK, "") == "Fixed"]


# ---------------------------------------------------------------- 转角驱动
def rotary_joints(asm):
    return [j for j in mates._joints(asm) if j.JointType in ("Revolute", "Cylindrical") and not getattr(j, "Suppressed", False)]


def drive_of(asm, joint):
    for j in mates._joints(asm):
        if DRIVE in j.PropertiesList and json.loads(getattr(j, DRIVE)).get("joint") == joint.Name:
            return j
    return None


def _state(d):
    return json.loads(getattr(d, DRIVE))


def _axis(d):
    """转轴：(点, 方向)，世界坐标。取被驱动的那个配合的第一个连接坐标的 z。"""
    p = mates._jcs(d.Document.getObject(_state(d)["joint"]), 0)
    return p.Base, p.Rotation.multVec(V(0, 0, 1))


def _dirs(d):
    """(零件 1 上的零位方向, 零件 2 上的零位方向)，世界坐标。"""
    import UtilsAssembly

    s = _state(d)
    out = []
    for ref, v in ((d.Reference1, s["zero1"]), (d.Reference2, s["zero2"])):
        out.append(UtilsAssembly.getJcsGlobalPlc(FreeCAD.Placement(), ref).Rotation.multVec(V(*v)))
    return out


def angle(d):
    """现在的真实转角（度，(-180, 180]），从零件的位置量，不看关节里填的数。"""
    a, b = _dirs(d)
    _p, z = _axis(d)
    return math.degrees(math.atan2(a.cross(b).dot(z), a.dot(b)))


def add_drive(asm, joint):
    """给转动配合加驱动，现在的位置记作 0°。已有就返回原来的。"""
    import UtilsAssembly

    old = drive_of(asm, joint)
    if old is not None:
        return old
    jcs = mates._jcs(joint, 0)
    x = jcs.Rotation.multVec(V(1, 0, 0))
    here = FreeCAD.Placement()
    zero = [UtilsAssembly.getJcsGlobalPlc(here, r).Rotation.inverted().multVec(x) for r in (joint.Reference1, joint.Reference2)]
    d = _bare_joint(asm, "Angle", joint.Reference1, joint.Reference2, tr("转角驱动 {}", "Angle drive {}").format(joint.Label))
    d.addProperty("App::PropertyString", DRIVE, "WenQuest", tr("问渠转角驱动（JSON）", "WenQuest angle drive (JSON)"))
    d.setEditorMode(DRIVE, 2)
    setattr(d, DRIVE, json.dumps({"joint": joint.Name, "zero1": list(zero[0]), "zero2": list(zero[1]), "value": 0.0}))
    _aim(d, 0.0)
    d.Angle = 90
    asm.Document.recompute()
    if asm.solve() != 0:
        asm.Document.removeObject(d.Name)
        raise ValueError(tr("这个配合转不动（别的配合已经把它定死了）", "This mate cannot turn: other mates already fix it"))
    return d


def _aim(d, value):
    """参考方向（零件 1 上）转到 value − 90°；从动的那个（零件 2 上）是它自己的零位方向。"""
    import UtilsAssembly

    a, b = _dirs(d)
    p, z = _axis(d)
    want = FreeCAD.Rotation(z, value - 90.0).multVec(a)
    here = FreeCAD.Placement()
    for k, v in (("1", want), ("2", b)):
        # 连接坐标的 z 指着 v、x 顺着转轴：垂直于转轴，两个 z 的夹角就是转角
        world = FreeCAD.Placement(p, FreeCAD.Rotation(z, v.cross(z) * -1, v, "ZXY"))
        ref = getattr(d, "Reference" + k)
        setattr(d, "Placement" + k, UtilsAssembly.getJcsGlobalPlc(here, ref).inverse() * world)


def _held(asm):
    """每个配合该保持不变的量。约束互相冲突时 FreeCAD 会悄悄丢掉一个配合、还报“成功”，只能自己量。"""
    out = []
    for j in mates._joints(asm):
        t = j.JointType
        if getattr(j, "Suppressed", False) or t not in KINDS:
            continue
        a, b = mates._jcs(j, 0), mates._jcs(j, 1)
        rel = a.inverse() * b
        z = rel.Rotation.multVec(V(0, 0, 1))
        p = rel.Base
        if t == "Ball":
            q = (p.x, p.y, p.z)
        elif t == "Revolute":
            q = (p.x, p.y, p.z, z.x, z.y, z.z)
        elif t == "Cylindrical":
            q = (p.x, p.y, z.x, z.y, z.z)
        else:
            x = rel.Rotation.multVec(V(1, 0, 0))
            q = (p.x, p.y, z.x, z.y, z.z, x.x, x.y, x.z) + ((p.z,) if t == "Fixed" else ())
        out.append((j.Label, q))
    return out


def torn(before, after, tol=1e-6):
    """被扯开的配合名。"""
    return [n for (n, a), (_n, b) in zip(before, after) if max(abs(x - y) for x, y in zip(a, b)) > tol]


def turn_to(d, value, step=STEP):
    """转到 value 度（可以超过一圈）。返回转到了没有；没转到时停在最后一个转得到的位置。"""
    asm = d.InList and next((o for g in d.InList for o in g.InList if o.TypeId == "Assembly::AssemblyObject"), None)
    asm = asm or mates.assembly_of(d.Document)
    s = _state(d)
    now = s["value"]
    k = step
    rule = _held(asm)
    d.Proxy.wq_torn = []
    while abs(value - now) > 1e-12:
        to = now + max(-k, min(k, value - now))
        keep = [(o, o.Placement) for o in _parts(asm)]
        _aim(d, to)
        ok = asm.solve() == 0 and abs((angle(d) - to + 180.0) % 360.0 - 180.0) < TOL
        bad = torn(rule, _held(asm)) if ok else []
        if ok and not bad:
            now = to
            continue
        d.Proxy.wq_torn = bad
        for o, p in keep:
            o.Placement = p
        _aim(d, now)
        if k < 0.6:                              # 半度都走不动：真的卡住了
            break
        k /= 4.0
    s["value"] = now
    setattr(d, DRIVE, json.dumps(s))
    asm.Document.recompute()
    return abs(value - now) < 1e-9


# ---------------------------------------------------------------- 命令
def _widgets():
    try:
        from PySide import QtWidgets
    except ImportError:
        from PySide import QtGui as QtWidgets
    from PySide import QtCore

    return QtCore, QtWidgets


class LockCommand(mates._MateCommand):
    MENU = ("锁定配合", "Lock Mate")
    TIP = ("先选两个零件上各一个元素（面、边都行），再点此命令：按现在的位置锁住，零件不挪；两个零件已经锁住时是解锁",
           "Select one element on each of two parts, then run: locks them where they are; runs again to unlock")

    def GetResources(self):
        return dict(super().GetResources(), Pixmap="Assembly_CreateJointFixed")

    def make(self, asm, refs):
        old = locks_between(asm, *refs)
        if old:
            for j in old:
                asm.Document.removeObject(j.Name)
            FreeCAD.Console.PrintMessage(tr("已解锁：{} - {}\n", "Unlocked: {} - {}\n").format(_name(refs[0]), _name(refs[1])))
            return
        kind = self.ask()
        if kind:
            join_here(asm, refs[0], refs[1], kind)

    def ask(self):
        """问类型：缺省锁定。"""
        import FreeCADGui as Gui

        _c, W = _widgets()
        d = W.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_LockMateDialog")
        d.setWindowTitle(tr(*self.MENU))
        f = W.QFormLayout(d)
        box = W.QComboBox()
        for k, zh, en in (("Fixed", "锁定（焊在一起）", "Lock (move together)"),
                          ("Revolute", "转动（绕第一个元素的轴线）", "Revolute (axis of the first element)"),
                          ("Slider", "滑动（沿第一个元素的轴线）", "Slider (axis of the first element)"),
                          ("Cylindrical", "又转又滑（第一个元素的轴线）", "Cylindrical (axis of the first element)"),
                          ("Ball", "球铰（第一个元素的中心）", "Ball (centre of the first element)")):
            box.addItem(tr(zh, en), k)
        f.addRow(tr("就地配合，零件不挪", "Mate in place, parts stay"), box)
        bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        bb.button(W.QDialogButtonBox.Ok).setText(tr("确定", "OK"))
        bb.button(W.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        ok = d.exec() if hasattr(d, "exec") else d.exec_()
        return box.currentData() if ok else None


class DrivePanel:
    """转角驱动的面板：填角度、拖滑块、播放一圈。关掉时缺省把驱动去掉（零件停在当前角度，可以再拖）。"""

    def __init__(self, asm, joint):
        import FreeCADGui as Gui

        C, W = _widgets()
        self.asm, self.doc = asm, asm.Document
        self.doc.openTransaction(tr("转角驱动", "Angle Drive"))
        self.drive = add_drive(asm, joint)
        self.busy = False
        self.dlg = d = W.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_AngleDriveDialog")
        d.setWindowTitle(tr("转角驱动", "Angle Drive"))
        f = W.QFormLayout(d)
        f.addRow(tr("配合", "Mate"), W.QLabel(joint.Label))
        now = _state(self.drive)["value"]
        self.spin = W.QDoubleSpinBox()
        self.spin.setRange(-36000, 36000)
        self.spin.setDecimals(3)
        self.spin.setSuffix(" °")
        self.spin.setKeyboardTracking(False)
        self.spin.setValue(now)
        f.addRow(tr("转角（打开时的位置是 0）", "Angle (0 = where it was first driven)"), self.spin)
        self.slider = W.QSlider(C.Qt.Horizontal)
        self.slider.setRange(0, 360)
        self.slider.setValue(int(round(now)) % 360)
        f.addRow(self.slider)
        self.play = W.QPushButton(tr("播放一圈", "Play one turn"))
        self.play.setCheckable(True)
        f.addRow(self.play)
        self.state = W.QLabel("")
        self.state.setWordWrap(True)
        f.addRow(self.state)
        self.drop = W.QCheckBox(tr("关闭时去掉驱动（零件停在当前角度）", "Remove the drive on close; parts stay"))
        self.drop.setChecked(True)
        f.addRow(self.drop)
        b = W.QPushButton(tr("关闭", "Close"))
        b.clicked.connect(d.accept)
        f.addRow(b)
        self.timer = C.QTimer(d)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._tick)
        self.spin.valueChanged.connect(self.go)
        self.slider.valueChanged.connect(lambda v: self.busy or self.spin.setValue(float(v)))
        self.play.toggled.connect(self._play)
        d.finished.connect(self._closed)

    def go(self, value):
        if self.busy:
            return True
        self.busy = True
        try:
            ok = turn_to(self.drive, value)
            real = _state(self.drive)["value"]
            self.spin.setValue(real)
            self.slider.setValue(int(round(real)) % 360)
            text = "" if ok else tr("没转到 {:g}°：停在 {:.3f}°（到极限位置、碰到限位，或者别的配合定死了）",
                                    "Did not reach {:g}°: stopped at {:.3f}° (limit position or fixed by other mates)").format(value, real)
            if not ok and self.drive.Proxy.wq_torn:
                text += tr("；再转会扯开：", "; going on would break: ") + ", ".join(self.drive.Proxy.wq_torn)
            self.state.setText(text)
            return ok
        finally:
            self.busy = False

    def _play(self, on):
        if on:
            self.end = self.spin.value() + 360.0
            self.timer.start()
        else:
            self.timer.stop()

    def _tick(self):
        v = min(self.spin.value() + 4.0, self.end)
        if not self.go(v) or v >= self.end:
            self.play.setChecked(False)

    def _closed(self, *_a):
        self.timer.stop()
        try:
            if self.drop.isChecked():
                self.doc.removeObject(self.drive.Name)
                self.doc.recompute()
            self.doc.commitTransaction()
        except Exception as e:                      # 文档已关
            FreeCAD.Console.PrintLog(str(e) + "\n")


class AngleDriveCommand:
    TIP = ("选一个转动配合（或者用转动配合连着的两个零件上各一个元素）再点：填角度、拖滑块或播放一圈，机构跟着转",
           "Select a revolute mate, or one element on each of the two parts it joins: set the angle, drag or play a full turn")

    def GetResources(self):
        return {"MenuText": tr("转角驱动", "Angle Drive"), "ToolTip": tr(*self.TIP), "Pixmap": "Assembly_CreateJointAngle"}

    def IsActive(self):
        doc = FreeCAD.ActiveDocument
        return bool(doc and mates.assembly_of(doc))

    def _joint(self):
        import FreeCADGui as Gui

        asm, refs = mates._selected_refs()
        if asm is None:
            return None, None
        turn = rotary_joints(asm)
        for o in Gui.Selection.getSelection():
            if o in turn:
                return asm, o
        if len(refs) == 2:
            js = mates.joints_between(asm, refs[0], refs[1], ("Revolute", "Cylindrical"))
            if js:
                return asm, js[0]
        rev = [j for j in turn if j.JointType == "Revolute"]
        return asm, rev[0] if len(rev) == 1 else None       # 只有一个转动配合：就是它

    def Activated(self):
        asm, j = self._joint()
        if j is None:
            mates._message(tr(*self.TIP))
            return None
        try:
            p = DrivePanel(asm, j)
        except ValueError as e:
            asm.Document.abortTransaction()
            mates._message(str(e))
            return None
        p.dlg.show()
        return p
