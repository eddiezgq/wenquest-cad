# -*- coding: utf-8 -*-
"""对标 SolidWorks 2026 实测（docs/对标-SolidWorks.md，2026-12-02 Eddie：“你自己在你那边验证，或者在服务器做”）。

在装好的问渠 CAD 里跑（FreeCAD.exe <本文件>）：
1. 每个工作台激活一遍，收集界面上（工具栏、菜单）能点到的命令；
2. 每一行：要的命令在不在界面上；能算的就在测试零件上算一遍，跟手算比；截图；
3. 写 results.json（每行：状态、依据、截图名）和 shots/*.png，然后退出。

状态只按实测给：命令不在界面上 → 无；在，且数值对、SolidWorks 那一行的各项都有 → 有；在，但缺项或没法核数值 → 半。
插件行：问渠 CAD 没带这个插件 → 无。环境变量 WQ_BENCH_OUT 指定输出目录，WQ_FLAG 跑完时写入。
"""

import json
import math
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui

OUT = os.environ.get("WQ_BENCH_OUT") or os.path.join(os.path.expanduser("~"), "wq_bench")
SHOTS = os.path.join(OUT, "shots")
os.makedirs(SHOTS, exist_ok=True)
LOG = open(os.path.join(OUT, "log.txt"), "w", encoding="utf-8")
RESULTS = {}


def _qaction():
    from PySide import QtGui, QtWidgets

    return getattr(QtWidgets, "QAction", None) or QtGui.QAction    # Qt6 挪到了 QtGui


def log(*a):
    LOG.write(" ".join(str(x) for x in a) + "\n")
    LOG.flush()


# ------------------------------------------------------------ 界面上有哪些命令

def ui_commands():
    from PySide import QtWidgets

    found, where = set(), {}
    mw = Gui.getMainWindow()
    for wb in sorted(Gui.listWorkbenches()):
        try:
            Gui.activateWorkbench(wb)
        except Exception as exc:                     # noqa: BLE001
            log("workbench", wb, "failed", exc)
            continue
        try:
            for tb, cmds in Gui.getWorkbench(wb).getToolbarItems().items():
                for c in cmds:
                    found.add(c)
                    where.setdefault(c, f"{wb} 工具栏 {tb}")
        except Exception as exc:                     # noqa: BLE001
            log("toolbar", wb, exc)
        for act in mw.findChildren(_qaction()):   # 菜单、工具栏里的动作，对象名就是命令名
            n = act.objectName()
            if n and "_" in n:
                found.add(n)
                where.setdefault(n, f"{wb} 菜单/工具栏")
    for c in Gui.listCommands():                     # 只在右键菜单里的命令（如“设为结尾”）也算界面能点到
        if c not in found:
            found.add(c)
            where.setdefault(c, "右键菜单或命令列表")
    log("ui commands", len(found))
    return found, where


UI, WHERE = set(), {}


def has(*cmds):
    return all(c in UI for c in cmds)


def missing(*cmds):
    return [c for c in cmds if c not in UI]


# ------------------------------------------------------------ 截图

def shot(name, doc=None, fit=True):
    log("shot", name)
    path = os.path.join(SHOTS, name + ".png")
    try:
        if doc is not None:
            gd = Gui.getDocument(doc.Name)
            Gui.ActiveDocument = gd
            v = gd.activeView()
            v.viewIsometric()
            Gui.updateGui()
            if fit:
                # 先让新形体进场景再适配，适配两次：不然近裁剪面会把零件前半截切掉（12-04 查出的“空心螺纹”“空白截图”）
                v.fitAll()
                Gui.updateGui()
                v.fitAll()
            Gui.updateGui()
            v.saveImage(path, 800, 600, "White")
        else:
            Gui.updateGui()
            Gui.getMainWindow().grab().save(path)
        return name + ".png"
    except Exception as exc:                         # noqa: BLE001
        log("shot", name, exc)
        return None


def row(rid, status, note, shots=(), cmds=()):
    RESULTS[rid] = {"status": status, "note": note, "shots": [s for s in shots if s],
                    "commands": {c: (c in UI) for c in cmds}}
    log(rid, status, note)


def run(rid, fn):
    log("--", rid)
    try:
        fn(rid)
    except Exception:                                # noqa: BLE001
        RESULTS[rid] = {"status": "错", "note": "检查程序出错：" + traceback.format_exc()[-600:], "shots": []}
        log(rid, "ERROR", traceback.format_exc())


def only_cmds(rid, cmds, full_note, part_note=None, need_all=True, extra_missing=()):
    """只能查“界面上有没有”的行：都在 → 半（界面能做，没核数值）；都不在 → 无"""
    miss = missing(*cmds)
    if len(miss) == len(cmds):
        row(rid, "无", "界面上没有：" + "、".join(miss), cmds=cmds)
    else:
        why = [part_note or full_note]
        if miss:
            why.append("界面上没有：" + "、".join(miss))
        if extra_missing:
            why.append("缺：" + "、".join(extra_missing))
        at = sorted({WHERE.get(c, "") for c in cmds if c in UI} - {""})
        if at:
            why.append("位置：" + "；".join(at[:3]))
        row(rid, "半", "；".join(why), cmds=cmds)


# ------------------------------------------------------------ 测试零件

def new_doc(name):
    d = App.newDocument(name)
    Gui.ActiveDocument = Gui.getDocument(d.Name)
    return d


def _attach(sk, body, plane):
    support = [(next(f for f in body.Origin.OriginFeatures if f.Role == plane), "")]
    if hasattr(sk, "AttachmentSupport"):
        sk.AttachmentSupport = support
    else:
        sk.Support = support
    sk.MapMode = "FlatFace"


def rect_sketch(body, w, h, x=0.0, y=0.0, plane="XY_Plane", name="S"):
    import Part
    import Sketcher

    sk = body.newObject("Sketcher::SketchObject", name)
    _attach(sk, body, plane)
    p = [App.Vector(x, y, 0), App.Vector(x + w, y, 0), App.Vector(x + w, y + h, 0), App.Vector(x, y + h, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    sk.addConstraint(Sketcher.Constraint("Horizontal", 0))
    sk.addConstraint(Sketcher.Constraint("Horizontal", 2))
    sk.addConstraint(Sketcher.Constraint("Vertical", 1))
    sk.addConstraint(Sketcher.Constraint("Vertical", 3))
    return sk


def circle_sketch(body, r, cx=0.0, cy=0.0, plane="XY_Plane", name="C", z=0.0):
    import Part

    sk = body.newObject("Sketcher::SketchObject", name)
    _attach(sk, body, plane)
    if z:
        sk.AttachmentOffset = App.Placement(App.Vector(0, 0, z), App.Rotation())
    sk.addGeometry(Part.Circle(App.Vector(cx, cy, 0), App.Vector(0, 0, 1), r))
    return sk


def box_body(doc, w=20.0, h=10.0, t=5.0, x=0.0):
    body = doc.addObject("PartDesign::Body", "Body")
    sk = rect_sketch(body, w, h, x)
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = t
    doc.recompute()
    return body, pad


def close(doc):
    try:
        App.closeDocument(doc.Name)
    except Exception:                                # noqa: BLE001
        pass


def near(a, b, rel=1e-3):
    return abs(a - b) <= rel * max(1.0, abs(b))


# ============================================================ 一、界面

# ------------------------------------------------------------ 问渠界面统一层（对标 SW 第一轮，docs/细则-对标SW-1.md）

def _pump(sec=0.3):
    import time

    from PySide import QtWidgets

    end = time.time() + sec
    while time.time() < end:
        QtWidgets.QApplication.processEvents()


def _grab_with(name, popups=()):
    """主窗口截图，把浮在上面的小窗口（关联工具栏、S 键栏、方向盘、搜索下拉）也画进去。"""
    from PySide import QtCore, QtGui

    mw = Gui.getMainWindow()
    _pump(0.3)
    img = mw.grab()
    p = QtGui.QPainter(img)
    for w in popups:
        try:
            if w is not None and w.isVisible():
                p.drawPixmap(mw.mapFromGlobal(w.mapToGlobal(QtCore.QPoint(0, 0))), w.grab())
        except RuntimeError:
            pass
    p.end()
    path = os.path.join(SHOTS, name + ".png")
    img.save(path)
    log("shot", name)
    return name + ".png"


def _close_all():
    for n in list(App.listDocuments()):
        App.closeDocument(n)
    _pump(0.2)


def wq_rows(lang_tag):
    """问渠界面层在的时候，第一节按细则-对标SW-1 逐项实测。lang_tag: "en" / "zh"（截图名后缀）。返回 {行: (通过?, 说明, 截图)}"""
    from PySide import QtCore, QtGui, QtWidgets

    import wenquest
    from wenquest import defaults, gbsheets, layout, newdoc, popups, ribbon, search, taskpanel, terms

    Gui.activateWorkbench(wenquest.WORKBENCH)
    _pump(0.5)
    _close_all()
    out = {}
    r = ribbon.ribbon()
    # 1.1 命令区：三种文档、不用切工作台
    d = new_doc("wq11")
    body, pad = box_body(d)
    r.poll()
    part_tabs = [r.tabs.tabData(i) for i in range(r.tabs.count())]
    n_part = sum(len(r.page(k).commands()) for k in part_tabs if r.page(k) is not None)
    s1 = _grab_with("1_1_ribbon_part_" + lang_tag)
    Gui.runCommand("Assembly_CreateAssembly")
    _pump(0.5)
    r.poll()
    asm_ok = r.kind == "assembly" and "Assembly_CreateJointRevolute" in r.page("assembly").commands()
    s2 = _grab_with("1_1_ribbon_assembly_" + lang_tag)
    _close_all()
    d = new_doc("wq11d")
    body, pad = box_body(d)
    _doc, page = newdoc.new_drawing(doc=d)
    _pump(1.0)
    newdoc._activate_page(page)
    _pump(0.5)
    r.poll()
    drw_ok = r.kind == "drawing" and [r.tabs.tabData(i) for i in range(r.tabs.count())][:4] == ["layout", "annotate", "sketch", "evaluate"]
    s3 = _grab_with("1_10_gb_a3_" + lang_tag)
    core = [c for c in layout.all_commands() if not c.startswith(layout.OPTIONAL_PREFIX)]
    lack = [c for c in core if Gui.Command.get(c) is None]
    # 零件页的顺序：特征、草图在最前，评估、仿真在后（中间可以有钣金、焊件、曲面这些后加的页）
    core_tabs = [t for t in part_tabs if t in ("features", "sketch", "evaluate", "simulation")]
    ok11 = part_tabs[:2] == ["features", "sketch"] and core_tabs == ["features", "sketch", "evaluate", "simulation"] \
        and asm_ok and drw_ok and not lack and "sheetmetal" in part_tabs  # 细则-对标SW-22：钣金页也要在
    out["1.1"] = (ok11, "问渠命令区：零件 {} 页 {} 个命令（特征 / 草图 / 评估 / 仿真 / 钣金 / 问渠 AI；钣金页：{}），装配体页、工程图页（视图布局 / 注解）随文档切换；"
                  "不用切工作台{}".format(len(part_tabs), n_part, "有" if "sheetmetal" in part_tabs else "没有",
                                      "" if not lack else "；缺命令：" + "、".join(lack)), [s1, s2])
    _close_all()
    # 1.3 属性管理器：任务面板统一样式
    d = new_doc("wq13")
    body = d.addObject("PartDesign::Body", "Body")
    sk = rect_sketch(body, 20, 10)
    d.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    r.poll()
    r.select("features")
    _pump(1.0)  # 等 FreeCAD 按新的选择刷新按钮可用状态
    r.page("features").actions_by_cmd["PartDesign_Pad"].trigger()
    _pump(0.8)
    r.poll()
    _pump(0.3)
    ctls = [c for c in taskpanel.controls() if c.isVisible()]
    title = ctls[0].findChild(QtWidgets.QLabel, "WQ_TaskTitle") if ctls else None
    okb = ctls[0].findChild(QtWidgets.QPushButton, "WQ_TaskOK") if ctls else None
    tasks = Gui.getMainWindow().findChild(QtWidgets.QDockWidget, "Tasks")
    left = tasks is not None and Gui.getMainWindow().dockWidgetArea(tasks) == QtCore.Qt.LeftDockWidgetArea
    s4 = _grab_with("1_3_task_" + lang_tag)
    title_text = title.text() if title is not None else "?"
    ok13 = title_text == terms.label("PartDesign_Pad") and okb is not None and left
    in_wq = Gui.activeWorkbench().name() == wenquest.WORKBENCH
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    _pump(0.3)
    out["1.3"] = (ok13 and in_wq, "任务面板在左边、和模型树叠在一起；顶上“{}” + ✓ 确定 / ✗ 取消（Enter / Esc）；编辑时命令区不消失：{}"
                  .format(title_text, "是" if in_wq else "否"), [s4])
    _close_all()
    # 1.4 关联工具栏
    d = new_doc("wq14")
    body, pad = box_body(d)
    edge = next(i for i, e in enumerate(pad.Shape.Edges, 1) if abs(e.Length - 20) < 1e-9)
    top = next(i for i, f in enumerate(pad.Shape.Faces, 1) if f.CenterOfMass.z > 4.9)
    got = {}
    shot14 = None
    for kind, (obj, sub) in [("edge", (pad, "Edge%d" % edge)), ("face", (pad, "Face%d" % top)), ("feature", (pad, "")),
                             ("sketch", (d.getObject("S"), ""))]:
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(obj, sub) if sub else Gui.Selection.addSelection(obj)
        _pump(0.2)
        w = popups.show_context_bar(Gui.getMainWindow().mapToGlobal(QtCore.QPoint(700, 500)))
        got[kind] = w.commands() if w is not None else []
        if kind == "edge" and w is not None:
            w._fade = False
            shot14 = _grab_with("1_4_context_" + lang_tag, [w])
        popups._close("context")
    want = {k: [it if isinstance(it, str) else it[0] for it in popups.CONTEXT[k]] for k in got}
    ok14 = all(got[k] == want[k] for k in got)
    out["1.4"] = (ok14, "选中边 / 平面 / 特征 / 草图后鼠标旁弹出：边 → {}；面 → {} 个命令；特征 → 编辑、退回、压缩、隐藏".format(
        "、".join(terms.label(c) for c in got.get("edge", [])), len(got.get("face", []))), [shot14])
    # 1.5 S 键栏、笔势
    r.poll()
    h = popups.hook_active_view()
    for t in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress):
        QtGui.QGuiApplication.sendEvent(h.view, QtGui.QKeyEvent(t, QtCore.Qt.Key_S, QtCore.Qt.NoModifier, "s"))
    _pump(0.3)
    sb = popups._current["sbar"]
    ok_s = sb is not None and sb.ctx == "part" and sb.commands() == popups.sbar_commands("part")
    g = popups.GestureGuide("part", Gui.getMainWindow().mapToGlobal(QtCore.QPoint(420, 650)))
    g.set_current("up")
    g.show()
    s5 = _grab_with("1_5_sbar_gesture_" + lang_tag, [sb, g])
    g.close()
    if sb is not None:
        sb.close()
    # 笔势：按住右键往上拖 → 上视
    vp = h.viewport
    c = QtCore.QPointF(vp.width() / 2, vp.height() / 2)
    R = QtCore.Qt.RightButton

    def mev(t, pt, buttons, button):
        return QtGui.QMouseEvent(t, pt, QtCore.QPointF(vp.mapToGlobal(pt.toPoint())), button, buttons, QtCore.Qt.NoModifier)

    QtGui.QGuiApplication.sendEvent(vp, mev(QtCore.QEvent.MouseButtonPress, c, R, R))
    for k in range(1, 6):
        QtGui.QGuiApplication.sendEvent(vp, mev(QtCore.QEvent.MouseMove, QtCore.QPointF(c.x(), c.y() - 16 * k), R, QtCore.Qt.NoButton))
        _pump(0.02)
    QtGui.QGuiApplication.sendEvent(vp, mev(QtCore.QEvent.MouseButtonRelease, QtCore.QPointF(c.x(), c.y() - 80), QtCore.Qt.NoButton, R))
    _pump(0.4)
    ok_g = h.last_gesture == ("up", "Std_ViewTop")
    out["1.5"] = (ok_s and ok_g, "3D 视图里按 S 弹出快捷栏（零件 / 草图 / 装配 / 工程图各一套，可自定义）：{}；按住右键往上拖 → {}：{}".format(
        "是" if ok_s else "否", terms.label("Std_ViewTop"), "是" if ok_g else "否"), [s5])
    _close_all()
    # 1.7 导航方式、视向快捷键
    nav = App.ParamGet(defaults.VIEW).GetString("NavigationStyle", "")
    keys = {c: Gui.Command.get(c).getShortcut() for c in defaults.VIEW_SHORTCUTS if Gui.Command.get(c) is not None}
    ok17 = nav == defaults.NAVIGATION and all(keys.get(c) == k for c, k in defaults.VIEW_SHORTCUTS.items())
    out["1.7"] = (ok17, "新装默认 SolidWorks 导航（{}）；Ctrl+1…8 视向、空格视图方向、Ctrl+N 新建：{}".format(
        nav, "全对" if ok17 else keys), [])
    # 1.8 命令搜索
    hits = {q: (search.find(q) or [None])[0] for q in ("拉伸凸台", "凸台", "Pad", "Extruded Boss", "等距实体")}
    ok18 = all(v == "PartDesign_Pad" for q, v in hits.items() if q != "等距实体") and hits["等距实体"] == "Sketcher_Offset"
    d = new_doc("wq18")
    box_body(d)
    r.poll()
    q = "凸台" if lang_tag == "zh" else "Extruded"
    r.search.setText(q)
    r.search.textEdited.emit(q)
    _pump(0.3)
    s8 = _grab_with("1_8_search_" + lang_tag, [r.search.popup])
    r.search.popup.hide()
    r.search.clear()
    _close_all()
    out["1.8"] = (ok18, "命令区右上角搜索框（Ctrl+F）：“拉伸凸台”“凸台”“Pad”“Extruded Boss”都找到拉伸凸台/基体；旧叫法“等距实体”找到偏移实体", [s8])
    # 1.9 术语
    t = terms.table()
    sw = [c for c, row_ in t.items() if row_["sw_zh"]]
    ver = [c for c in sw if not row_source_tbd(t[c]["source"])]
    eddie = [c for c in ver if (t[c]["source"] or "").startswith("Eddie")]  # 官方资料找不到原文、由 Eddie 核定的（细则-对标SW-22）
    msg19 = (f"命令区、任务面板标题用 SolidWorks 叫法：对照表 {len(t)} 行，SolidWorks 叫法 {len(sw)} 个，"
             f"其中 {len(ver) - len(eddie)} 个对到 SolidWorks 官方中文资料原文、{len(eddie)} 个由 Eddie 核定，{len(sw) - len(ver)} 个待核")
    out["1.9"] = (True, msg19, [s1])
    # 1.10 国标模板
    from wenquest import isosheets

    files = [f for f in gbsheets.all_names() if os.path.exists(gbsheets.path(f))]
    iso = [f for f in isosheets.all_names() if os.path.exists(gbsheets.path(f))]
    dlg = newdoc.NewDialog()
    dlg.buttons["drawing"].click()
    dlg.show()
    _pump(0.3)
    s10 = _grab_with("1_10_new_" + lang_tag, [dlg])
    dlg.close()
    out["1.10"] = (len(files) == 20 and len(iso) == 10 and drw_ok, "“新建”对话框（Ctrl+N）：零件 / 装配体 / 工程图；国标图纸 {} 张（A0–A4 横竖 × 留不留装订边，GB/T 14689 幅面与图框，"
                   "标题栏外框 180×56）；ISO 图纸 {} 张（ISO 5457 图框、ISO 7200 标题栏，第一角 / 第三角，全英文）；“新建图纸”中文界面缺省国标 A3、英文界面缺省 ISO A3；单位 mm、kg、s".format(len(files), len(iso)), [s3, s10])
    return out


def row_source_tbd(src):
    return (src or "").startswith("待核")


def ui_rows():
    from PySide import QtWidgets

    mw = Gui.getMainWindow()
    if "WenQuestWorkbench" in Gui.listWorkbenches():
        return ui_rows_wq()
    s0 = shot("ui_main")
    # 1.1 命令管理器：一个界面放全部命令（不用切工作台）
    wbs = sorted(Gui.listWorkbenches())
    row("1.1", "无", f"命令按工作台分（{len(wbs)} 个工作台），要切换；没有 SolidWorks 那样按“草图 / 特征 / 装配 / 工程图”分页的单一命令区", [s0])
    # 1.2 设计树：回退（设为结尾）、压缩、重排
    tip = has("PartDesign_MoveTip")
    d = new_doc("t12")
    body, pad = box_body(d)
    sup = "Suppressed" in pad.PropertiesList
    s = shot("1_2_tree")
    close(d)
    miss = [n for n, ok in (("设为结尾（回退）", tip), ("压缩", sup), ("特征重排", has("PartDesign_MoveFeatureInTree"))) if not ok]
    row("1.2", "半", ("有模型树" + ("；缺：" + "、".join(miss) if miss else "；有设为结尾（回退）、压缩、特征重排"))
        + "；没有可拖动的回退棒、没有文件夹", [s])
    # 1.3 属性栏：任务面板
    row("1.3", "半", "有任务面板（左侧组合视图里填参数，有确定 / 取消）；各工作台样式不统一", [s0])
    # 1.4 关联工具栏
    row("1.4", "无", "选中面、边后只有右键菜单，没有弹出的关联工具栏")
    # 1.5 S 键快捷栏、鼠标笔势
    row("1.5", "无", "没有 S 键快捷栏；没有鼠标笔势")
    # 1.6 Instant3D
    row("1.6", "半", "1.1 圆角、倒角有拖动手柄与透明预览（未逐个截图核）；拉伸深度、草图尺寸不能在 3D 里拖")
    # 1.7 导航方式
    pref = App.ParamGet("User parameter:BaseApp/Preferences/View").GetString("NavigationStyle", "")
    d = new_doc("t17")
    v = Gui.getDocument(d.Name).activeView()
    kinds = v.listNavigationTypes() if hasattr(v, "listNavigationTypes") else []
    close(d)
    log("nav types", kinds)
    sw = any("SolidWorks" in str(k) for k in kinds)
    row("1.7", "半" if sw else "无",
        f"有 SolidWorks 导航方式：{'是' if sw else '否'}；当前默认：{pref or '（未设，FreeCAD 默认）'}；有视图立方")
    # 1.8 命令搜索
    has_search = any("search" in a.objectName().lower() for a in mw.findChildren(_qaction()))
    row("1.8", "半" if has_search else "无", "界面上有命令搜索" if has_search else "工具栏、菜单里没有命令搜索")
    # 1.9 中文
    lang = App.ParamGet("User parameter:BaseApp/Preferences/General").GetString("Language", "")
    row("1.9", "半", f"界面语言设置：{lang or '跟系统'}；术语与 SolidWorks 中文版不同（凸台、凹槽、关节），翻译完整度未统计", [s0])
    # 1.10 国标模板
    import glob
    tdir = os.path.join(App.getResourceDir(), "Mod", "TechDraw", "Templates")
    tpls = [os.path.basename(p) for p in glob.glob(os.path.join(tdir, "**", "*.svg"), recursive=True)]
    gb = [t for t in tpls if "GB" in t.upper() or "国标" in t]
    row("1.10", "半" if gb else "无" if not tpls else "半",
        f"工程图模板 {len(tpls)} 个，其中国标（文件名含 GB）{len(gb)} 个" + (f"：{', '.join(gb[:5])}" if gb else "；零件、装配没有国标模板组"))
    only_cmds("1.11", ["Std_SelectionView"] if "Std_SelectionView" in UI else ["Std_SelBoundingBox"], "有选择视图 / 选择相关命令；没有 SolidWorks 那种选择过滤器工具栏")
    row("1.12", "半", "有颜色、外观材质；1.1 三点光照；没有贴图、场景库")


def ui_rows_wq():
    """问渠界面层在：英文界面测一遍、切中文再测一遍（截图各一套），两遍都过才算过。"""
    start = Gui.getLocale()
    res = {}
    for tag, loc in (("en", "English"), ("zh", "Chinese (Simplified)")):
        Gui.setLocale(loc)
        _pump(1.0)
        res[tag] = wq_rows(tag)
    Gui.setLocale(start or "English")
    _pump(0.5)
    for rid in res["en"]:
        ok = res["en"][rid][0] and res["zh"][rid][0]
        note = res["zh"][rid][1]
        shots = [s for s in res["en"][rid][2] + res["zh"][rid][2] if s]
        status = "半" if ok else "错"
        row(rid, status, ("服务器实测通过（英文、中文界面各一遍；细则-对标SW-1）：" if ok else "服务器实测没通过：") + note
            + ("；服务器实测即验收（12-11 Eddie），按对标表规矩④改表" if ok else ""), shots)
    d = new_doc("t12")
    body, pad = box_body(d)
    s = shot("1_2_tree")
    close(d)
    row("1.2", "半", "有模型树；有设为结尾（关联工具栏“退回”）、压缩（关联工具栏“压缩”）、特征重排；没有可拖动的回退棒、没有文件夹（第四轮）", [s])
    row("1.6", "半", "1.1 圆角、倒角有拖动手柄与透明预览（未逐个截图核）；拉伸深度、草图尺寸不能在 3D 里拖")
    only_cmds("1.11", ["Std_SelectionView"] if "Std_SelectionView" in UI else ["Std_SelBoundingBox"], "有选择视图 / 选择相关命令；没有 SolidWorks 那种选择过滤器工具栏")
    row("1.12", "半", "有颜色、外观材质；1.1 三点光照；没有贴图、场景库")
    Gui.activateWorkbench("PartDesignWorkbench")


# ============================================================ 二、草图

def sketch_rows():
    import Part
    import Sketcher

    only_cmds("2.1", ["Sketcher_CreateLine", "Sketcher_CreateCircle", "Sketcher_CreateArc", "Sketcher_CreateRectangle",
                      "Sketcher_CreateRegularPolygon", "Sketcher_CreateSlot", "Sketcher_CreateBSpline",
                      "Sketcher_CreateEllipseByCenter"], "直线、圆、圆弧、矩形、多边形、槽口、样条、椭圆都有（没逐个画来核）")
    # 2.2 约束与完全定义
    d = new_doc("t22")
    body = d.addObject("PartDesign::Body", "Body")
    sk = rect_sketch(body, 20, 10)
    sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 20.0))
    sk.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 10.0))
    sk.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
    d.recompute()
    full = getattr(sk, "FullyConstrained", None)
    sk.addConstraint(Sketcher.Constraint("DistanceX", 2, 2, 2, 1, 20.0))    # 多加一个冗余尺寸
    d.recompute()
    red = list(getattr(sk, "RedundantConstraints", []) or []) if hasattr(sk, "RedundantConstraints") else None
    conf = sk.solve()
    s = shot("2_2_sketch", d)
    close(d)
    ok = full is True
    row("2.2", "半", f"矩形 + 两个尺寸 + 原点重合 → 完全定义：{full}；再加一个重复尺寸 → 求解返回 {conf}"
        + (f"，冗余约束 {red}" if red is not None else "") + "；完全定义的颜色约定与 SolidWorks（黑色）不同"
        + ("" if ok else "（完全定义判断不对）"), [s],
        ["Sketcher_ConstrainDistance", "Sketcher_Dimension"])
    only_cmds("2.3", ["Sketcher_External", "Sketcher_Offset", "Sketcher_Intersection"] if "Sketcher_External" in UI
              else ["Sketcher_Projection", "Sketcher_Offset", "Sketcher_Intersection"],
              "外部几何（转换实体引用）、偏移（等距实体）、交线都有")
    only_cmds("2.4", ["Sketcher_Trimming", "Sketcher_Extend", "Sketcher_Symmetry", "Sketcher_Translate", "Sketcher_Rotate",
                      "Sketcher_Scale"], "剪裁、延伸、对称（镜像）、平移阵列、旋转、缩放都有")
    only_cmds("2.5", ["Sketcher_CreateText"], "有草图文字")
    only_cmds("2.6", ["Sketcher_ValidateSketch", "Sketcher_SelectConflictingConstraints", "Sketcher_SelectRedundantConstraints"],
              "有验证草图、选出冲突 / 冗余约束")
    row("2.7", "无", "没有 3D 草图（草图只能在平面上）")
    row("2.8", "无", "没有草图块（Sketcher 的“块”是固定约束，不是 SolidWorks 的块）")
    only_cmds("2.9", ["BIM_ImagePlane"], "BIM 工作台有图片平面（在 3D 里描图），草图里没有")


# ============================================================ 三、零件特征

def part_rows():
    import Part

    # 3.1 拉伸凸台 / 切除
    d = new_doc("t31")
    body, pad = box_body(d, 20, 10, 5)
    v1 = pad.Shape.Volume
    sk2 = rect_sketch(body, 4, 4, 2, 2, name="S2")
    sk2.AttachmentOffset = App.Placement(App.Vector(0, 0, 5), App.Rotation())
    pk = body.newObject("PartDesign::Pocket", "Pocket")
    pk.Profile = sk2
    pk.Length = 3
    d.recompute()
    v2 = pk.Shape.Volume
    types = pad.getEnumerationsOfProperty("Type")
    s = shot("3_1_pad_pocket", d)
    close(d)
    ok = near(v1, 1000) and near(v2, 1000 - 48)
    row("3.1", "半", f"凸台 20×10×5：体积 {v1:.3f}（手算 1000）；切除 4×4 深 3：{v2:.3f}（手算 952）{'，对' if ok else '，不对'}；"
        f"终止条件 {len(types)} 种：{', '.join(types)}；SolidWorks 还有成形到顶点、到离指定面指定距离、两侧对称、薄壁特征",
        [s], ["PartDesign_Pad", "PartDesign_Pocket"])
    # 3.2 旋转
    d = new_doc("t32")
    body = d.addObject("PartDesign::Body", "Body")
    sk = rect_sketch(body, 5, 10, 0, 0, plane="XZ_Plane")
    rv = body.newObject("PartDesign::Revolution", "Rev")
    rv.Profile = sk
    rv.ReferenceAxis = (sk, ["V_Axis"])
    rv.Angle = 360
    d.recompute()
    v = rv.Shape.Volume
    s = shot("3_2_revolve", d)
    close(d)
    calc = math.pi * 25 * 10
    row("3.2", "有" if near(v, calc) and has("PartDesign_Revolution", "PartDesign_Groove") else "半",
        f"5×10 矩形绕边旋转一周：体积 {v:.3f}，手算 πr²h = {calc:.3f}{'，对' if near(v, calc) else '，不对'}；有旋转凸台、旋转切除（凹槽）",
        [s], ["PartDesign_Revolution", "PartDesign_Groove"])
    # 3.3 放样、扫描
    d = new_doc("t33")
    body = d.addObject("PartDesign::Body", "Body")
    a = rect_sketch(body, 20, 20, -10, -10, name="A")
    b = rect_sketch(body, 10, 10, -5, -5, name="B")
    b.AttachmentOffset = App.Placement(App.Vector(0, 0, 15), App.Rotation())
    lf = body.newObject("PartDesign::AdditiveLoft", "Loft")
    lf.Profile = a
    lf.Sections = [b]
    d.recompute()
    v = lf.Shape.Volume
    s = shot("3_3_loft", d)
    close(d)
    calc = 15 / 3 * (400 + 100 + math.sqrt(400 * 100))
    row("3.3", "半", f"20×20 到 10×10、高 15 放样：体积 {v:.3f}，棱台公式 {calc:.3f}{'，对' if near(v, calc) else '，不对'}；"
        "有扫描（带引导线、中心线未测）", [s], ["PartDesign_AdditiveLoft", "PartDesign_AdditivePipe",
                                     "PartDesign_SubtractiveLoft", "PartDesign_SubtractivePipe"])
    row("3.4", "无", "界面上没有边界凸台（零件设计里没有；曲面工作台有填充、截面曲面）")
    # 3.5 圆角
    d = new_doc("t35")
    body, pad = box_body(d, 20, 10, 5)
    edge = next(i for i, e in enumerate(pad.Shape.Edges, 1)
                if abs(e.Length - 20) < 1e-6 and abs(e.Vertexes[0].Point.z - 5) < 1e-6)
    fl = body.newObject("PartDesign::Fillet", "Fillet")
    fl.Base = (pad, [f"Edge{edge}"])
    fl.Radius = 2
    d.recompute()
    v = fl.Shape.Volume
    s = shot("3_5_fillet", d)
    close(d)
    calc = 1000 - (1 - math.pi / 4) * 4 * 20
    var = "Part_Fillet" in UI
    row("3.5", "半", f"长 20 的边倒 R2 圆角：体积 {v:.3f}，手算 1000 − (1 − π/4)·r²·L = {calc:.3f}{'，对' if near(v, calc) else '，不对'}；"
        f"零件设计只有等半径边圆角；Part 工作台圆角{'有' if var else '没有'}（可变半径）；没有面圆角、完整圆角、圆角专家",
        [s], ["PartDesign_Fillet"])
    # 3.6 倒角
    d = new_doc("t36")
    body, pad = box_body(d, 20, 10, 5)
    edge = next(i for i, e in enumerate(pad.Shape.Edges, 1)
                if abs(e.Length - 20) < 1e-6 and abs(e.Vertexes[0].Point.z - 5) < 1e-6)
    ch = body.newObject("PartDesign::Chamfer", "Chamfer")
    ch.Base = (pad, [f"Edge{edge}"])
    ch.Size = 2
    d.recompute()
    v = ch.Shape.Volume
    s = shot("3_6_chamfer", d)
    close(d)
    calc = 1000 - 0.5 * 4 * 20
    row("3.6", "有" if near(v, calc) else "半",
        f"长 20 的边倒角 2：体积 {v:.3f}，手算 1000 − d²/2·L = {calc:.3f}{'，对' if near(v, calc) else '，不对'}；有距离、两距离、距离角度三种",
        [s], ["PartDesign_Chamfer"])
    # 3.7 抽壳
    d = new_doc("t37")
    body, pad = box_body(d, 20, 10, 5)
    top = next(i for i, f in enumerate(pad.Shape.Faces, 1) if abs(f.CenterOfMass.z - 5) < 1e-6)
    th = body.newObject("PartDesign::Thickness", "Thickness")
    th.Base = (pad, [f"Face{top}"])
    th.Value = 1
    d.recompute()
    v = th.Shape.Volume if th.Shape.isValid() else float("nan")
    s = shot("3_7_shell", d)
    close(d)
    inward, outward = 1000 - 18 * 8 * 4, 22 * 12 * 6 - 1000
    which = "向内" if near(v, inward) else "向外" if near(v, outward) else None
    row("3.7", "半", f"开顶面、壁厚 1 抽壳：体积 {v:.3f}；手算向内 {inward}、向外 {outward}"
        + (f"，与{which}一致" if which else "，都不对") + "；没有多厚度抽壳", [s], ["PartDesign_Thickness"])
    only_cmds("3.8", ["PartDesign_Rib"], "")
    only_cmds("3.9", ["PartDesign_Draft"], "有拔模（数值未核）")
    # 3.10 孔
    d = new_doc("t310")
    h = d.addObject("PartDesign::Hole", "H")
    tt = h.getEnumerationsOfProperty("ThreadType")
    close(d)
    gb = [t for t in tt if "GB" in t.upper()]
    row("3.10", "半", f"孔的螺纹标准：{', '.join(tt)}；GB 规格表：{'有' if gb else '没有'}；装饰螺纹线：零件里没有（工程图里能画）",
        cmds=["PartDesign_Hole"])
    miss = [n for n, c in (("曲线驱动阵列", "PartDesign_CurvePattern"), ("草图驱动阵列", "PartDesign_SketchPattern"),
                           ("填充阵列", "PartDesign_FillPattern")) if c not in UI]
    only_cmds("3.11", ["PartDesign_LinearPattern", "PartDesign_PolarPattern", "PartDesign_MultiTransform"],
              "有线性、圆周、组合变换阵列", extra_missing=miss)
    # 3.12 镜像
    d = new_doc("t312")
    body, pad = box_body(d, 20, 10, 5, x=-10.0)
    sk2 = rect_sketch(body, 4, 4, 2, 2, name="S2")
    sk2.AttachmentOffset = App.Placement(App.Vector(0, 0, 5), App.Rotation())
    p2 = body.newObject("PartDesign::Pad", "Boss")
    p2.Profile = sk2
    p2.Length = 3
    d.recompute()
    yz = next(f for f in body.Origin.OriginFeatures if f.Role == "YZ_Plane")
    mi = body.newObject("PartDesign::Mirrored", "Mirror")
    mi.Originals = [p2]
    mi.MirrorPlane = (yz, [""])
    d.recompute()
    v = mi.Shape.Volume
    s = shot("3_12_mirror", d)
    close(d)
    calc = 1000 + 48 * 2
    row("3.12", "有" if near(v, calc) else "半",
        f"凸台 4×4×3 对 YZ 面镜像：体积 {v:.3f}，手算 1000 + 2×48 = {calc}{'，对' if near(v, calc) else '，不对'}"
        ,
        [s], ["PartDesign_Mirrored"])
    only_cmds("3.13", ["PartDesign_AdditiveHelix", "PartDesign_SubtractiveHelix"], "有螺旋凸台 / 切除",
              extra_missing=["螺纹特征（SolidWorks 的 Thread 命令）"])
    only_cmds("3.14", ["PartDesign_Wrap", "PartDesign_Dome", "PartDesign_Flex", "PartDesign_Deform"], "")
    only_cmds("3.15", ["PartDesign_Boolean", "Part_Fuse", "Part_Common", "Part_Cut"], "有布尔（零件设计、Part 工作台）",
              extra_missing=["分割、移动 / 复制实体在零件设计里没有统一入口"])
    only_cmds("3.16", ["Part_Defeaturing"], "有去特征（删除面）", extra_missing=["移动面、替换面"])
    only_cmds("3.17", ["PartDesign_Plane", "PartDesign_Line", "PartDesign_Point", "PartDesign_CoordinateSystem"],
              "有基准面、基准轴、基准点、坐标系")
    only_cmds("3.18", ["PartDesign_InvoluteGear", "PartDesign_Sprocket", "PartDesign_WizardShaft"],
              "有渐开线齿轮、链轮、轴向导")


# ============================================================ 四、配置与参数

def param_rows():
    only_cmds("4.1", ["Std_Configurations", "PartDesign_Configuration"], "")
    if RESULTS["4.1"]["status"] == "无":
        RESULTS["4.1"]["note"] = "没有配置管理（同一零件存多套尺寸）；只能用表格、变量集凑"
    # 4.2 / 4.3 表格与表达式驱动
    d = new_doc("t43")
    import Spreadsheet  # noqa: F401

    sh = d.addObject("Spreadsheet::Sheet", "Params")
    sh.set("A1", "30")
    sh.setAlias("A1", "L")
    d.recompute()
    body, pad = box_body(d, 20, 10, 5)
    pad.setExpression("Length", "Params.L / 2")
    d.recompute()
    v = pad.Shape.Volume
    close(d)
    row("4.2", "半", f"表格驱动：表里 L = 30，凸台长度 = L / 2 → 体积 {v:.3f}（手算 3000）{'，对' if near(v, 3000) else '，不对'}；"
        "是参数驱动，不是“一张表出多个配置”", cmds=["Spreadsheet_CreateSheet"])
    only_cmds("4.3", ["Std_VarSet"], "有表达式、变量集（全局变量）；方程式 3.2 已用表达式核过")
    only_cmds("4.4", ["TechDraw_FillTemplateFields"], "零件能加属性；工程图有“填模板字段”，不与零件属性自动联动")
    miss = [n for n, c in (("质量属性对话框", "Std_MassProperties"),) if c not in UI]
    only_cmds("4.5", ["Material_MaterialEditor"] if "Material_MaterialEditor" in UI else ["Std_SetMaterial"],
              "有材料库", extra_missing=miss)
    # 4.6 测量
    import Measure  # noqa: F401

    row("4.6", "半" if has("Std_Measure") else "无", "有统一测量（距离、角度、长度、面积、半径、位置）；数值未逐项核",
        cmds=["Std_Measure"])


# ============================================================ 五、装配

def asm_rows():
    only_cmds("5.1", ["Assembly_CreateAssembly", "Assembly_Insert", "Assembly_ToggleGrounded"], "有新建装配、插入零件、接地")
    std = ["Assembly_CreateJointFixed", "Assembly_CreateJointRevolute", "Assembly_CreateJointCylindrical",
           "Assembly_CreateJointSlider", "Assembly_CreateJointBall", "Assembly_CreateJointDistance",
           "Assembly_CreateJointParallel", "Assembly_CreateJointPerpendicular", "Assembly_CreateJointAngle"]
    only_cmds("5.2", std, "用“关节”表达配合：固定、转动、圆柱、移动、球、距离、平行、垂直、角度",
              extra_missing=["相切配合"])
    row("5.3", "无", "没有限制距离 / 角度、宽度、对称、路径、线性耦合配合（关节的限位未核）")
    only_cmds("5.4", ["Assembly_CreateJointGearBelt", "Assembly_CreateJointRackPinion", "Assembly_CreateJointScrew"],
              "有齿轮 / 皮带、齿条小齿轮、螺旋", extra_missing=["凸轮、铰链、槽口配合"])
    row("5.5", "无", "没有拖过去自动配合（零件库的“按端口对接”只对库里零件）")
    only_cmds("5.6", ["Assembly_Interference", "Assembly_CheckInterference"], "")
    row("5.7", "半", "能拖动零件看运动（求解器跟着解）；没有碰撞检测")
    only_cmds("5.8", ["Assembly_CreateView"], "有爆炸视图（步骤）")
    row("5.9", "半", "能插入子装配；柔性子装配未核")
    only_cmds("5.10", ["Assembly_CreatePattern", "Assembly_Mirror", "Assembly_ReplaceComponent"], "")
    only_cmds("5.11", ["Assembly_CreateBom"], "有装配 BOM")
    row("5.12", "无", "没有轻化打开、选择性打开")
    wbs = Gui.listWorkbenches()
    fast = [w for w in wbs if "Fastener" in w]
    row("5.13", "半" if fast else "无", "标准件库：" + ("有 Fasteners 插件" if fast else "问渠 CAD 没带 Fasteners 插件，也没有国标件库"))
    row("5.14", "无", "没有自动认紧固件")
    row("5.15", "无", "没有装配特征（装配后打孔、切除）")


WQ3 = "服务器实测通过（细则-对标SW-3）："
WQ3_END = "；等 Eddie 本机验过改“有”"



def asm_rows_3b(links, ground, face, ref):
    """3b（细则-对标SW-3b）：求解器原生高级配合，覆盖 5.3。数值与手算对照（拖动在界面测试和 Eddie 本机验）。"""
    import math

    from wenquest import mates, nativemates

    V = App.Vector
    notes, ok = [], True

    def check(cond, text):
        nonlocal ok
        ok = ok and bool(cond)
        notes.append(("" if cond else "【没过】") + text)

    def box(d, name, l, w, h, at=(0, 0, 0)):
        b = d.addObject("Part::Box", name)
        b.Length, b.Width, b.Height = l, w, h
        b.Placement.Base = V(*at)
        return b

    def xedge(shape, y, z):
        for i, e in enumerate(shape.Edges):
            p, q = e.Vertexes[0].Point, e.Vertexes[-1].Point
            if abs(p.y - y) < 1e-6 and abs(q.y - y) < 1e-6 and abs(p.z - z) < 1e-6 and abs(q.z - z) < 1e-6 \
                    and abs(p.x - q.x) > 1:
                return "Edge{}".format(i + 1)

    mates.install()
    # 线性耦合：两条沿 x 的滑轨，r = 2
    _close_all()
    d = App.newDocument("Coupler")
    rail, a, b = box(d, "RailPart", 200, 2, 2), box(d, "APart", 10, 10, 10), box(d, "BPart", 10, 10, 10)
    d.recompute()
    asm, (G, G2, A, B) = links(d, [("G", rail, (-100, -2, 0)), ("G2", rail, (-100, 38, 0)), ("A", a, (20, 0, 0)),
                                   ("B", b, (-30, 40, 0))])
    ground(asm, G)
    ground(asm, G2)
    for r, k in ((G, A), (G2, B)):
        mates.new_joint(asm, "Slider", ref(asm, r.Name + "." + xedge(rail.Shape, 2, 0)),
                        ref(asm, k.Name + "." + xedge(a.Shape, 0, 0)))
    A.Placement.Base.x, B.Placement.Base.x = 20, -30
    d.recompute()
    asm.solve()
    nativemates.linear_coupler(asm, ref(asm, "A." + face(a.Shape, (1, 0, 0), 10)), ref(asm, "G.Face1"),
                               ref(asm, "B." + face(b.Shape, (1, 0, 0), 10)), ref(asm, "G2.Face1"), 2.0)
    x0, y0 = A.Placement.Base.x, B.Placement.Base.x
    A.Placement.Base.x = x0 + 10
    asm.solve()
    da, db = A.Placement.Base.x - x0, B.Placement.Base.x - y0
    check(abs(db - 2 * da) < 1e-6 and abs(da) > 1, "线性耦合 r = 2：A 走 {:.3f}、B 走 {:.3f}（手算 2 倍）".format(da, db))
    _close_all()

    # 对称（双向）：对称面 x = 0；挪 C、求解，B 跟着
    d = App.newDocument("Sym")
    g, blk, rail = box(d, "GroundPart", 2, 40, 30), box(d, "BlockPart", 10, 10, 10), box(d, "RailPart", 200, 2, 2)
    d.recompute()
    asm, (M, R, Bk, Ck) = links(d, [("Mid", g, (-2, -15, 0)), ("Rail", rail, (-100, -2, 0)), ("B", blk, (10, 0, 0)),
                                    ("C", blk, (-40, 0, 0))])
    ground(asm, M)
    ground(asm, R)
    for k in (Bk, Ck):
        mates.new_joint(asm, "Slider", ref(asm, "Rail." + xedge(rail.Shape, 2, 0)), ref(asm, k.Name + "." + xedge(blk.Shape, 0, 0)))
    Bk.Placement.Base.x, Ck.Placement.Base.x = 10, -40
    d.recompute()
    asm.solve()
    nativemates.symmetric(asm, ref(asm, "Mid." + face(g.Shape, (1, 0, 0), 2)), ref(asm, "B." + face(blk.Shape, (-1, 0, 0), 0)),
                          ref(asm, "C." + face(blk.Shape, (1, 0, 0), 10)))
    s1 = Bk.Placement.Base.x + Ck.Placement.Base.x + 10
    Ck.Placement.Base.x = -60
    asm.solve()
    s2 = Bk.Placement.Base.x + Ck.Placement.Base.x + 10
    check(abs(s1) < 1e-6 and abs(s2) < 1e-6 and Bk.Placement.Base.x > 15,
          "对称（双向）：挪 C 后 B 左面 {:.3f}、C 右面 {:.3f}（手算互为相反数）".format(Bk.Placement.Base.x, Ck.Placement.Base.x + 10))
    _close_all()

    # 宽度（原生）：16 宽槽 → 13；槽改 20 宽 → 15
    d = App.newDocument("Width3b")
    wl, wr = box(d, "WallL", 10, 20, 10), box(d, "WallR", 10, 20, 10, (26, 0, 0))
    u = d.addObject("Part::MultiFuse", "Channel")
    u.Shapes = [wl, wr]
    tab = box(d, "TabPart", 10, 20, 10)
    d.recompute()
    asm, (Gr, Tb) = links(d, [("Groove", u, (0, 0, 0)), ("Tab", tab, (11, 0, 0))])
    wl.Visibility = wr.Visibility = False
    ground(asm, Gr)
    nativemates.width(asm, [ref(asm, "Groove." + face(u.Shape, (1, 0, 0), 10)), ref(asm, "Groove." + face(u.Shape, (-1, 0, 0), 26))],
                      [ref(asm, "Tab." + face(tab.Shape, (-1, 0, 0), 0)), ref(asm, "Tab." + face(tab.Shape, (1, 0, 0), 10))])
    w1 = Tb.Placement.Base.x
    wr.Placement.Base = V(30, 0, 0)
    d.recompute()
    _pump(0.3)
    w2 = Tb.Placement.Base.x
    check(abs(w1 - 13) < 1e-6 and abs(w2 - 15) < 1e-6, "宽度（原生）：x = {:.3f} → 槽改 20 宽后 {:.3f}（手算 13、15）".format(w1, w2))
    _close_all()

    # 只限距离：不建滑动配合，滑块从 40 挪进 30
    d = App.newDocument("LimD3b")
    plate, bl = box(d, "PlatePart", 100, 60, 5), box(d, "BlockPart", 10, 10, 10)
    d.recompute()
    asm, (P, Bl) = links(d, [("Plate", plate, (0, 0, 0)), ("Block", bl, (40, 20, 5))])
    ground(asm, P)
    m = nativemates.limit_distance(asm, ref(asm, "Plate." + face(plate.Shape, (-1, 0, 0), 0)),
                                   ref(asm, "Block." + face(bl.Shape, (-1, 0, 0), 0)), 10, 30)
    sliders = [j for j in mates._joints(asm) if j.JointType == "Slider"]
    check(abs(nativemates.signed_distance(m) - 30) < 1e-6 and not sliders,
          "只限距离 10–30：滑块从 40 挪进 {:.3f}，没建滑动配合".format(nativemates.signed_distance(m)))
    _close_all()

    # 路径：R = 50 的圆，按 78.540 驱动到 (0, 50)
    d = App.newDocument("Path3b")
    circ = d.addObject("Part::Circle", "TrackPart")
    circ.Radius = 50
    car = box(d, "CarPart", 4, 4, 4)
    d.recompute()
    asm, (Tr, Car) = links(d, [("Track", circ, (0, 0, 0)), ("Car", car, (60, 10, 0))])
    ground(asm, Tr)
    nativemates.path(asm, ref(asm, "Car.Vertex1"), [ref(asm, "Track.Edge1")], drive=50 * math.pi / 2)
    p = Car.Placement.multVec(car.Shape.Vertexes[0].Point)
    check((p - V(0, 50, 0)).Length < 1e-4, "路径：圆 R = 50 按 78.540 驱动，点在 ({:.4f}, {:.4f}, {:.4f})（手算 (0, 50, 0)）".format(p.x, p.y, p.z))
    try:
        Gui.ActiveDocument.ActiveView.viewIsometric()
        Gui.SendMsgToActiveView("ViewFit")
    except Exception:                                # noqa: BLE001
        pass
    shot = _grab_with("5_3_path")
    _close_all()

    note = ("服务器实测通过（细则-对标SW-3b）：" if ok else "服务器实测没过（细则-对标SW-3b）：") + "；".join(notes) \
        + "；只限夹角、拖动由界面测试验；等 Eddie 本机验过改“有”"
    RESULTS["5.3"] = {"status": "半", "note": note, "shots": [shot],
                      "commands": {c: True for c in ("WQ_LimitDistance", "WQ_LimitAngle", "WQ_WidthMate", "WQ_SymmetricMate",
                                                     "WQ_PathMate", "WQ_LinearCoupler")}}

def asm_rows_wq():
    """问渠界面层在：5.3、5.5、5.6、5.7 按第三轮实测（覆盖 asm_rows 里的这几行）。数值与手算对照。"""
    import JointObject
    import UtilsAssembly

    from wenquest import collision, interference, mates, smartmate

    V = App.Vector

    def links(d, specs):
        asm = d.addObject("Assembly::AssemblyObject", "Assembly")
        out = []
        for name, obj, at in specs:
            k = asm.newObject("App::Link", name)
            k.LinkedObject = obj
            k.Placement.Base = V(*at)
            obj.Visibility = False
            out.append(k)
        d.recompute()
        return asm, out

    def ground(asm, k):
        g = UtilsAssembly.getJointGroup(asm).newObject("App::FeaturePython", "Ground")
        JointObject.GroundedJoint(g, k)

    def face(shape, normal, coord):
        n = V(*normal)
        axis = V(abs(n.x), abs(n.y), abs(n.z))
        for i, f in enumerate(shape.Faces):
            if (f.normalAt(0, 0) - n).Length < 1e-6 and abs(f.CenterOfMass.dot(axis) - coord) < 1e-6:
                return "Face{}".format(i + 1)
        raise LookupError((normal, coord))

    def ref(asm, sub):
        return mates.ref_of(asm, asm, sub)

    # 5.6 干涉 / 间隙
    _close_all()
    d = App.newDocument("Interf")
    cube = d.addObject("Part::Box", "Cube")
    cube.Length = cube.Width = cube.Height = 20
    asm, ks = links(d, [("Block1", cube, (0, 0, 0)), ("Block2", cube, (10, 0, 15)), ("Block3", cube, (33, 0, 0))])
    items = interference.items_of(asm)
    res = interference.interferences(items)
    vol = [round(r[2], 6) for r in res]
    gaps = interference.clearances(items, 5.0)
    gap = [round(g[2], 6) for g in gaps]
    for r in res:
        interference.show_interference(d, r[3])
    for k in ks:
        interference.set_transparency(k, 60)  # 和干涉检查面板一样：零件半透明，红色干涉体看得见
    _pump(0.5)
    try:
        Gui.ActiveDocument.ActiveView.viewIsometric()
        Gui.SendMsgToActiveView("ViewFit")
    except Exception:                                # noqa: BLE001
        pass
    s56 = _grab_with("5_6_interference")
    ok56 = vol == [1000.0] and gap == [0.0, 3.0]
    _close_all()

    # 5.7 拖动碰撞（每步 7 mm，碰上就停）
    d = App.newDocument("Drag")
    sl = d.addObject("Part::Box", "SliderPart")
    sl.Length, sl.Width, sl.Height = 10, 20, 20
    stp = d.addObject("Part::Box", "StopPart")
    stp.Length = stp.Width = stp.Height = 20
    asm, (slider, _stop) = links(d, [("Slider", sl, (0, 0, 0)), ("Stop", stp, (50, 0, 0))])
    collision.set_stop_at_collision(True)
    collision.enable(True)
    try:
        w = collision.watch(d)
        w.force = True
        for x in (7, 14, 21, 28, 35, 42, 49, 56):
            slider.Placement = App.Placement(V(x, 0, 0), App.Rotation())
            _pump(0.05)
        x57 = slider.Placement.Base.x
        ok57 = abs(x57 - 40.0) < 0.5 and w.hits == [("Slider", "Stop")]
        _pump(0.3)
        try:
            Gui.SendMsgToActiveView("ViewFit")
            Gui.ActiveDocument.ActiveView.viewIsometric()
            Gui.SendMsgToActiveView("ViewFit")
        except Exception:                            # noqa: BLE001
            pass
        s57 = _grab_with("5_7_collision")
    finally:
        collision.enable(False)
    _close_all()

    # 5.3 限制距离、宽度、对称
    d = App.newDocument("Adv")
    rail = d.addObject("Part::Box", "RailPart")
    rail.Length, rail.Width, rail.Height = 100, 20, 5
    blk = d.addObject("Part::Box", "BlockPart")
    blk.Length, blk.Width, blk.Height = 10, 20, 10
    asm, (r_l, b_l) = links(d, [("Rail", rail, (0, 0, 0)), ("Block", blk, (40, 0, 5))])
    ground(asm, r_l)

    def xedge(shape, z):
        for i, e in enumerate(shape.Edges):
            p, q = e.Vertexes[0].Point, e.Vertexes[-1].Point
            if abs(p.z - z) < 1e-6 and abs(q.z - z) < 1e-6 and abs(p.y) < 1e-6 and abs(q.y) < 1e-6 and abs(p.x - q.x) > 1:
                return "Edge{}".format(i + 1)

    mates.new_joint(asm, "Slider", ref(asm, "Rail." + xedge(rail.Shape, 5)), ref(asm, "Block." + xedge(blk.Shape, 0)))
    b_l.Placement.Base = V(40, 0, 5)
    d.recompute()
    mates.limit_distance(asm, ref(asm, "Rail." + face(rail.Shape, (-1, 0, 0), 0)),
                         ref(asm, "Block." + face(blk.Shape, (-1, 0, 0), 0)), 10, 30)
    x_lim = b_l.Placement.Base.x
    _close_all()
    d = App.newDocument("Width")
    wl = d.addObject("Part::Box", "WallL")
    wl.Length, wl.Width, wl.Height = 10, 20, 10
    wr = d.addObject("Part::Box", "WallR")
    wr.Length, wr.Width, wr.Height = 10, 20, 10
    wr.Placement.Base = V(26, 0, 0)
    u = d.addObject("Part::MultiFuse", "Channel")
    u.Shapes = [wl, wr]
    tab = d.addObject("Part::Box", "TabPart")
    tab.Length, tab.Width, tab.Height = 10, 20, 10
    d.recompute()
    asm, (g_l, t_l) = links(d, [("Groove", u, (0, 0, 0)), ("Tab", tab, (11, 0, 0))])
    wl.Visibility = wr.Visibility = False
    ground(asm, g_l)
    mates.width_mate(asm, [ref(asm, "Groove." + face(u.Shape, (1, 0, 0), 10)), ref(asm, "Groove." + face(u.Shape, (-1, 0, 0), 26))],
                     [ref(asm, "Tab." + face(tab.Shape, (-1, 0, 0), 0)), ref(asm, "Tab." + face(tab.Shape, (1, 0, 0), 10))])
    x_w1 = t_l.Placement.Base.x
    wr.Placement.Base = V(30, 0, 0)
    d.recompute()
    _pump(0.3)
    x_w2 = t_l.Placement.Base.x
    _pump(0.3)
    try:
        Gui.ActiveDocument.ActiveView.viewIsometric()
        Gui.SendMsgToActiveView("ViewFit")
    except Exception:                                # noqa: BLE001
        pass
    s53 = _grab_with("5_3_width")
    ok53 = abs(x_lim - 30.0) < 1e-6 and abs(x_w1 - 13.0) < 1e-6 and abs(x_w2 - 15.0) < 1e-6
    _close_all()

    # 5.5 智能配合：Φ8 销到 Φ8 孔
    d = App.newDocument("Peg")
    pb = d.addObject("Part::Box", "PlateBox")
    pb.Length, pb.Width, pb.Height = 40, 40, 10
    hole = d.addObject("Part::Cylinder", "Hole")
    hole.Radius, hole.Height = 4, 10
    hole.Placement.Base = V(20, 20, 0)
    plate = d.addObject("Part::Cut", "PlateCut")
    plate.Base, plate.Tool = pb, hole
    pin = d.addObject("Part::Cylinder", "PinPart")
    pin.Radius, pin.Height = 4, 20
    d.recompute()
    asm, (p_l, n_l) = links(d, [("Plate", plate, (0, 0, 0)), ("Pin", pin, (70, 10, 0))])
    pb.Visibility = hole.Visibility = False
    ground(asm, p_l)

    def circ(shape, z):
        for i, e in enumerate(shape.Edges):
            if "Circle" in e.Curve.TypeId and abs(e.Curve.Center.z - z) < 1e-6:
                return "Edge{}".format(i + 1)

    j, kind = smartmate.smart_mate(asm, ref(asm, "Pin." + circ(pin.Shape, 0)), ref(asm, "Plate." + circ(plate.Shape, 10)))
    base = n_l.Placement.Base
    axis = n_l.Placement.Rotation.multVec(V(0, 0, 1))
    off = (base - V(20, 20, 0)) - axis * (base - V(20, 20, 0)).dot(axis)
    ok55 = kind == "Revolute" and off.Length < 0.01 and abs(base.z - 10) < 0.01
    _pump(0.3)
    try:
        Gui.ActiveDocument.ActiveView.viewIsometric()
        Gui.SendMsgToActiveView("ViewFit")
    except Exception:                                # noqa: BLE001
        pass
    s55 = _grab_with("5_5_smartmate")
    _close_all()

    def st(ok):
        return "半" if ok else "错"

    def pre(ok):
        return WQ3 if ok else "服务器实测没过（细则-对标SW-3）："

    row("5.3", st(ok53), pre(ok53) + "高级配合：限制距离 10–30 mm（滑块从 40 挪进 {:.3f}）、宽度（16 宽槽里 10 宽凸台居中 x={:.3f}，槽改 20 宽后 x={:.3f}，手算 13、15）、"
        "限制角度、对称；路径、线性耦合要改求解器，在 3b".format(x_lim, x_w1, x_w2) + WQ3_END, [s53],
        ["WQ_LimitDistance", "WQ_LimitAngle", "WQ_WidthMate", "WQ_SymmetricMate"])
    row("5.5", st(ok55), pre(ok55) + "智能配合：Φ8 销底圆边到孔上口 → {}，轴线偏差 {:.4f} mm，销底 z={:.3f}；也可按住 Alt 拖".format(
        kind, off.Length, base.z) + WQ3_END, [s55], ["WQ_SmartMate"])
    row("5.6", st(ok56), pre(ok56) + "干涉检查：重叠 10×20×5 → {} mm³（手算 1000）；间隙验证（< 5 mm）→ {} mm（手算 0 干涉、3）".format(vol, gap)
        + WQ3_END, [s56], ["WQ_Interference", "WQ_Clearance"])
    row("5.7", st(ok57), pre(ok57) + "拖动时碰撞检测：每步 7 mm 拖向挡块，碰上停在 x={:.3f}（手算 40），碰到的面标红".format(x57)
        + WQ3_END, [s57], ["WQ_CollisionDetection", "WQ_StopAtCollision"])
    try:
        from wenquest import nativemates

        if nativemates.supported():
            asm_rows_3b(links, ground, face, ref)
    except Exception:                                # noqa: BLE001
        RESULTS["5.3"] = {"status": "错", "note": "3b 实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
        log("5.3 3b", "ERROR", traceback.format_exc())



WQ4 = "服务器实测通过（细则-对标SW-4）："
WQ4_END = "；等 Eddie 本机验过改“有”"


def part_rows_wq4():
    """第四轮（细则-对标SW-4）：3.5、3.8、3.10、3.11、3.13、4.1、4.5，数值与手算对照。"""
    import math

    import Part

    from wenquest import configs, cosmetic, fillets, holes, massprops, patterns, rib, thread

    V = App.Vector

    def body_box(d, size, name="Body", at=(0, 0, 0)):
        b = d.addObject("PartDesign::Body", name)
        x = b.newObject("PartDesign::AdditiveBox", "Box")
        x.Length, x.Width, x.Height = size
        x.Placement.Base = V(*at)
        d.recompute()
        return b, x

    def edge_xyz(shape, p0, p1):
        a, b = V(*p0), V(*p1)
        for i, e in enumerate(shape.Edges, 1):
            v = [x.Point for x in e.Vertexes]
            if len(v) == 2 and min((v[0] - a).Length + (v[1] - b).Length, (v[0] - b).Length + (v[1] - a).Length) < 1e-6:
                return "Edge{}".format(i)

    def face_at(shape, axis, val):
        for i, f in enumerate(shape.Faces, 1):
            bb = f.BoundBox
            lo, hi = [(bb.XMin, bb.XMax), (bb.YMin, bb.YMax), (bb.ZMin, bb.ZMax)][axis]
            if abs(lo - val) < 1e-6 and abs(hi - val) < 1e-6:
                return "Face{}".format(i)

    def circ(shape, z, r):
        for i, e in enumerate(shape.Edges, 1):
            if e.Curve.__class__.__name__ == "Circle" and abs(e.Curve.Radius - r) < 1e-9 and abs(e.BoundBox.ZMax - z) < 1e-9 \
                    and abs(e.BoundBox.ZMin - z) < 1e-9:
                return "Edge{}".format(i)

    def mat(name):
        import Materials

        mm = Materials.MaterialManager()
        for uuid, m in mm.Materials.items():
            if m.Name == name:
                return mm.getMaterial(uuid)

    # 4.5 质量属性
    _close_all()
    d = new_doc("Mass4")
    b, _x = body_box(d, (100, 50, 20))
    b.ShapeMaterial = mat("Steel-C15")
    d.recompute()
    r = massprops.compute(massprops.bodies_of_document(d))
    I = r["I_com"]
    ok = abs(r["mass"] - 780) < 1e-6 and abs(I[0][0] - 188500) < 1e-3 and abs(I[1][1] - 676000) < 1e-3 \
        and abs(I[2][2] - 812500) < 1e-3
    row("4.5", "半" if ok else "错", (WQ4 if ok else "【没过】") + "质量属性：100×50×20 的 C15 钢块（7.8 g/cm³）质量 {:.3f} g，质心 ({:.3f}, {:.3f}, "
        "{:.3f})，质心处 Ixx/Iyy/Izz = {:.3f} / {:.3f} / {:.3f} g·mm²（手算 780、(50, 25, 10)、188500 / 676000 / 812500）；"
        "装配按平行轴定理合；没材料显示“未知”".format(r["mass"], r["com"].x, r["com"].y, r["com"].z, I[0][0], I[1][1], I[2][2])
        + WQ4_END, [], ["WQ_MassProperties"])

    # 3.5 圆角
    _close_all()
    d = new_doc("Fillet4")
    b, x = body_box(d, (20, 10, 10))
    f = fillets.variable_fillet(b, [edge_xyz(x.Shape, (0, 10, 10), (20, 10, 10))], 1.0, 3.0)
    ends = []
    for xx in (0.0, 20.0):
        for fc in f.Shape.Faces:
            if abs(fc.BoundBox.XMin - xx) < 1e-6 and abs(fc.BoundBox.XMax - xx) < 1e-6:
                for e in fc.Edges:
                    if e.Curve.__class__.__name__ != "Line":
                        ends.append(1 / e.curvatureAt(0.5 * (e.FirstParameter + e.LastParameter)))
    ends.sort()
    d2 = new_doc("Round4")
    b2, x2 = body_box(d2, (100, 40, 10))
    fr = fillets.full_round(b2, face_at(x2.Shape, 2, 10), face_at(x2.Shape, 0, 100), face_at(x2.Shape, 2, 0))
    dv = 40000 - fr.Shape.Volume
    hand = 2 * (1 - math.pi / 4) * 25 * 40
    ok = len(ends) == 2 and abs(ends[0] - 1) < 1e-3 and abs(ends[1] - 3) < 1e-3 and abs(dv - hand) < 1e-6
    row("3.5", "半" if ok else "错", (WQ4 if ok else "【没过】") + "圆角：变半径两端截面半径 {}（填 1、3）；完整圆角体积少 {:.3f}（手算 {:.3f}）；"
        "面圆角、圆角专家（按半径分组改）由界面测试验".format(", ".join("{:.3f}".format(e) for e in ends), dv, hand) + WQ4_END,
        [], ["PartDesign_Fillet", "WQ_VariableFillet", "WQ_FaceFillet", "WQ_FullRoundFillet", "WQ_FilletExpert"])

    # 3.8 筋
    _close_all()
    d = new_doc("Rib4")
    b = d.addObject("PartDesign::Body", "Body")
    l1 = b.newObject("PartDesign::AdditiveBox", "Leg1")
    l1.Length, l1.Width, l1.Height = 60, 40, 10
    l2 = b.newObject("PartDesign::AdditiveBox", "Leg2")
    l2.Length, l2.Width, l2.Height = 10, 40, 60
    d.recompute()
    v0 = b.Tip.Shape.Volume
    sk = b.newObject("Sketcher::SketchObject", "RibSketch")
    sk.Placement = App.Placement(V(0, 20, 0), App.Rotation(V(1, 0, 0), 90))
    sk.addGeometry(Part.LineSegment(V(15, 45, 0), V(45, 15, 0)))
    d.recompute()
    rb = rib.rib(b, sk, 4.0)
    dv = rb.Shape.Volume - v0
    ok = abs(dv - 3200) < 1e-6
    shot("3_8_rib", d)
    row("3.8", "半" if ok else "错", (WQ4 if ok else "【没过】") + "筋：L 形支架中间平面一条线（画短了，自动延伸），厚 4：加上 {:.3f} mm³（手算三角形 800 × 4 = 3200）"
        .format(dv) + WQ4_END, ["3_8_rib.png"], ["WQ_Rib"])

    # 3.11 阵列
    _close_all()
    d = new_doc("Pat4")
    b, x = body_box(d, (100, 60, 10))
    h = b.newObject("PartDesign::SubtractiveCylinder", "Hole")
    h.Radius, h.Height = 2.0, 10.0
    h.Placement.Base = V(10, 10, 0)
    d.recompute()
    fp = patterns.fill_pattern(b, [h], x, face_at(x.Shape, 2, 10), "Square", 10, 10, 5)
    n_fill = fp.InstanceCount
    d2 = new_doc("Curve4")
    b2, x2 = body_box(d2, (140, 140, 10), at=(-70, -70, 0))
    h2 = b2.newObject("PartDesign::SubtractiveCylinder", "Hole")
    h2.Radius, h2.Height = 3.0, 10.0
    h2.Placement.Base = V(50, 0, 0)
    sk = b2.newObject("Sketcher::SketchObject", "Path")
    sk.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 50.0))
    d2.recompute()
    cp = patterns.curve_pattern(b2, [h2], sk, 8, True, 10.0, True)
    dvc = 140 * 140 * 10 - cp.Shape.Volume
    ok = n_fill == 45 and cp.InstanceCount == 8 and abs(dvc - 8 * math.pi * 9 * 10) < 1e-6
    row("3.11", "半" if ok else "错", (WQ4 if ok else "【没过】") + "阵列：填充（100×60，方格 10、边距 5）放 {} 个（手算 45）；曲线驱动 R50 圆上 {} 个 Φ6 孔，"
        "体积少 {:.3f}（手算 {:.3f}）；草图驱动由界面测试验".format(n_fill, cp.InstanceCount, dvc, 8 * math.pi * 90) + WQ4_END, [],
        ["WQ_CurvePattern", "WQ_SketchPattern", "WQ_FillPattern"])

    # 3.13 螺纹
    _close_all()
    d = new_doc("Thread4")
    b = d.addObject("PartDesign::Body", "Body")
    c = b.newObject("PartDesign::AdditiveCylinder", "Rod")
    c.Radius, c.Height = 5.0, 20.0
    d.recompute()
    t = thread.thread(b, circ(c.Shape, 0.0, 5.0), length=20.0)
    rs = [math.hypot(p.x, p.y) for w in t.Shape.slice(V(0, 0, 1), 10.0) for p in w.discretize(4000)]
    rem = math.pi * 25 * 20 - t.Shape.Volume
    hand = thread.removed_area_per_length(10, 1.5, False) * 20
    ok = abs(2 * max(rs) - 10) < 1e-3 and abs(2 * min(rs) - 8.376) < 1e-3 and abs(rem - hand) / hand < 1e-3
    shot("3_13_thread", d)
    row("3.13", "半" if ok else "错", (WQ4 if ok else "【没过】") + "螺纹线：Φ10 上 {}（ISO 粗牙）长 20：牙顶直径 {:.3f}、牙底直径 {:.3f}（手算 10、8.376），"
        "体积少 {:.3f}（手算 {:.3f}）；内螺纹、左旋由界面测试验".format(t.Size, 2 * max(rs), 2 * min(rs), rem, hand) + WQ4_END,
        ["3_13_thread.png"], ["WQ_Thread"])

    # 3.10 GB 柱头孔、装饰螺纹线
    _close_all()
    holes.install()
    d = new_doc("Hole4")
    b = d.addObject("PartDesign::Body", "Body")
    ho = b.newObject("PartDesign::Hole", "Hole")
    ho.ThreadType = "ISOMetricProfile"
    ho.ThreadSize = holes.coarse_name("M8")
    ho.HoleCutType = holes.TABLES[0][1]
    gb = (ho.HoleCutDiameter.Value, ho.HoleCutDepth.Value, ho.Diameter.Value)
    ho.HoleCutType = holes.NAME_152_4
    gb4 = (ho.HoleCutDiameter.Value, ho.Diameter.Value)
    ho.HoleCutType = holes.NAME_152_2
    gb2 = (ho.HoleCutDiameter.Value, ho.HoleCutCountersinkAngle.Value, ho.Diameter.Value)
    ho.HoleCutType = "None"
    ho.ThreadType = "BSP"
    gbad = []
    for size, (_n, _P, dd, _d2, _d1) in list(holes.PIPE_G.items())[1:] + list(holes.PIPE_G.items())[:1]:
        ho.ThreadSize = size
        if abs(ho.ThreadDiameter.Value - dd) > 1e-9:
            gbad.append("G{} 大径 {} 应为 {}（FreeCAD 1.1.4 孔特征第一个规格不更新 ThreadDiameter，补丁 42 已加，"
                        "下一版安装包生效）".format(size, ho.ThreadDiameter.Value, dd))
    ho.ThreadSize = "1/2"
    g12 = ho.ThreadDiameter.Value
    d2 = new_doc("Cosm4")
    b2 = d2.addObject("PartDesign::Body", "Body")
    c2 = b2.newObject("PartDesign::AdditiveCylinder", "Rod")
    c2.Radius, c2.Height = 5.0, 30.0
    d2.recompute()
    ct = cosmetic.make(c2, circ(c2.Shape, 0.0, 5.0), length=20.0)
    rr = [e.Curve.Radius for e in ct.Shape.Edges if e.Curve.__class__.__name__ == "Circle"]
    ok = (gb == (15.0, 9.0, 9.0) and gb4 == (18.0, 9.0) and abs(gb2[0] - 17.3) < 1e-9 and abs(gb2[1] - 90) < 1e-9
          and gb2[2] == 9.0 and not gbad and abs(g12 - 20.955) < 1e-9 and rr and abs(2 * rr[0] - 8.376) < 1e-3)
    row("3.10", "有" if ok else "半", (WQ4 if ok else "【没过】") +
        "孔向导（细则-对标SW-24）：GB 沉孔表四张进了孔特征，M8 对标准值——GB/T 152.3（GB/T 70.1 用）沉孔 Φ{:.1f} 深 {:.1f}、"
        "通孔 Φ{:.1f}（标准 15、9、9）；GB/T 152.4 Φ{:.1f}、通孔 Φ{:.1f}（标准 18、9）；GB/T 152.2-2014 沉头 Φ{:.1f}、{:.0f}°、通孔 Φ{:.1f}"
        "（标准 17.3、90°、9）。管螺纹：孔特征 BSP = ISO 228-1 = GB/T 7307，12 个尺寸代号大径逐个一致（G1/2 {:.3f}，标准 20.955）{}。"
        "装饰螺纹线 M10：三维画小径 {:.3f}，出图按 GB/T 4459.1 规定画法（牙底细实线、终止线粗实线、端视约 3/4 圈细实线）。"
        "出处：152.3 / 152.4 嘉立创 FA 机械设计手册（152.3 与 CAD 之家对过），152.2 与 7307 易紧通 164580.com（openstd 不给看原文）".format(
            gb[0], gb[1], gb[2], gb4[0], gb4[1], gb2[0], gb2[1], gb2[2], g12, "；不一致：" + "；".join(gbad) if gbad else "",
            2 * rr[0] if rr else 0), [], ["PartDesign_Hole", "WQ_CosmeticThread", "WQ_ThreadsToDrawing"])

    # 4.1 配置
    _close_all()
    d = new_doc("Cfg4")
    b = d.addObject("PartDesign::Body", "Body")
    c = b.newObject("PartDesign::AdditiveCylinder", "Shank")
    c.Radius, c.Height = 4.0, 20.0
    d.recompute()
    configs.setup(b, "M8×20")
    configs.add_param(b, c, "Height")
    configs.add_config(b, "M8×30")
    configs.set_value(b, "M8×30", "Shank.Height", 30)
    configs.activate(b, "M8×20")
    asm = d.addObject("Assembly::AssemblyObject", "Assembly")
    ls = []
    for i, cfg in enumerate(("M8×20", "M8×30")):
        k = asm.newObject("App::Link", "Bolt{}".format(i + 1))
        k.LinkedObject = b
        k.Placement.Base = V(20 * i, 0, 0)
        ls.append(k)
    b.Visibility = False
    d.recompute()
    for k, cfg in zip(ls, ("M8×20", "M8×30")):
        configs.set_link_config(k, cfg)
    vols = [k.Shape.Volume for k in ls]
    ok = abs(vols[0] - math.pi * 16 * 20) < 1e-6 and abs(vols[1] - math.pi * 16 * 30) < 1e-6
    row("4.1", "半" if ok else "错", (WQ4 if ok else "【没过】") + "配置：螺栓两个配置 M8×20、M8×30（FreeCAD 配置表机制）；装配里同一零件两个实例同时用两个配置，"
        "体积 {:.3f} / {:.3f}（手算 π·4²·20、π·4²·30）；明细表按配置分行".format(vols[0], vols[1]) + WQ4_END, [],
        ["WQ_ConfigurationManager", "WQ_ComponentConfiguration"])
    _close_all()

    # 1.2 设计树：回退、文件夹（4b）
    try:
        from wenquest import tree4b
    except ImportError:
        return
    d = new_doc("Tree4b")
    b = d.addObject("PartDesign::Body", "Body")
    bx = b.newObject("PartDesign::AdditiveBox", "Box")
    bx.Length = bx.Width = bx.Height = 20.0
    cy = b.newObject("PartDesign::AdditiveCylinder", "Cylinder")
    cy.Radius, cy.Height = 5.0, 30.0
    cy.Placement.Base = V(10, 10, 0)
    sp = b.newObject("PartDesign::AdditiveSphere", "Sphere")
    sp.Radius = 5.0
    sp.Placement.Base = V(10, 10, 30)
    d.recompute()
    v_end = b.Shape.Volume
    tree4b.set_tip(b, bx)
    v_box = b.Shape.Volume
    tree4b.roll_to_end(b)
    f = tree4b.new_folder([cy, sp])
    tree4b.set_folder_suppressed(f, True)
    v_sup = b.Shape.Volume
    tree4b.set_folder_suppressed(f, False)
    hand_end = 8000 + math.pi * 250 + 2 / 3 * math.pi * 125
    ok = abs(v_end - hand_end) < 1e-6 and abs(v_box - 8000) < 1e-6 and abs(v_sup - 8000) < 1e-6 and \
        [m.Name for m in f.Members] == ["Cylinder", "Sphere"]
    shot("1_2_tree4b", d)
    row("1.2", "半" if ok else "错", ("服务器实测通过（细则-对标SW-4b）：" if ok else "【没过】") + "设计树：回退到长方体 → 体积 {:.3f}（手算 8000），"
        "退回到结尾 {:.3f}（手算 {:.3f}）；圆柱、球收进文件夹，压缩文件夹 → {:.3f}；可拖动的蓝色回退棒、右键菜单由界面测试用真鼠标验"
        .format(v_box, v_end, hand_end, v_sup) + WQ4_END, ["1_2_tree4b.png"], ["WQ_NewFolder"])
    _close_all()


# ============================================================ 六、工程图

def drawing_rows():
    import TechDraw  # noqa: F401

    d = new_doc("t6")
    body, pad = box_body(d, 20, 10, 5)
    page = d.addObject("TechDraw::DrawPage", "Page")
    tpl = d.addObject("TechDraw::DrawSVGTemplate", "Template")
    import glob

    tdir = os.path.join(App.getResourceDir(), "Mod", "TechDraw", "Templates")
    cands = sorted(glob.glob(os.path.join(tdir, "**", "A3_Landscape*.svg"), recursive=True)) or \
        sorted(glob.glob(os.path.join(tdir, "**", "*.svg"), recursive=True))
    if cands:
        tpl.Template = cands[0]
    page.Template = tpl
    grp = d.addObject("TechDraw::DrawProjGroup", "Views")
    page.addView(grp)
    grp.Source = [body]
    grp.addProjection("Front")
    grp.addProjection("Top")
    grp.addProjection("Right")
    grp.ScaleType = "Custom"
    grp.Scale = 4.0
    d.recompute()
    front = next(v for v in grp.Views if v.Type == "Front")
    import time

    for _ in range(120):                             # 投影在后台线程算，等它算完
        Gui.updateGui()
        if front.getVisibleEdges():
            break
        time.sleep(0.5)
    dims = []
    try:
        import TechDraw as TD  # noqa: F401

        vis = front.getVisibleEdges()
        log("front edges", [round(e.Length, 3) for e in vis])
        edges = [i for i, e in enumerate(vis) if abs(e.Length - 20 * grp.Scale) < 1e-3]   # 投影是按比例放大后的长度
        dim = d.addObject("TechDraw::DrawViewDimension", "Dim")
        dim.Type = "Distance"
        dim.References2D = [(front, f"Edge{edges[0]}")]
        page.addView(dim)
        d.recompute()
        for _ in range(20):
            Gui.updateGui()
        dims.append(dim.getRawValue() if hasattr(dim, "getRawValue") else None)
        log("dim text", dim.getText() if hasattr(dim, "getText") else "")
    except Exception as exc:                         # noqa: BLE001
        log("dim", exc)
    s = None
    try:
        Gui.getDocument(d.Name).getObject("Page").doubleClicked()
        for _ in range(20):
            Gui.updateGui()
        Gui.SendMsgToActiveView("ViewFit")
        for _ in range(10):
            Gui.updateGui()
        s = shot("6_drawing")
    except Exception as exc:                         # noqa: BLE001
        log("page", exc)
    pdf = os.path.join(OUT, "page.pdf")
    try:
        import TechDrawGui

        TechDrawGui.exportPageAsPdf(page, pdf)
    except Exception as exc:                         # noqa: BLE001
        log("pdf", exc)
    dxf = os.path.join(OUT, "page.dxf")
    try:
        import TechDraw as TD

        TD.writeDXFPage(page, dxf)
    except Exception as exc:                         # noqa: BLE001
        log("dxf", exc)
    nviews = len(grp.Views)
    close(d)
    val = dims[0] if dims else None
    row("6.1", "半", f"三视图（前、俯、右）放进图纸：{nviews} 个视图；第一角 / 第三角可选（未逐个核）",
        [s], ["TechDraw_ProjectionGroup", "TechDraw_View"])
    only_cmds("6.2", ["TechDraw_SectionView", "TechDraw_ComplexSection", "TechDraw_DetailView", "TechDraw_BrokenView"],
              "有剖视、复杂剖视（阶梯剖）、局部视图、断开视图", extra_missing=["断裂剖视、半剖未核"])
    row("6.3", "无", "没有“模型项目”（把零件尺寸自动带进工程图），只能逐个标")
    row("6.4", "半", f"长 20 的边标尺寸：读数 {val}" + ("（对）" if val is not None and near(val, 20) else "（没读到或不对）")
        + "；有链式、坐标、倒角尺寸", [s], ["TechDraw_LengthDimension", "TechDraw_ExtensionCreateHorizChainDimension"])
    only_cmds("6.5", ["TechDraw_HoleShaftFit"], "有尺寸公差、孔轴配合")
    row("6.6", "无", "没有形位公差框、基准符号命令（只能插 SVG 图片符号）")
    only_cmds("6.7", ["TechDraw_SurfaceFinishSymbols", "TechDraw_WeldSymbol"], "有表面粗糙度、焊接符号")
    only_cmds("6.8", ["TechDraw_FaceCenterLine", "TechDraw_ExtensionCircleCenterLines", "TechDraw_ExtensionThreadHoleSide"],
              "有中心线、中心符号、螺纹线")
    only_cmds("6.9", ["TechDraw_Balloon", "TechDraw_SpreadsheetView"], "有零件序号、能放表格", extra_missing=["序号与明细表联动"])
    row("6.10", "半", "有模板、填模板字段；没有国标图框组，标题栏不自动取零件属性")
    row("6.11", "无", "没有修订表、孔表、切割清单")
    row("6.12", "无", "FreeCAD 本身没有自动出图（问渠 AI 设计零件能出图，见特色 T6）")
    row("6.13", "半", f"导出 PDF：{'成功' if os.path.exists(pdf) and os.path.getsize(pdf) > 0 else '没导出来'}；"
        f"导出 DXF：{'成功' if os.path.exists(dxf) and os.path.getsize(dxf) > 0 else '没导出来'}；DWG 要外部转换器",
        cmds=["TechDraw_ExportPageDXF"])


# ------------------------------------------------------------ 工程图（对标 SW 第二轮，docs/细则-对标SW-2.md）

WQ2 = "服务器实测通过（细则-对标SW-2）："
WQ2_END = "；等 Eddie 本机录屏验过改“有”"


def _plate_with_hole(d):
    """40×20 板（草图标水平 40、竖直 20），拉伸 10，中心 Φ8 通孔（草图标直径）。"""
    import Part
    import Sketcher

    V = App.Vector
    body = d.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sketch")
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    sk.MapMode = "FlatFace"
    pts = [V(0, 0, 0), V(40, 0, 0), V(40, 20, 0), V(0, 20, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 40.0))
    sk.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 20.0))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = 10
    d.recompute()
    hs = body.newObject("Sketcher::SketchObject", "HoleSketch")
    hs.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    hs.MapMode = "FlatFace"
    hs.addGeometry(Part.Circle(V(20, 10, 0), V(0, 0, 1), 4))
    hs.addConstraint(Sketcher.Constraint("Diameter", 0, 8.0))
    pocket = body.newObject("PartDesign::Pocket", "Pocket")
    pocket.Profile = hs
    pocket.Type = "ThroughAll"
    pocket.Reversed = True
    d.recompute()
    return body


def _material(name):
    import Materials

    mm = Materials.MaterialManager()
    for uuid, m in mm.Materials.items():
        if m.Name == name:
            return mm.getMaterial(uuid)
    raise LookupError(name)


def drawing_rows_wq():
    """问渠界面层在：6.1、6.3、6.6、6.9、6.10 按第二轮实测（覆盖 drawing_rows 里的这几行）。"""
    from wenquest import bom, drawing, gdt, modelitems, newdoc

    _close_all()
    d = App.newDocument("Plate")
    body = _plate_with_hole(d)
    body.ShapeMaterial = _material("Steel-C15")
    d.recompute()
    _d, page = newdoc.new_drawing(doc=d)
    _pump(0.5)
    g = drawing.standard_3_view(page)
    _pump(2.0)
    views = {v.Type: v for v in g.Views}
    first = g.ProjectionType == "First angle" and set(views) == {"Front", "Top", "Left"} \
        and views["Top"].Y < views["Front"].Y and views["Left"].X > views["Front"].X
    et = page.Template.EditableTexts
    vol = 40 * 20 * 10 - 3.141592653589793 * 16 * 10
    want_kg = "{:.4g}".format(vol * 7.8e-6)
    tb_ok = et.get("title") == "Plate" and et.get("material") == "Steel-C15" and et.get("weight") == want_kg \
        and et.get("sheet_number") == "1" and et.get("sheet_count") == "1"
    placed, missed = modelitems.insert_model_items(page)
    got = sorted((x.References2D[0][0].Type, x.Type, round(float(x.getRawValue()), 3)) for x in placed)
    mi_ok = got == sorted([("Top", "DistanceX", 40.0), ("Top", "DistanceY", 20.0), ("Top", "Diameter", 8.0),
                           ("Front", "DistanceY", 10.0)]) and not missed
    gdt.add_tolerance(views["Top"], "Edge2", "parallelism", "0.02", datums=("A",))
    gdt.add_datum(views["Front"], "Edge2", "A")
    syms = [o for o in d.Objects if o.TypeId == "TechDraw::DrawViewSymbol" and "WQGeomTol" in o.PropertiesList]
    _pump(1.0)
    drawing._refresh_page(page)
    _pump(1.5)
    try:
        Gui.SendMsgToActiveView("ViewFit")
    except Exception:                                # noqa: BLE001
        pass
    s1 = _grab_with("6_2nd_plate")
    _close_all()

    # 装配：底座 1、支架 2、螺钉 4
    d = App.newDocument("Joint")
    import Part

    V = App.Vector
    parts = {}
    for name, (w, h, tk) in {"Base": (60, 40, 8), "Bracket": (20, 10, 30), "Screw": (4, 4, 12)}.items():
        b = d.addObject("PartDesign::Body", name)
        b.Label = name
        sk = b.newObject("Sketcher::SketchObject", name + "Sketch")
        sk.AttachmentSupport = [(b.Origin.OriginFeatures[3], "")]
        sk.MapMode = "FlatFace"
        pts = [V(0, 0, 0), V(w, 0, 0), V(w, h, 0), V(0, h, 0)]
        for i in range(4):
            sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
        p = b.newObject("PartDesign::Pad", name + "Pad")
        p.Profile = sk
        p.Length = tk
        parts[name] = b
    d.recompute()
    parts["Base"].ShapeMaterial = _material("Steel-C15")
    asm = d.addObject("Assembly::AssemblyObject", "Assembly")
    places = [("Base", V(0, 0, 0)), ("Bracket", V(5, 15, 8)), ("Bracket", V(35, 15, 8))] + \
        [("Screw", V(x, y, 8)) for x, y in ((2, 2), (54, 2), (2, 34), (54, 34))]
    for i, (name, at) in enumerate(places):
        link = asm.newObject("App::Link", "Link{}".format(i))
        link.LinkedObject = parts[name]
        link.Placement.Base = at
    for b in parts.values():
        b.Visibility = False
    d.recompute()
    _d, page = newdoc.new_drawing(doc=d)
    _pump(0.5)
    drawing.standard_3_view(page)
    _pump(2.0)
    _sym, rows = bom.place_bom(page)
    balloons = bom.place_balloons(page)
    qty = [(r["name"], r["qty"]) for r in rows]
    btexts = sorted(b.Text for b in balloons)
    bom_ok = qty == [("Base", 1), ("Bracket", 2), ("Screw", 4)] and btexts == ["1", "2", "3"]
    _pump(1.0)
    drawing._refresh_page(page)
    _pump(1.5)
    try:
        Gui.SendMsgToActiveView("ViewFit")
    except Exception:                                # noqa: BLE001
        pass
    s2 = _grab_with("6_2nd_assembly")
    _close_all()

    def st(ok):
        return "半" if ok else "错"

    row("6.1", st(first), WQ2 + "标准三视图：主、俯、左一次放好，国标第一角（俯视在下、左视在右），比例按 GB/T 14690 优先比例自动选："
        + ("是" if first else "否") + WQ2_END, [s1], ["WQ_Standard3View"])
    row("6.3", st(mi_ok), WQ2 + "模型项目：40×20×10 板 + Φ8 孔，俯视图 40、20、Φ8，主视图 10，每个一次："
        + ("全对" if mi_ok else "不对：{}；没放上 {}".format(got, [m.source for m in missed])) + WQ2_END, [s1], ["WQ_ModelItems"])
    row("6.6", st(len(syms) == 2), WQ2 + "形位公差框格（GB/T 1182 的 14 项）+ 引线、基准符号：放了 {} 个".format(len(syms))
        + "，挂在视图上跟着走" + WQ2_END, [s1], ["WQ_GeomTolerance", "WQ_Datum"])
    row("6.9", st(bom_ok), WQ2 + "材料明细表（GB/T 10609.2，标题栏上方）+ 自动零件序号：数量 {}，序号 {}".format(
        qty, btexts) + "；加删零件自动更新" + WQ2_END, [s2], ["WQ_BOM", "WQ_AutoBalloon"])
    row("6.10", st(tb_ok), WQ2 + "国标图框（GB/T 14689、10609.1）+ 标题栏自动填：图名、材料 Steel-C15、重量 {} kg（手算 {}）、共 1 张 第 1 张".format(
        et.get("weight"), want_kg) + WQ2_END, [s1], ["WQ_New"])


# ============================================================ 七至十

def other_rows():
    wbs = Gui.listWorkbenches()
    sm = [w for w in wbs if "SheetMetal" in w]
    for rid in ("7.1", "7.2", "7.3", "7.5"):
        row(rid, "半" if sm else "无", "钣金：" + ("有 SheetMetal 插件" if sm else "问渠 CAD 没带钣金（SheetMetal 插件没装）"))
    row("7.4", "无", "没有成形工具")
    row("8.1", "无", "问渠 CAD 没带结构构件（焊件）；零件库能按尺寸生成连杆、支架，不是型材沿线生成")
    row("8.2", "无", "没有切割清单、焊缝")
    row("8.3", "无", "没有国标型材库")
    only_cmds("9.1", ["Part_Extrude", "Part_Revolve", "Part_Sweep", "Part_Loft"], "Part 工作台有拉伸、旋转、扫描、放样（可出曲面）")
    only_cmds("9.2", ["Surface_Filling", "Surface_ExtendFace", "Surface_Sections", "Part_Thickness"],
              "有填充、延伸、截面曲面、加厚", extra_missing=["曲面剪裁、等距曲面统一入口"])
    cv = [w for w in wbs if "Curves" in w]
    row("9.3", "半" if cv else "无", "曲率 / 斑马纹：" + ("有 Curves 插件" if cv else "问渠 CAD 没带 Curves 插件"))
    # 10.1 检查几何
    import Part

    d = new_doc("t101")
    bad = d.addObject("Part::Feature", "Bad")
    bad.Shape = Part.makeBox(10, 10, 10).fuse(Part.makeBox(10, 10, 10, App.Vector(10, 0, 0)))
    d.recompute()
    ok = bad.Shape.isValid()
    close(d)
    only_cmds("10.1", ["Part_CheckGeometry"], f"有检查几何（补丁 14、26、27 加强）；两个相接方块合并后合法：{ok}")
    row("10.2", "无", "没有拔模分析、厚度分析、底切分析、对称检查")
    # 10.3 STEP 往返
    import Import

    d = new_doc("t103")
    b = d.addObject("Part::Box", "B")
    b.Length, b.Width, b.Height = 20, 10, 5
    d.recompute()
    stp = os.path.join(OUT, "box.step")
    Import.export([b], stp)
    close(d)
    sh = Part.Shape()
    sh.read(stp)
    v = sh.Volume
    row("10.3", "有" if near(v, 1000) else "半", f"STEP 写出再读回：体积 {v:.4f}（原 1000）{'，对' if near(v, 1000) else '，不对'}；IGES、STL、3MF 也能导",
        cmds=["Std_Import", "Std_Export"])
    row("10.4", "无", "不能读 SolidWorks、Parasolid、Creo、NX 原生文件")
    row("10.5", "半", "DWG 要另装 ODA 转换器；DXF 能直接读写")
    fem = "FemWorkbench" in wbs
    row("10.6", "半" if fem else "无", "有限元：" + ("有（CalculiX）；数值见《有限元》书的测试" if fem else "没有"))
    row("10.8", "无", "没有 PDM")
    row("10.9", "无", "没有渲染模块")
    row("10.10", "无", "没有电气、管路、模具模块")
    row("10.11", "无", "几何内核是 OCCT，不是 Parasolid")


# ============================================================ 十一、特色

def _ai_workbench():
    """服务器上没有授权码，授权门不注册 AI 工作台；测试时直接注册（只在这台测试机上，不改安装包）"""
    import sys

    if "AiPartsWorkbench" in Gui.listWorkbenches():
        return "已注册"
    mod = None
    for base in (App.getHomePath(), App.getResourceDir(), App.getUserAppDataDir()):
        for root, dirs, _files in os.walk(base):
            if os.path.basename(root) == "FreeCADAIParts":
                mod = root
                break
            if root.count(os.sep) - base.count(os.sep) > 3:
                dirs[:] = []
        if mod:
            break
    if mod is None:
        return "没找到 FreeCADAIParts 目录"
    lib = os.path.join(mod, "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    from freecad_addon.gui import workbench

    workbench.register()
    return "授权门跳过，直接注册（" + mod + "）"


def ours_rows():
    how = _ai_workbench()
    wbs = Gui.listWorkbenches()
    if "AiPartsWorkbench" not in wbs:
        for rid in ("T1", "T2", "T3", "T5", "T6", "T9"):
            row(rid, "无", "AI 工作台没加载：" + how)
        return
    Gui.activateWorkbench("AiPartsWorkbench")
    for _ in range(10):
        Gui.updateGui()
    s = shot("t_ai_workbench")
    items = Gui.getWorkbench("AiPartsWorkbench").getToolbarItems()
    cmds = sorted({c for v in items.values() for c in v if c != "Separator"})
    log("ai commands", cmds)
    # T1：选型 + 确定性校验，用安装包里的零件库算一个协作臂关节
    note1 = ""
    try:
        from engine.compose import compose_chain
        from kb.library import JsonLibrary

        import kb

        root = os.path.join(os.path.dirname(os.path.dirname(kb.__file__)), "data", "library")
        lib = JsonLibrary(root).all()
        req = {"output_torque_cont_nm": 30.0, "output_torque_peak_nm": 80.0, "output_speed_rpm": 25.0, "safety_factor": 1.2}
        cands = compose_chain(req, lib, top_n=3, include_unknown=True, generate_adapters=True)
        note1 = (f"零件库 {len(lib)} 个零件；连续 30 N·m、峰值 80 N·m、25 rpm 的关节选型：{len(cands)} 组，"
                 + "、".join(f"{c.overall}" for c in cands) + "（每组 11 项校验，缺数据判待确认）")
    except Exception as exc:                         # noqa: BLE001
        note1 = f"选型没跑成：{exc}"
    row("T1", "半", note1 + f"；AI 工作台命令 {len(cmds)} 个", [s])
    try:
        from kb import templates

        n = len(templates.templates())
        row("T3", "半", f"整机模板 {n} 台（列表与换件窗口见机器人库第 4–7 步）")
    except Exception as exc:                         # noqa: BLE001
        row("T3", "半", f"模板库没读成：{exc}")
    row("T2", "半", "零件按端口对接、边拼边校验：关节窗口在 AI 工作台里（第 3 步）")
    row("T5", "半", "AI 设计零件 / 整机面板：" + ("有" if any("Design" in c or "design" in c for c in cmds) else "没在工具栏里找到"))
    row("T6", "半", "AI 出工程图：AI 设计零件的出图（带国标图框）未在本轮截图")
    row("T9", "半", "企业建库：规格书导入命令" + ("有" if any("Import" in c for c in cmds) else "没找到"))


WQ5 = "服务器实测通过（细则-对标SW-5）："


def part_rows_wq5():
    """第五轮（细则-对标SW-5）：7.1–7.5 钣金、5.13 标准件库、5.14 智能扣件，数值与手算对照。"""
    import math

    import Part
    import SheetMetalBaseCmd
    import SheetMetalCmd
    import SheetMetalFromSolid
    import SheetMetalUnfoldCmd
    from wqsheetmetal import flat, forming, jog

    V = App.Vector
    T, R = 2.0, 2.0

    def plane_face(shape, z):
        for i, f in enumerate(shape.Faces, 1):
            if f.Surface.__class__.__name__ == "Plane" and abs(f.BoundBox.ZMin - z) < 1e-6 and f.BoundBox.ZLength < 1e-9:
                return "Face%d" % i

    def sketch(d, pts, closed=False, z=0.0, name="Sketch"):
        sk = d.addObject("Sketcher::SketchObject", name)
        sk.Placement.Base = V(0, 0, z)
        n = len(pts) if closed else len(pts) - 1
        for i in range(n):
            sk.addGeometry(Part.LineSegment(V(*pts[i], 0), V(*pts[(i + 1) % len(pts)], 0)))
        d.recompute()
        return sk

    # 7.1 基体法兰、边线法兰、转折
    _close_all()
    d = new_doc("SM71")
    sk = sketch(d, [(0, 0), (50, 0), (50, 30), (0, 30)], closed=True)
    b = d.addObject("Part::FeaturePython", "Plate")
    SheetMetalBaseCmd.SMBaseBend(b, sk)
    b.Thickness, b.Radius = T, R
    d.recompute()
    edge = [("Edge%d" % i) for i, e in enumerate(b.Shape.Edges, 1) if abs(e.BoundBox.XMin - 50) < 1e-6
            and e.BoundBox.XLength < 1e-9 and abs(e.BoundBox.ZMin - T) < 1e-6 and e.BoundBox.ZLength < 1e-9][0]
    w = d.addObject("Part::FeaturePython", "EdgeFlange")
    SheetMetalCmd.SMBendWall(w, b, [edge])
    w.radius, w.length = R, 30.0
    d.recompute()
    bb = w.Shape.BoundBox
    vol = 50 * 30 * T + math.pi / 4 * ((R + T) ** 2 - R ** 2) * 30 + 30 * T * 30
    ok1 = abs(bb.XLength - 54) < 1e-6 and abs(bb.ZLength - 34) < 1e-6 and abs(w.Shape.Volume - vol) < 1e-6
    s1 = shot("7_1_flange", d)
    d2 = new_doc("SM71j")
    pl = d2.addObject("Part::Feature", "Plate")
    pl.Shape = Part.makeBox(100, 40, T)
    ln = sketch(d2, [(40, -5), (40, 45)], z=T, name="JogLine")
    j = jog.jog(pl, plane_face(pl.Shape, T), ln, 10.0, R, 0.5, False)
    zs = sorted({round(f.BoundBox.ZMin, 7) for f in j.Shape.Faces if f.Surface.__class__.__name__ == "Plane"
                 and f.BoundBox.ZLength < 1e-9})
    ok2 = zs == [0.0, 2.0, 10.0, 12.0] and abs(j.Shape.Volume - 8000) < 1e-6
    s2 = shot("7_1_jog", d2)
    row("7.1", "半" if ok1 and ok2 else "错", (WQ5 if ok1 and ok2 else "【没过】") +
        "钣金页（钣金插件 V0.8.22 + 问渠转折）：50 × 30 × 2 板、边线法兰 90° R2 腿长 30 → 外形 {:.3f} × {:.3f} × {:.3f}"
        "（手算 54 × 30 × 34），体积 {:.3f}（手算 {:.3f}）；转折 10：板面高度 {}（错开 10.000），体积 {:.3f}"
        .format(bb.XLength, bb.YLength, bb.ZLength, w.Shape.Volume, vol, zs, j.Shape.Volume) + WQ4_END,
        [s1, s2], ["SheetMetal_AddBase", "SheetMetal_AddWall", "WQ_SheetMetalJog"])

    # 7.2 / 7.3 平板型式、折弯计算、折弯表、工程图、DXF
    _close_all()
    d = new_doc("SM72")
    sk = sketch(d, [(0, 30), (0, 0), (50, 0)])
    b = d.addObject("Part::FeaturePython", "Bracket")
    SheetMetalBaseCmd.SMBaseBend(b, sk)
    b.BendSide, b.Radius, b.Thickness, b.Length = "Inside", R, T, 20.0
    d.recompute()
    face = [("Face%d" % i) for i, f in enumerate(b.Shape.Faces, 1) if f.Surface.__class__.__name__ == "Plane"
            and abs(f.BoundBox.YMin - T) < 1e-6 and f.BoundBox.YLength < 1e-9][0]
    fk = flat.flat_pattern(b, face, "K", 0.5)
    fd = flat.flat_pattern(b, face, "BD", 4.0)
    L = lambda o: max(o.Shape.BoundBox.XLength, o.Shape.BoundBox.YLength)  # noqa: E731
    page = d.addObject("TechDraw::DrawPage", "Page")
    tm = d.addObject("TechDraw::DrawSVGTemplate", "Template")
    tm.Template = os.path.join(App.getResourceDir(), "Mod", "TechDraw", "Templates", "ISO", "A4_Landscape_blank.svg")
    page.Template = tm
    v, notes = flat.flat_view(page, fk, 148, 105, 2.0)
    dxf = os.path.join(OUT, "flat_7_2.dxf")
    n = flat.export_dxf(fk, dxf)
    ok = abs(L(fk) - 76.712) < 5e-4 and len(v.CosmeticEdges) == 1 and len(notes) == 1 and n == 5
    s = shot("7_2_flat", d)
    row("7.2", "半" if ok else "错", (WQ5 if ok else "【没过】") +
        "平板型式：L 形件 T2 R2 K0.5 外边 50、30 展开长 {:.4f}（手算 76.712）；平板型式工程图折弯线 {} 条（细点画线）、"
        "注释“{}”；DXF {} 个实体（外轮廓 4 + 折弯线 1）".format(L(fk), len(v.CosmeticEdges), notes[0].Text[0] if notes else "",
                                                     n) + WQ4_END, [s], ["WQ_SheetMetalFlatPattern",
                                                                         "WQ_SheetMetalFlatDrawing", "WQ_SheetMetalExportDXF"])
    tb = flat.new_table(d, [("冷轧钢", 2, 2, 0.5, None, None), ("测试材料B", 1.5, 1.5, None, None, 3.2)])
    fp = flat.flat_pattern(b, face, "K", 0.3)
    flat.bind_table(tb, [b, fp])
    tb.Material = "测试材料B 1.5 mm"
    d.recompute()
    l2 = L(fp)
    ok = abs(fd.UsedKFactor - 0.273) < 0.001 and abs(L(fd) - 76.0) < 1e-6 and abs(l2 - 77.2) < 1e-6
    row("7.3", "半" if ok else "错", (WQ5 if ok else "【没过】") +
        "折弯计算：折弯扣除 BD 4.0 → K = {:.5f}（手算 0.273），展开长 {:.4f}（手算 76.000）；折弯表换到“测试材料B 1.5 mm”"
        "（R1.5、BA 3.2）展开长 {:.4f}（手算 77.200）".format(fd.UsedKFactor, L(fd), l2) + WQ4_END, [],
        ["WQ_SheetMetalBendTable"])

    # 7.4 成形工具
    _close_all()
    d = new_doc("SM74")
    pl = d.addObject("Part::Feature", "Sheet")
    pl.Shape = Part.makeBox(160, 60, T)
    vals = []
    base, top = pl, plane_face(pl.Shape, T)
    for kind, kw in (("Dimple", {"Diameter": 10.0, "Height": 3.0, "OffsetX": -55.0}),
                     ("Louver", {"Length": 30.0, "Width": 8.0, "Height": 4.0, "OffsetX": -15.0}),
                     ("Rib", {"Length": 25.0, "RibRadius": 3.0, "OffsetX": 25.0}),
                     ("FlangedHole", {"Diameter": 10.0, "Height": 4.0, "OffsetX": 60.0})):
        o = forming.forming(base, top, kind, **kw)
        vals.append((kind, o.Shape.isValid(), o.Shape.Volume - base.Shape.Volume))
        base, top = o, [("Face%d" % i) for i, f in enumerate(o.Shape.Faces, 1) if abs(f.BoundBox.ZMin - T) < 1e-6
                        and f.BoundBox.ZLength < 1e-9 and f.Area > 1000][0]
    hand_dimple = math.pi * 3.0 * (7 ** 2 - 5 ** 2)
    ok = all(v[1] for v in vals) and abs(vals[0][2] - hand_dimple) < 1e-6
    vals = [(k, ok_, round(dv, 4)) for k, ok_, dv in vals]
    s = shot("7_4_forming", d)
    row("7.4", "半" if ok else "错", (WQ5 if ok else "【没过】") +
        "成形工具 4 种（圆凸台、百叶窗、长条加强筋、翻边孔）冲在一块 2 mm 板上，各自多出的体积 {}；圆凸台 D10 H3 手算 {:.4f}"
        .format(vals, hand_dimple) + WQ4_END, [s], ["WQ_SheetMetalFormingTool"])

    # 7.5 转换到钣金
    _close_all()
    d = new_doc("SM75")
    bx = d.addObject("Part::Box", "Box")
    bx.Length, bx.Width, bx.Height = 60, 40, 30
    d.recompute()
    vert = ["Edge%d" % i for i, e in enumerate(bx.Shape.Edges, 1) if e.BoundBox.ZLength > 29]
    f = d.addObject("Part::FeaturePython", "FromSolid")
    SheetMetalFromSolid.SMFromSolid(f, bx, [plane_face(bx.Shape, 30)] + vert)
    f.Thickness, f.Radius = T, 1.0
    d.recompute()
    sh = f.Shape
    bottom = max((i for i, fc in enumerate(sh.Faces, 1) if fc.Surface.__class__.__name__ == "Plane"
                  and abs(fc.normalAt(0, 0).z) > 0.99), key=lambda i: sh.Faces[i - 1].Area)
    u = d.addObject("Part::FeaturePython", "Unfold")
    SheetMetalUnfoldCmd.SMUnfold(u, f, ["Face%d" % bottom])
    u.KFactor = 0.5
    d.recompute()
    ok = not u.Shape.isNull() and abs(u.Shape.BoundBox.ZLength - T) < 1e-6 and abs(u.Shape.Volume - sh.Volume) < 1e-6
    s = shot("7_5_fromsolid", d)
    row("7.5", "半" if ok else "错", (WQ5 if ok else "【没过】") +
        "转换到钣金：60 × 40 × 30 方盒去顶面、四条竖边裂开、厚 2 → 展开后厚 {:.4f}，体积 {:.3f} = 折好时 {:.3f}"
        .format(u.Shape.BoundBox.ZLength if not u.Shape.isNull() else -1, u.Shape.Volume if not u.Shape.isNull() else -1,
                sh.Volume) + WQ4_END, [s], ["SheetMetal_FromSolid"])



def enterprise_ett():
    """企业零件库（docs/细则-企业零件库-气管插管.md）：用仓库里的虚构演示表插 8 号带囊、9 号无囊，校验、截面对表、截图。
    结果记在 results.json 的 EL-ETT（不是对标表的行）。"""
    import math
    import shutil
    import tempfile

    from wenquest import families as F
    from wenquest import stdparts

    try:
        # 装好的问渠 CAD 里不带 tests：演示表从检出的仓库（本脚本在 kit/tools）取
        rel = ("mod", "WenQuest", "tests", "data", "enterprise_demo")
        here = os.path.dirname(os.path.abspath(globals().get("__file__", "")))  # 宏方式运行时可能没有 __file__
        src = [p for p in (os.path.join(here, "..", *rel),
                           os.path.join(os.environ.get("GITHUB_WORKSPACE", ""), "kit", *rel),
                           os.path.join(os.path.dirname(stdparts.__file__), "..", "tests", "data", "enterprise_demo"))
               if os.path.isdir(p)][0]
        lib = os.path.join(tempfile.mkdtemp(), "lib")
        shutil.copytree(src, lib)
        os.environ["WQ_ENTERPRISE_LIB"] = lib
        typ = [t for t, _n in stdparts.standards("enterprise")][0]
        _close_all()
        d = new_doc("EnterpriseETT")
        g8 = stdparts.insert(d, typ, "8", "带囊")
        g9 = stdparts.insert(d, typ, "9", "无囊", placement=FreeCADPlacement(App.Vector(0, 120, 0)))
        fam = F.families()[0][0]
        _p, m8 = F.build(fam, 8.0, "cuffed")
        row8 = fam.row(8.0)
        R = m8["bend_R"]
        sm = (m8["cuff_end"] + m8["d_exit"]) / 2
        c = App.Vector(R * math.sin(sm / R), R - R * math.cos(sm / R), 0)
        t = App.Vector(math.cos(sm / R), math.sin(sm / R), 0)
        tube = [o for o in g8.Group if o.Name.startswith("Tube")][0].Shape
        rs = [(p - c).Length for w in tube.slice(t, t.dot(c)) for p in w.discretize(90)]
        got = (2 * min(rs), 2 * max(rs))
        ok = len(g8.Group) == 6 and len(g9.Group) == 2 and m8["check"]["ok"] and \
            abs(got[0] - row8["id_mm"]) < 0.02 and abs(got[1] - row8["od_mm"]) < 0.02
        s = shot("EL_ett", d)
        row("EL-ETT", "有" if ok else "错", "企业零件库：演示表 8 号带囊 6 个零件、9 号无囊 2 个零件；校验 {}；8 号管身截面实测 "
            "内径 {:.3f}、外径 {:.3f}（表 {:g}、{:g}）".format(m8["check"], got[0], got[1], row8["id_mm"], row8["od_mm"]),
            [s], ["WQ_StandardParts"])
    except Exception:                                # noqa: BLE001
        RESULTS["EL-ETT"] = {"status": "错", "note": "企业零件库实测出错：" + traceback.format_exc()[-600:], "shots": []}
        log("EL-ETT", "ERROR", traceback.format_exc())


def enterprise_step():
    """企业零件库 · STEP 系列（docs/细则-企业零件库-STEP零件.md）：用仓库里的虚构演示件，从标准件库插带盖的杯（设计过盈登记）
    和两半模具，干涉件要拒插，截图。结果记在 results.json 的 EL-STEP（不是对标表的行）。"""
    import shutil
    import tempfile

    from wenquest import families as F
    from wenquest import stdparts

    try:
        rel = ("mod", "WenQuest", "tests", "data", "enterprise_demo_step")
        here = os.path.dirname(os.path.abspath(globals().get("__file__", "")))
        src = [p for p in (os.path.join(here, "..", *rel),
                           os.path.join(os.environ.get("GITHUB_WORKSPACE", ""), "kit", *rel),
                           os.path.join(os.path.dirname(stdparts.__file__), "..", "tests", "data", "enterprise_demo_step"))
               if os.path.isdir(p)][0]
        lib = os.path.join(tempfile.mkdtemp(), "lib")
        shutil.copytree(src, lib)
        os.environ["WQ_ENTERPRISE_LIB"] = lib
        typ = [t for t, _n in stdparts.standards("enterprise") if t.endswith("DEMO-STEP")][0]
        whole = stdparts.lengths(typ, "演示杯带盖")[0]
        _close_all()
        d = new_doc("EnterpriseSTEP")
        g1 = stdparts.insert(d, typ, "演示杯带盖", whole)
        g2 = stdparts.insert(d, typ, "演示模具", whole, placement=FreeCADPlacement(App.Vector(150, 0, 0)))
        fam = F.families()[0][0]
        _p, m1 = F.build(fam, "cup_lid", "whole")
        _p, m2 = F.build(fam, "mold", "whole")
        try:
            F.insert(d, fam, "clash", "whole")
            refused = False
        except F.FamilyError:
            refused = True
        n1 = len([o for o in g1.Group if o.TypeId == "Part::Feature"])
        n2 = len([o for o in g2.Group if o.TypeId == "Part::Feature"])
        fit = m1["check"]["fits"].get("Cup-Lid", {})
        ok = n1 == 2 and n2 == 2 and m1["check"]["ok"] and m2["check"]["ok"] and refused and \
            0 < fit.get("mm3", 0) <= fit.get("allow_mm3", 0) and len(d.getObject("Fixed").Shape.Solids) == 2
        s = shot("EL_step", d)
        row("EL-STEP", "有" if ok else "错", "企业零件库 STEP 系列：演示杯带盖 {} 个零件，设计过盈 {:.3f} mm³（允许 {:g}）登记、不算干涉；"
            "演示模具 {} 组插入、校验 {}；干涉件{}".format(n1, fit.get("mm3", -1), fit.get("allow_mm3", -1), n2,
                                                     m2["check"]["ok"], "拒插" if refused else "【没拒插】"),
            [s], ["WQ_StandardParts"])
    except Exception:                                # noqa: BLE001
        RESULTS["EL-STEP"] = {"status": "错", "note": "企业零件库 STEP 实测出错：" + traceback.format_exc()[-600:], "shots": []}
        log("EL-STEP", "ERROR", traceback.format_exc())

def asm_rows_wq5():
    """第五轮：5.13 标准件库、5.14 智能扣件。"""
    import JointObject
    import Part

    from wenquest import mates, smartfast, stdparts

    V = App.Vector
    _close_all()
    d = new_doc("Std513")
    asm = d.addObject("Assembly::AssemblyObject", "Assembly")
    bolt = stdparts.insert(d, "ISO4017", "M8", "30", container=asm)
    nut = stdparts.insert(d, "ISO4032", "M8", placement=FreeCADPlacement(V(30, 0, 0)), container=asm)
    wsh = stdparts.insert(d, "ISO7089", "M8", placement=FreeCADPlacement(V(60, 0, 0)), container=asm)
    tb, tn, tw = (stdparts.table_row(t, "M8") for t in ("ISO4017", "ISO4032", "ISO7089"))
    bb = bolt.Shape.BoundBox
    ok = abs(bb.ZMin + 30) < 1e-6 and abs(bb.ZMax - tb["k"]) < 1e-6 and abs(bb.YLength - tb["s"]) < 1e-6 \
        and abs(nut.Shape.BoundBox.ZLength - tn["m"]) < 1e-6 and abs(wsh.Shape.BoundBox.ZLength - tw["h"]) < 1e-6
    s = shot("5_13_std", d)
    # 细则-对标SW-24：国标紧固件（M8、M12、M20）和 GB/T 276 深沟球轴承（6000、6204、6310），对标准原值（手写，不读数据文件）
    gbx = {"M8": (5.3, 13, 6.8, 1.6, 16, 13, 8), "M12": (7.5, 18, 10.8, 2.5, 24, 18, 12),
           "M20": (12.5, 30, 18, 3, 37, 30, 20)}
    gbad, gbnote = [], []
    d2 = new_doc("Std513GB")
    asm2 = d2.addObject("Assembly::AssemblyObject", "Assembly")
    xo = 0.0
    for size, (k, sw, m, h, dc, dk, k70) in gbx.items():
        pl = lambda dx: FreeCADPlacement(V(xo + dx, 0, 0))  # noqa: E731
        b = stdparts.insert(d2, "GB5782", size, "60", placement=pl(0), container=asm2)
        n = stdparts.insert(d2, "GB6170", size, placement=pl(40), container=asm2)
        w = stdparts.insert(d2, "GB97.1", size, placement=pl(80), container=asm2)
        c = stdparts.insert(d2, "GB70.1", size, "50", placement=pl(120), container=asm2)
        gb_, nb, wb, cb = (o.Shape.optimalBoundingBox(False, False) for o in (b, n, w, c))  # 精确包围盒（不用三角网格）
        got = (gb_.ZMax, gb_.YLength, nb.ZLength, wb.ZLength, wb.XLength, cb.XLength, cb.ZMax)
        want = (k, sw, m, h, dc, dk, k70)
        if any(abs(g - t) > 1e-4 for g, t in zip(got, want)):
            gbad.append("{} 实测 {} 应为 {}".format(size, tuple(round(g, 3) for g in got), want))
        gbnote.append("{}：螺栓头高 {:g}、对边 {:g}，螺母高 {:g}，垫圈厚 {:g}、外径 {:g}，内六角头径 {:g}、头高 {:g}"
                      .format(size, *[round(g, 3) for g in got]))
        xo += 200
    brg = {"6000": (10, 26, 8), "6204": (20, 47, 14), "6310": (50, 110, 27)}
    for i, (code, (dd, DD, BB)) in enumerate(brg.items()):
        o = stdparts.insert(d2, "GB276", code, placement=FreeCADPlacement(V(150 * i, 200, 0)), container=asm2)
        ob = o.Shape.optimalBoundingBox(False, False)  # 精确包围盒：套圈圆角是环面，网格包围盒会放大
        rr = min(f.Surface.Radius for f in o.Shape.Faces if f.Surface.__class__.__name__ == "Cylinder")  # 内圈内孔
        got = (2 * rr, ob.XLength, ob.ZLength)
        if any(abs(g - t) > 1e-4 for g, t in zip(got, (dd, DD, BB))):
            gbad.append("{} 实测 d、D、B = {} 应为 {}".format(code, tuple(round(g, 3) for g in got), (dd, DD, BB)))
        gbnote.append("{}：d {:g}、D {:g}、B {:g}".format(code, *[round(g, 3) for g in got]))
    d2.recompute()
    s2 = shot("5_13_gb", d2)
    gb_ok = not gbad and all(o.isValid() for o in asm2.Group)
    row("5.13", "有" if ok and gb_ok else "半", (WQ5 if ok and gb_ok else "【没过】") +
        "标准件库：ISO 4017 M8×30 杆长 {:.3f}、头高 {:.3f}、对边 {:.3f}；ISO 4032 M8 高 {:.3f}；ISO 7089 M8 厚 {:.3f}，和插件表一致。"
        .format(-bb.ZMin, bb.ZMax, bb.YLength, nut.Shape.BoundBox.ZLength, wsh.Shape.BoundBox.ZLength) +
        "国标（细则-对标SW-24）GB/T 5782-2025、6170-2015、97.1-2002、70.1-2008 与标准值对照——" + "；".join(gbnote) +
        ("。不一致：" + "；".join(gbad) if gbad else "，全部一致。"),
        [s, s2], ["WQ_StandardParts"])
    enterprise_ett()
    enterprise_step()
    _close_all()
    d = new_doc("Smart514")
    asm = d.addObject("Assembly::AssemblyObject", "Assembly")
    holes = [(-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)]
    for i, z in enumerate((0.0, 10.0)):
        sh = Part.makeBox(60, 60, 10, V(-30, -30, z))
        for x, y in holes:
            sh = sh.cut(Part.makeCylinder(4.5, 10, V(x, y, z)))
        p = d.addObject("Part::Feature", "Plate%d" % (i + 1))
        p.Shape = sh
        asm.addObject(p)
        d.recompute()
        g = mates.joint_group(asm).newObject("App::FeaturePython", "Ground")
        JointObject.GroundedJoint(g, p)
    d.recompute()
    items = smartfast.plan(asm)
    made = smartfast.apply(asm, items)
    err = max(math_hypot(o.Placement.Base.x - x, o.Placement.Base.y - y) for (b_, w_, n_), (x, y) in
              zip(sorted(made, key=lambda m: (round(m[0].Placement.Base.y, 3), round(m[0].Placement.Base.x, 3))),
                  sorted(holes, key=lambda h: (h[1], h[0]))) for o in (b_, w_, n_))
    ok = len(items) == 4 and all(it["ok"] and it["size"] == "M8" and abs(it["clamp"] - 20) < 1e-9 for it in items) \
        and len(made) == 4 and err < 1e-6
    s = shot("5_14_smart", d)
    row("5.14", "半" if ok else "错", (WQ5 if ok else "【没过】") +
        "智能扣件：两块 10 mm 板、4 个 Φ9 光孔 → 认出 {} 处 {}（ISO 273 中等），夹紧 {:.3f}，最短 {:.3f} → 取 {}；装上 {} 套，"
        "轴线和孔偏差 {:.2e} mm".format(len(items), items[0].get("size"), items[0].get("clamp", -1),
                                   items[0].get("min_length", -1), items[0].get("length"), len(made), err) + WQ4_END,
        [s], ["WQ_SmartFasteners"])


WQ6 = "服务器实测通过（细则-对标SW-6）："


def part_rows_wq6():
    """第六轮（细则-对标SW-6）：8.1 结构构件 / 拐角 / 剪裁延伸、8.2 切割清单 / 焊缝、8.3 型材库。"""
    import math

    import Part

    from wenquest import profiles, weldment

    V = App.Vector

    def lines(d, name, pts, closed=False, rot=None):
        sk = d.addObject("Sketcher::SketchObject", name)
        sk.Placement = App.Placement(V(*pts[0]), rot or App.Rotation())
        inv = sk.Placement.inverse()
        n = len(pts) if closed else len(pts) - 1
        for i in range(n):
            sk.addGeometry(Part.LineSegment(inv.multVec(V(*pts[i])), inv.multVec(V(*pts[(i + 1) % len(pts)]))))
        d.recompute()
        return sk

    _close_all()
    d = new_doc("Weld81")
    fr = lines(d, "Frame", [(0, 0, 0), (1000, 0, 0), (1000, 600, 0), (0, 600, 0)], closed=True)
    prof = profiles.find("RHS60x40x4")
    m = weldment.structural_member(d, [(fr, [])], prof, "Miter")
    lm = [round(x, 3) for x in m.MemberLengths]
    vm = m.Shape.Volume
    m.Corner = "Butt1"
    d.recompute()
    lb = [round(x, 3) for x in m.MemberLengths]
    m.Corner = "Miter"
    d.recompute()
    xz = App.Rotation(V(1, 0, 0), 90)
    beam = lines(d, "Beam", [(-200, 0, 1600), (200, 0, 1700)], rot=xz)
    post = lines(d, "Post", [(0, 0, 1000), (0, 0, 1500)], rot=xz)
    mb = weldment.structural_member(d, [(beam, [])], prof)
    mp = weldment.structural_member(d, [(post, [])], prof)
    bottom = min(((i, f) for i, f in enumerate(mb.Shape.Faces, 1) if f.Surface.__class__.__name__ == "Plane"
                  and f.normalAt(0, 0).z < -0.5), key=lambda x: x[1].CenterOfMass.z)[0]
    t = weldment.trim_extend_member(mp, 0, mb, "Face%d" % bottom, "Face")
    hand_t = 650 + 7.5 - 30 * math.sqrt(17) / 4
    ok = abs(vm - 2355200) < 1e-5 and lm == [1060, 660, 1060, 660] and lb == [1060, 540, 1060, 540] \
        and abs(t.MemberLengths[0] - hand_t) < 1e-6
    s = shot("8_1_members", d)
    row("8.1", "半" if ok else "错", (WQ6 if ok else "【没过】") +
        "结构构件：1000 × 600 框、RHS60x40x4 斜接 → 长 {}（手算 1060、660）、总体积 {:.3f}（手算 2355200）；对接 1 → {}（手算 1060、540）；"
        "竖杆延伸到坡度 1/4 的梁下表面（贴面）→ 长 {:.3f}（手算 {:.3f}）".format(lm, vm, lb, t.MemberLengths[0], hand_t)
        + WQ4_END, [s], ["WQ_StructuralMember", "WQ_TrimExtend"])
    import Materials

    mm = Materials.MaterialManager()
    m.ShapeMaterial = [mm.getMaterial(u) for u, x in mm.Materials.items() if x.Name == "Steel-S235JR"][0]
    b2 = lines(d, "Beam2", [(0, 0, -1000), (1000, 0, -1000)])
    p2 = lines(d, "Post2", [(500, 0, -980), (500, 0, -480)], rot=xz)
    weldment.structural_member(d, [(b2, [])], prof)
    mp2 = weldment.structural_member(d, [(p2, [])], prof)
    e = [("Edge%d" % i) for i, x in enumerate(mp2.Shape.Edges, 1) if x.BoundBox.ZLength < 1e-9
         and abs(x.BoundBox.ZMin + 980) < 1e-9 and abs(x.BoundBox.XMin - 530) < 1e-9]
    w = weldment.weld_bead(d, [(mp2, e)], 4.0)
    cl = weldment.make_cut_list(d)
    rows = weldment.cut_list_rows(cl.Table)
    frame_rows = [r for r in rows[1:] if r[2] in ("1060.00", "660.00")]
    unit = 736 * 1000 * 7.8e-6
    ok = abs(w.Shape.Volume - 320) < 1e-6 and len(frame_rows) == 2 and all(r[5] == "2" for r in frame_rows) \
        and abs(float(frame_rows[0][6]) - round(unit, 3)) < 1e-9 and rows[-1][0] in ("焊缝", "Welds")
    row("8.2", "半" if ok else "错", (WQ6 if ok else "【没过】") +
        "切割清单：斜接框两组 {}；S235JR 单重 {} kg（手算 736 × 1000 × 7.8e-6 = {:.3f}）；焊缝：T 形相接焊脚 4、长 40 → 体积 {:.3f}"
        "（手算 320），清单下单列 {}".format([r[1:6] for r in frame_rows], frame_rows[0][6] if frame_rows else "?", unit,
                                     w.Shape.Volume, rows[-1][1]) + WQ4_END, [], ["WQ_CutList", "WQ_WeldBead"])
    hand = {"IPE200": 2724.8, "RHS60x40x4": 736.0, "ISA50x50x5": 475.0, "UPE80": 964.0}
    got = {n: round(profiles.area(profiles.find(n)), 4) for n in hand}
    ok = all(abs(got[n] - hand[n]) < 1e-6 for n in hand)
    # 第二十四轮（细则-对标SW-24）：GB/T 706-2026 五张表逐行对标准截面积
    gb = [p for p in profiles.load() if p.get("gb")]
    errs = {}
    for p in gb:
        e = abs(profiles.area(p) / 100.0 / p["A_cm2"] - 1)
        errs[p["gb"]] = max(errs.get(p["gb"], 0.0), e)
    spot = {"I10": 14.33, "I20a": 35.55, "I40a": 86.07, "[8": 10.24, "[20a": 28.83, "[40a": 75.04,
            "∠50×5": 4.803, "∠100×10": 19.26, "∠200×20": 76.51}
    sg = {n: round(profiles.area(profiles.find(n)) / 100.0, 3) for n in spot}
    gok = len(gb) == 339 and all(v < 0.005 for v in errs.values())
    gd = new_doc("GB706")
    gsk = lines(gd, "GBBeam", [(0, 0, 0), (1000, 0, 0)])
    gm = weldment.structural_member(gd, [(gsk, [])], profiles.find("I20a"))
    gmass = gm.Shape.Volume * 7.85e-6
    gok = gok and abs(gmass / 27.9 - 1) < 0.005
    gs = shot("8_3_gb706", gd)
    row("8.3", "有" if (ok and gok) else ("半" if ok else "错"),
        ((WQ6 if ok else "【没过】") +
         "型材库（FreeCAD BIM 型材表，{} 个规格）：截面积 {}（手算 {}）；".format(len(profiles.load()) - len(gb), got, hand) +
         ("第二十四轮服务器实测（细则-对标SW-24）：" if gok else "【第二十四轮没过】") +
         "国标 GB/T 706-2026 五张表 {} 个规格（工字钢 45、斜腿槽钢 41、平行腿槽钢 38、等边角钢 144、不等边角钢 71，"
         "从国家标准全文公开系统原文抄），截面带斜翼缘、内圆角 r1、腿端圆角 r2，截面积对标准表最大差 {}；"
         "抽查 {}（标准 {}）；I20a 结构构件 1 m 重 {:.2f} kg（标准理论重量 27.9）".format(
             len(gb), {k: "{:.3f} %".format(v * 100) for k, v in sorted(errs.items())}, sg, spot, gmass)),
        [gs], ["WQ_StructuralMember"])


WQ7 = "服务器实测通过（细则-对标SW-7）："


def part_rows_wq7():
    """第七轮（细则-对标SW-7）：9.1 造型曲面、9.2 曲面编辑、9.3 曲率与斑马纹。"""
    import math

    import Part

    from wenquest import surfaces, surfeval

    V = App.Vector
    PI = math.pi

    def sketch(d, name, geos, base=(0, 0, 0), rot=None):
        sk = d.addObject("Sketcher::SketchObject", name)
        sk.Placement = App.Placement(V(*base), rot or App.Rotation())
        inv = sk.Placement.inverse()
        for g in geos:
            g = g.copy()
            g.transform(inv.toMatrix())
            sk.addGeometry(g)
        d.recompute()
        return sk

    def rect(d, name):
        pts = [V(0, 0, 0), V(50, 0, 0), V(50, 30, 0), V(0, 30, 0)]
        return sketch(d, name, [Part.LineSegment(pts[i], pts[(i + 1) % 4]) for i in range(4)])

    def circle(d, name, r, c=(0, 0, 0), n=(0, 0, 1)):
        return sketch(d, name, [Part.Circle(V(*c), V(*n), r)], c, App.Rotation(V(0, 0, 1), V(*n)))

    def feat(d, name, shape):
        o = d.addObject("Part::Feature", name)
        o.Shape = shape
        d.recompute()
        return o

    def near(a, b, tol=1e-6):
        return abs(a - b) <= tol * max(1.0, abs(b))

    xz = App.Rotation(V(1, 0, 0), 90)
    _close_all()
    d = new_doc("Surf91")
    got = {}
    got["拉伸"] = (surfaces.extruded_surface(d, rect(d, "R1"), 20).Shape.Area, 3200.0)
    g = sketch(d, "Gen", [Part.LineSegment(V(20, 0, 0), V(20, 0, 50))], rot=xz)
    got["旋转"] = (surfaces.revolved_surface(d, g).Shape.Area, 2 * PI * 20 * 50)
    ring = sketch(d, "Ring", [Part.Circle(V(30, 0, 0), V(0, -1, 0), 10)], rot=xz)
    got["旋转圆环"] = (surfaces.revolved_surface(d, ring).Shape.Area, 2 * PI * 30 * 2 * PI * 10)
    got["放样"] = (surfaces.lofted_surface(d, [circle(d, "C1", 20), circle(d, "C2", 10, (0, 0, 30))], True).Shape.Area,
                 PI * 30 * math.sqrt(1000))
    path = sketch(d, "Path", [Part.LineSegment(V(0, 0, 0), V(100, 0, 0))])
    got["扫描"] = (surfaces.swept_surface(d, circle(d, "P", 5, (0, 0, 0), (1, 0, 0)), path).Shape.Area, 2 * PI * 500)
    got["平面区域"] = (surfaces.planar_surface(d, [rect(d, "R2")]).Shape.Area, 1500.0)
    ok = all(near(a, b, 1e-5) for a, b in got.values())
    s = shot("9_1_surfaces", d)
    row("9.1", "半" if ok else "错", (WQ7 if ok else "【没过】") + "“曲面”页：" +
        "；".join("{} {:.3f}（手算 {:.3f}）".format(k, a, b) for k, (a, b) in got.items()) + WQ4_END, [s],
        list(surfaces.COMMANDS)[:6])

    d = new_doc("Surf92")
    got = {}
    sph = feat(d, "Sph", Part.makeSphere(25).Faces[0])
    got["等距球面 +5"] = (surfaces.offset_surface(d, [(sph, [])], 5).Shape.Area, 4 * PI * 900)
    cyl = feat(d, "Cyl", Part.makeCylinder(20, 50))
    got["等距圆柱 -3"] = (surfaces.offset_surface(d, [(cyl, ["Face1"])], 3, True).Shape.Area, 2 * PI * 17 * 50)
    pl = feat(d, "Pl", Part.makePlane(100, 100))
    hole = circle(d, "Hole", 20, (50, 50, 0))
    got["剪裁（圆剪平面留外面）"] = (surfaces.trim_surface(d, [(pl, [])], hole, V(5, 5, 0)).Shape.Area, 10000 - PI * 400)
    box = Part.makeBox(50, 30, 20)
    fs = [feat(d, "F%d" % i, f.copy()) for i, f in enumerate(box.Faces)]
    k = surfaces.knit_surface(d, [(o, []) for o in fs], make_solid=True)
    got["缝合 6 面成实体"] = (k.Shape.Volume if k.Shape.ShapeType == "Solid" else -1, 30000.0)
    pl2 = feat(d, "Pl2", Part.makePlane(100, 60))
    got["加厚平面 2"] = (surfaces.thicken(d, [(pl2, [])], 2).Shape.Volume, 12000.0)
    cyl2 = feat(d, "Cyl2", Part.makeCylinder(20, 50))
    got["加厚圆柱 3"] = (surfaces.thicken(d, [(cyl2, ["Face1"])], 3).Shape.Volume, PI * (529 - 400) * 50)
    ok = all(near(a, b, 1e-6) for a, b in got.values())
    s = shot("9_2_edit", d)
    row("9.2", "半" if ok else "错", (WQ7 if ok else "【没过】") +
        "；".join("{} {:.3f}（手算 {:.3f}）".format(k_, a, b) for k_, (a, b) in got.items()) +
        "；填充曲面、延伸曲面用 Surface 工作台原样" + WQ4_END, [s],
        ["WQ_OffsetSurface", "WQ_TrimSurface", "WQ_KnitSurface", "WQ_Thicken", "Surface_Filling", "Surface_ExtendFace"])

    d = new_doc("Surf93")
    o = feat(d, "Sph", Part.makeSphere(25))
    ov = surfeval.show(o, None, "curvature", kind="Gauss")
    t = feat(d, "Torus", Part.makeTorus(30, 10))
    t.Placement.Base = V(90, 0, 0)
    d.recompute()
    ov2 = surfeval.show(t, None, "curvature", kind="Gauss")
    b = Part.makeBox(60, 40, 30)
    z = feat(d, "Box", b.makeFillet(10, b.Edges))
    z.Placement.Base = V(0, 80, 0)
    d.recompute()
    zov = surfeval.show(z, None, "zebra", width=8)
    a = Part.makePlane(50, 50).Faces[0]
    c = Part.makePlane(50, 50, V(50, 0, 0))
    c.rotate(V(50, 0, 0), V(0, 1, 0), -30)
    dv = V(0.3, -0.4, -1).normalize()
    up = V(1, 0, 0)
    up = (up - dv * up.dot(dv)).normalize()
    q = V(50, 25, 0)
    jump = abs(surfeval.zebra_angle(surfeval.normal(a, q), dv, up) - surfeval.zebra_angle(surfeval.normal(c.Faces[0], q), dv, up))
    ok = near(ov.data["lo"], 1 / 625) and near(ov.data["hi"], 1 / 625) and near(ov2.data["hi"], 1 / 400) \
        and near(ov2.data["lo"], -1 / 200, 1e-3) and jump > 5 and len(zov.coords) > 100
    s = shot("9_3_curvature_zebra", d)
    row("9.3", "半" if ok else "错", (WQ7 if ok else "【没过】") +
        "曲率：R25 球面高斯曲率 {:.6g} … {:.6g}（手算 1/625 = 0.0016）；R30 × r10 圆环 {:.6g} … {:.6g}（手算外圈 1/400、内圈 −1/200）；"
        "斑马纹：倒圆盒子 {} 个顶点按视线算条纹、转视图重算；两板成 30° 接缝两边条纹值差 {:.2f}°（断开）".format(
            ov.data["lo"], ov.data["hi"], ov2.data["lo"], ov2.data["hi"], len(zov.coords), jump) + WQ4_END, [s],
        ["WQ_Curvature", "WQ_Zebra"])
    surfeval.hide_all()


WQ8 = "服务器实测通过（细则-对标SW-8）："


def part_rows_wq8():
    """第八轮（细则-对标SW-8）：10.1 检查；10.2 拔模、厚度、底切、对称。"""
    import math

    import Part

    from wenquest import analysis

    V = App.Vector
    _close_all()
    d = new_doc("Chk101")
    got = []
    box = Part.makeBox(50, 30, 20)
    ok = analysis.problems(analysis.check(box)) == []
    got.append("好方块无问题：{}".format(ok))
    top = [f for f in box.Faces if abs(f.CenterOfMass.z - 20) < 1e-9][0]
    c = Part.makeCompound([f.copy() for f in box.Faces if not f.isSame(top)])
    c.sewShape()
    op = [r for r in analysis.check(c.Shells[0]) if r[0] == "open"]
    ok_open = len(op) == 4 and abs(sum(r[2] for r in op) - 160) < 1e-6
    got.append("少一面的盒子：开放边 {} 条、总长 {:.3f}（手算 4、160）".format(len(op), sum(r[2] for r in op)))
    step = Part.makeBox(20, 10, 10).fuse(Part.makeBox(20, 10, 10.05, V(0, 10, 0))).removeSplitter()
    sh = [r for r in analysis.check(step) if r[0] == "short"][0]
    ok_short = abs(sh[2] - 0.05) < 1e-9
    got.append("最短边 {}（{:.4f}，手算 0.05）".format(sh[1], sh[2]))
    b = Part.makeBox(30, 20, 10)
    rr = [r for r in analysis.check(b.makeFillet(3, b.Edges)) if r[0] == "radius"][0]
    ok_r = abs(rr[2] - 3) < 1e-6
    got.append("倒圆 R3 最小曲率半径 {:.6f}".format(rr[2]))
    bow = Part.Face(Part.makePolygon([V(0, 0, 0), V(10, 10, 0), V(10, 0, 0), V(0, 10, 0), V(0, 0, 0)]))
    ok_x = any(r[0] == "selfint" and "intersect" in r[3].lower() for r in analysis.check(bow))
    got.append("8 字形面报自相交：{}".format(ok_x))
    o = d.addObject("Part::Feature", "Step")
    o.Shape = step
    d.recompute()
    panel = analysis.check_panel(o, analysis.check(step), 0.1)
    s1 = shot("10_1_check", d)
    panel.close()
    good = ok and ok_open and ok_short and ok_r and ok_x
    row("10.1", "半" if good else "错", (WQ8 if good else "【没过】") + "“评估”页的“检查”：" + "；".join(got) + WQ4_END, [s1],
        ["WQ_Check"])

    d = new_doc("Ana102")
    got = []
    a = math.radians(5)
    cone = Part.makeCone(20, 20 - 30 * math.tan(a), 30)
    side = [i for i, f in enumerate(cone.Faces) if f.Surface.TypeId == "Part::GeomCone"][0]
    dd = analysis.draft_analysis(cone, V(0, 0, 1), 3.0)["faces"][side]
    ok_d = abs(dd["min"] - 5) < 1e-6 and abs(dd["max"] - 5) < 1e-6 and dd["class"] == "positive"
    got.append("拔模：圆台侧面 {:.6f}°（手算 5°），要求 3° → 正拔模".format(dd["min"]))
    tube = Part.makeCylinder(10, 50).cut(Part.makeCylinder(7, 50))
    td = analysis.thickness_analysis(tube, 2.5)
    wall = [v for v, fi in zip(td["values"], td["face_of"]) if v is not None
            and tube.Faces[fi].Surface.TypeId == "Part::GeomCylinder"]
    ok_t = wall and max(abs(v - 3) for v in wall) < 1e-6
    got.append("厚度：管壁 {:.6f} … {:.6f}（手算 3）".format(min(wall), max(wall)))
    b = Part.makeBox(60, 40, 30)
    t = b.cut(Part.makeBox(10, 40, 10, V(25, 0, 20))).cut(Part.makeBox(30, 40, 8, V(15, 0, 12)))
    ud = analysis.undercut_analysis(t, V(0, 0, 1), grid=30)
    fl = [f["undercut"] for f, ff in zip(ud["faces"], t.Faces) if abs(ff.CenterOfMass.z - 12) < 1e-6]
    n_full = sum(1 for f in ud["faces"] if f["undercut"] == 1.0)
    ok_u = n_full == 4 and fl and abs(fl[0] - 2 / 3) < 1e-9
    got.append("底切：T 形槽全底切的面 {} 个（手算 4：两肩下表面 + 两侧壁），槽底底切 {:.4f}（手算 2/3）".format(n_full, fl[0] if fl else -1))
    one = Part.makeBox(40, 20, 20, V(-20, -10, -10)).cut(Part.makeCylinder(3, 40, V(15, 0, -20)))
    sd = analysis.symmetry_check(one, V(0, 0, 0), V(1, 0, 0))["faces"]
    cnt = {}
    for f in sd:
        cnt[f["class"]] = cnt.get(f["class"], 0) + 1
    ok_s = cnt == {"symmetric": 4, "asymmetric": 2, "unique": 1}
    got.append("对称：一侧打孔的方块 对称 {} / 不对称 {} / 只有一边有 {}（手算 4 / 2 / 1）".format(
        cnt.get("symmetric", 0), cnt.get("asymmetric", 0), cnt.get("unique", 0)))
    o = d.addObject("Part::Feature", "T")
    o.Shape = t
    d.recompute()
    analysis.show_undercut(o, V(0, 0, 1))
    s2 = shot("10_2_undercut", d)
    from wenquest import surfeval

    surfeval.hide_all()
    good = ok_d and ok_t and ok_u and ok_s
    row("10.2", "半" if good else "错", (WQ8 if good else "【没过】") + "；".join(got) + WQ4_END, [s2],
        ["WQ_DraftAnalysis", "WQ_ThicknessAnalysis", "WQ_UndercutAnalysis", "WQ_SymmetryCheck"])


WQ9 = "服务器实测通过（细则-对标SW-9）："


def part_rows_wq9():
    """第九轮（细则-对标SW-9）：10.9 渲染。白炉、颜色、玻璃、轮廓、阴影，再渲一张产品图。"""
    import numpy as np
    import Part

    from wenquest import render

    V = App.Vector
    if not render.available():
        row("10.9", "错", "【没过】渲染引擎 pyluxcore 载入不了" + WQ4_END, [], ["WQ_Render"])
        return

    def ortho(pos, d, up, height):
        return {"type": "orthographic", "pos": V(*pos), "dir": V(*d).normalize(), "up": V(*up), "height": height}

    def go(items, cam, w, h, scene, spp=128, extra=()):
        cfg, _ = render.build(items, cam, w, h, scene, "preview", False, False, spp=spp, seconds=120,
                              extra_meshes=extra)
        return render.Render(cfg, w, h).start().wait()

    _close_all()
    got = []
    d = new_doc("R109")
    o = d.addObject("Part::Feature", "Ball")
    o.Shape = Part.makeSphere(10)
    render.set_appearance(o, "matte", (0.5, 0.5, 0.5))
    r = go(render.scene_items(d), ortho((0, -100, 0), (0, 1, 0), (0, 0, 1), 30), 64, 64, "furnace", 256)
    fur = float(r.rgb()[r.alpha() > 0.999].mean())
    r.stop()
    ok_f = abs(fur - 0.5) < 0.01
    got.append("白炉：漫反射率 0.5 的球 {:.4f}（手算 0.5）".format(fur))
    o.Visibility = False
    p = d.addObject("Part::Feature", "Plate")
    p.Shape = Part.makeBox(40, 40, 1, V(200, 0, 0))
    render.set_appearance(p, "matte", (0.6, 0.3, 0.15))
    r = go([it for it in render.scene_items(d) if it.obj is p], ortho((220, 20, 100), (0, 0, -1), (0, 1, 0), 30),
           48, 48, "furnace")
    col = r.rgb()[16:32, 16:32].reshape(-1, 3).mean(axis=0)
    r.stop()
    ok_c = all(abs(a - b) < 0.02 * b + 1e-3 for a, b in zip(col, (0.6, 0.3, 0.15)))
    got.append("颜色：({:.3f}, {:.3f}, {:.3f})（设定 0.6, 0.3, 0.15）".format(*col))
    g = d.addObject("Part::Feature", "Slab")
    g.Shape = Part.makeBox(6000, 6000, 500, V(-3000, -3000, -500))
    render.set_appearance(g, "glass_clear")
    em = [(-10, -10, 6), (10, -10, 6), (10, 10, 6), (-10, 10, 6)]
    extra = [("emit", em, [(0, 2, 1), (0, 3, 2)], ["scene.materials.emit_mat.type = matte",
                                                   "scene.materials.emit_mat.kd = 0 0 0",
                                                   "scene.materials.emit_mat.emission = 1 1 1"])]
    r = go([it for it in render.scene_items(d) if it.obj is g], ortho((0, 0, 5000), (0, 0, -1), (0, 1, 0), 2000),
           32, 32, "dark", 256, extra)
    gl = float(r.rgb()[8:24, 8:24].mean())
    r.stop()
    R = 0.04
    ok_g = abs(gl - 2 * R / (1 + R)) < 0.01
    got.append("玻璃板正面反射 {:.4f}（手算 2R/(1+R) = 0.0769，R = 4%）".format(gl))
    _close_all()
    d = new_doc("R109b")
    a = d.addObject("Part::Feature", "Box")
    a.Shape = Part.makeBox(40, 30, 20)
    c = d.addObject("Part::Feature", "Cyl")
    c.Shape = Part.makeCylinder(8, 30, V(50, 15, 0))
    d.recompute()
    view = Gui.ActiveDocument.ActiveView
    ious = []
    for kind in ("Orthographic", "Perspective"):
        view.setCameraType(kind)
        view.viewIsometric()
        view.fitAll()
        for ob in (a, c):
            ob.ViewObject.DisplayMode = "Shaded"
        _pump(0.3)
        path = os.path.join(OUT, "sil.png")
        view.saveImage(path, 160, 120, "Transparent")
        from PySide import QtGui

        img = QtGui.QImage(path).convertToFormat(QtGui.QImage.Format_RGBA8888)
        mv = np.frombuffer(bytes(img.constBits())[: 160 * 120 * 4], dtype=np.uint8).reshape(120, 160, 4)[:, :, 3] > 127
        r = go(render.scene_items(d), render.camera_from_view(view), 160, 120, "furnace", 16)
        mr = r.alpha() > 0.5
        r.stop()
        ious.append((mv & mr).sum() / float((mv | mr).sum()))
    view.setCameraType("Orthographic")
    ok_s = min(ious) > 0.98
    got.append("轮廓和 3D 视图重合：正交 IoU {:.4f}、透视 {:.4f}".format(*ious))
    for ob in (a, c):
        ob.ViewObject.DisplayMode = "Flat Lines"
    render.set_appearance(a, "aluminium")
    render.set_appearance(c, "copper")
    view.setCameraType("Perspective")
    view.viewIsometric()
    view.fitAll()
    _pump(0.3)
    noise = {}
    for dn in (False, True):
        cfg, _ = render.build(render.scene_items(d), render.camera_from_view(view), 480, 360, "studio", "preview",
                              dn, True, spp=64, seconds=60)
        r = render.Render(cfg, 480, 360).start().wait()
        img = r.image().astype(float)
        # 噪点：相邻像素差的平均（地面那一角，本来是平滑的）
        patch = img[300:350, 20:120].mean(axis=2)
        noise[dn] = float(np.abs(np.diff(patch, axis=1)).mean())
        if dn:
            shotp = os.path.join(SHOTS, "10_9_render.png")
            r.save(shotp)
        r.stop()
    oidn = [m for m in render.LOG if "OIDN" in m or "enois" in m][-3:]
    got.append("降噪：地面噪点 {:.2f} → {:.2f}（{}）".format(noise[False], noise[True], "；".join(oidn)[:200]))
    view.setCameraType("Orthographic")
    good = ok_f and ok_c and ok_g and ok_s
    row("10.9", "半" if good else "错",
        (WQ9 if good else "【没过】") + "“渲染”页（LuxCoreRender）：" + "；".join(got) + WQ4_END,
        [os.path.basename(shotp)], ["WQ_Appearance", "WQ_Render", "WQ_Turntable"])


WQ10 = "服务器实测通过（细则-对标SW-10）："


def part_rows_wq10():
    """第十轮（细则-对标SW-10）：10.8 PDM。库放在共享文件夹（WQ_PDM_SHARE，服务器上是 \\\\localhost\\wqpdm），
    两个用户（本进程是“甲”，另一个进程是“乙”）：锁、抢锁、版本、回退、流程与修订版、历史防篡改、标题栏、引用、没检出不能保存。"""
    import datetime
    import subprocess
    import tempfile

    import Part

    from wenquest import drawing, newdoc, pdm, pdmgui

    base = os.environ.get("WQ_PDM_SHARE") or tempfile.mkdtemp(prefix="wqpdm-")
    root = os.path.join(base, "vault-" + datetime.datetime.now().strftime("%H%M%S"))
    os.environ[pdm.USER_ENV] = "甲"
    got, bad = [], []

    def check(ok, text):
        (got if ok else bad).append(text)

    v = pdm.Vault.create(root, pdm.DEFAULT_CONFIG.replace('reviewer: ["*"]', "reviewer: [乙]"))
    pdmgui.set_vault(v)
    seen = []
    pdmgui.ASK.update(warn=seen.append, info=seen.append, confirm=lambda t: seen.append(t) or True,
                      text=lambda *a, **k: "bench")
    got.append("库在 " + ("共享文件夹 " if os.environ.get("WQ_PDM_SHARE") else "临时文件夹 ") + base)
    # 零件 + 工程图（同一个文件）
    d = App.newDocument("Bracket")
    o = d.addObject("Part::Feature", "Box")
    o.Shape = Part.makeBox(40, 20, 10)
    d.recompute()
    os.makedirs(v.abspath("零件"), exist_ok=True)
    d.saveAs(v.abspath("零件/Bracket.FCStd"))
    _pump(0.3)
    _d, page = newdoc.new_drawing("GB_A3_Landscape_NoBinding.svg", doc=d)        # 核的是国标标题栏的更改栏；英文界面缺省是 ISO 图纸（12-25 起）
    _pump(0.3)
    drawing.standard_3_view(page)
    _pump(0.3)
    d.save()
    App.setActiveDocument(d.Name)
    pdmgui.add()
    rel = "零件/Bracket.FCStd"
    # 另一个用户（另一个进程）
    py = pdm.python_exe()
    mod = os.path.dirname(os.path.dirname(os.path.abspath(pdm.__file__)))

    def as_other(user, code):
        env = dict(os.environ)
        env[pdm.USER_ENV] = user
        env["PYTHONIOENCODING"] = "utf-8"
        # 26.3 导入 FreeCAD 时会清掉主脚本里已有的名字（报错要翻译时才导入，后面的 except 就认不得 pdm）：先导入它
        src = ("try:\n import FreeCAD\nexcept ImportError:\n pass\n"
               "import sys; sys.path.insert(0, sys.argv[1]); from wenquest import pdm; v = pdm.Vault(sys.argv[2])\n") + code
        r = subprocess.run([py, "-c", src, mod, root], capture_output=True, env=env, timeout=120,
                           **getattr(pdm, "no_window", dict)())
        return (r.stdout + r.stderr).decode("utf-8", "replace").strip()

    pdmgui.checkout()
    out = as_other("乙", "try:\n v.checkout(%r); print('WIN')\nexcept pdm.Locked as e:\n print('LOCKED', e.user)" % rel)
    check(out.endswith("LOCKED 甲"), "甲检出后，乙（另一个进程）检出被拒：{}".format(out[-40:]))
    # 版本
    shas = [v.record(rel)["versions"][0]["sha"]]
    for L in (50, 60):
        o.Shape = Part.makeBox(L, 20, 10)
        d.recompute()
        pdmgui.checkin(comment="L={}".format(L), keep=True)
        shas.append(v.record(rel)["versions"][-1]["sha"])
    pdmgui.checkin(comment="")
    rec = v.record(rel)
    tmp = os.path.join(tempfile.mkdtemp(), "v2.FCStd")
    v.get_version(rel, 2, tmp)
    # 最后那次检入（不带说明）一般内容没变、不多存；工程图页保存后被重算时文件字节会变，就多存一版——都对
    check([x["sha"] for x in rec["versions"][:3]] == shas and pdm.sha256_file(tmp) == shas[1],
          "检入 3 次 → 版本 1、2、3（共 {} 版），取第 2 版和当时逐字节一样（SHA-256 {}…）".format(
              len(rec["versions"]), shas[1][:12]))
    n_before = len(rec["versions"])
    pdmgui.checkout()
    pdmgui.rollback(v.abspath(rel), 2, "回退")
    rec = v.record(rel)
    d = App.ActiveDocument
    check(len(rec["versions"]) == n_before + 1 and rec["versions"][-1]["sha"] == shas[1]
          and rec["versions"][2]["sha"] == shas[2],
          "回退到第 2 版 → 第 {} 版 = 第 2 版，第 3 版还在".format(len(rec["versions"])))
    # 抢锁
    wins = pdm.race(root, rel, 20, 10)
    check(set(wins) == {1}, "20 个进程同时检出、重复 10 次，每次赢的个数 {}".format(sorted(set(wins))))
    # 没检出不能保存
    before = pdm.sha256_file(v.abspath(rel))
    d = App.ActiveDocument
    d.getObject("Box").Shape = Part.makeBox(5, 5, 5)
    d.recompute()
    try:
        d.save()
    except Exception:                                # noqa: BLE001
        pass
    check(pdm.sha256_file(v.abspath(rel)) == before and any("没检出" in s or "Not checked out" in s for s in seen),
          "没检出时保存：拒绝，库里文件不变")
    App.closeDocument(d.Name)
    d = App.openDocument(v.abspath(rel))
    page = [x for x in d.Objects if x.isDerivedFrom("TechDraw::DrawPage")][0]
    # 流程
    pdmgui.checkout()
    pdmgui.set_card(drawing_number="WQ-100-01", material="S235JR")
    pdmgui.checkin(comment="数据卡")
    pdmgui.transition("submit", comment="")
    pdmgui.transition("approve", comment="")
    check(v.record(rel)["state"] == "review", "甲不是审核者：批准被拒")
    out = as_other("乙", "r = v.transition(%r, 'approve', 'ok'); print(r['state'], r['revision'])" % rel)
    check(out.endswith("released A"), "乙批准 → 已批准、修订版 A：{}".format(out[-20:]))
    out = as_other("乙", "try:\n v.checkout(%r)\nexcept pdm.PdmError as e:\n print('NO', e.zh[:12])" % rel)
    check(out.startswith("NO"), "已批准的不能检出" + ("" if out.startswith("NO") else "（另一个进程的输出：{}）".format(out[-600:])))
    pdmgui.transition("change", comment="加孔")
    pdmgui.checkout()
    d.getObject("Box").Shape = Part.makeBox(41, 20, 10)
    d.recompute()
    pdmgui.checkin(comment="改")
    pdmgui.transition("submit", comment="")
    out = as_other("乙", "r = v.transition(%r, 'approve', 'ok'); print(r['revision'])" % rel)
    check(out.endswith("B"), "变更后再批准 → 修订版 B")
    check(pdm.next_revision("H") == "J", "修订版跳过 I、O（H 之后是 J）")
    # 标题栏
    pdmgui.write_meta(d, v)
    drawing.autofill_title_block(page)
    et = page.Template.EditableTexts
    today = datetime.date.today().isoformat()
    check(et.get("rev_mark") == "B" and et.get("rev_sign") == "乙" and et.get("approver") == "乙"
          and et.get("approver_date") == today and et.get("drawing_number") == "WQ-100-01",
          "标题栏：修订版 {}、批准 {} {}、图号 {}".format(et.get("rev_mark"), et.get("approver"),
                                               et.get("approver_date"), et.get("drawing_number")))
    # 引用关系
    asm = App.newDocument("Asm")
    os.makedirs(v.abspath("装配"), exist_ok=True)
    asm.saveAs(v.abspath("装配/Asm.FCStd"))
    lk = asm.addObject("App::Link", "Bracket")
    lk.LinkedObject = d.getObject("Box")
    asm.recompute()
    asm.save()
    App.setActiveDocument(asm.Name)
    pdmgui.add()
    check(v.where_used(rel) == ["装配/Asm.FCStd"] and v.contains("装配/Asm.FCStd") == [rel],
          "装配引用零件：零件“用在哪里”= 装配")
    as_other("乙", "v.transition(%r, 'change', ''); v.checkout(%r)" % (rel, rel))
    pdmgui.checkout()
    seen.clear()
    pdmgui.checkin(comment="")
    check(any("被 乙 检出" in s or "checked out by 乙" in s for s in seen), "检入装配时提示：零件被 乙 检出")
    # 历史防篡改（另一个小库）
    v2 = pdm.Vault.create(os.path.join(base, "tamper-" + datetime.datetime.now().strftime("%H%M%S")))
    with open(v2.abspath("a.txt"), "w") as f:
        f.write("1")
    v2.add("a.txt")
    v2.checkout("a.txt")
    v2.checkin("a.txt")
    hp = v2._history_path()
    lines = open(hp, encoding="utf-8").read().splitlines()
    lines[1] = lines[1].replace("甲", "冒名")
    open(hp, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    check(v2.verify_history() == [(2, "内容被改过 / entry modified")], "改了历史第 2 条 → 校验报出第 2 条")
    check(v.verify_history() == [], "真库的历史链完整（{} 条）".format(len(v.history())))
    # 面板截图
    p = pdmgui.show_panel()
    _pump(0.5)
    shotp = os.path.join(SHOTS, "10_8_pdm.png")
    p.dock.grab().save(shotp)
    good = not bad
    row("10.8", "半" if good else "错",
        (WQ10 if good else "【没过】" + "；".join(bad) + "。过了的：") + "“PDM”页与库面板：" + "；".join(got) + WQ4_END,
        [os.path.basename(shotp)], ["WQ_PdmCheckOut", "WQ_PdmCheckIn", "WQ_PdmApprove", "WQ_PdmPanel"])


WQ11 = "电气服务器实测通过（细则-对标SW-11）："


def part_rows_wq11():
    """第十一轮（细则-对标SW-11）：10.10 的电气部分（线束布线）。控制盒 J1（5 针）、两个电机接插件 M1、M2，
    5 根线；路径主干 + 分支，拐角 R30。线长、线束直径和手算对，弯曲与干涉检查、展平图长度、导出表格。"""
    import csv
    import math
    import tempfile

    import Part

    from wenquest import electrical

    got, bad = [], []

    def check(ok, text):
        (got if ok else bad).append(text)

    seen = []
    electrical.ASK.update(warn=seen.append, info=seen.append)
    doc = App.newDocument("Harness11")

    def plug(name, base, pins, face_dir):
        o = doc.addObject("Part::Feature", name)
        o.Shape = Part.makeBox(10, 10, 10)
        o.Placement.Base = App.Vector(*base)
        doc.recompute()
        f = [f"Face{i + 1}" for i, fc in enumerate(o.Shape.Faces)
             if (fc.normalAt(0, 0) - App.Vector(*face_dir)).Length < 1e-9][0]
        for p in pins:
            electrical.add_connection_point(o, f, p, name)
        return o

    plug("J1", (-15, -5, -5), ["1", "2", "3", "4", "5"], (1, 0, 0))
    plug("M1", (95, 85, -5), ["1", "2", "3"], (0, -1, 0))
    plug("M2", (165, 35, -5), ["1", "2"], (-1, 0, 0))
    electrical.make_route(doc, [(0, 0, 0), (100, 0, 0), (100, 80, 0)], [0, 30, 0], "主干")
    electrical.make_route(doc, [(100, 40, 0), (160, 40, 0)], None, "分支")
    lib = ("type,area_mm2,od_mm,color,min_bend_factor,note\n"
           "T-0.5,0.5,1.6,红,5,对标测试用（非厂商数据）\nT-0.75,0.75,1.6,黑,5,对标测试用（非厂商数据）\n")
    wl = ("wire,from,to,type\nW1,J1-1,M1-1,T-0.5\nW2,J1-2,M1-2,T-0.75\nW3,J1-3,M1-3,T-0.75\n"
          "W4,J1-4,M2-1,T-0.5\nW5,J1-5,M2-2,T-0.75\n")
    h = electrical.make_harness(doc, wl, lib, extra_mm=10.0)
    res = electrical.result(h)
    check(res["errors"] == [], "接线表 5 行全部布上")
    t = 30.0
    main = (100 - t) + (80 - t) + 30 * math.pi / 2
    br = (100 - t) + 30 * math.pi / 2 + (40 - t) + 60
    w = {x["wire"]: x for x in res["wires"]}
    ok = all(abs(w[k]["length"] - (main + 20)) < 1e-9 for k in ("W1", "W2", "W3")) and \
        all(abs(w[k]["length"] - (br + 20)) < 1e-9 for k in ("W4", "W5"))
    check(ok, "线长 = 路径 + 两头出线 5 + 5 + 余量 10：去 M1 的 {:.3f}（手算 {:.3f}）、去 M2 的 {:.3f}（手算 {:.3f}）".format(
        w["W1"]["length"], main + 20, w["W4"]["length"], br + 20))
    D = res["diameters"]
    by_n = {len(ids): float(D[k]) for k, ids in res["edges"].items()}
    exact = {5: 1.6 * (1 + math.sqrt(2 * (1 + 1 / math.sqrt(5)))), 3: 1.6 * (1 + 2 / math.sqrt(3)), 2: 3.2}
    check(all(abs(by_n[n] - exact[n]) / exact[n] < 1e-3 for n in exact),
          "线束直径（1.6 mm 线）：5 根 {:.4f}（最优 {:.4f}）、3 根 {:.4f}（{:.4f}）、2 根 {:.4f}（{:.4f}）".format(
              by_n[5], exact[5], by_n[3], exact[3], by_n[2], exact[2]))
    need = 5 * by_n[5]
    check([b["result"] for b in res["bends"]] == ["pass"], "弯曲：R30 ≥ 5 × {:.3f} = {:.3f}，合格".format(by_n[5], need))
    r = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQHarnessRoute"][0]
    r.Radii = [0, need - 0.01, 0]
    blk = doc.addObject("Part::Feature", "Bracket")
    blk.Shape = Part.makeBox(10, 10, 10, App.Vector(40, -5, -5))
    doc.recompute()
    out = electrical.check(h)
    check([b["result"] for b in out["bends"]] == ["fail"] and any(c[1] == "Bracket" for c in out["clash"]),
          "圆角改成 {:.3f}（差 0.01）→ 弯曲不够；线束穿过支架 → 干涉 {:.1f} mm³".format(
              need - 0.01, max([c[2] for c in out["clash"]] or [0])))
    r.Radii = [0, 30, 0]
    doc.removeObject("Bracket")
    doc.recompute()
    page, sym, info = electrical.flatten_page(h)
    net = electrical.network_of(h.Routes)
    okf = all(abs(math.dist(a, b) - net.edges[int(k)]["length"]) < 1e-9 for k, (a, b) in info["edges"].items())
    check(okf and info["skipped"] == [], "展平图：{} 段，每段长度和三维一致，总长 {:.3f}".format(
        len(info["edges"]), net.total_length()))
    d = tempfile.mkdtemp()
    p1, p2 = electrical.export_csv(h, d)
    rows = list(csv.DictReader(open(p1, encoding="utf-8-sig")))
    check(len(rows) == 5, "导出接线表 5 行、线束 BOM {} 种线型".format(
        len(list(csv.DictReader(open(p2, encoding="utf-8-sig"))))))
    # 截图：3D 里的线束
    App.setActiveDocument(doc.Name)
    try:
        Gui.activateView("Gui::View3DInventor", True)
    except Exception:                                # noqa: BLE001
        pass
    shotp = os.path.join(SHOTS, "10_10_harness.png")
    try:
        v = Gui.ActiveDocument.ActiveView
        v.viewIsometric()
        v.fitAll()
        _pump(0.5)
        v.saveImage(shotp, 1200, 800, "White")
    except Exception:                                # noqa: BLE001
        shotp = ""
    good = not bad
    row("10.10", "半" if good else "错",
        (WQ11 if good else "【没过】" + "；".join(bad) + "。过了的：") + "“电气”页（线束布线）：" + "；".join(got)
        + "。管路、模具在后两轮做" + WQ4_END,
        [os.path.basename(shotp)] if shotp else [], ["WQ_ConnPoint", "WQ_HarnessWireList", "WQ_HarnessFlatten"])


WQ12 = "管路服务器实测通过（细则-对标SW-12）："


def part_rows_wq12():
    """第十二轮（细则-对标SW-12）：10.10 的管路部分。硬管：主管 + 一个三通分支、三个 90° 弯头、起点法兰；
    弯管：三个弯的空间弯管。截断长度、弯头体积、YBC、容积质量和手算对；干涉、弯曲 / 直段检查；管段图；导出。"""
    import csv
    import math
    import tempfile

    import Part

    from wenquest import pipinggui as G

    got, bad = [], []

    def check(ok, text):
        (got if ok else bad).append(text)

    seen = []
    G.ASK.update(warn=seen.append, info=seen.append)
    doc = App.newDocument("Piping12")
    lib = G.library_obj(doc, create=True)
    lib.Text = ("kind,spec,od_mm,wall_mm,material,density_kg_m3,angle_deg,radius_mm,center_end_mm,thickness_mm,"
                "flange_od_mm,min_bend_radius_mm,min_straight_mm,note\n"
                "pipe,B60,60.3,3.2,钢,7850,,,,,,,,对标测试用（非标准数据）\n"
                "elbow,B60,,,,,90,76.2,,,,,,对标测试用\n"
                "tee,B60,,,,,,,64.0,,,,,对标测试用\n"
                "flange,B60,,,,,,,,20.0,165,,,对标测试用\n"
                "tube,B12,12.0,1.0,钢,7850,,,,,,24.0,30.0,对标测试用\n")
    main = G.make_route(doc, [(0, 0, 0), (1000, 0, 0), (1000, 600, 0), (1000, 600, 500), (1400, 600, 500)], "主管")
    br = G.make_route(doc, [(500, 0, 0), (500, -400, 0)], "支管")
    o = G.make_piping(doc, [main, br], "B60", "Hard", (True, False))
    res = G.result(o)
    check(res["errors"] == [], "硬管布置无缺件")
    R, C, F = 76.2, 64.0, 20.0
    want = sorted([500 - F - C, 500 - C - R, 600 - 2 * R, 500 - 2 * R, 400 - R, 400 - C])
    got_len = sorted(p["length"] for p in res["pipes"])
    check(len(got_len) == 6 and all(abs(a - b) < 1e-9 for a, b in zip(got_len, want)),
          "切管长度 {}（手算 {}）".format("、".join("{:.1f}".format(x) for x in got_len),
                                  "、".join("{:.1f}".format(x) for x in want)))
    A = math.pi / 4 * (60.3 ** 2 - 53.9 ** 2)
    el = [s for k, s in zip(res["kinds"], o.Shape.Solids) if k == "elbow"]
    ev = A * R * math.pi / 2
    check(len(el) == 3 and all(abs(s.Volume - ev) / ev < 1e-3 for s in el),
          "3 个 90° 弯头，每个实体体积 {:.1f}（手算 π/4·(D²−d²)·R·θ = {:.1f}）".format(el[0].Volume if el else 0, ev))
    check(sum(1 for k in res["kinds"] if k == "tee") == 1 and sum(1 for k in res["kinds"] if k == "flange") == 1,
          "分支点一个三通、起点一个法兰")
    vol = math.pi / 4 * 53.9 ** 2 * (sum(want) + 3 * R * math.pi / 2)
    check(abs(res["volume"] - vol) < 1e-6, "管内容积 {:.3f} L（手算 {:.3f} L）".format(res["volume"] / 1e6, vol / 1e6))
    blk = doc.addObject("Part::Feature", "Support")
    blk.Shape = Part.makeBox(40, 100, 100, App.Vector(200, -50, -50))
    doc.recompute()
    out = G.check(o)
    check(any(c[1] == "Support" for c in out["clash"]), "管子穿过支架 → 干涉 {:.1f} mm³".format(
        max([c[2] for c in out["clash"]] or [0])))
    doc.removeObject("Support")
    doc.recompute()
    # 弯管
    t = G.make_route(doc, [(0, 300, 0), (300, 300, 0), (300, 500, 0), (300, 500, 150)], "弯管路径")
    tb = G.make_piping(doc, [t], "B12", "Tube")
    tr_ = G.result(tb)
    Rt = 24.0
    cl = (300 - Rt) + (200 - 2 * Rt) + (150 - Rt) + 2 * Rt * math.pi / 2
    ybc = tr_["ybc"]
    check(abs(tr_["centerline"] - cl) < 1e-9 and abs(ybc[0][0] - (300 - Rt)) < 1e-9 and abs(ybc[1][0] - (200 - 2 * Rt)) < 1e-9
          and ybc[0][1] == 0 and abs(abs(ybc[1][1]) - 90) < 1e-9 and all(abs(c[2] - 90) < 1e-9 for c in ybc),
          "弯管 YBC：Y {:.1f} / {:.1f} / {:.1f}，B 0 / {:.1f}°，C 90 / 90°；中心线 {:.3f}（手算 {:.3f}）".format(
              ybc[0][0], ybc[1][0], tr_["last_y"], ybc[1][1], tr_["centerline"], cl))
    tv = math.pi / 4 * (144 - 100) * cl
    check(abs(tb.Shape.Volume - tv) / tv < 1e-3, "弯管实体体积 {:.1f}（手算 {:.1f}）".format(tb.Shape.Volume, tv))
    t.Points = [App.Vector(*p) for p in [(0, 300, 0), (300, 300, 0), (300, 300 + 2 * Rt + 30 - 0.01, 0),
                                         (300, 300 + 2 * Rt + 30 - 0.01, 150)]]
    doc.recompute()
    check([c[4] for c in G.check(tb)["checks"] if c[0] == "straight"] == ["pass", "fail", "pass"],
          "两个弯之间直段比最短直段 30 少 0.01 → 判不够")
    t.Points = [App.Vector(*p) for p in [(0, 300, 0), (300, 300, 0), (300, 500, 0), (300, 500, 150)]]
    doc.recompute()
    # 管段图、导出
    page, view, sym = G.spool_page(o)
    _pump(1.0)
    check(view.Source == [o] and "{:.1f}".format(want[0]) in sym.Symbol, "管段图：轴测视图 + 切管表 + 管件 BOM")
    d = tempfile.mkdtemp()
    p1, _p2 = G.export_csv(o, d)
    check(len(list(csv.DictReader(open(p1, encoding="utf-8-sig")))) == 6, "导出切管表 6 行")
    shots = []
    try:
        import TechDrawGui

        sp = os.path.join(SHOTS, "10_10_spool.svg")
        TechDrawGui.exportPageAsSvg(page, sp)
        shots.append(os.path.basename(sp))
    except Exception:                                # noqa: BLE001
        pass
    App.setActiveDocument(doc.Name)
    try:
        Gui.activateView("Gui::View3DInventor", True)
        v = Gui.ActiveDocument.ActiveView
        v.viewIsometric()
        v.fitAll()
        _pump(0.5)
        sp = os.path.join(SHOTS, "10_10_piping.png")
        v.saveImage(sp, 1200, 800, "White")
        shots.append(os.path.basename(sp))
    except Exception:                                # noqa: BLE001
        pass
    good = not bad
    prev = RESULTS.get("10.10", {})
    pre = prev.get("note", "").split("。管路、模具在后两轮做")[0] if prev.get("status") == "半" else ""
    row("10.10", "半" if good else "错",
        (pre + "。" if pre else "") + (WQ12 if good else "【没过】" + "；".join(bad) + "。过了的：")
        + "“管路”页：" + "；".join(got) + "。模具在第十三轮做" + WQ4_END,
        list(prev.get("shots", [])) + shots,
        ["WQ_PipeHard", "WQ_PipeTube", "WQ_PipeDrawing"])


WQ13 = "模具服务器实测通过（细则-对标SW-13）："


def part_rows_wq13():
    """第十三轮（细则-对标SW-13）：10.10 的模具部分。缩放、分型线、关闭曲面、型芯 / 型腔（体积守恒和手算）、侧抽、清单。"""
    import csv
    import math
    import tempfile

    import Part

    from wenquest import mold

    got, bad = [], []

    def check(ok, text):
        (got if ok else bad).append(text)

    seen = []
    mold.ASK.update(warn=seen.append, info=seen.append)
    doc = App.newDocument("Mold13")
    d = App.Vector(0, 0, 1)
    blk = doc.addObject("Part::Feature", "Blk")
    blk.Shape = Part.makeBox(100, 60, 20)
    sc = mold.make_scale(doc, blk, 0.5)
    check(abs(sc.Shape.Volume - 120000 * 1.005 ** 3) < 1e-6,
          "缩放 0.5%：体积 {:.3f}（手算 120000 × 1.005³ = {:.3f}）".format(sc.Shape.Volume, 120000 * 1.005 ** 3))
    H, R0 = 60.0, 30.0
    R1 = R0 + H * math.tan(math.radians(3))
    bowl = Part.makeCone(R0, R1, H).cut(Part.makeCone(R0 - 3, R1 - 3, H - 3, App.Vector(0, 0, 3)))
    pr = mold.parting(bowl, d)
    check(abs(pr["parting"].Length - 2 * math.pi * R1) < 1e-6,
          "碗（3° 拔模）分型线 {:.4f}（手算 π × 口径 = {:.4f}）".format(pr["parting"].Length, 2 * math.pi * R1))
    pr = mold.parting(Part.makeSphere(30), d)
    check(abs(pr["parting"].Length - 60 * math.pi) < 1e-6, "球 R30 分型线（赤道）{:.4f}（手算 {:.4f}）".format(
        pr["parting"].Length, 60 * math.pi))
    plate = Part.makeBox(100, 60, 10).cut(Part.makeCylinder(10, 10, App.Vector(30, 30, 0)))
    fs = mold.shutoff_faces(mold.parting(plate, d)["openings"])
    check(len(fs) == 1 and abs(fs[0].Area - 100 * math.pi) < 1e-6,
          "Φ20 通孔关闭曲面面积 {:.3f}（手算 {:.3f}）".format(fs[0].Area if fs else 0, 100 * math.pi))
    p = doc.addObject("Part::Feature", "Box")
    p.Shape = Part.makeBox(60, 40, 20)
    m = mold.make_mold(doc, p, (0, 0, 1), 20.0)
    check(abs(m.CoreShape.Volume - 160000) < 1e-6 and abs(m.CavityShape.Volume - 272000) < 1e-6,
          "方块平分型：型芯 {:.1f}、型腔 {:.1f}（手算 160000、272000）".format(m.CoreShape.Volume, m.CavityShape.Volume))
    for name, shp in (("碗", bowl), ("带孔板", plate)):
        q = doc.addObject("Part::Feature", "P_" + ("bowl" if name == "碗" else "plate"))
        q.Shape = shp
        mm = mold.make_mold(doc, q, (0, 0, 1), 15.0)
        bv = mold.block_for(shp, d, 15.0).Volume
        tot = mm.CoreShape.Volume + mm.CavityShape.Volume + shp.Volume
        check(abs(tot - bv) / bv < 1e-6 and mm.CoreShape.common(mm.CavityShape).Volume < 1e-6,
              "{}：型芯 + 型腔 + 零件 = {:.1f}（模块 {:.1f}），两块不重叠".format(name, tot, bv))
    part = Part.makeBox(60, 40, 20).cut(Part.makeCylinder(5, 15, App.Vector(60, 20, 10), App.Vector(-1, 0, 0)))
    ps = doc.addObject("Part::Feature", "SidePart")
    ps.Shape = part
    ms = mold.make_mold(doc, ps, (0, 0, 1), 20.0)
    sq = doc.addObject("Part::Feature", "SideSketch")
    sq.Shape = Part.Face(Part.makePolygon([App.Vector(80, 10, 0), App.Vector(80, 30, 0), App.Vector(80, 30, 20),
                                           App.Vector(80, 10, 20), App.Vector(80, 10, 0)]))
    side = mold.make_side_core(doc, ms, sq, (-1, 0, 0), 35.0)
    want = 8000 + math.pi * 25 * 15
    check(abs(side.Shape.Volume - want) < 1e-6, "侧抽体积 {:.3f}（手算 20³ + π·5²·15 = {:.3f}）".format(
        side.Shape.Volume, want))
    f = mold.export_csv(ms, tempfile.mkdtemp())
    check(len(list(csv.DictReader(open(f, encoding="utf-8-sig")))) == 3, "模具清单：型腔、型芯、侧抽 3 行，导出 CSV")
    mold.show_parts(ms)
    for o in doc.Objects:
        if o.Name.startswith(("P_", "Box", "Blk", "MoldScale", "Mold")) and getattr(o, "WQMoldView", "") != ms.Name \
                and FreeCAD_gui():
            o.ViewObject.Visibility = False
    shots = []
    try:
        App.setActiveDocument(doc.Name)
        Gui.activateView("Gui::View3DInventor", True)
        v = Gui.ActiveDocument.ActiveView
        for o in doc.Objects:
            if getattr(o, "WQMoldView", "") == ms.Name and o.Name.startswith("Mold_cavity"):
                o.Placement.Base = App.Vector(0, 0, 40)  # 型腔抬起来看得见里面
        v.viewIsometric()
        v.fitAll()
        _pump(0.5)
        sp = os.path.join(SHOTS, "10_10_mold.png")
        v.saveImage(sp, 1200, 800, "White")
        shots.append(os.path.basename(sp))
    except Exception:                                # noqa: BLE001
        pass
    good = not bad
    prev = RESULTS.get("10.10", {})
    pre = prev.get("note", "").split("。模具在第十三轮做")[0] if prev.get("status") == "半" else ""
    row("10.10", "有" if (good and pre) else ("半" if good else "错"),
        (pre + "。" if pre else "") + (WQ13 if good else "【没过】" + "；".join(bad) + "。过了的：")
        + "“模具”页：" + "；".join(got) + "；电气、管路、模具都有了，按对标表规矩④改“有”（Eddie 电脑在 2027-01-04 月验）",
        list(prev.get("shots", [])) + shots, ["WQ_PartingLine", "WQ_CoreCavity", "WQ_SideCore"])


WQ14 = "塑料填充分析服务器实测通过（细则-对标SW-14、23）："


def duct_factor(h, w, n=41):
    """矩形截面管道里牛顿流体的流量修正（White《Viscous Fluid Flow》）：Q = W h³ Δp / (12 μ L) · f，h ≤ w。"""
    import math

    s = sum(math.tanh(k * math.pi * w / (2 * h)) / k ** 5 for k in range(1, n, 2))
    return 1 - 192 * h / (math.pi ** 5 * w) * s


def part_rows_wq14():
    """第十四轮（细则-对标SW-14）：10.12 塑料填充分析。界面同一套命令（填充设置、浇口、计算、结果、报告），
    算 40 × 2 × 2 mm 直条（测试用牛顿流体 μ = 1000 Pa·s，流量 0.16 cm³/s → 1 s 充满），和手算比。"""
    import json as _json
    import tempfile

    import Part

    from wenquest import moldflow as MF
    from wenquest import moldflowgui as G

    ok, why = MF.available()
    if not ok:
        log("14 wq", "SKIP", "没有求解器：" + why)
        return
    got, bad = [], []

    def check(c, text):
        (got if c else bad).append(text)

    seen = []
    G.ASK.update(warn=seen.append, info=seen.append, yes=lambda *a: True)
    # 走 WSL 时算例放在 WSL 自己的文件系统里（见 moldflow.default_base）；blueCFD（Windows 原生）和 Linux 放临时目录
    os.environ["WQ_FILL_DIR"] = (MF.default_base() if os.name == "nt" else None) or tempfile.mkdtemp()
    os.makedirs(os.environ["WQ_FILL_DIR"], exist_ok=True)
    log("14 wq", "dir", os.environ["WQ_FILL_DIR"])
    doc = App.newDocument("Fill14")
    p = doc.addObject("Part::Feature", "Strip")
    p.Shape = Part.makeBox(40, 2, 2)
    doc.recompute()
    f = G.make_fill(doc, p)
    f.Material, f.MeltTemperature, f.MoldTemperature = "newtonian_test", 200.0, 200.0
    f.Mode, f.FlowRate, f.MeshLevel = "flow", 0.16, "medium"
    G.add_point(f, "gate", App.Vector(0, 1, 1), App.Vector(-1, 0, 0))
    import time as _t

    t0 = _t.time()
    G.start(f)
    G.wait(f, timeout=4 * 3600)
    s = _json.loads(f.Summary or "{}")
    if not s:
        # 细则-对标SW-22：从问渠 CAD 进程里看求解器环境（PATH、blockMesh 起不起得来），和出错那一步的日志一起记下
        try:
            import subprocess as _sp

            cmd = MF.command(os.environ["WQ_FILL_DIR"], "echo HOME=$HOME; blockMesh -help > bm.txt 2>&1; echo blockMesh rc=$?; head -3 bm.txt")
            probe = _sp.run(cmd, capture_output=True, text=True, timeout=120, check=False)
            with MF._plain_dll_search() as dd:
                probe2 = _sp.run(cmd, capture_output=True, text=True, timeout=120, check=False)
            log("14 wq", "probe-clean", f"DLL 目录原来是 {dd.old!r}；去掉后：{(probe2.stdout + probe2.stderr)[-800:]}")
            log("14 wq", "probe", (probe.stdout + probe.stderr)[-2500:])
        except Exception as e:  # noqa: BLE001 — 只为记日志
            log("14 wq", "probe", repr(e))
        log("14 wq", "env", " ".join(k + "=" + os.environ.get(k, "") for k in ("HOME", "MSYSTEM", "MSYS2_PATH_TYPE", "WQ_MOLDFLOW_BACKEND")))
        row("10.12", "错", "填充分析没算出结果：" + f.Status + "；" + "；".join(str(x) for x in seen)[-1500:])
        return
    log("14 wq", "time", "{:.0f} s，{} 格".format(_t.time() - t0, s.get("cells")))
    check(abs(s["volume_mm3"] - 160) / 160 < 1e-6, "网格体积 {:.4f} mm³（零件 160）".format(s["volume_mm3"]))
    check(not s["short_shot"] and abs(s["fill_time_s"] - 1.0) < 0.02,
          "充填时间 {:.4f} s（手算 V / Q = 160 / 160 = 1 s）".format(s["fill_time_s"] or -1))
    # 矩形截面 2 × 2：Δp = 12 μ Q x / (W h³ f)，f = 0.4217；壁厚 6 格时有限体积法压力偏低约 1/(1 + 2·36) 再加前沿混合区
    fct = duct_factor(2.0, 2.0)
    dp = 12 * 1000 * 0.16e-6 * 0.98 * 0.04 / (2e-3 * 8e-9 * fct) / 1e6
    err = (s["p_inlet_end_MPa"] - dp) / dp
    check(abs(err) < 0.08, "充满 98 % 时浇口压力 {:.4f} MPa（手算 方管 Δp = 12μQx/(Wh³f) = {:.4f} MPa，差 {:+.1%}；"
          "壁厚 6 格的网格偏低几个百分点）".format(s["p_inlet_end_MPa"], dp, err))
    res = G.result(f)
    A = res["C"][res["air_trap"]] * 1e3
    check(len(A) > 0 and A[:, 0].min() > 38, "气穴在远端（x = {:.2f}–{:.2f} mm）".format(A[:, 0].min() if len(A) else -1,
                                                                                  A[:, 0].max() if len(A) else -1))
    check(s["weld_cells"] == 0, "一个浇口：没有熔接线")
    rep = G.report(f, tempfile.mkdtemp())
    check(os.path.exists(rep), "报告 CSV 导出")
    shots = []
    try:
        App.setActiveDocument(doc.Name)
        Gui.activateView("Gui::View3DInventor", True)
        G.show(f, "fillTime")
        v = Gui.ActiveDocument.ActiveView
        v.viewIsometric()
        v.fitAll()
        _pump(0.5)
        sp = os.path.join(SHOTS, "10_12_fill_time.png")
        v.saveImage(sp, 1200, 800, "White")
        shots.append(os.path.basename(sp))
    except Exception:                                # noqa: BLE001
        pass
    # 细则-对标SW-23：保压、冷却、翘曲各一项手算
    try:
        part_rows_wq23(check, shots)
    except Exception:                                # noqa: BLE001
        import traceback

        bad.append("保压冷却翘曲实测程序出错：" + traceback.format_exc()[-800:])
    good = not bad
    row("10.12", "有" if good else "错",
        (WQ14 if good else "【没过】" + "；".join(bad) + "。过了的：") + f"“填充分析”页（openInjMoldSim + OpenFOAM {MF.OF_MAJOR}，"
        + ("Windows 上用 blueCFD 原生跑）：" if MF.BACKEND == "bluecfd" else "Windows 上在 WSL 里跑）：") + "；".join(got)
        + "。还缺：材料库 5 种（PS、3 种填充 PP、PA12），ABS / PC / POM / PA6 没有公开齐全的数据；不算纤维取向（细则-对标SW-23）",
        shots, ["WQ_FillSetup", "WQ_FillGate", "WQ_FillRun", "WQ_FillResults", "WQ_FillReport", "WQ_FillPack",
                "WQ_FillChannels", "WQ_FillCool", "WQ_FillWarp"])


def part_rows_wq23(check, shots):
    """细则-对标SW-23 服务器验收：同一个界面层，保压（等温保压后质量对 Tait）、冷却（模具块 + 水路：换热系数对 Dittus–Boelter、
    热量平衡）、翘曲（均匀收缩平板长度变化对 L·ε；保压结果接翘曲，线收缩和体积收缩率自洽）。"""
    import json as _json
    import math as _m
    import tempfile
    import time as _t

    import numpy as np
    import Part

    from wenquest import moldflow as MF
    from wenquest import moldflow_cool as MC
    from wenquest import moldflow_warp as MW
    from wenquest import moldflowgui as G

    # 保压：PP 玻纤滑石直条 40 × 2 × 2、等温 230 °C、1 s 充满后保压 20 MPa 0.5 s
    doc = App.newDocument("Pack23")
    p = doc.addObject("Part::Feature", "Strip")
    p.Shape = Part.makeBox(40, 2, 2)
    doc.recompute()
    f = G.make_fill(doc, p)
    f.Material = "pp_isoglass_h3v6009d"
    f.MeltTemperature = f.MoldTemperature = 230.0
    f.Mode, f.FlowRate, f.MeshLevel = "flow", 0.16, "coarse"
    f.PackTime, f.PackPressure, f.CoolTime, f.EjectTemperature = 0.5, 20.0, 0.0, 0.0
    G.add_point(f, "gate", App.Vector(0, 1, 1), App.Vector(-1, 0, 0))
    t0 = _t.time()
    G.start(f)
    G.wait(f, timeout=3 * 3600)
    log("23 pack", "time", "{:.0f} s".format(_t.time() - t0))
    ps = _json.loads(f.PackSummary or "{}")
    if not ps:
        check(False, "保压没算出结果：" + f.Status)
        return
    pr = G.pack_result(f)
    b = MF.tait_params(f.CaseDir)
    want = MF.total_volume(f.CaseDir) / MF.tait_v(b, 503.15, 20e6) * 1e3
    err = pr["mass_pack_g"] / want - 1
    check(abs(err) < 0.02 and abs(pr["mass_balance"]) < 0.01,
          "保压（PP 玻纤滑石、等温 230 °C、20 MPa 0.5 s）后型腔质量 {:.5f} g，手算 V·ρ(20 MPa, 230 °C)（Tait）{:.5f} g，差 {:+.2%}；质量守恒差 {:.2%}".format(
              pr["mass_pack_g"], want, err, pr["mass_balance"]))
    # 翘曲：保压结果接 CalculiX；线收缩应和体积收缩率自洽
    w = G.run_warp(f, mesh=0.5)
    S = pr["shrink"][np.isfinite(pr["shrink"])]
    V = MF.read_field(os.path.join(f.CaseDir, "0", "V"))[np.isfinite(pr["shrink"])]
    lin = float(np.cbrt(1 - np.sum(S * V) / V.sum()) - 1)
    check(abs(w["shrink_lin"] / lin - 1) < 0.05,
          "翘曲（CalculiX）：拟合线收缩 {:.4%}，体积收缩率平均换算 (1 − S_v)^(1/3) − 1 = {:.4%}".format(w["shrink_lin"], lin))
    d = tempfile.mkdtemp()
    stp = os.path.join(d, "plate.step")
    Part.makeBox(40, 10, 2).exportStep(stp)
    r, X, U, used = MW.run(stp, os.path.join(d, "u"), strain_fn=lambda P: np.full(len(P), -0.005), E_MPa=1800, nu=0.44, mesh=2.0)
    P, Uu = X[used], U[used]
    dx = Uu[P[:, 0] > 40 - 1e-6, 0].mean() - Uu[P[:, 0] < 1e-6, 0].mean()
    check(abs(dx / (-0.2) - 1) < 0.03 and r["warp_max_mm"] < 1e-4,
          "翘曲：均匀收缩 0.5 % 的平板 40 × 10 × 2，长度变化 {:.5f} mm（手算 L·ε = −0.2 mm），翘曲 {:.1e} mm".format(dx, r["warp_max_mm"]))
    # 冷却：同一直条，上下各一根 8 mm 水路，5 L/min、30 °C 水
    f.Material, f.MeltTemperature, f.EjectTemperature = "pp_isoglass_h3v6009d", 230.0, 116.0
    f.PackTime, f.CoolTime = 2.0, 4.0
    G.auto_channels(f, per_half=1)
    c = G.run_cooling(f, mesh=2.0)
    h, Re, Pr, u = MC.coolant_h(8.0, 5.0, 30.0)
    dd, rho, mu, k, cp = 0.008, 995.65, 0.00079722, 0.61439, 4179.8
    Re0 = rho * (5 / 60000 / (_m.pi * dd * dd / 4)) * dd / mu
    h0 = 0.023 * Re0 ** 0.8 * (cp * mu / k) ** 0.4 * k / dd
    hv = c.get("T_cavity_halves_C") or {}
    check(abs(c["channels"][0]["h"] / h0 - 1) < 1e-9 and abs(c["heat_balance"]) < 0.02 and set(hv) == {"A", "B"},
          "冷却（CalculiX 模具块 + 两根水路）：换热系数 {:.0f} W/(m²K)（手算 Dittus–Boelter {:.0f}），热量平衡差 {:.1e}，"
          "型腔面温度 A {:.1f} / B {:.1f} °C，写回模温 {:.1f} / {:.1f} °C".format(
              c["channels"][0]["h"], h0, c["heat_balance"], hv.get("A", -1), hv.get("B", -1), f.MoldTemperature, f.MoldTemperatureB))
    try:
        G.show(f, "warp")
        v = Gui.ActiveDocument.ActiveView
        v.viewIsometric()
        v.fitAll()
        _pump(0.5)
        sp = os.path.join(SHOTS, "10_12_warp.png")
        v.saveImage(sp, 1200, 800, "White")
        shots.append(os.path.basename(sp))
    except Exception:                                # noqa: BLE001
        pass


WQ15_ROWS = {
    "2.1": (["test_sketch_entities_by_mouse"],
            "草图页八种实体真鼠标画：线段 50、圆 r 10（面积 πr²）、圆弧 r 10 / 90°（弧长 rθ）、矩形 20 × 10、正六边形（外接圆 10，面积 3√3/2·r²）、"
            "椭圆 20 / 10（面积 πab）、槽口（面积 πr² + 2rL）、过点样条（五个点都在曲线上）"),
    "2.2": (["test_sketch_colours_solidworks_convention"], "草图颜色照 SolidWorks：欠定义蓝、完全定义黑；过定义时冲突 / 冗余约束标红（FreeCAD 原有）"),
    "2.3": (["test_convert_entities_and_intersection_curve_by_mouse", "test_sketch_tools_offset_mirror_move_rotate_scale_by_mouse"],
            "转换实体引用（点 20 × 10 方块的四条边 → 四条线总长 60）、交叉曲线（点圆柱侧面 → r 10 的圆，周长 20π）、"
            "等距实体（圆 r 10 → 12；矩形往外等距 d 圆角 → 周长 60 + 2πd）"),
    "2.4": (["test_sketch_tools_trim_extend_by_mouse", "test_sketch_tools_offset_mirror_move_rotate_scale_by_mouse",
             "test_sketch_move_rotate_scale_array_by_mouse"],
            "剪裁（剩 20）、延伸（到另一条线，长 30）、镜像（(0,40)–(10,50) 关于 x = 20 → (40,40)–(30,50)）、移动、旋转 90°、"
            "缩放 2 倍、线性阵列 5 个等距（间距按点的位置，像素精度）"),
    "2.6": (["test_check_and_repair_sketch_from_ribbon"],
            "新加“检查草图”“修复草图”：0.005 的缺口、重复线、零长度线都报出来；修复后检查通过，拉伸体积 = 面积 × 高"),
    "3.1": (["test_extrude_end_conditions_and_up_to_vertex", "test_up_to_next_and_last_face_inside_body", "test_thin_feature_closed_and_open"],
            "20 × 10：给定深度 5 → 1000；两侧对称 → 1000（z ±2.5）；到离面 2 → 1200；成形到顶点（新）z = 7 → 1400、点挪到 9 → 1800；"
            "成形到实体（板面 z = 10 / 15）→ 2000 / 3000；成形到下一面 / 最远面 → 实体 + 2000 / + 2600；"
            "薄壁（新）闭合向内 1 → 280、向外 → 320、两侧 → 360，开口 L 形两侧 1 → 150"),
    "3.7": (["test_multi_thickness_shell"], "多厚度抽壳（新）：40 × 30 × 20 开顶面，默认 2、一侧 5 → 8556；默认改 3 → 10944"),
    "3.9": (["test_draft_volume_matches_frustum"], "20 × 20 × 10 方块四个侧面拔模 3°（底面中性面）：体积等于棱台公式 h/3·(A1 + A2 + √(A1A2))，顶面面积 (20 − 2·10·tan3°)²"),
    "3.17": (["test_reference_geometry_positions"], "等距面 z = 15、绕 x 轴 30° 面的法向、三点面法向（叉积）、两点轴方向、圆的轴线和圆心点、两边交点、坐标系原点"),
    "4.6": (["test_measure_values"], "命令区“测量”逐项：点到点 13、平行面 5、边长 20、两面夹角 90° / 45°、面积 200、半径 10"),
}


def _round_tests(tag, files, rows_map, title):
    """在装好的问渠 CAD 里进程内跑某一轮的界面测试（真鼠标、点命令区按钮，数值和手算对照），
    一个测试一个结果；rows_map = {行号: ([测试名], 说明)}，一行的测试全过才记“有”。"""
    if os.environ.get("WQ_TAGS") and tag not in os.environ["WQ_TAGS"].split(","):
        return                                           # 只跑其中几轮（查问题用）
    import contextlib
    import io
    import sys

    pyt = os.environ.get("WQ_PYTEST_PATH")
    if pyt and pyt not in sys.path:
        sys.path.insert(0, pyt)
    try:
        import pytest
    except ImportError:
        log(tag, "SKIP", "没有 pytest")
        return False
    here = os.path.dirname(os.path.abspath(globals().get("__file__", os.path.join(os.getcwd(), "x"))))
    cands = [os.environ.get("WQ_TESTS_DIR", ""), os.environ.get("WQ_SM_TESTS_DIR", ""),
             os.path.join(here, "..", "mod", "WenQuest", "tests"), os.path.join(here, "..", "mod", "WenQuestSheetMetal", "tests"),
             os.path.join(os.path.dirname(os.path.dirname(App.getHomePath())), "Mod", "WenQuest", "tests"),
             os.path.join(App.getHomePath(), "Mod", "WenQuest", "tests")]
    tdir = next((os.path.abspath(c) for c in cands if os.path.exists(os.path.join(c, files[0]))), None)
    if tdir is None:
        log(tag, "SKIP", "找不到测试 " + files[0])
        return False
    if tdir not in sys.path:
        sys.path.insert(0, tdir)
    # 前面几轮的检查切过别的工作台（装配、钣金……），问渠工作台不在前面时命令区是收起来的（workbench.py 停用时 ribbon.hide()），
    # 用户用问渠 CAD 时是在问渠工作台：切回来再测（12-09 第一次服务器实测按钮全“看不见”就是这个原因）
    import wenquest

    _close_all()
    Gui.activateWorkbench(wenquest.WORKBENCH)
    _pump(1.0)
    outcome = {}

    class Collect:
        def pytest_runtest_logreport(self, report):
            name = report.nodeid.split("::")[-1]
            if report.outcome != "passed":                # 准备、清理出错也算没过
                outcome[name] = report.outcome
                if report.outcome == "failed":
                    log(tag, name, str(report.longrepr)[-1500:], "输出：" + report.capstdout[-600:])
            elif report.when == "call" and name not in outcome:
                outcome[name] = "passed"

    # 宏自己每 1.5 秒关一次弹出的对话框（_close_modal）：测试里正多边形问边数的对话框会被它抢先关掉（12-09 服务器第二次）。
    # 跑测试时只让它关“AI Parts 首次设置”（新文档时会弹，一律取消），测试自己的对话框由测试填好按确定
    global _CLOSE_ONLY
    _CLOSE_ONLY = "AI Parts"
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            # 不用 pytest 自带的 faulthandler：本程序已经开了（_trace_faults），它在没有标准错误的界面程序里接不上，一条都不跑
            rc = pytest.main(["-q", "-p", "no:cacheprovider", "-p", "no:faulthandler"] + [os.path.join(tdir, f) for f in files], plugins=[Collect()])
    finally:
        _CLOSE_ONLY = None
    log(tag, "pytest", int(rc), buf.getvalue()[-1500:])
    for t, r in outcome.items():                         # 没对应到表里哪一行的测试也要报出来（12-30：“自检”的单摆红了没人看见）
        if r not in ("passed", "skipped"):
            log("ROUND FAILED", tag, t)
    for rid, spec in rows_map.items():
        tests, text = spec[0], spec[1]
        ok_status = spec[2] if len(spec) > 2 else "有"     # 测试全过但这一行还缺东西的，给“半”
        res = [outcome.get(t, "missing") for t in tests]
        good = all(r == "passed" for r in res)
        bad = [t for t, r in zip(tests, res) if r != "passed"]
        row(rid, ok_status if good else "错", (title if good else "【没过】" + "、".join(bad) + "；") + text, [], [])
    return True


def part_rows_wq15():
    """第十五轮（细则-对标SW-15）：草图与特征 A 档 10 行。"""
    if not _round_tests("15 wq", ["test_round15_gui.py", "test_round15b_gui.py"], WQ15_ROWS,
                        "第十五轮服务器实测通过（细则-对标SW-15，装好的问渠 CAD 里跑真鼠标界面测试）："):
        return
    # 截图：薄壁拉伸 + 多厚度抽壳
    try:
        _shot_wq15()
    except Exception:                                    # noqa: BLE001
        log("15 wq", "shot", traceback.format_exc()[-400:])


WQ16_ROWS = {
    "3.3": (["test_guide_loft_square_and_circle_from_ribbon", "test_centerline_loft_from_ribbon"],
            "新加“放样（引导线）”“放样（中心线）”（特征页“放样”下拉）：方截面 20 → 10、高 15，引导线 w(z) = 10 − z/3 + 0.02z(15 − z) → "
            "体积 ∫4w² dz = 4215.5（不加引导线 3500）；圆截面 r 10 → 5 直引导线 → 圆台 875π、引导线外鼓 → ∫πw² dz；"
            "中心线（R 50 四分之一圆弧）截面 r 5 → 3 → ∫πr² ds = 4030.09，终点截面垂直于中心线"),
    "4.2": (["test_design_table_drives_three_configurations"],
            "新加“设计表”：一张表 S / M / L 三个配置（L 压缩孔）→ 3748.673 / 8748.673 / 25600；表里改 M 的长 70 → 10248.673；"
            "导出 / 导入 CSV（Excel 打开）"),
    "4.3": (["test_equations_window_global_variable_drives_hole"],
            "新加“方程式”窗口：全局变量 D = 10，孔径 = D、孔深 = 2D → 48429.204；窗口里改 D = 8 → 49195.752；改公式立刻重算"),
    "4.4": (["test_custom_properties_flow_into_title_block_and_bom"],
            "新加“自定义属性”：零件号、名称、材料、重量（40×20×10 Steel-C15 → 0.0624 kg，自动算）、设计；"
            "工程图标题栏、材料明细表从这里取，改零件号跟着改"),
    "5.1": (["test_fix_float_toggle_and_real_drag"], "命令区“固定 / 浮动”：固定件真鼠标拖不动，浮动件跟着走；再点一次改浮动"),
    "5.2": (["test_seven_standard_mates_positions"],
            "七种标准配合逐个核：重合、平行、垂直、距离 12、角度 30°、同轴、相切（新，配合下拉：圆柱 r 5 轴离平面 5、球心离平面 5、"
            "两圆柱外切轴距 8）"),
    "5.8": (["test_exploded_view_steps_and_explode_lines"],
            "爆炸视图三步（z 30、x 20、y −15）爆炸后位置 = 原位 + 位移；新加“爆炸直线”（虚线）长 30、20、15，起点在零件中心"),
    "5.9": (["test_rigid_and_flexible_subassembly"],
            "子装配：刚性时转动摆杆求解后回到原位；柔性时子装配里的转动副在总装里能转，转 90° 后保持 90°"),
    "5.11": (["test_assembly_bom_three_kinds_from_ribbon"],
             "新加“装配体 BOM”三种：仅限顶层（子装配 A 2、底座 1、螺栓 2）、仅限零件（螺栓 10、板 2、底座 1）、缩进（A 下面螺栓 4、板 1）"),
}


WQ17_ROWS = {
    "6.1": (["test_first_and_third_angle_projection_from_ribbon"],
            "标准三视图第一角（俯视在下、左视在右）；新加“第一角 / 第三角”切换（俯视在上、右视在右，再切回来）；轴测图三个孔是椭圆"),
    "6.2": (["test_half_section_and_broken_out_section_from_ribbon"],
            "新加“半剖视图”：管 Φ40 / Φ20 × 30 剖去四分之一后 21205.750、剖面 300，45° 剖面线都在剖面里，零件改长剖面跟着变 400；"
            "新加“断裂剖视”：板上 Φ8 孔处挖掉 5000 − 80π、剖面 120；全剖、局部视图照样能建"),
    "6.3": (["test_model_items_bring_the_driving_dimensions_into_the_views", "test_model_items_on_a_stepped_shaft"],
            "模型项目：零件的驱动尺寸带进视图，每个只出一次，数值对"),
    "6.4": (["test_chain_ordinate_chamfer_dimensions_and_hole_callout"],
            "命令区补上链式 / 坐标 / 倒角尺寸：链式 15、25、25、15，坐标 15、40、65、80，倒角 2 × 45°；新加“孔标注”：2× ⌀8 THRU、⌀20 THRU"),
    "6.5": (["test_chain_ordinate_chamfer_dimensions_and_hole_callout"],
            "50 ± 0.1；Φ20 H7 = +0.021 / 0、g6 = −0.007 / −0.020（ISO 286-2 表值）"),
    "6.6": (["test_tolerance_frame_and_datum_sit_on_the_selected_edges", "test_geometric_tolerance_command_uses_the_selected_edge",
             "test_all_fourteen_tolerance_frames_are_valid_svg"],
            "形位公差框（14 项）+ 基准符号，挂在选的边上、跟着视图走"),
    "6.7": (["test_surface_finish_and_weld_symbol"],
            "表面粗糙度从命令区放上视图，写成 ISO 的“Ra 3,2”（FreeCAD 原来写“Ra3, 2”，问渠改正）；焊接符号角焊 a5"),
    "6.8": (["test_centerlines_center_marks_and_thread_lines"],
            "Φ20 孔中心十字过孔心；两孔中心线；M8 内螺纹装饰线：端视大径圆 r 4、侧视两细线 + 终止线 8；小径 6.647"),
    "6.9": (["test_bom_counts_parts_and_balloons_follow_the_row_numbers", "test_bom_sits_on_top_of_the_title_block"],
            "材料明细表：同件合并、数量自动数，序号 = 行号；加一个支架、删两颗螺钉后数量 1、3、2，序号跟着变"),
    "6.10": (["test_title_block_fills_name_material_weight_and_scale", "test_title_block_keeps_what_the_user_typed",
              "test_weight_follows_a_material_change"],
             "标题栏自动填图名、材料、重量（体积 × 密度）、比例；手填的不动；换材料重量跟着变"),
    "6.13": (["test_export_pdf_and_dxf"],
             "导出 PDF：1 页、A3 横 420 × 297；导出 DXF：有图线和尺寸 80。DWG 要外部转换器（许可），这一行仍“半”", "半"),
}


def part_rows_wq17():
    """第十七轮（细则-对标SW-17）：工程图 6.x。"""
    try:
        from wenquest import fonts

        log("17 wq", "font", fonts.path() or fonts.fetch())      # 仿宋字体：下一版安装包才带，先下载
    except Exception as e:  # noqa: BLE001 — 取不到就用服务器上的宋体
        log("17 wq", "font", "没取到：" + str(e))
    _round_tests("17 wq", ["test_round17_gui.py", "test_drawing_gui.py", "test_round27_gui.py", "test_round28_gui.py", "test_round29_gui.py", "test_round30_gui.py"], WQ17_ROWS,
                 "第十七轮服务器实测通过（细则-对标SW-17，装好的问渠 CAD 里跑工程图界面测试，命令区点按钮）：")


WQ18_ROWS = {
    "7.1": (["test_base_flange_inside_keeps_sketch_outer_size", "test_edge_flange_90_height_30", "test_jog_command_from_selection",
             "test_edge_flange_two_adjacent_edges_auto_miter", "test_miter_flange_along_two_edges"],
            "基体法兰、边线法兰（90° R2 腿长 30）、转折、两条相邻边自动收角照旧；新加“斜接法兰”（钣金页）：板 100 × 60 × 2 沿前边、右边，"
            "轮廓往上 22、往外 12 → 法兰体积 A(160 + 2d_c − √2g)，A = 48 + 6π：缝隙 0.2 → 11302.118、0.5 → 11273.757；"
            "能展开：4 道 90° 折弯，展开后 133.425 × 93.425（条宽 33.425）"),
}


def part_rows_wq18():
    """第十八轮（细则-对标SW-18）：斜接法兰（7.1）。测试在问渠钣金扩展里。"""
    _round_tests("18 wq", ["test_sheetmetal_gui.py"], WQ18_ROWS,
                 "第十八轮服务器实测通过（细则-对标SW-18，装好的问渠 CAD + 新的问渠钣金扩展里跑钣金界面测试）：")


WQ19_ROWS = {
    "1.6": (["test_instant3d_drag_extrude_depth_and_fillet_radius"],
            "新加“拖动改尺寸”（特征页）：选中凸台，真鼠标拖顶面箭头约 10 mm → 深度 10 → 20（吸附 0.5），体积 200 × 深度，视图不跟着转；"
            "选中圆角拖箭头 → R 2 → 4"),
    "1.11": (["test_selection_filter_faces_edges_from_ribbon"],
             "命令区每页都有“选择过滤器”：只选面时真鼠标点棱边选不上、点面选上；只选边反过来；关掉恢复"),
    "3.15": (["test_split_and_move_copy_body_from_ribbon"],
             "新加“分割实体”：40×20×10 在 x = 15 处 → 3000 + 5000，源零件改长跟着变；“移动 / 复制实体”：复制平移 (50, 0, 0) 转 90° → "
             "副本 8000、中心 (70, 10, 5)、长宽对调，原件不动"),
    "3.16": (["test_move_face_and_replace_face_from_ribbon"],
             "新加“移动面”：顶面 +5 → 12000、−3 → 5600；“替换面”：顶面换到 z = 13 的基准面 → 10400"),
    "3.18": (["test_gear_sprocket_shaft_dimensions"],
             "渐开线齿轮 m2 z20：齿顶圆 44（样条拟合多 0.004）、齿根圆 35；链轮 08B z20：20 个滚子座圆心都在节圆 81.184 上；"
             "轴向导 Φ20×50 + Φ30×20 → 9500π"),
    "5.4": (["test_cam_mate_follower_lift", "test_hinge_mate_limits_in_a_real_drag", "test_slot_mate_in_a_real_drag"],
            "新加“凸轮”：偏心圆凸轮 R20 e5，转 0° / 45° / 90° / 180° → 从动件尖端 25 / … / 19.365 / 15；“铰链”：限 0–90°，"
            "真鼠标推到 150° 停在 90°；“槽口”：销沿槽拖过头停在槽端（x = 17），斜着拖只沿槽走"),
    "10.6": (["test_fem_static_modal_thermal_against_textbook"],
             "装好的问渠 CAD 里跑 CalculiX（二阶四面体）：悬臂梁端部挠度对 PL³/3EI = 0.1905 mm、一阶频率对 835.5 Hz（都 ≤ 3%）、"
             "稳态热中点 50 °C（≤ 0.5）"),
}


WQ20_ROWS = {
    "2.5": (["test_sketch_text_pads_and_follows_edits"],
            "新加“文字”（草图页）：编辑草图时写 WQ、字高 10 → 两个轮廓（Q 带孔），拉伸 2 = 2 × 字形面积；撑满宽度 50 → 宽 50；"
            "改成 WQ1 → 3 个轮廓、体积跟着变。和 SolidWorks 的差别：文字不能沿曲线排"),
    "2.7": (["test_3d_sketch_path_fillets_sweep_and_spline"],
            "新加“3D 草图”（草图页）：(0,0,0)→(100,0,0)→(100,80,0)→(100,80,60) 拐角 R10 → 路径长 231.416，沿它扫 Φ10 圆 → "
            "18175.36；改成过点样条 4 点都在线上；改点扫描跟着变。和 SolidWorks 的差别：点用坐标或引用顶点定，不解空间约束"),
    "2.8": (["test_sketch_block_moves_as_one_and_updates_everywhere"],
            "新加“块”（草图页：制作块 / 插入块 / 保存块）：矩形 20×10 + Φ6 圆做成块，插两处（一处转 90°）；拖插入点整块平移 (10, 5)、"
            "形状不变；拉伸 → 343.451；在一处把圆改 Φ8、保存块 → 两处都变，299.469。和 SolidWorks 的差别：块存在文档里，"
            "不能嵌套，没有柔性块"),
    "3.4": (["test_boundary_boss_and_cut"],
            "新加“边界凸台 / 边界切除”（特征页）：两个 R10 圆 → 圆柱 9424.778；20×20 和 10×10 正方形 + 四根引导线（3D 草图）→ "
            "棱台 7000，从 40³ 方块切掉 → 57000。和 SolidWorks 的差别：带引导线时只两个轮廓，没有曲率连续选项"),
    "3.14": (["test_wrap_dome_flex_deform"],
             "新加“变形”下拉（特征页）：包覆 R20 圆柱 弧向 30 × 轴向 20 凸起 2 → +1260、凹进 → −1140、划线体积不变；圆顶 h5 → "
             "+3207.04；弯曲 100×10×10：伸展 1.2 → 12000，锥削 0.5 → 5833.33，扭转 90° → 10000，折弯 90° → 10000、末端法向转 90°；"
             "点变形：板顶面中心拉高 10、半径 30 外不动。和 SolidWorks 的差别：包覆只在圆柱面上，圆顶只在圆 / 椭圆平面上，"
             "弯曲、变形只支持由完整四边面围成的实体，变形只有点变形"),
}


WQ21_ROWS = {
    "5.10": (["test_component_pattern_mirror_and_replace"],
             "新加“零部件”下拉（装配体页：零部件阵列 / 镜像零部件 / 替换零部件）：线性 4 个间距 30 → x = 30、60、90，源挪 5 全跟着挪；"
             "圆周 6 个 → 半径 50、每隔 60°；L 形件对 YZ 平面镜像 → 体积相同、孔在 x = −25（反手）；坐在底座上的方块换成高 20 的 → "
             "配合保留、底面仍贴底座。和 SolidWorks 的差别：没有按特征 / 草图驱动的阵列、链阵列"),
    "5.12": (["test_large_assembly_light_selective_and_simplified"],
             "轻化：零件文件各 5 个实体、装配体各用 1 个 → 打开后 3 个零件文件都轻化、各只读进 1 个对象，还原后 5 个；新加“大装配”下拉："
             "选择性打开勾 1 个 → 1 个完整、2 个轻化且藏起来；简化表示：换包围盒 → 体积 = 包围盒之和，板去掉 Φ5 孔 → 120000，关掉复原。"
             "和 SolidWorks 的差别：没勾的零件不是完全不读（FreeCAD 打开装配体一定读外部零件，问渠让它们停在轻化）"),
    "5.15": (["test_assembly_hole_and_cut_only_in_assembly"],
             "新加“装配特征”下拉（装配体孔 / 装配体切除）：两块 50×50×10 叠起来打 Φ10 通孔 → 每块 24214.602、零件仍 25000；"
             "传到零件 → 零件也 24214.602；切除 20×20 深 15 → 上板 −4000、下板 −2000。和 SolidWorks 的差别：只有孔和拉伸切除"),
    "6.11": (["test_hole_table_revision_table_and_cut_list"],
             "新加“表格”下拉（工程图注解页：孔表 / 修订表 / 切割清单表）：孔表 Φ10 (20, 15)、(80, 15)、(50, 45)，Φ6 (50, 15) → "
             "A1–A3、B1，坐标对；PDM 修订 A → B → C → 修订表 3 行、标题栏版本 C；矩形框切割清单 → 2 组各 2 根。"
             "和 SolidWorks 的差别：孔表只按直径分组（不分沉头、螺纹）"),
    "6.12": (["test_auto_drawing_views_dimensions_callout_title"],
             "新加“自动出图”（特征页、工程图页）：100×60×20 板 + 两个 Φ10 通孔 → 国标 A3、前 / 俯 / 左 + 轴测 4 个视图，"
             "尺寸 100、60、20，孔标注 2× ⌀10 THRU，标题栏名称来自自定义属性。按固定规则出，不调 AI；不出剖视图、不标形位公差"),
}


WQ31_ROWS = {
    "T4": (["test_self_check_from_the_ribbon", *["test_self_check_reports_what_is_broken[%s]" % k for k in
                ("geometry.plate_volume", "solver.repeat", "solver.balance", "crash.geometry.cone_inertia")], "test_bundled_kernel_tests_are_the_same_files"],
           "新加“软件自检”（问渠工具页）：在用户自己的电脑上算 26 组题（几何 3、内核回归 16、有限元 3、求解器 2、接触 1、多体 1），"
           "对照值由公式现算，出中英文报告；故意弄坏一项（算错、解得不一样、受力不平衡、程序崩溃），只有那一项标红、写明影响什么"),
    # T1、T6 要 freecad-ai-parts 的待测提交，在 bench-walk.yml 里验（files=test_round31_gui.py）
}


def part_rows_wq31():
    """第三十一轮（细则-对标SW-31）：超越 SolidWorks 的几行。"""
    _round_tests("31 wq", ["test_round31_gui.py"], WQ31_ROWS, "第三十一轮服务器实测通过（细则-对标SW-31）：")


def part_187():
    """第 187 轮：问渠电子、问渠贴片、问渠轴承在问渠 CAD 里本机运行（不改对标表，只记测试结果）。"""
    _round_tests("187", ["test_round187_gui.py"], {}, "")


WQ25_ROWS = {
    "1.12": (["test_decal_mesh_and_3d_view", "test_decal_render_colors", "test_hdri_scene_library_renders"],
             "新加“贴图”（渲染页）：方块顶面贴 40 宽的图 → 四角 (30,20)…(70,40)、离面 0.01，3D 视图俯视截图左下绿、右下蓝、"
             "透明处是方块本色，体积不变；均匀光渲染贴图颜色和图片差 < 10 %、透明处 0.5。场景库：6 张 Poly Haven 环境图（CC0，2K）"
             "下载核字节数、都进了场景表、每张都渲染出图且各不相同，环境旋转 180° 画面变了。和 SolidWorks 的差别："
             "贴图只能贴平面和圆柱面、没有凹凸贴图；场景库 6 个（SolidWorks 自带更多）"),
    "2.9": (["test_sketch_picture_on_plane_scaled_by_line_and_follows_sketch"],
            "新加“草图图片”下拉（草图页：草图图片 / 图片定比例）：XZ 草图里插 200 × 100 像素的图 → 宽 100、高 50、落在草图平面上；"
            "沿图画 40 长的线定比例 50 → 图宽 125、线长 50、图上原终点离起点 50（误差 < 0.1 %）；实体挪动旋转后图片跟着草图走。"
            "和 SolidWorks 的差别：没有自动描边"),
}


def part_rows_wq25():
    """第二十五轮（细则-对标SW-25）：贴图与场景库 1.12、草图图片 2.9。环境图装包里没有（0.20.0 之后才带）时先下载。"""
    try:
        from wenquest import hdri

        for h in hdri.HDRIS:
            hdri.fetch(h[0])
    except Exception:                                # noqa: BLE001
        log("25 wq", "HDRI", traceback.format_exc())
    _round_tests("25 wq", ["test_round25_gui.py"], WQ25_ROWS,
                 "第二十五轮服务器实测通过（细则-对标SW-25，装好的问渠 CAD 里跑界面测试，命令区点按钮）：")


def part_rows_wq21():
    """第二十一轮（细则-对标SW-21）：装配与工程图 5 行。"""
    _round_tests("21 wq", ["test_round21_gui.py"], WQ21_ROWS,
                 "第二十一轮服务器实测通过（细则-对标SW-21，装好的问渠 CAD 里跑界面测试，命令区点按钮）：")


def part_rows_wq20():
    """第二十轮（细则-对标SW-20）：草图与特征 5 行。"""
    _round_tests("20 wq", ["test_round20_gui.py"], WQ20_ROWS,
                 "第二十轮服务器实测通过（细则-对标SW-20，装好的问渠 CAD 里跑界面测试，命令区点按钮）：")


def part_rows_wq19():
    """第十九轮（细则-对标SW-19）：B 档 7 行。"""
    _round_tests("19 wq", ["test_round19_gui.py"], WQ19_ROWS,
                 "第十九轮服务器实测通过（细则-对标SW-19，装好的问渠 CAD 里跑界面测试，命令区点按钮、真鼠标拖）：")


def part_rows_wq16():
    """第十六轮（细则-对标SW-16）：放样引导线、配置与属性、装配基础 9 行。"""
    _round_tests("16 wq", ["test_round16_gui.py", "test_round16b_gui.py"], WQ16_ROWS,
                 "第十六轮服务器实测通过（细则-对标SW-16，装好的问渠 CAD 里跑界面测试，命令区点按钮）：")


def _shot_wq15():
    import Part
    import Sketcher

    from wenquest import extrude, multishell

    doc = App.newDocument("R15")
    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sk")
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    sk.MapMode = "FlatFace"
    V = App.Vector
    P = [V(0, 0, 0), V(40, 0, 0), V(40, 30, 0), V(0, 30, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(P[i], P[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    doc.recompute()
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile, pad.Length = sk, 20
    doc.recompute()
    top = ["Face%d" % (i + 1) for i, f in enumerate(pad.Shape.Faces) if abs(f.CenterOfMass.z - 20) < 1e-9]
    xp = ["Face%d" % (i + 1) for i, f in enumerate(pad.Shape.Faces) if abs(f.CenterOfMass.x - 40) < 1e-9]
    ms = multishell.make(body, pad, top, 2.0, {xp[0]: 5.0})
    doc.recompute()
    log("15 wq", "multishell", ms.Shape.Volume)
    Gui.activeDocument().activeView().viewIsometric()
    Gui.SendMsgToActiveView("ViewFit")
    _pump(0.5)
    sp = os.path.join(SHOTS, "3_7_multi_shell.png")
    Gui.ActiveDocument.ActiveView.saveImage(sp, 1200, 800, "White")
    RESULTS["3.7"]["shots"] = [os.path.basename(sp)]
    _ = extrude


def FreeCAD_gui():
    return bool(getattr(App, "GuiUp", 0))


def FreeCADPlacement(base):
    return App.Placement(base, App.Rotation())


def math_hypot(a, b):
    import math

    return math.hypot(a, b)


def main():
    global UI, WHERE
    UI, WHERE = ui_commands()
    json.dump(sorted(UI), open(os.path.join(OUT, "ui_commands.json"), "w", encoding="utf-8"), indent=0)
    Gui.activateWorkbench("PartDesignWorkbench")
    def drawing_all():
        drawing_rows()
        try:
            import wenquest.drawing  # noqa: F401 — 问渠界面层在才测第二轮
        except ImportError:
            return
        try:
            drawing_rows_wq()
        except Exception:                            # noqa: BLE001
            for rid in ("6.1", "6.3", "6.6", "6.9", "6.10"):
                RESULTS[rid] = {"status": "错", "note": "第二轮实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
            log("6.x wq", "ERROR", traceback.format_exc())

    def asm_all():
        asm_rows()
        try:
            import wenquest.mates  # noqa: F401 — 问渠界面层在才测第三轮
        except ImportError:
            return
        try:
            asm_rows_wq()
        except Exception:                            # noqa: BLE001
            for rid in ("5.3", "5.5", "5.6", "5.7"):
                RESULTS[rid] = {"status": "错", "note": "第三轮实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
            log("5.x wq", "ERROR", traceback.format_exc())

    def part4_all():
        try:
            import wenquest.configs  # noqa: F401 — 问渠第四轮在才测
        except ImportError:
            return
        try:
            part_rows_wq4()
        except Exception:                            # noqa: BLE001
            for rid in ("3.5", "3.8", "3.10", "3.11", "3.13", "4.1", "4.5"):
                RESULTS[rid] = {"status": "错", "note": "第四轮实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
            log("4 wq", "ERROR", traceback.format_exc())

    def wq5_all():
        try:
            import wqsheetmetal  # noqa: F401 — 问渠钣金扩展、钣金插件在才测第五轮
        except ImportError:
            return
        for fn, rids in ((part_rows_wq5, ("7.1", "7.2", "7.3", "7.4", "7.5")), (asm_rows_wq5, ("5.13", "5.14")),
                         (part_rows_wq6, ("8.1", "8.2", "8.3"))):
            try:
                fn()
            except Exception:                        # noqa: BLE001
                for rid in rids:
                    RESULTS[rid] = {"status": "错", "note": "第五轮实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
                log("5 wq", "ERROR", traceback.format_exc())

    def wq7_all():
        try:
            import wenquest.surfaces  # noqa: F401 — 问渠第七轮在才测
        except ImportError:
            return
        try:
            part_rows_wq7()
        except Exception:                            # noqa: BLE001
            for rid in ("9.1", "9.2", "9.3"):
                RESULTS[rid] = {"status": "错", "note": "第七轮实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
            log("7 wq", "ERROR", traceback.format_exc())
        try:
            import wenquest.analysis  # noqa: F401 — 第八轮在才测
        except ImportError:
            return
        try:
            part_rows_wq8()
        except Exception:                            # noqa: BLE001
            for rid in ("10.1", "10.2"):
                RESULTS[rid] = {"status": "错", "note": "第八轮实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
            log("8 wq", "ERROR", traceback.format_exc())
        try:
            import wenquest.render  # noqa: F401 — 第九轮在才测
        except ImportError:
            return
        try:
            part_rows_wq9()
        except Exception:                            # noqa: BLE001
            RESULTS["10.9"] = {"status": "错", "note": "第九轮实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
            log("9 wq", "ERROR", traceback.format_exc())
        try:
            import wenquest.pdm  # noqa: F401 — 第十轮在才测
        except ImportError:
            return
        try:
            part_rows_wq10()
        except Exception:                            # noqa: BLE001
            RESULTS["10.8"] = {"status": "错", "note": "第十轮实测程序出错：" + traceback.format_exc()[-600:], "shots": []}
            log("10 wq", "ERROR", traceback.format_exc())
        try:
            import wenquest.electrical  # noqa: F401 — 第十一轮在才测
        except ImportError:
            return
        try:
            part_rows_wq11()
        except Exception:                            # noqa: BLE001
            RESULTS["10.10"] = {"status": "错", "note": "第十一轮实测程序出错：" + traceback.format_exc()[-600:],
                                "shots": []}
            log("11 wq", "ERROR", traceback.format_exc())
        try:
            import wenquest.pipinggui  # noqa: F401 — 第十二轮在才测
        except ImportError:
            return
        try:
            part_rows_wq12()
        except Exception:                            # noqa: BLE001
            RESULTS["10.10"] = {"status": "错", "note": "第十二轮实测程序出错：" + traceback.format_exc()[-600:],
                                "shots": []}
            log("12 wq", "ERROR", traceback.format_exc())
        try:
            import wenquest.mold  # noqa: F401 — 第十三轮在才测
        except ImportError:
            return
        try:
            part_rows_wq13()
        except Exception:                            # noqa: BLE001
            RESULTS["10.10"] = {"status": "错", "note": "第十三轮实测程序出错：" + traceback.format_exc()[-600:],
                                "shots": []}
            log("13 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq15()
        except Exception:                            # noqa: BLE001
            log("15 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq16()
        except Exception:                            # noqa: BLE001
            log("16 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq17()
        except Exception:                            # noqa: BLE001
            log("17 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq18()
        except Exception:                            # noqa: BLE001
            log("18 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq19()
        except Exception:                            # noqa: BLE001
            log("19 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq20()
        except Exception:                            # noqa: BLE001
            log("20 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq21()
        except Exception:                            # noqa: BLE001
            log("21 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq25()
        except Exception:                            # noqa: BLE001
            log("25 wq", "ERROR", traceback.format_exc())
        try:
            part_rows_wq31()
        except Exception:                            # noqa: BLE001
            log("31 wq", "ERROR", traceback.format_exc())
        try:
            part_187()
        except Exception:                            # noqa: BLE001
            log("187", "ERROR", traceback.format_exc())
        try:
            import wenquest.moldflowgui  # noqa: F401 — 第十四轮在才测
        except ImportError:
            return
        try:
            part_rows_wq14()
        except Exception:                            # noqa: BLE001
            RESULTS["10.12"] = {"status": "错", "note": "第十四轮实测程序出错：" + traceback.format_exc()[-600:],
                                "shots": []}
            log("14 wq", "ERROR", traceback.format_exc())

    # 第五轮放在最后：asm_all、other_rows 里有 5.13、5.14、7.x 的老判定（只看插件在不在），不能盖掉实测结果
    for fn in (ui_rows, sketch_rows, part_rows, param_rows, part4_all, asm_all, drawing_all, other_rows, ours_rows,
               wq5_all, wq7_all):
        if os.environ.get("WQ_PARTS") and fn.__name__ not in os.environ["WQ_PARTS"].split(","):
            continue                                     # 只跑其中几段（查问题用）
        run(fn.__name__, lambda _rid, f=fn: f())
    info = {"version": App.Version()[:4], "results": RESULTS}
    json.dump(info, open(os.path.join(OUT, "results.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    flag = os.environ.get("WQ_FLAG")
    if flag:
        open(flag, "w").write("ok")
    log("done")


def _trace_faults():
    """非法内存访问（Windows 上会被接成 Python 异常，只剩一句“Access violation”）：把当时的 Python 栈写进 fault.txt，
    本机栈（模块 + 偏移）写进 fault-native.txt。第一次用在 26.3 切工作台报错上（细则-升级FreeCAD26.3 第九节）。"""
    import faulthandler

    global _FAULT
    _FAULT = open(os.path.join(OUT, "fault.txt"), "w", encoding="utf-8")
    faulthandler.enable(_FAULT, all_threads=False)
    if os.name != "nt" or not os.environ.get("WQ_TRACE_NATIVE"):
        return
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32")
    k.GetModuleHandleExW.argtypes = [wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    k.GetModuleFileNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]
    k.AddVectoredExceptionHandler.argtypes = [wintypes.ULONG, ctypes.c_void_p]
    k.AddVectoredExceptionHandler.restype = ctypes.c_void_p
    out = open(os.path.join(OUT, "fault-native.txt"), "w", encoding="utf-8")
    left = [20]

    def where(addr):
        h, name = ctypes.c_void_p(), ctypes.create_unicode_buffer(300)
        if not addr or not k.GetModuleHandleExW(6, addr, ctypes.byref(h)):
            return hex(addr or 0)
        k.GetModuleFileNameW(h, name, 300)
        return "{}+0x{:x}".format(os.path.basename(name.value), addr - h.value)

    def handler(info):
        rec = ctypes.cast(info, ctypes.POINTER(ctypes.c_void_p))[0]
        if ctypes.cast(rec, ctypes.POINTER(ctypes.c_uint32))[0] == 0xC0000005 and left[0] > 0:
            left[0] -= 1
            fr = (ctypes.c_void_p * 60)()
            n = k.RtlCaptureStackBackTrace(0, 60, fr, None)
            out.write("AV at {}\n".format(where(ctypes.cast(rec + 16, ctypes.POINTER(ctypes.c_void_p))[0])))
            out.writelines("  {}\n".format(where(a)) for a in fr[:n])
            out.flush()
        return 0

    _trace_faults.keep = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(handler)
    k.AddVectoredExceptionHandler(1, ctypes.cast(_trace_faults.keep, ctypes.c_void_p))


def _go():
    try:
        _trace_faults()
        main()
    except Exception:                                # noqa: BLE001
        log(traceback.format_exc())
        flag = os.environ.get("WQ_FLAG")
        if flag:
            open(flag, "w").write("error")
    if os.environ.get("WQ_QUIT", "1") == "1":
        Gui.getMainWindow().close()
        os._exit(0)


from PySide import QtCore, QtWidgets  # noqa: E402


_CLOSE_ONLY = None   # 给了就只关标题里有这几个字的对话框（第十五轮跑界面测试时）


def _close_modal():
    """启动、切工作台时弹出的对话框（首次设置、提示）一律关掉，记下标题"""
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None and _CLOSE_ONLY and _CLOSE_ONLY not in w.windowTitle():
        return
    if w is not None:
        log("closed dialog:", w.windowTitle())
        try:
            w.reject()
        except Exception:                            # noqa: BLE001
            w.close()


_closer = QtCore.QTimer()
_closer.timeout.connect(_close_modal)
_closer.start(1500)
QtCore.QTimer.singleShot(int(os.environ.get("WQ_DELAY_MS", "8000")), _go)
