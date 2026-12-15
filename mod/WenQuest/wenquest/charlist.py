"""检验特性清单（wenquest-ops ADR-0038 38c；细则-质量特性-38c）。纯 Python，不要 FreeCAD：
图上标注（尺寸、形位公差框格、粗糙度符号）的记录 → 特性；编检验气泡号；写 JSON（wqo-characteristics/1）和 QIF 3.0。
格式照 wenquest-ops `docs/characteristics.md`。上下限、合格与否都由质量服务器算，这里不判。

一条标注记录（由 charballoons.collect 从图上读出）：
    {"source": 对象名, "kind": "dimension" | "gdt" | "roughness", "view": 视图名, "x": 图纸 x, "y": 图纸 y, ...}
    尺寸：type（Distance / DistanceX / DistanceY / Radius / Diameter / Angle / Angle3Pt），value（mm 或度），
          spec（格式串，如 "%.2f H7"），text（显示的文字），over / under（上下偏差），equal（对称公差），basic（理论正确尺寸）
    形位公差：key（gdt.KEYS）、value、diameter、modifier、datums
    粗糙度：svg（符号的 SVG，从中取 Ra 值）
"""

from __future__ import annotations

import json
import re
from xml.sax.saxutils import escape

FORMAT = "wqo-characteristics/1"
# 问渠形位公差的键 → 特性清单的 kind（docs/characteristics.md 的表）
GDT_KIND = {"straightness": "straightness", "flatness": "flatness", "circularity": "circularity",
            "cylindricity": "cylindricity", "profile_line": "line_profile", "profile_surface": "surface_profile",
            "parallelism": "parallelism", "perpendicularity": "perpendicularity", "angularity": "angularity",
            "position": "position", "coaxiality": "coaxiality", "symmetry": "symmetry",
            "circular_runout": "circular_runout", "total_runout": "total_runout"}
DIM_KIND = {"Distance": "distance", "DistanceX": "distance", "DistanceY": "distance", "Radius": "radius",
            "Diameter": "diameter", "Angle": "angle", "Angle3Pt": "angle"}
_FIT = re.compile(r"(?<![A-Za-z])([A-Za-z]{1,2})(\d{1,2})(?![\d.])")
_RA = re.compile(r"Ra\s*([0-9]+(?:[.,]\s?[0-9]+)?)")   # FreeCAD 原样会写成“Ra3, 2”
_QIF_KIND = {"diameter": "Diameter", "radius": "Radius", "distance": "DistanceBetween", "angle": "Angle",
             "length": "Length", "width": "Width", "height": "Height", "depth": "Depth", "thickness": "Thickness",
             "chamfer": "Chamfer", "roughness": "SurfaceTexture", "thread": "Thread", "flatness": "Flatness",
             "straightness": "Straightness", "circularity": "Circularity", "cylindricity": "Cylindricity",
             "line_profile": "LineProfile", "surface_profile": "SurfaceProfile",
             "perpendicularity": "Perpendicularity", "parallelism": "Parallelism", "angularity": "Angularity",
             "position": "Position", "coaxiality": "Coaxiality", "concentricity": "Concentricity",
             "symmetry": "Symmetry", "circular_runout": "CircularRunout", "total_runout": "TotalRunout"}


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return int(x) if x == int(x) and abs(x) < 1e12 else round(x, 6)


def fit_of(spec: str) -> str | None:
    """格式串或文字里的 ISO 286 配合代号（H7、h6、js7 …），没有返回 None。只认格式数字后面的那一段。"""
    tail = re.split(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", spec or "", maxsplit=1)
    s = tail[1] if len(tail) > 1 else ""
    m = _FIT.search(s)
    return f"{m.group(1)}{m.group(2)}" if m else None


def from_dimension(r: dict) -> dict | None:
    """一个尺寸 → 一项特性；理论正确尺寸返回 None（不是检验特性）。"""
    if r.get("basic"):
        return None
    kind = DIM_KIND.get(r.get("type"))
    nominal = _num(r.get("value"))
    if kind is None or nominal is None:
        return None
    # 读出的投影值带浮点误差（圆角 R0.5 读成 0.499999）：取到 0.0001，比任何图上的公差细两个数量级
    c = {"kind": kind, "nominal": round(abs(nominal), 4), "unit": "deg" if kind == "angle" else "mm"}
    over, under = _num(r.get("over")), _num(r.get("under"))
    fit = fit_of(r.get("spec") or "") or fit_of(r.get("text") or "")
    if over is not None and (over != 0 or (under or 0) != 0):
        if r.get("equal"):
            under = -abs(over)
            over = abs(over)
        c["upper_dev"], c["lower_dev"] = over, under if under is not None else 0
    elif fit and kind in ("distance", "diameter", "radius"):
        c["fit"] = fit
    return c


def from_gdt(r: dict) -> dict | None:
    kind = GDT_KIND.get(r.get("key"))
    tol = _num(r.get("value"))
    if kind is None or tol is None:
        return None
    c = {"kind": kind, "tolerance": tol, "unit": "mm"}
    if r.get("datums"):
        c["datums"] = [str(d) for d in r["datums"] if str(d).strip()]
    note = ("Ø" if r.get("diameter") else "") + ({"M": "Ⓜ", "L": "Ⓛ", "E": "Ⓔ", "P": "Ⓟ"}.get(r.get("modifier") or "", ""))
    if note:
        c["note"] = note.strip()
    return c


def ra_of(svg: str) -> float | None:
    m = _RA.search(re.sub(r"<[^>]+>", " ", svg or ""))
    return _num(m.group(1).replace(" ", "").replace(",", ".")) if m else None


def from_roughness(r: dict) -> dict | None:
    ra = ra_of(r.get("svg") or "")
    return None if ra is None else {"kind": "roughness", "tolerance": ra, "unit": "um", "note": "Ra"}


def characteristic(r: dict) -> dict | None:
    f = {"dimension": from_dimension, "gdt": from_gdt, "roughness": from_roughness}.get(r.get("kind"))
    c = f(r) if f else None
    if c is not None:
        c["source"] = "drawing"
        if r.get("view"):
            c["view"] = r["view"]
    return c


def number(records: list[dict], existing: dict[str, str]) -> dict[str, str]:
    """检验气泡号：source → 号。已有的号不变；新的按视图（视图按左到右）、在视图里从上到下、从左到右排，接着最大号编；
    记录里没有了的不再给（号不复用）。只给成为特性的记录编号。"""
    out = {s: n for s, n in existing.items() if any(r["source"] == s for r in records)}
    used = [int(n) for n in existing.values() if str(n).isdigit()]
    nxt = max(used, default=0) + 1
    views: dict[str, float] = {}
    for r in records:
        views[r.get("view") or ""] = min(views.get(r.get("view") or "", 1e18), float(r.get("x") or 0))
    new = [r for r in records if r["source"] not in out and characteristic(r) is not None]
    new.sort(key=lambda r: (views[r.get("view") or ""], r.get("view") or "", -float(r.get("y") or 0),
                            float(r.get("x") or 0), r["source"]))
    for r in new:
        out[r["source"]] = str(nxt)
        nxt += 1
    return out


def build(part: dict, records: list[dict], numbers: dict[str, str]) -> dict:
    """特性清单 JSON（wqo-characteristics/1），按气泡号排。"""
    chars = []
    for r in records:
        c = characteristic(r)
        if c is None or r["source"] not in numbers:
            continue
        chars.append({"no": numbers[r["source"]], **c})
    chars.sort(key=lambda c: (len(c["no"]), c["no"]))
    p = {k: v for k, v in part.items() if v not in (None, "")}
    return {"format": FORMAT, "part": p, "characteristics": chars}


def to_json(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1)


def to_qif(doc: dict) -> str:
    """QIF 3.0 的 Characteristics 部分（定义、名义、项三层，用 id 连）；QIF 没有的字段写成 wqo: AttributeStr。"""
    defs, noms, items = [], [], []
    n = 0
    for c in doc["characteristics"]:
        name = _QIF_KIND.get(c["kind"], "UserDefined")
        n += 1
        did, nid, iid = n * 10 + 1, n * 10 + 2, n * 10 + 3
        tol = ""
        if "upper_dev" in c:
            tol = (f"<Tolerance><MaxValue>{c['upper_dev']}</MaxValue><MinValue>{c['lower_dev']}</MinValue>"
                   f"<DefinedAsLimit>false</DefinedAsLimit></Tolerance>")
        elif "lsl" in c or "usl" in c:
            tol = (f"<Tolerance><MaxValue>{c.get('usl', '')}</MaxValue><MinValue>{c.get('lsl', '')}</MinValue>"
                   f"<DefinedAsLimit>true</DefinedAsLimit></Tolerance>")
        elif "tolerance" in c:
            tol = (f"<RoughnessAverage>{c['tolerance']}</RoughnessAverage>" if c["kind"] == "roughness"
                   else f"<ToleranceValue>{c['tolerance']}</ToleranceValue>")
        defs.append(f'<{name}CharacteristicDefinition id="{did}">{tol}</{name}CharacteristicDefinition>')
        target = f"<TargetValue>{c['nominal']}</TargetValue>" if "nominal" in c else ""
        noms.append(f'<{name}CharacteristicNominal id="{nid}"><CharacteristicDefinitionId>{did}'
                    f"</CharacteristicDefinitionId>{target}</{name}CharacteristicNominal>")
        attrs = []
        for k in ("fit", "unit", "datums", "zone", "view", "method", "note", "source"):
            if c.get(k) not in (None, "", []):
                v = ",".join(c[k]) if isinstance(c[k], list) else str(c[k])
                attrs.append(f'<AttributeStr name="wqo:{k}" value="{escape(v, {chr(34): "&quot;"})}"/>')
        a = f'<Attributes n="{len(attrs)}">{"".join(attrs)}</Attributes>' if attrs else ""
        items.append(f'<{name}CharacteristicItem id="{iid}">{a}<Name>{escape(c["no"])}</Name>'
                     f"<CharacteristicDesignator><Designator>{escape(c['no'])}</Designator>"
                     f"</CharacteristicDesignator><CharacteristicNominalId>{nid}</CharacteristicNominalId>"
                     f"</{name}CharacteristicItem>")
    p = doc.get("part") or {}
    version = f"<Version>{escape(str(p['drawing_rev']))}</Version>" if p.get("drawing_rev") else ""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<QIFDocument xmlns="http://qifstandards.org/xsd/qif3" versionQIF="3.0.0" idMax="'
            f'{n * 10 + 3}"><Header>{version}</Header><Characteristics>'
            f'<CharacteristicDefinitions n="{len(defs)}">{"".join(defs)}</CharacteristicDefinitions>'
            f'<CharacteristicNominals n="{len(noms)}">{"".join(noms)}</CharacteristicNominals>'
            f'<CharacteristicItems n="{len(items)}">{"".join(items)}</CharacteristicItems>'
            "</Characteristics></QIFDocument>\n")


COLORS = {"pass": (0.13, 0.55, 0.13), "fail": (0.85, 0.1, 0.1), "unknown": (0.85, 0.6, 0.0)}


def colour(judged: str | None):
    """检验结果 → 气泡颜色（RGB 0–1）；没有结果返回 None（不改色）。"""
    return COLORS.get(judged) if judged else None
