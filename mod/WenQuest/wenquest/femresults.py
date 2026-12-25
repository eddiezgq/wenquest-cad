"""有限元结果：少占地方、写清楚单位和名字（细则-对标SW-30 第二批）。

- 卡点 51：十阶模态的结果存盘 411 MB。每阶只存位移和 6 个应力分量；等效应力、主应力、应变打开面板要看时当场算出来
  （应变由应力和材料反算），关面板时收掉。十阶共用一份网格；模态的结果管线（十份网格，一直藏着没人看）不建。
  不由位移反算应力：CalculiX 的位移只有 6 位有效数字，小圆角上的单元会放大成百分之几的误差。
  只用于一种各向同性材料，别的照旧全存。
- 卡点 53：结果管线里的应力由 Pa 换成 MPa、位移大小由 m 换成 mm，名字带单位，色标下面写出名字和单位。
- 卡点 52、56：视图左上角的结果名用能显示中文的文字；模态结果叫“第 1 阶 623.6 Hz”。
"""

import FreeCAD

from .i18n import tr

STRESS = tuple("NodeStress" + c for c in ("XX", "YY", "ZZ", "XY", "XZ", "YZ"))
STRAIN = tuple("NodeStrain" + c for c in ("XX", "YY", "ZZ", "XY", "XZ", "YZ"))
LISTS = STRAIN + ("vonMises", "PrincipalMax", "PrincipalMed", "PrincipalMin", "MaxShear")
ELASTIC = "WQElastic"
TYPES = "Fem::FemPostPipeline"


# ---------------------------------------------------------------- 卡点 51：少存
def elastic(an):
    """分析里唯一的各向同性材料 (E MPa, ν)；没有或不止一种返回 None。"""
    ms = [o for o in an.Group if o.isDerivedFrom("App::MaterialObject")]
    if len(ms) != 1 or any(getattr(getattr(o, "Proxy", None), "Type", "") == "Fem::MaterialReinforced" for o in an.Group):
        return None
    try:
        m = ms[0].Material
        return FreeCAD.Units.Quantity(m["YoungsModulus"]).getValueAs("MPa").Value, float(FreeCAD.Units.Quantity(m["PoissonRatio"]).Value)
    except Exception:
        return None


def slim(results, an):
    """模态结果只留位移和应力分量，网格共用第一阶的。返回处理了几个。"""
    results = [r for r in results if getattr(r, "Eigenmode", 0) > 0 and len(r.DisplacementVectors)]
    mat = elastic(an) if an is not None and results else None
    if mat is None:
        return 0
    if any(len(r.NodeStressXX) != len(r.NodeNumbers) for r in results):
        return 0
    first = results[0].Mesh
    for r in results:
        if ELASTIC not in r.PropertiesList:
            r.addProperty("App::PropertyFloatList", ELASTIC, "WenQuest", tr("弹性模量 MPa、泊松比：看应力时用", "Young's modulus MPa, Poisson's ratio, for stress on demand"))
        setattr(r, ELASTIC, list(mat))
        drop(r)
        if r.Mesh is not first:
            old, r.Mesh = r.Mesh, first
            old.Document.removeObject(old.Name)
    return len(results)


def drop(r):
    for n in LISTS:
        if len(getattr(r, n, ())):
            setattr(r, n, [])


def is_slim(r):
    return ELASTIC in r.PropertiesList and len(getattr(r, ELASTIC)) == 2 and not len(r.vonMises)


def ensure(r):
    """要看应力了：由 6 个应力分量算出其余的，放进结果对象（关面板时再收掉，不存盘）。"""
    import numpy as np

    if not is_slim(r):
        return False
    e, nu = getattr(r, ELASTIC)
    s = np.array([getattr(r, n) for n in STRESS]).T
    eps = (1 + nu) / e * s
    eps[:, :3] -= nu / e * s[:, :3].sum(1)[:, None]
    for i, n in enumerate(STRAIN):
        setattr(r, n, eps[:, i].tolist())
    t = np.empty((len(s), 3, 3))
    for (i, j), k in {(0, 0): 0, (1, 1): 1, (2, 2): 2, (0, 1): 3, (0, 2): 4, (1, 2): 5}.items():
        t[:, i, j] = t[:, j, i] = s[:, k]
    p = np.linalg.eigvalsh(t)
    r.PrincipalMin, r.PrincipalMed, r.PrincipalMax = (p[:, k].tolist() for k in range(3))
    r.MaxShear = ((p[:, 2] - p[:, 0]) / 2).tolist()
    r.vonMises = np.sqrt(((p[:, 0] - p[:, 1]) ** 2 + (p[:, 1] - p[:, 2]) ** 2 + (p[:, 2] - p[:, 0]) ** 2) / 2).tolist()
    return True


# ---------------------------------------------------------------- 卡点 53：MPa、mm
def _grids(data):
    if data.IsA("vtkMultiBlockDataSet"):
        return [data.GetBlock(i) for i in range(data.GetNumberOfBlocks()) if data.GetBlock(i) is not None]
    return [data]


def to_mpa(pipe):
    """管线数据里的应力 Pa → MPa、位移大小 m → mm，名字带单位。“Displacement”是变形滤镜要用的向量，不动。"""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy

    data = pipe.Data
    if data is None or not (data.IsA("vtkUnstructuredGrid") or data.IsA("vtkMultiBlockDataSet")):
        return 0
    new = data.NewInstance()
    new.DeepCopy(data)
    n = 0
    for g in _grids(new):
        pd = g.GetPointData()
        for name in [pd.GetArrayName(i) for i in range(pd.GetNumberOfArrays())]:
            k = (1e3, " [mm]") if name == "Displacement Magnitude" else (1e-6, " [MPa]") if name.endswith(("Stress", "component")) and "Stress" in name else None
            if k is None:
                continue
            arr = numpy_to_vtk(vtk_to_numpy(pd.GetArray(name)) * k[0], deep=1)
            arr.SetName(name + k[1])
            pd.RemoveArray(name)
            pd.AddArray(arr)
            n += 1
    if n:
        pipe.Data = new
        pipe.recomputeChildren()
        pipe.recompute()
    return n


WORDS = {"von Mises Stress": "等效应力", "Tresca Stress": "最大剪应力（Tresca）", "Major Principal Stress": "最大主应力",
         "Intermediate Principal Stress": "中间主应力", "Minor Principal Stress": "最小主应力", "Displacement Magnitude": "位移大小"}


def field_text(field):
    """色标下面写的字。"""
    name, _s, unit = field.partition(" [")
    return tr(WORDS.get(name, name), name) + ("  " + unit.rstrip("]") if unit else "")


# ---------------------------------------------------------------- 视图里的字（中文也能显示）
class ScreenText:
    """屏幕上固定位置的一行字。FreeCAD 有限元用的 SoText2 不认中文（显示成“Mû”），这里用 FreeCAD 自己画测量标注的 SoFrameLabel。"""

    def __init__(self, view, at, text, right=False, size=14):
        from pivy import coin

        self.sep = coin.SoSeparator()
        cam = coin.SoOrthographicCamera()
        cam.aspectRatio = 1
        cam.viewportMapping = coin.SoCamera.LEAVE_ALONE
        move = coin.SoTranslation()
        move.translation = at
        self.node = coin.SoType.fromName("SoFrameLabel").createInstance()
        if right:                                     # 控件不管右对齐：按字宽往左让，at 是右下角
            from PySide import QtGui

            f = QtGui.QFont("Helvetica")
            f.setPixelSize(size)
            wide = QtGui.QFontMetrics(f).horizontalAdvance(text) * 1.35 + 16
            at = (at[0] - 2 * wide / max(view.getSize()[0], 1), at[1], at[2])
            move.translation = at
        for k, v in (("frame", "FALSE"), ("textColor", "0 0 0"), ("size", str(size))):
            self.node.getField(k).set(v)
        for n in (cam, move, self.node):
            self.sep.addChild(n)
        self.set_text(text)
        self.view = view
        self.sup = view.getViewer().getSoRenderManager().addSuperimposition(self.sep)

    def set_text(self, text):
        f = self.node.getField("string")
        f.setNum(1)
        f.set1Value(0, text)

    def alive(self):
        """放字的那个视图还开着吗。"""
        import FreeCADGui as Gui

        return any(v is self.view for n in FreeCAD.listDocuments() for v in Gui.getDocument(n).mdiViewsOfType("Gui::View3DInventor"))

    def hide(self):
        sup, self.sup = self.sup, None
        if sup is None:
            return
        if not self.alive():                          # 视图关掉以后再碰，会写坏内存（FreeCAD 不报错，照样给出野指针）
            return
        self.view.getViewer().getSoRenderManager().removeSuperimposition(sup)


_titles = {}                                          # 文档名 → (ScreenText, 文字, 文档)；关了再打开的同名文档不是同一个


def refresh_title(doc):
    """色标下面写结果名和单位：跟着正在显示的那条管线走。"""
    import FreeCADGui as Gui

    text = ""
    for o in doc.Objects:
        v = getattr(o, "ViewObject", None)
        if o.TypeId.startswith("Fem::FemPost") and v is not None and v.Visibility and getattr(v, "Field", None) not in (None, "None"):
            text = field_text(v.Field)
    old = _titles.get(doc.Name)
    if old and old[2] is not doc:                     # 同名文档关了又打开：原来的视图已经没了
        del _titles[doc.Name]
        old[0].sup = old = None
    if (old[1] if old else "") == text:
        return text
    if old:
        old[0].hide()
        del _titles[doc.Name]
    if text:
        view = Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")
        if view:
            _titles[doc.Name] = (ScreenText(view[0], (0.93, -0.845, 0), text, right=True), text, doc)
    return text


# ---------------------------------------------------------------- 卡点 56：名字带频率
def name_modes(an):
    for r in an.Group:
        if r.isDerivedFrom("Fem::FemResultObject") and getattr(r, "Eigenmode", 0) > 0 and r.EigenmodeFrequency > 0:
            r.Label = tr("第 {} 阶 {:.1f} Hz", "Mode {} {:.1f} Hz").format(r.Eigenmode, r.EigenmodeFrequency)


def _warn(e):
    FreeCAD.Console.PrintWarning("WenQuest FEM results: {}\\n".format(e))


def _tick():
    """每半秒看一次当前文档。不用 Gui 文档监听：新建对象时视图对象还没接上，监听里一读就崩溃。"""
    docs = FreeCAD.listDocuments()
    for name in [n for n in _titles if n not in docs]:
        _titles.pop(name)[0].sup = None               # 视图已经没了，不用再拆
    d = FreeCAD.ActiveDocument
    if d is None or d.Restoring or d.Recomputing or not (d.Name in _titles or d.findObjects("Fem::FemPostObject")):
        return
    try:
        refresh_title(d)
    except Exception as e:
        _warn(e)


_state = {}


def install():
    """包住：建结果管线、读频率、结果面板。装过就不再装。"""
    if _state:
        return True
    try:
        from feminout import importCcxFrdResults as frd
        from femtools import ccxtools
    except Exception:
        return False
    old = frd.setupPipeline

    def setupPipeline(doc, analysis, results_name, result_data):
        first = result_data[0]
        try:
            if slim(list(first) if isinstance(first, (list, tuple)) else [first], analysis):
                for p in [p for p in analysis.Group if p.TypeId == TYPES]:
                    doc.removeObject(p.Name)          # 选了“覆盖”：上一次静力的云图不再对得上
                return
        except Exception as e:
            _warn(e)
        old(doc, analysis, results_name, result_data)
        try:
            for p in analysis.Group if analysis is not None else ():
                if p.TypeId == TYPES:
                    to_mpa(p)
        except Exception as e:
            _warn(e)

    frd.setupPipeline = setupPipeline
    dat = ccxtools.FemToolsCcx.load_results_ccxdat

    def load_results_ccxdat(self):
        dat(self)
        name_modes(self.analysis)

    ccxtools.FemToolsCcx.load_results_ccxdat = load_results_ccxdat
    if FreeCAD.GuiUp:
        from PySide import QtCore

        _panel()
        t = _state["timer"] = QtCore.QTimer()
        t.timeout.connect(_tick)
        t.start(500)
    _state["on"] = True
    return True


def _panel():
    from femtaskpanels import task_result_mechanical as T

    P = T._TaskPanel
    empty, reject = P.disable_empty_result_buttons, P.reject

    def disable_empty_result_buttons(self):
        empty(self)
        if is_slim(self.result_obj):                  # 应力没存，但算得出来：按钮照样能点
            for n in ("rb_vm_stress", "rb_maxprin", "rb_minprin", "rb_max_shear_stress"):
                getattr(self.result_widget, n).setEnabled(True)

    def reject_(self):
        r = self.result_obj
        out = reject(self)
        if ELASTIC in r.PropertiesList:
            drop(r)
        return out

    def first(name):
        fn = getattr(P, name)

        def call(self, *a):
            if name == "calculate" or (a and a[0]):
                ensure(self.result_obj)
            return fn(self, *a)

        setattr(P, name, call)

    for n in ("vm_stress_selected", "max_shear_selected", "max_prin_selected", "min_prin_selected", "calculate"):
        first(n)

    def set_label(self, result_name, mesh_data):
        import FreeCADGui as Gui

        if not self.animateText:
            view = Gui.ActiveDocument.ActiveView
            h = max(view.getSize()[1], 1)              # 离上边 44、76 像素：窗口再小，第一行也不会切掉半截
            self.animateText = [ScreenText(view, (-0.98, 1 - 2 * 44 / h, 0), result_name, size=18), ScreenText(view, (-0.98, 1 - 2 * 76 / h, 0), mesh_data)]
        else:
            self.animateText[1].set_text(mesh_data)

    P.disable_empty_result_buttons, P.reject, P.set_label = disable_empty_result_buttons, reject_, set_label
