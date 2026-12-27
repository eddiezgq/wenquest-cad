"""国标图纸模板（细则 1.10）：A0–A4 × 横 / 竖 × 留装订边 / 不留装订边 = 20 张 SVG（FreeCAD 工程图模板）。

幅面、图框按 GB/T 14689-2008：
- 幅面 B×L：A0 841×1189，A1 594×841，A2 420×594，A3 297×420，A4 210×297
- 留装订边：装订边 a = 25，其余三边 c（A0–A2 为 10，A3、A4 为 5）
- 不留装订边：四边 e（A0、A1 为 20，A2–A4 为 10）
- 图框粗实线，纸边细实线；四边中点画对中符号（粗实线，从纸边伸进图框 5 mm）
标题栏：右下角，外框 180 × 56（GB/T 10609.1-2008）；格子按标准附录 A 图 A.1（见 _cells 的说明），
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
FONT = "FangSong, 'FangSong_GB2312', 'WenQuest Fangsong', SimSun, 'Noto Serif CJK SC', serif"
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


# 标题栏格子：GB/T 10609.1-2008 附录 A 图 A.1（12-03 Eddie 给的标准原文，逐格核过）。
# 左 80（更改区列宽 10 10 16 16 12 16、签字区列宽 12 12 16 12 12 16，行高 7 × 8 = 56）、中 50、右 50。
# 中间其他区：材料标记 28 | 阶段标记、重量、比例的标签行 10 | 填写行 9（阶段标记 4×6.5，重量 12，比例 12）| 共 张 第 张 9。
# 右边名称及代号区：单位名称 17 | 图样名称 18 | 图样代号 12、投影符号 9（这两格合 21）。
# 图上标了 18、21、10、9、(9)，材料标记 28 和单位名称 17 是用 56 减出来的。
ROW = 7
CHANGE_COLS = [10, 10, 16, 16, 12, 16]   # 标记 处数 分区 更改文件号 签名 年、月、日
SIGN_COLS = [12, 12, 16, 12, 12, 16]     # 设计 (签名) (年月日) 标准化 (签名) (年月日)
MID_X, MID_W = 80, 50
RIGHT_X, RIGHT_W = 130, 50


def _xs(widths):
    out, x = [], 0
    for w in widths:
        out.append(x)
        x += w
    return out


def _cells():
    """标题栏里每个格子：(标签, 字段名, autofill, x, y, w, h[, 画框])，相对标题栏左上角；画框缺省是。"""
    cells = []
    cx = _xs(CHANGE_COLS)
    # 更改区：上 3 行空着填更改记录，第 4 行是表头；紧挨表头的一行（最近一次更改）可填：
    # 标记 = 修订版、更改文件号、签名、年月日（PDM 批准时自动填，细则-对标SW-10）
    rev = {0: "rev_mark", 3: "rev_doc", 4: "rev_sign", 5: "rev_date"}
    for r in range(3):
        for j, (x, w) in enumerate(zip(cx, CHANGE_COLS)):
            cells.append(("", rev.get(j) if r == 2 else None, None, x, r * ROW, w, ROW))
    for lab, x, w in zip(["标记", "处数", "分区", "更改文件号", "签名", "年、月、日"], cx, CHANGE_COLS):
        cells.append((lab, None, None, x, 3 * ROW, w, ROW))
    # 签字区：设计 / 标准化、（空）、审核、工艺 / 批准（图 A.1：审核在第 7 行）
    sx = _xs(SIGN_COLS)
    rows = [(("设计", "designer", "author", "designer_date", "date"),
             ("标准化", "standardization", None, "standardization_date", None)),
            (None, None),
            (("审核", "checker", None, "checker_date", None), None),
            (("工艺", "process", None, "process_date", None),
             ("批准", "approver", None, "approver_date", None))]
    for i, (left, right) in enumerate(rows):
        y = (4 + i) * ROW
        for half, (lab_i, f1_i, f2_i) in ((left, (0, 1, 2)), (right, (3, 4, 5))):
            if half is None:
                for j in (lab_i, f1_i, f2_i):
                    cells.append(("", None, None, sx[j], y, SIGN_COLS[j], ROW))
                continue
            lab, f1, a1, f2, a2 = half
            cells.append((lab, None, None, sx[lab_i], y, SIGN_COLS[lab_i], ROW))
            cells.append(("", f1, a1, sx[f1_i], y, SIGN_COLS[f1_i], ROW))
            cells.append(("", f2, a2, sx[f2_i], y, SIGN_COLS[f2_i], ROW))
    # 中间：材料标记 28 | 标签行 10 | 填写行 9 | 共 张 第 张 9
    mx = MID_X
    cells.append(("", "material", None, mx, 0, MID_W, 28))
    cells.append(("阶段标记", None, None, mx, 28, 26, 10))
    cells.append(("重量", None, None, mx + 26, 28, 12, 10))
    cells.append(("比例", None, None, mx + 38, 28, 12, 10))
    for k in range(4):
        cells.append(("", "stage" if k == 0 else "stage{}".format(k + 1), None, mx + k * 6.5, 38, 6.5, 9))
    cells.append(("", "weight", None, mx + 26, 38, 12, 9))
    cells.append(("", "scale", "scale", mx + 38, 38, 12, 9))
    cells.append(("", None, None, mx, 47, MID_W, 9))
    cells.append(("共", None, None, mx, 47, 8, 9, False))
    cells.append(("", "sheet_count", "page_count", mx + 8, 47, 10, 9, False))
    cells.append(("张", None, None, mx + 18, 47, 7, 9, False))
    cells.append(("第", None, None, mx + 25, 47, 7, 9, False))
    cells.append(("", "sheet_number", "page_number", mx + 32, 47, 10, 9, False))
    cells.append(("张", None, None, mx + 42, 47, 8, 9, False))
    # 右边：单位名称 17、图样名称 18、图样代号 12、投影符号 9（第一角画法按 4.2.3.6 可省略，格子留着）
    rx = RIGHT_X
    cells.append(("", "company", "organization", rx, 0, RIGHT_W, 17))
    cells.append(("", "title", "title", rx, 17, RIGHT_W, 18))
    cells.append(("", "drawing_number", None, rx, 35, RIGHT_W, 12))
    cells.append(("", None, None, rx, 47, RIGHT_W, 9))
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
      '格子按标准附录 A 图 A.1。由 wenquest/gbsheets.py 生成。</desc>')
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
            fs = min(3.5, (cw - 1.0) / max(len(lab), 1))  # 窄格子（更改文件号 16 mm）字小一号
            a('    <text x="{:g}" y="{:g}" style="font-size:{:g}px;text-anchor:middle">{}</text>'
              .format(x + cw / 2, y + ch / 2 + fs * 0.35, round(fs, 2), escape(lab)))
        if field:
            big = field in ("title", "company")
            fs = 5 if big or field == "material" else 3.5 if field in ("weight", "scale") else (2.5 if cw <= 16 else 3.5)  # 签字区的日期格 16 mm 放不下 3.5 号的 2026-12-03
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


def default_name():
    """新图缺省用哪张：中文界面国标 A3，英文界面 ISO A3（细则-对标SW-31 第八节：一张图一个标准、一种语言）。"""
    from . import i18n, isosheets

    return DEFAULT if i18n.lang() == "zh" else isosheets.DEFAULT


def path(fname=None):
    """模板文件的位置；不给名字时按界面语言取缺省的。"""
    from . import isosheets

    fname = fname or default_name()
    return os.path.join(isosheets.TEMPLATE_DIR if fname.startswith("ISO_") else TEMPLATE_DIR, fname)


def geometry_of(page):
    """图纸用的是问渠的模板（国标或 ISO）时，返回它的图框、标题栏位置；别的模板返回 None。"""
    from . import isosheets

    base = _base(page)
    if base in isosheets.all_names():
        return isosheets.geometry(base.split("_")[1])
    if base in all_names():
        return geometry(base.split("_")[1], "_Landscape_" in base, base.endswith("_Binding.svg"))
    return None


def _base(page):
    try:
        return os.path.basename(page.Template.Template.replace("\\", "/"))
    except Exception:
        return ""


def page_lang(page):
    """这张图上的字用哪种语言：国标图中文，ISO 图英文；别的模板跟着界面（None）。"""
    base = _base(page)
    return "zh" if base.startswith("GB_") else "en" if base.startswith("ISO_") else None


if __name__ == "__main__":
    print("\n".join(write_all(sys.argv[1] if len(sys.argv) > 1 else TEMPLATE_DIR)))
