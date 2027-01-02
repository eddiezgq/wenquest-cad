"""“检查 G 代码”窗口和西门子英文注释，从命令区按钮走一遍（细则-G代码窗口与西门子注释 第三节第 2 条）。
要 AI 工作台源码或装好的问渠 CAD（WQ_FAP_DIR 指向 freecad-ai-parts）。英文界面里不许有中文；中文界面只查算得出来。"""
import os
import re
import sys
import time

import pytest

import test_help_lessons_gui as L
import test_walk_ui_gui as T
import walkui as U
from fcutil import close_all, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    import FreeCADGui as Gui

    for w in U.W().QApplication.topLevelWidgets():
        if type(w).__name__ == "CamDialog":
            w.close()
    cam_replay = sys.modules.get("freecad_addon.gui.cam_replay")    # 没带 AI 工作台的环境里测试都跳过，这里也不许导入
    if cam_replay is not None and cam_replay._DOCK is not None:     # 测试断在中途也要关：留着会把后面测试的图纸区挤没
        cam_replay._DOCK.close()
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    close_all()


def _english():
    """看界面实际的语言，不看 WQ_LANG：没设时跟系统走，服务器上是英文"""
    import FreeCADGui as Gui

    return not Gui.getLocale().startswith("Chinese")


def _posts():
    from analysis.cam import postproc

    return postproc.posts()


def _look(dlg, tag):
    pump(0.3)
    dlg.grab().save(os.path.join(os.environ.get("WQ_UI_SHOTS") or T.UI_DIR, tag + ".png"))
    if _english():
        text = U.chinese(dlg) + [ln for ln in dlg.gcode.toPlainText().split("\n") if not ln.isascii()]
        text += [e.placeholderText() for e in (dlg.segments, dlg.stock_d, dlg.box, dlg.features) if not e.placeholderText().isascii()]
        text = [t for t in text if any("\u4e00" <= c <= "\u9fff" for c in t)]
        assert not text, tag + "：\n" + "\n".join(text[:40])


def _run(dlg, tag):
    U.QT().mouseClick(dlg.run_button, U.core().Qt.LeftButton)
    t0 = time.time()
    while dlg.busy and time.time() - t0 < 180:
        pump(0.1)
    assert dlg.result and not dlg.busy, dlg.status.text()
    _look(dlg, tag)


def test_gcode_window(tmp_path):
    T._cam_page()
    if "siemens-en" not in _posts():
        pytest.skip("这份 AI 工作台还没有这一轮的改动")
    U.LOG.part("检查 G 代码窗口")
    U.button("machining", "FAP_CamCheck")
    dlg = next(w for w in U.W().QApplication.topLevelWidgets() if type(w).__name__ == "CamDialog" and w.isVisible())
    _look(dlg, "gcode_open")
    dlg.tabs.setCurrentIndex(0)
    U._type(dlg.segments, "30x40, 40x60, 30x30")
    _run(dlg, "gcode_turn")
    saved = dlg.save(str(tmp_path))
    assert len(saved) == 2
    dlg.tabs.setCurrentIndex(1)
    U._type(dlg.box, "0 0 60 40")
    dlg.features.setPlainText("pocket 10 10 50 30 4 3\nhole 8.5 12 5 5 full depth tip angle 118")      # 中文界面也认英文词
    _run(dlg, "gcode_mill")
    assert dlg.open_file(saved[0])
    dlg.check_machine.setCurrentIndex(dlg.check_machine.findData("EX-LATHE"))
    _run(dlg, "gcode_check")


def test_replay_window():
    """“回放与程序”窗口（细则-功能平衡误报与回放窗口 第二节）：英文界面里程序注释、程序名没有中文；行数不变"""
    doc, body = L._open("05-flange-holes/flange.step")
    from freecad_addon.gui import cam_replay

    if not hasattr(cam_replay, "shown_gcode"):
        pytest.skip("这份 AI 工作台还没有这一轮的改动")
    _co, job = L._new_job(doc, body, "FAP_CamNewMillJob")
    U.press("规则起草|Rule")
    L._confirm_and_calculate(job, "replay")
    U.pick(job)
    U.button("machining", "FAP_CamReplay")
    pump(1.5)
    dock = cam_replay._DOCK
    U.shot("replay_window")
    shown, raw = dock.code.toPlainText().split("\n"), dock.rp.gcode.split("\n")
    print("REPLAY", "\n".join(shown[:14]), flush=True)
    assert len(shown) == len(raw)
    if _english():
        left = U.chinese(dock.dock) + [x for x in shown if not x.isascii()]
        assert not left, left[:30]
        assert any("milling" in x.lower() or "drill" in x.lower() for x in shown if x.startswith("("))
    else:
        assert shown == raw
    dock.close()


def test_deburr_and_five_axis_buttons():
    """“加工”页上的锐边去毛刺、五轴逐孔钻按钮点得动、建得出工序、程序算得出来（细则-功能区补漏）"""
    doc, body = L._open("05-flange-holes/flange.step")
    from freecad_addon.gui import cam_tree_panels as CP

    if "FAP_CamDeburr" not in CP.COMMANDS:
        pytest.skip("这份 AI 工作台还没有这两个命令")
    CO, job = L._new_job(doc, body, "FAP_CamNewMillJob")
    five = next((c, i) for c in U.visible(U.W().QComboBox) for i in range(c.count()) if re.search("五轴|[Ff]ive-axis|5-axis", c.itemText(i)))
    five[0].setCurrentIndex(five[1])
    U.ok()
    before = {o.Name for o in doc.Objects if CO.is_op(o)}
    for cmd in ("FAP_CamDeburr", "FAP_CamFive_drill5"):
        U.pick(body)
        msg = U.message(lambda c=cmd: U.button("machining", c))
        new = {o.Name for o in doc.Objects if CO.is_op(o)} - before
        print("NEWOP", cmd, msg, [(doc.getObject(n).Label, doc.getObject(n).OpKind) for n in new], flush=True)
        assert new, (cmd, msg)
        names = [doc.getObject(n).Label for n in new] + [str(msg)]
        if _english() and "FAP_CamFive_deburr5" in CP.COMMANDS:       # 工序名按界面语言起，和这个命令同一版才有
            assert not [t for t in names if any("\u4e00" <= c <= "\u9fff" for c in t)], names
        before |= new
    U.pick(job)
    U.message(lambda: U.button("machining", "FAP_CamOpConfirm"))
    U.button("machining", "FAP_CamJob")
    assert T._calc(job, "five_axis") == []
    print("SUMMARY", T._job_text()[0], flush=True)
    from freecad_addon.gui import cam_replay

    U.ok()
    U.pick(job)
    U.button("machining", "FAP_CamReplay")
    pump(1.5)
    U.shot("five_axis_replay")
    shown = cam_replay._DOCK.code.toPlainText().split("\n")
    left = [x for x in shown if any("\u4e00" <= c <= "\u9fff" for c in x)]
    print("COMMENTS", [x for x in shown if "(" in x][:20], flush=True)
    assert not (_english() and left), left


def test_siemens_english_program():
    doc, body = L._open("05-flange-holes/flange.step")
    if "siemens-en" not in _posts():
        pytest.skip("这份 AI 工作台还没有这一轮的改动")
    from assist import cam_edition

    if not cam_edition.pro_allowed():
        pytest.skip("没有专业版授权，西门子程序出不来")
    _co, job = L._new_job(doc, body, "FAP_CamNewMillJob")
    from freecad_addon.gui import cam_tree_panels as CP

    post = next(c for c in U.visible(U.W().QComboBox) if c.findData("siemens-en") >= 0)
    post.setCurrentIndex(post.findData("siemens-en"))
    U.shot("siemens_en_panel")
    U.press("规则起草|Rule")
    L._confirm_and_calculate(job, "siemens_en")
    assert job.Post == "siemens-en" and CP._LAST
    files = [f for f in T._save_nc(job) if f.lower().endswith((".mpf", ".nc", ".spf"))]
    assert files
    for f in files:
        with open(f, encoding="utf-8") as fh:
            text = fh.read()
        print("SIEMENS", os.path.basename(f), "\n" + text[:1500], flush=True)
        assert text.isascii() and "SUPA" in text and "; OP1 T" in text
        assert "NOT " in text.upper(), "安全提醒（未经实机验证）没了"
