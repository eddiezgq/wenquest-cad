# -*- coding: utf-8 -*-
"""问渠多体动力学服务器实测（wenquest-cad docs/细则-0.7.6.md 第七节；12-08 Eddie：“能在服务器验证的就不要本机验证”）。

在装好的问渠 CAD 里跑（FreeCAD.exe <本文件>），只用界面层（多体动力学装配面板、加运动副对话框）：
方向一致（Orientation，对标 Adams 1.5）的四条验收——自由度、偏心力、方向一致 + 点在线上 = 移动副、对话框不要轴；
恒速副（对标 Adams 1.4，第八节）：等速、力矩、与万向副对比，
每条对手算，截图。写 results.json、log.txt、shots/*.png，然后退出。WQ_BENCH_OUT 指定输出目录，WQ_FLAG 跑完时写入。
"""

import json
import math
import os
import sys
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui

OUT = os.environ.get("WQ_BENCH_OUT") or os.path.join(os.path.expanduser("~"), "wq_bench_mbd")
SHOTS = os.path.join(OUT, "shots")
os.makedirs(SHOTS, exist_ok=True)
LOG = open(os.path.join(OUT, "log.txt"), "w", encoding="utf-8")
RESULTS = {}
_lib = os.path.join(App.getHomePath(), "Mod", "FreeCADAIParts", "lib")   # 安装包里的 AI 工作台代码（服务器上换成了待测提交）
if os.path.isdir(_lib) and _lib not in sys.path:
    sys.path.insert(0, _lib)
STEEL = "06ae5c92-de7b-46c9-984d-4dd87964bc5c"          # FreeCAD 材料库 Steel-Generic
G = 9.80665


def log(*a):
    LOG.write(" ".join(str(x) for x in a) + "\n")
    LOG.flush()


def record(key, ok, basis, shots=()):
    RESULTS[key] = {"pass": bool(ok), "basis": basis, "shots": list(shots)}
    log("==", key, "PASS" if ok else "FAIL", basis)


def pump(cond, timeout=600):
    from PySide import QtWidgets

    app = QtWidgets.QApplication.instance()
    t = time.time()
    while not cond() and time.time() - t < timeout:
        app.processEvents()
        time.sleep(0.02)


def grab(name, widget=None):
    from PySide import QtWidgets

    QtWidgets.QApplication.instance().processEvents()
    try:
        Gui.SendMsgToActiveView("ViewFit")
        Gui.activeDocument().activeView().viewIsometric()
    except Exception:                                   # noqa: BLE001
        pass
    QtWidgets.QApplication.instance().processEvents()
    path = os.path.join(SHOTS, name + ".png")
    (widget or Gui.getMainWindow()).grab().save(path)
    return os.path.basename(path)


def frame_and_block(name):
    """机架（不动）+ 钢块 20×20×20 mm，质心在原点；块和机架之间不加 FreeCAD 配合，运动副全由面板加"""
    import Materials
    import Part

    from freecad_addon.fc import mbd_mates as MMt

    doc = App.newDocument(name)
    fr = doc.addObject("Part::Feature", "Frame")
    fr.Shape = Part.makeBox(40, 40, 10, App.Vector(-20, -20, -60))
    bl = doc.addObject("Part::Feature", "Block")
    bl.Shape = Part.makeBox(20, 20, 20, App.Vector(-10, -10, -10))
    mat = Materials.MaterialManager().getMaterial(STEEL)
    for o in (fr, bl):
        o.ShapeMaterial = mat
    doc.recompute()
    MMt.build_assembly(doc, [fr, bl], "Frame", [])
    return doc


def open_panel():
    """同“多体动力学装配”命令：面板停靠在主窗口右侧"""
    from PySide import QtCore

    from freecad_addon.gui.mbd_assembly_panel import MbdAssemblyPanel

    mw = Gui.getMainWindow()
    p = MbdAssemblyPanel(parent=mw)
    mw.addDockWidget(QtCore.Qt.RightDockWidgetArea, p)
    p.show()
    p.raise_()
    return p


def run(panel, end, steps):
    panel.kind.setCurrentIndex(panel.kind.findData("dynamic"))
    panel.end.setText(str(end))
    panel.steps.setText(str(steps))
    assert panel.compute() is True, panel.status.text()
    pump(lambda: not panel.busy)
    assert panel.data is not None, panel.status.text()
    return panel.data


def dof(data):
    return next(v for v in data.get("verification", []) if v.get("key") == "dof")


def joint_out(data, jid):
    js = data["joints"]
    k = jid if jid in js else next(k for k in js if k.endswith(jid) or jid in k)
    return js[k]


def check_dialog():
    """验收 4 的界面部分：加运动副对话框选“方向一致”，两个轴输入框灰掉，结果里没有轴"""
    from freecad_addon.gui import mbd_elements as ME

    jd = ME.JointDialog(None, "O1", [("Frame", "Frame"), ("Block", "Block")],
                        {"joint_type": "orientation", "part_i": "Frame", "part_j": "Block", "point_mm": [0, 0, 0]})
    try:
        jd.show()
        s = grab("ori_dialog", jd)
        e = jd.build()
        ok = (jd.kind.currentData() == "orientation" and not jd.axis_i.isEnabled() and not jd.axis_j.isEnabled()
              and "axis" not in e and "axis_i" not in e and e["joint_type"] == "orientation")
        record("ori_dialog", ok, f"类型 {jd.kind.currentText()}；轴输入框可用：{jd.axis_i.isEnabled()}、{jd.axis_j.isEnabled()}；"
               f"结果 {e}", [s])
    finally:
        jd.close()


def check_force():
    """验收 1、2：方向一致挂在机架上，自由度 3；质心外 r = (0, 50, 0) mm 加地面系恒力 F，零件不转，
    质心位移 = ½(F/m + g)t²，副的反力 = 0、反力矩 = r × F"""
    import numpy as np

    doc = frame_and_block("ori_force")
    p = open_panel()
    try:
        assert p.load_document(doc) is True, p.status.text()
        bid = p.model["bodies"][0]["id"]
        m = p.model["bodies"][0]["mass_kg"]
        ok = p.add_element({"id": "O1", "type": "joint", "joint_type": "orientation", "part_i": "Frame",
                            "part_j": "Block", "point_mm": [0, 0, 0]})
        assert ok, p.status.text()
        F = np.array([0.1, 0.0, 0.04])
        r = np.array([0.0, 0.05, 0.0])
        assert p.add_element({"id": "F1", "type": "force", "body": bid, "point_mm": (r * 1000).tolist(),
                              "frame": "ground", "fx_n": F[0], "fy_n": F[1], "fz_n": F[2]}), p.status.text()
        p._sync_elements()
        t = 0.2
        d = run(p, t, 20)
        p.show_frame(10 ** 6)            # 停在最后一帧
        s = grab("ori_force")
        v = dof(d)
        record("ori_dof", v.get("value") == 3 and v.get("redundant", 0) == 0,
               f"结构自由度 {v.get('value')}（手算 6 − 3 = 3），冗余 {v.get('redundant')}；面板：{p.status.text()[:120]}", [s])
        g = np.array(p.model["gravity_mm_s2"]) / 1000.0
        cm = np.array(d["bodies"][bid]["cm_mm"])
        disp = (cm[-1] - cm[0]) / 1000.0
        hand = 0.5 * (F / m + g) * t * t
        err = float(np.max(np.abs(disp - hand)))
        rot = d["bodies"][bid].get("euler_parameters")
        jo = joint_out(d, "O1")
        T = np.array(jo["torque_n_m"][-1])
        Fo = np.array(jo["force_n"][-1])
        rxf = np.cross(r, F)
        terr = float(np.max(np.abs(np.abs(T) - np.abs(rxf))))
        turned = None
        if rot is not None:
            a0, a1 = np.array(rot[0], float), np.array(rot[-1], float)
            turned = float(np.max(np.abs(a1 - a0)))
        ok = err < 1e-7 * max(1.0, float(np.max(np.abs(hand)))) and float(np.linalg.norm(Fo)) < 1e-9 and terr < 1e-9 \
            and turned is not None and turned < 1e-9
        record("ori_force", ok,
               f"m = {m:.6f} kg，t = {t} s：质心位移 {np.round(disp * 1000, 6).tolist()} mm，手算 ½(F/m+g)t² = "
               f"{np.round(hand * 1000, 6).tolist()} mm，差 {err:.2e} m；欧拉参数变化 {turned:.2e}；副反力 {np.round(Fo, 12).tolist()} N；"
               f"反力矩 {np.round(T, 9).tolist()} N·m，手算 r × F = {np.round(rxf, 9).tolist()}，差 {terr:.2e}", [s])
        check_torque_arrow(p, T, -rxf)
    finally:
        p.close()
        App.closeDocument(doc.Name)


def check_torque_arrow(p, T, hand):
    """反力矩箭头（对标 Adams 3.3，细则-0.7.6 第九节第 2 项）：接着偏心力那道题，打开“反力箭头”，方向一致副的反力矩
    画成紫色双头箭头：方向 = 手算 −(r × F)，长度 = 机构尺度的 40 %（力矩全程不变，就是最大值）"""
    import numpy as np

    from freecad_addon.gui import mbd_viz

    if not hasattr(mbd_viz, "moment_arrow"):
        return
    p.arrows.setChecked(True)
    fs = p.force_show
    assert fs is not None, "反力箭头没打开"
    fs.apply(p.slider.value())
    key = next(k for k in fs.last_moments if str(k).endswith("O1") or "O1" in str(k))
    a, b = fs.last_moments[key]
    v = np.array([b.x - a.x, b.y - a.y, b.z - a.z])
    L, want = float(np.linalg.norm(v)), 0.4 * mbd_viz.model_size_mm(p.model)
    cosang = float(v @ hand / (L * np.linalg.norm(hand)))
    s = grab("torque_arrow")
    record("torque_arrow", abs(cosang - 1) < 1e-9 and abs(L - want) < 1e-6 * want,
           f"反力矩 {np.round(T, 9).tolist()} N·m（手算 −(r × F) = {np.round(hand, 9).tolist()}）："
           f"紫色双头箭头方向夹角余弦 {cosang:.12f}，长 {L:.3f} mm（机构尺度 40 % = {want:.3f}）", [s])
    p.arrows.setChecked(False)


def check_incline():
    """验收 3：方向一致 + 点在线上（线沿 25° 斜面向下）= 移动副，自由度 1；重力下滑 s = ½ g sinθ t²"""
    import numpy as np

    doc = frame_and_block("ori_incline")
    p = open_panel()
    try:
        assert p.load_document(doc) is True, p.status.text()
        bid = p.model["bodies"][0]["id"]
        th = math.radians(25)
        ax = [math.cos(th), 0.0, -math.sin(th)]
        assert p.add_element({"id": "O1", "type": "joint", "joint_type": "orientation", "part_i": "Frame",
                              "part_j": "Block", "point_mm": [0, 0, 0]}), p.status.text()
        assert p.add_element({"id": "L1", "type": "joint", "joint_type": "point_on_line", "part_i": "Frame",
                              "part_j": "Block", "point_mm": [0, 0, 0], "axis": ax}), p.status.text()
        p._sync_elements()
        t = 0.5
        d = run(p, t, 50)
        p.show_frame(10 ** 6)            # 停在最后一帧
        s = grab("ori_incline")
        v = dof(d)
        g = float(np.linalg.norm(p.model["gravity_mm_s2"])) / 1000.0
        cm = np.array(d["bodies"][bid]["cm_mm"]) / 1000.0
        disp = cm[-1] - cm[0]
        hand = 0.5 * g * math.sin(th) * t * t
        along = float(np.dot(disp, ax))
        off = float(np.linalg.norm(disp - along * np.array(ax)))
        ok = v.get("value") == 1 and abs(along - hand) < 1e-9 + 1e-7 * hand and off < 1e-9
        record("ori_incline", ok,
               f"自由度 {v.get('value')}（手算 6 − 3 − 2 = 1）；沿斜面 {along * 1000:.6f} mm，手算 ½g·sin25°·t² = "
               f"{hand * 1000:.6f} mm，差 {abs(along - hand):.2e} m；离开直线 {off:.2e} m", [s])
    finally:
        p.close()
        App.closeDocument(doc.Name)


def cardan_doc(name, beta_deg):
    """两根钢轴 Ø20×90 mm 各用转动副（FreeCAD 关节）装在机架上，夹角 beta，轴线交在原点（同万向副那道题）"""
    import Materials
    import Part

    from freecad_addon.fc import mbd_mates as MMt

    b = math.radians(beta_deg)
    ax2 = App.Vector(math.cos(b), math.sin(b), 0)
    doc = App.newDocument(name)
    frame = doc.addObject("Part::Feature", "Frame")
    frame.Shape = Part.makeBox(40, 40, 10, App.Vector(-20, -20, -80))
    s1 = doc.addObject("Part::Feature", "ShaftIn")
    s1.Shape = Part.makeCylinder(10, 90, App.Vector(-100, 0, 0), App.Vector(1, 0, 0))
    s2 = doc.addObject("Part::Feature", "ShaftOut")
    s2.Shape = Part.makeCylinder(10, 90, ax2 * 10, ax2)
    mat = Materials.MaterialManager().getMaterial(STEEL)
    for o in (frame, s1, s2):
        o.ShapeMaterial = mat
    doc.recompute()
    MMt.build_assembly(doc, [frame, s1, s2], "Frame", [
        {"part1": "Frame", "part2": "ShaftIn", "type": "revolute", "name": "BearingIn", "axis": [1, 0, 0], "point_mm": [-55, 0, 0]},
        {"part1": "Frame", "part2": "ShaftOut", "type": "revolute", "name": "BearingOut", "axis": list(ax2),
         "point_mm": list(ax2 * 55)}])
    return doc, [ax2.x, ax2.y, ax2.z]


def check_cv():
    """恒速副（对标 Adams 1.4，细则-0.7.6 第八节验收 2、3）：两轴夹角 30°，输入 60 rpm，输出转速每步 = 360 °/s；
    输出端 0.5 N·m 负载，输入驱动力矩整圈 = 0.5 N·m。同一模型换成万向副，速比在 cos30° 与 1/cos30° 之间"""
    import numpy as np

    out_ratio = {}
    for jt, axes in (("constant_velocity", None), ("universal", ([0, 1, 0], [0, 0, 1]))):
        doc, a2 = cardan_doc("cv_" + jt, 30.0)
        p = open_panel()
        try:
            assert p.load_document(doc) is True, p.status.text()
            ai, aj = axes or ([1, 0, 0], a2)
            assert p.add_element({"id": "C1", "type": "joint", "joint_type": jt, "part_i": "ShaftIn", "part_j": "ShaftOut",
                                  "point_mm": [0, 0, 0], "axis_i": ai, "axis_j": aj}), p.status.text()
            bodies = {b["id"]: b.get("source", "") for b in p.model["bodies"]}
            out = next(b for b, s in bodies.items() if "ShaftOut" in s)
            assert p.add_element({"id": "load", "type": "torque", "body": out, "point_mm": [0, 0, 0], "frame": "ground",
                                  "tx_n_m": -0.5 * a2[0], "ty_n_m": -0.5 * a2[1], "tz_n_m": 0.0}), p.status.text()
            drive = next(j["id"] for j in p.model["joints"]
                         if j["type"] == "revolute" and "ShaftIn" in bodies.get(j["body_j"], ""))
            assert p.set_drive(drive, "speed", 60), p.status.text()
            p.kind.setCurrentIndex(p.kind.findData("kinematic"))
            p.end.setText("1")
            p.steps.setText("120")
            assert p.compute() is True, p.status.text()
            pump(lambda: not p.busy)
            assert p.data is not None, p.status.text()
            p.show_frame(40)
            s = grab("cv_" + jt)
            w2 = np.abs(np.array(p.data["bodies"][out]["w_deg_s"]) @ np.array(a2)) / 360.0
            eff = np.abs(np.array(next(iter(p.data["motions"].values()))["effort"]))
            out_ratio[jt] = (w2, eff, s)
        finally:
            p.close()
            App.closeDocument(doc.Name)
    w, eff, s = out_ratio["constant_velocity"]
    werr, terr = float(np.max(np.abs(w - 1))), float(np.max(np.abs(eff - 0.5)))
    record("cv_speed", werr < 1e-6, f"夹角 30°、输入 360 °/s：输出/输入转速 {w.min():.9f} ~ {w.max():.9f}，与 1 最大差 {werr:.2e}", [s])
    record("cv_torque", terr < 1e-6, f"输出负载 0.5 N·m：输入驱动力矩 {eff.min():.9f} ~ {eff.max():.9f} N·m，与 0.5 最大差 {terr:.2e}"
           "（功率守恒、速比 1）", [s])
    wu, _effu, su = out_ratio["universal"]
    c = math.cos(math.radians(30))
    ok = abs(wu.min() - c) < 1e-4 * c and abs(wu.max() - 1 / c) < 1e-4 / c
    record("cv_vs_universal", ok, f"同一模型换成万向副：速比 {wu.min():.6f} ~ {wu.max():.6f}，解析 cos30° = {c:.6f}、1/cos30° = {1 / c:.6f}"
           "（说明恒速副确实不同）", [su])


def check_verify():
    """检查模型（对标 Adams 1.18，细则-0.7.6 第九节第 1 项）：两根钢轴各用转动副装在机架上、夹角 30°——
    手算自由度 2、冗余 0；再用恒速副连起来、加一个驱动：Grübler 12 − 5 − 5 − 4 = −2，实际自由度 1 → 冗余 3、剩 0。
    对话框列出结果（截图），点冗余那条在模型树里选中涉及的对象；英文界面对话框里没有中文"""
    import re

    from PySide import QtWidgets

    doc, a2 = cardan_doc("verify", 30.0)
    p = open_panel()
    if not hasattr(p, "check_model"):
        App.closeDocument(doc.Name)
        p.close()
        return
    try:
        assert p.load_document(doc) is True, p.status.text()
        r0 = p.check_model(show=False)
        assert p.add_element({"id": "CV1", "type": "joint", "joint_type": "constant_velocity", "part_i": "ShaftIn",
                              "part_j": "ShaftOut", "point_mm": [0, 0, 0], "axis_i": [1, 0, 0], "axis_j": a2}), p.status.text()
        bodies = {b["id"]: b.get("source", "") for b in p.model["bodies"]}
        drive = next(j["id"] for j in p.model["joints"]
                     if j["type"] == "revolute" and "ShaftIn" in bodies.get(j["body_j"], ""))
        assert p.set_drive(drive, "speed", 60), p.status.text()
        p.kind.setCurrentIndex(p.kind.findData("kinematic"))
        r = p.check_model()
        dlg = p.check_dialog
        lst = dlg.findChild(QtWidgets.QListWidget)
        texts = [lst.item(k).text() for k in range(lst.count())]
        s = grab("verify_dialog", dlg)
        warn = next(i for i in r["items"] if i["level"] == "warning")
        objs = p.select_refs(p._current_model()[0], warn)
        sel = {o.Name for o in Gui.Selection.getSelection()}
        cjk = [t for t in texts + [dlg.windowTitle(), p.status.text()] if re.search(r"[\u4e00-\u9fff]", t)]
        lang_ok = not cjk if not re.search(r"[\u4e00-\u9fff]", p.check_btn.text()) else True
        dlg.close()
        record("verify_dof", (r0["dof"], r0["drives"], r0["redundant"]) == (2, 0, 0)
               and r["ok"] and (r["dof"], r["grubler"], r["redundant"], r["free_dof"]) == (1, -2, 3, 0),
               f"两轴各装转动副：自由度 {r0['dof']}、冗余 {r0['redundant']}（手算 2、0）；加恒速副和驱动：自由度 {r['dof']}、"
               f"Grübler {r['grubler']}、冗余 {r['redundant']}、剩 {r['free_dof']}（手算 1、−2、3、0）", [s])
        record("verify_dialog", len(texts) == len(r["items"]) >= 2 and objs and sel == {o.Name for o in objs} and lang_ok,
               f"对话框 {len(texts)} 条；点冗余那条选中 {sorted(sel)}；界面按钮“{p.check_btn.text()}”，对话框里的中文 {cjk[:2]}", [s])
    finally:
        p.close()
        App.closeDocument(doc.Name)


def turntable_doc(name):
    """转盘（钢 Ø200×10，绕 z 转动副装在机架上）+ 盘上滑块（钢 10×10×10，质心离轴 50 mm，沿盘的 x 方向移动副）"""
    import Materials
    import Part

    from freecad_addon.fc import mbd_mates as MMt

    doc = App.newDocument(name)
    fr = doc.addObject("Part::Feature", "Frame")
    fr.Shape = Part.makeBox(40, 40, 10, App.Vector(-20, -20, -40))
    disk = doc.addObject("Part::Feature", "Disk")
    disk.Shape = Part.makeCylinder(100, 10, App.Vector(0, 0, -10))
    sl = doc.addObject("Part::Feature", "Slider")
    sl.Shape = Part.makeBox(10, 10, 10, App.Vector(45, -5, 0))
    mat = Materials.MaterialManager().getMaterial(STEEL)
    for o in (fr, disk, sl):
        o.ShapeMaterial = mat
    doc.recompute()
    MMt.build_assembly(doc, [fr, disk, sl], "Frame", [
        {"part1": "Frame", "part2": "Disk", "type": "revolute", "name": "Spin", "axis": [0, 0, 1], "point_mm": [0, 0, 0]},
        {"part1": "Disk", "part2": "Slider", "type": "translational", "name": "Rail", "axis": [1, 0, 0], "point_mm": [50, 0, 5]}])
    return doc


def check_ref_body():
    """力的参考零件（ADR-0204，细则-0.7.6 第九节第 5 项，对标 Adams 1.10）：转盘 60 rpm，盘上滑块受沿盘径向的恒力 F，
    方向跟着转盘转（加力对话框“方向跟着谁转”选转盘）。相对转盘 r̈ = F/m + ω²r → r(t) = (r0 + F/(mω²))·cosh ωt − F/(mω²)"""
    import numpy as np

    from freecad_addon.gui import mbd_elements as ME

    if not hasattr(ME, "assembly_parts"):
        return
    doc = turntable_doc("refbody")
    p = open_panel()
    try:
        assert p.load_document(doc) is True, p.status.text()
        bodies = {b["id"]: b for b in p.model["bodies"]}
        sid = next(b for b, v in bodies.items() if "Slider" in v.get("source", ""))
        m = bodies[sid]["mass_kg"]
        r0 = float(np.hypot(*bodies[sid]["cm_mm"][:2])) / 1000
        F = 0.001
        fd = ME.ForceDialog(p, "F1", {"name": "Slider", "body": sid, "part": "Slider", "point_mm": bodies[sid]["cm_mm"]},
                            [1, 0, 0], parts=ME.assembly_parts(p.assembly))
        fd.mag.setText(str(F))
        fd.follow.setCurrentIndex(fd.follow.findData("Disk"))
        assert p.add_element(fd.build()), p.status.text()
        spin = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute")
        assert p.set_drive(spin, "speed", 60), p.status.text()
        p.gravity.setCurrentIndex(p.gravity.findData("none"))
        d = run(p, 0.2, 40)
        t = np.array(d["times_s"])
        c = np.array(d["bodies"][sid]["cm_mm"]) / 1000
        r = np.hypot(c[:, 0], c[:, 1])
        w = 2 * math.pi
        a = F / (m * w * w)
        hand = (r0 + a) * np.cosh(w * t) - a
        err = float(np.max(np.abs(r - hand)))
        p.show_frame(10 ** 6)
        s = grab("ref_body")
        record("ref_body", err < 1e-7, f"m = {m:.6f} kg，r0 = {r0 * 1000:.3f} mm，F = {F} N 跟着转盘转，ω = 2π rad/s：t = 0.2 s 时"
               f" r = {r[-1] * 1000:.6f} mm，手算 {hand[-1] * 1000:.6f} mm，全程最大差 {err:.2e} m", [s])
    finally:
        p.close()
        App.closeDocument(doc.Name)


def check_if_curve():
    """函数 IF 与导入曲线（对标 Adams 1.15、1.16，细则-0.7.6 第九节第 3、4 项）：两根钢轴的万向节模型，只看输入轴（无重力、
    不加驱动，绕自身轴自由转）。① 力矩 IF(time − 0.3, 0.002, 0.002, 0) N·m：ω = 0.002 × 0.3 / I；
    ② 导入折线 (0,0)(0.1,2)(0.3,2)(0.4,0)(1,0) mN·m 当力矩：冲量 = 面积 0.6 mN·m·s，ω = 6e-4 / I。函数编辑器能选 IF、曲线模板"""
    import tempfile

    import numpy as np

    from freecad_addon.gui import mbd_elements as ME

    if not hasattr(ME, "set_curves"):
        return
    shots = []
    for key, expr, impulse in (("if_switch", "IF(time - 0.3, 0.002, 0.002, 0)", 0.002 * 0.3),
                               ("curve_impulse", "SPLINE(pulse, time)", 6e-4)):
        doc, _a2 = cardan_doc(key, 30.0)
        p = open_panel()
        try:
            assert p.load_document(doc) is True, p.status.text()
            if key == "curve_impulse":
                csv = os.path.join(tempfile.mkdtemp(), "pulse.csv")
                open(csv, "w", encoding="utf-8").write("t,T\n0,0\n0.1,0.002\n0.3,0.002\n0.4,0\n1,0\n")
                assert p.import_curve(csv, "pulse", "linear"), p.status.text()
            fe = ME.FunctionEditor(None, "", t_end=1.0)
            tpl = [fe.tpl.itemData(i) or "" for i in range(fe.tpl.count())]
            fe.close()
            bodies = {b["id"]: b for b in p.model["bodies"]}
            sin = next(b for b, v in bodies.items() if "ShaftIn" in v.get("source", ""))
            assert p.add_element({"id": "TQ", "type": "torque", "body": sin, "point_mm": [-55, 0, 0], "frame": "ground",
                                  "tx_n_m": f"({expr})*(1)", "ty_n_m": 0.0, "tz_n_m": 0.0}), p.status.text()
            p.gravity.setCurrentIndex(p.gravity.findData("none"))
            d = run(p, 1.0, 100)
            ixx = bodies[sin]["inertia_kg_m2"]["ixx"]
            w = math.radians(float(np.array(d["bodies"][sin]["w_deg_s"])[-1, 0]))
            want = impulse / ixx
            p.show_frame(10 ** 6)
            s = grab(key)
            shots.append(s)
            tpl_ok = any(t.startswith("IF(") for t in tpl) and (key != "curve_impulse" or "SPLINE(pulse, time)" in tpl)
            record(key, abs(w - want) < 1e-6 * want and tpl_ok,
                   f"力矩 {expr}：输入轴末角速度 {w:.9f} rad/s，手算 冲量/I = {impulse:g}/{ixx:.6e} = {want:.9f}，"
                   f"相对差 {abs(w - want) / want:.2e}；函数编辑器模板有 IF{'、SPLINE(pulse, time)' if key == 'curve_impulse' else ''}：{tpl_ok}",
                   [s])
        finally:
            p.close()
            App.closeDocument(doc.Name)


def _asm_env(name):
    import Materials

    from freecad_addon.fc.assembly_modules import load

    JO, _ = load()
    doc = App.newDocument(name)
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    return {"doc": doc, "asm": asm, "jg": jg, "JO": JO, "mat": Materials.MaterialManager().getMaterial(STEEL)}


def _abox(e, name, size, corner):
    b = e["asm"].newObject("Part::Box", name)
    b.Length, b.Width, b.Height = size
    b.Placement = App.Placement(App.Vector(*corner), App.Rotation())
    b.ShapeMaterial = e["mat"]
    return b


def _ajoint(e, name, kind, o1, o2, at1, z1=(0, 0, 1), at2=None, z2=None):
    j = e["jg"].newObject("App::FeaturePython", name)
    e["JO"].Joint(j, e["JO"].JointTypes.index(kind))
    p1 = App.Placement(App.Vector(*at1), App.Rotation(App.Vector(0, 0, 1), App.Vector(*z1)))
    p2 = App.Placement(App.Vector(*(at2 or at1)), App.Rotation(App.Vector(0, 0, 1), App.Vector(*(z2 or z1))))
    j.Detach1 = j.Detach2 = True
    j.Reference1 = [e["asm"], [o1.Name + ".", o1.Name + "."]]
    j.Reference2 = [e["asm"], [o2.Name + ".", o2.Name + "."]]
    j.Placement1 = o1.Placement.inverse() * p1
    j.Placement2 = o2.Placement.inverse() * p2
    return j


def check_gears():
    """齿轮（对标 Adams 1.6，细则-0.7.6 第十节 ①②）：问渠 CAD 里用装配工作台的真关节建模、面板计算。
    ② 一对齿轮 A 50 mm / B 100 mm，B 负载 20 N·m：切向力 200 N、径向力 200·tan20° = 72.79 N、B 轴承 212.84 N；
    ① 齿轮齿条：小齿轮节圆半径 20 mm、60 rpm，齿条在上方：齿条速度 −125.66 mm/s；齿条 100 N 负载 → 小齿轮 2 N·m"""
    import numpy as np

    from analysis.mbd import assembly as A

    if not hasattr(A, "PRESSURE_ANGLE_DEG") and not hasattr(A, "_rack_pinion"):
        return
    if hasattr(A, "PRESSURE_ANGLE_DEG"):
        e = _asm_env("gear_radial")
        fr = _abox(e, "Frame", (10, 10, 10), (-5, -60, -5))
        g = e["jg"].newObject("App::FeaturePython", "GroundedJoint")
        e["JO"].GroundedJoint(g, fr)
        a = _abox(e, "A", (10, 10, 10), (-5, -5, 0))
        b = _abox(e, "B", (10, 10, 10), (145, -5, 0))
        _ajoint(e, "RA", "Revolute", fr, a, (0, 0, 0))
        _ajoint(e, "RB", "Revolute", fr, b, (150, 0, 0))
        gj = _ajoint(e, "G1", "Gears", a, b, (0, 0, 0), at2=(150, 0, 0))
        gj.Distance, gj.Distance2 = 50, 100
        e["doc"].recompute()
        p = open_panel()
        try:
            assert p.load_document(e["doc"]) is True, p.status.text()
            bodies = {x["id"]: x.get("source", "") for x in p.model["bodies"]}
            bid = next(k for k, v in bodies.items() if "FreeCAD B" in v)
            ra = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and "FreeCAD A" in bodies.get(j["body_j"], ""))
            rb = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and j["body_j"] == bid)
            assert p.add_element({"id": "load", "type": "torque", "body": bid, "point_mm": [150, 0, 5], "frame": "ground",
                                  "tx_n_m": 0.0, "ty_n_m": 0.0, "tz_n_m": -20.0}), p.status.text()
            assert p.set_drive(ra, "speed", 60), p.status.text()
            p.gravity.setCurrentIndex(p.gravity.findData("none"))
            p.kind.setCurrentIndex(p.kind.findData("kinematic"))
            p.end.setText("0.1")
            p.steps.setText("10")
            assert p.compute() is True, p.status.text()
            pump(lambda: not p.busy)
            gm = p.data["gear_meshes"]["G1"]
            f = float(np.linalg.norm(np.asarray(p.data["joints"][rb]["force_n"][5])[:2]))
            ft, frad = gm["tangential_n"][5], gm["radial_n"][5]
            want = 200.0 / math.cos(math.radians(20))
            ok = abs(ft - 200) < 1e-6 * 200 and abs(frad - 200 * math.tan(math.radians(20))) < 1e-6 * 73 and abs(f - want) < 1e-6 * want
            p.arrows.setChecked(True)
            s = grab("gear_radial")
            record("gear_radial", ok, f"切向力 {ft:.6f} N（手算 200）、径向力 {frad:.6f} N（手算 200·tan20° = 72.794)、"
                   f"B 轴承反力 {f:.6f} N（手算 200/cos20° = {want:.6f}）", [s])
        finally:
            p.close()
            App.closeDocument(e["doc"].Name)
    if hasattr(A, "_rack_pinion"):
        e = _asm_env("rack_pinion")
        fr = _abox(e, "Frame", (10, 10, 10), (-5, -60, -5))
        g = e["jg"].newObject("App::FeaturePython", "GroundedJoint")
        e["JO"].GroundedJoint(g, fr)
        pin = _abox(e, "Pinion", (10, 10, 10), (-5, -5, 0))
        rack = _abox(e, "Rack", (40, 5, 10), (-20, 17.5, 0))
        _ajoint(e, "RP", "Revolute", fr, pin, (0, 0, 0))
        _ajoint(e, "SL", "Slider", fr, rack, (0, 20, 5), (1, 0, 0))
        rpj = _ajoint(e, "G", "RackPinion", rack, pin, (0, 20, 5), (1, 0, 0), at2=(0, 0, 0), z2=(0, 0, 1))
        rpj.Distance = 20.0
        e["doc"].recompute()
        p = open_panel()
        try:
            assert p.load_document(e["doc"]) is True, p.status.text()
            bodies = {x["id"]: x.get("source", "") for x in p.model["bodies"]}
            rk = next(k for k, v in bodies.items() if "FreeCAD Rack" in v)
            rid = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute")
            assert p.add_element({"id": "push", "type": "force", "body": rk, "point_mm": [0, 20, 5], "frame": "ground",
                                  "fx_n": 100.0, "fy_n": 0.0, "fz_n": 0.0}), p.status.text()
            assert p.set_drive(rid, "speed", 60), p.status.text()
            p.gravity.setCurrentIndex(p.gravity.findData("none"))
            p.kind.setCurrentIndex(p.kind.findData("kinematic"))
            p.end.setText("0.1")
            p.steps.setText("10")
            assert p.compute() is True, p.status.text()
            pump(lambda: not p.busy)
            d = p.data
            x = np.array(d["bodies"][rk]["cm_mm"])[:, 0]
            v = (x[-1] - x[0]) / (d["times_s"][-1] - d["times_s"][0])
            eff = float(np.max(np.abs(np.abs(np.array(next(iter(d["motions"].values()))["effort"])) - 2.0)))
            want = -2 * math.pi * 20.0
            p.show_frame(5)
            s = grab("rack_pinion")
            record("rack_pinion", abs(v - want) < 1e-6 * abs(want) and eff < 1e-9,
                   f"小齿轮 60 rpm、节圆半径 20 mm、齿条在上方：齿条速度 {v:.6f} mm/s（手算 −2π·20 = {want:.6f}）；"
                   f"齿条 100 N：小齿轮驱动力矩与 2 N·m 最大差 {eff:.2e}", [s])
        finally:
            p.close()
            App.closeDocument(e["doc"].Name)


def check_planetary():
    """行星轮系（对标 Adams 1.6，细则-0.7.6 第十节 ③，ADR-0208）：装配工作台里画太阳轮 r 10、内齿圈 r 30（固定）、
    行星架、3 个行星轮 r 10；太阳轮 60 rpm，行星架负载 4 N·m，压力角 0°。手算：传动比 1 + 60/20 = 4，太阳轮驱动力矩 1 N·m，
    行星轮绝对转速 = ω_c(1 − 30/10) = −2ω_c，每个行星轮轴承 2·T_s/(3·r_s) = 66.667 N"""
    import numpy as np

    from analysis.mbd import assembly as A

    if not hasattr(A, "_planetary"):
        return
    e = _asm_env("planetary")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, -40))
    ring = _abox(e, "Ring", (4, 4, 4), (-2, -2, -25))
    for o in (fr, ring):
        g = e["jg"].newObject("App::FeaturePython", "GroundedJoint")
        e["JO"].GroundedJoint(g, o)
    sun = _abox(e, "Sun", (4, 4, 4), (-2, -2, -2))
    car = _abox(e, "Carrier", (4, 4, 4), (-2, -2, 10))
    _ajoint(e, "RS", "Revolute", fr, sun, (0, 0, 0))
    _ajoint(e, "RC", "Revolute", fr, car, (0, 0, 10))
    for k in range(3):
        th = 2 * math.pi * k / 3
        c = (20 * math.cos(th), 20 * math.sin(th), 0)
        pl = _abox(e, f"Planet{k}", (2, 2, 2), (c[0] - 1, c[1] - 1, -1))
        _ajoint(e, f"RP{k}", "Revolute", car, pl, c)
        gs = _ajoint(e, f"GS{k}", "Gears", sun, pl, (0, 0, 0), at2=c)
        gs.Distance, gs.Distance2 = 10, 10
        gr = _ajoint(e, f"GR{k}", "Belt", ring, pl, (0, 0, 0), at2=c)
        gr.Distance, gr.Distance2 = 30, 10
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bodies = {x["id"]: x.get("source", "") for x in p.model["bodies"]}
        bid = {n: next(k for k, v in bodies.items() if f"FreeCAD {n}" in v) for n in ("Sun", "Carrier", "Planet0")}
        js = {j["id"]: j for j in p.model["joints"]}
        rs = next(k for k, j in js.items() if j["type"] == "revolute" and j["body_j"] == bid["Sun"])
        rp = next(k for k, j in js.items() if j["type"] == "revolute" and j["body_j"] == bid["Planet0"])
        assert p.add_element({"id": "load", "type": "torque", "body": bid["Carrier"], "point_mm": [0, 0, 10], "frame": "ground",
                              "tx_n_m": 0.0, "ty_n_m": 0.0, "tz_n_m": -4.0}), p.status.text()
        assert p.set_drive(rs, "speed", 60), p.status.text()
        for c in p.model["couplers"]:
            p.set_pressure_angle(c["id"], 0)
        p.gravity.setCurrentIndex(p.gravity.findData("none"))
        p.kind.setCurrentIndex(p.kind.findData("kinematic"))
        p.end.setText("0.1")
        p.steps.setText("10")
        assert p.compute() is True, p.status.text()
        pump(lambda: not p.busy)
        d = p.data
        w = {n: float(np.asarray(d["bodies"][b]["w_deg_s"])[5, 2]) for n, b in bid.items()}
        ratio = w["Sun"] / w["Carrier"]
        eff = abs(float(next(iter(d["motions"].values()))["effort"][5]))
        fb = float(np.linalg.norm(np.asarray(d["joints"][rp]["force_n"][5])[:2]))
        want = 2 / (3 * 0.010)
        ok = (abs(ratio - 4) < 1e-6 * 4 and abs(w["Planet0"] + 2 * w["Carrier"]) < 1e-6 * abs(w["Carrier"])
              and abs(eff - 1) < 1e-6 and abs(fb - want) < 1e-4 * want)
        p.arrows.setChecked(True)
        p.show_frame(5)
        s = grab("planetary")
        record("planetary", ok, f"太阳轮 / 行星架转速比 {ratio:.6f}（手算 4）；行星轮 {w['Planet0']:.4f}°/s、行星架 {w['Carrier']:.4f}°/s"
               f"（手算 −2 倍）；太阳轮驱动力矩 {eff:.6f} N·m（手算 1）；行星轮轴承 {fb:.4f} N（手算 2/(3·0.01) = {want:.4f}）", [s])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def _ground(e, o):
    g = e["jg"].newObject("App::FeaturePython", "GroundedJoint")
    e["JO"].GroundedJoint(g, o)


def _body_of(p, name):
    return next(b for b in p.model["bodies"] if f"FreeCAD {name}" in b.get("source", ""))


def _joint_to(p, body_id):
    return next(j["id"] for j in p.model["joints"] if j.get("body_j") == body_id or j.get("body_i") == body_id)


def _solve(p, kind, end, steps, gravity="none"):
    p.gravity.setCurrentIndex(p.gravity.findData(gravity))
    p.kind.setCurrentIndex(p.kind.findData(kind))
    p.end.setText(str(end))
    p.steps.setText(str(steps))
    assert p.compute() is True, p.status.text()
    pump(lambda: not p.busy)
    assert p.data is not None, p.status.text()
    return p.data


def check_interactive():
    """交互仿真（对标 Adams 2.1，细则-0.7.6 第十一节 ①）：同在问渠 CAD 的面板里，分别做运动学、动力学、静平衡，各对一道手算。
    运动学：曲柄 60 rpm 驱动，0.25 s 转 90°；动力学：复摆从 5° 放手，周期 4·√(J/(m·g·l))·K(sin²(θ₀/2))（大角度精确式）；
    静平衡：移动副上的钢块挂在弹簧下，静伸长 m·g/k"""
    import numpy as np
    from scipy.special import ellipk

    shots, notes, ok = [], [], True
    # 运动学
    e = _asm_env("interactive_kin")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, -30))
    _ground(e, fr)
    cr = _abox(e, "Crank", (40, 6, 6), (0, -3, -3))
    _ajoint(e, "R", "Revolute", fr, cr, (0, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        b = _body_of(p, "Crank")["id"]
        assert p.set_drive(_joint_to(p, b), "speed", 60), p.status.text()
        d = _solve(p, "kinematic", 0.25, 25)
        q = np.asarray(d["bodies"][b]["euler_parameters"][-1], float)
        ang = 2 * np.degrees(np.arccos(min(1.0, abs(q[0]))))
        w = float(np.asarray(d["bodies"][b]["w_deg_s"])[-1, 2])
        k_ok = abs(ang - 90) < 1e-6 and abs(w - 360) < 1e-6
        ok &= k_ok
        notes.append(f"运动学：0.25 s 转 {ang:.9f}°（手算 90）、角速度 {w:.9f}°/s（手算 360）")
        shots.append(grab("interactive_kin"))
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    # 动力学：复摆，绕 x 轴的转动副在原点，块质心离轴 l = 50 mm、偏 5°
    th0, ell = np.radians(5.0), 50.0
    cy, cz = ell * np.sin(th0), -ell * np.cos(th0)
    e = _asm_env("interactive_dyn")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, 20))
    _ground(e, fr)
    bob = _abox(e, "Bob", (10, 10, 10), (-5, cy - 5, cz - 5))
    _ajoint(e, "R", "Revolute", fr, bob, (0, 0, 0), z1=(1, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bb = _body_of(p, "Bob")
        m, ixx = bb["mass_kg"], bb["inertia_kg_m2"]["ixx"]
        J = ixx + m * (ell * 1e-3) ** 2
        g = float(p.g.text())
        T = 4 * np.sqrt(J / (m * g * ell * 1e-3)) * ellipk(np.sin(th0 / 2) ** 2)
        d = _solve(p, "dynamic", 2.2 * T, 4000, gravity="-z")
        t = np.asarray(d["times_s"], float)
        wx = np.asarray(d["bodies"][bb["id"]]["w_deg_s"], float)[:, 0]
        zc = [t[i] - wx[i] * (t[i + 1] - t[i]) / (wx[i + 1] - wx[i]) for i in range(1, len(t) - 1)
              if wx[i] != 0 and np.sign(wx[i]) != np.sign(wx[i + 1])]
        Tm = 2 * float(np.mean(np.diff(zc)))
        d_ok = len(zc) >= 3 and abs(Tm - T) / T < 1e-4
        ok &= d_ok
        notes.append(f"动力学：复摆 5° 放手，周期 {Tm:.6f} s（手算 4√(J/mgl)·K = {T:.6f} s，差 {abs(Tm - T) / T:.1e}）")
        shots.append(grab("interactive_dyn"))
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    # 静平衡：竖直移动副上的钢块，上面挂弹簧到机架
    e = _asm_env("interactive_static")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, 100))
    _ground(e, fr)
    blk = _abox(e, "Block", (20, 20, 20), (-10, -10, -10))
    _ajoint(e, "S", "Slider", fr, blk, (0, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bb = _body_of(p, "Block")
        k = 2.0
        assert p.add_element({"id": "spring1", "type": "spring_damper", "body_i": "ground", "point_i_mm": [0, 0, 100],
                              "body_j": bb["id"], "point_j_mm": [0, 0, 10], "stiffness_n_per_mm": k, "damping_n_s_per_mm": 0.0,
                              "free_length_mm": 90.0, "preload_n": 0.0}), p.status.text()
        d = _solve(p, "static", 1.0, 10, gravity="-z")
        dz = float(np.asarray(d["bodies"][bb["id"]]["cm_mm"])[-1, 2])
        want = -bb["mass_kg"] * float(p.g.text()) / k
        s_ok = abs(dz - want) < 1e-6 * abs(want)
        ok &= s_ok
        notes.append(f"静平衡：k = {k} N/mm、m = {bb['mass_kg']:.6f} kg：质心下移 {dz:.9f} mm（手算 −m·g/k = {want:.9f}）")
        shots.append(grab("interactive_static"))
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    record("interactive", ok, "；".join(notes), shots)


def check_hht_alpha():
    """求解器设置里 HHT 的 α（对标 Adams 2.3，细则-0.7.6 第十一节 ②）：1 kg、1 N/mm 弹簧振子（模型文件，面板里选 HHT、填 α），
    步长上限取周期 1/4。手算：α = 0 不耗散，50 个周期振幅不变；α < 0 时每步振幅乘 HHT 放大矩阵的谱半径 ρ(α, ωh)
    （Hilber–Hughes–Taylor 1977）"""
    import json
    import tempfile

    import numpy as np

    p0 = open_panel()
    has = hasattr(p0, "alpha")
    p0.close()
    if not has:
        return
    W = np.sqrt(1000.0)
    T = 2 * np.pi / W
    h = T / 4

    def rho(a, om):
        g, b = 0.5 - a, (1 - a) ** 2 / 4
        d = 1 + (1 + a) * b * om ** 2
        ax, av, aa = -om ** 2 / d, -om ** 2 * (1 + a) / d, -om ** 2 * (1 + a) * (0.5 - b) / d
        A = np.array([[1 + b * ax, 1 + b * av, 0.5 - b + b * aa], [g * ax, 1 + g * av, 1 - g + g * aa], [ax, av, aa]])
        return max(abs(np.linalg.eigvals(A)))

    m = {"format": "mbd-model/1", "name": "oscillator", "gravity_mm_s2": [0, 0, 0],
         "bodies": [{"id": "b", "mass_kg": 1.0, "cm_mm": [0, 0, 0], "inertia_kg_m2": {"ixx": 1e-4, "iyy": 1e-4, "izz": 1e-4}}],
         "joints": [{"id": "S", "type": "translational", "body_i": "ground", "body_j": "b", "point_mm": [0, 0, 0], "axis": [0, 0, 1]}],
         "forces": [{"id": "k", "type": "spring_damper", "body_i": "ground", "point_i_mm": [0, 0, -100], "body_j": "b",
                     "point_j_mm": [0, 0, 0], "stiffness_n_per_mm": 1.0, "damping_n_s_per_mm": 0, "free_length_mm": 99.9, "preload_n": 0}],
         "analysis": {"type": "dynamic", "end_time_s": 200 * h, "output_steps": 200, "max_step_s": h, "rtol": 0.01, "atol": 0.01}}
    path = os.path.join(tempfile.mkdtemp(), "oscillator.json")
    json.dump(m, open(path, "w", encoding="utf-8"))
    p = open_panel()
    try:
        assert p.load_model_file(path) is True, p.status.text()
        p.integ.setCurrentIndex(p.integ.findData("HHT"))
        notes, ok = [], True
        for a in (0.0, -0.1, -0.3):
            p.alpha.setText(f"{a:g}")
            assert p.compute() is True, p.status.text()
            pump(lambda: not p.busy)
            d = p.data
            z = np.asarray(d["bodies"]["b"]["cm_mm"])[:, 2] + 0.1
            v = np.asarray(d["bodies"]["b"]["v_mm_s"])[:, 2]
            amp = np.sqrt(z ** 2 + (v / W) ** 2)
            if a == 0:
                ok &= abs(amp[-1] / 0.1 - 1) < 1e-6
                notes.append(f"α = 0：50 个周期后振幅 {amp[-1]:.9f} mm（手算 0.1，不耗散）")
            else:
                per = (amp[200] / amp[100]) ** (1 / 100)
                want = rho(a, W * h)
                ok &= abs(per / want - 1) < 2e-4
                notes.append(f"α = {a:g}：每步振幅比 {per:.6f}（手算谱半径 ρ = {want:.6f}）")
        grab("hht_alpha")
        record("hht_alpha", ok, "；".join(notes), ["hht_alpha.png"])
    finally:
        p.close()


def check_mode_shape():
    """模态振型动画（对标 Adams 2.5，细则-0.7.6 第十一节 ③）：两墙之间两块钢块（沿 x 的移动副）、三根 2 N/mm 弹簧；
    线性化。手算：ω₁ = √(k/m)、ω₂ = √(3k/m)；振型 [1, 1]、[1, −1]——点一阶，相位 π/2 时两块位移 = 幅值 × 振型"""
    import math

    p0 = open_panel()
    has = hasattr(p0, "play_mode")
    p0.close()
    if not has:
        return
    K = 2.0
    e = _asm_env("mode_shape")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, -40))
    _ground(e, fr)
    b1 = _abox(e, "M1", (10, 10, 10), (-35, -5, -5))
    b2 = _abox(e, "M2", (10, 10, 10), (25, -5, -5))
    _ajoint(e, "S1", "Slider", fr, b1, (-30, 0, 0), z1=(1, 0, 0))
    _ajoint(e, "S2", "Slider", fr, b2, (30, 0, 0), z1=(1, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bid = {n: _body_of(p, n)["id"] for n in ("M1", "M2")}
        m = _body_of(p, "M1")["mass_kg"]
        for k, (a, pa, b, pb) in enumerate((("ground", [-90, 0, 0], bid["M1"], [-35, 0, 0]), (bid["M1"], [-25, 0, 0], bid["M2"], [25, 0, 0]),
                                             (bid["M2"], [35, 0, 0], "ground", [90, 0, 0]))):
            assert p.add_element({"id": f"k{k}", "type": "spring_damper", "body_i": a, "point_i_mm": pa, "body_j": b, "point_j_mm": pb,
                                  "stiffness_n_per_mm": K, "damping_n_s_per_mm": 0.0, "free_length_mm": math.dist(pa, pb),
                                  "preload_n": 0.0}), p.status.text()
        d = _solve(p, "linear", 1.0, 10)
        modes = [x for x in d["linear"]["modes"] if not x["rigid_body"]]
        f = [x["frequency_hz"] for x in modes[:2]]
        want = [math.sqrt(K * 1000 / m) / (2 * math.pi), math.sqrt(3 * K * 1000 / m) / (2 * math.pi)]
        ok = all(abs(a / b - 1) < 1e-6 for a, b in zip(f, want))
        x0 = {n: p.animator.placement(bid[n], 0).Base.x for n in bid}
        notes, shots = [f"固有频率 {f[0]:.6f}、{f[1]:.6f} Hz（手算 {want[0]:.6f}、{want[1]:.6f}）"], []
        p.mode_amp.setText("4")
        for k, (mode, sign) in enumerate(((modes[0], 1), (modes[1], -1))):
            i = d["linear"]["modes"].index(mode)
            assert p.play_mode(i) is True
            p.mode_timer.stop()
            p.show_mode(i, math.pi / 2)
            d1 = p.animator.objs[bid["M1"]].Placement.Base.x - x0["M1"]
            d2 = p.animator.objs[bid["M2"]].Placement.Base.x - x0["M2"]
            ok &= abs(abs(d1) - 4) < 1e-6 and abs(d2 - sign * d1) < 1e-6
            notes.append(f"第 {k + 1} 阶相位 π/2：M1 {d1:+.6f} mm、M2 {d2:+.6f} mm（手算 ±4，{'同向' if sign > 0 else '反向'}）")
            shots.append(grab(f"mode_shape_{k + 1}"))
        p.stop_mode()
        record("mode_shape", ok, "；".join(notes), shots)
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_curve_pages():
    """曲线多页、多窗口（对标 Adams 3.7，细则-0.7.6 第十一节 ④）：两页各选曲线、另开一个曲线窗口；
    窗口里画的数和结果逐点一致；存盘关掉、重开，页和窗口都还原"""
    import tempfile

    import numpy as np
    from PySide import QtCore

    p0 = open_panel()
    has = hasattr(p0, "new_page")
    p0.close()
    if not has:
        return
    e = _asm_env("curve_pages")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, -40))
    _ground(e, fr)
    b1 = _abox(e, "M1", (10, 10, 10), (-35, -5, -5))
    _ajoint(e, "S1", "Slider", fr, b1, (-30, 0, 0), z1=(1, 0, 0))
    e["doc"].recompute()
    path = os.path.join(tempfile.mkdtemp(), "pages.FCStd")
    p = open_panel()
    shots, ok, notes = [], True, []
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bid = _body_of(p, "M1")["id"]
        assert p.add_element({"id": "k0", "type": "spring_damper", "body_i": "ground", "point_i_mm": [-90, 0, 0], "body_j": bid,
                              "point_j_mm": [-35, 0, 0], "stiffness_n_per_mm": 2.0, "damping_n_s_per_mm": 0.0, "free_length_mm": 50.0,
                              "preload_n": 0.0}), p.status.text()
        _solve(p, "dynamic", 0.05, 50)
        cv = p.all_curves()
        a, b = f"{bid} 质心 x（mm）", f"{bid} 质心 y（mm）"
        c = next(n for n in cv if n.startswith("运动副") and "反力大小" in n)
        p.curve.setCurrentIndex(p.curve.findData(a))
        p.new_page()
        p.curve.setCurrentIndex(p.curve.findData(b))
        for i in range(p.curve_more.count()):
            it = p.curve_more.item(i)
            if it.data(QtCore.Qt.UserRole) == c:
                it.setCheckState(QtCore.Qt.Checked)
        w = p.new_window([a, c])
        ys = [ln.get_ydata() for ax in w.figure.axes for ln in ax.get_lines() if len(ln.get_ydata()) == len(cv[a][1])]
        same = any(np.allclose(y, cv[a][1], rtol=0, atol=1e-12) for y in ys) and any(np.allclose(y, cv[c][1], rtol=0, atol=1e-12) for y in ys)
        ok &= same and [pg["curves"] for pg in p.pages] == [[a], [b, c]]
        notes.append(f"两页 {[pg['curves'] for pg in p.pages]}；窗口里 {len(ys)} 条曲线与结果逐点一致：{same}")
        shots.append(grab("curve_pages"))
        shots.append(grab("curve_window", w))
        e["doc"].saveAs(path)
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    doc = App.openDocument(path)
    p = open_panel()
    try:
        assert p.load_document(doc) is True, p.status.text()
        back = [pg["curves"] for pg in p.pages] == [[a], [b, c]] and len(p.windows) == 1 and set(p.windows[0].curves()) == {a, c}
        ok &= back
        notes.append(f"存盘重开：{p.page_bar.count()} 页、{len(p.windows)} 个窗口，还原：{back}")
    finally:
        p.close()
        App.closeDocument(doc.Name)
    record("curve_pages", ok, "；".join(notes), shots)


def check_live_curves():
    """边算边画曲线、接触点（对标 Adams 1.17、2.2，细则-0.7.6 第十一节 ⑤）：钢滑块沿竖直导轨从砧块上方 1 mm 落下（带阻尼接触）。
    计算中途曲线已画一部分（点数 > 1 且 < 总数）、算完和第一次结果逐点一致；落地后接触力边算边出现；静止时接触力 = m·g（手算）"""
    import numpy as np

    p0 = open_panel()
    has = hasattr(p0, "live_counts") or hasattr(p0, "_live_record")
    p0.close()
    if not has:
        return
    e = _asm_env("live_curves")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, 200))
    _ground(e, fr)
    sl = _abox(e, "Slider", (20, 20, 10), (-10, -10, 0))
    _ajoint(e, "Guide", "Slider", fr, sl, (0, 0, 5))
    anvil = _abox(e, "Anvil", (60, 60, 20), (-30, -30, -21))
    _ground(e, anvil)
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        assert p.add_element({"id": "contact1", "type": "contact", "part_i": anvil, "part_j": sl, "stiffness_n_per_mm": 200.0,
                              "exponent": 1.0, "damping_n_s_per_mm": 2.0, "penetration_mm": 0.01}), p.status.text()
        bb = _body_of(p, "Slider")
        d = _solve(p, "dynamic", 0.3, 600, gravity="-z")
        first = list(d["bodies"][bb["id"]]["cm_mm"])
        p.curve.setCurrentIndex(p.curve.findData(f"{bb['id']} 质心 z（mm）"))
        d = _solve(p, "dynamic", 0.3, 600, gravity="-z")
        total = len(d["times_s"])
        mid = [n for n in p.live_counts if 1 < n < total]
        same = bool(np.allclose(d["bodies"][bb["id"]]["cm_mm"], first, rtol=0, atol=1e-9))
        fz = d["contacts"]["contact1"]["normal_force_n"][-1]
        want = bb["mass_kg"] * float(p.g.text())
        live_f = max(p.live_contact_forces) if p.live_contact_forces else 0.0
        ok = bool(mid) and same and live_f > 0 and abs(fz / want - 1) < 1e-3
        p.arrows.setChecked(False)
        s = grab("live_curves")
        record("live_curves", ok, f"计算中途画了 {len(p.live_counts)} 次，中途点数 {mid[:5]}（总 {total}）；算完与第一次逐点一致：{same}；"
               f"边算边画的接触力最大 {live_f:.4f} N；静止接触力 {fz:.6f} N（手算 m·g = {want:.6f}）", [s])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_model_tree():
    """模型树里的零件、运动副（对标 Adams 1.19，细则-0.7.6 第十一节 ⑥）：四连杆（4 个零件、4 个转动副）。
    树里“零件”4 项、“运动副”4 项；点一项选中它指的关节；树里停用摇杆—机架的转动副：检查模型自由度 1 → 3
    （手算：开链 3 个构件、3 个转动副，6×3 − 5×3 = 3）；再启用回到 1"""
    try:
        from freecad_addon.fc import mbd_tree as MT
    except ImportError:
        return
    e = _asm_env("model_tree")
    fr = _abox(e, "Frame", (120, 10, 10), (-10, -5, -30))
    _ground(e, fr)
    cr = _abox(e, "Crank", (40, 6, 6), (0, -3, -3))
    co = _abox(e, "Coupler", (100, 6, 6), (40, -3, 7))
    ro = _abox(e, "Rocker", (6, 6, 40), (137, -3, -30))
    y = (0, 1, 0)
    _ajoint(e, "RA", "Revolute", fr, cr, (0, 0, 0), z1=y)
    _ajoint(e, "RB", "Revolute", cr, co, (40, 0, 10), z1=y)
    _ajoint(e, "RC", "Revolute", co, ro, (140, 0, 10), z1=y)
    _ajoint(e, "RD", "Revolute", ro, fr, (140, 0, -25), z1=y)
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        parts, joints = MT.refs(p.study, "part"), MT.refs(p.study, "joint")
        rd = next(o for o in joints if o.Target.Name == "RD")
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(rd)
        picked = rd.Target in Gui.Selection.getSelection()
        d0 = p.check_model(show=False)["dof"]
        rd.Active = False
        pump(lambda: not any(j["id"] == "RD" for j in p.model["joints"]), timeout=30)
        d1 = p.check_model(show=False)["dof"]
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(rd)
        s = grab("model_tree")
        rd.Active = True
        pump(lambda: any(j["id"] == "RD" for j in p.model["joints"]), timeout=30)
        d2 = p.check_model(show=False)["dof"]
        props = {k: getattr(rd.Target, k) for k in ("Activated", "Suppressed") if hasattr(rd.Target, k)}
        ok = len(parts) == 4 and len(joints) == 4 and picked and (d0, d1, d2) == (1, 3, 1)
        record("model_tree", ok, f"树里零件 {len(parts)} 项 {sorted(o.Label for o in parts)}、运动副 {len(joints)} 项；"
               f"点 “→ RD” 选中关节：{picked}；自由度 {d0} → 停用后 {d1} → 启用后 {d2}（手算 1、3、1）；关节属性 {props}", [s])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_param_study():
    """参数研究窗口（对标 Adams 4.1、4.2、4.3，细则-0.7.6 第十二节 ①）：钢块在沿 x 的移动副上，一根弹簧连机架；线性化求频率。
    手算 f = √(k/m)/2π：扫描 k = 1、2、4 N/mm；拉丁超立方 6 点每点对公式；优化“频率最小、不低于 10 Hz”→ k = m(2π·10)²"""
    import math

    p0 = open_panel()
    has = hasattr(p0, "open_param_study")
    p0.close()
    if not has:
        return
    from PySide import QtCore

    e = _asm_env("param_study")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, -40))
    _ground(e, fr)
    b = _abox(e, "Block", (20, 20, 20), (40, -10, -10))
    _ajoint(e, "S", "Slider", fr, b, (50, 0, 0), z1=(1, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bb = _body_of(p, "Block")
        m = bb["mass_kg"]
        assert p.add_element({"id": "k0", "type": "spring_damper", "body_i": "ground", "point_i_mm": [0, 0, 0], "body_j": bb["id"],
                              "point_j_mm": [40, 0, 0], "stiffness_n_per_mm": 1.0, "damping_n_s_per_mm": 0.0, "free_length_mm": 40.0,
                              "preload_n": 0.0}), p.status.text()
        _solve(p, "linear", 1.0, 10)
        f = lambda k: math.sqrt(k * 1000 / m) / (2 * math.pi)       # noqa: E731
        dlg = p.open_param_study()

        def go(timeout):
            assert dlg.start() is True, dlg.status.text()
            pump(lambda: not dlg.busy, timeout=timeout)
            dlg._poll()
            return dlg.result

        path = next(q for lab, q in dlg._cands if q.endswith("/stiffness_n_per_mm"))
        dlg.add_variable(path, 1.0, 4.0, 3, log=True)
        dlg.add_metric("f", None, "frequency", 1)
        r1 = go(300)
        scan = [(e_["variables"]["x1"], e_["metrics"]["f"]) for e_ in r1["evaluations"]]
        ok1 = [round(k, 9) for k, _ in scan] == [1.0, 2.0, 4.0] and all(abs(v / f(k) - 1) < 1e-6 for k, v in scan)
        s1 = grab("param_study_scan", dlg)
        dlg.method.setCurrentIndex(dlg.method.findData("latin_hypercube"))
        dlg.samples.setValue(6)
        r2 = go(300)
        doe = [(e_["variables"]["x1"], e_["metrics"]["f"]) for e_ in r2["evaluations"]]
        ok2 = len(doe) == 6 and all(1 <= k <= 4 and abs(v / f(k) - 1) < 1e-6 for k, v in doe)
        dlg.vars.item(0, 1).setText("0.05")
        dlg.vars.item(0, 2).setText("2")
        dlg.vars.item(0, 4).setCheckState(QtCore.Qt.Unchecked)
        dlg.add_metric("kk", None, "frequency", 1)
        dlg.method.setCurrentIndex(dlg.method.findData("optimize"))
        dlg.algo.setCurrentIndex(dlg.algo.findData("slsqp"))
        dlg._fill_metric_names()
        dlg.obj_metric.setCurrentIndex(dlg.obj_metric.findData("kk"))
        dlg.add_constraint("f", 10.0, None)
        r3 = go(600)
        best = r3["best"][0]
        k_star = m * (2 * math.pi * 10) ** 2 / 1000
        ok3 = abs(best["variables"]["x1"] / k_star - 1) < 1e-3 and abs(best["metrics"]["f"] / 10 - 1) < 1e-3
        s3 = grab("param_study_opt", dlg)
        record("param_study", ok1 and ok2 and ok3,
               f"扫描 k = {[round(k, 6) for k, _ in scan]} N/mm：频率 {[round(v, 6) for _, v in scan]} Hz（手算 {[round(f(k), 6) for k, _ in scan]}）；"
               f"试验设计 {len(doe)} 点全对公式：{ok2}；优化（SLSQP，{len(r3['evaluations'])} 次计算）：k = {best['variables']['x1']:.6f} N/mm、"
               f"f = {best['metrics']['f']:.6f} Hz（手算 k = m(2π·10)² = {k_star:.6f}）", [s1, s3])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_cad_variables():
    """CAD 尺寸做设计变量（对标 Adams 1.20，细则-0.7.6 第十二节 ②，ADR-0219）：钢长方体杆（6×6 mm）绕一端转动副摆（重力 +Z）。
    参数研究扫杆的 Height L = 100、200、400 mm，线性化频率；手算 J = m(L² + w²)/12 + m(L/2)²，f = √(m·g·L/2 / J)/2π；扫完恢复原值"""
    import math

    try:
        from freecad_addon.gui import mbd_param_study as PS
    except ImportError:
        return
    if not hasattr(PS, "cad_candidates"):
        return
    e = _asm_env("cad_variables")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -20, -10))
    _ground(e, fr)
    rod = _abox(e, "Rod", (6, 6, 100), (-3, -3, 0))
    _ajoint(e, "R", "Revolute", fr, rod, (0, 0, 0), z1=(0, 1, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        _solve(p, "linear", 1.0, 10, gravity="+z")
        g = float(p.g.text())
        dlg = p.open_param_study()
        dlg.add_variable(f"/cad:{rod.Name}/Height", 100.0, 400.0, 3, log=True)
        dlg.add_metric("f", None, "frequency", 1)
        assert dlg.start() is True, dlg.status.text()
        pump(lambda: (not dlg.busy and dlg.result is not None) or bool(dlg.error), timeout=300)
        pump(lambda: not dlg.timer.isActive(), timeout=10)

        def hand(L):
            Lm, w = L * 1e-3, 6e-3
            return math.sqrt(g * Lm / 2 / ((Lm ** 2 + w ** 2) / 12 + (Lm / 2) ** 2)) / (2 * math.pi)

        evs = (dlg.result or {}).get("evaluations", [])
        rows = [(e_["variables"]["x1"], e_["metrics"]["f"] if e_["metrics"] else float("nan")) for e_ in evs]
        ok = (dlg.error is None and [round(L, 6) for L, _ in rows] == [100.0, 200.0, 400.0]
              and all(abs(f / hand(L) - 1) < 1e-4 for L, f in rows) and abs(rod.Height.Value - 100) < 1e-9)
        s1 = grab("cad_variables", dlg)
        record("cad_variables", ok, f"杆长 {[round(L, 3) for L, _ in rows]} mm：频率 {[round(f, 6) for _, f in rows]} Hz"
               f"（手算 {[round(hand(L), 6) for L, _ in rows]}）；扫完杆长 {rod.Height.Value:g} mm（原值 100）；{dlg.error or ''}", [s1])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_stages():
    """多段仿真脚本（对标 Adams 2.4，细则-0.7.6 第十二节 ③，ADR-0220）：钢块挂在 2 N/mm 弹簧下（竖直移动副，重力 −Z）。
    第一步静平衡：伸长 m·g/k；第二步刚度改成 4k 做动力学 3 个周期：z = −m·g/(4k) − 3m·g/(4k)·cos(ω₂t)，ω₂ = √(4k/m)"""
    import math

    import numpy as np

    p0 = open_panel()
    has = hasattr(p0, "add_stage")
    p0.close()
    if not has:
        return
    K = 2.0
    e = _asm_env("stages")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, 100))
    _ground(e, fr)
    b = _abox(e, "Block", (20, 20, 20), (-10, -10, -10))
    _ajoint(e, "S", "Slider", fr, b, (0, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bb = _body_of(p, "Block")
        m = bb["mass_kg"]
        assert p.add_element({"id": "k0", "type": "spring_damper", "body_i": "ground", "point_i_mm": [0, 0, 100], "body_j": bb["id"],
                              "point_j_mm": [0, 0, 10], "stiffness_n_per_mm": K, "damping_n_s_per_mm": 0.0, "free_length_mm": 90.0,
                              "preload_n": 0.0}), p.status.text()
        p.gravity.setCurrentIndex(p.gravity.findData("-z"))
        p.kind.setCurrentIndex(p.kind.findData("stages"))
        g = float(p.g.text())
        w2 = math.sqrt(4 * K * 1000 / m)
        T2 = 2 * math.pi / w2
        p.add_stage("static")
        r = p.add_stage("dynamic", 3 * T2, 600)
        pc = p.stages.cellWidget(r, 3)
        pc.setCurrentIndex(pc.findData("/forces/0/stiffness_n_per_mm"))
        p.stages.item(r, 4).setText(f"{4 * K:g}")
        assert p.compute() is True, p.status.text()
        pump(lambda: not p.busy, timeout=300)
        d = p.data
        z = np.asarray(d["bodies"][bb["id"]]["cm_mm"])[:, 2]
        t = np.asarray(d["times_s"])
        d1 = m * g / K
        err = float(np.max(np.abs(z - (-d1 / 4 - 3 * d1 / 4 * np.cos(w2 * t)))))
        ok = abs(z[0] / -d1 - 1) < 1e-6 and err < 1e-5 * d1 and [s_["type"] for s_ in d["stages"]] == ["static", "dynamic"]
        p.curve.setCurrentIndex(p.curve.findData(f"{bb['id']} 质心 z（mm）"))
        s = grab("stages")
        record("stages", ok, f"第一步静伸长 {-z[0]:.9f} mm（手算 m·g/k = {d1:.9f}）；第二步 k → 4k 动力学 3 个周期，"
               f"与 −m·g/(4k) − 3m·g/(4k)·cos(ω₂t) 最大差 {err:.2e} mm（周期 {T2:.6f} s）", [s])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_field():
    """场力（对标 Adams 1.12 FIELD，细则-0.7.6 第十二节 ④，ADR-0221）：100 mm 钢块只靠质心处一个场力挂在机架上，
    刚度矩阵有耦合项 Fz–θx（30）；重力 −Z 静平衡，质心位移 = K⁻¹F 的平移部分（F = [0, 0, −m·g, 0, 0, 0]）"""
    import numpy as np

    try:
        from freecad_addon.gui import mbd_elements as ME
    except ImportError:
        return
    if not hasattr(ME, "FieldDialog"):
        return
    e = _asm_env("field")
    fr = _abox(e, "Frame", (200, 200, 10), (-100, -100, -80))
    _ground(e, fr)
    _abox(e, "Block", (100, 100, 100), (-50, -50, -50))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bb = _body_of(p, "Block")
        dlg = ME.FieldDialog(p, "field1", {"name": "Block", "body": bb["id"], "point_mm": list(bb["cm_mm"])}, [(bb["id"], "Block")])
        K = np.diag([2000.0, 3000.0, 5000.0, 50.0, 60.0, 70.0])
        K[2, 3] = K[3, 2] = 30.0
        for r in range(6):
            for c in range(6):
                dlg.K.item(r, c).setText(f"{K[r, c]:g}")
        dlg.show()
        s1 = grab("field_dialog", dlg)
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        assert p.add_element(dlg.result_element), p.status.text()
        d = _solve(p, "static", 1, 10, "-z")
        m = bb["mass_kg"]
        x = np.linalg.solve(K, [0, 0, -m * float(p.g.text()), 0, 0, 0])
        cm = np.asarray(d["bodies"][bb["id"]]["cm_mm"][-1]) - np.asarray(bb["cm_mm"])
        err = float(np.max(np.abs(cm - x[:3])))
        ok = err < 1e-9 and abs(x[3]) > 1e-4
        record("field", ok, f"耦合场力静变形 dz = {cm[2]:.9f} mm（K⁻¹F 手算 {x[2]:.9f}），转角 θx = {x[3]:.6f}°（耦合项带出来的），"
               f"三向最大差 {err:.1e} mm", [s1])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_beam_stress():
    """梁进界面 + 梁应力（对标 Adams 1.12 BEAM、3.6 梁应力云图，细则-0.7.6 第十二节 ④⑤）：机架伸出一根 10 × 10 mm、长 200 mm 的钢梁，
    端部接 20 mm 钢块质心；重力 −Z 静平衡。端部挠度 P·L³/(3EI)、转角 P·L²/(2EI)；根部应力 P·L·c/I、中点一半、端部 0"""
    import math

    import numpy as np

    try:
        from freecad_addon.gui import mbd_elements as ME
    except ImportError:
        return
    if not hasattr(ME, "BeamDialog"):
        return
    L = 200.0
    e = _asm_env("beam")
    fr = _abox(e, "Frame", (20, 40, 40), (-L - 20, -20, -20))
    _ground(e, fr)
    _abox(e, "Block", (20, 20, 20), (-10, -10, -10))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bb = _body_of(p, "Block")
        dlg = ME.BeamDialog(p, "beam1", {"name": "Frame", "body": "ground", "point_mm": [-L, 0, 0]},
                            {"name": "Block", "body": bb["id"], "point_mm": list(bb["cm_mm"])})
        dlg.sec.setCurrentIndex(dlg.sec.findData("rect"))
        dlg.dims["b"].setText("10")
        dlg.dims["h"].setText("10")
        dlg.show()
        s1 = grab("beam_dialog", dlg)
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        assert p.add_element(dlg.result_element), p.status.text()
        d = _solve(p, "static", 1, 10, "-z")
        P = bb["mass_kg"] * float(p.g.text())
        I = 10 * 10 ** 3 / 12
        EI = 210000.0 * I
        dz = bb["cm_mm"][2] - d["bodies"][bb["id"]]["cm_mm"][-1][2]
        q = d["bodies"][bb["id"]]["euler_parameters"][-1]
        ang = 2 * math.asin(min(1.0, math.sqrt(q[1] ** 2 + q[2] ** 2 + q[3] ** 2)))
        ok = abs(dz / (P * L ** 3 / (3 * EI)) - 1) < 1e-6 and abs(ang / (P * L ** 2 / (2 * EI)) - 1) < 1e-6
        record("beam_ui", ok, f"悬臂梁端部挠度 {dz:.9f} mm（手算 P·L³/3EI = {P * L ** 3 / (3 * EI):.9f}），"
               f"转角 {math.degrees(ang):.7f}°（手算 P·L²/2EI = {math.degrees(P * L ** 2 / (2 * EI)):.7f}°）", [s1])
        b = (d.get("beams") or {}).get("beam1")
        if b is not None and "stress_mpa" in b:
            sig = b["stress_mpa"][-1]
            hand = P * L * 5 / I
            ok2 = abs(sig[0] / hand - 1) < 1e-6 and abs(sig[5] / (hand / 2) - 1) < 1e-6 and abs(sig[-1]) < 1e-9
            p.slider.setValue(p.slider.maximum())
            s2 = grab("beam_stress")
            record("beam_stress", ok2, f"梁应力：根部 {sig[0]:.6f} MPa（手算 P·L·c/I = {hand:.6f}），中点 {sig[5]:.6f}（手算一半 {hand / 2:.6f}），"
                   f"端部 {sig[-1]:.1e}；三维里梁按应力上色", [s2])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_clearance():
    """运动副间隙（对标 Adams 1.8，细则-0.7.6 第十三节 1）：40 mm 钢块挂在水平销（y 轴）上、销过质心，
    驱动表选这个转动副点“间隙…”：间隙 0.05 mm、接触刚度 20000 N/mm；重力 −Z 静平衡：偏心 = 间隙 + W/k；力指数 1.5 时 = 间隙 + (W/k)^(1/1.5)"""
    try:
        from freecad_addon.gui import mbd_elements as ME
    except ImportError:
        return
    if not hasattr(ME, "ClearanceDialog"):
        return
    e = _asm_env("clearance")
    fr = _abox(e, "Frame", (100, 20, 100), (-50, -40, -50))
    _ground(e, fr)
    blk = _abox(e, "Block", (40, 40, 40), (-20, -20, -20))
    _ajoint(e, "Pin", "Revolute", fr, blk, (0, 0, 0), (0, 1, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        jid = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute")
        row = next(i for i in range(p.drives.rowCount()) if p.drives.item(i, 0).text() == jid)
        bb = _body_of(p, "Block")
        W = bb["mass_kg"] * 9.80665
        res = []
        shots = []
        for ex in (1.0, 1.5):
            dlg = p.clearance_dialog(row)
            dlg.c.setText("0.05")
            dlg.k.setText("20000")
            dlg.e.setText(f"{ex:g}")
            dlg.show()
            if ex == 1.0:
                shots.append(grab("clearance_dialog", dlg))
            dlg._ok()
            assert dlg.result_element, dlg.err.text()
            assert p.set_friction(jid, dlg.result_element)
            d = _solve(p, "static", 1, 10, "-z")
            ecc = bb["cm_mm"][2] - d["bodies"][bb["id"]]["cm_mm"][-1][2]
            res.append((ex, ecc, 0.05 + (W / 20000) ** (1 / ex)))
        shots.append(grab("clearance_table"))
        ok = all(abs(a - b) < 1e-9 for _e, a, b in res)
        record("clearance", ok, "；".join(f"力指数 {ex:g}：偏心 {a:.9f} mm（手算 间隙 + (W/k)^(1/e) = {b:.9f}）" for ex, a, b in res), shots)
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_materials():
    """导入零件选材料（对标 Adams 1.1，细则-0.7.6 第十三节 2）：一根空心圆柱（R 30、r 20、高 50 mm，像 STEP 读进来那样没有材料）
    用转动副挂在机架上；面板“给零件选材料…”选钢（Steel-Generic 7900 kg/m³）：m = ρπ(R² − r²)h、I_z = m(R² + r²)/2、I_x = m(3(R² + r²) + h²)/12；
    再改成自填密度 2700：质量按比例"""
    import math

    import Part

    try:
        from freecad_addon.fc import mbd_assembly as MA
    except ImportError:
        return
    if not hasattr(MA, "missing_material"):
        return
    e = _asm_env("materials")
    fr = _abox(e, "Frame", (100, 100, 10), (-50, -50, -20))
    _ground(e, fr)
    tube = e["asm"].newObject("Part::Feature", "Tube")
    tube.Shape = Part.makeCylinder(30, 50).cut(Part.makeCylinder(20, 50))
    _ajoint(e, "Axle", "Revolute", fr, tube, (0, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        first = p.load_document(e["doc"])
        s0 = grab("materials_missing")
        dlg = p.material_dialog()
        assert first is False and dlg is not None, p.status.text()
        dlg.all.setCurrentIndex(dlg.all.findData("Steel-Generic"))
        dlg.show()
        s1 = grab("materials_dialog", dlg)
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        assert p.apply_materials(dlg.result_element) is True, p.status.text()
        bb = _body_of(p, "Tube")
        R, r, h = 0.030, 0.020, 0.050
        m = 7900 * math.pi * (R * R - r * r) * h
        I = bb["inertia_kg_m2"]
        ok = (abs(bb["mass_kg"] / m - 1) < 1e-6 and abs(I["izz"] / (m * (R * R + r * r) / 2) - 1) < 1e-6
              and abs(I["ixx"] / (m * (3 * (R * R + r * r) + h * h) / 12) - 1) < 1e-6)
        from freecad_addon.gui import mbd_elements as ME

        dlg = ME.MaterialDialog(p, [tube])                     # 已有材料：直接开对话框改成自填密度
        dlg.combos[0].setCurrentIndex(dlg.combos[0].findData("custom"))
        dlg.dens[0].setText("2700")
        dlg._ok()
        assert p.apply_materials(dlg.result_element) is True, p.status.text()
        m2 = _body_of(p, "Tube")["mass_kg"]
        ok2 = abs(m2 / (m * 2700 / 7900) - 1) < 1e-6
        record("materials", ok and ok2, f"选钢：质量 {bb['mass_kg']:.9f} kg（手算 ρπ(R² − r²)h = {m:.9f}），I_z {I['izz']:.6e}（手算 {m * (R * R + r * r) / 2:.6e}），"
               f"I_x {I['ixx']:.6e}（手算 {m * (3 * (R * R + r * r) + h * h) / 12:.6e}）；自填 2700 kg/m³：{m2:.9f} kg（手算 {m * 2700 / 7900:.9f}）",
               [s0, s1])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def _density_part(e, name, shape, mass_kg):
    """零件按给定质量设自填密度（Adams 教程题给的是质量）"""
    from freecad_addon.fc import mbd_assembly as MA

    o = e["asm"].newObject("Part::Feature", name)
    o.Shape = shape
    o.ShapeMaterial = MA.material(density_kg_m3=mass_kg / (shape.Volume * 1e-9))
    return o


def check_adams_tutorial():
    """Adams 教程三题在问渠 CAD 界面里重做（对标 Adams 6.3，细则-0.7.6 第十三节 4）：MSC《Adams Tutorial Kit》第二版
    例 1 落石（1 kg 球、g 9810 mm/s²、1 s：手算 −4905 mm，Adams −4903）；例 2 斜面（100 lbm 木箱，μs 0.3、μd 0.25，g 32.2 ft/s²：
    15° / 16.8° / 20° 加速度手算 0 / −19.205 / −41.382 in/s²，Adams 0 / −19.19 / −41.35）；例 7 弹簧（187.224 kg 方块挂在
    K 5 N/mm 弹簧上，静平衡弹簧力手算 mg = 1836.0398 N，Adams 1836.04）"""
    import math

    import numpy as np
    import Part

    try:
        from freecad_addon.fc import mbd_assembly as MA
    except ImportError:
        return
    if not hasattr(MA, "material"):
        return
    shots = []
    # 例 1 落石：机架 + 自由落体的球
    e = _asm_env("adams1")
    fr = _abox(e, "Frame", (100, 100, 10), (-50, -50, -6000))
    _ground(e, fr)
    _density_part(e, "Stone", Part.makeSphere(50), 1.0)
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        p.g.setText("9.81")
        d = _solve(p, "dynamic", 1.0, 100, "-y")
        sid = _body_of(p, "Stone")["id"]
        y = d["bodies"][sid]["cm_mm"][-1][1] - d["bodies"][sid]["cm_mm"][0][1]
        p.slider.setValue(p.slider.maximum())
        shots.append(grab("adams_falling_stone"))
        ok1 = abs(y + 4905.0) < 1e-6 and abs(y + 4903.0) <= 2.0 + 1e-6
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    # 例 2 斜面：木箱沿斜面的移动副，带摩擦
    res2 = []
    g_ft = 32.2
    for th in (15, 16.8, 20):
        e = _asm_env("adams2")
        fr = _abox(e, "Frame", (400, 400, 10), (-200, -300, -200))
        _ground(e, fr)
        a, b, c = 12 * 25.4, 8 * 25.4, 4 * 25.4
        crate = _density_part(e, "Crate", Part.makeBox(a, b, c, App.Vector(-a / 2, -b / 2, -c / 2)), 100 * 0.45359237)
        r = math.radians(th)
        down = (-math.cos(r), -math.sin(r), 0.0)
        _ajoint(e, "Slide", "Slider", fr, crate, (0, 0, 0), down)
        e["doc"].recompute()
        p = open_panel()
        try:
            assert p.load_document(e["doc"]) is True, p.status.text()
            jid = next(j["id"] for j in p.model["joints"] if j["type"] == "translational")
            assert p.set_friction(jid, {"mu_static": 0.3, "mu_dynamic": 0.25, "stiction_speed": 0.1, "transition_speed": 1.0})
            p.g.setText(f"{g_ft * 0.3048:.10g}")
            d = _solve(p, "dynamic", 1.0, 200, "-y")
            cid = _body_of(p, "Crate")["id"]
            t = np.asarray(d["times_s"])
            P = np.asarray(d["bodies"][cid]["cm_mm"])
            sv = (P - P[0]) @ np.asarray(down)
            half = t >= 0.5
            a_in = -2 * np.polyfit(t[half], sv[half], 2)[0] / 25.4
            exact = 0.0 if math.tan(r) <= 0.3 else -g_ft * 12 * (math.sin(r) - 0.25 * math.cos(r))
            adams = {15: 0.0, 16.8: -19.19, 20: -41.35}[th]
            res2.append((th, float(a_in), exact, adams))
            if th == 20:
                p.slider.setValue(p.slider.maximum())
                shots.append(grab("adams_incline_20"))
        finally:
            p.close()
            App.closeDocument(e["doc"].Name)
    ok2 = all(abs(a - ex) < 2e-3 and abs(a - ad) <= max(2e-3 * abs(ad), 1e-6) + 2e-3 for _t, a, ex, ad in res2)
    # 例 7 弹簧静平衡：方块沿竖直导轨，弹簧挂在机架上
    e = _asm_env("adams7")
    fr = _abox(e, "Frame", (100, 100, 10), (-50, -50, 700))
    _ground(e, fr)
    blk = _density_part(e, "Block", Part.makeBox(400, 400, 400, App.Vector(-200, -200, -200)), 187.224)
    _ajoint(e, "Guide", "Slider", fr, blk, (0, 0, 0), (0, 1, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bid = _body_of(p, "Block")["id"]
        assert p.add_element({"id": "spring", "type": "spring_damper", "body_i": "ground", "point_i_mm": [0, 500, 0], "body_j": bid,
                              "point_j_mm": [0, 0, 0], "stiffness_n_per_mm": 5.0, "damping_n_s_per_mm": 0.05,
                              "free_length_mm": 500.0, "preload_n": 0.0}), p.status.text()
        p.g.setText("9.80665")
        d = _solve(p, "static", 1, 1, "-y")
        f = d["force_elements"]["spring"]["force_n"][-1]
        F7 = math.sqrt(sum(x * x for x in f))
        shots.append(grab("adams_spring"))
        ok3 = abs(F7 - 187.224 * 9.80665) < 1e-6 * F7 and abs(F7 - 1836.04) <= 0.005
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    record("adams_tutorial", ok1 and ok2 and ok3,
           f"例 1 落石 1 s 位移 {y:.6f} mm（手算 −4905，Adams −4903）；例 2 斜面 "
           + "、".join(f"{t:g}° {a:.3f}（手算 {ex:.3f}，Adams {ad:g}）" for t, a, ex, ad in res2)
           + f" in/s²；例 7 弹簧力 {F7:.4f} N（手算 mg = {187.224 * 9.80665:.4f}，Adams 1836.04）", shots)


def check_flex_beam():
    """柔性体对解析解（对标 Adams 5.1，细则-0.7.6 第十三节 5）：6061-T6 铝杆 400 × 10 × 10 mm，一端用固定副焊在机架上，
    界面“按柔性体算”选 6061-T6（CalculiX 模态缩减），先静平衡再线性化：前三阶弯曲频率对欧拉–伯努利悬臂梁
    f = (βL)²/(2πL²)·√(EI/(ρA))，βL = 1.8751、4.6941、7.8548（两个弯曲方向各一组，取每组）"""
    import math

    try:
        from analysis.common.solvers import find_ccx
    except ImportError:
        return
    if find_ccx() is None:
        record("flex_beam", False, "没有 CalculiX，不能算柔性体", [])
        return
    L, a = 400.0, 10.0
    e = _asm_env("flexbeam")
    fr = _abox(e, "Frame", (20, 60, 60), (-20, -30, -30))
    _ground(e, fr)
    bar = _abox(e, "Bar", (L, a, a), (0, -a / 2, -a / 2))
    _ajoint(e, "Weld", "Fixed", fr, bar, (0, 0, 0), (1, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bid = _body_of(p, "Bar")["id"]
        assert p.set_flex(bid, "6061-T6"), "柔性零件表里没有 6061-T6"
        p.kind.setCurrentIndex(p.kind.findData("static_then_linear"))
        p.gravity.setCurrentIndex(p.gravity.findData("none"))
        assert p.compute() is True, p.status.text()
        pump(lambda: not p.busy, 900)
        assert p.data is not None, p.status.text()
        freqs = sorted(m["frequency_hz"] for m in p.data["linear"]["modes"] if m["frequency_hz"] > 1e-3)
        E, rho = 68900e6, 2700.0
        I, A = (a * 1e-3) ** 4 / 12, (a * 1e-3) ** 2
        base = math.sqrt(E * I / (rho * A)) / (2 * math.pi * (L * 1e-3) ** 2)
        hand = [bl * bl * base for bl in (1.8751, 4.6941, 7.8548)]
        got = [freqs[0], freqs[2], freqs[4]] if len(freqs) >= 6 else freqs[:3]
        errs = [g / h - 1 for g, h in zip(got, hand, strict=False)]
        shot = grab("flex_beam_modes")
        ok = len(errs) == 3 and all(abs(x) < 0.01 for x in errs)
        record("flex_beam", ok, "悬臂梁前三阶（每阶两个方向取一个）"
               + "、".join(f"{g:.2f} Hz（欧拉–伯努利 {h:.2f}，差 {100 * x:+.2f} %）" for g, h, x in zip(got, hand, errs, strict=False))
               + f"；全部频率 {[round(f, 2) for f in freqs[:8]]}", [shot])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_report_adams():
    """报告对齐 Adams 后处理报告（对标 Adams 3.12，细则-0.7.6 第十三节 3）：钢块摆（转动副 + 弹簧）算完点“写计算报告”：
    有模型摘要、构件惯量、力元、测量量统计、动画截图三张；统计表“运动副反力”的最大 / 最小 / 均方根逐个对结果文件重算"""
    import json
    import tempfile
    from pathlib import Path

    import numpy as np

    try:
        from assist.mbd_report import stat_rows  # noqa: F401
        from docx import Document
    except ImportError:
        return
    e = _asm_env("report")
    fr = _abox(e, "Frame", (100, 20, 100), (-50, -40, -50))
    _ground(e, fr)
    _abox(e, "Block", (40, 40, 40), (-20, -20, -20))
    _ajoint(e, "Pin", "Revolute", fr, e["asm"].getObject("Block"), (0, 0, 0), (0, 1, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bid = _body_of(p, "Block")["id"]
        jid = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute")
        assert p.add_element({"id": "k1", "type": "spring_damper", "body_i": "ground", "point_i_mm": [100, 0, 20], "body_j": bid,
                              "point_j_mm": [20, 0, 20], "stiffness_n_per_mm": 0.5, "damping_n_s_per_mm": 0.0,
                              "free_length_mm": 60.0, "preload_n": 0.0}), p.status.text()
        _solve(p, "dynamic", 0.2, 40, "none")
        out = Path(tempfile.mkdtemp(prefix="wq_rep_"))
        got = p.write_report(out, use_ai=False)
        assert got is not None, p.status.text()
        dx = Document(str(got["docx"]))
        text = "\n".join(x.text for x in dx.paragraphs)
        tables = [[[c.text for c in r.cells] for r in t.rows] for t in dx.tables]
        heads = ("Model summary", "Part inertia", "Force elements", "Measure statistics", "Animation snapshots") \
            if "Model summary" in text else ("模型摘要", "构件惯量", "力元", "测量量统计", "动画截图")
        have = [h for h in heads if h.lower() in text.lower()]
        data = json.loads((out / "result.json").read_text(encoding="utf-8"))
        f = np.linalg.norm(np.asarray(data["joints"][jid]["force_n"]), axis=1)
        stat = next(t for t in tables if len(t[0]) == 5 and t[0][0] in ("量", "Quantity"))
        row = next(r for r in stat if jid in r[0] and ("反力" in r[0] or "reaction force" in r[0]) and "矩" not in r[0]
                   and "torque" not in r[0])
        vals = [float(c.split()[0]) for c in row[1:4]]
        hand = [float(f.max()), float(f.min()), float(np.sqrt(np.mean(f * f)))]
        shots = sorted((out / "snapshots").glob("*.png"))
        ok = len(have) == 5 and len(shots) == 3 and all(abs(a - b) <= 1e-3 * max(abs(b), 1e-9) for a, b in zip(vals, hand, strict=True))
        record("report_adams", ok, f"报告栏目 {len(have)}/5（{'、'.join(have)}），动画截图 {len(shots)} 张；运动副反力 最大 / 最小 / 均方根 "
               + " / ".join(f"{a:g}" for a in vals) + "（按结果文件重算 " + " / ".join(f"{b:.6g}" for b in hand) + "）",
               [grab("report_view")])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_iftomm():
    """IFToMM 多体基准库两题在界面里搭、算（对标 Adams 6.2，细则-0.7.6 第十三节 6），对库里公开的参考解（L. Tagliapietra 的 results.txt）：
    矩形 Bricard 机构（6 杆 6 转动副，过约束，从静止落下 10 s，P2 坐标）；双四杆机构（10 s 内多次过奇异位形，点 1 的 x）"""
    import math

    import numpy as np
    import Part

    try:
        from analysis.mbd.benchmarks import iftomm as B
        from freecad_addon.fc import mbd_assembly as MA
    except ImportError:
        return
    shots = []
    # ---- Bricard：杆 k 从 P_k 到 P_{k+1}，P5 → P0 是机架
    e = _asm_env("bricard")
    P = [np.asarray(p, float) * 1000 for p in B.BRICARD_P]

    def rod(name, a, b, half):
        lo, hi = np.minimum(a, b) - half, np.maximum(a, b) + half
        ax = int(np.argmax(np.abs(b - a)))
        lo[ax], hi[ax] = min(a[ax], b[ax]), max(a[ax], b[ax])
        o = e["asm"].newObject("Part::Feature", name)
        o.Shape = Part.makeBox(*(hi - lo), App.Vector(*lo))
        return o

    links = []
    for k in range(5):
        o = rod(f"L{k}", P[k], P[k + 1], 50.0)
        o.ShapeMaterial = MA.material(density_kg_m3=1.0 / (o.Shape.Volume * 1e-9))
        links.append(o)
    fr = rod("Frame", P[5], P[0], 50.0)
    fr.ShapeMaterial = e["mat"]
    _ground(e, fr)
    chain = [fr] + links + [fr]
    for k in range(6):
        _ajoint(e, f"J{k}", "Revolute", chain[k], chain[k + 1], tuple(P[k]), B.BRICARD_AXES[k])
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        p.g.setText("9.81")
        p.rtol.setText("1e-10")
        p.atol.setText("1e-12")
        d = _solve(p, "dynamic", 10, 1000, "-y")
        bid = _body_of(p, "L1")["id"]
        errs = {}
        for t, ref in B.BRICARD_REF.items():
            k = int(np.argmin(np.abs(np.asarray(d["times_s"]) - t)))
            q = B.body_point(d, p.model, bid, P[2], k) / 1000
            errs[t] = float(np.max(np.abs(q - np.asarray(ref))))
        p.slider.setValue(p.slider.maximum() // 10)
        shots.append(grab("iftomm_bricard"))
        ok1 = max(errs.values()) < 1e-4 and p.data.get("dof") == 1
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    # ---- 双四杆：细杆 1 × 1 mm 截面，转动轴 y，左曲柄初速 1 rad/s
    e = _asm_env("dfourbar")
    fr = _abox(e, "Frame", (2200, 50, 20), (-100, -25, -30))
    _ground(e, fr)

    def thin(name, a, b):
        o = e["asm"].newObject("Part::Feature", name)
        a, b = np.asarray(a, float), np.asarray(b, float)
        lo = np.minimum(a, b) - 0.5
        hi = np.maximum(a, b) + 0.5
        ax = int(np.argmax(np.abs(b - a)))
        lo[ax], hi[ax] = min(a[ax], b[ax]), max(a[ax], b[ax])
        o.Shape = Part.makeBox(*(hi - lo), App.Vector(*lo))
        o.ShapeMaterial = MA.material(density_kg_m3=1.0 / (o.Shape.Volume * 1e-9))
        return o

    c1, c2, c3 = thin("C1", (0, 0, 0), (0, 0, 1000)), thin("C2", (1000, 0, 0), (1000, 0, 1000)), thin("C3", (2000, 0, 0), (2000, 0, 1000))
    k1, k2 = thin("K1", (0, 0, 1000), (1000, 0, 1000)), thin("K2", (1000, 0, 1000), (2000, 0, 1000))
    for name, a, b, at in (("A", fr, c1, (0, 0, 0)), ("B", fr, c2, (1000, 0, 0)), ("C", fr, c3, (2000, 0, 0)),
                           ("P1", c1, k1, (0, 0, 1000)), ("P2a", k1, c2, (1000, 0, 1000)), ("P2b", c2, k2, (1000, 0, 1000)),
                           ("P3", k2, c3, (2000, 0, 1000))):
        _ajoint(e, name, "Revolute", a, b, at, (0, 1, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        ja = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and j["point_mm"] == [0.0, 0.0, 0.0]
                  and "ground" in (j["body_i"], j["body_j"]))
        jtype = next(j for j in p.model["joints"] if j["id"] == ja)
        sign = 1.0 if jtype["body_i"] == "ground" else -1.0
        ay = jtype["axis"][1]
        assert p.set_drive(ja, "initial", f"{sign * ay * math.degrees(1.0):.12g}"), "驱动表里没有“给初速度”"
        p.g.setText("9.81")
        p.rtol.setText("1e-10")
        p.atol.setText("1e-12")
        d = _solve(p, "dynamic", 10, 1000, "-z")
        bid = _body_of(p, "C1")["id"]
        errs2 = {}
        for t, ref in B.DOUBLE_FOUR_BAR_REF.items():
            k = int(np.argmin(np.abs(np.asarray(d["times_s"]) - t)))
            errs2[t] = abs(float(B.body_point(d, p.model, bid, [0, 0, 1000], k)[0]) / 1000 - ref)
        p.slider.setValue(p.slider.maximum() // 10)
        shots.append(grab("iftomm_double_four_bar"))
        ok2 = max(errs2.values()) < 1e-4
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    record("iftomm", ok1 and ok2, "Bricard（过约束，自由度 1）P2 与参考解最大差 "
           + "、".join(f"t={t:g} s {v:.1e} m" for t, v in errs.items())
           + "；双四杆点 1 x 与参考解差 " + "、".join(f"t={t:g} s {v:.1e} m" for t, v in errs2.items()), shots)


def check_controller():
    """控制器进界面（对标 Adams 5.2，细则-0.7.6 第十三节 7）：钢盘（R 60、厚 20 mm）绕竖轴，界面“加控制器…”：
    PID 控到 30°（ωn = 2π·2 Hz、ζ = 0.3）：超调手算 exp(−ζπ/√(1 − ζ²)) = 37.23 %、峰值时刻 π/(ωn√(1 − ζ²))，整条曲线对二阶阶跃响应；
    状态空间纯增益 D = −0.01 N·m/° + 外加 0.5 N·m：静平衡 50°"""
    import math

    import numpy as np
    import Part

    try:
        from freecad_addon.gui import mbd_elements as ME
    except ImportError:
        return
    if not hasattr(ME, "ControllerDialog"):
        return
    res = []
    shots = []
    for case in ("pid", "ss"):
        e = _asm_env(f"ctrl_{case}")
        fr = _abox(e, "Frame", (200, 200, 10), (-100, -100, -40))
        _ground(e, fr)
        disk = e["asm"].newObject("Part::Feature", "Disk")
        disk.Shape = Part.makeCylinder(60, 20, App.Vector(0, 0, -10))
        disk.ShapeMaterial = e["mat"]
        _ajoint(e, "Spindle", "Revolute", fr, disk, (0, 0, 0), (0, 0, 1))
        e["doc"].recompute()
        p = open_panel()
        try:
            assert p.load_document(e["doc"]) is True, p.status.text()
            jid = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute")
            bb = _body_of(p, "Disk")
            joints, measures = ME.controller_choices()
            dlg = ME.ControllerDialog(p, f"c_{case}", joints, measures)
            if case == "pid":
                J = bb["inertia_kg_m2"]["izz"]
                wn, z = 2 * math.pi * 2, 0.3
                dlg.p_sp.setText("30")
                dlg.p_k["kp"].setText(repr(wn * wn * J * math.pi / 180))
                dlg.p_k["kd"].setText(repr(2 * z * wn * J * math.pi / 180))
            else:
                dlg.kind.setCurrentIndex(dlg.kind.findData("state_space"))
                for lw, name in ((dlg.s_in, f"angle_{jid}"), (dlg.s_out, jid)):
                    for i in range(lw.count()):
                        if lw.item(i).text() == name:
                            lw.item(i).setCheckState(ME.QtCore.Qt.Checked)
                dlg.s_m["D"].setText("-0.01")
            dlg.show()
            shots.append(grab(f"controller_{case}_dialog", dlg))
            dlg._ok()
            assert dlg.result_element, dlg.err.text()
            assert p.add_element(dlg.result_element), p.status.text()
            if case == "pid":
                d = _solve(p, "dynamic", 1.0, 4000, "none")
                th = np.asarray(d["measures"][f"angle_{jid}"]["values"])
                t = np.asarray(d["times_s"])
                wd = wn * math.sqrt(1 - z * z)
                ref = 30 * (1 - np.exp(-z * wn * t) * (np.cos(wd * t) + z / math.sqrt(1 - z * z) * np.sin(wd * t)))
                k = int(np.argmax(th))
                over = th[k] / 30 - 1
                res.append(("pid", float(np.max(np.abs(th - ref))), over, float(t[k]), math.pi / wd))
                p.slider.setValue(k)
                shots.append(grab("controller_pid"))
            else:
                assert p.add_element({"id": "T1", "type": "torque", "body": bb["id"], "frame": "ground", "tx_n_m": 0.0, "ty_n_m": 0.0,
                                      "tz_n_m": 0.5, "point_mm": [0, 0, 0]})
                d = _solve(p, "static", 1, 1, "none")
                res.append(("ss", float(d["measures"][f"angle_{jid}"]["values"][-1])))
        finally:
            p.close()
            App.closeDocument(e["doc"].Name)
    _c, dmax, over, tp, tp_hand = res[0]
    over_hand = math.exp(-0.3 * math.pi / math.sqrt(1 - 0.09))
    ok = dmax < 3e-3 and abs(over - over_hand) < 1e-4 and abs(tp - tp_hand) < 5e-4 and abs(res[1][1] - 50.0) < 50e-6
    record("controller", ok, f"PID：超调 {100 * over:.3f} %（手算 {100 * over_hand:.3f} %），峰值时刻 {tp:.4f} s（手算 {tp_hand:.4f}），"
           f"整条曲线与二阶阶跃响应最大差 {dmax:.1e}°；状态空间纯增益静平衡 {res[1][1]:.6f}°（手算 0.5 / 0.01 = 50）", shots)


def check_gear_mesh():
    """齿轮啮合刚度（对标 Adams 5.3 Machinery，细则-0.7.6 第十四节 1）：A 节圆半径 50 mm、B 100 mm（模数 2，50 / 100 齿），
    传动表“啮合…”。① 常值 k = 4e5 N/mm，A 锁住、B 加 20 N·m 静平衡：B 转角 Δθ = T/(k·r_b2²)、啮合法向力 = T/r_b2；
    ② 时变刚度（齿宽 20 mm 按 ISO 6336 估 k₁ = 280000 N/mm），A 匀速 60 rpm：啮合刚度频谱主峰 = 齿数 × 转速 / 60 = 50 Hz"""
    import numpy as np

    from analysis.mbd import assembly as A

    if not hasattr(A, "apply_gear_meshes"):
        return
    e = _asm_env("gear_mesh")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -60, -5))
    _ground(e, fr)
    a = _abox(e, "A", (60, 60, 20), (-30, -30, 0))
    b = _abox(e, "B", (160, 160, 20), (70, -80, 0))
    _ajoint(e, "RA", "Revolute", fr, a, (0, 0, 0))
    _ajoint(e, "RB", "Revolute", fr, b, (150, 0, 0))
    gj = _ajoint(e, "G1", "Gears", a, b, (0, 0, 0), at2=(150, 0, 0))
    gj.Distance, gj.Distance2 = 50, 100
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bodies = {x["id"]: x.get("source", "") for x in p.model["bodies"]}
        bid = next(k for k, v in bodies.items() if "FreeCAD B" in v)
        ra = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and "FreeCAD A" in bodies.get(j["body_j"], ""))
        rb = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and j["body_j"] == bid)
        dlg = p.mesh_dialog("G1")
        dlg.m.setText("2")
        dlg.k.setText("400000")
        dlg.show()
        s1 = grab("gear_mesh_dialog", dlg)
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        assert p.set_gear_mesh("G1", dlg.result_element["mesh"])
        assert p.add_element({"id": "load", "type": "torque", "body": bid, "point_mm": [150, 0, 20], "frame": "ground",
                              "tx_n_m": 0.0, "ty_n_m": 0.0, "tz_n_m": 20.0}), p.status.text()
        assert p.set_drive(ra, "function", "0"), p.status.text()
        d = _solve(p, "static", 1, 10)
        rb2 = 0.100 * math.cos(math.radians(20))
        ang = abs(d["measures"][f"angle_{rb}"]["values"][-1])
        want = math.degrees(20.0 / (4e8 * rb2 ** 2))
        fn = d["contacts"]["G1"]["normal_force_n"][-1]
        ok1 = abs(ang - want) < 1e-6 * want and abs(fn - 20.0 / rb2) < 1e-6 * 20.0 / rb2
        # ② 时变刚度：先按 ISO 6336 估 k₁（齿宽 20 mm）对手算；动态题刚度改填 2000 N/mm（真实刚度下啮合固有频率几千 Hz，
        #    1 s 仿真要算十来分钟），A 匀速 60 rpm：啮合刚度按单 / 双齿交替，频谱主峰 = 齿数 × 转速 / 60 = 50 Hz
        dlg = p.mesh_dialog("G1")
        dlg.m.setText("2")
        dlg.law.setCurrentIndex(dlg.law.findData("time_varying"))
        dlg.b.setText("20")
        dlg._estimate()
        k1 = float(dlg.k.text())
        dlg.k.setText("2000")
        dlg.cd.setText("1")
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        assert p.set_gear_mesh("G1", dlg.result_element["mesh"])
        assert p.set_drive(ra, "speed", 60), p.status.text()
        d = _solve(p, "dynamic", 0.5, 1000)
        t = np.asarray(d["times_s"])
        kk = np.asarray(d["contacts"]["G1"]["mesh_stiffness_n_per_mm"])
        late = t >= 0.1
        if late.sum() < 100:
            raise AssertionError(f"时变刚度动力学没算完：到 {t[-1]:.4g} s，{p.status.text()}")
        x = kk[late] - kk[late].mean()
        spec = np.abs(np.fft.rfft(x))
        freqs = np.fft.rfftfreq(len(x), t[1] - t[0])
        peak = float(freqs[1:][np.argmax(spec[1:])])
        pairs = sorted(set(d["contacts"]["G1"].get("teeth_in_contact", [])))      # 0 = 起步冲击时短暂脱开
        ok2 = abs(peak - 50.0) <= (freqs[1] - freqs[0]) / 2 + 1e-9 and abs(k1 - 2.8e5) < 1e-6 * 2.8e5 and {1, 2} <= set(pairs)
        s2 = grab("gear_mesh_dynamic")
        record("gear_mesh", ok1 and ok2,
               f"常值 4e5 N/mm 静载 20 N·m：B 转角 {ang:.9f}°（手算 T/(k·r_b2²) = {want:.9f}°），啮合法向力 {fn:.6f} N（手算 T/r_b2 = {20 / rb2:.6f}）；"
               f"时变刚度：ISO 6336 估 k₁ = {k1:.6g} N/mm（手算 14 × 20 × 1000 = 280000）；A 60 rpm 时啮合刚度频谱主峰 {peak:.3f} Hz（手算 齿数 × 转速 / 60 = 50），接触齿对 {pairs}",
               [s1, s2])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_motor():
    """电机（对标 Adams 5.3 Machinery，细则-0.7.6 第十四节 5）：钢飞轮 100 × 100 × 20 mm 装在机架的转动副上，面板“加电机…”。
    ① 直流电机堵转 0.5 N·m、空载 3000 rpm：ω(t) = ω0(1 − e^{−t/τ})，τ = J·ω0/Ts；
    ② 零件库真实伺服电机（安川 SGM7J-01A：峰值 1.11 N·m、最高 6000 rpm）经 50:1、效率 0.8：恒加速度 N·η·T_peak/J"""
    import numpy as np

    try:
        from analysis.mbd.dae import machinery as MACH
    except ImportError:
        return
    e = _asm_env("motor")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, -30))
    _ground(e, fr)
    fly = _abox(e, "Fly", (100, 100, 20), (-50, -50, 0))
    _ajoint(e, "R", "Revolute", fr, fly, (0, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        jid = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute")
        J = _body_of(p, "Fly")["inertia_kg_m2"]["izz"]
        dlg = p.motor_dialog()
        dlg.law.setCurrentIndex(dlg.law.findData("dc"))
        dlg.ts.setText("0.5")
        dlg.n0.setText("3000")
        dlg.show()
        s1 = grab("motor_dialog", dlg)
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        assert p.add_element(dlg.result_element), p.status.text()
        mid = dlg.result_element["id"]
        w0 = 3000 * 2 * math.pi / 60
        tau = J * w0 / 0.5
        d = _solve(p, "dynamic", round(2 * tau, 6), 40)
        t = np.asarray(d["times_s"])
        w = np.abs(np.radians(d["measures"][f"speed_{jid}"]["values"]))
        err1 = float(np.max(np.abs(w - w0 * (1 - np.exp(-t / tau)))) / w0)
        # ② 零件库伺服电机（直流电机去掉“参加计算”）
        for o in e["doc"].Objects:
            if getattr(o, "ElementId", None) == mid:
                o.Active = False
        dlg = p.motor_dialog()
        k = next((i for i in range(dlg.part.count()) if "SGM7J-01A" in dlg.part.itemText(i)), -1)
        assert k > 0, [dlg.part.itemText(i) for i in range(dlg.part.count())]
        dlg.part.setCurrentIndex(k)
        dlg.ratio.setText("50")
        dlg.eff.setText("0.8")
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        sv = dict(dlg.result_element, id="servo")
        assert p.add_element(sv), p.status.text()
        a = 50 * 0.8 * sv["peak_torque_n_m"] / J
        t_lim = (1 - MACH.ENVELOPE_RAMP) * sv["max_speed_rpm"] * 2 * math.pi / 60 / 50 / a
        d = _solve(p, "dynamic", round(0.5 * t_lim, 6), 20)
        t = np.asarray(d["times_s"])
        w = np.abs(np.radians(d["measures"][f"speed_{jid}"]["values"]))
        err2 = float(np.max(np.abs(w - a * t)) / (a * t[-1]))
        s2 = grab("motor_curves")
        ok = err1 < 1e-6 and err2 < 1e-6 and "sgm7j-01a" in sv.get("part", "") and sv["peak_torque_n_m"] == 1.11
        record("motor", ok, f"直流电机起动：转速与 ω0(1 − e^(−t/τ)) 最大相对差 {err1:.2e}（τ = Jω0/Ts = {tau:.6g} s）；"
               f"零件库 {sv.get('part')}（峰值 {sv['peak_torque_n_m']:g} N·m、最高 {sv['max_speed_rpm']:g} rpm）经 50:1、效率 0.8："
               f"转速与恒加速度 N·η·T_peak/J = {a:.6g} rad/s² 最大相对差 {err2:.2e}", [s1, s2])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_bearing():
    """滚动轴承（对标 Adams 5.3 Machinery，细则-0.7.6 第十四节 4）：面板“加轴承…”。
    ① 零件库真实轴承 NSK 6000（C = 5050 N）装在飞轮的转动副上，1000 rpm、径向 1000 N：L10 = (C/P)³ × 10⁶ 转、L10h = L10/60000；
    ② 弹性支承（选轴上一点）：径向 F = k·δ^1.5，k = 30000 N/mm^1.5，静载 500 N：δ = (W/k)^(1/1.5)"""
    try:
        from freecad_addon.gui import mbd_elements as ME
    except ImportError:
        return
    if not hasattr(ME, "BearingDialog"):
        return
    shots, notes, ok = [], [], True
    e = _asm_env("bearing_joint")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, -30))
    _ground(e, fr)
    fly = _abox(e, "Fly", (100, 100, 20), (-50, -50, 0))
    _ajoint(e, "R", "Revolute", fr, fly, (0, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        jid = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute")
        bid = _body_of(p, "Fly")["id"]
        dlg = p.bearing_dialog()
        k = next((i for i in range(dlg.part.count()) if "6000" in dlg.part.itemText(i) and "NSK" in dlg.part.itemText(i)), -1)
        assert k > 0, [dlg.part.itemText(i) for i in range(dlg.part.count())]
        dlg.part.setCurrentIndex(k)
        dlg.show()
        shots.append(grab("bearing_dialog", dlg))
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        b = dlg.result_element
        assert p.add_element(b), p.status.text()
        assert p.add_element({"id": "W", "type": "force", "body": bid, "point_mm": [0, 0, 0], "frame": "ground",
                              "fx_n": 0.0, "fy_n": 1000.0, "fz_n": 0.0}), p.status.text()
        assert p.set_drive(jid, "speed", 1000), p.status.text()
        d = _solve(p, "kinematic", 0.06, 60)
        life = d["machinery"][b["id"]]["life"]
        want = (b["dynamic_load_rating_n"] / 1000.0) ** 3 * 1e6
        ok &= b["dynamic_load_rating_n"] == 5050 and life["status"] == "ok" and abs(life["l10_rev"] - want) < 1e-9 * want \
            and abs(life["l10_h"] - want / 60000) < 1e-9 * want / 60000 and "L10" in p.status.text()
        notes.append(f"{b.get('part')}（C = {b['dynamic_load_rating_n']:g} N）1000 rpm、径向 1000 N：L10 {life.get('l10_rev', 0):.6g} 转"
                     f"（手算 (C/P)³×10⁶ = {want:.6g}），{life.get('l10_h', 0):.6g} h（手算 {want / 60000:.6g}）")
        shots.append(grab("bearing_life"))
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    # ② 弹性支承
    e = _asm_env("bearing_elastic")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -5, -60))
    _ground(e, fr)
    sh = _abox(e, "Shaft", (20, 20, 100), (-10, -10, -50))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bid = _body_of(p, "Shaft")["id"]
        c = _body_of(p, "Shaft")["cm_mm"]
        dlg = p.bearing_dialog({"name": "Shaft", "body": bid, "point_mm": list(c)})
        dlg.mode.setCurrentIndex(dlg.mode.findData("elastic"))
        dlg.C.setText("5050")
        dlg.kr.setText("30000")
        dlg.n.setText("1.5")
        dlg.ka.setText("10000")
        dlg.kt.setText("100")
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        assert p.add_element(dlg.result_element), p.status.text()
        assert p.add_element({"id": "stop", "type": "rotational_spring_damper", "body_i": "ground", "body_j": bid, "axis": [0, 0, 1],
                              "point_mm": list(c), "stiffness_n_m_per_deg": 1.0}), p.status.text()
        assert p.add_element({"id": "W", "type": "force", "body": bid, "point_mm": list(c), "frame": "ground",
                              "fx_n": 500.0, "fy_n": 0.0, "fz_n": 0.0}), p.status.text()
        d = _solve(p, "static", 1, 10)
        dx = d["bodies"][bid]["cm_mm"][-1][0] - c[0]
        want = (500 / 30000) ** (1 / 1.5)
        ok &= abs(dx - want) < 1e-6 * want
        notes.append(f"弹性支承 k = 30000 N/mm^1.5、静载 500 N：径向变形 {dx:.9f} mm（手算 (W/k)^(1/1.5) = {want:.9f}）")
        shots.append(grab("bearing_elastic"))
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    record("bearing", ok, "；".join(notes), shots)


def check_belt():
    """皮带（对标 Adams 5.3 Machinery，细则-0.7.6 第十四节 2）：两个带轮 r = 50 mm、中心距 300 mm，F0 = 200 N、每段 k = 500 N/mm、μ = 0.3，
    面板“加皮带…”。① 主动轮锁住、从动轮负载 5 N·m 静平衡：紧边 − 松边 = T/r = 100 N、紧边 + 松边 = 2F0；
    ② 负载 12 N·m 超过打滑极限 T_slip = 2F0(e^{μπ}−1)/(e^{μπ}+1)·r：从动轮以 α = (T − T_slip)/J 加速"""
    import numpy as np

    try:
        from freecad_addon.gui import mbd_elements as ME
    except ImportError:
        return
    if not hasattr(ME, "BeltDialog"):
        return
    e = _asm_env("belt")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -60, -30))
    _ground(e, fr)
    a = _abox(e, "A", (60, 60, 10), (-30, -30, 0))
    b = _abox(e, "B", (160, 160, 20), (220, -80, 0))          # 从动轮重一些：打滑后转得慢，输出点够密
    _ajoint(e, "RA", "Revolute", fr, a, (0, 0, 0))
    _ajoint(e, "RB", "Revolute", fr, b, (300, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bodies = {x["id"]: x.get("source", "") for x in p.model["bodies"]}
        bid = next(k for k, v in bodies.items() if "FreeCAD B" in v)
        ra = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and "FreeCAD A" in bodies.get(j["body_j"], ""))
        rb = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and j["body_j"] == bid)
        J = _body_of(p, "B")["inertia_kg_m2"]["izz"]
        dlg = p.belt_dialog()
        dlg.ji.setCurrentIndex(dlg.ji.findData(ra))
        dlg.jj.setCurrentIndex(dlg.jj.findData(rb))
        dlg.ri.setText("50")
        dlg.rj.setText("50")
        dlg.cd.setText("0.05")
        dlg.show()
        s1 = grab("belt_dialog", dlg)
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        be = dlg.result_element
        assert p.add_element(be), p.status.text()
        assert p.add_element({"id": "load", "type": "torque", "body": bid, "point_mm": [300, 0, 10], "frame": "ground",
                              "tx_n_m": 0.0, "ty_n_m": 0.0, "tz_n_m": 5.0}), p.status.text()
        assert p.set_drive(ra, "function", "0"), p.status.text()
        d = _solve(p, "static", 1, 10)
        mc = d["machinery"][be["id"]]
        diff, tot = mc["tight_n"][-1] - mc["slack_n"][-1], mc["tight_n"][-1] + mc["slack_n"][-1]
        ok1 = abs(diff - 100) < 1e-6 * 100 and abs(tot - 400) < 1e-6 * 400
        # ② 打滑
        for o in e["doc"].Objects:
            if getattr(o, "ElementId", None) == "load":
                o.Active = False
        assert p.add_element({"id": "load2", "type": "torque", "body": bid, "point_mm": [300, 0, 10], "frame": "ground",
                              "tx_n_m": 0.0, "ty_n_m": 0.0, "tz_n_m": 12.0}), p.status.text()
        d = _solve(p, "dynamic", 0.2, 40)
        t = np.asarray(d["times_s"])
        w = np.radians(d["measures"][f"speed_{rb}"]["values"])
        late = t >= 0.1
        if late.sum() < 5:
            raise AssertionError(f"打滑动力学没算完：到 {t[-1]:.4g} s，{p.status.text()}")
        alpha = abs(float(np.polyfit(t[late], w[late], 1)[0]))
        ee = math.exp(0.3 * math.pi)
        t_slip = 2 * 200 * (ee - 1) / (ee + 1) * 0.05
        want = (12 - t_slip) / J
        ok2 = abs(alpha - want) < 1e-3 * want and ("打滑" in p.status.text() or "slip" in p.status.text())
        s2 = grab("belt_slip")
        record("belt", ok1 and ok2, f"静载 5 N·m：紧边 − 松边 {diff:.6f} N（手算 T/r = 100），紧边 + 松边 {tot:.6f} N（手算 2F0 = 400）；"
               f"负载 12 N·m（打滑极限 {t_slip:.6f} N·m）：从动轮角加速度 {alpha:.6g} rad/s²（手算 (T − T_slip)/J = {want:.6g}）", [s1, s2])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_chain():
    """滚子链（对标 Adams 5.3 Machinery，细则-0.7.6 第十四节 3）：11 / 22 齿、节距 12.7 mm，面板“加链…”，主动链轮 60 rpm：
    链速最大 ωR、最小 ωR·cos(π/11)，R = p / (2 sin(π/11))（多边形效应）"""
    import numpy as np

    try:
        from freecad_addon.gui import mbd_elements as ME
    except ImportError:
        return
    if not hasattr(ME, "ChainDialog"):
        return
    e = _asm_env("chain")
    fr = _abox(e, "Frame", (10, 10, 10), (-5, -60, -30))
    _ground(e, fr)
    a = _abox(e, "A", (60, 60, 10), (-30, -30, 0))
    b = _abox(e, "B", (160, 160, 20), (220, -80, 0))
    _ajoint(e, "RA", "Revolute", fr, a, (0, 0, 0))
    _ajoint(e, "RB", "Revolute", fr, b, (300, 0, 0))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bodies = {x["id"]: x.get("source", "") for x in p.model["bodies"]}
        bid = next(k for k, v in bodies.items() if "FreeCAD B" in v)
        ra = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and "FreeCAD A" in bodies.get(j["body_j"], ""))
        rb = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and j["body_j"] == bid)
        dlg = p.chain_dialog()
        dlg.ji.setCurrentIndex(dlg.ji.findData(ra))
        dlg.jj.setCurrentIndex(dlg.jj.findData(rb))
        dlg.zi.setText("11")
        dlg.zj.setText("22")
        dlg.show()
        s1 = grab("chain_dialog", dlg)
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        ce = dlg.result_element
        assert p.add_element(ce), p.status.text()
        assert p.set_drive(ra, "speed", 60), p.status.text()
        d = _solve(p, "dynamic", 1, 1000)
        v = np.asarray(d["machinery"][ce["id"]]["chain_speed_mm_s"])
        R1 = 12.7 / (2 * math.sin(math.pi / 11))
        w = 2 * math.pi
        vmax, vmin = w * R1, w * R1 * math.cos(math.pi / 11)
        ok = abs(v.max() - vmax) < 1e-3 * vmax and abs(v.min() - vmin) < 1e-3 * vmax
        s2 = grab("chain_speed")
        record("chain", ok, f"11 齿主动链轮 60 rpm：链速最大 {v.max():.4f} mm/s（手算 ωR = {vmax:.4f}），最小 {v.min():.4f} mm/s"
               f"（手算 ωR·cos(π/11) = {vmin:.4f}），波动 {1 - v.min() / v.max():.5f}（手算 1 − cos(π/11) = {1 - math.cos(math.pi / 11):.5f}）",
               [s1, s2])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_cable():
    """绳索与滑轮（对标 Adams 5.3 Machinery，细则-0.7.6 第十四节 6）：钢块沿竖直移动副，两股竖直绳吊着（n = 2），
    面板“加绳索…”（按顺序选 4 个点），EA = 2e5 N：静平衡每股拉力 W/2，钢块下降 W·L0/(4EA)"""
    try:
        from freecad_addon.gui import mbd_elements as ME
    except ImportError:
        return
    if not hasattr(ME, "CableDialog"):
        return
    e = _asm_env("cable")
    fr = _abox(e, "Frame", (200, 20, 20), (-100, -10, 1000))
    _ground(e, fr)
    blk = _abox(e, "Block", (100, 40, 40), (-50, -20, -20))
    _ajoint(e, "S", "Slider", fr, blk, (0, 0, 0), (0, 0, 1))
    e["doc"].recompute()
    p = open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bb = _body_of(p, "Block")
        jid = next(j["id"] for j in p.model["joints"] if j["type"] == "translational")
        pts = [{"name": "Frame", "body": "ground", "point_mm": [-50, 0, 1000]}, {"name": "Block", "body": bb["id"], "point_mm": [-50, 0, 0]},
               {"name": "Block", "body": bb["id"], "point_mm": [50, 0, 0]}, {"name": "Frame", "body": "ground", "point_mm": [50, 0, 1000]}]
        dlg = p.cable_dialog(pts)
        dlg.ea.setText("200000")
        dlg.show()
        s1 = grab("cable_dialog", dlg)
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        we = dlg.result_element
        assert p.add_element(we), p.status.text()
        d = _solve(p, "static", 1, 10, "-z")
        W = bb["mass_kg"] * 9.80665
        L0 = 2100.0
        y = abs(d["measures"][f"disp_{jid}"]["values"][-1])
        T = d["machinery"][we["id"]]["tension_n"][-1]
        want = W * L0 / (4 * 2e5)
        ok = abs(y - want) < 1e-6 * want and abs(T - W / 2) < 1e-6 * W
        s2 = grab("cable_static")
        record("cable", ok, f"两股绳吊 {bb['mass_kg']:.6g} kg：每股拉力 {T:.6f} N（手算 W/2 = {W / 2:.6f}），下降 {y:.9f} mm"
               f"（手算 W·L0/(4EA) = {want:.9f}）", [s1, s2])
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)


def check_error_where():
    """出错在模型上指出（对标 Adams 2.6，细则-0.7.6 第十节）：两轴各装转动副、夹角 30°，加“方向一致”连死，再加驱动——锁死。
    “计算出错”列表里点那一条，模型树选中的正是错误里说的运动副；英文界面列表里没有中文"""
    import re

    from PySide import QtWidgets

    doc, _a2 = cardan_doc("locked", 30.0)
    p = open_panel()
    if not hasattr(p, "point_at"):
        p.close()
        App.closeDocument(doc.Name)
        return
    try:
        assert p.load_document(doc) is True, p.status.text()
        assert p.add_element({"id": "O1", "type": "joint", "joint_type": "orientation", "part_i": "ShaftIn",
                              "part_j": "ShaftOut", "point_mm": [0, 0, 0]}), p.status.text()
        bodies = {b["id"]: b.get("source", "") for b in p.model["bodies"]}
        drive = next(j["id"] for j in p.model["joints"] if j["type"] == "revolute" and "ShaftIn" in bodies.get(j["body_j"], ""))
        assert p.set_drive(drive, "speed", 60), p.status.text()
        p.kind.setCurrentIndex(p.kind.findData("kinematic"))
        assert p.compute() is True, p.status.text()
        pump(lambda: not p.busy)
        item = (getattr(p, "problems", None) or [None])[0]
        assert item is not None, p.status.text()
        r = p.point_at(p._current_model()[0], item)
        sel = {o.Name for o in Gui.Selection.getSelection()}
        got = {o.Name for o in r["objects"]} | {o.Label for o in r["objects"]} | {getattr(o, "ElementId", "") for o in r["objects"]}
        dlg = p.problem_dialog
        lst = dlg.findChild(QtWidgets.QListWidget)
        texts = [lst.item(k).text() for k in range(lst.count())] + [dlg.windowTitle()]
        cjk = [t for t in texts if re.search(r"[\u4e00-\u9fff]", t)]
        en = not re.search(r"[\u4e00-\u9fff]", p.check_btn.text())
        s = grab("error_where", dlg)
        dlg.close()
        ok = p.data is None and item["joints"] and sel == {o.Name for o in r["objects"]} and set(item["joints"]) <= got \
            and (not en or not cjk)
        record("error_where", ok, f"锁死：错误指出运动副 {item['joints']}；点那一条选中 {sorted(sel)}；英文界面列表里的中文 {cjk[:1]}", [s])
    finally:
        p.close()
        App.closeDocument(doc.Name)


def check_volume():
    """OCCT 读回 STEP 体积诊断（docs/诊断/OCCT读回STEP体积.md 末节）：j1 舵盘法兰读回实体，问渠 CAD 的 Shape.Volume
    应等于自适应 / GK 积分的 18120.3 mm³（云端 cadquery-ocp 7.8.1 算出 18120.34 / 18120.36），实体合法；
    原版 FreeCAD 固定阶数是 18268.0，生成整机时记的 18268.7 就是这个偏大的数"""
    import Part

    path = os.environ.get("WQ_DIAG_STEP")
    if not path or not os.path.isfile(path):
        return
    sol = Part.read(path).Solids
    s = sol[0]
    v, ok_valid = s.Volume, s.isValid()
    ok = len(sol) == 1 and ok_valid and abs(v - 18120.34) < 0.5
    record("diag_j1_volume", ok, f"j1 舵盘法兰读回实体：问渠 CAD Shape.Volume = {v:.2f} mm³（自适应 / GK 18120.34），"
           f"合法 = {ok_valid}；生成时记的 18268.7 偏大 {(18268.7 / v - 1) * 100:.2f} %")


def check_arm_volumes():
    """整机零件体积（freecad-ai-parts ADR-0203）：服务器上用待测提交生成教学臂装配，问渠 CAD 读回，
    面板同一个函数认零件，每个自制件的 Shape.Volume 与零件表（cad-result.json）相对差 < 1e-4"""
    import Part

    o = os.environ.get("WQ_ARM_OUT")
    if not o or not os.path.isdir(o):
        return
    from assist import robot_cad as RC

    if "ADR-0203" not in (RC._place.__doc__ or ""):        # 待测提交还没有刚体放置（freecad-ai-parts #1070 未合并）：不考这一题
        log("-- arm_volumes 跳过：待测提交的 robot_cad 还是一般仿射放置（ADR-0203 未合并）")
        return
    from freecad_addon.fc.robot_doc import match

    cad = json.load(open(os.path.join(o, "cad", "cad-result.json"), encoding="utf-8"))
    solids = Part.read(os.path.join(o, "cad", cad.get("step", "assembly.step"))).Solids
    idx = match(solids, cad["parts"])
    worst, name, n = 0.0, "", 0
    for p, k in zip(cad["parts"], idx):
        v = p.get("volume_mm3")
        if not v:
            continue
        n += 1
        e = abs(solids[k].Volume - v) / v
        if e > worst:
            worst, name = e, p["name"]
    j1 = next(p for p, k in zip(cad["parts"], idx) if p["name"] == "j1 舵盘法兰")
    j1v = solids[idx[cad["parts"].index(j1)]].Volume
    record("arm_volumes", n > 0 and worst < 1e-4,
           f"教学臂 {n} 个自制件：问渠 CAD 读回体积与零件表最大相对差 {worst:.2e}（{name}）；"
           f"j1 舵盘法兰零件表 {j1['volume_mm3']}、读回 {j1v:.2f} mm³")


def _lockstitch(name):
    """平缝机整机典型案例（细则-0.7.6 第十五节，tools/bench_lockstitch.py）：只在 WQ_ONLY 点名时跑（要一个小时左右）"""
    def run():
        try:
            here = os.path.dirname(os.path.abspath(__file__))
        except NameError:                                  # 当宏跑时可能没有 __file__
            here = os.path.join(os.environ.get("GITHUB_WORKSPACE", ""), "kit", "tools")
        sys.path.insert(0, here)
        import bench_lockstitch

        getattr(bench_lockstitch, name)(sys.modules[__name__])
    run.__name__ = name
    return run


def main():
    log("FreeCAD", ".".join(App.Version()[:3]))
    lockstitch = [_lockstitch(n) for n in ("check_lockstitch_rigid", "check_lockstitch_startup", "check_lockstitch_flex")
                  if n in os.environ.get("WQ_ONLY", "")]
    for f in (check_dialog, check_force, check_incline, check_cv, check_verify, check_ref_body, check_if_curve, check_gears, check_planetary, check_interactive, check_hht_alpha, check_mode_shape, check_curve_pages, check_live_curves, check_model_tree, check_param_study, check_cad_variables, check_stages, check_field, check_beam_stress, check_clearance, check_materials, check_adams_tutorial, check_flex_beam, check_report_adams, check_iftomm, check_controller, check_gear_mesh, check_motor, check_bearing, check_belt, check_chain, check_cable, check_error_where, check_volume, check_arm_volumes, *lockstitch):
        only = os.environ.get("WQ_ONLY")
        if only and f.__name__ not in only.split(","):
            continue
        try:
            f()
        except Exception:                               # noqa: BLE001
            log("ERROR", f.__name__, traceback.format_exc())
            RESULTS[f.__name__] = {"pass": False, "basis": traceback.format_exc()[-600:], "shots": []}
    json.dump(RESULTS, open(os.path.join(OUT, "results.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    allok = all(v["pass"] for k, v in RESULTS.items() if not k.startswith("_"))   # “_”开头的是附带数据（平缝机耗时等）
    log("ALL", "PASS" if allok else "FAIL")
    flag = os.environ.get("WQ_FLAG")
    if flag:
        open(flag, "w").write("ok " + ("PASS" if allok else "FAIL"))
    LOG.close()
    os._exit(0)


def _go():
    try:
        main()
    except Exception:                                   # noqa: BLE001
        log("FATAL", traceback.format_exc())
        os._exit(1)


if os.environ.get("WQ_DIRECT"):
    Gui.showMainWindow()
    _go()
else:
    from PySide import QtCore

    QtCore.QTimer.singleShot(int(os.environ.get("WQ_DELAY_MS", "8000")), _go)
