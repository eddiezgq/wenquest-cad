"""正常退出检查：开几个工作台、建零件、图纸、装配体、进出草图，关掉文件，再像人一样关主窗口，让程序自己走完退出。
gui-check.ps1 -WaitExit 看退出码：退出时崩，用户会看到“已停止工作”，而别的实测最后都用 os._exit，看不见（bench-sw 的 fault.txt
在 26.3 上记到退出时非法访问，12-30）。"""
import glob
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

FLAG = os.environ["WQ_FLAG"]


def go():
    try:
        for wb in ("WenQuestWorkbench", "PartDesignWorkbench", "SketcherWorkbench", "TechDrawWorkbench", "AssemblyWorkbench", "FemWorkbench",
                   "CAMWorkbench", "WenQuestWorkbench"):
            if wb in Gui.listWorkbenches():
                Gui.activateWorkbench(wb)
                Gui.updateGui()
        doc = App.newDocument("Quit")
        body = doc.addObject("PartDesign::Body", "Body")
        sk = body.newObject("Sketcher::SketchObject", "Sketch")
        box = doc.addObject("Part::Box", "Box")
        asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
        asm.addObject(box)
        page = doc.addObject("TechDraw::DrawPage", "Page")
        tpl = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
        tpl.Template = sorted(glob.glob(os.path.join(App.getResourceDir(), "Mod/TechDraw/Templates/**/A3_Landscape*.svg"), recursive=True))[0]
        page.Template = tpl
        view = doc.addObject("TechDraw::DrawViewPart", "View")
        page.addView(view)
        view.Source = [box]
        doc.recompute()
        for o in (sk, asm):
            Gui.ActiveDocument.setEdit(o.Name)
            Gui.updateGui()
            Gui.ActiveDocument.resetEdit()
            Gui.updateGui()
        page.ViewObject.doubleClicked()
        Gui.updateGui()
        App.closeDocument(doc.Name)
        msg = "ok " + ".".join(App.Version()[:3])
    except Exception:                                    # noqa: BLE001
        msg = "error " + traceback.format_exc()
    with open(FLAG, "w", encoding="utf-8") as f:
        f.write(msg)
    QtCore.QTimer.singleShot(1500, Gui.getMainWindow().close)      # 回到事件循环以后再关，和人点叉一样


QtCore.QTimer.singleShot(int(os.environ.get("WQ_DELAY_MS", "8000")), go)
