"""新建零件、装配时，视图给 200 mm 宽；画完第一个实体自动“全部适应”一次（细则-对标SW-30 卡点 28）。

FreeCAD 新文件的视图只有几毫米宽，画出来的线不是几微米就是看不见边。
只管新建的空文件：打开的文件、已经有东西的文件不动；每个文件只自动适应一次，之后视图归人管。"""

import FreeCAD as App

WIDTH = 200.0                 # mm
_st = {"obs": None, "timer": None}
_new = {}                     # 文档名 → "width"（还没给宽度）/ "fit"（等第一个实体）


class _Observer:
    def slotCreatedDocument(self, doc):
        _new[doc.Name] = "width"

    def slotDeletedDocument(self, doc):
        _new.pop(doc.Name, None)


def set_width(view, width=WIDTH):
    """让视图正好这么宽（mm）。"""
    import math

    cam = view.getCameraNode()
    w, h = view.getSize()
    height = width * h / float(w)
    if hasattr(cam, "height"):
        cam.height.setValue(height)
        return
    d = height / (2 * math.tan(cam.heightAngle.getValue() / 2))          # 透视：往后退到这个距离
    f = cam.getViewVolume().getProjectionDirection()
    p = cam.position.getValue() + f * cam.focalDistance.getValue()
    cam.position.setValue(p - f * d)
    cam.focalDistance.setValue(d)


def _solid(doc):
    """文件里有没有实体（装配里就是有没有插进来的零件）。"""
    for o in doc.Objects:
        if o.isDerivedFrom("App::Link") and o.LinkedObject is not None:
            return True
        s = getattr(o, "Shape", None)
        if s is not None and not s.isNull() and s.Volume > 1e-9 and o.isDerivedFrom("Part::Feature"):
            return True
    return False


def _tick():
    if not _new:
        return
    import FreeCADGui as Gui

    g = Gui.ActiveDocument
    if g is None or g.Document.Name not in _new:
        return
    doc, name = g.Document, g.Document.Name
    if doc.FileName or getattr(doc, "Restoring", False):                    # 打开的文件；存过盘的只剩“适应一次”
        if _new[name] == "width":
            del _new[name]
            return
    v = g.activeView()
    if v is None or not hasattr(v, "getCameraNode"):
        return
    if _new[name] == "width":
        if doc.Objects and _solid(doc):
            del _new[name]                                              # 导入的，导入自己会适应
            return
        set_width(v)
        _new[name] = "fit"
        return
    if App.getActiveTransaction() or Gui.Control.activeDialog() or g.getInEdit() or not _solid(doc):
        return
    del _new[name]
    v.fitAll()


def install():
    from PySide import QtCore

    import FreeCADGui as Gui

    if _st["obs"] is None:
        _st["obs"] = _Observer()
        App.addDocumentObserver(_st["obs"])
        _st["timer"] = t = QtCore.QTimer(Gui.getMainWindow())
        t.setInterval(200)
        t.timeout.connect(_tick)
        t.start()
