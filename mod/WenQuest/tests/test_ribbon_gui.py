"""第 1、2 步：首次运行缺省、问渠工作台、命令区（细则-对标SW-1 第四节 1、2）。"""

import pytest

from fcutil import close_all, finish_task, new_doc, pump, rect_sketch

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def test_new_install_starts_in_wenquest_with_solidworks_defaults():
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import WORKBENCH

    assert Gui.activeWorkbench().name() == WORKBENCH
    view = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View")
    assert view.GetString("NavigationStyle") == "Gui::SolidWorksNavigationStyle"
    for cmd, key in [("Std_ViewFront", "Ctrl+1"), ("Std_ViewIsometric", "Ctrl+7"), ("Std_AlignToSelection", "Ctrl+8"),
                     ("WQ_ViewOrientation", "Space")]:
        assert Gui.Command.get(cmd).getShortcut() == key, cmd
    # 空格只归“视图定向”：原来的“切换可见”让出来，免得一个键两个命令
    assert Gui.Command.get("Std_ToggleVisibility").getShortcut() != "Space"


def test_new_3d_views_use_solidworks_navigation():
    doc = new_doc()
    import FreeCADGui as Gui

    assert Gui.ActiveDocument.ActiveView.getNavigationType() == "Gui::SolidWorksNavigationStyle"
    assert doc is not None


def test_every_freecad_command_in_the_layout_exists():
    import FreeCADGui as Gui

    from wenquest import layout

    pump(1.0)
    missing = [c for c in layout.all_commands()
               if not c.startswith(layout.OPTIONAL_PREFIX) and Gui.Command.get(c) is None]
    assert missing == []


def test_part_document_pages_and_buttons():
    from wenquest import ribbon

    new_doc()
    r = ribbon.ribbon()
    r.poll()
    assert r.kind == "part"
    import FreeCADGui as Gui

    # 焊件页：第六轮；曲面页：第七轮；渲染页：第九轮；PDM 页：第十轮；电气页：第十一轮；管路页：第十二轮；模具页：第十三轮；填充分析页：第十四轮
    # 问渠工具页（电子、贴片、轴承本机运行）：第 187 轮
    tabs = ["features", "sketch", "weldment", "surface", "evaluate", "mold", "fill", "simulation", "render", "electrical",
            "piping", "pdm", "tools", "ai"]
    if Gui.Command.get("SheetMetal_AddBase") is not None:  # 带了钣金插件（细则-对标SW-5）：多一页“钣金”
        tabs.insert(2, "sheetmetal")
    if Gui.Command.get("FAP_CamJob") is not None:  # 带了 AI 工作台（问渠CAM）：多一页“加工”（细则-对标SW-29）
        tabs.insert(tabs.index("render"), "machining")
    assert [r.tabs.tabData(i) for i in range(r.tabs.count())] == tabs
    feats = r.page("features").commands()
    for c in ["PartDesign_Pad", "PartDesign_Pocket", "PartDesign_Revolution", "PartDesign_Fillet", "PartDesign_Chamfer",
              "PartDesign_Thickness", "PartDesign_LinearPattern", "PartDesign_Hole", "PartDesign_Plane"]:
        assert c in feats, c
    # 没装 AI 工作台：问渠 AI 页只有“加载问渠 AI”
    if "FAP_Selection" not in Gui.listCommands():        # 同一次运行里别的测试可能已经加载了 AI 工作台
        assert r.page("ai").commands() == []


def test_assembly_and_drawing_documents_switch_pages():
    import FreeCADGui as Gui

    from wenquest import ribbon

    doc = new_doc()
    r = ribbon.ribbon()
    Gui.runCommand("Assembly_CreateAssembly")
    pump(0.5)
    r.poll()
    assert r.kind == "assembly"
    assert r.current_key() == "assembly"
    assert "Assembly_CreateJointRevolute" in r.page("assembly").commands()
    body, sk = rect_sketch(doc)
    page = doc.addObject("TechDraw::DrawPage", "Page")
    tmpl = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
    import os

    import FreeCAD

    tmpl.Template = os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Templates", "ISO", "A4_Landscape_blank.svg")
    page.Template = tmpl
    doc.recompute()
    page.ViewObject.show()
    pump(1.0)
    r.poll()
    assert r.kind == "drawing"
    assert [r.tabs.tabData(i) for i in range(r.tabs.count())] == ["layout", "annotate", "sketch", "evaluate", "pdm"]


def test_editing_a_sketch_turns_to_the_sketch_page_and_back():
    import FreeCADGui as Gui

    from wenquest import ribbon

    doc = new_doc()
    body, sk = rect_sketch(doc)
    r = ribbon.ribbon()
    r.poll()
    r.select("features")
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(0.5)
    r.poll()
    assert r.current_key() == "sketch"
    assert r.page().actions_by_cmd["Sketcher_CreateLine"].isEnabled()
    Gui.ActiveDocument.resetEdit()
    pump(0.5)
    r.poll()
    assert r.current_key() == "features"


def test_pad_and_fillet_from_the_command_manager_give_the_hand_calculated_volume():
    import FreeCADGui as Gui

    from wenquest import ribbon

    doc = new_doc()
    body, sk = rect_sketch(doc, 20, 10)
    r = ribbon.ribbon()
    r.poll()
    r.select("features")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    pump(0.5)
    act = r.page("features").actions_by_cmd["PartDesign_Pad"]
    assert act.isEnabled()
    act.trigger()
    pump(0.5)
    pad = doc.getObject("Pad")
    pad.Length = 5
    doc.recompute()
    finish_task()
    assert abs(body.Shape.Volume - 1000.0) < 1e-6  # 20 × 10 × 5
    # 圆角：选一条长 20 的边，R1（默认），体积 = 1000 − (1 − π/4)·r²·L
    import math

    edge = next(i for i, e in enumerate(pad.Shape.Edges, 1) if abs(e.Length - 20) < 1e-9)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(pad, "Edge%d" % edge)
    pump(0.3)
    r.page("features").actions_by_cmd["PartDesign_Fillet"].trigger()
    pump(0.5)
    fil = doc.getObject("Fillet")
    fil.Radius = 2
    doc.recompute()
    finish_task()
    assert abs(body.Shape.Volume - (1000 - (1 - math.pi / 4) * 4 * 20)) < 1e-3


def test_view_orientation_menu_offers_the_solidworks_views():
    import FreeCADGui as Gui
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    new_doc()
    Gui.runCommand("WQ_ViewOrientation")
    pump(0.3)
    menu = Gui.getMainWindow().findChild(QtWidgets.QMenu, "WQ_ViewOrientationMenu")
    assert menu is not None
    assert len(menu.actions()) == 8
    menu.hide()


def test_wenquest_menu_title_is_not_garbled():
    from wenquest import i18n, workbench

    pump(0.3)
    a = workbench._menu_title()
    assert a is not None
    assert a.text() == ("问渠" if i18n.lang() == "zh" else "WenQuest")


def test_editing_features_and_sketches_stays_in_wenquest():
    """FreeCAD 编辑零件设计特征、草图时会自己切工作台；在问渠里编辑，命令区要一直在。"""
    import FreeCADGui as Gui

    from wenquest import WORKBENCH, ribbon

    doc = new_doc()
    body, sk = rect_sketch(doc, 20, 10)
    Gui.Selection.addSelection(sk)
    ribbon.ribbon().page("features").actions_by_cmd["PartDesign_Pad"].trigger()
    pump(0.6)
    assert Gui.Control.activeDialog()
    assert Gui.activeWorkbench().name() == WORKBENCH
    assert ribbon.dock().isVisible()
    finish_task()
    pump(0.3)
    assert Gui.activeWorkbench().name() == WORKBENCH
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(0.6)
    assert Gui.activeWorkbench().name() == WORKBENCH
    ribbon.ribbon().poll()
    assert ribbon.ribbon().current_key() == "sketch"
    Gui.ActiveDocument.resetEdit()
    pump(0.6)
    assert Gui.activeWorkbench().name() == WORKBENCH


def test_switching_workbench_by_hand_hides_the_command_manager_and_back_shows_it():
    import FreeCADGui as Gui

    from wenquest import WORKBENCH, ribbon

    Gui.activateWorkbench("PartWorkbench")
    pump(0.3)
    assert not ribbon.dock().isVisible()
    Gui.activateWorkbench(WORKBENCH)
    pump(0.3)
    assert ribbon.dock().isVisible()


def test_new_install_turns_off_freecad_auto_switching():
    import FreeCAD

    assert not FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/PartDesign").GetBool("SwitchToWB", True)
    assert not FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/TechDraw/General").GetBool("SwitchToWB", True)


def workbench_selector_texts():
    """工作台下拉框里本工作台那一项的字（下拉框和“视图 → 工作台”菜单都有）。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    out = []
    for cb in Gui.getMainWindow().findChildren(QtWidgets.QComboBox):
        if "Workbench" in cb.metaObject().className():
            out += [cb.itemText(i) for i in range(cb.count()) if cb.itemText(i) in ("问渠", "WenQuest")]
    return out


def test_switching_language_relabels_the_command_manager():
    """特色 T8：中英一键切换，命令区跟着换（不用重启）。"""
    import FreeCADGui as Gui

    from wenquest import i18n, ribbon

    new_doc()
    r = ribbon.ribbon()
    start = Gui.getLocale()
    try:
        Gui.setLocale("English")
        pump(0.5)
        assert i18n.lang() == "en"
        assert r.tabs.tabText(0) == "Features"
        assert r.page("features").actions_by_cmd["PartDesign_Pad"].text() == "Extruded Boss/Base"
        assert "WenQuest" in workbench_selector_texts()
        Gui.setLocale("Chinese (Simplified)")
        pump(0.5)
        assert i18n.lang() == "zh"
        assert r.tabs.tabText(0) == "特征"
        assert r.page("features").actions_by_cmd["PartDesign_Pad"].text() == "拉伸凸台/基体"
        # 工具栏上的工作台下拉框也要跟着换（0.8.0-beta 服务器截图里中文界面还显示 WenQuest）
        texts = workbench_selector_texts()
        assert "问渠" in texts and "WenQuest" not in texts
    finally:
        Gui.setLocale(start or "English")
        pump(0.5)


def _visible_toolbars():
    import FreeCADGui as Gui
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    mw = Gui.getMainWindow()
    return {t.objectName() for t in mw.findChildren(QtWidgets.QToolBar) if t.isVisible() and t.parent() is mw}


def test_leaving_a_sketch_leaves_no_sketcher_toolbar_behind():
    """12-03 Eddie 本机：退出草图后多出一排草图工具栏，命令区被挤下去一行。"""
    import FreeCADGui as Gui

    from wenquest import ribbon

    doc = new_doc()
    body, sk = rect_sketch(doc)
    r = ribbon.ribbon()
    pump(0.3)
    r.poll()
    before = _visible_toolbars()
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(0.6)
    r.poll()
    Gui.ActiveDocument.resetEdit()
    pump(0.6)
    r.poll()
    pump(0.3)
    after = _visible_toolbars()
    assert after - before == set()
    assert before <= after  # 文件、视图这些标准工具栏不能跟着藏了


def test_panel_title_names_the_command_before_anything_is_in_edit():
    """“草图”先弹选基准面的面板，这时没有正在编辑的对象：标题用刚点的命令（不是“参数”）。"""
    import FreeCADGui as Gui

    from wenquest import ribbon, terms

    new_doc()
    r = ribbon.ribbon()
    r.select("sketch")
    r.page("sketch").actions_by_cmd["PartDesign_NewSketch"].trigger()
    pump(0.6)
    r.poll()
    pump(0.2)
    try:
        assert Gui.Control.activeDialog()
        title = Gui.getMainWindow().findChild(QtWidgets_(), "WQ_TaskTitle")
        assert title is not None and title.text() == terms.label("PartDesign_NewSketch")
    finally:
        Gui.Control.closeDialog()
        pump(0.3)


def QtWidgets_():
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    return QtWidgets.QLabel


def test_sheet_metal_page_when_plugins_are_bundled():
    """细则-对标SW-5 第 2 步：带了钣金插件和问渠钣金扩展时，零件文档有“钣金”页，命令名照 SolidWorks。"""
    import FreeCADGui as Gui

    from wenquest import layout, ribbon, terms

    if Gui.Command.get("SheetMetal_AddBase") is None:
        pytest.skip("没带钣金插件（WQ_ADDONS）")
    new_doc()
    r = ribbon.ribbon()
    r.poll()
    cmds = r.page("sheetmetal").commands()
    assert cmds == layout.commands(layout.SHEETMETAL)  # 一个不少：插件命令开机就注册了，转折是问渠扩展的
    assert terms.label("SheetMetal_AddWall", "zh") == "边线法兰"
    assert terms.label("WQ_SheetMetalJog", "zh") == "转折"
    assert terms.label("SheetMetal_FromSolid", "zh") == "转换到钣金"
    # 没切到钣金工作台
    from wenquest import WORKBENCH

    assert Gui.activeWorkbench().name() == WORKBENCH


def test_wenquest_buttons_borrow_icons():
    """问渠自己的命令没图标的，借 ICON_FROM 里那个命令的图标（12-05 Eddie 电脑上“筋”“转折”等按钮只有字）。"""
    import FreeCADGui as Gui

    from wenquest import layout, ribbon

    doc = new_doc()
    r = ribbon.ribbon()
    r.poll()
    missing = []
    for kind in ("part",):
        for key, _z, _e, items in layout.PAGES[kind]:
            page = r.page(key) if key in r.pages else None
            if page is None:
                continue
            for cmd, act in getattr(page, "actions_by_cmd", {}).items():
                if cmd in ribbon.ICON_FROM and act.icon().isNull():
                    missing.append(cmd)
    assert missing == []
    assert doc is not None and Gui is not None
