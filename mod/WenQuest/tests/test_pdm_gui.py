"""第十轮（细则-对标SW-10）：PDM 10.8 的界面。真点命令区“PDM”页的按钮走一遍检出 → 改 → 检入 → 提交 → 批准；
没检出不能保存；标题栏跟着数据卡和修订版；装配引用和检入提示；历史里取旧版本、回退。"""

import datetime
import os

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    from wenquest import pdm, pdmgui

    close_all()
    monkeypatch.setenv(pdm.USER_ENV, "甲")
    seen = {"warn": [], "info": [], "confirm": [], "text": []}
    old = dict(pdmgui.ASK)
    pdmgui.ASK.update(
        warn=lambda t: seen["warn"].append(t),
        info=lambda t: seen["info"].append(t),
        confirm=lambda t: seen["confirm"].append(t) or True,
        text=lambda title, label, text="": seen["text"].append(title) or "说明",
    )
    pdmgui._STATE["seen"] = seen
    yield seen
    pdmgui.ASK.update(old)
    p = pdmgui._STATE.get("panel")
    if p is not None:
        p.dock.hide()
    pdmgui._STATE["vault"] = None
    try:  # 命令区回到第一页（命令区换文档时保留同名页，别影响后面的测试）
        from wenquest import ribbon

        r = ribbon.ribbon()
        if r.page("features") is not None:
            r.select("features")
    except Exception:
        pass
    close_all()


def _vault(tmp_path):
    from wenquest import pdm, pdmgui

    v = pdm.Vault.create(str(tmp_path / "库"))
    pdmgui.set_vault(v)
    return v


def _box_doc(v, rel, name="Box", size=(30, 20, 10)):
    import Part

    doc = new_doc(name)
    o = doc.addObject("Part::Feature", "Box")
    o.Shape = Part.makeBox(*size)
    doc.recompute()
    p = v.abspath(rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    doc.saveAs(p)
    return doc


def _QtTest():
    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    return QtTest


def _click(cmd):
    from PySide import QtCore, QtGui

    from wenquest import ribbon

    r = ribbon.ribbon()
    r.poll()
    pump(0.3)
    r.select("pdm")
    pump(0.2)
    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    btns = [b for b in r.page("pdm").findChildren(W.QToolButton) if b.defaultAction() is not None
            and b.defaultAction().objectName() == "wq:" + cmd]
    assert btns and btns[0].isVisible(), cmd
    assert btns[0].defaultAction().isEnabled(), cmd
    _QtTest().QTest.mouseClick(btns[0], QtCore.Qt.LeftButton)
    pump(0.3)


def test_pdm_page_full_flow_with_real_mouse(tmp_path, monkeypatch, _clean):
    import FreeCAD
    import Part

    from wenquest import layout, pdm, pdmgui, ribbon

    v = _vault(tmp_path)
    doc = _box_doc(v, "零件/Box.FCStd")
    r = ribbon.ribbon()
    r.poll()
    assert "pdm" in r.pages
    for c in layout.commands(layout.PDM):
        assert ribbon.available(c), c
    _click("WQ_PdmAdd")
    rec = v.record("零件/Box.FCStd")
    assert len(rec["versions"]) == 1 and rec["state"] == "wip"
    _click("WQ_PdmCheckOut")
    assert v.is_mine("零件/Box.FCStd")
    doc.getObject("Box").Shape = Part.makeBox(40, 20, 10)
    doc.recompute()
    _click("WQ_PdmCheckIn")
    rec = v.record("零件/Box.FCStd")
    assert len(rec["versions"]) == 2 and v.lock_owner(rec) is None
    assert FreeCAD.openDocument(v.abspath(rec["path"])) is doc  # 还是同一个文档
    assert doc.Meta.get("PDM:designer") == "甲"  # 数据卡写进了文件的元数据
    _click("WQ_PdmSubmit")
    assert v.record("零件/Box.FCStd")["state"] == "review"
    _click("WQ_PdmApprove")  # 甲不能批自己的
    assert v.record("零件/Box.FCStd")["state"] == "review"
    assert any("自己" in w or "own" in w for w in _clean["warn"])
    monkeypatch.setenv(pdm.USER_ENV, "乙")
    _click("WQ_PdmApprove")
    rec = v.record("零件/Box.FCStd")
    assert rec["state"] == "released" and rec["revision"] == "A" and rec["card"]["approver"] == "乙"
    # 库面板
    _click("WQ_PdmPanel")
    p = pdmgui._STATE["panel"]
    assert p.dock.isVisible() and p.table.rowCount() == 1
    # 浮着，但不盖命令区和设计树（12-11 查出浮在屏幕左上角，点“检出”点到了面板上）；挂在主窗口上，能停到右边
    import FreeCADGui as Gui
    from PySide import QtCore, QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    mw = Gui.getMainWindow()
    assert mw.dockWidgetArea(p.dock) == QtCore.Qt.RightDockWidgetArea
    pr = QtCore.QRect(p.dock.mapToGlobal(QtCore.QPoint(0, 0)), p.dock.size())
    for name in ("WQ_CommandManager", "Model"):
        dk = mw.findChild(W.QDockWidget, name)
        if dk is not None and dk.isVisible():
            assert not pr.intersects(QtCore.QRect(dk.mapToGlobal(QtCore.QPoint(0, 0)), dk.size())), name
    texts = [p.table.item(0, j).text() for j in range(p.table.columnCount())]
    assert "A" in texts and "2" in texts and v.state_name("released") in texts
    # 右键菜单：乙（审核者，也是设计者）对已批准的能“变更”，没有“检出”
    vp = p.table.viewport()
    rect = p.table.visualItemRect(p.table.item(0, 0))
    m = p.menu(rect.center())
    labels = [a.text() for a in m.actions() if a.text()]
    m.close()
    assert any(lbl.startswith(("变更", "Change")) for lbl in labels)
    assert not any(lbl in ("检出", "Check out") for lbl in labels)
    # 搜索
    p.search.setText("revision=A")
    pump(0.1)
    assert p.table.rowCount() == 1
    p.search.setText("state=wip")
    pump(0.1)
    assert p.table.rowCount() == 0
    assert vp is not None


def test_save_without_checkout_is_undone(tmp_path, _clean):
    import Part

    from wenquest import pdm

    v = _vault(tmp_path)
    doc = _box_doc(v, "Box.FCStd")
    v.add("Box.FCStd")
    before = pdm.sha256_file(v.abspath("Box.FCStd"))
    doc.getObject("Box").Shape = Part.makeBox(5, 5, 5)
    doc.recompute()
    try:
        doc.save()
    except Exception:
        pass  # 只读属性让保存本身失败也行（Windows）
    pump(0.2)
    assert pdm.sha256_file(v.abspath("Box.FCStd")) == before
    assert v.verify() == []
    assert any("没检出" in w or "Not checked out" in w for w in _clean["warn"])


def test_title_block_follows_card_and_revision(tmp_path, monkeypatch):
    from wenquest import drawing, gbsheets, newdoc, pdm, pdmgui

    v = _vault(tmp_path)
    doc = _box_doc(v, "图/Bracket.FCStd", name="Bracket")
    _d, page = newdoc.new_drawing(gbsheets.DEFAULT, doc=doc)       # 更改签名、更改日期两格只有国标标题栏有
    pump(0.3)
    drawing.standard_3_view(page)
    pump(0.3)
    doc.save()
    pdmgui.add()
    pdmgui.checkout()
    pdmgui.set_card(drawing_number="WQ-100-01", checker="丙", checker_date="2026-12-06")
    pdmgui.checkin(comment="数据卡")
    pdmgui.transition("submit", comment="")
    monkeypatch.setenv(pdm.USER_ENV, "乙")
    pdmgui.transition("approve", comment="同意")
    et = page.Template.EditableTexts
    today = datetime.date.today().isoformat()
    assert et["drawing_number"] == "WQ-100-01"
    assert et["rev_mark"] == "A" and et["rev_sign"] == "乙" and et["rev_date"] == today
    assert et["approver"] == "乙" and et["approver_date"] == today
    assert et["checker"] == "丙"
    assert doc.Meta.get("PDM:revision") == "A"
    # 再走一轮变更：修订版 B
    monkeypatch.setenv(pdm.USER_ENV, "甲")
    pdmgui.transition("change", comment="加孔")
    pdmgui.checkout()
    page.Scale = page.Scale  # 随便动一下
    doc.recompute()
    pdmgui.checkin(comment="改")
    pdmgui.transition("submit", comment="")
    monkeypatch.setenv(pdm.USER_ENV, "乙")
    pdmgui.transition("approve", comment="")
    assert page.Template.EditableTexts["rev_mark"] == "B"


def test_assembly_references_and_checkin_warning(tmp_path, monkeypatch, _clean):
    import FreeCAD

    from wenquest import pdm, pdmgui

    v = _vault(tmp_path)
    part = _box_doc(v, "零件/P1.FCStd", name="P1")
    asm = FreeCAD.newDocument("Asm")
    asm.saveAs(v.abspath("装配/Asm.FCStd"))
    lk = asm.addObject("App::Link", "P1")
    lk.LinkedObject = part.getObject("Box")
    asm.recompute()
    asm.save()
    pdmgui.add([v.abspath("零件/P1.FCStd"), v.abspath("装配/Asm.FCStd")])
    assert v.contains("装配/Asm.FCStd") == ["零件/P1.FCStd"]
    assert v.where_used("零件/P1.FCStd") == ["装配/Asm.FCStd"]
    monkeypatch.setenv(pdm.USER_ENV, "乙")
    v.checkout("零件/P1.FCStd")
    monkeypatch.setenv(pdm.USER_ENV, "甲")
    pdmgui.checkout(v.abspath("装配/Asm.FCStd"))
    pdmgui.checkin(v.abspath("装配/Asm.FCStd"), comment="")
    assert any("被 乙 检出" in c or "checked out by 乙" in c for c in _clean["confirm"])
    FreeCAD.setActiveDocument(part.Name)
    assert pdmgui.show_refs(v.abspath("零件/P1.FCStd"), "where") == ["装配/Asm.FCStd"]


def test_history_dialog_get_and_rollback(tmp_path, _clean):
    import Part
    from PySide import QtCore

    from wenquest import pdm, pdmgui

    v = _vault(tmp_path)
    doc = _box_doc(v, "Box.FCStd")
    pdmgui.add()
    for L in (40, 50):
        pdmgui.checkout()
        doc.getObject("Box").Shape = Part.makeBox(L, 20, 10)
        doc.recompute()
        pdmgui.checkin(comment="L={}".format(L))
    assert len(v.record("Box.FCStd")["versions"]) == 3
    h = pdmgui.history_dialog()
    assert h.vt.rowCount() == 3 and h.vt.item(0, 0).text() == "3"
    h.vt.selectRow(2)  # 第 1 版
    _QtTest().QTest.mouseClick(h.b_get, QtCore.Qt.LeftButton)
    pump(0.3)
    import FreeCAD

    old = [d for d in FreeCAD.listDocuments().values() if d.FileName.endswith("Box_v1.FCStd")]
    assert old and abs(old[0].getObject("Box").Shape.Volume - 30 * 20 * 10) < 1e-6
    h.dlg.close()
    FreeCAD.setActiveDocument(doc.Name)
    pdmgui.checkout(v.abspath("Box.FCStd"))
    h = pdmgui.history_dialog(v.abspath("Box.FCStd"))
    h.vt.selectRow(2)
    _QtTest().QTest.mouseClick(h.b_roll, QtCore.Qt.LeftButton)
    pump(0.3)
    rec = v.record("Box.FCStd")
    assert len(rec["versions"]) == 4 and rec["versions"][3]["sha"] == rec["versions"][0]["sha"]
    h.dlg.close()
    assert pdm.sha256_file(v.abspath("Box.FCStd")) == rec["versions"][0]["sha"]
