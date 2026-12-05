"""4b（细则-对标SW-4b）：设计树的回退棒和文件夹。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui

V_BOX = 8000.0
V_CYL = V_BOX + math.pi * 25 * 10          # 圆柱多出长方体上面 10 高
V_END = V_CYL + 2.0 / 3.0 * math.pi * 125  # 球多出上半球


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _part(doc):
    """长方体 20³ → 圆柱 R5 高 30（立在长方体上面中心）→ 球 R5（球心在圆柱顶面中心）。"""
    import FreeCAD

    body = doc.addObject("PartDesign::Body", "Body")
    box = body.newObject("PartDesign::AdditiveBox", "Box")
    box.Length = box.Width = box.Height = 20.0
    cyl = body.newObject("PartDesign::AdditiveCylinder", "Cylinder")
    cyl.Radius, cyl.Height = 5.0, 30.0
    cyl.Placement.Base = FreeCAD.Vector(10, 10, 0)
    sph = body.newObject("PartDesign::AdditiveSphere", "Sphere")
    sph.Radius = 5.0
    sph.Placement.Base = FreeCAD.Vector(10, 10, 30)
    doc.recompute()
    return body, box, cyl, sph


def _bar(body):
    """装好回退棒，把树里文档和实体展开，返回 (回退棒, 这个实体的几何)。"""
    import FreeCADGui as Gui

    from wenquest import tree4b

    bar = tree4b.bar_of()
    assert bar is not None, "没找到模型树"
    tree = bar.tree
    Gui.Selection.clearSelection()
    for _ in range(20):
        for it in tree4b._items(tree):
            if it.text(0) in (body.Document.Label, body.Label) or (it.childCount() and
                                                                   getattr(it.parent(), "text", lambda c: "")(0)
                                                                   == body.Label):
                if not it.isExpanded():
                    it.setExpanded(True)
        pump()
        g = [x for x in bar.geometry() if x[0].Name == body.Name]
        if g:
            return bar, g[0]
        pump()
    dbg = [(it.text(0), it.isExpanded(), bar.tree.visualItemRect(it).height()) for it in tree4b._items(bar.tree)]
    import FreeCAD

    raise AssertionError("树里找不到实体的横条：{} {} active={} tip={} feats={}".format(
        dbg[:3], bar.tree.isVisible(), FreeCAD.ActiveDocument and FreeCAD.ActiveDocument.Name,
        body.Tip and body.Tip.Name, [f.Name for f in tree4b.solid_features(body)]))


def _mouse(w, kind, x, y, buttons=True):
    from PySide import QtCore, QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    t = {"press": QtCore.QEvent.MouseButtonPress, "move": QtCore.QEvent.MouseMove,
         "release": QtCore.QEvent.MouseButtonRelease}[kind]
    p = QtCore.QPointF(x, y)
    btn = QtCore.Qt.LeftButton
    held = btn if (buttons and kind != "release") else QtCore.Qt.NoButton
    ev = QtGui.QMouseEvent(t, p, w.mapToGlobal(p.toPoint()), btn if kind != "move" else QtCore.Qt.NoButton, held,
                           QtCore.Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(w, ev)
    pump()


def _drag_bar(bar, body, to_y):
    g = [x for x in bar.geometry() if x[0].Name == body.Name][0]
    vp = bar.tree.viewport()
    x = g[2] + 40
    _mouse(vp, "press", x, g[1])
    assert bar.drag is not None, "按在横条上没抓住"
    for k in range(1, 6):
        _mouse(vp, "move", x, g[1] + (to_y - g[1]) * k / 5)
    _mouse(vp, "release", x, to_y)


def test_rollback_bar_drag_and_menu():
    """1.2 回退棒：横条在球下面；真鼠标拖到长方体下面 → 结尾是长方体，体积 8000，圆柱、球两行变灰；
    拖到圆柱下面 → 8785.398；右键“退回到结尾” → 9047.197；回退时新建的特征排在横条处。"""
    from wenquest import tree4b

    doc = new_doc("Roll")
    body, box, cyl, sph = _part(doc)
    assert abs(body.Shape.Volume - V_END) < 1e-6
    bar, g = _bar(body)
    rows = g[5]
    assert body.Tip.Name == "Sphere" and g[1] == rows["Sphere"]
    assert rows["Box"] < rows["Cylinder"] < rows["Sphere"]
    _drag_bar(bar, body, rows["Box"] + 2)
    assert body.Tip.Name == "Box" and abs(body.Shape.Volume - V_BOX) < 1e-6
    g = [x for x in bar.geometry() if x[0].Name == body.Name][0]
    assert len(g[4]) == 2  # 圆柱、球变灰
    _drag_bar(bar, body, g[5]["Cylinder"] - 1)
    assert body.Tip.Name == "Cylinder" and abs(body.Shape.Volume - V_CYL) < 1e-6
    # 真右键：视口收到右键事件，弹出回退棒菜单（不是 FreeCAD 的树菜单）
    from PySide import QtCore, QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    g = [x for x in bar.geometry() if x[0].Name == body.Name][0]
    vp = bar.tree.viewport()
    p = QtCore.QPoint(g[2] + 40, g[1])
    ev = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Mouse, p, vp.mapToGlobal(p))
    bar.last_menu = None
    QtWidgets.QApplication.sendEvent(vp, ev)
    pump()
    assert bar.last_menu is not None and bar.last_menu.isVisible()
    bar.last_menu.close()
    m = bar.menu(body, None, run=False)
    acts = [a.text() for a in m.actions()]
    assert len(acts) == 2
    m.actions()[1].trigger()
    pump()
    assert body.Tip.Name == "Sphere" and abs(body.Shape.Volume - V_END) < 1e-6
    m.actions()[0].trigger()
    pump()
    assert body.Tip.Name == "Cylinder"
    tree4b.set_tip(body, box)
    new = body.newObject("PartDesign::AdditiveBox", "Box001")
    doc.recompute()
    order = tree4b.solid_features(body)
    assert order.index(new) == order.index(box) + 1 and order.index(new) < order.index(cyl)


def test_folders(tmp_path, monkeypatch):
    """1.2 文件夹：圆柱、球收进“文件夹1”，树里是 长方体、文件夹1（圆柱、球），体积不变；不相邻的不收，提示；
    压缩文件夹 → 8000，解除 → 9047.197；回退棒拖进文件夹里也行；存盘重开还在；解散后特征回原处。"""
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import tree4b

    doc = new_doc("Fold")
    body, box, cyl, sph = _part(doc)
    warned = []
    monkeypatch.setattr(tree4b, "WARN", [warned.append])
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(box)
    Gui.Selection.addSelection(sph)
    Gui.runCommand("WQ_NewFolder")
    pump()
    assert warned and not tree4b.folders_of(body)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(cyl)
    Gui.Selection.addSelection(sph)
    Gui.runCommand("WQ_NewFolder")
    pump()
    fs = tree4b.folders_of(body)
    assert len(fs) == 1
    f = fs[0]
    assert f.Members == [cyl, sph] and abs(body.Shape.Volume - V_END) < 1e-6
    # 树：实体下面 长方体、文件夹（圆柱、球）
    bar, _g = _bar(body)
    top = [it for it in tree4b._items(bar.tree) if it.text(0) == body.Label][0]
    kids = [top.child(i).text(0) for i in range(top.childCount())]
    assert kids.index(box.Label) < kids.index(f.Label)
    assert cyl.Label not in kids and sph.Label not in kids
    fit = [top.child(i) for i in range(top.childCount()) if top.child(i).text(0) == f.Label][0]
    assert [fit.child(i).text(0) for i in range(fit.childCount())] == [cyl.Label, sph.Label]
    # 回退棒拖进文件夹（圆柱下面）
    bar, g = _bar(body)
    _drag_bar(bar, body, g[5]["Cylinder"] - 1)
    assert body.Tip.Name == "Cylinder" and abs(body.Shape.Volume - V_CYL) < 1e-6
    tree4b.roll_to_end(body)
    # 文件夹收起：圆柱、球都对应文件夹那一行，横条在文件夹下面；拖到那里 = 结尾是文件夹里最后一个
    fit = [it for it in tree4b._items(bar.tree) if it.text(0) == f.Label][0]
    fit.setExpanded(False)
    pump()
    g = [x for x in bar.geometry() if x[0].Name == body.Name][0]
    assert g[5]["Cylinder"] == g[5]["Sphere"] == g[1]
    tree4b.set_tip(body, box)
    _drag_bar(bar, body, g[5]["Sphere"])
    assert body.Tip.Name == "Sphere"
    # 改结尾后 FreeCAD 可能重建树里的条目，重新取文件夹那一行
    fit = [it for it in tree4b._items(bar.tree) if it.text(0) == f.Label][0]
    fit.setExpanded(True)
    pump()
    # 压缩 / 解除压缩
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(f)
    Gui.runCommand("WQ_SuppressFolder")
    pump()
    assert cyl.Suppressed and sph.Suppressed and abs(body.Shape.Volume - V_BOX) < 1e-6
    Gui.runCommand("WQ_SuppressFolder")
    pump()
    assert abs(body.Shape.Volume - V_END) < 1e-6
    # 存盘重开
    path = str(tmp_path / "fold.FCStd")
    doc.saveAs(path)
    FreeCAD.closeDocument(doc.Name)
    doc = FreeCAD.openDocument(path)
    body = doc.getObject("Body")
    f = tree4b.folders_of(body)[0]
    assert [m.Name for m in f.Members] == ["Cylinder", "Sphere"]
    assert abs(body.Shape.Volume - V_END) < 1e-6
    # 解散
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(f)
    Gui.runCommand("WQ_DissolveFolder")
    pump()
    assert not tree4b.folders_of(body)
    assert [o.Name for o in tree4b.solid_features(body)] == ["Box", "Cylinder", "Sphere"]
    assert abs(body.Shape.Volume - V_END) < 1e-6
