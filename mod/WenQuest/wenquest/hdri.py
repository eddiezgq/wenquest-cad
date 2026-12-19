"""渲染场景库：HDRI 环境图（细则-对标SW-25，对标表 1.12）。

六张环境图都来自 Poly Haven（https://polyhaven.com），许可证 CC0（公有领域，可随安装包带、可商用、不用署名；
仍在 docs/对标实测/渲染/场景库出处.md 写明作者）。用 2K 的 .hdr（每张 5–7 MB），不放进 git：
安装包打包时下载到 <问渠模块>/Resources/hdri/（installer.yml），服务器测试时 fetch() 下载到缓存目录。
"""

import hashlib
import os

from .i18n import tr

LICENSE = "CC0 1.0 (Poly Haven)"
# 键, 中文, 英文, Poly Haven 资源名, 2K .hdr 字节数, 作者, 类别
HDRIS = [
    ("studio_small_09", "小摄影棚", "Small studio", "studio_small_09", 6312947, "Sergej Majboroda", "studio"),
    ("brown_photostudio_02", "暖色摄影棚", "Warm photo studio", "brown_photostudio_02", 6492863, "Sergej Majboroda", "studio"),
    ("kloofendal_sky", "晴空（无地面）", "Clear sky (no ground)", "kloofendal_48d_partly_cloudy_puresky", 5451493,
     "Greg Zaal, Jarod Guest", "outdoor"),
    ("noon_grass", "正午草地", "Noon grass", "noon_grass", 6367923, "Greg Zaal", "outdoor"),
    ("workshop", "工厂车间", "Workshop", "industrial_workshop_foundry", 6636267, "Dimitrios Savva, Jarod Guest", "indoor"),
    ("lebombo", "明亮室内", "Bright interior", "lebombo", 6010815, "Greg Zaal", "indoor"),
]
H = {h[0]: h for h in HDRIS}
URL = "https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/{}_2k.hdr"
THUMB = "https://cdn.polyhaven.com/asset_img/thumbs/{}.png?width=256&height=128"


def label(key):
    h = H[key]
    return tr("环境：" + h[1], "HDRI: " + h[2])


def filename(key):
    return H[key][3] + "_2k.hdr"


def dirs():
    here = os.path.dirname(os.path.abspath(__file__))
    out = [os.path.join(os.path.dirname(here), "Resources", "hdri")]
    try:
        import FreeCAD

        out.append(os.path.join(FreeCAD.getUserAppDataDir(), "WenQuest", "hdri"))
    except Exception:
        pass
    env = os.environ.get("WQ_HDRI_DIR")
    if env:
        out.insert(0, env)
    return out


def path(key, kind="hdr"):
    """已有的文件路径（hdr 或缩略图 png）；没有返回 None。"""
    name = filename(key) if kind == "hdr" else H[key][3] + "_thumb.png"
    for d in dirs():
        p = os.path.join(d, name)
        if os.path.isfile(p) and (kind != "hdr" or os.path.getsize(p) == H[key][4]):
            return p
    return None


def available():
    return [k for k, *_r in HDRIS if path(k)]


def fetch(key, dest=None, thumb=True):
    """下载一张环境图（和缩略图）到 dest（缺省用户数据目录）。返回 hdr 路径。字节数不对就报错。"""
    import urllib.request

    dest = dest or dirs()[-1]
    os.makedirs(dest, exist_ok=True)
    p = os.path.join(dest, filename(key))
    if not (os.path.isfile(p) and os.path.getsize(p) == H[key][4]):
        tmp = p + ".part"
        urllib.request.urlretrieve(URL.format(H[key][3]), tmp)
        if os.path.getsize(tmp) != H[key][4]:
            os.remove(tmp)
            raise IOError("HDRI {} size mismatch".format(key))
        os.replace(tmp, p)
    if thumb:
        t = os.path.join(dest, H[key][3] + "_thumb.png")
        if not os.path.isfile(t):
            try:
                urllib.request.urlretrieve(THUMB.format(H[key][3]), t)
            except Exception:
                pass
    return p


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
