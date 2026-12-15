"""细则-对标SW-22 第七节：OpenFOAM 7 / 8 两版求解器算同一批算例，逐项比结果和用时。
用法：python3 tools/moldflow_compare.py <OF7 的 pytest basetemp> <OF8 的 basetemp>"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mod", "WenQuest"))
from wenquest import moldflow as MF


def cases(base):
    out = {}
    for s in glob.glob(os.path.join(base, "**", "setup.json"), recursive=True):
        c = os.path.dirname(s)
        out[os.path.relpath(c, base).split(os.sep, 1)[-1]] = c
    return out


def steps(case):
    log = os.path.join(case, "log.openInjMoldSim")
    if not os.path.exists(log):
        return None, None
    with open(log, errors="replace") as f:
        txt = f.read()
    n = len(re.findall(r"^Time = ", txt, re.MULTILINE))
    t = re.findall(r"ExecutionTime = ([0-9.eE+-]+) s", txt)
    return n, (float(t[-1]) if t else None)


a, b = cases(sys.argv[1]), cases(sys.argv[2])
worst = 0.0
for k in sorted(set(a) & set(b)):
    ra, rb = MF.results(a[k])["summary"], MF.results(b[k])["summary"]
    na, ta = steps(a[k])
    nb, tb = steps(b[k])
    print(f"== {k}: 时间步 {na} / {nb}，求解器用时 {ta} / {tb} s")
    for f in sorted(ra):
        va, vb = ra[f], rb.get(f)
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)) and not isinstance(va, bool):
            d = abs(vb - va) / max(abs(va), 1e-12)
            if abs(va) > 1e-9:
                worst = max(worst, d)
            print(f"   {f}: {va:.6g} / {vb:.6g}  差 {100 * d:.3f} %")
        elif va != vb:
            print(f"   {f}: {va} / {vb}")
print(json.dumps({"worst_rel_diff": worst, "cases": len(set(a) & set(b))}))
