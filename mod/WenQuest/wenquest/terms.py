"""命令的 SolidWorks 叫法（细则 1.9）：对照表 terms.csv。

列：command, freecad_zh, sw_zh, sw_en, source
- freecad_zh：FreeCAD 1.1 原来的中文名（从中文界面导出，搜索时也认）
- sw_zh / sw_en：SolidWorks 2026 中文版 / 英文版叫法；SolidWorks 没有对应命令的留空，用 FreeCAD 原名
- source：出处（SolidWorks 2026 帮助的页面）
"""

import csv
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(_HERE, "terms.csv")

_table = None


def table():
    global _table
    if _table is None:
        _table = {}
        if os.path.exists(CSV):
            with open(CSV, encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("command"):
                        _table[row["command"]] = {k: (v or "").strip() for k, v in row.items()}
    return _table


def reload():
    global _table
    _table = None
    return table()


def freecad_text(cmd):
    """FreeCAD 自己的显示文字（当前界面语言），去掉 & 快捷标记。"""
    try:
        import FreeCADGui

        acts = FreeCADGui.Command.get(cmd).getAction()
        if acts:
            return acts[0].text().replace("&", "")
        return FreeCADGui.Command.get(cmd).getInfo().get("menuText", cmd).replace("&", "")
    except Exception:
        return cmd


def label(cmd, lang=None):
    """命令区上显示的名字：有 SolidWorks 叫法用它，没有用 FreeCAD 原名。"""
    from . import i18n

    lang = lang or i18n.lang()
    row = table().get(cmd)
    if row:
        name = row.get("sw_zh" if lang == "zh" else "sw_en")
        if name:
            return name
    return freecad_text(cmd)


def names(cmd):
    """搜索时认的全部名字。"""
    out = [cmd]
    row = table().get(cmd) or {}
    for k in ("sw_zh", "sw_en", "freecad_zh"):
        if row.get(k):
            out.append(row[k])
    t = freecad_text(cmd)
    if t and t not in out:
        out.append(t)
    try:
        import FreeCADGui

        en = FreeCADGui.Command.get(cmd).getInfo().get("menuText", "").replace("&", "")
        if en and en not in out:
            out.append(en)
    except Exception:
        pass
    return out
