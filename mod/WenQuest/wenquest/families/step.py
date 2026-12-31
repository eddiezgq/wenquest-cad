"""STEP 系列：企业现成的产品、模具模型（docs/细则-企业零件库-STEP零件.md）。

family.yaml 例：
    name: {zh: 某某过滤罐, en: Some Canister}
    generator: step
    items:
      - key: canister
        name: {zh: 整罐, en: Canister}
        kind: product                      # product 产品 / mold 模具
        files:
          - {file: parts/body.step, part: Body, look: [plastic_glossy, [0.93, 0.92, 0.88]]}
          - {file: parts/cap.step, part: Cap}
        fits:                              # 可选：设计过盈（不算干涉）
          - {pair: Body-Cap, allow_mm3: 40, why: 卡扣过盈}
        mass_g: 64.6                       # 可选
        note: 以 2023 年模具为准           # 可选
本文件不带任何企业数据。
"""

import os

from ..i18n import tr

VERSION = 1
TABLE = False                      # 没有 sizes.csv
COLUMNS = ()
PARAMS = ()
VARIANTS = {"whole": ("整件", "Whole")}
LOOKS = {}
KINDS = ("product", "mold")


def _err(msg):
    from . import FamilyError

    return FamilyError(msg)


def rows(folder, meta):
    items = meta.get("items")
    if not isinstance(items, list) or not items:
        raise _err(tr("family.yaml 里没有 items（零件清单）", "family.yaml has no items (the list of parts)"))
    out, seen = [], set()
    for i, it in enumerate(items, start=1):
        where = tr("items 第 {} 项", "item {} in items").format(i)
        if not isinstance(it, dict):
            raise _err(where + tr(" 不是一组键值", " is not a set of keys and values"))
        key = str(it.get("key") or "").strip()
        nm = it.get("name") or {}
        zh = str(nm.get("zh") or "").strip() if isinstance(nm, dict) else ""
        en = str(nm.get("en") or "").strip() if isinstance(nm, dict) else ""
        if not key:
            raise _err(where + tr(" 缺 key", " has no key"))
        if not zh:
            raise _err(tr("{}（{}）缺 name.zh", "{} ({}) has no name.zh").format(where, key))
        if key in seen:
            raise _err(tr("key 重复：{}", "Duplicate key: {}").format(key))
        seen.add(key)
        kind = it.get("kind", "product")
        if kind not in KINDS:
            raise _err(tr("{}（{}）的 kind 只能是 product 或 mold，写的是 {!r}", "kind of {} ({}) must be product or mold, not {!r}").format(where, key, kind))
        files = it.get("files")
        if not isinstance(files, list) or not files:
            raise _err(tr("{}（{}）缺 files", "{} ({}) has no files").format(where, key))
        fl = []
        for j, f in enumerate(files, start=1):
            if not isinstance(f, dict) or not f.get("file"):
                raise _err(tr("{}（{}）files 第 {} 个缺 file", "{} ({}): entry {} in files has no file").format(where, key, j))
            path = os.path.normpath(os.path.join(folder, str(f["file"])))
            if not os.path.isfile(path):
                raise _err(tr("{}（{}）的文件不在：{}", "{} ({}): file not found: {}").format(where, key, f["file"]))
            part = str(f.get("part") or os.path.splitext(os.path.basename(path))[0])
            look = f.get("look")
            fl.append({"file": str(f["file"]), "part": part, "look": list(look) if look else None})
        parts = [f["part"] for f in fl]
        if len(set(parts)) != len(parts):
            raise _err(tr("{}（{}）零件名重复", "{} ({}) has two parts with the same name").format(where, key))
        fits = {}
        for ft in it.get("fits") or []:
            pair, allow = str(ft.get("pair") or ""), ft.get("allow_mm3")
            a, _, b = pair.partition("-")
            if a not in parts or b not in parts or allow is None:
                raise _err(tr("{}（{}）的 fits 要写 pair（零件A-零件B，名字在 files 里）和 allow_mm3", "fits of {} ({}) needs pair (partA-partB, names as in files) and allow_mm3").format(where, key))
            fits[pair] = [float(allow), str(ft.get("why") or "")]
        out.append({"size": zh, "key": key, "name_en": en or zh, "aliases": [key, en] if en else [key],
                    "kind": kind, "files": fl, "fits": fits,
                    "mass_g": it.get("mass_g"), "note": it.get("note")})
    return out


def validate(fam):
    return None


def stamp(fam, row):
    """文件改了缓存就作废：大小 + 修改时间。"""
    out = []
    for f in row["files"]:
        p = os.path.join(fam.folder, f["file"])
        st = os.stat(p)
        out.append([f["file"], st.st_size, int(st.st_mtime)])
    return out


def label(fam, row, variant):
    return tr("{} · {}".format(fam.name, row["size"]), "{} · {}".format(fam.name_en, row["name_en"]))


def build(fam, row, variant):
    import Part

    parts, looks = {}, {}
    for f in row["files"]:
        s = Part.Shape()
        s.read(os.path.join(fam.folder, f["file"]))
        parts[f["part"]] = s
        if f["look"]:
            looks[f["part"]] = [f["look"][0], tuple(f["look"][1]) if len(f["look"]) > 1 and f["look"][1] else None]
    mold = row["kind"] == "mold"
    meta = {"kind": row["kind"], "looks": looks, "mass_g": row.get("mass_g"), "note": row.get("note"),
            "check_opts": {"single": not mold, "strict": False, "overlaps": not mold and len(parts) > 1,
                           "fits": {k: tuple(v) for k, v in row["fits"].items()}}}
    return parts, meta
