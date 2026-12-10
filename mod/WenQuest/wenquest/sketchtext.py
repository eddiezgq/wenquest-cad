"""草图文字（细则-对标SW-20，对标表 2.5）。

FreeCAD 的草图里不能写字（文字形状 Draft ShapeString 在草图外、也不在实体里）。问渠的“文字”是实体里的一个
二维对象（和草图一样附着在平面上：选中的草图、平面、基准面或坐标平面），字的轮廓是封闭的面，
零件设计的凸台 / 凹槽直接拿它当轮廓；改字、字体、字高、撑满宽度后重算，后面的特征跟着变。
"""

import glob
import os
import sys

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector


def default_font():
    """系统字体：Windows 用 Arial，别的系统用 DejaVu Sans，都没有就用 FreeCAD 自带的 osifont。"""
    cands = []
    if sys.platform.startswith("win"):
        root = os.environ.get("WINDIR", r"C:\Windows")
        cands += [os.path.join(root, "Fonts", "arial.ttf")]
    cands += glob.glob("/usr/share/fonts/**/DejaVuSans.ttf", recursive=True)
    cands += glob.glob(os.path.join(sys.prefix, "**", "DejaVuSans.ttf"), recursive=True)[:1]
    cands += [os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Resources", "fonts", "osifont-lgpl3fe.ttf")]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


def _inside(inner, outer_face):
    p = inner.Vertexes[0].Point
    return outer_face.isInside(p, 1e-7, True)


def glyph_faces(wires):
    """一个字的若干条闭合线 → 面：按包含关系分层，偶数层是外轮廓、奇数层是它里面的孔（“回”“Q”“i”都对）。"""
    import Part

    ws = sorted(wires, key=lambda w: -abs(Part.Face(w).Area))
    faces = [Part.Face(w) for w in ws]
    depth, parent = [], []
    for i, w in enumerate(ws):
        cont = [j for j in range(i) if _inside(w, faces[j])]
        depth.append(len(cont))
        parent.append(max(cont, key=lambda j: depth[j]) if cont else None)
    out = []
    for i, w in enumerate(ws):
        if depth[i] % 2:
            continue
        holes = [ws[k] for k in range(len(ws)) if parent[k] == i and depth[k] == depth[i] + 1]
        f = Part.Face(w)
        for h in holes:
            f = f.cut(Part.Face(h))
        out += f.Faces
    return out


def text_shape(text, font, size, fit_width=0.0):
    """文字的面（在 XY 平面上，基线在 y = 0、从 x = 0 起）。fit_width > 0 时横向缩放到这个宽度。"""
    import Part

    if not text.strip():
        raise ValueError(tr("没有字", "no text"))
    if not font or not os.path.isfile(font):
        raise ValueError(tr("找不到字体文件：{}", "font file not found: {}").format(font))
    chars = Part.makeWireString(text, font, float(size), 0.0)
    faces = []
    for ch in chars:
        closed = [w for w in ch if w.isClosed()]
        if closed:
            faces += glyph_faces(closed)
    if not faces:
        raise ValueError(tr("这些字没有轮廓", "the text has no outline"))
    sh = Part.makeCompound(faces)
    if fit_width and fit_width > 0:
        bb = sh.BoundBox
        k = float(fit_width) / bb.XLength
        m = FreeCAD.Matrix()
        m.move(V(-bb.XMin, 0, 0))
        s = FreeCAD.Matrix()
        s.scale(V(k, 1, 1))
        sh = sh.transformGeometry(s.multiply(m))
    return sh


class SketchText:
    TYPE = "WQSketchText"

    def __init__(self, obj):
        obj.addExtension("Part::AttachExtensionPython")
        obj.addProperty("App::PropertyString", "String", "Text", tr("文字", "Text")).String = "WQ"
        obj.addProperty("App::PropertyFile", "FontFile", "Text", tr("字体文件", "Font file")).FontFile = default_font()
        obj.addProperty("App::PropertyLength", "Size", "Text", tr("字高", "Height")).Size = 10
        obj.addProperty("App::PropertyLength", "FitWidth", "Text",
                        tr("撑满宽度（0 = 不撑）", "Fit to width (0 = off)")).FitWidth = 0
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        sh = text_shape(obj.String, obj.FontFile, float(obj.Size), float(obj.FitWidth))
        obj.Shape = sh
        obj.positionBySupport()

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderText:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        try:
            import FreeCADGui as Gui

            return Gui.Command.get("Draft_ShapeString").getInfo().get("pixmap", "") or ""
        except Exception:
            return ""

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make(body, support, text="WQ", size=10.0, fit_width=0.0, font=None, map_mode=None):
    """在实体 body 里加文字，附着在 support（(对象, 子元素) 或对象）上。"""
    doc = body.Document
    o = doc.addObject("Part::Part2DObjectPython", "SketchText")
    SketchText(o)
    o.String = text
    o.Size = size
    o.FitWidth = fit_width
    if font:
        o.FontFile = font
    body.addObject(o)
    obj, sub = support if isinstance(support, tuple) else (support, "")
    o.AttachmentSupport = [(obj, sub)]
    o.MapMode = map_mode or ("ObjectXY" if obj.TypeId == "Sketcher::SketchObject" else "FlatFace")
    o.Label = tr("文字", "Text")
    if FreeCAD.GuiUp:
        ViewProviderText(o.ViewObject)
    doc.recompute()
    return o


# ---------------------------------------------------------------- 命令
def ask_text(title, text, size, width):
    """模态对话框：文字、字高、撑满宽度；取消返回 None。测试替换 ASK["text"]。"""
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = QtWidgets.QFormLayout(dlg)
    t = QtWidgets.QLineEdit(text)
    s = QtWidgets.QDoubleSpinBox()
    s.setRange(0.1, 1e4)
    s.setValue(size)
    s.setSuffix(" mm")
    w = QtWidgets.QDoubleSpinBox()
    w.setRange(0, 1e5)
    w.setValue(width)
    w.setSuffix(" mm")
    lay.addRow(tr("文字", "Text"), t)
    lay.addRow(tr("字高", "Height"), s)
    lay.addRow(tr("撑满宽度（0 = 不撑）", "Fit to width (0 = off)"), w)
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
    out = (t.text(), s.value(), w.value()) if ok else None
    dlg.deleteLater()
    return out


ASK = {"text": ask_text}


def _support_from_selection(body):
    """选中的草图 / 平面 / 基准面 / 坐标平面；都没有就用实体的 XY 平面。"""
    import FreeCADGui as Gui

    d = Gui.ActiveDocument
    ed = d.getInEdit() if d else None
    ed = getattr(ed, "Object", ed)
    if ed is not None and ed.TypeId == "Sketcher::SketchObject":  # 正在编辑的草图：字写在它的平面上
        return ed, ""
    for s in Gui.Selection.getSelectionEx("", 0):
        o = s.Object
        leaf = [x.split(".")[-1] for x in s.SubElementNames if x]
        try:
            o = o.getSubObjectList(s.SubElementNames[0])[-1] if s.SubElementNames and s.SubElementNames[0] else o
        except Exception:
            pass
        if o.TypeId in ("Sketcher::SketchObject", "PartDesign::Plane", "App::Plane"):
            return o, ""
        if leaf and leaf[0].startswith("Face"):
            return o, leaf[0]
    xy = [x for x in body.Origin.OutList if x.TypeId == "App::Plane" and "XY" in (getattr(x, "Role", "") or x.Name)]
    if not xy:
        raise ValueError(tr("先选一个草图或平面", "select a sketch or a plane first"))
    return xy[0], ""


class SketchTextCommand:
    def GetResources(self):
        return {"MenuText": tr("文字", "Text"),
                "ToolTip": tr("在选中的草图 / 平面上写字；字的轮廓能拉伸、切除",
                              "Write text on the selected sketch or plane; its outline can be extruded or cut")}

    def IsActive(self):
        from . import pdfeature

        return FreeCAD.ActiveDocument is not None and pdfeature.active_body() is not None

    def Activated(self):
        from . import pdfeature

        body = pdfeature.active_body()
        vals = ASK["text"](tr("草图文字", "Sketch Text"), "WQ", 10.0, 0.0)
        if vals is None:
            return None
        return make(body, _support_from_selection(body), vals[0], vals[1], vals[2])
