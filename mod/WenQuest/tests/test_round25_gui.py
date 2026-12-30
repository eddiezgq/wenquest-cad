"""第二十五轮（细则-对标SW-25）：草图图片描图（2.9）、贴图与场景库（1.12）。数值和手算对照，新命令点命令区按钮。"""

import os
import struct
import zlib

import pytest

from fcutil import close_all, new_doc, pump

from test_round15b_gui import _click
from test_round20_gui import _body, _edit, _leave, _sketch
from wenquest.fcapi import global_placement

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    yield
    try:
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        if Gui.ActiveDocument is not None:
            Gui.ActiveDocument.resetEdit()
    except Exception:
        pass
    close_all()


def png(path, w, h, rgb):
    """写一张纯色 PNG（不靠任何图像库）。"""
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def ch(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b""))
    return path


# ---------------------------------------------------------------- 2.9
def test_sketch_picture_on_plane_scaled_by_line_and_follows_sketch(tmp_path):
    """草图（XZ 面，偏 10）编辑时点“草图图片”：200 × 100 像素的图铺成宽 100、高 50，落在草图平面上；
    沿图画一条 40 长的线，“图片定比例”输入 50 → 比例 1.25，图宽 125，线长 50，图上原线终点处的点离起点正好 50；
    实体挪走、转 30°，图片跟着草图走。"""
    import FreeCAD
    import FreeCADGui as Gui
    import Part

    from wenquest import sketch_image

    V = FreeCAD.Vector
    path = png(str(tmp_path / "pic.png"), 200, 100, (200, 40, 40))
    doc = new_doc("SketchPic")
    body = _body(doc)
    sk = _sketch(body, "XZ", offset=10.0)
    sk.addGeometry(Part.LineSegment(V(-20, 0, 0), V(20, 0, 0)))
    _edit(sk)
    keep = dict(sketch_image.ASK)
    sketch_image.ASK["file"] = lambda: path
    sketch_image.ASK["number"] = lambda title, default: 50.0
    try:
        _click("sketch", "WQ_SketchPicture")
        imgs = sketch_image.images_of(sk)
        assert len(imgs) == 1
        img = imgs[0]
        assert abs(img.XSize.Value - 100) < 1e-9 and abs(img.YSize.Value - 50) < 1e-9
        gp = global_placement(sk)
        n, o = gp.Rotation.multVec(V(0, 0, 1)), gp.Base
        for p in (V(0, 0, 0), V(50, 25, 0), V(-50, -25, 0)):
            assert abs((img.Placement.multVec(p) - o).dot(n)) < 1e-6     # 在草图平面上
        local_p1 = img.WQ_Local.inverse().multVec(V(20, 0, 0))          # 图上原来在线终点的那一点
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, sk.Name, "Edge1")
        pump(0.3)
        _click("sketch", "WQ_ScalePicture")
    finally:
        sketch_image.ASK.clear()
        sketch_image.ASK.update(keep)
    k = 50.0 / 40.0
    assert abs(img.XSize.Value - 125) < 1e-9 and abs(sk.Geometry[0].length() - 50) < 1e-6
    p1 = img.WQ_Local.multVec(local_p1 * k)
    assert abs((p1 - V(-20, 0, 0)).Length - 50) / 50 < 1e-3                # 定比例误差 < 0.1 %
    _leave()
    body.Placement = FreeCAD.Placement(V(30, -10, 5), FreeCAD.Rotation(V(0, 0, 1), 30))
    doc.recompute()
    gp = global_placement(sk)
    assert (img.Placement.Base - gp.multVec(img.WQ_Local.Base)).Length < 1e-6
    assert os.path.exists(img.ImageFile)


# ---------------------------------------------------------------- 1.12
def png_rgba(path, w, h, fn):
    """fn(x, y) → (r, g, b, a)，y = 0 是图片最上一行。"""
    rows = []
    for y in range(h):
        rows.append(b"\x00" + b"".join(bytes(fn(x, y)) for x in range(w)))

    def ch(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + ch(b"IDAT", zlib.compress(b"".join(rows))) + ch(b"IEND", b""))
    return path


GREEN, BLUE = (30, 200, 60, 255), (40, 60, 220, 255)


def _decal_png(tmp_path):
    """40 × 20 像素：上半透明，下半左绿右蓝。"""
    return png_rgba(str(tmp_path / "decal.png"), 40, 20,
                    lambda x, y: (0, 0, 0, 0) if y < 10 else (GREEN if x < 20 else BLUE))


def _box_with_decal(tmp_path):
    import FreeCAD
    import FreeCADGui as Gui

    from wenquest import decal

    doc = new_doc("Decal")
    b = doc.addObject("Part::Box", "Box")
    b.Length, b.Width, b.Height = 100, 60, 10
    doc.recompute()
    top = [i for i, f in enumerate(b.Shape.Faces) if abs(f.CenterOfMass.z - 10) < 1e-6][0] + 1
    path = _decal_png(tmp_path)
    keep = dict(decal.ASK)
    decal.ASK["file"] = lambda: path
    decal.ASK["numbers"] = lambda title, fields: [40.0, 0.0, 0.0, 0.0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, b.Name, "Face%d" % top)
    pump(0.3)
    try:
        _click("render", "WQ_Decal")
    finally:
        decal.ASK.clear()
        decal.ASK.update(keep)
    ds = decal.decals_of(doc)
    assert len(ds) == 1
    return doc, b, ds[0], FreeCAD


def test_decal_mesh_and_3d_view(tmp_path):
    """100 × 60 × 10 方块顶面贴 40 宽的图（40 × 20 像素 → 高 20）：贴图四角 (30,20)…(70,40)、离面 0.01；
    3D 视图俯视截图：贴图左下是绿、右下是蓝、上半透明处是方块本色；体积不变（不改几何）。"""
    from PySide import QtGui

    from wenquest import decal

    doc, b, d, FreeCAD = _box_with_decal(tmp_path)
    pts, tris, uvs, _n = decal.mesh(d)
    want = [(30, 20), (70, 20), (70, 40), (30, 40)]
    assert all(abs(p.x - x) < 1e-6 and abs(p.y - y) < 1e-6 and abs(p.z - 10.01) < 1e-6 for p, (x, y) in zip(pts, want))
    assert abs(b.Shape.Volume - 60000) < 1e-6
    import FreeCADGui as Gui

    v = Gui.ActiveDocument.ActiveView
    v.viewTop()
    v.setCameraType("Orthographic")
    cam = v.getCameraNode()
    cam.position.setValue(50, 30, 200)
    cam.height.setValue(80)
    pump(0.5)
    out = str(tmp_path / "view.png")
    v.saveImage(out, 400, 320, "White")
    im = QtGui.QImage(out)

    def at(x, y):  # 模型坐标 mm → 截图像素（400 × 320 对 100 × 80 mm）
        c = im.pixelColor(int(200 + (x - 50) * 4), int(160 - (y - 30) * 4))
        return c.red(), c.green(), c.blue()

    g, bl, top = at(40, 25), at(60, 25), at(50, 35)
    assert abs(g[0] - 30) < 25 and abs(g[1] - 200) < 25 and abs(g[2] - 60) < 25, g
    assert abs(bl[0] - 40) < 25 and abs(bl[1] - 60) < 25 and abs(bl[2] - 220) < 25, bl
    assert not (top[1] > 150 and top[0] < 80), top          # 透明处不是绿


def test_decal_render_colors(tmp_path):
    """均匀光（白炉）俯视正交渲染：贴图下半左绿右蓝，颜色和图片（线性化）差 < 10 %；上半透明处是方块本色 0.5。"""
    import numpy as np

    from wenquest import render

    if not render.available():
        pytest.skip("没装渲染引擎 pyluxcore")
    doc, b, d, FreeCAD = _box_with_decal(tmp_path)
    render.set_appearance(b, "matte", (0.5, 0.5, 0.5))
    V = FreeCAD.Vector
    cam = {"type": "orthographic", "pos": V(50, 30, 200), "dir": V(0, 0, -1), "up": V(0, 1, 0), "height": 80.0}
    cfg, _i = render.build(render.scene_items(doc), cam, 160, 128, "furnace", "preview", False, False, spp=64)
    r = render.Render(cfg, 160, 128).start().wait(180)
    rgb = r.rgb()
    r.stop()

    def reg(x, y):
        py, px = int(round(64 - (y - 30) * 1.6)), int(round(80 + (x - 50) * 1.6))
        return rgb[py - 3:py + 4, px - 6:px + 7].reshape(-1, 3).mean(0)

    lin = lambda c: np.array([(v / 255.0) ** 2.2 for v in c[:3]])  # noqa: E731
    for (x, y), c in (((40, 25), GREEN), ((60, 25), BLUE)):
        got, want = reg(x, y), lin(c)
        assert np.linalg.norm(got - want) / np.linalg.norm(want) < 0.10, (got, want)
    assert np.abs(reg(50, 35) - 0.5).max() < 0.05


def test_hdri_scene_library_renders(tmp_path, monkeypatch):
    """6 个环境图（Poly Haven，CC0）：下载（字节数核对）→ 都出现在渲染窗口的场景表里 → 每个都渲染出图：
    不全黑、各不相同；环境旋转 180° 后画面变了。"""
    from wenquest import hdri, render

    if not render.available():
        pytest.skip("没装渲染引擎 pyluxcore")
    if len(hdri.available()) < len(hdri.HDRIS):  # 装包里或用户目录里已有就不再下载
        d = os.environ.get("WQ_HDRI_DIR") or str(tmp_path / "hdri")
        monkeypatch.setenv("WQ_HDRI_DIR", d)
        for k, *_r in hdri.HDRIS:
            hdri.fetch(k, d)
    assert hdri.available() == [h[0] for h in hdri.HDRIS]
    keys = [k for k, _z, _e in render.scene_list()]
    assert all("hdri:" + h[0] in keys for h in hdri.HDRIS)
    import FreeCAD
    import Part

    V = FreeCAD.Vector
    doc = new_doc("Hdri")
    o = doc.addObject("Part::Feature", "Ball")
    o.Shape = Part.makeSphere(20)
    doc.recompute()
    render.set_appearance(o, "chrome")
    cam = {"type": "perspective", "pos": V(120, -120, 60), "dir": V(-1, 1, -0.5).normalize(), "up": V(0, 0, 1),
           "fov": 30}
    means = {}
    for k, *_r in hdri.HDRIS:
        cfg, _i = render.build(render.scene_items(doc), cam, 96, 72, "hdri:" + k, "preview", False, True, spp=16)
        r = render.Render(cfg, 96, 72).start().wait(180)
        a = r.rgb()
        r.stop()
        assert a.mean() > 0.01 and a.std() > 0.005, k
        means[k] = a
    ks = list(means)
    for i in range(len(ks)):  # 两两比整张图（平均亮度可能碰巧相近，画面不会一样）
        for j in range(i + 1, len(ks)):
            assert abs(means[ks[i]] - means[ks[j]]).mean() > 0.01, (ks[i], ks[j])
    k0 = hdri.HDRIS[0][0]
    imgs = []
    for rot in (0.0, 180.0):
        render.ENV["rotation"] = rot
        try:
            cfg, _i = render.build(render.scene_items(doc), cam, 96, 72, "hdri:" + k0, "preview", False, False, spp=16)
            r = render.Render(cfg, 96, 72).start().wait(180)
            imgs.append(r.rgb())
            r.stop()
        finally:
            render.ENV["rotation"] = 0.0
    assert abs(imgs[0] - imgs[1]).mean() > 0.005
