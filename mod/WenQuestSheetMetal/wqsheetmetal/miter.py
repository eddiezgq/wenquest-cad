# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 WenQuest
"""斜接法兰（Miter Flange，对标 SolidWorks；细则-对标SW-18，对标表 7.1）。

钣金插件的边线法兰只能沿边折一条直腿（两条相邻边会自动收角）；SolidWorks 的斜接法兰是“按草图轮廓沿一串边扫”。
做法：
- 轮廓草图：一条开口折线，画在垂直于第一条边、过它一个端点的平面上，从板的上表面边线（端点）开始——
  它是法兰**上表面那一面**的线（板的上表面往外延续），板厚加在走向的右手边（和板一样在线的下面 / 里面）。
- 每个拐角做成折弯：线在拐角处是内侧（左转）就用内半径 R，是外侧（右转）就用 R + T；
  根部（板 → 第一段）也是一道折弯，整个轮廓往外挪 r·tan(θ/2)，让折弯正好从板边开始（SolidWorks 的“折弯在外”）。
- 截面沿每条边拉成直棱柱；相邻两段在公共顶点处用角平分面（法向 = 两条边方向之和）切开，各退 g/2，留缝隙 g。
- 和基体合并。板厚、内半径默认取基体（钣金插件基体的 Thickness / Radius），也可以自己填。
"""

import math

import FreeCAD

V = FreeCAD.Vector
TOL = 1e-7


# ---------------------------------------------------------------- 二维：轮廓 → 截面
def _turn(a, b):
    """从方向 a 转到 b 的有向角（弧度，左转为正）。"""
    return math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])


def _unit(p, q):
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dy)
    return (dx / n, dy / n)


def section_2d(points, T, R):
    """points：轮廓折线 [(d, h)]，第一个点在板边 (0, 0)，板在 d < 0、h ∈ [−T, 0]。
    返回截面的闭合边界（二维）：[('L', p, q) | ('A', 圆心, 半径, 起点, 终点, 左转?)]，以及往外挪了多少。"""
    pts = [tuple(map(float, p)) for p in points]
    if len(pts) < 2:
        raise ValueError("profile needs at least one segment")
    if math.hypot(*pts[0]) > 1e-6:
        raise ValueError("profile must start on the selected edge")
    # 根部折弯：板的方向 (1, 0) → 第一段
    d1 = _unit(pts[0], pts[1])
    th0 = _turn((1.0, 0.0), d1)
    r0 = R if th0 > 0 else R + T
    shift = r0 * math.tan(abs(th0) / 2) if abs(th0) > 1e-12 else 0.0
    poly = [(0.0, 0.0)] + [(p[0] + shift, p[1]) for p in pts]
    # 每个拐角：切点、圆心、半径
    segs = []                  # 上表面那条线：直线、圆弧交替
    cur = poly[0]
    for i in range(1, len(poly) - 1):
        a, b, c = poly[i - 1], poly[i], poly[i + 1]
        ua, ub = _unit(a, b), _unit(b, c)
        th = _turn(ua, ub)
        if abs(th) < 1e-12:
            continue
        left = th > 0
        r = R if left else R + T
        k = r * math.tan(abs(th) / 2)
        t1 = (b[0] - ua[0] * k, b[1] - ua[1] * k)
        t2 = (b[0] + ub[0] * k, b[1] + ub[1] * k)
        nl = (-ua[1], ua[0]) if left else (ua[1], -ua[0])   # 指向圆心
        ctr = (t1[0] + nl[0] * r, t1[1] + nl[1] * r)
        if math.hypot(t1[0] - cur[0], t1[1] - cur[1]) > 1e-9:
            segs.append(("L", cur, t1))
        segs.append(("A", ctr, r, t1, t2, left))
        cur = t2
    segs.append(("L", cur, poly[-1]))
    # 另一面：往右手边偏 T
    def right(u):
        return (u[1], -u[0])

    other = []
    for s in segs:
        if s[0] == "L":
            u = _unit(s[1], s[2])
            n = right(u)
            other.append(("L", (s[1][0] + n[0] * T, s[1][1] + n[1] * T), (s[2][0] + n[0] * T, s[2][1] + n[1] * T)))
        else:
            _k, c, r, p, q, left = s
            r2 = r + T if left else r - T
            if r2 <= 0:
                raise ValueError("bend radius smaller than thickness on the outside")
            f = r2 / r
            other.append(("A", c, r2, (c[0] + (p[0] - c[0]) * f, c[1] + (p[1] - c[1]) * f),
                          (c[0] + (q[0] - c[0]) * f, c[1] + (q[1] - c[1]) * f), left))
    return segs, other, shift


def _arc_mid(c, r, p, q, left):
    a0 = math.atan2(p[1] - c[1], p[0] - c[0])
    a1 = math.atan2(q[1] - c[1], q[0] - c[0])
    # 左转：沿线走圆心在左边，绕圆心是逆时针
    if left:
        while a1 < a0:
            a1 += 2 * math.pi
    else:
        while a1 > a0:
            a1 -= 2 * math.pi
    m = (a0 + a1) / 2
    return (c[0] + r * math.cos(m), c[1] + r * math.sin(m))


def section_area(points, T, R):
    """截面面积（中性层长 × T，验算用）。"""
    segs, _o, _s = section_2d(points, T, R)
    L = 0.0
    for s in segs:
        if s[0] == "L":
            L += math.hypot(s[2][0] - s[1][0], s[2][1] - s[1][1])
        else:
            _k, c, r, p, q, left = s
            th = abs(_turn(_unit(c, p), _unit(c, q))) if math.hypot(*_unit(c, p)) else 0
            rn = r + T / 2 if left else r - T / 2
            L += rn * th
    return L * T


# ---------------------------------------------------------------- 三维
def _face_3d(points, T, R, origin, out, up):
    """截面放到三维：d → out，h → up，原点 origin。返回平面面。"""
    import Part

    segs, other, _shift = section_2d(points, T, R)

    def P(p):
        return origin + out * p[0] + up * p[1]

    def edge(s, rev=False):
        if s[0] == "L":
            a, b = (s[2], s[1]) if rev else (s[1], s[2])
            return Part.LineSegment(P(a), P(b)).toShape()
        _k, c, r, p, q, left = s
        m = _arc_mid(c, r, p, q, left)
        a, b = (q, p) if rev else (p, q)
        return Part.Arc(P(a), P(m), P(b)).toShape()

    edges = [edge(s) for s in segs]
    edges.append(Part.LineSegment(P(segs[-1][2] if segs[-1][0] == "L" else segs[-1][4]),
                                  P(other[-1][2] if other[-1][0] == "L" else other[-1][4])).toShape())
    edges += [edge(s, True) for s in reversed(other)]
    edges.append(Part.LineSegment(P(other[0][1] if other[0][0] == "L" else other[0][3]),
                                  P(segs[0][1] if segs[0][0] == "L" else segs[0][3])).toShape())
    w = Part.Wire(edges)
    return Part.Face(w)


def _plate_frame(base_shape, edge, s1_dir):
    """选的边的 (上表面法向 up, 往外 out)。上表面 = 这条边相邻的两个平面里法向和轮廓第一段最平行的那个。"""
    faces = [f for f in base_shape.ancestorsOfType(edge, __import__("Part").Face) if "Plane" in f.Surface.TypeId]
    if len(faces) < 2:
        raise ValueError("the edge must be a straight edge between two plane faces")

    def nrm(f):
        u0, u1, v0, v1 = f.ParameterRange
        return f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)

    faces.sort(key=lambda f: -abs(nrm(f).dot(s1_dir)))
    return nrm(faces[0]), nrm(faces[1])


def _chain(edges):
    """把边排成首尾相连的链：[(起点, 终点)]。"""
    segs = [(V(e.Vertexes[0].Point), V(e.Vertexes[-1].Point)) for e in edges]
    chain = [segs.pop(0)]
    while segs:
        a, b = chain[0][0], chain[-1][1]
        for i, (p, q) in enumerate(segs):
            if (p - b).Length < TOL:
                chain.append((p, q))
            elif (q - b).Length < TOL:
                chain.append((q, p))
            elif (q - a).Length < TOL:
                chain.insert(0, (p, q))
            elif (p - a).Length < TOL:
                chain.insert(0, (q, p))
            else:
                continue
            segs.pop(i)
            break
        else:
            raise ValueError("the edges are not connected end to end")
    return chain


def miter_flange(base_shape, edge_names, profile_wire, T, R, gap=0.2):
    """返回 (法兰实体（不含基体）, 合并后的实体)。profile_wire：轮廓（全局坐标的折线）。"""

    edges = [base_shape.getElement(n) for n in edge_names]
    for e in edges:
        if "Line" not in e.Curve.TypeId:
            raise ValueError("only straight edges are supported")
    chain = _chain(edges)
    pverts = [V(v.Point) for v in profile_wire.OrderedVertexes]
    start = pverts[0]
    # 轮廓在哪个端点上：链头或链尾（不在头就把链倒过来）
    if (chain[0][0] - start).Length > 1e-6:
        if (chain[-1][1] - start).Length < 1e-6:
            chain = [(q, p) for p, q in reversed(chain)]
        else:
            raise ValueError("the profile must start at an end of the edge chain")
    s1 = pverts[1] - pverts[0]
    s1.normalize()
    sections = []
    for i, (p, q) in enumerate(chain):
        e = [x for x in edges if min((V(x.Vertexes[0].Point) - p).Length + (V(x.Vertexes[-1].Point) - q).Length,
                                    (V(x.Vertexes[0].Point) - q).Length + (V(x.Vertexes[-1].Point) - p).Length) < 1e-6][0]
        up, out = _plate_frame(base_shape, e, s1 if i == 0 else sections[0][2])
        if i == 0:
            prof = [((v - p).dot(out), (v - p).dot(up)) for v in pverts]
            if any(abs((v - p).dot(q - p)) > 1e-6 * max(1.0, (q - p).Length) for v in pverts):
                raise ValueError("the profile must lie in the plane perpendicular to the first edge")
        sections.append((p, q, up, out))
    T, R = float(T), float(R)
    big = 10 * (sum((q - p).Length for p, q, _u, _o in sections) + max(abs(x) + abs(y) for x, y in prof) + T + R + 10)
    parts = []
    n = len(sections)
    for i, (p, q, up, out) in enumerate(sections):
        t = q - p
        L = t.Length
        t.normalize()
        face = _face_3d(prof, T, R, p - t * big, out, up)
        solid = face.extrude(t * (L + 2 * big))
        for vtx, other_t, sign in _joints(sections, i):
            m = t + other_t
            m.normalize()
            m = m * sign           # 指向要切掉的那一侧；切面从公共顶点往回退 g/2
            solid = solid.cut(_halfspace(vtx - m * (gap / 2), m, big))
        if i == 0 or not _has_prev(sections, i):
            solid = solid.cut(_halfspace(p, -t, big))
        if i == n - 1 or not _has_next(sections, i):
            solid = solid.cut(_halfspace(q, t, big))
        parts.append(solid)
    flange = parts[0]
    for s in parts[1:]:
        flange = flange.fuse(s)
    merged = base_shape.fuse(flange).removeSplitter()
    return flange, merged


def _has_prev(sections, i):
    return i > 0


def _has_next(sections, i):
    return i < len(sections) - 1


def _joints(sections, i):
    """第 i 段两头的斜接：(公共顶点, 相邻段方向, 符号)。"""
    out = []
    p, q = sections[i][0], sections[i][1]
    t = q - p
    t.normalize()
    if i > 0:
        pp, pq = sections[i - 1][0], sections[i - 1][1]
        tp = pq - pp
        tp.normalize()
        # 起点处：切掉 (P − p)·(tp + t) < −g/2 那边 → 法向 −(tp + t)
        out.append((p, tp, -1.0))
    if i < len(sections) - 1:
        np_, nq = sections[i + 1][0], sections[i + 1][1]
        tn = nq - np_
        tn.normalize()
        out.append((q, tn, 1.0))
    return out


def _halfspace(point, normal, big):
    """过 point、法向 normal 那一侧的大盒子（要切掉的部分）。"""
    import Part

    n = V(normal)
    n.normalize()
    a = V(1, 0, 0) if abs(n.x) < 0.9 else V(0, 1, 0)
    u = n.cross(a)
    u.normalize()
    w = n.cross(u)
    box = Part.makeBox(2 * big, 2 * big, big)
    box.Placement = FreeCAD.Placement(point - u * big - w * big, FreeCAD.Rotation(u, w, n, "ZXY"))
    return box


# ---------------------------------------------------------------- 对象
def _thickness_radius(base):
    T = getattr(base, "Thickness", None) or getattr(base, "thickness", None)
    R = getattr(base, "Radius", None) or getattr(base, "radius", None)
    return (float(T.Value if hasattr(T, "Value") else T) if T is not None else None,
            float(R.Value if hasattr(R, "Value") else R) if R is not None else None)


class MiterFlange:
    TYPE = "WQMiterFlange"

    def __init__(self, obj, base, edges, profile):
        obj.addProperty("App::PropertyLinkSub", "baseObject", "MiterFlange", "基体和一串首尾相连的边")
        obj.baseObject = (base, list(edges))
        obj.addProperty("App::PropertyLink", "Profile", "MiterFlange", "轮廓草图（开口折线，从第一条边的端点开始）")
        obj.Profile = profile
        obj.addProperty("App::PropertyLength", "Gap", "MiterFlange", "斜接缝隙").Gap = 0.2
        obj.addProperty("App::PropertyLength", "Thickness", "MiterFlange", "板厚（0 = 取基体的）")
        obj.addProperty("App::PropertyLength", "Radius", "MiterFlange", "内半径（0 = 取基体的）")
        obj.addProperty("App::PropertyString", "WQType", "Base", "").WQType = self.TYPE
        obj.setEditorMode("WQType", 2)
        obj.Proxy = self

    def execute(self, obj):
        base, edges = obj.baseObject
        T0, R0 = _thickness_radius(base)
        T = obj.Thickness.Value or T0
        R = obj.Radius.Value or R0
        if not T or not R:
            raise ValueError("thickness / radius unknown: set Thickness and Radius")
        wire = obj.Profile.Shape.Wires[0]
        _f, merged = miter_flange(base.Shape, edges, wire, T, R, obj.Gap.Value)
        obj.Shape = merged

    def onDocumentRestored(self, obj):
        obj.Proxy = self

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make(base, edges, profile, gap=0.2):
    doc = base.Document
    obj = doc.addObject("Part::FeaturePython", "MiterFlange")
    MiterFlange(obj, base, edges, profile)
    obj.Gap = gap
    if FreeCAD.GuiUp:
        obj.ViewObject.Proxy = 0
        base.ViewObject.Visibility = False
        profile.ViewObject.Visibility = False
    doc.recompute()
    return obj
