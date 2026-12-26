"""软件自检（细则-对标SW-31 T4，问渠工具页“软件自检”）：在用户自己的电脑上查“这份软件算得对不对”。

计算在单独的 FreeCADCmd 进程里跑（selfcheck/runner.py），界面照常用。每一题的对照值由教科书公式现算；
内核那几题是问渠修过的 FreeCAD 毛病，没修的版本会当场不过。结束后出一页中英文报告，不过的标红、写明影响哪些功能。"""

import html
import json
import os
import tempfile
import time

import FreeCAD

from .i18n import tr

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(os.path.dirname(HERE), "selfcheck", "runner.py")
MAX_RUNS = 12          # 崩一次重来一次，最多这么多次
TIME_LIMIT_S = 900

GROUPS = [("geometry", "几何计算", "Geometry"), ("kernel", "几何内核回归", "Kernel regression"), ("fem", "有限元", "Finite element"),
          ("solver", "求解器可靠性", "Solver reliability"), ("contact", "接触", "Contact"), ("mbd", "多体动力学", "Multibody dynamics")]

# id: (题目, 对照依据, 不过会影响什么)，都是 (中文, 英文)
ITEMS = {
    "geometry.plate_volume": (("100×60×20 的板打 Ø20 通孔，体积", "Volume of a 100×60×20 plate with a Ø20 through hole"),
                              ("长×宽×高 − πr²h", "l·w·h − πr²h"), ("体积、重量", "Volume and weight")),
    "geometry.sphere_common": (("两个 R10 的球相距 12，公共部分体积", "Common volume of two R10 spheres 12 apart"),
                               ("π(4R+d)(2R−d)²/12", "π(4R+d)(2R−d)²/12"), ("布尔运算、体积", "Boolean operations, volume")),
    "geometry.cone_inertia": (("圆锥 R20 高 60，对轴线的转动惯量", "Inertia of a cone R20, height 60, about its axis"),
                              ("3MR²/10", "3MR²/10"), ("质量特性、多体动力学", "Mass properties, multibody dynamics")),
    "kernel.TestBSplineSurfaceGrid": (("点阵拟合曲面：行长不齐要拒绝", "Surface from a point grid: uneven rows are refused"), None,
                                      ("曲面拟合", "Surface fitting")),
    "kernel.TestImportApp": (("导入导出：装配里的颜色不重复建零件", "Import and export: colours do not duplicate parts"), None,
                             ("STEP 导入导出", "STEP import and export")),
    "kernel.TestMeshBooleanNearCoincident": (("网格布尔：两块几乎贴合", "Mesh Boolean of nearly coincident boxes"), None,
                                             ("网格布尔运算", "Mesh Booleans")),
    "kernel.TestMeshFixDegenerations": (("网格修复：很多退化面时不崩溃", "Mesh repair does not crash on many degenerate facets"), None,
                                        ("网格修复", "Mesh repair")),
    "kernel.TestMeshFlatteningDistortion": (("曲面展平：变形量报得对", "Surface flattening reports its distortion"), None,
                                            ("曲面展平", "Surface flattening")),
    "kernel.TestPartBooleanFarFromOrigin": (("离原点很远的地方打孔", "Cutting holes far from the origin"), None,
                                            ("大坐标下的布尔运算", "Boolean operations at large coordinates")),
    "kernel.TestPartErrorMessages": (("操作失败时说得出原因", "Failed operations name the cause"), None,
                                     ("圆角、倒角的报错", "Fillet and chamfer messages")),
    "kernel.TestPartFaceCurvatureSign": (("面的曲率正负：凸台和孔相反", "Curvature sign differs between a boss and a hole"), None,
                                         ("曲率分析、钣金展开", "Curvature analysis, sheet-metal unfolding")),
    "kernel.TestPartMatrixTransform": (("不等比缩放不能悄悄改成等比", "Uneven scaling is not silently changed"), None,
                                       ("变换、缩放", "Transforms and scaling")),
    "kernel.TestPartParameterAtDistance": (("曲线上按弧长取点", "Point on a curve at a given arc length"), None,
                                           ("沿曲线阵列、扫描", "Curve patterns, sweeps")),
    "kernel.TestPartSewAndCheck": (("缝合按给定公差，坏形体说得出毛病", "Sewing uses the given tolerance; checks name the fault"), None,
                                   ("曲面缝合、形体检查", "Sewing and shape checks")),
    "kernel.TestPathAreaOffset": (("加工区域偏置用设定的参数", "Machining area offsets use the set parameters"), None,
                                  ("二维加工刀路", "2D toolpaths")),
    "kernel.TestReenSampleConsensus": (("点云拟合平面、圆柱、球", "Fitting planes, cylinders and spheres to points"), None,
                                       ("逆向工程", "Reverse engineering")),
    "kernel.TestUndoMemSize": (("撤销记录占的内存算得对", "Memory used by undo is counted"), None, ("撤销", "Undo")),
    "kernel.book_regression_tests": (("曲率、弧上取点、体积、惯量等 8 项", "Curvature, arc points, volume, inertia: 8 checks"), None,
                                     ("曲率、体积、惯量、螺旋、多重合并", "Curvature, volume, inertia, helix, multi-fuse")),
    "kernel.shape_immutability_tests": (("取出的形体不能反过来改坏原件", "A shape taken from a part cannot damage the original"), None,
                                        ("脚本、插件改形体", "Scripts and add-ons that edit shapes")),
    "fem.cantilever": (("悬臂梁 10×10×100 钢，端部 100 N，挠度", "Steel cantilever 10×10×100, 100 N at the tip: deflection"),
                       ("PL³/3EI", "PL³/3EI"), ("有限元静力", "Static analysis")),
    "fem.frequency": (("同一根梁的一阶固有频率", "First natural frequency of the same beam"),
                      ("(1.8751²/2π)·√(EI/ρAL⁴)", "(1.8751²/2π)·√(EI/ρAL⁴)"), ("有限元模态", "Modal analysis")),
    "fem.heat": (("一端 100 °C、一端 0 °C，中点温度", "Ends at 100 °C and 0 °C: mid-point temperature"),
                 ("线性分布，50 °C", "Linear, 50 °C"), ("有限元传热", "Heat transfer")),
    "solver.repeat": (("同一道题连解 5 次，差多少", "The same problem solved 5 times: largest difference"),
                      ("应当一样", "Should be identical"), ("所有有限元结果", "All finite-element results")),
    "solver.balance": (("每个节点受力平衡，最大不平衡力 / 外载", "Force balance at every node: worst residual / load"),
                       ("应当是零", "Should be zero"), ("所有有限元结果", "All finite-element results")),
    "contact.balance": (("球压平板，两边反力相等", "Ball pressed on a plate: reactions are equal"),
                        ("作用力等于反作用力", "Action equals reaction"), ("有接触的有限元", "Contact analyses")),
    "mbd.pendulum": (("单摆从水平位置放开，周期", "Pendulum released from horizontal: period"),
                     ("4√(I/mgL)·K(sin 45°)", "4√(I/mgL)·K(sin 45°)"), ("多体动力学", "Multibody dynamics")),
}


def command_line_program():
    """FreeCADCmd 的位置。找不到返回 None。"""
    import sys

    dirs = [os.path.join(FreeCAD.getHomePath(), "bin"), FreeCAD.getHomePath(), os.path.dirname(sys.executable)]
    for d in dirs:
        for n in ("FreeCADCmd.exe", "freecadcmd.exe", "FreeCADCmd", "freecadcmd"):
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    return None


def read(path):
    """结果文件 → ({id: 一行}, 跑完了吗, 正在做的 id)"""
    rows, ended, now = {}, False, None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.endswith("\n"):                  # 正在写的半行，下次再读
                    break
                d = json.loads(line)
                if d["status"] == "start":
                    now = d["id"]
                elif d["id"] == "end":
                    ended = True
                else:
                    rows[d["id"]] = d
    return rows, ended, None if now in rows else now


def summary(rows, wanted=None):
    """(通过, 不过, 没做)；该有结果却没有的算不过。"""
    wanted = list(ITEMS) if wanted is None else wanted
    ok = [i for i in wanted if rows.get(i, {}).get("status") == "pass"]
    skip = [i for i in wanted if rows.get(i, {}).get("status") == "skip"]
    return ok, [i for i in wanted if i not in ok and i not in skip], skip


NOTES = {"crash": ("程序崩溃", "The program crashed"), "": ("没有结果", "No result"),
         "CalculiX not found": ("没找到求解器 CalculiX", "CalculiX not found"),
         "AI Workbench library not installed": ("没装 AI 工作台", "AI Workbench not installed")}


def _num(x, unit):
    if x is None:
        return "—"
    if unit == "tests":
        return str(x)
    s = "{:.6g}".format(x)
    return s + (" " + unit if unit else "")


def report(rows, wanted=None, seconds=None, why=""):
    """一页中英对照的 HTML 报告。"""
    wanted = list(ITEMS) if wanted is None else wanted
    ok, bad, skip = summary(rows, wanted)
    e = html.escape
    two = lambda p: e(p[0]) if p[0] == p[1] else "{}<br><span class='en'>{}</span>".format(e(p[0]), e(p[1]))  # noqa: E731
    v = ".".join(FreeCAD.Version()[:3])
    out = ["<!doctype html><html lang='zh'><head><meta charset='utf-8'><title>问渠 CAD 软件自检 WenQuest CAD Self-Check</title><style>",
           "body{font-family:'Microsoft YaHei','Noto Sans CJK SC',Arial,sans-serif;color:#1c2733;background:#fff;margin:24px;font-size:14px}",
           "h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:22px 0 6px}.en{color:#5b6b7b;font-size:12px}",
           "table{border-collapse:collapse;width:100%}td,th{border:1px solid #c9d3dd;padding:5px 8px;text-align:left;vertical-align:top}",
           "th{background:#eef3f7}.pass{color:#17703a;font-weight:bold}.fail{color:#b3261e;font-weight:bold}.skip{color:#7a5b00;font-weight:bold}",
           "tr.bad td{background:#fdecea}.sum{font-size:16px;margin:10px 0}</style></head><body>",
           "<h1>问渠 CAD 软件自检</h1><div class='en'>WenQuest CAD Self-Check</div>",
           "<p>{} · FreeCAD {}{}</p>".format(time.strftime("%Y-%m-%d %H:%M"), e(v), "" if seconds is None else " · {:.0f} s".format(seconds))]
    if bad:
        out.append("<p class='sum fail'>{} 项不过，{} 项通过{}<br><span class='en'>{} failed, {} passed{}</span></p>".format(
            len(bad), len(ok), "，{} 项没做".format(len(skip)) if skip else "", len(bad), len(ok), ", {} not run".format(len(skip)) if skip else ""))
        out.append("<p>下面标红的，相关功能的结果先不要用。<br><span class='en'>Do not rely on the functions named in the red rows.</span></p>")
    else:
        out.append("<p class='sum pass'>{} 项全部通过{}<br><span class='en'>All {} passed{}</span></p>".format(
            len(ok), "；另有 {} 项没做".format(len(skip)) if skip else "", len(ok), "; {} not run".format(len(skip)) if skip else ""))
    for g, zh, en in GROUPS:
        ids = [i for i in wanted if i.startswith(g + ".")]
        if not ids:
            continue
        out.append("<h2>{} <span class='en'>{}</span></h2><table><tr><th>题目<br><span class='en'>Problem</span></th><th>对照<br><span class='en'>"
                   "Reference</span></th><th>应得<br><span class='en'>Expected</span></th><th>本机<br><span class='en'>This computer</span></th>"
                   "<th>差<br><span class='en'>Difference</span></th><th>允许<br><span class='en'>Limit</span></th><th>结论<br><span class='en'>"
                   "Result</span></th></tr>".format(zh, en))
        for i in ids:
            what, ref, hits = ITEMS[i]
            r = rows.get(i, {})
            st = r.get("status") if r.get("status") in ("pass", "skip") else "fail"
            word = {"pass": ("通过", "Pass"), "fail": ("不过", "Fail"), "skip": ("没做", "Not run")}[st]
            note = r.get("note", "")
            cell = "<span class='{}'>{}</span><br><span class='en'>{}</span>".format(st, *word)
            if st != "pass":
                cell += "<br>" + two(NOTES.get(note, (note, note)))
            if st == "fail":
                cell += "<br>影响：{}<br><span class='en'>Affects: {}</span>".format(e(hits[0]), e(hits[1]))
            u = r.get("unit", "")
            pct = lambda x: "—" if x is None else "{:.2g} %".format(x)  # noqa: E731
            out.append("<tr{}><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                " class='bad'" if st == "fail" else "", two(what), two(ref or ("内核测试", "Kernel tests")), e(_num(r.get("expected"), u)),
                e(_num(r.get("got"), u)), pct(r.get("error_pct")), pct(r.get("limit_pct")), cell))
        out.append("</table>")
    if why:
        out.append("<h2>没有结果的原因 <span class='en'>Why some items have no result</span></h2><pre>{}</pre>".format(e(why)))
    out.append("<p class='en'>内核测试一栏写的是“应过几条、过了几条”。对照值由公式现算，不是预存的。<br>Kernel rows show tests expected and passed. "
               "Reference values are computed from the formulas.</p></body></html>")
    return "".join(out)


class Run:
    """跑一次自检：起进程、看进度、崩了接着跑。done(rows, 秒数) 在结束时调。"""

    def __init__(self, tick=None, done=None, only=None, env=None):
        from PySide import QtCore

        self.tick, self.done, self.env = tick, done, dict(env or {})
        self.dir = tempfile.mkdtemp(prefix="wqselfcheck_")
        self.out = os.path.join(self.dir, "result.jsonl")
        self.only = only
        self.wanted = [i for i in ITEMS if not only or i.split(".")[0] in only or (i.startswith("solver.") and "fem" in only)]
        self.why = ""
        self.runs, self.t0, self.proc, self.stopped, self.over = 0, time.time(), None, False, False
        self.timer = QtCore.QTimer()
        self.timer.setInterval(500)
        self.timer.timeout.connect(self._look)
        self._start()
        self.timer.start()

    def _start(self):
        from PySide import QtCore

        exe = command_line_program()
        if exe is None:
            raise RuntimeError(tr("没找到 FreeCADCmd，做不了自检", "FreeCADCmd was not found; the self-check cannot run"))
        self.runs += 1
        p = self.proc = QtCore.QProcess()
        e = QtCore.QProcessEnvironment.systemEnvironment()
        for k, v in {"WQ_SELFCHECK_OUT": self.out, "WQ_SELFCHECK_ONLY": ",".join(self.only or []), "QT_QPA_PLATFORM": "", **self.env}.items():
            if v or k.startswith("WQ_"):
                e.insert(k, v)
        p.setProcessEnvironment(e)
        p.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        p.setStandardOutputFile(os.path.join(self.dir, "log%d.txt" % self.runs))
        p.setStandardInputFile(QtCore.QProcess.nullDevice())
        p.start(exe, [RUNNER])

    def _look(self):
        from PySide import QtCore

        rows, ended, now = read(self.out)
        if self.tick:
            self.tick(rows, now, len(self.wanted))
        if self.proc.state() != QtCore.QProcess.NotRunning:
            if ended or time.time() - self.t0 > TIME_LIMIT_S:
                self.proc.kill()                             # 结果都写完了；或者超时
                self.proc.waitForFinished(3000)
            else:
                return
        if not ended and not self.stopped and self.runs < MAX_RUNS and time.time() - self.t0 <= TIME_LIMIT_S:
            self._start()
            return
        self._finish(rows)

    def _finish(self, rows):
        if self.over:
            return
        self.over = True
        self.timer.stop()
        import shutil

        if not self.stopped and any(i not in rows for i in self.wanted):
            self.why = self._last_words()

        shutil.rmtree(self.dir, ignore_errors=True)
        if self.done and not self.stopped:
            self.done(rows, time.time() - self.t0)

    def _last_words(self):
        """有的项没有结果：退出码和进程最后的输出，写进报告，不然看不出为什么。"""
        out = ["exit code {}, {}, runs {}".format(self.proc.exitCode(), self.proc.errorString(), self.runs)]
        try:
            with open(os.path.join(self.dir, "log%d.txt" % self.runs), encoding="utf-8", errors="replace") as f:
                out.append(f.read()[-1500:])
        except OSError as e:
            out.append(str(e))
        return "\n".join(out).strip()

    def stop(self):
        self.stopped = True
        self.proc.kill()
        self.proc.waitForFinished(3000)
        self._finish({})


_open = []          # 开着的窗口，防止被回收


def show(only=None, env=None):
    """打开自检窗口并开始。返回窗口（测试用）。"""
    from PySide import QtCore, QtGui, QtWidgets

    import FreeCADGui as Gui

    if _open:
        _open[0].raise_()
        return _open[0]
    d = QtWidgets.QDialog(Gui.getMainWindow())
    d.setObjectName("WQ_SelfCheck")
    d.setModal(False)
    d.setAttribute(QtCore.Qt.WA_DeleteOnClose, False)
    d.setWindowTitle(tr("软件自检", "Self-Check"))
    d.resize(980, 640)
    lay = QtWidgets.QVBoxLayout(d)
    head = QtWidgets.QLabel(tr("在这台电脑上算二十多组有标准答案的题，看软件算得对不对。约 2～5 分钟，其间可以照常使用软件。",
                               "Solves over twenty groups of problems with known answers on this computer to see whether the software calculates correctly. "
                               "Takes 2 to 5 minutes; you can keep working."))
    head.setWordWrap(True)
    bar = QtWidgets.QProgressBar()
    now = QtWidgets.QLabel("")
    page = QtWidgets.QTextBrowser()
    page.setObjectName("WQ_SelfCheckReport")
    save = QtWidgets.QPushButton(tr("保存报告…", "Save Report…"))
    again = QtWidgets.QPushButton(tr("再做一次", "Run Again"))
    close = QtWidgets.QPushButton(tr("关闭", "Close"))
    row = QtWidgets.QHBoxLayout()
    for w in (head, bar, now, page):
        lay.addWidget(w)
    lay.setStretch(3, 1)
    row.addStretch(1)
    for b in (save, again, close):
        row.addWidget(b)
    lay.addLayout(row)
    d.html, d.rows, d.run = "", {}, None

    def tick(rows, cur, total):
        bar.setMaximum(total)
        bar.setValue(len(rows))
        if cur in ITEMS:
            now.setText(tr("正在做：", "Now: ") + tr(*ITEMS[cur][0]))

    def finished(rows, seconds):
        d.rows, d.html = rows, report(rows, d.run.wanted, seconds, d.run.why)
        page.setHtml(d.html)
        ok, bad, skip = summary(rows, d.run.wanted)
        bar.setValue(bar.maximum())
        now.setText(tr("做完了：{} 项通过，{} 项不过，{} 项没做", "Done: {} passed, {} failed, {} not run").format(len(ok), len(bad), len(skip)))
        save.setEnabled(True)
        again.setEnabled(True)

    def start():
        save.setEnabled(False)
        again.setEnabled(False)
        page.clear()
        try:
            d.run = Run(tick, finished, only, env)
        except Exception as e:  # noqa: BLE001
            now.setText(str(e))
            again.setEnabled(True)

    def keep():
        name = os.path.join(os.path.expanduser("~"), "WenQuest-CAD-self-check-{}.html".format(time.strftime("%Y%m%d")))
        fn = QtWidgets.QFileDialog.getSaveFileName(d, tr("保存报告", "Save Report"), name, "HTML (*.html)")[0]
        if fn:
            with open(fn, "w", encoding="utf-8") as f:
                f.write(d.html)
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(fn))

    def closed(*_a):
        if d.run is not None and not d.run.over:
            d.run.stop()
        if d in _open:
            _open.remove(d)

    save.clicked.connect(lambda *_: keep())
    again.clicked.connect(lambda *_: start())
    close.clicked.connect(lambda *_: d.close())
    d.finished.connect(closed)
    _open.append(d)
    d.show()
    start()
    return d


class SelfCheckCommand:
    def GetResources(self):
        return {"MenuText": tr("软件自检", "Self-Check"), "Pixmap": "WQ_SelfCheck",
                "ToolTip": tr("在这台电脑上算一组有标准答案的题（几何、有限元、多体），出一页中英文报告，看软件算得对不对",
                              "Solve problems with known answers on this computer (geometry, finite element, multibody) and get a report")}

    def IsActive(self):
        return True

    def Activated(self):
        show()
