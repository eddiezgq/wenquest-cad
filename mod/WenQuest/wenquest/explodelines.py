"""爆炸直线（细则-对标SW-16，对标表 5.8；SolidWorks 的“爆炸直线草图”）。

FreeCAD 的爆炸视图（Assembly_CreateView）有步骤，编辑时临时画出每个零件的移动线，但不留在文档里。
这里把爆炸视图每一步的移动线做成一个对象“爆炸直线”（虚线）：每个零件从原位包围盒中心到爆炸后的包围盒中心一条线，
按步骤串起来（同一个零件走两步就是两段折线）。爆炸视图改了，再点一次重算。放在文档根下（不进装配，不算零件）。
"""

import FreeCAD

from .i18n import tr


def exploded_views(doc):
    return [o for o in doc.Objects if o.TypeId == "App::FeaturePython" and hasattr(o, "Proxy")
            and type(o.Proxy).__name__ == "ExplodedView"]


def segments(view):
    """[(起点, 终点)]：按步骤顺序（不改文档里零件的位置）。"""
    _final, lines = view.Proxy._calculateExplodedPlacements(view)
    return [(FreeCAD.Vector(a), FreeCAD.Vector(b)) for a, b in lines if (b - a).Length > 1e-9]


def final_placements(view):
    """{零件名: 爆炸后的位置}。"""
    final, _lines = view.Proxy._calculateExplodedPlacements(view)
    return {o.Name: p for o, p in final.items()}


def make(view):
    import Part

    doc = view.Document
    name = "ExplodeLines_" + view.Name.replace(" ", "_")
    obj = doc.getObject(name)
    if obj is None:
        obj = doc.addObject("Part::Feature", name)
        obj.Label = tr("爆炸直线", "Explode Lines") + " — " + view.Label
    segs = segments(view)
    if not segs:
        raise ValueError(tr("爆炸视图里没有移动", "the exploded view has no moves"))
    obj.Shape = Part.makeCompound([Part.LineSegment(a, b).toShape() for a, b in segs])
    if FreeCAD.GuiUp:
        vo = obj.ViewObject
        vo.DrawStyle = "Dashed"
        vo.LineWidth = 1.5
        vo.LineColor = (0.2, 0.2, 0.2)
    doc.recompute()
    return obj


class ExplodeLinesCommand:
    def GetResources(self):
        return {"MenuText": tr("爆炸直线", "Explode Lines"),
                "ToolTip": tr("给爆炸视图画爆炸直线（虚线）：每个零件从原位到爆炸位置一条；先选爆炸视图（只有一个时不用选）",
                              "Create explode lines (dashed) for an exploded view")}

    def _view(self):
        import FreeCADGui as Gui

        doc = FreeCAD.ActiveDocument
        if doc is None:
            return None
        for o in Gui.Selection.getSelection():
            if o in exploded_views(doc):
                return o
        vs = exploded_views(doc)
        return vs[0] if len(vs) == 1 else None

    def IsActive(self):
        return self._view() is not None

    def Activated(self):
        return make(self._view())
