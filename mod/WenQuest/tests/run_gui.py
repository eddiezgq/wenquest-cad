"""在 FreeCAD 界面里跑本模块的测试（要有显示：Linux 上用 xvfb-run）。

用法（FreeCAD 自带的 python）：
    xvfb-run -a -s "-screen 0 1600x1000x24" <FreeCAD 的 python> mod/WenQuest/tests/run_gui.py [pytest 参数]
Windows 安装版：<安装目录>\\env\\python.exe mod\\WenQuest\\tests\\run_gui.py
做法：临时用户目录（新装状态），把 mod/WenQuest 加进 FreeCAD 的模块目录表，启动界面，进程内跑 pytest。
（已经装了 WenQuest 的安装版，用环境变量 WQ_INSTALLED=1：不再加，测装好的那份。）
"""

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.dirname(HERE)


def main(argv):
    home = tempfile.mkdtemp(prefix="wq-home-")
    os.environ["HOME"] = home
    os.environ["USERPROFILE"] = home
    os.environ["APPDATA"] = os.path.join(home, "AppData", "Roaming")
    os.environ.pop("FREECAD_USER_HOME", None)
    import FreeCAD

    paths = [HERE]
    if os.environ.get("WQ_INSTALLED") != "1":
        # 界面初始化（showMainWindow）按 FreeCAD.__ModDirs__ 逐个执行 InitGui.py
        FreeCAD.__ModDirs__.append(MOD)
        sys.path.append(MOD)
        # 问渠带的插件（addons.txt，细则-对标SW-5）：WQ_ADDONS 指向放着它们的文件夹；问渠钣金扩展在 mod/ 下
        extra = [os.path.join(os.environ["WQ_ADDONS"], d) for d in sorted(os.listdir(os.environ["WQ_ADDONS"]))] \
            if os.environ.get("WQ_ADDONS") else []
        sm_ext = os.path.join(os.path.dirname(MOD), "WenQuestSheetMetal")
        if extra and os.path.isdir(sm_ext):
            extra.append(sm_ext)
            paths.append(os.path.join(sm_ext, "tests"))  # 钣金扩展自己的测试（GPL 模块）
        for d in extra:
            FreeCAD.__ModDirs__.append(d)
            sys.path.append(d)
    # FreeCAD 1.1 在通知区显示 Qt 警告时会自锁（xvfb 下 raise() 会报警告），测试里关掉通知区
    FreeCAD.ParamGet("User parameter:BaseApp/Preferences/NotificationArea").SetBool("NotificationAreaEnabled", False)
    lang = os.environ.get("WQ_LANG")
    if lang:
        FreeCAD.ParamGet("User parameter:BaseApp/Preferences/General").SetString("Language", lang)
    import FreeCADGui

    FreeCADGui.showMainWindow()
    # FreeCAD 自己的程序在 __main__ 里有 App、Gui；不少命令用 doCommand("App....") 执行，这里补上，和真程序一样
    import __main__

    __main__.App = __main__.FreeCAD = FreeCAD
    __main__.Gui = __main__.FreeCADGui = FreeCADGui
    import pytest

    rc = pytest.main(["-p", "no:cacheprovider", "-q", "-m", "gui"] + paths + argv)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(int(rc))


if __name__ == "__main__":
    main(sys.argv[1:])
