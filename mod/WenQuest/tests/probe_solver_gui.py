"""抓“支反力不平衡”的那个输入文件（细则-对标SW-30 卡点 75），不是验收测试，文件名不以 test_ 开头，平时不跑。

上轴反复划网格（换线程数，网格每次不同）、求解；碰到不平衡的，留下输入文件，换线程数、换解法重解，看哪种可靠。
由 bench-walk.yml 的 files 输入点名跑；每行结果立刻写 WQ_BENCH_OUT/probe.txt。"""

import os
import re
import shutil
import subprocess
import time
import zipfile

import pytest

pytestmark = pytest.mark.gui
MINUTES = float(os.environ.get("WQ_PROBE_MINUTES", "100"))
OUT = os.environ.get("WQ_BENCH_OUT", "/tmp/bo")
FORCE = float(os.environ.get("WQ_PROBE_FORCE", "424.169"))


def say(*a):
    with open(os.path.join(OUT, "probe.txt"), "a", encoding="utf-8") as f:
        f.write(" ".join(str(x) for x in a) + "\n")


def total(dat):
    m = re.findall(r"total force[^\n]*\n\s*\n?\s*(\S+)\s+(\S+)\s+(\S+)", dat)
    return sum(float(v) ** 2 for v in m[-1]) ** 0.5 if m else -1.0


def vm_max(frd):
    """.frd 里最大等效应力。"""
    top, on = 0.0, False
    with open(frd, encoding="latin-1") as f:
        for ln in f:
            if ln.startswith(" -4"):
                on = "STRESS" in ln
            elif on and ln.startswith(" -1"):
                s = [float(ln[13 + 12 * i:25 + 12 * i]) for i in range(6)]
                top = max(top, (((s[0] - s[1]) ** 2 + (s[1] - s[2]) ** 2 + (s[2] - s[0]) ** 2) / 2 + 3 * (s[3] ** 2 + s[4] ** 2 + s[5] ** 2)) ** 0.5)
    return top


def solve(ccx, inp, solver, n):
    """换解法、线程数解一次。"""
    d = os.path.join(OUT, "work")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    with open(inp, encoding="utf-8") as f:
        t = re.sub(r"SOLVER=[A-Z ]+", "SOLVER=" + solver, f.read())
    with open(os.path.join(d, "a.inp"), "w", encoding="utf-8") as f:
        f.write(t)
    t0 = time.time()
    try:
        p = subprocess.run([ccx, "-i", "a"], cwd=d, env=dict(os.environ, OMP_NUM_THREADS=str(n)), capture_output=True, text=True, errors="replace", timeout=900)
        rc, out = p.returncode, p.stdout
    except subprocess.TimeoutExpired:
        rc, out = "timeout", ""
    dat = os.path.join(d, "a.dat")
    r = -1.0
    if os.path.isfile(dat):
        with open(dat, encoding="latin-1") as f:
            r = total(f.read())
    frd = os.path.join(d, "a.frd")
    say("   again", solver, "threads", n, "rc", rc, "%.0f s" % (time.time() - t0), "reaction %.3f" % r, "vm %.2f" % (vm_max(frd) if os.path.isfile(frd) else -1),
        [x.strip()[:120] for x in out.splitlines() if re.search(r"error|warning|nonzero|pivot", x, re.I)][:5])


def test_probe_solver():
    import FreeCAD as App
    import test_walk_ls_gui as T
    from femtools import ccxtools

    from wenquest import meshcheck as M

    os.makedirs(OUT, exist_ok=True)
    keep = {}
    run = ccxtools.FemToolsCcx.ccx_run

    def ccx_run(self):
        rc = run(self)
        keep["inp"], keep["ccx"], keep["out"] = self.inp_file_name, self.ccx_binary, self.ccx_stdout
        return rc

    ccxtools.FemToolsCcx.ccx_run = ccx_run
    pref = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/Gmsh")
    t0, k, bad = time.time(), 0, 0
    try:
        while time.time() - t0 < MINUTES * 60 and bad < 3:
            n = 2 + k % 3
            pref.SetInt("NumOfThreads", n)
            doc, res, info = T._shaft_fea("static")
            m = next(o for o in doc.Objects if o.TypeId.startswith("Fem::FemMeshShape"))
            with open(os.path.splitext(keep["inp"])[0] + ".dat", encoding="latin-1") as f:
                r = total(f.read())
            wrong = abs(r / FORCE - 1) > 0.01
            say(k, "mesh threads", n, "nodes", info["nodes"], "bad elements", len(M.check(m)), "reaction %.3f" % r, "vm %.2f" % max(res[0].vonMises), "WRONG" if wrong else "ok",
                next((t.Text.split("\n")[-1][-60:] for o in doc.Objects if o.TypeId == "Fem::FemAnalysis" for t in o.Group if t.Name.startswith("WQLoadCheck")), ""),
                re.findall(r"Using up to (\d+) cpu\(s\) for spooles", keep["out"]))
            if wrong:
                bad += 1
                src = os.path.join(OUT, "wrong%d.inp" % bad)
                shutil.copy2(keep["inp"], src)
                for solver, nn in (("SPOOLES", 4), ("SPOOLES", 1), ("SPOOLES", 2), ("ITERATIVE CHOLESKY", 4), ("ITERATIVE SCALING", 4), ("PASTIX", 4)):
                    solve(keep["ccx"], src, solver, nn)
                with zipfile.ZipFile(src + ".zip", "w", zipfile.ZIP_DEFLATED) as z:
                    z.write(src, os.path.basename(src))
                os.remove(src)
            App.closeDocument(doc.Name)
            shutil.rmtree(os.path.dirname(keep["inp"]), ignore_errors=True)
            k += 1
    finally:
        pref.SetInt("NumOfThreads", 1)
        ccxtools.FemToolsCcx.ccx_run = run
        shutil.rmtree(os.path.join(OUT, "work"), ignore_errors=True)
    say("runs", k, "wrong", bad)


# ---------------------------------------------------------------- 第二步：同一个输入文件，换并行方式各解几十次
MODES = {"four": {},                                                                  # 现在的缺省：全部核
         "one": {"CCX_NPROC_STIFFNESS": "1", "CCX_NPROC_RESULTS": "1", "CCX_NPROC_EQUATION_SOLVER": "1"},
         "mixed": {"CCX_NPROC_STIFFNESS": "1", "CCX_NPROC_RESULTS": "1"}}             # 组装刚度、算应力单核，解方程多核


@pytest.mark.parametrize("mode", sorted(MODES))
def test_same_input_repeated(mode):
    """照 FreeCAD 自己的办法起 CalculiX（ccx_run），同一个输入文件反复解。"""
    import statistics

    import test_walk_ls_gui as T
    from femtools import ccxtools

    os.makedirs(OUT, exist_ok=True)
    keep = {}
    run = ccxtools.FemToolsCcx.ccx_run

    def ccx_run(self):
        keep["fea"] = self
        return run(self)

    for k in MODES["one"]:
        os.environ.pop(k, None)                       # 问渠层在 Windows 上缺省已是单核，对比时先拿掉
    os.environ.update(MODES[mode])
    ccxtools.FemToolsCcx.ccx_run = ccx_run
    try:
        T._shaft_fea("static")
    finally:
        ccxtools.FemToolsCcx.ccx_run = run
    fea, rows, t0 = keep["fea"], [], time.time()
    base = os.path.splitext(fea.inp_file_name)[0]
    while time.time() - t0 < MINUTES * 60:
        for e in (".dat", ".frd"):
            if os.path.exists(base + e):
                os.remove(base + e)
        t = time.time()
        rc = run(fea)
        with open(base + ".dat", encoding="latin-1") as f:
            rows.append((rc, total(f.read()), vm_max(base + ".frd"), time.time() - t))
        cpu = re.findall(r"Using up to (\d+) cpu\(s\) for ([^\n.]*)", fea.ccx_stdout)
        say(mode, len(rows), "rc", rc, "reaction %.3f vm %.2f %.0f s" % rows[-1][1:], cpu if len(rows) == 1 else "")
    mid = statistics.median(r[2] for r in rows)
    wrong = [r for r in rows if abs(r[2] / mid - 1) > 0.001 or abs(r[1] / FORCE - 1) > 0.002]
    say("SUM", mode, "runs", len(rows), "wrong", len(wrong), "median vm %.2f" % mid, "mean %.0f s" % statistics.mean(r[3] for r in rows))
