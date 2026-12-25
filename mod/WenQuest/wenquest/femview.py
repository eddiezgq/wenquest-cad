"""求解后、看结果时，视图里显示的就是结果（细则-对标SW-29 第 4 步，甲类卡点）。

FreeCAD 算完后，结果管线的显示项是“无”，色标固定写着 −0.5 … 0.5；网格、零件、结果三层叠在一起，云图被黑网格线盖住。
打开结果面板选“等效应力”，右边的色标仍是 −0.5 … 0.5，和面板里的最大值对不上，照着读就读错。改成：
- 静力算完：直接显示等效应力云图，色标是它的（MPa，femresults 换算）；网格和零件先隐藏；
- 模态算完：管线里只剩最后一阶，不显示，免得被当成第一阶；
- 开着结果面板时：只显示面板里选的那一项，管线和它的色标收起来，最小、最大值看面板。
"""

import FreeCAD

FIELD = "von Mises Stress [MPa]"
_state = {"obs": None, "shown": None}


def analysis_of(obj):
    return next((a for a in obj.Document.Objects if a.TypeId == "Fem::FemAnalysis" and obj in a.Group), None)


def _show(obj, on):
    if obj is not None and obj.ViewObject.Visibility != on:
        obj.ViewObject.Visibility = on


def _results(an):
    return [o for o in an.Group if o.isDerivedFrom("Fem::FemResultObject")]


def _pipes(an):
    return [o for o in an.Group if o.TypeId == "Fem::FemPostPipeline"]


def _clear(an):
    """收起划网格用的网格和零件（不动约束、载荷的符号）。"""
    for m in an.Group:
        if m.isDerivedFrom("Fem::FemMeshObject") and hasattr(m, "Shape"):
            _show(m, False)
            _show(m.Shape if hasattr(m.Shape, "ViewObject") else None, False)


def is_modal(an):
    return any(getattr(r, "EigenmodeFrequency", 0) > 0 for r in _results(an))


def solved(an):
    """算完一次后调用。"""
    ps = _pipes(an)
    if not ps or not _results(an):
        return
    if is_modal(an):
        for p in ps:
            _show(p, False)
        return
    p = ps[-1]
    v = p.ViewObject
    v.DisplayMode = "Surface"
    if FIELD in v.getEnumerationsOfProperty("Field"):
        v.Field = FIELD
    _clear(an)
    for r in _results(an):
        _show(r.Mesh, False)
    _show(p, True)


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception as e:                            # 显示的事不许挡住求解和看结果
        FreeCAD.Console.PrintWarning("WenQuest result view: {}\n".format(e))


def opened(res):
    """打开结果面板。"""
    an = analysis_of(res)
    if an is None:
        return
    for p in _pipes(an):
        _show(p, False)
    _clear(an)
    for r in _results(an):
        if r.Mesh is not None and r.Mesh is not res.Mesh:      # 各阶模态共用一份网格
            _show(r.Mesh, False)
    if res.Mesh is not None:
        res.Mesh.ViewObject.DisplayMode = "Faces"


def closed(res):
    """关掉结果面板：静力的换回带色标的云图；模态的留着刚才看的那一阶。"""
    an = analysis_of(res)
    if an is not None and not is_modal(an):
        solved(an)


class _Observer:
    def slotInEdit(self, vp):
        o = getattr(vp, "Object", None)
        if o is not None and o.isDerivedFrom("Fem::FemResultObject"):
            _state["shown"] = o
            _safe(opened, o)

    def slotResetEdit(self, _vp):
        o, _state["shown"] = _state["shown"], None
        if o is not None:
            _safe(closed, o)


def install():
    """包住 FreeCAD 建结果管线的那一处，并看着结果面板的开关；装过就不再装。"""
    import FreeCADGui as Gui

    try:
        from feminout import importCcxFrdResults as frd
    except Exception:
        return False
    if _state["obs"] is not None:
        return True
    from PySide import QtCore

    old = frd.setupPipeline

    def setupPipeline(doc, analysis, results_name, result_data):
        old(doc, analysis, results_name, result_data)
        if analysis is None:
            return
        where = (doc.Name, analysis.Name)

        def later():                                  # 等求解命令把该显示的都显示完
            d = FreeCAD.listDocuments().get(where[0])
            an = d.getObject(where[1]) if d else None
            if an is not None:
                _safe(solved, an)

        QtCore.QTimer.singleShot(0, later)

    frd.setupPipeline = setupPipeline
    _state["obs"] = _Observer()
    Gui.addDocumentObserver(_state["obs"])
    return True
