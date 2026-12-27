"""关节模组 J3 的正式产品照：渲染（问渠渲染引擎）→ 换干净背景 → 爆炸图标零件名。

用法（带 pyluxcore、FreeCAD 的 Python；环境图文件夹用 WQ_HDRI_DIR）：
    python tools/render_joint.py render hero  <J3-module.FCStd> <零件库目录 data/library> <out.png> [秒]
    python tools/render_joint.py render expl  <J3-module.FCStd> <零件库目录 data/library> <out.png> [秒]
    python3 tools/render_joint.py finish hero <raw.png> <out.png>          # 要 opencv、numpy
    python3 tools/render_joint.py finish expl <raw.png> <out.png> <中文字体.ttc>
电机、减速器的孔、止口、轴照样本；外壳分缝、散热筋、插头电缆是示意（mod/WenQuest/tests/joint_show.py）。
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.join(os.path.dirname(HERE), "mod", "WenQuest")
SIZE = {"hero": (1920, 1200), "expl": (1920, 1000)}
NAMES = [("screw", "内六角螺钉 M8×12", "GB/T 70.1，8 个"), ("custom_part", "输出法兰", "WQ-C5-J3-01，AI 设计"), ("J3 seat", "安装座", "WQ-C5-J3-02"),
         ("reducer", "谐波减速器", "CSF-25-100-2UH"), ("motor", "伺服电机", "SGM7J-02A")]


def render(kind, module, library, out, seconds):
    sys.path[:0] = [MOD, os.path.join(MOD, "tests")]
    import pyluxcore

    pyluxcore.Init()
    import FreeCAD as App
    import joint_show as J
    import numpy as np
    from wenquest import render as R

    def lib(cid):
        with open(os.path.join(library, cid.split(".")[0], cid + ".json"), encoding="utf-8") as f:
            return json.load(f)

    ps = J.parts(lib, App.openDocument(module), explode=kind == "expl")
    doc = App.newDocument("Show")
    box = {}
    for g, n, sh, k, c in ps:
        o = doc.addObject("Part::Feature", "P")
        o.Shape, o.Label = sh, n
        R.set_appearance(o, k, c)
        box.setdefault(g, App.BoundBox()).add(sh.BoundBox)
    items = [R.Item(o.Label, o.Shape, o) for o in doc.Objects]
    bb = R.bbox(items)
    cam = J.camera(bb) if kind == "hero" else J.camera(bb, az=-32, dist=4.4)
    w, h = SIZE[kind]
    cfg, _info = R.build(items, cam, w, h, "hdri:brown_photostudio_02" if kind == "hero" else "white", "normal", True, True, spp=8192, seconds=seconds)
    r = R.Render(cfg, w, h).start().wait(timeout=seconds + 600)
    r.save(out)
    np.save(out + ".a.npy", r.alpha().astype("f4"))
    # 各件在画面上的位置（标注用）：包围盒 8 个角投影
    import math

    z, up = cam["dir"], cam["up"]
    x = z.cross(up).normalize()
    y = x.cross(z)
    f = h / 2 / math.tan(math.radians(cam["fov"]) / 2)
    place = {}
    for g, b in box.items():
        q = [App.Vector(i, j, k) - cam["pos"] for i in (b.XMin, b.XMax) for j in (b.YMin, b.YMax) for k in (b.ZMin, b.ZMax)]
        px = [(w / 2 + f * v.dot(x) / v.dot(z), h / 2 - f * v.dot(y) / v.dot(z)) for v in q]
        place[g] = [min(p[0] for p in px), min(p[1] for p in px), max(p[0] for p in px), max(p[1] for p in px)]
    with open(out + ".json", "w") as fh:
        json.dump(place, fh)
    sys.stdout.flush()
    os._exit(0)


def finish_hero(raw, out):
    """环境图只留在金属的反光里，背景换成浅灰渐变，保留地面阴影"""
    import cv2
    import numpy as np

    im, a = cv2.imread(raw).astype("f4") / 255, np.load(raw + ".a.npy")
    h, w = a.shape
    k3 = np.ones((3, 3), "u1")
    m = cv2.morphologyEx((a > 0.985).astype("u1"), cv2.MORPH_OPEN, k3)
    n, lab, st, _c = cv2.connectedComponentsWithStats(m)
    m = np.isin(lab, [i for i in range(1, n) if st[i, 4] > 400]).astype("u1")
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), "u1"))
    k = cv2.erode(m, k3).astype("f4")                                     # 边上一圈混了旧背景：用里面的颜色补
    fill = cv2.GaussianBlur(im * k[..., None], (0, 0), 1.6) / np.maximum(cv2.GaussianBlur(k, (0, 0), 1.6)[..., None], 1e-4)
    col = np.where(k[..., None] > 0, im, fill)
    sh = cv2.GaussianBlur(np.where(m > 0, 0, a), (0, 0), 7) / np.maximum(cv2.GaussianBlur((1 - m).astype("f4"), (0, 0), 7), 1e-3)
    y, x = np.linspace(0, 1, h, dtype="f4")[:, None, None], np.linspace(-1, 1, w, dtype="f4")[None, :, None]
    t = np.clip((y - .25) / .45, 0, 1)
    t = t * t * (3 - 2 * t)
    bg = (np.array([.80, .775, .755], "f4") * (1 - t) + np.array([.97, .965, .96], "f4") * t) * (1 - .07 * x * x)
    bg = bg * (1 - .85 * np.clip(sh, 0, 1)[..., None])
    al = cv2.GaussianBlur(m.astype("f4"), (0, 0), .7)[..., None]
    r = np.clip(np.clip(col * 1.18, 0, 1) * al + bg * (1 - al), 0, 1) * 255 + np.random.default_rng(1).uniform(-.5, .5, (h, w, 3))
    cv2.imwrite(out, np.clip(r, 0, 255).astype("u1"))


def finish_expl(raw, out, font):
    from PIL import Image, ImageDraw, ImageFont

    im = Image.open(raw).convert("RGB")
    d = ImageDraw.Draw(im)
    big, small = ImageFont.truetype(font, 30), ImageFont.truetype(font, 22)
    with open(raw + ".json") as f:
        place = json.load(f)
    y0 = im.height - 118
    for g, name, sub in NAMES:
        x0, _t, x1, y1 = place[g]
        cx = max(150, min(im.width - 130, (x0 + x1) / 2 if g != "motor" else x0 + (x1 - x0) * .38))
        up = g == "custom_part"                       # 法兰和螺钉挨得近：法兰的名字放上面
        cx -= 40 if up else 0
        yt = _t - 130 if up else y0
        d.line([(cx, _t - 44), (cx, _t - 12)] if up else [(cx, min(y1 + 14, y0 - 30)), (cx, y0 - 10)], fill=(150, 155, 162), width=2)
        for t, ft, y, c in ((name, big, yt, (38, 42, 48)), (sub, small, yt + 42, (105, 110, 118))):
            d.text((cx - d.textlength(t, font=ft) / 2, y), t, font=ft, fill=c)
    im.save(out)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "render":
        render(a[1], a[2], a[3], a[4], int(a[5]) if len(a) > 5 else 200)
    elif a[1] == "hero":
        finish_hero(a[2], a[3])
    else:
        finish_expl(a[2], a[3], a[4])
