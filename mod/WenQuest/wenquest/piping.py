"""管路的计算核心（细则-对标SW-12）：纯 Python + numpy，不 import FreeCAD。

- 管路库（CSV，一张表：kind = pipe / tube / elbow / tee / flange）
- 硬管：拐角放弯头、分支放三通、两头可放法兰；直管按“中心线长 − 两头管件占去的长度”截断
- 弯管：拐角按弯曲半径弯；最小弯曲半径、最短直段检查；弯管机数据 YBC
- 管内容积、管子质量

中心线和分支沿用第十一轮的路径网（harness.Network）。
"""

import csv
import io
import math

import numpy as np

from . import harness as H

LIB_FIELDS = ["kind", "spec", "od_mm", "wall_mm", "material", "density_kg_m3", "angle_deg", "radius_mm",
              "center_end_mm", "thickness_mm", "flange_od_mm", "min_bend_radius_mm", "min_straight_mm", "note"]
NUM = [f for f in LIB_FIELDS if f not in ("kind", "spec", "material", "note")]
LIB_TEMPLATE = (
    ",".join(LIB_FIELDS) + "\n"
    "pipe,示例-1,60.3,3.2,钢,7850,,,,,,,,示例，非标准 / 厂商数据：请按标准或样本改\n"
    "elbow,示例-1,,,,,90,76.2,,,,,,示例，非标准 / 厂商数据\n")


def load_library(text):
    """读管路库 CSV。返回 [dict]（数值字段空 = None，不猜）。"""
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        k = (row.get("kind") or "").strip().lower()
        if not k:
            continue
        rec = {"kind": k, "spec": (row.get("spec") or "").strip(), "material": (row.get("material") or "").strip(),
               "note": (row.get("note") or "").strip()}
        for f in NUM:
            v = (row.get(f) or "").strip()
            try:
                rec[f] = float(v) if v else None
            except ValueError:
                rec[f] = None
        out.append(rec)
    return out


def find(lib, kind, spec, angle=None, tol=0.01):
    for r in lib:
        if r["kind"] == kind and r["spec"] == spec:
            if angle is None or (r.get("angle_deg") is not None and abs(r["angle_deg"] - angle) <= tol):
                return r
    return None


def bore(pipe):
    if pipe is None or pipe.get("od_mm") is None or pipe.get("wall_mm") is None:
        return None
    return pipe["od_mm"] - 2 * pipe["wall_mm"]


def elbow_takeoff(R, theta_deg):
    """弯头中心到端面（占去的直管长）：R·tan(θ/2)。"""
    return R * math.tan(math.radians(theta_deg) / 2)


def turn_deg(a, b, c):
    """折线 a-b-c 在 b 处的转角（度）：0 = 直着走。"""
    u, w = np.asarray(b, float) - np.asarray(a, float), np.asarray(c, float) - np.asarray(b, float)
    cs = float(np.dot(u, w) / (np.linalg.norm(u) * np.linalg.norm(w)))
    return math.degrees(math.acos(max(-1.0, min(1.0, cs))))


# ---------------------------------------------------------------- 硬管


def hard_layout(polylines, lib, spec, flanges=(False, False), tol=1e-3):
    """硬管布置。polylines：[[点…], …]（分支：一条的端点落在另一条上）。
    返回 {"pipes": [直管], "elbows": [...], "tees": [...], "flanges": [...], "errors": [...], "centerline": 长度}。
    直管：{"line": 第几条, "seg": 第几段, "a": 起点, "b": 终点, "length": 截断后的长度, "cl": 中心线长, "cut": (a 头占去, b 头占去)}。"""
    pipe = find(lib, "pipe", spec)
    out = {"pipes": [], "elbows": [], "tees": [], "flanges": [], "errors": [], "spec": spec}
    if pipe is None:
        out["errors"].append(("管子规格 {} 不在管路库里".format(spec), "Pipe spec {} not in library".format(spec)))
        return out
    # 先用路径网找出分支点（会在被碰到的段中间插点）
    pls = [H.Polyline(p, None, "L{}".format(i)) for i, p in enumerate(polylines)]
    net = H.Network(pls, tol)
    adj = net.adjacency()
    deg = {i: len(adj[i]) for i in adj}
    tee = find(lib, "tee", spec)
    fl = find(lib, "flange", spec)
    ends = []
    for li, pl in enumerate(pls):
        P = pl.points
        n = len(P)
        cut = [0.0] * n  # 每个点上被管件占去的长度（对这条线两边的管子都一样）
        for i in range(n):
            node = net.node_at(P[i])
            d = deg.get(node, 0) if node is not None else 0
            if node is not None and d >= 3:  # 分支点：三通
                if tee is None or tee.get("center_end_mm") is None:
                    out["errors"].append(("{} 处要三通，管路库里没有 {} 的三通（或缺中心到端面）".format(_fmt(P[i]), spec),
                                          "Tee for {} missing".format(spec)))
                else:
                    cut[i] = tee["center_end_mm"]
                    if all(math.dist(P[i], t["at"]) > tol for t in out["tees"]):
                        out["tees"].append({"spec": spec, "at": P[i], "c": tee["center_end_mm"]})
                continue
            if 0 < i < n - 1:
                th = turn_deg(P[i - 1], P[i], P[i + 1])
                if th < 1e-6:
                    continue
                el = find(lib, "elbow", spec, th)
                if el is None or el.get("radius_mm") is None:
                    out["errors"].append(("{} 处转 {:.3f}°，管路库里没有这个角度的 {} 弯头".format(_fmt(P[i]), th, spec),
                                          "No {:.3f}° elbow for {}".format(th, spec)))
                    continue
                t = elbow_takeoff(el["radius_mm"], th)
                cut[i] = t
                out["elbows"].append({"spec": spec, "at": P[i], "angle": th, "R": el["radius_mm"], "takeoff": t,
                                      "prev": P[i - 1], "next": P[i + 1], "line": li})
            elif node is not None and d == 1:  # 管线的端头
                ends.append((li, i, P[i], P[1] if i == 0 else P[-2]))
        for i in range(n - 1):
            a, b = P[i], P[i + 1]
            L = math.dist(a, b)
            out["pipes"].append({"line": li, "seg": i, "a": a, "b": b, "cl": L, "cut": [cut[i], cut[i + 1]],
                                 "length": L - cut[i] - cut[i + 1]})
    # 法兰：第一个、最后一个端头（按 flanges 开关）
    for k, (li, i, p, toward) in enumerate(ends[:1] + ends[-1:] if len(ends) >= 2 else ends):
        want = flanges[0] if k == 0 else flanges[1]
        if not want:
            continue
        if fl is None or fl.get("thickness_mm") is None:
            out["errors"].append(("要法兰，管路库里没有 {} 的法兰（或缺厚度）".format(spec), "Flange for {} missing".format(spec)))
            continue
        out["flanges"].append({"spec": spec, "at": p, "toward": toward, "t": fl["thickness_mm"],
                               "od": fl.get("flange_od_mm")})
        for pp in out["pipes"]:
            if pp["line"] == li and ((i == 0 and pp["seg"] == 0) or (i > 0 and math.dist(pp["b"], p) <= tol)):
                end = 0 if i == 0 else 1
                pp["cut"][end] += fl["thickness_mm"]
                pp["length"] = pp["cl"] - pp["cut"][0] - pp["cut"][1]
    for pp in out["pipes"]:
        if pp["length"] < -1e-9:
            out["errors"].append(("{}→{} 这段太短，放不下两头的管件".format(_fmt(pp["a"]), _fmt(pp["b"])),
                                  "Segment too short for its fittings"))
    out["centerline"] = sum(p["cl"] for p in out["pipes"])
    out["pipe"] = pipe
    return out


def _fmt(p):
    return "({:g}, {:g}, {:g})".format(*[round(x, 3) for x in p])


# ---------------------------------------------------------------- 弯管


def tube_layout(points, lib, spec):
    """弯管：一条折线、每个拐角按弯曲半径 R（库里 tube 的 min_bend_radius_mm）弯。
    返回 {"centerline": 中心线长, "ybc": [(Y, B, C)…], "last_y": 最后一段直段, "checks": [...], "errors": [...]}。
    YBC：Y = 两个弯之间（或端头到第一个弯）的直段长；B = 这个弯的弯曲平面相对上一个弯的转角（度，绕管轴，右手法则，
    第一个弯 B = 0）；C = 弯曲角（度）。"""
    tube = find(lib, "tube", spec)
    out = {"ybc": [], "checks": [], "errors": [], "spec": spec}
    if tube is None:
        out["errors"].append(("弯管规格 {} 不在管路库里".format(spec), "Tube spec {} not in library".format(spec)))
        return out
    R = tube.get("min_bend_radius_mm")
    if R is None:
        out["errors"].append(("{} 缺最小弯曲半径，没法算".format(spec), "Missing bend radius"))
        return out
    P = [np.asarray(p, float) for p in points]
    n = len(P)
    d = [(P[i + 1] - P[i]) / np.linalg.norm(P[i + 1] - P[i]) for i in range(n - 1)]
    ts = [0.0] * n
    C = [0.0] * n
    for i in range(1, n - 1):
        C[i] = turn_deg(P[i - 1], P[i], P[i + 1])
        ts[i] = R * math.tan(math.radians(C[i]) / 2)
    straights = [float(np.linalg.norm(P[i + 1] - P[i])) - ts[i] - ts[i + 1] for i in range(n - 1)]
    prev_n = None
    for i in range(1, n - 1):
        if C[i] < 1e-9:
            continue
        nv = np.cross(d[i - 1], d[i])
        nv /= np.linalg.norm(nv)
        if prev_n is None:
            B = 0.0
        else:
            ax = d[i - 1]  # 两个弯之间那段直管的方向
            s = float(np.dot(np.cross(prev_n, nv), ax))
            c = float(np.dot(prev_n, nv))
            B = math.degrees(math.atan2(s, c))
        prev_n = nv
        out["ybc"].append((straights[i - 1], B, C[i]))
    out["last_y"] = straights[-1]
    out["centerline"] = sum(straights) + sum(R * math.radians(c) for c in C)
    out["R"] = R
    out["straights"] = straights
    out["tube"] = tube
    ms = tube.get("min_straight_mm")
    for k, y in enumerate(straights):
        if y < -1e-9:
            out["checks"].append(("straight", k, y, 0.0, "fail"))
        elif ms is None:
            out["checks"].append(("straight", k, y, None, "unknown"))
        else:
            # 两个弯之间的直段要 ≥ 最短直段（弯管机夹持）；端头直段同样要求
            out["checks"].append(("straight", k, y, ms, "pass" if y >= ms - 1e-9 else "fail"))
    return out


def tube_check_radius(R_used, tube):
    need = tube.get("min_bend_radius_mm") if tube else None
    if need is None:
        return "unknown"
    return "pass" if R_used >= need - 1e-9 else "fail"


# ---------------------------------------------------------------- 容积、质量


def volume_mass(pipe, length):
    """管内容积（mm³）、管子质量（kg）。缺数据给 None。"""
    D = pipe.get("od_mm") if pipe else None
    d = bore(pipe)
    vol = math.pi / 4 * d * d * length if d is not None else None
    rho = pipe.get("density_kg_m3") if pipe else None
    mass = rho * math.pi / 4 * (D * D - d * d) * length * 1e-9 if (rho is not None and d is not None) else None
    return vol, mass


def fittings_bom(layout):
    out = {}
    for kind, key in (("elbows", lambda e: "弯头 {} {:g}°".format(e["spec"], round(e["angle"], 3))),
                      ("tees", lambda e: "三通 {}".format(e["spec"])),
                      ("flanges", lambda e: "法兰 {}".format(e["spec"]))):
        for e in layout.get(kind, []):
            k = key(e)
            out[k] = out.get(k, 0) + 1
    return [{"item": k, "count": v} for k, v in out.items()]
