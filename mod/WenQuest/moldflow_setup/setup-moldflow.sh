#!/bin/bash
# 问渠 CAD 填充分析：在 Ubuntu 20.04（本机或 WSL）里装 OpenFOAM 7、编译 openInjMoldSim v7.1（GPLv3，从 GitHub 拉源码当场编）。
# 用 root 跑（WSL 里：wsl -d Ubuntu-20.04 -u root -- bash setup-moldflow.sh）。编好的程序放进 OpenFOAM 自己的 bin，所有用户都能用。
set -e
REF=${1:-v7.1}
export DEBIAN_FRONTEND=noninteractive
if [ ! -d /opt/openfoam7 ]; then
  apt-get update -qq
  apt-get install -y -qq wget gnupg software-properties-common ca-certificates git > /dev/null
  sh -c "wget -qO - https://dl.openfoam.org/gpg.key | apt-key add -"
  add-apt-repository -y http://dl.openfoam.org/ubuntu
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends openfoam7 > /dev/null
fi
set +u
source /opt/openfoam7/etc/bashrc || true
if [ -x "$FOAM_APPBIN/openInjMoldSim" ]; then echo "openInjMoldSim 已装好：$FOAM_APPBIN/openInjMoldSim"; exit 0; fi
rm -rf /opt/openInjMoldSim
git clone -q --depth 1 --branch "$REF" https://github.com/krebeljk/openInjMoldSim.git /opt/openInjMoldSim
cd /opt/openInjMoldSim/applications/solvers/multiphase/openInjMoldSim
export FOAM_USER_APPBIN=$FOAM_APPBIN FOAM_USER_LIBBIN=$FOAM_LIBBIN
./Allwmake > /opt/openInjMoldSim/build.log 2>&1 || { tail -40 /opt/openInjMoldSim/build.log; exit 1; }
ls -la "$FOAM_APPBIN/openInjMoldSim"
echo "openInjMoldSim 装好了（OpenFOAM $WM_PROJECT_VERSION）"
