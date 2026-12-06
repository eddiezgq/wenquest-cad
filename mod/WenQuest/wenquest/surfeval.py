"""曲率、斑马纹（细则-对标SW-7 第 3、4 步，对标表 9.3）。问渠自己做，不用 Curves 插件。

只是显示：在 3D 视图的场景里另挂一层（Coin 节点，稍微往前偏一点盖在原来的面上），不改模型、不改原来的颜色；
关掉就把这一层拿掉。颜色、条纹按面划分（三角网格）的顶点算，网格越细越准。

曲率的正负按“凸为正”（面法向朝外时，球面两个主曲率都是 +1/R）：OCC 的曲率是按曲面自身法向算的，
凸面为负，这里取反；面方向反了再取反一次（不用 Face.curvatureAt，补丁 03 改过它对反向面的约定）。

斑马纹：视线方向 d 经面法向 n 反射，r = d − 2(d·n)n；r 和视图“上”方向的夹角每 width 度换一种颜色。
同一个反射方向同一个颜色，所以接缝两边法向一样（G1）条纹就接得上；法向不一样（G0）条纹断开；
法向一样但弯曲快慢不一样（G1 不到 G2）条纹在接缝处拐折。
"""

import math

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
KINDS = [("Gauss", "高斯曲率", "Gaussian curvature"), ("Mean", "平均曲率", "Mean curvature"),
         ("Max", "最大主曲率", "Max principal curvature"), ("Min", "最小主曲率", "Min principal curvature")]
DEFLECTION = 0.2  # 面划分的弦高（mm）；越小越细
STRIPE_DEG = 10.0  # 斑马纹一条的宽度（反射方向转过的角度）

_OVERLAYS = {}


# ---------------------------------------------------------------- 计算（纯几何，测试直接用）
def mesh(face, deflection=DEFLECTION):
    """面 → (顶点, 三角形)。"""
    pts, tris = face.tessellate(deflection)
    return list(pts), [tuple(t) for t in tris]


def uv(face, p):
    return face.Surface.parameter(p)


def normal(face, p):
    u, v = uv(face, p)
    return face.normalAt(u, v)


def curvatures(face, p):
    """点 p 处 (k1, k2, 高斯, 平均)，k1 ≥ k2，凸为正。"""
    u, v = uv(face, p)
    s = face.Surface
    sgn = 1.0 if face.Orientation == "Reversed" else -1.0
    a, b = _curv(s, face, u, v)
    a, b = sgn * a, sgn * b
    k1, k2 = max(a, b), min(a, b)
    return k1, k2, k1 * k2, (k1 + k2) / 2


def _curv(s, face, u, v):
    """(Max, Min)。奇点（如球的两极）上没定义：往面里挪一点点再取（极限值）。"""
    try:
        return s.curvature(u, v, "Max"), s.curvature(u, v, "Min")
    except Exception:
        pass
    u0, u1, v0, v1 = face.ParameterRange
    eps = 1e-6
    for du, dv in ((0, eps), (0, -eps), (eps, 0), (-eps, 0), (eps, eps), (-eps, -eps)):
        uu = min(max(u + du * (u1 - u0), u0), u1)
        vv = min(max(v + dv * (v1 - v0), v0), v1)
        try:
            return s.curvature(uu, vv, "Max"), s.curvature(uu, vv, "Min")
        except Exception:
            continue
    raise RuntimeError("no curvature at ({}, {})".format(u, v))


def curvature(face, p, kind="Gauss"):
    k1, k2, g, m = curvatures(face, p)
    return {"Max": k1, "Min": k2, "Gauss": g, "Mean": m}[kind]


def reflect(d, n):
    return d - n * (2 * d.dot(n))


def zebra_angle(n, d, up):
    """反射方向和“上”方向的夹角（度）。"""
    r = reflect(d, n)
    c = max(-1.0, min(1.0, r.dot(up) / (r.Length * up.Length)))
    return math.degrees(math.acos(c))


def stripe(angle, width=STRIPE_DEG):
    """0 = 黑，1 = 白。"""
    return int(math.floor(angle / width)) % 2


def colormap(t):
    """0 → 蓝，0.25 → 青，0.5 → 绿，0.75 → 黄，1 → 红。"""
    t = max(0.0, min(1.0, t))
    stops = [(0.0, (0.0, 0.0, 1.0)), (0.25, (0.0, 1.0, 1.0)), (0.5, (0.0, 1.0, 0.0)), (0.75, (1.0, 1.0, 0.0)),
             (1.0, (1.0, 0.0, 0.0))]
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            f = (t - t0) / (t1 - t0)
            return tuple(a + (b - a) * f for a, b in zip(c0, c1))
    return stops[-1][1]


def _faces(obj, subs):
    subs = [s for s in (subs or []) if s.startswith("Face")]
    return [obj.Shape.getElement(s) for s in subs] if subs else list(obj.Shape.Faces)


def curvature_data(obj, subs=None, kind="Gauss", deflection=DEFLECTION):
    """{points, tris, values, lo, hi}：各面顶点上的曲率。"""
    pts, tris, vals = [], [], []
    for f in _faces(obj, subs):
        p, t = mesh(f, deflection)
        base = len(pts)
        pts += p
        tris += [(a + base, b + base, c + base) for a, b, c in t]
        vals += [curvature(f, q, kind) for q in p]
    return {"points": pts, "tris": tris, "values": vals, "lo": min(vals) if vals else None,
            "hi": max(vals) if vals else None, "kind": kind}


def colors_for(values, lo, hi):
    span = hi - lo
    if span <= 1e-12 * max(1.0, abs(hi), abs(lo)):  # 处处一样：一种颜色（绿）
        return [colormap(0.5)] * len(values)
    return [colormap((v - lo) / span) for v in values]


def zebra_data(obj, subs=None, deflection=DEFLECTION):
    pts, tris, nors = [], [], []
    for f in _faces(obj, subs):
        p, t = mesh(f, deflection)
        base = len(pts)
        pts += p
        tris += [(a + base, b + base, c + base) for a, b, c in t]
        nors += [normal(f, q) for q in p]
    return {"points": pts, "tris": tris, "normals": nors}


def zebra_coords(normals, d, up, width=STRIPE_DEG):
    """每个顶点的纹理坐标 s：一个纹理周期 = 黑白各一条。"""
    return [zebra_angle(n, d, up) / (2 * width) for n in normals]


# ---------------------------------------------------------------- 显示（Coin 场景里的一层）
def _view(doc=None):
    import FreeCADGui as Gui

    gd = Gui.getDocument(doc.Name) if doc is not None else Gui.ActiveDocument
    return gd.ActiveView if gd is not None else None


def camera_dirs(view):
    """(视线方向, 上方向)，全局坐标。"""
    from pivy import coin

    rot = view.getCameraNode().orientation.getValue()
    d = rot.multVec(coin.SbVec3f(0, 0, -1))
    u = rot.multVec(coin.SbVec3f(0, 1, 0))
    return V(*d.getValue()), V(*u.getValue())


def _mesh_nodes(sep, data):
    from pivy import coin

    off = coin.SoPolygonOffset()  # 往前偏一点，盖在原来的面上
    off.factor = -2.0
    off.units = -2.0
    sep.addChild(off)
    co = coin.SoCoordinate3()
    co.point.setValues(0, len(data["points"]), [(p.x, p.y, p.z) for p in data["points"]])
    return co


def _faceset(data):
    from pivy import coin

    fs = coin.SoIndexedFaceSet()
    idx = []
    for a, b, c in data["tris"]:
        idx += [a, b, c, -1]
    fs.coordIndex.setValues(0, len(idx), idx)
    return fs


class Overlay:
    """一个对象上的一层显示。mode = 'curvature' | 'zebra'。"""

    def __init__(self, obj, subs, mode, **kw):
        from pivy import coin

        self.obj, self.subs, self.mode, self.kw = obj, list(subs or []), mode, kw
        self.view = _view(obj.Document)
        self.sep = coin.SoSeparator()
        self.sep.setName("WQ_" + mode)
        self.sensor = None
        self.legend = None
        if mode == "curvature":
            self._curvature()
        elif mode == "zebra":
            self._zebra()
        else:
            self._colors()
        self.view.getSceneGraph().addChild(self.sep)

    def _curvature(self):
        from pivy import coin

        self.data = d = curvature_data(self.obj, self.subs, self.kw.get("kind", "Gauss"),
                                       self.kw.get("deflection", DEFLECTION))
        co = _mesh_nodes(self.sep, d)
        lm = coin.SoLightModel()
        lm.model = coin.SoLightModel.BASE_COLOR  # 颜色就是曲率，不受灯光影响
        self.sep.addChild(lm)
        self.colors = colors_for(d["values"], d["lo"], d["hi"])
        mat = coin.SoMaterial()
        mat.diffuseColor.setValues(0, len(self.colors), self.colors)
        mb = coin.SoMaterialBinding()
        mb.value = coin.SoMaterialBinding.PER_VERTEX_INDEXED
        self.sep.addChild(mat)
        self.sep.addChild(mb)
        self.sep.addChild(co)
        self.sep.addChild(_faceset(d))
        self.legend = _legend(self.view, d["kind"], d["lo"], d["hi"])

    def _colors(self):
        """别的分析（拔模、厚度、底切、对称）：kw 里给好 data = {points, tris, colors}、图例 legend = (标题, [(颜色, 文字)])。"""
        from pivy import coin

        self.data = d = self.kw["data"]
        co = _mesh_nodes(self.sep, d)
        lm = coin.SoLightModel()
        lm.model = coin.SoLightModel.BASE_COLOR
        self.sep.addChild(lm)
        self.colors = d["colors"]
        mat = coin.SoMaterial()
        mat.diffuseColor.setValues(0, len(self.colors), self.colors)
        mb = coin.SoMaterialBinding()
        mb.value = coin.SoMaterialBinding.PER_VERTEX_INDEXED
        self.sep.addChild(mat)
        self.sep.addChild(mb)
        self.sep.addChild(co)
        self.sep.addChild(_faceset(d))
        title, items = self.kw.get("legend", ("", []))
        self.legend = legend_items(self.view, title, items, self.kw.get("export"))

    def _zebra(self):
        from pivy import coin

        self.width = self.kw.get("width", STRIPE_DEG)
        self.data = d = zebra_data(self.obj, self.subs, self.kw.get("deflection", DEFLECTION))
        co = _mesh_nodes(self.sep, d)
        lm = coin.SoLightModel()
        lm.model = coin.SoLightModel.BASE_COLOR
        self.sep.addChild(lm)
        tex = coin.SoTexture2()
        n = 64
        img = bytes(([0] * (n // 2) + [255] * (n // 2)))  # 一个周期：半黑半白
        tex.image.setValue(coin.SbVec2s(n, 1), 1, img)
        tex.wrapS = coin.SoTexture2.REPEAT
        tex.wrapT = coin.SoTexture2.REPEAT
        tex.model = coin.SoTexture2.REPLACE
        self.sep.addChild(tex)
        self.tc = coin.SoTextureCoordinate2()
        self.sep.addChild(self.tc)
        tb = coin.SoTextureCoordinateBinding()
        tb.value = coin.SoTextureCoordinateBinding.PER_VERTEX_INDEXED
        self.sep.addChild(tb)
        self.sep.addChild(co)
        self.sep.addChild(_faceset(d))
        self.update()
        cam = self.view.getCameraNode()
        self.sensor = coin.SoFieldSensor(lambda *_a: self.update(), None)
        self.sensor.attach(cam.orientation)
        self.updates = 0

    def update(self):
        """按当前视图方向重算条纹（转视图时由相机传感器调）。"""
        d, up = camera_dirs(self.view)
        self.dirs = (d, up)
        self.coords = zebra_coords(self.data["normals"], d, up, self.width)
        self.tc.point.setValues(0, len(self.coords), [(s, 0.5) for s in self.coords])
        self.updates = getattr(self, "updates", 0) + 1

    def remove(self):
        if self.sensor is not None:
            self.sensor.detach()
            self.sensor = None
        try:
            self.view.getSceneGraph().removeChild(self.sep)
        except Exception:
            pass
        if self.legend is not None:
            try:
                self.legend.close()
                self.legend.deleteLater()
            except Exception:
                pass
            self.legend = None


def _legend(view, kind, lo, hi):
    """色标：视图右上角一条渐变，写最大、最小值。"""
    from PySide import QtCore, QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    try:
        import FreeCADGui as Gui

        mdi = Gui.getMainWindow().findChild(W.QMdiArea)
        host = mdi.activeSubWindow().widget() if mdi and mdi.activeSubWindow() else Gui.getMainWindow()
    except Exception:
        return None
    name = dict((k, tr(z, e)) for k, z, e in KINDS)[kind]
    w = W.QFrame(host)
    w.setObjectName("WQ_CurvatureLegend")
    w.setStyleSheet("QFrame#WQ_CurvatureLegend{background:rgba(255,255,255,220);border:1px solid #888;}")
    lay = W.QGridLayout(w)
    bar = W.QLabel()
    pm = QtGui.QPixmap(18, 160)
    p = QtGui.QPainter(pm)
    for y in range(160):
        r, g, b = colormap(1 - y / 159.0)
        p.setPen(QtGui.QColor(int(r * 255), int(g * 255), int(b * 255)))
        p.drawLine(0, y, 17, y)
    p.end()
    bar.setPixmap(pm)
    unit = "1/mm²" if kind == "Gauss" else "1/mm"
    title = W.QLabel("{}（{}）".format(name, unit))
    hi_l, lo_l = W.QLabel("{:.6g}".format(hi)), W.QLabel("{:.6g}".format(lo))
    hi_l.setObjectName("max")
    lo_l.setObjectName("min")
    lay.addWidget(title, 0, 0, 1, 2)
    lay.addWidget(bar, 1, 0, 3, 1)
    lay.addWidget(hi_l, 1, 1, QtCore.Qt.AlignTop)
    lay.addWidget(lo_l, 3, 1, QtCore.Qt.AlignBottom)
    w.adjustSize()
    w.move(max(0, host.width() - w.width() - 12), 12)
    w.show()
    return w


def _host():
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    import FreeCADGui as Gui

    mdi = Gui.getMainWindow().findChild(W.QMdiArea)
    return mdi.activeSubWindow().widget() if mdi and mdi.activeSubWindow() else Gui.getMainWindow()


def legend_items(view, title, items, export=None):
    """图例：视图右上角，每行一个色块 + 文字；export 给了就多一个“导出表格”按钮（调 export()）。"""
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    try:
        host = _host()
    except Exception:
        return None
    w = W.QFrame(host)
    w.setObjectName("WQ_AnalysisLegend")
    w.setStyleSheet("QFrame#WQ_AnalysisLegend{background:rgba(255,255,255,225);border:1px solid #888;}")
    lay = W.QGridLayout(w)
    lay.addWidget(W.QLabel(title), 0, 0, 1, 2)
    for i, (rgb, text) in enumerate(items):
        sw = W.QLabel()
        pm = QtGui.QPixmap(16, 16)
        pm.fill(QtGui.QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)))
        sw.setPixmap(pm)
        lab = W.QLabel(text)
        lab.setObjectName("item%d" % i)
        lay.addWidget(sw, i + 1, 0)
        lay.addWidget(lab, i + 1, 1)
    if export is not None:
        b = W.QPushButton(tr("导出表格…", "Export table…"))
        b.setObjectName("export")
        b.clicked.connect(export)
        lay.addWidget(b, len(items) + 1, 0, 1, 2)
    w.adjustSize()
    w.move(max(0, host.width() - w.width() - 12), 12)
    w.show()
    return w


def _key(obj, mode):
    return (obj.Document.Name, obj.Name, mode)


def showing(obj, mode):
    return _key(obj, mode) in _OVERLAYS


def show(obj, subs=None, mode="curvature", **kw):
    hide(obj, mode)
    ov = Overlay(obj, subs, mode, **kw)
    _OVERLAYS[_key(obj, mode)] = ov
    return ov


def hide(obj, mode):
    ov = _OVERLAYS.pop(_key(obj, mode), None)
    if ov is not None:
        ov.remove()
    return ov


def hide_all(mode=None):
    for k in list(_OVERLAYS):
        if mode is None or k[2] == mode:
            _OVERLAYS.pop(k).remove()


def active(mode):
    return [ov for k, ov in _OVERLAYS.items() if k[2] == mode]


# ---------------------------------------------------------------- 命令（再点一次关掉）
def _ask_kind():
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    items = [tr(z, e) for _k, z, e in KINDS]
    s, ok = W.QInputDialog.getItem(Gui.getMainWindow(), tr("曲率", "Curvature"), tr("显示", "Show"), items, 0, False)
    return KINDS[items.index(s)][0] if ok else None


def _ask_width():
    import FreeCADGui as Gui
    from PySide import QtGui

    W = getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)
    v, ok = W.QInputDialog.getDouble(Gui.getMainWindow(), tr("斑马纹", "Zebra Stripes"),
                                     tr("条纹宽度（°）", "Stripe width (°)"), STRIPE_DEG, 1.0, 90.0, 1)
    return v if ok else None


ASK = {"kind": _ask_kind, "width": _ask_width}


def _targets():
    import FreeCADGui as Gui

    out = []
    for s in Gui.Selection.getSelectionEx():
        o = s.Object
        if hasattr(o, "Shape") and o.Shape.Faces and o.TypeId != "Sketcher::SketchObject":
            out.append((o, [n for n in s.SubElementNames if n.startswith("Face")]))
    return out


class _EvalCmd:
    MODE = ""

    def IsActive(self):
        import FreeCADGui as Gui

        return Gui.ActiveDocument is not None and (bool(active(self.MODE)) or bool(_targets()))

    def Activated(self):
        if active(self.MODE):  # 再点一次关掉
            hide_all(self.MODE)
            return []
        t = _targets()
        kw = self.ask()
        if kw is None:
            return []
        return [show(o, subs, self.MODE, **kw) for o, subs in t]


def icon(name):
    import os

    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Resources", "icons", name + ".svg")


class CurvatureCmd(_EvalCmd):
    MODE = "curvature"

    def GetResources(self):
        return {"Pixmap": icon("WQ_Curvature"), "MenuText": tr("曲率", "Curvature"),
                "ToolTip": tr("选面或零件：按曲率给面上色，右上角色标写最大、最小值；再点一次关掉",
                              "Color faces by curvature; click again to turn off")}

    def ask(self):
        k = ASK["kind"]()
        return {"kind": k} if k else None


class ZebraCmd(_EvalCmd):
    MODE = "zebra"

    def GetResources(self):
        return {"Pixmap": icon("WQ_Zebra"), "MenuText": tr("斑马纹", "Zebra Stripes"),
                "ToolTip": tr("选面或零件：画黑白条纹看曲面接缝是否光顺（断开 G0、拐折 G1、光顺 G2）；转视图条纹跟着走；再点一次关掉",
                              "Zebra stripes for surface continuity; click again to turn off")}

    def ask(self):
        w = ASK["width"]()
        return {"width": w} if w else None


def register():
    import FreeCADGui as Gui

    Gui.addCommand("WQ_Curvature", CurvatureCmd())
    Gui.addCommand("WQ_Zebra", ZebraCmd())
