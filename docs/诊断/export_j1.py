"""导出 j1 舵盘法兰读回后的实体（2026-12-08，freecad-ai-parts 总控 11-30 那条）。

用法（在 freecad-ai-parts 仓库根目录，用 FreeCAD 自带的 python）：
    python -m assist.robot_cad OUT/concept-result.json OUT/build-result.json -o OUT/cad --plates examples/robots/teaching-arm/plates.json
    python export_j1.py 输出.step OUT
OUT 是 examples/robots/teaching-arm/out 的一份副本（assembly.step 不入库，要先生成）。
认零件用的是面板同一个函数 freecad_addon/fc/robot_doc.match，读装配用同一行 Part.read(...).Solids。
"""
import json
import sys
from pathlib import Path

import FreeCAD  # noqa: F401  先初始化 App，否则直接 import Part 会段错误
import Part

from freecad_addon.fc.robot_doc import match

o = Path(sys.argv[2])
cad = json.loads((o / "cad" / "cad-result.json").read_text(encoding="utf-8"))
shape = Part.read(str(o / "cad" / cad.get("step", "assembly.step")))
solids = shape.Solids
idx = match(solids, cad["parts"])
for p, k in zip(cad["parts"], idx):
    if p["name"] == "j1 舵盘法兰":
        s = solids[k]
        print("part", p["name"], "index", k, "written vol", p.get("volume_mm3"))
        print("readback Volume", round(s.Volume, 2), "isValid", s.isValid(), "tol", s.getTolerance(1))
        print("area", round(s.Area, 3), "cog", s.CenterOfMass)
        print("faces", len(s.Faces), sorted({f.Surface.__class__.__name__ for f in s.Faces}))
        s.exportStep(sys.argv[1])
        r = Part.read(sys.argv[1]).Solids[0]
        print("re-read exported:", round(r.Volume, 2), r.isValid())
