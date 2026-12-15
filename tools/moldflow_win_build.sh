#!/bin/bash
# 细则-对标SW-22 第七节：在 blueCFD-Core（OpenFOAM 的 Windows 原生版，MSYS2）的 bash 里编 openInjMoldSim，先看编不编得过。
# 用法（工作流 moldflow-native.yml）：bash kit/tools/moldflow_win_build.sh <openInjMoldSim 版本>
set +e
REF=${1:-v7.1}
W=$(pwd)
echo "== uname: $(uname -a)"
echo "== blueCFD 启动脚本"
sed -n 60,200p /c/PROGRA~1/blueCFD-Core-2020/blueCFD-Core_MSys2_mingw64.bat 2>&1
sed -n 40,112p /c/PROGRA~1/blueCFD-Core-2020/OpenFOAM-8/etc/config.sh/settings 2>&1
grep -n "bashrc\|OpenFOAM\|WM_" /etc/profile /c/PROGRA~1/blueCFD-Core-2020/msys64/*.bat 2>/dev/null | head -40
echo "== msys profile.d 里和 OpenFOAM 有关的"
grep -l -i "openfoam\|bluecfd" /etc/profile.d/* /etc/bash.bashrc /etc/profile 2>/dev/null
for f in $(grep -l -i "openfoam\|bluecfd" /etc/profile.d/* /etc/bash.bashrc 2>/dev/null); do echo "--- $f"; head -60 "$f"; done
echo "== wmake/rules"; ls /c/PROGRA~1/blueCFD-Core-2020/OpenFOAM-8/wmake/rules
echo "== bashrc 里 WM_ 设定"; grep -n "WM_OSTYPE\|WM_ARCH\|WM_COMPILER=\|MINGW\|MSwindows\|uname" /c/PROGRA~1/blueCFD-Core-2020/OpenFOAM-8/etc/bashrc /c/PROGRA~1/blueCFD-Core-2020/OpenFOAM-8/etc/config.sh/settings 2>/dev/null | head -60
echo "== 找 OpenFOAM 环境脚本"
ROOT=$(cd /; pwd -W 2>/dev/null)
for f in /etc/bashrc /home/*/OpenFOAM/*/etc/bashrc /*/OpenFOAM-*/etc/bashrc /c/PROGRA~1/blueCFD-Core-2020/OpenFOAM-*/etc/bashrc; do [ -f "$f" ] && echo "  $f"; done
BRC=$(ls -d /c/PROGRA~1/blueCFD-Core-2020/OpenFOAM-*/etc/bashrc /*/OpenFOAM-*/etc/bashrc 2>/dev/null | head -1)
echo "== 用 $BRC"
[ -n "$BRC" ] || { echo "没找到 OpenFOAM 的 bashrc"; ls / /c/PROGRA~1/blueCFD-Core-2020 2>&1 | head -60; exit 2; }
# blueCFD 的 OpenFOAM 要 WM_OSTYPE=MSwindows 才认 MINGW64（默认 POSIX 时报“不支持的系统”）；MPI 用 MS-MPI
for args in "WM_OSTYPE=MSwindows WM_MPLIB=MSMPI" "WM_OSTYPE=MSwindows WM_MPLIB=MSMPI WM_TARGET_ARCH=mingw_w64" "WM_OSTYPE=MSwindows WM_MPLIB=dummy WM_TARGET_ARCH=mingw_w64"; do
  ( set +u; source "$BRC" $args >/dev/null 2>&1; echo "试 [$args] → WM_OPTIONS=$WM_OPTIONS" )
done
for args in "WM_OSTYPE=MSwindows WM_MPLIB=MSMPI" "WM_OSTYPE=MSwindows WM_MPLIB=MSMPI WM_TARGET_ARCH=mingw_w64"; do
  set +u; source "$BRC" $args >/dev/null 2>&1
  case "$WM_OPTIONS" in mingw*) echo "用 [$args]"; break;; esac
done
echo "WM_PROJECT_VERSION=$WM_PROJECT_VERSION WM_OPTIONS=$WM_OPTIONS FOAM_USER_APPBIN=$FOAM_USER_APPBIN"
which wmake gcc g++ git 2>&1
echo "== lnInclude 情况"
for d in OpenFOAM finiteVolume meshTools thermophysicalModels/basic thermophysicalModels/specie twoPhaseModels/interfaceProperties twoPhaseModels/twoPhaseMixture MomentumTransportModels/momentumTransportModels MomentumTransportModels/compressible OSspecific/MSwindows; do
  n=$(ls "$FOAM_SRC/$d/lnInclude" 2>/dev/null | wc -l); echo "  $d: $n 个"
  # blueCFD 二进制版可能不带（或不全）lnInclude：缺的就当场建（拷贝头文件，Windows 上没有符号链接）
  if [ "$n" -lt 5 ]; then (cd "$FOAM_SRC/$d" && wmakeLnInclude -u . > /dev/null 2>&1; echo "    建好 $(ls lnInclude 2>/dev/null | wc -l) 个"); fi
done
ls -la "$FOAM_SRC/OpenFOAM/lnInclude/NamedEnum.H" 2>&1; find "$FOAM_SRC/OpenFOAM" -name NamedEnum.H 2>/dev/null | head -3
[ -d src ] || git clone -q --depth 1 --branch "$REF" https://github.com/krebeljk/openInjMoldSim.git src
[ -f kit/tools/moldflow_of8.patch ] && (cd src && patch -p1 < ../kit/tools/moldflow_of8.patch; echo "patch rc=$?")
cd src/applications/solvers/multiphase/openInjMoldSim
export LC_ALL=C
# blueCFD 把 OpenFOAM 的模板头文件改名成 X.T.H（如 NamedEnum.T.H、MULES.T.H、Stokes.T.H），它自己的源码也跟着改了 #include。
# 我们的求解器照 Linux 写的是 X.H：凡本目录没有 X.H、而 OpenFOAM 的 lnInclude 里有 X.T.H 的，把 #include "X.H" 改成 "X.T.H"。
for d in OpenFOAM finiteVolume meshTools thermophysicalModels/basic thermophysicalModels/specie twoPhaseModels/interfaceProperties twoPhaseModels/twoPhaseMixture MomentumTransportModels/momentumTransportModels MomentumTransportModels/compressible OSspecific/MSwindows; do
  ls "$FOAM_SRC/$d/lnInclude" 2>/dev/null | grep '\.T\.H$'
done | sed 's/\.T\.H$//' | sort -u > "$W/out/win-TH.txt"
find . -name '*.[CH]' | sed 's#.*/##; s/\.[CH]$//' | sort -u > "$W/out/win-local.txt"
comm -23 "$W/out/win-TH.txt" "$W/out/win-local.txt" | sed 's/[.[\*^$]/\\&/g; s#.*#s/\#include "&\\.H"/\#include "&.T.H"/#' > "$W/out/win-TH.sed"
echo "== 改名模板头 $(wc -l < "$W/out/win-TH.txt") 个"
find . -name '*.[CH]' -exec sed -i -f "$W/out/win-TH.sed" {} +
grep -rhn '#include ".*\.T\.H"' . | sed 's/.*#include //' | sort | uniq -c | sort -rn | head -40
wmake > "$W/out/win-allwmake.txt" 2>&1; echo "wmake rc=$?"
grep -n -B2 -A6 "error" "$W/out/win-allwmake.txt" | head -200
tail -30 "$W/out/win-allwmake.txt"
ls -la "$FOAM_USER_APPBIN" 2>&1
