"""细则-对标SW-29：平缝机全流程，真点界面从头走一遍（第 1、2 步：零件、装配）。

尺寸和 test_walk_ls_gui.py 同一套（《机械设计》33.11、《缝纫机设计与制造》），那边是程序调接口做的，这边每一步点按钮、
点鼠标、填输入框；做出来的体积两边要一样。步数记在 walkui.LOG。"""

import json
import math
import os
import re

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
    for _ in range(60):                                  # 冷启动的 Windows 上，第一次打开要几秒（要载入绘图库）
        pump(0.5)
        if U.visible(U.W().QTableWidget, "ShaftWizardTable"):
            break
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
        s.dim("2", ("e", n + 1, 0.5), put=(x1 + 6, 6))           # 点中点：小屏上这条边只有 29 像素，偏一点就点到端点
        if x0 > 10:
            s.view(140, 0, 190)
        s.dim(5 - FLAT, "O", ("v", n, 1), put=(-8 if x0 > 10 else x0 - 6, 3.2 if x0 > 10 else 2))      # 离水平轴太近会点到轴（26.3 的点选范围大一点）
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
    s.dim(h["pcd"] / 2, "O", ("v", 0, 1), put=(-30, 8))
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
    want = {k: ("NeedleBar" if k == "NB" else k) for k in parts}
    assert {k: links[k].Label for k in parts} == want, {k: v.Label for k, v in links.items()}        # 树里是真名（原卡点 30）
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
        c = e.Curve.Location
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
    if flip() if callable(flip) else flip:              # 函数 = 看一眼预览，朝向反了才点“反向”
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
    # 螺钉刚放进来时轴线和孔垂直，朝哪边都一样近：1.1.4 由舍入误差定（碰巧朝对），26.3 补丁 48 起固定朝一边。看预览，锥端没朝轴就反向
    out = C.Placement.multVec(c.getElement(hole).CenterOfMass)
    _mate(asm, "Assembly_CreateJointCylindrical", (C, hole), (SS, body),
          flip=lambda: SS.Placement.Rotation.multVec(V(0, 0, 1)).dot(V(out.x, out.y, 0)) < 0)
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


# ---------------------------------------------------------------- 第 3 步：工程图
def _open_part(name):
    """打开上一步存的零件（文件没有就先从界面做一个）。"""
    import FreeCAD

    path = os.path.join(UI_DIR, name + ".FCStd")
    if not os.path.isfile(path):
        q = new_doc(name)
        {"F-01": ui_housing, "LS-101": ui_shaft, "LS-102": ui_crank, "N-02": ui_rod}[name](q)
        _keep(q, name)
        FreeCAD.closeDocument(q.Name)
    doc = FreeCAD.openDocument(path)
    pump(0.8)
    return doc


def _props(body, **kv):
    """自定义属性：零件号、名称、材料。"""
    U.pick(body)
    U.button("features", "WQ_CustomProperties")
    d = U.dialog(title="自定义属性|Custom Prop")
    f = U.form(d)
    for i, k in ((0, "number"), (1, "name"), (6, "material")):
        if k in kv:
            U.put(f[i], kv[k])
    U.ok(d)


def _sheet():
    """文件 → 新建 → 工程图 → 确定（国标 A3 横放；中文界面缺省就是它，英文界面缺省 ISO，要在图纸模板里选）。"""
    from wenquest import drawing, newdoc

    dlg = newdoc.NewCommand().Activated()
    U.LOG.add("按钮")
    pump(0.4)
    U.push("new_drawing", dlg)
    if not dlg.template.currentText().startswith("GB"):
        U.choose("template", dlg.template.itemText(dlg.template.findData("GB_A3_Landscape_NoBinding.svg")), dlg)
    U.ok(dlg)
    pump(1.2)
    return drawing.active_page()


def _dlg(cmd, *vals, page="annotate"):
    """点按钮 → 问渠对话框里从上到下填（None 不动）→ 确定。"""
    U.button(page, cmd)
    d = next(w for w in U.W().QApplication.topLevelWidgets()        # 前面留下的提示框（载荷核对、模型项目弹的“图纸检查”）不算
             if w.isVisible() and isinstance(w, U.W().QDialog) and not isinstance(w, U.W().QMessageBox)
             and w.objectName() != "WQ_DrawCheckDialog")
    for w, v in zip(U.form(d), vals):
        if v is not None:
            U.put(w, v)
    U.ok(d)


def _smart(page, view, subs, dx, dy, want, turn=0):
    """选边、点 → 智能尺寸 →（按 M 换一种量法）→ 在离视图中心 (dx, dy) 的地方点一下放下。"""
    n = {o.Name for o in page.Views}
    U.pick(view, *subs)
    U.button("annotate", "TechDraw_Dimension")
    for _k in range(turn):
        U.key("M")
    U.shot("smart")
    U.sheet_click(float(view.X) + dx, float(view.Y) + dy)
    U.key("Escape")
    new = [o for o in page.Views if o.Name not in n and o.TypeId == "TechDraw::DrawViewDimension"]
    assert len(new) == 1 and abs(float(new[0].getRawValue()) - want) < 1e-6, want
    return new[0]


def ui_shaft_drawing():
    from test_walk_ls_gui import _edge_where, _vertex_low
    from wenquest import arrange

    doc = _open_part("LS-101")
    U.LOG.part("工程图 上轴 LS-101")
    U.front(doc)
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    _props(body, number="LS-101", name="上轴", material="45")
    page = _sheet()
    U.pick(body)
    U.button("layout", "TechDraw_View")
    U.ok()
    v = page.Views[0]
    U.button("annotate", "WQ_ModelItems")
    pump(0.6)
    def dims():
        return [o for o in page.Views if o.TypeId == "TechDraw::DrawViewDimension"]

    U.button("annotate", "WQ_AxisLines")

    def edge(d, up):
        return next(x for x in d.References2D[0][1] if (v.getEdgeByIndex(int(x[4:])).BoundBox.Center.y > 0) == up)

    dia = sorted((d for d in dims() if arrange._is_dia(d)),
                 key=lambda d: v.getEdgeByIndex(int(d.References2D[0][1][0][4:])).BoundBox.Center.x)
    assert [round(float(d.getRawValue())) for d in dia] == [10, 12, 16, 12, 10]
    top = {k: edge(dia[i], True) for k, i in (("brg1", 1), ("brg2", 3), ("pulley", 4))}
    bot = {k: edge(dia[i], False) for k, i in (("brg1", 1), ("brg2", 3))}
    U.pick(dia[1])
    U.pick(dia[3], add=True)
    _dlg("WQ_FitTolerance", "j5")
    U.pick(dia[4])
    _dlg("WQ_FitTolerance", "h6")
    # 曲柄座的 Ø10 标到断面上：主视图上的这个删掉
    U.pick(dia[0])
    U.key("Delete")
    # 两处平面离左端的位置（从草图原点量的）：模型项目自己放上（原卡点 47）
    vals = [round(float(d.getRawValue()), 3) for d in dims()]
    assert vals.count(2) == 1 and vals.count(270) == 1, vals
    U.pick(v)
    _dlg("WQ_RemovedSection", None, "11", "2:1", page="layout")
    pump(0.8)
    cut = [o for o in page.Views if o.isDerivedFrom("TechDraw::DrawViewPart") and o != v][-1]
    flat = _edge_where(cut, lambda e: e.Curve.TypeId == "Part::GeomLine" and e.Length > 3)
    arc = _edge_where(cut, lambda e: "Circle" in e.Curve.TypeId and e.Curve.Radius > 4.9)
    low = _vertex_low(cut, 0.0)
    _smart(page, cut, (flat, low), -30, 0, 9.5)
    _smart(page, cut, (arc,), 32, -20, 10.0, turn=1)
    U.pick(dims()[-1])
    _dlg("WQ_FitTolerance", "h6")
    for k, c in (("brg1", "A"), ("brg2", "B")):
        U.pick(v, bot[k])
        _dlg("WQ_Datum", c)
    for k in ("brg1", "brg2"):
        U.pick(v, top[k])
        _dlg("WQ_GeomTolerance", "圆柱度|Cylindricity", "0.003")
    half = 148.5
    for x0 in (32.0 - half, 247.0 - half):
        sh = _edge_where(v, lambda e, x0=x0: abs(e.Vertexes[0].Point.x - x0) < 1e-6 and abs(e.Vertexes[-1].Point.x - x0) < 1e-6
                         and max(e.Vertexes[0].Point.y, e.Vertexes[-1].Point.y) > 7.9)
        U.pick(v, sh)
        _dlg("WQ_GeomTolerance", "^圆跳动|^Circular runout", "0.008", None, None, "A-B")
    for view, sub, ra in ((v, top["brg1"], "0.8"), (v, top["brg2"], "0.8"), (v, top["pulley"], "1.6"), (cut, arc, "1.6")):
        U.pick(view, sub)
        _dlg("WQ_Roughness", ra)
    U.none()
    _dlg("WQ_Roughness", "3.2")
    U.button("annotate", "WQ_TechReq")
    d = U.dialog("WQ_TechReqDialog")
    boxes, texts = d.findChildren(U.W().QCheckBox), d.findChildren(U.W().QLineEdit)
    for i, on, text in ((2, True, "未注倒角 C0.5（轴颈前缘 C0.3）。"), (3, True, None), (5, True, None)):
        U.put(boxes[i], on)
        if text:
            U.put(texts[i], text)
    U.shot("techreq")
    U.ok(d)
    U.button("annotate", "WQ_ArrangeDims")
    pump(1.0)
    assert arrange.overlaps(page) == [], arrange.overlaps(page)
    got = sorted(round(float(d.getRawValue()), 3) for d in dims())
    assert got == sorted([297, 22, 10, 10, 40, 12, 16, 12, 10, 18, 20, 2, 270, 9.5, 10]), got
    lim = sorted((float(d.OverTolerance), float(d.UnderTolerance)) for d in dims() if "j5" in d.FormatSpec or "h6" in d.FormatSpec)
    assert lim == [(0.0, -0.009), (0.0, -0.009), (0.005, -0.003), (0.005, -0.003)], lim
    tags = [json.loads(o.WQGeomTol)["data"] for o in page.Views if "WQGeomTol" in o.PropertiesList]
    assert sum("A-B" in str(t) and "circular_runout" in str(t) for t in tags) == 2, tags                # 两处圆跳动，公共基准写得全
    et = page.Template.EditableTexts
    assert (et["title"], et.get("drawing_number")) == ("上轴", "LS-101"), et
    U.shot("sheet")
    import TechDrawGui

    TechDrawGui.exportPageAsPdf(page, os.path.join(UI_DIR, "LS-101_上轴.pdf"))
    _keep(doc, "LS-101_drawing")
    return page


def _wall(view, x):
    """主视图上离左端 x 的竖线（最靠上的一条）。"""
    from test_walk_ls_gui import _edge_or_none

    for _k in range(20):                                # 视图在后台重算，等它算完
        if _edge_or_none(view, 0) is not None:
            break
        pump(0.3)
    out, i = [], 0
    while True:
        e = _edge_or_none(view, i)
        if e is None:
            break
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        if abs((a - b).Length - e.Length) < 1e-6 and abs(a.x - b.x) < 1e-6 and abs(a.y - b.y) > 1e-3:
            out.append((a.x, max(a.y, b.y), "Edge%d" % i))
        i += 1
    x0 = min(q[0] for q in out)
    ok = [(q[1], q[2]) for q in out if abs(q[0] - x0 - x) < 1e-3]
    assert ok, (x, [round(q[0] - x0, 3) for q in out])
    return max(ok)[1]


def test_ui_shaft_drawing():
    ui_shaft_drawing()


def _ink(view):
    """视图里的图线（图纸坐标的线段）。"""
    from test_walk_ls_gui import _edge_or_none

    from wenquest import arrange, gdt

    k, (vx, vy) = arrange._k(view), gdt._view_xy(view)
    out, i = [], 0
    while True:
        e = _edge_or_none(view, i)
        if e is None:
            return out
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        out.append(((a.x * k + vx, a.y * k + vy), (b.x * k + vx, b.y * k + vy)))
        i += 1


def ui_assembly_drawing():
    import FreeCAD
    import TechDrawGui

    from wenquest import arrange, bom, gbsheets, i18n

    names = {"F-01": "机壳（前轴承座局部）", "LS-101": "上轴", "LS-102": "曲柄盘", "N-02": "针杆连杆", "NeedleBar": "针杆"}
    code = {"NeedleBar": "N-01"}
    parts = {k: FreeCAD.openDocument(os.path.join(UI_DIR, k + ".FCStd")) for k in names}
    doc = FreeCAD.openDocument(os.path.join(UI_DIR, "LS-100.FCStd"))
    pump(1.0)
    U.LOG.part("工程图 装配 LS-100（两张）")
    for k, d in parts.items():
        U.front(d)
        body = next((o for o in d.Objects if o.TypeId == "PartDesign::Body"), None) or next(o for o in d.Objects if hasattr(o, "Shape"))
        _props(body, number=code.get(k, k), name=names[k], **({"material": "45"} if k != "F-01" else {"material": "HT200"}))
        d.save()                                        # 属性写在零件文件里：Ctrl+S
        U.LOG.add("按钮")
    U.front(doc)
    asm = next(o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject")
    U.pick(asm)
    U.button("assembly", "WQ_CustomProperties")
    d = U.dialog(title="自定义属性|Custom Prop")
    f = U.form(d)
    U.put(f[0], "LS-100")
    U.put(f[1], "上轴部件")
    U.ok(d)
    page = _sheet()
    U.pick(asm)
    U.button("layout", "TechDraw_View")
    for b in ("butLeftRotate", "butCCWRotate", "butTopRotate", "butTopRotate"):
        U.push(b)
    U.ok()
    v = page.Views[0]
    pump(1.0)
    U.button("annotate", "WQ_BOM")
    pump(1.5)
    with i18n.using(gbsheets.page_lang(page)):                  # 图上明细栏用图纸的语言（国标图中文）
        rows = bom.rows_of(asm, bom.saved_order(page))
    got = sorted((r["code"], r["name"], r["qty"], r["material"]) for r in rows)
    assert got == sorted([("F-01", names["F-01"], 1, "HT200"), ("LS-101", "上轴", 1, "45"), ("LS-102", "曲柄盘", 1, "45"),
                          ("N-02", "针杆连杆", 1, "45"), ("N-01", "针杆", 1, "45"), ("GB/T 276-2013", "深沟球轴承 6201", 2, ""),
                          ("GB/T 78-2007", "内六角锥端紧定螺钉 M4×16", 1, "")]), got
    # 机壳重量按做好时的体积（沉孔都在）：重新打开、重算以后不能变
    kg = next(r["unit"] for r in rows if r["code"] == "F-01")
    assert abs(float(kg) - 46596.678 * 7.2e-6) < 2e-4, kg
    balloons = [o for o in page.Views if o.TypeId == "TechDraw::DrawViewBalloon"]
    assert sorted(int(b.Text) for b in balloons) == list(range(1, 8))
    et = page.Template.EditableTexts
    assert (et["title"], et.get("drawing_number")) == ("上轴部件", "LS-100"), et
    assert arrange.overlaps(page) == []
    table = [b for o, b in arrange.text_boxes(page) if o == bom.bom_symbol(page)]
    U.shot("asmsheet")
    assert table and not any(arrange._through(q, b) for b in table for q in _ink(v)), "视图压在明细表上"
    # 第二张：全剖
    page2 = _sheet()
    assert page2 != page
    U.pick(asm)
    U.button("layout", "TechDraw_View")
    for b in ("butLeftRotate", "butCCWRotate", "butTopRotate", "butTopRotate"):
        U.push(b)
    U.choose("cmbScaleType", "Custom|自定义")
    U.fill("sbScaleDen", 2)
    U.ok()
    v2 = page2.Views[0]
    pump(1.0)
    U.pick(v2)
    U.button("layout", "WQ_AsmSection")
    U.shot("asmsec")
    d = U.dialog("WQ_AsmSectionDialog")
    lw = d.findChild(U.W().QListWidget)
    whole = {lw.item(i).text() for i in range(lw.count()) if lw.item(i).checkState() == U.core().Qt.Checked}
    assert any("上轴" in t for t in whole) and any("GB/T 78" in t for t in whole) and not any("机壳" in t or "6201" in t for t in whole), whole
    U.ok(d)
    pump(2.0)
    assert arrange.overlaps(page2) == []
    n = [page.Template.EditableTexts.get(k) for k in ("sheet_count", "sheet_number")]
    print("SHEETS", n, [page2.Template.EditableTexts.get(k) for k in ("sheet_count", "sheet_number")], flush=True)
    for q, name in ((page, "LS-100_上轴部件"), (page2, "LS-100_上轴部件_全剖")):
        TechDrawGui.exportPageAsPdf(q, os.path.join(UI_DIR, name + ".pdf"))
    _keep(doc, "LS-100_drawing")


def test_ui_assembly_drawing():
    pytest.importorskip("FastenersCmd")
    if not os.path.isfile(os.path.join(UI_DIR, "LS-100.FCStd")):
        ui_mates(*ui_assembly())
        close_all()
    ui_assembly_drawing()


# ---------------------------------------------------------------- 第 4 步：上轴有限元
def ui_shaft_fea():
    """上轴的静力和模态，全从“仿真”页做。返回算出来的数。"""
    import FreeCADGui

    from test_walk_ls_gui import X_BRG_MID

    doc = _open_part("LS-101")
    U.LOG.part("有限元 上轴静力")
    U.front(doc)
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    U.button("simulation", "FEM_Analysis")
    U.button("simulation", "FEM_MaterialSolid")
    U.material("45")
    U.shot("fem_mat")
    U.ok()

    def seat(x, r):
        return _face(body.Shape, lambda f: f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - r) < 1e-6
                     and f.BoundBox.XMin < x < f.BoundBox.XMax)

    U.pick(body, *[seat(x, 6) for x in X_BRG_MID])
    U.button("simulation", "WQ_BearingSupport")
    U.shot("fem_brg")
    U.ok(U.dialog("WQ_BearingSupportDialog"))
    pump(1)
    U.none()
    U.button("simulation", "FEM_ConstraintForce")
    U.push("btnAdd")
    U.pick(body, seat(11, 5))
    U.push("btnAdd")
    f = next(o for o in doc.Objects if o.TypeId == "Fem::ConstraintForce" and o.Name != "ShaftConstraintForce")
    U.pick(body, next("Face%d" % (i + 1) for i, q in enumerate(body.Shape.Faces) if q.Surface.TypeId == "Part::GeomPlane"
                      and abs(q.CenterOfMass.z - 4.5) < 1e-6 and q.CenterOfMass.x < 30))
    U.push("buttonDirection")
    pump(0.5)
    U.fill("spinForce", "424.17")
    U.shot("fem_force")
    U.ok()
    copy = next(o for o in doc.Objects if getattr(o, "WQType", "") == "WQFemCopy")
    U.pick(copy)
    U.button("simulation", "FEM_MeshGmshFromShape")
    U.fill("qsb_max_size", 2)
    m = next(o for o in doc.Objects if hasattr(o, "FemMesh"))
    B = U.W().QDialogButtonBox
    names = [b.button(B.Apply).text() for b in U.visible(B) if b.button(B.Apply) is not None]
    assert names and names[0] in ("划网格", "Mesh"), names
    U.apply_()
    t = U.until(lambda: m.FemMesh.NodeCount > 0, 180, "网格")
    pump(1.0)
    log = U.visible(U.W().QTextEdit, "te_output")[0].toPlainText()
    assert "没有坏单元" in log or "no bad elements" in log, log[-400:]    # 划完当场查（细则-30）
    U.shot("fem_meshed")
    U.ok()
    U.button("simulation", "FEM_SolverCalculiX")
    sol = next(o for o in doc.Objects if o.isDerivedFrom("Fem::FemSolverObject"))
    U.pick(sol)
    U.button("simulation", "FEM_SolverRun")
    res = lambda: [o for o in doc.Objects if o.isDerivedFrom("Fem::FemResultObject")]
    t = U.until(res, 400, "求解")
    pump(2.0)
    pipe = next(o for o in doc.Objects if o.TypeId == "Fem::FemPostPipeline")
    shape = m.Shape
    U.shot("fem_solved")
    out = {"view": (pipe.ViewObject.Field, pipe.ViewObject.Visibility, m.ViewObject.Visibility, shape.ViewObject.Visibility)}
    out.update({"nodes": m.FemMesh.NodeCount, "force": f.Force.getValueAs("N").Value, "mat": dict(next(
        o for o in doc.Objects if o.isDerivedFrom("App::MaterialObject")).Material)})
    r = res()[0]
    U.pick(r)
    U.button("simulation", "FEM_ResultShow")
    U.check("rb_vm_stress")
    pump(1)
    U.shot("fem_result")
    out["panel"] = [w.text() for w in (U.visible(U.W().QWidget, n)[0] for n in ("le_min", "le_max"))]
    out["vm"] = max(r.vonMises)
    out["open"] = (pipe.ViewObject.Visibility, m.ViewObject.Visibility, r.Mesh.ViewObject.Visibility)
    nodes = r.Mesh.FemMesh.Nodes
    sxx = dict(zip(r.NodeNumbers, r.NodeStressXX))
    mean = lambda v: sum(v) / len(v)
    side = lambda s: mean([sxx[n] for n, p in nodes.items() if abs(p.x - 60) < 1.0 and s * p.z > 7.95])
    out["sigma"] = abs(side(1) - side(-1)) / 2
    out["check"] = [o.Text for o in doc.Objects if o.Name.startswith("WQLoadCheck")]
    U.close_panel()

    U.LOG.part("有限元 上轴模态")
    FreeCADGui.ActiveDocument.setEdit(sol.Name)      # 模型树里双击求解器
    U.LOG.add("选择")
    pump(1)
    U.check("rb_frequency_analysis")
    U.shot("fem_modal")
    U.close_panel()
    U.pick(sol)

    def keep(d):                                     # 已有静力结果：问怎么办，点“另存一份”（原卡点 50：不声不响就删了）
        assert d.objectName() == "WQ_KeepResults", d.objectName()
        U.shot("fem_keep")
        U.press("另存一份|Keep a copy", d)

    asked = U.soon(keep)
    U.button("simulation", "FEM_SolverRun")
    assert asked["done"] and asked["err"] is None, asked
    modes = lambda: [o for o in res() if getattr(o, "EigenmodeFrequency", 0) > 0]
    U.until(modes, 400, "模态")
    pump(2.0)
    out["freq"] = sorted(o.EigenmodeFrequency for o in modes())
    first = min(modes(), key=lambda o: o.EigenmodeFrequency)
    U.pick(first)
    U.button("simulation", "FEM_ResultShow")
    U.check("rb_abs_displacement")
    U.check("cb_show_displacement")
    pump(1)
    U.shot("fem_mode1")
    f = U.visible(U.W().QDoubleSpinBox, "sb_displacement_factor")[0].value()
    out["mode_mm"] = f * max(v.Length for v in first.DisplacementVectors)       # 屏幕上最大变形多少 mm
    U.check("rb_vm_stress")                              # 应力没存，点了当场算
    pump(1)
    out["mode_vm"] = U.visible(U.W().QWidget, "le_max")[0].text()
    U.shot("fem_mode1_stress")
    out["labels"] = [(o.Name, o.Label) for o in modes()]
    still = [o for o in res() if not getattr(o, "Eigenmode", 0)]
    out["kept"] = [round(max(o.vonMises), 6) for o in still] == [round(out["vm"], 6)]
    U.close_panel()
    return out


def _in(text, unit):
    import FreeCAD

    return FreeCAD.Units.Quantity(text).getValueAs(unit).Value


def test_ui_shaft_fea():
    from test_walk_ls_gui import _ccx_path

    if _ccx_path() is None:
        pytest.skip("没有 CalculiX（ccx）")
    from test_walk_ls_gui import F_CRANK, SEGS, X_BRG_MID, beam_freqs

    out = ui_shaft_fea()
    m = out["mat"]
    print("UI FEA", {k: v for k, v in out.items() if k != "mat"}, flush=True)
    assert abs(out["force"] - 424.17) < 1e-6                              # 填的是牛顿（femunits）
    # 静力：曲柄座受力、两轴承铰支，x = 60 处表面弯曲应力 M/W
    xa, xb = X_BRG_MID
    xc = 11.0
    RA = -F_CRANK - (-F_CRANK * (xc - xa) / (xb - xa))
    hand = abs(F_CRANK * (60 - xc) + RA * (60 - xa)) * 32 / (math.pi * 16 ** 3)
    print("UI FEA sigma(60) %.3f MPa, hand %.3f MPa, %.2f %%" % (out["sigma"], hand, (out["sigma"] / hand - 1) * 100), flush=True)
    assert abs(out["sigma"] / hand - 1) <= 0.05
    assert "不平衡" not in out["check"][0] and "NOT" not in out["check"][0]
    # 视图里显示的就是结果：算完是等效应力云图；开着结果面板时不留另一套色标（femview）
    assert out["view"] == ("von Mises Stress [MPa]", True, False, False), out["view"]
    assert out["open"] == (False, False, True), out["open"]
    assert abs(float(out["panel"][1].split()[0]) - out["vm"]) < 0.01 and "MPa" in out["panel"][1], (out["panel"], out["vm"])
    # 模态：一阶频率对阶梯梁
    q = _in
    fb = beam_freqs(SEGS, X_BRG_MID, q(m["YoungsModulus"], "MPa"), q(m["Density"], "kg/mm^3") * 1e-3)
    print("UI FEA f1 %.1f Hz, beam %.1f Hz, %.2f %%" % (out["freq"][0], fb[0], (out["freq"][0] / fb[0] - 1) * 100), flush=True)
    assert abs(out["freq"][0] / fb[0] - 1) <= 0.05
    assert out["kept"]                                                       # 静力结果还在，数没变
    assert abs(out["mode_mm"] / 297 - 0.10) < 0.002, out["mode_mm"]          # 轴长 297：显示成 10 %（原卡点 49）
    with open(os.path.join(UI_DIR, "fea.json"), "w", encoding="utf-8") as fh:      # 交付包的分析报告用
        json.dump({"nodes": out["nodes"], "force": out["force"], "sigma": out["sigma"], "hand": hand, "vm": out["vm"],
                   "f1": out["freq"][0], "beam": fb[0]}, fh)


# ---------------------------------------------------------------- 第 5 步：加工
def _cam_page():
    """本机测试把问渠CAM 源码接上（安装包里自带）；“加工”页要自己出来。"""
    from test_walk_ls_gui import _cam

    from wenquest import machining, ribbon

    os.environ["FAP_TOOLS"] = os.path.join(UI_DIR, "tools")   # 刀具库存在测试目录里，不动用户自己的
    _cam()                                               # 没带问渠CAM 就跳过
    machining.register()
    r = ribbon.ribbon()
    r.poll()
    r.build("part")
    assert "machining" in r.pages, list(r.pages)


def _job_text():
    """作业面板上写的：摘要、状态、检查项。"""
    from freecad_addon.gui import cam_tree_panels as CP

    p = CP._LAST
    return p.summary.text(), p.status.text(), [p.checks.item(i).text() for i in range(p.checks.count())]


def _errors(job):
    from freecad_addon.fc import cam_objects as CO

    return [c["text"] for c in CO._js(job, "Result", {}).get("checks") or [] if c["level"] == "error"]


def _calc(job, tag):
    """点“计算并检查”，把未知项逐条勾上确认、重算。返回出错的检查项。"""
    U.press("计算并检查|Calculate")
    n = _tick_all()
    if n:
        U.press("确认勾选|Confirm")
    U.shot(tag)
    a, b, _c = _job_text()
    print("CAM", tag, "|", a, "| ticked", n, "| errors", _errors(job), flush=True)
    return _errors(job)


def _save_nc(job):
    """点“保存程序与工艺卡…”。选文件夹是系统的对话框，测试机上点不了，替它给出文件夹。返回写出来的文件。"""
    Q = U.W().QFileDialog
    out = os.path.join(UI_DIR, "nc")
    os.makedirs(out, exist_ok=True)
    had = {f: os.path.getmtime(os.path.join(out, f)) for f in os.listdir(out)}
    old = Q.getExistingDirectory
    Q.getExistingDirectory = staticmethod(lambda *a, **k: out)
    try:
        U.press("保存程序|Save program")
    finally:
        Q.getExistingDirectory = old
    st = _job_text()[1]
    print("CAM saved", st, flush=True)
    if not re.search("已保存|Saved", st):               # 卡点 67：选了毛坯模型时，工艺卡写完后记台账那步出错
        U.LOG.detour("程序和工艺卡写出来了，面板却报错：" + st)
    return [os.path.join(out, f) for f in sorted(os.listdir(out)) if had.get(f) != os.path.getmtime(os.path.join(out, f))]


NC = {"flange_turn": "WQ-C5-J3-01_O1001_车削.nc", "flange_mill": "WQ-C5-J3-01_O6001_钻孔沉孔攻丝.nc", "turn_right": "LS-101_O1001_右端车削.nc", "turn_left": "LS-101_O1002_左端车削.nc", "flats": "LS-101_O6001_铣两处平面.nc",
      "housing": "F-01_O6001_轴承座铣削.nc"}


def _keep_nc(files, *keys):
    """界面存出来的程序按程序号排好，抄一份给交付包用（名字固定）。返回程序文件。"""
    import shutil

    nc = sorted((f for f in files if f.endswith(".nc")), key=lambda f: re.search(r"_O(\d+)", os.path.basename(f)).group(1))
    assert len(nc) == len(keys), files
    os.makedirs(os.path.join(UI_DIR, "nc_pkg"), exist_ok=True)
    for f, k in zip(nc, keys):
        shutil.copy2(f, os.path.join(UI_DIR, "nc_pkg", NC[k]))
    return nc


def _tick_all():
    """检查列表里带勾选框的未知项，逐条点上。返回条数。"""
    from freecad_addon.gui import cam_tree_panels as CP

    w, Qt, n = CP._LAST.checks, U.core().Qt, 0
    for i in range(w.count()):
        it = w.item(i)
        if it.data(Qt.UserRole) and it.checkState() != Qt.Checked:
            w.scrollToItem(it)
            pump(0.05)
            r = w.visualItemRect(it)
            U.QT().mouseClick(w.viewport(), Qt.LeftButton, Qt.NoModifier, U.core().QPoint(r.left() + 10, r.center().y()))
            assert it.checkState() == Qt.Checked, it.text()
            U.LOG.add("选择")
            n += 1
    return n


TOOL_LIB = "平缝机示例刀具"


LS_TOOLS = (("EM10", "EM16", 41, 16, "Ø16 四刃平底立铣刀（虚构）", None), ("DR6.6", "DR5.5", 42, 5.5, "Ø5.5 麻花钻（虚构）", None),
            ("DR6.6", "DR2.5", 43, 2.5, "Ø2.5 麻花钻（虚构）", None))


def ui_tool_library(name=TOOL_LIB, rows=LS_TOOLS):
    """示例刀具库里没有的刀，在“刀具库…”窗口里补：另存一份 → 选像的刀 → 复制 → 改直径（丝锥再改螺距）→ 保存。只做一次。
    rows：(照抄哪把, 新刀 id, 刀号, 直径, 名称, 螺距 | None)"""
    from analysis.cam import tools as TL

    if any(x["name"] == name for x in TL.libraries()):
        return
    U.LOG.part(f"加工 补 {len(rows)} 把刀")
    Q = U.W()

    def work(d):
        def give(w):
            U._type(U.visible(Q.QLineEdit, None, w)[0], name)
            U.press("OK|确定", w)

        b = U.soon(give, 300, over=d)
        U.press("另存为|Save as", d)
        assert b["done"] and b["err"] is None, ("另存为…点了没反应（卡点 62）", b["err"])
        for src, tid, num, dia, label, pitch in rows:
            it = next(d.table.item(r, 1) for r in range(d.table.rowCount()) if d.table.item(r, 1).text() == src)
            d.table.scrollToItem(it)
            pump(0.1)
            U.QT().mouseClick(d.table.viewport(), U.core().Qt.LeftButton, U.core().Qt.NoModifier, d.table.visualItemRect(it).center())
            U.LOG.add("选择")
            U.press("^复制$|^Copy$", d)
            for w, v in ((d.f_id, tid), (d.f_number, num), (d.f_name, label)):
                U._type(w, v)
            U._type(d.f_basic["diameter_mm"], dia)
            if d.f_basic["shank_diameter_mm"].text():
                U._type(d.f_basic["shank_diameter_mm"], dia)
            if pitch:
                U._type(d.f_basic["pitch_mm"], pitch)
        U.shot("cam_tools")
        U.press("保存刀具库|Save tool lib", d)
        ids = [t["id"] for t in TL.load(d.path)["tools"]]
        assert {r[1] for r in rows} <= set(ids), (ids, d.status.text())
        U.press("^关闭$|^Close$", d)

    b = U.soon(work, 500)
    U.button("machining", "FAP_CamTools")
    if not b["done"]:                                    # 不是模态窗口：直接在窗口上做
        d = next((w for w in Q.QApplication.topLevelWidgets() if w.isVisible() and w.windowTitle() in ("刀具库", "Tool library")), None)
        if d is not None and b["err"] is None:
            work(d)
    assert b["err"] is None, b["err"]
    assert any(x["name"] == name for x in TL.libraries()), [x["name"] for x in TL.libraries()]


def ui_shaft_turning():
    """上轴车削：选零件 → 新建车削作业 → 起草 → 计算 → 确认 → 出程序。"""
    from freecad_addon.fc import cam_objects as CO

    doc = _open_part("LS-101")
    U.LOG.part("加工 准备")
    U.front(doc)
    _cam_page()
    ui_tool_library()
    U.LOG.part("加工 上轴车削 LS-101")
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    U.pick(body)                                        # 轴是沿 X 画的，车削件要沿 Z：编辑 → 位置…，绕 Y 转 −90°
    U.menu("Std_Placement")
    U.fill("yAxis", 1)
    U.fill("zAxis", 0)
    U.fill("angle", -90)
    U.ok()
    U.pick(body)
    msg = U.message(lambda: U.button("machining", "FAP_CamNewTurnJob"))
    assert msg == "", msg
    job = next(o for o in doc.Objects if CO.is_job(o))
    U.put(U.panel_row("^刀具库|^Tool library"), TOOL_LIB)
    U.press("规则起草|Rule")
    U.ok()
    for op in [o for s in CO.setups(job) for o in CO.ops(s)]:
        U.dbl(op)
        U.ok()                                          # 确定 = 确认这道工序
        if op.Status != "已确认":                       # 慢机器上，换面板时旧的“确定”还没收走，点到了旧的：再打开点一次
            print("CAM confirm again", op.Label, op.Status, flush=True)
            U.dbl(op)
            U.ok()
        assert op.Status == "已确认", (op.Label, op.Status)
        U.dbl(job)
    bad = _calc(job, "cam_turn")
    assert json.loads(job.Programs or "{}"), _job_text()
    assert bad == [], bad                               # 缺省 R0.4 刀片直接放行（原卡点 61：台阶面读成斜的，报残留 / 过切）
    d = _turned_error(job)
    print("CAM turned shape error", d, flush=True)
    assert d <= 0.01, d
    return _save_nc(job)


def _turned_error(job, true=None):
    """车出来的形状对手算轮廓最多差多少 mm = 编程轮廓对手算轮廓 + 仿真车出的轮廓对编程轮廓。"""
    from freecad_addon.gui import cam_tree_panels as CP
    from test_walk_ls_gui import _max_dist, _shaft_true_r

    line, true = [(t, d / 2) for t, d in json.loads(job.PartData)["profile"]], true or _shaft_true_r()
    prog = max(_max_dist(line, true), _max_dist(true, line))
    sims = [p["sim"] for p in CP._LAST.result["data"]["programs"]]
    cut = max(max(abs(q["dev_max_mm"]), abs(q["dev_min_mm"])) for q in sims)
    print("CAM turned", "program vs hand %.4f" % prog, "cut vs program %.4f" % cut, flush=True)
    return prog + cut


def test_ui_shaft_turning():
    from test_walk_ls_gui import _cam

    _cam()                                               # 没带问渠CAM（推送检查的机器）就跳过
    _keep_nc(ui_shaft_turning(), "turn_right", "turn_left")   # 两次装夹各一个正式程序


def ui_housing_milling():
    """前轴承座铣削：选零件 → 新建铣削作业 → 毛坯、刀具库、材料 → 起草 → 计算 → 确认 → 出程序。"""
    from freecad_addon.fc import cam_objects as CO

    doc = _open_part("F-01")
    U.LOG.part("加工 准备")
    U.front(doc)
    _cam_page()
    ui_tool_library()
    U.LOG.part("加工 前轴承座铣削 F-01")
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    U.pick(body)
    msg = U.message(lambda: U.button("machining", "FAP_CamNewMillJob"))
    assert msg == "", msg
    job = next(o for o in doc.Objects if CO.is_job(o))
    U.put(U.panel_row("^刀具库|^Tool library"), TOOL_LIB)
    U.put(U.panel_row("工件材料|Workpiece material"), "GJL250")
    U.put(U.panel_row("毛坯模型|Stock model"), r"\(Fillet\)")                             # 毛坯 = 铸件：设计树里打孔以前的那一步（圆角）
    U.put(U.panel_row("^夹具|^Fixture"), "8")
    U.put(U.panel_row("刀长|length"), "EM16=120, EM6=120, DR5.5=120, DR2.5=120")
    U.put(U.panel_row("离工作台|above the table"), 40)
    U.press("规则起草|Rule")
    U.ok()
    assert not any(o.OpKind == "profile" for s in CO.setups(job) for o in CO.ops(s))     # 外形是铸面、毛坯和零件一样大：不许起草“铣外轮廓”（原来要手工删）
    U.pick(job)
    msg = U.message(lambda: U.button("machining", "FAP_CamOpConfirm"))
    assert msg == "", msg
    U.button("machining", "FAP_CamJob")
    bad = _calc(job, "cam_mill")
    assert bad == [], bad                               # 没有撞刀、过切，出了正式程序
    kinds = [o.OpKind for s in CO.setups(job) for o in CO.ops(s)]
    assert kinds.index("cbore") < kinds.index("helix") and kinds.count("drill") == 2, kinds     # 同轴沉孔先铣（原卡点 24，#1336 修好了）
    return _save_nc(job)


def test_ui_housing_milling():
    from test_walk_ls_gui import _cam

    _cam()                                               # 没带问渠CAM（推送检查的机器）就跳过
    nc = _keep_nc(ui_housing_milling(), "housing")
    assert open(nc[0], encoding="utf-8").read().count("M06") + open(nc[0], encoding="utf-8").read().count("M6") >= 5, nc


def ui_shaft_flats():
    """上轴两处铣平面：上加工中心，平口钳夹 Ø16 段；毛坯 = 车好的轴（设计树里铣平面以前的那一步）。"""
    from freecad_addon.fc import cam_objects as CO

    doc = _open_part("LS-101")
    U.LOG.part("加工 准备")
    U.front(doc)
    _cam_page()
    ui_tool_library()
    U.LOG.part("加工 上轴铣平面 LS-101")
    body = next(o for o in doc.Objects if o.TypeId == "PartDesign::Body")
    U.pick(body)
    msg = U.message(lambda: U.button("machining", "FAP_CamNewMillJob"))
    assert msg == "", msg
    job = next(o for o in doc.Objects if CO.is_job(o))
    U.put(U.panel_row("^刀具库|^Tool library"), TOOL_LIB)
    U.put(U.panel_row("毛坯模型|Stock model"), r"\(Chamfer001\)")
    U.put(U.panel_row("^夹具|^Fixture"), "10")
    U.put(U.panel_row("刀长|length"), "EM16=120, EM10=120, EM6=120")
    U.put(U.panel_row("离工作台|above the table"), 60)
    U.ok()
    U.dbl(job)
    U.press("规则起草|Rule")                               # 原卡点 65：两边敞开、两头有墙的平面，现在按两头的间距选刀
    U.ok()
    kinds = [(o.OpKind, o.Label) for t in CO.setups(job) for o in CO.ops(t)]
    assert len([k for k, _l in kinds if k == "pocket"]) == 2, kinds
    for op in [o for t in CO.setups(job) for o in CO.ops(t) if o.OpKind != "pocket"]:      # 外形是车出来的，不铣
        U.pick(op)
        U.message(lambda: U.menu("Std_Delete"))
    U.pick(job)
    msg = U.message(lambda: U.button("machining", "FAP_CamOpConfirm"))
    assert msg == "", msg
    U.button("machining", "FAP_CamJob")
    bad = _calc(job, "cam_flats")
    assert bad == [], bad
    fs = _save_nc(job)
    # 单条直边“按链铣轮廓”也编得出来（原卡点 66：报“刀太大”）；只看编得出，程序不重复出
    end = next("Edge%d" % (i + 1) for i, e in enumerate(body.Shape.Edges)
               if abs(e.BoundBox.ZMin - 4.5) < 1e-6 and e.BoundBox.ZLength < 1e-6 and e.BoundBox.XLength < 1e-6)
    U.ok()
    U.pick(body, end)
    msg = U.message(lambda: U.button("machining", "FAP_CamAddMill_chain"))
    assert msg == "", msg
    assert any(o.OpKind == "chain" for t in CO.setups(job) for o in CO.ops(t))
    U.ok()
    return fs


def test_ui_shaft_flats():
    from test_walk_ls_gui import _cam

    _cam()                                               # 没带问渠CAM（推送检查的机器）就跳过
    nc = _keep_nc(ui_shaft_flats(), "flats")
    # 手算核对程序：Ø16 的刀，两处平面 x 2 ~ 20、270 ~ 290（两头是墙），z = 4.5；Z0 在轴顶（半径 8），所以铣到 Z −3.5
    x = y = z = 0.0
    cut = []
    for ln in open(nc[0], encoding="utf-8"):
        w = dict((a, float(v)) for a, v in re.findall(r"([XYZ])(-?[0-9.]+)", ln.split("(")[0]))
        x, y, z = w.get("X", x), w.get("Y", y), w.get("Z", z)
        if z < 0:
            cut.append((x, y, z))
    assert {c[2] for c in cut} == {-3.5}, cut
    for lo, hi in ((2, 20), (270, 290)):
        xs = [c[0] for c in cut if lo < c[0] < hi]
        ys = [c[1] for c in cut if lo < c[0] < hi]
        assert abs(min(xs) - 8 - lo) < 2e-3 and abs(max(xs) + 8 - hi) < 2e-3, (lo, hi, xs)      # 正好铣到两头的墙
        assert min(ys) <= -2.17 and max(ys) >= 2.17, ys                                              # 刀从两边敞开的地方出去


# ---------------------------------------------------------------- 第 6 步：渲染
def _appearance(objs, name, rgb=None):
    """选零件 → 外观 → 选一种、（改颜色）→ 确定。选颜色的窗口在 Windows 上是系统的，替它给颜色。"""
    from PySide import QtGui

    C = U.W().QColorDialog
    for i, o in enumerate(objs):
        U.pick(o, add=i > 0)

    def go(w):
        U.put(U.visible(U.W().QComboBox, None, w)[0], name)
        if rgb:
            old = C.getColor
            C.getColor = staticmethod(lambda *a, **k: QtGui.QColor(*rgb))
            try:
                b = [x for x in w.findChildren(U.W().QPushButton) if x.isVisible() and not x.text()][0]
                U.QT().mouseClick(b, U.core().Qt.LeftButton)
            finally:
                C.getColor = old
            U.LOG.add("按钮")
            U.LOG.add("填数")
        U.ok(w)

    b = U.soon(go)
    U.button("render", "WQ_Appearance")
    assert b["done"] and b["err"] is None, b


def ui_render():
    """整机产品图：打开 8 个零件的 STEP → 外观 → 贴标 → 摆视角 → 渲染窗口选场景、质量、分辨率 → 开始 → 保存。"""
    import glob

    import FreeCADGui
    import Import
    from test_walk_ls_gui import WQLS_DIR, _logo_png, _machine_camera

    from wenquest import decal, render

    doc = new_doc("WQLSui")
    U.LOG.part("渲染 整机产品图")
    for f in sorted(glob.glob(os.path.join(WQLS_DIR, "*.step"))):     # 文件 → 导入，选这 8 个文件（系统的文件对话框，用程序代替）
        had = set(doc.Objects)
        Import.insert(f, doc.Name)
        for o in set(doc.Objects) - had:
            if hasattr(o, "Shape") and o.Shape.Solids:
                o.Label = os.path.splitext(os.path.basename(f))[0]
    doc.recompute()
    U.LOG.add("鼠标", 2)
    parts = {o.Label: o for o in doc.Objects if o.TypeId.startswith("Part::") and o.Shape.Solids}
    assert len(parts) == 8, sorted(parts)
    up, low = parts.pop("HSG-LS-U"), parts.pop("HSG-LS-L")
    _appearance([up], "车漆|Car paint", (232, 229, 219))
    _appearance([low], "哑光塑料|Matte plastic", (26, 28, 31))
    _appearance(list(parts.values()), "镀铬|Chrome")
    # 贴标：点立柱正面 → 贴图 → 选图片 → 宽 100，往左挪到平直段中间
    fs = [(f.Area, i) for i, f in enumerate(up.Shape.Faces) if f.Area > 5000 and decal.is_planar(f)
          and f.normalAt(*f.Surface.parameter(f.CenterOfMass)).y < -0.99]
    fi = max(fs)[1]
    logo = _logo_png(os.path.join(UI_DIR, "logo.png"))
    f = up.Shape.Faces[fi]
    du = f.BoundBox.XMin + 0.45 * f.BoundBox.XLength - f.CenterOfMass.x
    decal.ASK["file"] = lambda: logo
    try:
        U.pick(up, "Face%d" % (fi + 1))
        b = U.numbers(100, round(du, 1))
        U.button("render", "WQ_Decal")
        assert b["err"] is None and b["done"], b
    finally:
        decal.ASK.pop("file", None)
    d = decal.decals_of(doc)[0]
    pts = decal.mesh(d)[0]
    assert f.BoundBox.XMin + 5 < min(p.x for p in pts) and max(p.x for p in pts) < f.BoundBox.XMax - 5, (du, d.OffsetU)
    # 摆视角：透视，从前偏左上方看（转视角、缩放用鼠标，这里直接摆好）
    v = FreeCADGui.ActiveDocument.ActiveView
    v.setCameraType("Perspective")
    c = _machine_camera(render.bbox(render.scene_items(doc)), el=21.0)
    import FreeCAD

    z = c["dir"] * -1
    x = c["up"].cross(z).normalize()
    v.setCameraOrientation(FreeCAD.Rotation(x, z.cross(x), z, "ZXY").Q)
    pump(1.5)
    n = v.getCameraNode()
    n.position.setValue(*c["pos"])
    n.heightAngle.setValue(math.radians(27))
    n.nearDistance.setValue(10)
    n.farDistance.setValue(5000)
    U.none()
    U.LOG.add("鼠标", 3)
    pump(0.5)
    U.shot("render_view")
    out = os.path.join(UI_DIR, "WQ-LS_render.png")
    return out, render_to(out)


def render_to(out):
    """渲染窗口：选场景、质量、分辨率 → 开始 → 保存到 out。返回图像。"""
    from wenquest import render

    U.button("render", "WQ_Render")
    D = render._DIALOG["d"]
    cb = {k: getattr(D, k) for k in ("scene", "quality", "res")}
    print("RENDER scenes", [cb["scene"].itemText(i) for i in range(cb["scene"].count())], flush=True)
    U.put(cb["scene"], os.environ.get("WQ_RENDER_SCENE", "白底|White"))
    U.put(cb["quality"], os.environ.get("WQ_RENDER_Q", "正常|Normal"))
    U.put(cb["res"], os.environ.get("WQ_RENDER_RES", "1280 × 720"))
    if os.environ.get("WQ_RENDER_GAIN"):
        U.put(D.gain, os.environ["WQ_RENDER_GAIN"])
    U.push("start", D.dlg)
    U.until(lambda: getattr(D, "last", {}).get("done"), 900, "渲染")
    U.shot("render_dialog")
    old = render.ASK_SAVE["fn"]
    render.ASK_SAVE["fn"] = lambda: out                  # “另存为”是系统的对话框
    try:
        U.push("save", D.dlg)
    finally:
        render.ASK_SAVE["fn"] = old
    img = D.render.image()
    U.press("停止|Stop", D.dlg)
    D.dlg.close()
    return img


def test_ui_render():
    from test_walk_ls_gui import WQLS_DIR

    from wenquest import render

    if not WQLS_DIR or not os.path.isdir(WQLS_DIR):
        pytest.skip("没有 WQ-LS 整机 STEP（WQ_WQLS_DIR）")
    if not render.available():
        pytest.skip("没装渲染引擎 pyluxcore")
    out, img = ui_render()
    print("RENDER", img.shape, "mean %.0f std %.0f" % (img.mean(), img.std()), out, flush=True)
    assert os.path.getsize(out) > 50000 and img.mean() > 20 and img.std() > 10


# ---------------------------------------------------------------- 第 7 步：交付包
PKG = [   # 界面做出来的东西：(文件夹, 文件, 说明)
    ("1_模型 Models", "LS-101.FCStd", "上轴 LS-101"), ("1_模型 Models", "N-02.FCStd", "针杆连杆 N-02"),
    ("1_模型 Models", "LS-102.FCStd", "曲柄盘 LS-102"), ("1_模型 Models", "F-01.FCStd", "机壳前轴承座局部 F-01"),
    ("1_模型 Models", "NeedleBar.FCStd", "针杆 N-01（外来 STEP）"), ("1_模型 Models", "LS-100.FCStd", "上轴部件 LS-100，关节能转"),
    ("1_模型 Models", "LS-101_drawing.FCStd", "上轴零件图源文件"), ("1_模型 Models", "LS-100_drawing.FCStd", "装配图源文件"),
    ("3_图纸 Drawings", "LS-101_上轴.pdf", "上轴零件图"), ("3_图纸 Drawings", "LS-100_上轴部件.pdf", "装配图：视图、序号、明细表"),
    ("3_图纸 Drawings", "LS-100_上轴部件_全剖.pdf", "装配图第 2 张：全剖"), ("7_渲染 Render", "WQ-LS_render.png", "整机产品图")]


def ui_package():
    """把界面做的东西收成一包：导出 STEP、明细表（点“装配体 BOM”），逐个打开查。"""
    import shutil
    import zipfile

    import FreeCAD
    import Import
    import Part
    from test_walk_ls_gui import _solids_of

    from wenquest import asmbom

    pkg = os.path.join(UI_DIR, "平缝机上轴部件_交付包")
    shutil.rmtree(pkg, ignore_errors=True)
    put = lambda sub, f=None: (os.makedirs(os.path.join(pkg, sub), exist_ok=True), os.path.join(pkg, sub, f or ""))[1]
    rows = []
    for sub, f, what in PKG:
        shutil.copy2(os.path.join(UI_DIR, f), put(sub, f))
        rows.append((sub, f, what))
    # STEP（文件 → 导出）：从包里的副本打开、重算、导出，读回比体积
    U.LOG.part("交付包 导出")
    vol = {}
    for f, step in (("LS-101", "LS-101_上轴"), ("N-02", "N-02_针杆连杆"), ("LS-102", "LS-102_曲柄盘"), ("F-01", "F-01_轴承座"), ("LS-100", "LS-100_上轴部件")):
        doc = FreeCAD.openDocument(os.path.join(pkg, "1_模型 Models", f + ".FCStd"))
        doc.recompute()
        bad = [o.Name for o in doc.Objects if not o.isValid() and o.TypeId.startswith(("PartDesign", "Part::", "Assembly"))]
        assert not bad, (f, bad)
        objs = _solids_of(doc)
        path = put("2_STEP", step + ".step")
        Import.export(objs, path)
        U.LOG.add("鼠标", 2)
        v0 = sum(q.Volume for o in objs for q in o.Shape.Solids)
        v1 = sum(q.Volume for q in Part.read(path).Solids)
        assert v0 > 0 and abs(v1 - v0) / v0 < 1e-4, (f, v0, v1)
        vol[f] = v0
        rows.append(("2_STEP", step + ".step", "%.0f mm³" % v0))
    assert abs(vol["F-01"] - 46596.678) < 0.5, vol          # 沉孔都在
    # 明细表：装配体页“装配体 BOM” → 表格 → 文件 → 导出
    doc = FreeCAD.openDocument(os.path.join(pkg, "1_模型 Models", "LS-100_drawing.FCStd"))     # 零件号、名称、材料是出图时填的
    pump(1)
    U.front(doc)
    old = asmbom.ASK["kind"]
    b = U.soon(lambda w: U.ok(w), 500)
    U.button("assembly", "WQ_AssemblyBom")
    assert b["err"] is None and asmbom.ASK["kind"] is old, b
    sh = [o for o in doc.Objects if o.TypeId == "Spreadsheet::Sheet"][-1]
    csv = put("4_明细表 BOM", "LS-100_明细表.csv")
    assert sh.exportFile(csv, ",")
    text = open(csv, encoding="utf-8").read()
    with open(csv, "w", encoding="utf-8-sig") as fh:       # Excel 要有 BOM 头才认得汉字
        fh.write(text)
    print("PKG bom", repr(text[:900]), flush=True)
    # 材料、重量和图纸明细表一致（原卡点 72）
    from wenquest import bom

    asm = asmbom.top_assembly(doc)
    draw = {r["name"]: (r["material"], r["unit"], r["total"], r["qty"]) for r in bom.rows_of(asm)}
    mine = {r["name"]: (r["material"] or "", "" if r["unit"] is None else "%.4g" % r["unit"], "" if r["total"] is None else "%.4g" % r["total"], r["qty"])
            for r in asmbom.rows(asm, "parts")}
    print("PKG bom vs drawing", mine, flush=True)
    assert mine == draw and len(mine) >= 6, (mine, draw)
    kg = vol["LS-101"] * 7.85e-6
    assert abs(float(mine["上轴"][1]) - kg) / kg < 2e-3, (mine["上轴"], kg)                              # 45 钢 7.85 g/cm³，体积手算过
    rows.append(("4_明细表 BOM", "LS-100_明细表.csv", "明细表，Excel 能直接打开"))
    # 分析报告、程序
    r = json.load(open(os.path.join(UI_DIR, "fea.json"), encoding="utf-8"))
    with open(put("5_分析 Analysis", "上轴分析报告.md"), "w", encoding="utf-8") as fh:
        fh.write(UI_ANALYSIS.format(ds=100 * (r["sigma"] / r["hand"] - 1), df=100 * (r["f1"] / r["beam"] - 1), ratio=r["f1"] / (5000 / 60), **r))
    rows.append(("5_分析 Analysis", "上轴分析报告.md", "静力、模态，对手算"))
    for k, what in (("turn_right", "上轴车削第一次装夹：示例车床，FANUC"), ("turn_left", "上轴车削第二次装夹（调头，一夹一顶）"),
                    ("flats", "上轴两处紧定螺钉平面，车完再铣：示例加工中心，FANUC"), ("housing", "轴承座铣削：示例加工中心，FANUC")):
        shutil.copy2(os.path.join(UI_DIR, "nc_pkg", NC[k]), put("6_加工 NC", NC[k]))
        rows.append(("6_加工 NC", NC[k], what))
    for sub, f, _w in rows:
        if f.endswith(".nc"):
            t = open(os.path.join(pkg, sub, f), encoding="utf-8").read()
            assert t.startswith("%") and "EXAMPLE MACHINE" in t and t.rstrip().endswith("%"), f
        elif f.endswith(".pdf"):
            assert open(os.path.join(pkg, sub, f), "rb").read(5) == b"%PDF-", f
    with open(os.path.join(pkg, "说明.md"), "w", encoding="utf-8") as fh:
        fh.write(UI_README + "| 文件夹 | 文件 | 内容 |\n| --- | --- | --- |\n" + "".join("| %s | %s | %s |\n" % q for q in rows))
    z = pkg + ".zip"
    if os.path.exists(z):
        os.remove(z)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _d, files in os.walk(pkg):
            for f in files:
                q = os.path.join(root, f)
                zf.write(q, os.path.relpath(q, UI_DIR))
    with zipfile.ZipFile(z) as zf:
        assert zf.testzip() is None and len(zf.namelist()) == len(rows) + 1
    return z, rows


UI_README = """# 平缝机上轴部件交付包

- 全部是在问渠 CAD 界面上点按钮做出来的，包括 4 个加工程序。
- **加工程序不能直接上机床**：机床、刀具库是示例，参数虚构。换成自己的机床、刀具重算。
- 上轴先车（两次装夹），再上加工中心铣两处平面。
- 模型用问渠 CAD 打开；装配引用同一文件夹里的零件，不要拆开放。STEP 任何 CAD 都能读。
- 尺寸、载荷取自《机械设计》33.11；书里没给的按常用值取。

"""
UI_ANALYSIS = """# 上轴 LS-101 分析报告

二阶四面体，{nodes} 个节点；45 钢。曲柄力 {force:.2f} N（5000 r/min 上止点），加在曲柄座；两个轴承位铰支，前轴承轴向固定。

| 项目 | 问渠 CAD | 手算 | 差 |
| --- | --- | --- | --- |
| x = 60 处弯曲应力 | {sigma:.2f} MPa | M/W = {hand:.2f} MPa | {ds:+.1f} % |
| 一阶固有频率 | {f1:.1f} Hz | 阶梯梁 {beam:.1f} Hz | {df:+.1f} % |
| 最大等效应力 | {vm:.1f} MPa | 在台阶圆角处，没有手算对照 | — |

5000 r/min 是 83.3 Hz，一阶固有频率是它的 {ratio:.1f} 倍，不会共振。
"""


def test_ui_package():
    miss = [f for _s, f, _w in PKG if not os.path.isfile(os.path.join(UI_DIR, f))] + \
        [f for f in ["fea.json"] + [os.path.join("nc_pkg", f) for k, f in NC.items() if not k.startswith("flange_")] if not os.path.exists(os.path.join(UI_DIR, f))]   # 法兰的在关节那套走查里做
    if miss:
        pytest.skip("前面几步的产出还没有：%s" % miss)
    z, rows = ui_package()
    print("PKG", z, os.path.getsize(z), len(rows) + 1, "files", flush=True)
