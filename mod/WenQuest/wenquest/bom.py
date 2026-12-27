"""材料明细表 + 零件序号（细则-对标SW-2 第 4 步，对标表 6.9；SolidWorks 的“材料明细表”“自动零件序号”）。

- 明细表：从装配体读零件（App::Link 指向同一个零件的合并、数量自动数），按 GB/T 10609.2 明细栏的格式画在
  标题栏正上方：序号、代号、名称、数量、材料、质量（单件、总计）、备注；序号从下往上排。
  列宽 8 / 40 / 44 / 8 / 38 / 10 / 12 / 20（合计 180，和标题栏同宽），行高 7——照 GB/T 10609.2-2009 的常用格式，
  标准原文在线拿不到，等 Eddie 核（见细则偏差）。
- 零件序号（细则-对标SW-27 第 9 项）：给视图里每种零件放一个序号气泡，沿视图外框顺时针 1、2、3……，排成横行竖列，
  指引线两两不交叉；指引点落在零件看得见的地方。明细表的行跟着序号重排（没放序号时按装配次序）。
- 联动：装配改了（加 / 删零件、改数量），“更新明细表与序号”重算；打开工程图时约 3 秒对一次。
重量只在材料库写了密度时算（同标题栏，不估）。
"""

import json
from xml.sax.saxutils import escape

import FreeCAD

from . import custprops, drawing, gbsheets
from .i18n import tr, using

V = FreeCAD.Vector
COLS = [("序号", 8), ("代号", 40), ("名称", 44), ("数量", 8), ("材料", 38), ("单件", 10), ("总计", 12), ("备注", 20)]
# ISO 图（英文）用的栏名，栏的意思照 ISO 7573：件号、代号、名称、数量、材料、质量、备注；英文名称长，名称栏放宽，总宽还是 180
COLS_EN = [("Item", 8), ("Part number", 32), ("Description", 58), ("Qty", 8), ("Material", 32), ("Unit", 10), ("Total", 12), ("Remarks", 20)]
ROW = 7.0
HEAD = 14.0  # 表头两行：上半格单件、总计，下半格“质量”一整格（GB/T 10609.2-2009 图 A.1）
LW = 0.35
FONT = "osifont, 'Noto Sans CJK SC', sans-serif"
TAG = "WQBom"  # 明细表符号上记着装配体名和每行的零件
BALLOON_TAG = "WQBomKey"


# ---------------------------------------------------------------- 读装配
def assembly_of(doc):
    for o in doc.Objects:
        if o.TypeId == "Assembly::AssemblyObject":
            return o
    return None


def _instances(container):
    """装配体里的零件实例：(实例对象, 零件对象)。子装配展开。"""
    out = []
    for o in getattr(container, "Group", []):
        if o.TypeId.startswith("Assembly::Joint") or o.TypeId == "Assembly::JointGroup":
            continue
        target = o.getLinkedObject(True) if hasattr(o, "getLinkedObject") else o
        if target is None:
            continue
        if target.TypeId in ("Assembly::AssemblyObject", "App::Part") and target is not o:
            out += _instances(target)
        elif target.TypeId in ("Assembly::AssemblyObject", "App::Part"):
            out += _instances(o)
        elif hasattr(target, "Shape") and not target.Shape.isNull():
            out.append((o, target))
    return out


def part_name(obj):
    std = standard_name(obj)
    if std:
        return std
    return obj.Document.Label if obj.Label in ("Body", "实体", "Assembly", "装配体", "装配") else obj.Label


def split_standard(text):
    """“深沟球轴承 6201 GB/T 276-2013” → ("GB/T 276-2013", "深沟球轴承 6201")；“ISO 4027 M4×16” → ("ISO 4027", "M4×16")。"""
    import re

    m = re.search(r"\b(GB/T|GB|ISO|DIN|JB/T)\s*[0-9][0-9.]*(?:-[0-9]{4})?", text or "")
    if not m:
        return "", text or ""
    rest = (text[:m.start()] + text[m.end():]).replace("（）", "").strip()
    return m.group(0), " ".join(rest.split())


def standard_name(obj):
    """标准件的规格名（问渠标准件库插入时记的，如“深沟球轴承 6201 GB/T 276-2013”）；不是标准件返回空。
    同一规格插了几颗是几个对象：明细表按这个名字合并、数量相加（平缝机实战卡点 17）。"""
    v = getattr(obj, "WQStandardPart", "")
    return v.strip() if isinstance(v, str) else ""


def _library(part):
    """AI 工作台放零件时写在件上的资料（FapModel、FapName、FapMassKg、FapMaterial、FapVendor）；没有的不给。"""
    out = {}
    for key, prop in (("code", "FapModel"), ("name", "FapName"), ("material", "FapMaterial"), ("note", "FapVendor"), ("mass", "FapMassKg")):
        v = getattr(part, prop, "")
        if isinstance(v, str) and v.strip():
            out[key] = tr(*NAMES[v]) if key == "name" and v in NAMES else v.strip()
    if "mass" in out:
        try:
            out["mass"] = float(out["mass"])
        except ValueError:
            del out["mass"]
    if "note" in out:                                           # 备注栏窄：厂家只写头两个词
        out["note"] = " ".join(out["note"].replace(",", " ").split()[:2])
    return out


NAMES = {"伺服电机": ("伺服电机", "Servo motor"), "减速器": ("减速器", "Reducer"),
         "驱动器": ("驱动器", "Servo drive"), "轴承": ("轴承", "Bearing")}


def rows_of(asm, first=()):
    """明细表的行（按 first 给的零件次序，其余按零件第一次出现的顺序）：dict(no, key, code, name, qty, material, unit, total, note)。"""
    from . import configs

    order, count, inst, shapes, conf = [], {}, {}, {}, {}
    for o, target in _instances(asm):
        # 实例用了配置（各自带参数）：链接指向副本，原件在 LinkCopyOnChangeSource；按“原件 + 配置”分行
        part = configs.source_of(o) if o.TypeId == "App::Link" else target
        cfg = configs.config_of_link(o) if o.TypeId == "App::Link" else None
        std = standard_name(part)
        key = ("std#" + std) if std and not cfg else "{}#{}".format(part.Document.Name, part.Name) + ("#" + cfg if cfg else "")
        if key not in count:
            order.append((key, part))
            count[key] = 0
            inst[key] = []
            shapes[key] = target
            conf[key] = cfg
        count[key] += 1
        inst[key].append(o.Name)
    if first:                                    # 序号沿视图顺时针排过：行照那个次序，新加的零件排在最后
        rank = {k: i for i, k in enumerate(first)}
        order.sort(key=lambda t: rank.get(t[0], len(rank)))
    rows = []
    for i, (key, part) in enumerate(order):
        code = ""
        for p in drawing.NUMBER_PROPS:
            v = getattr(part, p, None)
            if isinstance(v, str) and v.strip():
                code = v.strip()
                break
        cp = custprops.get(part)                # 自定义属性（细则-对标SW-16，4.4）优先
        code = cp.get("PartNumber", code)
        mat, rho = drawing.material_of(part)
        unit = total = ""
        if mat and rho:
            try:
                kg = shapes[key].Shape.Volume * rho  # 用实例自己的形体（不同配置重量不同）
                unit = "{:.4g}".format(kg)
                total = "{:.4g}".format(kg * count[key])
            except Exception:
                pass
        name = cp.get("Description", part_name(part)) + (" " + conf[key] if conf[key] else "")
        std_code, std_rest = split_standard(standard_name(part))
        if std_code and not code and "Description" not in cp:   # 国标明细栏：标准件的代号栏写标准号，名称栏写名称和规格
            from . import stdparts

            full = stdparts.gb_name(std_code)     # 国标紧固件：名称写全（内六角锥端紧定螺钉 M4×16）
            code, name = std_code, (full + " " + stdparts.shown_name(std_rest)).strip()  # 国标明细栏没有“规格”栏，配置名写在名称后
        lib = _library(part)                                    # 从 AI 工作台零件库放进来的：型号、名称、重量、材料照库里写
        code = code or lib.get("code", "")
        if lib.get("name") and "Description" not in cp:
            name = lib["name"]
        mat = mat or lib.get("material")
        if not unit and lib.get("mass"):
            unit, total = "{:.4g}".format(lib["mass"]), "{:.4g}".format(lib["mass"] * count[key])
        rows.append({"no": i + 1, "key": key, "code": code, "name": name, "qty": count[key],
                     "material": mat or "", "unit": unit, "total": total, "note": lib.get("note", ""), "instance": inst[key][0], "instances": inst[key]})
    return rows


# ---------------------------------------------------------------- 画明细表
def _fit(text, width, size=3.5):
    n = max(len(text), 1)
    return min(size, (width - 1.0) / (n * 0.95)) if any(ord(c) > 0x2000 for c in text) else \
        min(size, (width - 1.0) / (n * 0.6))


def columns():
    """栏名和列宽，按图纸语言。"""
    return tr(COLS, COLS_EN)


def bom_svg(rows):
    """明细表 SVG（宽 180）。表头在最下面，序号 1 紧挨表头、往上排。返回 (svg, 宽, 高)。"""
    from . import isosheets

    COLS = columns()
    font = tr(FONT, isosheets.FONT)               # 英文图用工程字体，不套中文字体
    w = sum(c[1] for c in COLS)
    h = HEAD + ROW * len(rows)
    xs, x = [], 0.0
    for _name, cw in COLS:
        xs.append(x)
        x += cw
    st = 'stroke="#000" stroke-width="{}" fill="none"'.format(LW)
    out = ['<rect x="0" y="0" width="{:g}" height="{:g}" {}/>'.format(w, h, st)]
    hy = len(rows) * ROW
    for i, x in enumerate(xs[1:], 1):
        if i == 6:  # 单件、总计之间：数据行和表头上半格有线，下半格“质量”一整格不画
            out.append('<path d="M {:g},0 L {:g},{:g}" {}/>'.format(x, x, hy + HEAD / 2, st))
        else:
            out.append('<path d="M {:g},0 L {:g},{:g}" {}/>'.format(x, x, h, st))
    for r in range(len(rows) + 1):
        y = r * ROW
        out.append('<path d="M 0,{:g} L {:g},{:g}" {}/>'.format(y, w, y, st))
    # 表头：“质量”一格横跨单件、总计（在下半格）
    wx = xs[5]
    ww = COLS[5][1] + COLS[6][1]
    out.append('<path d="M {:g},{:g} L {:g},{:g}" {}/>'.format(wx, hy + HEAD / 2, wx + ww, hy + HEAD / 2, st))

    def text(t, cx, cy, width, size=3.5):
        fs = _fit(t, width, size)
        return '<text x="{:.3f}" y="{:.3f}" font-size="{:.2f}" font-family="{}" text-anchor="middle">{}</text>'.format(
            cx, cy + fs * 0.36, fs, font, escape(t))

    for i, (name, cw) in enumerate(COLS):
        if i in (5, 6):
            out.append(text(name, xs[i] + cw / 2, hy + HEAD * 0.25, cw))
        else:
            out.append(text(name, xs[i] + cw / 2, hy + HEAD / 2, cw))
    out.append(text(tr("质量", "Mass (kg)"), wx + ww / 2, hy + HEAD * 0.75, ww))
    for j, row in enumerate(rows):
        y = hy - (j + 1) * ROW + ROW / 2  # 第 1 行紧挨表头
        vals = [str(row["no"]), row["code"], row["name"], str(row["qty"]), row["material"], row["unit"],
                row["total"], row["note"]]
        for i, v in enumerate(vals):
            if v:
                out.append(text(v, xs[i] + COLS[i][1] / 2, y, COLS[i][1]))
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}mm" height="{h:g}mm" viewBox="0 0 {w:g} {h:g}">'
           '{b}</svg>').format(w=w, h=h, b="".join(out))
    return svg, w, h


def _titleblock_top(page):
    """标题栏左上角在图纸上的位置（图纸 mm，y 向上）。不是问渠的模板返回 None。"""
    g = gbsheets.geometry_of(page)
    if g is None:
        return None
    tx, ty, _tw, _th = g["titleblock"]
    return tx, g["height"] - ty


def bom_symbol(page):
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewSymbol" and TAG in o.PropertiesList:
            return o
    return None


def saved_order(page):
    """上次排好的零件次序（明细表符号上记着）；没有明细表时看序号气泡的号码。"""
    sym = bom_symbol(page)
    if sym is not None:
        try:
            return [k for k, _q in json.loads(getattr(sym, TAG)).get("rows", [])]
        except (ValueError, TypeError):
            pass
    bs = [o for o in page.Views if o.TypeId == "TechDraw::DrawViewBalloon" and BALLOON_TAG in o.PropertiesList]
    return [getattr(o, BALLOON_TAG) for o in sorted(bs, key=lambda o: int(o.Text) if o.Text.isdigit() else 9999)]


def place_bom(page, asm=None, order=None):
    """在标题栏上方放（或更新）明细表。返回 (符号, 行)。"""
    doc = page.Document
    asm = asm or assembly_of(doc)
    if asm is None:
        return None, []
    with using(gbsheets.page_lang(page)):          # 栏名、标准件名跟着图纸的语言
        rows = rows_of(asm, saved_order(page) if order is None else order)
        svg, w, h = bom_svg(rows)
    sym = bom_symbol(page)
    if sym is None:
        sym = doc.addObject("TechDraw::DrawViewSymbol", "BOM")
        sym.addProperty("App::PropertyString", TAG, "WenQuest", "问渠明细表：装配体与各行零件（JSON）")
        page.addView(sym)
    sym.Symbol = svg
    top = _titleblock_top(page)
    if top is not None:
        x, y = top
        sym.X, sym.Y = x + w / 2, y + h / 2
    setattr(sym, TAG, json.dumps({"assembly": asm.Name, "rows": [(r["key"], r["qty"]) for r in rows]},
                                 ensure_ascii=False))
    doc.recompute()
    return sym, rows


def _ink(view):
    """视图里图线的两端（图纸坐标）。"""
    from . import gdt

    k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    (vx, vy), out, i = gdt._view_xy(view), [], 0
    while True:
        try:
            e = view.getEdgeByIndex(i)
        except Exception:
            return out
        if e is None:
            return out
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        ps = [a, b] if e.Curve.TypeId == "Part::GeomLine" else e.discretize(25)      # 圆不能只看两个端点
        out += [((p.x * k + vx, p.y * k + vy), (q.x * k + vx, q.y * k + vy)) for p, q in zip(ps, ps[1:])]
        i += 1


def clear_view(page, asm, margin=5.0):
    """明细表盖住了装配视图：把视图往上挪到刚好让开（细则-对标SW-29）。挪了返回 True；上面放不下就不挪、在报告区说一声，返回 False；
    没盖住返回 None。只在第一次放明细表时用，用户排过的位置不动。"""
    from . import arrange, cosmetic

    sym, view = bom_symbol(page), _assembly_view(page, asm)
    if sym is None or view is None:
        return None
    views = [v for v in cosmetic._part_views(page) if v == view or any(q == asm or getattr(q, "Assembly", None) == asm for q in v.Source or [])]
    for v in views:                                                # 端视图和剖视图对着放：一起挪
        cosmetic._geometry_ready(v)
    boxes = [b for o, b in arrange.text_boxes(page) if o == sym]
    ink = [q for v in views for q in _ink(v)]
    if not boxes or not ink:
        return None
    x0, y0, x1, y1 = boxes[0]
    hit = lambda up, left=0.0: any(arrange._through(((a[0] - left, a[1] + up), (b[0] - left, b[1] + up)), (x0 - margin, 0.0, x1, y1 + margin)) for a, b in ink)
    if not any(arrange._through(s, boxes[0]) for s in ink):
        return None
    room = float(page.PageHeight) - 15.0 - max(p[1] for s in ink for p in s)
    up = next((u for u in range(1, int(max(room, 0)) + 1) if not hit(float(u))), None)
    left = None
    if up is None:                                                 # 上面没地方：往左
        room = min(p[0] for s in ink for p in s) - 30.0
        left = next((u for u in range(1, int(max(room, 0)) + 1) if not hit(0.0, float(u))), None)
    if up is None and left is None:
        FreeCAD.Console.PrintWarning(tr("明细表盖住了视图，上面也放不下：请改小视图比例或换视图方向\n",
                                        "The parts list covers the view and there is no room above: use a smaller scale or another direction\n"))
        return False
    moved = set()
    for v in views:
        top = next((o for o in v.InList if o.TypeId == "TechDraw::DrawProjGroup"), v)       # 投影组整组一起挪
        if top.Name not in moved:
            moved.add(top.Name)
            top.X, top.Y = float(top.X) - (left or 0), float(top.Y) + (up or 0)
    page.Document.recompute()
    return True


# ---------------------------------------------------------------- 零件序号
def _picked_view(asm):
    """选中的装配视图或装配剖视：序号标在它上面"""
    try:
        import FreeCADGui as Gui

        for o in Gui.Selection.getSelection():
            if o.isDerivedFrom("TechDraw::DrawViewPart") and any(s == asm or getattr(s, "Assembly", None) == asm for s in o.Source):
                return o
    except Exception:
        pass
    return None


def _assembly_view(page, asm):
    b = next((o for o in page.Views if o.TypeId == "TechDraw::DrawViewBalloon" and BALLOON_TAG in o.PropertiesList), None)
    want = _picked_view(asm) or (b.SourceView if b is not None else None)      # 已经标在哪个视图上，补新的也标在那里
    for v in page.Views:
        views = list(v.Views) if v.TypeId == "TechDraw::DrawProjGroup" else [v]
        for x in views:
            if want is not None and x == want:
                return x
    for v in page.Views:
        views = list(v.Views) if v.TypeId == "TechDraw::DrawProjGroup" else [v]
        for x in views:
            if x.isDerivedFrom("TechDraw::DrawViewPart") and asm in (getattr(x, "Source", None) or []):
                return x
    return None


PITCH = 16.0        # 序号之间的距离（图纸 mm）
MAX_FACES = 8


def _blocked(p, n, far, solids):
    """从 p 朝观察者看出去，有没有被挡住。"""
    import Part

    seg = None
    for sh, lo_hi, bb in solids:
        if not (bb.XMin - 1e-6 <= p.x + abs(n.x) * far and bb.XMax + 1e-6 >= p.x - abs(n.x) * far
                and bb.YMin - 1e-6 <= p.y + abs(n.y) * far and bb.YMax + 1e-6 >= p.y - abs(n.y) * far
                and bb.ZMin - 1e-6 <= p.z + abs(n.z) * far and bb.ZMax + 1e-6 >= p.z - abs(n.z) * far):
            continue
        if lo_hi <= p.dot(n) + 1e-6:
            continue
        if seg is None:
            seg = Part.makeLine(p + n * 1e-3, p + n * far)
        if sh.distToShape(seg)[0] < 1e-7:
            return True
    return False


def visible_point(shape, n, solids):
    """零件上朝观察者、没被挡住的一点（大的面先试，先试面的中间）；全被挡住就给包围盒中心。"""
    return _seen(shape, n, solids) or shape.BoundBox.Center


def _seen(shape, n, solids):
    """同上；全被挡住返回 None。"""
    far = 1e4
    for f in sorted(shape.Faces, key=lambda x: -x.Area)[:MAX_FACES]:
        u0, u1, v0, v1 = f.ParameterRange
        for a, b in ((.5, .5), (.25, .5), (.75, .5), (.5, .25), (.5, .75), (.1, .5), (.9, .5), (0.25, .1), (.75, .9), (.75, .1)):
            u, v = u0 + (u1 - u0) * a, v0 + (v1 - v0) * b
            try:
                if not f.isPartOfDomain(u, v) or f.normalAt(u, v).dot(n) < 0.2:
                    continue
                p = f.valueAt(u, v)
            except Exception:
                continue
            if not _blocked(p, n, far, solids):
                return p
    return None


def _cross(a, b, c, d):
    """线段 ab 和 cd 交叉？（端点碰上也算）"""
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    s1, s2, s3, s4 = side(a, b, c), side(a, b, d), side(c, d, a), side(c, d, b)
    return s1 * s2 <= 0 and s3 * s4 <= 0 and not (s1 == s2 == s3 == s4 == 0)


def slots(w, h, n, sides=("left", "top", "right", "bottom"), gap=18.0):
    """视图外框（半宽 w、半高 h）外面的序号位置，从左边最下面起顺时针。每边居中排，位置不够就往两头加。"""
    def line(half, m):
        m = max(m, int(2 * half // PITCH) + 1)
        return [(i - (m - 1) / 2) * PITCH for i in range(m)]

    per = -(-n // max(len(sides), 1))
    out = []
    if "left" in sides:
        out += [(-w - gap, y) for y in line(h, per)]
    if "top" in sides:
        out += [(x, h + gap) for x in line(w, per)]
    if "right" in sides:
        out += [(w + gap, -y) for y in line(h, per)]
    if "bottom" in sides:
        out += [(-x, -h - gap) for x in line(w, per)]
    return out


def assign(points, places):
    """每个指引点配一个位置，总长尽量短。交换或挪到空位能缩短就换，直到不能再短——两条交叉的线交换位置一定变短，
    所以结束时没有交叉。返回每个点的位置序号。"""
    def d(i, s):
        return ((points[i][0] - places[s][0]) ** 2 + (points[i][1] - places[s][1]) ** 2) ** 0.5

    got, free = [], set(range(len(places)))
    for i in range(len(points)):
        s = min(free, key=lambda s_: (d(i, s_), s_))
        got.append(s)
        free.discard(s)
    better = True
    while better:
        better = False
        for i in range(len(points)):
            for s in sorted(free):
                if d(i, s) < d(i, got[i]) - 1e-6:
                    free.add(got[i])
                    free.discard(s)
                    got[i] = s
                    better = True
            for j in range(i + 1, len(points)):
                if d(i, got[j]) + d(j, got[i]) < d(i, got[i]) + d(j, got[j]) - 1e-6:
                    got[i], got[j] = got[j], got[i]
                    better = True
    return got


BUBBLE = 7.5        # 序号圆圈的半径，留一点余量（图纸 mm）


def _free_slots(page, view, w, h, n, gap, used):
    """视图外框四周能放序号的位置：不出图框、不压别的视图、明细表、标题栏和已有的序号。不够就再往外一圈。"""
    from . import drawviews, removedsection

    x, y = drawviews._page_xy(view)
    W, H = float(page.PageWidth), float(page.PageHeight)
    busy = [b[1:] for b in removedsection._view_boxes(page, view)]
    top = _titleblock_top(page)
    if top is not None:
        sym = bom_symbol(page)
        rise = 2 * (float(sym.Y) - top[1]) if sym is not None else 0.0
        busy.append((top[0], 0.0, W, top[1] + rise))

    def ok(s):
        px, py = x + s[0], y + s[1]
        if px < 25 + BUBBLE or py < 10 + BUBBLE or px > W - 10 - BUBBLE or py > H - 10 - BUBBLE:
            return False
        if any(l - BUBBLE < px < r + BUBBLE and b - BUBBLE < py < t + BUBBLE for l, b, r, t in busy):
            return False
        return all((s[0] - u[0]) ** 2 + (s[1] - u[1]) ** 2 > (PITCH - 1) ** 2 for u in used)

    out = []
    for ring in range(6):
        out += [s for s in slots(w, h, n, gap=gap + ring * PITCH) if ok(s)]
        if len(out) >= n:
            return out
    return out + [(-w - gap - 6 * PITCH, (n / 2 - k) * PITCH) for k in range(n)]      # 图纸太满：放左边，让用户自己拖


def place_balloons(page, asm=None, view=None, gap=18.0, relayout=False):
    """给视图里每种零件放序号气泡。第一次放（或 relayout）沿外框顺时针排、定号，明细表跟着重排；
    已经放过的只改号码、补新零件，用户拖过的位置不动。返回气泡列表。"""
    from . import drawviews

    doc = page.Document
    asm = asm or assembly_of(doc)
    if asm is None:
        return []
    view = view or _assembly_view(page, asm)
    if view is None:
        return []
    k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    sec = next((s for s in view.Source if getattr(s, "WQType", "") == "WQAsmSection"), None)      # 序号标在剖视图上
    proj = [view.projectPoint(v.Point) for v in (sec or asm).Shape.Vertexes]
    x0, x1 = min(p.x for p in proj), max(p.x for p in proj)
    y0, y1 = min(p.y for p in proj), max(p.y for p in proj)
    cx, cy, w, h = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 * k, (y1 - y0) / 2 * k
    existing = {}
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewBalloon" and BALLOON_TAG in o.PropertiesList:
            existing[getattr(o, BALLOON_TAG)] = o
    if relayout:
        for b in existing.values():
            doc.removeObject(b.Name)
        existing = {}
    rows = rows_of(asm, saved_order(page))
    todo = [r for r in rows if r["key"] not in existing]
    n = drawviews._axes(view.Direction, view.XDirection)[2]
    solids = []
    cut = {}
    if todo and sec is not None:
        from . import asmsection

        for o, _part, sh, done in asmsection.pieces(asm, V(sec.Direction), sec.At, set(sec.Uncut)):
            solids.append((sh, drawviews._extent(sh, n)[1], sh.BoundBox))
            fs = asmsection.cut_faces(sh, n, sec.At) if done else []
            cut[o.Name] = (sh, drawviews._inner_point(max(fs, key=lambda f: f.Area)) if fs else None)
    elif todo:
        for o, _t in _instances(asm):
            if not o.Shape.isNull():
                solids.append((o.Shape, drawviews._extent(o.Shape, n)[1], o.Shape.BoundBox))
    pts = []
    for r in todo:
        same = [doc.getObject(x) for x in r["instances"]]  # 同一种零件有几个：指看得见的那个，都看不见才指第一个
        if sec is not None:                              # 剖到的指剖面上，不剖的指看得见的面
            got_ = [cut[o.Name] for o in same if o.Name in cut]
            p = next((p for _s, p in got_ if p is not None), None) or next((p for p in (_seen(s_, n, solids) for s_, _p in got_) if p is not None), None)
        else:
            p = next((p for p in (_seen(o.Shape, n, solids) for o in same) if p is not None), None)
        q = view.projectPoint(p if p is not None else same[0].Shape.BoundBox.Center)
        pts.append(((q.x - cx) * k, (q.y - cy) * k))        # 视图中心为原点、图纸 mm（写进序号时要除回视图比例）
    free = _free_slots(page, view, w, h, len(todo), gap, [(float(b.X) * k, float(b.Y) * k) for b in existing.values()]) if todo else []
    got = assign(pts, free)
    if not existing and todo:                               # 从左上角起顺时针定号，明细表跟着重排
        clock = sorted(range(len(todo)), key=lambda i: _clock(free[got[i]], w, h))
        order = [todo[i]["key"] for i in clock]
        if bom_symbol(page) is not None:
            _s, rows = place_bom(page, asm, order)
        else:
            rows = rows_of(asm, order)
    number = {r["key"]: str(r["no"]) for r in rows}
    out = []
    for key, b in existing.items():
        if key in number:
            b.Text = number[key]
            out.append(b)
        else:                                               # 零件从装配里删了：序号也删
            doc.removeObject(b.Name)
    for r, p, s in zip(todo, pts, got):
        b = doc.addObject("TechDraw::DrawViewBalloon", "Balloon")
        b.addProperty("App::PropertyString", BALLOON_TAG, "WenQuest", "这个序号对应的明细表零件")
        setattr(b, BALLOON_TAG, r["key"])
        b.SourceView = view
        b.OriginX, b.OriginY = p[0] / k, p[1] / k
        page.addView(b)
        b.X, b.Y = free[s][0] / k, free[s][1] / k
        b.BubbleShape = "Circular"
        b.Text = number[r["key"]]
        out.append(b)
    doc.recompute()
    return sorted(out, key=lambda b: int(b.Text))


def _clock(p, w, h):
    """从左上角起的顺时针角度（0–2π）。"""
    import math

    start = math.atan2(h or 1.0, -(w or 1.0))
    return (start - math.atan2(p[1], p[0])) % (2 * math.pi)


def signature(asm):
    return json.dumps([(r["key"], r["qty"]) for r in rows_of(asm)])


def refresh(page):
    """装配改了就重算明细表和序号（只在图上已经有问渠明细表时）。返回是否改了。"""
    sym = bom_symbol(page)
    if sym is None:
        return False
    try:
        data = json.loads(getattr(sym, TAG))
    except ValueError:
        return False
    asm = page.Document.getObject(data.get("assembly", ""))
    if asm is None:
        return False
    if json.dumps([tuple(x) for x in data.get("rows", [])]) == json.dumps(
            [(r["key"], r["qty"]) for r in rows_of(asm, saved_order(page))]):
        return False
    place_bom(page, asm)
    if any(o.TypeId == "TechDraw::DrawViewBalloon" and BALLOON_TAG in o.PropertiesList for o in page.Views):
        place_balloons(page, asm)
    return True


# ---------------------------------------------------------------- 命令
class BomCommand:
    def GetResources(self):
        return {"MenuText": tr("材料明细表", "Bill of Materials"),
                "ToolTip": tr("在标题栏上方放装配体的明细表（国标图 GB/T 10609.2，ISO 图英文栏名），并给视图里的零件放序号",
                              "Place the assembly's BOM above the title block (ISO 7573 fields; GB/T 10609.2 on GB sheets) and balloon the parts"),
                "Pixmap": "TechDraw_SpreadsheetView"}

    def IsActive(self):
        p = drawing.active_page()
        return p is not None and assembly_of(p.Document) is not None

    def Activated(self):
        page = drawing.active_page()
        first = bom_symbol(page) is None
        sym, rows = place_bom(page)
        if first:
            clear_view(page, assembly_of(page.Document))
        balloons = place_balloons(page)
        rows = rows_of(assembly_of(page.Document), saved_order(page))
        drawing._refresh_page(page)
        return sym, rows, balloons


class AutoBalloonCommand:
    def GetResources(self):
        return {"MenuText": tr("自动零件序号", "AutoBalloon"),
                "ToolTip": tr("给装配体视图里每种零件放序号，号码与明细表一致", "Balloon every part, numbered as in the BOM"),
                "Pixmap": "TechDraw_Balloon"}

    def IsActive(self):
        return BomCommand().IsActive()

    def Activated(self):
        page = drawing.active_page()
        out = place_balloons(page, relayout=True)      # 再点一次：重新排
        drawing._refresh_page(page)
        return out
