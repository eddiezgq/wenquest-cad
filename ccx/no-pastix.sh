#!/bin/sh
# 改 MSYS2 的 CalculiX 配方：不编 PaStiX、不编 64 位整数版
# PaStiX 在 Windows 上会崩（2026-12-21 实测），问渠一直明写 SPOOLES；MSYS2 升到 PaStiX 6.5 后原配方也编不过
set -e
sed -i -e '/-f Makefile_mingw_i8/d' -e '/ccx_i8\.exe/d' \
  -e 's#^  make CC=.*-f Makefile_mingw_i4#  sed -i -e "s/ -DPASTIX//" -e "/pkg-config --libs pastix/d" Makefile_mingw_i4\n&#' "$1"
grep -q 'DPASTIX//' "$1" || { echo "配方变了，没改成"; exit 1; }
