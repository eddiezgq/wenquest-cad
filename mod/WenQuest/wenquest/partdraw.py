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
RADIAL = "WQPitchCentres"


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


def cut_marks(view, section, upper, lower, radius, letter="A"):
    """旋转剖的剖切符号（GB/T 4458.6）：圆视图上，两条剖切线的外端各一段粗短线、一个投射方向的箭头、一个字母，圆心转折处两小段粗短线；
    剖视图上方写“A—A”。upper、lower 同 aligned_section，radius 是零件外圆半径。返回新加的对象。"""
    from . import gdt

    doc, page = view.Document, view.findParentPage()
    k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    u, v, _n = drawviews.view_axes(view)
    R, out, bend = radius * k, [], []

    def symbol(body, pts):
        """每一处单独一个符号，框只占自己那一小块：别的字好让开它"""
        x0, x1 = min(p[0] for p in pts) - 0.6, max(p[0] for p in pts) + 0.6
        y0, y1 = min(p[1] for p in pts) - 0.6, max(p[1] for p in pts) + 0.6
        sym = doc.addObject("TechDraw::DrawViewSymbol", "SectionMark")
        sym.Label = tr("剖切符号", "Cutting Plane Mark")
        page.addView(sym)
        sym.Symbol = ('<svg xmlns="http://www.w3.org/2000/svg" width="{0:.3f}mm" height="{1:.3f}mm" viewBox="{2:.3f} {3:.3f} {0:.3f} {1:.3f}">{4}</svg>'
                      .format(x1 - x0, y1 - y0, x0, -y1, body))
        sym.Owner = view
        sym.X, sym.Y = (x0 + x1) / 2, (y0 + y1) / 2
        out.append(sym)

    line = lambda a, b, w: '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f}" fill="none" stroke="#000" stroke-width="{}"/>'.format(a[0], -a[1], b[0], -b[1], w)
    for deg, look in ((upper, 1.0), (lower, -1.0)):
        a = math.radians(deg)
        ray3, side3 = V(math.cos(a), math.sin(a), 0), V(-math.sin(a), math.cos(a), 0) * look
        d, s = (ray3.dot(u), ray3.dot(v)), (side3.dot(u), side3.dot(v))
        at = lambda r, q=0.0, d=d, s=s: (d[0] * r + s[0] * q, d[1] * r + s[1] * q)
        bend.append(at(3.0))
        e = R + 9.0                                        # 粗短线外端：箭头从这里往投射方向指
        tip, l_, r_, c = at(e, 8.0), at(e - 0.8, 4.5), at(e + 0.8, 4.5), at(e + 5.0, 4.0)
        symbol(line(at(e - 5.0), at(e), 0.7) + line(at(e), at(e, 7.0), 0.25)
               + '<path d="M {:.3f},{:.3f} L {:.3f},{:.3f} L {:.3f},{:.3f} Z" fill="#000"/>'.format(tip[0], -tip[1], l_[0], -l_[1], r_[0], -r_[1])
               + '<text x="{:.3f}" y="{:.3f}" font-size="5" text-anchor="middle" font-family="{}">{}</text>'.format(c[0], -c[1] + 1.8, gdt.FONT, letter),
               [at(e - 5.0), at(e), tip, l_, r_, (c[0] - 2.0, c[1] - 2.5), (c[0] + 2.0, c[1] + 2.5)])
    symbol(line((0.0, 0.0), bend[0], 0.7) + line((0.0, 0.0), bend[1], 0.7), [(0.0, 0.0)] + bend)
    cap = doc.addObject("TechDraw::DrawViewAnnotation", "SectionCaption")
    cap.Label = tr("剖视图名称", "Section Name")
    page.addView(cap)
    cap.TextSize, cap.Text = 5.0, ["{0}—{0}".format(letter)]
    cap.Owner = section
    cap.X, cap.Y = 0.0, R + 8.0
    doc.recompute()
    return out + [cap]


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


def pitch_circles_of(view, items):
    """模型项目用：每个圆周阵列一个分布圆，每个孔心一根过轴线的短中心线。画过的记在视图上，不重复画。"""
    from . import axislines

    if PCD_TAGS not in view.PropertiesList:
        view.addProperty("App::PropertyStringList", PCD_TAGS, "WenQuest", tr("问渠画的分布圆", "WenQuest pitch circles"))
        view.setEditorMode(PCD_TAGS, 2)
    if RADIAL not in view.PropertiesList:
        view.addProperty("App::PropertyVectorList", RADIAL, "WenQuest", tr("分布圆上的孔心", "Hole centres on pitch circles"))
        view.setEditorMode(RADIAL, 2)
    scale = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    marks = list(getattr(view, PCD_TAGS))
    for it in items:
        c = V(it.p1)
        view.makeCosmeticCircle3d(c, it.radius, 4, 0.25)
        for p in it.centers:
            d = (p - c).normalize()
            half = _hole_radius(view, p, d) + axislines.OVER / scale
            axislines._draw(view, p - d * half, p + d * half, scale)
        marks.append(it.source)
        setattr(view, RADIAL, list(getattr(view, RADIAL)) + [V(p) for p in it.centers])
    setattr(view, PCD_TAGS, marks)


def _hole_radius(view, p, d):
    """图上以 p 为圆心的最大的圆（孔、沉孔）"""
    n = V(view.Direction).normalize()
    best = 0.0
    for f in drawviews._source_solid(view).Faces:
        s = f.Surface
        if "Cylinder" in s.TypeId and abs(abs(V(s.Axis).dot(n)) - 1) < 1e-9:
            w = V(s.Center) - p
            if (w - n * w.dot(n)).Length < 1e-4:
                best = max(best, s.Radius)
    return best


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


# ---------------------------------------------------------------- 支架、座、箱体一类零件
class PlaneCut:
    """用一个平面剖开后的形体（工程图用，不改零件）：去掉观察者这一侧，剖切面过 Base、法向 Normal（朝观察者）。"""

    TYPE = "WQPlaneCut"

    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkList", "Sources", "Section", tr("被剖的零件", "Parts"))
        obj.addProperty("App::PropertyVector", "Base", "Section", tr("剖切面上一点", "Point on the cutting plane"))
        obj.addProperty("App::PropertyVector", "Normal", "Section", tr("剖切面法向（朝观察者）", "Plane normal, towards the viewer"))
        obj.addProperty("App::PropertyString", "WQType", "Base", "")
        obj.WQType = self.TYPE
        obj.setEditorMode("WQType", 2)

    def execute(self, obj):
        import Part

        shape = drawviews._source_shape(obj.Sources)
        big = shape.BoundBox.DiagonalLength * 2 + 10
        n = V(obj.Normal).normalize()
        box = Part.makeBox(big, big, big, V(-big / 2, -big / 2, 0))
        box.Placement = FreeCAD.Placement(V(obj.Base), FreeCAD.Rotation(V(0, 0, 1), n)).multiply(box.Placement)
        obj.Shape = shape.cut(box)
        for v in obj.InList:
            if v.isDerivedFrom("TechDraw::DrawViewPart") and drawviews.HATCH_TAGS in v.PropertiesList:
                drawviews._pending.add((v.Document.Name, v.Name))

    def dumps(self):
        return None

    def loads(self, state):
        return None


def plain_view(page, obj, direction, xdir, x, y, scale, name="PartView"):
    view = page.Document.addObject("TechDraw::DrawViewPart", name)
    page.addView(view)
    view.Source = [obj]
    view.Direction, view.XDirection = direction, xdir
    view.ScaleType = "Custom"
    view.Scale = scale
    view.X, view.Y = x, y
    return view


def full_section(page, obj, base, normal, xdir, x, y, scale):
    """放一个全剖视图。返回 (视图, 剖切形体)。"""
    doc = page.Document
    cut = doc.addObject("Part::FeaturePython", "FullSectionShape")
    PlaneCut(cut)
    if FreeCAD.GuiUp:
        cut.ViewObject.Proxy = 0
    cut.Sources, cut.Base, cut.Normal = [obj], base, normal
    cut.Label = tr("全剖形体", "Full-section shape")
    doc.recompute()
    if FreeCAD.GuiUp:
        cut.ViewObject.Visibility = False
    view = plain_view(page, cut, normal, xdir, x, y, scale, "FullSection")
    view.Label = tr("全剖视", "Full Section")
    doc.recompute()
    drawviews.hatch(view)
    drawviews.watch()
    return view, cut


def dash_dot(view, a, b):
    """细点画线（轴线、中心线），两头各伸出一点。"""
    from . import axislines

    scale = float(view.Scale)
    d = V(b) - V(a)
    d.normalize()
    over = axislines.OVER / scale
    return axislines._draw(view, V(a) - d * over, V(b) + d * over, scale)


def center_cross(view, p, r):
    """圆的十字中心线；p 是三维圆心，r 是圆半径（零件 mm）。"""
    u, v, _n = drawviews.view_axes(view)
    for d in (u, v):
        dash_dot(view, V(p) - d * r, V(p) + d * r)


def pitch_circle3d(view, center, diameter):
    """任意方向视图上的分布圆（细点画线）。"""
    return view.makeCosmeticCircle3d(V(center), diameter / 2.0, 4, 0.25)


def thread_circles(view, points, d_major):
    """端视图里内螺纹的大径：约 3/4 圈细实线。"""
    from . import cosmetic

    for p in points:
        view.makeCosmeticCircleArc3d(V(p), d_major / 2.0, 0.0, 270.0, 1, cosmetic.THIN)


def mark_points(view, points):
    """给孔心一类没有顶点的地方加装饰顶点，好标尺寸。"""
    for p in points:
        view.makeCosmeticVertex3d(V(p))
