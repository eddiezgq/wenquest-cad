"""相切配合（细则-对标SW-16，对标表 5.2）。

FreeCAD 的“距离”配合在平面—圆柱面、平面—球面、圆柱面—圆柱面、球面—球面之间，求解器按“面到轴 / 球心的距离
= 给定距离 + 半径”解（AssemblyObject.cpp 的 PlaneCylinder、PlaneSphere、CylinderCylinder……）。距离取 0 就是相切，
这就是 SolidWorks 的相切配合。这里只是把它做成一个按钮：选两个面，检查面的类型，建一个距离为 0、名叫“相切”的配合。
"""

from . import mates
from .i18n import tr

OK_PAIRS = {("Plane", "Cylinder"), ("Plane", "Sphere"), ("Cylinder", "Cylinder"), ("Cylinder", "Sphere"),
            ("Sphere", "Sphere")}


def surface_kind(asm, ref):
    f = mates.face_world(asm, mates.ref_path(asm, ref))
    t = f.Surface.TypeId if hasattr(f, "Surface") else ""
    for k in ("Plane", "Cylinder", "Sphere"):
        if k in t:
            return k
    return t or "?"


def tangent(asm, ref1, ref2):
    """建相切配合；返回配合对象。"""
    k1, k2 = surface_kind(asm, ref1), surface_kind(asm, ref2)
    if (k1, k2) not in OK_PAIRS and (k2, k1) not in OK_PAIRS:
        raise ValueError(tr("相切要选：平面和圆柱面、平面和球面、两个圆柱面（或球面）；现在是 {} 和 {}",
                            "Tangent needs plane/cylinder, plane/sphere or two cylinders; got {} and {}").format(k1, k2))
    if k2 == "Plane" and k1 != "Plane":          # 平面放前面（求解器按“平面—圆柱”的顺序取半径）
        ref1, ref2 = ref2, ref1
    j = mates.new_joint(asm, "Distance", ref1, ref2, tr("相切", "Tangent"))
    j.Distance = 0.0
    if "WQMate" not in j.PropertiesList:
        j.addProperty("App::PropertyString", "WQMate", "WenQuest", tr("问渠配合类型", "WenQuest mate"))
    j.WQMate = "Tangent"
    asm.Document.recompute()
    asm.solve()
    return j


class TangentCommand(mates._MateCommand):
    KIND = "Tangent"
    NEED = 2
    MENU = ("相切", "Tangent")
    TIP = ("选两个面：平面和圆柱面、平面和球面，或两个圆柱面：让它们相切",
           "Select a plane and a cylinder (or sphere), or two cylinders: make them tangent")

    def make(self, asm, refs):
        return tangent(asm, refs[0], refs[1])

