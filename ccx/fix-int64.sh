#!/bin/sh
# 在 SPOOLES 源码根目录运行：把 I2Ohash 里三处乘法改成 64 位（long long 在 Windows 与 Linux 上都是 64 位）
set -e
f=I2Ohash/src/util.c
sed -i 's/long int loc3  = (long int)loc1\*(long int)loc2 %/long long loc3  = (long long)loc1*(long long)loc2 %/' "$f"
n=$(grep -c 'long long loc3  = (long long)loc1\*(long long)loc2 %' "$f")
[ "$n" = 3 ] || { echo "应改 3 处，实际 $n 处：上游补丁变了，先看清楚再改"; exit 1; }
if grep -n 'long int' "$f"; then echo "还有 long int 没改"; exit 1; fi
echo "I2Ohash：3 处乘法已改成 64 位"
