"""填充分析的模具冷却（细则-对标SW-23 第三步）：模具块 + 直管水路 → CalculiX 稳态传热，算一个成型周期平均的模具温度场。

做法（和 SOLIDWORKS Plastics / Moldflow 的“周期平均”冷却分析同一思路）：
- 模具块 = 零件包围盒四周各加 margin；挖掉型腔（零件实体）和每根水路（直圆管，贯穿整个模具块）。
- 型腔面：零件每个周期放出的热 Q = m·Δh（Δh 按材料比热表从料温积到顶出温度）平均到一个周期上，均匀热流 q = Q / (A_腔 · t_周期)。
- 水路壁：对流换热，换热系数按 Dittus–Boelter（Nu = 0.023 Re^0.8 Pr^0.4，紊流），水的物性取 NIST 化学数据手册（1 atm）。
- 模具外表面：绝热（缺省）或给对流系数。
- 网格用 gmsh（OpenCASCADE 布尔运算），四面体一阶单元，自己写 CalculiX 输入（*FILM、*DFLUX 按单元面），读 .dat 里的节点温度。
结果：型腔面平均 / 最高 / 最低温度（接回充填、保压当模温）、各水路带走的热、热量平衡。
"""
import json
import math
import os
import re
import shutil
import subprocess

import numpy as np

from .i18n import tr

# 水（1 atm）：NIST Chemistry WebBook，Thermophysical Properties of Fluid Systems，Water，Isobaric 0.101325 MPa
# 列：T °C、ρ kg/m³、cp J/(kg·K)、μ Pa·s、k W/(m·K)
WATER = np.array([
    [10.0, 999.70, 4195.2, 0.0013059, 0.57878],
    [20.0, 998.21, 4184.1, 0.0010016, 0.59801],
    [30.0, 995.65, 4179.8, 0.00079722, 0.61439],
    [40.0, 992.22, 4179.4, 0.00065273, 0.62849],
    [50.0, 988.04, 4181.3, 0.00054652, 0.64062],
    [60.0, 983.20, 4185.0, 0.00046604, 0.65100],
    [70.0, 977.76, 4190.1, 0.00040355, 0.65976],
    [80.0, 971.79, 4196.8, 0.00035405, 0.66699],
    [90.0, 965.31, 4205.2, 0.00031418, 0.67279],
])

# 模具钢 1.2311（≈ P20）：导热 35 W/(m·K)（100 °C，Meusburger 材料牌号页 meusburger.com/EN/GB/material-grades/12311-tool-steel）
MOLD_STEELS = {"1.2311": {"name": "1.2311（≈ P20）", "k": 35.0, "source": "Meusburger 1.2311 材料页：100 °C 导热 35 W/(m·K)"}}


def water_props(T_c):
    if not WATER[0, 0] <= T_c <= WATER[-1, 0]:
        raise ValueError(tr("冷却水温度要在 10–90 °C（NIST 表的范围）", "Cooling water must be 10–90 °C (the range of the NIST table)"))
    return {k: float(np.interp(T_c, WATER[:, 0], WATER[:, i])) for i, k in enumerate(("T", "rho", "cp", "mu", "k")) if i}


def coolant_h(d_mm, flow_lpm, T_c):
    """水路换热系数 W/(m²K)：Dittus–Boelter（加热流体，n = 0.4），要求紊流 Re ≥ 1e4（否则报错，不外推）。
    返回 (h, Re, Pr, 流速 m/s)。"""
    w = water_props(T_c)
    d = d_mm * 1e-3
    u = flow_lpm / 60000.0 / (math.pi * d * d / 4)
    Re = w["rho"] * u * d / w["mu"]
    Pr = w["cp"] * w["mu"] / w["k"]
    if Re < 1e4:
        raise ValueError(tr(f"水路雷诺数 {Re:.0f} < 10000（不是充分紊流），Dittus–Boelter 不适用：加大流量或减小孔径", f"Reynolds number in the cooling channel is {Re:.0f} < 10000 (not fully turbulent), so Dittus–Boelter does not apply: raise the flow rate or use a smaller channel"))
    Nu = 0.023 * Re ** 0.8 * Pr ** 0.4
    return Nu * w["k"] / d, Re, Pr, u


def enthalpy_drop(cp_table, T_hi_C, T_lo_C):
    """J/kg：比热表（K、J/(kg·K)，openInjMoldSim 的 cpTable）从 T_lo 积到 T_hi（梯形；表外取端点值）。"""
    T = np.array([r[0] for r in cp_table]) - 273.15
    c = np.array([r[1] for r in cp_table])
    xs = np.unique(np.concatenate([[T_lo_C, T_hi_C], T[(T > T_lo_C) & (T < T_hi_C)]]))
    ys = np.interp(xs, T, c)
    return float(np.sum((ys[1:] + ys[:-1]) / 2 * np.diff(xs)))


def read_cp_table(path):
    with open(path, encoding="utf-8") as f:
        return [(float(a), float(b)) for a, b in re.findall(r"^\(([0-9.eE+-]+)\(\(0 ([0-9.eE+-]+)\)\)\)", f.read(), flags=re.MULTILINE)]


def gmsh_exe():
    for c in (os.environ.get("WQ_GMSH"), shutil.which("gmsh")):
        if c and (os.path.exists(c) or shutil.which(c)):
            return c
    try:
        import FreeCAD  # 问渠 CAD 里：FreeCAD 自带的 gmsh
        for d in (os.path.join(FreeCAD.getHomePath(), "bin"), os.path.join(FreeCAD.getHomePath(), "Library", "bin")):
            for n in ("gmsh.exe", "gmsh"):
                if os.path.exists(os.path.join(d, n)):
                    return os.path.join(d, n)
    except ImportError:
        pass
    raise RuntimeError(tr("找不到 gmsh（设环境变量 WQ_GMSH）", "gmsh not found (set the environment variable WQ_GMSH)"))


def ccx_exe():
    for c in (os.environ.get("WQ_CCX"), shutil.which("ccx")):
        if c and (os.path.exists(c) or shutil.which(c)):
            return c
    try:
        import FreeCAD
        p = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/Ccx").GetString("ccxBinaryPath", "")
        if p and os.path.exists(p):
            return p
        for d in (os.path.join(FreeCAD.getHomePath(), "bin"), os.path.join(FreeCAD.getHomePath(), "Library", "bin")):
            for n in ("ccx.exe", "ccx"):
                if os.path.exists(os.path.join(d, n)):
                    return os.path.join(d, n)
    except ImportError:
        pass
    raise RuntimeError(tr("找不到 CalculiX（ccx；设环境变量 WQ_CCX）", "CalculiX not found (ccx; set the environment variable WQ_CCX)"))


# ---------------------------------------------------------------- 设置

def make_cool_setup(**kw):
    """part_step：零件实体（STEP，mm）；bbox：零件包围盒 (xmin, ymin, zmin, xmax, ymax, zmax)；
    channels：[{"p0": (x,y,z), "dir": "x"|"y"|"z", "d": 孔径 mm, "flow": L/min, "T": 水温 °C}]（直管，贯穿模具块）；
    margin：模具块比零件包围盒每边大多少 mm（可给 (x, y, z) 三个）；q：型腔面热流 W/m²（不给就由 heat 算）；
    heat：{"mass_g", "dh_J_per_kg", "t_cycle_s"} 算 q；outer_h、T_room：模具外表面对流（缺省 0 = 绝热）；
    outer_faces：{"-z": (h, T), "+x": (h, T), …} 单给模具块某几个外表面对流（其余仍按 outer_h）。"""
    s = {"margin": 20.0, "steel": "1.2311", "outer_h": 0.0, "T_room": 25.0, "mesh": None, "q": None, "heat": None,
         "outer_faces": {}, "split": None}  # split：("z", 分型面坐标 mm)，分两半模报型腔面平均温度
    s.update(kw)
    for k in ("part_step", "bbox", "channels"):
        if k not in s:
            raise ValueError(tr(f"冷却设置缺 {k}", f"Cooling setting missing: {k}"))
    m = s["margin"]
    s["margin"] = tuple(m) if isinstance(m, (list, tuple)) else (m, m, m)
    b = s["bbox"]
    s["block"] = tuple(b[i] - s["margin"][i] for i in range(3)) + tuple(b[3 + i] + s["margin"][i] for i in range(3))
    s["k"] = MOLD_STEELS[s["steel"]]["k"] if isinstance(s["steel"], str) else float(s["steel"])
    for c in s["channels"]:
        c["h"], c["Re"], c["Pr"], c["u"] = coolant_h(c["d"], c["flow"], c["T"])
        ax = "xyz".index(c["dir"])
        for i in range(3):
            if i != ax and not (s["block"][i] + c["d"] / 2 < c["p0"][i] < s["block"][3 + i] - c["d"] / 2):
                raise ValueError(tr("水路不在模具块里", "The cooling channels are not inside the mold block"))
    if not s["channels"] and not s["outer_faces"] and s["outer_h"] <= 0:
        raise ValueError(tr("没有水路、外表面也绝热：热量出不去", "No cooling channels and insulated outer faces: the heat cannot get out"))
    if s["mesh"] is None:
        s["mesh"] = max(min([c["d"] for c in s["channels"]] or [4.0]) / 2, 0.5)
    return s


# ---------------------------------------------------------------- 网格

def write_geo(s, d):
    b = s["block"]
    L = [b[3] - b[0], b[4] - b[1], b[5] - b[2]]
    lines = ['SetFactory("OpenCASCADE");', "Geometry.OCCBoundsUseStl = 1;",
             f"Box(1) = {{{b[0]}, {b[1]}, {b[2]}, {L[0]}, {L[1]}, {L[2]}}};",
             f'v() = ShapeFromFile("{os.path.basename(s["part_step"])}");']
    cyl = []
    for i, c in enumerate(s["channels"]):
        ax = "xyz".index(c["dir"])
        p = list(c["p0"])
        p[ax] = b[ax] - 1.0
        v = [0.0, 0.0, 0.0]
        v[ax] = L[ax] + 2.0
        cyl.append(100 + i)
        lines.append(f"Cylinder({100 + i}) = {{{p[0]}, {p[1]}, {p[2]}, {v[0]}, {v[1]}, {v[2]}, {c['d'] / 2}}};")
    tools = "Volume{v()};" + (f" Volume{{{', '.join(map(str, cyl))}}};" if cyl else "")
    lines.append(f"BooleanDifference{{ Volume{{1}}; Delete; }}{{ {tools} Delete; }}")
    e = 1e-3
    pb = s["bbox"]
    lines.append(f"cav() = Surface In BoundingBox{{{pb[0] - e}, {pb[1] - e}, {pb[2] - e}, {pb[3] + e}, {pb[4] + e}, {pb[5] + e}}};")
    lines.append("Physical Surface(1) = {cav()};")
    for i, c in enumerate(s["channels"]):
        ax = "xyz".index(c["dir"])
        lo = [c["p0"][j] - c["d"] / 2 - e for j in range(3)]
        hi = [c["p0"][j] + c["d"] / 2 + e for j in range(3)]
        lo[ax], hi[ax] = b[ax] - e, b[3 + ax] + e
        lines.append(f"ch{i}() = Surface In BoundingBox{{{lo[0]}, {lo[1]}, {lo[2]}, {hi[0]}, {hi[1]}, {hi[2]}}};")
        lines.append(f"Physical Surface({10 + i}) = {{ch{i}()}};")
    lines.append("all() = Surface{:};")
    lines.append("Physical Surface(2) = {all()};")  # 外表面 = 全部减去前面几组（读网格时再减）
    lines.append("Physical Volume(1) = Volume{:};")
    lines.append(f"Mesh.CharacteristicLengthMax = {s['mesh']};")
    lines.append("Mesh.MshFileVersion = 2.2;")
    with open(os.path.join(d, "mold.geo"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def read_msh(path):
    """gmsh 2.2 ASCII：节点、四面体（类型 4）、三角形（类型 2，带物理组号）。"""
    with open(path, encoding="utf-8", errors="ignore") as f:
        txt = f.read()
    nb = txt[txt.index("$Nodes") + 7:txt.index("$EndNodes")].split("\n", 1)[1]
    arr = np.array(nb.split(), float).reshape(-1, 4)
    ids = arr[:, 0].astype(int)
    X = np.zeros((ids.max() + 1, 3))
    X[ids] = arr[:, 1:]
    eb = txt[txt.index("$Elements") + 10:txt.index("$EndElements")].split("\n")[1:]
    tets, tris = [], []
    for ln in eb:
        t = ln.split()
        if len(t) < 4:
            continue
        typ, nt = int(t[1]), int(t[2])
        tags, nodes = t[3:3 + nt], [int(x) for x in t[3 + nt:]]
        if typ == 4:
            tets.append(nodes)
        elif typ == 2:
            tris.append((int(tags[0]), tuple(nodes)))
    return X, np.array(tets, int), tris


# CalculiX C3D4 的面：S1 = 1-2-3，S2 = 1-4-2，S3 = 2-4-3，S4 = 3-4-1
FACES = ((0, 1, 2), (0, 3, 1), (1, 3, 2), (2, 3, 0))


def face_map(tets):
    m = {}
    for e, n in enumerate(tets):
        for f, (a, b, c) in enumerate(FACES):
            m[frozenset((n[a], n[b], n[c]))] = (e + 1, f + 1)
    return m


def tri_area(X, tri):
    a, b, c = (X[i] for i in tri)
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a))


# ---------------------------------------------------------------- 求解

def run(s, d, timeout=3600):
    os.makedirs(d, exist_ok=True)
    shutil.copy(s["part_step"], os.path.join(d, os.path.basename(s["part_step"])))
    write_geo(s, d)
    r = subprocess.run([gmsh_exe(), "mold.geo", "-3", "-o", "mold.msh", "-format", "msh2"], cwd=d,
                       capture_output=True, text=True, timeout=timeout, check=False)
    with open(os.path.join(d, "log.gmsh"), "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    if r.returncode != 0 or not os.path.exists(os.path.join(d, "mold.msh")):
        raise RuntimeError(tr("gmsh 网格失败：", "gmsh meshing failed: ") + (r.stdout + r.stderr)[-1500:])
    X, tets, tris = read_msh(os.path.join(d, "mold.msh"))
    fm = face_map(tets)
    groups = {}
    for tag, tri in tris:
        groups.setdefault(tag, set()).add(frozenset(tri))
    cav = groups.get(1, set())
    chans = [groups.get(10 + i, set()) for i in range(len(s["channels"]))]
    used = set(cav).union(*chans) if chans else set(cav)
    outer = groups.get(2, set()) - used
    if not cav or any(not c for c in chans):
        raise RuntimeError(tr("没找到型腔面或水路面（零件包围盒、水路位置不对？）", "Cavity or channel faces not found (wrong part bounding box or channel position?)"))
    A_cav = sum(tri_area(X, tuple(t)) for t in cav) * 1e-6  # m²
    q = s["q"]
    if q is None:
        h = s["heat"]
        q = h["mass_g"] * 1e-3 * h["dh_J_per_kg"] / (A_cav * h["t_cycle_s"])
    used_nodes = np.unique(tets)
    lines = ["*HEADING", "WenQuest mold cooling (cycle-averaged, steady)", "*NODE, NSET=NALL"]
    lines += [f"{i}, {X[i, 0] * 1e-3:.9g}, {X[i, 1] * 1e-3:.9g}, {X[i, 2] * 1e-3:.9g}" for i in used_nodes]
    lines.append("*ELEMENT, TYPE=C3D4, ELSET=EALL")
    lines += [f"{e + 1}, " + ", ".join(map(str, n)) for e, n in enumerate(tets)]
    cav_nodes = sorted({i for t in cav for i in t})
    lines.append("*NSET, NSET=NCAV")
    lines += [", ".join(map(str, cav_nodes[i:i + 12])) for i in range(0, len(cav_nodes), 12)]
    lines += ["*MATERIAL, NAME=STEEL", "*CONDUCTIVITY", f"{s['k']}", "*DENSITY", "7800.", "*SPECIFIC HEAT", "460.",
              "*SOLID SECTION, ELSET=EALL, MATERIAL=STEEL",
              "*INITIAL CONDITIONS, TYPE=TEMPERATURE", f"NALL, {s['channels'][0]['T'] if s['channels'] else s['T_room']}",
              "*STEP", "*HEAT TRANSFER, STEADY STATE, SOLVER=SPOOLES", "1., 1.", "*DFLUX"]
    lines += [f"{fm[t][0]}, S{fm[t][1]}, {q:.9g}" for t in cav]
    lines.append("*FILM")
    for c, faces in zip(s["channels"], chans):
        lines += [f"{fm[t][0]}, F{fm[t][1]}, {c['T']}, {c['h']:.9g}" for t in faces]
    of = outer_films(s, X, outer)
    for t, (hh, Ts) in of.items():
        lines.append(f"{fm[t][0]}, F{fm[t][1]}, {Ts}, {hh}")
    lines += ["*NODE PRINT, NSET=NALL", "NT", "*NODE FILE", "NT", "*END STEP"]
    with open(os.path.join(d, "mold.inp"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    r = subprocess.run([ccx_exe(), "-i", "mold"], cwd=d, capture_output=True, text=True, timeout=timeout, check=False,
                       env=dict(os.environ, OMP_NUM_THREADS=str(os.cpu_count() or 1)))
    with open(os.path.join(d, "log.ccx"), "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    T = read_nt(os.path.join(d, "mold.dat"), X.shape[0])
    if T is None:
        raise RuntimeError(tr("CalculiX 没算出温度，见 log.ccx", "CalculiX gave no temperatures; see log.ccx"))
    # 结果：型腔面温度（按面积加权）、各水路带走的热、热量平衡
    def face_avg(faces):
        A = np.array([tri_area(X, tuple(t)) for t in faces])
        Tf = np.array([T[list(t)].mean() for t in faces])
        return float(np.sum(A * Tf) / A.sum()), A, Tf
    Tc_avg, _Ac, Tcf = face_avg(cav)
    Q_in = q * A_cav
    Q_ch = []
    for c, faces in zip(s["channels"], chans):
        _, A, Tf = face_avg(faces)
        Q_ch.append(float(np.sum(c["h"] * A * 1e-6 * (Tf - c["T"]))))
    Q_out = float(sum(hh * tri_area(X, tuple(t)) * 1e-6 * (T[list(t)].mean() - Ts) for t, (hh, Ts) in of.items()))
    halves = None
    if s["split"]:
        ax, at = "xyz".index(s["split"][0]), float(s["split"][1])
        c_tri = np.array([X[list(t)].mean(0)[ax] for t in cav])
        cav_l = list(cav)
        halves = {}
        for k, sel in (("A", c_tri <= at), ("B", c_tri > at)):
            if sel.any():
                halves[k], _a, _t = face_avg([cav_l[i] for i in np.nonzero(sel)[0]])
    res = {"q_W_m2": q, "A_cavity_m2": A_cav, "T_cavity_halves_C": halves, "Q_in_W": Q_in, "Q_channels_W": Q_ch, "Q_outer_W": Q_out,
           "heat_balance": (sum(Q_ch) + Q_out - Q_in) / Q_in,
           "T_cavity_avg_C": Tc_avg, "T_cavity_max_C": float(Tcf.max()), "T_cavity_min_C": float(Tcf.min()),
           "channels": [{k: c[k] for k in ("d", "flow", "T", "h", "Re", "Pr", "u")} for c in s["channels"]],
           "n_tets": len(tets), "k_steel": s["k"]}
    with open(os.path.join(d, "cool.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return res, X, T


def outer_films(s, X, outer):
    """外表面三角形 → (h, T)：先看它在模具块哪个面上（outer_faces），否则按 outer_h（0 = 绝热，不写）。"""
    b = s["block"]
    tol = 1e-6 * max(b[3] - b[0], b[4] - b[1], b[5] - b[2])
    out = {}
    for t in outer:
        P = X[list(t)]
        hit = None
        for ax in range(3):
            for sign, v in (("-", b[ax]), ("+", b[3 + ax])):
                if np.all(np.abs(P[:, ax] - v) < tol):
                    hit = sign + "xyz"[ax]
        if hit in s["outer_faces"]:
            out[t] = tuple(s["outer_faces"][hit])
        elif s["outer_h"] > 0:
            out[t] = (s["outer_h"], s["T_room"])
    return out


def read_nt(path, n):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="ignore") as f:
        txt = f.read()
    T = np.full(n, np.nan)
    got = False
    for ln in txt.splitlines():
        t = ln.split()
        if len(t) == 2:
            try:
                T[int(t[0])] = float(t[1])
                got = True
            except ValueError:
                pass
    return T if got else None


def cooling_time(h_mm, alpha_m2s, T_melt, T_wall, T_eject):
    """平板冷却时间 s：厚 h、模温恒定，中心冷到顶出温度（一维导热级数首项）t = h²/(π²α)·ln(4/π·(T_m − T_w)/(T_e − T_w))。"""
    h = h_mm * 1e-3
    return h * h / (math.pi ** 2 * alpha_m2s) * math.log(4 / math.pi * (T_melt - T_wall) / (T_eject - T_wall))


def cycle_heat(material, volume_mm3, T_melt, T_eject):
    """一个周期零件放出的热：质量（固体密度 × 体积；材料没给固体密度就用 Tait 在 25 °C、常压的比容）和
    比焓降（比热表从料温积到顶出温度）。返回 (质量 g, 比焓降 J/kg)。"""
    from . import moldflow as MF

    m = MF.materials()[material]
    if m.get("rho_solid_gcc"):
        rho = m["rho_solid_gcc"]
    else:
        with open(os.path.join(m["dir"], "thermophysicalProperties.poly"), encoding="utf-8") as f:
            txt = f.read()
        b = {k: float(re.search(rf"^\s*{k}\s+([-+0-9.eE]+)\s*;", txt, flags=re.MULTILINE).group(1)) for k in MF.TAIT_KEYS}
        rho = 1e-3 / MF.tait_v(b, 298.15, 0.0)
    cp = read_cp_table(os.path.join(m["dir"], "cpTable"))
    return volume_mm3 * 1e-3 * rho, enthalpy_drop(cp, T_melt, T_eject)


def cavity_nodes(d):
    """算过的模具块（目录 d）型腔面上的节点号。"""
    _X, _tets, tris = read_msh(os.path.join(d, "mold.msh"))
    return {i for tag, tri in tris if tag == 1 for i in tri}
