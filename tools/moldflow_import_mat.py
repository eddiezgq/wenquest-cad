"""把一份 Moldflow 材料测试报告（Material Testing Report，MAT/SN 号，供应商在自己网站公开的 PDF）转成问渠填充分析的材料目录。

用法：
    pdftotext -layout 报告.pdf 报告.txt
    python3 tools/moldflow_import_mat.py 报告.txt <材料目录名> --url <PDF 地址> [--name 中文名]

只读报告“Summary”几页里的数：Cross-WLF 7 个、两域 Tait 13 个、比热表、导热表、熔体 / 固体密度、推荐料温模温、
转变温度、力学（E1、E2、ν12、ν23、G12、α1、α2）。缺任何一项就报错退出，不写目录（细则-对标SW-23：缺参数不收、不估）。
写出的物性文件里，求解器数值设置（etaMin、etaMax、viscLimEl、shrRateLimEl、deltaTempInterp）和聚苯乙烯算例一样，
不是材料参数；TnoFlow 取报告的转变温度 Ttrans；固相弹性的剪切模量取报告的 G12。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAT_DIR = os.path.join(HERE, "..", "mod", "WenQuest", "wenquest", "moldflow_materials")
NUM = r"([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)"

CROSS = ("n", "Tau", "D1", "D2", "D3", "A1", "A2")
TAIT = ("b5", "b6", "b1m", "b2m", "b3m", "b4m", "b1s", "b2s", "b3s", "b4s", "b7", "b8", "b9")


def summary(txt):
    """报告前面的 Summary 几页（到“Shrinkage Properties”或正文“Viscosity”一章为止）。"""
    i = txt.find("Summary")
    end = len(txt)
    for key in ("Shrinkage Properties", "Filler Properties"):
        j = txt.find(key, i)
        if j > 0:
            end = min(end, j)
    return txt[i:end]


def one(s, label, what=None):
    m = re.search(r"^\s*" + label + r"\s+" + NUM, s, flags=re.MULTILINE)
    if not m:
        raise SystemExit(f"报告里找不到 {what or label}：缺参数不收")
    return float(m.group(1))


def text_field(s, label):
    m = re.search(r"^\s*" + label + r"\s{2,}(.+?)\s*$", s, flags=re.MULTILINE)
    return m.group(1).strip() if m else None


def table(s, start, stop_words, ncol):
    """表头 start 之后连续的数字行（每行 ncol 个数）。"""
    i = s.find(start)
    if i < 0:
        raise SystemExit(f"报告里找不到 {start}：缺参数不收")
    rows = []
    for line in s[i:].splitlines()[1:]:
        nums = re.findall(NUM, line)
        if len(nums) == ncol and not re.search(r"[A-Za-z]{3,}", line):
            rows.append([float(x) for x in nums])
        elif rows and any(w in line for w in stop_words):
            break
    if len(rows) < 2:
        raise SystemExit(f"{start} 表不到两行：缺参数不收")
    return rows


def parse(txt):
    s = summary(txt)
    d = {k: one(s, k) for k in CROSS}
    d.update({k: one(s, k) for k in TAIT})
    d["Ttrans_C"] = one(s, "Ttrans", "转变温度 Ttrans")
    d["rho_melt_gcc"] = one(s, "Melt density", "熔体密度")
    d["rho_solid_gcc"] = one(s, "Solid density", "固体密度")
    d["T_mold_C"] = one(s, "Mold surface temperature", "推荐模温")
    d["T_melt_C"] = one(s, "Melt temperature", "推荐料温")
    d["T_eject_C"] = one(s, "Ejection temperature", "顶出温度")
    mech = {
        "E1_MPa": r"Elastic modulus, 1(?:st)? principal direction \[E1\]",
        "E2_MPa": r"Elastic modulus, 2(?:nd)? principal direction \[E2\]",
        "nu12": r"Poisson's ratio \[v12\]",
        "nu23": r"Poisson's ratio \[v23\]",
        "G12_MPa": r"Shear modulus \[G12\]",
        "alpha1_perC": r"Alpha ?1",
        "alpha2_perC": r"Alpha ?2",
    }
    d["mech"] = {k: one(s, v, k) for k, v in mech.items()}
    d["cp"] = [r[:2] for r in table(s, "Specific heat data", ("Thermal conductivity",), 3)]
    d["k"] = [r[:2] for r in table(s, "Thermal conductivity data", ("PVT", "Page", "Melt density"), 3)]
    d["family"] = text_field(s, "Family abbreviation")
    d["trade_name"] = text_field(s, "Trade name")
    d["manufacturer"] = text_field(s, "Manufacturer")
    d["filler"] = text_field(s, "Fibers/fillers")
    d["data_source"] = text_field(s, "Data source")
    m = re.search(r"Grade code\s+(\S+)", s)
    d["report"] = m.group(1) if m else None
    supp = [ln.strip() for ln in s.splitlines() if "supplemented" in ln]
    d["supplemented"] = supp
    return d


def g(x):
    return f"{x:.9g}"


def write(d, out, url, name, name_en):
    tpl = os.path.join(MAT_DIR, "ps_styron678e")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(tpl, "thermophysicalProperties.poly"), encoding="utf-8") as f:
        tp = f.read()
    for k in TAIT + CROSS:
        tp, nsub = re.subn(rf"^(\s*){k}(\s+)[^;\n]+;", rf"\g<1>{k}\g<2>{g(d[k])};", tp, count=1, flags=re.MULTILINE)
        assert nsub == 1, k
    tp, nsub = re.subn(r"^(\s*)TnoFlow(\s+)[^;\n]+;", rf"\g<1>TnoFlow\g<2>{g(d['Ttrans_C'] + 273.15)};", tp, count=1, flags=re.MULTILINE)
    assert nsub == 1
    tp = tp.replace("transport //PS Styron 678E - Vietri 2011", f"transport // {d['trade_name']} - {d['report']}")
    tp = re.sub(r"^(\s*kappa\s+)[^;\n]+;[^\n]*", rf"\g<1>{g(d['k'][0][1])}; // ignored with crossWLFTTC (see kappaTable)", tp, count=1, flags=re.MULTILINE)
    with open(os.path.join(out, "thermophysicalProperties.poly"), "w", encoding="utf-8") as f:
        f.write(tp)
    # 比热、导热表：按温度从低到高，K；只有报告给的点，表外由求解器按端点取值
    cp = sorted(d["cp"])
    with open(os.path.join(out, "cpTable"), "w", encoding="utf-8") as f:
        f.write("(\n" + "".join(f"({g(T + 273.15)}((0 {g(c)})))\n" for T, c in cp) + ")\n")
    kk = sorted(d["k"])
    with open(os.path.join(out, "kappaTable"), "w", encoding="utf-8") as f:
        f.write("(\n" + "".join(f"({g(T + 273.15)}((0 {g(k)})(1e9 {g(k)})))\n" for T, k in kk) + ")\n")
    with open(os.path.join(tpl, "solidificationProperties"), encoding="utf-8") as f:
        sp = f.read()
    sp = re.sub(r"^shearModulus\s+[^;\n]+;[^\n]*", f"shearModulus {g(d['mech']['G12_MPa'] * 1e6)};//Pa  G12 from {d['report']}", sp, count=1, flags=re.MULTILINE)
    with open(os.path.join(out, "solidificationProperties"), "w", encoding="utf-8") as f:
        f.write(sp)
    meta = {
        "name": name, "name_en": name_en,
        "source": f"Moldflow 材料测试报告 {d['report']}（{d['trade_name']}，{d['manufacturer']}；{d['data_source']}）：{url}。"
                  "Cross-WLF、两域 Tait、比热表、导热表、密度、推荐温度、力学和线胀系数照抄报告 Summary 页；"
                  "TnoFlow 取报告转变温度 Ttrans，固相剪切模量取 G12；求解器数值设置同聚苯乙烯算例",
        "source_url": url, "report": d["report"], "trade_name": d["trade_name"], "manufacturer": d["manufacturer"],
        "family": d["family"], "filler": d["filler"],
        "T_melt_C": d["T_melt_C"], "T_mold_C": d["T_mold_C"], "T_eject_C": d["T_eject_C"], "Ttrans_C": d["Ttrans_C"],
        "rho_melt_gcc": d["rho_melt_gcc"], "rho_solid_gcc": d["rho_solid_gcc"],
        "mech": d["mech"], "supplemented": d["supplemented"],
        # 第 8 条验收用：报告原值（核对粘度、比容公式时直接用这些数）
        "cross_wlf": {k: d[k] for k in CROSS}, "tait": {k: d[k] for k in TAIT},
    }
    with open(os.path.join(out, "material.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.write("\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("txt")
    ap.add_argument("id")
    ap.add_argument("--url", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--name_en", required=True)
    a = ap.parse_args()
    with open(a.txt, encoding="utf-8", errors="replace") as f:
        d = parse(f.read())
    write(d, os.path.join(MAT_DIR, a.id), a.url, a.name, a.name_en)
    print(json.dumps({k: v for k, v in d.items() if k not in ("cp", "k")}, ensure_ascii=False))
    print("cp rows", len(d["cp"]), "k rows", len(d["k"]))


if __name__ == "__main__":
    sys.exit(main())
