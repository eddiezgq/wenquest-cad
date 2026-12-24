"""做仿真时用带 N、MPa 的单位制（细则-对标SW-29 第 4 步，甲类卡点）。

问渠缺省的单位制是“小零件 / 数控”（长度一律 mm，工程图偏差 0.005 不会印成 5 µm，平缝机卡点 10）。但那套单位制里没有力和应力：
“力载荷”面板只显示 500.00、不带单位，填 424.17 按 mm·kg/s²（= mN）算，小 1000 倍；材料的弹性模量显示成 kg/(mm·s²)。
所以在“仿真”页、或打开有限元对象的面板时换成 FreeCAD 的标准单位制（N、MPa），离开就换回来。
只在用户用的是问渠缺省单位制时才换；用户自己挑的（英制等）不动。
"""

import FreeCAD

from . import defaults

STANDARD, SMALL = 0, 6
PAGE = "simulation"
_state = {"page": False, "edit": False, "obs": None}


def is_fem(obj):
    """有限元的对象（约束、载荷、材料、网格、求解器）。"""
    if obj is None:
        return False
    return obj.TypeId.startswith("Fem::") or str(getattr(getattr(obj, "Proxy", None), "Type", "")).startswith("Fem::")


def _refresh_boxes():
    """已经打开的面板：带单位的输入框按新单位制重新显示（数值不变）。"""
    import FreeCADGui as Gui

    try:
        from PySide import QtWidgets
    except ImportError:
        from PySide import QtGui as QtWidgets
    for w in Gui.getMainWindow().findChildren(QtWidgets.QAbstractSpinBox):
        if "QuantitySpinBox" in w.metaObject().className():
            w.setProperty("rawValue", w.property("rawValue"))


def update():
    """按现在在哪一页、开着什么面板，决定用哪套单位制。换了返回 True。"""
    if FreeCAD.ParamGet(defaults.UNITS).GetInt("UserSchema", 0) != SMALL:
        return False
    want = STANDARD if _state["page"] or _state["edit"] else SMALL
    if FreeCAD.Units.getSchema() == want:
        return False
    FreeCAD.Units.setSchema(want)
    _refresh_boxes()
    if want == SMALL:                                 # 仿真时重算过的图纸：偏差按 mm 重画一遍
        for d in FreeCAD.listDocuments().values():
            for p in d.Objects:
                if p.TypeId == "TechDraw::DrawPage":
                    try:
                        p.requestPaint()
                    except Exception:
                        pass
    return True


class _Observer:
    def slotInEdit(self, vp):
        _state["edit"] = is_fem(getattr(vp, "Object", None))
        update()

    def slotResetEdit(self, _vp):
        _state["edit"] = False
        update()


def page_changed(_kind, key):
    _state["page"] = key == PAGE
    update()


def install(ribbon=None):
    import FreeCADGui as Gui

    if _state["obs"] is None:
        _state["obs"] = _Observer()
        Gui.addDocumentObserver(_state["obs"])
    if ribbon is not None:
        ribbon.changed.connect(page_changed)
    return True
