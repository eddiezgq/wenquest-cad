"""在 FreeCAD 界面里跑本模块的测试（要有显示：Linux 上用 xvfb-run）。

用法（FreeCAD 自带的 python）：
    xvfb-run -a -s "-screen 0 1600x1000x24" <FreeCAD 的 python> mod/WenQuest/tests/run_gui.py [pytest 参数]
Windows 安装版：<安装目录>\\env\\python.exe mod\\WenQuest\\tests\\run_gui.py
做法：临时用户目录（新装状态），把 mod/WenQuest 加进 FreeCAD 的模块目录表，启动界面，进程内跑 pytest。
（已经装了 WenQuest 的安装版，用环境变量 WQ_INSTALLED=1：不再加，测装好的那份。）

--each：每个测试文件单独起一个进程跑（CI 用）。所有测试放在一个进程里时，Qt 画界面偶尔堆损坏、整个进程
Aborted，后面的测试全没跑、也看不出是谁；分开跑，崩了的那个文件照样算失败，并且报出文件名
（2026-12-07 总控指令）。
"""

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.dirname(HERE)


def _files(argv):
    """要跑的测试文件：和 main() 收的目录一样（本目录；带插件时加钣金扩展的 tests）。"""
    dirs = [HERE]
    sm_tests = os.path.join(os.path.dirname(MOD), "WenQuestSheetMetal", "tests")
    if os.environ.get("WQ_ADDONS") and os.path.isdir(sm_tests):
        dirs.append(sm_tests)
    out = []
    for d in dirs:
        out += [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.startswith("test_") and f.endswith(".py")]
    return out


def each(argv):
    import subprocess
    import time

    results = []
    for f in _files(argv):
        t0 = time.time()
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--only-file", f] + argv,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = p.stdout.decode("utf-8", "replace")
        crashed = p.returncode < 0 or p.returncode in (134, 139) or "Fatal Python error" in out
        rc = p.returncode
        ok = rc in (0, 5) and not crashed  # 5 = 这个文件没有界面测试
        name = os.path.relpath(f, os.path.dirname(MOD))
        tag = "通过" if ok else ("崩溃（进程中止，返回码 {}）".format(rc) if crashed else "失败（返回码 {}）".format(rc))
        print("== {}  {}  {:.0f} 秒".format(name, tag, time.time() - t0), flush=True)
        for line in [x for x in out.splitlines() if "过期包装" in x][:5]:  # 通过的文件也要看得到（wrapwatch.py）
            print("   " + line, flush=True)
        if not ok:
            k = out.find("Fatal Python error")
            if k > 0:                                          # 崩溃前几行：glibc 报的内存错误、正在跑哪条测试
                print("-- 崩溃前：\n" + out[max(0, k - 1500):k], flush=True)
            for line in [x for x in out.splitlines() if x.startswith(("FAILED ", "E  "))][:40]:   # 求解器日志很长时，结尾几千字里看不到是哪条没过
                print("   " + line[:400], flush=True)
            print(out[-6000:], flush=True)
        results.append((name, ok, tag))
    bad = [(n, t) for n, ok, t in results if not ok]
    print("\n界面测试：{} 个文件，{} 个通过".format(len(results), len(results) - len(bad)))
    for n, t in bad:
        print("  没过：{}  {}".format(n, t))
    sys.stdout.flush()
    os._exit(1 if bad else 0)


def add_mod(d):
    """把一个模块文件夹加进来，等界面初始化时执行它的 InitGui.py"""
    import collections
    import copy
    import pathlib

    import FreeCAD

    FreeCAD.__ModDirs__.append(d)                          # 1.1：showMainWindow 按这张表逐个执行
    sys.path.append(d)
    cache = getattr(FreeCAD, "__ModCache__", None)         # 26.3 起改用这张表，__ModDirs__ 只供查询
    if cache:
        old = next(m for m in cache if m.kind == "Dir")
        m = copy.copy(old)                                 # 启动脚本跑完就清掉了自己的全局量，不能再新建，只能照着改
        m._path = collections.deque([pathlib.Path(d)])
        m.state = type(old.state).Loaded
        m.__dict__["metadata"] = None
        cache.append(m)


class OldApi:
    """我们自己的代码用了 FreeCAD 标明“以后要取消”的旧接口，就算没过（细则-升级FreeCAD26.3，切主线第 5 条）。
    升级时新版一打开就会坏在这些地方，提前一版改掉。只看 mod/ 下的文件，FreeCAD 和插件自己的不管。"""

    def __init__(self):
        self.found = {}

    def pytest_warning_recorded(self, warning_message, when, nodeid, location):
        f = os.path.abspath(str(warning_message.filename))
        if "will be removed in FreeCAD" in str(warning_message.message) and f.startswith(os.path.dirname(MOD) + os.sep):
            self.found["{}:{}".format(os.path.relpath(f, os.path.dirname(MOD)), warning_message.lineno)] = str(warning_message.message)

    def pytest_sessionfinish(self, session, exitstatus):
        for k in sorted(self.found):
            print("\nFAILED 旧接口 {}  {}".format(k, self.found[k]), flush=True)
        if self.found and exitstatus in (0, 5):
            session.exitstatus = 1


def main(argv):
    if "--each" in argv:
        return each([a for a in argv if a != "--each"])
    only = None
    if "--only-file" in argv:
        i = argv.index("--only-file")
        only = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    home = tempfile.mkdtemp(prefix="wq-home-")
    os.environ["HOME"] = home
    os.environ["USERPROFILE"] = home
    os.environ["APPDATA"] = os.path.join(home, "AppData", "Roaming")
    os.environ.pop("FREECAD_USER_HOME", None)
    import FreeCAD

    paths = [HERE]
    if os.environ.get("WQ_INSTALLED") != "1":
        add_mod(MOD)
        # 问渠带的插件（addons.txt，细则-对标SW-5）：WQ_ADDONS 指向放着它们的文件夹；问渠钣金扩展在 mod/ 下
        extra = [os.path.join(os.environ["WQ_ADDONS"], d) for d in sorted(os.listdir(os.environ["WQ_ADDONS"]))] \
            if os.environ.get("WQ_ADDONS") else []
        sm_ext = os.path.join(os.path.dirname(MOD), "WenQuestSheetMetal")
        if extra and os.path.isdir(sm_ext):
            extra.append(sm_ext)
            paths.append(os.path.join(sm_ext, "tests"))  # 钣金扩展自己的测试（GPL 模块）
        for d in extra:
            add_mod(d)
    # FreeCAD 1.1 在通知区显示 Qt 警告时会自锁（xvfb 下 raise() 会报警告），测试里关掉通知区
    FreeCAD.ParamGet("User parameter:BaseApp/Preferences/NotificationArea").SetBool("NotificationAreaEnabled", False)
    lang = os.environ.get("WQ_LANG")
    if lang:
        FreeCAD.ParamGet("User parameter:BaseApp/Preferences/General").SetString("Language", lang)
    try:
        # 26.3 的有限元模块用“sys.executable -c 脚本”查 vtk 对不对得上：在 FreeCAD 程序里 -c 是命令行模式，
        # 在这里（python 启动）是“执行这句代码”，必然失败，弹一个模态框把测试卡死。真程序里查过，是对得上的
        from femguiutils import vtk_module_handling

        vtk_module_handling.vtk_module_compatible = lambda folder: True
    except ImportError:
        pass
    import FreeCADGui

    FreeCADGui.showMainWindow()
    # FreeCAD 自己的程序在 __main__ 里有 App、Gui；不少命令用 doCommand("App....") 执行，这里补上，和真程序一样
    import __main__

    __main__.App = __main__.FreeCAD = FreeCAD
    __main__.Gui = __main__.FreeCADGui = FreeCADGui
    import pytest

    if only:
        paths = [only]
        sys.path.insert(0, HERE)  # fcutil、conftest 在本目录
    def go():
        rc = pytest.main(["-p", "no:cacheprovider", "-q", "-m", "gui"] + paths + argv, plugins=[OldApi()])
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(int(rc))

    if os.environ.get("WQ_IN_LOOP") == "1":                # 和服务器实测（bench-*.yml）一样，在事件循环里跑：deleteLater 的东西一直不删
        from PySide import QtCore, QtWidgets

        QtCore.QTimer.singleShot(0, go)
        QtWidgets.QApplication.exec()
    go()


if __name__ == "__main__":
    main(sys.argv[1:])
