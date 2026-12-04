"""GB 柱头孔表（细则-对标SW-4 第 6 步，对标表 3.10）。

FreeCAD 的孔特征从两个目录读沉孔表（JSON）：安装目录的 Mod/PartDesign/Resources/Hole，和用户数据目录的
PartDesign/Hole。问渠启动时把下面两张表写进用户数据目录，孔特征“沉孔类型”里就多两项。

数据来源：GB/T 152.3《紧固件 沉头用沉孔》柱头部分的两张表，Eddie 2026-12-04 给的英文整理稿
（原文拿不到，**未与原文核对**；表名里写明）。每行：螺纹规格、通孔 d1、沉孔直径 d2、沉孔深度 t、d3。
FreeCAD 的 JSON 只认沉孔直径和深度；d1 用孔特征自己的通孔直径（ISO 273 中等），测试里逐行核对两者一致；
d3 FreeCAD 没有对应项，存在表里备查，不参与造型。
螺纹规格名用 FreeCAD 自带的 ISO 粗牙名（如 M8x1.25），螺距不是我们填的。
"""

import json
import os

import FreeCAD

SOURCE = "GB/T 152.3, Eddie 2026-12-04 (English transcription; not checked against the original)"

# 规格: (d1, d2, t, d3 或 None)
GB_70_1 = {
    "M1.6": (1.8, 3.3, 1.8, None), "M2": (2.4, 4.3, 2.3, None), "M2.5": (2.9, 5.0, 2.9, None),
    "M3": (3.4, 6.0, 3.4, None), "M4": (4.5, 8.0, 4.6, None), "M5": (5.5, 10.0, 5.7, None),
    "M6": (6.6, 11.0, 6.8, None), "M8": (9.0, 15.0, 9.0, None), "M10": (11.0, 18.0, 11.0, None),
    "M12": (13.5, 20.0, 13.0, 16.0), "M14": (15.5, 24.0, 15.0, 18.0), "M16": (17.5, 26.0, 17.5, 20.0),
    "M20": (22.0, 33.0, 21.5, 24.0), "M24": (26.0, 40.0, 25.5, 28.0), "M30": (33.0, 48.0, 32.0, 36.0),
    "M36": (39.0, 57.0, 38.0, 42.0),
}
GB_65 = {
    "M4": (4.5, 8.0, 3.2, None), "M5": (5.5, 10.0, 4.0, None), "M6": (6.6, 11.0, 4.7, None),
    "M8": (9.0, 15.0, 6.0, None), "M10": (11.0, 18.0, 7.0, None), "M12": (13.5, 20.0, 8.0, 16.0),
    "M14": (15.5, 24.0, 9.0, 18.0), "M16": (17.5, 26.0, 10.5, 20.0), "M20": (22.0, 33.0, 12.5, 24.0),
}
TABLES = [
    ("wq_gbt152_3_70_1.json", "GB/T 152.3 for GB/T 70.1 (unchecked)", GB_70_1),
    ("wq_gbt152_3_65_6190_6191.json", "GB/T 152.3 for GB/T 65, 6190, 6191 (unchecked)", GB_65),
]


def coarse_name(nominal):
    """FreeCAD ISO 粗牙表里 nominal（如 'M8'）的规格名（'M8x1.25'）；没有返回 None。"""
    from . import thread

    for s in thread.sizes(False):
        if s.split("x")[0] == nominal:
            return s
    return None


def table_json(name, rows):
    data = []
    for nominal, (_d1, d2, t, _d3) in rows.items():
        full = coarse_name(nominal)
        if full is None:
            continue
        data.append({"thread": full, "diameter": d2, "depth": t})
    return {"name": name, "cut_type": "counterbore", "thread_type": "metric", "source": SOURCE, "data": data}


def user_dir():
    return os.path.join(FreeCAD.getUserAppDataDir(), "PartDesign", "Hole")


def install():
    """写进用户数据目录（内容变了才写）。返回写了的文件。"""
    out = []
    d = user_dir()
    os.makedirs(d, exist_ok=True)
    for fname, name, rows in TABLES:
        text = json.dumps(table_json(name, rows), ensure_ascii=False, indent=1)
        path = os.path.join(d, fname)
        old = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old = f.read()
        if old != text:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            out.append(path)
    return out


def install_quietly():
    try:
        install()
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: GB hole tables not installed: {}\n".format(e))
