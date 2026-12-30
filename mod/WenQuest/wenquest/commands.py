"""问渠自己的命令（WQ_ 开头）。"""

import os

import FreeCAD
import FreeCADGui as Gui

from . import PARAM_PATH, defaults
from .i18n import tr
from .fcapi import view_message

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
        _apply_units_now(done)
        FreeCAD.Console.PrintMessage(tr("已恢复：", "Restored: ") + ", ".join(done) + "\n")


def _apply_units_now(done):
    """单位制参数只在下次启动时读：写了就当场切过去（否则第一次打开的工程图偏差还是按 µm 印）。"""
    if "UserSchema" in done:
        try:
            FreeCAD.Units.setSchema(FreeCAD.ParamGet(defaults.UNITS).GetInt("UserSchema", 0))
        except Exception:
            pass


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


class ToggleSuppress:
    """压缩 / 解除压缩选中的零件设计特征（FreeCAD 1.1 特征的 Suppressed 属性；界面上原来没有按钮）。"""

    def GetResources(self):
        return {"MenuText": tr("压缩/解除压缩", "Suppress/Unsuppress"),
                "ToolTip": tr("压缩：特征留在树里但不参与计算；再点一次解除压缩",
                              "Suppress: keep the feature in the tree but skip it; click again to unsuppress"),
                "Pixmap": "edit-cut"}

    def _targets(self):
        return [o for o in Gui.Selection.getSelection() if hasattr(o, "Suppressed")]

    def IsActive(self):
        return bool(self._targets())

    def Activated(self):
        objs = self._targets()
        if not objs:
            return
        doc = objs[0].Document
        doc.openTransaction(tr("压缩/解除压缩", "Suppress/Unsuppress"))
        for o in objs:
            o.Suppressed = not o.Suppressed
        doc.recompute()
        doc.commitTransaction()


class OpenPart:
    """装配里选中的零件：打开它自己的文档（零件在别的文件里时）。"""

    def GetResources(self):
        return {"MenuText": tr("打开零件", "Open Part"),
                "ToolTip": tr("在单独的窗口里打开选中零部件的零件文档", "Open the document of the selected component"),
                "Pixmap": "document-open"}

    def _target(self):
        sel = Gui.Selection.getSelectionEx("", 0)
        if not sel:
            return None
        s = sel[0]
        obj = s.Object
        for sub in s.SubElementNames or [""]:
            try:
                o = obj.getSubObject(sub, retType=1) if sub else obj
            except Exception:
                o = obj
            linked = o.getLinkedObject(True) if hasattr(o, "getLinkedObject") else o
            if linked is not None:
                return linked
        return obj

    def IsActive(self):
        return self._target() is not None

    def Activated(self):
        o = self._target()
        if o is None:
            return
        gd = Gui.getDocument(o.Document.Name)
        views = gd.mdiViewsOfType("Gui::View3DInventor")
        if views:
            Gui.getMainWindow().setActiveWindow(views[0])
        else:
            gd.createView("Gui::View3DInventor")
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(o)
        view_message("ViewSelection")


def register():
    from .newdoc import NewCommand

    Gui.addCommand("WQ_New", NewCommand())
    Gui.addCommand("WQ_ToggleSuppress", ToggleSuppress())
    Gui.addCommand("WQ_OpenPart", OpenPart())
    from .search import FocusSearch

    Gui.addCommand("WQ_CommandSearch", FocusSearch())
    Gui.addCommand("WQ_ViewOrientation", ViewOrientation())
    Gui.addCommand("WQ_RestoreDefaults", RestoreDefaults())
    Gui.addCommand("WQ_ClassicFreeCAD", ClassicFreeCAD())
    from .drawing import Standard3View

    Gui.addCommand("WQ_Standard3View", Standard3View())
    from .modelitems import ModelItems

    Gui.addCommand("WQ_ModelItems", ModelItems())
    from .axislines import AxisCommand
    from .fitcmd import FitCommand

    Gui.addCommand("WQ_FitTolerance", FitCommand())
    Gui.addCommand("WQ_AxisLines", AxisCommand())
    from .removedsection import RemovedSectionCommand
    from .techreq import TechReqCommand

    Gui.addCommand("WQ_RemovedSection", RemovedSectionCommand())
    Gui.addCommand("WQ_TechReq", TechReqCommand())
    from .arrange import ArrangeCommand
    from .asmsection import AsmSectionCommand
    from .dxfout import ExportDXFCommand
    from .roughness import RoughnessCommand

    Gui.addCommand("WQ_Roughness", RoughnessCommand())
    Gui.addCommand("WQ_ArrangeDims", ArrangeCommand())
    from .autotolcmd import AutoToleranceCommand
    from .drawcheck import DrawCheckCommand

    Gui.addCommand("WQ_AutoTolerance", AutoToleranceCommand())

    Gui.addCommand("WQ_DrawCheck", DrawCheckCommand())
    Gui.addCommand("WQ_AsmSection", AsmSectionCommand())

    Gui.addCommand("WQ_ExportDXF", ExportDXFCommand())
    from .gdt import DatumCommand, GeomToleranceCommand

    Gui.addCommand("WQ_GeomTolerance", GeomToleranceCommand())
    Gui.addCommand("WQ_Datum", DatumCommand())
    from .bom import AutoBalloonCommand, BomCommand

    Gui.addCommand("WQ_BOM", BomCommand())
    Gui.addCommand("WQ_AutoBalloon", AutoBalloonCommand())
    from .interference import ClearanceCommand, InterferenceCommand

    Gui.addCommand("WQ_Interference", InterferenceCommand())
    Gui.addCommand("WQ_Clearance", ClearanceCommand())
    from .collision import CollisionCommand, StopAtCollisionCommand

    Gui.addCommand("WQ_CollisionDetection", CollisionCommand())
    Gui.addCommand("WQ_StopAtCollision", StopAtCollisionCommand())
    from .mates import (LimitAngleCommand, LimitDistanceCommand, LinearCouplerCommand, PathCommand,
                        SymmetricCommand, WidthCommand)

    Gui.addCommand("WQ_LimitDistance", LimitDistanceCommand())
    Gui.addCommand("WQ_LimitAngle", LimitAngleCommand())
    Gui.addCommand("WQ_WidthMate", WidthCommand())
    Gui.addCommand("WQ_SymmetricMate", SymmetricCommand())
    Gui.addCommand("WQ_PathMate", PathCommand())
    Gui.addCommand("WQ_LinearCoupler", LinearCouplerCommand())
    from .fembearing import BearingSupportCommand
    from .femtorque import TorqueCommand
    from .loadcheck import LoadCheckCommand

    Gui.addCommand("WQ_BearingSupport", BearingSupportCommand())
    Gui.addCommand("WQ_Torque", TorqueCommand())
    Gui.addCommand("WQ_LoadCheck", LoadCheckCommand())
    from .holdmates import AngleDriveCommand, LockCommand

    Gui.addCommand("WQ_LockMate", LockCommand())
    Gui.addCommand("WQ_AngleDrive", AngleDriveCommand())
    from .smartmate import SmartMateCommand

    Gui.addCommand("WQ_SmartMate", SmartMateCommand())
    from .massprops import MassPropertiesCommand

    Gui.addCommand("WQ_MassProperties", MassPropertiesCommand())
    from .smartfast import SmartFastenersCommand
    from .stdparts import StandardPartsCommand

    Gui.addCommand("WQ_StandardParts", StandardPartsCommand())
    Gui.addCommand("WQ_SmartFasteners", SmartFastenersCommand())
    from . import weldment

    weldment.register()

    from . import surfaces, surfeval

    surfaces.register()
    surfeval.register()

    from . import analysis

    analysis.register()

    from . import render

    render.register()

    from . import pdmgui

    pdmgui.register()

    from . import electrical

    electrical.register()

    from . import pipinggui

    pipinggui.register()

    from . import mold

    mold.register()

    from . import moldflowgui

    moldflowgui.register()
    from .fillets import FaceFilletCommand, FilletExpertCommand, FullRoundCommand, VariableFilletCommand

    Gui.addCommand("WQ_VariableFillet", VariableFilletCommand())
    Gui.addCommand("WQ_FaceFillet", FaceFilletCommand())
    Gui.addCommand("WQ_FullRoundFillet", FullRoundCommand())
    Gui.addCommand("WQ_FilletExpert", FilletExpertCommand())
    from .rib import RibCommand

    Gui.addCommand("WQ_Rib", RibCommand())
    # 第十五轮（细则-对标SW-15）：成形到顶点、薄壁拉伸、多厚度抽壳、检查草图、修复草图
    from .extrude import PadToVertexCommand, ThinPadCommand
    from .multishell import MultiShellCommand
    from .sketchcheck import CheckCommand, RepairCommand

    Gui.addCommand("WQ_PadToVertex", PadToVertexCommand())
    Gui.addCommand("WQ_ThinPad", ThinPadCommand())
    Gui.addCommand("WQ_MultiShell", MultiShellCommand())
    Gui.addCommand("WQ_CheckSketch", CheckCommand())
    Gui.addCommand("WQ_RepairSketch", RepairCommand())
    # 第十六轮（细则-对标SW-16）：引导线 / 中心线放样、设计表、方程式、自定义属性、相切配合、装配体 BOM 三种
    from .asmbom import AssemblyBomCommand
    from .custprops import CustomPropertiesCommand
    from .designtable import DesignTableCommand
    from .equations import EquationsCommand
    from .explodelines import ExplodeLinesCommand
    from .loft import CenterlineLoftCommand, GuideLoftCommand
    from .tangent import TangentCommand

    Gui.addCommand("WQ_GuideLoft", GuideLoftCommand())
    Gui.addCommand("WQ_CenterlineLoft", CenterlineLoftCommand())
    Gui.addCommand("WQ_DesignTable", DesignTableCommand())
    Gui.addCommand("WQ_Equations", EquationsCommand())
    Gui.addCommand("WQ_CustomProperties", CustomPropertiesCommand())
    Gui.addCommand("WQ_TangentMate", TangentCommand())
    Gui.addCommand("WQ_AssemblyBom", AssemblyBomCommand())
    Gui.addCommand("WQ_ExplodeLines", ExplodeLinesCommand())
    # 第十七轮（细则-对标SW-17）：第一角 / 第三角、半剖、断裂剖视、孔标注
    from .drawviews import BrokenOutCommand, HalfSectionCommand, HoleCalloutCommand, ProjectionAngleCommand

    Gui.addCommand("WQ_ProjectionAngle", ProjectionAngleCommand())
    Gui.addCommand("WQ_HalfSection", HalfSectionCommand())
    Gui.addCommand("WQ_BrokenOutSection", BrokenOutCommand())
    Gui.addCommand("WQ_HoleCallout", HoleCalloutCommand())
    # 质量 + CAD（细则-质量特性-38c）：检验气泡、特性清单、质量服务器
    from .charballoons import BalloonsCommand, ExportCommand, PushCommand, ResultsCommand, ServerCommand

    Gui.addCommand("WQ_InspectionBalloons", BalloonsCommand())
    Gui.addCommand("WQ_ExportCharacteristics", ExportCommand())
    Gui.addCommand("WQ_SendCharacteristics", PushCommand())
    Gui.addCommand("WQ_InspectionResults", ResultsCommand())
    Gui.addCommand("WQ_QualityServer", ServerCommand())
    # 第十九轮（细则-对标SW-19）：选择过滤器、移动 / 替换面、分割 / 移动复制实体、拖动改尺寸、凸轮 / 铰链 / 槽口
    from .directedit import MoveFaceCommand, ReplaceFaceCommand
    from .instant3d import Instant3DCommand
    from .mechmates import CamCommand, HingeCommand, SlotCommand
    from .multibody import MoveCopyCommand, SplitCommand
    from .selfilter import EdgeFilter, FaceFilter, OffFilter, VertexFilter

    Gui.addCommand("WQ_FilterFaces", FaceFilter())
    Gui.addCommand("WQ_FilterEdges", EdgeFilter())
    Gui.addCommand("WQ_FilterVertices", VertexFilter())
    Gui.addCommand("WQ_FilterOff", OffFilter())
    Gui.addCommand("WQ_MoveFace", MoveFaceCommand())
    Gui.addCommand("WQ_ReplaceFace", ReplaceFaceCommand())
    Gui.addCommand("WQ_SplitBody", SplitCommand())
    Gui.addCommand("WQ_MoveCopyBody", MoveCopyCommand())
    Gui.addCommand("WQ_Instant3D", Instant3DCommand())
    Gui.addCommand("WQ_CamMate", CamCommand())
    Gui.addCommand("WQ_HingeMate", HingeCommand())
    Gui.addCommand("WQ_SlotMate", SlotCommand())
    # 第二十轮（细则-对标SW-20）：草图文字、草图块、3D 草图、边界凸台 / 切除、包覆、圆顶、弯曲、变形
    from .boundary import BoundaryBossCommand, BoundaryCutCommand
    from .deform import DeformCommand, DomeCommand, FlexCommand, WrapCommand
    from .sketch3d import Sketch3DCommand
    from .sketchblock import InsertBlockCommand, MakeBlockCommand, SaveBlockCommand
    from .sketchtext import SketchTextCommand

    Gui.addCommand("WQ_SketchText", SketchTextCommand())
    Gui.addCommand("WQ_MakeBlock", MakeBlockCommand())
    Gui.addCommand("WQ_InsertBlock", InsertBlockCommand())
    Gui.addCommand("WQ_SaveBlock", SaveBlockCommand())
    Gui.addCommand("WQ_Sketch3D", Sketch3DCommand())
    Gui.addCommand("WQ_BoundaryBoss", BoundaryBossCommand())
    Gui.addCommand("WQ_BoundaryCut", BoundaryCutCommand())
    Gui.addCommand("WQ_Wrap", WrapCommand())
    Gui.addCommand("WQ_Dome", DomeCommand())
    Gui.addCommand("WQ_Flex", FlexCommand())
    Gui.addCommand("WQ_Deform", DeformCommand())
    # 第二十一轮（细则-对标SW-21）：零部件阵列 / 镜像 / 替换、装配特征、大装配、孔表 / 修订表、自动出图
    from .asmtools import (AsmCutCommand, AsmHoleCommand, ComponentPatternCommand, MirrorComponentCommand,
                           ReplaceComponentCommand)
    from .bigasm import ResolveAllCommand, SelectiveOpenCommand, SimplifyCommand
    from .drawtables import AutoDrawingCommand, HoleTableCommand, RevisionTableCommand

    Gui.addCommand("WQ_ComponentPattern", ComponentPatternCommand())
    Gui.addCommand("WQ_MirrorComponent", MirrorComponentCommand())
    Gui.addCommand("WQ_ReplaceComponent", ReplaceComponentCommand())
    Gui.addCommand("WQ_AsmHole", AsmHoleCommand())
    Gui.addCommand("WQ_AsmCut", AsmCutCommand())
    Gui.addCommand("WQ_SelectiveOpen", SelectiveOpenCommand())
    Gui.addCommand("WQ_ResolveAll", ResolveAllCommand())
    Gui.addCommand("WQ_Simplify", SimplifyCommand())
    Gui.addCommand("WQ_HoleTable", HoleTableCommand())
    Gui.addCommand("WQ_RevisionTable", RevisionTableCommand())
    Gui.addCommand("WQ_AutoDrawing", AutoDrawingCommand())
    # 第 187 轮：问渠电子、问渠贴片、问渠轴承在问渠 CAD 里本机运行
    from .localapps import (BearingFormCommand, BearingWebCommand, CamModelCommand, CamWebCommand, EdaCommand,
                            PcbaCommand)

    Gui.addCommand("WQ_Eda", EdaCommand())
    Gui.addCommand("WQ_Pcba", PcbaCommand())
    Gui.addCommand("WQ_BearingWeb", BearingWebCommand())
    Gui.addCommand("WQ_BearingForm", BearingFormCommand())
    Gui.addCommand("WQ_CamWeb", CamWebCommand())
    Gui.addCommand("WQ_CamModel", CamModelCommand())
    from .selfcheck import SelfCheckCommand

    Gui.addCommand("WQ_SelfCheck", SelfCheckCommand())
    from .patterns import CurvePatternCommand, FillPatternCommand, SketchPatternCommand

    Gui.addCommand("WQ_CurvePattern", CurvePatternCommand())
    Gui.addCommand("WQ_SketchPattern", SketchPatternCommand())
    Gui.addCommand("WQ_FillPattern", FillPatternCommand())
    from .thread import ThreadCommand

    Gui.addCommand("WQ_Thread", ThreadCommand())
    from .cosmetic import CosmeticThreadCommand, ThreadsToDrawingCommand

    Gui.addCommand("WQ_CosmeticThread", CosmeticThreadCommand())
    Gui.addCommand("WQ_ThreadsToDrawing", ThreadsToDrawingCommand())
    from .designlib import ShaftWizardCommand

    Gui.addCommand("WQ_ShaftWizard", ShaftWizardCommand())
    from .sketch_image import CalibrateCommand, InsertCommand

    Gui.addCommand("WQ_SketchPicture", InsertCommand())
    Gui.addCommand("WQ_ScalePicture", CalibrateCommand())
    from .configs import ComponentConfigurationCommand, ConfigurationManagerCommand

    Gui.addCommand("WQ_ConfigurationManager", ConfigurationManagerCommand())
    Gui.addCommand("WQ_ComponentConfiguration", ComponentConfigurationCommand())
    from .tree4b import DissolveFolderCommand, NewFolderCommand, SuppressFolderCommand

    Gui.addCommand("WQ_NewFolder", NewFolderCommand())
    Gui.addCommand("WQ_DissolveFolder", DissolveFolderCommand())
    Gui.addCommand("WQ_SuppressFolder", SuppressFolderCommand())


def first_run():
    """新装第一次启动：写 SolidWorks 风格缺省。返回改了的项。"""
    p = FreeCAD.ParamGet(PARAM_PATH)
    old = p.GetInt("DefaultsVersion", 0)
    defaults.sketch_colours(FreeCAD.ParamGet)
    defaults.for_26(FreeCAD.ParamGet, int(FreeCAD.Version()[0]))
    try:  # 首次启动 FreeCAD 稍后才套主题（会把草图颜色盖回去）：过几秒再看一次
        from PySide import QtCore

        QtCore.QTimer.singleShot(4000, lambda: defaults.sketch_colours(FreeCAD.ParamGet))
    except Exception:
        pass
    if old >= defaults.VERSION:
        return []
    done = defaults.apply(FreeCAD.ParamGet, defaults.set_shortcut_freecad)
    if old == 0:  # 老用户升级只补新项，不动他的导航方式
        _apply_navigation_now()
    _apply_units_now(done)
    return done
