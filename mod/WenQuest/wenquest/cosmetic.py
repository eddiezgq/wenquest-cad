"""装饰螺纹线（细则-对标SW-4 第 6 步，对标表 3.10；SolidWorks 的“装饰螺纹线”）。

零件里选圆柱（外螺纹）或孔（内螺纹）的一条圆边，标螺纹规格和长度，存成一个问渠对象（不改实体）：
- 三维里画出螺纹范围：外螺纹画小径、内螺纹画大径（两端各一个圆 + 四条母线），细线。
- 出工程图时（问渠“标准三视图”放好后，或点“装饰螺纹线进工程图”）按机械制图通行画法自动加线：
  侧视图：外螺纹小径、内螺纹大径画细实线，螺纹终止线画粗实线（到大径）；
  端视图：外螺纹小径、内螺纹大径画约 3/4 圈的细实线圆。
  画法按 GB/T 4459.1-1995 的规定画法（openstd 不给看原文，依据公开教材：广东工业大学《画法几何与机械制图》
  第 7 章课件 courses.gdut.edu.cn/mod/resource/view.php?id=49154——外螺纹大径粗实线、小径细实线，端视小径约 3/4 圈
  细实线圆弧、倒角圆省略；内螺纹剖开时大径细实线、小径粗实线，端视大径约 3/4 圈；螺纹终止线粗实线），
  线宽 0.25 / 0.5 mm（粗细 1:2，GB/T 4457.4 的 0.5 组）。没做：内螺纹不剖时画虚线、螺尾 30° 细线、旋合部分按外螺纹画。
规格用 ISO 普通螺纹表（thread.sizes），尺寸由基本牙型公式算（thread.basic）。
"""

import math

import FreeCAD

from . import thread as _thread
from .i18n import tr
from .fcapi import global_placement, is_geo

THIN, THICK = 0.25, 0.5
TAGS = "WQCosmeticThreadTags"


def _frame(obj):
    """(全局圆心, 全局轴向（指向实体里）, 内螺纹?, 大径, 小径)"""
    src, subs = obj.Support
    shape = src.Shape
    c, ax, r, internal = _thread.edge_frame(shape, subs[0])
    pl = global_placement(src) if is_geo(src) else FreeCAD.Placement()
    # 零件设计特征的形体在实体局部坐标里（不含实体的位置）
    body = None
    for o in src.InList:
        if o.TypeId == "PartDesign::Body":
            body = o
    if body is not None:
        pl = global_placement(body)
    d, P = _thread.parse(obj.Size)
    b = _thread.basic(d, P)
    return pl.multVec(c), pl.Rotation.multVec(ax), internal, d, b["d1"]


class CosmeticThread:
    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkSubGlobal", "Support", "Thread", tr("圆边", "Circular edge"))  # 在实体外指到实体里的特征，普通链接会报“超出范围”
        obj.addProperty("App::PropertyString", "Size", "Thread", tr("规格（ISO，如 M10x1.5）", "Size"))
        obj.addProperty("App::PropertyLength", "Length", "Thread", tr("螺纹长度", "Thread length"))
        obj.addProperty("App::PropertyBool", "Internal", "Thread", tr("内螺纹", "Internal"))
        obj.addProperty("App::PropertyString", "WQType", "WenQuest", "")
        obj.WQType = "WQCosmeticThread"
        obj.setEditorMode("Internal", 1)
        obj.setEditorMode("WQType", 1)

    def execute(self, obj):
        import Part

        c, ax, internal, d, d1 = _frame(obj)
        obj.Internal = internal
        r = (d if internal else d1) / 2
        L = float(obj.Length)
        u = ax.cross(FreeCAD.Vector(0, 0, 1) if abs(ax.z) < 0.9 else FreeCAD.Vector(1, 0, 0)).normalize()
        v = ax.cross(u)
        edges = [Part.makeCircle(r, c, ax), Part.makeCircle(r, c + ax * L, ax)]
        for k in range(4):
            a = k * math.pi / 2
            p = c + u * (r * math.cos(a)) + v * (r * math.sin(a))
            edges.append(Part.makeLine(p, p + ax * L))
        obj.Shape = Part.makeCompound(edges)

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderCosmeticThread:
    def __init__(self, vobj):
        vobj.Proxy = self
        vobj.LineWidth = 1.0
        vobj.LineColor = (0.15, 0.35, 0.75)

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        try:
            import FreeCADGui as Gui

            return Gui.Command.get("TechDraw_ExtensionThreadBoltSide").getInfo().get("pixmap", "") or ""
        except Exception:
            return ""

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make(feature, edge, size=None, length=10.0):
    """在零件设计特征 feature 的圆边 edge 上加装饰螺纹线。size 不给就按直径挑 ISO 粗牙。"""
    doc = feature.Document
    _c, _ax, r, internal = _thread.edge_frame(feature.Shape, edge)
    obj = doc.addObject("Part::FeaturePython", "CosmeticThread")
    CosmeticThread(obj)
    obj.Support = (feature, [edge])
    obj.Size = size or _thread.default_size(r, internal)
    obj.Length = length
    obj.Label = tr("装饰螺纹线 ", "Cosmetic thread ") + obj.Size
    if FreeCAD.GuiUp:
        ViewProviderCosmeticThread(obj.ViewObject)
    doc.recompute()
    return obj


def threads_of(doc):
    return [o for o in doc.Objects if getattr(o, "WQType", "") == "WQCosmeticThread"]


def hole_threads(view):
    """孔向导做的螺纹孔（没单独画装饰螺纹）：[(孔口圆心, 轴向（往里）, 长度, 大径, 要不要画终止线)]，全局坐标。
    阵列出来的孔也算：零件里同轴向、同底孔直径的孔都是。同直径里混着光孔的不画（分不清，不猜）。"""
    from . import drawviews

    V = FreeCAD.Vector
    out = []
    for s in getattr(view, "Source", []) or []:
        t = s.getLinkedObject(True) if hasattr(s, "getLinkedObject") else s
        if t.TypeId != "PartDesign::Body":
            continue
        holes = [f for f in t.Group if f.TypeId == "PartDesign::Hole" and not getattr(f, "ModelThread", False)]
        for f in holes:
            size = drawviews.thread_size(f)
            if not size or any(abs(float(g.Diameter) - float(f.Diameter)) < 1e-6 and drawviews.thread_size(g) != size for g in holes):
                continue
            if any(abs(float(g.Diameter) - float(f.Diameter)) < 1e-6 for g in holes[:holes.index(f)]):
                continue                                # 前面那个同规格的孔已经把它们都算进去了
            d = float(size[1:].split("-")[0].split("x")[0])
            n = global_placement(f.Profile[0]).Rotation.multVec(V(0, 0, 1))
            plane = global_placement(f.Profile[0]).Base.dot(n)
            shape = drawviews._source_shape([s])
            whole = str(getattr(f, "ThreadDepthType", "Hole Depth")) == "Hole Depth"
            for g in shape.Faces:
                q = g.Surface
                if "Cylinder" not in q.TypeId or abs(q.Radius * 2 - float(f.Diameter)) > 1e-6 or abs(abs(V(q.Axis).dot(n)) - 1) > 1e-9:
                    continue
                lo, hi = drawviews._extent_exact(g, n)
                top = abs(hi - plane) <= abs(lo - plane)    # 靠草图那一头是孔口
                c = V(q.Center)
                c = c - n * c.dot(n) + n * (hi if top else lo)
                L = hi - lo if whole else min(hi - lo, float(f.ThreadDepth))
                ax = n * (-1 if top else 1)
                through = L > hi - lo - 1e-6 and drawviews._open(shape, c + ax * L, ax, drawviews._extent(shape, ax)[1])
                out.append((c, ax, L, d, not through))
    return out


def _bodies_in(view):
    out = set()
    for s in getattr(view, "Source", []) or []:
        t = s.getLinkedObject(True) if hasattr(s, "getLinkedObject") else s
        out.add(t.Name)
        for o in getattr(t, "OutListRecursive", []):
            out.add(o.Name)
    return out


def _part_views(page):
    out = []
    for v in page.Views:
        if v.TypeId == "TechDraw::DrawProjGroup":
            out += [x for x in v.Views if x.isDerivedFrom("TechDraw::DrawViewPart")]
        elif v.isDerivedFrom("TechDraw::DrawViewPart"):
            out.append(v)
    return out


def _geometry_ready(view, sec=6.0):
    """消隐线在后台线程里算：等视图有了可见边（最多 sec 秒）。"""
    from .modelitems import _wait

    for _ in range(int(sec / 0.1)):
        try:
            if view.getVisibleEdges():
                return True
        except Exception:
            pass
        _wait(0.1)
    return False


def annotate_view(view, threads):
    """在一个视图上画装饰螺纹线，返回新加的线的标签。先删掉上次问渠画的。"""
    if not _geometry_ready(view):
        return []
    if TAGS not in view.PropertiesList:
        view.addProperty("App::PropertyStringList", TAGS, "WenQuest", tr("问渠画的螺纹线", "WenQuest thread lines"))
        view.setEditorMode(TAGS, 2)
    for t in getattr(view, TAGS):
        try:
            view.removeCosmeticEdge(t)
        except Exception:
            pass
    tags = []
    dview = FreeCAD.Vector(view.Direction).normalize()
    inside = _bodies_in(view)
    for th in threads:
        src = th.Support[0]
        if src.Name not in inside:
            continue
        c, ax, internal, d, d1 = _frame(th)
        L = float(th.Length)
        r_thin = (d if internal else d1) / 2
        k = ax.dot(dview)
        if abs(k) < 1e-6:  # 侧视：两条细实线 + 粗实线的终止线
            perp = dview.cross(ax).normalize()
            for s in (1, -1):
                p = c + perp * (s * r_thin)
                tags.append(view.makeCosmeticLine3D(p, p + ax * L, 1, THIN))
            e = c + ax * L
            tags.append(view.makeCosmeticLine3D(e - perp * (d / 2), e + perp * (d / 2), 1, THICK))
        elif abs(abs(k) - 1) < 1e-6:  # 端视：约 3/4 圈细实线圆
            tags.append(view.makeCosmeticCircleArc3d(c, r_thin, 0.0, 270.0, 1, THIN))
    sect = view.isDerivedFrom("TechDraw::DrawViewSection")
    for c, ax, L, d, end in hole_threads(view):
        k = ax.dot(dview)
        if abs(abs(k) - 1) < 1e-6:                          # 端视：大径约 3/4 圈细实线
            if k < 0 or not end:                            # 盲孔从背面看不见
                tags.append(view.makeCosmeticCircleArc3d(c, d / 2, 0.0, 270.0, 1, THIN))
        elif abs(k) < 1e-6 and sect and abs((c - FreeCAD.Vector(view.SectionOrigin)).dot(FreeCAD.Vector(view.SectionNormal).normalize())) < 1e-4:
            perp = dview.cross(ax).normalize()               # 剖到的：大径两条细实线，不通的加终止线
            for q in (1, -1):
                p = c + perp * (q * d / 2)
                tags.append(view.makeCosmeticLine3D(p, p + ax * L, 1, THIN))
            if end:
                e = c + ax * L
                tags.append(view.makeCosmeticLine3D(e - perp * (d / 2), e + perp * (d / 2), 1, THICK))
    setattr(view, TAGS, [t for t in tags if t])
    return tags


def annotate_page(page):
    """图纸上所有零件视图都画上装饰螺纹线。返回画了几条线。"""
    doc = page.Document
    threads = threads_of(doc)
    n = 0
    views = _part_views(page)
    if not threads and not any(hole_threads(v) for v in views):
        return 0
    doc.recompute()
    for v in views:
        n += len(annotate_view(v, threads))
    doc.recompute()
    return n


class CosmeticThreadCommand:
    def GetResources(self):
        return {"MenuText": tr("装饰螺纹线", "Cosmetic Thread"),
                "ToolTip": tr("选圆柱或孔的圆边：标螺纹规格和长度（不改实体），出工程图时自动画螺纹线",
                              "Mark a thread on a circular edge; drawings get thread lines automatically")}

    def _pick(self):
        import FreeCADGui as Gui

        for s in Gui.Selection.getSelectionEx():
            for n in s.SubElementNames:
                if n.startswith("Edge"):
                    return s.Object, n
        return None

    def IsActive(self):
        return self._pick() is not None

    def Activated(self):
        from . import pdfeature

        obj, edge = self._pick()
        vals = pdfeature.ASK["numbers"](tr("装饰螺纹线", "Cosmetic Thread"),
                                        [(tr("长度", "Length"), 10.0, "mm", 0.001, 1e4)])
        if vals:
            make(obj, edge, None, vals[0])


class ThreadsToDrawingCommand:
    def GetResources(self):
        return {"MenuText": tr("装饰螺纹线进工程图", "Cosmetic Threads to Drawing"),
                "ToolTip": tr("在当前图纸的各视图上画出零件里的装饰螺纹线（侧视两条细线 + 终止线，端视 3/4 圈）",
                              "Draw the part's cosmetic threads on the views of this sheet")}

    def IsActive(self):
        from .drawing import active_page

        return active_page() is not None

    def Activated(self):
        from .drawing import active_page

        annotate_page(active_page())
