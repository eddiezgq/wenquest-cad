"""第十四轮（细则-对标SW-14）：塑料填充分析和手算对照。

要真求解器（openInjMoldSim + OpenFOAM 7）：本机 Linux / WSL，或者设 WQ_MOLDFLOW_RUN 用容器
（moldflow.yml 工作流就是这样跑的）。求解器不在时这些用例跳过（标记 moldflow），不在时只跑最后几个不用求解器的。

手算用“测试用牛顿流体”（粘度恒为 μ）、模具温度 = 熔体温度（等温）：
- 直条（两侧对称面 = 无限宽平板间流动）：充填时间 = V / Q；浇口压力 Δp = 12 μ Q x / (W h³)（x = 熔体流过的长度）；
  锁模力（顶面）= Δp · x · W / 2。有限体积法壁厚方向 N 格时压力比精确解低约 1 / (1 + 2N²)，再加流动前沿
  一两格的混合区，N = 8 时总共低 3–5 %：容差 5 %。
- 中心浇口圆盘（四分之一，两侧对称面）：Δp = 6 μ Q ln(r / r0) / (π h³)。
- 熔接线：两端各一个浇口、流量 Q1、Q2：相遇在离第一个浇口 L·Q1 / (Q1 + Q2) 处。
- 气穴：一端浇口，最后充满的另一端。
- 短射：给流量、注射压力上限 p_max，到上限时前沿走到 x = p_max W h³ / (12 μ Q)，充满比例 x / L。
"""

import math
import os

import pytest

from wenquest import moldflow as MF

MU = 1000.0  # Pa·s


def _solver():
    ok, _why = MF.available()
    return ok


need_solver = pytest.mark.skipif(not _solver(), reason="没有 openInjMoldSim（见 moldflow.yml）")


def box_stl(path, L, W, H):
    quads = [((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)),
             ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)), ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),
             ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))]
    with open(path, "w") as f:
        f.write("solid part\n")
        for a, b, c, d in quads:
            for tri in ((a, b, c), (a, c, d)):
                f.write(" facet normal 0 0 0\n  outer loop\n")
                for p in tri:
                    f.write("   vertex %.9g %.9g %.9g\n" % (p[0] * L, p[1] * W, p[2] * H))
                f.write("  endloop\n endfacet\n")
        f.write("endsolid part\n")
    return path


def strip(tmp, name, N, L=40.0, H=2.0, Q=None, gates=None, **kw):
    """直条：长 L、厚 H，宽 W = 4 格（两侧对称面），壁厚方向 N 格。"""
    cell = H / N
    W = 4 * cell
    stl = box_stl(os.path.join(tmp, name + ".stl"), L, W, H)
    if Q is None:
        Q = L * W * H / 1000.0  # 1 s 充满
    s = MF.make_setup(stl=stl, inside=(L / 2 + 0.013 * cell, W / 2 + 0.011 * cell, H / 2 + 0.007 * cell),
                      gates=gates or [(0, W / 2, H / 2, -1, 0, 0, max(W, H))], cell=cell, volume=L * W * H,
                      material="newtonian_test", mu=MU, T_melt=200, T_mold=200, Q=Q, n_writes=50,
                      symmetry=[(L / 2, 0, H / 2, 0, -1, 0, L), (L / 2, W, H / 2, 0, 1, 0, L)], **kw)
    case = MF.write_case(s, os.path.join(tmp, name))
    assert MF.run(case, timeout=3 * 3600) == 0, open(os.path.join(case, "log.wq"), encoding="utf-8", errors="replace").read()[-2000:]
    return MF.results(case), dict(L=L, W=W, H=H, Q=Q, cell=cell, N=N)


@pytest.fixture(scope="module")
def strip8(tmp_path_factory):
    return strip(str(tmp_path_factory.mktemp("s8")), "strip8", 8)


def dp_plate(g, x):
    """平板间泊肃叶流：流过长度 x 的压降（Pa）。"""
    return 12 * MU * g["Q"] * 1e-6 * x * 1e-3 / (g["W"] * 1e-3 * (g["H"] * 1e-3) ** 3)


@need_solver
def test_strip_fill_time(strip8):
    r, g = strip8
    s = r["summary"]
    assert abs(s["volume_mm3"] - g["L"] * g["W"] * g["H"]) / (g["L"] * g["W"] * g["H"]) < 1e-6  # 网格体积和零件一样
    assert not s["short_shot"]
    assert abs(s["fill_time_s"] - 1.0) < 0.02


@need_solver
def test_strip_pressure_and_clamp(strip8):
    r, g = strip8
    s = r["summary"]
    x98 = 0.98 * g["L"]
    dp = dp_plate(g, x98) / 1e6
    assert abs(s["p_inlet_end_MPa"] - dp) / dp < 0.05, (s["p_inlet_end_MPa"], dp)
    clamp = dp * 1e6 * x98 * 1e-3 * g["W"] * 1e-3 / 2 / 1e3  # kN
    assert abs(s["clamp_force_kN"] - clamp) / clamp < 0.05, (s["clamp_force_kN"], clamp)
    # 压力沿时间线性上升（前沿每走一段，压降按比例加）：40 %、70 % 两个时刻
    ip = r["inlet_p"]
    for t in (0.4, 0.7):
        p = (float(__import__("numpy").interp(t, ip[:, 0], ip[:, 1])) - r["setup"]["p_air"]) / 1e6
        want = dp_plate(g, t * g["L"]) / 1e6
        assert abs(p - want) / want < 0.06, (t, p, want)


@need_solver
def test_strip_air_trap_at_far_end(strip8):
    r, g = strip8
    A = r["C"][r["air_trap"]] * 1e3
    assert len(A) > 0 and A[:, 0].min() > g["L"] - 1.0  # 最后 1 mm 里
    assert r["summary"]["weld_cells"] == 0


@need_solver
def test_square_duct_air_only_at_far_end(tmp_path):
    """和 bench 界面验收同一个算例（细则-对标SW-22 第七节）：40 × 2 × 2 方管、四面是壁、中等网格（壁厚 6 格）、自动排气口，
    浇口在一端。空气只该被赶到远端；OpenFOAM 8 版第一次在 x ≈ 10 mm 的棱角格子里报出气穴。"""
    stl = box_stl(str(tmp_path / "duct.stl"), 40, 2, 2)
    s = MF.make_setup(stl=stl, inside=(20.013, 1.011, 1.007), gates=[(0, 1, 1, -1, 0, 0)], vents=[],
                      cell=MF.cell_size(2.0, "medium"), volume=160, material="newtonian_test", mu=MU,
                      T_melt=200, T_mold=200, Q=0.16, nproc=1)
    case = MF.write_case(s, str(tmp_path / "duct"))
    assert MF.run(case, timeout=3 * 3600) == 0
    r = MF.results(case)
    A = r["C"][r["air_trap"]] * 1e3
    assert len(A) > 0 and A[:, 0].min() > 38, (A[:, 0].min(), len(A))


@need_solver
@pytest.mark.parametrize("share", [0.5, 0.25])
def test_weld_line_position(tmp_path, share):
    L, H, N = 40.0, 2.0, 4
    cell = H / N
    W = 4 * cell
    gates = [(0, W / 2, H / 2, -1, 0, 0, max(W, H)), (L, W / 2, H / 2, 1, 0, 0, max(W, H))]
    r, g = strip(str(tmp_path), "weld", N, gates=gates, gate_share=[share, 1 - share])
    xs = r["C"][r["weld"]][:, 0] * 1e3
    assert len(xs) > 0
    want = L * share
    assert abs(xs.mean() - want) <= cell + 1e-9, (xs.mean(), want)
    # 气穴也在熔接处（两股熔体之间的空气）
    A = r["C"][r["air_trap"]][:, 0] * 1e3
    assert len(A) and abs(A.mean() - want) <= 2 * cell


@need_solver
def test_short_shot_pressure_limit(tmp_path):
    L, H, N = 40.0, 2.0, 6
    cell = H / N
    W = 4 * cell
    Q = L * W * H / 1000.0
    g = dict(L=L, W=W, H=H, Q=Q)
    pmax = 0.5 * dp_plate(g, L) / 1e6  # 只够走一半
    r, g = strip(str(tmp_path), "limit", N, p_max=pmax)
    s = r["summary"]
    assert s["short_shot"] and s.get("over_pressure")
    assert abs(s["filled_pct"] / 100 - 0.5) < 0.04, s["filled_pct"]  # 算出的压力偏低几个百分点 → 走得稍远


def sector_stl(path, r0, R, H, n=96):
    """四分之一圆环（0°–90°）的 STL：顶、底、内外圆柱面（各 n 段）、两个侧平面。法向朝外。"""
    ang = [math.pi / 2 * k / n for k in range(n + 1)]
    tris = []
    for a0, a1 in zip(ang, ang[1:]):
        def P(r, a, z):
            return (r * math.cos(a), r * math.sin(a), z)
        i0, i1, o0, o1 = P(r0, a0, 0), P(r0, a1, 0), P(R, a0, 0), P(R, a1, 0)
        I0, I1, O0, O1 = P(r0, a0, H), P(r0, a1, H), P(R, a0, H), P(R, a1, H)
        tris += [(i0, i1, o1), (i0, o1, o0)]          # 底（朝 −z）
        tris += [(I0, O0, O1), (I0, O1, I1)]          # 顶
        tris += [(o0, o1, O1), (o0, O1, O0)]          # 外圆柱
        tris += [(i0, I0, I1), (i0, I1, i1)]          # 内圆柱（朝轴心）
    a, b = ang[0], ang[-1]
    tris += [((r0, 0, 0), (R, 0, 0), (R, 0, H)), ((r0, 0, 0), (R, 0, H), (r0, 0, H))]  # y = 0 面
    tris += [((0, r0, 0), (0, r0, H), (0, R, H)), ((0, r0, 0), (0, R, H), (0, R, 0))]  # x = 0 面
    _ = (a, b)
    with open(path, "w") as f:
        f.write("solid part\n")
        for t in tris:
            f.write(" facet normal 0 0 0\n  outer loop\n")
            for p in t:
                f.write("   vertex %.9g %.9g %.9g\n" % p)
            f.write("  endloop\n endfacet\n")
        f.write("endsolid part\n")
    return path


@need_solver
def test_center_gated_disk(tmp_path):
    R, r0, H, N = 10.0, 3.0, 1.5, 6  # 浇口半径是壁厚的 2 倍：浇口附近才算得上“薄壁径向流”
    cell = H / N
    stl = sector_stl(str(tmp_path / "disk.stl"), r0, R, H)
    Vq = math.pi * (R * R - r0 * r0) * H / 4
    Qq = Vq / 1000.0  # 四分之一 1 s 充满
    s = MF.make_setup(stl=stl, inside=(R * 0.5 + 0.013 * cell, R * 0.5 + 0.011 * cell, H / 2 + 0.007 * cell),
                      gates=[(0, 0, H / 2, -0.70710678, -0.70710678, 0, r0 + 0.1, 0.72)], cell=cell, volume=Vq,
                      material="newtonian_test", mu=MU, T_melt=200, T_mold=200, Q=Qq, n_writes=50,
                      vents=[(R * 0.70710678, R * 0.70710678, H / 2, 0.70710678, 0.70710678, 0, R + 1, 0.72)],  # 外圈一整圈出气
                      symmetry=[(R / 2, 0, H / 2, 0, -1, 0, R), (0, R / 2, H / 2, -1, 0, 0, R)])
    case = MF.write_case(s, str(tmp_path / "disk"))
    assert MF.run(case, timeout=3 * 3600) == 0
    r = MF.results(case)
    sm = r["summary"]
    assert abs(sm["volume_mm3"] - Vq) / Vq < 0.01  # 曲面贴合后的网格体积
    # 外圈开了出气口：熔体到了外圈会漏出去一点，所以“充满”按注进去的量够了、充满比例 ≥ 98 % 算（细则-14 偏差）
    assert not sm["short_shot"] and sm["fill_time_s"] >= sm["volume_mm3"] / 1000 / Qq - 1e-9
    # 充满 98 % 时前沿半径 r98：四分之一圆环面积 × 0.98
    r98 = math.sqrt(r0 * r0 + 0.98 * (R * R - r0 * r0))
    dp = 6 * MU * 4 * Qq * 1e-6 * math.log(r98 / r0) / (math.pi * (H * 1e-3) ** 3) / 1e6
    assert abs(sm["p_inlet_end_MPa"] - dp) / dp < 0.05, (sm["p_inlet_end_MPa"], dp)
    # 充填过程中：充满 50 %、80 %、95 % 时浇口压力和 ln(r / r0) 公式
    import numpy as np

    fv, ip = r["fill_curve"], r["inlet_p"]
    for f in (0.5, 0.8, 0.95):
        t = float(np.interp(f, fv[:, 1], fv[:, 0]))
        rf = math.sqrt(r0 * r0 + f * (R * R - r0 * r0))
        want = 6 * MU * 4 * Qq * 1e-6 * math.log(rf / r0) / (math.pi * (H * 1e-3) ** 3) / 1e6
        got = (float(np.interp(t, ip[:, 0], ip[:, 1])) - r["setup"]["p_air"]) / 1e6
        assert abs(got - want) / want < 0.05, (f, got, want)


# ---------------------------------------------------------------- 不用求解器的

def test_newtonian_test_fluid_files():
    f = MF.newtonian_files(1234.0)
    tp = f["thermophysicalProperties.poly"]
    assert "n 1;" in tp and "D1 2468;" in tp and "A1 0;" in tp  # η = D1 / 2
    assert "newtonian_test" in MF.materials() and MF.materials()["newtonian_test"]["test"]


def test_materials_have_sources():
    for k, m in MF.materials().items():
        assert m["source"], k
        if not m.get("test"):
            for fn in ("thermophysicalProperties.poly", "cpTable", "kappaTable", "solidificationProperties"):
                assert os.path.exists(os.path.join(m["dir"], fn)), (k, fn)


REAL = sorted(k for k, m in MF.materials().items() if not m.get("test"))


def _poly(mid):
    with open(os.path.join(MF.materials()[mid]["dir"], "thermophysicalProperties.poly"), encoding="utf-8") as f:
        txt = f.read()
    out = {}
    for k in MF.MATERIAL_KEYS + MF.TAIT_KEYS + ("TnoFlow",):
        m = __import__("re").search(rf"^\s*{k}\s+([-+0-9.eE]+)\s*;", txt, flags=__import__("re").MULTILINE)
        out[k] = float(m.group(1))
    return out


def test_material_library_size():
    """细则-对标SW-23 第 5 条：材料库至少 5 种真材料，每种带出处。"""
    assert len(REAL) >= 5, REAL


@pytest.mark.parametrize("mid", REAL)
def test_material_files_match_source(mid):
    """细则-对标SW-23 验收第 8 条：物性文件里的 Cross-WLF、Tait 和出处的数一样；用出处的一个数据点核对粘度和比容。"""
    m, f = MF.materials()[mid], _poly(mid)
    if "cross_wlf" not in m:  # 聚苯乙烯：出处是 openInjMoldSim 的 fill_pack 算例文件本身
        return
    for k, v in list(m["cross_wlf"].items()) + list(m["tait"].items()):
        assert abs(f[k] - v) <= 1e-12 * max(1.0, abs(v)), (mid, k, f[k], v)
    assert abs(f["TnoFlow"] - (m["Ttrans_C"] + 273.15)) < 1e-9
    # 粘度：料温、剪切速率 1000 1/s，Cross-WLF 照公式算（文件里的数和出处的数各算一遍）
    def eta(c, T, gd=1000.0, p=0.0):
        Ts = c["D2"] + c["D3"] * p
        e0 = c["D1"] * math.exp(-c["A1"] * (T - Ts) / (c["A2"] + T - Ts))
        return e0 / (1 + (e0 * gd / c["Tau"]) ** (1 - c["n"]))
    T = m["T_melt_C"] + 273.15
    assert abs(eta(f, T) / eta(m["cross_wlf"], T) - 1) < 1e-6
    # 比容：出处另给的实测熔体密度（推荐料温、常压）和固体密度（室温、常压）。Tait 是对实测 pvT 的拟合，
    # 五份报告里熔体差 ≤ 0.04 %、固体差 ≤ 0.32 %（PA12、PP 碳酸钙两份熔体到 4 位小数一致）
    # （出处没给密度的材料——ABS 论文附录——只核对文件和出处一致）
    if "rho_melt_gcc" in m:
        rho_m = 1e-3 / MF.tait_v(f, T, 0.0)
        rho_s = 1e-3 / MF.tait_v(f, 298.15, 0.0)
        assert abs(rho_m / m["rho_melt_gcc"] - 1) < 5e-4, (mid, rho_m, m["rho_melt_gcc"])
        assert abs(rho_s / m["rho_solid_gcc"] - 1) < 4e-3, (mid, rho_s, m["rho_solid_gcc"])
    # 比热、导热表：温度从低到高、都是正数
    for fn in ("cpTable", "kappaTable"):
        with open(os.path.join(m["dir"], fn), encoding="utf-8") as fh:
            Ts = [float(x) for x in __import__("re").findall(r"^\(([0-9.eE+-]+)\(", fh.read(), flags=__import__("re").MULTILINE)]
        assert len(Ts) >= 2 and Ts == sorted(Ts), (mid, fn)


def test_case_files(tmp_path):
    stl = box_stl(str(tmp_path / "b.stl"), 20, 10, 2)
    s = MF.make_setup(stl=stl, inside=(10.1, 5.1, 1.1), gates=[(0, 5, 1, -1, 0, 0, 3), (20, 5, 1, 1, 0, 0, 3)],
                      cell=0.5, volume=400, material="ps_styron678e", Q=2.0, gate_share=[0.25, 0.75])
    assert abs(s["end_time"] - 1.3 * 0.4 / 2.0) < 1e-12
    case = MF.write_case(s, str(tmp_path / "c"))
    u = open(os.path.join(case, "0.orig", "U"), encoding="utf-8").read()
    assert "volumetricFlowRate constant 5e-07" in u and "volumetricFlowRate constant 1.5e-06" in u
    ts = open(os.path.join(case, "system", "topoSetDict"), encoding="utf-8").read()
    assert ts.count("normalToFace") == 2
    assert "Vietri" in MF.materials()["ps_styron678e"]["source"]
    assert os.path.exists(os.path.join(case, "constant", "cpTable"))
    assert MF.auto_vent(stl, [(0, 5, 1)])[0] == 20  # 默认出气口：离浇口最远的一端
    assert MF.THICK_CELLS == {"coarse": 4, "medium": 6, "fine": 8}
    t = MF.make_setup(stl=stl, inside=(10.1, 5.1, 1.1), gates=[(0, 5, 1)], cell=0.5, volume=400, mode="time", fill_time=0.5)
    assert abs(t["Q"] - 0.8) < 1e-12 and abs(t["end_time"] - 0.65) < 1e-12  # 给充填时间：流量 = 0.4 cm³ / 0.5 s
    with pytest.raises(ValueError):
        MF.make_setup(stl=stl, inside=(10.1, 5.1, 1.1), gates=[(0, 5, 1)], cell=0.5, volume=400, mode="pressure")
    assert abs(MF.cell_size(3.0, "medium") - 0.5) < 1e-12


def test_windows_paths_to_wsl():
    # 算例放在 WSL 自己的文件系统里（\\wsl$\发行版\…），或者 C 盘（/mnt/c/…）
    assert MF._win_to_wsl("\\\\wsl$\\Ubuntu\\home\\me\\WenQuestFill\\a_b") == "/home/me/WenQuestFill/a_b"
    assert MF._win_to_wsl("\\\\wsl.localhost\\Ubuntu-20.04\\root\\x") == "/root/x"
    if os.name != "nt":
        assert MF.default_base() is None



def test_bluecfd_command(monkeypatch):
    """细则-对标SW-22 第七节：Windows 原生（blueCFD-Core）的命令行：MSYS2 的 bash，算例路径换成 /c/… 的写法。"""
    assert MF._win_to_msys("C:\\Users\\me\\WenQuestFill\\a b") == "/c/Users/me/WenQuestFill/a b"
    monkeypatch.delenv("WQ_MOLDFLOW_RUN", raising=False)
    monkeypatch.setattr(MF, "BACKEND", "bluecfd")
    cmd = MF.command("D:\\work\\case1", "bash ./Allrun")
    assert cmd[0].endswith("env.exe") and "MSYSTEM=MINGW64" in cmd and cmd[-3:-1] == ["-l", "-c"]
    assert "cd /d/work/case1;" in cmd[-1] and cmd[-1].endswith("bash ./Allrun")


def test_openfoam_safe_paths(tmp_path):
    """细则-对标SW-22 第七节：OpenFOAM 不认带空格的路径（blockMesh 报 fileName::stripInvalid 退出），中文在 Windows 上也靠不住。"""
    assert MF._of_safe("/home/me/WenQuestFill/a_b") and not MF._of_safe("/home/张 三/x") and not MF._of_safe("/home/a b")
    assert MF.safe_dir(str(tmp_path)) == str(tmp_path) or not MF._of_safe(str(tmp_path))
    assert MF._of_safe(MF.safe_dir("/home/a b/WenQuestFill"))
    a, b = MF.safe_name("我的 零件_Fill"), MF.safe_name("你的 零件_Fill")
    assert MF._of_safe(a) and MF._of_safe(b) and a != b
    assert MF.safe_name("Strip_Fill") == "Strip_Fill"


@need_solver
def test_runs_when_user_dir_has_spaces(tmp_path):
    """用户目录带空格、文件名带中文时也能算（问渠 CAD 用 safe_dir / safe_name 换路径；细则-对标SW-22 第七节）。"""
    base = MF.safe_dir(str(tmp_path / "张 三" / "WenQuestFill"))
    assert MF._of_safe(base)
    stl = box_stl(str(tmp_path / "b.stl"), 40, 2, 2)
    s = MF.make_setup(stl=stl, inside=(20.013, 1.011, 1.007), gates=[(0, 1, 1, -1, 0, 0)], vents=[],
                      cell=MF.cell_size(2.0, "coarse"), volume=160, material="newtonian_test", mu=MU,
                      T_melt=200, T_mold=200, Q=0.16, nproc=1)
    case = MF.write_case(s, os.path.join(base, MF.safe_name("我的 方管_Fill")))
    assert MF.run(case, timeout=3600) == 0
    assert MF.results(case)["summary"]["fill_time_s"] > 0.9


def test_pressure_mode_setup(tmp_path):
    stl = box_stl(str(tmp_path / "b.stl"), 20, 10, 2)
    kw = dict(stl=stl, inside=(10.1, 5.1, 1.1), gates=[(0, 5, 1, -1, 0, 0, 3)], cell=0.5, volume=400, material="ps_styron678e")
    with pytest.raises(ValueError):
        MF.make_setup(mode="pressure", **kw)  # 没给浇口压力
    s = MF.make_setup(mode="pressure", p_inlet=20.0, **kw)
    assert s["end_time"] == 30.0 and s["Q"] == MF.DEFAULTS["Q"]  # Q 只用来先进料到 1 %
    case = MF.write_case(s, str(tmp_path / "c"))
    assert "wqpress.sh" in open(os.path.join(case, "Allrun"), encoding="utf-8").read()
    MF.write_press_script(case, s)
    sh = open(os.path.join(case, "wqpress.sh"), encoding="utf-8").read()
    assert "uniform 20001000" in sh and "pressureInletOutletVelocity" in sh


@need_solver
def test_pack_mass_matches_tait(tmp_path):
    """细则-对标SW-23 验收第 1 条：等温（料温 = 模温 230 °C）聚苯乙烯直条充满后保压 20 MPa 0.5 s，
    压力走匀后型腔里的质量 = V·ρ(20 MPa, 230 °C)（Tait），差 < 2 %。本机 OF8：差 −0.16 %。
    （切换时浇口压力约 50 MPa 高于保压压力，保压时料从浇口倒流出一点，质量比切换时少 1.8 %。）"""
    stl = box_stl(str(tmp_path / "b.stl"), 40, 2, 2)
    s = MF.make_setup(stl=stl, inside=(20.013, 1.011, 1.007), gates=[(0, 1, 1, -1, 0, 0)], vents=[],
                      cell=MF.cell_size(2.0, "coarse"), volume=160, material="ps_styron678e", T_melt=230.0, T_mold=230.0,
                      Q=0.16, nproc=1, pack={"stages": [[0.5, 20.0]], "cool": 0.0})
    case = MF.write_case(s, str(tmp_path / "pk"))
    assert MF.run(case, timeout=3 * 3600) == 0
    pr = MF.pack_results(case)
    want = MF.total_volume(case) / MF.tait_v(MF.tait_params(case), 503.15, 20e6) * 1e3
    assert abs(pr["mass_pack_g"] / want - 1) < 0.02, (pr["mass_pack_g"], want)
    assert abs(pr["mass_balance"]) < 0.01


@need_solver
def test_cooling_time_plate(tmp_path):
    """细则-对标SW-23 验收第 3 条：平板厚 h = 2 mm、模温恒定（换热系数 1e6，Bi ≈ 5000），中心冷到顶出温度的时间
    t = h²/(π²α)·ln(4/π·(T_m − T_w)/(T_e − T_w))，差 < 5 %。测试流体 α = 0.2/(1000·1500)，料 200 °C、模 50 °C、顶出 100 °C：
    手算 4.07 s；0.05 s 快速充满、保压 0.01 s、冷却 5 s。本机 OF8：4.17 s（+2.3 %，充填时已有一点黏性生热）。"""
    from wenquest import moldflow_cool as MC

    L, H, N = 10.0, 2.0, 8
    cell = H / N
    W = 4 * cell
    stl = box_stl(str(tmp_path / "ct.stl"), L, W, H)
    s = MF.make_setup(stl=stl, inside=(L / 2 + 0.013 * cell, W / 2 + 0.011 * cell, H / 2 + 0.007 * cell),
                      gates=[(0, W / 2, H / 2, -1, 0, 0, max(W, H))], cell=cell, volume=L * W * H,
                      material="newtonian_test", mu=MU, T_melt=200, T_mold=50, h_mold=1e6, Q=L * W * H / 1000 / 0.05, n_writes=20,
                      symmetry=[(L / 2, 0, H / 2, 0, -1, 0, L), (L / 2, W, H / 2, 0, 1, 0, L)],
                      pack={"stages": [[0.01, None]], "cool": 5.0, "T_eject": 100.0})
    case = MF.write_case(s, str(tmp_path / "ct"))
    assert MF.run(case, timeout=3 * 3600) == 0
    pr = MF.pack_results(case)["summary"]
    want = MC.cooling_time(H, 0.2 / (1000 * 1500), 200, 50, 100)
    assert pr["t_eject_s"] is not None and abs(pr["t_eject_s"] - want) / want < 0.05, (pr["t_eject_s"], want)


@need_solver
def test_constant_pressure_fill_time(tmp_path):
    """细则-对标SW-23 验收第 7 条：牛顿流体、等温直条，浇口压力 Δp 恒定，充满时间 t = 6μL²/(Δp·h²)（平行平板）。
    有限体积在壁厚方向 N 格时阻力偏低约 1/(1 + N²/2)（细则-14，N = 8 低 3 %），手算按这个改正后比，差 < 5 %。
    （OpenFOAM 8 本机：8 格 0.948 s，改正后手算 0.970 s；4 格 0.871 s，差随加密收敛。）"""
    N, L, H = 8, 40.0, 2.0
    dp = 6 * MU * (L * 1e-3) ** 2 / (1.0 * (H * 1e-3) ** 2) / 1e6  # 手算 1 s 充满
    r, g = strip(str(tmp_path), "cp", N, mode="pressure", p_inlet=dp, end_time=2.0, Q=3.2)
    s = r["summary"]
    want = 1.0 * (1 - 1 / (1 + N * N / 2))
    assert not s["short_shot"] and abs(s["fill_time_s"] - want) / want < 0.05, (s["fill_time_s"], want)


@need_solver
@pytest.mark.parametrize("mid", [k for k in REAL if k != "ps_styron678e"])
def test_library_material_fills_at_recommended(tmp_path, mid):
    """材料库每种料按出处的推荐料温、模温（冷模），中等网格、不留出气口，都要能充满（细则-对标SW-23 材料库）。
    粗网格上两种滑石 / 碳酸钙填充 PP 在推荐点会在开头崩（熔体贴冷模壁急剧收缩、1 kPa 空气被抽到压力下限），
    界面缺省是中等网格，记为已知限制。"""
    m = MF.materials()[mid]
    stl = box_stl(str(tmp_path / "b.stl"), 40, 2, 2)
    s = MF.make_setup(stl=stl, inside=(20.013, 1.011, 1.007), gates=[(0, 1, 1, -1, 0, 0)], vents=[],
                      cell=MF.cell_size(2.0, "medium"), volume=160, material=mid,
                      T_melt=m["T_melt_C"], T_mold=m["T_mold_C"], Q=0.16, nproc=1)
    case = MF.write_case(s, str(tmp_path / mid))
    assert MF.run(case, timeout=3 * 3600) == 0
    ft = MF.results(case)["summary"]["fill_time_s"]
    assert ft is not None and 1.0 <= ft < 1.1, (mid, ft)


@need_solver
def test_real_material_cold_mold_fills(tmp_path):
    """真材料（聚苯乙烯）、冷模（料 230 °C、模 50 °C）也要能充满（细则-对标SW-23 第七节：之前的测试都用测试流体、等温，
    真材料冷模在问渠流程里会发散；改成空气初始按模温、粘度上限 1e5 后稳了）。不留出气口，空气被压缩成气穴。
    充填时间 ≈ V / Q：熔体冷了会收缩，允许多 10 %。"""
    stl = box_stl(str(tmp_path / "b.stl"), 40, 2, 2)
    s = MF.make_setup(stl=stl, inside=(20.013, 1.011, 1.007), gates=[(0, 1, 1, -1, 0, 0)], vents=[],
                      cell=MF.cell_size(2.0, "coarse"), volume=160, material="ps_styron678e",
                      T_melt=230.0, T_mold=50.0, Q=0.16, nproc=1)
    case = MF.write_case(s, str(tmp_path / "ps"))
    assert MF.run(case, timeout=3 * 3600) == 0
    r = MF.results(case)
    ft = r["summary"]["fill_time_s"]
    assert ft is not None and 1.0 <= ft < 1.1, ft


# ---------------------------------------------------------------- 细则-对标SW-26：模具变形、比容松弛

def test_case_files_mold_compliance_and_relaxation(tmp_path):
    """模具柔度 > 0：开模方向（z）那半模（没分两半模时按包围盒中间分）带 wqMoldCompliance、网格只沿 z 动、壁面速度跟墙走；
    勾上换热随压力：壁面温度边界带 h(p) 表；比容松弛材料：自由体积 vf 的格式和解法。"""
    stl = box_stl(str(tmp_path / "b.stl"), 20, 10, 2)
    s = MF.make_setup(stl=stl, inside=(10.1, 5.1, 1.1), gates=[(0, 5, 1, -1, 0, 0, 3)], cell=0.5, volume=400,
                      material="ps_styron678e_relax", Q=2.0, mold_compliance=0.75, h_mold_p=True)
    case = MF.write_case(s, str(tmp_path / "c"))
    rd = lambda *p: open(os.path.join(case, *p), encoding="utf-8").read()  # noqa: E731
    assert s["mold_split"] == {"axis": "z", "at": 1.0, "T_b": s["T_mold"]}
    assert "component z;" in rd("constant", "dynamicMeshDict")
    pd = rd("0.orig", "pointDisplacementz")
    assert "wqMoldCompliance" in pd and "compliance      7.5e-13;" in pd
    u = rd("0.orig", "U")
    assert u.count("movingWallVelocity") == 2
    assert '"cellDisplacement.*"' in rd("system", "fvSolution") and '"(vf|vfFinal)"' in rd("system", "fvSolution")
    assert "div(phi,vf)" in rd("system", "fvSchemes")
    assert rd("0.orig", "T").count(MF.H_MOLD_P) == 2  # walls、wallsB
    assert MF.needs_wq26(s)
    # 缺省：刚性、常数换热、平衡态材料——和原来的算例一样
    t = MF.make_setup(stl=stl, inside=(10.1, 5.1, 1.1), gates=[(0, 5, 1, -1, 0, 0, 3)], cell=0.5, volume=400, Q=2.0)
    c2 = MF.write_case(t, str(tmp_path / "d"))
    assert not os.path.exists(os.path.join(c2, "constant", "dynamicMeshDict"))
    assert "cellDisplacement" not in open(os.path.join(c2, "system", "fvSolution"), encoding="utf-8").read()
    assert "hpr" not in open(os.path.join(c2, "0.orig", "T"), encoding="utf-8").read()
    assert not MF.needs_wq26(t) and t.get("mold_split") is None


def _pack_strip(tmp_path, name, material="ps_styron678e", **kw):
    stl = box_stl(str(tmp_path / (name + ".stl")), 40, 2, 2)
    s = MF.make_setup(stl=stl, inside=(20.013, 1.011, 1.007), gates=[(0, 1, 1, -1, 0, 0)], vents=[],
                      cell=MF.cell_size(2.0, "coarse"), volume=160, material=material, T_melt=230.0, T_mold=230.0,
                      Q=0.16, nproc=1, pack={"stages": [[0.5, 20.0]], "cool": 0.0}, **kw)
    case = MF.write_case(s, str(tmp_path / name))
    assert MF.run(case, timeout=3 * 3600) == 0, open(os.path.join(case, "log.wq"), encoding="utf-8", errors="replace").read()[-2000:]
    return case


@need_solver
def test_mold_compliance_adds_volume(tmp_path):
    """细则-对标SW-26：等温聚苯乙烯直条（40 × 2 × 2 mm）保压 20 MPa。模具柔度 0.75 µm/MPa 时上半模（z > 1）沿 z 外移
    d = 柔度 × 上半模壁面平均表压；型腔多出顶面积 × d（40 × 2 mm² × d），装的料也按这个比例多（和刚性模比）。
    手算：d ≈ 0.75e-12 × 20e6 = 15 µm，多 80 × 0.015 = 1.2 mm³ = 0.75 %。"""
    rigid = MF.pack_results(_pack_strip(tmp_path, "rigid"))
    case = _pack_strip(tmp_path, "cpl", mold_compliance=0.75)
    cpl = MF.pack_results(case)
    log = "".join(open(os.path.join(case, f), encoding="utf-8", errors="replace").read()
                  for f in sorted(os.listdir(case)) if f.startswith("log.openInjMoldSim"))
    import re
    last = re.findall(r"WQmold t= (\S+) p= (\S+) d= (\S+)", log)[-1]
    p_gauge, d = float(last[1]), float(last[2])
    assert abs(d / (0.75e-12 * p_gauge) - 1) < 0.03, (d, p_gauge)  # 壁面位移 = 柔度 × 平均表压（低通滤波已追上）
    assert 15e6 < p_gauge < 25e6, p_gauge
    dv = 40 * 2 * d * 1e3 / 160.0  # 多出的体积 / 型腔体积
    gain = cpl["mass_pack_g"] / rigid["mass_pack_g"] - 1
    assert abs(gain - dv) < 0.2 * dv, (gain, dv)


@need_solver
def test_relaxation_material_isothermal_pack_matches_tait(tmp_path):
    """比容松弛材料（Krebelj 2019，taitTg）：料温 = 模温 230 °C，远在玻璃化转变以上，自由体积就是平衡值，
    保压 20 MPa 后的质量应和两域 Tait 熔体比容算的一样（差 < 2 %，同平衡态材料的保压质量测试）。"""
    case = _pack_strip(tmp_path, "rlx", material="ps_styron678e_relax")
    pr = MF.pack_results(case)
    want = MF.total_volume(case) / MF.tait_v(MF.tait_params(case), 503.15, 20e6) * 1e3
    assert abs(pr["mass_pack_g"] / want - 1) < 0.02, (pr["mass_pack_g"], want)


def test_filled_pct_ignores_cooling_shrinkage():
    """充满百分比取最高值：冷却时熔体体积缩小，不能报成没充满；短射（有压力上限时刻）取那一刻。"""
    t, frac = [0.0, 0.5, 1.0, 3.0, 13.0], [0.0, 0.5, 0.998, 0.999, 0.915]
    assert MF.filled_pct(t, frac) == pytest.approx(99.9)
    assert MF.filled_pct(t, frac, t_lim=0.25) == pytest.approx(25.0)
