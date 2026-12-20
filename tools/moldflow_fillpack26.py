#!/usr/bin/env python3
"""细则-对标SW-26：把 openInjMoldSim 的 fill_pack 算例改成对比用的变体（在复制出来的算例目录里原地改）。
用法：python3 moldflow_fillpack26.py <算例目录> <变体> [--amc <Krebelj openInjMoldDyMSimAmClr 的 tutorials/pureTait>]
变体：
  base       原样（现在的模型）
  amc_rigid  材料数据、壁面换热 h(p) 换成作者 2019 论文分支的 pureTait 算例（平衡态 Tait），模具刚性
  amc_cpl    同上，加模具变形（上壁按 柔度 × 壁面平均压力 外移，柔度 0.75e-12 m/Pa，作者算例值）
  amr_rigid  作者材料 + h(p) + 比容随冷却速率松弛（作者 relaxVolume 算例的 taitTg，PS 松弛时间 2 s），刚性模
  amr_cpl    同上，加模具变形（= 作者 relaxVolume 算例）
可加 :na=1200:nc=32 改网格（如 amc_cpl:na=1200:nc=32；作者算例用 1200 × 32，fill_pack 原样 600 × 16）。
"""
import argparse
import os
import re
import shutil

DYM = '''FoamFile { version 2.0; format ascii; class dictionary; location "constant"; object dynamicMeshDict; }
dynamicFvMesh   dynamicMotionSolverFvMesh;
motionSolverLibs ("libfvMotionSolvers.so");
motionSolver    displacementComponentLaplacian;
displacementComponentLaplacianCoeffs { component z; diffusivity uniform; applyPointLocation off; }
'''
PDISP = '''FoamFile { version 2.0; format ascii; class pointScalarField; object pointDisplacementz; }
dimensions      [0 1 0 0 0 0 0];
internalField   uniform 0;
boundaryField
{
    wallUp
    {
        type            wqMoldCompliance;   // 问渠补丁里的模具变形边界
        compliance      %g;   // m/Pa
        value           uniform 0;
    }
    wallDown     { type fixedValue; value uniform 0; }
    inlet        { type slip; }
    outlet       { type slip; }
    frontAndBack { type empty; }
}
'''
VFSOLVER = '''
    "(vf|vfFinal)"
    {
        solver          smoothSolver;
        smoother        GaussSeidel;
        tolerance       1e-08;
        relTol          0;
    }
'''
SOLVERS = '''
    "pcorr.*"
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-10;
        relTol          0;
    }

    "cellDisplacementz.*"
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-08;
        relTol          0;
    }
'''
BLOCKS = '''FoamFile { version 2.0; format ascii; class dictionary; object blockMeshDict; }
a1  9.50;
a2 75.75;
b    0.1;
c   1.21;
na  %d;
nb     1;
nc  %d;
convertToMeters 1e-3;
vertices ( ($a1 0 0) ($a2 0 0) ($a2 $b 0) ($a1 $b 0) ($a1 0 $c) ($a2 0 $c) ($a2 $b $c) ($a1 $b $c) );
blocks ( hex (0 1 2 3 4 5 6 7) ($na $nb $nc) simpleGrading (1 1 1) );
boundary
(
    inlet        { type patch; faces ((0 4 7 3)); }
    outlet       { type patch; faces ((2 6 5 1)); }
    wallUp       { type patch; faces ((4 5 6 7)); }
    wallDown     { type patch; faces ((0 3 2 1)); }
    frontAndBack { type empty; faces ((0 1 5 4) (7 6 2 3)); }
);
'''


def rd(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def wr(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("variant")
    ap.add_argument("--amc", default="")
    ap.add_argument("--compliance", type=float, default=0.75e-12)
    a = ap.parse_args()
    name, *opts = a.variant.split(":")
    o = dict(x.split("=") for x in opts)
    os.chdir(a.case)
    if name == "base" and not o:
        return print("fill_pack variant base: unchanged")
    na, nc = int(o.get("na", 600)), int(o.get("nc", 16))
    # 上下壁分开（模具变形只加在上壁）
    wr("system/blockMeshDict", BLOCKS % (na, nc))
    for f in os.listdir("org0"):
        wr("org0/" + f, rd("org0/" + f).replace("    walls\n", '    "wall.*"\n'))
    # 保压时出气口封成壁面：原样把壁面的 h 抄给出气口；h(p) 时壁面写出的 h 是逐面的、抄不过去，改成出气口也给 h(p)
    run = rd("AllRun")
    old = ('    local buff=$(foamDictionary $1 -entry boundaryField.walls.h -value)\n'
           '    foamDictionary $1 -entry boundaryField.outlet.h -set "$buff"')
    assert old in run, "AllRun copy_bcT changed upstream"
    if name.startswith(("amc", "amr")):
        new = ('    foamDictionary $1 -entry boundaryField.outlet.h -set "uniform 2.5e3"\n'
               '    foamDictionary $1 -entry boundaryField.outlet.hpr -set "table ((0 1019.52) (1e8 5383.56))"')
    else:
        new = old.replace("boundaryField.walls.h", "boundaryField.wallUp.h")
    wr("AllRun", run.replace(old, new))
    if name.startswith(("amc", "amr")):
        for f in ("constant/thermophysicalProperties.poly", "constant/cpTable", "constant/solidificationProperties"):
            shutil.copy(os.path.join(a.amc, f), f)
        if name.startswith("amr"):
            # 作者 relaxVolume 算例 = pureTait 换成 taitTg 状态方程 + mojHeRhoTgThermo（两个算例其余文件相同）
            shutil.copy(os.path.join(a.amc, "..", "relaxVolume", "constant", "thermophysicalProperties.poly"),
                        "constant/thermophysicalProperties.poly")
            s = rd("system/fvSchemes")
            k = s.index("{", s.index("divSchemes"))
            wr("system/fvSchemes", s[:k + 1] + "\n    div(phi,vf)      Gauss upwind;   // 自由体积输运（细则-26）" + s[k + 1:])
            s = rd("system/fvSolution0")
            k = s.index("{", s.index("solvers"))
            wr("system/fvSolution0", s[:k + 1] + VFSOLVER + s[k + 1:])
        t = rd("org0/T")
        t = t.replace("h               uniform 1.25e3;",
                      "h               uniform 2.5e3;\n        hpr             table ((0 1019.52) (1e8 5383.56));")
        assert "hpr" in t, "org0/T: h line not found"
        wr("org0/T", t)
    if name.endswith("cpl"):
        wr("constant/dynamicMeshDict", DYM)
        wr("org0/pointDisplacementz", PDISP % a.compliance)
        u = re.sub(r'("wall\.\*"\s*\{\s*type\s+)fixedValue;', r"\1movingWallVelocity;", rd("org0/U"))
        assert "movingWallVelocity" in u
        wr("org0/U", u)
        s = rd("system/fvSolution0")
        k = s.index("{", s.index("solvers"))
        depth = 0
        for m in range(k, len(s)):
            depth += {"{": 1, "}": -1}.get(s[m], 0)
            if depth == 0:
                break
        wr("system/fvSolution0", s[:m] + SOLVERS + s[m:])
    print("fill_pack variant", a.variant, "na", na, "nc", nc)


if __name__ == "__main__":
    main()
