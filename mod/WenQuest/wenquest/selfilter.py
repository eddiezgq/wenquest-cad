"""选择过滤器（细则-对标SW-19，对标表 1.11；SolidWorks 的“选择过滤器”：只选面 / 边 / 点）。

用 FreeCAD 的选择门（Gui.Selection.addSelectionGate）：开了“面”，在三维里点边、点点都选不上，只有面能选；
在模型树里点整个零件照样能选（子元素为空的不挡）。命令区每一页都放（零件、装配的各页）。
"""

import FreeCAD

from .i18n import tr

KINDS = {"Face": ("面", "Faces"), "Edge": ("边", "Edges"), "Vertex": ("点", "Vertices")}
STATE = {"kind": None}


class _Gate:
    def __init__(self, kind):
        self.kind = kind

    def allow(self, doc, obj, sub):
        if not sub:
            return True
        last = sub.split(".")[-1]
        return last.startswith(self.kind)


def set_filter(kind):
    """kind：'Face'、'Edge'、'Vertex' 或 None（关）。"""
    import FreeCADGui as Gui

    Gui.Selection.removeSelectionGate()
    STATE["kind"] = None
    if kind:
        if kind not in KINDS:
            raise ValueError(kind)
        Gui.Selection.addSelectionGate(_Gate(kind))
        STATE["kind"] = kind
    return STATE["kind"]


def current():
    return STATE["kind"]


class _FilterCommand:
    KIND = None

    def GetResources(self):
        if self.KIND is None:
            return {"MenuText": tr("关闭选择过滤器", "Clear Selection Filter"),
                    "ToolTip": tr("恢复面、边、点都能选", "Faces, edges and vertices can all be selected again")}
        zh, en = KINDS[self.KIND]
        return {"MenuText": tr("只选{}".format(zh), "Select {} Only".format(en)),
                "ToolTip": tr("选择过滤器：三维里只能选{}（模型树里整个零件照样能选）".format(zh),
                              "Selection filter: only {} can be picked in 3D".format(en.lower()))}

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        return set_filter(self.KIND)


class FaceFilter(_FilterCommand):
    KIND = "Face"


class EdgeFilter(_FilterCommand):
    KIND = "Edge"


class VertexFilter(_FilterCommand):
    KIND = "Vertex"


class OffFilter(_FilterCommand):
    KIND = None
