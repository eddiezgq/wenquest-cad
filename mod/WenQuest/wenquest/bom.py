"""材料明细表 + 零件序号（细则-对标SW-2 第 4 步，对标表 6.9；SolidWorks 的“材料明细表”“自动零件序号”）。

- 明细表：从装配体读零件（App::Link 指向同一个零件的合并、数量自动数），按 GB/T 10609.2 明细栏的格式画在
  标题栏正上方：序号、代号、名称、数量、材料、质量（单件、总计）、备注；序号从下往上排。
  列宽 8 / 40 / 44 / 8 / 38 / 10 / 12 / 20（合计 180，和标题栏同宽），行高 7——照 GB/T 10609.2-2009 的常用格式，
  标准原文在线拿不到，等 Eddie 核（见细则偏差）。
- 零件序号：给视图里每种零件放一个序号气泡，号码就是明细表的行号；指引线起点在零件的投影中心。
- 联动：装配改了（加 / 删零件、改数量），“更新明细表与序号”重算；打开工程图时约 3 秒对一次。
重量只在材料库写了密度时算（同标题栏，不估）。
"""

import json
from xml.sax.saxutils import escape

import FreeCAD

from . import custprops, drawing, gbsheets
from .i18n import tr

V = FreeCAD.Vector
COLS = [("序号", 8), ("代号", 40), ("名称", 44), ("数量", 8), ("材料", 38), ("单件", 10), ("总计", 12), ("备注", 20)]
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


def rows_of(asm):
    """明细表的行（按零件第一次出现的顺序）：dict(no, key, code, name, qty, material, unit, total, note)。"""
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
            inst[key] = o
            shapes[key] = target
            conf[key] = cfg
        count[key] += 1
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
            code, name = std_code, std_rest  # 国标明细栏没有“规格”栏，配置名写在名称后
        rows.append({"no": i + 1, "key": key, "code": code, "name": name, "qty": count[key],
                     "material": mat or "", "unit": unit, "total": total, "note": "", "instance": inst[key].Name})
    return rows


# ---------------------------------------------------------------- 画明细表
def _fit(text, width, size=3.5):
    n = max(len(text), 1)
    return min(size, (width - 1.0) / (n * 0.95)) if any(ord(c) > 0x2000 for c in text) else \
        min(size, (width - 1.0) / (n * 0.6))


def bom_svg(rows):
    """明细表 SVG（宽 180）。表头在最下面，序号 1 紧挨表头、往上排。返回 (svg, 宽, 高)。"""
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
            cx, cy + fs * 0.36, fs, FONT, escape(t))

    for i, (name, cw) in enumerate(COLS):
        if i in (5, 6):
            out.append(text(name, xs[i] + cw / 2, hy + HEAD * 0.25, cw))
        else:
            out.append(text(name, xs[i] + cw / 2, hy + HEAD / 2, cw))
    out.append(text("质量", wx + ww / 2, hy + HEAD * 0.75, ww))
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
    """标题栏左上角在图纸上的位置（图纸 mm，y 向上）。不是问渠国标模板返回 None。"""
    try:
        fname = page.Template.Template
    except Exception:
        return None
    import os

    base = os.path.basename(fname)
    for s in gbsheets.SIZES:
        for land in (True, False):
            for bind in (False, True):
                if gbsheets.name(s, land, bind) == base:
                    g = gbsheets.geometry(s, land, bind)
                    tx, ty, tw, th = g["titleblock"]
                    return tx, g["height"] - ty
    return None


def place_bom(page, asm=None):
    """在标题栏上方放（或更新）明细表。返回 (符号, 行)。"""
    doc = page.Document
    asm = asm or assembly_of(doc)
    if asm is None:
        return None, []
    rows = rows_of(asm)
    svg, w, h = bom_svg(rows)
    sym = None
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewSymbol" and TAG in o.PropertiesList:
            sym = o
            break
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


# ---------------------------------------------------------------- 零件序号
def _assembly_view(page, asm):
    for v in page.Views:
        views = list(v.Views) if v.TypeId == "TechDraw::DrawProjGroup" else [v]
        for x in views:
            if x.isDerivedFrom("TechDraw::DrawViewPart") and asm in (getattr(x, "Source", None) or []):
                return x
    return None


def place_balloons(page, asm=None, view=None, gap=18.0):
    """给视图里每种零件放序号气泡（已有的只改号码）。返回气泡列表。"""
    doc = page.Document
    asm = asm or assembly_of(doc)
    if asm is None:
        return []
    view = view or _assembly_view(page, asm)
    if view is None:
        return []
    rows = rows_of(asm)
    k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    proj = [view.projectPoint(v.Point) for v in asm.Shape.Vertexes]
    cx = (max(p.x for p in proj) + min(p.x for p in proj)) / 2
    cy = (max(p.y for p in proj) + min(p.y for p in proj)) / 2
    half = max(max(p.x for p in proj) - min(p.x for p in proj), max(p.y for p in proj) - min(p.y for p in proj)) / 2
    existing = {}
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewBalloon" and BALLOON_TAG in o.PropertiesList:
            existing[getattr(o, BALLOON_TAG)] = o
    out = []
    keys = set()
    # 新序号排在视图左边一列（第一角画法里左边、上边是空的：俯视图在下、左视图在右），按指引点的高低排，线不交叉
    todo = []
    for r in rows:
        keys.add(r["key"])
        b = existing.get(r["key"])
        if b is None:
            inst = doc.getObject(r["instance"])
            q = view.projectPoint(inst.Shape.BoundBox.Center)
            todo.append((r, (q.x - cx) * k, (q.y - cy) * k))  # 视图中心为原点、图纸 mm
        else:
            b.Text = str(r["no"])
            out.append(b)
    todo.sort(key=lambda x: -x[2])
    n = len(todo)
    pitch = 15.0
    for i, (r, ox, oy) in enumerate(todo):
        b = doc.addObject("TechDraw::DrawViewBalloon", "Balloon")
        b.addProperty("App::PropertyString", BALLOON_TAG, "WenQuest", "这个序号对应的明细表零件")
        setattr(b, BALLOON_TAG, r["key"])
        b.SourceView = view
        b.OriginX, b.OriginY = ox, oy
        page.addView(b)
        b.X = -(half * k + gap)
        b.Y = (n - 1) * pitch / 2 - i * pitch
        b.BubbleShape = "Circular"
        b.Text = str(r["no"])
        out.append(b)
    for key, b in existing.items():  # 零件从装配里删了：序号也删
        if key not in keys:
            doc.removeObject(b.Name)
    doc.recompute()
    return out


def signature(asm):
    return json.dumps([(r["key"], r["qty"]) for r in rows_of(asm)])


def refresh(page):
    """装配改了就重算明细表和序号（只在图上已经有问渠明细表时）。返回是否改了。"""
    sym = None
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewSymbol" and TAG in o.PropertiesList:
            sym = o
            break
    if sym is None:
        return False
    try:
        data = json.loads(getattr(sym, TAG))
    except ValueError:
        return False
    asm = page.Document.getObject(data.get("assembly", ""))
    if asm is None:
        return False
    if json.dumps([tuple(x) for x in data.get("rows", [])]) == json.dumps([(r["key"], r["qty"]) for r in rows_of(asm)]):
        return False
    place_bom(page, asm)
    if any(o.TypeId == "TechDraw::DrawViewBalloon" and BALLOON_TAG in o.PropertiesList for o in page.Views):
        place_balloons(page, asm)
    return True


# ---------------------------------------------------------------- 命令
class BomCommand:
    def GetResources(self):
        return {"MenuText": tr("材料明细表", "Bill of Materials"),
                "ToolTip": tr("在标题栏上方放装配体的明细表（GB/T 10609.2），并给视图里的零件放序号",
                              "Place the assembly's BOM above the title block (GB/T 10609.2) and balloon the parts"),
                "Pixmap": "TechDraw_SpreadsheetView"}

    def IsActive(self):
        p = drawing.active_page()
        return p is not None and assembly_of(p.Document) is not None

    def Activated(self):
        page = drawing.active_page()
        sym, rows = place_bom(page)
        balloons = place_balloons(page)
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
        out = place_balloons(page)
        drawing._refresh_page(page)
        return out
