"""第十四轮（细则-对标SW-14）：塑料填充分析——接 FreeCAD 的部分。

“填充分析”对象（FeaturePython）存设置：零件、浇口、出气口、材料、温度、注射条件、网格粗细；
计算在后台跑 openInjMoldSim（见 moldflow.py），界面每秒看一次进度；算完把结果（充填时间、压力、
流动前沿温度、熔接线、气穴、短射、锁模力）存回对象，并在零件上上色、带图例，可按时间播放充填过程。
"""

import json
import os

import FreeCAD

from . import moldflow as MF
from .i18n import tr

V = FreeCAD.Vector
ASK = {}       # 测试把对话框换掉
RUNS = {}      # 对象名 → 正在跑的 (Popen, QTimer, 算完调的函数)
# Windows 上装求解器的脚本：blueCFD（OpenFOAM 8 的 Windows 原生版，不用 WSL；细则-对标SW-22 第七节）。旧的 WSL 脚本还留着
SETUP_PS1 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "moldflow_setup", "setup-moldflow-bluecfd.ps1")


# ---------------------------------------------------------------- 对话框

def _W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


def _main():
    import FreeCADGui as Gui

    return Gui.getMainWindow()


def _ask_number(title, label, value, unit):
    v, ok = _W().QInputDialog.getDouble(_main(), title, "{} ({})".format(label, unit), value, 0, 1e9, 4)
    return v if ok else None


def _ask_choice(title, label, items, current=0):
    s, ok = _W().QInputDialog.getItem(_main(), title, label, items, current, False)
    return s if ok else None


def _ask_yes(title, text):
    W = _W()
    return W.QMessageBox.question(_main(), title, text) == W.QMessageBox.Yes


def _ask_folder(title):
    return _W().QFileDialog.getExistingDirectory(_main(), title) or None


def _info(text):
    _W().QMessageBox.information(_main(), tr("填充分析", "Fill Analysis"), text)


def _warn(text):
    _W().QMessageBox.warning(_main(), tr("填充分析", "Fill Analysis"), text)


ASK.update(number=_ask_number, choice=_ask_choice, yes=_ask_yes, folder=_ask_folder, info=_info, warn=_warn)


def _err(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        ASK["warn"](str(e))
        FreeCAD.Console.PrintWarning("WenQuest fill: {}\n".format(e))
        return None


# ---------------------------------------------------------------- 对象

MODES = [("flow", "给流量", "Flow rate"), ("time", "给充填时间", "Fill time"), ("pressure", "给浇口压力（恒压）", "Inlet pressure")]
LEVELS = [("coarse", "粗（壁厚 4 格，压力偏低约 11 %）", "Coarse (4 cells through thickness)"),
          ("medium", "中（壁厚 6 格，压力偏低约 5 %）", "Medium (6 cells)"),
          ("fine", "细（壁厚 8 格，压力偏低约 3 %）", "Fine (8 cells)")]
RESULTS = [("fillTime", "充填时间", "Fill time", "s"), ("pEnd", "充填结束压力", "Pressure at end of fill", "MPa"),
           ("frontT", "流动前沿温度", "Flow-front temperature", "°C"), ("weldLine", "熔接线", "Weld lines", ""),
           ("airTrap", "气穴", "Air traps", ""),
           # 细则-对标SW-23：保压、冷却、翘曲
           ("shrink", "体积收缩率", "Volumetric shrinkage", "%"), ("frozen", "冻结层（保压结束）", "Frozen layer (end of packing)", ""),
           ("Tend", "冷却结束温度", "Temperature at end of cooling", "°C"), ("moldT", "模壁温度（冷却）", "Mold wall temperature", "°C"),
           ("warp", "翘曲位移", "Warpage displacement", "mm")]
EXTRA_PROPS = [  # (类型, 名字, 组, 说明, 缺省)；老文件打开时补上
    ("App::PropertyFloat", "InletPressure", "Fill", "浇口压力 MPa（恒压充填时）", 50.0),
    ("App::PropertyFloat", "PackTime", "Pack", "保压时间 s（0 = 不算保压、冷却）", 0.0),
    ("App::PropertyFloat", "PackPressure", "Pack", "保压压力 MPa（0 = 切换时浇口压力的 80 %）", 0.0),
    ("App::PropertyFloat", "CoolTime", "Pack", "保压后冷却时间 s", 0.0),
    ("App::PropertyFloat", "EjectTemperature", "Pack", "顶出温度 °C（0 = 不报冷到顶出的时间）", 0.0),
    ("App::PropertyFloat", "MoldCompliance", "Pack", "模具柔度 µm/MPa（0 = 刚性；参考：Krebelj 实验模具 0.75）：开模方向那半模按 柔度 × 平均压力 外移", 0.0),
    ("App::PropertyBool", "HeatTransferPressure", "Pack", "模壁换热系数随压力变（Delaunay 等实测，1020 → 5384 W/m²K；OpenFOAM 8 / Windows 版生效）", False),
    ("App::PropertyFloat", "MoldTemperatureB", "Cool", "B 半模（开模方向那一侧）模温 °C（0 = 和模具温度一样）", 0.0),
    ("App::PropertyFloat", "PartingPlane", "Cool", "分型面在开模方向上的坐标 mm（分两半模）", 0.0),
    ("App::PropertyVectorList", "ChannelPoints", "Cool", "水路经过的点（mm）", None),
    ("App::PropertyStringList", "ChannelAxes", "Cool", "水路方向 x / y / z（直管，贯穿模具块）", None),
    ("App::PropertyFloat", "ChannelDiameter", "Cool", "水路孔径 mm", 8.0),
    ("App::PropertyFloat", "ChannelFlow", "Cool", "每根水路流量 L/min", 5.0),
    ("App::PropertyFloat", "CoolantTemperature", "Cool", "冷却水温度 °C", 30.0),
    ("App::PropertyFloat", "MoldOpenTime", "Cool", "开模取件时间 s（算周期）", 5.0),
    ("App::PropertyFloat", "MoldMargin", "Cool", "模具块比零件每边大多少 mm", 20.0),
    ("App::PropertyString", "PackSummary", "Result", "保压、冷却结果摘要（JSON）", ""),
    ("App::PropertyString", "CoolSummary", "Result", "模具冷却结果摘要（JSON）", ""),
    ("App::PropertyString", "WarpSummary", "Result", "翘曲结果摘要（JSON）", ""),
]


def ensure_props(obj):
    for typ, name, grp, doc, val in EXTRA_PROPS:
        if name not in obj.PropertiesList:
            obj.addProperty(typ, name, grp, doc)
            if val is not None:
                setattr(obj, name, val)
            if grp == "Result":
                obj.setEditorMode(name, 1)


class FillAnalysis:
    def __init__(self, obj):
        mats = MF.materials()
        P = obj.addProperty
        P("App::PropertyString", "WQType", "WenQuest", "")
        obj.WQType = "WQFill"
        obj.setEditorMode("WQType", 2)
        P("App::PropertyLink", "Part", "Fill", "要分析的零件（型腔形状）")
        P("App::PropertyVectorList", "Gates", "Fill", "浇口位置（mm）")
        P("App::PropertyVectorList", "GateNormals", "Fill", "浇口所在面的朝外法向")
        P("App::PropertyVectorList", "Vents", "Fill", "出气口位置（可不加）")
        P("App::PropertyVectorList", "VentNormals", "Fill", "")
        P("App::PropertyEnumeration", "Material", "Fill", "材料")
        obj.Material = list(mats)
        P("App::PropertyFloat", "MeltTemperature", "Fill", "熔体温度 °C")
        P("App::PropertyFloat", "MoldTemperature", "Fill", "模具温度 °C")
        P("App::PropertyEnumeration", "Mode", "Fill", "充填方式")
        obj.Mode = [k for k, _z, _e in MODES]
        P("App::PropertyFloat", "FlowRate", "Fill", "流量 cm³/s（给流量时）")
        P("App::PropertyFloat", "FillTime", "Fill", "充填时间 s（给充填时间时）")
        P("App::PropertyFloat", "PressureLimit", "Fill", "注射压力上限 MPa（到了还没充满 = 短射）")
        P("App::PropertyEnumeration", "MeshLevel", "Fill", "网格粗细")
        obj.MeshLevel = [k for k, _z, _e in LEVELS]
        obj.MeshLevel = "medium"
        P("App::PropertyFloat", "CellSize", "Fill", "格子大小 mm（0 = 按最薄壁厚自动）")
        P("App::PropertyVector", "OpenDirection", "Fill", "开模方向（锁模力）")
        obj.OpenDirection = V(0, 0, 1)
        P("App::PropertyString", "CaseDir", "Fill", "算例目录")
        P("App::PropertyString", "Status", "Fill", "")
        P("App::PropertyString", "Summary", "Result", "结果摘要（JSON）")
        for p in ("Summary", "Status", "CaseDir"):
            obj.setEditorMode(p, 1)
        obj.MeltTemperature, obj.MoldTemperature = 230.0, 50.0
        obj.FlowRate, obj.FillTime, obj.PressureLimit = 10.0, 1.0, 150.0
        ensure_props(obj)
        obj.Proxy = self

    def onDocumentRestored(self, obj):
        ensure_props(obj)

    def execute(self, obj):
        import Part

        r = 1.0
        if obj.Part is not None:
            r = max(0.5, obj.Part.Shape.BoundBox.DiagonalLength / 80)
        shapes = []
        for p, n in zip(obj.Gates, list(obj.GateNormals) + [V(0, 0, 1)] * len(obj.Gates)):
            d = V(n).normalize() if n.Length > 0 else V(0, 0, 1)
            shapes.append(Part.makeCone(0, r, 2.5 * r, p + d * 2.5 * r, d * -1))
        for p in obj.Vents:
            shapes.append(Part.makeSphere(0.6 * r, p))
        obj.Shape = Part.makeCompound(shapes) if shapes else Part.Shape()

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make_fill(doc, part):
    o = doc.addObject("Part::FeaturePython", "FillAnalysis")
    FillAnalysis(o)
    o.Label = tr("填充分析", "Fill Analysis")
    o.Part = part
    m = MF.materials()[o.Material]
    o.MeltTemperature = float(m.get("T_melt_C", 230))
    o.MoldTemperature = float(m.get("T_mold_C", 50))
    o.EjectTemperature = float(m.get("T_eject_C", 0))
    bb = part.Shape.BoundBox
    o.PartingPlane = (bb.ZMin + bb.ZMax) / 2
    if FreeCAD.GuiUp:
        o.ViewObject.Proxy = 0
        o.ViewObject.ShapeColor = (0.9, 0.2, 0.1)
    doc.recompute()
    return o


def _face_normal(face, p):
    u, v = face.Surface.parameter(p)
    n = face.normalAt(u, v)
    return n


def add_point(fill, kind, point, normal):
    """加浇口（kind = 'gate'）或出气口（'vent'）。"""
    if kind == "gate":
        fill.Gates = list(fill.Gates) + [V(point)]
        fill.GateNormals = list(fill.GateNormals) + [V(normal)]
    else:
        fill.Vents = list(fill.Vents) + [V(point)]
        fill.VentNormals = list(fill.VentNormals) + [V(normal)]
    fill.Document.recompute()


# ---------------------------------------------------------------- 准备算例

def write_stl(shape, path, deflection):
    pts, tris = shape.tessellate(deflection)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("solid part\n")
        for a, b, c in tris:
            pa, pb, pc = pts[a], pts[b], pts[c]
            n = (pb - pa).cross(pc - pa)
            if n.Length > 0:
                n.normalize()
            f.write(" facet normal {:.6g} {:.6g} {:.6g}\n  outer loop\n".format(n.x, n.y, n.z))
            for q in (pa, pb, pc):
                f.write("   vertex {:.9g} {:.9g} {:.9g}\n".format(q.x, q.y, q.z))
            f.write("  endloop\n endfacet\n")
        f.write("endsolid part\n")
    return path


def min_wall(shape):
    """最薄壁厚（mm）：第八轮厚度分析各采样点厚度的 5 % 分位数（避开棱边上的个别小值）。"""
    from . import analysis

    vals = sorted(v for v in analysis.thickness_analysis(shape, 0.0)["values"] if v)
    if not vals:
        raise ValueError(tr("量不出壁厚", "Cannot measure wall thickness"))
    return vals[int(0.05 * (len(vals) - 1))]


def inside_point(shape, cell):
    """零件里面一个点（离表面至少半格，且不在格子线上）。"""
    import random

    bb = shape.BoundBox
    cands = [shape.Solids[0].CenterOfMass if shape.Solids else bb.Center, bb.Center]
    rnd = random.Random(7)
    for _ in range(400):
        cands.append(V(rnd.uniform(bb.XMin, bb.XMax), rnd.uniform(bb.YMin, bb.YMax), rnd.uniform(bb.ZMin, bb.ZMax)))
    best, bd = None, -1.0
    for p in cands:
        p = p + V(0.0137, 0.0113, 0.0071) * cell
        if not shape.isInside(p, 1e-7, False):
            continue
        d = shape.distToShape(__import__("Part").Vertex(p))[0]
        if d > bd:
            best, bd = p, d
        if d > 0.5 * cell:
            return p
    if best is None:
        raise ValueError(tr("找不到零件里面的点（零件不是实体？）", "No point inside the part (not a solid?)"))
    return best


def case_dir(fill):
    base = os.environ.get("WQ_FILL_DIR") or MF.default_base() or os.path.join(FreeCAD.getUserAppDataDir(), "WenQuestFill")
    doc = fill.Document
    name = os.path.splitext(os.path.basename(doc.FileName))[0] if doc.FileName else doc.Name
    # OpenFOAM 不认空格、中文路径：上级目录和算例名都换成它认的（细则-对标SW-22 第七节）
    return os.path.join(MF.safe_dir(base), MF.safe_name(f"{name}_{fill.Name}"))


def open_axis(fill):
    d = fill.OpenDirection
    a = [abs(d.x), abs(d.y), abs(d.z)]
    return "xyz"[a.index(max(a))]


def build_setup(fill, cell=None):
    shape = fill.Part.Shape
    if not shape.Solids:
        raise ValueError(tr("零件不是实体", "The part is not a solid"))
    if not fill.Gates:
        raise ValueError(tr("还没有浇口：点“浇口”在零件面上点一下", "No gate yet"))
    if cell is None:
        cell = fill.CellSize or MF.cell_size(min_wall(shape), fill.MeshLevel)
    d = case_dir(fill)
    os.makedirs(d, exist_ok=True)
    stl = write_stl(shape, d + ".stl", max(cell * 0.05, 1e-3))
    ins = inside_point(shape, cell)
    gates = [tuple(p) + tuple(n) for p, n in zip(fill.Gates, fill.GateNormals)]
    vents = [tuple(p) + tuple(n) for p, n in zip(fill.Vents, fill.VentNormals)]
    ensure_props(fill)
    kw = dict(stl=stl, inside=tuple(ins), gates=gates, vents=vents, cell=cell, volume=shape.Volume,
              material=fill.Material, T_melt=fill.MeltTemperature, T_mold=fill.MoldTemperature, mode=fill.Mode,
              Q=fill.FlowRate, fill_time=fill.FillTime, p_max=fill.PressureLimit,
              open_dir=tuple(fill.OpenDirection), nproc=max(1, min(os.cpu_count() or 1, 8)))
    if fill.Mode == "pressure":
        kw["p_inlet"] = fill.InletPressure
    if fill.PackTime > 0:
        kw["pack"] = {"stages": [[fill.PackTime, fill.PackPressure or None]], "cool": fill.CoolTime,
                      "T_eject": fill.EjectTemperature or None}
    if fill.MoldTemperatureB and abs(fill.MoldTemperatureB - fill.MoldTemperature) > 0.5:
        kw["mold_split"] = {"axis": open_axis(fill), "at": fill.PartingPlane, "T_b": fill.MoldTemperatureB}
    if fill.MoldCompliance > 0:  # 细则-对标SW-26：模具变形加在开模方向那半模（按分型面分）
        kw["mold_compliance"] = fill.MoldCompliance
        kw.setdefault("mold_split", {"axis": open_axis(fill), "at": fill.PartingPlane, "T_b": fill.MoldTemperature})
    if fill.HeatTransferPressure:
        kw["h_mold_p"] = True
    s = MF.make_setup(**kw)
    if MF.estimate(shape.Volume, cell)[0] < 4000:
        s["nproc"] = 1
    if os.environ.get("WQ_MOLDFLOW_NPROC"):  # 指定进程数（服务器验收用 1：WSL1 里多进程把机器压垮过）
        s["nproc"] = max(1, int(os.environ["WQ_MOLDFLOW_NPROC"]))
    return s, d


# ---------------------------------------------------------------- 计算

def start(fill, cell=None, on_done=None):
    """写算例、后台开算；每秒看一次进度。返回 Popen。"""
    s, d = build_setup(fill, cell)
    if MF.needs_wq26(s) and "wq26" not in MF.solver_tag():
        raise ValueError(tr("模具变形、比容松弛材料要新版求解器（问渠补丁 wq26），现在装的是旧版。请重新运行一次\n{}\n（会自动重编，十几分钟）。",
                            "Mold compliance / volume-relaxation materials need the new solver (WenQuest patch wq26). Re-run once:\n{}").format(SETUP_PS1))
    MF.write_case(s, d)
    fill.CaseDir = d
    fill.Summary = ""
    p = MF.start(d)
    fill.Status = tr("划网格……", "Meshing…")
    t = None
    if FreeCAD.GuiUp:
        from PySide import QtCore

        t = QtCore.QTimer()
        t.setInterval(1000)
        t.timeout.connect(lambda: _tick(fill))
        t.start()
    RUNS[fill.Name] = (p, t, on_done)
    return p


def _tick(fill):
    p, t, on_done = RUNS.get(fill.Name, (None, None, None))
    if p is None:
        return
    d = fill.CaseDir
    MF.watch(d)
    stage, tt, frac = MF.progress(d)
    if stage == "mesh":
        fill.Status = tr("划网格……", "Meshing…")
    elif stage == "solve":
        fill.Status = tr("计算中：充满 {:.1f} %（t = {:.4g} s）", "Solving: {:.1f} % filled (t = {:.4g} s)").format(100 * frac, tt)
    if p.poll() is None:
        return
    if t is not None:
        t.stop()
    RUNS.pop(fill.Name, None)

    def go():
        finish(fill, p.returncode)
        if on_done:
            on_done(fill)
    _err(go)


def finish(fill, rc=0):
    d = fill.CaseDir
    if rc != 0 and not MF.times(d)[1:]:
        tail = ""
        try:
            with open(os.path.join(d, "log.wq"), encoding="utf-8", errors="ignore") as f:
                tail = f.read()[-600:]
        except OSError:
            pass
        # 出错那一步自己的日志（如 log.blockMesh）：最新的那个 log.*，末尾几行最能说明原因
        try:
            logs = [os.path.join(d, x) for x in os.listdir(d) if x.startswith("log.") and x != "log.wq"]
            if logs:
                last = max(logs, key=os.path.getmtime)
                with open(last, encoding="utf-8", errors="ignore") as f:
                    tail += "\n--- " + os.path.basename(last) + "\n" + f.read()[-800:]
        except OSError:
            pass
        fill.Status = tr("计算失败（退出码 {}）", "Failed (rc {})").format(rc)
        raise RuntimeError(fill.Status + "\n" + tail)
    res = MF.results(d)
    MF.write_result_fields(d, res)
    fill.Summary = json.dumps(res["summary"], ensure_ascii=False)
    s = res["summary"]
    if s["short_shot"]:
        fill.Status = tr("短射：只充满 {:.1f} %", "Short shot: {:.1f} % filled").format(s["filled_pct"])
    else:
        fill.Status = tr("充满，充填时间 {:.4g} s", "Filled in {:.4g} s").format(s["fill_time_s"])
    _CACHE[fill.Name] = res
    ensure_props(fill)
    fill.PackSummary = ""
    if MF._setup(d).get("pack"):
        pr = MF.pack_results(d)
        if pr is not None:
            _PACK[fill.Name] = pr
            fill.PackSummary = json.dumps(pr["summary"], ensure_ascii=False, default=float)
    return res


def stop(fill):
    p, t, _d = RUNS.pop(fill.Name, (None, None, None))
    if fill.CaseDir:
        MF._write(os.path.join(fill.CaseDir, "WQ_STOP"), "user\n")
    if p is not None:
        import time

        for _ in range(20):
            if p.poll() is not None:
                break
            time.sleep(0.5)
        MF.stop(p)
    if t is not None:
        t.stop()
    fill.Status = tr("已停止", "Stopped")


def wait(fill, timeout=3600):
    """（测试、脚本用）等算完。"""
    import time

    t0 = time.time()
    while fill.Name in RUNS:
        if FreeCAD.GuiUp:
            from PySide import QtCore, QtGui

            getattr(QtGui, "QApplication", None) and QtCore.QCoreApplication.processEvents()
        _tick(fill)
        time.sleep(0.5)
        if time.time() - t0 > timeout:
            stop(fill)
            raise TimeoutError("fill analysis")


# ---------------------------------------------------------------- 结果显示

_CACHE = {}
_MESH = {}   # 对象名 → (结果, 形状, 剖细的表面网格, 每个顶点最近的格子)
_PACK = {}   # 对象名 → pack_results
_COOL = {}   # 对象名 → (结果, 型腔面节点坐标 mm, 节点温度)
_WARP = {}   # 对象名 → (结果, 节点坐标 mm, 翘曲位移大小 mm)


def pack_result(fill):
    if fill.Name not in _PACK:
        pr = MF.pack_results(fill.CaseDir) if fill.CaseDir and os.path.isdir(fill.CaseDir) else None
        if pr is None:
            raise ValueError(tr("还没有保压、冷却结果：先在“保压冷却”里给保压时间，再点“计算”",
                                "No packing/cooling results: set a packing time and run"))
        _PACK[fill.Name] = pr
    return _PACK[fill.Name]


def result(fill):
    if fill.Name not in _CACHE:
        if not fill.CaseDir or not os.path.isdir(fill.CaseDir):
            raise ValueError(tr("还没有结果：先点“计算”", "No results yet"))
        _CACHE[fill.Name] = MF.results(fill.CaseDir)
    return _CACHE[fill.Name]


def _nearest(points_mm, centres_m):
    import numpy as np

    P = np.asarray(points_mm, float) * 1e-3
    try:
        from scipy.spatial import cKDTree

        return cKDTree(np.asarray(centres_m, float)).query(P)[1].astype(int)
    except ImportError:
        pass
    out = np.empty(len(P), int)
    for i in range(0, len(P), 512):
        d = ((P[i:i + 512, None, :] - centres_m[None, :, :]) ** 2).sum(axis=2)
        out[i:i + 512] = d.argmin(axis=1)
    return out


def refine_mesh(m, h, limit=200000):
    """把表面三角形剖细到边长 ≤ h（mm）。平面本来只有几个三角形、顶点全在边角上，直接上色只看得到边角的值。
    长边取中点，相邻三角形共用同一个中点，不留缝；到 limit 个三角形就停。"""
    pts, tris = [V(p) for p in m["points"]], [tuple(t) for t in m["tris"]]
    while len(tris) < limit:
        mid = {}
        for t in tris:
            for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                e = (min(a, b), max(a, b))
                if e not in mid and pts[a].distanceToPoint(pts[b]) > h:
                    mid[e] = len(pts)
                    pts.append((pts[a] + pts[b]) * 0.5)
        if not mid:
            break
        out = []
        for a, b, c in tris:
            # 转到长边（要剖的边）里最长的那条在 a–b 上，绕向不变
            es = [(a, b, c), (b, c, a), (c, a, b)]
            es = [x for x in es if (min(x[0], x[1]), max(x[0], x[1])) in mid]
            if not es:
                out.append((a, b, c))
                continue
            a, b, c = max(es, key=lambda x: pts[x[0]].distanceToPoint(pts[x[1]]))
            q = mid[(min(a, b), max(a, b))]
            bc, ca = mid.get((min(b, c), max(b, c))), mid.get((min(c, a), max(c, a)))
            out += [(q, b, bc), (q, bc, c)] if bc is not None else [(q, b, c)]
            out += [(q, c, ca), (q, ca, a)] if ca is not None else [(q, c, a)]
        tris = out
    return {"points": pts, "tris": tris}


def _surface_mesh(fill):
    """上色用的表面网格（剖细到分析格子的大小，零件大时到对角线的 1/150）和每个顶点最近的格子；算一次存着，播放时不重算。"""
    from . import analysis

    res, shape = result(fill), fill.Part.Shape
    c = _MESH.get(fill.Name)
    if c is None or c[0] is not res or not c[1].isSame(shape):
        h = max(float(MF._setup(fill.CaseDir)["cell"]), shape.BoundBox.DiagonalLength / 150)
        m = refine_mesh(analysis.face_mesh(shape), h)
        c = _MESH[fill.Name] = (res, shape, m, _nearest([(p.x, p.y, p.z) for p in m["points"]], res["C"]))
    return c[2], c[3]


def surface_values(fill, key, t=None):
    """零件表面网格（顶点）上的结果值：每个顶点取最近的格子。"""
    import numpy as np

    res = result(fill)
    m, idx = _surface_mesh(fill)
    if key in ("moldT", "warp"):
        src = _COOL if key == "moldT" else _WARP
        if fill.Name not in src:
            raise ValueError(tr("还没有结果：先点“模具冷却”", "Run mold cooling first") if key == "moldT"
                             else tr("还没有结果：先点“翘曲”", "Run warpage first"))
        _r, P, v = src[fill.Name]
        pts = [(p.x, p.y, p.z) for p in m["points"]]
        return m, np.asarray(v, float)[_nearest(pts, np.asarray(P, float) * 1e-3)]
    if key in ("shrink", "frozen", "Tend"):
        pr = pack_result(fill)
        if key == "shrink":
            v = pr["shrink"] * 100
        elif key == "Tend":
            v = pr["T_end"]
        else:
            v = (pr["T_pack_end"] < pr["T_noflow"]).astype(float)
        return m, np.asarray(v, float)[idx]
    vals = {"fillTime": res["fill_time"], "pEnd": res["p_end"] / 1e6, "frontT": res["T_front"],
            "weldLine": res["weld"].astype(float), "airTrap": res["air_trap"].astype(float)}[key][idx]
    return m, np.asarray(vals, float)


def show(fill, key="fillTime", t=None):
    """在零件上上色。key 见 RESULTS；t 给了就只显示 t 时刻已经充满的部分（播放用）。"""
    import numpy as np

    from . import surfeval

    m, vals = surface_values(fill, key)
    res = result(fill)
    name, unit = {k: (tr(z, e), u) for k, z, e, u in RESULTS}[key]
    gray = (0.6, 0.6, 0.6)
    tf = res["fill_time"][_surface_mesh(fill)[1]]
    if key in ("weldLine", "airTrap", "frozen"):
        hit = {"airTrap": (1.0, 0.0, 0.0), "weldLine": (0.85, 0.0, 0.85), "frozen": (0.2, 0.4, 0.9)}[key]
        cols = [hit if v > 0.5 else (0.75, 0.85, 0.95) for v in vals]
        if key == "frozen":
            items = [(hit, tr("已冻结（低于不流动温度）", "frozen (below no-flow temperature)")), ((0.95, 0.75, 0.6), tr("还是熔体", "still molten"))]
            cols = [hit if v > 0.5 else (0.95, 0.75, 0.6) for v in vals]
        else:
            n = int(res["summary"]["weld_cells" if key == "weldLine" else "air_cells"])
            items = [(hit, "{}：{} 格".format(name, n)), ((0.75, 0.85, 0.95), tr("其余", "elsewhere"))]
        lo = hi = None
    else:
        good = vals[np.isfinite(vals) & (vals >= 0 if key == "fillTime" else np.isfinite(vals))]
        lo, hi = (float(good.min()), float(good.max())) if len(good) else (0.0, 1.0)
        cols = []
        for v, tv in zip(vals, tf):
            if not np.isfinite(v) or (key == "fillTime" and v < 0) or (t is not None and not (tv <= t)) or \
                    (key not in ("moldT", "warp") and not np.isfinite(tv)):
                cols.append(gray)
            else:
                cols.append(surfeval.colormap(0.5 if hi - lo < 1e-15 else (v - lo) / (hi - lo)))
        items = [(surfeval.colormap(1.0), "{:.4g} {}".format(hi, unit)), (surfeval.colormap(0.5), "{:.4g} {}".format((lo + hi) / 2, unit)),
                 (surfeval.colormap(0.0), "{:.4g} {}".format(lo, unit)), (gray, tr("没有值（冷却后是空隙）", "no value (void after cooling)") if key == "shrink" else tr("没充满", "not filled"))]
    title = name if t is None else tr("{}（t = {:.4g} s）", "{} (t = {:.4g} s)").format(name, t)
    data = {"points": m["points"], "tris": m["tris"], "colors": cols}

    def export():
        d = ASK["folder"](tr("报告导出到文件夹", "Export report to folder"))
        if d:
            report(fill, d)

    return surfeval.show(fill.Part, None, "fill", data=data, legend=(title, items), export=export), lo, hi


def play(fill, steps=20, delay=0.15):
    """按时间播放充填过程：从 0 到充满，分 steps 步上色。"""
    import time

    res = result(fill)
    tf = res["fill_time"]
    import numpy as np

    tmax = float(np.max(tf[np.isfinite(tf)])) if np.isfinite(tf).any() else 0.0
    out = []
    for k in range(1, steps + 1):
        t = tmax * k / steps
        out.append(show(fill, "fillTime", t))
        if FreeCAD.GuiUp:
            import FreeCADGui as Gui

            Gui.updateGui()
            time.sleep(delay)
    return out


def report(fill, folder):
    res = result(fill)
    p = os.path.join(folder, "{}_fill_report.csv".format(fill.Name))
    out = MF.export_csv(res, p)
    ensure_props(fill)
    summ = {k: json.loads(getattr(fill, k)) for k in ("Summary", "PackSummary", "CoolSummary", "WarpSummary") if getattr(fill, k)}
    with open(os.path.join(folder, "{}_summary.json".format(fill.Name)), "w", encoding="utf-8") as fh:
        json.dump(summ, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(folder, "{}_summary.txt".format(fill.Name)), "w", encoding="utf-8") as fh:
        fh.write(summary_text(fill) + "\n")
    return out


def summary_text(fill):
    s = json.loads(fill.Summary) if fill.Summary else result(fill)["summary"]

    def f(v, fmt):
        return tr("未知", "unknown") if v is None else fmt.format(v)

    lines = [
        tr("格子数：{}", "Cells: {}").format(s["cells"]),
        tr("充填时间：{}", "Fill time: {}").format(f(s["fill_time_s"], "{:.4g} s")),
        tr("充满：{:.2f} %{}", "Filled: {:.2f} %{}").format(s["filled_pct"], tr("（短射）", " (short shot)") if s["short_shot"] else ""),
        tr("充填结束（98 %）浇口压力：{}", "Inlet pressure at end of fill (98 %): {}").format(f(s["p_inlet_end_MPa"], "{:.4g} MPa")),
        tr("锁模力：{}", "Clamp force: {}").format(f(s["clamp_force_kN"], "{:.4g} kN")),
        tr("流动前沿最低温度：{}", "Min flow-front temperature: {}").format(f(s["T_front_min_C"], "{:.4g} °C")),
        tr("熔接线：{} 格；气穴：{} 格", "Weld lines: {} cells; air traps: {} cells").format(s["weld_cells"], s["air_cells"]),
    ]
    if s.get("over_pressure"):
        lines.append(tr("浇口压力超过上限 {:.4g} MPa 还没充满", "Pressure limit reached before filling").format(fill.PressureLimit))
    ensure_props(fill)
    if fill.PackSummary:
        p = json.loads(fill.PackSummary)
        lines += [
            tr("—— 保压、冷却 ——", "—— Packing / cooling ——"),
            tr("切换（充满 99.8 %）：{}，浇口压力 {}", "V/P switch: {}, inlet pressure {}").format(f(p["t_switch_s"], "{:.4g} s"), f(p["p_switch_MPa"], "{:.4g} MPa")),
            tr("保压补料：{}；浇口冻结：{}", "Packing mass gain: {}; gate freeze: {}").format(f(p["mass_gain_pct"], "{:.3g} %"), f(p["t_gate_freeze_s"], "{:.4g} s")),
            tr("保压结束冻结层：{}", "Frozen layer at end of packing: {}").format(f(p.get("frozen_pct_pack_end"), "{:.3g} %")),
            tr("冷到顶出温度：{}（保压后 {}）", "Cooled to ejection temperature: {} ({} after packing)").format(f(p["t_eject_s"], "{:.4g} s"), f(p["cool_time_s"], "{:.4g} s")),
            tr("体积收缩率：平均 {}，{} ~ {}", "Volumetric shrinkage: avg {}, {} to {}").format(
                f(p["shrink_avg_pct"], "{:.3g} %"), f(p["shrink_min_pct"], "{:.3g} %"), f(p["shrink_max_pct"], "{:.3g} %")),
            tr("注：浇口冻结以后的型腔压力比实测偏低（求解器不算冷却速率对比容的影响，细则-对标SW-23 第 2 条），这一段只作参考",
               "Note: cavity pressure after gate freeze is under-predicted (no cooling-rate-dependent specific volume); use with care"),
        ]
    if fill.CoolSummary:
        c = json.loads(fill.CoolSummary)
        hv = c.get("T_cavity_halves_C") or {}
        lines += [tr("—— 模具冷却 ——", "—— Mold cooling ——"),
                  tr("型腔面温度：平均 {}，{} ~ {}", "Cavity wall temperature: avg {}, {} to {}").format(
                      f(c["T_cavity_avg_C"], "{:.4g} °C"), f(c["T_cavity_min_C"], "{:.4g} °C"), f(c["T_cavity_max_C"], "{:.4g} °C")),
                  tr("两半模：A {}，B {}", "Mold halves: A {}, B {}").format(f(hv.get("A"), "{:.4g} °C"), f(hv.get("B"), "{:.4g} °C")),
                  tr("周期 {}，热量平衡差 {}", "Cycle {}, heat balance {}").format(f(c.get("t_cycle_s"), "{:.3g} s"), f(c["heat_balance"] * 100, "{:.2g} %"))]
    if fill.WarpSummary:
        w = json.loads(fill.WarpSummary)
        lines += [tr("—— 翘曲 ——", "—— Warpage ——"),
                  tr("线收缩 {}；翘曲（去掉均匀收缩和刚体运动）最大 {}；{} 向起伏 {}", "Linear shrink {}; max warpage {}; {} flatness {}").format(
                      f(-w["shrink_lin"] * 100, "{:.3g} %"), f(w["warp_max_mm"], "{:.3g} mm"), w["normal_axis"], f(w["warp_mm"], "{:.3g} mm"))]
    return "\n".join(lines)


# ---------------------------------------------------------------- 模具冷却、翘曲（细则-对标SW-23）

def auto_channels(fill, axis=None, per_half=1, gap=None):
    """按零件包围盒排直管水路：沿零件最长的方向贯穿，开模方向上零件上下各 per_half 根，
    离零件表面 gap（缺省 1.5 倍孔径）、在宽度方向均分。"""
    ensure_props(fill)
    bb = fill.Part.Shape.BoundBox
    lo, hi = [bb.XMin, bb.YMin, bb.ZMin], [bb.XMax, bb.YMax, bb.ZMax]
    oa = "xyz".index(open_axis(fill))
    ext = [hi[i] - lo[i] for i in range(3)]
    if axis is None:
        axis = "xyz"[max((i for i in range(3) if i != oa), key=lambda i: ext[i])]
    ax = "xyz".index(axis)
    wa = next(i for i in range(3) if i not in (ax, oa))
    d = fill.ChannelDiameter
    g = 1.5 * d if gap is None else gap
    pts, axes = [], []
    for side in (-1, 1):
        for k in range(per_half):
            p = [0.0, 0.0, 0.0]
            p[ax] = (lo[ax] + hi[ax]) / 2
            p[wa] = lo[wa] + ext[wa] * (k + 0.5) / per_half
            p[oa] = (lo[oa] - g - d / 2) if side < 0 else (hi[oa] + g + d / 2)
            pts.append(V(*p))
            axes.append(axis)
    fill.ChannelPoints, fill.ChannelAxes = pts, axes
    need = g + d + 5.0
    if fill.MoldMargin < need:
        fill.MoldMargin = need
    return pts


def part_step(fill, d):
    p = os.path.join(d, "part.step")
    fill.Part.Shape.exportStep(p)
    return p


def run_cooling(fill, mesh=None, apply=True):
    """模具冷却：周期平均的模具块稳态传热（CalculiX）。apply：把两半模的型腔面平均温度写回模具温度，下一次计算就用它。"""
    from . import moldflow_cool as MC

    ensure_props(fill)
    if not fill.ChannelPoints:
        raise ValueError(tr("还没有水路：先点“水路”", "No cooling channels yet"))
    d = (fill.CaseDir or case_dir(fill)) + "_cool"
    os.makedirs(d, exist_ok=True)
    shape = fill.Part.Shape
    bb = shape.BoundBox
    Te = fill.EjectTemperature or float(MF.materials()[fill.Material].get("T_eject_C") or 0)
    if not Te:
        raise ValueError(tr("要给顶出温度（这种材料的出处里没有）", "Set the ejection temperature"))
    mass_g, dh = MC.cycle_heat(fill.Material, shape.Volume, fill.MeltTemperature, Te)
    t_fill = fill.FillTime if fill.Mode == "time" else shape.Volume / 1000.0 / max(fill.FlowRate, 1e-9)
    if fill.Summary and json.loads(fill.Summary).get("fill_time_s"):
        t_fill = json.loads(fill.Summary)["fill_time_s"]
    t_cycle = t_fill + fill.PackTime + fill.CoolTime + fill.MoldOpenTime
    chans = [{"p0": (p.x, p.y, p.z), "dir": a, "d": fill.ChannelDiameter, "flow": fill.ChannelFlow, "T": fill.CoolantTemperature}
             for p, a in zip(fill.ChannelPoints, fill.ChannelAxes)]
    s = MC.make_cool_setup(part_step=part_step(fill, d), bbox=(bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax),
                           channels=chans, margin=fill.MoldMargin, heat={"mass_g": mass_g, "dh_J_per_kg": dh, "t_cycle_s": t_cycle},
                           split=(open_axis(fill), fill.PartingPlane), **({"mesh": mesh} if mesh else {}))
    r, X, T = MC.run(s, os.path.join(d, "mold"))
    r["t_cycle_s"], r["mass_g"], r["dh_J_per_kg"] = t_cycle, mass_g, dh
    fill.CoolSummary = json.dumps({k: v for k, v in r.items()}, ensure_ascii=False, default=float)
    import numpy as np

    cav = sorted(MC.cavity_nodes(os.path.join(d, "mold")))
    _COOL[fill.Name] = (r, X[cav], np.asarray(T)[cav])
    hv = r.get("T_cavity_halves_C") or {}
    if apply:
        fill.MoldTemperature = round(float(hv.get("A", r["T_cavity_avg_C"])), 1)
        fill.MoldTemperatureB = round(float(hv.get("B", r["T_cavity_avg_C"])), 1)
    return r


def run_warp(fill, mesh=None):
    """翘曲：保压、冷却结束时的体积收缩率 → CalculiX 线弹性（材料要有弹性模量、泊松比的出处）。"""
    import numpy as np

    from . import moldflow_warp as MW

    ensure_props(fill)
    pack_result(fill)
    d = fill.CaseDir + "_warp"
    os.makedirs(d, exist_ok=True)
    if mesh is None:
        mesh = max(min_wall(fill.Part.Shape) / 2, 0.3)
    r, X, U, used = MW.warp_case(fill.CaseDir, part_step(fill, d), os.path.join(d, "fe"), mesh=mesh)
    W = MW.flatness(X[used], U[used])["W"]
    fill.WarpSummary = json.dumps(r, ensure_ascii=False, default=float)
    _WARP[fill.Name] = (r, X[used], np.linalg.norm(W, axis=1))
    return r


# ---------------------------------------------------------------- 命令

def _sel():
    import FreeCADGui as Gui

    return Gui.Selection.getSelectionEx()


def _the_fill(doc=None):
    doc = doc or FreeCAD.ActiveDocument
    fs = [s.Object for s in _sel() if getattr(s.Object, "WQType", "") == "WQFill"] or \
        [o for o in doc.Objects if getattr(o, "WQType", "") == "WQFill"]
    if not fs:
        raise ValueError(tr("还没有填充分析：先选零件点“填充设置”", "No fill analysis yet: select the part and click Fill Setup"))
    return fs[-1]


def cmd_setup():
    def go():
        doc = FreeCAD.ActiveDocument
        part = next((s.Object for s in _sel() if hasattr(s.Object, "Shape") and s.Object.Shape.Solids
                     and getattr(s.Object, "WQType", "") != "WQFill"), None)
        fills = [o for o in doc.Objects if getattr(o, "WQType", "") == "WQFill" and (part is None or o.Part == part)]
        if fills:
            f = fills[-1]
        elif part is not None:
            f = make_fill(doc, part)
        else:
            raise ValueError(tr("先选零件", "Select a part first"))
        mats = MF.materials()
        ids = list(mats)
        names = [tr(mats[k]["name"], mats[k]["name_en"]) for k in ids]
        c = ASK["choice"](tr("填充设置", "Fill setup"), tr("材料：", "Material:"), names, ids.index(f.Material))
        if c is None:
            return f
        f.Material = ids[names.index(c)]
        for prop, lab, unit in (("MeltTemperature", tr("熔体温度", "Melt temperature"), "°C"),
                                ("MoldTemperature", tr("模具温度", "Mold temperature"), "°C")):
            v = ASK["number"](tr("填充设置", "Fill setup"), lab, getattr(f, prop), unit)
            if v is None:
                return f
            setattr(f, prop, v)
        mlabels = [tr(z, e) for _k, z, e in MODES]
        c = ASK["choice"](tr("填充设置", "Fill setup"), tr("充填方式：", "Filling:"), mlabels, [k for k, _z, _e in MODES].index(f.Mode))
        if c is None:
            return f
        f.Mode = MODES[mlabels.index(c)][0]
        first = {"flow": ("FlowRate", tr("流量", "Flow rate"), "cm³/s"), "time": ("FillTime", tr("充填时间", "Fill time"), "s"),
                 "pressure": ("InletPressure", tr("浇口压力（开头 1 % 仍按流量进料）", "Inlet pressure"), "MPa")}[f.Mode]
        for prop, lab, unit in (first, ("PressureLimit", tr("注射压力上限", "Pressure limit"), "MPa")):
            v = ASK["number"](tr("填充设置", "Fill setup"), lab, getattr(f, prop), unit)
            if v is None:
                return f
            setattr(f, prop, v)
        llabels = [tr(z, e) for _k, z, e in LEVELS]
        c = ASK["choice"](tr("填充设置", "Fill setup"), tr("网格：", "Mesh:"), llabels, [k for k, _z, _e in LEVELS].index(f.MeshLevel))
        if c is not None:
            f.MeshLevel = LEVELS[llabels.index(c)][0]
        doc.recompute()
        return f
    return _err(go)


def _picked():
    for s in _sel():
        for name, pp in zip(s.SubElementNames, s.PickedPoints):
            if name.startswith("Face"):
                o = s.Object
                face = o.Shape.getElement(name)
                return o, V(pp), _face_normal(face, V(pp))
    raise ValueError(tr("在零件的面上点一下浇口的位置", "Click the gate location on a face of the part"))


def _cmd_point(kind):
    def go():
        o, p, n = _picked()
        doc = o.Document
        fills = [f for f in doc.Objects if getattr(f, "WQType", "") == "WQFill" and f.Part == o]
        f = fills[-1] if fills else make_fill(doc, o)
        add_point(f, kind, p, n)
        return f
    return _err(go)


def cmd_gate():
    return _cmd_point("gate")


def cmd_vent():
    return _cmd_point("vent")


def cmd_run():
    def go():
        f = _the_fill()
        ok, why = MF.available()
        if not ok:
            raise ValueError(tr("没找到填充分析的求解器（openInjMoldSim + OpenFOAM）。Windows 上运行一次\n{}\n装好（要半小时到一小时，要管理员权限）。\n详情：{}",
                                "Solver not found (openInjMoldSim + OpenFOAM). On Windows run once (30–60 min, needs admin):\n{}\n{}").format(SETUP_PS1, why))
        cell = f.CellSize or MF.cell_size(min_wall(f.Part.Shape), f.MeshLevel)
        n, sec = MF.estimate(f.Part.Shape.Volume, cell)
        if not ASK["yes"](tr("填充分析", "Fill Analysis"),
                          tr("格子 {:.3g} mm，约 {} 格，预计要算 {:.0f} 分钟。开始？", "Cell {:.3g} mm, about {} cells, about {:.0f} min. Start?")
                          .format(cell, n, max(1, sec / 60))):
            return None

        def done(fl):
            ASK["info"](summary_text(fl))
            show(fl, "fillTime")
        return start(f, cell, on_done=done)
    return _err(go)


def cmd_pack():
    def go():
        f = _the_fill()
        ensure_props(f)
        for prop, lab, unit in (("PackTime", tr("保压时间（0 = 不算保压、冷却）", "Packing time (0 = none)"), "s"),
                                ("PackPressure", tr("保压压力（0 = 切换时浇口压力的 80 %）", "Packing pressure (0 = 80 % of switch-over)"), "MPa"),
                                ("CoolTime", tr("保压后冷却时间", "Cooling time after packing"), "s"),
                                ("EjectTemperature", tr("顶出温度（0 = 不报）", "Ejection temperature (0 = none)"), "°C")):
            v = ASK["number"](tr("保压冷却", "Packing / cooling"), lab, getattr(f, prop), unit)
            if v is None:
                return f
            setattr(f, prop, v)
        # 细则-对标SW-26：模具变形（保压后段压力主要靠它）
        v = ASK["number"](tr("保压冷却", "Packing / cooling"),
                          tr("模具柔度（0 = 刚性；参考 0.75）", "Mold compliance (0 = rigid; e.g. 0.75)"), f.MoldCompliance, "µm/MPa")
        if v is None:
            return f
        f.MoldCompliance = max(0.0, v)
        if f.MoldCompliance > 0:
            opts = [tr("系数不变", "Constant coefficient"), tr("随压力变（Delaunay 等实测）", "Pressure-dependent (Delaunay et al.)")]
            c = ASK["choice"](tr("保压冷却", "Packing / cooling"), tr("模壁换热：", "Wall heat transfer:"), opts,
                              1 if f.HeatTransferPressure else 0)
            if c is not None:
                f.HeatTransferPressure = (c == opts[1])
        return f
    return _err(go)


def cmd_channels():
    def go():
        f = _the_fill()
        ensure_props(f)
        for prop, lab, unit in (("ChannelDiameter", tr("水路孔径", "Channel diameter"), "mm"),
                                ("ChannelFlow", tr("每根流量", "Flow per channel"), "L/min"),
                                ("CoolantTemperature", tr("冷却水温度", "Coolant temperature"), "°C")):
            v = ASK["number"](tr("水路", "Cooling channels"), lab, getattr(f, prop), unit)
            if v is None:
                return f
            setattr(f, prop, v)
        n = ASK["number"](tr("水路", "Cooling channels"), tr("每半模几根（沿零件最长方向，直管贯穿模具块）", "Channels per mold half"), 1, "")
        if n is None:
            return f
        auto_channels(f, per_half=max(1, int(n)))
        ASK["info"](tr("排了 {} 根水路（可在属性里改位置）。", "{} channels placed (edit in properties).").format(len(f.ChannelPoints)))
        return f
    return _err(go)


def cmd_cool():
    def go():
        f = _the_fill()
        r = run_cooling(f)
        ASK["info"](summary_text(f) if f.Summary else json.dumps(r, ensure_ascii=False, default=float)[:600])
        if f.Summary:
            show(f, "moldT")
        return r
    return _err(go)


def cmd_warp():
    def go():
        f = _the_fill()
        r = run_warp(f)
        ASK["info"](summary_text(f))
        show(f, "warp")
        return r
    return _err(go)


def cmd_stop():
    return _err(lambda: stop(_the_fill()))


def cmd_results():
    def go():
        f = _the_fill()
        labels = [tr(z, e) for _k, z, e, _u in RESULTS]
        c = ASK["choice"](tr("填充分析结果", "Fill results"), tr("显示：", "Show:"), labels)
        if c is None:
            return None
        return show(f, RESULTS[labels.index(c)][0])
    return _err(go)


def cmd_play():
    return _err(lambda: play(_the_fill()))


def cmd_report():
    def go():
        f = _the_fill()
        ASK["info"](summary_text(f))
        d = ASK["folder"](tr("报告导出到文件夹（取消 = 不导出）", "Export report (cancel = skip)"))
        return report(f, d) if d else None
    return _err(go)


COMMANDS = [
    ("WQ_FillSetup", "填充设置", "Fill Setup", "选零件：材料、熔体 / 模具温度、充填方式（流量或压力）、网格粗细",
     "Material, temperatures, filling mode and mesh", cmd_setup),
    ("WQ_FillGate", "浇口", "Injection Location", "在零件面上点一下，加一个浇口", "Click on a face to add an injection location", cmd_gate),
    ("WQ_FillVent", "出气口", "Vent", "在零件面上点一下，加一个出气口（可不加）", "Click on a face to add a vent (optional)", cmd_vent),
    ("WQ_FillRun", "计算", "Run", "自动划网格、开始算充填（后台算，可停）", "Mesh and run the filling analysis", cmd_run),
    ("WQ_FillPack", "保压冷却", "Pack / Cool", "保压时间、保压压力、冷却时间、顶出温度（给了保压时间，“计算”就接着算保压和冷却）",
     "Packing time and pressure, cooling time, ejection temperature", cmd_pack),
    ("WQ_FillChannels", "水路", "Cooling Channels", "按零件排直管水路：孔径、流量、水温、每半模几根", "Lay out straight cooling channels", cmd_channels),
    ("WQ_FillCool", "模具冷却", "Mold Cooling", "模具块 + 水路的稳态传热（CalculiX），算出两半模的型腔面温度并用作模温",
     "Cycle-averaged mold heat transfer; sets the mold temperatures", cmd_cool),
    ("WQ_FillWarp", "翘曲", "Warpage", "保压冷却后的收缩 → 零件变形（CalculiX），上色显示翘曲", "Shrinkage → part deformation", cmd_warp),
    ("WQ_FillStop", "停止", "Stop", "停止正在算的填充分析（已算的结果保留）", "Stop the running analysis", cmd_stop),
    ("WQ_FillResults", "结果", "Results", "在零件上上色：充填时间、压力、流动前沿温度、熔接线、气穴、收缩率、冻结层、模温、翘曲",
     "Plot fill time, pressure, flow-front temperature, weld lines, air traps", cmd_results),
    ("WQ_FillPlay", "播放充填", "Animate Fill", "按时间播放充填过程", "Animate the filling", cmd_play),
    ("WQ_FillReport", "报告", "Report", "结果摘要（充填时间、短射、压力、锁模力……），导出 CSV", "Summary and CSV report", cmd_report),
]


def register():
    import FreeCADGui as Gui

    from . import electrical as E

    for name, zh, en, tz, te, fn in COMMANDS:
        Gui.addCommand(name, E.Cmd(name, zh, en, tz, te, fn))
