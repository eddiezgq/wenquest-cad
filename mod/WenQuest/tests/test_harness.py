"""电气线束计算核心（细则-对标SW-11 第三节手算）：不要 FreeCAD。"""

import itertools
import math

import pytest

from wenquest import harness as H


@pytest.mark.parametrize("n,exact", [(2, 2.0), (3, 1 + 2 / math.sqrt(3)), (4, 1 + math.sqrt(2)),
                                     (5, 1 + math.sqrt(2 * (1 + 1 / math.sqrt(5)))), (7, 3.0)])
def test_bundle_equal_wires_known_optimum(n, exact):
    D, c = H.pack_circles([0.5] * n)
    assert abs(D - exact) / exact < 1e-3, (D, exact)


def test_bundle_19_wires_feasible_and_close():
    """19 根同粗：已知最优 1 + √2 + √6 = 4.8637（× 线径）；数值求解是可行排列（一定放得下），不比最优小、最多大 3%。"""
    D, c = H.pack_circles([0.5] * 19)
    opt = 1 + math.sqrt(2) + math.sqrt(6)
    assert opt - 1e-6 <= D <= opt * 1.03
    for a, b in itertools.combinations(c, 2):
        assert math.dist(a, b) >= 1 - 1e-7


def test_bundle_mixed_no_overlap_and_area_bound():
    r = [1.0, 0.8, 0.8, 0.5, 0.5, 0.3]
    D, c = H.pack_circles(r)
    assert D / 2 >= math.sqrt(sum(x * x for x in r)) - 1e-9  # 面积下界
    for (i, a), (j, b) in itertools.combinations(enumerate(c), 2):
        assert math.dist(a, b) >= r[i] + r[j] - 1e-7
    for i, a in enumerate(c):
        assert math.hypot(*a) + r[i] <= D / 2 + 1e-7
    assert H.pack_circles([2.0]) == (4.0, [(0.0, 0.0)])


def test_L_path_with_fillet_length():
    pl = H.Polyline([(0, 0, 0), (100, 0, 0), (100, 80, 0)], [0, 20, 0])
    net = H.Network([pl])
    assert len(net.edges) == 1
    assert abs(net.total_length() - ((100 - 20) + (80 - 20) + 20 * math.pi / 2)) < 1e-9
    assert abs(net.total_length() - 171.41592653589794) < 1e-9
    with pytest.raises(ValueError):
        H.Network([H.Polyline([(0, 0, 0), (10, 0, 0), (10, 10, 0)], [0, 20, 0])])  # 段太短放不下圆角


def test_branch_network_and_shortest_paths():
    """6 个点、8 条边的小网：手算每对点的最短路（Floyd 对照）。"""
    P = {0: (0, 0, 0), 1: (100, 0, 0), 2: (200, 0, 0), 3: (100, 60, 0), 4: (200, 60, 0), 5: (0, 60, 0)}
    E = [(0, 1), (1, 2), (1, 3), (3, 4), (2, 4), (0, 5), (5, 3), (0, 3)]
    net = H.Network([H.Polyline([P[a], P[b]]) for a, b in E])
    assert len(net.nodes) == 6 and len(net.edges) == 8
    n = {k: net.node_at(v) for k, v in P.items()}
    INF = float("inf")
    d = {(i, j): (0 if i == j else INF) for i in P for j in P}
    for a, b in E:
        L = math.dist(P[a], P[b])
        d[a, b] = d[b, a] = min(d[a, b], L)
    for k in P:
        for i in P:
            for j in P:
                d[i, j] = min(d[i, j], d[i, k] + d[k, j])
    for i in P:
        for j in P:
            L, path = net.shortest(n[i], n[j])
            assert abs(L - d[i, j]) < 1e-9, (i, j, L, d[i, j])
            assert abs(sum(net.edges[k]["length"] for k in path) - L) < 1e-9


def test_branch_point_inside_polyline():
    trunk = H.Polyline([(0, 0, 0), (50, 0, 0), (100, 0, 0)])
    branch = H.Polyline([(50, 0, 0), (50, 40, 0)])
    net = H.Network([trunk, branch])
    assert len(net.nodes) == 4 and sorted(round(e["length"], 9) for e in net.edges) == [40, 50, 50]


LIB = ("type,area_mm2,od_mm,color,min_bend_factor,note\n"
       "A,0.5,2.0,红,5,测试\nB,1.0,2.0,黑,5,测试\nC,0.5,,蓝,5,缺外径\n")
WL = "wire,from,to,type\nW1,J1-1,J2-1,A\nW2,J1-2,J2-2,B\nW3,J1-3,J3-1,A\n"


def _net():
    trunk = H.Polyline([(0, 0, 0), (100, 0, 0), (100, 80, 0)], [0, 30, 0])
    br = H.Polyline([(100, 40, 0), (160, 40, 0)])
    return H.Network([trunk, br])


def _pts():
    return {("J1", "1"): ((-5, 0, 0), (-1, 0, 0)), ("J1", "2"): ((-5, 1, 0), (-1, 0, 0)),
            ("J1", "3"): ((-5, -1, 0), (-1, 0, 0)), ("J2", "1"): ((100, 85, 0), (0, 1, 0)),
            ("J2", "2"): ((101, 85, 0), (0, 1, 0)), ("J3", "1"): ((165, 40, 0), (1, 0, 0))}


def test_route_lengths_bundle_bend_and_bom():
    lib = H.load_library(LIB)
    assert lib["C"]["od_mm"] is None  # 空 = 未知，不猜
    net = _net()
    res = H.route(net, _pts(), H.load_wirelist(WL), lib, {"mm": 10, "pct": 0})
    assert res["errors"] == []
    w = {x["wire"]: x for x in res["wires"]}
    t = 30 * math.tan(math.pi / 4)
    main = (100 - t) + (80 - t) + 30 * math.pi / 2  # 整条主干
    assert abs(net.total_length() - (main + 60)) < 1e-9
    # W1：J1 端点（0,0,0）出线 5，到 J2 端点（100,80,0）出线 5
    assert abs(w["W1"]["route_length"] - main) < 1e-9
    assert abs(w["W1"]["length"] - (main + 5 + 5 + 10)) < 1e-9
    lead2 = math.dist((101, 85, 0), (100, 80, 0))
    assert abs(w["W2"]["length"] - (main + math.dist((-5, 1, 0), (0, 0, 0)) + lead2 + 10)) < 1e-9
    # W3 走主干到分支点 (100,40) 再到 (160,40)：100-30 + 30π/2 + (40-30) + 60
    assert abs(w["W3"]["route_length"] - ((100 - t) + 30 * math.pi / 2 + (40 - t) + 60)) < 1e-9
    D = H.bundle(res["edges"], res["wires"], lib)
    k_first = [k for k in res["edges"] if len(res["edges"][k]) == 3][0]
    assert abs(D[k_first][0] - 2 * 2.1547005) < 1e-3  # 3 根 2 mm
    bc = H.bend_check(net, res["edges"], res["wires"], lib, D)
    # 主干圆角 R30 在第一段（3 根线，D = 4.3094，k = 5 → 要 21.547）：合格
    assert [x[4] for x in bc] == ["pass"] and abs(bc[0][3] - 5 * D[k_first][0]) < 1e-9
    b = {r["type"]: r for r in H.bom(res["wires"], lib)}
    assert b["A"]["count"] == 2 and abs(b["A"]["length"] - w["W1"]["length"] - w["W3"]["length"]) < 1e-9


def test_bend_threshold_exact():
    lib = H.load_library("type,area_mm2,od_mm,color,min_bend_factor,note\nA,,2.0,,5,\n")
    pts = {("J1", "1"): ((0, 0, 0), (1, 0, 0)), ("J2", "1"): ((100, 80, 0), (0, 1, 0))}
    wl = H.load_wirelist("wire,from,to,type\nW1,J1-1,J2-1,A\n")
    for R, want in ((10.0, "pass"), (10.0 - 0.01, "fail")):  # 1 根 2 mm，k = 5 → 要 R ≥ 10
        net = H.Network([H.Polyline([(0, 0, 0), (100, 0, 0), (100, 80, 0)], [0, R, 0])])
        res = H.route(net, pts, wl, lib)
        D = H.bundle(res["edges"], res["wires"], lib)
        assert [x[4] for x in H.bend_check(net, res["edges"], res["wires"], lib, D)] == [want]


def test_unknown_when_od_missing_and_bad_rows():
    lib = H.load_library(LIB)
    wl = H.load_wirelist("wire,from,to,type\nW1,J1-1,J2-1,C\nW2,J9-1,J2-1,A\nW3,J1-2,J2-2,Z\n")
    net = _net()
    res = H.route(net, _pts(), wl, lib)
    assert [e[0] for e in res["errors"]] == [3, 4]  # 第 3 行接插件不存在、第 4 行线型不在库里
    D = H.bundle(res["edges"], res["wires"], lib)
    assert all(v[0] is None for v in D.values())
    assert {x[4] for x in H.bend_check(net, res["edges"], res["wires"], lib, D)} == {"unknown"}


def test_flatten_keeps_lengths():
    net = _net()
    f = H.flatten(net)
    assert f["skipped"] == []
    for k, (a, b) in f["edges"].items():
        assert abs(math.dist(a, b) - net.edges[k]["length"]) < 1e-9
    assert abs(sum(math.dist(a, b) for a, b in f["edges"].values()) - net.total_length()) < 1e-9


def test_library_roundtrip_and_template():
    lib = H.load_library(H.LIB_TEMPLATE)
    assert "示例" in next(iter(lib.values()))["note"]
    assert H.load_library(H.dump_library(lib)) == lib
