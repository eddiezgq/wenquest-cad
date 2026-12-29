"""图纸检查（细则-对标SW-33 甲14）：零件图能不能拿去加工、检验，缺什么列什么。

只看“有没有”，不判数值定得对不对：公差带、粗糙度取多少由设计的人按配合来定，软件不替人编。
- 材料：标题栏的材料空着；
- 尺寸公差：没有一个尺寸标了公差带或偏差（全靠未注公差）；
- 配合面：和别的零件配合的直径（同一个装配里别的零件有同样公称直径、方向相反的圆柱面）没标公差；
- 几何公差、基准：一个都没有；有公差框却没有它写的基准；
- 表面粗糙度：一个都没有，或者没写“其余”；
- 未注公差：技术要求里没写按哪个标准。
装配图不查零件的这几项。
"""

import json
import re

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
_CODE = re.compile(r"\d*w[A-Za-z]{1,2}\d{1,2}(?:\D|$)")


def has_tolerance(dim):
    if _CODE.search(dim.FormatSpec):
        return True
    return any(abs(float(getattr(dim, p, 0.0))) > 1e-9 for p in ("OverTolerance", "UnderTolerance"))


def _dims(page):
    return [o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension"]


def _gdt(page):
    """(公差框 [(项目, 基准们)], 基准字母)"""
    frames, letters = [], set()
    for o in page.Views:
        if "WQGeomTol" in o.PropertiesList:
            data = json.loads(o.WQGeomTol)["data"]
            if data[0] == "datum":
                letters.add(data[1])
            else:
                frames.append((data[0], [d for x in data[4] for d in x.split("-")]))
    return frames, letters


def cylinders(shape):
    """{(直径, 是不是孔)}"""
    out = set()
    for f in shape.Faces:
        s = f.Surface
        if s.TypeId != "Part::GeomCylinder":
            continue
        u0, u1, v0, v1 = f.ParameterRange
        um, vm = (u0 + u1) / 2, (v0 + v1) / 2
        r = f.valueAt(um, vm) - V(s.Center)
        ax = V(s.Axis)
        out.add((round(2 * s.Radius, 4), f.normalAt(um, vm).dot(r - ax * r.dot(ax)) < 0))
    return out


def mating(src):
    """和别的零件配合的直径：打开的装配体里用到这个零件的，看别的零件有没有同样公称直径、方向相反的圆柱面。"""
    from . import bom

    out = set()
    own = cylinders(src.Shape)
    for doc in FreeCAD.listDocuments().values():
        asm = bom.assembly_of(doc)
        if asm is None:
            continue
        parts = [p for _o, p in bom._instances(asm)]
        if not any(p == src for p in parts):
            continue
        for p in parts:
            if p != src and hasattr(p, "Shape") and not getattr(p, "WQStandardPart", ""):
                other = cylinders(p.Shape)
                out |= {d for d, hole in own if (d, not hole) in other}
    return out


def check(page):
    """返回 [(键, 说明)]，空的就是这几样都有。"""
    from . import drawing, roughness

    src = drawing.page_source(page)
    if src is None or "Assembly" in src.TypeId:
        return []
    out = []
    et = dict(getattr(page.Template, "EditableTexts", {}) or {})
    if not et:
        out.append(("frame", tr("没有图框和标题栏", "No sheet frame or title block")))
    if "material" in et and not et["material"].strip():
        out.append(("material", tr("没有材料：在“自定义属性”里选牌号，标题栏自动填", "No material: choose a grade in Custom Properties; the title block fills in")))
    dims = _dims(page)
    if not any(has_tolerance(d) for d in dims):
        out.append(("size", tr("没有一个尺寸标了公差：给起作用的尺寸（配合面、定位面、厚度）加公差带或偏差",
                               "No dimension carries a tolerance: add classes or limits to the functional ones (fits, locating faces, thickness)")))
    else:
        bare = {round(abs(float(d.getRawValue())), 4) for d in dims if not has_tolerance(d)}
        for d in sorted(mating(src) & bare):
            out.append(("fit", tr("Ø{:g} 和别的零件配合，没标公差带", "Ø{:g} fits another part but has no tolerance class").format(d)))
    frames, letters = _gdt(page)
    if not frames:
        out.append(("geo", tr("没有几何公差：孔组位置度、贴合面平行度、同轴度等，按装配要求标", "No geometric tolerances: add position, parallelism, coaxiality as the assembly needs")))
    lost = sorted({d for _k, ds in frames for d in ds} - letters)
    if lost:
        out.append(("datum", tr("公差框里写了基准 {}，图上没有这个基准符号", "Datum {} is used in a tolerance frame but not marked on the sheet").format("、".join(lost))))
    marks = [json.loads(getattr(o, roughness.PROP)) for o in page.Views if roughness.PROP in o.PropertiesList]
    if not [m for m in marks if m.get("edge") != roughness.REST]:
        out.append(("rough", tr("配合面、贴合面没标表面粗糙度", "No surface roughness on the mating faces")))
    if marks and roughness.rest_of(page) is None:
        out.append(("rest", tr("没写其余表面的粗糙度", "Roughness of all other surfaces is not given")))
    said = " ".join(t for o in page.Views if o.TypeId in ("TechDraw::DrawViewAnnotation", "TechDraw::DrawRichAnno", "TechDraw::DrawViewSymbol")
                    for t in (list(getattr(o, "Text", [])) if isinstance(getattr(o, "Text", ""), (list, tuple)) else [str(getattr(o, "AnnoText", ""))]))
    if not re.search(r"GB/T 1804|ISO 2768|GB/T 1184|ISO 22081|未注(?!倒角|圆角|铸造)", said):
        out.append(("general", tr("技术要求里没写未注公差按哪个标准", "The general tolerance standard is not stated")))
    return out


def show(page, found=None):
    """把缺的列出来（不挡着画图）。返回对话框；什么都不缺也说一声。"""
    import FreeCADGui as Gui

    try:
        from PySide import QtWidgets
    except ImportError:
        from PySide import QtGui as QtWidgets

    found = check(page) if found is None else found
    d = QtWidgets.QDialog(Gui.getMainWindow())
    d.setObjectName("WQ_DrawCheckDialog")
    d.setWindowTitle(tr("图纸检查", "Drawing Check"))
    lay = QtWidgets.QVBoxLayout(d)
    head = QtWidgets.QLabel(tr("这张图还缺 {} 样，补齐才能拿去加工、检验：", "{} things are missing before this drawing can be used for manufacture:").format(len(found))
                            if found else tr("材料、公差、粗糙度、未注公差都有。数值定得对不对，请设计的人核对。",
                                             "Material, tolerances, roughness and general tolerances are all stated. Check that the values are right."))
    head.setWordWrap(True)
    lay.addWidget(head)
    if found:
        lw = QtWidgets.QListWidget()
        lw.setWordWrap(True)
        lw.addItems(["{}. {}".format(i, t) for i, (_k, t) in enumerate(found, 1)])
        lay.addWidget(lw)
    bb = QtWidgets.QDialogButtonBox()
    b = bb.addButton(tr("知道了", "Close"), QtWidgets.QDialogButtonBox.AcceptRole)
    b.clicked.connect(d.accept)
    lay.addWidget(bb)
    d.resize(520, 260 if found else 120)
    d.show()
    return d


class DrawCheckCommand:
    def GetResources(self):
        return {"MenuText": tr("图纸检查", "Drawing Check"),
                "ToolTip": tr("看这张零件图缺不缺材料、尺寸公差、几何公差、粗糙度、未注公差，缺哪样列哪样",
                              "List what the part drawing still lacks: material, size and geometric tolerances, roughness, general tolerances"),
                "Pixmap": "Part_CheckGeometry"}

    def IsActive(self):
        from . import drawing

        return drawing.active_page() is not None

    def Activated(self):
        from . import drawing

        return show(drawing.active_page())
