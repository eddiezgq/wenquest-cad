"""表面粗糙度（细则-对标SW-27 第 7 项的配套，GB/T 131-2006）：选边标注，符号记得自己属于哪条边，自动排尺寸才排得动。

FreeCAD 自带的粗糙度符号只挂在视图上，不知道标的是哪个面，要一个个拖（平缝机卡点 15）。
字高 h = 3.5：去除材料的符号短边高 1.4h、长边高 3h，两臂 60°，长边顶上接横线，Ra 写在横线下。
放得下就直接立在边上；放不下用带箭头的指引线引出来，符号立在线上（6.2 条）。
“其余”写成 Ra 3.2 (√)，放在标题栏上方（6.4 条的简化注法）。
"""

import json

from . import gdt
from .i18n import tr

H = 3.5
H1, H2 = 1.4 * H, 3.0 * H
T60 = 1.7320508
LW = 0.35
PROP = "WQRoughness"
REST = "rest"
VALUES = ("0.4", "0.8", "1.6", "3.2", "6.3", "12.5", "25")
FONT = "osifont"      # Qt 的 SVG 不认“字体, 备用字体”的写法，写成一串会退成宋体
LEFT = H1 / T60                    # 符号左边比尖端多出多少


def _mark(tx, ty, value=None):
    """尖端在 (tx, ty)（SVG，y 向下）的符号。返回 (片段, 右边 x)。"""
    st = 'fill="none" stroke="#000" stroke-width="{}"'.format(LW)
    a = (tx - H1 / T60, ty - H1)
    if value is None:                          # 括号里的基本符号：两臂，不带横线
        b = (tx + H2 * 0.7 / T60, ty - H2 * 0.7)
        return '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f} L {:.3f},{:.3f}" {}/>'.format(*a, tx, ty, *b, st), b[0]
    text = "Ra " + value
    b = (tx + H2 / T60, ty - H2)
    x0 = tx + (H2 - 1.0) / T60 + 0.6
    w = len(text) * H * 0.62
    out = '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f} L {:.3f},{:.3f} L {:.3f},{:.3f}" {}/>'.format(
        *a, tx, ty, *b, x0 + w + 0.5, b[1], st)
    out += '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f}" {}/>'.format(a[0], a[1], tx + H1 / T60, a[1], st)
    out += '<text x="{:.3f}" y="{:.3f}" font-size="{}" font-family="{}">{}</text>'.format(x0, b[1] + H + 0.9, H, FONT, text)
    return out, x0 + w + 0.5


def size(value):
    """(宽, 高, 尖端离左边多远)"""
    return LEFT + _mark(0, 0, value)[1], H2, LEFT


def _svg(body, x0, y0, x1, y1):
    pad = 0.5
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="{0:.3f}mm" height="{1:.3f}mm" viewBox="{2:.3f} {3:.3f} {0:.3f} '
            '{1:.3f}">{4}</svg>').format(x1 - x0, y1 - y0, x0, y0, body), (x0 + x1) / 2, (y0 + y1) / 2


def _tag(sym, **data):
    if PROP not in sym.PropertiesList:
        sym.addProperty("App::PropertyString", PROP, "WenQuest", tr("问渠粗糙度的参数（JSON）", "WenQuest roughness (JSON)"))
        sym.setEditorMode(PROP, 2)
    setattr(sym, PROP, json.dumps(data))


def layout(sym, view, sub, value, offset=None, at=0.5, elbow=0.0):
    """（重）画。offset=None：尖端直接立在边上；否则符号立在指引线的横线上，横线近端在目标点 + offset；
    elbow=None：不画指引线，尖端就在目标点 + offset（站在公差框上）。"""
    k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    p, _t = gdt._edge_point(view, sub, at)
    vx, vy = gdt._view_xy(view)
    gx, gy = vx + p.x * k, vy + p.y * k
    w, h, left = size(value)
    if offset is None or elbow is None:
        ox, oy = offset or (0.0, 0.0)
        body, right = _mark(0, 0, value)
        svg, cx, cy = _svg(body, -left, -h, right, 0)
        x, y = gx + ox + cx, gy + oy - cy
        box = {"w": w, "h": h, "dx": -left - cx, "dy": h / 2 + cy}
    else:
        ox, oy = offset
        body, _r = _mark(left, 0, value)
        lead, sx, tx, ty, knee = gdt.leader_svg(w, 0.0, -ox, -oy, elbow)
        body += lead + '<path d="M 0,0 L {:.3f},0" stroke="#000" stroke-width="{}"/>'.format(w, LW * 0.7)
        svg, cx, cy = _svg(body, min(0, tx, knee) - 1, min(-h, ty) - 1, max(w, tx, knee) + 1, max(0, ty) + 1)
        x, y = gx + ox + cx - sx, gy + oy - cy
        box = {"w": w, "h": h, "dx": -cx, "dy": h / 2 + cy, "lead": [at, ox, oy, elbow]}
    sym.Symbol = svg
    gdt._own(sym, view, x, y)
    _tag(sym, view=view.Name, edge=sub, value=value, frame=box)


def add(view, sub, value):
    """在边 sub 上标 Ra。返回符号对象。"""
    doc = view.Document
    page = view.findParentPage()
    p, t = gdt._edge_point(view, sub)
    sym = doc.addObject("TechDraw::DrawViewSymbol", "Roughness")
    page.addView(sym)
    flat = abs(t.y) < 1e-6 and p.y >= 0
    side = 1 if p.x >= 0 else -1
    layout(sym, view, sub, str(value), None if flat else (side * 8.0, 10.0 if p.y >= 0 else -12.0))
    doc.recompute()
    return sym


def rest_of(page):
    for o in page.Views:
        if PROP in o.PropertiesList and json.loads(getattr(o, PROP)).get("edge") == REST:
            return o
    return None


def add_rest(page, value):
    """“其余”粗糙度：Ra 3.2 (√)，放在标题栏（有明细表就在明细表）右上方。再标一次改原来那个。"""
    from . import bom

    doc = page.Document
    sym = rest_of(page)
    new = sym is None
    if new:
        sym = doc.addObject("TechDraw::DrawViewSymbol", "RoughnessRest")
        page.addView(sym)
    body, right = _mark(LEFT, 0, str(value))
    st = 'fill="none" stroke="#000" stroke-width="{}"'.format(LW)
    x = right + 2.0
    body += '<path d="M {0:.3f},{1:.3f} Q {2:.3f},{3:.3f} {0:.3f},0" {4}/>'.format(x + 1.5, -H2 * 0.75, x - 0.8, -H2 * 0.375, st)
    m, r2 = _mark(x + 1.8 + LEFT, -0.6)
    body += m
    x2 = r2 + 0.6
    body += '<path d="M {0:.3f},{1:.3f} Q {2:.3f},{3:.3f} {0:.3f},0" {4}/>'.format(x2, -H2 * 0.75, x2 + 2.3, -H2 * 0.375, st)
    svg, _cx, _cy = _svg(body, 0, -H2, x2 + 1.5, 0)
    sym.Symbol = svg
    _tag(sym, edge=REST, value=str(value))
    if new:
        w = x2 + 2.5
        top = bom._titleblock_top(page)
        if top is not None:
            tx, ty = top
            b = bom.bom_symbol(page)
            if b is not None:
                ty = float(b.Y) * 2 - ty
            sym.X, sym.Y = tx + 180 - 5 - w / 2, ty + 5 + H2 / 2
        else:
            sym.X, sym.Y = float(page.PageWidth) - 15 - w / 2, 80.0
    doc.recompute()
    return sym


def _picked():
    import FreeCADGui as Gui

    out = []
    for s in Gui.Selection.getSelectionEx():
        if s.Object.isDerivedFrom("TechDraw::DrawViewPart"):
            out += [(s.Object, n) for n in s.SubElementNames if n.startswith("Edge")]
    return out


class RoughnessDialog:
    def __init__(self, picked):
        import FreeCADGui as Gui

        try:
            from PySide import QtWidgets
        except ImportError:
            from PySide import QtGui as QtWidgets

        self.dlg = d = QtWidgets.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_RoughnessDialog")
        d.setWindowTitle(tr("表面粗糙度", "Surface Roughness"))
        f = QtWidgets.QFormLayout(d)
        self.value = QtWidgets.QComboBox()
        self.value.setEditable(True)
        self.value.addItems(VALUES)
        self.value.setCurrentText("1.6" if picked else "3.2")
        f.addRow("Ra (μm)", self.value)
        self.rest = QtWidgets.QCheckBox(tr("其余表面（放在标题栏上方，写 (√)）", "All other surfaces, above the title block"))
        self.rest.setChecked(not picked)
        self.rest.setEnabled(bool(picked))
        f.addRow("", self.rest)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self.ok = bb.button(QtWidgets.QDialogButtonBox.Ok)
        self.ok.setText(tr("确定", "OK"))
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("取消", "Cancel"))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        self.value.editTextChanged.connect(self._check)

    def _check(self, *_a):
        try:
            self.ok.setEnabled(float(self.value.currentText()) > 0)
        except ValueError:
            self.ok.setEnabled(False)

    def values(self):
        return self.value.currentText().strip(), self.rest.isChecked()


class RoughnessCommand:
    def GetResources(self):
        return {"MenuText": tr("表面粗糙度", "Surface Roughness"),
                "ToolTip": tr("选视图里的边再点：标 Ra（GB/T 131）；什么都不选：标“其余”Ra 3.2 (√)",
                              "Select edges to mark Ra (GB/T 131 / ISO 1302); with nothing selected, mark all other surfaces"),
                "Pixmap": "TechDraw_SurfaceFinishSymbols"}

    def IsActive(self):
        from . import drawing

        return drawing.active_page() is not None

    def Activated(self):
        from . import drawing

        page = drawing.active_page()
        if page is None:
            return None
        picked = _picked()
        dlg = RoughnessDialog(picked)

        def done(result):
            if not result:
                return
            value, rest = dlg.values()
            doc = page.Document
            doc.openTransaction(tr("表面粗糙度", "Surface Roughness"))
            if rest:
                add_rest(page, value)
            else:
                for v, sub in picked:
                    add(v, sub, value)
            doc.commitTransaction()

        dlg.dlg.finished.connect(done)
        dlg.dlg.open()
        return dlg
