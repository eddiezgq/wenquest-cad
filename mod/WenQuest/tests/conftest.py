"""gui 标记的测试要在 FreeCAD 界面里跑（tests/run_gui.py）；直接用 pytest 跑时跳过，只跑纯 Python 的。"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _gui_up():
    mod = sys.modules.get("FreeCADGui")
    try:
        return mod is not None and mod.getMainWindow() is not None
    except Exception:
        return False


def pytest_configure(config):
    config.addinivalue_line("markers", "gui: 要在 FreeCAD 界面里跑（tests/run_gui.py）")


def pytest_collection_modifyitems(config, items):
    if _gui_up():
        return
    skip = pytest.mark.skip(reason="要在 FreeCAD 界面里跑：tests/run_gui.py")
    for item in items:
        if "gui" in item.keywords:
            item.add_marker(skip)


def pytest_runtest_logreport(report):
    """界面里跑时 FreeCAD 把 sys.stdout 接到了报告视图，CI 日志里看不到失败原因：失败的直接写到进程的 stderr（2 号描述符）。"""
    if report.failed and _gui_up():
        try:
            os.write(2, ("\nFAILED {}\n{}\n".format(report.nodeid, report.longreprtext)).encode("utf-8", "replace"))
        except Exception:
            pass
