"""“问渠”工作台：缺省启动工作台；进来显示命令区，切走收起（细则第二节）。"""

import os

import FreeCAD
import FreeCADGui

from . import WORKBENCH
from .i18n import tr

ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Resources", "icons", "WenQuest.svg")


MENU = "WenQuest"


def _menu_title():
    mb = FreeCADGui.getMainWindow().menuBar()
    for a in mb.actions():
        if a.text().replace("&", "") in (MENU, "问渠"):
            a.setText(tr("问渠", "WenQuest"))
            return a
    return None


class WenQuestWorkbench(FreeCADGui.Workbench):
    MenuText = "问渠"
    ToolTip = "问渠 CAD：SolidWorks 式命令区（特征 / 草图 / 装配 / 工程图……），不用切工作台"
    Icon = ICON  # 必须是真文件：FreeCAD 1.1 遇到空的 Icon 会崩

    def Initialize(self):
        # 菜单名 FreeCAD 按 Latin-1 读，中文会乱码：先用英文名建，Activated 里再把标题改成中文
        self.appendMenu(MENU, ["WQ_CommandSearch", "WQ_ViewOrientation", "Separator", "WQ_RestoreDefaults", "WQ_ClassicFreeCAD"])

    def Activated(self):
        from PySide import QtCore

        from . import ribbon

        ribbon.show()
        QtCore.QTimer.singleShot(0, _menu_title)

    def Deactivated(self):
        from . import ribbon

        ribbon.hide()

    def GetClassName(self):
        return "Gui::PythonWorkbench"


def setup():
    """FreeCAD 启动时（主窗口建好之前）调用：注册命令与工作台；新装第一次写 SolidWorks 风格缺省。"""
    from . import commands

    WenQuestWorkbench.MenuText = tr("问渠", "WenQuest")
    commands.register()
    FreeCADGui.addWorkbench(WenQuestWorkbench())
    assert WORKBENCH == WenQuestWorkbench.__name__
    try:
        done = commands.first_run()
        if done:
            FreeCAD.Console.PrintLog("WenQuest: first-run defaults " + ", ".join(done) + "\n")
    except Exception as e:  # 缺省写不进去不影响启动
        FreeCAD.Console.PrintWarning("WenQuest: defaults not applied: {}\n".format(e))
