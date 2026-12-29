"""首次运行缺省（细则第一节 1.7、第二节“新装才改缺省”）。

只在没写过本模块标记（DefaultsVersion）时改；用户以后自己改的设置不动。
版本升了只补新加的项（plan 里每项带“从第几版起”），老用户已经改过的旧项不动。
命令区里的“恢复 SolidWorks 风格缺省”调用 apply(force=True)。
"""

from . import PARAM_PATH, WORKBENCH

VERSION = 4

# 启动时在后台加载：命令区要用这些工作台的命令，不用再切工作台（FreeCAD 自己的 BackgroundAutoloadModules 机制）
PRELOAD = [
    "PartDesignWorkbench",
    "SketcherWorkbench",
    "AssemblyWorkbench",
    "TechDrawWorkbench",
    "FemWorkbench",
    "PartWorkbench",
]

NAVIGATION = "Gui::SolidWorksNavigationStyle"

# SolidWorks 的视向快捷键；FreeCAD 原来的数字键（0–6）留着
VIEW_SHORTCUTS = {
    "Std_ViewFront": "Ctrl+1",
    "Std_ViewRear": "Ctrl+2",
    "Std_ViewLeft": "Ctrl+3",
    "Std_ViewRight": "Ctrl+4",
    "Std_ViewTop": "Ctrl+5",
    "Std_ViewBottom": "Ctrl+6",
    "Std_ViewIsometric": "Ctrl+7",
    "Std_AlignToSelection": "Ctrl+8",
    "WQ_ViewOrientation": "Space",
    "WQ_New": "Ctrl+N",  # SolidWorks：Ctrl+N 打开“新建”对话框（零件 / 装配体 / 工程图）
}

# 这些键原来归别的命令：给 SolidWorks 用法让出来（空格原来是“切换可见”；启动时它的按钮还没建，按名字清）
FREE_KEYS = {"Space": ["Std_ToggleVisibility"], "Ctrl+N": ["Std_New"]}

GENERAL = "User parameter:BaseApp/Preferences/General"
VIEW = "User parameter:BaseApp/Preferences/View"
UNITS = "User parameter:BaseApp/Preferences/Units"
PARTDESIGN = "User parameter:BaseApp/Preferences/Mod/PartDesign"
TECHDRAW = "User parameter:BaseApp/Preferences/Mod/TechDraw/General"
OVERLAY_RIGHT = "User parameter:BaseApp/MainWindow/DockWindows/OverlayRight"
TREEVIEW = "User parameter:BaseApp/Preferences/TreeView"
TD_STANDARDS = "User parameter:BaseApp/Preferences/Mod/TechDraw/Standards"
TD_DECOR = "User parameter:BaseApp/Preferences/Mod/TechDraw/Decorations"

# 颜色：FreeCAD 参数里存成 0xRRGGBBAA
SW_UNDER = 0x0000FFFF   # 欠定义：蓝
SW_FULL = 0x000000FF    # 完全定义：黑


def plan():
    """要写的参数：[(路径, 类型, 名字, 值)]。纯数据，便于测试。"""
    return [
        (GENERAL, "String", "AutoloadModule", WORKBENCH),
        (GENERAL, "String", "BackgroundAutoloadModules", ",".join(PRELOAD)),
        (VIEW, "String", "NavigationStyle", NAVIGATION),
        (VIEW, "Bool", "ZoomAtCursor", True),
        # 6 =“小零件 / 数控（mm、mm/min）”：长度一律按 mm 显示，和 SolidWorks 一样。原来用 0（标准），
        # 小于 0.01 mm 的量会换成 µm 显示——工程图上 Ø12j5 的偏差 0.005 mm 印成了“+5”（平缝机实战卡点 10）
        (UNITS, "Int", "UserSchema", 6),
        # 点实体、双击工程图时 FreeCAD 会自己切到零件设计 / 工程图工作台，命令区就没了：关掉
        (PARTDESIGN, "Bool", "SwitchToWB", False),
        (TECHDRAW, "Bool", "SwitchToWB", False),
        # FreeCAD 1.1 缺省把任务面板放在右边的浮层里（OverlayRight 的 Widgets 缺省 "Tasks,"）。
        # 问渠把它放在左边和模型树叠在一起（SolidWorks 属性管理器的位置）；浮层要关掉，
        # 否则右边留一个空浮层，第一次按 Esc 先被它吃掉（关浮层），取消不了参数面板。
        (OVERLAY_RIGHT, "String", "Widgets", ""),
    ] + [item for item, _since in _ADDED]


# 第 2 版起（12-03 Eddie 本机）：在工程图里点模型树的零件，FreeCAD 会跳到零件的 3D 窗口（树与视图同步），
# 命令区跟着换成零件页，下一下就点错了命令。SolidWorks 在设计树里选东西不切窗口：关掉同步。
_ADDED = [
    ((TREEVIEW, "Bool", "SyncView", False), 2),
    # 第 3 版起（细则-对标SW-15，2.2）：草图颜色照 SolidWorks——欠定义蓝、完全定义黑（FreeCAD 原来白 / 绿）；
    # 过定义时 FreeCAD 把冲突、冗余的约束标红（和 SolidWorks 一样），不用改
    ((VIEW, "Unsigned", "SketchEdgeColor", SW_UNDER), 3),
    ((VIEW, "Unsigned", "FullyConstraintElementColor", SW_FULL), 3),
    ((VIEW, "Unsigned", "SketchVertexColor", SW_UNDER), 3),
    # 第 4 版起（细则-平缝机全流程实战，卡点 10、11）：单位制见上；工程图线型按 ISO 128（= GB/T 4457.4），
    # 中心线 04 号细点画线（FreeCAD 缺省 ANSI，中心线画成长短划）
    ((UNITS, "Int", "UserSchema", 6), 4),
    ((TD_STANDARDS, "Int", "LineStandard", 2), 4),
    ((TD_DECOR, "Int", "CenterLineStyle", 4), 4),
]

# FreeCAD 自带的几套主题（首次启动时套用“FreeCAD Light”）会写草图颜色，可能在问渠写完以后才写，把颜色盖回去。
# 每次启动再看一眼：颜色还是哪套 FreeCAD 主题的原值（或没写过），就换成 SolidWorks 的；用户自己挑过的颜色不动。
THEME_COLOURS = {
    "SketchEdgeColor": {0, 556083711, 4294967295, 4059297279},
    "SketchVertexColor": {0, 556083711, 4294967295, 4059297279, 3218210047},
    "FullyConstraintElementColor": {0, 798901503, 2161156351, 11173887},
}
SKETCH_COLOURS = {"SketchEdgeColor": SW_UNDER, "SketchVertexColor": SW_UNDER, "FullyConstraintElementColor": SW_FULL}


def sketch_colours(param):
    """把仍是 FreeCAD 主题原值的草图颜色换成 SolidWorks 约定。返回改了的名字。"""
    g = param(VIEW)
    done = []
    for name, value in SKETCH_COLOURS.items():
        cur = g.GetUnsigned(name, 0)
        if cur != value and cur in THEME_COLOURS[name]:
            g.SetUnsigned(name, value)
            done.append(name)
    return done


FEM_CCX = "User parameter:BaseApp/Preferences/Mod/Fem/Ccx"
DOCUMENT = "User parameter:BaseApp/Preferences/Document"


def for_26(param, major):
    """FreeCAD 26.3 起才有意义的缺省：没写过才写，用户设过的不动。每次启动看一眼（从 1.1.4 升上来的用户也补得到）。

    - 新文件用斜视图：26.3 新建草图是在三维里点基准面，俯视时前视面、右视面侧着对人，点不到；
    - “求解器 CalculiX”按钮建原来那种求解器：26.3 改成只出云图管线、没有数值结果对象的新求解器，
      结果面板、载荷核对、模态换算都读不到；
    - 后台重算关掉：重算在另一个线程跑，还没算完命令就往下走，取到的是旧形状（细则-升级FreeCAD26.3）。"""
    if major < 26:
        return []
    done = []
    g = param(VIEW)
    if not g.GetString("NewDocumentCameraOrientation", ""):
        g.SetString("NewDocumentCameraOrientation", "Trimetric")
        done.append("NewDocumentCameraOrientation")
    for path, name in ((DOCUMENT, "EnableAsyncRecompute"), (FEM_CCX, "ResultAsPipeline")):
        g = param(path)
        if name not in (g.GetBools() or []):
            g.SetBool(name, False)
            done.append(name)
    return done


def _items(since):
    """since 版以后新加的项（since=0 = 全部）。"""
    if since <= 0:
        return plan()
    return [item for item, v in _ADDED if v > since]


def applied(param):
    return param(PARAM_PATH).GetInt("DefaultsVersion", 0) >= VERSION


def apply(param, shortcuts=None, force=False):
    """param(path) -> FreeCAD 参数组；shortcuts: {命令: 键} 的写入函数 set_shortcut(cmd, key)。

    返回实际改了的项（列表），没改返回 []。
    """
    if applied(param) and not force:
        return []
    old_version = 0 if force else param(PARAM_PATH).GetInt("DefaultsVersion", 0)
    done = []
    for path, kind, name, value in _items(old_version):
        grp = param(path)
        if kind == "String" and name == "BackgroundAutoloadModules":
            # 合并，不覆盖用户已有的后台加载
            old = [x for x in grp.GetString(name).split(",") if x]
            value = ",".join(old + [w for w in PRELOAD if w not in old])
        getattr(grp, "Set" + kind)(name, value)
        done.append(name)
    if shortcuts is not None and old_version == 0:
        for cmd, key in VIEW_SHORTCUTS.items():
            if shortcuts(cmd, key):
                done.append(cmd)
    param(PARAM_PATH).SetInt("DefaultsVersion", VERSION)
    return done


def set_shortcut_freecad(cmd, key):
    """把快捷键给 cmd；别的命令占着这个键就先让出来（例如空格原来是“切换可见”）。"""
    import FreeCADGui

    try:
        c = FreeCADGui.Command.get(cmd)
    except Exception:
        c = None
    if c is None:
        return False
    others = list(FreeCADGui.Command.listByShortcut(key) or []) + FREE_KEYS.get(key, [])
    for other in others:
        o = FreeCADGui.Command.get(other) if other != cmd else None
        if o is not None:  # 启动时按钮还没建，getShortcut() 读不出来，所以不先比对，直接清
            o.setShortcut("")
    c.setShortcut(key)
    return True
