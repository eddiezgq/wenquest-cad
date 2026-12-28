"""工程图命令（细则 1.9：命令叫 SolidWorks 的名字，就要做 SolidWorks 那件事）。

标准三视图（SolidWorks Standard 3 View）：选零件（或不选、用文档里的零件），在当前图纸上一次放好
主视图、俯视图、左视图。国标用第一角画法（GB/T 14692-2008）：俯视图在主视图下方，左视图在主视图右方。
主视图方向取零件的“前视”（看向 +Y），不取 3D 窗口当前的角度；比例自动。
12-03 Eddie 本机实测：原来这个按钮接的是 FreeCAD 的“投影组”，只放一个视图、方向是 3D 窗口当时的等轴测。
"""

import os
import shutil

import FreeCAD
import FreeCADGui as Gui

from .i18n import tr

VIEW_TYPES = ("TechDraw::DrawPage", "TechDraw::DrawSVGTemplate", "TechDraw::DrawView")


def active_page():
    """当前窗口的图纸；不是图纸窗口就取当前文档里最后一张图纸。"""
    try:
        v = Gui.activeView()
        p = getattr(v, "getPage", None)
        if p:
            return p()
    except Exception:
        pass
    doc = FreeCAD.ActiveDocument
    if doc is None:
        return None
    pages = [o for o in doc.Objects if o.isDerivedFrom("TechDraw::DrawPage")]
    return pages[-1] if pages else None


def _is_drawing(o):
    return any(o.isDerivedFrom(t) for t in VIEW_TYPES)


def source_objects(doc):
    """选中的零件；没选就取文档里的实体（零件设计的实体 Body，没有就取最上层的有形状对象）。"""
    sel = [o for o in Gui.Selection.getSelection(doc.Name) if not _is_drawing(o) and hasattr(o, "Shape")]
    if sel:
        return sel
    asms = [o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject"]
    if asms:  # 装配体文档：整个装配出图（明细表、序号跟着它）
        return asms[:1]
    bodies = [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]
    if bodies:
        return bodies
    return [o for o in doc.Objects if hasattr(o, "Shape") and not _is_drawing(o) and not o.InList
            and not o.Shape.isNull()]


# GB/T 14690-1993 优先比例（原值、放大、缩小）
GB_SCALES = [10.0, 5.0, 2.0, 1.0, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01]
SPACING = 30.0  # 三视图之间的距离（mm，图纸上）
FILL = 0.55  # 三视图（含间距）最多占图框宽、高的这个比例


def gb_scale(objs, w, h):
    """选一个国标优先比例，让主、俯、左三视图（第一角）合起来占图纸一半左右。算不出来返回 None。"""
    try:
        bb = objs[0].Shape.BoundBox
        for o in objs[1:]:
            bb.add(o.Shape.BoundBox)
    except Exception:
        return None
    lx, ly, lz = bb.XLength, bb.YLength, bb.ZLength
    if max(lx, ly, lz) <= 0:
        return None
    for s in GB_SCALES:  # 主视宽 lx、左视宽 ly 并排；主视高 lz、俯视高 ly 上下
        if s * (lx + ly) + SPACING <= FILL * w and s * (lz + ly) + SPACING <= FILL * h:
            return s
    return GB_SCALES[-1]


def standard_3_view(page=None, objs=None):
    """放标准三视图（第一角：主、俯、左）。返回投影组；放不了返回 None。"""
    page = page or active_page()
    if page is None:
        return None
    doc = page.Document
    objs = objs or source_objects(doc)
    if not objs:
        return None
    try:
        w, h = float(page.Template.Width), float(page.Template.Height)
    except Exception:
        w, h = 420.0, 297.0
    grp = doc.addObject("TechDraw::DrawProjGroup", "ProjGroup")
    page.addView(grp)  # 放上图纸时 FreeCAD 把位置设成图纸中心，所以位置要在这之后设
    grp.X = w * 0.38  # 主视图在左上，俯视图在下、左视图在右，标题栏在右下角
    grp.Y = h * 0.62
    grp.Source = objs
    grp.ProjectionType = "First angle"
    s = gb_scale(objs, w, h)
    if s:
        grp.ScaleType = "Custom"
        grp.Scale = s
    else:
        grp.ScaleType = "Automatic"
    for prop in ("spacingX", "spacingY"):  # 视图之间留出标尺寸的地方
        if prop in grp.PropertiesList:
            setattr(grp, prop, SPACING)
    front = grp.addProjection("Front")
    front = doc.getObject(front) if isinstance(front, str) else front
    front.Direction = FreeCAD.Vector(0, -1, 0)
    front.XDirection = FreeCAD.Vector(1, 0, 0)
    grp.addProjection("Top")
    grp.addProjection("Left")
    from . import drawviews, gbsheets

    if "ThirdAngle" in gbsheets._base(page):               # 选了第三角的 ISO 图纸：俯视图在上、右视图在右
        grp.Y = h * 0.42
        drawviews.set_projection(page, "Third angle")
    doc.recompute()
    autofill_title_block(page)
    doc.recompute()
    try:
        from . import cosmetic

        cosmetic.annotate_page(page)  # 零件里的装饰螺纹线自动画上（细则-对标SW-4 第 6 步）
    except Exception as e:
        FreeCAD.Console.PrintWarning("WenQuest: cosmetic threads not drawn: {}\n".format(e))
    _refresh_page(page)
    return grp


def _refresh_page(page):
    """FreeCAD 1.1 新建的投影组在图纸窗口里画在原点（左下角外面），属性里的位置是对的；
    把图纸窗口重开一次就按属性画（12-03 Eddie 本机实测，FreeCAD 自己的“投影组”命令也一样）。"""
    try:
        vo = page.ViewObject
        if vo is not None and vo.Visibility:
            vo.hide()
            vo.show()
    except Exception:
        pass


class Standard3View:
    def GetResources(self):
        return {"MenuText": tr("标准三视图", "Standard 3 View"),
                "ToolTip": tr("在当前图纸上放主视图、俯视图、左视图（国标第一角画法）；先选零件，不选就用文档里的零件",
                              "Front, top and left views on the current sheet (first-angle, GB); select the part first, "
                              "or the document's part is used"),
                "Pixmap": "actions/TechDraw_ProjectionGroup"}

    def IsActive(self):
        return active_page() is not None

    def Activated(self):
        grp = standard_3_view()
        if grp is None:
            FreeCAD.Console.PrintWarning(tr("标准三视图：没有找到图纸或零件\n", "Standard 3 View: no sheet or part found\n"))
        return grp


# ---------------------------------------------------------------- 标题栏自动填（细则-对标SW-2 第 1 步，对标表 6.10）
AUTO_PROP = "WQAutoFill"  # 图纸上记着上次自动填的值：格子里还是这个值（或空着）才更新，用户手填的不动
NUMBER_PROPS = ("DrawingNumber", "PartNumber", "图号")


def page_source(page):
    """图纸上第一个零件视图的源零件。"""
    for v in page.Views:
        src = getattr(v, "Source", None)
        if src:
            return src[0]
    return None


def material_of(obj):
    """(材料名, 密度 kg/mm³)；没设材料（FreeCAD 的 Default）返回 (None, None)：不估。"""
    m = getattr(obj, "ShapeMaterial", None)
    if m is None or not m.Name or m.Name == "Default":
        return None, None
    try:
        d = m.PhysicalProperties.get("Density")
        rho = FreeCAD.Units.Quantity(d).getValueAs("kg/mm^3").Value if d else None  # 材料里没写密度：不算重量
    except Exception:
        rho = None
    return m.Name, rho


def scale_text(s):
    if s >= 1:
        return "{:g} : 1".format(round(s, 4))
    return "1 : {:g}".format(round(1.0 / s, 4))


def title_values(page):
    """要自动填的字段 → 值；算不出来的不给（不填空值、不估）。"""
    src = page_source(page)
    if src is None:
        return {}
    doc = page.Document
    out = {}
    name = doc.Label if src.Label in ("Body", "实体", "Assembly", "装配体", "装配") else src.Label
    from . import custprops

    cp = custprops.get(src)                     # 自定义属性（细则-对标SW-16，4.4）优先
    out["title"] = cp.get("Description", name)
    for p in NUMBER_PROPS:
        v = getattr(src, p, None)
        if isinstance(v, str) and v.strip():
            out["drawing_number"] = v.strip()
            break
    if "PartNumber" in cp:
        out["drawing_number"] = cp["PartNumber"]
    out["document_type"] = "Assembly drawing" if "Assembly" in src.TypeId else "Part drawing"   # 只有 ISO 标题栏有这一格
    if "DrawnBy" in cp:
        out["designer"] = cp["DrawnBy"]
    mat, rho = material_of(src)
    if mat:
        from . import gbmaterials

        out["material"] = gbmaterials.with_standard(mat)      # 牌号后面写标准号：45  GB/T 699-2015
        try:
            vol = src.Shape.Volume  # mm³
        except Exception:
            vol = None
        if rho and vol and vol > 0:
            out["weight"] = "{:.4g}".format(vol * rho)  # kg
    views = [v for v in page.Views if getattr(v, "Source", None)]
    if views:
        out["scale"] = scale_text(float(views[0].Scale))
    out.update({k: v for k, v in pdm_values(doc).items() if k not in out})
    return out


def pdm_values(doc):
    """文档在 PDM 库里：数据卡、修订版给标题栏（细则-对标SW-10）。不在库里返回空。"""
    fn = getattr(doc, "FileName", "")
    if not fn:
        return {}
    try:
        from . import pdm

        root = pdm.find_vault(fn)
        if not root:
            return {}
        v = pdm.Vault(root)
        return v.title_values(fn) if v.has(fn) else {}
    except Exception:
        return {}


def autofill_title_block(page):
    """把零件的名称、图号、材料、重量、比例填进标题栏（国标、ISO 都行）。返回改了的字段。"""
    import json

    tmpl = getattr(page, "Template", None)
    if tmpl is None or not hasattr(tmpl, "EditableTexts"):
        return []
    vals = title_values(page)
    if not vals:
        return []
    et = dict(tmpl.EditableTexts)
    if AUTO_PROP not in page.PropertiesList:
        page.addProperty("App::PropertyString", AUTO_PROP, "WenQuest", "问渠自动填进标题栏的值（JSON）")
        page.setPropertyStatus(AUTO_PROP, ["Hidden"])
    before = page.getPropertyByName(AUTO_PROP) or "{}"
    try:
        last = json.loads(before)
    except ValueError:
        last = {}
    changed = []
    for f, v in vals.items():
        if f not in et:
            continue
        cur = et[f].strip()
        # FreeCAD 自己把图名填成文档名、把比例填成图纸比例：这两种也算“没人动过”
        mine = (not cur or cur == last.get(f, "").strip()
                or (f == "title" and cur == page.Document.Label)
                or (f == "scale" and cur == scale_text(float(page.Scale))))
        if not mine:
            continue  # 用户手填的不动
        if cur != v:
            et[f] = v
            changed.append(f)
        last[f] = v
    if changed:
        tmpl.EditableTexts = et
    after = json.dumps(last, ensure_ascii=False, sort_keys=True)
    if after != before:  # 没变就不写，免得文档白白标成“已修改”
        setattr(page, AUTO_PROP, after)
    fit_title(page)
    return changed


TITLE_MIN = 2.5                                         # 标题栏名称最小字高（mm）
_fitted = {}


def fit_title(page):
    """零件名称太长：缩小字，不超出标题栏的格子（只改这张图里嵌的图框，模板文件不动）。返回字高；不用动的返回 None。"""
    import re
    import tempfile

    from . import gbsheets, isosheets

    tmpl = page.Template
    base = gbsheets._base(page)
    room = gbsheets.RIGHT_W - 2.0 if base.startswith("GB_") else isosheets.TITLE_W - 3.0 if base.startswith("ISO_") else None
    text = dict(tmpl.EditableTexts).get("title", "").strip()
    key, now = (page.Document.Name, page.Name), (tmpl.Template, text)
    if room is None or _fitted.get(key) == now:
        return None
    _fitted[key] = now
    try:
        with open(tmpl.PageResult, encoding="utf-8") as f:
            svg = f.read()
        with open(tmpl.Template, encoding="utf-8") as f:
            full = float(re.search(_TITLE, f.read()).group(2))
    except (OSError, AttributeError):                     # 别人的模板、模板文件不在这台电脑上：不动
        return None
    ems = sum(1.0 if ord(c) > 0x2E80 else 0.56 for c in text)
    size = max(TITLE_MIN, min(full, int(room / ems * 10) / 10.0)) if ems else full
    m = re.search(_TITLE, svg)
    if m is None or abs(float(m.group(2)) - size) < 1e-6:
        return None
    folder = tempfile.mkdtemp()
    out = os.path.join(folder, base)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(svg[:m.start(2)] + "{:g}".format(size) + svg[m.end(2):])
    tmpl.PageResult = out
    shutil.rmtree(folder, ignore_errors=True)
    tmpl.touch()
    return size


_TITLE = r'(<text id="title"[^>]*?font-size:)([0-9.]+)(?=px)'
