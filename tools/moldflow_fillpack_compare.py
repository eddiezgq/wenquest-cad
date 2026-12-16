"""fill_pack 的型腔压力 P2、P3：模拟和实测对比（细则-对标SW-23 第三节第 2 条）。
用法：python3 tools/moldflow_fillpack_compare.py <探针文件> <实测文件>"""
import sys

import numpy as np


def probes(path):
    rows = []
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            x = line.split()
            try:
                rows.append([float(v) for v in x[:4]])
            except ValueError:
                continue
    a = np.array(rows)
    _, idx = np.unique(a[:, 0], return_index=True)  # 几段续算会有重复时刻
    return a[idx]


sim, exp = probes(sys.argv[1]), np.loadtxt(sys.argv[2])
print(f"模拟到 {sim[-1, 0]:.3f} s，实测到 {exp[-1, 0]:.3f} s")
for j, name in ((2, "P2"), (3, "P3")):
    print(f"{name} 峰值：模拟 {sim[:, j].max() / 1e6:.2f} MPa，实测 {exp[:, j].max() / 1e6:.2f} MPa，"
          f"差 {(sim[:, j].max() / exp[:, j].max() - 1) * 100:+.1f} %")
print("时刻 s | P2 模拟 / 实测 MPa | P3 模拟 / 实测 MPa")
worst = 0.0
for t in (0.2, 0.5, 1, 1.5, 2, 3, 4, 5, 6):
    if t > sim[-1, 0] or t > exp[-1, 0]:
        continue
    r = []
    for j in (2, 3):
        s_, e_ = np.interp(t, sim[:, 0], sim[:, j]) / 1e6, np.interp(t, exp[:, 0], exp[:, j]) / 1e6
        r.append(f"{s_:6.2f} / {e_:6.2f}")
        if 1 <= t <= 6 and e_ > 1:
            worst = max(worst, abs(s_ / e_ - 1))
    print(f"{t:4} | " + " | ".join(r))
print(f"保压后段（1–6 s）最大相对差 {worst * 100:.1f} %")
