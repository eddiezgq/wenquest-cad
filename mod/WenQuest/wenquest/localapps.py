"""问渠工具：问渠电子、问渠贴片、问渠轴承在问渠 CAD 里本机运行（第 187 轮，docs/细则-第187轮-电子与轴承进问渠CAD.md）。

程序在 wenquest 仓库维护，问渠 CAD 打包时按写死的提交号取一份放在 Library\\Mod\\WenQuestApps（清单见那边的
services/localapps/manifest.txt）。点按钮：在本机起服务（只听 127.0.0.1、随机端口，用问渠 CAD 自带的 Python），
用系统浏览器打开本机地址，界面和原来的网页一样；不连外网。三个服务：
- 本机网关（gw）：AI 起草、轴承项目库用网关自己的代码，只认本次随机生成的口令；模型从环境变量读（和问渠 AI 工作台一样）。
- 问渠电子（eda）：起草台、网页审图、贴片工厂端。
- 问渠轴承（bearing）：网页版界面和计算内核。
- 问渠凸轮（cam，第 39 轮；第 187 轮补：服务器上的 cam 是它，不是 AI 工作台里的问渠 CAM）：网页版界面和计算内核 camkit。
轴承还有 FreeCAD 表单（第 64 轮）、凸轮有“凸轮建模”（第 39 轮的 FreeCAD 页）：同一个内核、同一种项目文件，在问渠 CAD 里建模。
关掉问渠 CAD 时服务一起停。
"""

import atexit
import os
import secrets
import socket
import subprocess
import sys
import time

import FreeCAD

from .i18n import tr
from .fcapi import view_message

PROCS = {}  # kind → (Popen, port)
TOKEN = []
OPEN = []  # 测试替换：打开网址的函数（缺省系统浏览器）
PAGES = {"eda": "/", "pcba": "/factory/", "bearing": "/", "cam": "/"}


def apps_root():
    """WenQuestApps 文件夹：环境变量 WQ_APPS_DIR，或装在 FreeCAD 的 Mod 里。找不到返回 None。"""
    cands = [os.environ.get("WQ_APPS_DIR", "")]
    try:
        home = FreeCAD.getHomePath()
        cands += [os.path.join(home, "Mod", "WenQuestApps"), os.path.join(home, "Library", "Mod", "WenQuestApps")]
    except Exception:
        pass
    cands += [os.path.join(sys.prefix, "Library", "Mod", "WenQuestApps"), os.path.join(sys.prefix, "Mod", "WenQuestApps"),
              os.path.join(FreeCAD.getUserAppDataDir(), "Mod", "WenQuestApps")]
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "services", "localapps", "serve.py")):
            return c
    return None


def data_dir():
    """本机数据（轴承项目库、AI 记录）：文档\\问渠轴承。"""
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.join(docs if os.path.isdir(docs) else os.path.expanduser("~"), "问渠轴承")


def _python():
    from . import pdm

    return pdm.python_exe()


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _healthy(port, timeout=1.0):
    import urllib.request

    try:
        with urllib.request.urlopen("http://127.0.0.1:{}/api/health".format(port), timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def token():
    if not TOKEN:
        TOKEN.append(secrets.token_hex(16))
    return TOKEN[0]


def _env(gw_port=None):
    e = dict(os.environ)
    e.update({"WQ_LOCAL_AUTH": token(), "WQ_LOCAL_DATA": data_dir(), "PYTHONUTF8": "1"})
    if gw_port:
        e["WQ_GATEWAY_URL"] = "http://127.0.0.1:{}".format(gw_port)
    e.pop("PYTHONHOME", None)
    return e


def start(kind, wait=120.0):
    """起一个服务（gw / eda / bearing），已经在跑就直接用。返回端口。"""
    p = PROCS.get(kind)
    if p and p[0].poll() is None and _healthy(p[1]):
        return p[1]
    root = apps_root()
    if root is None:
        raise RuntimeError(tr("没找到问渠工具（WenQuestApps）：安装包里没带，或没装好",
                              "WenQuestApps not found: not in this installation"))
    py = _python()
    if py is None:
        raise RuntimeError(tr("找不到问渠 CAD 自带的 Python", "cannot find the bundled Python"))
    gw = start("gw", wait) if kind != "gw" else None
    port = _free_port()
    from . import pdm

    log = open(os.path.join(_log_dir(), "localapps-{}.log".format(kind)), "w", encoding="utf-8")
    proc = subprocess.Popen([py, os.path.join(root, "services", "localapps", "serve.py"), kind, "--port", str(port)],
                            env=_env(gw), cwd=root, stdout=log, stderr=subprocess.STDOUT, **pdm.no_window())
    PROCS[kind] = (proc, port)
    t0 = time.time()
    while time.time() - t0 < wait:
        if _healthy(port):
            return port
        if proc.poll() is not None:
            break
        _pump(0.2)
    stop(kind)
    try:
        with open(log.name, encoding="utf-8", errors="replace") as f:
            tail = f.read()[-1500:]
    except Exception:
        tail = ""
    raise RuntimeError(tr("本机服务没起来（{}）：{}", "local service did not start ({}): {}").format(kind, tail))


def _log_dir():
    d = os.path.join(FreeCAD.getUserAppDataDir(), "WenQuestApps")
    os.makedirs(d, exist_ok=True)
    return d


def _pump(sec):
    """等的时候让界面照常响应。"""
    end = time.time() + sec
    try:
        from PySide import QtCore

        while time.time() < end:
            QtCore.QCoreApplication.processEvents()
            time.sleep(0.02)
    except Exception:
        time.sleep(max(0.0, end - time.time()))


def stop(kind):
    p = PROCS.pop(kind, None)
    if p is None:
        return
    proc = p[0]
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def stop_all():
    for k in list(PROCS):
        stop(k)


atexit.register(stop_all)


def url(app):
    """打开某个工具要用的本机网址（会先把服务起好）。app：eda / pcba / bearing。"""
    kind = "eda" if app in ("eda", "pcba") else app
    port = start(kind)
    return "http://127.0.0.1:{}{}".format(port, PAGES[app])


def open_url(u):
    if OPEN:
        return OPEN[0](u)
    try:
        from PySide import QtCore, QtGui

        return QtGui.QDesktopServices.openUrl(QtCore.QUrl(u))
    except Exception:
        import webbrowser

        return webbrowser.open(u)


def open_app(app):
    u = url(app)
    open_url(u)
    return u


def bearing_form():
    """第 64 轮的轴承表单（同一个内核、同一种项目文件）。"""
    root = apps_root()
    if root is None:
        raise RuntimeError(tr("没找到问渠工具（WenQuestApps）", "WenQuestApps not found"))
    d = os.path.join(root, "services", "bearing", "freecad")
    kit = os.path.join(root, "services", "bearing")  # bearingkit 在这一层
    for p in (d, kit):
        if p not in sys.path:
            sys.path.insert(0, p)
    import wq_bearing_form

    return wq_bearing_form.show()


def _cam_module():
    root = apps_root()
    if root is None:
        raise RuntimeError(tr("没找到问渠工具（WenQuestApps）", "WenQuestApps not found"))
    for p in (os.path.join(root, "services", "cam", "freecad"), os.path.join(root, "services", "cam")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import wq_cam

    return wq_cam


def cam_model(path, doc=None):
    """打开问渠凸轮项目（.wqcam.json）：用同一个内核 camkit 重算校核，在问渠 CAD 里建凸轮、滚子 / 摆杆等实体。
    返回 (文档, {名称: 对象}, 校核结果, 说明)。"""
    import Part

    wq_cam = _cam_module()
    p = wq_cam.load(path)
    res = wq_cam.analyse(p)
    doc = doc or FreeCAD.newDocument("WenQuestCam")
    objs, notes = wq_cam.build(doc, p, Part, FreeCAD.Vector, FreeCAD.Placement, FreeCAD.Rotation,
                               log=lambda *a: None)
    FreeCAD.Console.PrintMessage(wq_cam.summary_text(p, res) + "\n" + "\n".join(notes) + "\n")
    return doc, objs, res, notes


def ask_cam_path():
    from PySide import QtGui

    QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    fn = QtWidgets.QFileDialog.getOpenFileName(Gui.getMainWindow(), tr("打开问渠凸轮项目", "Open a WenQuest Cam project"),
                                               os.path.expanduser("~"), "WenQuest Cam (*.wqcam.json *.json)")
    fn = fn[0] if isinstance(fn, tuple) else fn
    return fn or None


ASK = {"cam_path": ask_cam_path}


# ---------------------------------------------------------------- 命令
ERRORS = []  # 最近的出错（测试看这里）
_BOXES = []


def _warn(e):
    """报错：控制台一行 + 不挡操作的提示框（不用模态框：模态框会卡住界面，测试也会卡住）。"""
    ERRORS.append(str(e))
    FreeCAD.Console.PrintError(str(e) + "\n")
    try:
        from PySide import QtGui

        QtWidgets = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
        import FreeCADGui as Gui

        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, tr("问渠工具", "WenQuest Tools"), str(e)[:1500],
                                    QtWidgets.QMessageBox.Ok, Gui.getMainWindow())
        box.setModal(False)
        box.finished.connect(lambda *_: _BOXES.remove(box) if box in _BOXES else None)
        _BOXES.append(box)
        box.show()
    except Exception:
        pass


class _AppCommand:
    APP = "eda"
    TEXT = ("", "", "", "")

    def GetResources(self):
        zh, en, tzh, ten = self.TEXT
        return {"MenuText": tr(zh, en), "ToolTip": tr(tzh, ten)}

    def IsActive(self):
        return apps_root() is not None

    def Activated(self):
        try:
            return open_app(self.APP)
        except Exception as e:
            _warn(e)
            return None


class EdaCommand(_AppCommand):
    APP = "eda"
    TEXT = ("问渠电子", "WenQuest Electronics",
            "电路板起草台、校核、网页审图：在本机运行，用浏览器打开（不连外网）",
            "PCB drafting desk, checks and review, running on this computer")


class PcbaCommand(_AppCommand):
    APP = "pcba"
    TEXT = ("问渠贴片", "WenQuest PCBA",
            "贴片工厂端：检查客户资料包（光绘、物料清单、坐标），起草工程问题单；在本机运行",
            "PCBA factory side: check customer packages; running on this computer")


class BearingWebCommand(_AppCommand):
    APP = "bearing"
    TEXT = ("问渠轴承", "WenQuest Bearing",
            "轴承设计校核、零件图、工艺、质量、合套（网页界面）；在本机运行，项目存在 文档\\问渠轴承",
            "Bearing design and checks (web interface) running on this computer")


class BearingFormCommand:
    def GetResources(self):
        return {"MenuText": tr("轴承表单", "Bearing Form"),
                "ToolTip": tr("在问渠 CAD 里设计校核轴承：建内外圈、滚动体实体，查干涉，出零件图、工序简图",
                              "Design and check a bearing in WenQuest CAD: solids, interference, drawings")}

    def IsActive(self):
        return apps_root() is not None

    def Activated(self):
        try:
            return bearing_form()
        except Exception as e:
            _warn(e)
            return None


class CamWebCommand(_AppCommand):
    APP = "cam"
    TEXT = ("问渠凸轮", "WenQuest Cam",
            "凸轮设计与制造（网页界面）：运动规律、廓线、校核、加工；在本机运行，项目存在 文档\\问渠轴承",
            "Cam design and manufacturing (web interface) running on this computer")


class CamModelCommand:
    def GetResources(self):
        return {"MenuText": tr("凸轮建模", "Cam Model"),
                "ToolTip": tr("打开问渠凸轮项目文件：重算校核，在问渠 CAD 里建凸轮、滚子、摆杆实体",
                              "Open a WenQuest Cam project: check it and build the cam, roller and arm solids")}

    def IsActive(self):
        return apps_root() is not None

    def Activated(self):
        try:
            path = ASK["cam_path"]()
            if not path:
                return None
            out = cam_model(path)
            try:
                import FreeCADGui as Gui

                view_message("ViewFit")
            except Exception:
                pass
            return out
        except Exception as e:
            _warn(e)
            return None
