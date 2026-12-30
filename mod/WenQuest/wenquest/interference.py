"""干涉检查、间隙验证（细则-对标SW-3 第 1 步，对标表 5.6；SolidWorks 的“干涉检查”“间隙验证”）。

- 干涉检查：装配里的零件（或选中的几个）两两先比包围盒，重叠了再求布尔交（OCCT），交出来体积 > 0 的算干涉，
  列出零件对和干涉体积（mm³）；可选“贴合也算干涉”（体积为 0 但两者接触，例如面重合）。
- 间隙验证：两两求最近距离（distToShape），小于给定值的列出来，并给出最近的两点。
数值都由 OCCT 算，不估。结果显示用临时对象（红色的干涉体、间隙连线），关面板时删掉。
"""

import FreeCAD

from .i18n import tr
from .fcapi import global_placement

TEMP_GROUP = "WQ_CheckResults"  # 临时结果放在这个组里，关面板时整组删掉
TOUCH_TOL = 1e-6  # 最近距离小于它算“接触”
_LAST_PANEL = None  # 测试用：最近打开的面板


# ---------------------------------------------------------------- 读装配
def assembly_of(doc):
    for o in doc.Objects:
        if o.TypeId == "Assembly::AssemblyObject":
            return o
    return None


class Item:
    """装配里的一个零件实例：实例对象（App::Link 或零件本身）、显示名、世界坐标下的形体。"""

    def __init__(self, obj, label, shape, root=None, sub=""):
        self.obj = obj
        self.label = label
        self.shape = shape
        self.root = root  # 选择用：根对象 + 子路径
        self.sub = sub

    def __repr__(self):
        return "Item({})".format(self.label)


def _is_joint(o):
    return o.TypeId.startswith("Assembly::Joint") or o.TypeId in ("Assembly::JointGroup", "Assembly::ViewGroup",
                                                                  "Assembly::BomGroup", "Assembly::SimulationGroup")


def items_of(asm):
    """装配体里所有零件实例（子装配展开），形体已变换到装配体所在的世界坐标。"""
    import Part

    out = []

    def walk(container, prefix):
        for o in getattr(container, "Group", []):
            if _is_joint(o) or o.TypeId.startswith("App::Origin") or o.TypeId == "App::DocumentObjectGroup":
                continue
            target = o.getLinkedObject(True) if hasattr(o, "getLinkedObject") else o
            if target is None:
                continue
            sub = prefix + o.Name + "."
            if target.TypeId in ("Assembly::AssemblyObject", "App::Part"):
                walk(target, sub)
                continue
            if not hasattr(target, "Shape") or target.Shape.isNull() or not target.Shape.Solids:
                continue
            try:
                shape = Part.getShape(asm, sub, needSubElement=False, transform=True)
            except Exception:
                continue
            if shape.isNull():
                continue
            shape = shape.copy()
            shape.transformShape(global_placement(asm).toMatrix())
            label = o.Label if o.Label != target.Label else target.Label
            out.append(Item(o, label, shape, asm, sub))

    walk(asm, "")
    walk = None  # 拆掉递归闭包的自引用环，收集到的零件和形体随函数返回即释放，不留给垃圾回收
    return out


def _solid(shape):
    import Part

    sols = shape.Solids
    if len(sols) == 1:
        return sols[0]
    return Part.makeCompound(sols)


# ---------------------------------------------------------------- 干涉
def interferences(items, include_touch=False):
    """两两干涉。返回 [(a, b, 体积 mm³, 交出来的形体或 None)]，体积大的在前。贴合（体积 0、接触）在
    include_touch=True 时也列出，体积记 0。"""
    out = []
    for i in range(len(items)):
        a = items[i]
        ba = a.shape.BoundBox
        for b in items[i + 1:]:
            bb = b.shape.BoundBox
            if not ba.intersect(bb):  # 包围盒连接触都没有
                continue
            common = None
            vol = 0.0
            try:
                common = _solid(a.shape).common(_solid(b.shape))
                vol = common.Volume if not common.isNull() else 0.0
            except Exception:
                common = None
            if vol > 1e-6:
                out.append((a, b, vol, common))
            elif include_touch:
                try:
                    d = a.shape.distToShape(b.shape)[0]
                except Exception:
                    continue
                if d < TOUCH_TOL:
                    out.append((a, b, 0.0, None))
    out.sort(key=lambda r: -r[2])
    return out


# ---------------------------------------------------------------- 螺纹联接的名义重叠
# 普通螺纹粗牙螺距（GB/T 193，= ISO 261）：标准件的规格只写 M4 时查这里
COARSE = {"M1": .25, "M1.2": .25, "M1.4": .3, "M1.6": .35, "M1.8": .35, "M2": .4, "M2.2": .45, "M2.5": .45, "M3": .5, "M3.5": .6,
          "M4": .7, "M4.5": .75, "M5": .8, "M6": 1, "M7": 1, "M8": 1.25, "M9": 1.25, "M10": 1.5, "M11": 1.5, "M12": 1.75,
          "M14": 2, "M16": 2, "M18": 2.5, "M20": 2.5, "M22": 2.5, "M24": 3, "M27": 3, "M30": 3.5, "M33": 3.5, "M36": 4,
          "M39": 4, "M42": 4.5, "M45": 4.5, "M48": 5, "M52": 5, "M56": 5.5, "M60": 5.5, "M64": 6}


def _threaded(item):
    """带螺纹的标准件（紧固件插件里的螺栓、螺钉、紧定螺钉、螺母）：(大径 d, 螺距 P, 轴线上一点, 轴线方向)；不是返回 None。
    垫圈、销、挡圈的规格也写 M4 或直径，但没有螺纹，不算。"""
    o = item.obj.getLinkedObject(True) if hasattr(item.obj, "getLinkedObject") else item.obj
    typ = getattr(o, "Type", "") or getattr(o, "type", "")
    if not hasattr(o, "Diameter") or not typ:
        return None
    try:
        import FastenersCmd as fc

        from . import stdparts, thread

        stdparts.register_gb()
        row = fc.FSScrewCommandTable.get(getattr(o, "baseType", typ)) or fc.FSScrewCommandTable.get(typ)
        no = {getattr(fc, stdparts.GROUP_VARS[g], g) for g in ("Washer", "Pins")} | {getattr(fc, "RetainingRingGroup", None)}
        if row is None or row[fc.CMD_GROUP] in no:
            return None
        size = str(o.Diameter).replace("(", "").replace(")", "").replace("X", "x")
        d, P = thread.parse(size if "x" in size else "{}x{}".format(size, COARSE[size]))
    except Exception:
        return None
    cyl = [f for f in item.shape.Faces if f.Surface.TypeId == "Part::GeomCylinder" and f.Surface.Radius <= d / 2 + 0.05]
    if cyl:                                           # 轴线取最大的那个螺杆（螺母的螺孔）圆柱面
        f = max(cyl, key=lambda q: (round(q.Surface.Radius, 3), q.Area))
        return d, P, f.Surface.Center, f.Surface.Axis
    pl = global_placement(item.obj)
    return d, P, pl.Base, pl.Rotation.multVec(FreeCAD.Vector(0, 0, 1))


def is_thread_overlap(a, b, common, tol=0.02):
    """这处重叠只是螺纹联接的画法造成的吗：螺钉按大径画、螺孔按底孔画，重叠成一个薄圆筒。
    条件都要满足，差一条就仍算真干涉：一方是带螺纹的标准件；重叠部分全在螺纹小径 d3 和大径 d 之间；
    重叠部分的圆柱面都和螺纹同轴（螺钉装偏了不算）。"""
    import Part

    if common is None or common.isNull():
        return False
    for it in (a, b):
        t = _threaded(it)
        if t is None:
            continue
        d, P, c, ax = t
        L = common.BoundBox.DiagonalLength + (common.BoundBox.Center - c).Length + 10
        line = Part.makeLine(c - ax * L, c + ax * L)
        if common.distToShape(line)[0] < (d - 1.22687 * P) / 2 - tol:
            continue
        # 大径以外只许剩一点点：螺钉头下面的过渡圆角（比大径粗 0.1–0.4 mm）会咬到孔口
        out = common.cut(Part.makeCylinder(d / 2 + tol, 2 * L, c - ax * L, ax))
        if not out.isNull() and out.Volume > 0.01 * common.Volume:
            continue
        cyl = [f.Surface for f in common.Faces if f.Surface.TypeId == "Part::GeomCylinder"]
        if all(abs(abs(s.Axis.dot(ax)) - 1) < 1e-6 and (s.Center - c).cross(ax).Length < tol for s in cyl):
            return True
    return False


def split_threads(results):
    """干涉结果分两组：(真干涉, 螺纹联接的名义重叠)。"""
    real, nominal = [], []
    for r in results:
        (nominal if r[2] > 0 and is_thread_overlap(r[0], r[1], r[3]) else real).append(r)
    return real, nominal


def clearances(items, limit):
    """两两最近距离 < limit 的零件对。返回 [(a, b, 距离 mm, 点 1, 点 2)]，距离小的在前。干涉的距离记 0。"""
    out = []
    for i in range(len(items)):
        a = items[i]
        ba = a.shape.BoundBox
        for b in items[i + 1:]:
            bb = b.shape.BoundBox
            # 包围盒之间的距离已经 >= limit 就不必算
            gap = max(ba.XMin - bb.XMax, bb.XMin - ba.XMax, ba.YMin - bb.YMax, bb.YMin - ba.YMax,
                      ba.ZMin - bb.ZMax, bb.ZMin - ba.ZMax, 0.0)
            if gap >= limit:
                continue
            try:
                d, pairs, _info = a.shape.distToShape(b.shape)
            except Exception:
                continue
            if d < limit:
                p1, p2 = pairs[0] if pairs else (None, None)
                out.append((a, b, d, p1, p2))
    out.sort(key=lambda r: r[2])
    return out


# ---------------------------------------------------------------- 显示结果
def clear_results(doc):
    g = doc.getObject(TEMP_GROUP)
    if g is None:
        return
    for o in list(g.Group):
        doc.removeObject(o.Name)
    doc.removeObject(g.Name)


def _group(doc):
    g = doc.getObject(TEMP_GROUP)
    if g is None:
        g = doc.addObject("App::DocumentObjectGroup", TEMP_GROUP)
        g.Label = tr("检查结果（临时）", "Check results (temporary)")
    return g


def show_interference(doc, common):
    """把干涉体做成红色临时对象。"""
    if common is None or common.isNull():
        return None
    o = doc.addObject("Part::Feature", "WQ_Interference")
    o.Shape = common
    _group(doc).addObject(o)
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.ShapeColor = (1.0, 0.0, 0.0)
        vo.LineColor = (1.0, 0.0, 0.0)
        vo.Transparency = 0
    return o


def show_gap(doc, p1, p2):
    """两个最近点之间画一条临时连线。"""
    import Part

    if p1 is None or p2 is None or (p1 - p2).Length < 1e-9:
        return None
    o = doc.addObject("Part::Feature", "WQ_Gap")
    o.Shape = Part.makeLine(p1, p2)
    _group(doc).addObject(o)
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.LineColor = (1.0, 0.4, 0.0)
        vo.LineWidth = 3
    return o


# ---------------------------------------------------------------- 每个实例自己的透明度
def _own_material(vo):
    """App::Link 自己的材质：1.1.4 是 ShapeMaterial（一个材质），26.3 是 ShapeAppearance（材质表，第一个管整体）。没有返回 None。"""
    if hasattr(vo, "ShapeMaterial"):
        return vo.ShapeMaterial
    look = getattr(vo, "ShapeAppearance", None)
    return look[0] if look else None


def _set_own_material(vo, m):
    if hasattr(vo, "ShapeMaterial"):
        vo.ShapeMaterial = m
    else:
        vo.ShapeAppearance = (m,) + tuple(vo.ShapeAppearance[1:])


def get_transparency(obj):
    """零件实例的透明度（0–100）。App::Link 打开了“覆盖材质”时读自己的材质。"""
    vo = getattr(obj, "ViewObject", None)
    if vo is None:
        return None
    if getattr(vo, "OverrideMaterial", False):
        m = _own_material(vo)
        if m is not None:
            return int(round(m.Transparency * 100))
    return getattr(vo, "Transparency", None)


def save_look(obj):
    """记下实例的显示状态，用于复原。"""
    vo = getattr(obj, "ViewObject", None)
    if vo is None:
        return None
    look = {"t": getattr(vo, "Transparency", None)}
    if hasattr(vo, "OverrideMaterial"):
        look["override"] = vo.OverrideMaterial
        m = _own_material(vo)
        look["mat_t"] = m.Transparency if m is not None else None
    return look


def set_transparency(obj, t):
    """只改这一个实例：同一零件的多个 App::Link 共用零件的显示，所以 Link 用自己的覆盖材质。"""
    vo = getattr(obj, "ViewObject", None)
    if vo is None:
        return
    if hasattr(vo, "OverrideMaterial") and _own_material(vo) is not None:
        if not vo.OverrideMaterial:
            vo.OverrideMaterial = True
        m = _own_material(vo)
        m.Transparency = t / 100.0
        _set_own_material(vo, m)
    elif hasattr(vo, "Transparency"):
        vo.Transparency = t


def restore_look(obj, look):
    vo = getattr(obj, "ViewObject", None)
    if vo is None or not look:
        return
    if "override" in look:
        if look.get("mat_t") is not None:
            m = _own_material(vo)
            m.Transparency = look["mat_t"]
            _set_own_material(vo, m)
        vo.OverrideMaterial = look["override"]
    elif look.get("t") is not None:
        vo.Transparency = look["t"]


# ---------------------------------------------------------------- 面板
class CheckPanel:
    """干涉检查 / 间隙验证的任务面板。mode = "interference" 或 "clearance"。"""

    def __init__(self, doc, items, mode):
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        self.doc = doc
        self.items = items
        self.mode = mode
        self.results = []
        self._saved = {}
        w = QtWidgets.QWidget()
        w.setWindowTitle(tr("干涉检查", "Interference Detection") if mode == "interference"
                         else tr("间隙验证", "Clearance Verification"))
        lay = QtWidgets.QVBoxLayout(w)
        self.info = QtWidgets.QLabel(tr("零件 {} 个", "{} components").format(len(items)))
        lay.addWidget(self.info)
        if mode == "interference":
            self.touch = QtWidgets.QCheckBox(tr("贴合（面重合）也算干涉", "Treat coincidence as interference"))
            lay.addWidget(self.touch)
            self.threads = QtWidgets.QCheckBox("")      # 螺纹联接（名义）单独一组，缺省不列
            self.threads.setVisible(False)
            self.threads.toggled.connect(self.run)
            lay.addWidget(self.threads)
            self.limit = None
        else:
            row = QtWidgets.QHBoxLayout()
            row.addWidget(QtWidgets.QLabel(tr("最小间隙 (mm)", "Minimum clearance (mm)")))
            self.limit = QtWidgets.QDoubleSpinBox()
            self.limit.setDecimals(3)
            self.limit.setRange(0.0, 1e6)
            self.limit.setValue(1.0)
            row.addWidget(self.limit)
            lay.addLayout(row)
            self.touch = None
        self.run_btn = QtWidgets.QPushButton(tr("计算", "Calculate"))
        self.run_btn.clicked.connect(self.run)
        lay.addWidget(self.run_btn)
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            [tr("零件 A", "Component A"), tr("零件 B", "Component B"),
             tr("干涉体积 (mm³)", "Volume (mm³)") if mode == "interference" else tr("间隙 (mm)", "Clearance (mm)")])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.itemSelectionChanged.connect(self._picked)
        lay.addWidget(self.table)
        self.summary = QtWidgets.QLabel("")
        lay.addWidget(self.summary)
        self.form = w
        global _LAST_PANEL
        _LAST_PANEL = self
        self.run()

    def run(self):
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        clear_results(self.doc)
        if self.mode == "interference":
            real, nominal = split_threads(interferences(self.items, self.touch.isChecked()))
            self.nominal = nominal
            self.threads.setVisible(bool(nominal))
            self.threads.setText(tr("也列出螺纹联接的名义重叠（{} 处，不是干涉）",
                                    "Also list nominal thread overlaps ({}, not interferences)").format(len(nominal)))
            self.results = real + (nominal if self.threads.isChecked() else [])
        else:
            self.results = clearances(self.items, self.limit.value())
        self.table.setRowCount(len(self.results))
        self.shown = []  # 每行对应的临时对象（红色干涉体 / 橙色间隙线）
        for r, res in enumerate(self.results):
            a, b, val = res[0], res[1], res[2]
            for c, t in enumerate((a.label, b.label, ("{:.3f}".format(val) if self.mode != "interference" or res not in self.nominal
                                               else tr("{:.3f}（螺纹）", "{:.3f} (thread)").format(val)))):
                self.table.setItem(r, c, QtWidgets.QTableWidgetItem(t))
            if self.mode == "interference":
                self.shown.append(show_interference(self.doc, res[3]))
            else:
                self.shown.append(show_gap(self.doc, res[3], res[4]))
        if self.mode == "interference" and self.results:
            self._see_through()
        if self.mode == "interference":
            text = tr("干涉 {} 处", "{} interferences").format(len(real)) if real else tr("没有干涉", "No interference")
            if nominal:
                text += tr("；另有螺纹联接 {} 处（螺钉画大径、螺孔画底孔，不是干涉）",
                           "; plus {} threaded joints (drawn at major / tap diameter, not an interference)").format(len(nominal))
            self.summary.setText(text)
        else:
            self.summary.setText(tr("间隙不足 {} 处", "{} clearances below the limit").format(len(self.results))
                                 if self.results else tr("间隙都够", "All clearances are sufficient"))
        self.doc.recompute()

    def _see_through(self, pair=(), others=60, chosen=40):
        """零件变半透明，红色干涉体才看得见（SolidWorks 也是这样）：选中的一对 chosen，其余 others。"""
        for it in self.items:
            if it.obj.Name not in self._saved:
                self._saved[it.obj.Name] = save_look(it.obj)
            set_transparency(it.obj, chosen if it in pair else others)

    def _picked(self):
        """选一行：这对零件半透明（40 %）、其余几乎透明（85 %）。不改选择：零件或干涉体一选中就变成选中色，
        把红色干涉体盖住（12-03 本机实测发现选中零件后红色看不清）。"""
        import FreeCADGui as Gui

        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            return
        a, b = self.results[rows[0]][0], self.results[rows[0]][1]
        self._see_through((a, b), others=85, chosen=40)
        Gui.Selection.clearSelection()

    def _restore(self):
        for name, look in self._saved.items():
            o = self.doc.getObject(name)
            if o is not None:
                restore_look(o, look)
        self._saved = {}

    def _close(self):
        import FreeCADGui as Gui

        self._restore()
        clear_results(self.doc)
        self.doc.recompute()
        Gui.Control.closeDialog()

    def accept(self):
        self._close()
        return True

    def reject(self):
        self._close()
        return True

    def getStandardButtons(self):
        return 0x00200000  # Close


def _items_for_command():
    """选中了零件就只查选中的（至少两个），否则查整个装配。"""
    import FreeCADGui as Gui

    doc = FreeCAD.ActiveDocument
    asm = assembly_of(doc) if doc else None
    if asm is None:
        return doc, []
    items = items_of(asm)
    picked = set()
    for s in Gui.Selection.getSelectionEx("", 0):
        for sub in s.SubElementNames or [""]:
            picked.add((s.Object.Name, sub.split(".")[0] if sub else ""))
    if picked:
        chosen = [it for it in items if any(it.sub.startswith(n + ".") or it.obj.Name == n
                                            for (_r, n) in picked if n)]
        if len(chosen) >= 2:
            return doc, chosen
    return doc, items


class InterferenceCommand:
    MODE = "interference"

    def GetResources(self):
        if self.MODE == "interference":
            return {"MenuText": tr("干涉检查", "Interference Detection"),
                    "ToolTip": tr("找出装配里互相穿进去的零件，列出干涉体积（选了零件就只查选中的）",
                                  "Find components that intersect and report the interference volume")}
        return {"MenuText": tr("间隙验证", "Clearance Verification"),
                "ToolTip": tr("列出间隙小于给定值的零件对和实际最小间隙",
                              "List component pairs closer than a given clearance")}

    def IsActive(self):
        doc = FreeCAD.ActiveDocument
        return bool(doc and assembly_of(doc))

    def Activated(self):
        import FreeCADGui as Gui

        doc, items = _items_for_command()
        if len(items) < 2:
            return
        Gui.Control.closeDialog()
        Gui.Control.showDialog(CheckPanel(doc, items, self.MODE))


class ClearanceCommand(InterferenceCommand):
    MODE = "clearance"
