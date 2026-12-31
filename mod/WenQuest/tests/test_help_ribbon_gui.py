"""帮助与培训第二版（细则-帮助更新-第二版 三.4）：把命令区真显示的页名、按钮名导出来，给帮助的检查用。

帮助课文里写 〔特征 → 圆角 → 变半径圆角〕，WenQuest 仓库的 docs/帮助/问渠CAD帮助/check_ribbon.py 拿它和这里导出的
ribbon.json 对：页、按钮、下拉里的命令都要真有。导出：
    WQ_HELP_RIBBON_OUT=<路径>/ribbon-zh.json  run_gui.py --only-file tests/test_help_ribbon_gui.py
    WQ_LANG=English WQ_HELP_RIBBON_OUT=<路径>/ribbon-en.json  （同上）
加上 WQ_ADDONS（带钣金插件）和 WQ_FAP_DIR（freecad-ai-parts）才有“钣金”“加工”“问渠 AI”三页，导出时少一页就报错。
不设 WQ_HELP_RIBBON_OUT 时只检查：每个按钮都有字、没有命令名原样露出来。
"""

import json
import os

import pytest
from fcutil import close_all

pytestmark = pytest.mark.gui


def _dump():
    from wenquest import layout, ribbon

    r = ribbon.ribbon()
    out = {}
    r.stop()  # 不让定时检查按当前文档把页换回去
    for kind in ("part", "assembly", "drawing"):
        r.build(kind)
        pages = []
        for key, _zh, _en, items in layout.PAGES[kind]:
            page = r.pages.get(key)
            if page is None:
                continue
            if not hasattr(page, "actions_by_cmd"):  # 问渠 AI 页没装 AI 工作台时是“加载问渠 AI”占位
                page.actions_by_cmd = {}
            i = [r.tabs.tabData(n) for n in range(r.tabs.count())].index(key)
            buttons = []
            for it in items:
                if it == "|":
                    continue
                if isinstance(it, tuple):
                    acts = [page.actions_by_cmd[c] for c in it[4] if c in page.actions_by_cmd]
                    if acts:
                        buttons.append({"label": ribbon.tr(it[1], it[2]),
                                        "items": [{"cmd": a.property("wq_command"), "label": a.text()} for a in acts]})
                elif it in page.actions_by_cmd:
                    buttons.append({"cmd": it, "label": page.actions_by_cmd[it].text()})
            pages.append({"key": key, "label": r.tabs.tabText(i), "buttons": buttons})
        out[kind] = pages
    r.start()
    return out


def _load_ai():
    """导出时把 AI 工作台、加工的命令登记上（装好的问渠 CAD 点“加载问渠 AI”就有）。"""
    import sys

    sys.path.insert(0, os.environ["WQ_FAP_DIR"])
    import FreeCADGui
    from freecad_addon.gui import workbench

    from wenquest import WORKBENCH, layout, machining

    if "FAP_Selection" not in FreeCADGui.listCommands():
        workbench.register()
        FreeCADGui.activateWorkbench(layout.AI_WORKBENCH)
        FreeCADGui.activateWorkbench(WORKBENCH)
    assert machining.register()


def test_ribbon_labels_for_the_help():
    close_all()
    if os.environ.get("WQ_HELP_RIBBON_OUT"):
        _load_ai()
    data = _dump()
    labels = []
    for pages in data.values():
        for p in pages:
            assert p["label"], p["key"]
            for b in p["buttons"]:
                labels.append(b["label"])
                labels += [x["label"] for x in b.get("items", [])]
    assert labels and all(labels)
    # 按钮上不能露出命令名（例如 “WQ_Rib”）：问渠命令都要在 terms.csv 里有中英文叫法
    assert [x for x in labels if x.startswith("WQ_")] == []
    path = os.environ.get("WQ_HELP_RIBBON_OUT")
    if path:
        have = {p["key"] for pages in data.values() for p in pages if p["buttons"]}
        assert {"sheetmetal", "machining", "ai"} <= have, have
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    close_all()
