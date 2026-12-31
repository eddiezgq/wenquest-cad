"""后台读表时临时开的文件关掉以后，用户的当前文件、选中的东西都要还在（12-31，甲类）。

修之前：启动 1.5 秒后写沉孔表（holes.install）会开一个看不见的文件再关掉，FreeCAD 的“当前文件”变成空，命令区按钮全灰；
界面测试里 test_smoke_gui、test_round30_gui 各偶发一次没过，也是它。以后谁再直接开临时文件，下面第二条会先发现。"""
import os
import re

import pytest
from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


@pytest.mark.parametrize("read", ["thread", "clearance"])
def test_active_document_and_selection_survive_a_table_read(read, monkeypatch):
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import smartfast, thread

    doc = new_doc("Mine")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    Gui.Selection.addSelection(doc.Name, box.Name)
    pump(0.3)
    monkeypatch.setattr(thread, "_SIZES", {})
    monkeypatch.setattr(smartfast, "_ISO273", None)
    got = thread.sizes(False) if read == "thread" else smartfast.iso273()
    assert got
    pump(0.5)
    assert FreeCAD.ActiveDocument is not None and FreeCAD.ActiveDocument.Name == doc.Name
    assert Gui.ActiveDocument.Document.Name == doc.Name
    assert [o.Name for o in Gui.Selection.getSelection()] == ["Box"]
    assert list(FreeCAD.listDocuments()) == [doc.Name]


def test_no_other_code_opens_a_hidden_document():
    """临时文件一律走 fcapi.scratch_doc"""
    import wenquest

    d, bad = os.path.dirname(wenquest.__file__), []
    for root, _dirs, files in os.walk(d):
        for f in files:
            if f.endswith(".py") and f != "fcapi.py":
                with open(os.path.join(root, f), encoding="utf-8") as fh:
                    bad += [f + ": " + x.strip() for x in fh if re.search(r"newDocument\(.*(hidden|temp)\s*=", x)]
    assert bad == []
