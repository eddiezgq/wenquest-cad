"""第 3 步：SolidWorks 叫法、命令搜索（细则-对标SW-1 第四节 3）。"""

import pytest

from fcutil import close_all, finish_task, new_doc, pump, rect_sketch

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def test_every_command_in_the_terms_table_exists():
    import FreeCADGui as Gui

    from wenquest import layout, terms

    pump(0.5)
    # 可选模块的命令（钣金插件、问渠钣金扩展）只在带了插件时有；带了插件时一样逐个查（WQ_ADDONS 跑一遍）
    sm = Gui.Command.get("SheetMetal_AddBase") is not None
    assert [c for c in terms.table() if Gui.Command.get(c) is None
            and (sm or not c.startswith(layout.OPTIONAL_PREFIX[1:]))] == []


def test_command_manager_buttons_use_solidworks_names():
    from wenquest import i18n, ribbon, terms

    new_doc()
    r = ribbon.ribbon()
    r.build()
    acts = r.page("features").actions_by_cmd
    assert acts["PartDesign_Pad"].text() == terms.label("PartDesign_Pad")
    if i18n.lang() == "zh":
        assert acts["PartDesign_Pad"].text() == "拉伸凸台/基体"
        assert acts["PartDesign_Pocket"].text() == "拉伸切除"
        assert r.page("sketch").actions_by_cmd["Sketcher_Offset"].text() == "偏移实体"
    else:
        assert acts["PartDesign_Pad"].text() == "Extruded Boss/Base"


@pytest.mark.parametrize("query", ["拉伸凸台", "凸台", "Pad", "Extruded Boss", "PartDesign_Pad"])
def test_search_finds_pad_by_any_of_its_names(query):
    from wenquest import search

    assert search.find(query)[0] == "PartDesign_Pad"


def test_search_finds_old_and_new_solidworks_names():
    from wenquest import search

    assert search.find("等距实体")[0] == "Sketcher_Offset"
    assert search.find("圆周阵列")[0] in ("PartDesign_PolarPattern", "PartDesign_CircularPattern")      # 26.3 改名，旧命令也还在
    assert "workbench:BIMWorkbench" in search.find("BIM")


def test_picking_a_search_result_runs_the_command():
    import FreeCADGui as Gui

    from wenquest import ribbon

    doc = new_doc()
    body, sk = rect_sketch(doc, 20, 10)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    box = ribbon.ribbon().search
    box.setText("Extruded Boss")
    box.textEdited.emit("Extruded Boss")
    pump(0.2)
    assert box.popup.isVisible()
    box.returnPressed.emit()
    pump(0.6)
    pad = doc.getObject("Pad")
    assert pad is not None
    pad.Length = 5
    doc.recompute()
    finish_task()
    assert abs(body.Shape.Volume - 1000.0) < 1e-6


def test_ctrl_f_jumps_to_the_search_box():
    import FreeCADGui as Gui

    from wenquest import ribbon

    assert Gui.Command.get("WQ_CommandSearch").getShortcut() == "Ctrl+F"
    Gui.getMainWindow().activateWindow()
    Gui.runCommand("WQ_CommandSearch")
    pump(0.3)
    assert ribbon.ribbon().search.hasFocus() or ribbon.ribbon().search.isVisible()
