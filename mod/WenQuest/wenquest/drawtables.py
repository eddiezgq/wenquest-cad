"""工程图里的表和自动出图（细则-对标SW-21，对标表 6.11、6.12）。

- 孔表：一个视图里所有沿视线方向的孔，按直径分组编号（A1、A2…、B1…），X / Y 从选定原点（缺省左下角）量，
  单位 mm（真实尺寸，不受视图比例影响）。
- 修订表：PDM 库（第十轮）里这个文件的修订记录：版本、说明、日期、批准人；标题栏的版本由第十轮的自动填写跟着。
- 切割清单表：第六轮已有（weldment.cut_list_to_page），工程图页也放一个按钮。
- 自动出图：选零件 → 国标 A3、三视图 + 轴测图（盘类：剖视 + 圆视图）、标准比例、总长宽高、孔标注、标题栏。确定性规则，不调 AI。
"""

import json
from xml.sax.saxutils import escape

import FreeCAD

from . import drawing, drawviews, gbsheets, isosheets
from .i18n import tr, using

V = FreeCAD.Vector
FONT = "osifont, 'Noto Sans CJK SC', sans-serif"
LW = 0.35
ROW = 7.0
HEAD = 8.0


def table_svg(heads, widths, rows, font=FONT):
    """简单表格 SVG：表头在上。返回 (svg, 宽, 高)。"""
    w = sum(widths)
    h = HEAD + ROW * len(rows)
    st = 'stroke="#000" stroke-width="{}" fill="none"'.format(LW)
    out = ['<rect x="0" y="0" width="{:g}" height="{:g}" {}/>'.format(w, h, st)]
    x = 0.0
    xs = []
    for cw in widths:
        xs.append(x)
        x += cw
    for xx in xs[1:]:
        out.append('<path d="M {:g},0 L {:g},{:g}" {}/>'.format(xx, xx, h, st))
    for r in range(len(rows) + 1):
        y = HEAD + r * ROW
        out.append('<path d="M 0,{:g} L {:g},{:g}" {}/>'.format(y, w, y, st))

    def text(t, cx, cy, width, size=3.5):
        n = max(len(t), 1)
        fs = min(size, (width - 1.0) / (n * (0.95 if any(ord(c) > 0x2000 for c in t) else 0.6)))
        return '<text x="{:.3f}" y="{:.3f}" font-size="{:.2f}" font-family="{}" text-anchor="middle">{}</text>'.format(
            cx, cy + fs * 0.36, fs, font, escape(t))

    for i, hd in enumerate(heads):
        out.append(text(hd, xs[i] + widths[i] / 2, HEAD / 2, widths[i]))
    for j, row in enumerate(rows):
        y = HEAD + j * ROW + ROW / 2
        for i, v in enumerate(row):
            if v:
                out.append(text(str(v), xs[i] + widths[i] / 2, y, widths[i]))
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}mm" height="{h:g}mm" viewBox="0 0 {w:g} {h:g}">'
           '{b}</svg>').format(w=w, h=h, b="".join(out))
    return svg, w, h


def _symbol(page, tag, name, label, svg, data, x, y):
    doc = page.Document
    sym = None
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewSymbol" and tag in o.PropertiesList:
            sym = o
            break
    if sym is None:
        sym = doc.addObject("TechDraw::DrawViewSymbol", name)
        sym.addProperty("App::PropertyString", tag, "WenQuest", label)
        page.addView(sym)
    sym.Symbol = svg
    sym.X, sym.Y = x, y
    sym.Label = label
    setattr(sym, tag, json.dumps(data, ensure_ascii=False))
    doc.recompute()
    return sym


def _num(x):
    return ("{:.3f}".format(x)).rstrip("0").rstrip(".") if abs(x) > 5e-4 else "0"


# ---------------------------------------------------------------- 孔表
def holes_in_view(view, origin=None):
    """[(标签, x, y, 直径)]：沿视线方向的孔，坐标从 origin（视图坐标 (x, y)，缺省左下角）量。"""
    shape = drawviews._source_solid(view)
    u, v, n = drawviews._axes(view.Direction, view.XDirection)
    xs = [p.Point.dot(u) for p in shape.Vertexes]
    ys = [p.Point.dot(v) for p in shape.Vertexes]
    ox, oy = origin if origin is not None else (min(xs), min(ys))
    seen = {}
    for f in shape.Faces:
        s = f.Surface
        if "Cylinder" not in s.TypeId:
            continue
        ax = V(s.Axis)
        if abs(abs(ax.dot(n)) - 1) > 1e-9:
            continue
        u0, u1, v0, v1 = f.ParameterRange
        p = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
        nn = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        c = V(s.Center)
        radial = (p - c) - ax * (p - c).dot(ax)
        if radial.dot(nn) >= 0:  # 凸出来的圆柱，不是孔
            continue
        key = (round(c.dot(u) - ox, 6), round(c.dot(v) - oy, 6), round(2 * s.Radius, 6))
        seen[key] = True
    groups = {}
    for x, y, d in seen:
        groups.setdefault(d, []).append((x, y))
    out = []
    for gi, d in enumerate(sorted(groups, reverse=True)):
        letter = chr(ord("A") + gi)
        for k, (x, y) in enumerate(sorted(groups[d], key=lambda t: (t[1], t[0])), start=1):
            out.append(("{}{}".format(letter, k), x, y, d))
    return out


def hole_table(view, origin=None):
    """在图纸上放孔表。返回 (符号, 行)。"""
    rows = holes_in_view(view, origin)
    if not rows:
        raise ValueError(tr("这个视图里没有沿视线方向的孔", "no holes along the view direction"))
    from . import techreq

    page = drawviews._page_of(view)
    first = not any("WQHoleTable" in o.PropertiesList for o in page.Views)
    g = gbsheets.geometry_of(page)
    left = max(20.0, g["frame"][0] + 5.0) if g else 20.0
    table = [(t, _num(x), _num(y), "⌀" + _num(d)) for t, x, y, d in rows]
    with using(gbsheets.page_lang(page)):
        heads = [tr("孔号", "Tag"), "X", "Y", tr("尺寸", "Size")]
        font = tr(FONT, isosheets.FONT)
    svg, w, h = table_svg(heads, [15, 25, 25, 30], table, font)
    px, py = drawviews._page_xy(view)
    sym = _symbol(page, "WQHoleTable", "HoleTable", tr("孔表", "Hole Table"), svg,
                  {"view": view.Name, "rows": rows}, left + w / 2, 20 + h / 2 if py > 80 else py + 60)
    if first:
        techreq.clear_of(page, sym)
    return sym, rows


# ---------------------------------------------------------------- 修订表
def revisions(doc):
    """PDM 里这个文件的修订记录：[(版本, 说明, 日期, 批准人)]。不在库里返回 []。"""
    fn = getattr(doc, "FileName", "")
    if not fn:
        return []
    from . import pdm

    root = pdm.find_vault(fn)
    if not root:
        return []
    v = pdm.Vault(root)
    if not v.has(fn):
        return []
    rec = v.record(fn)
    return [(r["revision"], r.get("comment", ""), r.get("time", "")[:10], r.get("user", ""))
            for r in rec.get("revisions", [])]


def revision_table(page):
    rows = revisions(page.Document)
    try:
        w, h = float(page.Template.Width), float(page.Template.Height)
    except Exception:
        w, h = 420.0, 297.0
    with using(gbsheets.page_lang(page)):
        heads = [tr("版本", "Rev"), tr("说明", "Description"), tr("日期", "Date"), tr("批准", "Approved")]
        font = tr(FONT, isosheets.FONT)
    svg, tw, th = table_svg(heads,
                            [15, 60, 25, 20], rows, font)
    sym = _symbol(page, "WQRevisionTable", "RevisionTable", tr("修订表", "Revision Table"), svg,
                  {"rows": rows}, w - 15 - tw / 2, h - 15 - th / 2)
    drawing.autofill_title_block(page)
    return sym, rows


# ---------------------------------------------------------------- 自动出图
def _views_of(grp):
    out = {}
    for v in grp.Views:
        out[v.Type] = v
    return out


def _vertices(view):
    pts, i = [], 0
    while True:
        try:
            pts.append(view.getVertexByIndex(i).Point)
        except Exception:
            break
        i += 1
    return pts


def _edges(view):
    es, i = [], 0
    while True:
        try:
            es.append(view.getEdgeByIndex(i))
        except Exception:
            break
        i += 1
    return es


def _extreme_dim(page, view, typ):
    from . import autotol, modelitems

    pts = _vertices(view)
    key = (lambda p: p.x) if typ == "DistanceX" else (lambda p: p.y)
    # 图上的“顶点”里还混着圆弧的圆心，常在零件外面：只用线的端点（Ø42 的轴铣了键槽，总高标成过 63.08）
    ends = {(round(q.Point.x, 3), round(q.Point.y, 3)) for e in _edges(view) for q in e.Vertexes}
    real = [i for i, p in enumerate(pts) if (round(p.x, 3), round(p.y, 3)) in ends]
    if len(real) < 2:
        return None
    i1 = min(real, key=lambda i: key(pts[i]))
    i2 = max(real, key=lambda i: key(pts[i]))
    if abs(key(pts[i1]) - key(pts[i2])) < 1e-9:
        return None
    reach = [key(p) for e in _edges(view) for p in autotol._points(e, 17)]
    if reach and max(reach) - min(reach) > key(pts[i2]) - key(pts[i1]) + 1e-3:
        return None                                     # 圆的最外边没有顶点：量到的是里面的点，不是总尺寸（Ø156 的盘标成过 140）
    return modelitems._dimension(page.Document, page, view, typ,
                                 [(view, "Vertex{}".format(i1)), (view, "Vertex{}".format(i2))])


def _center_lines(view):
    """顺着视线的孔各画十字中心线（GB/T 4458.1）；同轴的只按最大的画一个"""
    from . import partdraw

    if view is None:
        return
    n = V(view.Direction)
    n.normalize()
    big = {}
    for f in drawviews._source_solid(view).Faces:
        s = f.Surface
        if "Cylinder" not in s.TypeId or abs(abs(V(s.Axis).dot(n)) - 1) > 1e-9:
            continue
        u0, u1, v0, v1 = f.ParameterRange
        p, c, ax = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2), V(s.Center), V(s.Axis)
        if ((p - c) - ax * (p - c).dot(ax)).dot(f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)) >= 0:
            continue                                    # 凸出来的圆角、圆柱，不是孔
        foot = c - n * c.dot(n)
        k = tuple(round(q, 3) for q in foot)
        if k not in big or s.Radius > big[k][1]:
            big[k] = (c, s.Radius)
    for c, r in big.values():
        partdraw.center_cross(view, c, r)


def _three_views(page, obj):
    """三视图 + 轴测图：{视图类型: 视图}"""
    doc = page.Document
    grp = drawing.standard_3_view(page, [obj])
    if grp is None:
        raise ValueError(tr("放不了视图", "cannot place views"))
    doc.recompute()
    views = _views_of(grp)
    # 轴测图单独放在图纸右上（标题栏上方）：放进投影组的话，国标第一角里“右上轴测”的位置在主视图左下，
    # 常常出了图纸（帮助第二版录屏时发现）
    iso = doc.addObject("TechDraw::DrawViewPart", "Isometric")
    page.addView(iso)
    iso.Source = [obj]
    iso.Direction = FreeCAD.Vector(1, -1, 1)
    iso.XDirection = FreeCAD.Vector(1, 1, 0)
    iso.ScaleType = "Custom"
    iso.Scale = grp.Scale
    try:
        w, h = float(page.Template.Width), float(page.Template.Height)
    except Exception:
        w, h = 420.0, 297.0
    iso.X, iso.Y = 0.80 * w, 0.72 * h
    iso.Label = tr("轴测图", "Isometric")
    doc.recompute()
    views["FrontTopRight"] = iso
    return views


def auto_drawing(obj):
    """零件 → 一张 A3 工程图（中文界面国标、英文界面 ISO）。盘、套出剖视加圆视图，带台阶孔的板、块左视图换剖视（autoviews.py），轴出主视图加移出断面（shaftviews.py）。
    返回 (图纸, {视图类型: 视图}, [尺寸])。"""
    from . import arrange, autotol, autotolcmd, autoviews, axislines, cosmetic, holepos, modelitems, newdoc, shaftviews

    drawviews.watch()
    doc = obj.Document
    _d, page = newdoc.new_drawing(doc=doc)
    part = autotol.read(obj.Shape, autotolcmd.threads_of(obj), autotolcmd._screw)
    if part["kind"] == "shaft":                           # 轴：主视图 + 移出断面（第 36 轮）
        views, dims = shaftviews.draw(page, obj, part)
        doc.recompute()
        modelitems._nudge(dims)
        cosmetic.annotate_page(page)
        drawing.autofill_title_block(page)
        doc.recompute()
        arrange.arrange(page)
        iso = shaftviews.add_iso(page, obj, part)
        if iso is not None:
            views["FrontTopRight"] = iso
        doc.recompute()
        return page, views, dims
    disc = part["kind"] == "disc"
    step = autoviews.block_cut(part) if part["kind"] == "block" else None
    views = autoviews.disc_views(page, obj, part) if disc else _three_views(page, obj)
    if step is not None:
        autoviews.block_section(page, views, obj, step)
    for v in views.values():  # 消隐线在后台算：等视图有了边再标尺寸
        cosmetic._geometry_ready(v, 10)
    dims, said = [], set()                                # said：剖视图上标过的直径，圆视图里不再标
    if disc:
        dims += autoviews.disc_dims(page, views["Section"], part, obj)
        dims += autoviews.round_dims(page, views["Round"], part, obj)
        facing = [views["Round"], views["Section"]]
    else:
        front, top = views.get("Front"), views.get("Top")
        for v, types in ((front, ("DistanceX", "DistanceY")), (top, ("DistanceY",))):
            dims += [d for d in (_extreme_dim(page, v, t) for t in types if v is not None) if d]
        dims = holepos.round_part(dims, part)
        facing = [views[k] for k in ("Top", "Front", "Left", "Right") if views.get(k) is not None]      # 孔朝哪边，就在正对着的视图里标
        if step is not None:
            got, said = autoviews.step_dims(page, views["Section"], part, step, obj)
            dims += got
    skip = said | ({round(c["d"], 6) for c in part["cyls"] if c["hole"]} - {round(g["d"], 6) for g in part["groups"]} if disc else set())
    for v in facing:
        done = set(skip)
        for i, e in enumerate(_edges(v)):
            c = e.Curve
            if not (hasattr(c, "Radius") and e.Closed) or round(2 * c.Radius, 6) in done:
                continue
            try:
                dims.append(drawviews.hole_callout(v, "Edge{}".format(i)))
                done.add(round(2 * c.Radius, 6))
            except Exception:
                pass
    dims += holepos.add(page, facing, obj, autotolcmd.threads_of(obj), autotolcmd._screw)
    doc.recompute()
    modelitems._nudge(dims)  # 新建的尺寸让图纸窗口按属性位置画（同模型项目）
    for v in facing if not disc else []:
        _center_lines(v)
    for v in [views["Round"], views["Section"]] if disc else [views["Section"]] if step else []:
        axislines.annotate_view(v)                        # 后加的线、点排在后面，前面的边号不变
    cosmetic.annotate_page(page)
    drawing.autofill_title_block(page)
    doc.recompute()
    arrange.arrange(page)   # 尺寸新建出来都在视图中心，不排开就全叠在一起（每晚“真用一遍”12-26 抓到）
    doc.recompute()
    return page, views, dims


# ---------------------------------------------------------------- 命令
class HoleTableCommand:
    def GetResources(self):
        return {"MenuText": tr("孔表", "Hole Table"),
                "ToolTip": tr("选一个视图：列出孔的编号、X、Y、直径（原点左下角）",
                              "Select a view: list holes with tag, X, Y and size (origin at lower left)")}

    def IsActive(self):
        return drawviews._selected_view() is not None

    def Activated(self):
        return hole_table(drawviews._selected_view())


class RevisionTableCommand:
    def GetResources(self):
        return {"MenuText": tr("修订表", "Revision Table"),
                "ToolTip": tr("从 PDM 的修订记录出修订表，标题栏版本跟着", "Revision table from the PDM history")}

    def IsActive(self):
        return drawing.active_page() is not None

    def Activated(self):
        return revision_table(drawing.active_page())


class AutoDrawingCommand:
    def GetResources(self):
        return {"MenuText": tr("自动出图", "Auto Drawing"),
                "ToolTip": tr("选零件：出 A3（中文界面国标、英文界面 ISO）图：盘类剖视加圆视图，轴类主视图加断面，别的三视图，带尺寸、孔标注、标题栏",
                              "Select a part: ISO A3 sheet, section and end view for discs, front view with cross-sections for shafts, three views otherwise, with dimensions and hole callouts")}

    def _obj(self):
        import FreeCADGui as Gui

        for s in Gui.Selection.getSelectionEx("", 0):
            o = s.Object
            for name in (s.SubElementNames[0] if s.SubElementNames else "").split("."):       # 装配里点中的：顺着路径找到零件
                q = o.getObject(name) if name and hasattr(o, "getObject") else None
                if q is None or o.TypeId == "PartDesign::Body":
                    break
                o = q
            t = o.getLinkedObject(True) if hasattr(o, "getLinkedObject") else o                # 装配里的是链接，图要画原来的零件
            if "Assembly" in t.TypeId or t.TypeId == "App::Part":
                continue
            if hasattr(t, "Shape") and t.Shape.Solids:
                return t
        return None

    def IsActive(self):
        return self._obj() is not None

    def Activated(self):
        from . import autotolcmd, drawcheck

        out = auto_drawing(self._obj())

        def check():
            found = drawcheck.check(out[0])
            if found:                                   # 还缺的（材料、未注公差）当场列出来
                drawcheck.show(out[0], found)

        if autotolcmd.part_of(out[0]) is None:
            check()
        else:                                           # 接着把公差一次标完（第 34 轮）；取消就只列缺什么
            autotolcmd.ask(out[0], check)
        return out
