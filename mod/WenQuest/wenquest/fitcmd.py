"""配合公差命令（细则-对标SW-27 第 2 项）：选直径 / 长度尺寸 → 选公差带代号 → 自动填代号和上、下偏差。

FreeCAD 自带的“孔轴配合”只有十几种常用配合，没有轴承轴颈常用的 j5、k5（平缝机卡点 9）；这里按 fits.py 给全部
基本偏差 c–u × IT5–IT11（标准没规定的不列）。偏差文字的写法和 FreeCAD 的命令一致。
"""

import re

import FreeCAD

from . import fits
from .i18n import tr

BOTH, CODE, DEVIATION = "both", "code", "deviation"
TYPES = ("Diameter", "DistanceX", "DistanceY", "Distance")
_CODE_TAIL = re.compile(r"\s*(?<![%\w.])?[A-Za-z]{1,2}\d{1,2}$")
_CODE_HEAD = re.compile(r"^[A-Za-z]{1,2}\d{1,2}(?=\s)")
_VALUE = re.compile(r"%[-+ 0#]*\d*(?:\.\d+)?[a-zA-Z]")


def _tol_fmt(t):
    return "(+%-0.6w)" if t > 0 else ("(%-0.6w)" if t < 0 else "( %-0.6w)")


def base_format(spec):
    """去掉以前加上的公差带代号，留下数值部分（“⌀%.2wj5” → “⌀%.2w”）。"""
    m = None
    for m in _VALUE.finditer(spec):
        pass
    if m is None:
        return spec
    tail = _CODE_HEAD.sub("", _CODE_TAIL.sub("", spec[m.end():]))
    return spec[:m.end()] + tail


def _end(spec):
    """数值写到哪为止"""
    m = None
    for m in _VALUE.finditer(spec):
        pass
    return len(spec) if m is None else m.end()


def with_code(spec, code):
    """公差带代号紧跟在数值后面：孔标注是“6× ⌀6.6H13 THRU”，不是“THRUH13”"""
    m = None
    for m in _VALUE.finditer(spec):
        pass
    return spec + code if m is None else spec[:m.end()] + code + spec[m.end():]


def deviations(text):
    """手填的偏差："±0.1"、"+0.2/0"、"0/-0.05" → (上, 下) mm；不是这种写法返回 None。"""
    t = text.replace(" ", "").replace("−", "-").replace("＋", "+")
    m = re.match(r"^(?:±|\+/-|\+-)(\d+(?:\.\d+)?)$", t)
    if m:
        v = float(m.group(1))
        return (v, -v) if v > 0 else None
    m = re.match(r"^([+-]?\d+(?:\.\d+)?)/([+-]?\d+(?:\.\d+)?)$", t)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        return (a, b) if a > b else None
    return None


def _text_len(dim):
    """尺寸文字大约多长（图纸 mm）：正文每字 0.53 字高、偏差每字 0.25 字高（量导出的 PDF 得）。"""
    try:
        fs = float(dim.ViewObject.Fontsize)
    except Exception:
        return 0.0
    main = _VALUE.sub("{:g}".format(round(abs(float(dim.getRawValue())), 2)), dim.FormatSpec)
    tol = 0
    if dim.EqualTolerance and dim.OverTolerance:          # “ ± 0.1”和正文一样大
        return fs * 0.53 * (len(main) + 3 + len("{:g}".format(round(abs(float(dim.OverTolerance)), 4))))
    if dim.OverTolerance or dim.UnderTolerance:
        tol = max(len("(+{:g})".format(round(abs(float(t)), 4))) for t in (dim.OverTolerance, dim.UnderTolerance))
    return fs * (0.53 * len(main) + 0.25 * tol)


def _keep_clear(dim, grown):
    """数字放在尺寸界线外面的（轴的直径），文字变长就往外挪一半，不压回轮廓线；放在两条界线中间的不动。"""
    axis = {"DistanceY": "Y", "DistanceX": "X"}.get(dim.Type)
    if axis is None or not grown:
        return
    try:
        view = dim.References2D[0][0]
        k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
        ends = []
        for sub in dim.References2D[0][1]:
            i = int("".join(c for c in sub if c.isdigit()))
            v = view.getVertexByIndex(i).Point if sub.startswith("Vertex") else view.getEdgeByIndex(i).Vertexes[0].Point
            ends.append(getattr(v, axis.lower()) * k)
        pos = float(getattr(dim, axis))
        if pos > max(ends):
            setattr(dim, axis, pos + grown / 2)
        elif pos < min(ends):
            setattr(dim, axis, pos - grown / 2)
    except Exception:
        pass


def apply(dim, code, mode=BOTH):
    """给尺寸加公差带。返回 (上偏差, 下偏差) mm；标准没有这个代号就报错，不猜。"""
    size = abs(float(dim.getRawValue()))
    dev = deviations(code)
    if dev is not None:
        before = _text_len(dim)
        dim.FormatSpec = base_format(dim.FormatSpec)
        dim.EqualTolerance = dev[0] == -dev[1]
        dim.OverTolerance = dev[0]
        if dim.EqualTolerance:
            dim.FormatSpecOverTolerance = "%.6w"             # ± 是 FreeCAD 自己加的
        else:
            dim.UnderTolerance = dev[1]
            dim.FormatSpecOverTolerance, dim.FormatSpecUnderTolerance = _tol_fmt(dev[0]), _tol_fmt(dev[1])
        _keep_clear(dim, _text_len(dim) - before)
        dim.Document.recompute()
        return dev
    lim = fits.limits(round(size, 6), code)
    if lim is None:
        raise ValueError(tr("公称尺寸 {:g} 没有公差带 {}", "No tolerance class {1} for size {0:g}").format(size, code))
    up, low = lim[0] / 1000.0, lim[1] / 1000.0
    if mode == BOTH and base_format(dim.FormatSpec) != dim.FormatSpec[:_end(dim.FormatSpec)]:
        mode = CODE                                       # 孔标注后面还有 THRU、深度：偏差会排到最后去，只写代号
    before = _text_len(dim)
    dim.FormatSpec = with_code(base_format(dim.FormatSpec), code) if mode != DEVIATION else base_format(dim.FormatSpec)
    dim.EqualTolerance = False
    if mode == CODE:
        dim.OverTolerance = dim.UnderTolerance = 0.0
    else:
        dim.OverTolerance, dim.UnderTolerance = up, low
        dim.FormatSpecOverTolerance, dim.FormatSpecUnderTolerance = _tol_fmt(up), _tol_fmt(low)
    _keep_clear(dim, _text_len(dim) - before)
    dim.Document.recompute()
    return up, low


def guess_hole(dim):
    """这个直径是孔还是轴：看零件里这个半径的圆柱面朝里还是朝外。两种都有或找不到时当轴。"""
    try:
        r = abs(float(dim.getRawValue())) / 2
        view = dim.References2D[0][0]
        inner = outer = False
        for src in view.Source:
            for f in src.Shape.Faces:
                s = f.Surface
                if s.TypeId != "Part::GeomCylinder" or abs(s.Radius - r) > 1e-6:
                    continue
                u0, u1, v0, v1 = f.ParameterRange
                p = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
                ax = FreeCAD.Vector(s.Axis)
                d = p - s.Center
                d = d - ax * d.dot(ax)
                if f.normalAt((u0 + u1) / 2, (v0 + v1) / 2).dot(d) < 0:
                    inner = True
                else:
                    outer = True
        return inner and not outer
    except Exception:
        return False


def _text(size, code):
    dev = deviations(code)
    if dev is not None:
        return "  ".join("0" if v == 0 else "{:+g}".format(v) for v in dev)
    lim = fits.limits(size, code)
    if lim is None:
        return ""
    return "  ".join("0" if v == 0 else "{:+.4f}".format(v / 1000.0).rstrip("0") for v in lim)


class FitDialog:
    def __init__(self, dims):
        import FreeCADGui as Gui

        try:
            from PySide import QtWidgets
        except ImportError:
            from PySide import QtGui as QtWidgets

        self.dims = dims
        self.size = round(abs(float(dims[0].getRawValue())), 6)
        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_FitDialog")
        d.setWindowTitle(tr("配合公差", "Fit Tolerance"))
        form = QtWidgets.QFormLayout(d)
        form.addRow(tr("公称尺寸", "Nominal size"), QtWidgets.QLabel("{:g} mm".format(self.size)))
        row = QtWidgets.QHBoxLayout()
        self.shaft = QtWidgets.QRadioButton(tr("轴", "Shaft"))
        self.hole = QtWidgets.QRadioButton(tr("孔", "Hole"))
        row.addWidget(self.shaft)
        row.addWidget(self.hole)
        form.addRow(tr("类型", "Type"), row)
        self.code = QtWidgets.QComboBox()
        self.code.setEditable(True)
        self.code.setMaxVisibleItems(20)
        self.code.setToolTip(tr("公差带代号（H7），或直接写偏差：±0.1、+0.2/0", "A class such as H7, or limits: ±0.1, +0.2/0"))
        form.addRow(tr("公差带代号或偏差", "Class or limits"), self.code)
        self.preview = QtWidgets.QLabel()
        form.addRow(tr("上、下偏差（mm）", "Limits (mm)"), self.preview)
        self.mode = QtWidgets.QComboBox()
        for key, zh, en in ((BOTH, "代号和偏差", "Class and limits"), (CODE, "只标代号", "Class only"),
                            (DEVIATION, "只标偏差", "Limits only")):
            self.mode.addItem(tr(zh, en), key)
        form.addRow(tr("标注形式", "Show"), self.mode)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self.ok = box.button(QtWidgets.QDialogButtonBox.Ok)
        self.ok.setText(tr("确定", "OK"))
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)
        self.code.editTextChanged.connect(self._changed)
        self.hole.toggled.connect(self._fill)
        (self.hole if guess_hole(dims[0]) else self.shaft).setChecked(True)
        self._fill()

    def _fill(self, *_a):
        hole = self.hole.isChecked()
        self.code.blockSignals(True)
        self.code.clear()
        self.code.addItems(fits.codes(self.size, hole))
        self.code.setCurrentText("H7" if hole else "h6")
        self.code.blockSignals(False)
        self._changed()

    def _changed(self, *_a):
        t = _text(self.size, self.code.currentText())
        self.preview.setText(t or tr("标准里没有这个代号", "Not in the standard"))
        self.ok.setEnabled(bool(t))

    def values(self):
        return self.code.currentText().strip(), self.mode.currentData()


def _selected():
    import FreeCADGui as Gui

    return [o for o in Gui.Selection.getSelection()
            if o.TypeId == "TechDraw::DrawViewDimension" and o.Type in TYPES]


class FitCommand:
    def GetResources(self):
        return {"MenuText": tr("配合公差", "Fit Tolerance"),
                "ToolTip": tr("先选直径（或长度）尺寸，再点：选公差带代号（如 j5、H7），自动填上、下偏差（GB/T 1800.2）",
                              "Select a diameter or length dimension, then pick a tolerance class such as j5 or H7; "
                              "the limits are filled in (GB/T 1800.2 / ISO 286-2)"),
                "Pixmap": "TechDraw_HoleShaftFit"}

    def IsActive(self):
        return bool(_selected())

    def Activated(self):
        dims = _selected()
        if not dims:
            return None
        dlg = FitDialog(dims)

        def done(result):
            if not result:
                return
            code, mode = dlg.values()
            doc = dims[0].Document
            doc.openTransaction(tr("配合公差", "Fit Tolerance"))
            for d in dims:
                try:
                    apply(d, code, mode)
                except ValueError as e:
                    FreeCAD.Console.PrintError(str(e) + "\n")
            doc.commitTransaction()

        dlg.dlg.finished.connect(done)
        dlg.dlg.open()
        return dlg
