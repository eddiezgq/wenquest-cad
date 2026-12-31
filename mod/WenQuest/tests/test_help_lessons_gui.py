"""帮助第三版第 32 课的两个例子，照课文真点一遍，数字要和课文一致（细则-帮助更新-第三版 第七节第 2 条）。
第 33 课的九步在 test_walk_joint_gui.py。要 AI 工作台源码或装好的问渠 CAD（WQ_FAP_DIR 指向 freecad-ai-parts，零件从那边的示例取）。"""
import os
import re

import pytest

import test_walk_ui_gui as T
import walkui as U
from fcutil import close_all, pump

pytestmark = pytest.mark.gui
EX = os.path.join(os.environ.get("WQ_FAP_DIR", ""), "examples", "wenquest-cam")


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    import FreeCADGui as Gui

    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    close_all()


def _no_chinese(where):
    """英文界面里不许有中文（细则-智能尺寸与英文界面 第二节）；旧的 AI 工作台没有这张对照表，不查"""
    if not os.environ.get("WQ_LANG", "").startswith("English"):
        return
    if not os.path.isfile(os.path.join(os.environ.get("WQ_FAP_DIR", ""), "assist", "i18n", "names_en.json")):
        return
    mine = ("关节示例刀具", "平缝机示例刀具")            # 别的测试起的刀具库名，等于用户自己起的名字，照样显示
    tongues = ("简体中文", "繁體中文", "日本語")                # 起始页的语言列表：每种语言用自己的写法，不翻
    left = [t for t in U.chinese() if t not in mine + tongues]
    assert not left, where + "：\n" + "\n".join(left[:40])


def _open(step):
    import FreeCAD
    import Import

    f = os.path.join(EX, *step.split("/"))
    if not os.path.isfile(f):
        pytest.skip("没有问渠CAM 示例：" + f)
    U.LOG.part("第 32 课 " + step)
    doc = FreeCAD.newDocument("L32")
    Import.insert(f, doc.Name)
    doc.recompute()
    pump(1)
    U.front(doc)
    T._cam_page()
    return doc, [o for o in doc.Objects if getattr(o, "Shape", None) and o.Shape.Solids][0]


def _new_job(doc, body, cmd):
    from freecad_addon.fc import cam_objects as CO

    U.pick(body)
    U.message(lambda: U.button("machining", cmd))
    return CO, next(o for o in doc.Objects if CO.is_job(o))


def _confirm_and_calculate(job, tag):
    U.ok()
    U.pick(job)
    U.message(lambda: U.button("machining", "FAP_CamOpConfirm"))
    U.button("machining", "FAP_CamJob")
    _no_chinese("作业面板")
    assert T._calc(job, tag) == []
    _no_chinese("算完的作业面板")
    summary, _status, checks = T._job_text()
    return summary, checks


def test_lesson32_turning():
    doc, body = _open("01-shaft-turning/shaft.step")
    CO, job = _new_job(doc, body, "FAP_CamNewTurnJob")
    U.put(U.panel_row("螺纹|Thread"), "0, -26, 24, 1.5")
    U.put(U.panel_row("夹具|Fixture"), "15, 80")
    U.put(U.panel_row("工件材料|Workpiece material"), "C45E")
    _no_chinese("新建作业")
    U.press("规则起草|Rule")
    assert [len(CO.ops(s)) for s in CO.setups(job)] == [6, 2]           # 右端 6 道，左端 2 道
    summary, checks = _confirm_and_calculate(job, "help_l32_turn")
    assert re.search(r"\b2\.8 min", summary), summary
    text = "\n".join(checks)
    assert "15 mm" in text and "Z-26" in text, text                      # 夹持偏短、夹在螺纹上


def test_lesson32_milling():
    doc, body = _open("05-flange-holes/flange.step")
    CO, job = _new_job(doc, body, "FAP_CamNewMillJob")
    U.press("规则起草|Rule")
    assert sum(len(CO.ops(s)) for s in CO.setups(job)) == 3
    summary, checks = _confirm_and_calculate(job, "help_l32_mill")
    assert re.search(r"\b0\.8 min", summary), summary
    assert any("24.7" in x or "24.68" in x for x in checks), checks      # 方料四角没铣掉
