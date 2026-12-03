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
