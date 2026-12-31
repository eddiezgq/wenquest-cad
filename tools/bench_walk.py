"""平缝机全流程实战的服务器验收（docs/细则-平缝机全流程实战.md 第六节）：在装好的问渠 CAD 里跑
mod/WenQuest/tests/test_walk_ls_gui.py 的全部测试。跳过（缺插件、缺模型、缺求解器）也算没过。
由 .github/workflows/bench-walk.yml 调用；结果写 WQ_BENCH_OUT/log.txt，全过时最后一行是 ALL PASS。"""
import os
import sys
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

OUT = os.environ["WQ_BENCH_OUT"]
os.makedirs(OUT, exist_ok=True)


def log(*a):
    with open(os.path.join(OUT, "log.txt"), "a", encoding="utf-8") as f:
        f.write(" ".join(str(x) for x in a) + "\n")


def _close_modal():
    """只关启动时自己弹的对话框，测试打开的对话框由测试处理"""
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None and ("AI Parts" in w.windowTitle() or not STARTED):
        log("关掉对话框：", w.windowTitle())
        w.reject()


STARTED = []


def main():
    for p in (os.environ.get("WQ_PYTEST_PATH"), os.environ["WQ_TESTS_DIR"]):
        if p and p not in sys.path:
            sys.path.insert(0, p)
    import pytest
    import wenquest

    log("版本", App.Version()[:4], "单位制", App.Units.getSchema())
    Gui.activateWorkbench(wenquest.WORKBENCH)
    STARTED.append(1)
    res, t0 = {}, time.time()

    class Collect:
        def pytest_collection_finish(self, session):
            items = session.items
            for it in items:
                res[it.name] = "没跑"

        def pytest_runtest_logreport(self, report):
            name = report.nodeid.split("::")[-1]
            if report.outcome != "passed":
                res[name] = report.outcome
                log("--", name, report.when, report.outcome, str(report.longrepr)[-2500:])
            elif report.when == "call":
                res[name] = "passed"
                log("ok", name, "%.0f s" % report.duration)
            if report.when == "call" and report.capstdout:
                log("   ", report.capstdout[-3000:])

    import FreeCAD
    import FreeCADGui

    if os.environ.get("WQ_LANG"):                    # 界面语言：指定了就切过去，没指定就记下现在的
        FreeCAD.ParamGet("User parameter:BaseApp/Preferences/General").SetString("Language", os.environ["WQ_LANG"])
        FreeCADGui.setLocale(os.environ["WQ_LANG"])
    else:
        os.environ["WQ_LANG"] = FreeCADGui.getLocale() or ""
    log("界面语言", FreeCADGui.getLocale())
    os.environ.setdefault("WQ_UI_SHOTS", os.path.join(os.environ["WQ_WALK_OUT"], "ui_shots"))   # 细则-对标SW-29：真点界面的截图
    only = os.environ.get("WQ_ONLY", "").strip()
    pytest.main(["-q", "-p", "no:cacheprovider"] + (["-k", only] if only else []) + [os.path.join(os.environ["WQ_TESTS_DIR"], f) for f in (os.environ.get("WQ_FILES", "").split() or ("test_walk_ls_gui.py", "test_walk_ui_gui.py"))], plugins=[Collect()])
    bad = {k: v for k, v in res.items() if v != "passed"}
    log("共 %d 项，没过 %d 项 %s，%.0f 秒" % (len(res), len(bad), bad, time.time() - t0))
    log("ALL PASS" if res and not bad else "NOT PASS")
    if only or os.environ.get("WQ_FILES", "").strip():
        log("（只跑了一部分：%s，不算验收）" % (only or os.environ["WQ_FILES"]))


def go():
    try:
        main()
    except BaseException:                                    # noqa: BLE001
        log(traceback.format_exc())
    with open(os.environ["WQ_FLAG"], "w") as f:
        f.write("ok")
    os._exit(0)


_t = QtCore.QTimer()
_t.timeout.connect(_close_modal)
_t.start(1500)
QtCore.QTimer.singleShot(int(os.environ.get("WQ_DELAY_MS", "15000")), go)
