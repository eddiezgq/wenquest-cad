"""国标图纸模板（细则 1.10）：A0–A4 × 横 / 竖 × 留装订边 / 不留装订边 = 20 张 SVG（FreeCAD 工程图模板）。

幅面、图框按 GB/T 14689-2008：
- 幅面 B×L：A0 841×1189，A1 594×841，A2 420×594，A3 297×420，A4 210×297
- 留装订边：装订边 a = 25，其余三边 c（A0–A2 为 10，A3、A4 为 5）
- 不留装订边：四边 e（A0、A1 为 20，A2–A4 为 10）
- 图框粗实线，纸边细实线；四边中点画对中符号（粗实线，从纸边伸进图框 5 mm）
标题栏：右下角，外框 180 × 56（GB/T 10609.1-2008）；格子是问渠的简化排法（不是标准附录 A 的全部格子），
可填字段用 FreeCAD 的 freecad:editable，图名、比例、设计人、日期、单位名称、张次由 FreeCAD 自动填。

运行本文件重新生成：python -m wenquest.gbsheets <输出目录>
"""

import os
import sys
from xml.sax.saxutils import escape

SIZES = {"A0": (841, 1189), "A1": (594, 841), "A2": (420, 594), "A3": (297, 420), "A4": (210, 297)}
A = 25
C = {"A0": 10, "A1": 10, "A2": 10, "A3": 5, "A4": 5}
E = {"A0": 20, "A1": 20, "A2": 10, "A3": 10, "A4": 10}
TB_W, TB_H = 180, 56
THICK, THIN = 0.7, 0.35
CENTER_IN = 5  # 对中符号伸进图框的长度
FONT = "FangSong, 'FangSong_GB2312', SimSun, 'Noto Serif CJK SC', serif"
NS = "https://www.freecad.org/wiki/index.php?title=Svg_Namespace"


def name(size, landscape, binding):
    return "GB_{}_{}_{}.svg".format(size, "Landscape" if landscape else "Portrait", "Binding" if binding else "NoBinding")


def all_names():
    return [name(s, l, b) for s in SIZES for l in (True, False) for b in (False, True)]


def geometry(size, landscape, binding):
    """纸宽、纸高、图框（左、上、右、下边距）、标题栏位置。单位 mm，原点左上。"""
    b, l = SIZES[size]
    w, h = (l, b) if landscape else (b, l)
    if binding:
        m = {"left": A, "top": C[size], "right": C[size], "bottom": C[size]}
    else:
        m = {"left": E[size], "top": E[size], "right": E[size], "bottom": E[size]}
    frame = (m["left"], m["top"], w - m["left"] - m["right"], h - m["top"] - m["bottom"])
    fx, fy, fw, fh = frame
    tb = (fx + fw - TB_W, fy + fh - TB_H, TB_W, TB_H)
    return {"width": w, "height": h, "margins": m, "frame": frame, "titleblock": tb}


# 标题栏简化排法：列宽（左 → 右）与行高（上 → 下），单位 mm
_COLS = [12, 28, 20, 25, 25, 70]   # 签字区：标签 | 签名 | 年月日；其他区：两列；名称及代号区（合计 180）


def _cells():
    """标题栏里每个格子：(标签, 字段名, autofill, x, y, w, h[, 画框])，相对标题栏左上角；画框缺省是。"""
    x0 = 0
    cols = []
    for wdt in _COLS:
        cols.append(x0)
        x0 += wdt
    sign = [("设计", "designer", "author", "designer_date", "date"),
            ("审核", "checker", None, "checker_date", None),
            ("工艺", "process", None, "process_date", None),
            ("标准化", "standardization", None, "standardization_date", None),
            ("批准", "approver", None, "approver_date", None)]
    cells = []
    # 签字区（左 60 mm，下面 5 行；上面 2 行留给更改记录）
    cells.append(("标记  处数  更改文件号  签名  年月日", None, None, 0, 0, 60, 16))
    for i, (lab, f1, a1, f2, a2) in enumerate(sign):
        y = 16 + i * 8
        cells.append((lab, None, None, 0, y, _COLS[0], 8))
        cells.append(("", f1, a1, cols[1], y, _COLS[1], 8))
        cells.append(("", f2, a2, cols[2], y, _COLS[2], 8))
    # 其他区（中 50 mm）
    mx = cols[3]
    cells.append(("材料", None, None, mx, 0, 25, 8))
    cells.append(("", "material", None, mx + 25, 0, 25, 8))
    cells.append(("", "material_mark", None, mx, 8, 50, 16))
    cells.append(("阶段标记", None, None, mx, 24, 25, 8))
    cells.append(("", "stage", None, mx + 25, 24, 25, 8))
    cells.append(("重量", None, None, mx, 32, 25, 8))
    cells.append(("", "weight", None, mx + 25, 32, 25, 8))
    cells.append(("比例", None, None, mx, 40, 25, 8))
    cells.append(("", "scale", "scale", mx + 25, 40, 25, 8))
    # “共 n 张 第 m 张”排在一格里（12-03 Eddie 本机截图：原来写成“共 张 第 张 | 0 / 1”）
    cells.append(("", None, None, mx, 48, 50, 8))
    cells.append(("共", None, None, mx, 48, 8, 8, False))
    cells.append(("", "sheet_count", "page_count", mx + 8, 48, 10, 8, False))
    cells.append(("张", None, None, mx + 18, 48, 7, 8, False))
    cells.append(("第", None, None, mx + 25, 48, 7, 8, False))
    cells.append(("", "sheet_number", "page_number", mx + 32, 48, 10, 8, False))
    cells.append(("张", None, None, mx + 42, 48, 8, 8, False))
    # 名称及代号区（右 70 mm）
    rx = cols[5]
    rw = _COLS[5]
    cells.append(("", "company", "organization", rx, 0, rw, 16))
    cells.append(("", "title", "title", rx, 16, rw, 20))
    cells.append(("", "drawing_number", None, rx, 36, rw, 20))
    return cells


def svg(size, landscape, binding):
    g = geometry(size, landscape, binding)
    w, h = g["width"], g["height"]
    fx, fy, fw, fh = g["frame"]
    tx, ty, tw, th = g["titleblock"]
    out = []
    a = out.append
    a('<?xml version="1.0" encoding="UTF-8" standalone="no"?>')
    a('<svg xmlns="http://www.w3.org/2000/svg" xmlns:freecad="{ns}" width="{w}mm" height="{h}mm" '
      'viewBox="0 0 {w} {h}" version="1.1">'.format(ns=NS, w=w, h=h))
    a('  <title>{}</title>'.format(escape("GB/T 14689 {} {} {}".format(
        size, "横放" if landscape else "竖放", "留装订边" if binding else "不留装订边"))))
    a('  <desc>问渠 CAD 国标图纸：幅面、图框按 GB/T 14689-2008；标题栏外框 180×56 按 GB/T 10609.1-2008，'
      '格子为问渠简化排法。由 wenquest/gbsheets.py 生成。</desc>')
    a('  <rect id="sheet_edge" x="0" y="0" width="{}" height="{}" style="fill:none;stroke:#000;stroke-width:{}"/>'
      .format(w, h, THIN))
    a('  <rect id="frame" x="{}" y="{}" width="{}" height="{}" style="fill:none;stroke:#000;stroke-width:{}"/>'
      .format(fx, fy, fw, fh, THICK))
    cx, cy = w / 2, h / 2
    a('  <g id="centering_marks" style="fill:none;stroke:#000;stroke-width:{}">'.format(THICK))
    a('    <path id="center_top" d="M {cx:g},0 V {y:g}"/>'.format(cx=cx, y=fy + CENTER_IN))
    a('    <path id="center_bottom" d="M {cx:g},{h:g} V {y:g}"/>'.format(cx=cx, h=h, y=fy + fh - CENTER_IN))
    a('    <path id="center_left" d="M 0,{cy:g} H {x:g}"/>'.format(cy=cy, x=fx + CENTER_IN))
    a('    <path id="center_right" d="M {w:g},{cy:g} H {x:g}"/>'.format(w=w, cy=cy, x=fx + fw - CENTER_IN))
    a('  </g>')
    a('  <g id="titleblock" transform="translate({:g},{:g})" style="font-family:{};fill:#000">'.format(tx, ty, FONT))
    a('    <rect id="titleblock_frame" x="0" y="0" width="{}" height="{}" style="fill:none;stroke:#000;stroke-width:{}"/>'
      .format(tw, th, THICK))
    for cell in _cells():
        lab, field, auto, x, y, cw, ch = cell[:7]
        border = cell[7] if len(cell) > 7 else True
        if border:
            a('    <rect x="{:g}" y="{:g}" width="{:g}" height="{:g}" style="fill:none;stroke:#000;stroke-width:{}"/>'
              .format(x, y, cw, ch, THIN))
        if lab:
            a('    <text x="{:g}" y="{:g}" style="font-size:3.5px;text-anchor:middle">{}</text>'
              .format(x + cw / 2, y + ch / 2 + 1.2, escape(lab)))
        if field:
            big = field in ("title", "drawing_number", "company")
            fs = 5 if big else 3.5
            auto_attr = ' freecad:autofill="{}"'.format(auto) if auto else ""
            a('    <text id="{f}" x="{x:g}" y="{y:g}" freecad:editable="{f}"{au} '
              'style="font-size:{fs}px;text-anchor:middle"><tspan> </tspan></text>'
              .format(f=field, x=x + cw / 2, y=y + ch / 2 + fs * 0.35, au=auto_attr, fs=fs))
    a('  </g>')
    a('</svg>')
    return "\n".join(out) + "\n"


def write_all(outdir):
    os.makedirs(outdir, exist_ok=True)
    for s in SIZES:
        for land in (True, False):
            for bind in (False, True):
                with open(os.path.join(outdir, name(s, land, bind)), "w", encoding="utf-8", newline="\n") as f:
                    f.write(svg(s, land, bind))
    return all_names()


TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Resources", "templates", "GB")
DEFAULT = name("A3", True, False)


def path(fname=DEFAULT):
    return os.path.join(TEMPLATE_DIR, fname)


if __name__ == "__main__":
    print("\n".join(write_all(sys.argv[1] if len(sys.argv) > 1 else TEMPLATE_DIR)))
