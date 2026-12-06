"""第九轮（细则-对标SW-9）：渲染 10.9。按渲染器通用的检验办法对手算：白炉、轮廓、颜色、阴影、玻璃反射。"""

import math
import os

import pytest

from fcutil import close_all, new_doc, pump

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    close_all()


def _need():
    from wenquest import render

    if not render.available():
        pytest.skip("没装渲染引擎 pyluxcore")
    return render


def V(*a):
    import FreeCAD

    return FreeCAD.Vector(*a)


def _feat(doc, name, shape):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    doc.recompute()
    return o


def _ortho(pos, d, up, height):
    return {"type": "orthographic", "pos": V(*pos), "dir": V(*d).normalize(), "up": V(*up), "height": height}


def _go(render, items, cam, w, h, scene, spp=128, floor=False, **kw):
    cfg, info = render.build(items, cam, w, h, scene, "preview", False, floor, spp=spp, seconds=120, **kw)
    r = render.Render(cfg, w, h).start().wait()
    return r, info


# ---------------------------------------------------------------- 1 引擎
def test_engine_minimal_png(tmp_path):
    import Part

    render = _need()
    doc = new_doc()
    _feat(doc, "B", Part.makeBox(10, 10, 10))
    r, _ = _go(render, render.scene_items(doc), _ortho((5, 5, 100), (0, 0, -1), (0, 1, 0), 30), 64, 64, "studio",
               spp=16)
    p = r.save(str(tmp_path / "x.png"))
    r.stop()
    assert os.path.getsize(p) > 100


# ---------------------------------------------------------------- 2 白炉、颜色、玻璃
def test_furnace_sphere_half_albedo():
    import Part

    render = _need()
    doc = new_doc()
    o = _feat(doc, "Ball", Part.makeSphere(10))
    render.set_appearance(o, "matte", (0.5, 0.5, 0.5))
    r, _ = _go(render, render.scene_items(doc), _ortho((0, -100, 0), (0, 1, 0), (0, 0, 1), 30), 64, 64, "furnace",
               spp=256)
    rgb, a = r.rgb(), r.alpha()
    r.stop()
    inside = rgb[a > 0.999]
    assert len(inside) > 500
    assert abs(inside.mean() - 0.5) < 0.01  # ρ·L = 0.5
    assert abs(rgb[0:3, 0:3].mean() - 1.0) < 1e-3  # 背景就是环境 1


def test_diffuse_color_ratio():
    import Part

    render = _need()
    doc = new_doc()
    o = _feat(doc, "Plate", Part.makeBox(40, 40, 1))
    render.set_appearance(o, "matte", (0.6, 0.3, 0.15))
    r, _ = _go(render, render.scene_items(doc), _ortho((20, 20, 100), (0, 0, -1), (0, 1, 0), 30), 48, 48, "furnace")
    rgb = r.rgb()
    r.stop()
    m = rgb[16:32, 16:32].reshape(-1, 3).mean(axis=0)
    for got, want in zip(m, (0.6, 0.3, 0.15)):
        assert abs(got - want) < 0.02 * want + 1e-3


def test_glass_reflectance_black_env():
    """垂直入射，折射率 1.5：每个面 R = 4%，玻璃板两个面合起来 2R / (1 + R) = 7.69%（黑环境，身后一块发光板）。"""
    import Part

    render = _need()
    doc = new_doc()
    o = _feat(doc, "Slab", Part.makeBox(6000, 6000, 500, V(-3000, -3000, -500)))
    render.set_appearance(o, "glass_clear")
    em = [(-10, -10, 6), (10, -10, 6), (10, 10, 6), (-10, 10, 6)]
    extra = [("emit", em, [(0, 2, 1), (0, 3, 2)], ["scene.materials.emit_mat.type = matte",
                                                   "scene.materials.emit_mat.kd = 0 0 0",
                                                   "scene.materials.emit_mat.emission = 1 1 1"])]
    cfg, _ = render.build(render.scene_items(doc), _ortho((0, 0, 5000), (0, 0, -1), (0, 1, 0), 2000), 32, 32,
                          "dark", "preview", False, False, spp=256, seconds=120, extra_meshes=extra)
    r = render.Render(cfg, 32, 32).start().wait()
    rgb = r.rgb()
    r.stop()
    R = ((1.5 - 1) / (1.5 + 1)) ** 2
    assert abs(rgb[8:24, 8:24].mean() - 2 * R / (1 + R)) < 0.01


# ---------------------------------------------------------------- 3 轮廓对齐（和问渠 3D 视图同一个相机）
def _view_alpha(view, w, h, path):
    """问渠 3D 视图同一相机的轮廓（只画面，不画边线、顶点：边线有线宽，会把轮廓撑大一圈）。"""
    import FreeCADGui as Gui
    import numpy as np
    from PySide import QtGui

    for o in Gui.ActiveDocument.Document.Objects:
        vo = getattr(o, "ViewObject", None)
        if vo is not None and "Shaded" in (vo.listDisplayModes() or []):
            vo.DisplayMode = "Shaded"
    pump(0.2)

    view.saveImage(path, w, h, "Transparent")
    img = QtGui.QImage(path).convertToFormat(QtGui.QImage.Format_RGBA8888)
    ptr = img.constBits()
    a = np.frombuffer(bytes(ptr)[: w * h * 4], dtype=np.uint8).reshape(h, w, 4)[:, :, 3]
    return a > 127


def _iou(a, b):
    return (a & b).sum() / float((a | b).sum())


def test_silhouette_matches_view_part_and_assembly(tmp_path):
    import FreeCADGui as Gui
    import Part

    render = _need()
    doc = new_doc()
    _feat(doc, "Box", Part.makeBox(40, 30, 20))
    c = _feat(doc, "Cyl", Part.makeCylinder(8, 30, V(50, 15, 0)))
    hidden = _feat(doc, "Hidden", Part.makeBox(10, 10, 10, V(-40, 0, 0)))
    hidden.ViewObject.Visibility = False
    view = Gui.ActiveDocument.ActiveView
    for kind in ("orthographic", "perspective"):
        if kind == "perspective":
            view.setCameraType("Perspective")
        else:
            view.setCameraType("Orthographic")
        view.viewIsometric()
        view.fitAll()
        pump(0.3)
        w, h = 160, 120
        mask_v = _view_alpha(view, w, h, str(tmp_path / ("v_%s.png" % kind)))
        items = render.scene_items(doc)
        assert {it.obj.Name for it in items} == {"Box", "Cyl"}  # 隐藏的不出现
        r, _ = _go(render, items, render.camera_from_view(view), w, h, "furnace", spp=16)
        mask_r = r.alpha() > 0.5
        r.stop()
        assert _iou(mask_v, mask_r) > 0.98, kind
    view.setCameraType("Orthographic")
    # 装配：两个零件放在装配里（各自带位置）
    doc2 = new_doc("Asm")
    asm = doc2.addObject("Assembly::AssemblyObject", "Assembly")
    a = _feat(doc2, "A", Part.makeBox(20, 20, 20))
    b = _feat(doc2, "B", Part.makeCylinder(6, 25))
    b.Placement.Base = V(40, 10, 0)
    asm.addObject(a)
    asm.addObject(b)
    doc2.recompute()
    view2 = Gui.getDocument(doc2.Name).ActiveView
    view2.viewIsometric()
    view2.fitAll()
    pump(0.3)
    mask_v = _view_alpha(view2, 160, 120, str(tmp_path / "asm.png"))
    items = render.scene_items(doc2)
    assert len(items) == 2
    r, _ = _go(render, items, render.camera_from_view(view2), 160, 120, "furnace", spp=16)
    assert _iou(mask_v, r.alpha() > 0.5) > 0.98
    r.stop()
    assert c is not None


# ---------------------------------------------------------------- 4 阴影
def test_shadow_shape_under_slanted_sun():
    import numpy as np
    import Part

    render = _need()
    doc = new_doc()
    box = _feat(doc, "Box", Part.makeBox(20, 20, 10, V(10, 30, 0)))
    render.set_appearance(box, "matte", (0.5, 0.5, 0.5))
    floor = [(-0.05, -0.05, 0), (0.15, -0.05, 0), (0.15, 0.15, 0), (-0.05, 0.15, 0)]
    extra = [("ground", [(x, y, z) for x, y, z in floor], [(0, 1, 2), (0, 2, 3)],
              ["scene.materials.ground_mat.type = matte", "scene.materials.ground_mat.kd = 0.8 0.8 0.8"])]
    # 光沿 (1, 0, −1) 方向斜照：阴影 = 方块往 +x 推 10（= 高度）；每 mm 4 个像素，边上半像素的影响小
    N = 320
    cfg, _ = render.build(render.scene_items(doc), _ortho((40, 40, 500), (0, 0, -1), (0, 1, 0), 80), N, N,
                          "distant", "preview", False, False, spp=32, seconds=120, extra_meshes=extra)
    r = render.Render(cfg, N, N).start().wait()
    rgb = r.rgb()
    r.stop()
    lum = rgb.mean(axis=2)
    # 像素 → 世界坐标（mm）：x = (j + 0.5) / 4，y = 80 − (i + 0.5) / 4
    lit = np.median(lum[240:300, 20:80])
    shadow = lum < 0.5 * lit
    xs = (np.arange(N) + 0.5) * 80 / N
    ys = 80 - (np.arange(N) + 0.5) * 80 / N
    X, Y = np.meshgrid(xs, ys)
    want = (X > 30) & (X < 40) & (Y > 30) & (Y < 50)  # 地面上露出来的阴影（方块顶面右边那一条）
    assert _iou(shadow, want) > 0.95


# ---------------------------------------------------------------- 5 外观、按材料自动配外观
def test_appearance_by_material_and_face():
    import FreeCAD
    import Part

    render = _need()
    doc = new_doc()
    objs = {}
    for i, (nm, want) in enumerate((("S235JR", "steel"), ("AlMg3", "aluminium"), ("Copper-Generic", "copper"),
                                    ("PLA-Generic", "plastic_glossy"))):
        o = _feat(doc, "P%d" % i, Part.makeBox(5, 5, 5, V(10 * i, 0, 0)))
        try:
            import Materials

            mm = Materials.MaterialManager()
            mat = [m for m in mm.Materials.values() if m.Name == nm]
            if mat:
                o.ShapeMaterial = mat[0]
        except Exception:
            pass
        objs[o.Name] = (o, nm, want)
    for o, nm, want in objs.values():
        if render._material_name(o) == nm:
            assert render.appearance_of(o)[0] == want, nm
        assert render.appearance_for_material(nm) == want
    o = objs["P0"][0]
    render.set_appearance(o, "chrome")
    render.set_appearance(o, "rubber", (0.1, 0.1, 0.1), face="Face6")
    assert render.appearance_of(o)[0] == "chrome"
    assert render.appearance_of(o, "Face6")[0] == "rubber" and render.appearance_of(o, "Face1")[0] == "chrome"
    _cfg, info = render.build(render.scene_items(doc), _ortho((20, 2, 200), (0, 0, -1), (0, 1, 0), 60), 32, 32,
                              "studio", spp=4, seconds=30)
    keys = {k for k, _c in info["materials"]}
    assert {"chrome", "rubber"} <= keys
    assert FreeCAD.ActiveDocument is doc


def test_appearance_command_and_render_dialog(tmp_path):
    import FreeCADGui as Gui
    import Part
    from PySide import QtCore

    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest
    render = _need()
    doc = new_doc()
    o = _feat(doc, "Box", Part.makeBox(30, 20, 10))
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(o)
    render.ASK["appearance"] = lambda *a, **k: ("copper", (0.95, 0.64, 0.54))
    try:
        Gui.runCommand("WQ_Appearance")
    finally:
        render.ASK["appearance"] = render._ask_appearance
    assert o.WQAppearance == "copper"
    Gui.ActiveDocument.ActiveView.viewIsometric()
    Gui.ActiveDocument.ActiveView.fitAll()
    Gui.runCommand("WQ_Render")
    d = render._DIALOG["d"]
    d.quality.setCurrentIndex(0)
    QtTest.QTest.mouseClick(d.b_start, QtCore.Qt.LeftButton)
    for _ in range(60):
        pump(0.25)
        if getattr(d, "last", {}).get("pass", 0) > 0:
            break
    QtTest.QTest.mouseClick(d.b_stop, QtCore.Qt.LeftButton)
    pump(0.3)
    assert d.last["pass"] > 0 and d.label.pixmap() is not None and not d.label.pixmap().isNull()
    out = str(tmp_path / "r.png")
    render.ASK_SAVE["fn"] = lambda: out
    try:
        QtTest.QTest.mouseClick(d.b_save, QtCore.Qt.LeftButton)
    finally:
        render.ASK_SAVE["fn"] = render._ask_save
    assert os.path.getsize(out) > 1000
    d.dlg.close()


# ---------------------------------------------------------------- 6 转台动画
def test_turntable_half_turn_mirrors(tmp_path):
    import numpy as np
    import Part
    from PySide import QtGui

    render = _need()
    doc = new_doc()
    _feat(doc, "L", Part.makeBox(40, 10, 10).fuse(Part.makeBox(10, 10, 30)))  # L 形，左右不对称
    cam = _ortho((20, -300, 15), (0, 1, 0), (0, 0, 1), 80)
    frames, mp4 = render.turntable(doc, cam, n=4, w=64, h=48, scene="furnace", out=str(tmp_path / "t.mp4"), spp=8,
                                   denoise=False)
    assert len(frames) == 4

    def mask(p):
        img = QtGui.QImage(p).convertToFormat(QtGui.QImage.Format_RGB888)
        a = np.frombuffer(bytes(img.constBits())[: 64 * 48 * 3], dtype=np.uint8).reshape(48, 64, 3).mean(axis=2)
        return a < 200  # 白炉背景是白的

    m0, m2 = mask(frames[0]), mask(frames[2])
    assert _iou(m0[:, ::-1], m2) > 0.9  # 转 180°，从前面看左右镜像
    if render.ffmpeg():
        assert mp4 and os.path.getsize(mp4) > 1000
    assert math is not None
