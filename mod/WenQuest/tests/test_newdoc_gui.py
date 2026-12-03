"""第 6 步：“新建”对话框（零件 / 装配体 / 工程图）、国标图纸（细则-对标SW-1 第四节 6）。"""

import os

import pytest

from fcutil import close_all, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _dialog(kind, template=None):
    from wenquest import newdoc

    dlg = newdoc.NewDialog()
    dlg.buttons[kind].click()
    if template:
        i = dlg.template.findData(template)
        assert i >= 0
        dlg.template.setCurrentIndex(i)
    return dlg, dlg.create()


def test_ctrl_n_opens_the_new_dialog():
    import FreeCADGui as Gui

    assert Gui.Command.get("WQ_New").getShortcut() == "Ctrl+N"
    assert Gui.Command.get("Std_New").getShortcut() != "Ctrl+N"


def test_new_part_has_an_active_body():
    import FreeCADGui as Gui

    dlg, doc = _dialog("part")
    pump(0.3)
    bodies = [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]
    assert len(bodies) == 1
    assert Gui.ActiveDocument.ActiveView.getActiveObject("pdbody") == bodies[0]


def test_new_assembly_has_an_assembly_and_the_assembly_pages():
    from wenquest import ribbon

    dlg, doc = _dialog("assembly")
    pump(0.5)
    assert any(o.TypeId == "Assembly::AssemblyObject" for o in doc.Objects)
    ribbon.ribbon().poll()
    assert ribbon.ribbon().kind == "assembly"


@pytest.mark.parametrize("fname,w,h", [("GB_A3_Landscape_NoBinding.svg", 420, 297),
                                       ("GB_A4_Portrait_Binding.svg", 210, 297),
                                       ("GB_A0_Landscape_Binding.svg", 1189, 841)])
def test_new_drawing_uses_the_gb_sheet(fname, w, h):
    from wenquest import ribbon

    dlg, (doc, page) = _dialog("drawing", fname)
    pump(0.8)
    t = page.Template
    assert os.path.basename(t.Template) == fname
    assert abs(float(t.Width) - w) < 1e-6 and abs(float(t.Height) - h) < 1e-6
    keys = set(t.EditableTexts)
    assert {"title", "drawing_number", "material", "scale", "designer"} <= keys
    ribbon.ribbon().poll()
    assert ribbon.ribbon().kind == "drawing"


def test_default_new_sheet_command_uses_gb_a3():
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import gbsheets

    doc = FreeCAD.newDocument("D")
    pump(0.2)
    Gui.runCommand("TechDraw_PageDefault")
    pump(0.8)
    pages = [o for o in doc.Objects if o.TypeId == "TechDraw::DrawPage"]
    assert pages
    assert os.path.basename(pages[0].Template.Template) == gbsheets.DEFAULT


def test_dialog_buttons_follow_the_interface_language():
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    from wenquest import i18n, newdoc, popups

    for dlg in (newdoc.NewDialog(), popups.SBarDialog("part")):
        box = dlg.findChild(QtWidgets.QDialogButtonBox)
        ok = box.button(QtWidgets.QDialogButtonBox.Ok).text()
        assert ok == ("确定" if i18n.lang() == "zh" else "OK")
        dlg.close()


def test_gb_title_block_date_and_sheet_numbers():
    """12-03 Eddie 本机截图：日期写成“3 Dec 2026”、“共 张 第 张”填成“0 / 1”。国标写 2026-12-03、共 1 张 第 1 张。"""
    import datetime

    from wenquest import newdoc

    doc, page = newdoc.new_drawing()
    pump(0.5)
    et = page.Template.EditableTexts
    assert et["designer_date"] == datetime.date.today().isoformat()
    assert et["sheet_number"] == "1" and et["sheet_count"] == "1"
