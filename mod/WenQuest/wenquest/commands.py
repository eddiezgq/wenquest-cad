"""问渠自己的命令（WQ_ 开头）。"""

import os

import FreeCAD
import FreeCADGui as Gui

from . import PARAM_PATH, defaults
from .i18n import tr

ICONS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Resources", "icons")

VIEWS = [
    ("Std_ViewFront", "前视", "Front"),
    ("Std_ViewRear", "后视", "Back"),
    ("Std_ViewLeft", "左视", "Left"),
    ("Std_ViewRight", "右视", "Right"),
    ("Std_ViewTop", "上视", "Top"),
    ("Std_ViewBottom", "下视", "Bottom"),
    ("Std_ViewIsometric", "等轴测", "Isometric"),
    ("Std_AlignToSelection", "正视于", "Normal To"),
]


def _qt():
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    return QtGui, QtWidgets


class ViewOrientation:
    """空格：在鼠标处弹出视向菜单（SolidWorks 的“视图方向”）。"""

    def GetResources(self):
        return {"MenuText": tr("视图方向", "View Orientation"),
                "ToolTip": tr("弹出视向菜单：前视、上视、等轴测、正视于……", "Pick a standard view"),
                "Pixmap": "view-axonometric"}

    def IsActive(self):
        return Gui.ActiveDocument is not None

    def Activated(self):
        QtGui, QtWidgets = _qt()
        menu = QtWidgets.QMenu(Gui.getMainWindow())
        menu.setObjectName("WQ_ViewOrientationMenu")
        from . import terms

        for cmd, _zh, _en in VIEWS:
            try:
                src = Gui.Command.get(cmd).getAction()[0]
                a = menu.addAction(src.icon(), terms.label(cmd))
            except Exception:
                a = menu.addAction(terms.label(cmd))
            a.triggered.connect(lambda checked=False, c=cmd: Gui.runCommand(c))
        menu.popup(QtGui.QCursor.pos())


class RestoreDefaults:
    """把导航方式、视向快捷键、启动工作台恢复成 SolidWorks 风格。"""

    def GetResources(self):
        return {"MenuText": tr("恢复 SolidWorks 风格缺省", "Restore SolidWorks-style defaults"),
                "ToolTip": tr("鼠标操作、Ctrl+1…8 视向、空格视图定向、启动时进问渠界面",
                              "Mouse navigation, Ctrl+1…8 views, Space for view orientation, start in WenQuest")}

    def IsActive(self):
        return True

    def Activated(self):
        done = defaults.apply(FreeCAD.ParamGet, defaults.set_shortcut_freecad, force=True)
        _apply_navigation_now()
        FreeCAD.Console.PrintMessage(tr("已恢复：", "Restored: ") + ", ".join(done) + "\n")


def _apply_navigation_now():
    """已打开的 3D 视图立刻换导航方式（参数只对新视图生效）。"""
    try:
        for gd in [Gui.getDocument(d) for d in FreeCAD.listDocuments()]:
            for v in gd.mdiViewsOfType("Gui::View3DInventor"):
                v.setNavigationType(defaults.NAVIGATION)
    except Exception:
        pass


class ClassicFreeCAD:
    """切到 FreeCAD 原样的工作台（零件设计）。"""

    def GetResources(self):
        return {"MenuText": tr("FreeCAD 原样界面", "Classic FreeCAD workbenches"),
                "ToolTip": tr("收起问渠命令区，切到 FreeCAD 原来的零件设计工作台；从工作台列表选“问渠”回来",
                              "Hide the CommandManager and switch to FreeCAD's Part Design workbench")}

    def IsActive(self):
        return True

    def Activated(self):
        Gui.activateWorkbench("PartDesignWorkbench")


def register():
    from .search import FocusSearch

    Gui.addCommand("WQ_CommandSearch", FocusSearch())
    Gui.addCommand("WQ_ViewOrientation", ViewOrientation())
    Gui.addCommand("WQ_RestoreDefaults", RestoreDefaults())
    Gui.addCommand("WQ_ClassicFreeCAD", ClassicFreeCAD())


def first_run():
    """新装第一次启动：写 SolidWorks 风格缺省。返回改了的项。"""
    p = FreeCAD.ParamGet(PARAM_PATH)
    if p.GetInt("DefaultsVersion", 0) >= defaults.VERSION:
        return []
    done = defaults.apply(FreeCAD.ParamGet, defaults.set_shortcut_freecad)
    _apply_navigation_now()
    return done
