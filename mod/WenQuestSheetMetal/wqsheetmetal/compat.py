# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 WenQuest
"""钣金插件和问渠 CAD 补丁版 FreeCAD 的兼容（不改插件文件，运行时换掉一个函数）。

问题（12-05 在 Eddie 电脑上查出）：问渠 CAD 带的 FreeCAD 补丁 03（Face.curvatureAt 按面的法向取符号，反向面的曲率取反）
改了 curvatureAt 的约定；钣金插件新展开器的 BendDirection.from_face 用 curvatureAt 再按面的方向（Forward / Reversed）
判断折弯向上还是向下——反向面被取反了两次，方向判反。方向反了，折弯余量用 (K − 1) 算：R = 1、T = 2、K = 0.5 时
折弯区展开宽度是 0，生成零长度的边，展开失败（“方盒转钣金”件）；别的尺寸不报错但展开长度错。

换成按几何判断，和 curvatureAt 的约定无关：圆柱面上一点的面法向背着轴线（凸面）→ 向下，朝着轴线（凹面）→ 向上。
这和插件原来在没打补丁的 FreeCAD 上的结果一致（测试里逐个面对照）。
"""

FLAG = "_wq_bend_direction_patched"


def bend_direction_from_geometry(face):
    """'UP' 或 'DOWN'：面法向朝着圆柱轴线（凹）是 UP，背着（凸）是 DOWN。"""
    u0, u1, v0, v1 = face.ParameterRange
    u, v = (u0 + u1) / 2, (v0 + v1) / 2
    p = face.valueAt(u, v)
    n = face.normalAt(u, v)
    s = face.Surface
    c, d = s.Center, s.Axis
    foot = c + d * ((p - c).dot(d) / d.dot(d))
    return "DOWN" if n.dot(p - foot) > 0 else "UP"


def install():
    """把插件的 BendDirection.from_face 换成按几何判断的版本（装一次）。"""
    try:
        import SheetMetalNewUnfolder as NU
    except Exception:
        return False
    BD = NU.BendDirection
    if getattr(BD, FLAG, False):
        return True

    def from_face(bent_face):
        if bent_face.Surface.__class__.__name__ != "Cylinder":
            raise RuntimeError("Unable to determine bend direction from cylindrical face")
        return BD.DOWN if bend_direction_from_geometry(bent_face) == "DOWN" else BD.UP

    BD.from_face = staticmethod(from_face)
    setattr(BD, FLAG, True)
    return True
