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
