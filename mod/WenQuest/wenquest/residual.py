"""求解后逐个节点核对受力平衡：方程到底解对了没有（细则-对标SW-30 卡点 75）。

没有约束、没有载荷的节点，内力合起来必须是零。Windows 上的 CalculiX 多核算偶尔会解错，而且只错一小块：总支反力只差 0.001 %～0.04 %，
峰值应力却差 5 %～20 倍（服务器连算 55 次碰到 5 次）。总支反力拦不住，逐个节点看就拦得住：解对时不平衡力只有外载的亿分之几。

做法：输入文件里多要一份全部节点的受力（写进 .dat），求解后算完就从 .dat 里拿掉，不进 FreeCAD 文件。
有接触、绑定、自重、离心力、壳和梁单元时，节点上本来就有别的力，不做这项，只核对总支反力。"""

import re

LIMIT = 1e-5                 # 最大不平衡力 / 外载合力（解对时约 1e-8）
LOOSE = 2e-2                 # 大变形、塑性：CalculiX 自己就只收敛到 0.5 %
SET = "WQNODES"
SKIP = ("*TIE", "*CONTACT", "*EQUATION", "*RIGID BODY", "*COUPLING", "*DISTRIBUTING", "*KINEMATIC", "*MPC", "*PRE-TENSION",
        "*SHELL SECTION", "*BEAM SECTION", "*MEMBRANE SECTION", "*INCLUDE", "*CYCLIC", "*DFLUX", "*CENTRIF")

_HEAD = re.compile(r"^ *forces \(fx,fy,fz\) for set " + SET + r"\b[^\n]*\n", re.I | re.M)


def _blocks(text):
    """[(关键字行, [数据行])]"""
    out = []
    for line in text.split("\n"):
        if line.startswith("**"):
            continue
        if line.startswith("*"):
            out.append((line.strip().upper(), []))
        elif out and line.strip():
            out[-1][1].append(line)
    return out


def ask(text):
    """在输入文件里多要一份节点受力。不适合做这项核对的原样返回。"""
    up = text.upper()
    if "\n*STATIC" not in "\n" + up or any("\n" + k in up for k in SKIP) or up.count("\n*STEP") != 1 or not re.search(r"\n\*[CD]LOAD", up) or parse(text)[0] is None:
        return text
    lines = text.split("\n")
    i = next(k for k, s in enumerate(lines) if s.upper().startswith("*STEP"))
    j = next((k for k, s in enumerate(lines) if s.upper().startswith("*END STEP")), None)
    ids = [n for h, d in _blocks(text) if re.match(r"\*NODE\s*(,|$)", h) for n in (int(x.split(",")[0]) for x in d)]
    if j is None or not ids:
        return text
    j = next((k for k in range(j, i, -1) if lines[k].upper().startswith("*OUTPUT")), j)
    lines[j:j] = ["** WenQuest: forces at every node, to check that the equations are solved", "*NODE PRINT, NSET=" + SET, "RF"]
    lines[i:i] = ["*NSET, NSET=" + SET + ", GENERATE", "{}, {}, 1".format(min(ids), max(ids))]
    return "\n".join(lines)


def parse(text):
    """(不看的节点, {节点: 集中力})。有自重之类管到每个节点的载荷时返回 (None, {})。"""
    blocks = _blocks(text)
    sets, elems, skip, load = {}, {}, set(), {}
    pressed = set()
    for h, d in blocks:
        if h.startswith("*NSET"):
            m = re.search(r"NSET\s*=\s*([^,\s]+)", h[5:])
            s = sets.setdefault(m.group(1), set()) if m else set()
            for line in d:
                q = [x.strip() for x in line.split(",") if x.strip()]
                if "GENERATE" in h:
                    s.update(range(int(q[0]), int(q[1]) + 1, int(q[2]) if len(q) > 2 else 1))
                else:
                    for x in q:
                        s.update([int(x)] if x.isdigit() else sets.get(x.upper(), ()))
        elif h.startswith("*BOUNDARY"):
            for line in d:
                x = line.split(",")[0].strip()
                skip.update([int(x)] if x.isdigit() else sets.get(x.upper(), ()))
        elif h.startswith("*CLOAD"):
            for line in d:
                q = [x.strip() for x in line.split(",")]
                for n in ([int(q[0])] if q[0].isdigit() else sets.get(q[0].upper(), ())):
                    load.setdefault(n, [0.0, 0.0, 0.0])[int(q[1]) - 1] += float(q[2])
        elif h.startswith("*DLOAD"):
            for line in d:
                q = [x.strip() for x in line.split(",")]
                if not q[0].isdigit() or not re.match(r"P\d?$", q[1].upper()):
                    return None, {}
                pressed.add(int(q[0]))
    if pressed:                                              # 受压的单元：它们的节点上有分布力，不看
        for h, d in blocks:
            if h.startswith("*ELEMENT") and not h.startswith("*ELEMENT OUTPUT"):
                q = [x.strip() for x in ",".join(d).split(",") if x.strip()]
                m = re.search(r"TYPE\s*=\s*\D+\d*D(\d+)", h)
                if not m:
                    return None, {}
                k = int(m.group(1)) + 1
                for a in range(0, len(q) - k + 1, k):
                    if int(q[a]) in pressed:
                        skip.update(int(x) for x in q[a + 1:a + k])
    return skip, load


def take(dat):
    """从 .dat 里取出节点受力。返回 (去掉这一段的 .dat, 数组 [[节点, fx, fy, fz]] / None)。"""
    import numpy as np

    ms = list(_HEAD.finditer(dat))
    if not ms:
        return dat, None
    rest, last, arr = [], 0, None
    for m in ms:
        e = m.end()
        end = re.compile(r"^(?![ \t]*(\d+[ \t]+[-+\d.]|$))", re.M).search(dat, e)         # 数字行、空行以外的第一行
        stop = end.start() if end else len(dat)
        arr = np.array(dat[e:stop].split(), dtype=float).reshape(-1, 4)                   # 最后一个时间步的算数
        rest.append(dat[last:m.start()])
        last = stop
    rest.append(dat[last:])
    return "".join(rest), arr


def worst(inp, arr):
    """(最大不平衡力 / 外载, 那个节点)；不适合核对返回 None。"""
    import numpy as np

    skip, load = parse(inp)
    if skip is None or arr is None or not len(arr):
        return None
    ids = arr[:, 0].astype(int)
    f = arr[:, 1:].copy()
    pos = {n: i for i, n in enumerate(ids)}
    for n, v in load.items():
        if n in pos:
            f[pos[n]] -= v
    r = np.linalg.norm(f, axis=1)
    held = np.isin(ids, list(skip))
    total = max(float(np.linalg.norm(arr[held][:, 1:], axis=1).sum()) if held.any() else 0.0, float(sum(sum(x * x for x in v) ** 0.5 for v in load.values())))
    r[held] = 0.0
    if total <= 0 or not np.isfinite(r).all():
        return (float("inf"), int(ids[0])) if not np.isfinite(r).all() else None
    i = int(r.argmax())
    return float(r[i]) / total, int(ids[i])


def limit(inp):
    up = inp.upper()
    return LOOSE if "NLGEOM" in up or "\n*PLASTIC" in up or "\n*HYPERELASTIC" in up else LIMIT


def strip_file(base):
    """求解完：读出节点受力，从 .dat 里拿掉。返回 (最大不平衡力 / 外载, 节点, 及格线) / None。"""
    import os

    if not (os.path.isfile(base + ".dat") and os.path.isfile(base + ".inp")):
        return None
    with open(base + ".dat", encoding="utf-8", errors="replace") as f:
        rest, arr = take(f.read())
    if arr is None:
        return None
    with open(base + ".dat", "w", encoding="utf-8") as f:
        f.write(rest)
    with open(base + ".inp", encoding="utf-8", errors="replace") as f:
        inp = f.read()
    w = worst(inp, arr)
    return None if w is None else (w[0], w[1], limit(inp))
