"""填充分析的翘曲（细则-对标SW-23 第四步）：保压、冷却结束时每个格子的体积收缩率 → 零件脱模后的变形（CalculiX 线弹性）。

做法：
- 收缩应变：格子的体积收缩率 S_v（moldflow.pack_results）→ 线应变 ε = (1 − S_v)^(1/3) − 1（各向同性，不算纤维取向）。
- 零件网格：gmsh 二阶四面体（C3D10，弯曲才算得准）。格子值按最近的格子中心搬到节点上。
- 本征应变借“热膨胀”加进去：膨胀系数 1、参考温度 0、节点“温度” = ε。
- 约束 3-2-1（不加多余约束）：一个角点三向、沿 x 最远一点两向、沿 y 最远一点一向，只去掉刚体运动。
- 材料：弹性模量 E1、泊松比 ν12（出处的报告）；E 对各向同性本征应变下的变形没影响，ν 有影响。
结果：节点位移、最大位移、面外翘曲（去掉最佳拟合平面后的起伏，按零件最薄的方向）。
"""
import json
import os
import subprocess

import numpy as np

from . import moldflow_cool as MC
from .i18n import tr

# CalculiX C3D10 的边中点顺序（0 起）：(0,1) (1,2) (2,0) (0,3) (1,3) (2,3)
EDGES10 = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))


def write_geo(step, d, mesh):
    with open(os.path.join(d, "part.geo"), "w", encoding="utf-8") as f:
        f.write('SetFactory("OpenCASCADE");\n'
                f'v() = ShapeFromFile("{os.path.basename(step)}");\n'
                "Physical Volume(1) = Volume{:};\n"
                f"Mesh.CharacteristicLengthMax = {mesh};\nMesh.ElementOrder = 2;\nMesh.SecondOrderLinear = 1;\n"
                "Mesh.MshFileVersion = 2.2;\n")


def read_msh10(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        txt = f.read()
    nb = txt[txt.index("$Nodes") + 7:txt.index("$EndNodes")].split("\n", 1)[1]
    arr = np.array(nb.split(), float).reshape(-1, 4)
    ids = arr[:, 0].astype(int)
    X = np.zeros((ids.max() + 1, 3))
    X[ids] = arr[:, 1:]
    els = []
    for ln in txt[txt.index("$Elements") + 10:txt.index("$EndElements")].split("\n")[1:]:
        t = ln.split()
        if len(t) > 3 and int(t[1]) == 11:  # 十节点四面体
            nt = int(t[2])
            els.append([int(x) for x in t[3 + nt:]])
    return X, np.array(els, int)


def to_ccx_order(X, el):
    """gmsh 十节点四面体 → CalculiX C3D10：边中点按几何位置配（不依赖两边的编号约定）。"""
    v, mids = el[:4], el[4:]
    out = list(v)
    for a, b in EDGES10:
        m = (X[v[a]] + X[v[b]]) / 2
        out.append(int(mids[np.argmin(np.linalg.norm(X[mids] - m, axis=1))]))
    return out


def nearest(src_pts, src_val, dst_pts):
    try:
        from scipy.spatial import cKDTree
        return src_val[cKDTree(src_pts).query(dst_pts)[1]]
    except ImportError:
        out = np.empty(len(dst_pts))
        for i in range(0, len(dst_pts), 2000):
            d = np.linalg.norm(dst_pts[i:i + 2000, None, :] - src_pts[None, :, :], axis=2)
            out[i:i + 2000] = src_val[np.argmin(d, axis=1)]
        return out


def fix_321(X, used):
    P = X[used]
    lo, hi = P.min(0), P.max(0)
    n1 = used[np.argmin(np.linalg.norm(P - lo, axis=1))]
    n2 = used[np.argmin(np.linalg.norm(P - np.array([hi[0], X[n1, 1], X[n1, 2]]), axis=1))]
    n3 = used[np.argmin(np.linalg.norm(P - np.array([X[n1, 0], hi[1], X[n1, 2]]), axis=1))]
    return [(n1, 1, 3), (n2, 2, 3), (n3, 3, 3)]


def run(step, d, strain=None, cells=None, E_MPa=None, nu=None, mesh=1.0, strain_fn=None, timeout=3600):
    """step：零件 STEP（mm）；cells：格子中心 (n, 3)（mm）；strain：各格子线应变；或 strain_fn(X 节点 mm) → 应变。"""
    if E_MPa is None or nu is None:
        raise ValueError(tr("翘曲要材料的弹性模量和泊松比（材料库里没有就不能算，不估）", "Warpage needs Young's modulus and Poisson's ratio of the material (not in the library means it cannot be calculated; values are not estimated)"))
    os.makedirs(d, exist_ok=True)
    import shutil
    shutil.copy(step, os.path.join(d, os.path.basename(step)))
    write_geo(step, d, mesh)
    r = subprocess.run([MC.gmsh_exe(), "part.geo", "-3", "-o", "part.msh", "-format", "msh2"], cwd=d,
                       capture_output=True, text=True, timeout=timeout, check=False)
    with open(os.path.join(d, "log.gmsh"), "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    X, els = read_msh10(os.path.join(d, "part.msh"))
    if not len(els):
        raise RuntimeError(tr("gmsh 没出十节点四面体：", "gmsh made no 10-node tetrahedra: ") + (r.stdout + r.stderr)[-1500:])
    els = np.array([to_ccx_order(X, e) for e in els])
    used = np.unique(els)
    eps = strain_fn(X[used]) if strain_fn is not None else nearest(np.asarray(cells, float), np.asarray(strain, float), X[used])
    lines = ["*HEADING", "WenQuest warpage (eigenstrain via thermal expansion)", "*NODE, NSET=NALL"]
    lines += [f"{i}, {X[i, 0]:.9g}, {X[i, 1]:.9g}, {X[i, 2]:.9g}" for i in used]
    lines.append("*ELEMENT, TYPE=C3D10, ELSET=EALL")
    lines += [f"{k + 1}, " + ", ".join(map(str, e)) for k, e in enumerate(els)]
    lines += ["*MATERIAL, NAME=PLASTIC", "*ELASTIC", f"{E_MPa}, {nu}", "*EXPANSION, ZERO=0.", "1.",
              "*SOLID SECTION, ELSET=EALL, MATERIAL=PLASTIC",
              "*INITIAL CONDITIONS, TYPE=TEMPERATURE", "NALL, 0.", "*BOUNDARY"]
    lines += [f"{n}, {a}, {b}" for n, a, b in fix_321(X, used)]
    lines += ["*STEP", "*STATIC, SOLVER=SPOOLES", "*TEMPERATURE"]
    lines += [f"{i}, {e:.9g}" for i, e in zip(used, eps)]
    lines += ["*NODE PRINT, NSET=NALL", "U", "*NODE FILE", "U", "*END STEP"]
    with open(os.path.join(d, "part.inp"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    r = subprocess.run([MC.ccx_exe(), "-i", "part"], cwd=d, capture_output=True, text=True, timeout=timeout, check=False,
                       env=dict(os.environ, OMP_NUM_THREADS=str(os.cpu_count() or 1)))
    with open(os.path.join(d, "log.ccx"), "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    U = read_u(os.path.join(d, "part.dat"), X.shape[0])
    if U is None:
        raise RuntimeError(tr("CalculiX 没算出位移，见 log.ccx", "CalculiX gave no displacements; see log.ccx"))
    P, Uu = X[used], U[used]
    res = {"n_nodes": len(used), "n_elements": len(els), "u_max_mm": float(np.linalg.norm(Uu, axis=1).max()),
           "strain_avg": float(np.mean(eps))}
    fl = flatness(P, Uu)
    res.update({k: v for k, v in fl.items() if k != "W"})
    with open(os.path.join(d, "warp.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return res, X, U, used


def flatness(P, U):
    """翘曲量：位移去掉“均匀收缩 + 刚体平移转动”（最小二乘，7 个未知数）后剩下的部分，报最大值；
    另报零件最薄方向（法向）上这部分的起伏（最高 − 最低）。均匀收缩的零件两者都是 0。"""
    c = P.mean(0)
    r = P - c
    n = len(P)
    A = np.zeros((3 * n, 7))
    A[0::3, 0], A[1::3, 0], A[2::3, 0] = r[:, 0], r[:, 1], r[:, 2]        # 均匀缩放 s
    for k in range(3):
        A[k::3, 1 + k] = 1.0                                              # 平移
    # 小转动 ω × r
    A[0::3, 5], A[0::3, 6] = r[:, 2], -r[:, 1]
    A[1::3, 4], A[1::3, 6] = -r[:, 2], r[:, 0]
    A[2::3, 4], A[2::3, 5] = r[:, 1], -r[:, 0]
    coef, *_ = np.linalg.lstsq(A, U.reshape(-1), rcond=None)
    W = (U.reshape(-1) - A @ coef).reshape(-1, 3)
    ax = int(np.argmin(P.max(0) - P.min(0)))
    return {"shrink_lin": float(coef[0]), "warp_max_mm": float(np.linalg.norm(W, axis=1).max()),
            "normal_axis": "xyz"[ax], "warp_mm": float(W[:, ax].max() - W[:, ax].min()), "W": W}


def read_u(path, n):
    if not os.path.exists(path):
        return None
    U = np.zeros((n, 3))
    got = False
    with open(path, encoding="utf-8", errors="ignore") as f:
        for ln in f:
            t = ln.split()
            if len(t) == 4:
                try:
                    U[int(t[0])] = [float(x) for x in t[1:]]
                    got = True
                except ValueError:
                    pass
    return U if got else None


def strain_from_shrink(Sv):
    """体积收缩率 → 线应变（各向同性）。"""
    return np.cbrt(1.0 - np.asarray(Sv, float)) - 1.0


def warp_case(case, step, d, mesh=1.0):
    """填充分析算例（算过保压、冷却）→ 翘曲：每个格子的体积收缩率按最近格子中心搬到零件网格上。"""
    from . import moldflow as MF

    s = MF._setup(case)
    m = MF.materials()[s["material"]]
    mech = m.get("mech") or {}
    if "E1_MPa" not in mech or "nu12" not in mech:
        raise ValueError(tr(f"材料 {m.get('name', s['material'])} 没有弹性模量、泊松比的出处，不算翘曲", f"No source for Young's modulus and Poisson's ratio of {m.get('name', s['material'])}; warpage is not calculated"))
    pr = MF.pack_results(case)
    if pr is None:
        raise ValueError(tr("要先算保压、冷却", "Calculate packing and cooling first"))
    C = MF.read_field(os.path.join(case, "0", "C")) * 1e3
    ok = np.isfinite(pr["shrink"])  # 困气的格子不用
    return run(step, d, strain=strain_from_shrink(pr["shrink"][ok]), cells=C[ok], E_MPa=mech["E1_MPa"], nu=mech["nu12"], mesh=mesh)
