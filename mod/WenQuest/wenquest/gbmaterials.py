"""国标材料库（细则-对标SW-27 第 6 项，平缝机卡点 14）：12 个国标牌号，出处逐格写明，见 docs/对标实测/国标/材料.md。

FreeCAD 的材料库只有欧标牌号（1C45 等），标题栏写不出“45”。这里另挂一个材料库“WenQuest-GB”，不动 FreeCAD 自带的。
数值大多取自问渠有限元工作台的材料库（freecad-ai-parts analysis/common/materials.yaml，每格有标准 / 手册出处），
图上和有限元用同一套数。查不到、或两处对不上的格**留空**（None），不猜；密度 12 种都有，标题栏能算重量。

材料卡（.FCMat）由本文件生成：python wenquest/gbmaterials.py；测试检查生成的和仓库里的一致。
"""

import os
import uuid

LIBRARY = "WenQuest-GB"
MATERIAL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Resources", "materials", "GB")
_NS = uuid.UUID("5f0c1b52-6d0e-4d57-9d6b-0a9f2f6c2701")

# 牌号, 类别, 标准, 说明, 密度 kg/m³, 弹性模量 MPa, 泊松比, 屈服强度 MPa, 抗拉强度 MPa, 线膨胀系数 1/K
ROWS = [
    ("45", "Steel", "GB/T 699-2015", "优质碳素结构钢，调质；强度按直径 ≤ 200 mm 的轴（正火态国标最小值 600 / 355）",
     7850, 210000, 0.30, 355, 640, 1.12e-5),
    ("40Cr", "Steel", "GB/T 3077-2015", "合金结构钢，调质；强度按直径 ≤ 100 mm 的轴（25 mm 试样的国标最小值 980 / 785）",
     7850, 210000, 0.30, 540, 735, 1.22e-5),
    ("Q235B", "Steel", "GB/T 700-2006", "碳素结构钢；厚度 ≤ 16 mm，抗拉强度 370–500 取下限", 7850, 206000, 0.30, 235, 370, 1.17e-5),
    ("Q345", "Steel", "GB/T 1591-2008", "低合金高强度结构钢；厚度 ≤ 16 mm，抗拉强度 470–630 取下限；GB/T 1591-2018 起改称 Q355",
     7850, 206000, 0.30, 345, 470, 1.20e-5),
    ("20CrMnTi", "Steel", "GB/T 3077-2015", "合金结构钢，渗碳淬火回火；直径 ≤ 15 mm 的芯部性能", 7850, 207000, 0.30, 835, 1080, 1.19e-5),
    ("GCr15", "Steel", "GB/T 18254-2016", "高碳铬轴承钢；强度随热处理变化大，不登记", 7810, None, None, None, None, None),
    ("HT200", "Iron", "GB/T 9439-2023", "灰铸铁，脆性；弹性模量 88–113 GPa 取下限", 7200, 88000, 0.26, None, 200, 1.05e-5),
    ("HT250", "Iron", "GB/T 9439-2023", "灰铸铁，脆性；弹性模量 103–118 GPa 取下限", 7200, 103000, 0.26, None, 250, None),
    ("QT500-7", "Iron", "GB/T 1348-2019", "球墨铸铁", 7100, 169000, 0.275, 320, 500, 1.25e-5),
    ("ZL104", "Aluminum", "GB/T 1173-2013", "铸造铝合金 ZAlSi9Mg；强度按铸造方法和状态分，不登记", 2650, None, None, None, None, None),
    ("6061", "Aluminum", "GB/T 3191-2019", "变形铝合金，T6 状态典型值", 2700, 68900, 0.33, 276, 310, 2.36e-5),
    ("H62", "Copper", "GB/T 5231", "普通黄铜；强度按状态分，不登记", 8430, None, None, None, None, None),
]
GRADES = [r[0] for r in ROWS]
# 渲染外观（render.py 用）：国标牌号不含 steel、brass 这样的字
APPEARANCE = {"Steel": "steel", "Iron": "steel", "Aluminum": "aluminium", "Copper": "brass"}

_STD = "1e2c0088-904a-4537-925f-64064c07d700"
_ELASTIC = "7b561d1d-fb9b-44f6-9da9-56a4f74d7536"
_DENSITY = "454661e5-265b-4320-8e6f-fcf6223ac3af"
_THERMAL = "9959d007-a970-4ea7-bae4-3eb1b8b883c7"


def with_standard(name):
    """标题栏的材料标记：牌号 + 标准号；不是登记过的牌号原样写。"""
    row = next((r for r in ROWS if r[0] == name), None)
    return "{}  {}".format(name, row[2]) if row else name


def material_uuid(grade):
    return str(uuid.uuid5(_NS, grade))


def card(row):
    grade, family, std, note, rho, e, nu, ys, uts, cte = row
    out = ["---", "# 由 wenquest/gbmaterials.py 生成，不要手改；出处见 docs/对标实测/国标/材料.md", "General:",
           '  UUID: "{}"'.format(material_uuid(grade)), '  Author: "WenQuest"', '  License: "LGPL-2.1-or-later"',
           '  Name: "{}"'.format(grade), '  Description: "{}（{}）"'.format(note, std), "Models:",
           "  MaterialStandard:", "    UUID: '{}'".format(_STD),
           '    KindOfMaterial: "{}"'.format(family), '    MaterialNumber: "{}"'.format(grade), '    StandardCode: "{}"'.format(std)]
    if e is None:
        out += ["  Density:", "    UUID: '{}'".format(_DENSITY), '    Density: "{} kg/m^3"'.format(rho)]
    else:
        out += ["  LinearElastic:", "    UUID: '{}'".format(_ELASTIC), '    Density: "{} kg/m^3"'.format(rho),
                '    PoissonRatio: "{:g}"'.format(nu)]
        if uts is not None:
            out.append('    UltimateTensileStrength: "{} MPa"'.format(uts))
        if ys is not None:
            out.append('    YieldStrength: "{} MPa"'.format(ys))
        out.append('    YoungsModulus: "{} MPa"'.format(e))
    if cte is not None:
        out += ["  Thermal:", "    UUID: '{}'".format(_THERMAL),
                '    ThermalExpansionCoefficient: "{:.7f} m/m/K"'.format(cte)]
    return "\n".join(out) + "\n"


def write_all(outdir=MATERIAL_DIR):
    os.makedirs(outdir, exist_ok=True)
    for r in ROWS:
        with open(os.path.join(outdir, r[0] + ".FCMat"), "w", encoding="utf-8", newline="\n") as f:
            f.write(card(r))


def register():
    """每次启动把材料库的位置告诉 FreeCAD（安装目录可能变过）。只读，不进用户自己的材料库。"""
    import FreeCAD

    g = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Material/Resources/Modules/" + LIBRARY)
    d = MATERIAL_DIR.replace("\\", "/")
    if g.GetString("ModuleDir", "") != d:
        g.SetString("ModuleDir", d)
    if not g.GetBool("ModuleReadOnly", False):
        g.SetBool("ModuleReadOnly", True)


def appearance(grade):
    for r in ROWS:
        if r[0] == grade:
            return APPEARANCE[r[1]]
    return None


if __name__ == "__main__":
    write_all()
