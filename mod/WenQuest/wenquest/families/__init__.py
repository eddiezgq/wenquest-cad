"""企业零件库（docs/细则-企业零件库-气管插管.md；STEP 系列见 docs/细则-企业零件库-STEP零件.md）。

问渠 CAD 只带参数化生成器；企业自己的尺寸表放在用户电脑上的企业库文件夹里，仓库里不放任何企业数据。

企业库文件夹：环境变量 WQ_ENTERPRISE_LIB，或 <用户数据目录>/WenQuest/企业零件库/。每个系列一个子文件夹：
    family.yaml   系列名、生成器、各列单位与含义、整个系列共用的参数、数据来源
    sizes.csv     每个规格一行（列名见生成器的 COLUMNS）；不带尺寸表的生成器（step）不要这个文件，零件写在 family.yaml 的 items 里
    parts/*.step  可选：企业自己的接头、阀等，替换生成器按公开标准建的件
    cache/        生成结果缓存（问渠自己写）

规矩：生成器要的列或参数缺一个就不生成（FamilyError 写明缺什么）；缺的值不猜、不补默认值。
本模块导入时不需要 FreeCAD（读表、查列可以在纯 Python 里测）。
"""

import csv
import hashlib
import io
import json
import os

from ..i18n import tr

GENERATORS = ("ett", "step")  # 生成器模块名（wenquest/families/<名>.py）
CHECK_OVERLAP_MM3 = 0.05  # 零件之间公共体积超过这个算干涉


class FamilyError(Exception):
    pass


def lib_dir():
    d = os.environ.get("WQ_ENTERPRISE_LIB")
    if d:
        return d
    import FreeCAD

    return os.path.join(FreeCAD.getUserAppDataDir(), "WenQuest", "企业零件库")


def generator(name):
    if name not in GENERATORS:
        raise FamilyError(tr("没有这个生成器：{}（现有：{}）", "No such generator: {} (available: {})").format(name, tr("、", ", ").join(GENERATORS)))
    import importlib

    return importlib.import_module(__name__ + "." + name)


def _num(text, where):
    t = (text or "").strip()
    if t == "":
        raise FamilyError(tr("{} 是空的（缺的值不猜，请补上）", "{} is empty (missing values are not guessed; please fill it in)").format(where))
    try:
        return float(t)
    except ValueError:
        raise FamilyError(tr("{} 不是数字：{!r}", "{} is not a number: {!r}").format(where, t))


class Family:
    """一个系列：meta（family.yaml）+ rows（sizes.csv，每行 {列: 数}）。"""

    def __init__(self, folder, meta, rows, gen):
        self.folder, self.meta, self.rows, self.gen = folder, meta, rows, gen
        self.key = os.path.basename(os.path.normpath(folder))

    @property
    def name(self):
        return self.meta.get("name", {}).get("zh") or self.key

    @property
    def name_en(self):
        return self.meta.get("name", {}).get("en") or self.key

    @property
    def params(self):
        return self.meta.get("params") or {}

    def sizes(self):
        """规格名，跟界面语言走：STEP 系列的零件名有中英两个（row() 两个都认）"""
        from ..i18n import tr

        return [tr(_fmt(r["size"]), _fmt(r.get("name_en") or r["size"])) for r in self.rows]

    def row(self, size):
        for r in self.rows:
            if _fmt(r["size"]) == _fmt(size) or size in r.get("aliases", ()):
                return r
        raise FamilyError(tr("{} 里没有规格 {}", "{} has no size {}").format(self.name, size))

    def variants(self):
        return list(self.gen.VARIANTS)

    def part_file(self, key):
        """企业自己的替换件（parts/<key>.step），没有就是 None。"""
        p = os.path.join(self.folder, "parts", key + ".step")
        return p if os.path.isfile(p) else None


def _fmt(v):
    """规格名：数字统一写法（7.50 → 7.5）；文字（STEP 系列的零件名）原样。"""
    try:
        return "{:g}".format(float(v))
    except (TypeError, ValueError):
        return str(v)


def parse(folder, meta, csv_text):
    """从已读入的 family.yaml（dict）和 sizes.csv（文本）建系列；列、参数缺了报 FamilyError。"""
    if not isinstance(meta, dict) or "generator" not in meta:
        raise FamilyError(tr("family.yaml 里要写 generator（生成器名）", "family.yaml must have generator (the generator name)"))
    gen = generator(meta["generator"])
    params = meta.get("params") or {}
    missing = [k for k in gen.PARAMS if k not in params]
    if missing:
        raise FamilyError(tr("family.yaml 的 params 缺：{}", "params in family.yaml is missing: {}").format(tr("、", ", ").join(missing)))
    if not getattr(gen, "TABLE", True):  # 不带尺寸表：零件清单在 family.yaml 里
        fam = Family(folder, meta, gen.rows(folder, meta), gen)
        gen.validate(fam)
        return fam
    reader = csv.DictReader(io.StringIO(csv_text))
    cols = [c.strip() for c in (reader.fieldnames or [])]
    lack = [c for c in gen.COLUMNS if c not in cols]
    if lack:
        raise FamilyError(tr("sizes.csv 缺列：{}", "sizes.csv is missing columns: {}").format(tr("、", ", ").join(lack)))
    rows = []
    for i, raw in enumerate(reader, start=2):
        raw = {(k or "").strip(): v for k, v in raw.items()}
        if not any((v or "").strip() for v in raw.values()):
            continue
        rows.append({c: _num(raw.get(c), tr("sizes.csv 第 {} 行的 {}", "sizes.csv row {}, {}").format(i, c)) for c in gen.COLUMNS})
    if not rows:
        raise FamilyError(tr("sizes.csv 里没有规格", "sizes.csv has no sizes"))
    fam = Family(folder, meta, rows, gen)
    gen.validate(fam)
    return fam


def load(folder):
    import yaml

    with open(os.path.join(folder, "family.yaml"), encoding="utf-8") as f:
        meta = yaml.safe_load(f)
    p = os.path.join(folder, "sizes.csv")
    text = None
    if os.path.isfile(p):
        with open(p, encoding="utf-8-sig") as f:
            text = f.read()
    elif isinstance(meta, dict) and meta.get("generator") in GENERATORS and getattr(generator(meta["generator"]), "TABLE", True):
        raise FamilyError(tr("缺 sizes.csv", "sizes.csv is missing"))
    return parse(folder, meta, text)


def families(base=None):
    """企业库里能用的系列 [(Family 或 None, 文件夹, 错误)]；有错的系列也列出来，界面上显示原因。"""
    base = base or lib_dir()
    out = []
    if not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base)):
        d = os.path.join(base, name)
        if not os.path.isfile(os.path.join(d, "family.yaml")):
            continue
        try:
            out.append((load(d), d, None))
        except Exception as e:  # 一个系列坏了不影响别的
            out.append((None, d, str(e)))
    return out


# ---------------------------------------------------------------- 生成、缓存、校验（要 FreeCAD）
def cache_key(fam, size, variant):
    stamp = getattr(fam.gen, "stamp", None)
    blob = json.dumps({"row": fam.row(size), "params": fam.params, "variant": variant,
                       "files": stamp(fam, fam.row(size)) if stamp else None,
                       "gen": fam.meta["generator"], "version": fam.gen.VERSION,
                       "parts": sorted(os.listdir(os.path.join(fam.folder, "parts")))
                       if os.path.isdir(os.path.join(fam.folder, "parts")) else []},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def check(parts, single=True, overlaps=True, fits=None, strict=True):
    """零件有效、互不干涉。返回 {"valid": {名: bool}, "overlaps": {"A-B": mm³}, "fits": {...}, "ok": bool}。
    single=False：一个零件可以有多个实体（模具装配）；overlaps=False：不查干涉；
    fits={"A-B": (允许 mm³, 原因)}：设计过盈，不超过允许值就不算干涉，记进 fits；
    strict=False：只查拓扑有效（isValid），不做布尔自检——企业现成 STEP 常有 C0 棱边等布尔自检报的问题，
    但实体本身完好、能算体积和干涉。"""
    valid = {}
    for k, s in parts.items():
        try:
            if single and strict:
                s.check(True)
                valid[k] = len(s.Solids) == 1
            elif single:
                valid[k] = len(s.Solids) == 1 and s.isValid()
            else:  # 装配体（模具）：逐个实体查，整个复合体的 check 会把贴合面当错
                valid[k] = len(s.Solids) >= 1 and all(x.isValid() for x in s.Solids)
        except Exception:
            valid[k] = False
    over, fitted = {}, {}
    fits = fits or {}
    names = list(parts) if overlaps else []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if parts[a].distToShape(parts[b])[0] > 1e-3:
                continue
            try:  # 两个方向各算一次取小的：OCC 偶尔把薄壳的一圈错判成“在里面”，只在一个方向上出现
                v = min(parts[a].common(parts[b]).Volume, parts[b].common(parts[a]).Volume)
            except Exception:
                v = float("inf")
            if v > CHECK_OVERLAP_MM3:
                pair = next((p for p in ("{}-{}".format(a, b), "{}-{}".format(b, a)) if p in fits), None)
                if pair and v <= fits[pair][0]:
                    fitted[pair] = {"mm3": round(v, 3), "allow_mm3": fits[pair][0], "why": fits[pair][1]}
                else:
                    over["{}-{}".format(a, b)] = round(v, 3)
    return {"valid": valid, "overlaps": over, "fits": fitted, "ok": all(valid.values()) and not over}


def build(fam, size, variant, use_cache=True):
    """生成一个规格：({零件名: Shape}, meta)。meta 里有 check（校验结果）。缓存在企业库 cache/ 里。"""
    import Part

    key = cache_key(fam, size, variant)
    row = fam.row(size)
    cdir = os.path.join(fam.folder, "cache", "{}_{}_{}".format(row.get("key") or _fmt(size), variant, key))  # 文件夹名用英文键
    mpath = os.path.join(cdir, "meta.json")
    if use_cache and os.path.isfile(mpath):
        with open(mpath, encoding="utf-8") as f:
            meta = json.load(f)
        parts = {}
        for k in meta["parts"]:
            s = Part.Shape()
            s.read(os.path.join(cdir, k + ".brep"))
            parts[k] = s
        meta["from_cache"] = True
        return parts, meta
    parts, meta = fam.gen.build(fam, fam.row(size), variant)
    meta["check"] = check(parts, **meta.pop("check_opts", {}))
    meta["parts"] = list(parts)
    meta["cache_key"] = key
    if meta["check"]["ok"]:
        try:
            os.makedirs(cdir, exist_ok=True)
            for k, s in parts.items():
                s.exportBrep(os.path.join(cdir, k + ".brep"))
            with open(mpath, "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=1)
        except (OSError, UnicodeError):
            pass  # 缓存写不进去不影响插入
    meta["from_cache"] = False
    return parts, meta


def label(fam, size, variant):
    if hasattr(fam.gen, "label"):
        return fam.gen.label(fam, fam.row(size), variant)
    return "{} {} {}".format(fam.name, _fmt(size), fam.gen.VARIANTS[variant][0])


def insert(doc, fam, size, variant, placement=None, container=None):
    """插入一个规格：一个 App::Part 装着各零件（带渲染外观），校验不过不插入（抛 FamilyError）。"""
    import FreeCAD

    from .. import render as R

    parts, meta = build(fam, size, variant)
    if not meta["check"]["ok"]:
        c = meta["check"]
        bad = [k for k, v in c["valid"].items() if not v]
        raise FamilyError(tr("校验没过，不插入：无效零件 {}；干涉 {}", "Check failed, not inserted: invalid parts {}; interference {}").format(bad or tr("无", "none"), c["overlaps"] or tr("无", "none")))
    grp = doc.addObject("App::Part", "Family_" + fam.key)
    grp.Label = label(fam, size, variant)
    if container is not None:
        container.addObject(grp)
    for k, s in parts.items():
        o = doc.addObject("Part::Feature", k)
        o.Shape = s
        grp.addObject(o)
        look = (meta.get("looks") or {}).get(k) or fam.gen.LOOKS.get(k)
        if look:
            R.set_appearance(o, look[0], look[1])
    for prop, val, tip in (("WQStandardPart", label(fam, size, variant), "标准件"),
                           ("WQFamily", fam.key, "企业零件库系列"),
                           ("WQCheck", json.dumps({k: v for k, v in meta.items() if k != "parts"},
                                                  ensure_ascii=False), "生成与校验记录")):
        grp.addProperty("App::PropertyString", prop, "WenQuest", tip)
        setattr(grp, prop, val)
        grp.setEditorMode(prop, 1)
    if placement is not None:
        grp.Placement = placement
    doc.recompute()
    FreeCAD.Console.PrintMessage(tr("企业零件库：{}（{}）\n", "Company parts library: {} ({})\n").format(grp.Label, tr("缓存", "from cache") if meta["from_cache"] else tr("新生成", "newly made")))
    return grp
