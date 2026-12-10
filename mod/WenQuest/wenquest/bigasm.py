"""大装配：轻化、选择性打开、简化（细则-对标SW-21，对标表 5.12）。

- 轻化：装配体引用外部零件文件时，FreeCAD 只读零件文件里被引用的对象（部分加载）。问渠把这些零件文件列出来、
  显示轻化了几个，“全部还原”/“还原”把它们完整读进来。
- 选择性打开：先列出装配体用到的零件文件，勾上的打开后完整还原，没勾的保持轻化、在装配体里藏起来。
  FreeCAD 打开装配体时一定读外部零件（只是读一部分），所以“没勾的”不是完全不读。
- 简化：选中的零部件换成包围盒，或者去掉不大于某个直径的孔（FreeCAD 的去特征），做成一个“简化表示”，
  开着时装配体显示简化体、藏起原零部件；关掉恢复原样。
"""

import os
import zipfile
from xml.etree import ElementTree

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector


# ---------------------------------------------------------------- 轻化
def external_docs(asm_doc):
    """装配体文档引用的外部零件文档：[(文档, 是否轻化)]。"""
    out = []
    for d in asm_doc.getDependentDocuments(False) if hasattr(asm_doc, "getDependentDocuments") else []:
        if d is asm_doc:
            continue
        out.append((d, bool(getattr(d, "Partial", False))))
    return out


def light_count(asm_doc):
    return sum(1 for _d, p in external_docs(asm_doc) if p)


def resolve(doc):
    """把一个轻化（部分加载）的零件文档完整读进来。"""
    if getattr(doc, "Partial", False):
        act = FreeCAD.ActiveDocument
        doc.restore()
        if act is not None and act is not doc:  # 还原会把零件文件变成当前文档：装配体留在前面
            FreeCAD.setActiveDocument(act.Name)
            if FreeCAD.GuiUp:
                import FreeCADGui as Gui

                try:
                    Gui.setActiveDocument(act.Name)
                except Exception:
                    pass
    return doc


def resolve_all(asm_doc):
    n = 0
    for d, p in external_docs(asm_doc):
        if p:
            resolve(d)
            n += 1
    asm_doc.recompute()
    return n


def referenced_files(path):
    """不打开文件，读装配体文件里引用的外部零件文件（绝对路径，按出现先后去重）。"""
    base = os.path.dirname(os.path.abspath(path))
    with zipfile.ZipFile(path) as z:
        xml = z.read("Document.xml")
    root = ElementTree.fromstring(xml)
    out = []
    for el in root.iter():
        f = el.attrib.get("file")
        if f and el.tag in ("XLink", "XLinkSub"):
            p = os.path.normpath(os.path.join(base, f)) if not os.path.isabs(f) else os.path.normpath(f)
            if p not in out:
                out.append(p)
    return out


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def selective_open(path, keep):
    """打开装配体：keep 里的零件文件完整还原，其余保持轻化，并把指向它们的零部件藏起来。返回装配体文档。"""
    doc = FreeCAD.openDocument(path)
    hidden = []
    for d, partial in external_docs(doc):
        fn = getattr(d, "FileName", "")
        if any(_same(fn, k) for k in keep):
            resolve(d)
            continue
        for o in doc.Objects:
            if o.TypeId == "App::Link" and o.LinkedObject is not None and o.LinkedObject.Document is d:
                o.Visibility = False
                hidden.append(o)
    doc.recompute()
    FreeCAD.setActiveDocument(doc.Name)  # 装配体在前面（零件文件轻化着，不开窗口）
    if FreeCAD.GuiUp:
        import FreeCADGui as Gui

        Gui.setActiveDocument(doc.Name)
    return doc, hidden


# ---------------------------------------------------------------- 简化
def _global(asm, link):
    from . import asmtools

    return asmtools.global_shape(asm, link)


def defeature_holes(shape, max_d):
    """去掉直径不大于 max_d 的孔（整圈的圆柱面）。"""
    faces = []
    for f in shape.Faces:
        s = f.Surface
        if "Cylinder" in s.TypeId and 2 * s.Radius <= max_d + 1e-9:
            # 孔：面法向朝轴（往里）
            u0, u1, v0, v1 = f.ParameterRange
            p = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
            n = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
            ax = V(s.Axis)
            c = V(s.Center)
            radial = (p - c) - ax * (p - c).dot(ax)
            if radial.dot(n) < 0:
                faces.append(f)
    if not faces:
        return shape.copy()
    return shape.defeaturing(faces)


class SimplifiedRep:
    TYPE = "WQSimplifiedRep"

    def __init__(self, obj):
        obj.addProperty("App::PropertyLink", "Assembly", "Simplify", tr("装配体", "Assembly"))
        obj.addProperty("App::PropertyLinkList", "Targets", "Simplify", tr("要简化的零部件", "Components"))
        obj.addProperty("App::PropertyEnumeration", "Mode", "Simplify", tr("方式", "Mode"))
        obj.Mode = ["BoundingBox", "RemoveHoles"]
        obj.addProperty("App::PropertyLength", "MaxHole", "Simplify",
                        tr("去掉不大于这个直径的孔", "Remove holes up to this diameter")).MaxHole = 6
        obj.addProperty("App::PropertyBool", "Active", "Simplify", tr("开着", "Active")).Active = True
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        import Part

        out = []
        for t in obj.Targets:
            s = _global(obj.Assembly, t)
            if obj.Mode == "BoundingBox":
                bb = s.BoundBox
                out.append(Part.makeBox(bb.XLength, bb.YLength, bb.ZLength, V(bb.XMin, bb.YMin, bb.ZMin)))
            else:
                out.append(defeature_holes(s, float(obj.MaxHole)))
        c = Part.makeCompound(out)
        obj.Shape = c
        obj.Placement = c.Placement

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def set_active(rep, on):
    """开 / 关简化表示：开着显示简化体、藏原零部件；关掉反过来。"""
    rep.Active = bool(on)
    for t in rep.Targets:
        t.Visibility = not on
    rep.Visibility = bool(on)
    rep.Document.recompute()


def simplify(asm, targets, mode="BoundingBox", max_hole=6.0):
    doc = asm.Document
    o = asm.newObject("Part::FeaturePython", "Simplified")
    SimplifiedRep(o)
    o.Assembly, o.Targets, o.Mode, o.MaxHole = asm, list(targets), mode, float(max_hole)
    o.Label = tr("简化表示", "Simplified")
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
    doc.recompute()
    set_active(o, True)
    return o


# ---------------------------------------------------------------- 命令
def ask_files(title, files):
    """勾选对话框：返回勾上的文件列表或 None。测试替换 ASK["files"]。"""
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = QtWidgets.QVBoxLayout(dlg)
    lay.addWidget(QtWidgets.QLabel(tr("勾上的零件完整打开，没勾的轻化、藏起来", "Checked parts open fully; others stay light and hidden")))
    boxes = []
    for f in files:
        b = QtWidgets.QCheckBox(os.path.basename(f))
        b.setToolTip(f)
        lay.addWidget(b)
        boxes.append(b)
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
    out = [f for f, b in zip(files, boxes) if b.isChecked()] if ok else None
    dlg.deleteLater()
    return out


def ask_path():
    """选装配体文件。测试替换 ASK["path"]。"""
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    fn = QtWidgets.QFileDialog.getOpenFileName(Gui.getMainWindow(), tr("选择性打开", "Selective Open"), "",
                                               "FreeCAD (*.FCStd)")
    fn = fn[0] if isinstance(fn, tuple) else fn
    return fn or None


ASK = {"files": ask_files, "path": ask_path}


class SelectiveOpenCommand:
    def GetResources(self):
        return {"MenuText": tr("选择性打开", "Selective Open"),
                "ToolTip": tr("打开装配体前选要完整打开的零件；其余轻化、藏起来",
                              "Choose which parts to open fully; the rest stay light and hidden")}

    def IsActive(self):
        return True

    def Activated(self):
        path = ASK["path"]()
        if not path:
            return None
        files = referenced_files(path)
        keep = ASK["files"](tr("选择性打开", "Selective Open"), files)
        if keep is None:
            return None
        doc, _hidden = selective_open(path, keep)
        FreeCAD.Console.PrintMessage(tr("轻化 {} 个零件文件\n", "{} part files lightweight\n").format(light_count(doc)))
        return doc


class ResolveAllCommand:
    def GetResources(self):
        return {"MenuText": tr("还原轻化零部件", "Resolve Lightweight"),
                "ToolTip": tr("把轻化（只读了一部分）的零件文件完整读进来", "Fully load lightweight part files")}

    def IsActive(self):
        d = FreeCAD.ActiveDocument
        return d is not None and light_count(d) > 0

    def Activated(self):
        d = FreeCAD.ActiveDocument
        n = resolve_all(d)
        for o in d.Objects:
            if o.TypeId == "App::Link" and not getattr(o, "WQType", ""):
                o.Visibility = True
        return n


class SimplifyCommand:
    def GetResources(self):
        return {"MenuText": tr("简化表示", "Simplify"),
                "ToolTip": tr("选零部件：换成包围盒或去掉小孔；再点一次开 / 关", "Replace components with boxes or "
                              "remove small holes; click again to toggle")}

    def IsActive(self):
        from . import asmtools

        c, _o = asmtools._sel()
        return bool(c) or bool(self._reps())

    def _reps(self):
        d = FreeCAD.ActiveDocument
        return [o for o in d.Objects if getattr(o, "WQType", "") == SimplifiedRep.TYPE] if d else []

    def Activated(self):
        from . import asmtools, pdfeature

        c, _o = asmtools._sel()
        if not c:
            for r in self._reps():
                set_active(r, not r.Active)
            return None
        vals = pdfeature.ASK["numbers"](tr("简化表示", "Simplify"),
                                        [(tr("方式（0 包围盒 / 1 去小孔）", "Mode (0 box / 1 remove holes)"), 0.0, "", 0, 1),
                                         (tr("去掉不大于这个直径的孔", "Max hole diameter"), 6.0, "mm", 0, 1e4)])
        if vals is None:
            return None
        return simplify(c[0][0], [x[1] for x in c], "BoundingBox" if vals[0] < 0.5 else "RemoveHoles", vals[1])
