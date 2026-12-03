"""第二轮（细则-对标SW-2）：工程图。"""

import pytest

from fcutil import close_all, new_doc, pump, rect_sketch

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _block(doc, w=40.0, h=20.0, length=10.0):
    body, sk = rect_sketch(doc, w, h)
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = length
    doc.recompute()
    return body


def _material(name):
    import Materials

    mm = Materials.MaterialManager()
    for uuid, m in mm.Materials.items():
        if m.Name == name:
            return mm.getMaterial(uuid)
    raise LookupError(name)


def test_title_block_fills_name_material_weight_and_scale():
    """6.10：放标准三视图后标题栏自动填图名、材料、重量（体积 × 密度）、比例；没设材料就不填重量。"""
    from wenquest import drawing, newdoc

    doc = new_doc("Bracket")
    body = _block(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(0.5)
    et = page.Template.EditableTexts
    assert et["title"] == "Bracket"
    assert not et["weight"].strip() and not et["material"].strip()  # FreeCAD 缺省材料（Default）：不填、不估
    body.ShapeMaterial = _material("Steel-C15")
    doc.recompute()
    drawing.autofill_title_block(page)
    et = page.Template.EditableTexts
    assert et["material"] == "Steel-C15"
    assert et["weight"] == "0.0624"  # 手算：40×20×10 = 8000 mm³ × 7.8e-6 kg/mm³（材料库 Steel-C15）= 0.0624 kg
    assert et["scale"].replace(" ", "") in ("1:1", "1:2", "2:1", "1:5", "1:10") or ":" in et["scale"]


def test_title_block_keeps_what_the_user_typed():
    from wenquest import drawing, newdoc

    doc = new_doc("Shaft")
    body = _block(doc)
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    pump(0.3)
    et = dict(page.Template.EditableTexts)
    et["title"] = "传动轴"
    page.Template.EditableTexts = et
    body.ShapeMaterial = _material("MildSteel")  # 材料库里这个材料没写密度
    doc.recompute()
    drawing.autofill_title_block(page)
    assert page.Template.EditableTexts["title"] == "传动轴"  # 手填的不动
    assert page.Template.EditableTexts["material"] == "MildSteel"
    assert not page.Template.EditableTexts["weight"].strip()  # 没密度：不填重量、不估


def test_weight_follows_a_material_change():
    from wenquest import drawing, newdoc

    doc = new_doc("Plate")
    body = _block(doc)
    body.ShapeMaterial = _material("Steel-C15")
    doc.recompute()
    _d, page = newdoc.new_drawing(doc=doc)
    pump(0.3)
    drawing.standard_3_view(page)
    w1 = float(page.Template.EditableTexts["weight"])
    body.ShapeMaterial = _material("Aluminum-6061-T6")
    doc.recompute()
    drawing.autofill_title_block(page)
    w2 = float(page.Template.EditableTexts["weight"])
    assert page.Template.EditableTexts["material"] == "Aluminum-6061-T6"
    assert w2 < w1 * 0.5  # 铝约是钢的三分之一
