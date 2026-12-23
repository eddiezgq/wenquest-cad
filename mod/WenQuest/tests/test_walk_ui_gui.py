"""细则-对标SW-29：平缝机全流程，真点界面从头走一遍（第 1、2 步：零件、装配）。

尺寸和 test_walk_ls_gui.py 同一套（《机械设计》33.11、《缝纫机设计与制造》），那边是程序调接口做的，这边每一步点按钮、
点鼠标、填输入框；做出来的体积两边要一样。步数记在 walkui.LOG。"""

import math
import os

import pytest

import walkui as U
from fcutil import close_all, new_doc, pump
from test_walk_ls_gui import (CHAMFER, CHAMFER_STEP, CR, FILLET, FLAT, HB, ROD_AREA_UNION, ROD_L, ROD_T, SEGS, _circle_at,
                              _edges)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    import FreeCADGui as Gui

    if Gui.ActiveDocument and Gui.ActiveDocument.getInEdit():
        Gui.ActiveDocument.resetEdit()
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    close_all()
    print(U.LOG.table(), flush=True)


def _face(shape, pred):
    return next("Face%d" % (i + 1) for i, f in enumerate(shape.Faces) if pred(f))


def _plane_face(shape, axis, at):
    """法向沿 axis（+ / −）、位置在 at 的平面。"""
    def ok(f):
        if f.Surface.TypeId != "Part::GeomPlane":
            return False
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        return (n - axis).Length < 1e-6 and abs(f.CenterOfMass.dot(axis) - at) < 1e-6
    return _face(shape, ok)


def ui_rod(doc):
    """针杆连杆 N-02。"""
    from FreeCAD import Vector as V

    U.LOG.part("零件 针杆连杆 N-02")
    s = U.Sketch("XY")
    s.view(0, -27, 110)
    s.draw("Sketcher_CreatePolyline", [(-9, 4), (8, 4), (5, -50), (-6, -50), (-9, 4)])
    s.relate("Sketcher_ConstrainSymmetric", ("v", 0, 1), ("v", 0, 2), "RootPoint")
    s.dim("14", ("e", 0), put=(3, 10))
    s.dim("8", ("e", 2), put=(12, -60))
    s.dim(ROD_L, ("v", 0, 2), ("v", 2, 1), put=(20, -25))
    s.dim("4", ("v", 2, 1), "O", put=(2.2, -68))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", ROD_T)
    U.ok()
    s = U.Sketch("XY")
    s.view(0, -27, 110)
    s.draw("Sketcher_CreateCircle", [(0, 0), (9, 3)])
    s.draw("Sketcher_CreateCircle", [(0, -50), (6, -53)])
    s.dim("16", ("e", 0, 0.12), put=(20, 12))
    s.dim("11", ("e", 1, 0.9), put=(20, -65))
    s.dim(ROD_L, "O", ("v", 1, 3), put=(-20, -25))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", ROD_T)
    U.ok()
    for y, d in ((0, 6.6), (-ROD_L, 4.8)):
        tip = doc.getObject("Body").Tip
        s = U.Sketch(face=(tip, _plane_face(tip.Shape, V(0, 0, 1), ROD_T)))
        s.view(0, -27, 110)
        s.draw("Sketcher_CreateCircle", [(0, y if not y else -50), (3, y + 1 if not y else -49)])
        s.dim(d, ("e", 0, 0.1), put=(20, 12))
        if y:
            s.dim(ROD_L, "O", ("v", 0, 3), put=(-20, -25))
        s.done()
        assert s.free[2], s.free
        U.button("features", "PartDesign_Hole")
        U.choose("DepthType", THRU)
        U.fill("Diameter", d)
        U.ok()
    return doc.getObject("Body")


THRU = "Through all|通过所有"
UI_DIR = os.path.join(os.environ.get("WQ_WALK_OUT", "/tmp/wq-walk-ls"), "ui")


def _keep(doc, name):
    """存盘（“另存为”是系统的文件对话框，测试机上点不了，用程序存）。"""
    os.makedirs(UI_DIR, exist_ok=True)
    doc.saveAs(os.path.join(UI_DIR, name + ".FCStd"))


def test_ui_rod():
    doc = new_doc("N02ui")
    body = ui_rod(doc)
    _keep(doc, "N-02")
    want = (ROD_AREA_UNION - math.pi * 3.3 ** 2 - math.pi * 2.4 ** 2) * ROD_T
    assert abs(body.Shape.Volume - want) < 0.01, (body.Shape.Volume, want)


def ui_shaft(doc):
    """上轴 LS-101。"""

    U.LOG.part("零件 上轴 LS-101")
    U.button("features", "WQ_ShaftWizard")
    pump(1.0)
    t = U.visible(U.W().QTableWidget, "ShaftWizardTable")[0]
    for _k in range(len(SEGS) - t.columnCount()):       # 表头上点右键 → 加一段
        t.actions()[0].trigger()
        U.LOG.add("鼠标", 2)
        pump(0.3)
    for i, (d, L) in enumerate(SEGS):
        U._type(t.cellWidget(0, i), L)
        U._type(t.cellWidget(1, i), d)
    U.shot("wizard")
    U.ok()
    pump(0.5)
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    z = [sum(q[1] for q in SEGS[:i]) for i in range(len(SEGS) + 1)]
    for cmd, name, size, pred in (
            ("PartDesign_Fillet", "filletRadius", FILLET,
             lambda e: _circle_at(e, z[2], 6) or _circle_at(e, z[3], 6) or _circle_at(e, z[1], 5) or _circle_at(e, z[4], 5)),
            ("PartDesign_Chamfer", "chamferSize", CHAMFER, lambda e: _circle_at(e, 0, 5) or _circle_at(e, z[5], 5)),
            ("PartDesign_Chamfer", "chamferSize", CHAMFER_STEP, lambda e: _circle_at(e, z[1], 6) or _circle_at(e, z[4], 6))):
        tip = body.Tip
        U.pick(tip, *_edges(tip.Shape, pred))
        U.button("features", cmd)
        if os.environ.get("WQ_UI_DEBUG"):
            U.dump()
        U.fill(name, size)
        U.ok()
    # 两处平面：侧视（XZ）草图画矩形，两侧对称切通
    s = U.Sketch("XZ")
    for x0, x1 in ((2, 20), (270, 290)):
        n = len(s.sk.Geometry)
        s.view((x0 + x1) / 2, 6, 40)
        s.draw("Sketcher_CreateRectangle", [(x0 + 1, 5.5), (x1 + 1, 8)])
        s.dim(x1 - x0, ("e", n), put=((x0 + x1) / 2 + 3, 12))
        s.dim("2", ("e", n + 1), put=(x1 + 6, 6))
        if x0 > 10:
            s.view(140, 0, 190)
        s.dim(5 - FLAT, "O", ("v", n, 1), put=(-8 if x0 > 10 else x0 - 6, 2))
        s.dim(x0, "O", ("v", n, 1), put=(x0 / 2 + 0.3, -12))
    U.shot("flat_sketch")
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pocket")
    U.choose("sidesMode", "Symmetric|对称")
    U.choose("changeMode", THRU)
    U.shot("flat_pocket")
    U.ok()
    return body


def test_ui_shaft():
    doc = new_doc("LS101ui")
    a = ui_shaft(doc).Shape
    _keep(doc, "LS-101")
    from test_walk_ls_gui import make_upper_shaft

    b = make_upper_shaft(new_doc("LS101api")).Shape
    assert a.isValid() and abs(a.Volume - b.Volume) < 0.01, (a.Volume, b.Volume)


def _circle(s, d, x=0, y=0, k=0, far=30):
    """画圆、标直径；圆心在原点就点原点。"""
    n = len(s.sk.Geometry)
    s.draw("Sketcher_CreateCircle", [(x, y), (x + d * 0.4, y + d * 0.17)])
    s.dim(d, ("e", n, 0.12 + k), put=(far, far * 0.6))
    return n


def ui_crank(doc):
    """曲柄盘。YZ 草图：草图 x = 世界 y，草图 y = 世界 z，法向 +x。"""
    from FreeCAD import Vector as V

    c = CR
    U.LOG.part("零件 曲柄盘 LS-102")
    s = U.Sketch("YZ")
    s.view(0, 0, 90)
    _circle(s, 2 * c["r"], far=35)
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", c["t"])
    U.ok()
    # 平衡块：两段半圆弧 + 两条线
    s = U.Sketch("YZ")
    s.view(0, 0, 90)
    a, b = c["cw_in"], c["cw_out"]
    s.draw("Sketcher_CreateArc", [(0, 0), (0, b), (0, -b)])
    s.draw("Sketcher_CreateArc", [(0, 0), (0, a), (0, -a)])
    s.draw("Sketcher_CreateLine", [s.at(("v", 0, 1)), s.at(("v", 1, 1))])
    s.draw("Sketcher_CreateLine", [s.at(("v", 0, 2)), s.at(("v", 1, 2))])
    s.relate("Sketcher_ConstrainCoincidentUnified", ("v", 0, 1), "V_Axis")
    s.dim(b, ("e", 0, 0.35), put=(-38, 20))
    s.dim(a, ("e", 1, 0.35), put=(-5, 38))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", c["t"])
    U.ok()
    body = doc.getObject("Body")
    # 曲柄销：画在盘的后面（x = 0，朝 −x）上，朝外拉伸
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, V(-1, 0, 0), 0)))
    ux = s.pl.Rotation.multVec(V(1, 0, 0))
    k = 1 if ux.y > 0.5 else -1 if ux.y < -0.5 else 0
    assert k, "后面草图的横轴不是世界 y"
    s.view(0, 0, 90)
    _circle(s, c["pin_d"], x=16 * k, y=0, far=35)
    s.dim(c["pin_r"], "O", ("v", 0, 3), put=(8 * k, -35))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", c["pin_l"])
    U.ok()
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, V(1, 0, 0), c["t"])))
    s.view(0, 0, 90)
    _circle(s, c["bore"], far=35)
    s.done()
    U.button("features", "PartDesign_Pocket")
    U.choose("changeMode", THRU)
    U.ok()
    # M4 紧定螺钉孔：基准面离 XY 面 22（盘顶），画点，孔向导
    U.pick(next(f for f in body.Origin.OriginFeatures if f.Role == "XY_Plane"))
    U.button("features", "PartDesign_Plane")
    _dumped("plane")
    U.fill("attachmentOffsetZ", c["r"])
    U.ok()
    pl = body.Group[-1]
    s = U.Sketch(face=(pl,))
    s.view(0, 0, 60)
    s.draw("Sketcher_CreatePoint", [(5, 0)])
    s.dim(c["t"] / 2, "O", ("v", 0, 1), put=(2.5, -10))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Hole")
    U.choose("ThreadType", "ISO metric regular|ISOMetricProfile|米制普通")
    _dumped("m4")
    U.choose("ThreadSize", r"^M4(x0\.7)?$")
    U.choose("HoleType", "Tap drill|Tapped|攻|底孔")
    _dumped("m4b")
    U.fill("Depth", c["r"] - c["bore"] / 2 + 1)
    U.ok()
    return body


def test_ui_crank():
    doc = new_doc("LS102ui")
    a = ui_crank(doc).Shape
    _keep(doc, "LS-102")
    from test_walk_ls_gui import make_crank

    b = make_crank(new_doc("LS102api")).Shape
    # 体积比的是 OCC 的数值积分：盘和螺纹孔的交线两边各算一遍，差 2.5e-6（逐面比，半径、位置都一样）
    assert a.isValid() and abs(a.Volume - b.Volume) < 5e-6 * b.Volume, (a.Volume, b.Volume)
    key = [sorted((f.Surface.TypeId, round(getattr(f.Surface, "Radius", 0), 6), *(round(v, 3) for v in f.CenterOfMass)) for f in q.Faces)
           for q in (a, b)]
    assert len(key[0]) == len(key[1]) and all(p[0] == q[0] and all(abs(x - y) < 2e-3 for x, y in zip(p[1:], q[1:]))
                                              for p, q in zip(*key)), key


def _dumped(name):
    if os.environ.get("WQ_UI_DEBUG"):
        print("PANEL", name, flush=True)
        U.dump()
        U.shot(name)


def ui_housing(doc):
    """机壳前轴承座局部 F-01。"""
    from FreeCAD import Vector as V

    h = HB
    Z = V(0, 0, 1)
    U.LOG.part("零件 前轴承座 F-01")
    s = U.Sketch("XY")
    s.view(0, 0, 90)
    s.draw("Sketcher_CreateRectangle_Center", [(0, 0), (33, 22)])
    s.dim(h["bx"], ("e", 0, 0.3), put=(5, 35))
    s.dim(h["by"], ("e", 1, 0.3), put=(45, 5))
    s.done()
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", h["bt"])
    U.ok()
    body = doc.getObject("Body")
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, Z, h["bt"])))
    s.view(0, 0, 90)
    _circle(s, h["boss_d"], far=40)
    s.done()
    U.button("features", "PartDesign_Pad")
    U.fill("lengthEdit", h["boss_h"])
    U.ok()
    tip = body.Tip
    U.pick(tip, _face(tip.Shape, lambda f: f.Surface.TypeId == "Part::GeomCylinder"))
    U.button("features", "PartDesign_Draft")
    U.fill("draftAngle", h["draft"])
    U.push("buttonPlane")
    U.pick(tip, _plane_face(tip.Shape, Z, h["bt"]))
    _dumped("draft")
    U.ok()
    # 两条筋
    s = U.Sketch("XZ")
    s.view(0, 15, 60)
    for k in (1, -1):
        n = len(s.sk.Geometry)
        s.draw("Sketcher_CreateLine", [(21 * k, 23), (34 * k, 11.5)])
        s.dim("21", "O", ("v", n, 1), put=(10 * k, 33 if k > 0 else 36))
        s.dim("33", "O", ("v", n, 2), put=(15 * k, -5 if k > 0 else -9))
        s.dim(h["bt"] + h["rib_h"], "O", ("v", n, 1), put=(40 * k, 12))
        s.dim(h["bt"], "O", ("v", n, 2), put=(45 * k, 5))
    s.done()
    assert s.free[2], s.free
    b = U.numbers(h["rib_t"])
    U.button("features", "WQ_Rib")
    pump(1)
    assert b["done"], b
    tip = body.Tip
    ed = ["Edge%d" % i for i, e in enumerate(tip.Shape.Edges, 1)
          if abs(e.BoundBox.ZMin - h["bt"]) < 1e-6 and abs(e.BoundBox.ZMax - h["bt"]) < 1e-6 and e.Curve.TypeId == "Part::GeomCircle"]
    U.pick(tip, *ed)
    U.button("features", "PartDesign_Fillet")
    U.fill("filletRadius", h["fil"])
    U.ok()
    for d, depth in ((h["bore"], h["bore_t"]), (h["thru"], None)):
        tip = body.Tip
        s = U.Sketch(face=(tip, _plane_face(tip.Shape, Z, h["bt"] + h["boss_h"] - (0 if depth else h["bore_t"]))))
        s.view(0, 0, 90)
        _circle(s, d, far=40)
        s.done()
        U.button("features", "PartDesign_Pocket")
        if depth:
            U.fill("lengthEdit", depth)
        else:
            U.choose("changeMode", THRU)
        U.ok()
    # 四个 M5 柱头孔：做一个，线性阵列两个方向
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, Z, h["bt"])))
    s.view(0, 0, 90)
    s.draw("Sketcher_CreatePoint", [(-27, -17)])
    s.dim(h["bolt"][0], "O", ("v", 0, 1), put=(-10, -35))
    s.dim(h["bolt"][1], "O", ("v", 0, 1), put=(-42, -8))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Hole")
    U.choose("ThreadType", "ISO metric regular|ISOMetricProfile|米制普通")
    U.choose("ThreadSize", r"^M5(x0\.8)?$")
    _dumped("m5")
    U.choose("HoleCutType", "152\\.3.*70\\.1")
    U.choose("DepthType", THRU)
    U.ok()
    U.pick(body.Tip)
    U.button("features", "PartDesign_LinearPattern")
    U.choose("comboMode", "Extent|总长|范围")
    U.fill("spinExtent", 2 * h["bolt"][0])
    U.check("enableCheckbox")
    _dumped("linear")
    U.choose("comboDirection", "Vertical sketch axis|竖直|垂直", nth=1)
    U.fill("spinExtent", 2 * h["bolt"][1], nth=1)
    U.fill("spinOccurrences", 2, nth=1)          # 第二个方向缺省是 1 个
    U.ok()
    # 三个 M3 螺纹孔：做一个，圆周阵列
    tip = body.Tip
    s = U.Sketch(face=(tip, _plane_face(tip.Shape, Z, h["bt"] + h["boss_h"])))
    s.view(0, 0, 90)
    s.draw("Sketcher_CreatePoint", [(0, 18)])
    s.dim(h["pcd"] / 2, "O", ("v", 0, 1), put=(-35, 8))
    s.done()
    assert s.free[2], s.free
    U.button("features", "PartDesign_Hole")
    U.choose("ThreadType", "ISO metric regular|ISOMetricProfile|米制普通")
    U.choose("ThreadSize", r"^M3(x0\.5)?$")
    U.choose("HoleType", "Tap drill|Tapped|攻|底孔")
    U.fill("Depth", 6)
    U.ok()
    U.pick(body.Tip)
    U.button("features", "PartDesign_PolarPattern")
    _dumped("polar")
    U.fill("spinOccurrences", 3)
    U.ok()
    return body


def test_ui_housing():
    doc = new_doc("F01ui")
    a = ui_housing(doc).Shape
    _keep(doc, "F-01")
    from test_walk_ls_gui import make_housing

    b = make_housing(new_doc("F01api")).Shape
    assert a.isValid() and abs(a.Volume - b.Volume) < 0.01, (a.Volume, b.Volume)


# ---------------------------------------------------------------- 第 2 步：装配
def _new_assembly():
    """文件 → 新建 → 装配体 → 确定。"""
    import FreeCAD

    from wenquest import newdoc

    old = set(FreeCAD.listDocuments())
    dlg = newdoc.NewCommand().Activated()
    U.LOG.add("按钮")
    pump(0.4)
    U.push("new_assembly", dlg)
    U.ok(dlg)
    pump(1.0)
    return FreeCAD.getDocument((set(FreeCAD.listDocuments()) - old).pop())


def _std(cat, std, size, length=None):
    """标准件库对话框。"""
    def go(w):
        cs = w.findChildren(U.W().QComboBox)
        for c, t in zip(cs, (cat, std, size, length)):
            if t is None:
                continue
            i = next((k for k in range(c.count()) if U.re.search(t, c.itemText(k))), None)
            assert i is not None, (t, [c.itemText(k) for k in range(c.count())][:60])
            c.setCurrentIndex(i)
            U.LOG.add("选择")
            pump(0.2)
        U.shot("std")
        U.ok(w)
    b = U.soon(go)
    U.button("assembly", "WQ_StandardParts")
    pump(1.0)
    assert b["done"], b["err"]


def ui_assembly():
    import FreeCAD

    for k, fn in (("F-01", ui_housing), ("LS-101", ui_shaft), ("LS-102", ui_crank), ("N-02", ui_rod)):
        if not os.path.isfile(os.path.join(UI_DIR, k + ".FCStd")):
            q = new_doc(k)
            fn(q)
            _keep(q, k)
            FreeCAD.closeDocument(q.Name)
    parts = {k: FreeCAD.openDocument(os.path.join(UI_DIR, k + ".FCStd")) for k in ("F-01", "LS-101", "LS-102", "N-02")}
    # 针杆是外来 STEP：文件 → 打开（系统的文件对话框，用程序代替）
    import Import

    Import.open(os.path.join(os.path.dirname(__file__), "data", "walk", "NeedleBar.step"))
    nb = FreeCAD.ActiveDocument
    _keep(nb, "NeedleBar")
    parts["NB"] = nb
    U.LOG.part("装配 上轴部件 LS-100")
    doc = _new_assembly()
    _keep(doc, "LS-100")
    asm = next(o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject")
    FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Assembly").SetInt("GroundFirstPart", 0)   # 新装的缺省：问一句

    def yes(w):
        print("GROUND?", w.text(), [x.text() for x in w.buttons()], flush=True)
        U.shot("ground")
        U.QT().mouseClick(next(x for x in w.buttons() if x.text().replace("&", "") in ("Yes", "是")), U.core().Qt.LeftButton)
        U.LOG.add("确定")

    asked = U.soon(yes)
    U.button("assembly", "Assembly_Insert")
    tree = U.visible(U.W().QTreeWidget, "partList")[0]

    def items(t):
        out = []
        def walk(i):
            out.append(i)
            for k in range(i.childCount()):
                walk(i.child(k))
        for k in range(t.topLevelItemCount()):
            walk(t.topLevelItem(k))
        return out
    U.shot("insert")
    links = {}
    for k in parts:
        it = next(i for i in items(tree) if i.parent() is not None and i.parent().text(0) == parts[k].Label)
        had = {o.Name for o in doc.Objects}
        tree.scrollToItem(it)
        U.QT().mouseClick(tree.viewport(), U.core().Qt.LeftButton, U.core().Qt.NoModifier, tree.visualItemRect(it).center())
        U.LOG.add("选择")
        pump(0.8)
        links[k] = next(o for o in doc.Objects if o.Name not in had and o.TypeId == "App::Link")
    U.ok()
    assert asked["done"], asked["err"]
    U.shot("inserted")
    _std("轴承|earing", "276", "^6201$")
    _std("轴承|earing", "276", "^6201$")
    _std("螺钉|crew", "GB/T 78", "^M4$", "^16$")
    U.shot("std_in")
    return doc, asm, links


def _local(o):
    """零件自己坐标里的形状（链接、标准件都行）。"""
    sh = o.getLinkedObject().Shape.copy() if o.TypeId == "App::Link" else o.Shape.copy()
    if o.TypeId != "App::Link":
        sh.Placement = o.Placement.inverse().multiply(sh.Placement)
    return sh


def _is_circle(e):
    try:
        return e.Curve.TypeId == "Part::GeomCircle"
    except TypeError:                                  # 滚珠两极的退化边没有曲线
        return False


def _ring(o, axis, at, r=None, off=(0, 0)):
    """圆边：圆心沿 axis（0 / 1 / 2）在 at、另两个坐标在 off，半径 r（不给取最大的）。"""
    es = []
    for i, e in enumerate(_local(o).Edges, 1):
        if not _is_circle(e):
            continue
        c = e.Curve.Center
        rest = [c[k] for k in range(3) if k != axis]
        if abs(abs(e.Curve.Axis[axis]) - 1) < 1e-6 and abs(c[axis] - at) < 1e-4 and math.hypot(rest[0] - off[0], rest[1] - off[1]) < 1e-4:
            es.append((e.Curve.Radius, "Edge%d" % i))
    assert es, (o.Label, axis, at)
    return max(es)[1] if r is None else min(es, key=lambda q: abs(q[0] - r))[1]


def _mate(asm, cmd, a, b, offset=None, flip=False, turn=None):
    """选两个零件上各一个元素 → 点配合 → （偏移、反向）→ 确定。返回关节。"""
    from wenquest import mates

    n = {j.Name for j in mates._joints(asm)}
    U.pick(asm, a[0].Name + "." + a[1], b[0].Name + "." + b[1])
    U.button("assembly", cmd)
    if flip:
        U.push("PushButtonReverse")
    if offset is not None:
        U.fill("offsetSpinbox", offset)
    if turn is not None:
        U.fill("rotationSpinbox", turn)
    U.shot("mate_%d" % len(n))
    U.ok()
    new = [j for j in mates._joints(asm) if j.Name not in n]
    assert len(new) == 1, "配合没加上"
    return new[0]


def ui_mates(doc, asm, L):
    from FreeCAD import Vector as V

    H, S, C, R = (L[k] for k in ("F-01", "LS-101", "LS-102", "N-02"))
    B1, B2 = [o for o in doc.Objects if o.Name.startswith("Bearing_")]
    SS = next(o for o in doc.Objects if o.Name.startswith("GB78"))

    _mate(asm, "Assembly_CreateJointFixed", (H, _ring(H, 2, 18, 16)), (B1, _ring(B1, 2, 0)))
    _mate(asm, "Assembly_CreateJointRevolute", (B1, _ring(B1, 2, 0, 6.6)), (S, _ring(S, 0, 32, 6.5)))
    _mate(asm, "Assembly_CreateJointFixed", (S, _ring(S, 0, 257)), (B2, _ring(B2, 2, 10, 6.6)))
    _mate(asm, "Assembly_CreateJointFixed", (S, _ring(S, 0, 0)), (C, _ring(C, 0, 0, 5)), offset=-2, flip=True)
    _at(S, C, V(2, 0, 0))                              # 盘离轴端 2，键向（螺纹孔）和轴上的平面同向
    NB = L["NB"]
    _mate(asm, "Assembly_CreateJointRevolute", (C, _ring(C, 0, 0, 3.2, (15.5, 0))), (R, _ring(R, 2, 6, 3.3)), offset=1, flip=True)
    _at(C, R, V(-7, CR["pin_r"], 0))                   # 连杆离盘 1
    _mate(asm, "Assembly_CreateJointRevolute", (R, _ring(R, 2, 6, 2.4, (0, -55))), (NB, _ring(NB, 0, -7, 2.4)), flip=True)
    _at(R, NB, V(0, -ROD_L, 13))                       # 横销端面和连杆平，针杆错开 7
    # 针杆的导向：机壳只有轴承座这一块，没有导套，用“平行 + 距离”代替：针杆轴线平行于底板长边方向的侧棱、离侧面 25
    h = _local(H)
    side = _face(h, lambda f: f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.x - 35) < 1e-6)
    edge = next("Edge%d" % (i + 1) for i, e in enumerate(h.Edges) if abs(e.CenterOfMass.x - 35) < 1e-6 and e.BoundBox.YLength > 40)
    bar = max(((f.Area, "Face%d" % (i + 1)) for i, f in enumerate(_local(NB).Faces) if f.Surface.TypeId == "Part::GeomCylinder"
               and abs(f.Surface.Radius - 3.6) < 1e-6))[1]
    _mate(asm, "Assembly_CreateJointParallel", (H, edge), (NB, bar))
    U.pick(asm, H.Name + "." + side, NB.Name + "." + bar)
    U.button("assembly", "Assembly_CreateJointDistance")
    U.fill("distanceSpinbox", 35 - 3.6)
    U.ok()
    # 紧定螺钉：和曲柄盘的螺纹孔同轴，锥端顶到上轴的平面
    c = _local(C)
    hole = _face(c, lambda f: f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - 1.65) < 0.1)
    body = max((f.Area, "Face%d" % (i + 1)) for i, f in enumerate(_local(SS).Faces) if f.Surface.TypeId == "Part::GeomCylinder")[1]
    _mate(asm, "Assembly_CreateJointCylindrical", (C, hole), (SS, body))
    sh = _local(SS)
    tip = min((f.CenterOfMass.z, "Face%d" % (i + 1)) for i, f in enumerate(sh.Faces) if f.Surface.TypeId == "Part::GeomPlane")
    a = _local(S)
    flat = _face(a, lambda f: f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.z - 4.5) < 1e-6 and f.CenterOfMass.x < 30)
    U.pick(asm, S.Name + "." + flat, SS.Name + "." + tip[1])
    U.button("assembly", "Assembly_CreateJointDistance")
    U.ok()
    U.button("assembly", "WQ_Interference")
    pump(1)
    U.shot("interf")
    t = U.visible(U.W().QTableWidget)[0]
    assert t.rowCount() == 0, [[t.item(r, k).text() for k in range(3)] for r in range(t.rowCount())]
    U.push("WQ_TaskCancel")                             # 这个面板只有“取消”，关掉就是它
    # 转整圈
    from wenquest import mates

    j = [q for q in mates._joints(asm) if q.JointType == "Revolute"][0]
    U.pick(j)
    U.button("assembly", "WQ_AngleDrive")
    d = U.visible(U.W().QDialog, "WQ_AngleDriveDialog")[0]
    r, l = CR["pin_r"], ROD_L
    H0, start, worst = H.Placement, None, [0.0, 0.0]
    rel = S.Placement.inverse() * SS.Placement
    for a in range(0, 361, 30):
        if a:
            U._type(U.visible(U.W().QDoubleSpinBox, None, d)[0], a)
            pump(0.4)
        p = C.Placement.multVec(V(-4, r, 0))
        f = math.atan2(p.y, p.x)
        start = f if start is None else start
        worst[0] = max(worst[0], abs((math.degrees(f - start) - a + 180) % 360 - 180))
        # 曲柄滑块：针杆销 y = r·sinφ − √(l² − r²cos²φ)
        worst[1] = max(worst[1], abs(NB.Placement.Base.y - (r * math.sin(f) - math.sqrt(l * l - (r * math.cos(f)) ** 2))))
        now = S.Placement.inverse() * SS.Placement        # 螺钉跟着轴转（绕自己的轴线能转，不管）
        z = V(0, 0, 1)
        assert (now.Base - rel.Base).Length < 1e-6 and (now.Rotation.multVec(z) - rel.Rotation.multVec(z)).Length < 1e-6, a
        if a in (90, 180, 270):
            _fit()
            U.shot("asm_%d" % a)
    print("LS-100 界面做的，面板里填角度转一圈：曲柄角最大差 %.1e°，针杆位移最大差 %.1e mm" % tuple(worst), flush=True)
    assert worst[0] < 1e-6 and worst[1] < 1e-6, worst
    assert H.Placement.isSame(H0, 1e-9)
    b = [q for q in d.findChildren(U.W().QPushButton) if q.isVisible()][-1]
    U.QT().mouseClick(b, U.core().Qt.LeftButton)
    U.LOG.add("确定")
    pump(0.5)
    _keep(doc, "LS-100")


def _fit():
    import FreeCADGui as Gui

    Gui.ActiveDocument.ActiveView.viewIsometric()
    Gui.ActiveDocument.ActiveView.fitAll()
    pump(0.3)


def _at(a, b, want):
    """b 在 a 里的位置。"""
    got = (a.Placement.inverse() * b.Placement).Base
    assert (got - want).Length < 1e-6, (a.Label, b.Label, got)


def test_ui_assembly():
    pytest.importorskip("FastenersCmd")                 # GB/T 78 要紧固件插件；推送检查的机器没装，服务器实测有
    ui_mates(*ui_assembly())
