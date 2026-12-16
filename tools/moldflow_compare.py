"""细则-对标SW-22 第七节：OpenFOAM 7 / 8 两版求解器算同一批算例，逐项比结果和用时。
用法：python3 tools/moldflow_compare.py <OF7 的 pytest basetemp 或 --dump 出的 json> <OF8 的 …>
      python3 tools/moldflow_compare.py --dump <basetemp> <out.json>   （把一台机器上的结果存下来，换台机器再比）"""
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
        if os.path.exists(os.path.join(c, "0", "V")):  # 只写了算例、没算的（test_case_files）跳过
            out[os.path.relpath(c, base).replace(os.sep, "/").split("/", 1)[-1]] = c
    return out


def steps(case):
    log = os.path.join(case, "log.openInjMoldSim.fill")  # 第二十三轮起充填的日志带 .fill（后面还有 .pack、.cool）
    if not os.path.exists(log):
        log = os.path.join(case, "log.openInjMoldSim")
    if not os.path.exists(log):
        return None, None
    with open(log, errors="replace") as f:
        txt = f.read()
    n = len(re.findall(r"^Time = ", txt, re.MULTILINE))
    t = re.findall(r"ExecutionTime = ([0-9.eE+-]+) s", txt)
    return n, (float(t[-1]) if t else None)


def load(src):
    """{算例: {"summary", "steps", "time"}}：json 直接读，目录就现算。"""
    if src.endswith(".json"):
        with open(src, encoding="utf-8") as f:
            return json.load(f)
    out = {}
    for k, c in cases(src).items():
        try:
            sm = MF.results(c)["summary"]
        except (OSError, ValueError, KeyError, IndexError) as e:
            print(f"!! {k}: 读不出结果 {e}")
            continue
        n, t = steps(c)
        out[k] = {"summary": {f: v for f, v in sm.items() if isinstance(v, (int, float, str, bool, type(None)))},
                  "steps": n, "time": t}
    return out


if sys.argv[1] == "--dump":
    with open(sys.argv[3], "w", encoding="utf-8") as f:
        json.dump(load(sys.argv[2]), f, ensure_ascii=False, indent=1)
    sys.exit(0)

a, b = load(sys.argv[1]), load(sys.argv[2])
worst = 0.0
for k in sorted(set(a) & set(b)):
    ra, rb = a[k]["summary"], b[k]["summary"]
    na, ta, nb, tb = a[k]["steps"], a[k]["time"], b[k]["steps"], b[k]["time"]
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
