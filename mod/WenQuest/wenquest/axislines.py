"""轴线命令（细则-对标SW-27 第 3 项）：给视图里的回转体画细点画线。

侧视图：沿轴线画，两端伸出轮廓 3 mm（图纸上）；端视图：过圆心画十字线，伸出圆 3 mm。
FreeCAD 的中心线命令只盖住所选两条线，装饰线的线型又设不了（平缝机卡点 11），所以按国标线段长度
（长划 18、间隔 2.5、点 0.5）逐段画装饰线；它们属于视图，视图移动时跟着走。再点一次重画，不重复。
孔只在看得见的地方画：端视图有它的圆，或侧视图是剖视图、显示虚线。
圆角之类不到大半圈的圆柱面不算回转体。
"""

import math

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
TAGS = "WQAxisLineTags"
OVER = 3.0            # 伸出量（图纸 mm）
DASH, GAP, DOT = 18.0, 2.5, 0.5
SHORT = 60.0          # 比这短的线（图纸 mm）长划按比例缩短
SOLID = 12.0          # 再短就画细实线（GB/T 4457.4：小图形上可用细实线代替）
WIDTH = 0.25
MIN_ANGLE = 1.2 * math.pi


class Axis:
    def __init__(self, point, direction):
        self.p, self.d = point, direction
        self.t0, self.t1 = math.inf, -math.inf
        self.angle = {}      # (半径, 朝外?) → 圆心角合计
        self.outer = False

    def same(self, point, direction):
        if abs(abs(self.d.dot(direction)) - 1) > 1e-6:
            return False
        w = point - self.p
        return (w - self.d * w.dot(self.d)).Length < 1e-4

    def radii(self):
        return [r for (r, _o), a in self.angle.items() if a >= MIN_ANGLE]


def axes_of(shape):
    """形体里的回转轴：同轴的圆柱、圆锥、圆环面归到一根。"""
    out = []
    for f in shape.Faces:
        s = f.Surface
        if s.TypeId not in ("Part::GeomCylinder", "Part::GeomCone", "Part::GeomToroid"):
            continue
        d = V(s.Axis)
        d.normalize()
        c = V(s.Center)
        ax = next((a for a in out if a.same(c, d)), None)
        if ax is None:
            ax = Axis(c, d)
            out.append(ax)
        for v in f.Vertexes:
            t = (v.Point - ax.p).dot(ax.d)
            ax.t0, ax.t1 = min(ax.t0, t), max(ax.t1, t)
        if s.TypeId != "Part::GeomCylinder":
            continue
        u0, u1, v0, v1 = f.ParameterRange
        um, vm = (u0 + u1) / 2, (v0 + v1) / 2
        r = f.valueAt(um, vm) - ax.p
        outer = f.normalAt(um, vm).dot(r - ax.d * r.dot(ax.d)) > 0
        key = (round(s.Radius, 6), outer)
        ax.angle[key] = ax.angle.get(key, 0.0) + (u1 - u0)
    out = [a for a in out if a.radii()]
    for a in out:
        a.outer = any(o for (r, o), g in a.angle.items() if g >= MIN_ANGLE)
    return out


def chain(length):
    """一条细点画线各段的（起, 止），图纸 mm；两头是长划，中点落在长划中间（圆心要落在长划上）。"""
    if length < SOLID:
        return [(0.0, length)]
    dash = DASH if length >= SHORT else DASH * length / SHORT
    small = 2 * GAP + DOT
    n = max(2, 2 * round((length - dash) / (dash + small) / 2))
    d = (length - n * small) / (n + 1)
    if d < 1.0:
        n, d = 2, (length - 2 * small) / 3
    if d < 1.5:                                 # 短得只剩几个点：用细实线代替（GB/T 4457.4）
        return [(0.0, length)]
    out, t = [], 0.0
    for k in range(n + 1):
        out.append((t, t + d))
        t += d
        if k < n:
            out.append((t + GAP, t + GAP + DOT))
            t += small
    return out


def _draw(view, a, b, scale):
    L = (b - a).Length * scale
    u = (b - a) * (1.0 / L)
    return [view.makeCosmeticLine3D(a + u * s, a + u * e, 1, WIDTH) for s, e in chain(L)]


def annotate_view(view):
    """给一个视图画轴线，返回画了几根（十字线算一根）。"""
    from . import cosmetic, modelitems

    if not cosmetic._geometry_ready(view):
        return 0
    if TAGS not in view.PropertiesList:
        view.addProperty("App::PropertyStringList", TAGS, "WenQuest", tr("问渠画的轴线", "WenQuest axis lines"))
        view.setEditorMode(TAGS, 2)
    for t in getattr(view, TAGS):
        try:
            view.removeCosmeticEdge(t)
        except Exception:
            pass
    look = V(view.Direction)
    look.normalize()
    scale = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    over = OVER / scale
    inside_shown = view.isDerivedFrom("TechDraw::DrawViewSection") or bool(getattr(view, "HardHidden", False))
    asm = next((q for q in view.Source if getattr(q, "WQType", "") == "WQAsmSection"), None)
    plane = (V(view.SectionOrigin), V(view.SectionNormal).normalize()) if view.isDerivedFrom("TechDraw::DrawViewSection") else \
        (V(asm.Direction).normalize() * asm.At, V(asm.Direction).normalize()) if asm is not None else None
    tags, n = [], 0
    done_side = []
    for src in view.Source:
        shape = src.Shape
        vmap = None
        for ax in axes_of(shape):
            k = abs(ax.d.dot(look))
            if k < 1e-6:
                if not (ax.outer or inside_shown):
                    continue
                if plane and not (ax.outer and asm is None) and abs((ax.p - plane[0]).dot(plane[1])) > 1e-4:
                    continue                            # 没剖到的孔在剖视图里看不见，不画它的轴线
                a, b = ax.p + ax.d * (ax.t0 - over), ax.p + ax.d * (ax.t1 + over)
                qa, qb = [p - look * p.dot(look) for p in (a, b)]  # 前后排着的同一条线只画一次
                if any((qa - x).Length + (qb - y).Length < 1e-4 or (qa - y).Length + (qb - x).Length < 1e-4
                       for x, y in done_side):
                    continue
                done_side.append((qa, qb))
                tags += _draw(view, a, b, scale)
                n += 1
            elif k > 1 - 1e-9:
                if vmap is None:
                    vmap = modelitems.ViewMap(view, shape)
                if any((w - ax.d * w.dot(ax.d)).Length < 1e-4 for w in (V(q) - ax.p for q in getattr(view, "WQPitchCentres", []))):
                    continue                            # 分布圆上的孔：已画了分布圆和过圆心的短线，不再画十字
                seen = [r for r in ax.radii() if vmap.circle(ax.p, r) is not None]
                if not seen:
                    continue
                r = max(seen) + over
                x = V(view.XDirection)
                x.normalize()
                y = look.cross(x)
                for d in (x, y):
                    tags += _draw(view, ax.p - d * r, ax.p + d * r, scale)
                n += 1
    setattr(view, TAGS, [t for t in tags if t])
    view.Document.recompute()
    return n


def _targets():
    """选了视图（或视图里的边）就画它；什么都没选就画整张图。"""
    import FreeCADGui as Gui

    from . import cosmetic, drawing

    picked = []
    for o in Gui.Selection.getSelection():
        if o.TypeId == "TechDraw::DrawProjGroup":
            picked += list(o.Views)
        elif o.isDerivedFrom("TechDraw::DrawViewPart"):
            picked.append(o)
    if picked:
        return picked
    page = drawing.active_page()
    return cosmetic._part_views(page) if page is not None else []


class AxisCommand:
    def GetResources(self):
        return {"MenuText": tr("轴线", "Axis Lines"),
                "ToolTip": tr("给所选视图（没选就是整张图）里的轴、孔画轴线和圆的十字中心线，两端伸出 3 mm",
                              "Draw axis lines and circle centre marks in the selected views (or the whole sheet), "
                              "extending 3 mm past the outline"),
                "Pixmap": "TechDraw_2LineCenterLine"}

    def IsActive(self):
        return bool(_targets())

    def Activated(self):
        views = _targets()
        if not views:
            return 0
        doc = views[0].Document
        doc.openTransaction(tr("轴线", "Axis Lines"))
        n = sum(annotate_view(v) for v in views)
        doc.commitTransaction()
        FreeCAD.Console.PrintMessage(tr("轴线：画了 {} 处\n", "Axis Lines: {} drawn\n").format(n))
        return n
