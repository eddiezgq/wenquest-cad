"""气管插管（带囊 / 无囊，ISO 5361 类产品）参数化生成器（docs/细则-企业零件库-气管插管.md）。

尺寸全部来自企业库里的 sizes.csv 和 family.yaml 的 params；本文件只有公开标准的值：
- 15 mm 接头的机器端按 ISO 5356-1：锥度 1:40（直径），距锥端 10 mm 处直径 15.47 mm（公开摘要里的值，以标准原文为准）；
- 阀的注射器端按 ISO 80369-7 鲁尔接口：6 % 锥度（简化：只做锥孔，不做螺纹和卡耳）。

坐标：管身中心线在 XY 平面里，弯向 +Y（弯曲中心在 (0, R, 0)）；尖端（斜面长边）在 s = 0、偏向 -Z；
s 沿中心线从尖端量到机器端。墨菲孔在 -Z 侧管壁。
"""

import math

from ..i18n import tr

VERSION = 2  # 2：接头改一次旋转成形（12-21）
VARIANTS = {"cuffed": ("带囊", "Cuffed"), "uncuffed": ("无囊", "Uncuffed")}
COLUMNS = ("size", "id_mm", "od_mm", "length_mm", "cuff_d_mm", "cuff_vol_ml", "cuff_hole_from_tip_mm",
           "line_exit_from_tip_mm", "cuff_end_max_from_tip_mm")
PARAMS = ("bend_radius_mm", "bevel_deg", "line_od_mm", "line_id_mm", "line_length_mm", "cuff_wall_mm",
          "eye_area_ratio", "eye_die", "spigot", "connector", "pilot_balloon", "valve")
SUB = {"spigot": ("len_per_id", "len_min_mm", "len_max_mm", "tip_od_per_id"),
       "connector": ("cone_len_mm", "cone_bore_mm", "flange_od_mm", "flange_len_mm", "wing_span_mm", "wing_width_mm"),
       "pilot_balloon": ("neck_od_mm", "neck_len_mm", "sac_len_mm", "sac_width_mm", "sac_height_mm", "wall_mm",
                         "socket_od_mm", "socket_bore_mm", "socket_len_mm", "passage_d_mm"),
       "valve": ("collar_od_mm", "collar_len_mm", "barrel_od_mm", "barrel_len_mm", "luer_bore_mm", "luer_depth_mm",
                 "channel_d_mm")}
ISO5356_D_MM, ISO5356_AT_MM, ISO5356_TAPER = 15.47, 10.0, 1 / 40.0
LUER_TAPER = 0.06
# 套囊内壁和管外壁之间的粘接间隙（整个套囊外移这么多，套囊直径大 0.04 mm）：截面插值在颈部最多凹进约 13 µm，
# 间隙小于这个就会和管身互相穿透（细则第五节）
BOND_GAP_MM = 0.02
LOOKS = {"Tube": ("glass_tinted", (0.84, 0.92, 0.97)), "Cuff": ("glass_tinted", (0.90, 0.95, 0.99)),
         "InflationLine": ("glass_tinted", (0.84, 0.92, 0.97)), "PilotBalloon": ("glass_tinted", (0.90, 0.95, 0.99)),
         "Connector": ("plastic_glossy", (0.86, 0.87, 0.86)), "Valve": ("plastic_glossy", (0.06, 0.28, 0.66))}


def validate(fam):
    from . import FamilyError

    p = fam.params
    for k, keys in SUB.items():
        lack = [x for x in keys if x not in (p.get(k) or {})]
        if lack:
            raise FamilyError(tr("family.yaml 的 params.{} 缺：{}", "params.{} in family.yaml is missing: {}").format(k, tr("、", ", ").join(lack)))
    sizes = {round(r["size"], 3) for r in fam.rows}
    for lo, die in p["eye_die"]:
        if round(float(die), 3) not in sizes:
            raise FamilyError(tr("eye_die 用的模具规格 {} 不在 sizes.csv 里", "eye_die uses die size {}, which is not in sizes.csv").format(die))
    for r in fam.rows:
        s = r["size"]
        if not r["id_mm"] < r["od_mm"] < r["cuff_d_mm"]:
            raise FamilyError(tr("规格 {:g}：要求 内径 < 外径 < 套囊直径", "Size {:g}: must have inner diameter < outer diameter < cuff diameter").format(s))
        if not r["cuff_hole_from_tip_mm"] < r["cuff_end_max_from_tip_mm"] < r["line_exit_from_tip_mm"] < r["length_mm"]:
            raise FamilyError(tr("规格 {:g}：要求 充气孔 < 套囊近端 < 出线孔 < 管长（都从尖端量）", "Size {:g}: must have inflation hole < proximal end of cuff < line exit hole < tube length (all measured from the tip)").format(s))
        _line_len(p, s)


def _line_len(p, size):
    from . import FamilyError

    for upto, length in p["line_length_mm"]:
        if size <= float(upto) + 1e-9:
            return float(length)
    raise FamilyError(tr("line_length_mm 没有覆盖规格 {:g}", "line_length_mm does not cover size {:g}").format(size))


def _eye_id(fam, size):
    die = None
    for lo, d in sorted(fam.params["eye_die"]):
        if size >= float(lo) - 1e-9:
            die = float(d)
    return fam.row(die)["id_mm"] if die is not None else fam.row(size)["id_mm"]


def build(fam, row, variant):
    """返回 ({零件名: Shape}, meta)。"""
    import FreeCAD as App
    import Part
    from FreeCAD import Vector as V

    p = fam.params
    Z = V(0, 0, 1)
    R = float(p["bend_radius_mm"])
    BEV = math.radians(float(p["bevel_deg"]))
    LOD, LID, CT = float(p["line_od_mm"]), float(p["line_id_mm"]), float(p["cuff_wall_mm"])
    size, ID, OD, L = row["size"], row["id_mm"], row["od_mm"], row["length_mm"]
    CD, d_hole, d_exit, d_cmax = row["cuff_d_mm"], row["cuff_hole_from_tip_mm"], row["line_exit_from_tip_mm"], \
        row["cuff_end_max_from_tip_mm"]
    cuffed = variant == "cuffed"
    w = (OD - ID) / 2
    sp = p["spigot"]
    Ls = min(float(sp["len_max_mm"]), max(float(sp["len_min_mm"]), float(sp["len_per_id"]) * ID))
    r_tip = float(sp["tip_od_per_id"]) * ID / 2
    r_base = OD / 2
    r_bore = min(ID / 2, r_tip - 0.4, 6.0)
    Lst = Ls + 15.0
    sj = L - Lst

    def frame(s):
        if s <= sj:
            th = s / R
            c = V(R * math.sin(th), R - R * math.cos(th), 0)
            t = V(math.cos(th), math.sin(th), 0)
        else:
            th = sj / R
            t = V(math.cos(th), math.sin(th), 0)
            c = V(R * math.sin(th), R - R * math.cos(th), 0) + t * (s - sj)
        return c, t, V(-t.y, t.x, 0)

    def arc(s1, s2, radius):
        return Part.Edge(Part.ArcOfCircle(Part.Circle(V(0, R, 0), Z, radius), s1 / R - math.pi / 2, s2 / R - math.pi / 2))

    def pipe(edge, r):
        p0, t0 = edge.valueAt(edge.FirstParameter), edge.tangentAt(edge.FirstParameter)
        return Part.Wire(edge).makePipeShell([Part.Wire(Part.makeCircle(r, p0, t0))], True, True)

    def revolve(pts, c, t):
        ref = V(0, 0, 1)
        wire = Part.makePolygon([c + t * s + ref * r for s, r in pts] + [c + t * pts[0][0] + ref * pts[0][1]])
        return Part.Face(wire).revolve(c, t, 360)

    P = {}
    # ---- 管身：弯段 + 直段（末端扩口包住接头插入段）
    pre = -OD * 1.5
    e_out = arc(pre, sj, R)
    curved = pipe(e_out, OD / 2).cut(pipe(e_out, ID / 2))
    cj, tj, _ = frame(sj)
    s1 = L - Ls - 3
    prof = [(0, ID / 2), (s1 - sj, ID / 2), (L - Ls - sj, r_tip), (L - sj, r_base),
            (L - sj, r_base + w), (L - Ls - sj, r_tip + w), (s1 - sj, OD / 2), (0, OD / 2)]
    tube = curved.fuse(revolve(prof, cj, tj)).removeSplitter()
    # ---- 斜面
    c0, t0, n0 = frame(0)
    pc, _, _ = frame((OD / 2) / math.tan(BEV))
    u = t0 * math.cos(BEV) + Z * math.sin(BEV)
    m = u.cross(n0).normalize()
    if (frame(pre)[0] - pc).dot(m) < 0:
        m = m * -1
    big = 4 * OD + 40
    box = Part.makeBox(big, big, big)
    zz = m.cross(n0).normalize()
    box.Placement = App.Placement(pc - n0 * (big / 2) - zz * (big / 2), App.Rotation(m, n0, zz, "ZXY"))
    tube = tube.cut(box)
    # ---- 墨菲孔（-Z 侧管壁，椭圆，面积 = eye_area_ratio × 模具规格的管腔面积）
    eID = _eye_id(fam, size)
    b_e = 0.30 * eID
    a_e = float(p["eye_area_ratio"]) * (eID / 2) ** 2 / b_e
    s_e = OD / math.tan(BEV) + a_e + 1.0
    ce, te, ne = frame(s_e)
    eye = Part.Face(Part.Wire(Part.Ellipse(ce + te * a_e, ce + ne * b_e, ce).toShape())).extrude(Z * (-OD))
    tube = tube.cut(eye)
    # ---- 充气腔（凸侧管壁里）和两个孔
    rl = min(0.30, 0.25 * w)
    rc = (ID / 2 + OD / 2) / 2
    if cuffed:
        tube = tube.cut(pipe(arc(d_hole, d_exit, R + rc), rl))
        for s in (d_hole, d_exit):
            c, t, n = frame(s)
            tube = tube.cut(Part.makeCylinder(rl, OD / 2 - rc + 0.3, c - n * rc, n * -1))
    P["Tube"] = tube.removeSplitter()

    s_a = s_e + a_e + 2.0
    s_b = d_cmax - 1.0
    if cuffed:
        P["Cuff"] = _cuff(Part, frame, arc, pipe, P["Tube"], R, OD, CD, CT, s_a, s_b)

    # ---- 15 mm 接头（ISO 5356-1 机器端 + 法兰 + 按规格的插入段）
    P["Connector"] = _connector(fam, Part, V, App, frame(L), Ls, r_base, r_tip, r_bore)

    meta = dict(size=size, variant=variant, ID=ID, OD=OD, L=L, cuffD=CD, cuffVol=row["cuff_vol_ml"], d_hole=d_hole,
                d_exit=d_exit, d_cmax=d_cmax, cuff_start=s_a, cuff_end=s_b, eye_center=s_e, eye_len=2 * a_e,
                eye_w=2 * b_e, eye_area=math.pi * a_e * b_e, lumen_area=math.pi * (ID / 2) ** 2, eye_die_id=eID,
                spigot_len=Ls, spigot_bore=2 * r_bore, bevel_deg=float(p["bevel_deg"]), bend_R=R, Lst=Lst)
    if not cuffed:
        return P, meta

    # ---- 充气管：出线孔 → 指示球囊（凸侧，起始 24° 离开管身）
    L_line = _line_len(p, size)
    off_max, r0 = OD / 2 + 22.0, OD / 2 + 0.35
    k = (off_max - r0) / math.tan(math.radians(24))
    pts = []
    for i in range(80):
        uu = i * 4.0
        c, t, n = frame(d_exit + uu)
        pts.append(c - n * (r0 + (off_max - r0) * (1 - math.exp(-uu / k))))
    bs = Part.BSplineCurve()
    bs.interpolate(pts)
    par = bs.toShape().getParameterByLength(L_line)
    le = Part.Edge(bs, bs.FirstParameter, par)
    p0, tl = le.valueAt(le.FirstParameter), le.tangentAt(le.FirstParameter)
    line = Part.Wire(le).makePipeShell([Part.Wire(Part.makeCircle(LOD / 2, p0, tl))], True, False)
    line = line.cut(Part.Wire(le).makePipeShell([Part.Wire(Part.makeCircle(LID / 2, p0, tl))], True, False))
    if not line.isValid() or len(line.Solids) != 1:
        ann = Part.Face([Part.Wire(Part.makeCircle(LOD / 2, p0, tl)), Part.Wire(Part.makeCircle(LID / 2, p0, tl))])
        line = Part.Wire(le).makePipe(ann)
    line = line.cut(pipe(arc(d_exit - 15, d_exit + 15, R), OD / 2))
    P["InflationLine"] = line.removeSplitter()
    E, dE = le.valueAt(par), le.tangentAt(par).normalize()

    # ---- 指示球囊 + 单向阀（局部坐标轴 +Z；充气管插进颈部 5 mm）
    bal, val, neck0 = _balloon_valve(fam, Part, V, App, LOD)
    xz = V(0, 0, 1)  # 囊体的高度方向朝上（全局 Z），和装在管子上时一致
    rot = App.Rotation(xz, dE.cross(xz), dE, "ZXY")
    plc = App.Placement(E - dE * 5.0 - rot.multVec(V(0, 0, neck0)), rot)
    bal.Placement = plc
    val.Placement = plc.multiply(val.Placement)
    P["PilotBalloon"], P["Valve"] = bal, val
    meta["line_len"] = L_line
    return P, meta


def _cuff(Part, frame, arc, pipe, tube, R, OD, CD, CT, s_a, s_b):
    coll = max(3.0, 0.4 * OD)
    trans = max(4.0, (CD - OD) / 2 * 1.3)
    if s_b - s_a < 2 * (coll + trans):
        trans = max(1.5, (s_b - s_a) / 2 - coll)

    def r_out(s):
        if s <= s_a + coll or s >= s_b - coll:
            return OD / 2 + CT
        if s < s_a + coll + trans:
            k = (s - s_a - coll) / trans
        elif s > s_b - coll - trans:
            k = (s_b - coll - s) / trans
        else:
            k = 1.0
        k = 0.5 - 0.5 * math.cos(math.pi * k)
        return OD / 2 + CT + k * (CD / 2 - OD / 2 - CT)

    def sections(step):
        ks = [i / 10 for i in range(11)]
        ss = [s_a + coll * i / 3 for i in range(4)] + [s_a + coll + trans * k for k in ks[1:]]
        ss += [s_b - coll - trans * (1 - k) for k in ks[:-1]] + [s_b - coll + coll * i / 3 for i in range(4)]
        b0, b1 = s_a + coll + trans, s_b - coll - trans
        nb = max(1, int((b1 - b0) / step))
        ss += [b0 + (b1 - b0) * i / nb for i in range(nb + 1)]
        return sorted(set(round(x, 4) for x in ss))

    def shell(ss, rfun, ext=0.0):
        """一串垂直于中心线的圆放样成实体（截面一直在中心线上）；ext > 0 时两端各伸出 ext（内腔用：两端打通）。
        用放样不用 MakePipeShell：后者在 7.5 号上把实体分成几块。"""
        secs = []
        for s_ in ([s_a - ext] if ext else []) + ss + ([s_b + ext] if ext else []):
            c_, t_, _ = frame(s_)
            secs.append(Part.Wire(Part.makeCircle(rfun(min(max(s_, s_a), s_b)), c_, t_)))
        return Part.makeLoft(secs, True, False)

    g = BOND_GAP_MM

    def good(sh):
        try:
            sh.check(True)
        except Exception:
            return False
        if len(sh.Solids) != 1:
            return False
        try:  # 两个方向取小（见 families.check）
            return min(sh.common(tube).Volume, tube.common(sh).Volume) <= 0.05
        except Exception:
            return False

    # 外形 = 插值外壁 ∪ 精确圆管（颈部外半径少 10 µm）：插值外壁在颈部也会凹进 0.1 mm 以上，凹到内腔以下时套囊会断成几截。
    # 内腔 = 插值内壁 ∪ 精确圆管（管外径/2 + 半个间隙）：套囊材料一定在管外壁以外；内腔两端伸出、打通，免得和外形端面重合。
    # 布尔运算偶尔出坏面：换一组伸出量 / 圆管半径，再不行换一套截面间距重做（细则第五节）
    first = None
    for step in (3.0, 2.0):
        ss = sections(step)
        outer = shell(ss, lambda s_: r_out(s_) + g).fuse(pipe(arc(s_a + 0.01, s_b - 0.01, R), OD / 2 + CT + g * 0.5))
        for ext, off in ((0.5, 0.5), (0.8, 0.5), (0.5, 0.6), (0.3, 0.4)):
            inner = shell(ss, lambda s_: r_out(s_) - CT + g, ext=ext).fuse(
                pipe(arc(s_a - 1, s_b + 1, R), OD / 2 + g * off))
            cuff = outer.cut(inner).removeSplitter()
            if len(cuff.Solids) > 1:  # 布尔结果偶尔在截面过渡处分成几块（共面相接）：合成一个
                try:
                    cuff = cuff.Solids[0].fuse(cuff.Solids[1:]).removeSplitter()
                except Exception:
                    pass
            first = first or cuff
            if good(cuff):
                return cuff
    return first  # 都不行就交出第一次的结果，由 check() 报出来，不插入


def _connector(fam, Part, V, App, end_frame, Ls, r_base, r_tip, r_bore):
    """局部坐标：轴 +Z，原点在法兰朝管子的面（插入段根部）；插入段 z∈[0, Ls]，法兰、机器端在 -Z。"""
    c = fam.params["connector"]
    fl, cl = float(c["flange_len_mm"]), float(c["cone_len_mm"])
    own = fam.part_file("connector")
    if own:
        con = Part.read(own)
    else:
        # 机器端锥、法兰、插入段和内孔一次旋转成形（不做布尔，几个 FreeCAD 版本结果一致）；两片翼另外并上，
        # 翼从法兰里面伸出去，不和法兰端面共面
        r_free = (ISO5356_D_MM - ISO5356_AT_MM * ISO5356_TAPER) / 2
        r_root = (ISO5356_D_MM + (cl - ISO5356_AT_MM) * ISO5356_TAPER) / 2
        rcb, rf = float(c["cone_bore_mm"]) / 2, float(c["flange_od_mm"]) / 2
        z0 = -fl - cl
        prof = [(rcb, z0), (r_free, z0), (r_root, -fl), (rf, -fl), (rf, 0.0), (r_base, 0.0), (r_tip, Ls),
                (r_bore, Ls), (r_bore, -fl), (rcb, -fl)]
        poly = Part.makePolygon([V(r, 0, z) for r, z in prof] + [V(prof[0][0], 0, prof[0][1])])
        con = Part.Face(poly).revolve(V(0, 0, 0), V(0, 0, 1), 360)
        ws, ww = float(c["wing_span_mm"]), float(c["wing_width_mm"])
        r_in = max(r_bore + 0.3, rf - 1.0)  # 翼的根埋进法兰 1 mm，碰不到内孔
        if ws / 2 > rf:
            for sgn in (1, -1):
                x0 = r_in if sgn > 0 else -ws / 2
                con = con.fuse(Part.makeBox(ws / 2 - r_in, ww, fl - 0.02, V(x0, -ww / 2, -fl + 0.01)))
        con = con.removeSplitter()
    ce, te, _ = end_frame
    con.Placement = App.Placement(ce, App.Rotation(V(0, 0, 1), te * -1)).multiply(con.Placement)
    return con


def _balloon_valve(fam, Part, V, App, LOD):
    """指示球囊和阀，局部坐标轴 +Z：阀座 z∈[-0.6, socket_len-0.6]，囊体在 -Z，颈部最前端在返回的 neck0。"""
    b, v = fam.params["pilot_balloon"], fam.params["valve"]
    A = V(0, 0, 1)
    sl, sw, sh, wt = (float(b[k]) for k in ("sac_len_mm", "sac_width_mm", "sac_height_mm", "wall_mm"))
    so, sbo, slen, pas = (float(b[k]) / 2 if k != "socket_len_mm" else float(b[k])
                          for k in ("socket_od_mm", "socket_bore_mm", "socket_len_mm", "passage_d_mm"))
    s_c = -sl / 2 + 0.3
    sac_start = s_c - sl / 2
    neck_end = sac_start + 0.84
    neck0 = neck_end - float(b["neck_len_mm"])
    at = lambda s: V(0, 0, s)  # noqa: E731

    def sac(a, bb, cc):
        secs = []
        for k in (-0.92, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 0.92):
            f = math.sqrt(1 - k * k)
            cen = at(s_c + k * a)
            secs.append(Part.Wire(Part.Ellipse(cen + V(1, 0, 0) * (cc * f), cen + V(0, 1, 0) * (bb * f), cen).toShape()))
        return Part.makeLoft(secs, True, False)

    neck = Part.makeCylinder(float(b["neck_od_mm"]) / 2, float(b["neck_len_mm"]), at(neck0), A)
    neck = neck.cut(Part.makeCylinder(LOD / 2, float(b["neck_len_mm"]) - 0.6, at(neck0 - 0.05), A))
    body = sac(sl / 2, sw / 2, sh / 2).cut(sac(sl / 2 - wt, sw / 2 - wt, sh / 2 - wt))
    body = body.cut(Part.makeCylinder(LOD / 2, 3.0, at(neck_end - 1.44), A))
    socket = Part.makeCylinder(so, slen, at(-0.6), A).cut(Part.makeCylinder(sbo, slen - 2.5, at(2.0), A))
    socket = socket.cut(Part.makeCylinder(pas, 3.0, at(-0.8), A))
    body = body.cut(Part.makeCylinder(so, 8.0, at(-0.3), A)).cut(Part.makeCylinder(pas, 1.6, at(-1.3), A))
    bal = neck.fuse(body).fuse(socket).removeSplitter()

    own = fam.part_file("valve")
    if own:
        val = Part.read(own)
    else:
        top = slen - 0.6  # 阀座端面
        cl, bl = float(v["collar_len_mm"]), float(v["barrel_len_mm"])
        plug = Part.makeCylinder(sbo - 0.0005, top + cl / 2 - 2.0005, at(2.0005), A)  # 伸进卡圈里，连成一体
        collar = Part.makeCylinder(float(v["collar_od_mm"]) / 2, cl, at(top + 0.0005), A)
        barrel = Part.makeCylinder(float(v["barrel_od_mm"]) / 2, bl, at(top + 0.0005 + cl), A)
        end = top + 0.0005 + cl + bl
        d0, dep = float(v["luer_bore_mm"]) / 2, float(v["luer_depth_mm"])
        luer = Part.makeCone(d0 - dep * LUER_TAPER / 2, d0, dep, at(end - dep), A)
        chan = Part.makeCylinder(float(v["channel_d_mm"]) / 2, end - 2.0, at(1.9), A)
        val = plug.fuse(collar).fuse(barrel).cut(luer).cut(chan).removeSplitter()
    return bal, val, neck0
