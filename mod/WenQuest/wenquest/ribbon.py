"""问渠命令区（细则 1.1）：主窗口上方一条分页的命令区，页随文档类型变，不用切工作台。

放在一个没有标题栏的停靠窗里（FreeCAD 切工作台时会收起不认识的工具栏，停靠窗不受影响）。
每个按钮是自己的 QAction：文字用 SolidWorks 叫法，点了执行 FreeCAD 命令，可用状态跟着原命令走。
"""

import FreeCAD
import FreeCADGui as Gui
import os

from PySide import QtCore, QtGui

try:
    from PySide import QtWidgets
except ImportError:  # 老 PySide 封装
    QtWidgets = QtGui

from . import i18n, layout, terms
from .i18n import tr


def _run(cmd):
    from . import taskpanel

    taskpanel.run(cmd)


OBJECT_NAME = "WQ_CommandManager"
BIG = 28    # 大按钮图标
SMALL = 16  # 小按钮图标
ROWS = 3    # 小按钮一列放几个
BIG_PER_SECTION = 2  # 长的段前几个用大按钮


# ---------------------------------------------------------------- 当前文档是什么
def doc_kind():
    """'drawing' | 'assembly' | 'part'。当前窗口是工程图页 → 工程图；文档里有装配 → 装配体；其他 → 零件。"""
    try:
        mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
        sub = mdi.activeSubWindow() if mdi else None
        w = sub.widget() if sub else None
        if w is not None and "TechDraw" in w.metaObject().className():
            return "drawing"
    except Exception:
        pass
    doc = FreeCAD.ActiveDocument
    if doc is not None:
        for o in doc.Objects:
            if o.TypeId == "Assembly::AssemblyObject":
                return "assembly"
    return "part"


def editing_sketch():
    try:
        gd = Gui.ActiveDocument
        vp = gd.getInEdit() if gd else None
        return bool(vp) and vp.Object.TypeId == "Sketcher::SketchObject"
    except Exception:
        return False


def available(cmd):
    try:
        return Gui.Command.get(cmd) is not None
    except Exception:
        return False


def borrowed_icon(name):
    """借命令 name 的图标：它的按钮已建好就用按钮的；否则按它登记的图标文件或资源名找（工作台没激活过时按钮还没有，
    12-05 在 Eddie 电脑上看到“筋”“转折”等按钮没图标）。都找不到返回空图标。"""
    import os

    try:
        __import__(name.split("_")[0] + "Gui")  # 图标资源跟着模块的界面部分载入（如 SpreadsheetGui）
    except Exception:
        pass
    try:
        c = Gui.Command.get(name)
        acts = c.getAction() if c is not None else []
        if acts and not acts[0].icon().isNull():
            return acts[0].icon()
        pm = c.getInfo().get("pixmap", "") if c is not None else ""
    except Exception:
        pm = ""
    for cand in (pm if pm and os.path.isfile(pm) else None, ":/icons/{}.svg".format(pm) if pm else None,
                 ":/icons/{}.svg".format(name), os.path.join(ICONS, name + ".svg")):
        if cand and QtCore.QFile.exists(cand):  # 资源路径（:/icons/…）也认
            return QtGui.QIcon(cand)
    return QtGui.QIcon()


# ---------------------------------------------------------------- 按钮
ICONS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Resources", "icons")
ICON_FROM = {"FAP_CamNewTurnJob": "WQ_CamTurnJob", "FAP_CamNewMillJob": "WQ_CamMillJob", "FAP_CamJob": "WQ_CamJob",
             "FAP_CamOpRegen": "WQ_CamRegen", "FAP_CamOpConfirm": "WQ_CamConfirm", "FAP_CamOpUp": "WQ_CamUp",
             "FAP_CamOpDown": "WQ_CamDown", "FAP_CamReplay": "WQ_CamReplay", "FAP_CamTools": "WQ_CamTools",
             "FAP_CamMachines": "WQ_CamMachine", "FAP_CamPosts": "WQ_CamPost", "FAP_CamCheck": "WQ_CamCheck",
             "WQ_Eda": "Std_DlgMacroExecute", "WQ_Pcba": "Std_DlgMacroExecute", "WQ_BearingWeb": "Std_DlgMacroExecute",
             "WQ_BearingForm": "PartDesign_Revolution", "WQ_CamWeb": "Std_DlgMacroExecute",
             "WQ_CamModel": "Part_Cylinder",
             "WQ_ComponentPattern": "PartDesign_LinearPattern", "WQ_MirrorComponent": "PartDesign_Mirrored",
             "WQ_ReplaceComponent": "Assembly_InsertLink", "WQ_AsmHole": "PartDesign_Hole",
             "WQ_AsmCut": "PartDesign_Pocket", "WQ_SelectiveOpen": "Std_Open", "WQ_ResolveAll": "Std_Refresh",
             "WQ_Simplify": "Part_Box", "WQ_HoleTable": "TechDraw_SpreadsheetView",
             "WQ_RevisionTable": "TechDraw_SpreadsheetView", "WQ_AutoDrawing": "TechDraw_ProjectionGroup",
             "WQ_SketchText": "Draft_ShapeString", "WQ_MakeBlock": "Sketcher_ConstrainBlock",
             "WQ_InsertBlock": "Sketcher_ConstrainBlock", "WQ_SaveBlock": "Sketcher_ConstrainBlock",
             "WQ_Sketch3D": "Sketcher_CreatePolyline", "WQ_SketchPicture": "Std_ViewScreenShot", "WQ_ScalePicture": "Sketcher_Scale", "WQ_BoundaryBoss": "PartDesign_AdditiveLoft",
             "WQ_BoundaryCut": "PartDesign_SubtractiveLoft", "WQ_Wrap": "PartDesign_AdditiveCylinder",
             "WQ_Dome": "PartDesign_AdditiveSphere", "WQ_Flex": "Draft_Stretch", "WQ_Deform": "Draft_Stretch",
             "WQ_FilterFaces": "Part_SelectFilter", "WQ_FilterEdges": "Part_SelectFilter",
             "WQ_FilterVertices": "Part_SelectFilter", "WQ_FilterOff": "Part_SelectFilter",
             "WQ_MoveFace": "Part_Offset", "WQ_ReplaceFace": "Part_Offset", "WQ_SplitBody": "Part_BooleanFragments",
             "WQ_MoveCopyBody": "Std_TransformManip", "WQ_Instant3D": "Std_TransformManip",
             "WQ_CamMate": "Assembly_CreateJointRevolute", "WQ_HingeMate": "Assembly_CreateJointRevolute",
             "WQ_SlotMate": "Assembly_CreateJointSlider",
             "WQ_ProjectionAngle": "TechDraw_ProjectionGroup", "WQ_HalfSection": "TechDraw_SectionView",
             "WQ_BrokenOutSection": "TechDraw_ComplexSection", "WQ_HoleCallout": "TechDraw_DiameterDimension",
             "WQ_GuideLoft": "PartDesign_AdditiveLoft", "WQ_CenterlineLoft": "PartDesign_AdditiveLoft",
             "WQ_DesignTable": "Spreadsheet_CreateSheet", "WQ_Equations": "Std_VarSet",
             "WQ_CustomProperties": "Std_DlgParameter", "WQ_TangentMate": "Assembly_CreateJointDistance",
             "WQ_AssemblyBom": "Assembly_CreateBom", "WQ_ExplodeLines": "Assembly_CreateView",
             "WQ_PadToVertex": "PartDesign_Pad", "WQ_ThinPad": "PartDesign_Pad", "WQ_MultiShell": "PartDesign_Thickness",
             "WQ_CheckSketch": "Sketcher_ValidateSketch", "WQ_RepairSketch": "Sketcher_ValidateSketch",
             "WQ_Standard3View": "TechDraw_ProjectionGroup", "WQ_ModelItems": "TechDraw_LengthDimension",
             "WQ_FitTolerance": "TechDraw_HoleShaftFit", "WQ_AutoTolerance": "TechDraw_HoleShaftFit", "WQ_AxisLines": "TechDraw_2LineCenterLine",
             "WQ_RemovedSection": "TechDraw_SectionView", "WQ_AsmSection": "TechDraw_SectionView", "WQ_TechReq": "TechDraw_Annotation",
             "WQ_Roughness": "TechDraw_SurfaceFinishSymbols", "WQ_ArrangeDims": "TechDraw_ExtensionPosVertChainDimension", "WQ_DrawCheck": "Part_CheckGeometry",
             "WQ_ExportDXF": "TechDraw_ExportPageDXF",
             "WQ_GeomTolerance": "TechDraw_Annotation", "WQ_Datum": "TechDraw_Annotation",
             "WQ_BOM": "TechDraw_SpreadsheetView", "WQ_AutoBalloon": "TechDraw_Balloon",
             "WQ_Interference": "Part_Common", "WQ_Clearance": "Std_MeasureDistance",
             "WQ_CollisionDetection": "Part_CheckGeometry", "WQ_StopAtCollision": "Std_DlgParameter",
             "WQ_LimitDistance": "Assembly_CreateJointSlider", "WQ_LimitAngle": "Assembly_CreateJointRevolute",
             "WQ_BearingSupport": "FEM_ConstraintBearing", "WQ_Torque": "FEM_ConstraintForce", "WQ_LoadCheck": "FEM_ConstraintForce",
             "WQ_LockMate": "Assembly_CreateJointFixed", "WQ_AngleDrive": "Assembly_CreateJointAngle",
             "WQ_WidthMate": "Assembly_CreateJointDistance", "WQ_SymmetricMate": "Assembly_CreateJointParallel",
             "WQ_PathMate": "Assembly_CreateJointCylindrical", "WQ_LinearCoupler": "Assembly_CreateJointRackPinion",
             "WQ_SmartMate": "Assembly_CreateJointFixed", "WQ_MassProperties": "Std_Measure",
             "WQ_VariableFillet": "PartDesign_Fillet", "WQ_FaceFillet": "PartDesign_Fillet",
             "WQ_FullRoundFillet": "PartDesign_Fillet", "WQ_FilletExpert": "PartDesign_Fillet",
             "WQ_Rib": "PartDesign_AdditiveWedge",
             "WQ_SheetMetalJog": "SheetMetal_AddFoldWall", "WQ_SheetMetalMiterFlange": "SheetMetal_AddWall",
             "WQ_SheetMetalFlatPattern": "SheetMetal_Unfold", "WQ_SheetMetalBendTable": "Spreadsheet_CreateSheet",
             "WQ_SheetMetalFlatDrawing": "TechDraw_PageDefault", "WQ_SheetMetalExportDXF": "Std_Export",
             "WQ_SheetMetalFormingTool": "SheetMetal_Forming",
             "WQ_StructuralMember": "Part_Extrude", "WQ_TrimExtend": "Part_Cut", "WQ_WeldBead": "Part_Chamfer",
             "WQ_CutList": "Spreadsheet_CreateSheet", "WQ_CutListDrawing": "TechDraw_SpreadsheetView",
             "WQ_StandardParts": "Part_Cylinder", "WQ_SmartFasteners": "Assembly_CreateJointRevolute",
             "WQ_CurvePattern": "PartDesign_PolarPattern", "WQ_SketchPattern": "PartDesign_LinearPattern",
             "WQ_FillPattern": "PartDesign_MultiTransform",
             "WQ_Thread": "PartDesign_SubtractiveHelix",
             "WQ_CosmeticThread": "TechDraw_ExtensionThreadBoltSide",
             "WQ_ThreadsToDrawing": "TechDraw_ExtensionThreadHoleSide",
             "WQ_ConfigurationManager": "Spreadsheet_CreateSheet",
             "WQ_ComponentConfiguration": "Spreadsheet_CreateSheet",
             "WQ_ExtrudedSurface": "Part_Extrude", "WQ_RevolvedSurface": "Part_Revolve",
             "WQ_SweptSurface": "Part_Sweep", "WQ_LoftedSurface": "Part_Loft",
             "WQ_BoundarySurface": "Surface_GeomFillSurface", "WQ_PlanarSurface": "Part_MakeFace",
             "WQ_OffsetSurface": "Part_Offset", "WQ_TrimSurface": "Part_Slice", "WQ_KnitSurface": "Part_Compound",
             "WQ_Thicken": "Part_Thickness", "WQ_Curvature": "WQ_Curvature",
             "WQ_Zebra": "WQ_Zebra", "WQ_Check": "WQ_Check", "WQ_DraftAnalysis": "WQ_DraftAnalysis",
             "WQ_ThicknessAnalysis": "WQ_ThicknessAnalysis", "WQ_UndercutAnalysis": "WQ_UndercutAnalysis",
             "WQ_SymmetryCheck": "WQ_SymmetryCheck", "WQ_Appearance": "WQ_Appearance", "WQ_Decal": "Std_ViewScreenShot", "WQ_Render": "WQ_Render",
             "WQ_Turntable": "WQ_Turntable", "Surface_Filling": "Surface_Filling", "Surface_ExtendFace": "Surface_ExtendFace",
             "WQ_NewFolder": "Std_Group", "WQ_DissolveFolder": "Std_Group", "WQ_SuppressFolder": "Std_Group",
             "WQ_PdmPanel": "WQ_PdmPanel", "WQ_PdmNewVault": "WQ_PdmNewVault", "WQ_PdmOpenVault": "WQ_PdmOpenVault", "WQ_PdmAdd": "WQ_PdmAdd", "WQ_PdmCheckOut": "WQ_PdmCheckOut", "WQ_PdmCheckIn": "WQ_PdmCheckIn", "WQ_PdmUndoCheckOut": "WQ_PdmUndoCheckOut", "WQ_PdmSubmit": "WQ_PdmSubmit", "WQ_PdmApprove": "WQ_PdmApprove", "WQ_PdmReject": "WQ_PdmReject", "WQ_PdmChange": "WQ_PdmChange", "WQ_PdmCard": "WQ_PdmCard", "WQ_PdmHistory": "WQ_PdmHistory", "WQ_PdmWhereUsed": "WQ_PdmWhereUsed", "WQ_PdmVerify": "WQ_PdmVerify",
             "WQ_ConnPoint": "WQ_ConnPoint", "WQ_HarnessRoute": "WQ_HarnessRoute", "WQ_WireLibrary": "WQ_WireLibrary", "WQ_HarnessWireList": "WQ_HarnessWireList", "WQ_HarnessCheck": "WQ_HarnessCheck", "WQ_HarnessFlatten": "WQ_HarnessFlatten", "WQ_HarnessExport": "WQ_HarnessExport",
             "WQ_PipeLibrary": "WQ_PipeLibrary", "WQ_PipeRoute": "WQ_PipeRoute", "WQ_PipeHard": "WQ_PipeHard", "WQ_PipeTube": "WQ_PipeTube", "WQ_PipeCheck": "WQ_PipeCheck", "WQ_PipeDrawing": "WQ_PipeDrawing", "WQ_PipeExport": "WQ_PipeExport",
             "WQ_MoldScale": "WQ_MoldScale", "WQ_PartingLine": "WQ_PartingLine", "WQ_ShutOff": "WQ_ShutOff", "WQ_CoreCavity": "WQ_CoreCavity", "WQ_SideCore": "WQ_SideCore", "WQ_MoldList": "WQ_MoldList",
             **{c: c for c in ("WQ_FillSetup", "WQ_FillGate", "WQ_FillVent", "WQ_FillRun", "WQ_FillStop", "WQ_FillResults",
                               "WQ_FillPlay", "WQ_FillReport", "WQ_FillPack", "WQ_FillChannels", "WQ_FillCool",
                               "WQ_FillWarp")}}


def command_action(cmd, parent):
    """给 FreeCAD 命令做一个命令区用的 QAction。命令不存在返回 None。"""
    if not available(cmd):
        return None
    fc = Gui.Command.get(cmd)
    src = (fc.getAction() or [None])[0]
    a = QtGui.QAction(parent)
    a.setObjectName("wq:" + cmd)
    a.setText(terms.label(cmd))
    info = fc.getInfo()
    own = terms.resources(cmd)                    # 问渠、AI 工作台的命令：按现在的语言问，不用注册时存下的
    words = own.get("ToolTip", "") if own else src.statusTip() if src else info.get("toolTip", "")
    tip = "<b>{}</b><br>{}<br><i>{}</i>".format(terms.label(cmd), words, cmd)
    a.setToolTip(tip)
    icon = src.icon() if src is not None else QtGui.QIcon()
    if icon.isNull() and cmd in ICON_FROM:  # 问渠命令借 FreeCAD 命令的图标（注册时那个工作台的图标还没加载）
        icon = borrowed_icon(ICON_FROM[cmd])
    a.setIcon(icon)
    if src is not None:
        a.setEnabled(src.isEnabled())

        def sync(src=src, a=a):
            try:
                a.setEnabled(src.isEnabled())
            except RuntimeError:  # 原命令的 QAction 已经没了
                pass

        src.changed.connect(sync)

        def unhook():  # 不收参数：收了 PySide 会给正在删的按钮再造一个包装
            # 这一页被删掉（命令区重建）时把挂在 FreeCAD 命令上的同步断开：不然每重建一次就在原命令上多挂一个
            # 指向已删按钮的回调，越积越多，原命令每变一次都要去碰已经删掉的对象
            try:
                src.changed.disconnect(sync)
            except (RuntimeError, TypeError):
                pass

        a.destroyed.connect(unhook)
    a.setProperty("wq_command", cmd)
    state = _switch_state(cmd)
    if state is not None:
        # 开关命令（碰撞检测、碰上就停）：按钮显示开 / 关，点一下切换，命令的 Activated 收到切换后的状态。
        # Gui.runCommand(cmd) 对开关命令传 0（等于“关”），所以点了总是关——12-03 本机实测发现。
        a.setCheckable(True)
        a.setChecked(state)
        a.triggered.connect(lambda checked=False, c=cmd: _toggle(c, checked))
        return a
    a.triggered.connect(lambda checked=False, c=cmd: _run(c))
    return a


def _switch_state(cmd):
    """开关命令现在开着没有；不是开关命令返回 None。"""
    from . import collision

    states = {"WQ_CollisionDetection": collision.enabled, "WQ_StopAtCollision": collision.stop_at_collision}
    return bool(states[cmd]()) if cmd in states else None


def _toggle(cmd, checked):
    Gui.runCommand(cmd, 1 if checked else 0)


def _button(action, big):
    b = QtWidgets.QToolButton()
    b.setDefaultAction(action)
    b.setAutoRaise(True)
    if big:
        b.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
        b.setIconSize(QtCore.QSize(BIG, BIG))
        # 字不省略（窄屏时整页左右滚动，不把“拉伸凸台/基体”缩成“拉…体”）
        b.setMinimumWidth(max(56, b.fontMetrics().horizontalAdvance(action.text()) + 16))
    else:
        b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        b.setIconSize(QtCore.QSize(SMALL, SMALL))
    b.setObjectName("wqbtn:" + (action.property("wq_command") or action.text()))
    return b


def _group_button(item, parent, big):
    _tag, zh, en, icon_cmd, cmds = item
    acts = [a for a in (command_action(c, parent) for c in cmds) if a is not None]
    if not acts:
        return None, []
    menu = QtWidgets.QMenu(parent)
    for a in acts:
        menu.addAction(a)
    # 不用“带菜单的 QAction 当按钮的默认动作”：Qt 6 下那样按钮的下拉里多套一层
    # （点开只有一个“高级配合 ▸”，再进一层才是命令），点按钮本身也没反应——12-03 本机实测发现。
    # 按钮自己放文字、图标和菜单，点按钮本身运行第一个命令，点小箭头弹出全部命令。
    b = QtWidgets.QToolButton()
    b.setAutoRaise(True)
    b.setText(tr(zh, en))
    icon_src = next((a for a in acts if a.property("wq_command") == icon_cmd), acts[0])
    ic = icon_src.icon()
    b.setIcon(borrowed_icon(icon_cmd) if ic.isNull() else ic)  # 加工页的下拉：命令自己没图标
    b.setToolTip(tr(zh, en) + "<br>" + "<br>".join(a.text() for a in acts))
    if big:
        b.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
        b.setIconSize(QtCore.QSize(BIG, BIG))
        b.setMinimumWidth(max(56, b.fontMetrics().horizontalAdvance(b.text()) + 28))
    else:
        b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        b.setIconSize(QtCore.QSize(SMALL, SMALL))
    b.setObjectName("wqbtn:group:" + en)
    b.setMenu(menu)
    b.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)
    b.clicked.connect(lambda checked=False, a=acts[0]: a.trigger())
    b._wq_menu, b._wq_acts = menu, acts  # Python 这边也拿住，免得被回收
    return b, acts


def _sections(items):
    sec = [[]]
    for it in items:
        if it == "|":
            if sec[-1]:
                sec.append([])
        else:
            sec[-1].append(it)
    return [s for s in sec if s]


class Page(QtWidgets.QWidget):
    """一页：一段一段排；短的段（≤3 个）全是大按钮，长的段第一个大、其余小按钮三行一列（同 SolidWorks 命令管理器）。"""

    def __init__(self, key, items, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("wqpage:" + key)
        self.actions_by_cmd = {}
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(4, 2, 4, 2)
        row.setSpacing(2)
        first = True
        for sec in _sections(items):
            widgets = []  # (widget, big)
            for i, it in enumerate(sec):
                big = len(sec) <= 3 or i < BIG_PER_SECTION
                if isinstance(it, tuple):
                    b, acts = _group_button(it, self, big)
                    for a in acts:
                        self.actions_by_cmd[a.property("wq_command")] = a
                else:
                    a = command_action(it, self)
                    b = _button(a, big) if a is not None else None
                    if a is not None:
                        self.actions_by_cmd[it] = a
                if b is not None:
                    widgets.append((b, big))
            if not widgets:
                continue
            if not first:
                line = QtWidgets.QFrame()
                line.setFrameShape(QtWidgets.QFrame.VLine)
                line.setFrameShadow(QtWidgets.QFrame.Sunken)
                row.addWidget(line)
            first = False
            small = []
            for w, big in widgets:
                if big:
                    row.addWidget(w)
                else:
                    small.append(w)
            for c in range(0, len(small), ROWS):
                col = QtWidgets.QVBoxLayout()
                col.setSpacing(0)
                for w in small[c:c + ROWS]:
                    col.addWidget(w)
                col.addStretch(1)
                row.addLayout(col)
        row.addStretch(1)

    def commands(self):
        return list(self.actions_by_cmd)


class Ribbon(QtWidgets.QWidget):
    """命令区本体：上面页签 + 搜索框，下面当前页。"""

    changed = QtCore.Signal(str, str)  # 文档类型, 页

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("WQ_Ribbon")
        self.kind = None
        self.pages = {}
        self._ncmds = 0
        self._sketch = False
        self._before_sketch = None
        self._task_done = False
        self._docked = False
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(4, 0, 4, 0)
        self.tabs = QtWidgets.QTabBar()
        self.tabs.setObjectName("WQ_Tabs")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.currentChanged.connect(self._show_tab)
        top.addWidget(self.tabs)
        top.addStretch(1)
        self.corner = QtWidgets.QHBoxLayout()
        from .search import SearchBox

        self.search = SearchBox()
        self.corner.addWidget(self.search)
        top.addLayout(self.corner)
        v.addLayout(top)
        self.stack = QtWidgets.QStackedWidget()
        # 窗口窄、一页放不下时左右滚动（不换行，保持 SolidWorks 的排法）
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setObjectName("WQ_RibbonScroll")
        self.scroll.setWidget(self.stack)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        v.addWidget(self.scroll)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.poll)

    def changeEvent(self, ev):
        """切换界面语言（特色 T8：中英一键切换）：命令区、搜索框、菜单标题跟着换。"""
        if ev.type() == QtCore.QEvent.LanguageChange:
            QtCore.QTimer.singleShot(0, self._relabel)
        super().changeEvent(ev)

    def _relabel(self):
        from . import newdoc, workbench

        terms.relabel_commands()
        self.build(self.kind)
        self.search.setPlaceholderText(tr("搜索命令（Ctrl+F）", "Search commands (Ctrl+F)"))
        self.search.refresh()
        workbench._menu_title()
        workbench._selector_text()
        newdoc.set_default_template()                      # 新建图纸的缺省图框跟着语言换

    # -- 建页
    def build(self, kind=None):
        kind = kind or doc_kind()
        keep = self.current_key()
        self.kind = kind
        self._ncmds = len(Gui.listCommands())
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        self.pages = {}
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        for key, zh, en, items in layout.PAGES[kind]:
            if key in ("sheetmetal", "machining") and not any(available(c) for c in layout.commands(items)):
                continue  # 没带钣金插件、AI 工作台：不显示这一页（先查再建页：建了不放进去的页会被回收，连累别的界面）
            if key == "ai" and not any(available(c) for c in layout.commands(items)):
                page = self._ai_placeholder()
            else:
                page = Page(key, items)
            self.pages[key] = page
            self.stack.addWidget(page)
            i = self.tabs.addTab(tr(zh, en))
            self.tabs.setTabData(i, key)
        self.tabs.blockSignals(False)
        keys = [self.tabs.tabData(i) for i in range(self.tabs.count())]
        self.select(keep if keep in keys else keys[0])
        self.changed.emit(self.kind, self.current_key())

    def _ai_placeholder(self):
        page = QtWidgets.QWidget()
        page.setObjectName("wqpage:ai")
        page.commands = lambda: []
        h = QtWidgets.QHBoxLayout(page)
        b = QtWidgets.QPushButton(tr("加载问渠 AI", "Load WenQuest AI"))
        b.setObjectName("WQ_LoadAI")
        b.clicked.connect(load_ai)
        ok = layout.AI_WORKBENCH in Gui.listWorkbenches()
        b.setEnabled(ok)
        h.addWidget(b)
        if not ok:
            h.addWidget(QtWidgets.QLabel(tr("没有装 AI 工作台，或者没有授权", "The AI workbench is not installed or not licensed")))
        h.addStretch(1)
        return page

    # -- 页签
    def current_key(self):
        i = self.tabs.currentIndex()
        return self.tabs.tabData(i) if i >= 0 else None

    def select(self, key):
        for i in range(self.tabs.count()):
            if self.tabs.tabData(i) == key:
                self.tabs.setCurrentIndex(i)
                self._show_tab(i)
                return True
        return False

    def _show_tab(self, i):
        key = self.tabs.tabData(i)
        if key in self.pages:
            # 栈的大小只按当前页算（否则按最宽的一页算，窄页也会出滚动条）
            for k, p in self.pages.items():
                pol = QtWidgets.QSizePolicy.Preferred if k == key else QtWidgets.QSizePolicy.Ignored
                p.setSizePolicy(pol, pol)
            self.stack.setCurrentWidget(self.pages[key])
            self.stack.adjustSize()
            h = self.pages[key].sizeHint().height()
            sb = self.scroll.horizontalScrollBar().sizeHint().height()
            self.scroll.setFixedHeight(h + (sb if self.pages[key].sizeHint().width() > self.scroll.width() else 0))
            self.changed.emit(self.kind or "", key)

    def page(self, key=None):
        return self.pages.get(key or self.current_key())

    # -- 跟着文档、编辑状态走
    def poll(self):
        kind = doc_kind()
        if kind != self.kind or len(Gui.listCommands()) != self._ncmds:
            self.build(kind)
            self.search.refresh()
        sk = editing_sketch()
        if sk and not self._sketch:
            self._before_sketch = self.current_key()
            self.select("sketch")
        elif self._sketch and not sk:
            if self._before_sketch and self._before_sketch != "sketch":
                self.select(self._before_sketch)
        self._sketch = sk
        self._hide_foreign_toolbars()
        self._ticks = getattr(self, "_ticks", 0) + 1
        if kind == "drawing" and self._ticks % 10 == 0:  # 约 3 秒一次：标题栏跟着零件的材料、比例更新（对标表 6.10）
            self._autofill()
        self._task()
        from . import popups

        popups.hook_active_view()
        if kind == "assembly":  # 装配文档的三维视图：按住 Alt 拖 = 智能配合（对标表 5.5）
            try:
                from . import smartmate

                smartmate.install_alt_drag()
            except Exception:
                pass
        if not self._docked:  # 任务面板放左边（启动时它可能还没建好，这里补做一次）
            from . import taskpanel

            self._docked = taskpanel.dock_left(raise_tasks=False)
            try:
                idle = not Gui.Control.activeDialog()
            except Exception:
                idle = True
            if self._docked and idle:  # 启动时左边先显示模型树（FreeCAD 可能记着上次停在任务面板）
                self._back_to_tree()

    def _task(self):
        """有任务面板时统一样式（细则 1.3）。"""
        try:
            active = Gui.Control.activeDialog()
        except Exception:
            active = False
        if active:
            from . import taskpanel

            taskpanel.hole_class()
        if active and not self._task_done:
            from . import taskpanel

            self._task_done = taskpanel.decorate() > 0
        elif not active:
            if self._task_done:
                self._back_to_tree()
            self._task_done = False

    _foreign = None

    @staticmethod
    def _autofill():
        from . import drawing

        try:
            page = drawing.active_page()
            if page is not None and not Gui.Control.activeDialog():
                drawing.autofill_title_block(page)
                from . import bom

                bom.refresh(page)  # 装配改了：明细表、序号跟着改（对标表 6.9）
                from . import drawviews

                drawviews.place_sections(page)  # 刚建好的剖视图放到原视图旁边（细则-33 甲10）
                drawviews.fix_page_symbols(page)  # 粗糙度符号写成 ISO 的“Ra 3,2”（对标表 6.7）
                from . import fonts

                fonts.fix_page_notes(page)  # 中文注释用仿宋（细则-对标SW-27 第 5 项）
        except Exception as e:  # 标题栏填不上不影响画图
            FreeCAD.Console.PrintLog("WenQuest: title block autofill: {}\n".format(e))

    def _hide_foreign_toolbars(self):
        """零件设计、草图、装配、工程图自己的工具栏不在问渠里出现：命令都在命令区。
        FreeCAD 编辑草图结束时会把“草图”工具栏恢复显示（12-03 Eddie 本机：命令区被挤下去一行）。"""
        from . import WORKBENCH, workbench

        try:
            if Gui.activeWorkbench().name() != WORKBENCH:
                return
        except Exception:
            return
        if not self._foreign:
            names = set()
            for wb in workbench.AUTO_SWITCH:
                try:
                    names |= set(Gui.getWorkbench(wb).listToolbars())
                except Exception:
                    pass
            try:
                names -= set(Gui.getWorkbench(WORKBENCH).listToolbars())
            except Exception:
                pass
            self._foreign = names
        mw = Gui.getMainWindow()
        for tb in mw.findChildren(QtWidgets.QToolBar):
            if tb.parent() is mw and tb.isVisible() and tb.objectName() in self._foreign:
                tb.hide()

    @staticmethod
    def _back_to_tree():
        """任务面板关了：左边翻回模型树（SolidWorks 关掉属性管理器后回到设计树）。"""
        model = Gui.getMainWindow().findChild(QtWidgets.QDockWidget, "Model")
        if model is not None and model.isVisible():
            model.raise_()

    def start(self):
        self.build()
        self.timer.start()

    def stop(self):
        self.timer.stop()


def load_ai():
    """加载 AI 工作台（会弹它自己的首次设置），然后回到问渠。"""
    from . import WORKBENCH

    try:
        Gui.activateWorkbench(layout.AI_WORKBENCH)
    finally:
        Gui.activateWorkbench(WORKBENCH)


# ---------------------------------------------------------------- 停靠窗
_dock = None


def dock():
    """主窗口上方的命令区停靠窗（只建一次）。"""
    global _dock
    if _dock is not None:
        try:
            _dock.objectName()
            return _dock
        except RuntimeError:
            _dock = None
    mw = Gui.getMainWindow()
    d = QtWidgets.QDockWidget(mw)
    d.setObjectName(OBJECT_NAME)
    d.setWindowTitle(tr("问渠命令区", "WenQuest CommandManager"))
    d.setTitleBarWidget(QtWidgets.QWidget(d))
    d.setFeatures(QtWidgets.QDockWidget.NoDockWidgetFeatures)
    d.setAllowedAreas(QtCore.Qt.TopDockWidgetArea)
    r = Ribbon(d)
    d.setWidget(r)
    d.ribbon = r
    mw.addDockWidget(QtCore.Qt.TopDockWidgetArea, d)
    _dock = d
    try:
        from . import femunits

        femunits.install(r)  # 仿真页用带 N、MPa 的单位制（细则-对标SW-29）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: simulation units not installed: {}\n".format(e))
    return d


def ribbon():
    return dock().ribbon


def show():
    d = dock()
    d.show()
    d.ribbon.start()


def hide():
    if _dock is not None:
        try:
            _dock.ribbon.stop()
            _dock.hide()
        except RuntimeError:
            pass
