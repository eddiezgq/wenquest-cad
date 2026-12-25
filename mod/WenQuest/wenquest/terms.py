"""命令的 SolidWorks 叫法（细则 1.9）：对照表 terms.csv。

列：command, freecad_zh, sw_zh, sw_en, wq_zh, wq_en, alias, source
- freecad_zh：FreeCAD 1.1 原来的中文名（从中文界面导出；搜索时也认）
- sw_zh / sw_en：SolidWorks 中文版 / 英文版叫法；SolidWorks 没有对应命令的留空
- wq_zh / wq_en：SolidWorks 没有、FreeCAD 原名又不好懂（或没翻译）时，问渠自己起的名字
- alias：搜索时也认的别名，分号隔开（例如旧版叫法“圆周阵列”）
- source：SolidWorks 叫法的出处（SolidWorks 官方中文版《新增功能》某年）；“待核”= 还没在官方中文资料里找到原文
显示顺序：SolidWorks 叫法 → 问渠起的名字 → FreeCAD 原名。
"""

import csv
import os
import re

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


_objects = {}       # Python 写的命令：名字 → 命令对象


def watch_commands():
    """记住 Python 命令的对象。FreeCAD 只在注册时问一次 GetResources，切换语言后名字、提示还是旧的，要自己再问一次。"""
    import FreeCADGui

    add = FreeCADGui.addCommand
    if getattr(add, "_wq", False):
        return

    def addCommand(name, obj, *rest):
        _objects[name] = obj
        return add(name, obj, *rest)

    addCommand._wq = True
    FreeCADGui.addCommand = addCommand


def resources(cmd):
    """问渠、AI 工作台的命令按现在的语言给的名字和提示；别的命令返回 None（FreeCAD 自己会换）。"""
    obj = _objects.get(cmd)
    if obj is None or not cmd.startswith(("WQ_", "FAP_")):
        return None
    try:
        r = obj.GetResources()
    except Exception:
        return None
    return r if isinstance(r, dict) else None


def relabel_commands():
    """切换语言后：问渠和 AI 工作台的命令按现在的语言重写名字和提示（菜单、工具栏、命令区都用它）。"""
    import FreeCADGui

    n = 0
    for name in list(_objects):
        info = resources(name)
        try:
            acts = FreeCADGui.Command.get(name).getAction()
        except Exception:
            continue
        if acts and info:
            text, tip = info.get("MenuText", name), info.get("ToolTip", "")
            acts[0].setText(text)
            acts[0].setToolTip(tip)
            acts[0].setStatusTip(info.get("StatusTip") or tip)
            n += 1
    return n


def freecad_text(cmd):
    """FreeCAD 自己的显示文字（当前界面语言），去掉 & 快捷标记。"""
    try:
        import FreeCADGui

        own = resources(cmd)
        if own and own.get("MenuText"):
            return clean(own["MenuText"])
        acts = FreeCADGui.Command.get(cmd).getAction()
        text = acts[0].text() if acts else FreeCADGui.Command.get(cmd).getInfo().get("menuText", cmd)
    except Exception:
        return cmd
    return clean(text)


def clean(text):
    """去掉菜单快捷字母：“测量(&M)”“1 前视图”→“测量”“前视图”。"""
    text = re.sub(r"\s*\(&?\w\)$", "", text.replace("&&", "\0")).replace("&", "").replace("\0", "&")
    return re.sub(r"^\d\s+", "", text).strip()


def label(cmd, lang=None):
    """命令区上显示的名字：有 SolidWorks 叫法用它，没有用 FreeCAD 原名。"""
    from . import i18n

    lang = lang or i18n.lang()
    row = table().get(cmd)
    if row:
        for col in (("sw_zh", "wq_zh") if lang == "zh" else ("sw_en", "wq_en")):
            if row.get(col):
                return row[col]
    return freecad_text(cmd)


def names(cmd):
    """搜索时认的全部名字。"""
    out = [cmd]
    row = table().get(cmd) or {}
    for k in ("sw_zh", "sw_en", "wq_zh", "wq_en", "freecad_zh"):
        if row.get(k):
            out.append(row[k])
    out += [a for a in (row.get("alias") or "").split(";") if a]
    t = freecad_text(cmd)
    if t and t not in out:
        out.append(t)
    try:
        import FreeCADGui

        en = clean(FreeCADGui.Command.get(cmd).getInfo().get("menuText", ""))
        if en and en not in out:
            out.append(en)
    except Exception:
        pass
    seen = []
    for n in out:
        if n and n not in seen:
            seen.append(n)
    return seen
