"""第二十五轮（细则-对标SW-25）：草图图片描图（2.9）、贴图与场景库（1.12）。数值和手算对照，新命令点命令区按钮。"""

import os
import struct
import zlib

import pytest

from fcutil import close_all, new_doc, pump

from test_round15b_gui import _click
from test_round20_gui import _body, _edit, _leave, _sketch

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
        gp = sk.getGlobalPlacement()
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
    gp = sk.getGlobalPlacement()
    assert (img.Placement.Base - gp.multVec(img.WQ_Local.Base)).Length < 1e-6
    assert os.path.exists(img.ImageFile)
