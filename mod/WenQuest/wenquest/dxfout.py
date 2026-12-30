"""工程图导出 DXF（细则-对标SW-27 第 8 项，平缝机卡点 16）：FreeCAD 写完以后补写它漏掉的东西，不改 FreeCAD。

FreeCAD 1.1.4 的 DXF（R14 格式）有四处不能直接交给别人用：
1. 尺寸没有上、下偏差 → 尺寸文字补成 AutoCAD 的堆叠写法（\\S上^下;），尺寸图块里另加两行小字；
2. 汉字、⌀、± 按 UTF-8 直接写，R14 按西文编码读会成乱码 → 换成 \\U+XXXX、%%c、%%p；
3. 注释只写了第一行 → 其余各行补上（技术要求）。
4. 圆的直径尺寸两个箭头点都写成圆心，图上没有尺寸线、引线 → 按图纸上画的补上线和箭头（细则-对标SW-35）；横的长度尺寸，尺寸线写到了字的上面（应在下面）→ 同样按图纸重画。
形位公差框、表面粗糙度、明细表是图形符号，FreeCAD 不写进 DXF，这里也没补：要带这些的交 PDF。
"""

import FreeCAD

from .i18n import tr

SMALL = 0.7                     # 偏差字高 ÷ 尺寸字高（GB/T 4458.5 小一号）
WIDTH = 0.72                    # 文字宽 ÷ 字高（估）


def dev_text(v):
    """0.005 → “+0.005”，−0.003 → “-0.003”，0 → “0”。"""
    if abs(v) < 5e-7:
        return "0"
    return "{:+.6f}".format(v).rstrip("0").rstrip(".")


def encode(text):
    """R14 的写法：直径 %%c，正负号 %%p，度 %%d，其他非西文字符 \\U+XXXX。"""
    out = []
    for c in text:
        if c in "⌀Ø":
            out.append("%%c")
        elif c == "±":
            out.append("%%p")
        elif c == "°":
            out.append("%%d")
        elif c in "−–":
            out.append("-")
        elif ord(c) > 126:
            out.append("\\U+{:04X}".format(ord(c)))
        else:
            out.append(c)
    return "".join(out)


def tolerances(page):
    """{尺寸对象名: (上偏差文字, 下偏差文字) 或 ("±", 数)}；没标偏差的不在里面。"""
    out = {}
    for o in page.Views:
        if o.TypeId != "TechDraw::DrawViewDimension":
            continue
        up, low = float(o.OverTolerance), float(o.UnderTolerance)
        if not up and not low:
            continue
        if o.EqualTolerance:
            out[o.Name] = ("±", dev_text(abs(up)).lstrip("+"))
        else:
            out[o.Name] = (dev_text(up), dev_text(low))
    return out


def notes(page):
    """{注释对象名: ([各行], 左边 x, 第一行 y, 行距, 字高)}，图纸 mm。挂在别的视图上的注释（断面标题）换算成图纸位置。"""
    from . import drawviews, techreq

    out = {}
    for o in page.Views:
        if o.TypeId != "TechDraw::DrawViewAnnotation" or not o.Text:
            continue
        x, y = float(o.X), float(o.Y)
        if getattr(o, "Owner", None) is not None:
            ox, oy = drawviews._page_xy(o.Owner)
            x, y = x + ox, y + oy
        h = float(o.TextSize)
        pitch = h * 1.4 * max(float(getattr(o, "LineSpace", 100)) / 100.0, 0.5)
        w = techreq.width(o.Text) / techreq.TEXT_SIZE * h
        out[o.Name] = (list(o.Text), x - w / 2, y + (len(o.Text) - 1) * pitch / 2 - h / 2, pitch, h)
    return out


def rounds(page):
    """{直径、横的长度尺寸名: ([线段], [(箭头尖, 箭头从哪边指过来)])}，图纸 mm。"""
    import math

    from . import arrange

    lines = {}
    for o, _kind, s in arrange.lines_of(page):
        if o.TypeId == "TechDraw::DrawViewDimension" and o.Type in ("Diameter", "DistanceX"):
            lines.setdefault(o.Name, []).append(s)
    out = {}
    for n, segs in lines.items():
        o = page.Document.getObject(n)
        if o.Type == "DistanceX":
            v = arrange._dim_view(o)
            vx = arrange.gdt._view_xy(v)[0]
            a, b = min(p[0] for p in arrange._dim_points(o)) + vx, max(p[0] for p in arrange._dim_points(o)) + vx
            (x0, y), (x1, _y) = segs[0]
            short = x0 < a - 1 or x1 > b + 1                # 箭头在界线外面
            out[n] = segs, [((a, y), (a + (-9 if short else 9), y)), ((b, y), (b + (9 if short else -9), y))]
            continue
        if arrange._shelf(o):
            out[n] = segs, [(segs[-1][1], segs[-1][0])]
            continue
        v = arrange._dim_view(o)
        c, (vx, vy) = v.getEdgeByIndex(int(arrange._subs(o)[0][4:])).Curve, arrange.gdt._view_xy(v)
        k = arrange._k(v)
        x, y, far = c.Location.x * k + vx, c.Location.y * k + vy, []
        for q in segs[0]:
            d = math.hypot(q[0] - x, q[1] - y)
            far.append(((x + (q[0] - x) * c.Radius * k / d, y + (q[1] - y) * c.Radius * k / d), q))
        out[n] = segs, far
    return out


def _arrow(tip, frm, size=3.5):
    """箭头三个角"""
    import math

    dx, dy = frm[0] - tip[0], frm[1] - tip[1]
    L = math.hypot(dx, dy) or 1.0
    dx, dy = dx / L * size, dy / L * size
    b = tip[0] + dx, tip[1] + dy
    return tip, (b[0] - dy / 6, b[1] + dx / 6), (b[0] + dy / 6, b[1] - dx / 6)


def _entities(pairs):
    """按组码 0 分段。"""
    out = []
    for c, v in pairs:
        if c == "0" or not out:
            out.append([])
        out[-1].append((c, v))
    return out


def _get(ent, code, default=None):
    return next((v for c, v in ent if c == code), default)


def _with(ent, **codes):
    """换掉实体里的组码值（g1="…" 表示组码 1）。"""
    new = {k[1:]: v for k, v in codes.items()}
    return [(c, new[c]) if c in new else (c, v) for c, v in ent]


def patch(text, tols, extra, circles=None):
    """补写。text：FreeCAD 写的 DXF 全文；tols、extra、circles 见上。返回新的全文。"""
    circles = circles or {}
    num = "{:.6g}".format
    lines = text.replace("\r\n", "\n").split("\n")
    pairs = [(lines[i].strip(), lines[i + 1]) for i in range(0, len(lines) - 1, 2)]
    handles = []
    for c, v in pairs:
        if c == "5":
            try:
                handles.append(int(v.strip(), 16))
            except ValueError:
                pass
    seed = [max(handles, default=0xA00)]

    def handle():
        seed[0] += 1
        return "{:X}".format(seed[0])

    out, block, n, done = [], "", 0, None
    for ent in _entities(pairs):
        kind, layer = ent[0][1].strip(), (_get(ent, "8") or "").strip()
        t = _get(ent, "1")
        if kind == "BLOCK":
            block, n = (_get(ent, "2") or "").strip().lstrip("*"), 0
        elif kind == "ENDBLK":
            block = ""
        if block in circles and kind == "LINE":
            if done == block:                             # 原来有几根线都换成图纸上的
                continue
            done = block
            for i, (a, b) in enumerate(circles[block][0]):
                out.append(_with(ent, g5=handle() if i else _get(ent, "5"), g10=num(a[0]), g20=num(a[1]), g11=num(b[0]), g21=num(b[1])))
            continue
        if block in circles and kind == "SOLID":
            tips = circles[block][1]
            n += 1
            if n <= len(tips):
                p, q, w = _arrow(*tips[n - 1])
                out.append(_with(ent, g10=num(p[0]), g20=num(p[1]), g11=num(q[0]), g21=num(q[1]), g12=num(w[0]), g22=num(w[1]), g13=num(w[0]), g23=num(w[1])))
            continue
        if kind == "DIMENSION" and layer in circles:
            tips = circles[layer][1]
            e, f = tips[0][0], tips[-1][0]
            ent = _with(ent, g10=num(f[0]), g20=num(f[1]), **({"g15": num(e[0]), "g25": num(e[1])} if _get(ent, "15") else {}))
        if kind == "DIMENSION" and layer in tols and t is not None:
            up, low = tols[layer]
            full = encode(t) if up == "±" and "±" in t else encode(t) + ("%%p" + low if up == "±" else "{\\H%gx;\\S%s^%s;}" % (SMALL, up, low))
            out.append(_with(ent, g1=full))
            continue
        if kind == "TEXT" and t is not None:
            if layer in tols:
                up, low = tols[layer]
                if up == "±":
                    out.append(_with(ent, g1=encode(t) + ("" if "±" in t else "%%p" + low)))      # FreeCAD 有的写法自己带了 ±
                    continue
                out.append(_with(ent, g1=encode(t)))
                h = float(_get(ent, "40"))
                cx, cy = float(_get(ent, "11", _get(ent, "10"))), float(_get(ent, "21", _get(ent, "20")))
                hs = h * SMALL
                for s, y in ((up, cy + h * 0.55), (low, cy - h * 0.45)):
                    w = len(s) * hs * WIDTH
                    x = cx + len(t) * h * WIDTH / 2 + 0.5 + w / 2      # 居中对齐的文字：给中点
                    out.append(_with(ent, g5=handle(), g1=s, g40="{:.4g}".format(hs), g10="{:.6g}".format(x - w / 2),
                                     g20="{:.6g}".format(y), g11="{:.6g}".format(x), g21="{:.6g}".format(y)))
                continue
            if layer in extra:                          # 注释：各行都写，左对齐
                rows, x, y, pitch, h = extra[layer]
                for i, line in enumerate(rows):
                    yy = "{:.6g}".format(y - i * pitch)
                    out.append(_with(ent, g1=encode(line), g5=handle() if i else _get(ent, "5"), g40="{:.4g}".format(h),
                                     g72="0", g10="{:.6g}".format(x), g11="{:.6g}".format(x), g20=yy, g21=yy))
                continue
            out.append(_with(ent, g1=encode(t)))
            continue
        if t is not None and any(ord(ch) > 126 for ch in t):
            ent = _with(ent, g1=encode(t))
        out.append(ent)
    flat = [p for ent in out for p in ent]
    for i, (c, v) in enumerate(flat):
        if c == "9" and v.strip() == "$HANDSEED" and i + 1 < len(flat):
            flat[i + 1] = (flat[i + 1][0], "{:X}".format(seed[0] + 1))
    return "".join("{}\n{}\n".format(c, v) for c, v in flat)


def export(page, path):
    """导出一张图纸。先写到临时文件，补完再放到 path。返回 path。"""
    import os
    import tempfile

    import TechDraw

    fd, tmp = tempfile.mkstemp(suffix=".dxf")
    os.close(fd)
    try:
        TechDraw.writeDXFPage(page, tmp)
        with open(tmp, encoding="utf-8", errors="replace") as f:
            text = f.read()
    finally:
        os.remove(tmp)
    with open(path, "w", encoding="ascii", errors="replace", newline="\r\n") as f:
        f.write(patch(text, tolerances(page), notes(page), rounds(page)))
    return path


def _ask_path(page):
    import FreeCADGui as Gui

    try:
        from PySide import QtWidgets
    except ImportError:
        from PySide import QtGui as QtWidgets
    p, _f = QtWidgets.QFileDialog.getSaveFileName(Gui.getMainWindow(), tr("导出 DXF", "Export DXF"), page.Label + ".dxf",
                                                  "DXF (*.dxf)")
    return p


ASK = {"path": _ask_path}


class ExportDXFCommand:
    def GetResources(self):
        return {"MenuText": tr("导出 DXF", "Export DXF"),
                "ToolTip": tr("把图纸导出成 DXF：带上下偏差，汉字在 AutoCAD 里不乱码（形位公差框、粗糙度符号不在 DXF 里，请同时交 PDF）",
                              "Export the sheet to DXF with limit deviations and readable Chinese text (tolerance frames and "
                              "surface finish symbols are not included; send the PDF as well)"),
                "Pixmap": "TechDraw_ExportPageDXF"}

    def IsActive(self):
        from . import drawing

        return drawing.active_page() is not None

    def Activated(self):
        from . import drawing

        page = drawing.active_page()
        p = ASK["path"](page) if page is not None else None
        if not p:
            return None
        if not p.lower().endswith(".dxf"):
            p += ".dxf"
        export(page, p)
        FreeCAD.Console.PrintMessage(tr("已导出：{}\n", "Exported: {}\n").format(p))
        return p
