"""同一个 CalculiX 输入文件反复求解，看结果会不会变（细则-对标SW-30 卡点 75：平衡对不上的那次到底是谁错）。

支反力合计要等于外载，和单元形状无关；对不上就是线性方程组没解对。每次换线程数，输出支反力和最大位移。"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time

import FreeCAD as App
import ObjectsFem
import Part
from femmesh.gmshtools import GmshTools
from femtools import ccxtools

REPEAT = int(os.environ.get("CCX_REPEAT", "14"))
SIZE = float(os.environ.get("CCX_SIZE", "1.5"))


def say(*a):
    print("PROBE20", *a)
    sys.stdout.flush()


def build():
    V, X = App.Vector, App.Vector(1, 0, 0)
    sh = None
    x = 0.0
    for r, n in ((5, 22), (6, 10), (8, 215), (6, 10), (5, 40)):      # 和上轴差不多大的阶梯轴
        c = Part.makeCylinder(r, n, V(x, 0, 0), X)
        sh = c if sh is None else sh.fuse(c)
        x += n
    doc = App.newDocument("Probe")
    o = doc.addObject("Part::Feature", "Shaft")
    o.Shape = sh.removeSplitter()
    doc.recompute()
    an = ObjectsFem.makeAnalysis(doc, "Analysis")
    sol = ObjectsFem.makeSolverCalculiXCcxTools(doc, "Solver")
    sol.MatrixSolverType = "spooles"
    an.addObject(sol)
    mat = ObjectsFem.makeMaterialSolid(doc, "Steel")
    mat.Material = {"Name": "Steel", "YoungsModulus": "206000 MPa", "PoissonRatio": "0.3", "Density": "7850 kg/m^3"}
    an.addObject(mat)
    ends = {}
    for i, f in enumerate(o.Shape.Faces):
        if f.Surface.TypeId == "Part::GeomPlane" and f.CenterOfMass.x in (0.0, x) or abs(f.CenterOfMass.x - x) < 1e-6:
            ends[round(f.CenterOfMass.x)] = "Face%d" % (i + 1)
    fix = ObjectsFem.makeConstraintFixed(doc, "Fix")
    fix.References = [(o, (ends[0],))]
    an.addObject(fix)
    fo = ObjectsFem.makeConstraintForce(doc, "Force")
    fo.References = [(o, (ends[round(x)],))]
    fo.Force = "424.17 N"
    e = next("Edge%d" % (i + 1) for i, q in enumerate(o.Shape.Edges) if q.Curve.TypeId == "Part::GeomLine")
    fo.Direction = (o, [e])
    an.addObject(fo)
    m = ObjectsFem.makeMeshGmsh(doc, "Mesh")
    m.Shape = o
    m.ElementOrder = "2nd"
    m.CharacteristicLengthMax = SIZE
    an.addObject(m)
    doc.recompute()
    GmshTools(m).create_mesh()
    fea = ccxtools.FemToolsCcx(an, sol)
    fea.update_objects()
    fea.setup_working_dir(tempfile.mkdtemp(prefix="ccxrep_"))
    fea.setup_ccx()
    fea.write_inp_file()
    with open(fea.inp_file_name, encoding="utf-8") as f:
        t = f.read()
    name = re.search(r"\*NSET,NSET=(\w*Fix\w*)", t, re.I).group(1)
    i = t.upper().rindex("*END STEP")
    k = t.upper().rfind("*OUTPUT", 0, i)
    i = k if k > 0 else i
    t = t[:i] + "*NODE PRINT, NSET=%s, TOTALS=ONLY\nRF\n" % name + t[i:]
    with open(fea.inp_file_name, "w", encoding="utf-8") as f:
        f.write(t)
    say("nodes", m.FemMesh.NodeCount, "ccx", fea.ccx_binary, "cpus", os.cpu_count(), "solver lines", re.findall(r"\*STATIC.*", t, re.I))
    return fea.ccx_binary, os.path.splitext(fea.inp_file_name)[0]


def run(ccx, base, n):
    env = dict(os.environ, OMP_NUM_THREADS=str(n))
    for e in (".dat", ".frd"):
        if os.path.exists(base + e):
            os.remove(base + e)
    t = time.time()
    p = subprocess.run([ccx, "-i", os.path.basename(base)], cwd=os.path.dirname(base), env=env, capture_output=True, text=True, errors="replace")
    dt = time.time() - t
    r = None
    if os.path.exists(base + ".dat"):
        with open(base + ".dat") as f:
            q = re.search(r"total force[^\n]*\n\s*\n?\s*(\S+)\s+(\S+)\s+(\S+)", f.read())
        r = tuple(float(v) for v in q.groups()) if q else None
    h = ""
    if os.path.exists(base + ".frd"):
        with open(base + ".frd", "rb") as f:
            h = hashlib.md5(b"".join(x for x in f if x.startswith(b" -1"))).hexdigest()[:8]
    tot = sum(v * v for v in r) ** 0.5 if r else -1
    say("threads", n, "rc", p.returncode, "%.0f s" % dt, "reaction %.3f" % tot, "hash", h, "BAD" if abs(tot - 424.17) > 4.2 else "ok")
    if abs(tot - 424.17) > 4.2 or p.returncode:
        for ln in [x for x in p.stdout.splitlines() if re.search(r"error|warn|pivot|spool|cpu", x, re.I)][:12]:
            say("   ", ln.strip()[:160])


CCX, BASE = build()
ORDER = os.environ.get("CCX_THREADS", "4 1 2").split()
for _k in range(REPEAT):
    for _n in ORDER:
        run(CCX, BASE, int(_n))
say("done")
