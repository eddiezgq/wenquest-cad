"""找“过期包装”：C++ 对象已经没了、PySide 的登记表里还留着它的 Python 包装。这个地址后来分给新控件时，
PySide 认错对象，轻则类型不对，重则整个进程崩溃（细则-对标SW-33 末节）。

做法：带虚函数的 C++ 对象，头 8 个字节是虚函数表地址，一定落在某个动态库里；内存还回去或挪作他用后就不是了。
只读内存，不碰对象。只在 Linux 上用（看 /proc/self/maps）。
"""
import bisect
import collections
import ctypes

VALUE_TYPES = ("QMetaObject", "QColor", "QOperatingSystemVersion", "QMetaMethod", "QMetaProperty", "QMetaEnum", "QModelIndex",
               "QPersistentModelIndex", "QItemSelection", "QRect", "QRectF", "QPoint", "QPointF", "QSize", "QSizeF",
               "QIcon", "QFont", "QBrush", "QKeySequence", "QTextCursor", "QTextBlock", "QLocale", "QMargins", "QSizePolicy")


def _ranges():
    libs, heap = [], []
    with open("/proc/self/maps") as f:
        for line in f:
            p = line.split()
            a, b = (int(x, 16) for x in p[0].split("-"))
            if "r" in p[1]:
                (libs if len(p) > 5 and p[5].startswith("/") else heap).append((a, b))
    return sorted(libs), sorted(libs + heap)


def _inside(ranges, x):
    i = bisect.bisect_right(ranges, (x, 1 << 63)) - 1
    return i >= 0 and ranges[i][0] <= x < ranges[i][1]


def _virtual(w):
    from PySide import QtCore, QtGui, QtWidgets

    return isinstance(w, (QtCore.QObject, QtCore.QEvent, QtWidgets.QLayoutItem, QtWidgets.QTreeWidgetItem,
                          QtWidgets.QListWidgetItem, QtWidgets.QTableWidgetItem, QtWidgets.QGraphicsItem,
                          QtGui.QPaintDevice))


def stale():
    """[(类型名, 地址, 包装), …]"""
    from shiboken6 import Shiboken

    libs, mapped = _ranges()
    out = []
    for w in Shiboken.getAllValidWrappers():
        if not _virtual(w):
            continue
        p = Shiboken.getCppPointer(w)[0]
        if not p:
            continue
        if not _inside(mapped, p) or not _inside(libs, ctypes.c_uint64.from_address(p).value):
            out.append((type(w).__name__, p, w))
    return out


_SEEN = set()


def new():
    """上次查过以后新出现的：[(类型名, 地址), …]"""
    out = [(n, p) for n, p, _w in stale() if (n, p) not in _SEEN]
    _SEEN.update(out)
    return out


def twins():
    """同一个地址登记了两个以上包装的：[(地址, [(类型名, 是不是 Python 建的, 归不归 Python 管, 引用数)…])…]。
    PySide 6.10 起登记表允许一个地址多个包装，删控件时会注销错；6.8.3 只留最后一个，这里看不到。"""
    import sys

    from shiboken6 import Shiboken

    at = collections.defaultdict(dict)
    for w in Shiboken.getAllValidWrappers():
        at[Shiboken.getCppPointer(w)[0]][id(w)] = w
    return [(p, [(type(w).__name__, Shiboken.createdByPython(w), Shiboken.ownedByPython(w), sys.getrefcount(w)) for w in d.values()],
             list(d.values())) for p, d in at.items() if p and len(d) > 1]


def _who(w):
    """这个包装指的控件是谁：类名、对象名、上级。"""
    out = []
    try:
        while w is not None and len(out) < 4:
            out.append("{}:{}".format(w.metaObject().className(), w.objectName()))
            w = w.parent()
    except Exception as e:
        out.append(type(e).__name__)
    return " < ".join(out)


_TIMER = []


def watch(ms=200):
    """捉崩溃用（WQ_WRAPWATCH=1）：一直查，一出现就写到 2 号描述符，崩了日志里也有。"""
    import os

    from PySide import QtCore

    seen = set()

    def look():
        lines = []
        for n, p in new():
            lines.append("过期包装 {} {}".format(n, hex(p)))
        for p, kinds, ws in twins():
            k = (p, tuple(t[0] for t in kinds))
            if k not in seen:
                seen.add(k)
                lines.append("同址包装 {} {} | {}".format(hex(p), kinds, " || ".join(_who(w) for w in ws if hasattr(w, "metaObject"))))
        for x in lines:
            os.write(2, (x + "\n").encode("utf-8", "replace"))

    if not _TIMER:
        t = QtCore.QTimer()
        t.timeout.connect(look)
        t.start(ms)
        _TIMER.append(t)


def counts():
    """还有效的包装，按类型数。"""
    from shiboken6 import Shiboken

    return collections.Counter(type(w).__name__ for w in Shiboken.getAllValidWrappers())
