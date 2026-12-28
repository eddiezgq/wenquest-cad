"""过期包装不留在 PySide 的登记表里（偶发崩溃的根子，细则-对标SW-33 末节）。查法见 wrapwatch.py。"""
import gc
import sys

import pytest

pytestmark = [pytest.mark.gui, pytest.mark.skipif(not sys.platform.startswith("linux"), reason="看 /proc/self/maps，只在 Linux 上查")]


def test_task_panel_form_leaves_nothing_behind():
    """划网格面板关掉后，从 .ui 读进来的面板和里面的控件不能还登记着，哪怕还有人拿着。"""
    import FreeCADGui as Gui
    import ObjectsFem
    import Part
    import walkui as U
    from fcutil import new_doc, pump
    from femtaskpanels import task_mesh_gmsh as T
    from PySide import QtCore
    from shiboken6 import Shiboken

    U.LOG.part("过期包装")
    doc = new_doc("Stale")
    o = doc.addObject("Part::Feature", "Box")
    o.Shape = Part.makeBox(20, 10, 5)
    m = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    m.Shape = o
    doc.recompute()
    forms, kids, gone, init = [], [], [], T._TaskPanel.__init__

    def keep(self, obj):
        init(self, obj)
        forms.append(self.form)
        kids.extend(w for w in vars(self.form).values() if isinstance(w, QtCore.QObject))
        self.form.destroyed.connect(lambda: gone.append(1))

    T._TaskPanel.__init__ = keep
    try:
        Gui.ActiveDocument.setEdit(m.Name)
        pump(1.0)
        U.ok()
        U.until(lambda: not Gui.Control.activeDialog(), 60, "划网格并关面板")
        U.until(lambda: gone, 10, "面板删掉")
        assert len(kids) > 10, len(kids)
        left = {id(w) for w in Shiboken.getAllValidWrappers()}
        bad = [type(w).__name__ for w in forms + kids if id(w) in left]
        assert not bad, bad
    finally:
        T._TaskPanel.__init__ = init


def test_rollback_bar_does_not_pile_up_iterators():
    """回退棒每 0.4 秒看一遍设计树，不能每次留下一个迭代器（原来一小时留几千个，设计树每删一行都要挨个碰一遍）。"""
    import wrapwatch
    from fcutil import new_doc, pump, rect_sketch
    from wenquest import tree4b

    doc = new_doc("Bar")
    rect_sketch(doc)
    pump(0.5)
    bar = tree4b._INSTALLED[0]
    gc.collect()
    n = wrapwatch.counts()["QTreeWidgetItemIterator"]
    for _ in range(20):
        bar.geometry()
    gc.collect()
    assert wrapwatch.counts()["QTreeWidgetItemIterator"] <= n
