# 问渠 CAD 0.4 本机验证：多体动力学新加的力学能力在装好的环境里真能用、数对得上（与 freecad-ai-parts 的回归测试同一组参考值）。
#   set WQCAD_AI_LIB=...\env\Library\Mod\FreeCADAIParts\lib
#   set WQCAD_OUT=...\mbd04-check.json
#   FreeCADCmd.exe run_mbd04_check.py
import json
import math
import os
import sys
import traceback

lib = os.path.abspath(os.environ["WQCAD_AI_LIB"])
out = os.environ.get("WQCAD_OUT", "mbd04-check.json")
sys.path.insert(0, lib)
res = {"lib": lib, "checks": {}}


def check(name, fn):
    try:
        value, ref, ok = fn()
        res["checks"][name] = {"value": value, "ref": ref, "ok": bool(ok)}
    except Exception:
        res["checks"][name] = {"ok": False, "error": traceback.format_exc()[-1500:]}


def drawer(mu, guide):
    from analysis.mbd.dae.run import run_model

    f = {"mu_static": mu, "mu_dynamic": mu, "stiction_speed": 1.0, "transition_speed": 2.0}
    if guide:
        f["guide_length_mm"] = guide
    m = {"format": "mbd-model/1", "name": "drawer", "gravity_mm_s2": [0, 0, 0],
         "bodies": [{"id": "d", "mass_kg": 1.0, "cm_mm": [0, 0, 0], "inertia_kg_m2": {"ixx": 1e-3, "iyy": 1e-3, "izz": 1e-3}}],
         "joints": [{"id": "g", "type": "translational", "body_i": "ground", "body_j": "d", "point_mm": [0, 0, 0],
                     "axis": [1, 0, 0], "initial_speed": 100.0, "friction": f}],
         "forces": [{"id": "P", "type": "force", "body": "d", "point_mm": [0, 100, 0], "fx_n": 20.0},
                    {"id": "R", "type": "force", "body": "d", "point_mm": [0, 0, 0], "fx_n": -10.0}],
         "measures": [{"id": "v", "type": "joint_velocity", "joint": "g"}],
         "analysis": {"type": "dynamic", "end_time_s": 0.1, "output_steps": 10, "rtol": 1e-9, "atol": 1e-11}}
    d, msgs = run_model(m)
    v = d["measures"]["v"]["values"]
    return (v[-1] - v[0]) / 1000 / 0.1, msgs


def guide_length():
    a, _ = drawer(0.1, 100.0)                 # 抽屉效应：(P − R − 2μPh/l)/m = 6 m/s²
    a0, msgs = drawer(0.1, None)              # 不给导轨长度：照旧 10 m/s²，并提示
    hint = any("guide_length_mm" in m for m in msgs)
    return [a, a0, hint], [6.0, 10.0, True], abs(a - 6.0) < 1e-3 and abs(a0 - 10.0) < 1e-6 and hint


def screw():
    from analysis.mbd import mechanisms

    r = mechanisms.transmission_efficiency("C-SCN-LEAD", mechanisms.params("C-SCN-LEAD"),
                                           {"friction_coefficient": 0.1, "thread_angle_deg": 30, "pitch_diameter_mm": 14})[0]
    return [r["eta_f"], r["eta_b"]], [0.463248, -0.137055], abs(r["eta_f"] - 0.463248) < 1e-6 and r["eta_b"] < 0


def gear():
    from analysis.mbd.dae.run import run_model

    k1 = 2.8e5                                # N/mm
    r1, r2 = 20.0, 40.0
    te = {}
    for xi in (0.3, 0.8):                     # 双齿区 / 单齿区
        m = {"format": "mbd-model/1", "name": "gear", "gravity_mm_s2": [0, 0, 0],
             "bodies": [{"id": "g1", "mass_kg": 1, "cm_mm": [0, 0, 0], "inertia_kg_m2": {"ixx": 1e-3, "iyy": 1e-3, "izz": 2e-5}},
                        {"id": "g2", "mass_kg": 1, "cm_mm": [r1 + r2, 0, 0], "inertia_kg_m2": {"ixx": 1e-3, "iyy": 1e-3, "izz": 3e-4}}],
             "joints": [{"id": "j1", "type": "revolute", "body_i": "ground", "body_j": "g1", "point_mm": [0, 0, 0], "axis": [0, 0, 1]},
                        {"id": "j2", "type": "revolute", "body_i": "ground", "body_j": "g2", "point_mm": [r1 + r2, 0, 0], "axis": [0, 0, 1]}],
             "motions": [{"id": "m1", "joint": "j1", "dof": "rotation", "function": "0"}],
             "forces": [{"id": "mesh", "type": "gear_mesh", "joint_i": "j1", "joint_j": "j2", "module_mm": 2.0, "teeth_i": 20,
                         "teeth_j": 40, "pressure_angle_deg": 20.0, "single_tooth_stiffness_n_per_mm": k1, "mesh_phase": xi},
                        {"id": "load", "type": "torque", "body": "g2", "tz_n_m": 100.0}],
             "analysis": {"type": "static"}}
        d, _ = run_model(m)
        te[xi] = d["contacts"]["mesh"]["transmission_error_um"][0]
    F = 100.0 / (0.040 * math.cos(math.radians(20)))
    ref = F / (2 * k1 * 1000) * 1e6
    pp = te[0.8] - te[0.3]
    return pp, ref, abs(pp - ref) < 1e-6 * ref


def pid_delay():
    from analysis.mbd.dae.run import run_model

    J, wn, Ts = 0.05, 600.0, 1e-3
    deg = math.pi / 180
    rho = {}
    for n in (0, 1):
        c = {"id": "pd", "type": "pid", "sensor": "th", "rate_sensor": "w", "setpoint": "10", "actuator": "m",
             "kp": J * wn * wn * deg, "kd": 2 * J * wn * deg, "sample_time_s": Ts, "delay_steps": n}
        m = {"format": "mbd-model/1", "name": "table", "gravity_mm_s2": [0, 0, 0],
             "bodies": [{"id": "b", "mass_kg": 2, "cm_mm": [0, 0, 0], "inertia_kg_m2": {"ixx": 0.01, "iyy": 0.01, "izz": J}}],
             "joints": [{"id": "r", "type": "revolute", "body_i": "ground", "body_j": "b", "point_mm": [0, 0, 0], "axis": [0, 0, 1]}],
             "forces": [{"id": "m", "type": "actuator", "joint": "r"}],
             "measures": [{"id": "th", "type": "joint_angle", "joint": "r"}, {"id": "w", "type": "joint_speed", "joint": "r"}],
             "controllers": [c],
             "analysis": {"type": "dynamic", "end_time_s": 0.02 if n else 0.1, "output_steps": 20, "rtol": 1e-10, "atol": 1e-12}}
        try:
            d, _ = run_model(m)
            rho[n] = d["control_sampling"][0]["spectral_radius"]
        except Exception as exc:              # 一拍延迟会发散，积分失败时错误信息里要带上“会发散”
            rho[n] = "发散：" + str(exc)[-200:] if "会发散" in str(exc) else ("error: " + str(exc)[-200:])
    ok = isinstance(rho[0], float) and rho[0] < 1 and (
        (isinstance(rho[1], float) and rho[1] > 1) or (isinstance(rho[1], str) and rho[1].startswith("发散")))
    return [rho[0], rho[1]], ["< 1", "> 1 或发散"], ok


check("guide_length", guide_length)
check("screw_self_locking", screw)
check("gear_static_te_pp_um", gear)
check("pid_one_step_delay", pid_delay)
res["ok"] = all(c.get("ok") for c in res["checks"].values())
with open(out, "w", encoding="utf-8") as fh:
    json.dump(res, fh, ensure_ascii=False, indent=1)
print("WQCAD-MBD04", {k: v.get("ok") for k, v in res["checks"].items()}, "OK" if res["ok"] else "NOT OK")
sys.exit(0 if res["ok"] else 1)
