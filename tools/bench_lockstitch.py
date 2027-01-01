# -*- coding: utf-8 -*-
"""问渠平缝机 WQ-LS 整机典型案例（wenquest-cad docs/细则-0.7.6.md 第十五节；Eddie 12-12“用我们设计的平缝机作为典型案例验证一下”
“还有整机柔体动力学分析”）。

在装好的问渠 CAD 里由 bench_mbd.py 调用（服务器 bench-mbd.yml），也可本地跑。三维零件是《缝纫机设计与制造》网页版虚拟样机导出的
STEP（freecad-ai-parts examples/wenquest-mbd/06-lockstitch/step），装配体用装配工作台的关节建，其余一律经多体动力学面板。
手算在同目录 handcalc.py（只用 numpy，与求解器无关）。WQ_LS_DIR 指向该目录。
"""

import json
import math
import os
import sys
import time

import FreeCAD as App

LS_DIR = os.environ.get("WQ_LS_DIR", "")
ROTOR_X, ROTOR_R, ROTOR_L = 380.0, 18.0, 40.0          # 电机转子（几何只为显示；惯量在面板里按零件库改成 SGM7J-04A 的值）
FLEX_MAT = "45-QT"                                      # 柔性体材料：45 钢调质（《机械设计》33.11 上轴同材料），7850 kg/m³
RAMP = 0.02                                            # 柔体算例的升速时间 s
FLEX_END = float(os.environ.get("WQ_LS_FLEXEND", "0.006"))   # 柔体整机只算升速前段
X_FRONT, X_REAR = -8.0, 329.0                          # 上轴两个 6201 的位置：虚拟样机机壳上最外两个轴套的中点
X = (1, 0, 0)
Y = (0, 1, 0)


def _hand():
    if LS_DIR not in sys.path:
        sys.path.insert(0, LS_DIR)
    import handcalc

    return handcalc


def _case():
    with open(os.path.join(LS_DIR, "lockstitch-case.json"), encoding="utf-8") as f:
        return json.load(f)


def build_doc(B, name, parts=None, elastic=False, front_x=None):
    """装配体：机壳接地；上轴、下轴、旋梭绕 x 的转动副。平面机构在三维里全用转动副会多出冗余约束（把弹性支承的上轴锁住，
    两个轴承受力变成一样），所以用不冗余的组合：针杆机构 曲柄销圆柱副 + 连杆下销球副 + 针杆移动副；挑线四连杆 曲柄销转动副 +
    挑线杆—连杆球副 + 机壳铰点圆柱副（各自正好约束 12 个，自由度只剩上轴转角）；
    下轴—旋梭用装配工作台的“齿轮”关节（节圆半径 20.7 / 10.3，2:1）"""
    import Part

    c = _case()
    pt = c["points"]
    e = B._asm_env(name)
    o = {}
    for k in parts or ("Frame", "UpperShaft", "NeedleRod", "NeedleBar", "TakeupLever", "TakeupLink", "LowerShaft", "Hook"):
        ob = e["asm"].newObject("Part::Feature", k)
        ob.Shape = Part.read(os.path.join(LS_DIR, "step", f"{k}.step"))
        ob.ShapeMaterial = e["mat"]
        o[k] = ob
    B._ground(e, o["Frame"])
    J = B._ajoint
    if elastic:
        # 上轴不加转动副：两个 6201 弹性支承（面板“加轴承…”），电机转子另起一个零件，经柔性联轴器（衬套）带上轴
        rot = e["asm"].newObject("Part::Feature", "Rotor")
        rot.Shape = Part.makeCylinder(ROTOR_R, ROTOR_L, App.Vector(ROTOR_X, c["HS"], 0), App.Vector(1, 0, 0))
        rot.ShapeMaterial = e["mat"]
        o["Rotor"] = rot
        J(e, "R_rotor", "Revolute", o["Frame"], rot, [ROTOR_X, c["HS"], 0], X)
    else:
        J(e, "R_upper", "Revolute", o["Frame"], o["UpperShaft"],
          pt["upper_axis"] if front_x is None else [front_x, c["HS"], 0.0], X)
    J(e, "R_crank", "Cylindrical", o["UpperShaft"], o["NeedleRod"], pt["crank_pin"], X)
    J(e, "R_rodpin", "Ball", o["NeedleRod"], o["NeedleBar"], pt["rod_lower_pin"], X)
    J(e, "S_needle", "Slider", o["Frame"], o["NeedleBar"], pt["rod_lower_pin"], Y)
    J(e, "R_tkcrank", "Revolute", o["UpperShaft"], o["TakeupLever"], pt["tk_crank_pin"], X)
    J(e, "R_tkM", "Ball", o["TakeupLever"], o["TakeupLink"], pt["tk_M"], X)
    J(e, "R_tkQ", "Cylindrical", o["TakeupLink"], o["Frame"], pt["tk_Q"], X)
    J(e, "R_lower", "Revolute", o["Frame"], o["LowerShaft"], pt["lower_axis"], X)
    J(e, "R_hook", "Revolute", o["Frame"], o["Hook"], pt["hook_axis"], X)
    g = J(e, "G_hook", "Gears", o["LowerShaft"], o["Hook"], pt["lower_axis"], X, at2=pt["hook_axis"], z2=X)
    g.Distance, g.Distance2 = gear_radii(c)
    e["doc"].recompute()
    return e, o


def gear_radii(c):
    """节圆半径按齿数定（下轴大齿轮 36 齿、梭轴小齿轮 18 齿，中心距 YH − YL = 31 mm）：r = a·z/(z1 + z2)。
    虚拟样机图上写的 20.7 / 10.3 是取整，比值 2.0097 会让旋梭每转错 3.5°（本案例查出的问题之一）"""
    a = c["YH"] - c["YL"]
    return a * 36 / 54, a * 18 / 54


def density_of(mat):
    return App.Units.Quantity(mat.PhysicalProperties["Density"]).getValueAs("kg/m^3").Value


def mass_props(o, density):
    """从 FreeCAD 形体直接算（与面板无关）：kg、mm、kg·m²（过质心绕 x）"""
    out = {}
    for k, ob in o.items():
        sol = ob.Shape.Solids                              # STEP 读进来是复合体：逐个实体合成
        V = sum(x.Volume for x in sol)
        cm = sum((x.CenterOfMass * x.Volume for x in sol), App.Vector()) * (1.0 / V)
        I3 = [[0.0] * 3 for _ in range(3)]                 # MatrixOfInertia 是过各自质心、单位密度、mm⁵；平行轴移到合质心
        for x in sol:
            dc = x.CenterOfMass - cm
            d = (dc.x, dc.y, dc.z)
            A = x.MatrixOfInertia.A
            for i in range(3):
                for j in range(3):
                    I3[i][j] += A[4 * i + j] + x.Volume * ((d[0] ** 2 + d[1] ** 2 + d[2] ** 2) * (i == j) - d[i] * d[j])
        I3 = [[v * 1e-15 * density for v in r] for r in I3]
        out[k] = {"m": V * 1e-9 * density, "cm": [cm.x, cm.y, cm.z], "Ixx": I3[0][0], "I3": I3}
    return out


def _setup_rigid(B, p, revs=2, steps_per_rev=360, n_rpm=5000.0):
    """面板操作：皮带（上、下轴同步带 1:1）、驱动（上轴匀速）、下轴初速度、不计重力、动力学"""
    c = _case()
    dlg = p.belt_dialog()
    dlg.ji.setCurrentIndex(dlg.ji.findData("R_upper"))
    dlg.jj.setCurrentIndex(dlg.jj.findData("R_lower"))
    r = c["pulley_radius_mm"]
    dlg.ri.setText(f"{r:g}")
    dlg.rj.setText(f"{r:g}")
    dlg.k.setText("200")          # 每段带刚度 N/mm（示意：100XL037 的刚度样本没有）
    dlg.f0.setText("60")          # 初拉力：两边之和 120 N（《机械设计》33.11 _ls.py BELT_N，示意）
    dlg.mu.setText("10")          # 同步带靠齿传动不打滑：摩擦系数取大，结果里核对全程没打滑
    dlg.cd.setText("0.05")
    dlg._ok()
    assert dlg.result_element, dlg.err.text()
    belt = dlg.result_element
    assert p.add_element(belt), p.status.text()
    assert p.set_drive("R_upper", "speed", n_rpm), p.status.text()
    assert p.set_drive("R_lower", "initial", n_rpm * 6), p.status.text()
    end = revs * 60.0 / n_rpm
    t0 = time.time()
    d = B._solve(p, "dynamic", round(end, 9), revs * steps_per_rev)
    return d, belt, time.time() - t0


def _quat_R(e):
    e0, e1, e2, e3 = e
    return [[1 - 2 * (e2 * e2 + e3 * e3), 2 * (e1 * e2 - e0 * e3), 2 * (e1 * e3 + e0 * e2)],
            [2 * (e1 * e2 + e0 * e3), 1 - 2 * (e1 * e1 + e3 * e3), 2 * (e2 * e3 - e0 * e1)],
            [2 * (e1 * e3 - e0 * e2), 2 * (e2 * e3 + e0 * e1), 1 - 2 * (e1 * e1 + e2 * e2)]]


def _point_track(d, bid, p0, cm0):
    """零件上一点（θ = 0 时世界坐标 p0）随时间的世界坐标"""
    import numpy as np

    b = d["bodies"][bid]
    out = []
    r0 = np.asarray(p0) - np.asarray(cm0)
    for cm, e in zip(b["cm_mm"], b["euler_parameters"]):
        out.append(np.asarray(cm) + np.asarray(_quat_R(e)) @ r0)
    return np.asarray(out)


def check_lockstitch_rigid(B):
    """刚体整机，上轴 5000 r/min 匀速 2 转：核对 1 针杆、2 挑线、3 旋梭、4 惯性转矩、6 同步带，及上轴受力（细则十五）"""
    import numpy as np

    H = _hand()
    c = _case()
    pt = c["points"]
    n = 5000.0
    w = n * math.pi / 30
    e, o = build_doc(B, "lockstitch_rigid")
    mp = mass_props(o, density_of(e["mat"]))
    mech = H.Mechanism(mp)
    p = B.open_panel()
    shots, notes, ok = [], [], True
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        p.gravity.setCurrentIndex(p.gravity.findData("none"))
        masses = {b["id"]: b["mass_kg"] for b in p.model["bodies"]}
        dm = max(abs(masses[k] - mp[k]["m"]) / mp[k]["m"] for k in masses)
        notes.append(f"零件 {len(masses)} 个、运动副 {len(p.model['joints'])} 个；面板算的质量与形体体积×密度最大相对差 {dm:.1e}")
        ok &= dm < 1e-6
        d, belt, secs = _setup_rigid(B, p, revs=2, steps_per_rev=180)
        t = np.asarray(d["times_s"])
        th = np.unwrap(np.radians(d["measures"]["angle_R_upper"]["values"]))
        ok &= float(np.max(np.abs(th - w * t))) < 1e-9
        # 0 功能平衡：自动挑的积分器也要过（2027-01-01：HHT 漏记驱动在速度投影里做的功，误报 3.4e-3）
        ev = next(v for v in d["verification"] if v["key"] == "energy_drift")
        ok &= ev["status"] == "pass"
        notes.append(f"功能平衡 {ev['value']:.1e}（限 {ev['limit']:g}）：{ev['status']}，积分器 {d['solver'].get('integrator', '')}（自动挑）")
        # 1 针杆
        y = np.asarray(d["bodies"]["NeedleBar"]["cm_mm"])[:, 1]
        drop = y[0] - y
        xh = np.array([H.xN(a) for a in th])
        e1 = float(np.max(np.abs(drop - xh)))
        vy = -np.asarray(d["bodies"]["NeedleBar"]["v_mm_s"])[:, 1] / 1000
        vh = np.array([H.needle_va(a, n)[0] for a in th])
        e1v = float(np.max(np.abs(vy - vh)))
        stroke = float(drop.max() - drop.min())
        ok &= e1 < 1e-6 and e1v < 1e-6 and abs(stroke - 2 * c["RN"]) < 1e-6
        notes.append(f"① 针杆：行程 {stroke:.6f} mm（2r = {2 * c['RN']:g}），位移与曲柄滑块闭合式最大差 {e1:.1e} mm，"
                     f"速度最大差 {e1v:.1e} m/s（峰值 {np.max(np.abs(vh)):.4f} m/s）")
        # 2 挑线：穿线孔 E 的轨迹与供线量
        E = _point_track(d, "TakeupLever", pt["tk_eye"], mp["TakeupLever"]["cm"])
        Eh = np.array([H.link_pose(math.degrees(a))[2] for a in th])          # (z, y)，原点上轴中心
        e2 = float(np.max(np.hypot(E[:, 2] - Eh[:, 0], E[:, 1] - c["HS"] - Eh[:, 1])))
        Lp = np.hypot(E[:, 2] - H.GUIDE_A[0], E[:, 1] - c["HS"] - H.GUIDE_A[1]) + np.hypot(E[:, 2] - H.GUIDE_B[0], E[:, 1] - c["HS"] - H.GUIDE_B[1])
        one = t <= 60 / n + 1e-12
        S = Lp[one].max() - Lp[one]
        Sh = H.supply(np.degrees(th[one]))
        e2s = float(np.max(np.abs(S - Sh)))
        ok &= e2 < 1e-6 and e2s < 1e-6
        notes.append(f"② 挑线：穿线孔轨迹与四连杆闭合式（书里 LK0）最大差 {e2:.1e} mm；供线量最大 {S.max():.4f} mm，与书里算法最大差 {e2s:.1e} mm")
        # 3 旋梭：转速比与钩线时刻
        lo = np.unwrap(np.radians(d["measures"]["angle_R_lower"]["values"]))
        hk = np.unwrap(np.radians(d["measures"]["angle_R_hook"]["values"]))
        rl, rh = gear_radii(c)
        e3 = float(np.max(np.abs(hk + rl / rh * lo)))
        lag = float(np.max(np.abs(lo - th)))
        slip = any(belt and v for v in d["machinery"][belt["id"]]["slip"])
        ok &= e3 < 1e-9 and not slip
        pc = H.phc0()
        th_pc = math.radians(pc)
        hook_at = math.degrees(-2 * math.radians(pc) + float(np.interp(th_pc, th, hk))) % 360
        notes.append(f"③ 旋梭：转角 = −{rl / rh:.6f} × 下轴（外啮合反向），最大差 {e3:.1e} rad；下轴比上轴最大滞后 {math.degrees(lag):.4f}°（同步带弹性）；"
                     f"钩线时刻 {pc:.3f}°（针回升 2 mm）梭尖在 {hook_at:.1f}°（书里要求 0°，即最上方）——外啮合使旋梭反转，见说明")
        # 4 惯性转矩
        eff = np.asarray(d["motions"]["drive_R_upper"]["effort"])
        bm = d["machinery"][belt["id"]]
        tb = (np.asarray(bm["tight_n"]) - np.asarray(bm["slack_n"]))
        Th = np.array([mech.drive_torque(a, w) for a in th])
        # 皮带在上轴带轮上的转矩：用两边拉力差（方向由数据定号，取与残差更合的号）
        r_m = c["pulley_radius_mm"] / 1000
        cand = [eff - Th - s * tb * r_m for s in (1, -1)]
        res = min(cand, key=lambda x: float(np.max(np.abs(x))))
        e4 = float(np.max(np.abs(res)))
        ok &= e4 < 1e-4 * float(np.max(np.abs(Th)))
        # 书里的三阶级数（往复质量取针杆 + 连杆的一半，平衡块不影响转矩）
        m_rec = mp["NeedleBar"]["m"] + 0.5 * mp["NeedleRod"]["m"]
        lam = c["RN"] / c["LN"]
        Bc = m_rec * (c["RN"] / 1000) ** 2 * w * w
        Ts = Bc * (lam / 4 * np.sin(th) - 0.5 * np.sin(2 * th) - 3 * lam / 4 * np.sin(3 * th))
        notes.append(f"④ 惯性转矩（5000 r/min）：驱动力矩峰值 {np.max(np.abs(eff)):.4f} N·m、峰峰 {np.ptp(eff):.4f}，"
                     f"与功率平衡手算 dE/dθ（加皮带转矩）最大差 {e4:.1e} N·m；书里三阶级数（往复质量 {m_rec * 1000:.1f} g）峰峰 {np.ptp(Ts):.4f} N·m"
                     f"（级数只算针杆，不含挑线杆、连杆转动）")
        # 6 同步带
        T1, T2 = np.asarray(bm["tight_n"]), np.asarray(bm["slack_n"])
        e6 = float(np.max(np.abs(T1 + T2 - 120)))
        notes.append(f"⑥ 同步带：紧边 {T1.min():.3f}–{T1.max():.3f} N、松边 {T2.min():.3f}–{T2.max():.3f} N，两边之和与 2F0 = 120 N 最大差 {e6:.3f} N，"
                     f"全程没打滑：{not slip}")
        ok &= T2.min() > 0 and not slip
        # 上轴总受力（径向，唯一的方向）
        F3 = np.asarray(d["joints"]["R_upper"]["force_n"])
        Rh = np.array([mech.forces(a, w)["R"] for a in th]) - np.column_stack([-(T1 + T2), np.zeros_like(T1)])
        Fj = F3[:, 1:3]
        eR = min(float(np.max(np.linalg.norm(Fj - s * Rh, axis=1))) for s in (1, -1))
        ok &= eR < 1e-4 * float(np.max(np.linalg.norm(Rh, axis=1)))
        notes.append(f"上轴总径向力：峰值 {np.max(np.linalg.norm(Fj, axis=1)):.3f} N，与牛顿—欧拉逐件手算（含皮带拉力）最大差 {eR:.1e} N")
        notes.append(f"耗时：{len(t) - 1} 步、2 转（0.024 s）算了 {secs:.1f} s（积分器：{d['solver'].get('method', '')}）")
        p.show_frame(len(t) // 4)
        shots.append(B.grab("lockstitch_rigid"))
        B.RESULTS.setdefault("_lockstitch", {})["rigid"] = {"secs": secs, "hook_at_catch_deg": hook_at, "peak_torque": float(np.max(np.abs(eff)))}
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    B.record("lockstitch_rigid", ok, "；".join(notes), shots)


def _shaft_angle(d, bid):
    """绕 x 的转角（rad）、角速度（rad/s）：欧拉参数 → 转角，角速度取 w_deg_s 的 x 分量"""
    import numpy as np

    ep = np.asarray(d["bodies"][bid]["euler_parameters"])
    th = np.unwrap(2 * np.arctan2(ep[:, 1], ep[:, 0]))
    w = np.radians(np.asarray(d["bodies"][bid]["w_deg_s"])[:, 0])
    return th, w


def setup_elastic(B, p, mp, end, steps, flex=None):
    """面板操作（细则十五）：转子惯量按零件库、两个 6201 弹性支承（零件库 NSK 6201）、柔性联轴器、同步带、电机（零件库 SGM7J-04A）"""
    c = _case()
    import json as _j

    # 转子惯量：零件库 SGM7J-04A 的 rotor_inertia_kgm2
    lib = os.path.join(os.environ.get("WQ_LIB_DATA", ""), "servo_motor", "servo_motor.yaskawa-electric-corporation.sgm7j-04a.json")
    J_rotor = 4.86e-05
    if os.path.isfile(lib):
        J_rotor = _j.load(open(lib, encoding="utf-8"))["params"]["rotor_inertia_kgm2"]["value"]
    pr = p.part_properties("Rotor")
    I = [list(r) for r in pr["inertia_kg_m2"]]               # 地面系 3×3；转子轴线沿 x
    I[0][0] = J_rotor
    p.set_part_properties("Rotor", pr["mass_kg"], pr["cm_mm"], I)
    bid = B._body_of(p, "UpperShaft")["id"]
    rid = B._body_of(p, "Rotor")["id"]
    brg = []
    for x in (X_FRONT, X_REAR):
        dlg = p.bearing_dialog({"name": "UpperShaft", "body": bid, "point_mm": [x, c["HS"], 0.0]})
        dlg.mode.setCurrentIndex(dlg.mode.findData("elastic"))
        k = next((i for i in range(dlg.part.count()) if "6201" in dlg.part.itemText(i) and "NSK" in dlg.part.itemText(i)), -1)
        assert k > 0, [dlg.part.itemText(i) for i in range(dlg.part.count())]
        dlg.part.setCurrentIndex(k)
        dlg.axis.setText("1, 0, 0")
        dlg.kt.setText("0")
        dlg.n.setText("1")                      # 线性径向刚度 k（对话框缺省 3e4 N/mm）：零预载时赫兹接触刚度趋于零，见说明
        dlg.cd.setText("0.05")                  # 阻尼（示意），刚度用对话框缺省值（6201 的刚度零件库没有）
        dlg._ok()
        assert dlg.result_element, dlg.err.text()
        brg.append(dlg.result_element)
        assert p.add_element(dlg.result_element), p.status.text()
    # 柔性联轴器：只传扭矩（绕 x 刚，其余软），位置在上轴末端
    assert p.add_element({"id": "coupling", "type": "bushing", "body_i": rid, "body_j": bid, "point_mm": [372.0, c["HS"], 0.0],
                          "stiffness_n_per_mm": [1.0, 1.0, 1.0], "damping_n_s_per_mm": [0.001, 0.001, 0.001],
                          "rot_stiffness_n_m_per_deg": [20.0, 0.01, 0.01], "rot_damping_n_m_s_per_deg": [1e-4, 1e-6, 1e-6]}), p.status.text()
    # 同步带：上轴没有转动副，皮带挂不到上轴上——用转子的转动副（转子与上轴同轴、经联轴器同转），见说明
    dlg = p.belt_dialog()
    dlg.ji.setCurrentIndex(dlg.ji.findData("R_rotor"))
    dlg.jj.setCurrentIndex(dlg.jj.findData("R_lower"))
    r = c["pulley_radius_mm"]
    dlg.ri.setText(f"{r:g}")
    dlg.rj.setText(f"{r:g}")
    dlg.k.setText("200")
    dlg.f0.setText("60")
    dlg.mu.setText("10")
    dlg.cd.setText("0.05")
    dlg._ok()
    assert dlg.result_element, dlg.err.text()
    belt = dlg.result_element
    assert p.add_element(belt), p.status.text()
    dlg = p.motor_dialog()
    dlg.joint.setCurrentIndex(dlg.joint.findData("R_rotor"))
    k = next((i for i in range(dlg.part.count()) if "SGM7J-04A" in dlg.part.itemText(i)), -1)
    assert k > 0, [dlg.part.itemText(i) for i in range(dlg.part.count())]
    dlg.part.setCurrentIndex(k)
    dlg._ok()
    assert dlg.result_element, dlg.err.text()
    motor = dlg.result_element
    assert p.add_element(motor), p.status.text()
    for body, mat in (flex or {}).items():
        assert p.set_flex(B._body_of(p, body)["id"], mat), body
    p.gravity.setCurrentIndex(p.gravity.findData("none"))
    # 积分器：有皮带时程序自动选 HHT（α = −0.1），它对转得快、主惯量不等的零件有一阶误差（起动动能多 12 %，细则十五“查出的问题”1）；
    # Eddie 12-12 15:49 定：这类模型在界面里选 DOP853。ADR-0238（12-13）已根治，bench-mbd 输入 ls_integ=HHT 时按自动选的 HHT 验
    p.integ.setCurrentIndex(p.integ.findData(os.environ.get("WQ_LS_INTEG", "DOP853")))
    t0 = time.time()
    p.kind.setCurrentIndex(p.kind.findData("dynamic"))
    p.end.setText(str(end))
    p.steps.setText(str(steps))
    assert p.compute() is True, p.status.text()
    B.pump(lambda: not p.busy, 5400)
    assert p.data is not None, p.status.text()
    d = p.data
    return d, {"bearings": brg, "belt": belt, "motor": motor, "J_rotor": J_rotor, "secs": time.time() - t0, "shaft": bid}


def gui_overhead(B):
    """临时：比较界面边算边画开、关时的耗时（同一起动算例 0.02 s）"""
    import importlib
    for mode in ("live", "nolive"):
        e, o = build_doc(B, f"ls_ovh_{mode}", elastic=True)
        mp = mass_props(o, density_of(e["mat"]))
        p = B.open_panel()
        try:
            assert p.load_document(e["doc"]) is True, p.status.text()
            if mode == "nolive":
                from freecad_addon.gui import mbd_viz
                orig = mbd_viz.LiveMover
                mbd_viz.LiveMover = None
                p.live_timer.setInterval(5000)
            d, info = setup_elastic(B, p, mp, 0.02, 40)
            B.log("overhead", mode, round(info["secs"], 1))
            if mode == "nolive":
                mbd_viz.LiveMover = orig
        finally:
            p.close()
            App.closeDocument(e["doc"].Name)


def check_lockstitch_startup(B):
    """弹性支承整机起动（细则十五 ⑤⑥⑦）：电机按 SGM7J-04A 特性从静止加速，核对到 5000 r/min 的时间（能量法手算）、
    两个 6201 的径向载荷（牛顿—欧拉 + 静力分解，含角加速度）、同步带拉力差、L10"""
    import numpy as np

    H = _hand()
    c = _case()
    e, o = build_doc(B, "lockstitch_startup", elastic=True)
    mp = mass_props(o, density_of(e["mat"]))
    p = B.open_panel()
    shots, notes, ok = [], [], True
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        d, info = setup_elastic(B, p, mp, float(os.environ.get("WQ_LS_END", "0.11")), int(os.environ.get("WQ_LS_STEPS", "1100")))
        B.log("solver", d.get("solver"))
        if os.environ.get("WQ_LS_DUMP"):
            import pickle
            pickle.dump({"d": {k: d[k] for k in ("times_s", "bodies", "measures", "machinery", "joints", "motions", "force_elements", "model") if k in d},
                         "model": p.model, "mp": mp, "info": info}, open(os.environ["WQ_LS_DUMP"], "wb"))
        t = np.asarray(d["times_s"])
        th, w = _shaft_angle(d, info["shaft"])
        B.RESULTS.setdefault("_lockstitch", {})["startup"] = {"secs": info["secs"], "t_end": float(t[-1]), "n_end": float(w[-1] * 30 / math.pi)}
        notes.append(f"算到 {t[-1]:.4f} s（上轴 {w[-1] * 30 / math.pi:.0f} r/min），{len(t) - 1} 个输出点，耗时 {info['secs']:.1f} s")
        mech = H.Mechanism(mp)
        rl, rh = gear_radii(c)
        # ⑦ 起动时间：能量法 T_peak·θ = E(θ, ω)，E = 机构动能 + ½(J_转子 + J_下轴 + (rl/rh)²·J_旋梭)ω²
        def J_axis(k, axis_yz):
            m = mp[k]
            dy, dz = m["cm"][1] - axis_yz[0], m["cm"][2] - axis_yz[1]
            return m["Ixx"] + m["m"] * (dy * dy + dz * dz) * 1e-6
        Jc = info["J_rotor"] + J_axis("LowerShaft", (c["YL"], 0)) + (rl / rh) ** 2 * J_axis("Hook", (c["YH"], 0))
        Tp = info["motor"]["peak_torque_n_m"]
        ths = np.linspace(1e-4, 40 * math.pi, 40001)
        e1 = np.array([mech.ke(a, 1.0) for a in ths]) + 0.5 * Jc
        wh = np.sqrt(Tp * ths / e1)
        th_c = np.concatenate([[0.0], ths])
        tt = np.concatenate([[0.0], np.cumsum(np.diff(th_c) / np.concatenate([[wh[0]], 0.5 * (wh[1:] + wh[:-1])]))])
        tt = tt[1:]
        res7 = {}
        for nn in (2000.0, 5000.0, 5500.0):
            wn = nn * math.pi / 30
            if w.max() < wn:
                continue
            k = int(np.argmax(w >= wn))                     # 第一次到达：前后两点线性插值
            t_m = float(t[k - 1] + (wn - w[k - 1]) / (w[k] - w[k - 1]) * (t[k] - t[k - 1])) if k > 0 else float(t[0])
            t_h = float(np.interp(wn, wh, tt))
            res7[nn] = (t_m, t_h)
        B.log("startup times", res7)
        ok &= 5000.0 in res7 and abs(res7[5000.0][0] - res7[5000.0][1]) < 0.01 * res7[5000.0][1]
        notes.append("⑦ 起动（SGM7J-04A 峰值 {:g} N·m，转子 {:.3g} kg·m²）：".format(Tp, info["J_rotor"])
                     + "、".join(f"到 {nn:.0f} r/min 用 {tm * 1000:.2f} ms（能量法手算 {th_ * 1000:.2f} ms，差 {100 * (tm - th_) / th_:+.2f} %）"
                                 for nn, (tm, th_) in res7.items()))
        # ⑤ 两个 6201：径向载荷对牛顿—欧拉 + 静力分解（含角加速度；皮带挂在转子上，不进上轴）
        al = np.gradient(w, t)
        mc = d["machinery"]
        bf, br = info["bearings"]
        Ff, Fr = np.asarray(mc[bf["id"]]["radial_n"]), np.asarray(mc[br["id"]]["radial_n"])
        hf, hr = [], []
        for a_, w_, al_ in zip(th, w, al):
            Rf, Rr = mech.bearing_split(a_, max(w_, 1e-9), X_FRONT, X_REAR, al_)
            hf.append(np.linalg.norm(Rf))
            hr.append(np.linalg.norm(Rr))
        hf, hr = np.asarray(hf), np.asarray(hr)
        band, okb = [], True
        nn_ = w * 30 / math.pi
        for lo_, hi_ in ((1000, 2500), (2500, 4000), (4000, 5000), (5000, 5600)):
            sel = (nn_ >= lo_) & (nn_ < hi_)
            if sel.sum() > 3:
                pk = float(np.max(hf[sel]))
                rms = float(np.sqrt(np.mean((Ff[sel] - hf[sel]) ** 2)))
                mx = float(np.max(np.abs(Ff[sel] - hf[sel])))
                rr = float(np.max(np.abs(Fr[sel] - hr[sel])))
                band.append((lo_, hi_, pk, rms, mx, float(np.max(hr[sel])), rr))
                okb &= rms <= 0.03 * pk and mx <= 0.10 * pk and rr <= 0.10 * pk   # 弹性支承轻阻尼，起动冲击后有残余振动
        ok &= okb and len(band) == 4
        B.log("bearing bands", band)
        notes.append("⑤ 6201 径向载荷（弹性支承、含上轴动不平衡力偶）对牛顿—欧拉 + 静力分解：" + "；".join(
            f"{a_:.0f}–{b_:.0f} r/min 前轴承峰值 {pk:.1f} N、均方根差 {rms:.2f} N（{100 * rms / pk:.1f} %）、最大差 {mx:.2f} N，"
            f"后轴承峰值 {rp:.2f} N、最大差 {rr:.2f} N" for a_, b_, pk, rms, mx, rp, rr in band)
            + "（差来自轴在弹性支承上的振动：支承频率约 1 kHz、阻尼小，电机一上来的转矩阶跃激起的振动低速段最明显）")
        lf = mc[bf["id"]].get("life") or {}
        # 5000 r/min 稳态一转的当量载荷与 L10（手算，ISO 281，只有径向力）
        ths1 = np.linspace(0, 2 * math.pi, 361)[:-1]
        P1 = [float(np.linalg.norm(mech.bearing_split(a_, 5000 * math.pi / 30, X_FRONT, X_REAR)[0])) for a_ in ths1]
        Pm, L = H.l10_variable(bf["dynamic_load_rating_n"], P1)
        notes.append(f"前轴承 L10：面板判 {lf.get('status')}（{lf.get('reason', '')}）；手算 5000 r/min 稳态当量载荷 {Pm:.1f} N，"
                     f"L10 = {L:.4g} 转 = {L / 5000 / 60:.0f} h")
        B.RESULTS.setdefault("_lockstitch", {})["bearing_L10h_5000"] = L / 5000 / 60
        # ⑥ 同步带：起动时 紧边 − 松边 = 下轴、旋梭被加速要的转矩 / r
        bm = mc[info["belt"]["id"]]
        dT = np.asarray(bm["tight_n"]) - np.asarray(bm["slack_n"])
        Jl = J_axis("LowerShaft", (c["YL"], 0)) + (rl / rh) ** 2 * J_axis("Hook", (c["YH"], 0))
        wl = np.radians(np.asarray(d["measures"]["speed_R_lower"]["values"]))
        al_l = np.gradient(wl, t)
        need = Jl * al_l / (c["pulley_radius_mm"] / 1000)
        nl = wl * 30 / math.pi
        mid = (t > 0.01) & (nl < 4500)                     # 加速段（电机按峰值转矩加速）
        e6 = abs(float(np.mean(np.abs(dT[mid]))) - float(np.mean(np.abs(need[mid]))))
        ok &= e6 < 0.01 * float(np.mean(np.abs(need[mid]))) and not any(bm["slip"])
        notes.append(f"⑥ 同步带：起动时平均拉力差 {np.mean(np.abs(dT[mid])):.3f} N（手算 J_下轴·α/r = {np.mean(np.abs(need[mid])):.3f} N，"
                     f"差 {e6:.3f} N），打滑：{any(bm['slip'])}")
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    B.record("lockstitch_startup", ok, "；".join(notes), shots)


def setup_flex(B, p, flex_bodies, n_rpm, revs, steps_per_rev, alpha=None, rear=True, end=None):
    """柔体整机（细则十五 ⑨–⑬）：上轴前轴承处转动副（驱动 5000 r/min）、后轴承处“点在线上”（面板“加运动副…”）；
    力元还不能挂在柔性零件上（D6a），所以这一算例不加皮带，下轴、旋梭不转"""
    c = _case()
    bid = B._body_of(p, "UpperShaft")["id"]
    if rear:                                          # 刚体上轴不加：后支承与前转动副冗余（冗余在升速结束处让 HHT 收不住）
        assert p.add_element({"id": "rear_brg", "type": "joint", "joint_type": "point_on_line", "part_i": "Frame",
                              "part_j": "UpperShaft", "point_mm": [X_REAR, c["HS"], 0.0], "axis": [1.0, 0.0, 0.0]}), p.status.text()
        p._sync_elements()
    for body in flex_bodies:
        assert p.set_flex(B._body_of(p, body)["id"], FLEX_MAT), body
    # 驱动从静止平滑升速（转速按半个余弦在 RAMP s 内升到 n_rpm，再匀速）：柔性零件一下子拉到 5000 r/min 会激起几千 MPa 的假冲击
    w = n_rpm * 6.0                                   # °/s
    f = (f"IF(time - {RAMP}, {w / 2:g}*(time - {RAMP}/pi*sin(pi*time/{RAMP})), {w / 2 * RAMP:g}, "
         f"{w / 2 * RAMP:g} + {w:g}*(time - {RAMP}))")
    assert p.set_drive("R_upper", "function", f), p.status.text()
    p.gravity.setCurrentIndex(p.gravity.findData("none"))
    if alpha is not None:
        p.integ.setCurrentIndex(p.integ.findData("HHT"))
        p.alpha.setText(alpha)
    t0 = time.time()
    p.kind.setCurrentIndex(p.kind.findData("dynamic"))
    end = end if end is not None else RAMP + revs * 60.0 / n_rpm
    p.end.setText(str(round(end, 9)))
    p.steps.setText(str(max(1, int(round(end / (60.0 / n_rpm) * steps_per_rev)))))
    assert p.compute() is True, p.status.text()
    B.pump(lambda: not p.busy, 3600)
    assert p.data is not None, p.status.text()
    return p.data, time.time() - t0, bid


def explore_flex(B):
    e, o = build_doc(B, "ls_flex", front_x=X_FRONT)
    p = B.open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        bodies = os.environ.get("WQ_LS_FLEX", "UpperShaft,NeedleRod,TakeupLever").split(",")
        d, secs, bid = setup_flex(B, p, bodies, 5000.0, float(os.environ.get("WQ_LS_REVS", "1")),
                                  int(os.environ.get("WQ_LS_SPR", "90")))
        B.log("flex secs", secs, p.status.text()[:3000])
        B.log("measures", list(d["measures"].keys()), "motions", list(d["motions"].keys()))
        for k, v in d["flex"].items():
            B.log("flex", k, v["modes"], [round(f, 1) for f in v["frequencies_hz"][:8]], (v["stress"] or {}).get("peak_mpa"),
                  (v["stress"] or {}).get("peak_node_mm"), list(v["interface_nodes_mm"].keys())[:6])
        if os.environ.get("WQ_LS_DUMP"):
            import pickle
            pickle.dump({"d": {k: d[k] for k in ("times_s", "bodies", "measures", "joints", "motions", "flex") if k in d}, "model": p.model},
                        open(os.environ["WQ_LS_DUMP"], "wb"))
    finally:
        p.close()


def shaft_slabs(shape, x0, x1, dx):
    """上轴切成厚 dx 的薄片（与包络大方块求交），每片：节点区间、截面惯性矩（mm⁴，两方向平均）、体积（mm³）、
    绕直径的体积惯量（mm⁵）。给手算的梁单元用（质量和刚度分布都来自三维模型本身）"""
    import Part

    xs, Iarea, vol, ip, cyz = [x0], [], [], [], []
    x = x0
    while x < x1 - 1e-9:
        L = min(dx, x1 - x)
        box = Part.makeBox(L, 400, 400, App.Vector(x, -200 + 165.5, -200))
        c = shape.common(box)
        V = sum(s.Volume for s in c.Solids)
        if V <= 0:
            Iarea.append(1e-6)
            vol.append(0.0)
            ip.append(0.0)
            cyz.append((0.0, 0.0))
        else:
            cm_ = sum((s.CenterOfMass * s.Volume for s in c.Solids), App.Vector()) * (1.0 / V)
            cyz.append((cm_.y - 165.5, cm_.z))
            A = c.Solids[0].MatrixOfInertia.A if len(c.Solids) == 1 else None
            if A is None:
                A = [0.0] * 16
                cm = sum((s.CenterOfMass * s.Volume for s in c.Solids), App.Vector()) * (1.0 / V)
                for s in c.Solids:
                    d = s.CenterOfMass - cm
                    a = s.MatrixOfInertia.A
                    A[5] += a[5] + s.Volume * (d.x ** 2 + d.z ** 2)
                    A[10] += a[10] + s.Volume * (d.x ** 2 + d.y ** 2)
            Iy = (A[5] - V * L * L / 12) / L
            Iz = (A[10] - V * L * L / 12) / L
            Iarea.append(max(0.5 * (Iy + Iz), 1e-6))
            vol.append(V)
            ip.append(0.5 * (A[5] + A[10]))
        x += L
        xs.append(x)
    return xs, Iarea, vol, ip, cyz


def _hand_beam(H, slabs, E_pa=2.1e11, rho=7850.0):
    xs, Ia, vol, ip, cyz = slabs
    EI = [E_pa * i * 1e-12 for i in Ia]
    m = [v * 1e-9 * rho for v in vol]
    Ip = [x * 1e-15 * rho for x in ip]
    return H.Beam(xs, EI, m, Ip, [(X_FRONT, "clamp"), (X_REAR, "pin")]), m


def check_lockstitch_flex(B):
    """整机柔体（细则十五 ⑨–⑬）：上轴按实体柔性体（45 钢），前轴承处转动副、后轴承处点在线上。
    ⑨ 上轴单独线性化：第一阶弯曲频率对梁单元手算（上轴按三维模型切片得质量、截面惯性矩，前端固定、后端铰支——与运动副一致）；
    ⑫ 整机升速前段：刚体 / 柔性上轴对比（针杆位置、驱动力矩、应力）"""
    import numpy as np

    H = _hand()
    c = _case()
    shots, notes, ok = [], [], True
    # ⑨ 上轴单独
    import Part

    e = B._asm_env("ls_shaft_modes")
    fr = e["asm"].newObject("Part::Feature", "Frame")
    fr.Shape = Part.read(os.path.join(LS_DIR, "step", "Frame.step"))
    sh = e["asm"].newObject("Part::Feature", "UpperShaft")
    sh.Shape = Part.read(os.path.join(LS_DIR, "step", "UpperShaft.step"))
    for ob in (fr, sh):
        ob.ShapeMaterial = e["mat"]
    B._ground(e, fr)
    B._ajoint(e, "R_upper", "Revolute", fr, sh, [X_FRONT, c["HS"], 0.0], X)
    e["doc"].recompute()
    slabs = shaft_slabs(sh.Shape, -30.0, 372.0, 2.0)
    beam, mslab = _hand_beam(H, slabs)
    fh = beam.freqs(3)
    p = B.open_panel()
    try:
        assert p.load_document(e["doc"]) is True, p.status.text()
        assert p.add_element({"id": "rear_brg", "type": "joint", "joint_type": "point_on_line", "part_i": "Frame",
                              "part_j": "UpperShaft", "point_mm": [X_REAR, c["HS"], 0.0], "axis": [1.0, 0.0, 0.0]}), p.status.text()
        p._sync_elements()
        assert p.set_flex(B._body_of(p, "UpperShaft")["id"], FLEX_MAT)
        p.kind.setCurrentIndex(p.kind.findData("linear"))
        p.gravity.setCurrentIndex(p.gravity.findData("none"))
        t0 = time.time()
        assert p.compute() is True, p.status.text()
        B.pump(lambda: not p.busy, 1800)
        assert p.data is not None, p.status.text()
        fm = sorted(m["frequency_hz"] for m in p.data["linear"]["modes"] if m["frequency_hz"] > 1.0)
        f1 = fm[0]
        d9 = (f1 - fh[0]) / fh[0]
        ok &= abs(d9) < 0.10
        notes.append(f"⑨ 上轴（前端转动副当固定、后端点在线上当铰支）第一阶弯曲 {f1:.1f} Hz，梁单元手算（三维模型切 2 mm 薄片）{fh[0]:.1f} Hz，"
                     f"差 {100 * d9:+.1f} %（运动副在柔性体上连一小块区域，比点支承略硬）；工作 5000 r/min = 83.3 Hz，"
                     f"比值 {f1 / 83.333:.2f}；全部 {[round(x, 1) for x in fm[:6]]}；用时 {time.time() - t0:.0f} s")
        B.RESULTS.setdefault("_lockstitch", {})["shaft_f1"] = (f1, float(fh[0]))
        shots.append(B.grab("lockstitch_shaft_mode"))
    finally:
        p.close()
        App.closeDocument(e["doc"].Name)
    # ⑫ 整机：升速前段（{FLEX_END} s），刚体 / 柔体对比。整段升速 + 一转单机要两个多小时（柔性上轴每步约 1 s），这一轮只算前段，
    # 提速另议（Eddie 12-12 15:49 定）
    runs = {}
    for tag, flex in (("rigid", []), ("flex", ["UpperShaft"])):
        e, o = build_doc(B, f"ls_{tag}", front_x=X_FRONT)
        p = B.open_panel()
        try:
            assert p.load_document(e["doc"]) is True, p.status.text()
            d, secs, bid = setup_flex(B, p, flex, 5000.0, 0, 0, rear=bool(flex), end=FLEX_END)
            t = np.asarray(d["times_s"])
            runs[tag] = {"t": t, "secs": secs, "tip": np.asarray(d["bodies"]["NeedleBar"]["cm_mm"])[:, 1],
                         "eff": np.asarray(d["motions"]["drive_R_upper"]["effort"]), "flex": d.get("flex", {}).get("UpperShaft"),
                         "integ": d["solver"].get("integrator")}
            if tag == "flex":
                p.show_frame(len(t) - 1)
                shots.append(B.grab("lockstitch_flex_stress"))
        finally:
            p.close()
            App.closeDocument(e["doc"].Name)
    rg, fx = runs["rigid"], runs["flex"]
    n_end = 5000 * (1 - math.cos(math.pi * FLEX_END / RAMP)) / 2
    dtip = float(np.max(np.abs(fx["tip"] - rg["tip"])) * 1000)
    deff = float(np.max(np.abs(fx["eff"] - rg["eff"])))
    effpk = float(np.max(np.abs(rg["eff"])))
    ok &= deff < 0.05 * effpk
    sm = fx["flex"]["stress"]
    notes.append(f"⑫ 整机升速前 {FLEX_END * 1000:.0f} ms（到 {n_end:.0f} r/min）刚体 / 柔性上轴对比：针杆位置最大差 {dtip:.2f} µm，"
                 f"驱动力矩最大差 {deff:.4f} N·m（峰值 {effpk:.4f}，{100 * deff / effpk:.2f} %）；柔性上轴最大等效应力 "
                 f"{max(sm['max_von_mises_mpa']):.2f} MPa，位置 {[round(x, 1) for x in (sm.get('peak_node_mm') or [])]} mm")
    notes.append(f"耗时（界面里算）：刚体 {rg['secs']:.0f} s、柔体 {fx['secs']:.0f} s（{fx['integ']}，柔性上轴 {fx['flex']['modes']} 个模态坐标）"
                 "——整段升速到 5000 r/min 加一转按这个速度要两个多小时，整机柔体提速另议")
    B.RESULTS.setdefault("_lockstitch", {})["flex"] = {k: v["secs"] for k, v in runs.items()}
    B.record("lockstitch_flex", ok, "；".join(notes), shots)
