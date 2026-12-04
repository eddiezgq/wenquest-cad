"""第四轮（细则-对标SW-4）：零件补缺、配置、质量属性。"""

import math

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _material(name):
    import Materials

    mm = Materials.MaterialManager()
    for uuid, m in mm.Materials.items():
        if m.Name == name:
            return mm.getMaterial(uuid)
    raise LookupError(name)


def _box_body(doc, size=(100.0, 50.0, 20.0), name="Body"):
    """零件设计实体：一个 size 的长方体（加法长方体特征）。"""
    body = doc.addObject("PartDesign::Body", name)
    box = body.newObject("PartDesign::AdditiveBox", "Box")
    box.Length, box.Width, box.Height = size
    doc.recompute()
    return body


# ---------------------------------------------------------------- 4.5 质量属性
RHO_C15 = 7.8e-3  # g/mm³：FreeCAD 材料库 Steel-C15 写的是 7800 kg/m³


def test_mass_properties_of_steel_block():
    """4.5：100×50×20 的 C15 钢块，密度 7.8 g/cm³：质量 780 g，质心 (50, 25, 10)，
    质心处 Ixx = m(b² + c²)/12 = 188500、Iyy = 676000、Izz = 812500 g·mm²，不是主轴方向的积为 0。"""
    from wenquest import massprops

    doc = new_doc("Mass")
    body = _box_body(doc)
    body.ShapeMaterial = _material("Steel-C15")
    doc.recompute()
    res = massprops.compute(massprops.bodies_of_document(doc))
    m = 100 * 50 * 20 * RHO_C15
    assert abs(res["volume"] - 100000.0) < 1e-6
    assert abs(res["area"] - 16000.0) < 1e-6
    assert abs(res["mass"] - m) < 1e-9 and abs(m - 780.0) < 1e-9
    c = res["com"]
    assert max(abs(c.x - 50), abs(c.y - 25), abs(c.z - 10)) < 1e-9
    I = res["I_com"]
    assert abs(I[0][0] - m * (50 ** 2 + 20 ** 2) / 12) < 1e-6 and abs(I[0][0] - 188500.0) < 1e-6
    assert abs(I[1][1] - 676000.0) < 1e-6 and abs(I[2][2] - 812500.0) < 1e-6
    assert max(abs(I[0][1]), abs(I[0][2]), abs(I[1][2])) < 1e-6
    # 原点处：平行轴定理，Ixx_o = Ixx + m(yc² + zc²)，Ixy_o = −m·xc·yc
    O = res["I_origin"]
    assert abs(O[0][0] - (188500.0 + m * (25 ** 2 + 10 ** 2))) < 1e-6
    assert abs(O[0][1] - (-m * 50 * 25)) < 1e-6
    assert [round(x, 6) for x in res["moments"]] == [188500.0, 676000.0, 812500.0]
    ax = res["axes"]
    assert abs(abs(ax[0].x) - 1) < 1e-9 and abs(abs(ax[2].z) - 1) < 1e-9
    txt = massprops.report(res, "kg-m")
    assert "0.780 kg" in txt


def test_mass_properties_unknown_without_material():
    """没设材料：质量、惯量是“未知”，不当 0；体积、表面积照算。"""
    from wenquest import massprops

    doc = new_doc("NoMat")
    _box_body(doc)
    res = massprops.compute(massprops.bodies_of_document(doc))
    assert res["mass"] is None and res["I_com"] is None and res["unknown"] == ["Body"]
    assert abs(res["volume"] - 100000.0) < 1e-6
    txt = massprops.report(res)
    assert "未知" in txt or "unknown" in txt


def test_mass_properties_of_assembly_parallel_axis():
    """装配：两个 C15 钢块叠起来（第二个在 z = 20）：总质量 1560 g，总质心 (50, 25, 20)；
    质心处 Ixx = 2 × (188500 + 780 × 10²) = 533000、Iyy = 2 × (676000 + 78000) = 1508000、Izz = 1625000。"""
    import FreeCAD

    from wenquest import massprops

    doc = new_doc("MassAsm")
    body = _box_body(doc)
    body.ShapeMaterial = _material("Steel-C15")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    for i, z in enumerate((0.0, 20.0)):
        link = asm.newObject("App::Link", "Block{}".format(i + 1))
        link.LinkedObject = body
        link.Placement.Base = FreeCAD.Vector(0, 0, z)
    body.Visibility = False
    doc.recompute()
    res = massprops.compute(massprops.bodies_of_document(doc))
    assert [p["label"] for p in res["parts"]] == ["Block1", "Block2"]
    assert abs(res["mass"] - 1560.0) < 1e-9
    c = res["com"]
    assert max(abs(c.x - 50), abs(c.y - 25), abs(c.z - 20)) < 1e-9
    I = res["I_com"]
    assert abs(I[0][0] - 533000.0) < 1e-6 and abs(I[1][1] - 1508000.0) < 1e-6 and abs(I[2][2] - 1625000.0) < 1e-6


def test_mass_properties_dialog_opens_from_ribbon():
    """评估页有“质量属性”，点了弹出对话框，文字里有质量。"""
    import FreeCADGui as Gui

    from wenquest import massprops

    doc = new_doc("MassUi")
    body = _box_body(doc)
    body.ShapeMaterial = _material("Steel-C15")
    doc.recompute()
    Gui.runCommand("WQ_MassProperties")
    pump()
    d = massprops._LAST_DIALOG
    assert d is not None and d.dlg.isVisible()
    assert "780.000 g" in d.text.toPlainText()
    d.units.setCurrentIndex(2)
    pump()
    assert "kg·m²" in d.text.toPlainText()
    d.dlg.close()
