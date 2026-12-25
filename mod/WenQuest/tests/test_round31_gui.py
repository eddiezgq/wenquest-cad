"""第三十一轮（细则-对标SW-31）：软件自检（T4）。"""

import filecmp
import os
import sys

import pytest

pytestmark = pytest.mark.gui
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
MOD = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(MOD))
PATCHED = os.name == "nt"                       # 服务器上是问渠 CAD（带补丁）；本机是原版 FreeCAD，内核那几题本来就不过


def _run(seconds=600, **kw):
    """从命令区点按钮以外的跑法：指定只跑哪几组、弄坏哪一项。返回 (窗口, 结果)。"""
    import time

    from fcutil import pump
    from wenquest import selfcheck as S

    for w in list(S._open):                          # 上一条测试没过时留下的窗口
        w.close()
    d = S.show(**kw)
    t = time.time()
    while not d.run.over and time.time() - t < seconds:
        pump(0.5)
    assert d.run.over, "没跑完"
    pump(0.5)
    return d, d.rows


def _shot(d, name):
    out = os.environ.get("WQ_UI_SHOTS")
    if out and os.path.isdir(out):
        d.grab().save(os.path.join(out, name + ".png"))


def test_bundled_kernel_tests_are_the_same_files():
    """随界面层带的内核测试和仓库 tests/ 里的是同一份；报告里每一题都有说明。"""
    from wenquest import selfcheck as S

    here = os.path.join(MOD, "selfcheck")
    names = sorted(f for f in os.listdir(here) if f.startswith("Test") or f.endswith("_tests.py"))
    assert len(names) == 16 and {"kernel." + n[:-3] for n in names} == {i for i in S.ITEMS if i.startswith("kernel.")}
    src = os.path.join(ROOT, "tests")
    if os.path.isdir(src):
        for n in names:
            assert filecmp.cmp(os.path.join(here, n), os.path.join(src, n), shallow=False), n


def test_self_check_from_the_ribbon():
    """问渠工具页点“软件自检”：几何、有限元、求解器、接触、多体对上公式；报告中英对照。带补丁的问渠 CAD 上全部通过。"""
    import walkui as U
    from fcutil import new_doc, pump
    from wenquest import selfcheck as S

    import FreeCAD as App

    U.LOG.part("软件自检")
    doc = new_doc("SelfCheckBtn")
    pump(0.5)
    U.button("tools", "WQ_SelfCheck")
    assert S._open and S._open[0].isVisible()
    S._open[0].close()                                  # 中途关掉：进程停下，不留窗口
    pump(0.5)
    assert not S._open
    App.closeDocument(doc.Name)

    d, rows = _run(only=None if PATCHED else ["geometry", "fem", "contact", "mbd"])
    ok, bad, skip = S.summary(rows, d.run.wanted)
    print("SELFCHECK", [(i, r.get("got"), r.get("expected"), r.get("error_pct"), r["status"], r.get("note")) for i, r in rows.items()], flush=True)
    if PATCHED:
        assert not bad and not skip and len(ok) == len(S.ITEMS), (bad, skip)
    else:                                               # 原版 FreeCAD 带的 CalculiX 接触本来就算错（已知），自检要报得出来
        assert set(bad) <= {"contact.balance"} and not skip, (bad, skip)
    assert abs(rows["fem.cantilever"]["expected"] - 0.190476) < 1e-6 and abs(rows["fem.frequency"]["expected"] - 835.5) < 0.1
    assert abs(rows["mbd.pendulum"]["expected"] - 1.674352) < 1e-5           # 2π√(0.5/9.81)·1.180341·(1 + 2e-5)：手算 1.674352
    for s in ("悬臂梁", "Steel cantilever", "PL³/3EI"):
        assert s in d.html, s
    _shot(d, "selfcheck")
    d.close()


@pytest.mark.parametrize("what", ["geometry.plate_volume", "solver.repeat", "solver.balance", "crash.geometry.cone_inertia"])
def test_self_check_reports_what_is_broken(what):
    """故意弄坏一项（算错、解得不一样、受力不平衡、程序崩溃）：只有这一项标红，写明影响什么；崩溃以后接着做完别的。"""
    from wenquest import selfcheck as S

    item = what.replace("crash.", "")
    d, rows = _run(only=["fem"] if item.startswith("solver") else ["geometry"], env={"WQ_SELFCHECK_BREAK": what})
    ok, bad, skip = S.summary(rows, d.run.wanted)
    assert bad == [item] and not skip and len(ok) == len(d.run.wanted) - 1, (ok, bad, skip)
    assert d.html.count("class='bad'") == 1 and S.ITEMS[item][2][0] in d.html and S.ITEMS[item][2][1] in d.html
    if what.startswith("crash."):
        assert "程序崩溃" in d.html and d.run.runs == 2
    _shot(d, "selfcheck_bad")
    d.close()


@pytest.mark.skipif(PATCHED, reason="只在原版 FreeCAD 上")
def test_unpatched_freecad_does_not_pass_the_kernel_checks():
    """原版 FreeCAD：内核题有不过的，还有一题会让程序崩溃；自检都报得出来，并且从头做到尾。"""
    from wenquest import selfcheck as S

    d, rows = _run(only=["kernel"])
    ok, bad, skip = S.summary(rows, d.run.wanted)
    assert len(ok) + len(bad) == 16 and not skip and len(bad) >= 5, (ok, bad)
    assert rows["kernel.TestMeshFixDegenerations"]["note"] == "crash" and all(r["note"] for r in rows.values() if r["status"] == "fail")
    assert len(rows) == 16
    print("UNPATCHED", ok, bad, flush=True)
    _shot(d, "selfcheck_unpatched")
    d.close()
