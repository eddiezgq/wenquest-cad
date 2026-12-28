"""从 .ui 读进来的面板关掉后，把它和里面控件的 Python 包装注销（细则-对标SW-33 末节）。

FreeCAD 1.1 的 PySideUic.loadUi 给面板和里面每个有名字的控件造的包装，都没有挂“C++ 对象没了就注销”（PySide 自己造的都有）：
面板关了，只要有 Python 对象还拿着，PySide 的登记表里就一直留着这些地址。命令区新按钮分到同一地址，删按钮时注销到别人
头上，整个进程崩溃（2026-12-28 实测：过期的 QAbstractSpinBox 和命令区的 QToolButton 同址，切到图纸时崩）。
有限元、工程图、装配里 170 多处面板都这样读。这里在 loadUi 外面包一层，把缺的那一步补上。
"""

import functools
import weakref


def guard(w):
    """w 的 C++ 对象删掉时，把它的包装作废。"""
    from shiboken6 import Shiboken

    ref = weakref.ref(w)

    def gone():                                       # 不收参数：收了 PySide 会给正在删的对象再造一个包装
        o = ref()
        if o is not None:
            Shiboken.invalidate(o)

    w.destroyed.connect(gone)
    return w


def install():
    import FreeCADGui as Gui
    from PySide import QtCore
    from shiboken6 import Shiboken

    uic = Gui.PySideUic
    old = uic.loadUi
    if getattr(old, "_wq_guard", False):
        return

    @functools.wraps(old)
    def loadUi(*a, **k):  # noqa: N802
        before = {id(w) for w in Shiboken.getAllValidWrappers()}
        out = old(*a, **k)
        for w in Shiboken.getAllValidWrappers():      # 面板和里面的控件：这次新造的都补上（PySide 已经挂过的，多注销一次无害）
            if id(w) not in before and isinstance(w, QtCore.QObject) and not Shiboken.createdByPython(w):
                guard(w)
        return out

    loadUi._wq_guard = True
    uic.loadUi = loadUi
