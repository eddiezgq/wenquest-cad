"""命令区各页放什么（细则第三节表 1）。

一项是 FreeCAD 命令名；"|" 是分隔；("下拉", 中文, 英文, 图标命令, [命令…]) 是带下拉菜单的按钮。
只放真能用的命令：FreeCAD 里没有的，命令区自动跳过（测试会报出来）。
文字用 terms.csv 里的 SolidWorks 叫法（terms.label）。
"""

# 零件文档 --------------------------------------------------------------------------------
FEATURES = [
    "PartDesign_Pad",
    "WQ_PadToVertex",
    "WQ_ThinPad",
    "PartDesign_Revolution",
    "PartDesign_AdditivePipe",
    ("下拉", "放样", "Loft", "PartDesign_AdditiveLoft",
     ["PartDesign_AdditiveLoft", "WQ_GuideLoft", "WQ_CenterlineLoft"]),
    "PartDesign_AdditiveHelix",
    "WQ_Rib",
    "|",
    "PartDesign_Pocket",
    "PartDesign_Groove",
    "PartDesign_SubtractivePipe",
    "PartDesign_SubtractiveLoft",
    "PartDesign_SubtractiveHelix",
    "WQ_Thread",
    "|",
    ("下拉", "圆角", "Fillet", "PartDesign_Fillet",
     ["PartDesign_Fillet", "WQ_VariableFillet", "WQ_FaceFillet", "WQ_FullRoundFillet", "WQ_FilletExpert"]),
    "PartDesign_Chamfer",
    "PartDesign_Draft",
    ("下拉", "抽壳", "Shell", "PartDesign_Thickness", ["PartDesign_Thickness", "WQ_MultiShell"]),
    "|",
    "PartDesign_LinearPattern",
    "PartDesign_PolarPattern",
    "PartDesign_Mirrored",
    "PartDesign_MultiTransform",
    "WQ_CurvePattern",
    "WQ_SketchPattern",
    "WQ_FillPattern",
    "|",
    "PartDesign_Hole",
    "WQ_CosmeticThread",
    ("下拉", "参考几何体", "Reference Geometry", "PartDesign_Plane",
     ["PartDesign_Plane", "PartDesign_Line", "PartDesign_Point", "PartDesign_CoordinateSystem"]),
    "PartDesign_Boolean",
    ("下拉", "多实体", "Bodies", "WQ_SplitBody", ["WQ_SplitBody", "WQ_MoveCopyBody"]),
    ("下拉", "直接编辑", "Direct Editing", "WQ_MoveFace", ["WQ_MoveFace", "WQ_ReplaceFace"]),
    "WQ_Instant3D",
    ("下拉", "边界", "Boundary", "WQ_BoundaryBoss", ["WQ_BoundaryBoss", "WQ_BoundaryCut"]),
    ("下拉", "变形", "Deform", "WQ_Wrap", ["WQ_Wrap", "WQ_Dome", "WQ_Flex", "WQ_Deform"]),
    "|",
    ("下拉", "设计库", "Design Library", "WQ_ShaftWizard",
     ["WQ_ShaftWizard", "PartDesign_InvoluteGear", "PartDesign_Sprocket"]),  # 平缝机全流程实战：3.18 原来只能用程序调
    "PartDesign_Body",
    "WQ_ConfigurationManager",
    "WQ_DesignTable",
    "WQ_Equations",
    "WQ_CustomProperties",
    "WQ_NewFolder",
    "Std_SetMaterial",  # 编辑材料：工程图标题栏的材料、重量从这里来（第二轮 6.10）
    "WQ_AutoDrawing",  # 选零件直接出图（第二十一轮 6.12）
]

SKETCH = [
    "PartDesign_NewSketch",
    "Sketcher_LeaveSketch",
    "|",
    "Sketcher_Dimension",
    ("下拉", "几何关系", "Relations", "Sketcher_ConstrainCoincidentUnified",
     ["Sketcher_ConstrainCoincidentUnified", "Sketcher_ConstrainHorizontal", "Sketcher_ConstrainVertical",
      "Sketcher_ConstrainParallel", "Sketcher_ConstrainPerpendicular", "Sketcher_ConstrainTangent",
      "Sketcher_ConstrainEqual", "Sketcher_ConstrainSymmetric", "Sketcher_ConstrainLock",
      "Sketcher_ConstrainBlock"]),
    "|",
    "Sketcher_CreateLine",
    "Sketcher_CreatePolyline",
    "Sketcher_CreateRectangle",
    "Sketcher_CreateRectangle_Center",
    "Sketcher_CreateCircle",
    "Sketcher_CreateArc",
    "Sketcher_Create3PointArc",
    "Sketcher_CreateRegularPolygon",
    "Sketcher_CreateSlot",
    "Sketcher_CreateBSpline",
    "Sketcher_CreateBSplineByInterpolation",  # 过点样条（SolidWorks 的样条就是过点的；第十五轮 2.1）
    "Sketcher_CreateEllipseByCenter",
    "Sketcher_CreatePoint",
    "Sketcher_CreateFillet",
    "Sketcher_CreateChamfer",
    "|",
    "Sketcher_Trimming",
    "Sketcher_Extend",
    "Sketcher_Split",
    "Sketcher_Projection",
    "Sketcher_Intersection",
    "Sketcher_Offset",
    "Sketcher_Symmetry",
    "Sketcher_RectangularArray",
    "Sketcher_Rotate",
    "Sketcher_Translate",
    "Sketcher_Scale",
    "|",
    "Sketcher_ValidateSketch",
    "WQ_CheckSketch",
    "WQ_RepairSketch",
    "|",
    "WQ_SketchText",
    ("下拉", "块", "Blocks", "WQ_MakeBlock", ["WQ_MakeBlock", "WQ_InsertBlock", "WQ_SaveBlock"]),
    "WQ_Sketch3D",
    ("下拉", "草图图片", "Sketch Picture", "WQ_SketchPicture", ["WQ_SketchPicture", "WQ_ScalePicture"]),  # 第二十五轮 2.9
]

EVALUATE = [
    "Std_Measure",
    "WQ_MassProperties",
    "WQ_Check",
    "|",
    "Std_ToggleClipPlane",
    "Part_SectionCut",
    "|",
    "WQ_Curvature",
    "WQ_Zebra",
    "|",
    "WQ_DraftAnalysis",
    "WQ_ThicknessAnalysis",
    "WQ_UndercutAnalysis",
    "WQ_SymmetryCheck",
]

SIMULATION = [
    "FEM_Analysis",
    "FEM_MaterialSolid",
    "FEM_ConstraintFixed",
    "WQ_BearingSupport",
    "FEM_ConstraintForce",
    "WQ_Torque",
    "FEM_ConstraintPressure",
    "FEM_MeshGmshFromShape",
    "FEM_MeshNetgenFromShape",
    "FEM_SolverCalculiX",
    "WQ_LoadCheck",
    "FEM_SolverRun",
    "FEM_ResultShow",
    "|",
    "FAP_Mbd",
    "FAP_MbdAssembly",
]

# 钣金（钣金插件 SheetMetal 的命令 + 问渠钣金扩展的“转折”；第五轮）
SHEETMETAL = [
    "SheetMetal_AddBase",
    "SheetMetal_AddWall",
    "WQ_SheetMetalMiterFlange",
    "SheetMetal_AddHem",
    "SheetMetal_AddFoldWall",
    "WQ_SheetMetalJog",
    "|",
    "SheetMetal_FromSolid",
    "SheetMetal_AddBend",
    "SheetMetal_AddJunction",
    "|",
    "WQ_SheetMetalFlatPattern",
    "SheetMetal_Unfold",
    "WQ_SheetMetalBendTable",
    "WQ_SheetMetalFlatDrawing",
    "WQ_SheetMetalExportDXF",
    "|",
    "SheetMetal_AddCornerRelief",
    "WQ_SheetMetalFormingTool",
    "SheetMetal_Forming",
]

# 焊件（第六轮）
WELDMENT = [
    "WQ_StructuralMember",
    "WQ_TrimExtend",
    "|",
    "WQ_WeldBead",
    "|",
    "WQ_CutList",
    "WQ_CutListDrawing",
]

# 曲面（第七轮）
SURFACE = [
    "WQ_ExtrudedSurface",
    "WQ_RevolvedSurface",
    "WQ_SweptSurface",
    "WQ_LoftedSurface",
    "WQ_BoundarySurface",
    "WQ_PlanarSurface",
    "|",
    "Surface_Filling",
    "WQ_OffsetSurface",
    "Surface_ExtendFace",
    "WQ_TrimSurface",
    "WQ_KnitSurface",
    "WQ_Thicken",
    "|",
    "WQ_Curvature",
    "WQ_Zebra",
]

# 装配文档 --------------------------------------------------------------------------------
ASSEMBLY = [
    "Assembly_CreateAssembly",
    "Assembly_Insert",
    "Assembly_InsertNewPart",
    "WQ_StandardParts",
    "WQ_SmartFasteners",
    "|",
    "WQ_SmartMate",
    ("下拉", "配合", "Mate", "Assembly_CreateJointFixed",
     ["Assembly_CreateJointFixed", "Assembly_CreateJointRevolute", "Assembly_CreateJointCylindrical",
      "Assembly_CreateJointSlider", "Assembly_CreateJointBall", "Assembly_CreateJointDistance",
      "WQ_TangentMate", "Assembly_CreateJointParallel", "Assembly_CreateJointPerpendicular", "Assembly_CreateJointAngle",
      "Assembly_CreateJointRackPinion", "Assembly_CreateJointScrew", "Assembly_CreateJointGears",
      "Assembly_CreateJointBelt", "WQ_LockMate"]),
    ("下拉", "机械配合", "Mechanical Mates", "WQ_CamMate", ["WQ_CamMate", "WQ_HingeMate", "WQ_SlotMate", "WQ_AngleDrive"]),
    ("下拉", "高级配合", "Advanced Mates", "WQ_LimitDistance",
     ["WQ_LimitDistance", "WQ_LimitAngle", "WQ_WidthMate", "WQ_SymmetricMate", "WQ_PathMate",
      "WQ_LinearCoupler"]),
    "WQ_ComponentConfiguration",
    ("下拉", "零部件", "Components", "WQ_ComponentPattern",
     ["WQ_ComponentPattern", "WQ_MirrorComponent", "WQ_ReplaceComponent"]),
    ("下拉", "装配特征", "Assembly Features", "WQ_AsmHole", ["WQ_AsmHole", "WQ_AsmCut"]),
    ("下拉", "大装配", "Large Assembly", "WQ_SelectiveOpen", ["WQ_SelectiveOpen", "WQ_ResolveAll", "WQ_Simplify"]),
    "Assembly_ToggleGrounded",
    "Assembly_SolveAssembly",
    "|",
    "WQ_Interference",
    "WQ_Clearance",
    "WQ_CollisionDetection",
    "WQ_StopAtCollision",
    "|",
    "Assembly_CreateView",
    "WQ_ExplodeLines",
    "Assembly_CreateBom",
    "WQ_AssemblyBom",
    "WQ_CustomProperties",
    "WQ_AutoDrawing",  # 点装配里的一个零件，给它出图（第三十六轮）：轴承位、配合段要看装配才认得出
    "Assembly_CreateSimulation",
]

# 工程图 ----------------------------------------------------------------------------------
DRAWING_LAYOUT = [
    "TechDraw_PageDefault",
    "TechDraw_PageTemplate",
    "|",
    "TechDraw_View",
    "WQ_Standard3View",
    "WQ_AutoDrawing",
    "WQ_ProjectionAngle",
    "TechDraw_ProjectionGroup",
    "TechDraw_SectionView",
    "TechDraw_ComplexSection",
    "WQ_HalfSection",
    "WQ_BrokenOutSection",
    "WQ_RemovedSection",
    "WQ_AsmSection",
    "TechDraw_DetailView",
    "TechDraw_BrokenView",
    "TechDraw_ActiveView",
    "|",
    ("下拉", "导出 DXF", "Export DXF", "WQ_ExportDXF", ["WQ_ExportDXF", "TechDraw_ExportPageDXF"]),
    "TechDraw_ExportPageSVG",
    "Std_PrintPdf",
]

DRAWING_ANNOTATE = [
    "WQ_ModelItems",
    "TechDraw_Dimension",
    ("下拉", "链式 / 坐标尺寸", "Chain / Ordinate", "TechDraw_ExtensionCreateHorizChainDimension",
     ["TechDraw_ExtensionCreateHorizChainDimension", "TechDraw_ExtensionCreateVertChainDimension",
      "TechDraw_ExtensionCreateHorizCoordDimension", "TechDraw_ExtensionCreateVertCoordDimension"]),
    ("下拉", "倒角尺寸", "Chamfer Dimension", "TechDraw_ExtensionCreateHorizChamferDimension",
     ["TechDraw_ExtensionCreateHorizChamferDimension", "TechDraw_ExtensionCreateVertChamferDimension"]),
    "WQ_HoleCallout",
    "WQ_AutoTolerance",
    "WQ_FitTolerance",
    "TechDraw_HoleShaftFit",
    "WQ_GeomTolerance",
    "WQ_Datum",
    "WQ_Roughness",
    "WQ_ArrangeDims",
    "WQ_DrawCheck",
    "|",
    "WQ_TechReq",
    "TechDraw_Annotation",
    "TechDraw_RichTextAnnotation",
    "TechDraw_LeaderLine",
    "TechDraw_Balloon",
    "WQ_AutoBalloon",
    "WQ_BOM",
    ("下拉", "检验特性", "Inspection", "WQ_InspectionBalloons",
     ["WQ_InspectionBalloons", "WQ_ExportCharacteristics", "WQ_SendCharacteristics", "WQ_InspectionResults",
      "WQ_QualityServer"]),
    ("下拉", "表格", "Tables", "WQ_HoleTable", ["WQ_HoleTable", "WQ_RevisionTable", "WQ_CutListDrawing"]),
    "|",
    "TechDraw_SurfaceFinishSymbols",
    "TechDraw_WeldSymbol",
    "TechDraw_Hatch",
    "|",
    "WQ_AxisLines",
    "TechDraw_FaceCenterLine",
    "TechDraw_2LineCenterLine",
    "TechDraw_ExtensionCircleCenterLines",
    "TechDraw_ExtensionThreadHoleSide",
    "TechDraw_ExtensionThreadBoltSide",
    "WQ_ThreadsToDrawing",
    "|",
    "TechDraw_FillTemplateFields",
]

# 问渠 AI 页：AI 工作台（freecad-ai-parts）的命令；没装或没授权时这一页只有“加载问渠 AI”
AI = [
    "FAP_ChatPanel",
    "FAP_Selection",
    "FAP_Browser",
    "FAP_Connect",
    "FAP_Joints",
    "FAP_Checks",
    "FAP_Bom",
    "|",
    "FAP_AiDesign",
    "FAP_RobotDesign",
    "FAP_NewPart",
    "FAP_Enterprise",
    "|",
    "FAP_Analyses",
    "FAP_Fea",
    "FAP_Optimize",
    "FAP_Topo",
    "FAP_Twin",
    "FAP_Cam",
    "FAP_Cfd",
    "|",
    "FAP_Help",
]

# 加工（细则-对标SW-29）：问渠CAM 的加工树命令（freecad-ai-parts），由 machining.py 接进来；没带 AI 工作台时没有这一页
MACHINING = [
    "FAP_CamNewTurnJob",
    "FAP_CamNewMillJob",
    "FAP_CamJob",
    "|",
    (
        "下拉",
        "车削工序",
        "Turning Operation",
        "WQ_CamTurnOp",
        [
            "FAP_CamAddTurn_rough",
            "FAP_CamAddTurn_finish",
            "FAP_CamAddTurn_groove",
            "FAP_CamAddTurn_thread",
            "FAP_CamAddTurn_drill",
            "FAP_CamAddTurn_bore",
            "FAP_CamAddTurn_face_groove",
            "FAP_CamAddTurn_part",
        ],
    ),
    (
        "下拉",
        "铣削工序",
        "Milling Operation",
        "WQ_CamMillOp",
        [
            "FAP_CamAddMill_face",
            "FAP_CamAddMill_pocket",
            "FAP_CamAddMill_adaptive",
            "FAP_CamAddMill_rest",
            "FAP_CamAddMill_profile",
            "FAP_CamAddMill_chain",
            "FAP_CamAddMill_drill",
            "FAP_CamAddMill_spot",
            "FAP_CamAddMill_cbore",
            "FAP_CamAddMill_csink",
            "FAP_CamAddMill_ream",
            "FAP_CamAddMill_fine_bore",
            "FAP_CamAddMill_back_bore",
            "FAP_CamAddMill_tap",
            "FAP_CamAddMill_helix",
            "FAP_CamAddMill_thread_mill",
            "FAP_CamAddMill_thread_ext",
            "FAP_CamAddMill_chamfer",
            "FAP_CamDeburr",
            "FAP_CamAddMill_engrave",
            "FAP_CamAddMill_probe",
            "FAP_CamAddMill_rough3d",
            "FAP_CamAddMill_rest3d",
            "FAP_CamAddMill_rest_finish",
            "FAP_CamAddMill_steep_shallow",
            "FAP_CamAddMill_scallop",
            "FAP_CamAddMill_parallel",
            "FAP_CamAddMill_zlevel",
            "FAP_CamAddMill_project",
            "FAP_CamAddMill_flowline",
            "FAP_CamAddMill_blend",
            "FAP_CamAddMill_surface",
            "FAP_CamAddMill_waterline",
            "FAP_CamAddMill_flat",
            "FAP_CamAddMill_spiral",
            "FAP_CamAddMill_radial",
            "FAP_CamAddMill_pencil",
        ],
    ),
    (
        "下拉",
        "动力刀工序",
        "Live-Tool Operation",
        "WQ_CamLiveOp",
        [
            "FAP_CamLive_live_flat",
            "FAP_CamLive_live_keyway",
            "FAP_CamLive_live_face",
            "FAP_CamLive_live_incl_hole",
        ],
    ),
    (
        "下拉",
        "五轴工序",
        "Five-Axis Operation",
        "WQ_CamFiveOp",
        [
            "FAP_CamFive_drill5",
            "FAP_CamFive_deburr5",
            "FAP_CamFive_swarf5",
            "FAP_CamFive_surface5",
            "FAP_CamFive_curve5",
            "FAP_CamFive_impeller5",
        ],
    ),
    (
        "下拉",
        "多面装夹",
        "More Setups",
        "WQ_CamMillJob",
        [
            "FAP_CamHoleSetups",
            "FAP_CamTiltSetup", "FAP_CamPlaneSetups",
            "FAP_CamRestSetups",
        ],
    ),
    "|",
    "FAP_CamOpRegen",
    "FAP_CamOpConfirm",
    "FAP_CamOpUp",
    "FAP_CamOpDown",
    "FAP_CamReplay",
    "|",
    "FAP_CamTools",
    "FAP_CamMachines",
    "FAP_CamPosts",
    "FAP_CamCheck",
]

# 渲染（第九轮）
RENDER = [
    "WQ_Appearance",
    "WQ_Decal",  # 贴图（第二十五轮 1.12）
    "|",
    "WQ_Render",
    "WQ_Turntable",
]

# PDM（第十轮）
PDM = [
    "WQ_PdmPanel",
    "WQ_PdmNewVault",
    "WQ_PdmOpenVault",
    "|",
    "WQ_PdmAdd",
    "WQ_PdmCheckOut",
    "WQ_PdmCheckIn",
    "WQ_PdmUndoCheckOut",
    "|",
    "WQ_PdmSubmit",
    "WQ_PdmApprove",
    "WQ_PdmReject",
    "WQ_PdmChange",
    "|",
    "WQ_PdmCard",
    "WQ_PdmHistory",
    "WQ_PdmWhereUsed",
    "WQ_PdmVerify",
]

# 电气（第十一轮）
ELECTRICAL = [
    "WQ_ConnPoint",
    "|",
    "WQ_HarnessRoute",
    "WQ_WireLibrary",
    "WQ_HarnessWireList",
    "|",
    "WQ_HarnessCheck",
    "WQ_HarnessFlatten",
    "WQ_HarnessExport",
]

# 管路（第十二轮）
PIPING = [
    "WQ_PipeLibrary",
    "WQ_PipeRoute",
    "|",
    "WQ_PipeHard",
    "WQ_PipeTube",
    "|",
    "WQ_PipeCheck",
    "WQ_PipeDrawing",
    "WQ_PipeExport",
]

# 模具（第十三轮）
MOLD = [
    "WQ_DraftAnalysis",
    "WQ_UndercutAnalysis",
    "|",
    "WQ_MoldScale",
    "WQ_PartingLine",
    "WQ_ShutOff",
    "WQ_CoreCavity",
    "WQ_SideCore",
    "|",
    "WQ_MoldList",
]

# 塑料填充分析（第十四轮）
FILL = [
    "WQ_FillSetup",
    "WQ_FillGate",
    "WQ_FillVent",
    "WQ_FillPack",
    "|",
    "WQ_FillRun",
    "WQ_FillStop",
    "|",
    "WQ_FillChannels",
    "WQ_FillCool",
    "WQ_FillWarp",
    "|",
    "WQ_FillResults",
    "WQ_FillPlay",
    "WQ_FillReport",
]

# 每种文档的页：(键, 中文, 英文, 内容)
SELECTION_FILTER = ("下拉", "选择过滤器", "Selection Filter", "WQ_FilterFaces",
                    ["WQ_FilterFaces", "WQ_FilterEdges", "WQ_FilterVertices", "WQ_FilterOff"])
for _page in (FEATURES, SKETCH, SURFACE, EVALUATE):
    _page += ["|", SELECTION_FILTER]   # 第十九轮 1.11：零件的主要几页都有选择过滤器（只放 FreeCAD 自带命令的页：插件页没装插件时要整页藏起来）

# 问渠工具（第 187 轮）：电子、贴片、轴承在本机运行（原来是服务器上的网页）
TOOLS = [
    "WQ_Eda",
    "WQ_Pcba",
    "|",
    "WQ_BearingWeb",
    "WQ_BearingForm",
    "|",
    "WQ_CamWeb",
    "WQ_CamModel",
    "|",
    "WQ_SelfCheck",
]

PAGES = {
    "part": [
        ("features", "特征", "Features", FEATURES),
        ("sketch", "草图", "Sketch", SKETCH),
        ("sheetmetal", "钣金", "Sheet Metal", SHEETMETAL),
        ("weldment", "焊件", "Weldments", WELDMENT),
        ("surface", "曲面", "Surfaces", SURFACE),
        ("evaluate", "评估", "Evaluate", EVALUATE),
        ("mold", "模具", "Mold Tools", MOLD),
        ("fill", "填充分析", "Plastics", FILL),
        ("simulation", "仿真", "Simulation", SIMULATION),
        ("machining", "加工", "Machining", MACHINING),
        ("render", "渲染", "Render", RENDER),
        ("electrical", "电气", "Electrical", ELECTRICAL),
        ("piping", "管路", "Piping", PIPING),
        ("pdm", "PDM", "PDM", PDM),
        ("tools", "问渠工具", "WenQuest Tools", TOOLS),
        ("ai", "问渠 AI", "WenQuest AI", AI),
    ],
    "assembly": [
        ("assembly", "装配体", "Assembly", ASSEMBLY),
        ("sketch", "草图", "Sketch", SKETCH),
        ("evaluate", "评估", "Evaluate", EVALUATE),
        ("simulation", "仿真", "Simulation", SIMULATION),
        ("render", "渲染", "Render", RENDER),
        ("electrical", "电气", "Electrical", ELECTRICAL),
        ("piping", "管路", "Piping", PIPING),
        ("pdm", "PDM", "PDM", PDM),
        ("tools", "问渠工具", "WenQuest Tools", TOOLS),
        ("ai", "问渠 AI", "WenQuest AI", AI),
    ],
    "drawing": [
        ("layout", "视图布局", "View Layout", DRAWING_LAYOUT),
        ("annotate", "注解", "Annotation", DRAWING_ANNOTATE),
        ("sketch", "草图", "Sketch", SKETCH),
        ("evaluate", "评估", "Evaluate", EVALUATE),
        ("pdm", "PDM", "PDM", PDM),
    ],
}

AI_WORKBENCH = "AiPartsWorkbench"
# 可选命令：AI 工作台（没装、没授权时没有）、钣金插件和问渠钣金扩展（单独的模块，没带时没有）；命令区跳过
OPTIONAL_PREFIX = ("FAP_", "SheetMetal_", "WQ_SheetMetal")


def commands(items):
    """展开一页里的全部命令名（含下拉里的）。"""
    out = []
    for it in items:
        if it == "|":
            continue
        if isinstance(it, tuple):
            out.extend(it[4])
        else:
            out.append(it)
    return out


def all_commands():
    seen = []
    for pages in PAGES.values():
        for _k, _zh, _en, items in pages:
            for c in commands(items):
                if c not in seen:
                    seen.append(c)
    return seen
