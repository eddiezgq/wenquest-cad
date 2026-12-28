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


def _selector_text():
    """工作台下拉框和“视图 → 工作台”菜单里本工作台的字跟界面语言（FreeCAD 只在启动时读一次 MenuText）。"""
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    text = tr("问渠", "WenQuest")
    WenQuestWorkbench.MenuText = text
    mw = FreeCADGui.getMainWindow()
    n = 0
    action = getattr(QtGui, "QAction", None) or QtWidgets.QAction  # Qt6 在 QtGui，Qt5 在 QtWidgets
    for a in mw.findChildren(action):
        if a.objectName() == WORKBENCH or a.data() == WORKBENCH:
            a.setText(text)
            n += 1
    for cb in mw.findChildren(QtWidgets.QComboBox):
        if "Workbench" not in cb.metaObject().className():
            continue
        for i in range(cb.count()):
            if cb.itemText(i) in ("问渠", "WenQuest") or cb.itemData(i) == WORKBENCH:
                cb.setItemText(i, text)
                n += 1
    return n


# 编辑这些模块的对象时，FreeCAD 会自己切到它们的工作台（零件设计特征：PartDesign ViewProvider::setEdit；
# 草图：ViewObject.EditingWorkbench；装配、工程图同理）。在问渠里编辑时切回问渠，命令区不消失；
# 编辑结束 FreeCAD 按原样切回“原来的工作台”= 问渠。
AUTO_SWITCH = ("PartDesignWorkbench", "SketcherWorkbench", "AssemblyWorkbench", "TechDrawWorkbench")


def _editing():
    try:
        gd = FreeCADGui.ActiveDocument
        if gd is not None and gd.getInEdit() is not None:
            return True
        return bool(FreeCADGui.Control.activeDialog())
    except Exception:
        return False


def _after_switch():
    from . import ribbon

    try:
        now = FreeCADGui.activeWorkbench().name()
    except Exception:
        now = ""
    if now == WORKBENCH:
        return
    if now in AUTO_SWITCH and _editing():
        FreeCADGui.activateWorkbench(WORKBENCH)
        return
    from . import popups

    popups.watch_selection(False)
    ribbon.hide()


class WenQuestWorkbench(FreeCADGui.Workbench):
    MenuText = "问渠"
    ToolTip = "问渠 CAD：SolidWorks 式命令区（特征 / 草图 / 装配 / 工程图……），不用切工作台"
    Icon = ICON  # 必须是真文件：FreeCAD 1.1 遇到空的 Icon 会崩

    def Initialize(self):
        # 菜单名 FreeCAD 按 Latin-1 读，中文会乱码：先用英文名建，Activated 里再把标题改成中文
        self.appendMenu(MENU, ["WQ_New", "Separator", "WQ_CommandSearch", "WQ_ViewOrientation", "Separator", "WQ_RestoreDefaults", "WQ_ClassicFreeCAD"])

    def Activated(self):
        from PySide import QtCore

        from . import machining, ribbon

        machining.register()  # “加工”页的命令（要在建命令区之前）
        ribbon.show()
        QtCore.QTimer.singleShot(0, _menu_title)
        from . import popups, taskpanel

        popups.watch_selection(True)
        # 任务面板一开始就放在左边、和模型树叠在一起（第一次）；不抢模型树的页
        QtCore.QTimer.singleShot(0, lambda: taskpanel.dock_left(raise_tasks=False))

    def Deactivated(self):
        from PySide import QtCore

        # 先别收命令区：可能是编辑特征、草图时 FreeCAD 自己切走的，切回来后再看
        QtCore.QTimer.singleShot(0, _after_switch)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


def setup():
    """FreeCAD 启动时（主窗口建好之前）调用：注册命令与工作台；新装第一次写 SolidWorks 风格缺省。"""
    from . import commands, terms

    terms.watch_commands()                                 # 要在注册命令之前：切换语言时按对象重写名字
    WenQuestWorkbench.MenuText = tr("问渠", "WenQuest")
    commands.register()
    FreeCADGui.addWorkbench(WenQuestWorkbench())
    assert WORKBENCH == WenQuestWorkbench.__name__
    try:
        from . import uiguard

        uiguard.install()  # 面板关掉后注销它的 Python 包装：不注销会偶发崩溃（细则-对标SW-33 末节）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: panel guard not installed: {}\n".format(e))
    try:
        from . import newdoc

        newdoc.set_default_template()  # “新建图纸”缺省用问渠的 A3：中文国标、英文 ISO（每次启动都对一下路径）
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            from . import fonts

            fonts.map_svg_fonts()
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: GB template not set: {}\n".format(e))
    try:
        from . import collision

        if collision.enabled():  # 上次开着碰撞检测：接着开
            collision.enable(True)
        from . import mates

        mates.install()  # 宽度、对称配合：零件改了自动重算
        from . import dimplace

        dimplace.install()  # 智能尺寸：选好两个对象后点哪儿放哪儿（细则-对标SW-30）
        from . import autocons

        autocons.install()  # 画线时自动加的约束多余了，自动让路（细则-对标SW-30）
        from . import newview

        newview.install()  # 新文件视图 200 mm 宽，第一个实体画完自动适应（细则-对标SW-30）
        from . import asmnames

        asmnames.install()  # 插入零件：装配树里用零件文件的名字，不再全叫 Body（细则-对标SW-30）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: collision detection not restored: {}\n".format(e))
    try:
        from PySide import QtCore

        from . import holes

        # GB 柱头孔表写进用户数据目录，孔特征“沉孔类型”里能选（细则-对标SW-4 第 6 步）。
        # 要读 FreeCAD 的螺纹规格表（建一个临时文档），等主窗口起来以后再做。
        holes.seed()  # 先放好现成的一份：打开文件可能比下面这句早（细则-对标SW-29）
        QtCore.QTimer.singleShot(1500, holes.install_quietly)
        from . import tree4b

        QtCore.QTimer.singleShot(1200, tree4b.setup_gui)  # 设计树回退棒、文件夹右键（细则-对标SW-4b）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: GB hole tables not installed: {}\n".format(e))
    try:
        from . import gbmaterials

        gbmaterials.register()  # 国标材料库（细则-对标SW-27 第 6 项）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: GB materials not registered: {}\n".format(e))
    try:
        point_fem_to_bundled_ccx()
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: CalculiX path not set: {}\n".format(e))
    try:
        from . import ccxfix

        ccxfix.install()  # 求解器“缺省”明写 SPOOLES：安装包里的 PaStiX 在 Windows 上会崩（卡点 27）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: CalculiX solver default not set: {}\n".format(e))
    try:
        from . import loadcheck

        loadcheck.install()  # 求解前列合力、求解后核对支反力（细则-对标SW-28 第 6 项）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: FEM load check not installed: {}\n".format(e))
    try:
        from . import meshcheck

        meshcheck.install()  # 曲边单元优化缺省打开，划完就查坏单元（细则-对标SW-30 第一批）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: FEM mesh check not installed: {}\n".format(e))
    try:
        from . import fempanels

        fempanels.install()  # 划网格面板直接点“确定”也划；振型倍数按零件大小定（细则-对标SW-30 第二批）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: FEM panels not adjusted: {}\n".format(e))
    try:
        from . import femresults

        femresults.install()  # 模态只存振型，应力要看时算；色标 MPa；中文标签（细则-对标SW-30 第二批）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: FEM results not adjusted: {}\n".format(e))
    try:
        from . import femview

        femview.install()  # 算完直接显示等效应力云图，色标对得上（细则-对标SW-29 第 4 步）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: FEM result view not installed: {}\n".format(e))
    try:
        patch_fem_modal_pipeline()
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: FEM modal result patch not applied: {}\n".format(e))
    try:
        done = commands.first_run()
        if done:
            FreeCAD.Console.PrintLog("WenQuest: first-run defaults " + ", ".join(done) + "\n")
    except Exception as e:  # 缺省写不进去不影响启动
        FreeCAD.Console.PrintWarning("WenQuest: defaults not applied: {}\n".format(e))


def point_fem_to_bundled_ccx():
    """有限元（FEM）求解器 CalculiX：安装包自带，但不在 PATH 上，FreeCAD 默认只按名字 "ccx" 找，
    找不到就跑不起来（第十九轮服务器实测 10.6）。
    0.20 起安装包另带 MSYS2 的 CalculiX 2.23（env\\Library\\ccx\\ccx.exe，连同它要的 DLL，过了接触自检；
    conda 那个 2.21 的 Windows 包接触算错，freecad-ai-parts M51 细则-F4），优先用它。
    用户自己设过、而且不是安装包自带的路径：不动。设的路径失效、或是旧的自带 ccx：改指向首选的那个。
    返回设好的路径或 None。"""
    import os
    import shutil
    import sys

    grp = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/Ccx")
    cur = grp.GetString("ccxBinaryPath", "")
    cands = [c for c in (os.path.join(sys.prefix, "Library", "ccx", "ccx.exe"),
                         os.path.join(sys.prefix, "Library", "bin", "ccx.exe"),
                         os.path.join(FreeCAD.getHomePath(), "bin", "ccx.exe")) if os.path.isfile(c)]
    if not cands:
        return None
    norm = [os.path.normcase(os.path.abspath(c)) for c in cands]
    if cur and shutil.which(cur):
        here = os.path.normcase(os.path.abspath(cur))
        if here not in norm or here == norm[0]:
            return None                                  # 用户自己的，或已经是首选
    grp.SetString("ccxBinaryPath", cands[0])
    return cands[0]


def unique_steps(values):
    """多步结果的步值（模态的各阶频率）去重：相同的往上挪一点点（相对 1e-6），保持顺序。
    方截面梁两个方向的弯曲频率相同（833.4、833.4），FreeCAD 的结果管线要求步值互不相同，
    否则整个结果读不进来（第二十轮服务器实测 10.6）。"""
    out = []
    for v in values:
        v = float(v)
        while any(abs(v - u) <= 1e-12 * max(1.0, abs(u)) for u in out):
            v += 1e-6 * max(1.0, abs(v))
        out.append(v)
    return out


def patch_fem_modal_pipeline():
    """包一层 FreeCAD FEM 读 CalculiX 结果时建管线的函数：多步结果的步值先去重（见 unique_steps）。"""
    import importlib

    try:
        mod = importlib.import_module("feminout.importCcxFrdResults")
    except Exception:
        return False
    orig = getattr(mod, "setupPipeline", None)
    if orig is None or getattr(orig, "_wq_unique", False):
        return False

    def setupPipeline(doc, analysis, results_name, result_data):  # noqa: N802
        if isinstance(result_data, (list, tuple)) and len(result_data) == 4:
            result_data = [result_data[0], unique_steps(result_data[1]), result_data[2], result_data[3]]
        return orig(doc, analysis, results_name, result_data)

    setupPipeline._wq_unique = True
    mod.setupPipeline = setupPipeline
    return True
