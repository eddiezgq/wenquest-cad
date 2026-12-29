"""软件自检的计算部分（细则-对标SW-31 T4）。在单独的 FreeCADCmd 进程里跑，不占界面、不碰用户打开的文件。

环境变量：WQ_SELFCHECK_OUT 结果文件（每做完一项追加一行 JSON）；WQ_SELFCHECK_ONLY 只跑这几组（kernel,geometry,fem,solver,contact,mbd）；
WQ_SELFCHECK_BREAK 测试用：故意弄坏某一项（项的 id），自检必须报出来。
某一项让程序崩溃时，界面再起一次本程序：已有结果的跳过，开了头没结果的记“不过：程序崩溃”，接着往下跑。
每一行：{"id", "group", "status": "pass" / "fail" / "skip", "expected", "got", "error_pct", "limit_pct", "unit", "note"}。
对照值都由这里现算的公式给出，不读预先存好的“标准结果”。"""

import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import time
import traceback
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get("WQ_SELFCHECK_OUT", "")
BREAK = os.environ.get("WQ_SELFCHECK_BREAK", "")


def put(id_, group, status, **kw):
    row = {"id": id_, "group": group, "status": status, **kw}
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def compare(id_, group, got, expected, limit_pct, unit, note=""):
    if BREAK == id_:
        got = got * (1 + 3 * limit_pct / 100) + (1 if not got else 0)
    err = abs(got - expected) / abs(expected) * 100 if expected else abs(got) * 100
    ok = math.isfinite(got) and err <= limit_pct
    put(id_, group, "pass" if ok else "fail", expected=expected, got=got if math.isfinite(got) else None,
        error_pct=err if math.isfinite(err) else None, limit_pct=limit_pct, unit=unit, note=note)


def done():
    """结果文件里已有的：(有结果的项, 开了头的项)"""
    got, begun = set(), set()
    if os.path.isfile(OUT):
        with open(OUT, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                (begun if d["status"] == "start" else got).add(d["id"])
    return got, begun


def guarded(id_, group, fn):
    """这一项自己出错也要有一行：出错算不过，不能悄悄没了。"""
    got, begun = done()
    if id_ in got:
        return
    if id_ in begun:
        put(id_, group, "fail", note="crash")
        return
    put(id_, group, "start")
    t = time.time()
    if BREAK == "crash." + id_:
        os._exit(3)
    try:
        fn()
    except Skip as e:
        put(id_, group, "skip", note=str(e))
    except BaseException as e:  # noqa: BLE001
        put(id_, group, "fail", note="{}: {}".format(type(e).__name__, str(e)[:300]), trace=traceback.format_exc()[-1500:])
    print("SELFCHECK", id_, round(time.time() - t, 1), "s", flush=True)


class Skip(Exception):
    pass


# ---------------------------------------------------------------- 内核回归
def kernel():
    for f in sorted(os.listdir(HERE)):
        if not f.endswith(".py") or not (f.startswith("Test") or f.endswith("_tests.py")):
            continue
        name = f[:-3]

        def one(name=name, f=f):
            spec = importlib.util.spec_from_file_location("wq_selfcheck_" + name, os.path.join(HERE, f))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            res = unittest.TextTestRunner(verbosity=0, stream=open(os.devnull, "w")).run(unittest.defaultTestLoader.loadTestsFromModule(m))
            bad = [c.id().split(".")[-1] for c, _t in res.failures + res.errors]
            if BREAK == "kernel." + name:
                bad.append("test_broken_on_purpose")
            n = res.testsRun
            put("kernel." + name, "kernel", "fail" if bad or not n else "pass", expected=n, got=n - len(bad), unit="tests", note=", ".join(bad))

        guarded("kernel." + name, "kernel", one)


# ---------------------------------------------------------------- 几何
def geometry():
    import FreeCAD
    import Part

    V = FreeCAD.Vector

    def plate():       # 100×60×20 的板打 Ø20 通孔
        s = Part.makeBox(100, 60, 20).cut(Part.makeCylinder(10, 20, V(50, 30, 0)))
        compare("geometry.plate_volume", "geometry", s.Volume, 100 * 60 * 20 - math.pi * 100 * 20, 1e-6, "mm³")

    def lens():        # 两个 R10 的球，球心相距 12，公共部分 V = π(4R+d)(2R−d)²/12
        s = Part.makeSphere(10).common(Part.makeSphere(10, V(12, 0, 0)))
        compare("geometry.sphere_common", "geometry", s.Volume, math.pi * (40 + 12) * (20 - 12) ** 2 / 12, 1e-4, "mm³")

    def cone_inertia():  # 圆锥 R20、高 60：对自身轴的转动惯量 3/10·M·R²（密度 1）
        s = Part.makeCone(20, 0, 60)
        m = math.pi * 20 ** 2 * 60 / 3
        compare("geometry.cone_inertia", "geometry", s.MatrixOfInertia.A33, 0.3 * m * 400, 1e-4, "mm⁵")

    for i, f in (("geometry.plate_volume", plate), ("geometry.sphere_common", lens), ("geometry.cone_inertia", cone_inertia)):
        guarded(i, "geometry", f)


# ---------------------------------------------------------------- 有限元
def find_ccx():
    import FreeCAD

    p = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/Ccx").GetString("ccxBinaryPath", "")
    home = FreeCAD.getHomePath()
    for c in (p, os.path.join(sys.prefix, "Library", "ccx", "ccx.exe"), os.path.join(sys.prefix, "Library", "bin", "ccx.exe"),
              os.path.join(home, "bin", "ccx.exe"), os.path.join(home, "bin", "ccx"), "ccx"):
        w = shutil.which(c) if c else None
        if w:
            return w
    raise Skip("CalculiX not found")


def beam(kind, tmp, load=100.0):
    """悬臂梁 10×10×100 钢，二阶四面体，走 FreeCAD 有限元工作台同一条路（Gmsh 划网格 → CalculiX）。"""
    import FreeCAD
    import ObjectsFem
    from femmesh.gmshtools import GmshTools
    from femtools import ccxtools

    doc = FreeCAD.newDocument("WQSelfCheck_" + kind, hidden=True)
    box = doc.addObject("Part::Box", "Beam")
    box.Length, box.Width, box.Height = 100, 10, 10
    doc.recompute()

    def face(axis, at):
        return ["Face%d" % (i + 1) for i, f in enumerate(box.Shape.Faces) if abs(getattr(f.CenterOfMass, axis) - at) < 1e-9][0]

    an = ObjectsFem.makeAnalysis(doc, "Analysis")
    sol = ObjectsFem.makeSolverCalculiXCcxTools(doc, "Solver")
    sol.AnalysisType = {"static": "static", "modal": "frequency", "thermal": "thermomech"}[kind]
    if kind == "modal":
        sol.EigenmodesCount = 4
    if kind == "thermal":
        sol.ThermoMechSteadyState = True
    mat = ObjectsFem.makeMaterialSolid(doc, "Steel")
    m = mat.Material
    m.update({"Name": "Steel", "YoungsModulus": "210000 MPa", "PoissonRatio": "0.3", "Density": "7850 kg/m^3",
              "ThermalConductivity": "50 W/m/K", "ThermalExpansionCoefficient": "0 um/m/K", "SpecificHeat": "500 J/kg/K"})
    mat.Material = m
    fix = ObjectsFem.makeConstraintFixed(doc, "Fix")
    fix.References = [(box, face("x", 0))]
    parts = [sol, mat, fix]
    if kind == "static":
        f = ObjectsFem.makeConstraintForce(doc, "Force")
        f.References = [(box, face("x", 100))]
        f.Force = "{} N".format(load)
        f.Direction = (box, [face("z", 10)])
        f.Reversed = True
        parts.append(f)
    if kind == "thermal":
        for name, x, t in (("T100", 0, 373.15), ("T0", 100, 273.15)):
            tc = ObjectsFem.makeConstraintTemperature(doc, name)
            tc.References = [(box, face("x", x))]
            tc.Temperature = t
            parts.append(tc)
        it = ObjectsFem.makeConstraintInitialTemperature(doc, "Init")
        setattr(it, "InitialTemperature" if hasattr(it, "InitialTemperature") else "initialTemperature", 300)      # 26.3 改名
        parts.append(it)
    mesh = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    mesh.Shape = box
    mesh.ElementOrder = "2nd"
    mesh.CharacteristicLengthMax = 3
    for o in parts + [mesh]:
        an.addObject(o)
    doc.recompute()
    err = GmshTools(mesh).create_mesh()
    if err:
        raise RuntimeError("Gmsh: {}".format(err))
    fea = ccxtools.FemToolsCcx(an, sol)
    fea.update_objects()
    fea.setup_working_dir(tmp)
    fea.setup_ccx()
    msg = fea.check_prerequisites()
    if msg:
        raise RuntimeError(msg)
    fea.purge_results()
    fea.write_inp_file()
    return doc, fea, mesh


SOLVE_LIMIT_S = 120          # 这几道小题几秒就解完；卡住的要报出来，不能一直等


def solve(inp, ccx, tag):
    """同一个输入文件解一次，返回 (位移块 {节点: (x, y, z)}, .dat 文字)。"""
    import subprocess

    d = os.path.dirname(inp)
    shutil.copy(inp, os.path.join(d, tag + ".inp"))
    r = subprocess.run([ccx, "-i", tag], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=SOLVE_LIMIT_S, stdin=subprocess.DEVNULL,
                       env=dict(os.environ, OMP_NUM_THREADS=os.environ.get("OMP_NUM_THREADS", "1")))
    if r.returncode != 0 or not os.path.isfile(os.path.join(d, tag + ".frd")):
        raise RuntimeError("CalculiX: " + r.stdout.decode("utf-8", "replace")[-300:])
    blocks, cur = {}, None
    with open(os.path.join(d, tag + ".frd"), encoding="latin1") as f:
        for line in f:
            if line.startswith(" -4"):
                cur = blocks.setdefault(line.split()[1], {})
                cur.clear()
            elif line.startswith(" -1") and cur is not None:
                cur[int(line[3:13])] = [float(line[13 + 12 * k:25 + 12 * k]) for k in range((len(line.rstrip("\n")) - 13) // 12)]
            elif line.startswith(" -3"):
                cur = None
    with open(os.path.join(d, tag + ".dat"), encoding="utf-8", errors="replace") as f:
        return blocks, f.read()


E, I, L, P, RHO = 210000.0, 1e4 / 12, 100.0, 100.0, 7.85e-9


def fem():
    import FreeCAD
    from wenquest import residual

    tmp = tempfile.mkdtemp(prefix="wqselfcheck_")

    def static():
        try:
            ccx = find_ccx()
        except Skip as e:                                    # 没有求解器：这两题跟着“没做”，不能因为没有结果就算不过
            for i in ("solver.repeat", "solver.balance"):
                put(i, "solver", "skip", note=str(e))
            raise
        doc, fea, _m = beam("static", tmp)
        inp = os.path.join(tmp, "static_wq.inp")
        with open(fea.inp_file_name, encoding="utf-8", errors="replace") as f:
            text = residual.ask(f.read())
        with open(inp, "w", encoding="utf-8") as f:
            f.write(text)
        FreeCAD.closeDocument(doc.Name)
        first, dat = solve(inp, ccx, "run1")
        u = max(abs(v[2]) for v in first["DISP"].values())
        compare("fem.cantilever", "fem", u, P * L ** 3 / (3 * E * I), 3.0, "mm")

        def repeat():
            worst = 0.0
            for k in range(2, 6):
                again, _d = solve(inp, ccx, "run%d" % k)
                for b in ("DISP", "STRESS"):
                    big = max(max(abs(x) for x in v) for v in first[b].values())
                    worst = max(worst, max(abs(a - c) for n, v in first[b].items() for a, c in zip(v, again[b][n])) / big)
            if BREAK == "solver.repeat":
                worst = 0.05
            put("solver.repeat", "solver", "pass" if worst <= 1e-5 else "fail", expected=0, got=worst * 100, error_pct=worst * 100,
                limit_pct=1e-3, unit="%")

        def balance():
            w = residual.worst(text, residual.take(dat)[1])
            if w is None:
                raise RuntimeError("no nodal forces in the .dat file")
            r = 0.01 if BREAK == "solver.balance" else w[0]
            put("solver.balance", "solver", "pass" if r <= residual.LIMIT else "fail", expected=0, got=r * 100, error_pct=r * 100,
                limit_pct=residual.LIMIT * 100, unit="%")

        guarded("solver.repeat", "solver", repeat)
        guarded("solver.balance", "solver", balance)

    def modal():
        ccx = find_ccx()
        doc, fea, _m = beam("modal", tmp)
        inp = fea.inp_file_name
        FreeCAD.closeDocument(doc.Name)
        _b, dat = solve(inp, ccx, "modal")
        freq = []
        on = False
        for line in dat.splitlines():
            if "E I G E N V A L U E   O U T P U T" in line:
                on = True
            elif on:
                q = line.split()
                if len(q) >= 4 and q[0].isdigit():
                    freq.append(float(q[3]))
                elif freq and not q:
                    break
        compare("fem.frequency", "fem", min(freq), 1.875104 ** 2 / (2 * math.pi) * math.sqrt(E * I / (RHO * 100 * L ** 4)), 3.0, "Hz")

    def thermal():
        ccx = find_ccx()
        doc, fea, m = beam("thermal", tmp)
        mid = [n for n, p in m.FemMesh.Nodes.items() if abs(p.x - 50) < 1.0]
        xs = {n: m.FemMesh.Nodes[n].x for n in mid}
        inp = fea.inp_file_name
        FreeCAD.closeDocument(doc.Name)
        blocks, _d = solve(inp, ccx, "thermal")
        t = [blocks["NDTEMP"][n][0] - 273.15 + (xs[n] - 50) for n in mid]      # 温度沿长度线性，每毫米降 1 °C
        compare("fem.heat", "fem", sum(t) / len(t), 50.0, 1.0, "°C")

    try:
        guarded("fem.cantilever", "fem", static)
        guarded("fem.frequency", "fem", modal)
        guarded("fem.heat", "fem", thermal)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def ai_lib():
    """AI 工作台的库（多体、接触自检在里面）。没装就跳过，如实写。"""
    import FreeCAD

    for d in (os.environ.get("WQ_FAP_DIR"), os.path.join(FreeCAD.getHomePath(), "Mod", "FreeCADAIParts", "lib"),
              os.path.join(sys.prefix, "Library", "Mod", "FreeCADAIParts", "lib"), os.path.join(FreeCAD.getUserAppDataDir(), "Mod", "FreeCADAIParts", "lib")):
        if d and os.path.isdir(os.path.join(d, "analysis")):
            if d not in sys.path:
                sys.path.insert(0, d)
            return d
    raise Skip("AI Workbench library not installed")


def contact():
    def run():
        ccx = find_ccx()
        ai_lib()
        from analysis.fea.ccx_selftest import contact_selftest

        r = contact_selftest(ccx)
        if r.get("ok") is None:
            raise RuntimeError(r.get("note", ""))
        mis = 0.5 if BREAK == "contact.balance" else r["mismatch"]
        put("contact.balance", "contact", "pass" if mis <= 0.01 else "fail", expected=abs(r["fixed_z_n"]), got=abs(r["indenter_z_n"]),
            error_pct=mis * 100, limit_pct=1.0, unit="N")

    guarded("contact.balance", "contact", run)


def ellipk(k):
    """第一类完全椭圆积分，算术几何平均。"""
    a, b = 1.0, math.sqrt(1 - k * k)
    while abs(a - b) > 1e-15:
        a, b = (a + b) / 2, math.sqrt(a * b)
    return math.pi / (2 * a)


def mbd():
    def pendulum():      # 从水平位置放开的摆，周期 4√(I/mgL)·K(sin 45°)
        ai_lib()
        from analysis.mbd.dae.run import run_model

        m, r, i = 1.0, 0.5, 1e-5
        model = {"format": "mbd-model/1", "name": "WQ self check", "gravity_mm_s2": [0, 0, -9810],
                 "bodies": [{"id": "bob", "mass_kg": m, "cm_mm": [500, 0, 0], "inertia_kg_m2": {"ixx": i, "iyy": i, "izz": i}}],
                 "joints": [{"id": "pivot", "type": "revolute", "body_i": "ground", "body_j": "bob", "point_mm": [0, 0, 0], "axis": [0, 1, 0]}],
                 "analysis": {"type": "dynamic", "end_time_s": 4, "output_steps": 4000}}
        out = run_model(model)
        out = next(x for x in (out if isinstance(out, tuple) else (out, out.get("data"))) if isinstance(x, dict) and "times_s" in x)
        t = out["times_s"]
        x = [p[0] for p in out["bodies"]["bob"]["cm_mm"]]
        cross = [t[k] - x[k] * (t[k + 1] - t[k]) / (x[k + 1] - x[k]) for k in range(len(x) - 1) if x[k] > 0 >= x[k + 1]]
        period = (cross[-1] - cross[0]) / (len(cross) - 1)
        compare("mbd.pendulum", "mbd", period, 4 * math.sqrt((m * r * r + i) / (m * 9.81 * r)) * ellipk(math.sin(math.pi / 4)), 0.1, "s")

    guarded("mbd.pendulum", "mbd", pendulum)


GROUPS = {"geometry": geometry, "kernel": kernel, "fem": fem, "contact": contact, "mbd": mbd}


def main():
    mod = os.path.dirname(HERE)
    if mod not in sys.path:
        sys.path.insert(0, mod)
    from wenquest import ccxfix

    ccxfix.install()                                         # 和界面里算的时候一样：写明 SPOOLES（缺省的 PaStiX 在 Windows 上会崩、会卡住）、Windows 单核
    only = [x for x in os.environ.get("WQ_SELFCHECK_ONLY", "").split(",") if x]
    for name, fn in GROUPS.items():
        if not only or name in only:
            fn()
    put("end", "end", "pass")


if OUT:
    main()
