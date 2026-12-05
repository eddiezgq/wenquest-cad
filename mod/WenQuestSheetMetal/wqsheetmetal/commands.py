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


def ask_numbers(title, fields):
    """模态对话框：fields = [(标签, 缺省值, 单位, 最小, 最大)]；取消返回 None。测试里替换 ASK["numbers"]。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    lay = QtWidgets.QFormLayout(dlg)
    boxes = []
    for label, val, unit, lo, hi in fields:
        b = QtWidgets.QDoubleSpinBox()
        b.setDecimals(4)
        b.setRange(lo, hi)
        b.setValue(val)
        if unit:
            b.setSuffix(" " + unit)
        lay.addRow(label, b)
        boxes.append(b)
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
    return [b.value() for b in boxes] if ok else None


ASK = {"numbers": ask_numbers}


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

    Gui.addIconPath(SheetMetalTools.icons_path)
    for m in SM_MODULES:
        try:
            importlib.import_module(m)
        except Exception as e:  # 一个文件坏了不连累别的；照实记下
            FAILED[m] = repr(e)
            FreeCAD.Console.PrintWarning(f"WenQuest sheet metal: {m} failed: {e}\n")
    Gui.addCommand("WQ_SheetMetalJog", JogCommand())
