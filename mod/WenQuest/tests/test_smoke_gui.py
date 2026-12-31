"""每晚“真用一遍”（总控指令 2026-12-26）：做用户最常做的事——打开一个存好的零件文件、改一个尺寸、保存、出工程图、导出 PDF、
关掉再打开。不调 AI。由 .github/workflows/smoke.yml 在装好的问渠 CAD（Windows）里跑，红了就是这条路又断了。

能抓住的：装完打不开、旧文件打不开、改尺寸后模型错或报错、自动出图缺尺寸或字压字、尺寸没跟着模型变、存盘丢东西、
操作中间蹦出报错框、英文界面冒中文。"""

import os
import re
import shutil

import pytest

import walkui as U
from fcutil import close_all, pump
from wenquest.fcapi import view_message

pytestmark = pytest.mark.gui
CJK = re.compile("[\u4e00-\u9fff]")
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "smoke_plate.FCStd")
AREA = 80 * 50 - 3.141592653589793 * (10 ** 2 + 4 * 4.5 ** 2)       # 80 × 50 的板，Φ20 一个、Φ9 四个，全通


def _by(doc, typ):
    return [o for o in doc.Objects if o.TypeId == typ]


def _report():
    """报告窗口里的字：命令里出错不弹框，只写在这里"""
    return "\n".join(w.toPlainText() for w in U.W().QApplication.allWidgets() if w.objectName() == "Report view" and hasattr(w, "toPlainText"))


def _volume(doc, t):
    b = _by(doc, "PartDesign::Body")[0]
    assert b.Shape.isValid() and abs(b.Shape.Volume - AREA * t) < 0.01, (b.Shape.Volume, AREA * t)
    assert not [o.Label for o in doc.Objects if "Invalid" in o.State or "Error" in o.State]
    return b


def _dims(page):
    return sorted(round(float(d.getRawValue()), 3) for d in page.Views if d.TypeId == "TechDraw::DrawViewDimension")


class _SelLog:
    """记下选择什么时候变过、当时正在跑哪段 Python：12-31 服务器上偶尔选好零件、点出图前选择又被清掉，按钮变灰点不动"""

    def __init__(self):
        self.rows = []

    def _add(self, what):
        import time
        import traceback

        self.rows.append("%.2f %s | %s" % (time.time() % 1000, what, " < ".join("%s:%d" % (os.path.basename(f.filename), f.lineno) for f in traceback.extract_stack()[-7:-2][::-1])))

    def clearSelection(self, doc):
        self._add("clear " + str(doc))

    def addSelection(self, doc, obj, sub, pnt):
        self._add("add %s.%s" % (obj, sub))

    def removeSelection(self, doc, obj, sub):
        self._add("remove %s.%s" % (obj, sub))

    def setSelection(self, doc):
        self._add("set " + str(doc))


def test_open_change_a_size_and_make_the_drawing(tmp_path):
    import FreeCAD
    import FreeCADGui as Gui
    import TechDrawGui

    from wenquest import arrange, i18n

    close_all()
    U.MESSAGES.clear()
    FreeCAD.Console.PrintError("smoke probe\n")
    pump(0.3)
    assert "smoke probe" in _report(), "读不到报告窗口，命令报错会漏掉"
    seen = len(_report())
    f = str(tmp_path / "plate.FCStd")
    shutil.copyfile(SRC, f)
    try:
        U.LOG.part("真用一遍")
        doc = FreeCAD.openDocument(f)
        pump(1.5)
        body = _volume(doc, 12)
        view_message("ViewFit")
        U.shot("smoke_1_open")

        U.dbl(_by(doc, "PartDesign::Pad")[0])                       # 双击拉伸，板厚 12 → 18
        U.fill("lengthEdit", 18)
        U.ok()
        pump(0.8)
        assert Gui.ActiveDocument.getInEdit() is None and not Gui.Control.activeDialog(), "确定以后面板没关"
        _volume(doc, 18)
        U.shot("smoke_2_changed")

        sel = _SelLog()
        Gui.Selection.addObserver(sel)
        U.pick(body)
        U.button("features", "WQ_AutoDrawing")
        try:
            U.until(lambda: _by(doc, "TechDraw::DrawPage"), 60, "工程图")
        except AssertionError as ex:
            U.shot("smoke_nodrawing")
            raise AssertionError("%s；选择变化 %s；选中 %s；报告窗口：%s" % (ex, sel.rows, [(o.Name, len(o.Shape.Solids)) for o in Gui.Selection.getSelection()], _report()[seen:][-2500:])) from ex
        finally:
            Gui.Selection.removeObserver(sel)
        page = _by(doc, "TechDraw::DrawPage")[0]
        assert "Traceback" not in _report()[seen:], _report()[seen:][-1500:]
        pump(1.0)
        U.shot("smoke_3_tolerances")
        U.ok(U.dialog("WQ_AutoToleranceDialog"))                    # 出完图接着弹公差表：点“全部标上”
        pump(2.0)
        assert any("WQGeomTol" in o.PropertiesList for o in page.Views), "公差没标上"
        U.shot("smoke_3_drawing")
        pdf = str(tmp_path / "plate.pdf")
        TechDrawGui.exportPageAsPdf(page, pdf)
        assert os.path.getsize(pdf) > 5000
        if os.environ.get("WQ_UI_SHOTS"):
            shutil.copyfile(pdf, os.path.join(os.environ["WQ_UI_SHOTS"], "smoke_plate.pdf"))
        got = _dims(page)
        for want in (18, 50, 80, 20, 9):
            assert any(abs(v - want) < 1e-3 for v in got), (want, got)
        assert arrange.overlaps(page) == [], arrange.overlaps(page)
        assert arrange.struck(page) == [], arrange.struck(page)
        if i18n.lang() == "en":
            assert not [v for v in page.Template.EditableTexts.values() if CJK.search(v)], page.Template.EditableTexts

        n = len(doc.Objects)
        doc.save()
        FreeCAD.closeDocument(doc.Name)
        doc = FreeCAD.openDocument(f)
        pump(1.5)
        _volume(doc, 18)
        assert len(doc.Objects) == n and _dims(_by(doc, "TechDraw::DrawPage")[0]) == got
        said = _report()[seen:]
        print("REPORT", said[-1500:], flush=True)
        assert not re.search("Traceback|Exception|Error", said), said[-1500:]
        assert not U.MESSAGES, U.MESSAGES                           # 中间一个报错框都不许有
    finally:
        close_all()
        print(U.LOG.table(), flush=True)
