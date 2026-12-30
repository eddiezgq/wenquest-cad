"""numpy 用的矩阵库不能是有毛病的 OpenBLAS 0.3.34（Windows，OpenMathLib/OpenBLAS#6013：AVX-512 的 AMD 处理器上矩阵乘写坏栈），
顺带把矩阵乘和逐块相加对一遍。用要查的那个 Python 直接跑；不对就退出码 1。"""
import ctypes
import os
import sys

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")                # Windows 上缺省是 cp1252，打印中文会报错
sys.stderr.reconfigure(encoding="utf-8")

dll = os.path.join(sys.prefix, "Library", "bin", "openblas.dll")
if os.path.exists(dll):
    lib = ctypes.CDLL(dll)
    lib.openblas_get_config.restype = ctypes.c_char_p
    ver = lib.openblas_get_config().decode()
    print("OpenBLAS:", ver)
    if "0.3.34" in ver:
        sys.exit("OpenBLAS 0.3.34 在部分 AMD 处理器上会崩，要换")
else:
    print("没有 openblas.dll（用的是别的矩阵库）")

rng = np.random.default_rng(1)
a, b = rng.random((1000, 1000)), rng.random((1000, 1000))
want = sum(a[:, k:k + 50] @ b[k:k + 50] for k in range(0, 1000, 50))       # 每块内维 50，碰不到出毛病的尺寸
err = float(np.abs(a @ b - want).max())
print("1000 阶矩阵乘最大差:", err)
sys.exit(0 if err < 1e-9 else "矩阵乘算错")
