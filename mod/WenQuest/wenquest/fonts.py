"""图纸上的中文字体（细则-对标SW-27 第 5 项，平缝机卡点 13）：国标写长仿宋（GB/T 14691）。

先用电脑上装的仿宋；没有就用随问渠带的朱雀仿宋（github.com/TrionesType/zhuque，SIL OFL 1.1，许可证在 licenses/），
再没有就宋体。**一段话只用一种字体**：选中的字体缺字就整段换下一种，不混排（FreeCAD 缺省的 osifont 没有汉字，
会逐字回退成另一种字形）。字体文件 8.8 MB 不进 git：打包时下载核对，开发时 fetch() 下载到用户目录。

用之前改三处（OFL 允许改，改过的另取名字“WenQuest Fangsong”）：
- 去掉自动排版替换（GSUB）：它把数字换成旧式数字，“1”像大写 I，图上“C1”会看成“CI”；去掉后就是普通数字；
- “1”补一笔斜钩（自己画的），和大写 I 分得开；
- 名字不带括号：FreeCAD 把字体名原样拼进网页样式，带括号时后面的字号会丢，字缩成 1 mm。
"""

import hashlib
import os

ZHUQUE = "WenQuest Fangsong"
FILE = "WenQuestFangsong-Regular.ttf"
SOURCE_FILE = "ZhuqueFangsong-Regular.ttf"
VERSION = "v0.212"
URL = "https://github.com/TrionesType/zhuque/releases/download/{0}/ZhuqueFangsong-{0}.zip".format(VERSION)
SHA256 = "558c62730844fe54ba220146ed62f859d4e2880188d92d985f8921c6e3743bc4"
CANDIDATES = ("FangSong", "仿宋", "FangSong_GB2312", "仿宋_GB2312", ZHUQUE, "SimSun", "宋体", "Noto Serif CJK SC",
              "Noto Sans CJK SC", "Microsoft YaHei")
_loaded = None


def dirs():
    here = os.path.dirname(os.path.abspath(__file__))
    out = [os.path.join(os.path.dirname(here), "Resources", "fonts")]
    try:
        import FreeCAD

        out.append(os.path.join(FreeCAD.getUserAppDataDir(), "WenQuest", "fonts"))
    except Exception:
        pass
    if os.environ.get("WQ_FONT_DIR"):
        out.insert(0, os.environ["WQ_FONT_DIR"])
    return out


def path():
    for d in dirs():
        p = os.path.join(d, FILE)
        if os.path.isfile(p):
            return p
    return None


def _flag_one(f):
    """数字 1 左上的平衬线换成斜钩。原文件核对过 SHA-256，轮廓点的次序是固定的：第 5–14 点是那段衬线。"""
    from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates

    g = f["glyf"]["one"]
    pts, flags = [tuple(p) for p in g.coordinates], list(g.flags)
    if len(pts) != 36 or pts[4] != (146, 469) or pts[14] != (150, 580):
        raise ValueError("Zhuque Fangsong: unexpected outline of the digit 1")
    pts[5:14] = [(146, 492), (40, 418), (18, 456)]
    flags[5:14] = [1, 1, 1]
    g.coordinates = GlyphCoordinates(pts)
    g.flags = type(g.flags)(g.flags.typecode, flags) if hasattr(g.flags, "typecode") else bytearray(flags)
    g.endPtsOfContours = [len(pts) - 1]
    if hasattr(g, "program"):
        g.program.fromBytecode(b"")
    g.recalcBounds(f["glyf"])
    f["hmtx"]["one"] = (f["hmtx"]["one"][0], g.xMin)


def make(data, out):
    """朱雀仿宋原文件（bytes）→ 问渠用的改名版。"""
    import io

    from fontTools.ttLib import TTFont

    f = TTFont(io.BytesIO(data))
    if "GSUB" in f:
        del f["GSUB"]
    _flag_one(f)
    for n in list(f["name"].names):
        if n.nameID in (1, 16):
            f["name"].setName(ZHUQUE, n.nameID, n.platformID, n.platEncID, n.langID)
        elif n.nameID == 4:
            f["name"].setName(ZHUQUE + " Regular", 4, n.platformID, n.platEncID, n.langID)
        elif n.nameID == 6:
            f["name"].setName("WenQuestFangsong-Regular", 6, n.platformID, n.platEncID, n.langID)
        elif n.nameID == 3:
            f["name"].setName("WenQuestFangsong " + VERSION, 3, n.platformID, n.platEncID, n.langID)
    f.save(out)


def fetch(dest=None):
    """下载朱雀仿宋、核对 SHA-256、改成问渠用的版本，放到 dest。返回文件路径。"""
    import io
    import urllib.request
    import zipfile

    dest = dest or dirs()[-1]
    os.makedirs(dest, exist_ok=True)
    p = os.path.join(dest, FILE)
    if os.path.isfile(p):
        return p
    with urllib.request.urlopen(URL, timeout=120) as r:
        data = zipfile.ZipFile(io.BytesIO(r.read())).read(SOURCE_FILE)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise IOError("Zhuque Fangsong checksum mismatch")
    make(data, p + ".part")
    os.replace(p + ".part", p)
    return p


def load():
    """把随问渠带的朱雀仿宋交给 Qt（只在这个程序里能用，不装进系统）。返回能不能用。"""
    global _loaded
    if _loaded:
        return True
    p = path()
    if p is None:
        return False
    from PySide import QtGui

    _loaded = QtGui.QFontDatabase.addApplicationFont(p) >= 0
    return _loaded


_mapped = None      # (对应到的字体, 那时随带的仿宋装上了没有)


def map_svg_fonts():
    """标题栏模板、明细表是 SVG，里面写着“仿宋, 宋体, …”一串备用字体；Qt 不认这种写法，会逐字乱配（Windows 上
    “处数”两个字粗细不一样）。告诉 Qt 这一串就是哪一种字体。"""
    global _mapped
    if _mapped and _mapped[1] == load():      # 每 3 秒会来一次：没变化就不再查字体库
        return True
    f = cjk_font()
    if f is None:
        return False
    from PySide import QtGui

    from . import bom, drawtables, gbsheets

    for stack in {gbsheets.FONT, bom.FONT, drawtables.FONT}:
        QtGui.QFont.removeSubstitutions(stack)        # 仿宋后来才装上：换掉原来对应的宋体
        QtGui.QFont.insertSubstitutions(stack, [f])
    from . import isosheets

    if "osifont" in _families():                          # ISO 图框全是英文：用工程字体，不套中文字体
        QtGui.QFont.removeSubstitutions(isosheets.FONT)
        QtGui.QFont.insertSubstitutions(isosheets.FONT, ["osifont"])
    _mapped = (f, load())
    return True


def _families():
    from PySide import QtGui

    try:
        return set(QtGui.QFontDatabase.families())
    except TypeError:
        return set(QtGui.QFontDatabase().families())


def covers(family, text):
    from PySide import QtGui

    fm = QtGui.QFontMetrics(QtGui.QFont(family))
    return all(c.isspace() or fm.inFontUcs4(ord(c)) for c in set(text))


def has_cjk(text):
    return any("\u3400" <= c <= "\u9fff" for c in text)


def cjk_font(text="国"):
    """能把这段话写全的第一种字体。"""
    load()
    fams = _families()
    for f in CANDIDATES:
        if f in fams and covers(f, text):
            return f
    return None


def fix_page_notes(page):
    """图纸上的中文注释还是缺省 osifont 的，换成仿宋（命令区每 3 秒一次，和标题栏自动填一起）。用户自己选了别的字体不动。"""
    map_svg_fonts()
    n = 0
    for o in page.Views:
        if o.TypeId == "TechDraw::DrawViewAnnotation" and o.Font == "osifont":
            text = "".join(o.Text)
            if has_cjk(text):
                f = cjk_font(text)
                if f:
                    o.Font = f
                    n += 1
    if n:
        page.Document.recompute()
    return n
