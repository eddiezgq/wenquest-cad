"""模具冷却（细则-对标SW-23 第三步）：水路换热、模具块稳态传热、冷却时间公式。
有 gmsh 和 CalculiX（ccx）才跑模具块那几条（服务器的 moldflow-native 装了；本机没有就跳过）。"""
import math
import os
import shutil
import subprocess

import pytest

from wenquest import moldflow_cool as MC

need_fem = pytest.mark.skipif(not ((os.environ.get("WQ_GMSH") or shutil.which("gmsh")) and (os.environ.get("WQ_CCX") or shutil.which("ccx"))),
                              reason="没有 gmsh / ccx")


def test_water_props_nist():
    w = MC.water_props(30.0)
    assert w["rho"] == 995.65 and w["mu"] == 0.00079722 and w["k"] == 0.61439
    with pytest.raises(ValueError):
        MC.water_props(5.0)


def test_coolant_h_dittus_boelter():
    """细则-对标SW-23 验收第 4 条：换热系数 = Dittus–Boelter（Nu = 0.023 Re^0.8 Pr^0.4），手算核对。"""
    h, Re, Pr, u = MC.coolant_h(8.0, 5.0, 30.0)
    d, rho, mu, k, cp = 0.008, 995.65, 0.00079722, 0.61439, 4179.8
    u0 = 5.0 / 60000 / (math.pi * d * d / 4)
    Re0 = rho * u0 * d / mu
    Pr0 = cp * mu / k
    assert abs(u - u0) < 1e-12 and abs(Re / Re0 - 1) < 1e-12 and abs(Pr / Pr0 - 1) < 1e-12
    assert abs(h / (0.023 * Re0 ** 0.8 * Pr0 ** 0.4 * k / d) - 1) < 1e-12
    assert 8000 < h < 8500  # 8 mm 孔、5 L/min、30 °C 水：约 8.2 kW/(m²K)
    with pytest.raises(ValueError):
        MC.coolant_h(8.0, 0.5, 30.0)  # Re ≈ 1700，层流：不外推


def test_enthalpy_drop_constant_cp():
    cp = [(273.15, 1500.0), (673.15, 1500.0)]
    assert abs(MC.enthalpy_drop(cp, 230.0, 80.0) - 1500.0 * 150.0) < 1e-9


def test_cooling_time_formula():
    """平板冷却时间公式（一维导热级数首项）；和级数求和的中心温度对照，冷到顶出温度时差 < 1 %。"""
    h, a, Tm, Tw, Te = 2.0, 1e-7, 230.0, 50.0, 100.0
    t = MC.cooling_time(h, a, Tm, Tw, Te)
    H = h * 1e-3
    theta = sum(4 / (math.pi * (2 * n + 1)) * (-1) ** n * math.exp(-((2 * n + 1) * math.pi / H) ** 2 * a * t) for n in range(50))
    Tc = Tw + (Tm - Tw) * theta
    assert abs(Tc - Te) / (Tm - Tw) < 0.01, Tc


def part_step(path, size):
    """零件实体 STEP（用 gmsh 的 OpenCASCADE 生成一个长方体）。"""
    d = os.path.dirname(path)
    with open(os.path.join(d, "p.geo"), "w") as f:
        f.write('SetFactory("OpenCASCADE");\nBox(1) = {{0, 0, 0, {:g}, {:g}, {:g}}};\n'.format(*size))
    subprocess.run([MC.gmsh_exe(), "p.geo", "-0", "-o", os.path.basename(path), "-format", "step"], cwd=d, check=True,
                   capture_output=True)
    return path


@need_fem
def test_mold_slab_1d(tmp_path):
    """细则-对标SW-23 验收第 4 条：模具块退化成一维（零件占满 x、y，上下各一块 10 mm 厚的模板，外表面对流，四周绝热）：
    型腔面温度 = T_水 + q/h + q·L/k，差 < 3 %（线性温度场，一阶四面体是精确的）。"""
    stp = part_step(str(tmp_path / "part.step"), (20, 20, 2))
    q, h, Tc, L = 20000.0, 5000.0, 30.0, 10.0
    s = MC.make_cool_setup(part_step=stp, bbox=(0, 0, 0, 20, 20, 2), channels=[], margin=(0, 0, L), q=q,
                           outer_faces={"-z": (h, Tc), "+z": (h, Tc)}, mesh=2.0)
    r, _X, _T = MC.run(s, str(tmp_path / "slab"))
    want = Tc + q / h + q * L * 1e-3 / s["k"]
    assert abs(r["T_cavity_avg_C"] - want) / (want - Tc) < 0.03, (r["T_cavity_avg_C"], want)
    assert abs(r["heat_balance"]) < 0.02


@need_fem
def test_mold_two_channels_heat_balance(tmp_path):
    """两根水路（上下模各一根）：零件放出的热 = 水带走的热，差 < 2 %；上下对称，两根各带走一半；
    网格加密一倍，型腔面平均温升（比水温高多少）变化 < 2 %（本机 1.3 %）。"""
    stp = part_step(str(tmp_path / "part.step"), (20, 20, 2))
    ch = [{"p0": (0, 10, -12), "dir": "x", "d": 8.0, "flow": 5.0, "T": 30.0},
          {"p0": (0, 10, 14), "dir": "x", "d": 8.0, "flow": 5.0, "T": 30.0}]
    res = []
    for m in (2.0, 1.0):
        s = MC.make_cool_setup(part_step=stp, bbox=(0, 0, 0, 20, 20, 2), channels=[dict(c) for c in ch], margin=(10, 10, 20),
                               q=20000.0, mesh=m)
        r, _X, _T = MC.run(s, str(tmp_path / f"m{m}"))
        assert abs(r["heat_balance"]) < 0.02
        assert abs(r["Q_channels_W"][0] / r["Q_channels_W"][1] - 1) < 0.02
        assert r["T_cavity_min_C"] > 30.0 and r["T_cavity_max_C"] > r["T_cavity_avg_C"]
        res.append(r["T_cavity_avg_C"])
    assert abs(res[0] - res[1]) / (res[1] - 30.0) < 0.02, res
