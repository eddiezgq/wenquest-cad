# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 WenQuest
"""问渠钣金扩展的命令（按命令名给问渠命令区用）。本模块自成一体：不 import 问渠的其他模块。"""

import FreeCAD

ZH = None


def zh():
    global ZH
    if ZH is None:
        lang = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/General").GetString("Language", "")
        ZH = lang.startswith("Chinese") or lang.startswith("zh")
    return ZH


def tr(cn, en):
    return cn if zh() else en


def _qt():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


def ask_form(title, fields):
    """模态对话框。fields 每项：数字 (标签, 缺省, 单位, 最小, 最大)；文字 (标签, "缺省")；下拉 (标签, [选项…])。
    取消返回 None。测试里替换 ASK 里的函数。"""
    import FreeCADGui as Gui

    W = _qt()
    dlg = W.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = W.QFormLayout(dlg)
    boxes = []
    for f in fields:
        if len(f) == 5:
            label, val, unit, lo, hi = f
            b = W.QDoubleSpinBox()
            b.setDecimals(4)
            b.setRange(lo, hi)
            b.setValue(val)
            if unit:
                b.setSuffix(" " + unit)
            get = b.value
        elif isinstance(f[1], list):
            label = f[0]
            b = W.QComboBox()
            b.addItems(f[1])
            get = b.currentIndex
        else:
            label = f[0]
            b = W.QLineEdit(f[1])
            get = b.text
        lay.addRow(label, b)
        boxes.append(get)
    bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
    return [g() for g in boxes] if ok else None


def ask_numbers(title, fields):
    return ask_form(title, fields)


def ask_save(title, name, filt):
    import FreeCADGui as Gui

    path, _f = _qt().QFileDialog.getSaveFileName(Gui.getMainWindow(), title, name, filt)
    return path or None


def tell(text):
    import FreeCADGui as Gui

    W = _qt()
    W.QMessageBox.information(Gui.getMainWindow(), tr("钣金", "Sheet Metal"), text)


ASK = {"numbers": ask_numbers, "form": ask_form, "save": ask_save, "tell": tell}


def _sel():
    """选择：(板对象, 面名) 和 草图。"""
    import FreeCADGui as Gui

    face, sketch = None, None
    for s in Gui.Selection.getSelectionEx():
        if s.Object.TypeId == "Sketcher::SketchObject":
            sketch = s.Object
        for n in s.SubElementNames:
            if n.startswith("Face") and face is None:
                face = (s.Object, n)
    return face, sketch


class MiterFlangeCommand:
    def GetResources(self):
        return {"MenuText": tr("斜接法兰", "Miter Flange"),
                "ToolTip": tr("选轮廓草图（开口折线，画在垂直于第一条边、过它端点的平面上，从板的上表面边线开始）"
                              "和一串首尾相连的板边：轮廓沿边扫出法兰，拐角斜接、留缝隙",
                              "Select a profile sketch and a chain of edges: sweep the profile along the edges with "
                              "mitered corners")}

    def _sel(self):
        import FreeCADGui as Gui

        sketch, base, edges = None, None, []
        for s in Gui.Selection.getSelectionEx():
            if s.Object.TypeId == "Sketcher::SketchObject" and not any(n.startswith("Edge") for n in s.SubElementNames):
                sketch = s.Object
                continue
            for n in s.SubElementNames:
                if n.startswith("Edge"):
                    base = s.Object
                    edges.append(n)
        return sketch, base, edges

    def IsActive(self):
        sk, base, edges = self._sel()
        return sk is not None and base is not None and bool(edges)

    def Activated(self):
        from . import miter

        sk, base, edges = self._sel()
        vals = ASK["numbers"](tr("斜接法兰", "Miter Flange"), [(tr("缝隙", "Gap"), 0.2, "mm", 0.0, 100.0)])
        if vals is None:
            return None
        return miter.make(base, edges, sk, vals[0])


class JogCommand:
    def GetResources(self):
        return {"MenuText": tr("转折", "Jog"),
                "ToolTip": tr("选板面和一个画了一条直线的草图：沿这条线连折两个 90° 反向折弯，填转折量",
                              "Select a sheet face and a sketch with one line: two opposite 90° bends")}

    def IsActive(self):
        face, sketch = _sel()
        return face is not None and sketch is not None

    def Activated(self):
        from . import jog

        face, sketch = _sel()
        vals = ASK["numbers"](tr("转折", "Jog"), [(tr("转折量", "Jog offset"), 10.0, "mm", 0.001, 1e4),
                                                 (tr("折弯内半径", "Bend radius"), 1.0, "mm", 0.0, 1e4),
                                                 (tr("K 因子", "K-factor"), 0.5, "", 0.0, 1.0)])
        if vals:
            jog.jog(face[0], face[1], sketch, vals[0], vals[1], vals[2])


def _selected(kind=None):
    import FreeCADGui as Gui

    out = []
    for o in Gui.Selection.getSelection():
        if kind is None or getattr(o, "WQType", "") == kind:
            out.append(o)
    return out


RULE_NAMES = [("K", "K 因子", "K-factor"), ("BD", "折弯扣除（90°）", "Bend deduction (90°)"),
              ("BA", "折弯余量（90°）", "Bend allowance (90°)")]


class FlatPatternCommand:
    def GetResources(self):
        return {"MenuText": tr("平板型式", "Flat Pattern"),
                "ToolTip": tr("选钣金零件上一个大平面（展开后朝上的面）：展开成平板，记下每道折弯；"
                              "折弯按 K 因子、折弯扣除或折弯余量算", "Select a sheet face: flatten it, with bend lines and notes")}

    def IsActive(self):
        face, _sk = _sel()
        return face is not None

    def Activated(self):
        from . import flat

        face, _sk = _sel()
        vals = ASK["form"](tr("平板型式", "Flat Pattern"),
                           [(tr("折弯按", "Bend rule"), [tr(z, e) for _k, z, e in RULE_NAMES]),
                            (tr("值（K 因子，或 mm）", "Value (K, or mm)"), 0.5, "", 0.0, 1e4)])
        if not vals:
            return
        rule = RULE_NAMES[vals[0]][0]
        tables = [o for o in face[0].Document.Objects if getattr(o, "WQType", "") == flat.BendTable.TYPE]
        fp = flat.flat_pattern(face[0], face[1], rule, vals[1])
        if tables and any(e for e in face[0].ExpressionEngine if tables[0].Name in e[1]):
            flat.bind_table(tables[0], [fp])  # 零件连着折弯表：平板型式也用表里的 K
            fp.Document.recompute()
        if FreeCAD.GuiUp:
            face[0].ViewObject.Visibility = False


class BendTableCommand:
    def GetResources(self):
        return {"MenuText": tr("折弯表", "Bend Table"),
                "ToolTip": tr("选钣金零件和平板型式：板厚、内半径、K 因子从折弯表里取（一行一种材料 + 厚度）；"
                              "文档里还没有折弯表就新建一张，先填一行", "Drive thickness, radius and K-factor from a bend table")}

    def IsActive(self):
        import FreeCADGui as Gui

        return bool(Gui.Selection.getSelection())

    def Activated(self):
        from . import flat

        objs = _selected()
        doc = objs[0].Document
        tables = [o for o in doc.Objects if getattr(o, "WQType", "") == flat.BendTable.TYPE]
        if tables:
            tb = tables[0]
        else:
            T = R = 1.0
            for o in objs:
                T = float(getattr(o, "Thickness", T) or T)
                R = float(getattr(o, "Radius", R) or R)
            vals = ASK["form"](tr("新建折弯表：第一行", "New bend table: first row"),
                               [(tr("材料", "Material"), ""), (tr("板厚", "Thickness"), T, "mm", 0.01, 100.0),
                                (tr("内半径", "Inner radius"), R, "mm", 0.0, 1000.0),
                                (tr("K 因子（按你的材料填）", "K-factor (for your material)"), 0.5, "", 0.0, 1.0)])
            if not vals or not vals[0].strip():
                return
            tb = flat.new_table(doc, [(vals[0].strip(), vals[1], vals[2], vals[3], None, None)])
        flat.bind_table(tb, [o for o in objs if o is not tb and o is not tb.Table])
        doc.recompute()
        ASK["tell"](tr("已连到折弯表“{}”：在表里加行，在折弯表的“Material”里选用哪一行。",
                       "Linked to bend table '{}'. Add rows to the sheet; pick the row in Material.").format(tb.Label))


def _page_for(doc):
    import os

    import FreeCADGui as Gui

    sel = [o for o in Gui.Selection.getSelection() if o.TypeId == "TechDraw::DrawPage"]
    if sel:
        return sel[0]
    page = doc.addObject("TechDraw::DrawPage", "FlatPatternPage")
    tm = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
    tpl = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/TechDraw/Files").GetString("TemplateFile", "")
    if not tpl or not os.path.isfile(tpl):
        tpl = os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Templates", "ISO", "A4_Landscape_blank.svg")
    tm.Template = tpl
    page.Template = tm
    doc.recompute()
    return page


SCALES = [10, 5, 2, 1, 1 / 2, 1 / 5, 1 / 10, 1 / 20, 1 / 50, 1 / 100]


def fit_scale(w, h, pw, ph):
    """标准比例里能放进图纸 70% 的最大的一个。"""
    for s in SCALES:
        if w * s <= 0.7 * pw and h * s <= 0.7 * ph:
            return s
    return SCALES[-1]


class FlatDrawingCommand:
    def GetResources(self):
        return {"MenuText": tr("平板型式工程图", "Flat Pattern Drawing"),
                "ToolTip": tr("选平板型式（可再选一张图纸）：放平板型式视图，折弯线细点画线，每道折弯标“向上 90° R2”",
                              "Place a flat pattern view with bend lines and bend notes")}

    def IsActive(self):
        from . import flat

        return bool(_selected(flat.FlatPattern.TYPE))

    def Activated(self):
        from . import flat

        fp = _selected(flat.FlatPattern.TYPE)[0]
        page = _page_for(fp.Document)
        pw = float(getattr(page.Template, "Width", 297) or 297)
        ph = float(getattr(page.Template, "Height", 210) or 210)
        bb = fp.Shape.BoundBox
        flat.flat_view(page, fp, pw / 2, ph / 2, fit_scale(bb.XLength, bb.YLength, pw, ph))
        if FreeCAD.GuiUp:
            page.ViewObject.show()


class ExportDxfCommand:
    def GetResources(self):
        return {"MenuText": tr("导出 DXF", "Export DXF"),
                "ToolTip": tr("选平板型式：导出 DXF（外轮廓在 OUTLINE 层，折弯线在 BEND 层），给激光切割、数控折弯用",
                              "Export the flat pattern to DXF (OUTLINE and BEND layers)")}

    def IsActive(self):
        from . import flat

        return bool(_selected(flat.FlatPattern.TYPE))

    def Activated(self):
        from . import flat

        fp = _selected(flat.FlatPattern.TYPE)[0]
        path = ASK["save"](tr("导出 DXF", "Export DXF"), fp.Label + ".dxf", "DXF (*.dxf)")
        if path:
            n = flat.export_dxf(fp, path)
            FreeCAD.Console.PrintMessage("WenQuest DXF: {} entities -> {}\n".format(n, path))


class FormingToolCommand:
    def GetResources(self):
        return {"MenuText": tr("成形工具", "Forming Tool"),
                "ToolTip": tr("选板面：从成形工具库（圆凸台、百叶窗、长条加强筋、翻边孔）选一个，填尺寸和位置冲上去；"
                              "要冲多处，冲完把“Points”连到画了点的草图", "Stamp a dimple, louver, rib or flanged hole")}

    def IsActive(self):
        face, _sk = _sel()
        return face is not None

    def Activated(self):
        from . import forming

        face, _sk = _sel()
        pick = ASK["form"](tr("成形工具库", "Forming tools"),
                           [(tr("工具", "Tool"), [tr(*forming.NAMES[k]) for k in forming.KINDS])])
        if not pick:
            return
        kind = forming.KINDS[pick[0]]
        size = {"Dimple": [(tr("直径（板面上的内径）", "Diameter"), 10.0, "mm", 0.1, 1e4, "Diameter"),
                           (tr("高度（凸出另一面）", "Height"), 3.0, "mm", 0.01, 1e4, "Height"),
                           (tr("拔模角", "Draft"), 0.0, "°", 0.0, 60.0, "Draft")],
                "Louver": [(tr("长", "Length"), 30.0, "mm", 0.1, 1e4, "Length"),
                           (tr("开口宽", "Width"), 8.0, "mm", 0.1, 1e4, "Width"),
                           (tr("开口高（冲头深度）", "Height"), 4.0, "mm", 0.01, 1e4, "Height")],
                "Rib": [(tr("长（两端球心之间）", "Length"), 30.0, "mm", 0.0, 1e4, "Length"),
                        (tr("内半径（凸出高度）", "Radius"), 3.0, "mm", 0.1, 1e4, "RibRadius")],
                "FlangedHole": [(tr("孔径", "Diameter"), 10.0, "mm", 0.1, 1e4, "Diameter"),
                                (tr("翻边高度（凸出另一面）", "Flange height"), 4.0, "mm", 0.01, 1e4, "Height")]}[kind]
        pos = [(tr("离面中心 X", "Offset X"), 0.0, "mm", -1e4, 1e4, "OffsetX"),
               (tr("离面中心 Y", "Offset Y"), 0.0, "mm", -1e4, 1e4, "OffsetY"),
               (tr("转角", "Angle"), 0.0, "°", -360.0, 360.0, "Angle")]
        fields = size + pos
        vals = ASK["form"](tr(*forming.NAMES[kind]), [f[:5] for f in fields])
        if not vals:
            return
        forming.forming(face[0], face[1], kind, **{f[5]: v for f, v in zip(fields, vals)})


# 钣金插件在“激活钣金工作台”时才 import 这些文件、注册命令；问渠命令区不切工作台，所以开机就注册
SM_MODULES = ["ExtrudedCutout", "SheetMetalBaseCmd", "SheetMetalBaseShapeCmd", "SheetMetalBend", "SheetMetalCmd",
              "SheetMetalHem", "SheetMetalCornerReliefCmd", "SheetMetalExtendCmd", "SheetMetalFoldCmd",
              "SheetMetalFormingCmd", "SheetMetalJunction", "SheetMetalRelief", "SheetMetalUnfoldCmd",
              "SheetMetalUnfolder", "SketchOnSheetMetalCmd", "SheetMetalSketch", "SheetMetalFromSolid"]
FAILED = {}


def register():
    import importlib

    import FreeCADGui as Gui
    import SheetMetalTools

    from . import compat

    compat.install()  # 补丁版 FreeCAD 上折弯方向判反（见 compat.py）
    compat.install_spin()  # 任务面板数字框在 PySide6 6.12 上不生效（见 compat.py）
    Gui.addIconPath(SheetMetalTools.icons_path)
    for m in SM_MODULES:
        try:
            importlib.import_module(m)
        except Exception as e:  # 一个文件坏了不连累别的；照实记下
            FAILED[m] = repr(e)
            FreeCAD.Console.PrintWarning(f"WenQuest sheet metal: {m} failed: {e}\n")
    Gui.addCommand("WQ_SheetMetalJog", JogCommand())
    Gui.addCommand("WQ_SheetMetalMiterFlange", MiterFlangeCommand())
    Gui.addCommand("WQ_SheetMetalFlatPattern", FlatPatternCommand())
    Gui.addCommand("WQ_SheetMetalBendTable", BendTableCommand())
    Gui.addCommand("WQ_SheetMetalFlatDrawing", FlatDrawingCommand())
    Gui.addCommand("WQ_SheetMetalExportDXF", ExportDxfCommand())
    Gui.addCommand("WQ_SheetMetalFormingTool", FormingToolCommand())
