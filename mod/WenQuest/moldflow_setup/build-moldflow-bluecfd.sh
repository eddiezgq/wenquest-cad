#!/bin/bash
# 问渠 CAD 填充分析：在 blueCFD-Core 2020-1（OpenFOAM 8 的 Windows 原生版，MSYS2 / MinGW）里编译 openInjMoldSim。
# 源码当场从 GitHub 拉（GPLv3），打问渠的 OpenFOAM 8 补丁（openInjMoldSim-of8.patch，细则-对标SW-22 第七节）。
# 用法（setup-moldflow-bluecfd.ps1 会调）：bash build-moldflow-bluecfd.sh <blueCFD 的 OpenFOAM bashrc> [版本 v7.1] [工作目录]
set +e
BRC=${1:-/c/PROGRA~1/blueCFD-Core-2020/OpenFOAM-8/etc/bashrc}
REF=${2:-v7.1}
WORK=${3:-$HOME/openInjMoldSim-src}
HERE=$(cd "$(dirname "$0")" && pwd)
set +u
# blueCFD 要 WM_OSTYPE=MSwindows、WM_TARGET_ARCH=mingw_w64 才认得系统（默认当成 POSIX，报不支持）
source "$BRC" WM_OSTYPE=MSwindows WM_MPLIB=MSMPI WM_TARGET_ARCH=mingw_w64 > /dev/null 2>&1
case "$WM_OPTIONS" in mingw*) ;; *) echo "OpenFOAM 环境没设好：WM_OPTIONS=$WM_OPTIONS"; exit 2;; esac
# 版本标记（细则-对标SW-26 起）：旧版没有标记，自动重编
WQTAG=wq26
if [ -x "$FOAM_USER_APPBIN/openInjMoldSim.exe" ] && [ "$FORCE" != 1 ] && [ "$(cat "$FOAM_USER_APPBIN/openInjMoldSim.wq" 2>/dev/null)" = "$WQTAG" ]; then echo "openInjMoldSim 已装好：$FOAM_USER_APPBIN（$WQTAG）"; exit 0; fi
rm -rf "$WORK"
git clone -q --depth 1 --branch "$REF" https://github.com/krebeljk/openInjMoldSim.git "$WORK" || { echo "拉源码失败"; exit 3; }
(cd "$WORK" && patch -p1 < "$HERE/openInjMoldSim-of8.patch") > "$WORK/patch.log" 2>&1 || { cat "$WORK/patch.log"; exit 4; }
cd "$WORK/applications/solvers/multiphase/openInjMoldSim" || exit 5
# blueCFD 把 OpenFOAM 的模板头文件改名成 X.T.H（如 NamedEnum.T.H），它自己的源码也跟着改了 #include；
# 求解器照 Linux 写的是 X.H：本目录没有 X.H、而 OpenFOAM 的 lnInclude 里有 X.T.H 的，把 #include "X.H" 改成 "X.T.H"
export LC_ALL=C
T=$(mktemp -d)
for d in OpenFOAM finiteVolume meshTools dynamicMesh dynamicFvMesh fvMotionSolver thermophysicalModels/basic thermophysicalModels/specie twoPhaseModels/interfaceProperties twoPhaseModels/twoPhaseMixture MomentumTransportModels/momentumTransportModels MomentumTransportModels/compressible OSspecific/MSwindows; do
  ls "$FOAM_SRC/$d/lnInclude" 2>/dev/null | grep '\.T\.H$'
done | sed 's/\.T\.H$//' | sort -u > "$T/th"
find . -name '*.[CH]' | sed 's#.*/##; s/\.[CH]$//' | sort -u > "$T/local"
comm -23 "$T/th" "$T/local" | sed 's/[.[\*^$]/\\&/g; s#.*#s/\#include "&\\.H"/\#include "&.T.H"/#' > "$T/sed"
find . -name '*.[CH]' -exec sed -i -f "$T/sed" {} +
echo "编译 openInjMoldSim（十几分钟）……"
wmake > "$WORK/build.log" 2>&1
if [ ! -x "$FOAM_USER_APPBIN/openInjMoldSim.exe" ]; then grep -n -B2 -A6 "error" "$WORK/build.log" | head -60; tail -20 "$WORK/build.log"; exit 6; fi
ls -la "$FOAM_USER_APPBIN/openInjMoldSim.exe"
echo "$WQTAG" > "$FOAM_USER_APPBIN/openInjMoldSim.wq"
echo "openInjMoldSim 装好了（OpenFOAM $WM_PROJECT_VERSION，blueCFD）"
