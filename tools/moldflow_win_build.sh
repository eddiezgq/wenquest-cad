#!/bin/bash
# 细则-对标SW-22 第七节：在 blueCFD-Core（OpenFOAM 的 Windows 原生版，MSYS2）的 bash 里编 openInjMoldSim，先看编不编得过。
# 用法（工作流 moldflow-native.yml）：bash kit/tools/moldflow_win_build.sh <openInjMoldSim 版本>
set +e
REF=${1:-v7.1}
W=$(pwd)
echo "== uname: $(uname -a)"
echo "== blueCFD 启动脚本"
cat /c/PROGRA~1/blueCFD-Core-2020/blueCFD-Core_MSys2_mingw64.bat 2>&1 | head -60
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
source "$BRC"
echo "WM_PROJECT_VERSION=$WM_PROJECT_VERSION WM_OPTIONS=$WM_OPTIONS FOAM_USER_APPBIN=$FOAM_USER_APPBIN"
which wmake gcc g++ git 2>&1
[ -d src ] || git clone -q --depth 1 --branch "$REF" https://github.com/krebeljk/openInjMoldSim.git src
[ -f kit/tools/moldflow_of8.patch ] && (cd src && patch -p1 < ../kit/tools/moldflow_of8.patch; echo "patch rc=$?")
cd src/applications/solvers/multiphase/openInjMoldSim
wmake > "$W/out/win-allwmake.txt" 2>&1; echo "wmake rc=$?"
grep -n -B2 -A6 "error" "$W/out/win-allwmake.txt" | head -200
tail -30 "$W/out/win-allwmake.txt"
ls -la "$FOAM_USER_APPBIN" 2>&1
