"""渲染（细则-对标SW-9，对标表 10.9）。

引擎：LuxCoreRender 的 Python 包 pyluxcore（Apache 2.0），随安装包带，原样用。
零件 → 按面三角化（带光滑法向）→ 交给引擎；外观、场景、相机都在这里换成 LuxCore 的场景描述。
场景里长度用米（问渠里是 mm，乘 0.001），这样灯光强度好调。
外观只是显示属性：存在零件上（WQAppearance…），不改几何、不改材料。
"""

import array
import math
import os
import shutil
import tempfile
import time

import FreeCAD

from .i18n import tr
from .fcapi import global_placement

V = FreeCAD.Vector
S = 0.001  # mm → m

# 外观库：键 → (中文, 英文, 类型, 默认颜色, 粗糙度)
APPEARANCES = [
    ("steel", "钢", "Steel", "metal", (0.56, 0.57, 0.58), 0.12),
    ("stainless_brushed", "不锈钢拉丝", "Brushed stainless", "metal_aniso", (0.60, 0.59, 0.58), 0.25),
    ("aluminium", "铝", "Aluminium", "metal_preset", (0.91, 0.92, 0.92), 0.10),
    ("copper", "铜", "Copper", "metal_preset", (0.95, 0.64, 0.54), 0.08),
    ("brass", "黄铜", "Brass", "metal", (0.91, 0.78, 0.42), 0.08),
    ("chrome", "镀铬", "Chrome", "metal", (0.55, 0.56, 0.55), 0.01),
    ("plastic_glossy", "亮光塑料", "Glossy plastic", "plastic", (0.80, 0.10, 0.10), 0.04),
    ("plastic_matte", "哑光塑料", "Matte plastic", "plastic", (0.20, 0.30, 0.60), 0.45),
    ("rubber", "橡胶", "Rubber", "plastic", (0.05, 0.05, 0.05), 0.70),
    ("glass_clear", "透明玻璃", "Clear glass", "glass", (1.0, 1.0, 1.0), 0.0),
    ("glass_tinted", "有色玻璃", "Tinted glass", "glass", (0.55, 0.80, 0.70), 0.0),
    ("car_paint", "车漆", "Car paint", "carpaint", (0.05, 0.15, 0.55), 0.0),
    ("matte", "漫反射（检验用）", "Diffuse (test)", "matte", (0.5, 0.5, 0.5), 1.0),
]
APP = {a[0]: a for a in APPEARANCES}
PRESET = {"aluminium": "aluminium", "copper": "copper"}

# 材料名 → 外观（问渠材料设置里的 ShapeMaterial 名，小写后按关键字找）
MATERIAL_KEYWORDS = [
    (("stainless", "inox", "1.4301", "x5crni", "sus304", "sus316", "不锈钢"), "stainless_brushed"),
    (("alumin", "almg", "alsi", "al-", "6061", "7075", "铝"), "aluminium"),
    (("brass", "cuzn", "黄铜"), "brass"),
    (("copper", "cu-", "紫铜", "铜"), "copper"),
    (("steel", "s235", "s275", "s355", "c45", "stahl", "42crmo", "钢", "cast iron", "铸铁"), "steel"),
    (("rubber", "epdm", "nbr", "橡胶"), "rubber"),
    (("glass", "玻璃"), "glass_clear"),
    (("pla", "abs", "pet", "nylon", "pa6", "pa12", "polyamide", "pom", "plastic", "pmma", "acryl", "pc ", "塑料"),
     "plastic_glossy"),
]


def appearance_for_material(name):
    if not name:
        return None
    from . import gbmaterials

    gb = gbmaterials.appearance(name)      # 国标牌号（45、HT200、H62…）
    if gb:
        return gb
    n = name.lower()
    for keys, app in MATERIAL_KEYWORDS:
        if any(k in n for k in keys):
            return app
    return None


def _material_name(obj):
    m = getattr(obj, "ShapeMaterial", None)
    if m is None or not m.Name or m.Name == "Default":
        return None
    return m.Name


def _view_color(obj):
    try:
        vo = obj.ViewObject
        if hasattr(vo, "ShapeAppearance") and vo.ShapeAppearance:
            c = vo.ShapeAppearance[0].DiffuseColor
        else:
            c = vo.ShapeColor
        return (c[0], c[1], c[2])
    except Exception:
        return (0.8, 0.8, 0.8)


# ---------------------------------------------------------------- 零件上的外观
def set_appearance(obj, key, color=None, face=None):
    """贴外观：整个零件，或某一个面（face = 'FaceN'）。只是显示属性。"""
    if key not in APP:
        raise KeyError(key)
    color = tuple(color) if color is not None else APP[key][4]
    if not hasattr(obj, "WQAppearance"):
        obj.addProperty("App::PropertyString", "WQAppearance", "Appearance", "渲染外观（外观库里的键）")
        obj.addProperty("App::PropertyColor", "WQAppearanceColor", "Appearance", "外观颜色")
        obj.addProperty("App::PropertyMap", "WQFaceAppearance", "Appearance", "面上单独贴的外观：FaceN → 键|r,g,b")
    if face:
        m = dict(obj.WQFaceAppearance)
        m[face] = "{}|{:.4f},{:.4f},{:.4f}".format(key, *color)
        obj.WQFaceAppearance = m
    else:
        obj.WQAppearance = key
        obj.WQAppearanceColor = color
        if FreeCAD.GuiUp:  # 视图里的颜色也跟着变（和 SolidWorks 贴外观一样看得见）
            try:
                obj.ViewObject.ShapeColor = color
            except Exception:
                pass


def appearance_of(obj, face_name=None):
    """(键, 颜色)。优先：面上贴的 → 零件上贴的 → 按材料自动 → 零件现在的颜色当塑料。"""
    if face_name and hasattr(obj, "WQFaceAppearance"):
        v = dict(obj.WQFaceAppearance).get(face_name)
        if v:
            k, c = v.split("|")
            return k, tuple(float(x) for x in c.split(","))
    if getattr(obj, "WQAppearance", ""):
        c = obj.WQAppearanceColor
        return obj.WQAppearance, (c[0], c[1], c[2])
    auto = appearance_for_material(_material_name(obj))
    if auto:
        return auto, APP[auto][4]
    return "plastic_glossy", _view_color(obj)


def material_props(name, key, color):
    """一个 LuxCore 材料的描述。"""
    _k, _z, _e, kind, _c, rough = APP[key]
    r, g, b = color
    p = "scene.materials.{}".format(name)
    if kind == "matte":
        return ["{}.type = matte".format(p), "{}.kd = {} {} {}".format(p, r, g, b)]
    if kind == "plastic":
        return ["{}.type = glossy2".format(p), "{}.kd = {} {} {}".format(p, r, g, b),
                "{}.ks = 0.04 0.04 0.04".format(p),
                "{}.uroughness = {}".format(p, rough), "{}.vroughness = {}".format(p, rough)]
    if kind in ("metal", "metal_aniso", "metal_preset"):
        t = "scene.textures.{}_fr".format(name)
        if kind == "metal_preset":
            fr = ["{}.type = fresnelpreset".format(t), "{}.name = {}".format(t, PRESET[key])]
        else:
            fr = ["{}.type = fresnelcolor".format(t), "{}.kr = {} {} {}".format(t, r, g, b)]
        v = 0.03 if kind == "metal_aniso" else rough
        return fr + ["{}.type = metal2".format(p), "{}.fresnel = {}_fr".format(p, name),
                     "{}.uroughness = {}".format(p, rough), "{}.vroughness = {}".format(p, v)]
    if kind == "glass":
        return ["{}.type = glass".format(p), "{}.kr = 1 1 1".format(p), "{}.kt = {} {} {}".format(p, r, g, b),
                "{}.interiorior = 1.5".format(p), "{}.exteriorior = 1.0".format(p)]
    if kind == "carpaint":
        return ["{}.type = carpaint".format(p), "{}.kd = {} {} {}".format(p, r, g, b)]
    raise ValueError(kind)


# ---------------------------------------------------------------- 文档里看得见的零件
class Item:
    def __init__(self, label, shape, obj):
        self.label, self.shape, self.obj = label, shape, obj


def _visible(o):
    try:
        return bool(o.ViewObject.isVisible()) if FreeCAD.GuiUp else bool(getattr(o, "Visibility", True))
    except Exception:
        return bool(getattr(o, "Visibility", True))


CONTAINERS = ("App::Part", "PartDesign::Body", "App::DocumentObjectGroup", "Assembly::AssemblyObject", "App::Origin")


def scene_items(doc):
    """装配：每个零件实例（世界坐标）；零件文档：看得见的、有面的对象（Body 用它的形体）。"""
    from . import interference

    asm = interference.assembly_of(doc)
    if asm is not None:
        out = []
        for it in interference.items_of(asm):
            tgt = it.obj.getLinkedObject(True) if hasattr(it.obj, "getLinkedObject") else it.obj
            out.append(Item(it.label, it.shape, tgt))
        return out
    out = []
    for o in doc.Objects:
        if not hasattr(o, "Shape") or o.Shape.isNull() or not o.Shape.Faces or not _visible(o):
            continue
        if o.TypeId in CONTAINERS and o.TypeId != "PartDesign::Body":
            continue
        if o.TypeId == "Sketcher::SketchObject" or o.TypeId.startswith("Part::Part2D"):
            continue
        body = None
        try:
            body = o.getParentGeoFeatureGroup()
        except Exception:
            pass
        if body is not None and body.TypeId == "PartDesign::Body":
            continue  # 用 Body 的形体（只算一次）
        shape = o.Shape.copy()
        try:
            gp = global_placement(o)
            shape.Placement = gp
        except Exception:
            pass
        out.append(Item(o.Label, shape, o))
    return out


def bbox(items):
    bb = FreeCAD.BoundBox()
    for it in items:
        bb.add(it.shape.BoundBox)
    return bb


# ---------------------------------------------------------------- 三角网格
def face_mesh(face, deflection):
    pts, tris = face.tessellate(deflection)
    nors = []
    for p in pts:
        try:
            u, v = face.Surface.parameter(p)
            n = face.normalAt(u, v)
        except Exception:
            n = V(0, 0, 1)
        nors.append(n)
    return pts, tris, nors


def item_meshes(it, deflection):
    """按外观分组：{(键, 颜色): (点, 三角形, 法向)}，单位 m。"""
    groups = {}
    for i, f in enumerate(it.shape.Faces):
        key = appearance_of(it.obj, "Face%d" % (i + 1))
        pts, tris, nors = face_mesh(f, deflection)
        g = groups.setdefault(key, ([], [], []))
        base = len(g[0])
        g[0].extend((p.x * S, p.y * S, p.z * S) for p in pts)
        g[1].extend((a + base, b + base, c + base) for a, b, c in tris)
        g[2].extend((n.x, n.y, n.z) for n in nors)
    return groups


# ---------------------------------------------------------------- 相机
def camera_from_view(view):
    """当前 3D 视图的相机：{type, pos, dir, up, fov(度) 或 height(mm)}。"""
    from pivy import coin

    cam = view.getCameraNode()
    rot = cam.orientation.getValue()
    d = rot.multVec(coin.SbVec3f(0, 0, -1)).getValue()
    u = rot.multVec(coin.SbVec3f(0, 1, 0)).getValue()
    p = cam.position.getValue().getValue()
    out = {"pos": V(*p), "dir": V(*d), "up": V(*u)}
    if cam.getTypeId().getName() == "PerspectiveCamera":
        out.update(type="perspective", fov=math.degrees(cam.heightAngle.getValue()))
    else:
        out.update(type="orthographic", height=cam.height.getValue())
    return out


def camera_props(cam, w, h, bb=None):
    o, d, u = cam["pos"] * S, cam["dir"], cam["up"]
    if cam["type"] == "orthographic" and bb is not None:
        # 问渠的正交相机常常就在零件中间（Coin 正交视图前后都看得见）；LuxCore 只看相机前面：往后退到整个零件之外
        tmin = min((V(x, y, z) - cam["pos"]).dot(d) for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax)
                   for z in (bb.ZMin, bb.ZMax))
        if tmin < 1.0:
            o = o - d * ((1.0 - tmin) * S + 0.01)
    t = o + d
    lines = ["scene.camera.lookat.orig = {} {} {}".format(o.x, o.y, o.z),
             "scene.camera.lookat.target = {} {} {}".format(t.x, t.y, t.z),
             "scene.camera.up = {} {} {}".format(u.x, u.y, u.z)]
    aspect = w / float(h)
    if cam["type"] == "perspective":
        # Coin 的高度角管短边；LuxCore 的 fieldofview 管长边（实测：160 × 120 时差一个宽高比）→ 换成长边的视角
        t = math.tan(math.radians(cam["fov"]) / 2)
        fov = math.degrees(2 * math.atan(t * (aspect if aspect >= 1 else 1 / aspect)))
        lines += ["scene.camera.type = perspective", "scene.camera.fieldofview = {}".format(fov)]
    else:
        hh = cam["height"] * S / 2
        hw = hh * aspect
        if aspect < 1:
            hw, hh = hh, hh / aspect
        lines += ["scene.camera.type = orthographic",
                  "scene.camera.screenwindow = {} {} {} {}".format(-hw, hw, -hh, hh)]
    return lines


# ---------------------------------------------------------------- 场景（灯光、地面、背景）
SCENES = [("studio", "摄影棚", "Studio"), ("outdoor", "室外", "Outdoor"), ("white", "白底产品照", "White product"),
          ("furnace", "均匀光（检验用）", "Uniform (test)")]
ENV = {"rotation": 0.0, "gain": 1.0}  # 环境图的旋转（度）、亮度；渲染窗口里调


def scene_list():
    """渲染窗口的场景下拉：原有 3 种 + 已装的环境图。[(键, 中文, 英文)]"""
    from . import hdri

    out = [x for x in SCENES if x[0] != "furnace"]
    for k in hdri.available():
        h = hdri.H[k]
        out.append(("hdri:" + k, "环境：" + h[1], "HDRI: " + h[2]))
    return out


def light_props(kind, bb, floor=True):
    c = bb.Center * S
    D = max(bb.DiagonalLength * S, 1e-3)
    lines = []
    floor_kd = None
    if kind == "dark":  # 检验用：没有环境光，只有另外放的发光体
        floor = False
    elif kind == "distant":  # 检验用：平行光沿 (1, 0, −1) 方向斜照，没有环境光
        lines += ["scene.lights.d.type = distant", "scene.lights.d.direction = 1 0 -1", "scene.lights.d.theta = 0",
                  "scene.lights.d.gain = 3 3 3"]
        floor = False
    elif kind == "furnace":
        lines += ["scene.lights.env.type = constantinfinite", "scene.lights.env.color = 1 1 1",
                  "scene.lights.env.gain = 1 1 1"]
        floor = False
    elif kind == "studio":
        lines += ["scene.lights.env.type = constantinfinite", "scene.lights.env.color = 1 1 1",
                  "scene.lights.env.gain = 0.12 0.12 0.12"]
        for name, (dx, dy, dz), k in (("key", (-1.2, -1.5, 1.6), 3.0), ("fill", (1.6, -1.0, 0.7), 1.2),
                                      ("rim", (0.4, 1.8, 1.5), 1.8)):
            p = c + V(dx, dy, dz) * D
            r2 = (p - c).Length ** 2
            lines += ["scene.lights.{}.type = sphere".format(name),
                      "scene.lights.{}.position = {} {} {}".format(name, p.x, p.y, p.z),
                      "scene.lights.{}.radius = {}".format(name, 0.15 * D),
                      "scene.lights.{}.color = 1 1 1".format(name),
                      "scene.lights.{}.gain = {} {} {}".format(name, k * r2, k * r2, k * r2)]
        floor_kd = (0.6, 0.6, 0.62)
    elif kind == "outdoor":
        lines += ["scene.lights.sky.type = sky2", "scene.lights.sky.dir = 0.3 -0.4 0.86",
                  "scene.lights.sky.turbidity = 2.2", "scene.lights.sky.groundalbedo = 0.5 0.5 0.5",
                  "scene.lights.sky.gain = 0.00008 0.00008 0.00008",
                  "scene.lights.sun.type = sun", "scene.lights.sun.dir = 0.3 -0.4 0.86",
                  "scene.lights.sun.turbidity = 2.2", "scene.lights.sun.gain = 0.00008 0.00008 0.00008"]
        floor_kd = (0.45, 0.45, 0.42)
    elif kind.startswith("hdri:"):  # 环境图（第二十五轮 1.12）
        from . import hdri

        key = kind[5:]
        f = hdri.path(key)
        if f is None:
            raise IOError(tr("没找到环境图文件：", "HDRI file not found: ") + hdri.filename(key))
        g = ENV.get("gain", 1.0)
        a = math.radians(ENV.get("rotation", 0.0))
        ca, sa = math.cos(a), math.sin(a)
        lines += ["scene.lights.env.type = infinite", 'scene.lights.env.file = "{}"'.format(f.replace("\\", "/")),
                  "scene.lights.env.gamma = 1.0", "scene.lights.env.gain = {0} {0} {0}".format(g),
                  "scene.lights.env.transformation = {} {} 0 0 {} {} 0 0 0 0 1 0 0 0 0 1".format(ca, sa, -sa, ca)]
        floor_kd = (0.5, 0.5, 0.5)
    elif kind == "white":
        lines += ["scene.lights.env.type = constantinfinite", "scene.lights.env.color = 1 1 1",
                  "scene.lights.env.gain = 1.25 1.25 1.25",
                  "scene.lights.top.type = sphere",
                  "scene.lights.top.position = {} {} {}".format(c.x - 0.5 * D, c.y - 0.7 * D, c.z + 2.0 * D),
                  "scene.lights.top.radius = {}".format(0.4 * D),
                  "scene.lights.top.gain = {0} {0} {0}".format(1.2 * (2.2 * D) ** 2)]
        floor_kd = (0.92, 0.92, 0.92)
    else:
        raise ValueError(kind)
    meshes = []
    if floor and floor_kd is not None:
        z = bb.ZMin * S
        L = 30 * D
        P = [(c.x - L, c.y - L, z), (c.x + L, c.y - L, z), (c.x + L, c.y + L, z), (c.x - L, c.y + L, z)]
        meshes.append(("floor", P, [(0, 1, 2), (0, 2, 3)], None))
        lines += ["scene.materials.floor_mat.type = matte",
                  "scene.materials.floor_mat.kd = {} {} {}".format(*floor_kd)]
        if kind.startswith("hdri:"):  # 环境图场景：地面只接阴影、透出环境图（阴影捕捉）
            lines += ["scene.materials.floor_mat.shadowcatcher.enable = 1"]
    return lines, meshes


QUALITY = {"preview": (5, 128), "normal": (60, 1024), "high": (300, 8192)}  # (秒, 每像素最多采样)
QUALITY_NAMES = [("preview", "快速预览", "Preview"), ("normal", "正常", "Normal"), ("high", "高", "High")]


def film_props(w, h, quality="preview", denoise=True, spp=None, seconds=None, scene="studio"):
    t, n = QUALITY[quality]
    lines = ["renderengine.type = PATHCPU", "sampler.type = SOBOL",
             "film.width = {}".format(w), "film.height = {}".format(h),
             "film.outputs.0.type = RGB", "film.outputs.0.filename = rgb.exr",
             "film.outputs.1.type = ALPHA", "film.outputs.1.filename = alpha.exr",
             "film.outputs.2.type = RGB_IMAGEPIPELINE", "film.outputs.2.filename = image.png",
             "path.pathdepth.total = 12", "path.pathdepth.specular = 12",
             # 夹住个别特别亮的采样（金属反射灯光造成的“萤火虫”白点），只影响极少数像素
             "path.clamping.variance.maxvalue = 8",
             "batch.haltspp = {}".format(spp or n), "batch.halttime = {}".format(seconds or t)]
    i = 0
    if denoise:
        lines.append("film.imagepipelines.0.{}.type = INTEL_OIDN".format(i))
        i += 1
    if scene == "white":  # 白底：固定曝光，背景（环境亮度 1.25 × 0.8）正好是白
        lines += ["film.imagepipelines.0.{}.type = TONEMAP_LINEAR".format(i),
                  "film.imagepipelines.0.{}.scale = 0.8".format(i)]
    else:
        lines += ["film.imagepipelines.0.{}.type = TONEMAP_AUTOLINEAR".format(i)]
    lines += ["film.imagepipelines.0.{}.type = GAMMA_CORRECTION".format(i + 1),
              "film.imagepipelines.0.{}.value = 2.2".format(i + 1)]
    return lines


# ---------------------------------------------------------------- 引擎
_INIT = {"done": False}
LOG = []  # 引擎最近的日志（查问题用；只留最后 400 行）


def _log(msg):
    LOG.append(msg)
    if len(LOG) > 400:
        del LOG[:100]


def lux():
    import pyluxcore

    if not _INIT["done"]:
        pyluxcore.Init(_log)
        _INIT["done"] = True
    return pyluxcore


def available():
    try:
        lux()
        return True
    except Exception:
        return False


def deflection_for(bb):
    return max(bb.DiagonalLength * 0.002, 0.02)


def build(items, cam, w, h, scene="studio", quality="preview", denoise=True, floor=True, spp=None,
          seconds=None, extra_meshes=()):
    """建 LuxCore 的 RenderConfig；返回 (config, 说明)。extra_meshes: [(名, 点(m), 三角形, 材料描述行)]。"""
    lc = lux()
    bb = bbox(items) if items else FreeCAD.BoundBox(-1, -1, -1, 1, 1, 1)
    defl = deflection_for(bb)
    lines = camera_props(cam, w, h, bb)
    lights, floor_meshes = light_props(scene, bb, floor)
    lines += lights
    mats = {}
    meshes = []
    for i, it in enumerate(items):
        for (key, color), (P, T, N) in item_meshes(it, defl).items():
            mname = mats.get((key, color))
            if mname is None:
                mname = "m{}".format(len(mats))
                mats[(key, color)] = mname
                lines += material_props(mname, key, color)
            meshes.append(("o{}_{}".format(i, mname), P, T, N, mname))
    for name, P, T, N in floor_meshes:
        meshes.append((name, P, T, N, "floor_mat"))
    for name, P, T, mlines in extra_meshes:
        lines += mlines
        meshes.append((name, P, T, None, name + "_mat"))
    uvs = {}
    if items:  # 贴图（第二十五轮 1.12）：带透明的图片纹理
        from . import decal

        try:
            doc = items[0].obj.Document
            for name, P, T, N, UV, mlines in decal.render_meshes(doc, S, defl):
                lines += mlines
                meshes.append((name, P, T, N, name + "_mat"))
                uvs[name] = UV
        except Exception as e:
            FreeCAD.Console.PrintWarning("WenQuest render: decals skipped: {}\n".format(e))
    sp = lc.Properties()
    sp.SetFromString("\n".join(lines))
    sc = lc.Scene()
    sc.Parse(sp)
    for name, P, T, N, mname in meshes:
        sc.DefineMesh(name + "_shape", P, T, N, uvs.get(name), None, None)
        op = lc.Properties()
        op.SetFromString("scene.objects.{0}.shape = {0}_shape\nscene.objects.{0}.material = {1}".format(name, mname))
        sc.Parse(op)
    cp = lc.Properties()
    cp.SetFromString("\n".join(film_props(w, h, quality, denoise, spp, seconds, scene)))
    return lc.RenderConfig(cp, sc), {"materials": dict((k, v) for k, v in mats.items()), "meshes": len(meshes)}


class Render:
    """一次渲染：start() 后台跑；poll() 取进度；image() 取当前画面（uint8，行从上到下）；stop()；save()。"""

    def __init__(self, cfg, w, h):
        self.lc = lux()
        self.w, self.h = w, h
        self.session = self.lc.RenderSession(cfg)
        self.started = None

    def start(self):
        self.session.Start()
        self.started = time.time()
        return self

    def poll(self):
        self.session.UpdateStats()
        st = self.session.GetStats()
        return {"pass": st.Get("stats.renderengine.pass").GetInt(),
                "time": st.Get("stats.renderengine.time").GetFloat(),
                "done": self.session.HasDone()}

    def wait(self, timeout=600):
        t0 = time.time()
        while not self.session.HasDone() and time.time() - t0 < timeout:
            time.sleep(0.05)
            self.session.UpdateStats()
        return self

    def stop(self):
        try:
            self.session.Stop()
        except Exception:
            pass

    def _out(self, kind, ch):
        import numpy as np

        buf = array.array("f", [0.0]) * (self.w * self.h * ch)
        self.session.GetFilm().GetOutputFloat(kind, buf)
        a = np.frombuffer(buf, dtype=np.float32).reshape(self.h, self.w, ch) if ch > 1 else \
            np.frombuffer(buf, dtype=np.float32).reshape(self.h, self.w)
        # 胶片的第 0 行在下面；而且实测比理想位置低一行（64 × 48 的正交测试：方块应在 32–43 行，胶片给 31–42），
        # 翻过来后再往上挪一行，和问渠 3D 视图同一相机的轮廓逐像素对齐（测试 test_silhouette_matches_view…）
        a = a[::-1]
        return np.concatenate([a[1:], a[-1:]]).copy()

    def rgb(self):
        """线性 RGB（不调色），检验用。"""
        return self._out(self.lc.FilmOutputType.RGB, 3)

    def alpha(self):
        return self._out(self.lc.FilmOutputType.ALPHA, 1)

    def image(self):
        import numpy as np

        if getattr(self, "_stopped", False) is False:
            try:
                self.session.GetFilm().ExecuteImagePipeline(0)
            except Exception:
                pass
        a = self._out(self.lc.FilmOutputType.RGB_IMAGEPIPELINE, 3)
        return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)

    def save(self, path):
        img = self.image()
        qimage(img).save(path)
        return path


def qimage(img):
    from PySide import QtGui

    h, w, _c = img.shape
    q = QtGui.QImage(img.tobytes(), w, h, 3 * w, QtGui.QImage.Format_RGB888)
    return q.copy()


def render_view(doc=None, w=640, h=480, scene="studio", quality="preview", denoise=True, view=None, **kw):
    """用当前视图的相机渲染文档；返回 Render（已开始）。"""
    import FreeCADGui as Gui

    doc = doc or FreeCAD.ActiveDocument
    view = view or Gui.getDocument(doc.Name).ActiveView
    cfg, _info = build(scene_items(doc), camera_from_view(view), w, h, scene, quality, denoise, **kw)
    return Render(cfg, w, h).start()


# ---------------------------------------------------------------- 转台动画
def ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    import glob

    for base in (FreeCAD.getHomePath(), os.path.dirname(os.path.dirname(os.__file__))):
        for pat in ("**/ffmpeg.exe", "**/ffmpeg"):
            hits = glob.glob(os.path.join(base, pat), recursive=True)
            if hits:
                return hits[0]
    return None


def turntable(doc, cam, n=36, w=480, h=360, scene="studio", out=None, spp=32, denoise=True, fps=12):
    """零件绕竖轴（Z，过包围盒中心）转一圈，每帧渲一张；有 FFmpeg 就合成 MP4。返回 (帧文件列表, mp4 或 None)。"""
    items = scene_items(doc)
    bb = bbox(items)
    c = bb.Center
    tmp = tempfile.mkdtemp(prefix="wq_turntable_")
    frames = []
    for k in range(n):
        ang = 360.0 * k / n
        rot = FreeCAD.Placement(V(0, 0, 0), FreeCAD.Rotation(V(0, 0, 1), ang), c)
        its = []
        for it in items:
            s = it.shape.copy()
            s.Placement = rot.multiply(s.Placement)
            its.append(Item(it.label, s, it.obj))
        cfg, _ = build(its, cam, w, h, scene, "preview", denoise, spp=spp, seconds=120)
        r = Render(cfg, w, h).start().wait()
        p = os.path.join(tmp, "f%04d.png" % k)
        r.save(p)
        r.stop()
        frames.append(p)
    mp4 = None
    ff = ffmpeg()
    if ff and out:
        import subprocess

        subprocess.run([ff, "-y", "-loglevel", "error", "-framerate", str(fps), "-i", os.path.join(tmp, "f%04d.png"),
                        "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", out], check=True,
                       creationflags=0x08000000 if os.name == "nt" else 0)
        mp4 = out
    return frames, mp4


# ---------------------------------------------------------------- 界面：外观
def _W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


def _sel_targets():
    import FreeCADGui as Gui

    out = []
    for s in Gui.Selection.getSelectionEx():
        o = s.Object
        tgt = o.getLinkedObject(True) if hasattr(o, "getLinkedObject") else o
        faces = [n for n in s.SubElementNames if n.startswith("Face")]
        out.append((tgt, faces))
    return out


def _ask_appearance(current=None):
    """外观对话框：选外观、颜色 → (键, 颜色) 或 None。"""
    import FreeCADGui as Gui
    from PySide import QtGui

    W = _W()
    dlg = W.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(tr("外观", "Appearance"))
    lay = W.QFormLayout(dlg)
    box = W.QComboBox()
    keys = [a[0] for a in APPEARANCES if a[0] != "matte"]
    box.addItems([tr(APP[k][1], APP[k][2]) for k in keys])
    lay.addRow(tr("外观", "Appearance"), box)
    col = {"c": APP[keys[0]][4]}
    btn = W.QPushButton()

    def paint():
        r, g, b = col["c"]
        btn.setStyleSheet("background: rgb({},{},{});".format(int(r * 255), int(g * 255), int(b * 255)))

    def pick():
        r, g, b = col["c"]
        q = W.QColorDialog.getColor(QtGui.QColor(int(r * 255), int(g * 255), int(b * 255)), dlg)
        if q.isValid():
            col["c"] = (q.redF(), q.greenF(), q.blueF())
            paint()

    def changed(i):
        col["c"] = APP[keys[i]][4]
        paint()

    box.currentIndexChanged.connect(changed)
    btn.clicked.connect(pick)
    paint()
    lay.addRow(tr("颜色", "Color"), btn)
    bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)
    ok = dlg.exec_() if hasattr(dlg, "exec_") else dlg.exec()
    return (keys[box.currentIndex()], col["c"]) if ok else None


ASK = {"appearance": _ask_appearance}


class AppearanceCmd:
    def GetResources(self):
        return {"Pixmap": _icon("WQ_Appearance"), "MenuText": tr("外观", "Appearance"),
                "ToolTip": tr("选零件或面：从外观库贴外观（钢、铝、铜、塑料、玻璃……），可改颜色；渲染时用",
                              "Apply an appearance (steel, aluminium, plastic, glass…) to parts or faces")}

    def IsActive(self):
        return bool(_sel_targets())

    def Activated(self):
        t = _sel_targets()
        r = ASK["appearance"]()
        if not r:
            return None
        doc = FreeCAD.ActiveDocument
        doc.openTransaction(tr("外观", "Appearance"))
        for o, faces in t:
            if faces:
                for f in faces:
                    set_appearance(o, r[0], r[1], f)
            else:
                set_appearance(o, r[0], r[1])
        doc.commitTransaction()
        return r


def _icon(name):
    from . import surfeval

    return surfeval.icon(name)


# ---------------------------------------------------------------- 界面：渲染窗口
RESOLUTIONS = [(640, 480), (1280, 720), (1920, 1080), (800, 800)]


class RenderDialog:
    """渲染窗口：选场景、质量、分辨率、降噪、地面 → 开始；图一点点变清楚；停止；保存 PNG。"""

    def __init__(self, doc=None):
        import FreeCADGui as Gui
        from PySide import QtCore

        W = _W()
        self.doc = doc or FreeCAD.ActiveDocument
        self.view = Gui.getDocument(self.doc.Name).ActiveView
        self.render = None
        d = self.dlg = W.QDialog(Gui.getMainWindow())
        d.setObjectName("WQ_RenderDialog")
        d.setWindowTitle(tr("渲染", "Render"))
        lay = W.QVBoxLayout(d)
        row = W.QHBoxLayout()
        self.scene = W.QComboBox()
        self.scenes = scene_list()
        self.scene.addItems([tr(z, e) for k, z, e in self.scenes])
        self._thumbs()
        self.rot = W.QSpinBox()
        self.rot.setObjectName("env_rotation")
        self.rot.setRange(-180, 180)
        self.rot.setSuffix("°")
        self.gain = W.QDoubleSpinBox()
        self.gain.setObjectName("env_gain")
        self.gain.setRange(0.05, 20.0)
        self.gain.setSingleStep(0.1)
        self.gain.setValue(1.0)
        self.quality = W.QComboBox()
        self.quality.addItems([tr(z, e) for _k, z, e in QUALITY_NAMES])
        self.res = W.QComboBox()
        self.res.addItems(["{} × {}".format(a, b) for a, b in RESOLUTIONS])
        self.denoise = W.QCheckBox(tr("降噪", "Denoise"))
        self.denoise.setChecked(True)
        self.floor = W.QCheckBox(tr("地面", "Floor"))
        self.floor.setChecked(True)
        for lab, w in ((tr("场景", "Scene"), self.scene), (tr("环境旋转", "Env. rotation"), self.rot),
                       (tr("环境亮度", "Env. brightness"), self.gain), (tr("质量", "Quality"), self.quality),
                       (tr("分辨率", "Resolution"), self.res)):
            row.addWidget(W.QLabel(lab))
            row.addWidget(w)
        row.addWidget(self.denoise)
        row.addWidget(self.floor)
        lay.addLayout(row)
        self.label = W.QLabel()
        self.label.setObjectName("image")
        self.label.setMinimumSize(640, 480)
        self.label.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.label)
        self.status = W.QLabel(tr("点“开始”渲染当前视图", "Press Start to render the current view"))
        self.status.setObjectName("status")
        lay.addWidget(self.status)
        btns = W.QHBoxLayout()
        self.b_start = W.QPushButton(tr("开始", "Start"))
        self.b_start.setObjectName("start")
        self.b_stop = W.QPushButton(tr("停止", "Stop"))
        self.b_stop.setObjectName("stop")
        self.b_save = W.QPushButton(tr("保存图片…", "Save image…"))
        self.b_save.setObjectName("save")
        for b in (self.b_start, self.b_stop, self.b_save):
            btns.addWidget(b)
        lay.addLayout(btns)
        self.b_start.clicked.connect(lambda *_a: self.start())
        self.b_stop.clicked.connect(lambda *_a: self.stop())
        self.b_save.clicked.connect(lambda *_a: self.save())
        self.timer = QtCore.QTimer(d)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.tick)
        d.finished.connect(lambda *_a: self.stop())

    def _thumbs(self):
        """环境图场景带缩略图（有缩略图文件时）。"""
        from PySide import QtCore, QtGui

        from . import hdri

        self.scene.setIconSize(QtCore.QSize(64, 32))
        for i, (k, _z, _e) in enumerate(self.scenes):
            if k.startswith("hdri:"):
                t = hdri.path(k[5:], "thumb")
                if t:
                    self.scene.setItemIcon(i, QtGui.QIcon(t))

    def show(self):
        self.dlg.show()
        return self

    def start(self):
        self.stop()
        w, h = RESOLUTIONS[self.res.currentIndex()]
        scene = self.scenes[self.scene.currentIndex()][0]
        ENV["rotation"], ENV["gain"] = float(self.rot.value()), float(self.gain.value())
        q = QUALITY_NAMES[self.quality.currentIndex()][0]
        self.size = (w, h)
        self.status.setText(tr("正在准备场景…", "Preparing scene…"))
        cfg, self.info = build(scene_items(self.doc), camera_from_view(self.view), w, h, scene, q,
                               self.denoise.isChecked(), self.floor.isChecked())
        self.render = Render(cfg, w, h).start()
        self.timer.start()

    def tick(self):
        from PySide import QtGui

        if self.render is None:
            return
        st = self.render.poll()
        img = qimage(self.render.image())
        from PySide import QtCore

        self.label.setPixmap(QtGui.QPixmap.fromImage(img).scaled(self.label.size(), QtCore.Qt.KeepAspectRatio,
                                                                 QtCore.Qt.SmoothTransformation))
        self.status.setText(tr("第 {} 遍，{:.1f} 秒{}", "pass {}, {:.1f} s{}").format(
            st["pass"], st["time"], tr("，完成", ", done") if st["done"] else ""))
        if st["done"]:
            self.timer.stop()
        self.last = st

    def stop(self):
        self.timer.stop()
        if self.render is not None:
            self.tick_final()
            self.render.stop()

    def tick_final(self):
        try:
            self.tick()
        except Exception:
            pass

    def save(self, path=None):
        if self.render is None:
            return None
        if path is None:
            path = ASK_SAVE["fn"]()
        if path:
            self.render.save(path)
        return path


def _ask_save():
    import FreeCADGui as Gui

    p, _f = _W().QFileDialog.getSaveFileName(Gui.getMainWindow(), tr("保存图片", "Save image"), "", "PNG (*.png)")
    return p or None


ASK_SAVE = {"fn": _ask_save}
_DIALOG = {"d": None}


class RenderCmd:
    def GetResources(self):
        return {"Pixmap": _icon("WQ_Render"), "MenuText": tr("渲染", "Render"),
                "ToolTip": tr("照片级渲染当前视图：场景、质量、降噪，存成图片",
                              "Photorealistic render of the current view")}

    def IsActive(self):
        import FreeCADGui as Gui

        return Gui.ActiveDocument is not None and FreeCAD.ActiveDocument is not None and available()

    def Activated(self):
        _DIALOG["d"] = RenderDialog().show()
        return _DIALOG["d"]


def _ask_turntable():
    import FreeCADGui as Gui

    W = _W()
    n, ok = W.QInputDialog.getInt(Gui.getMainWindow(), tr("转台动画", "Turntable"), tr("帧数", "Frames"), 36, 4, 720)
    if not ok:
        return None
    p, _f = W.QFileDialog.getSaveFileName(Gui.getMainWindow(), tr("保存动画", "Save video"), "", "MP4 (*.mp4)")
    return (n, p) if p else None


ASK_TT = {"fn": _ask_turntable}


class TurntableCmd:
    def GetResources(self):
        return {"Pixmap": _icon("WQ_Turntable"), "MenuText": tr("转台动画", "Turntable"),
                "ToolTip": tr("零件绕竖轴转一圈，渲成 MP4", "Render a 360° turntable video")}

    def IsActive(self):
        import FreeCADGui as Gui

        return Gui.ActiveDocument is not None and FreeCAD.ActiveDocument is not None and available()

    def Activated(self):
        import FreeCADGui as Gui

        r = ASK_TT["fn"]()
        if not r:
            return None
        n, path = r
        doc = FreeCAD.ActiveDocument
        frames, mp4 = turntable(doc, camera_from_view(Gui.getDocument(doc.Name).ActiveView), n, out=path)
        if mp4 is None:
            FreeCAD.Console.PrintWarning(tr("没找到 FFmpeg，只出了单帧图片：{}\n", "FFmpeg not found; frames in {}\n")
                                         .format(os.path.dirname(frames[0])))
        return frames, mp4


def register():
    import FreeCADGui as Gui

    Gui.addCommand("WQ_Appearance", AppearanceCmd())
    Gui.addCommand("WQ_Render", RenderCmd())
    Gui.addCommand("WQ_Turntable", TurntableCmd())
    from .decal import DecalCommand

    Gui.addCommand("WQ_Decal", DecalCommand())
