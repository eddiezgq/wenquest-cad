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


def counts():
    """还有效的包装，按类型数。"""
    from shiboken6 import Shiboken

    return collections.Counter(type(w).__name__ for w in Shiboken.getAllValidWrappers())
