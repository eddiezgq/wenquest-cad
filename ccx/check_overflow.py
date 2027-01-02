"""修好的 CalculiX 与原版对比（细则-F26 PR ②）。
用法：python check_overflow.py <原版 ccx> <修好的 ccx> <输出目录>
算例是 C3D8I 薄板，用 SPOOLES：波前数多而内存小，能把“溢出”和“内存不够”分开。"""
import json
import os
import re
import subprocess
import sys
import time

H = 2.0
CASES = [                                # 名字、每边单元数、分析、波前数（2027-01-02 Linux 实测）、原版应不应该崩
    ("static-38k", 140, "static", 38381, False),
    ("buckle-63k", 180, "buckle", 63170, True),
    ("static-122k", 250, "static", 121709, True),
]


def plate(path, n, kind, nz=2):
    def nid(i, j, k):
        return 1 + i + (n + 1) * (j + (n + 1) * k)

    with open(path, "w", encoding="ascii") as f:
        f.write("*NODE,NSET=ALL\n")
        for k in range(nz + 1):
            for j in range(n + 1):
                for i in range(n + 1):
                    f.write(f"{nid(i, j, k)},{i * H},{j * H},{k * H}\n")
        f.write("*ELEMENT,TYPE=C3D8I,ELSET=E\n")
        e = 0
        for k in range(nz):
            for j in range(n):
                for i in range(n):
                    e += 1
                    q = [nid(a, b, c) for c in (k, k + 1) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
                    f.write(",".join(map(str, [e, *q])) + "\n")
        edge = [(j, k) for j in range(n + 1) for k in range(nz + 1)]
        f.write("*NSET,NSET=A\n" + "".join(f"{nid(0, j, k)}\n" for j, k in edge))
        f.write("*NSET,NSET=B\n" + "".join(f"{nid(n, j, k)}\n" for j, k in edge))
        f.write("*MATERIAL,NAME=S\n*ELASTIC\n210000,0.3\n*SOLID SECTION,ELSET=E,MATERIAL=S\n*BOUNDARY\nA,1,3\n*STEP\n")
        f.write("*STATIC,SOLVER=SPOOLES\n" if kind == "static" else "*BUCKLE,SOLVER=SPOOLES\n1,1e-2\n")
        f.write("*CLOAD\nB,1,-1\n")
        if kind == "static":
            f.write("*NODE PRINT,NSET=B\nU\n")
        f.write("*END STEP\n")


def run(ccx, job, limit=1500):
    for ext in (".dat", ".frd"):
        if os.path.exists(job + ext):
            os.remove(job + ext)
    env = dict(os.environ, OMP_NUM_THREADS="1", CCX_NPROC_EQUATION_SOLVER="1", CCX_NPROC_STIFFNESS="1", CCX_NPROC_RESULTS="1")
    env["PATH"] = os.path.dirname(os.path.abspath(ccx)) + os.pathsep + env["PATH"]
    t = time.time()
    p = subprocess.run([ccx, os.path.basename(job)], cwd=os.path.dirname(job), env=env, capture_output=True, text=True, timeout=limit, errors="replace")
    done = p.returncode == 0 and "Job finished" in p.stdout and "*ERROR" not in p.stdout
    vals = []
    if done:
        with open(job + ".dat", encoding="ascii") as f:
            vals = [float(x) for x in re.findall(r"[-+]?\d\.\d+E[-+]\d+", f.read())]
    return {"returncode": p.returncode, "finished": done, "seconds": round(time.time() - t, 1), "values": vals, "tail": p.stdout[-300:] if not done else ""}


def same(a, b):
    """结果文件只有 7 位有效数字：按位相同，或只差最后一位"""
    top = max((abs(x) for x in a), default=0.0)
    return bool(a) and len(a) == len(b) and max(abs(x - y) for x, y in zip(a, b)) <= 2e-6 * top


def main(old, new, out):
    os.makedirs(out, exist_ok=True)
    rows, ok = [], True
    for name, n, kind, fronts, crash in CASES:
        job = os.path.join(os.path.abspath(out), name)
        plate(job + ".inp", n, kind)
        a, b = run(old, job), run(new, job)
        good = b["finished"] and (not a["finished"] if crash else a["finished"] and same(a["values"], b["values"]))
        ok &= good
        rows.append({"case": name, "fronts": fronts, "ok": good, "old": {**a, "values": len(a["values"])}, "new": {**b, "values": len(b["values"])}})
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
        for ext in (".inp", ".frd", ".12d", ".cvg", ".sta"):
            if os.path.exists(job + ext):
                os.remove(job + ext)
    with open(os.path.join(out, "check.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
