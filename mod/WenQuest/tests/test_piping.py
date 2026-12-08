"""管路计算核心（细则-对标SW-12 第三节手算）：不要 FreeCAD。"""

import math

import numpy as np

from wenquest import piping as P

LIB = """kind,spec,od_mm,wall_mm,material,density_kg_m3,angle_deg,radius_mm,center_end_mm,thickness_mm,flange_od_mm,min_bend_radius_mm,min_straight_mm,note
pipe,T60,60.3,3.2,钢,7850,,,,,,,,测试数
elbow,T60,,,,,90,76.2,,,,,,测试数
elbow,T60,,,,,45,76.2,,,,,,测试数
tee,T60,,,,,,,64.0,,,,,测试数
flange,T60,,,,,,,,20.0,165,,,测试数
tube,T12,12.0,1.0,钢,7850,,,,,,24.0,30.0,测试数
tube,T12X,12.0,1.0,钢,7850,,,,,,,,缺半径
"""


def lib():
    return P.load_library(LIB)


def test_library_and_unknown():
    L = lib()
    assert P.find(L, "elbow", "T60", 90)["radius_mm"] == 76.2
    assert P.find(L, "elbow", "T60", 60) is None
    assert P.find(L, "tube", "T12X")["min_bend_radius_mm"] is None
    assert abs(P.bore(P.find(L, "pipe", "T60")) - 53.9) < 1e-12
    t = P.load_library(P.LIB_TEMPLATE)
    assert all("示例" in r["note"] for r in t)


def test_elbow_takeoff():
    assert abs(P.elbow_takeoff(76.2, 90) - 76.2) < 1e-12
    assert abs(P.elbow_takeoff(100, 45) - 100 * (math.sqrt(2) - 1)) < 1e-12


def test_L_pipe_cut_lengths():
    out = P.hard_layout([[(0, 0, 0), (1000, 0, 0), (1000, 600, 0)]], lib(), "T60")
    assert out["errors"] == []
    assert [round(p["length"], 9) for p in out["pipes"]] == [923.8, 523.8]
    assert len(out["elbows"]) == 1 and out["elbows"][0]["angle"] == 90
    assert P.fittings_bom(out) == [{"item": "弯头 T60 90°", "count": 1}]


def test_45_elbow_and_flanges():
    out = P.hard_layout([[(0, 0, 0), (500, 0, 0), (900, 400, 0)]], lib(), "T60", flanges=(True, True))
    t = 76.2 * math.tan(math.radians(22.5))
    assert out["errors"] == []
    L2 = math.dist((500, 0, 0), (900, 400, 0))
    assert abs(out["pipes"][0]["length"] - (500 - t - 20)) < 1e-9
    assert abs(out["pipes"][1]["length"] - (L2 - t - 20)) < 1e-9
    assert len(out["flanges"]) == 2


def test_missing_elbow_angle_reported():
    out = P.hard_layout([[(0, 0, 0), (500, 0, 0), (500 + 250, 250 * math.sqrt(3), 0)]], lib(), "T60")  # 转 60°
    assert len(out["errors"]) == 1 and "60.000°" in out["errors"][0][0]


def test_tee_at_branch():
    run = [(0, 0, 0), (800, 0, 0)]
    branch = [(400, 0, 0), (400, 300, 0)]
    out = P.hard_layout([run, branch], lib(), "T60")
    assert out["errors"] == [] and len(out["tees"]) == 1
    assert sorted(round(p["length"], 9) for p in out["pipes"]) == [236.0, 336.0, 336.0]  # 400−64、400−64、300−64
    assert P.fittings_bom(out) == [{"item": "三通 T60", "count": 1}]


def test_tube_ybc_right_angles():
    R = 24.0
    pts = [(0, 0, 0), (300, 0, 0), (300, 200, 0), (300, 200, 150)]
    out = P.tube_layout(pts, lib(), "T12")
    assert out["errors"] == []
    (Y1, B1, C1), (Y2, B2, C2) = out["ybc"]
    assert abs(Y1 - (300 - R)) < 1e-9 and abs(Y2 - (200 - 2 * R)) < 1e-9 and abs(out["last_y"] - (150 - R)) < 1e-9
    assert abs(C1 - 90) < 1e-9 and abs(C2 - 90) < 1e-9 and B1 == 0 and abs(abs(B2) - 90) < 1e-9
    assert abs(out["centerline"] - ((300 - R) + (200 - 2 * R) + (150 - R) + 2 * R * math.pi / 2)) < 1e-9


def test_tube_ybc_general_vector_formula():
    """非 90° 的例子：按向量公式手算 C = acos(d1·d2)，B = 两个弯平面法向之间的转角（绕中间那段管轴）。"""
    pts = [(0, 0, 0), (200, 0, 0), (300, 100, 0), (350, 150, 120)]
    out = P.tube_layout(pts, lib(), "T12")
    p = [np.asarray(x, float) for x in pts]
    d = [(p[i + 1] - p[i]) / np.linalg.norm(p[i + 1] - p[i]) for i in range(3)]
    C1 = math.degrees(math.acos(np.dot(d[0], d[1])))
    C2 = math.degrees(math.acos(np.dot(d[1], d[2])))
    n1, n2 = np.cross(d[0], d[1]), np.cross(d[1], d[2])
    n1, n2 = n1 / np.linalg.norm(n1), n2 / np.linalg.norm(n2)
    B2 = math.degrees(math.atan2(np.dot(np.cross(n1, n2), d[1]), np.dot(n1, n2)))
    (Y1, b1, c1), (Y2, b2, c2) = out["ybc"]
    assert abs(c1 - C1) < 1e-9 and abs(c2 - C2) < 1e-9 and b1 == 0 and abs(b2 - B2) < 1e-9
    R = 24.0
    t1, t2 = R * math.tan(math.radians(C1) / 2), R * math.tan(math.radians(C2) / 2)
    assert abs(Y1 - (200 - t1)) < 1e-9 and abs(Y2 - (math.dist(pts[1], pts[2]) - t1 - t2)) < 1e-9


def test_tube_min_straight_and_radius_checks():
    L = lib()
    # 两个弯之间直段 = 200 − 2·24 = 152 ≥ 30：合格；把中间段缩到 2·24 + 30 − 0.01：不够
    ok = P.tube_layout([(0, 0, 0), (100, 0, 0), (100, 200, 0), (300, 200, 0)], L, "T12")
    assert {c[4] for c in ok["checks"]} == {"pass"}
    mid = 2 * 24 + 30 - 0.01
    bad = P.tube_layout([(0, 0, 0), (100, 0, 0), (100, mid, 0), (300, mid, 0)], L, "T12")
    assert [c[4] for c in bad["checks"]] == ["pass", "fail", "pass"]
    edge = P.tube_layout([(0, 0, 0), (100, 0, 0), (100, 2 * 24 + 30, 0), (300, 2 * 24 + 30, 0)], L, "T12")
    assert [c[4] for c in edge["checks"]] == ["pass", "pass", "pass"]
    tube = P.find(L, "tube", "T12")
    assert P.tube_check_radius(24.0, tube) == "pass" and P.tube_check_radius(23.99, tube) == "fail"
    assert P.tube_check_radius(10, P.find(L, "tube", "T12X")) == "unknown"
    assert P.tube_layout([(0, 0, 0), (1, 0, 0)], L, "T12X")["errors"]


def test_volume_and_mass():
    pipe = P.find(lib(), "pipe", "T60")
    v, m = P.volume_mass(pipe, 1000.0)
    assert abs(v - math.pi / 4 * 53.9 ** 2 * 1000) < 1e-6
    assert abs(m - 7850 * math.pi / 4 * (60.3 ** 2 - 53.9 ** 2) * 1000 * 1e-9) < 1e-12
    assert P.volume_mass({"od_mm": 10, "wall_mm": None}, 10) == (None, None)
