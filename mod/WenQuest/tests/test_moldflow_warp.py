"""翘曲（细则-对标SW-23 第四步）：收缩应变 → CalculiX 线弹性（二阶四面体、3-2-1 约束）。
本征应变场取解析能算的两种：均匀收缩（第 5 条）、厚度方向线性变化（第 6 条，相当于上下模温不同时的冷却差）。"""
import numpy as np
import pytest
from test_moldflow_cool import need_fem, part_step
from wenquest import moldflow_warp as MW


def test_strain_from_shrink():
    assert abs(MW.strain_from_shrink(0.03) - ((0.97) ** (1 / 3) - 1)) < 1e-15


def test_needs_elastic_constants(tmp_path):
    with pytest.raises(ValueError):
        MW.run("x.step", str(tmp_path), strain=[0.0], cells=[[0, 0, 0]], E_MPa=None, nu=0.4)


@need_fem
def test_uniform_shrink_plate(tmp_path):
    """第 5 条：均匀收缩的平板（40 × 10 × 2 mm，线应变 −0.5 %），长度方向收缩 = L·ε（差 < 3 %），翘曲 ≈ 0。"""
    stp = part_step(str(tmp_path / "part.step"), (40, 10, 2))
    r, X, U, used = MW.run(stp, str(tmp_path / "u"), strain_fn=lambda P: np.full(len(P), -0.005), E_MPa=1800, nu=0.44, mesh=2.0)
    P, Uu = X[used], U[used]
    dx = Uu[P[:, 0] > 40 - 1e-6, 0].mean() - Uu[P[:, 0] < 1e-6, 0].mean()
    assert abs(dx / (-0.005 * 40) - 1) < 0.03, dx
    assert abs(r["shrink_lin"] + 0.005) < 1e-6 and r["warp_max_mm"] < 1e-5


@need_fem
def test_thickness_gradient_bends(tmp_path):
    """第 6 条：厚度方向线应变差 Δε（下面多缩），自由平板弯成球面，曲率 κ = Δε/h（无应力的相容变形，解析解精确），
    差 < 15 %（细则里留给“不对称模温 → 等效温差”这一步的近似；这里的有限元本身应到 1 % 以内）。
    中面节点的面外位移拟合二次曲面得两个方向的曲率；翘曲量（法向起伏）≈ κ/2·(L² + W²)/4。"""
    stp = part_step(str(tmp_path / "part.step"), (40, 10, 2))
    de, h = 0.002, 2.0
    r, X, U, used = MW.run(stp, str(tmp_path / "g"), strain_fn=lambda P: de * (P[:, 2] - h / 2) / h, E_MPa=1800, nu=0.44, mesh=2.0)
    P, Uu = X[used], U[used]
    mid = np.abs(P[:, 2] - h / 2) < 1e-6
    x, y, w = P[mid, 0], P[mid, 1], Uu[mid, 2]
    c, *_ = np.linalg.lstsq(np.c_[x * x, y * y, x * y, x, y, np.ones(len(x))], w, rcond=None)
    k = de / h
    assert abs(-2 * c[0] / k - 1) < 0.01 and abs(-2 * c[1] / k - 1) < 0.01, (c[:2], k)
    want = k / 2 * (40 ** 2 + 10 ** 2) / 4
    assert abs(r["warp_mm"] / want - 1) < 0.02, (r["warp_mm"], want)


from test_moldflow import box_stl, need_solver  # noqa: E402


@need_solver
@need_fem
def test_asymmetric_mold_temperature_bends(tmp_path):
    """细则-对标SW-23 验收第 6 条：上下半模模温不同（30 / 70 °C）的平板 20 × 6 × 2（PP 玻纤滑石，推荐料温，充填 1 s、保压 2 s、冷却 6 s），
    整条链（openInjMoldSim → 收缩率 → CalculiX）算出的曲率和热弯曲 κ = α·ΔT_等效/h 差 < 15 %。
    α 取这种料 Tait 固相 30–70 °C 的线胀系数（模拟里收缩就是按 Tait 算的）；ΔT_等效 = 模温差 × 零件导热在
    “零件 + 两边接触热阻 1/h_mold”里占的份额（稳态），k 取导热表 30–130 °C 的值 0.31。
    本机 OF8：手算 2.01e-3 /mm，算出 1.79e-3 /mm（−11 %）；两半模同温时曲率 < 0.2e-3。热的一面收缩多、凹向热的一面。"""
    import subprocess

    from wenquest import moldflow as MF
    from wenquest import moldflow_cool as MC

    mat = "pp_isoglass_h3v6009d"
    m = MF.materials()[mat]
    L, W, H, Ta, Tb = 20.0, 6.0, 2.0, 30.0, 70.0
    stl = box_stl(str(tmp_path / "b.stl"), L, W, H)
    s = MF.make_setup(stl=stl, inside=(10.013, 3.011, 1.007), gates=[(0, 3, 1, -1, 0, 0, 3.0)], vents=[],
                      cell=MF.cell_size(2.0, "coarse"), volume=L * W * H, material=mat, T_melt=m["T_melt_C"], T_mold=Ta,
                      mold_split={"axis": "z", "at": H / 2, "T_b": Tb}, Q=0.24, nproc=1,
                      pack={"stages": [[2.0, None]], "cool": 6.0, "T_eject": m["T_eject_C"]})
    case = MF.write_case(s, str(tmp_path / "c"))
    assert MF.run(case, timeout=4 * 3600) == 0
    (tmp_path / "p.geo").write_text(f'SetFactory("OpenCASCADE");\nBox(1) = {{0, 0, 0, {L}, {W}, {H}}};\n')
    subprocess.run([MC.gmsh_exe(), "p.geo", "-0", "-o", "part.step", "-format", "step"], cwd=str(tmp_path), check=True,
                   capture_output=True)
    _r, X, U, used = MW.warp_case(case, str(tmp_path / "part.step"), str(tmp_path / "warp"), mesh=1.0)
    P, Uu = X[used], U[used]
    mid = np.abs(P[:, 2] - H / 2) < 1e-6
    x, y, w = P[mid, 0], P[mid, 1], Uu[mid, 2]
    c, *_ = np.linalg.lstsq(np.c_[x * x, y * y, x * y, x, y, np.ones(len(x))], w, rcond=None)
    kappa = (c[0] + c[1])  # = κ（中面 w = κ/2·(x² + y²)，上凹为正）
    b = m["tait"]
    a = (MF.tait_v(b, Tb + 273.15, 0) / MF.tait_v(b, Ta + 273.15, 0) - 1) / (Tb - Ta) / 3
    k_part, hm = 0.31, s["h_mold"]
    frac = (H * 1e-3 / k_part) / (H * 1e-3 / k_part + 2 / hm)
    want = a * (Tb - Ta) * frac / H
    assert kappa > 0 and abs(kappa / want - 1) < 0.15, (kappa, want)
