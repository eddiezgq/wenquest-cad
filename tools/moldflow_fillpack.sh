#!/bin/bash
# 细则-对标SW-23 第三节第 2 条：跑 openInjMoldSim 自带的 fill_pack（聚苯乙烯条形型腔，作者给了实测型腔压力），
# 充填 + 保压到 6 s，和实测比。用法：bash moldflow_fillpack.sh <OpenFOAM bashrc> <OpenFOAM 大版本> <openInjMoldSim 源码目录> <输出目录> [并行数] [变体] [作者 AmClr 的 pureTait 目录]
# 变体见 moldflow_fillpack26.py（细则-对标SW-26）；结果文件名带变体后缀（base 不带）。
BRC=$1; V=$2; SRC=$3; OUT=$4; NP=${5:-$(nproc)}; VAR=${6:-base}; AMC=$7
TAG=$V; [ "$VAR" != base ] && TAG="$V-${VAR//:/_}"
HERE=$(cd "$(dirname "$0")" && pwd)
export OMPI_MCA_rmaps_base_oversubscribe=1  # 容器里 Open MPI 认的核数可能比 nproc 少
set +u; source "$BRC"
mkdir -p "$OUT"; W=$(mktemp -d); cp -r "$SRC/tutorials/demo/fill_pack" "$W/fp"; cd "$W/fp" || exit 2
python3 "$HERE/moldflow_fillpack26.py" . "$VAR" --amc "$AMC" || exit 3
if [ "$V" -ge 8 ]; then sed -i 's/externalWallHeatFluxTemperature/mojExternalWallHeatFluxTemperature/' org0/T; fi
sed -i "s/^numberOfSubdomains.*/numberOfSubdomains $NP;/" system/decomposeParDict
t0=$(date +%s)
bash ./AllRun > "$OUT/fillpack-allrun-of$TAG.txt" 2>&1
echo "fill_pack OF$TAG rc=$? $(( $(date +%s)-t0 ))s" | tee -a "$OUT/fillpack-run.txt"
cat $(ls -d postProcessing/probes/*/ | sort -t/ -k3 -g | sed 's#$#p#') > "$OUT/fillpack-probes-of$TAG.txt" 2>/dev/null
cp fim_01_01_F_00_01_08.txt "$OUT/fillpack-exp.txt"
for f in log.openInjMoldSim*; do tail -n 20 "$f" > "$OUT/fillpack-$f-of$TAG.txt"; done
grep "WQmold" log.openInjMoldSim* 2>/dev/null | awk 'NR%20==1' > "$OUT/fillpack-mold-of$TAG.txt"
