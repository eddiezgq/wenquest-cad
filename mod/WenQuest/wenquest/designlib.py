# -*- coding: utf-8 -*-
"""设计库：轴向导（平缝机全流程实战查出的卡点，见 docs/细则-平缝机全流程实战.md 第七节 1、2 条）。

FreeCAD 自带的轴向导（PartDesign_WizardShaft）生成的草图和旋转特征不在任何实体（Body）里，接着做倒角、圆角、
键槽都报“缺少所在实体”。问渠的轴向导照样打开 FreeCAD 的向导，生成的轴随即装进当前实体（没有就新建一个），
之后按零件设计的特征往下做。"""

import FreeCAD

from .i18n import tr


def loose_shafts(doc):
    """文档里不在实体里的轴向导草图、旋转特征（名字 SketchShaft* / RevolutionShaft*）。"""
    out = []
    for o in doc.Objects:
        if (o.Name.startswith("SketchShaft") or o.Name.startswith("RevolutionShaft")) and o.getParentGeoFeatureGroup() is None:
            out.append(o)
    return out


def into_body(doc, body=None):
    """把轴向导生成的东西装进实体：先草图、后旋转特征（实体按顺序记特征）。返回实体，没有要装的返回 None。"""
    objs = loose_shafts(doc)
    if not objs:
        return None
    if body is None:
        try:
            import FreeCADGui as Gui

            body = Gui.ActiveDocument.ActiveView.getActiveObject("pdbody") if Gui.ActiveDocument else None
        except Exception:
            body = None
        if body is not None and body.Document is not doc:
            body = None
    if body is None:
        body = doc.addObject("PartDesign::Body", "Body")
        body.Label = tr("轴", "Shaft")
        try:
            import FreeCADGui as Gui

            Gui.ActiveDocument.ActiveView.setActiveObject("pdbody", body)
        except Exception:
            pass
    for o in sorted(objs, key=lambda o: 0 if o.isDerivedFrom("Sketcher::SketchObject") else 1):
        body.addObject(o)
    doc.recompute()
    return body


class ShaftWizardCommand:
    """打开 FreeCAD 轴向导；向导开着时每半秒把新生成的轴装进实体。"""

    def GetResources(self):
        return {"Pixmap": "PartDesign_WizardShaft",
                "MenuText": tr("轴向导", "Shaft Wizard"),
                "ToolTip": tr("按段填直径、长度生成阶梯轴（装进当前实体，可接着倒角、圆角、开键槽）",
                              "Stepped shaft from a table of diameters and lengths (placed in the active body)")}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        import FreeCADGui as Gui
        from PySide import QtCore

        doc = FreeCAD.ActiveDocument
        Gui.runCommand("PartDesign_WizardShaft")
        timer = QtCore.QTimer()
        timer.setInterval(500)

        def tick():
            try:
                into_body(doc)
            except Exception as e:  # 文档已关等
                FreeCAD.Console.PrintWarning("WQ_ShaftWizard: %s\n" % e)
            if Gui.Control.activeDialog() is False or Gui.Control.activeDialog() is None:
                timer.stop()

        timer.timeout.connect(tick)
        timer.start()
        self._timer = timer  # 留住引用
        tick()
