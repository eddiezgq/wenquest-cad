"""ISO 图纸模板（细则-对标SW-31 第八节）：英文图用。A0–A3 横放、A4 竖放，第一角 / 第三角各一套，共 10 张 SVG。

幅面、图框按 ISO 5457:1999（照等同采用的 IS 10711:2001，law.resource.org 公开）：
- 左边 20、其余 10；图框 0.7；对中符号 0.7，从分区边框起、伸进图框 10；A4 只能竖放，A0–A3 只能横放
- 分区每格 50，从对中线往两边排，余下的归角上；字高 3.5，不用 I、O；A4 只标上边和右边；图幅代号写在下边框右角
标题栏按 ISO 7200:2004（照等同采用的 IS 11665:2010）：宽 180；必填的 8 项都有——所有者、编号、发布日期、张号、名称、批准人、设计人、文件类型。
标准只规定有哪些字段和总宽，格子怎么分由各家定。比例、投影符号、材料、质量标准上放在标题栏外面，这里排在标题栏上面一行。
字段名和国标模板（gbsheets）一样，自动填写、PDM、AI 出图两种图纸通用。

运行本文件重新生成：python -m wenquest.isosheets <输出目录>
"""

import os
import sys
from xml.sax.saxutils import escape

from .gbsheets import NS, SIZES, THICK, THIN

LEFT, OTHER = 20, 10
GRID = 5          # 分区边框的宽度（标准没给数，照 FreeCAD 自带的 ISO 模板）
CENTER_IN = 10
FIELD = 50.0
TB_W, TB_H = 180, 48
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
FONT = "osifont, Arial, sans-serif"
TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Resources", "templates", "ISO")


def name(size, third=False):
    return "ISO_{}_{}_{}.svg".format(size, "Portrait" if size == "A4" else "Landscape", "ThirdAngle" if third else "FirstAngle")


DEFAULT = name("A3")


def all_names():
    return [name(s, t) for s in SIZES for t in (False, True)]


def geometry(size):
    b, l = SIZES[size]
    w, h = (b, l) if size == "A4" else (l, b)
    frame = (LEFT, OTHER, w - LEFT - OTHER, h - 2 * OTHER)
    tb = (LEFT + frame[2] - TB_W, OTHER + frame[3] - TB_H, TB_W, TB_H)
    return {"width": w, "height": h, "margins": {"left": LEFT, "top": OTHER, "right": OTHER, "bottom": OTHER},
            "frame": frame, "titleblock": tb}


# (标签, 字段, autofill, x, y, 宽, 高, 字号)，相对标题栏左上角。字段是 None 的格子只印字或画符号
TITLE_W = 84                                       # 名称那一格的宽
CELLS = [
    ("Material", "material", None, 0, 0, 62, 12, 3.5),
    ("Mass (kg)", "weight", None, 62, 0, 22, 12, 3.5),
    ("Scale", "scale", "scale", 84, 0, 20, 12, 3.5),
    ("Paper size", None, None, 104, 0, 16, 12, 3.5),
    ("Dimensions in", None, None, 120, 0, 26, 12, 3.5),
    ("Projection", None, None, 146, 0, 34, 12, 3.5),
    ("Created by", "designer", "author", 0, 12, 34, 12, 3.0),
    ("Date", "designer_date", "date", 34, 12, 20, 12, 2.8),
    ("Checked by", "checker", None, 54, 12, 30, 12, 3.0),
    ("Date", "checker_date", None, 84, 12, 20, 12, 2.8),
    ("Approved by", "approver", None, 104, 12, 34, 12, 3.0),
    ("Date of issue", "approver_date", None, 138, 12, 22, 12, 2.8),
    ("Status", "stage", None, 160, 12, 20, 12, 3.0),
    ("Legal owner", "company", "organization", 0, 24, 54, 24, 3.5),
    ("Title", "title", "title", 54, 24, TITLE_W, 12, 4.0),
    ("Document type", "document_type", None, 138, 24, 42, 12, 3.0),
    ("Drawing number", "drawing_number", None, 54, 36, 64, 12, 3.5),
    ("Rev.", "rev_mark", None, 118, 36, 14, 12, 3.5),
    ("Lang.", "language_code", None, 132, 36, 14, 12, 3.0),
    ("Sheet", None, None, 146, 36, 34, 12, 3.5),
]


def _line(d, w=THIN):
    return '<path d="{}" style="fill:none;stroke:#000;stroke-width:{}"/>'.format(d, w)


def _text(t, x, y, size, anchor="middle", extra=""):
    return '<text x="{:g}" y="{:g}" style="font-size:{:g}px;text-anchor:{}"{}>{}</text>'.format(x, y, size, anchor, extra, escape(t))


def _symbol(cx, cy, third):
    """投影符号：圆锥台小头朝左。第一角把看左端的圆放右边，第三角放左边。"""
    d, s, l = 5.6, 2.8, 5.6
    cone, ring = (cx + 1.5, cx - 6.5) if third else (cx - 7.1, cx + 6.5)     # 圆锥台左端、圆心
    x0, x1 = cone, cone + l
    dash = "stroke-dasharray:2.2,0.5,0.5,0.5"
    out = [_line("M {:g},{:g} L {:g},{:g} V {:g} L {:g},{:g} Z".format(x0, cy - s / 2, x1, cy - d / 2, cy + d / 2, x0, cy + s / 2))]
    for r in (s / 2, d / 2):
        out.append('<circle cx="{:g}" cy="{:g}" r="{:g}" style="fill:none;stroke:#000;stroke-width:{}"/>'.format(ring, cy, r, THIN))
    for p in ("M {:g},{:g} H {:g}".format(x0 - 1, cy, x1 + 1), "M {:g},{:g} H {:g}".format(ring - 3.8, cy, ring + 3.8),
              "M {:g},{:g} V {:g}".format(ring, cy - 3.8, cy + 3.8)):
        out.append('<path d="{}" style="fill:none;stroke:#000;stroke-width:0.18;{}"/>'.format(p, dash))
    return "".join(out)


def _marks(total, lo, hi):
    """分区线的位置：从中线往两边每 50 一条，角上剩下的归角格（不足半格的并进去）。返回 [lo, …, hi]。"""
    mid, ks = total / 2.0, [0.0]
    k = 1
    while mid + k * FIELD < hi - FIELD / 2:
        ks += [k * FIELD, -k * FIELD]
        k += 1
    return [lo] + [mid + v for v in sorted(ks)] + [hi]


def svg(size, third=False):
    g = geometry(size)
    w, h = g["width"], g["height"]
    fx, fy, fw, fh = g["frame"]
    tx, ty, tw, th = g["titleblock"]
    x1, y1 = fx + fw, fy + fh
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" xmlns:freecad="{}" width="{}mm" height="{}mm" viewBox="0 0 {} {}" version="1.1">'
           .format(NS, w, h, w, h),
           "  <title>ISO 5457 {} {}</title>".format(size, "third angle" if third else "first angle"),
           "  <desc>WenQuest CAD sheet: size, borders, grid and centring marks to ISO 5457:1999; title block fields to ISO 7200:2004. "
           "Generated by wenquest/isosheets.py.</desc>",
           '  <rect id="sheet_edge" x="0" y="0" width="{}" height="{}" style="fill:none;stroke:#000;stroke-width:0.1"/>'.format(w, h),
           '  <rect id="grid_border" x="{}" y="{}" width="{}" height="{}" style="fill:none;stroke:#000;stroke-width:{}"/>'
           .format(fx - GRID, fy - GRID, fw + 2 * GRID, fh + 2 * GRID, THIN),
           '  <rect id="frame" x="{}" y="{}" width="{}" height="{}" style="fill:none;stroke:#000;stroke-width:{}"/>'
           .format(fx, fy, fw, fh, THICK)]
    a = out.append
    only = size == "A4"                              # A4 只标上边、右边
    a('  <g id="grid" style="font-family:{};fill:#000">'.format(FONT))
    xs, ys = _marks(w, fx, x1), _marks(h, fy, y1)
    for i, (p, q) in enumerate(zip(xs, xs[1:])):
        for edge in ((fy - GRID,) if only else (fy - GRID, y1)):
            if i:
                a("    " + _line("M {:g},{:g} V {:g}".format(p, edge, edge + GRID)))
            a("    " + _text(str(i + 1), (p + q) / 2, edge + GRID / 2 + 1.25, 3.5))
    for i, (p, q) in enumerate(zip(ys, ys[1:])):
        for edge in ((x1,) if only else (fx - GRID, x1)):
            if i:
                a("    " + _line("M {:g},{:g} H {:g}".format(edge, p, edge + GRID)))
            a("    " + _text(LETTERS[i], edge + GRID / 2, (p + q) / 2 + 1.25, 3.5))
    a("    " + _text(size, x1 + GRID, y1 + GRID + 3.9, 3.5, "end"))
    a("  </g>")
    # A4 的标题栏占满下边，下面那条只画到图框，免得穿过格子里的字
    a('  <g id="centering_marks" style="fill:none;stroke:#000;stroke-width:{}">'.format(THICK))
    for n, d in (("top", "M {:g},{:g} V {:g}".format(w / 2, fy - GRID, fy + CENTER_IN)), ("bottom", "M {:g},{:g} V {:g}".format(w / 2, y1 + GRID, y1 if only else y1 - CENTER_IN)),
                 ("left", "M {:g},{:g} H {:g}".format(fx - GRID, h / 2, fx + CENTER_IN)), ("right", "M {:g},{:g} H {:g}".format(x1 + GRID, h / 2, x1 - CENTER_IN))):
        a('    <path id="center_{}" d="{}"/>'.format(n, d))
    a("  </g>")
    a('  <g id="trimming_marks" style="fill:#000;stroke:none">')
    for cx, sx in ((0, 1), (w, -1)):
        for cy, sy in ((0, 1), (h, -1)):
            for lw, lh in ((10, 5), (5, 10)):
                a('    <rect x="{:g}" y="{:g}" width="{}" height="{}"/>'.format(cx if sx > 0 else cx - lw, cy if sy > 0 else cy - lh, lw, lh))
    a("  </g>")
    a('  <g id="titleblock" transform="translate({:g},{:g})" style="font-family:{};fill:#000">'.format(tx, ty, FONT))
    a('    <rect id="titleblock_frame" x="0" y="0" width="{}" height="{}" style="fill:none;stroke:#000;stroke-width:{}"/>'.format(tw, th, THICK))
    a("    " + _line("M 0,12 H {}".format(TB_W), THICK))   # 下面 36 高才是标题栏，上面一行是附加数据

    def field(f, auto, x, y, fs, anchor="start"):
        a('    <text id="{f}" x="{x:g}" y="{y:g}" freecad:editable="{f}"{au} style="font-size:{fs:g}px;text-anchor:{an}"><tspan> </tspan></text>'
          .format(f=f, x=x, y=y, fs=fs, an=anchor, au=' freecad:autofill="{}"'.format(auto) if auto else ""))

    for lab, f, auto, x, y, cw, ch, fs in CELLS:
        a('    <rect x="{:g}" y="{:g}" width="{:g}" height="{:g}" style="fill:none;stroke:#000;stroke-width:{}"/>'.format(x, y, cw, ch, THIN))
        a("    " + _text(lab, x + 1, y + 2.9, 2.0, "start"))
        base = y + ch - 3.2
        if f:
            field(f, auto, x + 1.5, base, fs)
        elif lab == "Paper size":
            a("    " + _text(size, x + 1.5, base, fs, "start"))
        elif lab == "Dimensions in":
            a("    " + _text("mm", x + 1.5, base, fs, "start"))
        elif lab == "Projection":
            a("    " + _symbol(x + 20, y + 7.6, third))
        else:                                              # Sheet：第几张 / 共几张
            field("sheet_number", "page_number", x + 12, base, fs, "end")
            a("    " + _text("/", x + 14.5, base, fs))
            field("sheet_count", "page_count", x + 17, base, fs)
    a("  </g>")
    a("</svg>")
    return "\n".join(out) + "\n"


def write_all(outdir):
    os.makedirs(outdir, exist_ok=True)
    for s in SIZES:
        for third in (False, True):
            with open(os.path.join(outdir, name(s, third)), "w", encoding="utf-8", newline="\n") as f:
                f.write(svg(s, third))
    return all_names()


if __name__ == "__main__":
    print("\n".join(write_all(sys.argv[1] if len(sys.argv) > 1 else TEMPLATE_DIR)))
