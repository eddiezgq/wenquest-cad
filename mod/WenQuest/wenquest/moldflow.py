"""第十四轮（细则-对标SW-14）：塑料填充分析——求解器包装（不依赖 FreeCAD 的部分）。

求解器是 openInjMoldSim（卢布尔雅那大学，GPLv3），建在 OpenFOAM 7（GPLv3）上，作为单独的计算程序调用，不链接。
这里做：材料库、按设置生成 OpenFOAM 算例（snappyHexMesh 网格、浇口 / 出气口补丁、注射条件）、
调网格和求解器（本机 Linux、WSL、或开发用的容器）、读回各时刻的场并算出结果
（充填时间、充填结束时压力、流动前沿温度、熔接线、气穴、短射、锁模力）。

单位：设置里长度 mm、温度 °C、流量 cm³/s、压力 MPa、时间 s；写进算例时换成 SI（m、K、m³/s、Pa）。
算例模板（fvSchemes、fvSolution、空气物性等）改自 openInjMoldSim 的 tutorials/demo/fill_pack。
"""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import shutil
import subprocess

import numpy as np

from .i18n import tr

HERE = os.path.dirname(os.path.abspath(__file__))
CASE_TEMPLATE = os.path.join(HERE, "moldflow_case")
MAT_DIR = os.path.join(HERE, "moldflow_materials")
# 型腔里空气的初始压力。取 1 kPa（相当于充分排气）：被熔体挤到角落的空气压缩到几 MPa 时只剩原体积的千分之几，
# 不用事先猜出气口在哪；没排出去的空气留在最后充满的地方，就是气穴。出气口另可手动加。
# （细则-对标SW-23 第七节试过 1 个大气压：真材料稳了，但没出气口时空气被压缩的反压把直条浇口压力抬高一倍，和手算对不上，退回 1 kPa；
# 真材料冷模的稳定靠空气初始按模温 + 粘度上限）
P_AMB = 1e3
# 求解器的粘度上限（Pa·s），见 write_case
ETA_MAX = 1e5

HEADER = """FoamFile
{{
    version     2.0;
    format      ascii;
    class       {cls};
    location    "{loc}";
    object      {obj};
}}
"""


def foam(cls, loc, obj, body):
    return "/* 问渠 CAD 填充分析生成（模板改自 openInjMoldSim，GPLv3） */\n" + HEADER.format(cls=cls, loc=loc, obj=obj) + body


def vec(v):
    return "(" + " ".join(f"{x:.9g}" for x in v) + ")"


# ---------------------------------------------------------------- 材料库

MATERIAL_KEYS = ("n", "Tau", "D1", "D2", "D3", "A1", "A2")
TAIT_KEYS = ("b1m", "b2m", "b3m", "b4m", "b1s", "b2s", "b3s", "b4s", "b5", "b6", "b7", "b8", "b9")


def materials():
    """材料库：每种材料一个目录（物性文件 + material.json 出处）；只收参数齐全、有公开出处的。另有一个测试用牛顿流体。"""
    out = {}
    for d in sorted(os.listdir(MAT_DIR)):
        meta = os.path.join(MAT_DIR, d, "material.json")
        if os.path.exists(meta):
            with open(meta, encoding="utf-8") as f:
                m = json.load(f)
            m["id"], m["dir"] = d, os.path.join(MAT_DIR, d)
            out[d] = m
    out["newtonian_test"] = {
        "id": "newtonian_test", "name": "测试用牛顿流体（不是真材料）", "name_en": "Newtonian test fluid (not a real material)",
        "source": "测试用：Cross-WLF 取 n = 1、A1 = 0，粘度恒为 D1 / 2；Tait 取 b3 很大（几乎不可压）",
        "test": True, "mu": 1000.0,
    }
    return out


def newtonian_files(mu, rho=1000.0, cp=1500.0, kappa=0.2):
    """测试用牛顿流体的物性文件：η = η0 / (1 + (η0 γ̇ / τ*)⁰) = D1 / 2，所以 D1 = 2μ；A1 = 0 让它和温度无关。"""
    v = 1.0 / rho
    tp = f"""thermoType
{{
    type            mojHeRhoThermo;
    mixture         pureMixture;
    transport       crossWLFTTC;
    thermo          hTabular;
    equationOfState polymerPVT;
    specie          specie;
    energy          sensibleInternalEnergy;
}}
mixture
{{
    specie {{ nMoles 1; molWeight 18.0; }}
    equationOfState
    {{
        b1m {v:.9g}; b2m 0; b3m 1e10; b4m 0;
        b1s {v:.9g}; b2s 0; b3s 1e10; b4s 0;
        b5 200; b6 0; b7 0; b8 0; b9 0;
    }}
    thermodynamics {{ Hf 0; Sf 0; }}
    transport
    {{
        n 1; Tau 1e5; D1 {2 * mu:.9g}; D2 0; D3 0; A1 0; A2 1;
        kappa {kappa}; etaMin {mu * 1e-3:.9g}; etaMax {mu * 1e3:.9g}; TnoFlow 100; deltaTempInterp 5.0;
    }}
}}
"""
    cpt = f"(\n(200((0 {cp})))\n(1000((0 {cp})))\n)\n"
    kt = f"(\n(200((0 {kappa})(1e9 {kappa})))\n(1000((0 {kappa})(1e9 {kappa})))\n)\n"
    # 粘度远低于 viscLimEl：不进入固化后的弹性计算
    sol = f"shearModulus 1e9;\nshrRateLimEl 1.0;\nviscLimEl {mu * 1e6:.9g};\n"
    return {
        "thermophysicalProperties.poly": foam("dictionary", "constant", "thermophysicalProperties.poly", tp),
        "cpTable": cpt, "kappaTable": kt,
        "solidificationProperties": foam("dictionary", "constant", "solidificationProperties", sol),
    }


# ---------------------------------------------------------------- 设置

DEFAULTS = {
    "material": "ps_styron678e",
    "T_melt": 230.0,      # °C
    "T_mold": 50.0,       # °C
    "mode": "flow",       # flow：给流量 Q；time：给充填时间 fill_time（流量 = 体积 / 充填时间）；pressure：浇口给压力 p_inlet
    "p_inlet": None,      # MPa（pressure 模式：浇口压力，表压）
    "fill_time": 1.0,     # s（time 模式）
    "Q": 10.0,            # cm³/s
    "p_max": 150.0,       # MPa（flow 模式的压力上限，超了报短射）
    "end_time": None,     # s；None = flow / time 模式按 1.3 × V/Q，pressure 模式 30 s（充满就停）
    "h_mold": 1250.0,     # W/(m²K)，熔体到模壁的换热系数（openInjMoldSim 算例取值）
    "mold_compliance": 0.0,  # µm/MPa，模具柔度（细则-对标SW-26）：0 = 刚性；> 0 时开模方向那半模整体外移 柔度 × 该半模壁面平均压力
    "h_mold_p": False,    # True：模壁换热系数随压力变（Delaunay 等，1020 → 5384 W/m²K（0 → 100 MPa）；OpenFOAM 8 / Windows 版生效）
    "mold_split": None,   # 两半模不同模温：{"axis": "z", "at": 分型面坐标 mm, "T_b": 坐标 > at 那半模的模温 °C}（另一半用 T_mold）
    "gate_r": None,       # mm；None = 1.5 格
    # 浇口 gates、出气口 vents：[(x, y, z[, nx, ny, nz[, r[, cos]]])]，mm；法向朝外（给了就只选和它夹角余弦 ≥ cos（默认 0.9）的面），
    # r 是选面方框的半边长
    "vents": [],          # 出气口（可不给，见 P_AMB）；None = 自动放在零件上离各浇口最远的那一点
    "symmetry": [],       # 对称面（同上格式），算一半零件时用
    "n_writes": 80,
    "nproc": 1,
    # 保压（细则-对标SW-23）：None = 只算充填。给了就充满后（同充填的停算点）切到保压：
    # {"stages": [[秒, MPa 或 None]], "cool": 秒, "T_eject": °C}；MPa 为 None = 切换时浇口压力的 80 %；保压完浇口关上，再冷却 cool 秒；
    # 给了顶出温度就报“零件最热处冷到顶出温度”的时刻
    "pack": None,
    "T_room": 25.0,       # °C，算收缩率用的室温（脱模后最终温度）
}


def cell_size(min_wall, level="medium"):
    """格子大小（mm）：壁厚方向粗 4 格、中 6 格、细 8 格。
    有限体积法在壁厚方向 N 格时，算出的压力比精确解低约 1 / (1 + 2N²)（N = 4 低 11 %、6 低 5 %、8 低 3 %），见细则-14。"""
    return min_wall / THICK_CELLS[level]


THICK_CELLS = {"coarse": 4, "medium": 6, "fine": 8}


def estimate(volume_mm3, cell_mm, fill_time_s=None, Q=None):
    """格子数和预计用时（s）。用时按预研 fill_pack：9600 格、充填 0.135 s 物理时间、4 核 520 s，按格子数的 4/3 次方外推（时间步随格子变小）。"""
    n = volume_mm3 / cell_mm ** 3
    return int(n), 520.0 * (n / 9600.0) ** (4 / 3) / (os.cpu_count() or 1) * 4


def make_setup(**kw):
    s = dict(DEFAULTS)
    s.update(kw)
    for k in ("stl", "inside", "gates", "cell", "volume"):
        if k not in s:
            raise ValueError(tr(f"设置缺 {k}", f"Setting missing: {k}"))
    # 给流量 / 给充填时间：到注射压力上限判短射。给压力（恒压充填，细则-对标SW-23）：浇口压力恒定，充满就停。
    # （细则-14 时恒压入口在 OpenFOAM 7 下第一步就发散，没做；OpenFOAM 8 版重试见细则-对标SW-23 第七节）
    if s["mode"] not in ("flow", "time", "pressure"):
        raise ValueError(tr("mode 只能是 flow（给流量）、time（给充填时间）或 pressure（给浇口压力）", "mode must be flow (flow rate given), time (fill time given) or pressure (gate pressure given)"))
    if s["mode"] == "time":
        s["Q"] = s["volume"] / 1000.0 / s["fill_time"]
    if s["mode"] == "pressure":
        # 一开始浇口贴着的是空气，直接给压力会把空气以上千 m/s 吹进去（细则-14、细则-对标SW-23 第七节）：
        # 先按流量 Q 进料到充满 PRIME（让浇口先有熔体），再把浇口换成恒定压力
        if not s.get("p_inlet") or s["p_inlet"] <= 0:
            raise ValueError(tr("pressure 模式要给浇口压力 p_inlet（MPa，> 0）", "pressure mode needs the gate pressure p_inlet (MPa, > 0)"))
    if s.get("p_air") is None:
        s["p_air"] = P_AMB
    if s["end_time"] is None:
        s["end_time"] = 30.0 if s["mode"] == "pressure" else 1.3 * s["volume"] / 1000.0 / s["Q"]
    if s["gate_r"] is None:
        s["gate_r"] = 1.5 * s["cell"]
    if s["vents"] is None:
        s["vents"] = [auto_vent(s["stl"], s["gates"])]
    if s.get("pack"):
        pk = dict(s["pack"])
        st = [[float(t), None if pm is None else float(pm)] for t, pm in pk.get("stages", [[2.0, None]])]
        if not st or any(t <= 0 for t, _ in st):
            raise ValueError(tr("保压每段时间要 > 0", "Every packing step must last longer than 0"))
        s["pack"] = {"stages": st, "cool": float(pk.get("cool", 0.0)),
                     "T_eject": None if pk.get("T_eject") is None else float(pk["T_eject"])}
    return s


def auto_vent(stl, gates):
    """默认出气口：零件表面上离最近的浇口最远的那个点（最可能最后充满的地方）。"""
    pts = []
    with open(stl, encoding="utf-8", errors="ignore") as f:
        for line in f:
            t = line.split()
            if t and t[0] == "vertex":
                pts.append([float(x) for x in t[1:4]])
    P = np.unique(np.round(np.array(pts), 9), axis=0)
    G = np.array([g[:3] for g in gates], float)
    d = np.min(np.linalg.norm(P[:, None, :] - G[None, :, :], axis=2), axis=1)
    return tuple(float(x) for x in P[int(np.argmax(d))])


# ---------------------------------------------------------------- 写算例

def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _bbox_from_stl(stl):
    pts = []
    with open(stl, encoding="utf-8", errors="ignore") as f:
        for line in f:
            t = line.split()
            if t and t[0] == "vertex":
                pts.append([float(x) for x in t[1:4]])
    a = np.array(pts)
    return a.min(axis=0), a.max(axis=0)


def write_case(setup, case):
    """按设置写一个完整的 OpenFOAM 算例（Allrun 一跑就是网格 + 充填）。返回算例目录。"""
    s = setup
    if os.path.exists(case):
        shutil.rmtree(case)
    shutil.copytree(CASE_TEMPLATE, case)
    os.makedirs(os.path.join(case, "constant", "triSurface"))
    shutil.copy(s["stl"], os.path.join(case, "constant", "triSurface", "part.stl"))
    mm = 1e-3
    lo, hi = _bbox_from_stl(s["stl"])
    c = s["cell"]
    # 背景网格：零件外各留 1.02 格（零件面离背景格子面 0.02 格，不重合；方正的零件几乎不用贴合就对齐）
    lo, hi = lo - 1.02 * c, hi + 1.02 * c
    n = np.ceil((hi - lo) / c).astype(int)
    hi = lo + n * c
    v = [(lo[0], lo[1], lo[2]), (hi[0], lo[1], lo[2]), (hi[0], hi[1], lo[2]), (lo[0], hi[1], lo[2]),
         (lo[0], lo[1], hi[2]), (hi[0], lo[1], hi[2]), (hi[0], hi[1], hi[2]), (lo[0], hi[1], hi[2])]
    _write(os.path.join(case, "system", "blockMeshDict"), foam("dictionary", "system", "blockMeshDict", f"""convertToMeters {mm};
vertices
(
{chr(10).join("    " + vec(p) for p in v)}
);
blocks ( hex (0 1 2 3 4 5 6 7) ({n[0]} {n[1]} {n[2]}) simpleGrading (1 1 1) );
boundary ( background {{ type patch; faces ( (0 3 2 1) (4 5 6 7) (0 1 5 4) (2 3 7 6) (0 4 7 3) (1 2 6 5) ); }} );
"""))
    ins = vec(np.array(s["inside"]) * mm)
    _write(os.path.join(case, "system", "snappyHexMeshDict"), foam("dictionary", "system", "snappyHexMeshDict", f"""castellatedMesh true;
snap            true;
addLayers       false;
geometry {{ part.stl {{ type triSurfaceMesh; scale {mm}; name walls; }} }};
castellatedMeshControls
{{
    maxLocalCells 10000000; maxGlobalCells 50000000; minRefinementCells 0; maxLoadUnbalance 0.10; nCellsBetweenLevels 2;
    features ( );
    refinementSurfaces {{ walls {{ level (0 0); patchInfo {{ type wall; }} }} }}
    resolveFeatureAngle 30;
    refinementRegions {{ }}
    locationInMesh {ins};
    allowFreeStandingZoneFaces true;
}}
snapControls
{{
    nSmoothPatch 3; tolerance 1.0; nSolveIter 100; nRelaxIter 5;
    nFeatureSnapIter 15; implicitFeatureSnap true; explicitFeatureSnap false; multiRegionFeatureSnap false;
}}
addLayersControls {{ relativeSizes true; layers {{ }} expansionRatio 1.0; finalLayerThickness 0.3; minThickness 0.1;
    nGrow 0; featureAngle 60; nRelaxIter 3; nSmoothSurfaceNormals 1; nSmoothNormals 3; nSmoothThickness 10;
    maxFaceThicknessRatio 0.5; maxThicknessToMedialRatio 0.3; minMedianAxisAngle 90; nBufferCellsNoExtrude 0; nLayerIter 50; }}
meshQualityControls
{{
    maxNonOrtho 65; maxBoundarySkewness 20; maxInternalSkewness 4; maxConcave 80; minVol 1e-30; minTetQuality 1e-30;
    minArea -1; minTwist 0.02; minDeterminant 0.001; minFaceWeight 0.05; minVolRatio 0.01; minTriangleTwist -1;
    nSmoothScale 4; errorReduction 0.75;
}}
mergeTolerance 1e-6;
"""))
    # 浇口、出气口：面心在中心 ± r 的方框里的壁面面；给了法向（朝外）的再只留法向相近的面
    acts, patches = [], []
    for kind, pts in (("sym", s.get("symmetry", [])), ("vent", s["vents"]), ("inlet", s["gates"])):
        for i, g in enumerate(pts):
            nm = f"{kind}{i}"
            r = (g[6] if len(g) > 6 else s["gate_r"]) * mm
            c0 = np.array(g[:3]) * mm
            acts.append(f"""    {{ name {nm}; type faceSet; action new; source patchToFace; sourceInfo {{ name walls; }} }}
    {{ name {nm}; type faceSet; action subset; source boxToFace; sourceInfo {{ box {vec(c0 - r)} {vec(c0 + r)}; }} }}""")
            if len(g) >= 6:
                cs = g[7] if len(g) > 7 else 0.9
                acts.append(f"    {{ name {nm}; type faceSet; action subset; source normalToFace; sourceInfo {{ normal {vec(g[3:6])}; cos {cs}; }} }}")
            patches.append(f"    {{ name {nm}; patchInfo {{ type {'symmetry' if kind == 'sym' else 'patch'}; }} constructFrom set; set {nm}; }}")
    if s.get("mold_compliance", 0) > 0 and not s.get("mold_split"):
        # 模具变形（细则-对标SW-26）只加在开模方向那半模上：没分两半模时按零件包围盒中间分，两半模温一样
        d = np.abs(np.array(s.get("open_dir") or (0, 0, 1), dtype=float))
        ax = "xyz"[int(np.argmax(d))]
        plo, phi_ = _bbox_from_stl(s["stl"])
        k = "xyz".index(ax)
        s["mold_split"] = {"axis": ax, "at": float((plo[k] + phi_[k]) / 2), "T_b": s["T_mold"]}
    ms = s.get("mold_split")
    if ms:
        # 两半模不同模温（细则-对标SW-23 冷却接回）：沿开模方向 axis、坐标 > at 的壁面面归“B 半模”（wallsB）
        ax = "xyz".index(ms["axis"])
        lo, hi = [-1e3] * 3, [1e3] * 3
        lo[ax] = ms["at"] * mm
        acts.append(f"""    {{ name wallsB; type faceSet; action new; source patchToFace; sourceInfo {{ name walls; }} }}
    {{ name wallsB; type faceSet; action subset; source boxToFace; sourceInfo {{ box {vec(lo)} {vec(hi)}; }} }}""")
        for pt in patches:
            nm = pt.split("name ")[1].split(";")[0]
            acts.append(f"    {{ name wallsB; type faceSet; action delete; source faceToFace; sourceInfo {{ set {nm}; }} }}")
        patches.append("    { name wallsB; patchInfo { type wall; } constructFrom set; set wallsB; }")
    _write(os.path.join(case, "system", "topoSetDict"), foam("dictionary", "system", "topoSetDict",
                                                             "actions\n(\n" + "\n".join(acts) + "\n);\n"))
    _write(os.path.join(case, "system", "createPatchDict"), foam("dictionary", "system", "createPatchDict",
                                                                 "pointSync false;\npatches\n(\n" + "\n".join(patches) + "\n);\n"))
    _write(os.path.join(case, "system", "decomposeParDict"), foam("dictionary", "system", "decomposeParDict",
                                                                  f"numberOfSubdomains {s['nproc']};\nmethod scotch;\n"))
    # 材料
    mats = materials()
    m = mats[s["material"]]
    if m.get("test"):
        files = newtonian_files(s.get("mu", m["mu"]))
        for k, t in files.items():
            _write(os.path.join(case, "constant", k), t)
    else:
        for k in ("thermophysicalProperties.poly", "cpTable", "kappaTable", "solidificationProperties"):
            shutil.copy(os.path.join(m["dir"], k), os.path.join(case, "constant", k))
        # etaMax 不是材料数据，是求解器的粘度上限（固化后粘度封顶在这里；openInjMoldSim 原注释：取高了固化、保压时不稳）。
        # 冷模时 1e7 Pa·s 在三维网格上会发散，封顶 ETA_MAX（细则-对标SW-23 第七节变体排查）
        tp = os.path.join(case, "constant", "thermophysicalProperties.poly")
        with open(tp, encoding="utf-8") as f:
            txt = f.read()
        txt = re.sub(r"^(\s*etaMax\s+)([-+0-9.eE]+)\s*;",
                     lambda mm: f"{mm.group(1)}{min(float(mm.group(2)), ETA_MAX):.9g};", txt, flags=re.MULTILINE)
        _write(tp, txt)
    _write_fields(s, case)
    _write_control(s, case)
    tp = os.path.join(case, "constant", "thermophysicalProperties.poly")
    if os.path.exists(tp) and re.search(r"^\s*equationOfState\s+taitTg\s*;", open(tp, encoding="utf-8").read(), flags=re.MULTILINE):
        _add_relaxation(case)
    if s.get("mold_compliance", 0) > 0:
        _add_mold_compliance(s, case)
    _write(os.path.join(case, "setup.json"), json.dumps(s, ensure_ascii=False, indent=1))
    _write(os.path.join(case, "Allrun"), ALLRUN.format(np=s["nproc"]))
    os.chmod(os.path.join(case, "Allrun"), 0o755)
    return case


ALLRUN = """#!/bin/bash
# 问渠 CAD 填充分析：网格 + 充填
cd "${{0%/*}}" || exit 1
. $WM_PROJECT_DIR/bin/tools/RunFunctions
step() {{ echo "WQSTEP $1" ; }}
step mesh
runApplication blockMesh || exit 11
runApplication snappyHexMesh -overwrite || exit 13
runApplication topoSet || exit 14
runApplication createPatch -overwrite || exit 15
runApplication checkMesh
mkdir -p 0 && cp 0.orig/* 0/
runApplication -s C postProcess -func writeCellCentres -time 0
runApplication -s V postProcess -func writeCellVolumes -time 0
# 续算前把时间精度设够（细则-对标SW-26 查出的“偶发退出 rc 17”）：时间步很小时 OpenFOAM 会自动多写几位时间目录名
# （如 1.0109821429），续算时按 controlDict 的 timePrecision 找 1.010982143，找不到就退出
fixprec() {{
  local t d
  t=$(foamListTimes -latestTime 2>/dev/null | tail -n 1)
  d=$(echo "$t" | tr -d '.' | sed 's/^0*//')
  case "$t" in *e*|*E*|"") return ;; esac
  if [ ${{#d}} -gt "$(foamDictionary system/controlDict -entry timePrecision -value)" ]; then
    foamDictionary system/controlDict -entry timePrecision -set ${{#d}} > /dev/null
  fi
}}
solver() {{
  fixprec
  if [ {np} -gt 1 ]; then
    rm -rf processor*
    runApplication -s "$1" decomposePar -force || exit 16
    runParallel -s "$1" openInjMoldSim || exit 17
    runApplication -s "$1" reconstructPar -newTimes || exit 18
  else
    runApplication -s "$1" openInjMoldSim || exit 17
  fi
}}
step solve
solver fill
# 恒压充填（细则-对标SW-23）：按流量进料到 1 % 后，问渠写出 wqpress.sh 把浇口换成恒定压力，这里接着充填
if [ -f wqpress.sh ] && [ ! -f WQ_PRESS ]; then
  foamListTimes -latestTime | tail -n 1 > WQ_PRESS
  rm -f WQ_STOP
  bash ./wqpress.sh > log.wqpress 2>&1 || exit 25
  solver fill2
fi
# 保压、冷却（细则-对标SW-23）：充满时问渠写出 wqpack.sh / wqcool.sh（改边界条件和结束时间），这里接着算
if [ -f wqpack.sh ]; then
  foamListTimes -latestTime | tail -n 1 > WQ_SWITCH
  rm -f WQ_STOP
  step pack
  bash ./wqpack.sh > log.wqpack 2>&1 || exit 21
  solver pack
  if [ -f wqcool.sh ]; then
    rm -f WQ_STOP
    step cool
    bash ./wqcool.sh > log.wqcool 2>&1 || exit 23
    solver cool
  fi
fi
step done
"""


# ---------------------------------------------------------------- 细则-对标SW-26：模具变形、比容松弛

FV_SOLVERS_DYM = """
    pcorrFinal
    {
        $pcorr;
    }

    "cellDisplacement.*"
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-08;
        relTol          0;
    }
"""
FV_SOLVER_VF = """
    "(vf|vfFinal)"
    {
        solver          smoothSolver;
        smoother        GaussSeidel;
        tolerance       1e-08;
        relTol          0;
    }
"""


def _into_dict(path, key, text):
    """把 text 插进 OpenFOAM 字典文件里 key 那一节的末尾（花括号配对）。"""
    with open(path, encoding="utf-8") as f:
        s = f.read()
    k = s.index("{", re.search(rf"^{key}\b", s, flags=re.MULTILINE).start())
    depth = 0
    for m in range(k, len(s)):
        depth += {"{": 1, "}": -1}.get(s[m], 0)
        if depth == 0:
            break
    _write(path, s[:m] + text + s[m:])


def _add_relaxation(case):
    """比容松弛材料（状态方程 taitTg，Krebelj 2019）：自由体积 vf 的输运格式和解法。"""
    _into_dict(os.path.join(case, "system", "fvSchemes"), "divSchemes", "    div(phi,vf)     Gauss upwind;\n")
    _into_dict(os.path.join(case, "system", "fvSolution"), "solvers", FV_SOLVER_VF)


def _add_mold_compliance(s, case):
    """模具变形：B 半模（开模方向那一侧，wallsB）沿开模方向整体外移 = 柔度 × 壁面平均表压（求解器里的 wqMoldCompliance），
    网格只沿这一个方向动（displacementComponentLaplacian）。壁面速度跟着墙走（movingWallVelocity）。"""
    ax = s["mold_split"]["axis"]
    _write(os.path.join(case, "constant", "dynamicMeshDict"), foam("dictionary", "constant", "dynamicMeshDict", f"""dynamicFvMesh   dynamicMotionSolverFvMesh;
motionSolverLibs ("libfvMotionSolvers.so");
motionSolver    displacementComponentLaplacian;
displacementComponentLaplacianCoeffs {{ component {ax}; diffusivity uniform; applyPointLocation off; }}
"""))
    sym = "".join(f"    sym{i} {{ type symmetry; }}\n" for i in range(len(s.get("symmetry", []))))
    _write(os.path.join(case, "0.orig", "pointDisplacement" + ax), foam("pointScalarField", "0", "pointDisplacement" + ax, f"""dimensions      [0 1 0 0 0 0 0];
internalField   uniform 0;
boundaryField
{{
    ".*"   {{ type slip; }}
    walls  {{ type fixedValue; value uniform 0; }}
    wallsB
    {{
        type            wqMoldCompliance;
        compliance      {s["mold_compliance"] * 1e-12:.9g};   // m/Pa（{s["mold_compliance"]:g} µm/MPa）
        value           uniform 0;
    }}
{sym}}}
"""))
    u = os.path.join(case, "0.orig", "U")
    with open(u, encoding="utf-8") as f:
        t = f.read()
    for pn in ("walls", "wallsB"):
        t = t.replace(f"    {pn}\n    {{\n        type fixedValue;\n        value uniform (0 0 0);\n",
                      f"    {pn}\n    {{\n        type movingWallVelocity;\n        value uniform (0 0 0);\n")
    _write(u, t)
    _into_dict(os.path.join(case, "system", "fvSolution"), "solvers", FV_SOLVERS_DYM)


def _bc(walls, inlet, vent, s, extra="", wall_b=None):
    pats = [("walls", walls)] + ([("wallsB", wall_b or walls)] if s.get("mold_split") else [])
    pats += [(f"inlet{i}", inlet[i] if isinstance(inlet, list) else inlet) for i in range(len(s["gates"]))]
    pats += [(f"vent{i}", vent) for i in range(len(s["vents"]))]
    pats += [(f"sym{i}", "        type symmetry;\n") for i in range(len(s.get("symmetry", [])))]
    return "boundaryField\n{\n" + "".join(f"    {n}\n    {{\n{b}    }}\n" for n, b in pats) + extra + "}\n"


def _wall_T(s, T_mold=None):
    """模壁的温度边界：按换热系数 h_mold 向模温 T_mold 散热（openInjMoldSim 算例的写法）。"""
    Tm = s["T_mold"] if T_mold is None else T_mold
    return [("type", WALL_BC), ("kappaMethod", "lookup"), ("mode", "coefficient"), ("Ta", f"uniform {Tm + 273.15}"),
            ("h", f"uniform {s['h_mold']}"), ("value", f"uniform {s['T_melt'] + 273.15}"), ("kappa", "mojKappaOut"),
            ("Qr", "none"), ("relaxation", "1")] + ([("hpr", H_MOLD_P)] if s.get("h_mold_p") else [])


# 模壁换热系数随压力（Delaunay、Lenczner、Jarny 等的实测，Krebelj 等 2019 / 2020 的算例用它；Pa → W/(m²K)，线性）
H_MOLD_P = "table ((0 1019.52) (1e8 5383.56))"


def _write_fields(s, case):
    T0 = s["T_melt"] + 273.15
    Tw = s["T_mold"] + 273.15
    d = os.path.join(case, "0.orig")
    ng = max(1, len(s["gates"]))
    share = s.get("gate_share") or [1.0 / ng] * ng  # 几个浇口分流量的比例（默认平分）
    u_in = [f"        type flowRateInletVelocity;\n        volumetricFlowRate constant {s['Q'] * 1e-6 * w:.9g};\n        value uniform (0 0 0);\n"
            for w in share]
    p_in = f"        type fixedFluxPressure;\n        value uniform {s['p_air']};\n"
    vent_u = "        type pressureInletOutletVelocity;\n        value uniform (0 0 0);\n"
    wall_u = "        type fixedValue;\n        value uniform (0 0 0);\n"
    _write(os.path.join(d, "U"), foam("volVectorField", "0", "U", "dimensions [0 1 -1 0 0 0 0];\ninternalField uniform (0 0 0);\n"
                                      + _bc(wall_u, u_in, vent_u, s)))
    _write(os.path.join(d, "p_rgh"), foam("volScalarField", "0", "p_rgh", f"dimensions [1 -1 -2 0 0 0 0];\ninternalField uniform {s['p_air']};\n"
                                          + _bc(f"        type fixedFluxPressure;\n        value uniform {s['p_air']};\n", p_in,
                                                f"        type fixedValue;\n        value uniform {s['p_air']};\n", s)))
    _write(os.path.join(d, "p"), foam("volScalarField", "0", "p", f"dimensions [1 -1 -2 0 0 0 0];\ninternalField uniform {s['p_air']};\n"
                                      + _bc(*(f"        type calculated;\n        value uniform {s['p_air']};\n",) * 3, s)))
    tw = "".join(f"        {k} {v};\n" for k, v in _wall_T(s))
    ms = s.get("mold_split")
    tw_b = "".join(f"        {k} {v};\n" for k, v in _wall_T(s, ms["T_b"])) if ms else None
    # 型腔里一开始的空气按模温（它本来就在模具里）。openInjMoldSim 的算例按熔体温度，冷模时空气贴着模壁急剧收缩、
    # 带出上百 m/s 的乱流，充填发散（细则-对标SW-23 第七节）。WQ_AIR_T=melt 可退回原写法
    T_air = T0 if os.environ.get("WQ_AIR_T") == "melt" else Tw
    _write(os.path.join(d, "T"), foam("volScalarField", "0", "T", f"dimensions [0 0 0 1 0 0 0];\ninternalField uniform {T_air};\n"
                                      + _bc(tw, f"        type fixedValue;\n        value uniform {T0};\n",
                                            f"        type inletOutlet;\n        inletValue uniform {T0};\n        value uniform {T0};\n", s,
                                            wall_b=tw_b)))
    _write(os.path.join(d, "alpha.poly"), foam("volScalarField", "0", "alpha.poly", "dimensions [0 0 0 0 0 0 0];\ninternalField uniform 0;\n"
                                               + _bc("        type zeroGradient;\n", "        type fixedValue;\n        value uniform 1;\n",
                                                     "        type inletOutlet;\n        inletValue uniform 0;\n        value uniform 0;\n", s)))
    _write(os.path.join(d, "shrRate"), foam("volScalarField", "0", "shrRate", "dimensions [0 0 -1 0 0 0 0];\ninternalField uniform 0;\n"
                                            + _bc(*("        type zeroGradient;\n",) * 3, s)))


def _write_control(s, case):
    end = s["end_time"]
    wi = end / s["n_writes"]
    fns = """functions
{
    wqStop
    {
        type {stop}; libs ("libutilityFunctionObjects.so");
        file "$FOAM_CASE/WQ_STOP"; action writeNow;
    }
    fill
    {
        type volFieldValue; libs ("libfieldFunctionObjects.so");
        writeControl timeStep; writeInterval 1; writeFields false; log false;
        regionType all; operation volIntegrate; fields (alpha.poly);
    }
    inletP
    {
        type surfaceFieldValue; libs ("libfieldFunctionObjects.so");
        writeControl timeStep; writeInterval 1; writeFields false; log false;
        regionType patch; name inlet0; operation areaAverage; fields (p);
    }
    mass
    {
        type volFieldValue; libs ("libfieldFunctionObjects.so");
        writeControl timeStep; writeInterval 1; writeFields false; log false;
        regionType all; operation volIntegrate; fields (rho);
    }
{inletM}}
"""
    # 每个浇口进来的质量流量（kg/s，进为负）：保压时看补了多少料、浇口什么时候冻住（细则-对标SW-23）
    fns = fns.replace("{inletM}", "".join(f"""    inletM{i}
    {{
        type surfaceFieldValue; libs ("libfieldFunctionObjects.so");
        writeControl timeStep; writeInterval 1; writeFields false; log false;
        regionType patch; name inlet{i}; operation sum; fields (rhoPhi);
    }}
""" for i in range(len(s["gates"]))))
    # 收到 WQ_STOP 就写出当前结果后停：OpenFOAM 7 叫 abort，OpenFOAM 8 改名 stopAtFile（不认 abort，只警告、不停，
    # 细则-对标SW-22 第七节：两版对数时 8 版的短射、充满都没按时停下，多算了一大截）
    fns = fns.replace("{stop}", "stopAtFile" if OF_MAJOR >= 8 else "abort")
    _write(os.path.join(case, "system", "controlDict"), foam("dictionary", "system", "controlDict", f"""application     openInjMoldSim;
startFrom       latestTime;
startTime       0;
stopAt          endTime;
endTime         {end:.9g};
deltaT          1e-7;
writeControl    adjustableRunTime;
writeInterval   {wi:.9g};
purgeWrite      0;
writeFormat     ascii;
writePrecision  8;
writeCompression off;
timeFormat      general;
timePrecision   10;
runTimeModifiable yes;
adjustTimeStep  yes;
maxCo           0.15;
maxDeltaT       {wi:.9g};
maxAlphaCo      0.15;
{fns}"""))


# ---------------------------------------------------------------- 运行

def runner_prefix():
    """怎么调 OpenFOAM：WQ_MOLDFLOW_RUN 环境变量（开发用容器等，{case} 换成算例目录，{cmd} 换成命令）；
    没设时：Linux 上直接 source /opt/openfoam7/etc/bashrc；Windows 上走 WSL（发行版 WQ_MOLDFLOW_WSL，默认 Ubuntu-20.04）。"""
    return os.environ.get("WQ_MOLDFLOW_RUN", "")


def wsl_distro():
    return os.environ.get("WQ_MOLDFLOW_WSL", "Ubuntu-20.04")


def _win_to_wsl(p):
    r"""Windows 路径 → WSL 里的路径：\\wsl$\<发行版>\a\b（或 \\wsl.localhost\…）→ /a/b；C:\a → /mnt/c/a。"""
    q = p.replace("/", "\\")
    for pre in ("\\\\wsl$\\", "\\\\wsl.localhost\\"):
        if q.lower().startswith(pre.lower()):
            rest = q[len(pre):].split("\\", 1)
            return "/" + (rest[1].replace("\\", "/") if len(rest) > 1 else "")
    p = os.path.abspath(p)
    return "/mnt/" + p[0].lower() + p[2:].replace("\\", "/")


_WSL_HOME = {}


def default_base():
    r"""Windows 上算例默认放在 WSL 自己的文件系统里（\\wsl$\<发行版>\<家目录>\WenQuestFill）：
    放在 C 盘（/mnt/c）时求解器每一步都往 Windows 盘上写小文件，又慢又曾把 GitHub 的 Windows 服务器拖到失联（细则-14 偏差 11）。
    取不到 WSL 家目录（没装 WSL）时返回 None。不是 Windows 也返回 None。"""
    if os.name != "nt" or BACKEND != "wsl":
        return None
    d = wsl_distro()
    if d not in _WSL_HOME:
        try:
            r = subprocess.run(["wsl", "-d", d, "--exec", "bash", "-c", "echo $HOME"], capture_output=True, text=True,
                               timeout=60, **_no_window())
            h = r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else ""
        except Exception:
            h = ""
        _WSL_HOME[d] = h if h.startswith("/") else None
    h = _WSL_HOME[d]
    return None if h is None else "\\\\wsl$\\" + d + h.replace("/", "\\") + "\\WenQuestFill"


def _of_safe(p):
    """OpenFOAM 认的路径：只有 ASCII、没有空格和引号（blockMesh 见到空格直接报 fileName::stripInvalid 退出）。"""
    return all(c.isascii() and not c.isspace() and c not in "\"'" for c in p)


def safe_dir(base):
    """算例的上级目录换成 OpenFOAM 认的路径（细则-对标SW-22 第七节：用户名带空格、中文时，
    默认目录 C:\\Users\\张 三\\… 会让 blockMesh 起不来）。Windows 先试 8.3 短路径，不行就用 系统盘\\WenQuestFill。"""
    if _of_safe(base):
        return base
    if os.name == "nt":
        try:
            import ctypes

            os.makedirs(base, exist_ok=True)
            buf = ctypes.create_unicode_buffer(32768)
            if ctypes.windll.kernel32.GetShortPathNameW(base, buf, 32768) and _of_safe(buf.value):
                return buf.value
        except (OSError, AttributeError, ValueError):  # 拿不到短路径就用下面的
            pass
        return os.path.join(os.environ.get("SystemDrive", "C:") + "\\", "WenQuestFill")
    import tempfile

    return os.path.join(tempfile.gettempdir(), "WenQuestFill")


def safe_name(name):
    """算例目录名：字母、数字、_ - . 之外的字符（空格、中文）换成 _；换过的加原名的短校验码，免得两个文件撞名。"""
    out = "".join(c if (c.isascii() and (c.isalnum() or c in "_-.")) else "_" for c in name)
    if out != name:
        import hashlib

        out += "_" + hashlib.md5(name.encode("utf-8")).hexdigest()[:6]
    return out


# 细则-对标SW-22 第七节：Windows 上不用 WSL、直接用 blueCFD-Core 2020-1（OpenFOAM 8 的 Windows 原生版，MSYS2 / MinGW）。
# 装了 blueCFD（WQ_BLUECFD，默认 C:\PROGRA~1\blueCFD-Core-2020）就用它，没装才走 WSL；WQ_MOLDFLOW_BACKEND=wsl / bluecfd 可强制。
BLUECFD = os.environ.get("WQ_BLUECFD", "C:\\PROGRA~1\\blueCFD-Core-2020")


def _bluecfd_bin(name):
    return os.path.join(BLUECFD, "msys64", "usr", "bin", name)


def _backend():
    b = os.environ.get("WQ_MOLDFLOW_BACKEND", "")
    if b:
        return b
    if os.name != "nt":
        return "posix"
    return "bluecfd" if os.path.exists(_bluecfd_bin("bash.exe")) else "wsl"


BACKEND = _backend()


def _win_to_msys(p):
    r"""Windows 路径 → MSYS2 里的路径：C:\a\b → /c/a/b。"""
    p = os.path.abspath(p) if os.name == "nt" else p
    if len(p) > 1 and p[1] == ":":
        return "/" + p[0].lower() + p[2:].replace("\\", "/")
    return p.replace("\\", "/")


# OpenFOAM 的环境脚本；Linux / WSL 默认 OpenFOAM 7，blueCFD 是 OpenFOAM 8（要带上它的 Windows 设定）
OF_BASHRC = os.environ.get("WQ_OPENFOAM_BASHRC") or (
    _win_to_msys(os.path.join(BLUECFD, "OpenFOAM-8", "etc", "bashrc"))
    + " WM_OSTYPE=MSwindows WM_MPLIB=MSMPI WM_TARGET_ARCH=mingw_w64" if BACKEND == "bluecfd" else "/opt/openfoam7/etc/bashrc")
# OpenFOAM 8 版（moldflow_setup/openInjMoldSim-of8.patch）把 OpenFOAM 7 的模具壁面换热边界条件原样带进求解器，改名
# mojExternalWallHeatFluxTemperature（OpenFOAM 8 自带的同名条件不认 kappaMethod lookup）
OF_MAJOR = int(os.environ.get("WQ_OPENFOAM_VERSION", "8" if BACKEND == "bluecfd" else "7"))
WALL_BC = "mojExternalWallHeatFluxTemperature" if OF_MAJOR >= 8 else "externalWallHeatFluxTemperature"


def command(case, cmd):
    """在算例目录里跑一条 OpenFOAM 命令的完整命令行（列表）。"""
    tmpl = runner_prefix()
    inner = f"source {OF_BASHRC} >/dev/null 2>&1; cd {shlex.quote(case)}; {cmd}"
    if tmpl:
        return shlex.split(tmpl.format(case=case, cmd=shlex.quote(inner)))
    if BACKEND == "bluecfd":
        # blueCFD 的 MPI 库目录叫 MS-MPI-7.1，环境脚本按 MSMPI 设的目录对不上，Pstream 库找不到：两个目录都补进 PATH（单核用 dummy 就够）
        # Windows 找 DLL 看 PATH，不看 LD_LIBRARY_PATH：把 OpenFOAM 的库目录都补进 PATH
        libs = ('PATH="$PATH:$FOAM_LIBBIN:$FOAM_USER_LIBBIN:$FOAM_SITE_LIBBIN:$LD_LIBRARY_PATH"; '
                'for d in "$FOAM_LIBBIN/MS-MPI-7.1" "$FOAM_LIBBIN/dummy"; do [ -d "$d" ] && PATH="$PATH:$d"; done; export PATH')
        inner = f"source {OF_BASHRC} >/dev/null 2>&1; {libs}; cd {shlex.quote(_win_to_msys(case))}; {cmd}"
        # MSYS2 的登录 shell 要 MSYSTEM=MINGW64 才把 MinGW 的编译器和库放进 PATH
        return [_bluecfd_bin("env.exe"), "MSYSTEM=MINGW64", "CHERE_INVOKING=1", "/usr/bin/bash", "-l", "-c", inner]
    if os.name == "nt":
        wcase = _win_to_wsl(case)
        inner = f"source {OF_BASHRC} >/dev/null 2>&1; cd {shlex.quote(wcase)}; {cmd}"
        return ["wsl", "-d", wsl_distro(), "--exec", "bash", "-c", inner]
    return ["bash", "-c", inner]


def available():
    """求解器装好了没有：(True, 版本说明) 或 (False, 原因)。"""
    try:
        import tempfile

        with _plain_dll_search():
            r = subprocess.run(command(tempfile.gettempdir(), "which openInjMoldSim && echo $WM_PROJECT_VERSION"),
                               capture_output=True, text=True, timeout=60, **_no_window())
    except Exception as e:
        return False, str(e)
    out = (r.stdout or "").strip().splitlines()
    if r.returncode == 0 and out and out[0].endswith(("openInjMoldSim", "openInjMoldSim.exe")):
        return True, "OpenFOAM " + (out[-1] if len(out) > 1 else "?")
    return False, (r.stderr or r.stdout or "").strip()[-400:] or f"rc={r.returncode}"


def solver_tag():
    """求解器旁的问渠版本标记（安装脚本写的 openInjMoldSim.wq；旧版没有，返回空串）。wq26 起有模具变形、比容松弛。"""
    try:
        import tempfile

        with _plain_dll_search():
            r = subprocess.run(command(tempfile.gettempdir(), 'cat "$(dirname "$(which openInjMoldSim)")/openInjMoldSim.wq"'),
                               capture_output=True, text=True, timeout=60, **_no_window())
        return (r.stdout or "").strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def needs_wq26(s):
    """这个设置要不要 wq26 版求解器（模具变形、比容松弛材料）。"""
    if s.get("mold_compliance", 0) > 0:
        return True
    m = materials().get(s.get("material"), {})
    return bool(m.get("relaxation"))


def _no_window():
    if os.name == "nt":
        return {"creationflags": 0x08000000}
    return {}


class _plain_dll_search:
    """Windows：开子进程时暂时去掉本进程设的 DLL 目录（SetDllDirectory）。
    子进程会继承这个设定：问渠 CAD（FreeCAD / Qt）把自己的 bin 设了进去，blueCFD 的 blockMesh 就先载到问渠 CAD 带的
    同名 DLL，起不来、也不报错（细则-对标SW-22 第七节，bench-sw 49694889588：直接跑测试能算，在问渠 CAD 里退出码 11）。"""

    def __enter__(self):
        self.old = None
        if os.name == "nt":
            try:
                import ctypes

                k = ctypes.windll.kernel32
                buf = ctypes.create_unicode_buffer(32768)
                n = k.GetDllDirectoryW(32768, buf)
                self.old = buf.value if n else None
                k.SetDllDirectoryW(None)
            except Exception:  # noqa: BLE001 — 拿不到就照旧
                self.old = None
        return self

    def __exit__(self, *a):
        if os.name == "nt" and self.old:
            import contextlib
            import ctypes

            with contextlib.suppress(Exception):
                ctypes.windll.kernel32.SetDllDirectoryW(self.old)


def start(case):
    """后台开始跑 Allrun，返回 Popen（输出写 case/log.wq）。"""
    log = open(os.path.join(case, "log.wq"), "w", encoding="utf-8")
    # 降低优先级：算的时候问渠 CAD 界面还要响应
    with _plain_dll_search():
        return subprocess.Popen(command(case, "nice -n 10 bash ./Allrun"), stdout=log, stderr=subprocess.STDOUT, **_no_window())


FULL = 0.995   # 充满比例到这个数算充满（剩下的是被压缩的空气）
P_END_AT = 0.98  # 充填结束的压力、锁模力取充满 98 % 的时刻
AIR_MIN = 0.01    # 充满时空气比例到这个数以上、且 ≥ 最多那格的 1/4 的格子算气穴
STOP_AT = 0.998


def watch(case):
    """边算边看：充满了、或（给流量时）浇口压力超过上限，就让求解器写出当前结果后停下（写 WQ_STOP 文件）。
    返回 None（继续）或停下的原因 "full" / "over_pressure"。"""
    s = _setup(case)
    if os.path.exists(os.path.join(case, "WQ_STOP")):
        return "stopped"
    if os.path.exists(os.path.join(case, "WQ_SWITCH")):
        return None  # 已在保压 / 冷却：算到设定的时间自己停
    stage, t, frac = progress(case)
    if s["mode"] == "pressure" and not os.path.exists(os.path.join(case, "WQ_PRESS")):
        if frac >= PRIME:
            write_press_script(case, s)
            _write(os.path.join(case, "WQ_STOP"), "prime\n")
            return "prime"
        return None
    why = None
    if frac >= STOP_AT:
        why = "full"
    elif (s.get("vents") or s["mode"] == "pressure") and _plateau(case, s) is not None:
        why = "full"
    else:
        ip = _all_dat(case, "inletP", "surfaceFieldValue.dat")
        if s["mode"] != "pressure" and len(ip) and (ip[:, 1].max() - s['p_air']) / 1e6 > s["p_max"]:
            why = "over_pressure"
    if why:
        if why == "full" and s.get("pack"):
            write_pack_scripts(case, s, t)  # 先写保压脚本，再让求解器停：Allrun 看到脚本就接着算保压
        _write(os.path.join(case, "WQ_STOP"), why + "\n")
    return why


# 保压段的 Courant 数和时间步上限。原照 openInjMoldSim 的 fill_pack 取 0.01、2e-4 s；充填修稳后放到 0.1、2e-3 s，
# PP 玻纤直条结果差 < 1 %、快 4 倍（细则-对标SW-23 第七节）；环境变量可改回
PACK_CO = float(os.environ.get("WQ_PACK_CO", "0.1"))
PACK_DT = float(os.environ.get("WQ_PACK_DT", "2e-3"))
PRIME = 0.01  # 恒压充填：按流量先进料到 1 %，再换成恒定浇口压力


def write_press_script(case, s):
    """恒压充填：浇口从“给流量”换成“给压力”（保压用的同一种写法），Allrun 接着算充填。"""
    pa = s["p_air"] + s["p_inlet"] * 1e6
    out = ["set -e", 'LT=$(foamListTimes -latestTime -withZero | tail -n 1)', 'echo "press from $LT"',
           'foamDictionary "$LT/uniform/time" -entry deltaT -set 1e-8 > /dev/null']
    for i in range(len(s["gates"])):
        out += _bc_cmds("LT", "p_rgh", f"inlet{i}", [("type", "fixedValue"), ("value", f"uniform {pa:.9g}")])
        out += _bc_cmds("LT", "U", f"inlet{i}", [("type", "pressureInletOutletVelocity"), ("value", "uniform (0 0 0)")])
    _write(os.path.join(case, "wqpress.sh"), "\n".join(out) + "\n")


def _bc_cmds(time_var, field, patch, entries):
    """foamDictionary 改一个边界：先删掉旧的，再按 entries 一条条加（-set 只能改已有的键，换类型时旧键会留着打架）。"""
    e = f"boundaryField.{patch}"
    out = [f'foamDictionary "${time_var}/{field}" -entry {e} -remove > /dev/null']
    out.append(f'foamDictionary "${time_var}/{field}" -entry {e} -add "{{}}" > /dev/null')
    out += [f'foamDictionary "${time_var}/{field}" -entry {e}.{k} -add "{v}" > /dev/null' for k, v in entries]
    return out


def write_pack_scripts(case, s, t_switch):
    """充满时写保压、冷却两段的脚本（Allrun 接着跑）：浇口改成给压力（分段表），出气口封上；保压完浇口也封上，再冷却。"""
    ip = _all_dat(case, "inletP", "surfaceFieldValue.dat")
    p_sw = float(ip[-1, 1] - s["p_air"]) if len(ip) else 0.0
    t0 = float(t_switch)
    tab, t = [], t0
    for dt, pm in s["pack"]["stages"]:
        pa = s["p_air"] + (0.8 * p_sw if pm is None else pm * 1e6)
        tab.append((t, pa))
        t += dt
        tab.append((t, pa))
    t_pack = t
    table = "table (" + " ".join(f"({a:.9g} {b:.9g})" for a, b in [(0.0, tab[0][1])] + tab) + ")"
    wall_T = _wall_T(s)
    ng, nv = len(s["gates"]), len(s["vents"])
    head = ["set -e", 'LT=$(foamListTimes -latestTime -withZero | tail -n 1)', 'echo "pack from $LT"']
    pk = list(head)
    pk += [f"foamDictionary system/controlDict -entry endTime -set {t_pack:.9g} > /dev/null",
           f"foamDictionary system/controlDict -entry writeInterval -set {max((t_pack - t0) / 40, 1e-4):.9g} > /dev/null",
           f"foamDictionary system/controlDict -entry maxDeltaT -set {min(PACK_DT, max((t_pack - t0) / 400, 1e-5)):.9g} > /dev/null",
           # 保压时压力波一来一回、靠近浇口的料开始固化，时间步放开就发散（直条试算 0.5 s 处炸）：照 openInjMoldSim 的 fill_pack，Courant 数压到 0.01
           f"foamDictionary system/controlDict -entry maxCo -set {PACK_CO:g} > /dev/null",
           'foamDictionary "$LT/uniform/time" -entry deltaT -set 1e-8 > /dev/null']
    for i in range(ng):
        pk += _bc_cmds("LT", "p_rgh", f"inlet{i}", [("type", "uniformFixedValue"), ("uniformValue", table),
                                                    ("value", f"uniform {tab[0][1]:.9g}")])
        pk += _bc_cmds("LT", "U", f"inlet{i}", [("type", "pressureInletOutletVelocity"), ("value", "uniform (0 0 0)")])
    for i in range(nv):
        pk += _close_patch("LT", f"vent{i}", wall_T, s)
    _write(os.path.join(case, "wqpack.sh"), "\n".join(pk) + "\n")
    if s["pack"]["cool"] > 0:
        t_end = t_pack + s["pack"]["cool"]
        cl = list(head)
        cl += [f"foamDictionary system/controlDict -entry endTime -set {t_end:.9g} > /dev/null",
               f"foamDictionary system/controlDict -entry writeInterval -set {max(s['pack']['cool'] / 20, 1e-4):.9g} > /dev/null",
               # 冷却时浇口已封、几乎不流动，时间步只受导热精度限制：放到冷却时间的 1/400（保压的 2e-4 s 上限冷 5 s 要几个钟头）
               f"foamDictionary system/controlDict -entry maxDeltaT -set {max(s['pack']['cool'] / 400, 1e-5):.9g} > /dev/null",
               "foamDictionary system/controlDict -entry maxCo -set 0.15 > /dev/null",
               'foamDictionary "$LT/uniform/time" -entry deltaT -set 1e-6 > /dev/null']
        for i in range(ng):
            cl += _close_patch("LT", f"inlet{i}", wall_T, s)
        _write(os.path.join(case, "wqcool.sh"), "\n".join(cl) + "\n")
    _write(os.path.join(case, "pack.json"), json.dumps({"t_switch": t0, "p_switch_Pa": p_sw, "table": tab,
                                                        "t_pack_end": t_pack, "cool": s["pack"]["cool"]}, indent=1))


def tait_params(case):
    """算例里材料的 Tait 参数（constant/thermophysicalProperties.poly 的 equationOfState 一节）。"""
    with open(os.path.join(case, "constant", "thermophysicalProperties.poly"), encoding="utf-8", errors="ignore") as f:
        txt = f.read()
    sec = txt[txt.index("equationOfState\n"):] if "equationOfState\n" in txt else txt
    out = {}
    for k in TAIT_KEYS:
        m = re.search(rf"\b{k}\s+([-+0-9.eE]+)\s*;", sec)
        if m:
            out[k] = float(m.group(1))
    return out


def tait_v(b, T, p):
    """比容 m³/kg：openInjMoldSim 的 polymerPVT（双域 Tait，C = 0.0894；转变温度 b5 + b6·p 上下 1 K 线性过渡）。T 单位 K、p 单位 Pa（表压）。"""
    T, p = np.asarray(T, float), np.asarray(p, float)
    C = 0.0894
    vm = (b["b1m"] + b["b2m"] * (T - b["b5"])) * (1 - C * np.log(1 + p / b["b3m"] * np.exp(b["b4m"] * (T - b["b5"]))))
    vs = ((b["b1s"] + b["b2s"] * (T - b["b5"])) * (1 - C * np.log(1 + p / b["b3s"] * np.exp(b["b4s"] * (T - b["b5"]))))
          + b.get("b7", 0.0) * np.exp(b.get("b8", 0.0) * (T - b["b5"]) - b.get("b9", 0.0) * p))
    T0 = b["b5"] + b["b6"] * p
    w = np.clip((T - (T0 - 1.0)) / 2.0, 0.0, 1.0)
    return w * vm + (1 - w) * vs


def pack_results(case):
    """保压、冷却的结果（细则-对标SW-23）；没算保压返回 None。
    体积收缩率：格子里的料（ρ_末·V）脱模冷到室温、常压后的体积比型腔小多少 = 1 − ρ_末 · v(T_室, 0)。"""
    pj = os.path.join(case, "pack.json")
    if not os.path.exists(pj) or not os.path.exists(os.path.join(case, "WQ_SWITCH")):
        return None
    with open(pj, encoding="utf-8") as f:
        pk = json.load(f)
    s = _setup(case)
    t0, t1 = pk["t_switch"], pk["t_pack_end"]
    V = read_field(os.path.join(case, "0", "V"))
    nc = len(V)
    ts = [x for x in times(case) if x[0] > t0 + 1e-12]
    if not ts:
        return None
    t_last, d_last = ts[-1]
    rho = read_field(os.path.join(case, d_last, "rho"), nc)
    Tk = read_field(os.path.join(case, d_last, "T"), nc)
    b = tait_params(case)
    shrink = 1.0 - rho * tait_v(b, s["T_room"] + 273.15, 0.0) if b else np.full(nc, np.nan)
    # 没充满的格子（困气处）密度是空气和料混的：料的密度按 ρ/α 算（空气密度小三个数量级）；α < 0.5 的当空气，不算收缩
    fa = os.path.join(case, d_last, "alpha.poly")
    if os.path.exists(fa) and b:
        al = read_field(fa, nc)
        shrink = np.where(al >= 0.5, 1.0 - rho / np.maximum(al, 0.5) * tait_v(b, s["T_room"] + 273.15, 0.0), np.nan)
    mass = _all_dat(case, "mass", "volFieldValue.dat")
    qin = None
    for i in range(len(s["gates"])):
        a = _all_dat(case, f"inletM{i}", "surfaceFieldValue.dat")
        if len(a):
            qin = a if qin is None else np.c_[a[:, 0], qin[:, 1] + np.interp(a[:, 0], qin[:, 0], qin[:, 1])]
    out = {"t_switch": t0, "t_pack_end": t1, "t_end": t_last, "p_switch_MPa": pk["p_switch_Pa"] / 1e6,
           "table": pk["table"], "shrink": shrink, "T_end": Tk - 273.15}
    # 冻结层：保压结束那一刻低于不流动温度 TnoFlow 的格子（测试流体没有 TnoFlow 就不报）
    with open(os.path.join(case, "constant", "thermophysicalProperties.poly"), encoding="utf-8", errors="ignore") as f:
        mt = re.search(r"\bTnoFlow\s+([-+0-9.eE]+)\s*;", f.read())
    d_pe = min(ts, key=lambda x: abs(x[0] - t1))[1]
    out["T_pack_end"] = read_field(os.path.join(case, d_pe, "T"), nc) - 273.15
    out["T_noflow"] = float(mt.group(1)) - 273.15 if mt else -np.inf
    out["frozen_pct_pack_end"] = float(np.sum(V[out["T_pack_end"] < out["T_noflow"]]) / V.sum() * 100) if mt else None
    if len(mass):
        m0, m1 = np.interp(t0, mass[:, 0], mass[:, 1]), np.interp(t1, mass[:, 0], mass[:, 1])
        out["mass_switch_g"], out["mass_pack_g"] = m0 * 1e3, m1 * 1e3
        if qin is not None:
            sel = (qin[:, 0] >= t0) & (qin[:, 0] <= t1)
            q = qin[sel]
            added = -float(np.sum((q[1:, 1] + q[:-1, 1]) * np.diff(q[:, 0])) / 2) if len(q) > 1 else 0.0  # 梯形积分（新 numpy 没有 trapz）
            out["mass_in_g"] = added * 1e3
            # 质量守恒：保压期间 浇口流进的 − 型腔里多出的，占型腔质量的比例
            out["mass_balance"] = (added - (m1 - m0)) / m1
    # 浇口冻结：浇口旁边的格子全都低于转变温度（b5 + b6·p，固化）的最早时刻
    if b:
        mesh = read_mesh(case)
        own = np.concatenate([mesh["owner"][mesh["patches"][f"inlet{i}"][0]:sum(mesh["patches"][f"inlet{i}"])]
                              for i in range(len(s["gates"])) if f"inlet{i}" in mesh["patches"]] or [np.zeros(0, int)])
        for t, d in ts:
            if not len(own):
                break
            Tg = read_field(os.path.join(case, d, "T"), nc)[own]
            pg = read_field(os.path.join(case, d, "p"), nc)[own] - s["p_air"]
            if np.all(Tg < b["b5"] + b["b6"] * np.maximum(pg, 0)):
                out["t_gate_freeze"] = float(t)
                break
    # 冷到顶出温度：零件最热的格子也低于顶出温度的时刻（两次写出之间线性插值）；没给顶出温度或没冷到就没有
    Te = s["pack"].get("T_eject")
    if Te is not None:
        prev = None
        for t, d in ts:
            if t <= t1 + 1e-12:
                continue
            Tm = float(read_field(os.path.join(case, d, "T"), nc).max()) - 273.15
            if Tm <= Te:
                out["t_eject"] = float(t if prev is None else np.interp(Te, [Tm, prev[1]], [t, prev[0]]))
                break
            prev = (t, Tm)
    out["summary"] = {
        "t_switch_s": t0, "p_switch_MPa": pk["p_switch_Pa"] / 1e6, "t_pack_end_s": t1, "t_end_s": t_last,
        "mass_gain_pct": (out["mass_pack_g"] / out["mass_switch_g"] - 1) * 100 if "mass_pack_g" in out else None,
        "t_gate_freeze_s": out.get("t_gate_freeze"),
        "t_eject_s": out.get("t_eject"), "frozen_pct_pack_end": out["frozen_pct_pack_end"], "cool_time_s": out["t_eject"] - t1 if "t_eject" in out else None,
        "shrink_avg_pct": float(np.nansum(shrink * V) / V[np.isfinite(shrink)].sum() * 100), "shrink_max_pct": float(np.nanmax(shrink) * 100),
        "shrink_min_pct": float(np.nanmin(shrink) * 100), "T_end_max_C": float(Tk.max() - 273.15),
    }
    return out


def _close_patch(tv, patch, wall_T, s):
    """把浇口 / 出气口封成壁面：速度 0、压力零法向梯度、温度按模壁换热、熔体比例零梯度。"""
    out = _bc_cmds(tv, "U", patch, [("type", "fixedValue"), ("value", "uniform (0 0 0)")])
    out += _bc_cmds(tv, "p_rgh", patch, [("type", "fixedFluxPressure"), ("value", f"uniform {s['p_air']}")])
    out += _bc_cmds(tv, "alpha.poly", patch, [("type", "zeroGradient")])
    out += _bc_cmds(tv, "T", patch, wall_T)
    return out


def _plateau(case, s):
    """有出气口时熔体到了出气口会漏出去，充满比例停在 99 % 上下、到不了 99.5 %：
    注进去的熔体已经够填满型腔（Q·t ≥ V）而且充满比例 ≥ 98 %，就算充满，返回那个时刻；否则 None。"""
    fv = _all_dat(case, "fill", "volFieldValue.dat")
    V = total_volume(case)
    if not len(fv) or not V:
        return None
    frac = fv[:, 1] / V
    t = fv[:, 0]
    if s["mode"] == "pressure":
        # 恒压充填：前沿越走越慢（t ∝ 充满比例²），到最后困住的空气和界面上半满的格子让比例停在 99 % 上下。
        # 最近 5 % 时间里涨不到 0.2 % 就算充满，充满时刻取比例第一次到“停住的值 − 0.2 %”的时刻
        win = 0.05 * t[-1]
        prev = np.interp(t - win, t, frac, left=0.0)
        ok = (frac >= 0.90) & (t - win >= t[0]) & (frac - prev < 0.002)
        if not ok.any():
            return None
        f_end = frac[int(np.argmax(ok))] - 0.002
        return float(t[int(np.argmax(frac >= f_end))])
    inj = t * s["Q"] * 1e-6 >= V
    ok = (frac >= 0.98) & inj
    # 真材料冷模、粗网格时远端棱角的空气被困住、熔体从出气口漏，充满比例停在 97 % 上下（细则-对标SW-23 第七节第三批）：
    # 注够了、充满 ≥ 90 %、而且最近 5 % 充填时间里充满比例没再涨（< 0.2 %），也算充满——没充的就是困住的空气
    win = 0.05 * V / (s["Q"] * 1e-6)
    prev = np.interp(t - win, t, frac, left=0.0)
    ok |= inj & (frac >= 0.90) & (t - win >= t[0]) & (frac - prev < 0.002)
    return float(t[int(np.argmax(ok))]) if ok.any() else None


def _setup(case):
    with open(os.path.join(case, "setup.json"), encoding="utf-8") as f:
        return json.load(f)


def run(case, timeout=None, poll=2.0):
    """跑完一个算例（边跑边 watch）。返回 Allrun 的退出码。"""
    import time

    p = start(case)
    t0 = time.time()
    while p.poll() is None:
        time.sleep(poll)
        watch(case)
        if timeout and time.time() - t0 > timeout:
            stop(p)
            raise subprocess.TimeoutExpired("Allrun", timeout)
    return p.returncode


def stop(p):
    try:
        p.kill()
    except Exception:
        pass


def progress(case):
    """(阶段, 当前物理时间, 充填百分比)。"""
    stage, t, frac = "", 0.0, 0.0
    try:
        with open(os.path.join(case, "log.wq"), encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("WQSTEP"):
                    stage = line.split()[1]
    except OSError:
        pass
    f = _fill_file(case)
    if f:
        a = _load_dat(f)
        if len(a):
            V = total_volume(case)
            t, frac = float(a[-1, 0]), float(a[-1, 1]) / V if V else 0.0
    return stage, t, frac


# ---------------------------------------------------------------- 读 OpenFOAM 文件

def _strip(txt):
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
    return re.sub(r"//[^\n]*", "", txt)


def read_field(path, ncells=None):
    """读 volScalarField / volVectorField 的 internalField（ascii）。"""
    with open(path, encoding="utf-8", errors="ignore") as f:
        txt = f.read()
    m = re.search(r"internalField\s+uniform\s+(\([^)]*\)|[-+\d.eE]+)\s*;", txt)
    if m:
        v = np.array(m.group(1).strip("()").split(), float)
        if ncells is None:
            return v if len(v) > 1 else v[0]
        return np.tile(v, (ncells, 1)) if len(v) > 1 else np.full(ncells, v[0])
    m = re.search(r"internalField\s+nonuniform\s+List<(\w+)>\s*(\d+)\s*\(", txt)
    if not m:
        raise ValueError(tr(f"读不到 internalField：{path}", f"Cannot read internalField: {path}"))
    n = int(m.group(2))
    body = txt[m.end():]
    if m.group(1) == "scalar":
        return np.array(body.split(None, n)[:n], float)
    vals = re.findall(r"\(([^()]*)\)", body[: body.find("\n)") + 2])[:n]
    return np.array([v.split() for v in vals], float)


def _read_list(path, kind=float):
    with open(path, encoding="utf-8", errors="ignore") as f:
        txt = _strip(f.read())
    txt = txt[txt.index("}") + 1:] if "FoamFile" in txt else txt
    m = re.search(r"(\d+)\s*\(", txt)
    n = int(m.group(1))
    return txt[m.end():], n


def read_mesh(case):
    """读 polyMesh：点、面（点号列表）、owner、neighbour、边界补丁 {名字: (起始面, 面数)}。"""
    pm = os.path.join(case, "constant", "polyMesh")
    body, n = _read_list(os.path.join(pm, "points"))
    pts = np.array(re.findall(r"\(([^()]*)\)", body)[:n] and [v.split() for v in re.findall(r"\(([^()]*)\)", body)[:n]], float)
    body, n = _read_list(os.path.join(pm, "faces"))
    faces = [list(map(int, f.split())) for f in re.findall(r"\d+\(([^()]*)\)", body)[:n]]
    body, n = _read_list(os.path.join(pm, "owner"))
    owner = np.array(body.split(None, n)[:n], int)
    body, n = _read_list(os.path.join(pm, "neighbour"))
    neigh = np.array(body.split(None, n)[:n], int)
    with open(os.path.join(pm, "boundary"), encoding="utf-8") as f:
        txt = _strip(f.read())
    txt = txt[txt.index("}") + 1:]
    patches = {}
    for nm, blk in re.findall(r"(\w+)\s*\{([^{}]*)\}", txt):
        nf = int(re.search(r"nFaces\s+(\d+)", blk).group(1))
        sf = int(re.search(r"startFace\s+(\d+)", blk).group(1))
        patches[nm] = (sf, nf)
    return {"points": pts, "faces": faces, "owner": owner, "neighbour": neigh, "patches": patches}


def face_geom(mesh, idx):
    """面心、面积矢量（朝外，按 owner）。"""
    P = mesh["points"]
    cs, ss = [], []
    for i in idx:
        p = P[mesh["faces"][i]]
        c0 = p.mean(axis=0)
        s = np.zeros(3)
        cc = np.zeros(3)
        for k in range(len(p)):
            a, b = p[k], p[(k + 1) % len(p)]
            t = 0.5 * np.cross(a - c0, b - c0)
            s += t
            cc += np.linalg.norm(t) * (a + b + c0) / 3
        ar = np.linalg.norm(s)
        cs.append(cc / ar if ar > 0 else c0)
        ss.append(s)
    return np.array(cs), np.array(ss)


def times(case):
    out = []
    for d in os.listdir(case):
        try:
            t = float(d)
        except ValueError:
            continue
        if os.path.isdir(os.path.join(case, d)):
            out.append((t, d))
    return sorted(out)


def _fill_file(case):
    g = os.path.join(case, "postProcessing", "fill")
    if not os.path.isdir(g):
        return None
    for d in sorted(os.listdir(g), key=float):
        p = os.path.join(g, d, "volFieldValue.dat")
        if os.path.exists(p):
            return p
    return None


def _load_dat(path):
    rows = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                try:
                    rows.append([float(x) for x in line.replace("(", " ").replace(")", " ").split()])
                except ValueError:
                    pass
    return np.array(rows) if rows else np.zeros((0, 2))


def _all_dat(case, fo, name):
    g = os.path.join(case, "postProcessing", fo)
    if not os.path.isdir(g):
        return np.zeros((0, 2))
    parts = [_load_dat(os.path.join(g, d, name)) for d in sorted(os.listdir(g), key=float)
             if os.path.exists(os.path.join(g, d, name))]
    parts = [p for p in parts if len(p)]
    if not parts:
        return np.zeros((0, 2))
    a = np.vstack(parts)
    _, keep = np.unique(a[:, 0], return_index=True)
    return a[np.sort(keep)]


def total_volume(case):
    p = os.path.join(case, "0", "V")
    if not os.path.exists(p):
        return 0.0
    return float(np.sum(read_field(p)))


# ---------------------------------------------------------------- 结果

def filled_pct(t, frac, t_lim=None):
    """充满百分比。给了压力上限时刻就取那一刻；否则取最高值，不取最后一个：接着算了冷却的算例，后段塑料冷缩、
    熔体体积变小，最后一个值会低到九十几，看着像没充满（WenQuest 第 203 轮录第 28 课时查出）。"""
    return float(100 * (np.interp(t_lim, t, frac) if t_lim is not None else np.max(frac)))


def results(case, fill_level=0.5):
    """读一个算完的算例，算出结果。返回 dict（SI 单位，另有 mm / MPa / s 的摘要 summary）。"""
    s = _setup(case)
    V = read_field(os.path.join(case, "0", "V"))
    nc = len(V)
    C = read_field(os.path.join(case, "0", "C"), nc)
    ts = [(t, d) for t, d in times(case) if t > 0]
    tfill = np.full(nc, np.inf)
    Tfront = np.full(nc, np.nan)
    Ufront = np.zeros((nc, 3))  # 熔体到达时的速度（找熔接线用）
    prev_t = 0.0
    prev_a = np.zeros(nc)
    last = None
    for t, d in ts:
        fa = os.path.join(case, d, "alpha.poly")
        if not os.path.exists(fa):
            continue
        a = read_field(fa, nc)
        new = (a >= fill_level) & ~np.isfinite(tfill)
        if new.any():
            # 两次写出之间线性插值到 alpha = fill_level 的时刻
            w = np.clip((fill_level - prev_a[new]) / np.maximum(a[new] - prev_a[new], 1e-12), 0, 1)
            tfill[new] = prev_t + w * (t - prev_t)
            Tfront[new] = read_field(os.path.join(case, d, "T"), nc)[new] - 273.15
            Ufront[new] = read_field(os.path.join(case, d, "U"), nc)[new]
        prev_t, prev_a, last = t, a, (t, d, a)
    fillv = _all_dat(case, "fill", "volFieldValue.dat")
    inlet = _all_dat(case, "inletP", "surfaceFieldValue.dat")
    Vt = V.sum()
    frac = fillv[:, 1] / Vt if len(fillv) else np.zeros(0)
    filled = np.isfinite(tfill)
    full_t = None
    if len(frac) and frac.max() >= FULL:
        k = int(np.argmax(frac >= FULL))
        full_t = float(fillv[k, 0]) if k == 0 else float(np.interp(FULL, frac[k - 1:k + 1], fillv[k - 1:k + 1, 0]))
    elif s.get("vents") or s["mode"] == "pressure":
        full_t = _plateau(case, s)  # 有出气口：熔体从出气口漏出去，充满比例停在 99 % 上下
    pin = inlet[:, 1] if len(inlet) else np.zeros(0)
    t_lim = None
    if len(pin):
        over = (pin - s['p_air']) / 1e6 > (np.inf if s["mode"] == "pressure" else s["p_max"])  # 恒压充填不判压力上限
        if over.any() and (full_t is None or inlet[int(np.argmax(over)), 0] < full_t):
            t_lim = float(inlet[int(np.argmax(over)), 0])  # 浇口压力到上限的时刻：这时还没充满 = 短射
            full_t = None
            tfill[tfill > t_lim] = np.inf
            filled = np.isfinite(tfill)
    mesh = read_mesh(case)
    # 充填结束（或算到最后、或到压力上限）时的压力场
    t_end = full_t if full_t is not None else (t_lim if t_lim is not None else (last[0] if last else 0.0))
    # “充填结束”的压力取充满 98 % 的时刻：最后 2 % 是角落里的空气被挤压，压力跳动，不代表流动阻力（细则-14 偏差）
    t98 = t_end
    if len(frac) and frac.max() >= P_END_AT:
        k = int(np.argmax(frac >= P_END_AT))
        t98 = float(fillv[k, 0]) if k == 0 else float(np.interp(P_END_AT, frac[k - 1:k + 1], fillv[k - 1:k + 1, 0]))
    # 压力场：t98 前后两次写出的场按时间线性插值
    before = [x for x in ts if x[0] <= t98 + 1e-12] or ts[:1]
    after = [x for x in ts if x[0] >= t98 - 1e-12] or ts[-1:]
    (ta, da), (tb, db) = (before[-1], after[0]) if ts else ((0.0, "0"), (0.0, "0"))
    pa = read_field(os.path.join(case, da, "p"), nc)
    if full_t is not None and tb > full_t:
        # 后一次写出已在充满之后（封闭型腔里压力猛涨），只用前一次的场，表压按浇口压力的比例放大到 t98
        pin_ = inlet[:, 1] if len(inlet) else np.zeros(0)
        ra = (np.interp(t98, inlet[:, 0], pin_) - s['p_air']) / max(np.interp(ta, inlet[:, 0], pin_) - s['p_air'], 1e-9) if len(pin_) else 1.0
        p_end = s['p_air'] + (pa - s['p_air']) * ra
    else:
        pb = pa if db == da else read_field(os.path.join(case, db, "p"), nc)
        w = 0.0 if tb - ta < 1e-15 else (t98 - ta) / (tb - ta)
        p_end = (1 - w) * pa + w * pb
    # 锁模力：开模方向 d 上，模腔一侧（n·d > 0 的壁面）的表压积分
    dvec = np.array(s.get("open_dir", (0, 0, 1)), float)
    dvec /= np.linalg.norm(dvec)
    fidx = np.concatenate([np.arange(sf, sf + nf) for sf, nf in (mesh["patches"][k] for k in ("walls", "wallsB") if k in mesh["patches"])])
    _, Sf = face_geom(mesh, fidx)
    own = mesh["owner"][fidx]
    proj = Sf @ dvec
    clamp = float(np.sum(np.clip(proj, 0, None) * (p_end[own] - s['p_air'])))
    # 熔接线：两股熔体迎面相遇的地方——一个格子两侧（夹角 > 135°）各有一个比它先满的相邻格子，
    # 而且这两格熔体到达时的流动方向都朝着它（一左一右往中间流）；只按时间先后判会把壁面附近 VOF 前沿的小抖动当成熔接线
    nb = [[] for _ in range(nc)]
    for o, n_ in zip(mesh["owner"][: len(mesh["neighbour"])], mesh["neighbour"]):
        nb[o].append(n_)
        nb[n_].append(o)
    weld = np.zeros(nc, bool)
    cos_opp = math.cos(math.radians(135))
    for i in range(nc):
        if not filled[i]:
            continue
        e = []
        for j in nb[i]:
            if not filled[j] or tfill[j] > tfill[i]:
                continue
            dv = C[i] - C[j]
            u = Ufront[j]
            nu = np.linalg.norm(u)
            if nu > 0 and u @ dv / (nu * np.linalg.norm(dv)) > 0.5:  # j 那里的熔体朝 i 流（夹角 < 60°）
                e.append(dv / np.linalg.norm(dv))
        if len(e) >= 2:
            E = np.array(e)
            if (E @ E.T).min() < cos_opp:
                weld[i] = True
    # 两股熔体正好在两格之间的面上相遇：两格到达时的流向都朝着对方
    nn = len(mesh["neighbour"])
    for o, n_ in zip(mesh["owner"][:nn], mesh["neighbour"]):
        if not (filled[o] and filled[n_]):
            continue
        d = C[n_] - C[o]
        d /= np.linalg.norm(d)
        uo, un = Ufront[o], Ufront[n_]
        if uo @ d > 0.5 * np.linalg.norm(uo) > 0 and -(un @ d) > 0.5 * np.linalg.norm(un) > 0:
            weld[o] = weld[n_] = True
    # 气穴：最后（充满停下时）空气比例明显多的格子——那里是被挤到一起、压缩了的空气
    # （空气初始 1 kPa，被压到几 MPa 只剩千分之几的体积，但还留在那几格里）；短射时只算已被熔体包住的格子
    # 看充满 99 % 那一刻（不看最后停下的那一刻：停下的早晚取决于界面多久看一次进度，空气被压得多少不一样）
    a_last = last[2] if last else np.zeros(nc)
    if len(frac) and frac.max() >= 0.99 and ts:
        t99 = float(fillv[int(np.argmax(frac >= 0.99)), 0])
        d99 = min(ts, key=lambda x: abs(x[0] - t99))[1]
        a_last = read_field(os.path.join(case, d99, "alpha.poly"), nc)
    gas = 1 - a_last
    # 空气多的格子：空气比例 ≥ 最多那格的 1/4（且 ≥ 1 %）——被挤到一起的空气有时分在两三格里，每格只有一两个百分点
    air = gas >= max(AIR_MIN, 0.25 * float(gas[filled].max()) if filled.any() else 1.0)
    if full_t is None:
        air &= a_last >= 0.5
    else:
        # 气穴还得是“最后充满的地方”（Eddie 12-16 定；Moldflow 也这么定义：最后充满处、熔体汇合处）：
        # 空气多的格子连成的每一片里，要有一格充填时间比所有相邻格都晚（局部最晚），或者是熔接线格，这一片才算气穴。
        # 起因（细则-对标SW-22 第七节）：方管棱角处早已充满的格子，快结束时 VOF 又冒出 10 % 空气，OpenFOAM 7、8 都这样
        # 一直没被熔体占过一半的格子（充满时剩下的空气）充填时间记作无穷大，自然算“最晚”
        latest = np.zeros(nc, bool)
        for i in np.where(air)[0]:
            latest[i] = all(tfill[j] <= tfill[i] for j in nb[i])
        seed = latest | weld
        keep = np.zeros(nc, bool)
        seen = np.zeros(nc, bool)
        for i in np.where(air)[0]:
            if seen[i]:
                continue
            comp, stack = [], [i]
            seen[i] = True
            while stack:
                k = stack.pop()
                comp.append(k)
                for j in nb[k]:
                    if air[j] and not seen[j]:
                        seen[j] = True
                        stack.append(j)
            if seed[comp].any():
                keep[comp] = True
        air = keep
    vents = [np.array(v[:3]) * 1e-3 for v in s.get("vents", [])]
    for v in vents:
        air &= np.linalg.norm(C - v, axis=1) > 2 * s["cell"] * 1e-3
    short = full_t is None
    summary = {
        "cells": nc,
        "volume_mm3": float(Vt * 1e9),
        "fill_time_s": full_t,
        "filled_pct": filled_pct(fillv[:, 0], frac, t_lim) if len(frac) else 0.0,
        "t_limit_s": t_lim,
        "short_shot": short,
        "p_inlet_end_MPa": float((np.interp(t98, inlet[:, 0], pin) - s['p_air']) / 1e6) if len(pin) else None,
        "p_inlet_max_MPa": float((pin[inlet[:, 0] <= t98 + 1e-12].max() - s['p_air']) / 1e6) if len(pin) else None,
        "t_p_end_s": t98,
        "clamp_force_kN": clamp / 1e3,
        "T_front_min_C": float(np.nanmin(Tfront)) if np.isfinite(Tfront).any() else None,
        "weld_cells": int(weld.sum()),
        "air_cells": int(air.sum()),
    }
    if t_lim is not None:
        summary["over_pressure"] = True  # 到压力上限还没充满
    return {"setup": s, "C": C, "V": V, "fill_time": tfill, "T_front": Tfront, "p_end": p_end, "weld": weld,
            "air_trap": air, "fill_curve": np.c_[fillv[:, 0], frac] if len(fillv) else np.zeros((0, 2)),
            "inlet_p": inlet, "summary": summary, "mesh": mesh, "t_end": t_end}


def write_result_fields(case, res):
    """把结果写成 OpenFOAM 场（0 时刻目录旁边的 result 目录），供 foamToVTK 转成 VTK 给界面上色。"""
    d = os.path.join(case, "result")
    os.makedirs(d, exist_ok=True)
    nc = len(res["V"])
    tf = np.where(np.isfinite(res["fill_time"]), res["fill_time"], -1.0)
    flds = {"fillTime": tf, "frontT": np.nan_to_num(res["T_front"], nan=-1.0), "pEnd": res["p_end"] / 1e6,
            "weldLine": res["weld"].astype(float), "airTrap": res["air_trap"].astype(float)}
    for nm, v in flds.items():
        body = (f"dimensions [0 0 0 0 0 0 0];\ninternalField nonuniform List<scalar> {nc}\n(\n"
                + "\n".join(f"{x:.8g}" for x in v) + "\n);\nboundaryField { \".*\" { type zeroGradient; } }\n")
        _write(os.path.join(d, nm), foam("volScalarField", "result", nm, body))
    return d


def export_csv(res, path):
    """结果报告 CSV：摘要 + 充填曲线 + 浇口压力。"""
    import csv

    s = res["summary"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["项目 Item", "值 Value"])
        names = {"cells": "格子数 Cells", "volume_mm3": "型腔体积 Volume (mm³)", "fill_time_s": "充填时间 Fill time (s)",
                 "filled_pct": "充满 Filled (%)", "short_shot": "短射 Short shot", "p_inlet_end_MPa": "充填结束（98 %）浇口压力 Inlet pressure at end of fill, 98 % (MPa)",
                 "p_inlet_max_MPa": "最大浇口压力 Max inlet pressure (MPa)", "clamp_force_kN": "锁模力 Clamp force (kN)",
                 "T_front_min_C": "流动前沿最低温度 Min flow-front temperature (°C)", "weld_cells": "熔接线格子数 Weld-line cells",
                 "air_cells": "气穴格子数 Air-trap cells"}
        for k, nm in names.items():
            v = s.get(k)
            w.writerow([nm, "unknown" if v is None else (f"{v:.6g}" if isinstance(v, float) else v)])
        w.writerow([])
        w.writerow(["时间 Time (s)", "充满比例 Fill fraction"])
        for t, fr in res["fill_curve"]:
            w.writerow([f"{t:.6g}", f"{fr:.6f}"])
    return path
