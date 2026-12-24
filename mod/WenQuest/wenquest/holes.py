"""GB 沉孔表（细则-对标SW-4 第 6 步、细则-对标SW-24，对标表 3.10）。

FreeCAD 的孔特征从两个目录读沉孔表（JSON）：安装目录的 Mod/PartDesign/Resources/Hole，和用户数据目录的
PartDesign/Hole。问渠启动时把下面四张表写进用户数据目录，孔特征“沉孔类型”里就多四项。

数据来源（国家标准全文公开系统对这几本不给看原文：152.2 采用 ISO，152.3、152.4 “暂无全文”；
照 12-17 的取数规矩用公开资料，每张表注明出处，见 docs/对标实测/国标/沉孔与管螺纹.md）：
- GB/T 152.3-1988 圆柱头用沉孔（两张）：嘉立创 FA 机械设计手册 jlcfa.com/mcbook/5-1-43.htm，
  与 CAD 之家 cadhome.com.cn/1216.html 逐格对过（手册页 M30 的 d3 印成“6”，CAD 之家为 36，取 36）。
  和 12-04 Eddie 给的整理稿逐格一致。
- GB/T 152.4-1988 六角头螺栓和六角螺母用沉孔：嘉立创 FA 机械设计手册 5-1-42。标准不规定深度 t
  （“只要能制出与通孔轴线垂直的圆平面即可”），表里写 SPOTFACE_DEPTH，用户按毛坯面改。
- GB/T 152.2-2014 沉头螺钉用沉孔（90°）：易紧通 164580.com/info_72369（2014 版取消了 M12 以上）。
每行：螺纹规格、通孔 d1、沉孔直径 d2、沉孔深度 t、d3。FreeCAD 的 JSON 只认沉孔直径（和深度 / 锥角）；
d1 用孔特征自己的通孔直径（ISO 273 中等 = GB/T 5277 中等装配），测试里逐行核对两者一致；
d3 FreeCAD 没有对应项，存在表里备查，不参与造型。
螺纹规格名用 FreeCAD 自带的 ISO 粗牙名（如 M8x1.25），螺距不是我们填的。
管螺纹 GB/T 7307-2001（55° 非密封，等效 ISO 228-1）：FreeCAD 孔特征的 “BSP” 就是 ISO 228-1，
大径、螺距和 GB/T 7307 逐格一致（GB 7307 表取自 164580.com/info_4403，比对见 PIPE_G 与测试），不另装表。
"""

import json
import os
import shutil

import FreeCAD

SOURCE = "GB/T 152.3-1988 via jlcfa.com/mcbook/5-1-43.htm, checked against cadhome.com.cn/1216.html"
SOURCE_4 = "GB/T 152.4-1988 via jlcfa.com/mcbook/5-1-42.htm; depth not specified by the standard"
SOURCE_2 = "GB/T 152.2-2014 via 164580.com/info_72369.html"
SPOTFACE_DEPTH = 1.0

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
    ("wq_gbt152_3_70_1.json", "GB/T 152.3 for GB/T 70.1", GB_70_1),
    ("wq_gbt152_3_65_6190_6191.json", "GB/T 152.3 for GB/T 65, 6190, 6191", GB_65),
]
# GB/T 152.4：规格: (d1, d2, d3 或 None)；d2 公差 H15
GB_152_4 = {
    "M1.6": (1.8, 5, None), "M2": (2.4, 6, None), "M2.5": (2.9, 8, None), "M3": (3.4, 9, None),
    "M4": (4.5, 10, None), "M5": (5.5, 11, None), "M6": (6.6, 13, None), "M8": (9.0, 18, None),
    "M10": (11.0, 22, None), "M12": (13.5, 26, 16), "M14": (15.5, 30, 18), "M16": (17.5, 33, 20),
    "M18": (20.0, 36, 22), "M20": (22.0, 40, 24), "M22": (24, 43, 26), "M24": (26, 48, 28),
    "M27": (30, 53, 33), "M30": (33, 61, 36), "M33": (36, 66, 39), "M36": (39, 71, 42),
    "M39": (42, 76, 45), "M42": (45, 82, 48), "M45": (48, 89, 51), "M48": (52, 98, 56),
    "M52": (56, 107, 60), "M56": (62, 112, 68), "M60": (66, 118, 72), "M64": (70, 125, 76),
}
# GB/T 152.2-2014：规格: (d_h 通孔, d_c 沉孔直径（min = 公称）, t≈)，90°
GB_152_2 = {
    "M1.6": (1.8, 3.6, 0.95), "M2": (2.4, 4.4, 1.05), "M2.5": (2.9, 5.5, 1.35), "M3": (3.4, 6.3, 1.55),
    "M3.5": (3.9, 8.2, 2.25), "M4": (4.5, 9.4, 2.55), "M5": (5.5, 10.4, 2.58), "M6": (6.6, 12.6, 3.13),
    "M8": (9.0, 17.3, 4.28), "M10": (11.0, 20.0, 4.65),
}
NAME_152_4 = "GB/T 152.4 for hex bolts and nuts"
NAME_152_2 = "GB/T 152.2 for countersunk screws"
# GB/T 7307-2001 55° 非密封管螺纹：尺寸代号: (每 25.4 mm 牙数, 螺距 P, 大径 d, 中径 d2, 小径 d1)
PIPE_G = {
    "1/16": (28, 0.907, 7.723, 7.142, 6.561), "1/8": (28, 0.907, 9.728, 9.147, 8.566),
    "1/4": (19, 1.337, 13.157, 12.301, 11.445), "3/8": (19, 1.337, 16.662, 15.806, 14.950),
    "1/2": (14, 1.814, 20.955, 19.793, 18.631), "5/8": (14, 1.814, 22.911, 21.749, 20.587),
    "3/4": (14, 1.814, 26.441, 25.279, 24.117), "7/8": (14, 1.814, 30.201, 29.039, 27.877),
    "1": (11, 2.309, 33.249, 31.770, 30.291), "1 1/8": (11, 2.309, 37.897, 36.418, 34.939),
    "1 1/4": (11, 2.309, 41.910, 40.431, 38.952), "1 1/2": (11, 2.309, 47.803, 46.324, 44.845),
}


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


def spotface_json():
    data = [{"thread": coarse_name(n), "diameter": d2, "depth": SPOTFACE_DEPTH}
            for n, (_d1, d2, _d3) in GB_152_4.items() if coarse_name(n)]
    return {"name": NAME_152_4, "cut_type": "counterbore", "thread_type": "metric", "source": SOURCE_4, "data": data}


def countersink_json():
    data = [{"thread": coarse_name(n), "diameter": dc} for n, (_dh, dc, _t) in GB_152_2.items() if coarse_name(n)]
    return {"name": NAME_152_2, "cut_type": "countersink", "thread_type": "metric", "angle": 90,
            "source": SOURCE_2, "data": data}


def all_json():
    out = [(f, table_json(name, rows)) for f, name, rows in TABLES]
    out.append(("wq_gbt152_4.json", spotface_json()))
    out.append(("wq_gbt152_2.json", countersink_json()))
    return out


def user_dir():
    return os.path.join(FreeCAD.getUserAppDataDir(), "PartDesign", "Hole")


SHIPPED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "holetables")


def seed():
    """启动时先把随问渠带的四张表（install() 生成的同样内容）放好，已经有的不动。
    新电脑第一次运行就双击打开带国标沉孔的零件时，install() 还没跑，FreeCAD 认不出沉孔类型会改成“无”，
    一重算沉孔就没了、也不报错（细则-对标SW-29，甲类）。"""
    d, out = user_dir(), []
    os.makedirs(d, exist_ok=True)
    for f in sorted(os.listdir(SHIPPED)):
        path = os.path.join(d, f)
        if f.endswith(".json") and not os.path.exists(path):
            shutil.copyfile(os.path.join(SHIPPED, f), path)
            out.append(path)
    return out


def install():
    """写进用户数据目录（内容变了才写）。返回写了的文件。"""
    out = []
    d = user_dir()
    os.makedirs(d, exist_ok=True)
    for fname, js in all_json():
        text = json.dumps(js, ensure_ascii=False, indent=1)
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
