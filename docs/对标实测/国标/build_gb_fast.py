"""把 164580.com（易紧通）上的 GB 紧固件尺寸表转成紧固件插件 FsData 的列格式。
用法: python3 -I build_gb_fast.py <src目录> <插件FsData目录> <输出目录> <原表输出目录>"""
import csv, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse164580 import parse
src, fsdata, out, rawout = sys.argv[1:5]

def plugin(name):
    rows = list(csv.reader(open(os.path.join(fsdata, name + ".csv"))))
    cols = rows[1]; d = {}
    for r in rows[2:]:
        if len(r) <= 1: break  # 下一张表
        d[r[0]] = r[1:]
    return cols, d

def gbtable(path):
    """{规格: {标签: 值}}；标签用“上一级名 + 本行名”拼出唯一键。"""
    res = {}; labels_out = None
    for tb in parse(path):
        labs = []; parent = ""; grade = ""
        for l in tb["labels"]:
            name = " ".join(l).replace("級", "级").replace("稱", "称")
            m = re.match(r"([A-Za-z]\w*)\s+(.*)", name)
            if m and not name.startswith(("A级", "B级")):
                parent = m.group(1); rest = m.group(2)
                grade = rest[:2] if rest.startswith(("A级", "B级")) else ""
                key = name
            else:
                if name.startswith(("A级", "B级")): grade = name[:2]; key = parent + " " + name
                else: key = parent + " " + (grade + " " if grade else "") + name
            labs.append(key)
        labels_out = labs
        for j, size in enumerate(tb["sizes"]):
            s = size.strip("()").replace("Φ", "M")
            res[s] = {labs[i]: r[j] for i, r in enumerate(tb["rows"]) if i < len(labs)}
    return res, labels_out

def f(v):
    try: return float(v)
    except Exception: return None

def pick(row, *keys):
    for k in keys:
        for kk in row:
            if kk.replace("級", "级") == k and f(row[kk]) is not None:
                return f(row[kk])
    return None

SPEC = {
 # 输出名: (源页, 插件表, {插件列: [GB标签候选…]})
 "GB5782": ("gbt5782_2025_164580.html", "iso4014head", {
    "P": ["P 螺距"], "b1": ["b L≤125"], "b2": ["b 125＜L≤200"], "b3": ["b L＞200"],
    "c": ["c 最大值"], "dw": ["dw A级 最小值", "dw B级 最小值"], "e": ["e A级 最小值", "e B级 最小值"],
    "k": ["k 公称", "k 公稱"], "r": ["r 最小值"], "s": ["s 最大值=公称", "s 最大值=公稱"]}),
 "GB5783": ("i443921.html", "iso4017head", {
    "P": ["P 螺距"], "c": ["c 最大值"], "dw": ["dw A级 最小值", "dw B级 最小值"],
    "e": ["e A级 最小值", "e B级 最小值"], "k": ["k 公称"], "r": ["r 最小值"], "s": ["s 最大值=公称"]}),
 "GB6170": ("i76619.html", "iso4032def", {
    "P": ["P 螺距"], "c": ["c 最大值"], "damax": ["da 最大值"], "dw": ["dw 最小值"], "e": ["e 最小值"],
    "m": ["m 最大值"], "mw": ["mw 最小值"], "s_nom": ["s 最大值=公称"]}),
 "GB97.1": ("i29155.html", "iso7089def", {
    "d1_min": ["d 最小值=公称"], "d2_max": ["dc 最大值=公称"], "h": ["h 公称"], "h_max": ["h 最大值"]}),
 "GB70.1": ("i30447.html", "iso4762def", {
    "P": ["P 螺距"], "dk_max": ["dk 最大值 光滑头部"], "da": ["da 最大值"], "ds_min": ["ds 最小值"],
    "e": ["e 最小值"], "k": ["k 最大值"], "t": ["t 最小值"], "w": ["w 最小值"]}),
}
report = []
for gb, (page, ptab, cmap) in SPEC.items():
    data, labs = gbtable(os.path.join(src, page))
    cols, pdata = plugin(ptab)
    # 原表留档
    with open(os.path.join(rawout, gb.replace(".", "_") + "_原表.csv"), "w", newline="") as fo:
        w = csv.writer(fo); w.writerow(["规格"] + labs)
        for s, row in data.items(): w.writerow([s] + [row.get(l, "") for l in labs])
    rows = []; supp = set(); diffs = []
    for s, row in data.items():
        if s not in pdata: continue
        pv = dict(zip(cols[1:], pdata[s]))
        outrow = [s]
        for c in cols[1:]:
            v = None
            if c in cmap: v = pick(row, *cmap[c])
            if c == "s_mean" and gb == "GB70.1":
                a, b = pick(row, "s 最大值"), pick(row, "s 最小值")
                v = round((a + b) / 2, 4) if a and b else None
            if v is None:
                v = f(pv[c]); supp.add(c)
            else:
                p0 = f(pv[c])
                if p0 is not None and abs(p0 - v) > 1e-9: diffs.append((s, c, p0, v))
            outrow.append(v)
        rows.append(outrow)
    fn = os.path.join(out, gb.replace(".", "_").lower() + "def.csv")
    with open(fn, "w", newline="") as fo:
        w = csv.writer(fo, quoting=csv.QUOTE_NONNUMERIC)
        w.writerow([gb + "def"]); w.writerow(cols)
        for r in rows: w.writerow(r)
    report.append((gb, len(rows), sorted(supp), diffs))
for gb, n, supp, diffs in report:
    print(f"{gb}: {n} 规格; 插件补的列: {supp}; 与插件 ISO 值不同 {len(diffs)} 处")
    for d in diffs:
        if d[0] in ("M8", "M12", "M20"): print("   ", d)
