"""界面测试的小工具。"""

import time


def pump(seconds=0.3):
    from PySide import QtGui

    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    end = time.time() + seconds
    while time.time() < end:
        QtWidgets.QApplication.processEvents()
    _drop_view_boxes(QtWidgets)


def _drop_view_boxes(QtWidgets):
    """画草图时视图里跟着鼠标的数值框，工具结束时用 deleteLater 删（26.3）。服务器实测是在 FreeCAD 自己的事件循环里跑测试，
    循环一直没回到外层，这些框就一直留在视图上、挡住后面的点击；人用的时候下一刻就没了。这里替外层循环删掉已经标了要删的。"""
    import FreeCADGui
    from PySide import QtCore

    mw = FreeCADGui.getMainWindow()
    if mw is None:
        return
    try:
        import shiboken6 as sb
    except ImportError:
        return
    for w in mw.findChildren(QtWidgets.QAbstractSpinBox):
        if w.findChild(QtWidgets.QLabel, "onViewParameterLockIcon") is not None:           # EditableDatumLabel 建的框
            QtCore.QCoreApplication.sendPostedEvents(w, QtCore.QEvent.DeferredDelete)      # 没标要删的不受影响
            if not sb.isValid(w):
                sb.invalidate(w)


def new_doc(name="T"):
    import FreeCAD
    import FreeCADGui

    doc = FreeCAD.newDocument(name)
    FreeCADGui.activeDocument().activeView()
    pump(0.2)
    # （12-31 查明：多数时候抢走当前文件的是问渠自己后台建的临时文件，已修，见 test_scratch_doc_gui.py；下面留着防“开始”页）
    # 进程里第一个测试时，FreeCAD 的“开始”页可能这时才打开，抢走当前窗口（ActiveDocument 变成 None）：切回新文档的视图
    for _ in range(10):
        if FreeCAD.ActiveDocument is doc:
            break
        view = FreeCADGui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")
        if view:
            FreeCADGui.getMainWindow().setActiveWindow(view[0])
        FreeCAD.setActiveDocument(doc.Name)
        pump(0.2)
    return doc


def close_all():
    import FreeCAD

    for n in list(FreeCAD.listDocuments()):
        FreeCAD.closeDocument(n)
    pump(0.2)


def rect_sketch(doc, w=20.0, h=10.0):
    """Body + XY 平面上的 w×h 矩形草图（原点一角），返回 (body, sketch)。"""
    import FreeCAD
    import Part
    import Sketcher

    V = FreeCAD.Vector
    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sketch")
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]  # XY_Plane
    sk.MapMode = "FlatFace"
    pts = [V(0, 0, 0), V(w, 0, 0), V(w, h, 0), V(0, h, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    doc.recompute()
    return body, sk


def finish_task():
    """点任务面板的确定（等同 ✓）。"""
    import FreeCADGui

    pump(0.3)
    try:
        dlg = FreeCADGui.Control.activeDialog()
    except Exception:
        dlg = False
    if dlg:
        FreeCADGui.Control.activeTaskDialog().accept() if hasattr(FreeCADGui.Control, "activeTaskDialog") else None
    pump(0.3)
    if FreeCADGui.ActiveDocument is not None and FreeCADGui.ActiveDocument.getInEdit():
        FreeCADGui.ActiveDocument.resetEdit()
    pump(0.2)
