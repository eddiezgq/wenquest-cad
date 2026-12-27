"""装配剖视（细则-对标SW-27 第 10 项，平缝机卡点 19）：剖开装配体，轴、销、键、螺钉、螺母这些实心件按不剖画。

GB/T 4458.6：剖切平面通过轴线（或对称面）时，实心的轴、销、键、螺纹紧固件按不剖绘制；剖切平面垂直于轴线时照常剖。
FreeCAD 的剖视图能排除零件，但只按“整个对象”排除、装配里的实例不好选，剖面线也分不出零件。

做法：做一个“装配剖切形体”（不改零件）——要剖的零件各自切掉朝观察者的那一半，不剖的整个留下，再出一个普通视图，
遮挡关系由消隐线算法自己处理。剖面线一个零件一种：相邻零件方向相反或间距不同，同一个零件各处一致（GB/T 4457.5）。
滚动轴承的滚珠不剖。零件改了、装配动了，形体和剖面线跟着重算。
"""

import math
import re

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TYPE = "WQAsmSection"
FLAG = "WQNotSectioned"                 # 记在零件上：用户在对话框里改过的“不剖 / 剖”
BEARING = re.compile("轴承|[Bb]earing|GB/T 27[0-9]|GB/T 28[0-9]|GB/T 29[0-9]")
SOLID_NAME = re.compile("(轴|销|键|螺钉|螺栓|螺柱|螺母|垫圈|铆钉)$|(?i:\\b(shaft|spindle|axle|pin|key|screw|bolt|stud|nut|washer|rivet)s?)$")
PATTERNS = ((1, 3.0), (-1, 3.0), (1, 2.0), (-1, 2.0), (1, 4.5), (-1, 4.5))      # (方向, 图纸上的间距)


# ---------------------------------------------------------------- 哪些不剖
def _named(part):
    from . import bom, custprops

    return custprops.get(part).get("Description") or bom.part_name(part)


def rule(part):
    """按国标缺省剖不剖：标准件里除轴承以外都不剖；名称以“轴、销、键、螺钉……”结尾的不剖（轴承座、轴套照剖）。"""
    from . import bom

    std = bom.standard_name(part)
    if std:
        return not BEARING.search(std)
    name = re.sub(r"[\s\d._-]+$|[（(].*?[)）]$", "", _named(part))
    return bool(SOLID_NAME.search(name))


def is_uncut(part):
    """用户在对话框里定过的听用户的，否则按规则。"""
    from . import custprops

    v = getattr(custprops.owner(part), FLAG, "")
    return v == "yes" if v in ("yes", "no") else rule(part)


def remember(part, uncut):
    from . import custprops

    o = custprops.owner(part)
    if FLAG not in o.PropertiesList:
        if uncut == rule(part):
            return
        o.addProperty("App::PropertyString", FLAG, custprops.GROUP, tr("剖视时不剖（yes / no）", "Not sectioned (yes / no)"))
    setattr(o, FLAG, "" if uncut == rule(part) else ("yes" if uncut else "no"))


def main_axis(shape):
    """最大的圆柱面（同一根轴线的加在一起）的轴线：(点, 方向)；没有圆柱面返回 None。"""
    sums = {}
    for f in shape.Faces:
        s = f.Surface
        if s.TypeId != "Part::GeomCylinder":
            continue
        a = V(s.Axis)
        if (a.x, a.y, a.z) < (-a.x, -a.y, -a.z):
            a = a * -1
        foot = s.Center - a * s.Center.dot(a)
        key = tuple(round(c, 3) + 0.0 for c in (a.x, a.y, a.z, foot.x, foot.y, foot.z))
        sums.setdefault(key, [0.0, foot, a])[0] += f.Area
    if not sums:
        return None
    _s, p, a = max(sums.values(), key=lambda t: t[0])
    return p, a


def default_plane(asm, normal):
    """剖切面放哪：最长的一根“不剖”的轴的轴线（和剖切面平行的），没有就取装配中间。返回沿 normal 的位置。"""
    from . import bom

    best = None
    for o, part in bom._instances(asm):
        if not is_uncut(part) or bom.standard_name(part):
            continue
        ax = main_axis(o.Shape)
        if ax and abs(ax[1].dot(normal)) < 1e-6 and (best is None or o.Shape.BoundBox.DiagonalLength > best[0]):
            best = (o.Shape.BoundBox.DiagonalLength, ax[0].dot(normal))
    return best[1] if best else asm.Shape.BoundBox.Center.dot(normal)


# ---------------------------------------------------------------- 剖切形体
def _ball(solid):
    return all(f.Surface.TypeId == "Part::GeomSphere" for f in solid.Faces)


def pieces(asm, normal, at, names=None):
    """每个实例剖完剩下的：[(实例, 零件, 形体, 剖了吗)]。全在剖切面前面的零件拿掉。"""
    import Part

    from . import bom, drawviews

    n = V(normal)
    n.normalize()
    x = n.cross(V(0, 0, 1) if abs(n.z) < 0.9 else V(1, 0, 0))
    x.normalize()
    y = n.cross(x)
    out = []
    for o, part in bom._instances(asm):
        sh = o.Shape
        if sh.isNull():
            continue
        lo, hi = _depth(sh, n)
        if lo >= at - 1e-6:
            continue                                  # 整个在前面：剖掉了
        if hi <= at + 1e-6:
            out.append((o, part, sh.copy(), False))
            continue
        uncut = o.Name in names if names is not None else is_uncut(part)
        ax = main_axis(sh) if uncut else None
        if uncut and not (ax and abs(abs(ax[1].dot(n)) - 1) < 1e-6):
            out.append((o, part, sh.copy(), False))
            continue
        L = sh.BoundBox.DiagonalLength * 2 + 10       # 垂直于轴线剖：照常画剖面线
        c = sh.BoundBox.Center
        org = c - x * L - y * L + n * (at - c.dot(n))
        box = Part.makeBox(2 * L, 2 * L, 2 * L)
        box.Placement = FreeCAD.Placement(org, FreeCAD.Rotation(x, y, n, "ZXY"))
        keep = []
        for s in sh.Solids:
            a, b = _depth(s, n)
            if a >= at - 1e-6:
                continue
            keep.append(s.copy() if _ball(s) or b <= at + 1e-6 else s.cut(box))
        if keep:
            out.append((o, part, keep[0] if len(keep) == 1 else Part.makeCompound(keep), True))
    return out


def _depth(shape, n):
    """沿 n 的范围。用紧包围盒（BoundBox 对曲面有余量）。"""
    if max(abs(n.x), abs(n.y), abs(n.z)) > 1 - 1e-9:
        bb = shape.optimalBoundingBox()
        i = max(range(3), key=lambda k: abs(n[k]))
        a, b = ((bb.XMin, bb.XMax), (bb.YMin, bb.YMax), (bb.ZMin, bb.ZMax))[i]
        return (a, b) if n[i] > 0 else (-b, -a)
    from . import drawviews

    return drawviews._extent(shape, n)


class AsmSection:
    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLink", "Assembly", "Section", tr("被剖的装配体", "Assembly"))
        obj.addProperty("App::PropertyVector", "Direction", "Section", tr("剖切面法向（朝观察者）", "Plane normal (towards the viewer)"))
        obj.addProperty("App::PropertyFloat", "At", "Section", tr("剖切面沿法向的位置（mm）", "Plane position along the normal (mm)"))
        obj.addProperty("App::PropertyStringList", "Uncut", "Section", tr("不剖的零件（实例名）", "Parts left whole (instance names)"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "")
        obj.WQType = TYPE
        obj.setEditorMode("WQType", 2)

    def execute(self, obj):
        import Part

        from . import drawviews

        got = pieces(obj.Assembly, V(obj.Direction), obj.At, set(obj.Uncut))
        if not got:
            raise ValueError(tr("剖切面没切到装配", "the cutting plane misses the assembly"))
        obj.Shape = Part.makeCompound([p[2] for p in got])
        for v in obj.InList:
            if v.isDerivedFrom("TechDraw::DrawViewPart") and drawviews.HATCH_TAGS in v.PropertiesList:
                drawviews._pending.add((v.Document.Name, v.Name))

    def dumps(self):
        return None

    def loads(self, state):
        return None


# ---------------------------------------------------------------- 剖面线
def cut_faces(shape, n, at):
    """剖切面上的面。"""
    return [f for f in shape.Faces if f.Surface.TypeId == "Part::GeomPlane"
            and abs(abs(f.Surface.Axis.dot(n)) - 1) < 1e-9 and abs(f.CenterOfMass.dot(n) - at) < 1e-5]


def _key(o, part):
    from . import bom

    std = bom.standard_name(part)
    return std or "{}#{}".format(part.Document.Name, part.Name)


def patterns(cut):
    """cut = [(键, [面])]：每种零件一种剖面线，挨着的不同。返回 {键: (方向, 间距)}。"""
    faces = {}
    for k, fs in cut:
        faces.setdefault(k, []).extend(fs)
    keys = sorted(faces, key=lambda k: -sum(f.Area for f in faces[k]))
    got = {}
    for k in keys:
        near = {got[j] for j in got if any(a.BoundBox.intersect(_grow(b.BoundBox)) and a.distToShape(b)[0] < 0.05
                                           for a in faces[k] for b in faces[j])}
        got[k] = next((i for i in range(len(PATTERNS)) if i not in near), 0)
    return {k: PATTERNS[i] for k, i in got.items()}


def _grow(bb):
    b = FreeCAD.BoundBox(bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)
    b.enlarge(0.1)
    return b


def hatch(view):
    """给装配剖视打剖面线。返回 {实例名: 线段数}；不剖的零件不在里面。"""
    import Part

    from . import bom, cosmetic, drawviews

    sec = view.Source[0]
    if drawviews.HATCH_TAGS not in view.PropertiesList:
        view.addProperty("App::PropertyStringList", drawviews.HATCH_TAGS, "WenQuest", tr("问渠画的剖面线", "WenQuest hatch lines"))
        view.setEditorMode(drawviews.HATCH_TAGS, 2)
    for t in getattr(view, drawviews.HATCH_TAGS):
        try:
            view.removeCosmeticEdge(t)
        except Exception:
            pass
    if not cosmetic._geometry_ready(view):
        return {}
    u, v, n = drawviews._axes(view.Direction, view.XDirection)
    k = drawviews._scale_of(view)
    got = pieces(sec.Assembly, V(sec.Direction), sec.At, set(sec.Uncut))
    cut = [(o, _key(o, part), cut_faces(sh, n, sec.At)) for o, part, sh, was in got if was]
    pat = patterns([(key, fs) for _o, key, fs in cut])
    # 前面还有东西的只有不剖的零件（和滚珠）：剖面线被它们挡住的那一截不画
    front = [(sh, _depth(sh, n)[1], sh.BoundBox) for _o, _p, sh, was in got if _depth(sh, n)[1] > sec.At + 1e-3]
    tags, count = [], {}
    for o, key, fs in cut:
        sign, mm = pat[key]
        d = u + v * sign
        d.normalize()
        perp = n.cross(d)
        for f in fs:
            c, R = f.BoundBox.Center, f.BoundBox.DiagonalLength
            step = (mm if min(f.BoundBox.DiagonalLength, math.sqrt(f.Area)) * k > 6 else mm / 2) / k
            base = c.dot(perp)
            first = math.floor((base - R / 2) / step) * step      # 线从同一个起点数：一个零件断成几块的剖面线对得上
            lines = []
            for i in range(int(R / step) + 3):
                p = c + perp * (first + i * step - base)
                lines.append(Part.makeLine(p - d * R, p + d * R))
            for e in f.common(Part.makeCompound(lines)).Edges:
                a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
                for a, b in _seen(a, b, n, front, k):
                    tags.append(view.makeCosmeticLine3D(a, b, 1, drawviews.THIN))
                    count[o.Name] = count.get(o.Name, 0) + 1
    setattr(view, drawviews.HATCH_TAGS, [t for t in tags if t])
    view.Document.recompute()
    return count


def _seen(a, b, n, front, k):
    """线段 ab 没被挡住的几截。"""
    from . import bom

    L = (b - a).Length
    if L * k < 0.3:
        return []
    m = [s for s in front if s[2].intersect(_grow(FreeCAD.BoundBox(*(list(map(min, a, b)) + list(map(max, a, b))))))
         or _over(s[2], a, b, n)]
    if not m:
        return [(a, b)]
    N = max(2, int(math.ceil(L * k / 1.0)))
    ok = [not bom._blocked(a + (b - a) * ((i + 0.5) / N), n, 1e4, m) for i in range(N)]
    out, i = [], 0
    while i < N:
        if not ok[i]:
            i += 1
            continue
        j = i
        while j < N and ok[j]:
            j += 1
        out.append((a + (b - a) * (i / N), a + (b - a) * (j / N)))
        i = j
    return out


def _over(bb, a, b, n):
    """bb 在视线方向上盖着 ab 吗（粗判）。"""
    for i in range(3):
        if abs(n[i]) > 1e-6:
            continue
        lo, hi = sorted((a[i], b[i]))
        if hi < (bb.XMin, bb.YMin, bb.ZMin)[i] or lo > (bb.XMax, bb.YMax, bb.ZMax)[i]:
            return False
    return True


# ---------------------------------------------------------------- 出视图
def frame(view, how):
    """how = 'across'：在所选视图里横着切一刀，从下往上看（选俯视图得主视方向的剖视）；'same'：方向和所选视图一样。
    返回 (法向, 右方向)。"""
    from . import drawviews

    u, v, n = drawviews._axes(view.Direction, view.XDirection)
    return (v * -1, u) if how == "across" else (n, u)


def assembly_in(view):
    from . import bom

    for s in view.Source:
        if s.TypeId == "Assembly::AssemblyObject":
            return s
    return bom.assembly_of(view.Document)


def _keep_inside(page, view, cut, up):
    """剖视图连同标题顶到图框外（压上边的对中符号）：两个视图一起往下挪，下面的留在图框里。"""
    from . import removedsection as rs

    over = float(cut.Y) + up - (float(page.PageHeight) - 15.0)
    low = min((b[2] for b in rs._view_boxes(page, None)), default=0.0) - 20.0
    d = min(over, low)
    if d <= 0:
        return
    base = next((o for o in view.InList if o.TypeId == "TechDraw::DrawProjGroup"), view)
    base.Y = float(base.Y) - d
    cut.Y = float(cut.Y) - d


def add_asm_section(view, how="across", at=None, uncut=None, xy=None):
    """给装配视图加一张全剖视。uncut：不剖的实例名，缺省按规则。返回剖视图。"""
    from . import bom, cosmetic, drawviews, removedsection as rs

    asm = assembly_in(view)
    if asm is None:
        raise ValueError(tr("这个视图不是装配体", "this is not a view of an assembly"))
    doc = view.Document
    page = drawviews._page_of(view)
    normal, xdir = frame(view, how)
    at = default_plane(asm, normal) if at is None else float(at)
    if uncut is None:
        uncut = [o.Name for o, p in bom._instances(asm) if is_uncut(p)]
    letter = rs.next_letter(page)
    sec = doc.addObject("Part::FeaturePython", "AssemblySection")
    AsmSection(sec)
    if FreeCAD.GuiUp:
        sec.ViewObject.Proxy = 0
    sec.Assembly, sec.Direction, sec.At, sec.Uncut = asm, normal, at, sorted(uncut)
    sec.Label = tr("装配剖切 {0}—{0}", "Assembly section {0}-{0}").format(letter)
    doc.recompute()
    if FreeCAD.GuiUp:
        sec.ViewObject.Visibility = False
    cut = doc.addObject("TechDraw::DrawViewPart", "AssemblySectionView")
    cut.addProperty("App::PropertyString", "WQSectionLetter", "WenQuest", tr("剖视字母", "Section letter"))
    cut.WQSectionLetter = letter
    page.addView(cut)
    cut.Source = [sec]
    cut.Direction, cut.XDirection = normal, xdir
    k = drawviews._scale_of(view)
    cut.ScaleType, cut.Scale = "Custom", k
    cut.Label = tr("装配剖视 {0}—{0}", "Assembly Section {0}-{0}").format(letter)
    u, v, _n = drawviews._axes(normal, xdir)
    (a0, a1), (b0, b1) = _depth(sec.Shape, u), _depth(sec.Shape, v)
    w, h = (a1 - a0) * k, (b1 - b0) * k
    cx = asm.Shape.optimalBoundingBox().Center
    x0, y0 = drawviews._page_xy(view)
    if xy is None:                                    # 和原视图对正
        xy = rs._free_place(page, view, cut, "u", w, h, x0 + ((a0 + a1) / 2 - cx.dot(u)) * k, y0)
    cut.X, cut.Y = xy
    doc.recompute()
    cosmetic._geometry_ready(cut)
    drawviews.hatch(cut)
    drawviews.watch()
    cap = doc.addObject("TechDraw::DrawViewAnnotation", "SectionCaption")
    cap.Text = ["{0}—{0}".format(letter)]
    page.addView(cap)
    cap.TextSize = 5.0
    cap.Owner = cut
    cap.X, cap.Y = 0.0, h / 2 + 8.0
    _keep_inside(page, view, cut, h / 2 + 14.0)
    if how == "across":                               # 原视图两端的剖切符号，箭头朝看的方向（往上）
        _u, vb, _n = drawviews._axes(view.Direction, view.XDirection)
        lo, hi = _depth(asm.Shape, _u)
        for i, s_ in enumerate((-1, 1)):
            m = doc.addObject("TechDraw::DrawViewSymbol", "CutMark")
            m.Label = tr("剖切符号 {}", "Cut mark {}").format(letter)
            m.Symbol = rs._mark_svg(letter, "up")
            page.addView(m)
            m.Owner = view
            m.X = s_ * ((hi - lo) / 2 * k + rs.OUT + rs.STROKE / 2)
            m.Y = (-at - cx.dot(vb)) * k              # normal = -v：剖切面在 v = -at
    doc.recompute()
    return cut


# ---------------------------------------------------------------- 命令
def _picked():
    import FreeCADGui as Gui

    for o in Gui.Selection.getSelection():
        if o.isDerivedFrom("TechDraw::DrawViewPart") and o.Source and getattr(o.Source[0], "WQType", "") != TYPE \
                and assembly_in(o) is not None:
            return o
    return None


class AsmSectionDialog:
    """选看的方向、剖切位置，逐个零件勾“不剖”。"""

    def __init__(self, view):
        import FreeCADGui as Gui

        from . import bom

        try:
            from PySide import QtCore, QtWidgets
        except ImportError:
            from PySide import QtCore
            from PySide import QtGui as QtWidgets

        self.view, self.asm = view, assembly_in(view)
        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_AsmSectionDialog")
        d.setWindowTitle(tr("装配剖视", "Assembly Section"))
        f = QtWidgets.QFormLayout(d)
        self.how = QtWidgets.QComboBox()
        self.how.addItem(tr("在这个视图里横着切一刀（带剖切符号）", "Cut across this view, with cut marks"), "across")
        self.how.addItem(tr("方向和这个视图一样", "Same direction as this view"), "same")
        f.addRow(tr("怎么剖", "Cut"), self.how)
        self.at = QtWidgets.QDoubleSpinBox()
        self.at.setDecimals(3)
        self.at.setRange(-1e6, 1e6)
        self.at.setSuffix(" mm")
        f.addRow(tr("剖切面位置（缺省过最长的轴的轴线）", "Plane position (default: longest shaft axis)"), self.at)
        self.list = QtWidgets.QListWidget()
        self.rows = {}
        for o, part in bom._instances(self.asm):      # 同一种零件一行
            key = _key(o, part)
            if key in self.rows:
                self.rows[key][1].append(o.Name)
                continue
            it = QtWidgets.QListWidgetItem(_named(part))
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if is_uncut(part) else QtCore.Qt.Unchecked)
            self.list.addItem(it)
            self.rows[key] = (it, [o.Name], part)
        self.on = QtCore.Qt.Checked
        f.addRow(tr("打勾的不剖", "Ticked: not sectioned"), self.list)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("确定", "OK"))
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        self.how.currentIndexChanged.connect(self._plane)
        self._plane()

    def _plane(self, *_a):
        self.at.setValue(default_plane(self.asm, frame(self.view, self.how.currentData())[0]))

    def values(self):
        names = []
        for it, insts, part in self.rows.values():
            on = it.checkState() == self.on
            remember(part, on)
            if on:
                names += insts
        return {"how": self.how.currentData(), "at": self.at.value(), "uncut": names}


class AsmSectionCommand:
    def GetResources(self):
        return {"MenuText": tr("装配剖视", "Assembly Section"),
                "ToolTip": tr("选一个装配视图再点：剖开装配体，轴、销、键、螺钉、螺母不剖（可以逐个改），每个零件的剖面线不同",
                              "Select an assembly view: section it; shafts, pins, keys and fasteners stay whole, each part "
                              "gets its own hatching"),
                "Pixmap": "TechDraw_SectionView"}

    def IsActive(self):
        return _picked() is not None

    def Activated(self):
        view = _picked()
        if view is None:
            return None
        dlg = AsmSectionDialog(view)

        def done(result):
            if not result:
                return
            doc = view.Document
            doc.openTransaction(tr("装配剖视", "Assembly Section"))
            try:
                add_asm_section(view, **dlg.values())
                doc.commitTransaction()
            except ValueError as e:
                doc.abortTransaction()
                FreeCAD.Console.PrintError(str(e) + "\n")

        dlg.dlg.finished.connect(done)
        dlg.dlg.open()
        return dlg
