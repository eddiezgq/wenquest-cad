"""检验特性清单（细则-质量特性-38c）：不要 FreeCAD。手写一张定位销零件图的标注记录，逐项对照手写的期望。"""

import re
import xml.etree.ElementTree as ET

from wenquest import charlist as CL

PART = {"code": "PIN-8", "name": "定位销", "drawing_no": "WQ-PIN-8", "drawing_rev": "A",
        "general_tolerance": "ISO 2768-m", "material": "45"}
# 两个视图：主视图在左（x 100），右视图在右（x 220）；图纸 y 向上
RECS = [
    {"source": "Dimension", "kind": "dimension", "view": "Front", "x": 120, "y": 150, "type": "DistanceX",
     "value": 40.0, "spec": "%.2f", "over": 0.1, "under": -0.1},                     # 40 ±0.1
    {"source": "Dimension001", "kind": "dimension", "view": "Front", "x": 90, "y": 170, "type": "Diameter",
     "value": 8.0, "spec": "⌀%.0f h7", "over": 0.0, "under": 0.0},                    # ⌀8 h7
    {"source": "Dimension002", "kind": "dimension", "view": "Front", "x": 140, "y": 120, "type": "DistanceX",
     "value": 12.0, "spec": "%.1f", "over": 0.0, "under": -0.05},                     # 12 0/-0.05
    {"source": "Dimension003", "kind": "dimension", "view": "Front", "x": 100, "y": 120, "type": "DistanceY",
     "value": 25.0, "spec": "%.1f", "over": 0.0, "under": 0.0},                       # 25 一般公差
    {"source": "Dimension004", "kind": "dimension", "view": "Front", "x": 100, "y": 100, "type": "DistanceX",
     "value": 30.0, "spec": "%.1f", "basic": True},                                   # 理论正确尺寸：不编号
    {"source": "Dimension005", "kind": "dimension", "view": "Side", "x": 230, "y": 160, "type": "Radius",
     "value": 0.5, "spec": "R%.1f", "over": 0.2, "equal": True},                       # R0.5 ±0.2（对称）
    {"source": "Dimension006", "kind": "dimension", "view": "Side", "x": 240, "y": 140, "type": "Angle",
     "value": 45.0, "spec": "%.0f°", "over": 0.5, "under": -0.5},                     # 45° ±0.5°
    {"source": "GeomTolerance", "kind": "gdt", "view": "Front", "x": 130, "y": 180, "key": "flatness",
     "value": 0.02},
    {"source": "GeomTolerance001", "kind": "gdt", "view": "Side", "x": 250, "y": 170, "key": "position",
     "value": 0.05, "diameter": True, "modifier": "M", "datums": ["A", "B"]},
    {"source": "Symbol", "kind": "roughness", "view": "Front", "x": 150, "y": 140,
     "svg": '<svg><text x="2" y="4">Ra 0,8</text></svg>'},
]


def test_each_annotation_by_hand():
    nos = CL.number(RECS, {})
    doc = CL.build(PART, RECS, nos)
    assert doc["format"] == "wqo-characteristics/1" and doc["part"]["drawing_rev"] == "A"
    by = {c["no"]: {k: v for k, v in c.items() if k not in ("no", "source")} for c in doc["characteristics"]}
    # 主视图从上到下：⌀8 h7 (y170) 前有平面度 (y180)；40 ±0.1 (y150)；Ra (y140)；12 与 25 都在 y120（左到右：25、12）
    assert [nos[s] for s in ("GeomTolerance", "Dimension001", "Dimension", "Symbol", "Dimension003",
                             "Dimension002")] == ["1", "2", "3", "4", "5", "6"]
    assert "Dimension004" not in nos                                   # 理论正确尺寸
    assert [nos[s] for s in ("GeomTolerance001", "Dimension005", "Dimension006")] == ["7", "8", "9"]
    assert by["1"] == {"kind": "flatness", "tolerance": 0.02, "unit": "mm", "view": "Front"}
    assert by["2"] == {"kind": "diameter", "nominal": 8, "unit": "mm", "fit": "h7", "view": "Front"}
    assert by["3"] == {"kind": "distance", "nominal": 40, "unit": "mm", "upper_dev": 0.1, "lower_dev": -0.1,
                       "view": "Front"}
    assert by["4"] == {"kind": "roughness", "tolerance": 0.8, "unit": "um", "note": "Ra", "view": "Front"}
    assert by["5"] == {"kind": "distance", "nominal": 25, "unit": "mm", "view": "Front"}   # 由服务器按 2768-m 算
    assert by["6"] == {"kind": "distance", "nominal": 12, "unit": "mm", "upper_dev": 0, "lower_dev": -0.05,
                       "view": "Front"}
    assert by["7"] == {"kind": "position", "tolerance": 0.05, "unit": "mm", "datums": ["A", "B"], "note": "ØⓂ",
                       "view": "Side"}
    assert by["8"] == {"kind": "radius", "nominal": 0.5, "unit": "mm", "upper_dev": 0.2, "lower_dev": -0.2,
                       "view": "Side"}
    assert by["9"] == {"kind": "angle", "nominal": 45, "unit": "deg", "upper_dev": 0.5, "lower_dev": -0.5,
                       "view": "Side"}


def test_numbers_stay_when_the_drawing_changes():
    first = CL.number(RECS, {})
    # 删掉 40 ±0.1（号 3），加一个新尺寸：旧号都不变，新的接 10，3 不再用
    recs = [r for r in RECS if r["source"] != "Dimension"] + [
        {"source": "Dimension007", "kind": "dimension", "view": "Front", "x": 100, "y": 200, "type": "DistanceX",
         "value": 5.0, "spec": "%.1f", "over": 0.1, "under": 0.0}]
    again = CL.number(recs, first)
    assert "Dimension" not in again and again["Dimension007"] == "10"
    assert all(again[s] == first[s] for s in first if s != "Dimension")


def test_measured_values_rounded():
    r = {"source": "D", "kind": "dimension", "type": "Radius", "value": 0.499999, "spec": "R%.1f", "over": 0.2,
         "equal": True}
    assert CL.from_dimension(r)["nominal"] == 0.5


def test_fit_and_roughness_parsing():
    assert CL.fit_of("⌀%.2f H7") == "H7" and CL.fit_of("%.1f js6") == "js6" and CL.fit_of("M%.0f") is None
    assert CL.fit_of("%.2f") is None and CL.fit_of("R%.1f") is None
    assert CL.ra_of('<text>Ra3, 2</text>') == 3.2 and CL.ra_of("<text>Rz 6,3</text>") is None
    assert CL.colour("fail") == CL.COLORS["fail"] and CL.colour(None) is None


def test_qif_carries_every_item():
    doc = CL.build(PART, RECS, CL.number(RECS, {}))
    root = ET.fromstring(CL.to_qif(doc).split("\n", 1)[1])
    ns = {"q": "http://qifstandards.org/xsd/qif3"}
    items = root.findall("q:Characteristics/q:CharacteristicItems/*", ns)
    assert [i.find("q:CharacteristicDesignator/q:Designator", ns).text for i in items] == \
        [c["no"] for c in doc["characteristics"]]
    assert re.sub(r"^\{.*\}", "", items[1].tag) == "DiameterCharacteristicItem"
    fit = items[1].find("q:Attributes/q:AttributeStr[@name='wqo:fit']", ns)
    assert fit.get("value") == "h7"
    flat = root.find("q:Characteristics/q:CharacteristicDefinitions/q:FlatnessCharacteristicDefinition", ns)
    assert flat.find("q:ToleranceValue", ns).text == "0.02"
