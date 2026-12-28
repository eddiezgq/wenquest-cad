"""从 .ui 读进来的面板关掉后，把它的 Python 包装注销（细则-对标SW-33 末节）。

FreeCAD 1.1 的 PySideUic.loadUi 造的包装没有挂“C++ 对象没了就注销”（PySide 自己造的都有）：面板关了，只要有 Python 对象
还拿着 form，PySide 的登记表里就一直留着这个地址。新控件分到同一地址时 PySide 认错对象，删控件时注销到别人头上，
整个进程崩溃。有限元、工程图、装配里 170 多处面板都这样读。这里在 loadUi 外面包一层，把缺的那一步补上。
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

    uic = Gui.PySideUic
    old = uic.loadUi
    if getattr(old, "_wq_guard", False):
        return

    @functools.wraps(old)
    def loadUi(*a, **k):  # noqa: N802
        w = old(*a, **k)
        return guard(w) if hasattr(w, "destroyed") else w

    loadUi._wq_guard = True
    uic.loadUi = loadUi
