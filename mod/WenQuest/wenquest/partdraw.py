"""非回转零件出图用的视图（细则-对标SW-32 第四节）：旋转剖视、孔的分布圆。

旋转剖视：盘类零件两组孔不在同一个剖切平面上时，剖切面在轴线处拐个角，斜的那一半转到图面上来画。
做法：主剖切面一侧取零件的后半块，另一侧取转过 angle 度的零件的后半块，两半在轴线处拼起来（零件改了跟着重算）。
轴线过原点、沿 Z；视线沿 +Y（视图方向 −Y），视图右方向可选，缺省 Z 向右。
"""

import math

import FreeCAD

from . import drawviews
from .i18n import tr

V = FreeCAD.Vector
PCD_TAGS = "WQPitchCircles"


class AlignedCut:
    """旋转剖切后的形体（工程图用，不改零件）。"""

    TYPE = "WQAlignedCut"

    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkList", "Sources", "Section", tr("被剖的零件", "Parts"))
        obj.addProperty("App::PropertyAngle", "UpperAngle", "Section", tr("+X 一侧的剖切角", "Cutting angle shown at +X"))
        obj.addProperty("App::PropertyAngle", "LowerAngle", "Section", tr("−X 一侧的剖切角", "Cutting angle shown at -X"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "")
        obj.WQType = self.TYPE
        obj.setEditorMode("WQType", 2)

    def execute(self, obj):
        import Part

        shape = drawviews._source_shape(obj.Sources)
        big = shape.BoundBox.DiagonalLength + 10
        z0 = shape.BoundBox.ZMin - 5

        def half(angle, sign):
            s = shape.copy()
            s.rotate(V(0, 0, 0), V(0, 0, 1), -angle)       # 剖切角转到 ±X 上
            return s.common(Part.makeBox(big, big, big, V(0 if sign > 0 else -big, 0, z0)))
        a, b = half(float(obj.UpperAngle), 1), half(float(obj.LowerAngle) - 180.0, -1)
        obj.Shape = a.fuse(b).removeSplitter()
        for v in obj.InList:                               # 视图跟着重画剖面线
            if v.isDerivedFrom("TechDraw::DrawViewPart") and drawviews.HATCH_TAGS in v.PropertiesList:
                drawviews._pending.add((v.Document.Name, v.Name))

    def dumps(self):
        return None

    def loads(self, state):
        return None


def aligned_section(page, obj, upper, lower, x, y, scale, xdir=V(0, 0, 1)):
    """放一个旋转剖视图：+X 一侧画 upper 度处的剖面，−X 一侧画 lower 度处的。返回 (视图, 剖切形体)。"""
    doc = page.Document
    cut = doc.addObject("Part::FeaturePython", "AlignedSectionShape")
    AlignedCut(cut)
    if FreeCAD.GuiUp:
        cut.ViewObject.Proxy = 0
    cut.Sources = [obj]
    cut.UpperAngle, cut.LowerAngle = upper, lower
    cut.Label = tr("旋转剖切形体", "Aligned-section shape")
    doc.recompute()
    if FreeCAD.GuiUp:
        cut.ViewObject.Visibility = False
    view = doc.addObject("TechDraw::DrawViewPart", "AlignedSection")
    page.addView(view)
    view.Source = [cut]
    view.Direction = V(0, -1, 0)
    view.XDirection = xdir
    view.ScaleType = "Custom"
    view.Scale = scale
    view.X, view.Y = x, y
    view.Label = tr("旋转剖视", "Aligned Section")
    doc.recompute()
    drawviews.hatch(view)
    drawviews.watch()
    return view, cut


def pitch_circle(view, diameter, z=0.0, centers=()):
    """在沿轴线看的视图上画分布圆（细点画线），再给每个孔心画一根过轴线的短中心线。返回分布圆的装饰边标记。"""
    if PCD_TAGS not in view.PropertiesList:
        view.addProperty("App::PropertyStringList", PCD_TAGS, "WenQuest", tr("问渠画的分布圆", "WenQuest pitch circles"))
        view.setEditorMode(PCD_TAGS, 2)
    r = diameter / 2.0
    tag = view.makeCosmeticCircle3d(V(0, 0, z), r, 4, 0.25)
    tags = [tag]
    for cx, cy, half in centers:
        k = math.hypot(cx, cy)
        if k < 1e-9:
            continue
        d = V(cx / k, cy / k, 0)
        c = V(cx, cy, z)
        tags.append(view.makeCosmeticLine3D(c - d * half, c + d * half, 1, 0.25))
    setattr(view, PCD_TAGS, list(getattr(view, PCD_TAGS)) + [t for t in tags if t])
    view.Document.recompute()
    return tag


def thread_marks(section, end, holes, z0, z1, d_major):
    """内螺纹的装饰线：端视图画约 3/4 圈的大径细实线圆，剖视图画大径的两条细实线。
    holes：端视图里各孔心 (x, y)；剖视图里剖到的那个孔由 section = (视图, 孔心在图面 X 上的位置) 给。"""
    from . import cosmetic

    r = d_major / 2.0
    for x, y in holes:
        end.makeCosmeticCircleArc3d(V(x, y, z1), r, 0.0, 270.0, 1, cosmetic.THIN)
    view, cx = section
    for dx in (-r, r):
        view.makeCosmeticLine3D(V(cx + dx, 0, z0), V(cx + dx, 0, z1), 1, cosmetic.THIN)
    end.Document.recompute()


def section_axes(view, z0, z1, xs):
    """旋转剖视图上的轴线：主轴线和剖到的各孔的轴线（xs：各轴线在图面 X 上的位置）。"""
    from . import axislines

    scale = float(view.Scale)
    over = axislines.OVER / scale
    for x in xs:
        axislines._draw(view, V(x, 0, z0 - over), V(x, 0, z1 + over), scale)
    view.Document.recompute()


def free_angle(center_deg, taken, span=40.0):
    """center_deg 附近 ±span 里离各个孔最远的角度（分布圆的尺寸线从这里过，不压孔）。"""
    def gap(d):
        return min((abs((d - t + 90) % 180 - 90) for t in taken), default=90.0)   # 直径线两头都要让开
    return max((center_deg + i for i in range(-int(span), int(span) + 1)), key=lambda d: (round(gap(d), 3), -abs(d - center_deg)))
