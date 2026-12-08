"""填充分析预研：把 openInjMoldSim 自带验证算例（moldflow-probe.yml 跑出的 out/）和解析解、独立有限元解、实测型腔压力对照。
用法：python tools/moldflow_probe_check.py <解包后的 out 目录> <openInjMoldSim 源码的 tutorials 目录>"""
import glob
import math
import os
import re
import sys

import numpy as np

R, TUT = sys.argv[1], sys.argv[2]

def load(f):
    txt = re.sub(r"[()]", " ", open(f).read())
    rows = [list(map(float, l.split())) for l in txt.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    return np.array(rows)

def first(pat):
    g = sorted(glob.glob(pat))
    return g[0] if g else None

out = []
# 1 剪切粘度（Cross-WLF 虚拟流变仪，每个温度一份）。算例：间隙 1 mm、壁面 0.05 × 0.05 mm、动壁 1e-4 m/s → 剪切率 0.1 1/s、p = 60 MPa
def crosswlf(T, shr, p):
    n, Tau, D1, D2, D3, A1, A2 = 0.252, 30800.0, 4.76e10, 373.15, 0.51e-6, 25.7, 61.06
    e0 = D1 * math.exp(-A1 * (T - D2 - D3 * p) / (A2 + (T - D2)))
    return min(max(e0 / (1 + (e0 * shr / Tau) ** (1 - n)), 5.0), 1e7)  # etaMin / etaMax 截断（算例设定）

def field(f):
    t = open(f).read()
    m = re.search(r"internalField\s+uniform\s+([-\d.eE+]+)", t)
    if m:
        return np.array([float(m.group(1))])
    m = re.search(r"internalField\s+nonuniform\s+List<scalar>\s*\d+\s*\((.*?)\)\s*;", t, re.DOTALL)
    return np.array(m.group(1).split(), float)

for f in sorted(glob.glob(f"{R}/test_crossWLF_T*/postProcessing/forces/*/forces.dat")):
    Tc = float(re.search(r"crossWLF_T(\d+)", f).group(1))
    F = abs(load(f)[-1, 5])
    out.append((f"粘度（壁面力 / 面积 / 剪切率）{Tc:.0f} °C [Pa·s]", crosswlf(Tc + 273.15, 0.1, 60e6), F / (2.5e-9 * 0.1)))
    d = sorted(glob.glob(f"{R}/test_crossWLF_T{Tc:.0f}/[0-9]*"), key=lambda x: float(os.path.basename(x)))[-1]
    v, s_, T, p = (field(f"{d}/{k}") for k in ("visc", "shrRate", "T", "p"))
    ref = np.array([crosswlf(T[i % len(T)], s_[i % len(s_)], p[i % len(p)]) for i in range(len(v))])
    out.append((f"粘度逐格（按格子里的 T、剪切率、p 代公式）{Tc:.0f} °C：相对差最大值", 0.0, float(np.abs(v - ref).max() / ref.mean())))
# 2 剪切模量
d = first(f"{R}/test_shearModulus/0.0050*")
if d and os.path.exists(f"{d}/elSigDev"):
    txt = open(f"{d}/elSigDev").read()
    m = re.search(r"internalField\s+nonuniform\s+List<symmTensor>\s*\d+\s*\((.*?)\n\)\s*;", txt, re.DOTALL)
    if m:
        vals = np.array([list(map(float, l.strip("() ").split())) for l in m.group(1).strip().splitlines() if l.strip()])
        sim = vals[:, 1].mean()
    else:
        sim = float(re.search(r"internalField\s+uniform\s+\(([^)]*)\)", txt).group(1).split()[1])
    t = float(os.path.basename(d)) - 0.005
    out.append((f"弹性剪应力 xy 大小 [Pa]（{os.path.basename(d)} s）", 600e6 * 0.1 / 1e-3 * t, abs(sim)))
# 3 一维导热：和独立有限元解比
f = first(f"{R}/test_heatTransfer/postProcessing/probes/*/Tc")
if f:
    a = load(f); ref = np.loadtxt(f"{TUT}/test/heatTransfer/referenceTEvol.dat")
    ti = ref[:, 0][(ref[:, 0] >= a[0, 0]) & (ref[:, 0] <= a[-1, 0])]
    d = np.interp(ti, a[:, 0], a[:, 1]) - np.interp(ti, ref[:, 0], ref[:, 1])
    out.append(("导热：中心温度和有限元参考解最大差 [°C]", 0.0, float(np.abs(d).max())))
    out.append(("导热：t=6 s 中心温度 [°C]", float(np.interp(6, ref[:, 0], ref[:, 1])), float(np.interp(6, a[:, 0], a[:, 1]))))
# 4 Tait 状态方程
pf = first(f"{R}/test_taitEq/postProcessing/probes/*/p")
if pf:
    P, Tc, rho = (load(pf[:-1] + k) for k in ("p", "Tc", "rho"))
    def tait(T, p):
        b5, b6, C = 373.0, 5.1e-7, 0.0894
        if T > b5 + b6 * p: v0, B = 9.76e-4 + 5.8e-7 * (T - b5), 1.67e8 * math.exp(-3.6e-3 * (T - b5))
        else: v0, B = 9.76e-4 + 2.3e-7 * (T - b5), 2.6e8 * math.exp(-3.0e-3 * (T - b5))
        return v0 * (1 - C * math.log(1 + p / B))
    k = min(len(P), len(Tc), len(rho))
    rr = np.array([1 / tait(Tc[i, 1] + 273.15, P[i, 1]) for i in range(k)])
    rel = np.abs(rr - rho[:k, 1]) / rr
    out.append(("Tait：密度相对差最大值", 0.0, float(rel.max())))
    out.append(("Tait：末时刻密度 [kg/m³]", float(rr[-1]), float(rho[k - 1, 1])))
# 5 fill_pack：三个测点压力和实测比
pfs = sorted(glob.glob(f"{R}/demo_fill_pack/postProcessing/probes/*/p"), key=lambda f: float(f.split("/")[-2]))
if pfs:
    a = np.vstack([load(f) for f in pfs]); e = np.loadtxt(f"{TUT}/demo/fill_pack/fim_01_01_F_00_01_08.txt")
    for j in (2, 3):
        te = e[:, 0][(e[:, 0] <= a[-1, 0])]
        # 压力开始上升（>1.5 bar）的时刻 = 熔体到达测点
        arr = lambda t, y: float(t[np.argmax(y > 5e5)]) if (y > 5e5).any() else float("nan")
        out.append((f"P{j} 熔体到达时间 [s]（实测 / 模拟）", arr(e[:, 0], e[:, j]), arr(a[:, 0], a[:, j])))
        pk = np.interp(te, a[:, 0], a[:, j]); out.append((f"P{j} 最大压力 [MPa]（实测 / 模拟，到 {a[-1,0]:.2f} s）",
                    float(np.interp(te, e[:, 0], e[:, j]).max() / 1e6), float(pk.max() / 1e6)))
for n, ref, sim in out:
    rel = "" if ref == 0 else f"  相对差 {abs(sim-ref)/abs(ref):.2e}"
    print(f"{n}: 参考 {ref:.6g}  模拟 {sim:.6g}{rel}")
