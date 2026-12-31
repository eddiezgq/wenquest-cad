"""电气线束的计算核心（细则-对标SW-11）：纯 Python + numpy，不 import FreeCAD。

- 圆的最紧排列（线束直径）
- 导线库（CSV）
- 线束路径网：三维折线 + 圆角，分支点；链长、最短路
- 按接线表布线：每根线的路径、长度
- 弯曲检查、展平
"""

import csv
import heapq
import io
import math

import numpy as np

from .i18n import tr

TOL = 1e-6

# ---------------------------------------------------------------- 圆的最紧排列


_PACK_CACHE = {}


def pack_circles_cached(radii):
    key = tuple(sorted(round(float(x), 9) for x in radii))
    if key not in _PACK_CACHE:
        _PACK_CACHE[key] = pack_circles(key)[0]
    return _PACK_CACHE[key]


def pack_circles(radii, seeds=8, iters=300, steps=30, seed=0):
    """一组圆（半径 radii）放进尽量小的大圆里：返回 (大圆直径, 各圆心 [(x, y)])。
    做法：给定大圆半径时用“重叠推开 + 拉回圆内”的迭代找可行排列，对大圆半径二分；多个随机起点取最好。
    已知最优值对照见 tests（2 / 3 / 4 / 5 / 7 根同粗线）。"""
    r = np.asarray([float(x) for x in radii])
    n = len(r)
    if n == 0:
        return 0.0, []
    if n == 1:
        return 2 * r[0], [(0.0, 0.0)]
    rng = np.random.default_rng(seed)
    best = None
    lo0 = max(r.max(), math.sqrt((r * r).sum()))  # 面积下界

    def ok_as_is(R, q):
        d = np.linalg.norm(q[:, None, :] - q[None, :, :], axis=2) + np.eye(n) * 1e9
        return (d - (r[:, None] + r[None, :])).min() > -1e-9 and (np.linalg.norm(q, axis=1) + r - R).max() < 1e-9

    def feasible(R, p):
        q = p.copy()
        if ok_as_is(R, q):
            return q
        for _it in range(iters):
            d = q[:, None, :] - q[None, :, :]
            dist = np.linalg.norm(d, axis=2) + np.eye(n)
            ov = (r[:, None] + r[None, :]) - dist
            np.fill_diagonal(ov, 0)
            ov = np.maximum(ov, 0)
            q += (ov[:, :, None] * d / dist[:, :, None]).sum(1) * 0.5
            # 整体挪到“包住所有圆的最小圆”的圆心附近（不然一堆圆偏在一边，迭代很慢）
            c = q.mean(0)
            for j in range(1, 6):
                e = np.linalg.norm(q - c, axis=1) + r
                f = int(np.argmax(e))
                c = c + (q[f] - c) * (e[f] - (e.sum() - e[f]) / max(n - 1, 1)) / max(e[f], 1e-12) / (j + 1)
            q -= c
            nr = np.linalg.norm(q, axis=1)
            out = np.maximum(nr + r - R, 0)
            q -= (out / np.maximum(nr, 1e-12))[:, None] * q
            if ov.max() < 1e-10 and out.max() < 1e-10:
                return q
        return q if ok_as_is(R, q) else None

    def greedy(order):
        """从大到小一个个放：每个放在“贴着已放的一个或两个圆、离中心最近”的位置。给迭代一个紧凑的起点。"""
        pos = np.zeros((n, 2))
        placed = []
        for i in order:
            if not placed:
                pos[i] = 0
                placed.append(i)
                continue
            cands = []
            for j in placed:
                u = pos[j] / (np.linalg.norm(pos[j]) or 1.0)
                if not np.linalg.norm(pos[j]):
                    u = np.array([1.0, 0.0])
                for sgn in (1, -1):
                    cands.append(pos[j] + sgn * u * (r[i] + r[j]))
            for a in range(len(placed)):
                for b in range(a + 1, len(placed)):
                    j, k = placed[a], placed[b]
                    d = np.linalg.norm(pos[k] - pos[j])
                    ra, rb = r[i] + r[j], r[i] + r[k]
                    if d < 1e-12 or d > ra + rb or d < abs(ra - rb):
                        continue
                    x = (ra * ra - rb * rb + d * d) / (2 * d)
                    h = math.sqrt(max(ra * ra - x * x, 0))
                    e = (pos[k] - pos[j]) / d
                    m = pos[j] + x * e
                    perp = np.array([-e[1], e[0]])
                    cands += [m + h * perp, m - h * perp]
            best_c = None
            for c in cands:
                if all(np.linalg.norm(c - pos[j]) >= r[i] + r[j] - 1e-9 for j in placed):
                    v = np.linalg.norm(c) + r[i]
                    if best_c is None or v < best_c[0]:
                        best_c = (v, c)
            pos[i] = best_c[1]
            placed.append(i)
        return pos

    order0 = list(np.argsort(-r, kind="stable"))
    for _s in range(seeds):
        if _s == 0:
            p = greedy(order0)
        elif _s % 2 == 1:
            o = order0[:]
            rng.shuffle(o)
            p = greedy(o)
        else:
            p = rng.normal(size=(n, 2)) * r.sum()
        hi = r.sum() * (1 + 1e-6)  # 排成一排一定放得下
        if _s % 2 == 0 and _s:
            good = feasible(hi, p)
        else:
            hi = min(hi, float(np.max(np.linalg.norm(p, axis=1) + r)) * (1 + 1e-9))
            good = feasible(hi, p)
        if good is None:
            continue
        lo, p = lo0, good
        for _ in range(steps):
            if hi - lo < 1e-6 * hi:
                break
            mid = (lo + hi) / 2
            q = feasible(mid, p)
            if q is not None:
                hi, p, good = mid, q, q
            else:
                lo = mid
        if best is None or hi < best[0]:
            best = (hi, good)
    if best is None:
        raise RuntimeError(tr("圆排列没找到可行解", "No feasible packing of the wires was found"))
    R, q = best
    return 2 * R, [tuple(map(float, x)) for x in q]


# ---------------------------------------------------------------- 导线库

LIB_FIELDS = ["type", "area_mm2", "od_mm", "color", "min_bend_factor", "note"]
LIB_TEMPLATE = ("type,area_mm2,od_mm,color,min_bend_factor,note\n"
                "示例-0.5,0.5,1.6,红,5,示例，非厂商数据：请按规格书改\n")


def load_library(text):
    """读导线库 CSV。数值字段空着 = 未知（None），不猜。返回 {线型: dict}。"""
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        t = (row.get("type") or "").strip()
        if not t:
            continue
        rec = {"type": t, "color": (row.get("color") or "").strip(), "note": (row.get("note") or "").strip()}
        for k in ("area_mm2", "od_mm", "min_bend_factor"):
            v = (row.get(k) or "").strip()
            try:
                rec[k] = float(v) if v else None
            except ValueError:
                rec[k] = None
        out[t] = rec
    return out


def dump_library(lib):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=LIB_FIELDS, lineterminator="\n")
    w.writeheader()
    for rec in lib.values():
        w.writerow({k: ("" if rec.get(k) is None else rec.get(k)) for k in LIB_FIELDS})
    return buf.getvalue()


# ---------------------------------------------------------------- 路径网


def _v(p):
    return np.asarray(p, float)


def fillet_info(a, b, c, R):
    """折线 a-b-c 在 b 处倒圆角 R：返回 (切点到 b 的距离 t, 转角 θ 弧度, 弧长)。R = 0 或共线时为 0。"""
    u, w = _v(a) - _v(b), _v(c) - _v(b)
    lu, lw = np.linalg.norm(u), np.linalg.norm(w)
    if R <= 0 or lu < TOL or lw < TOL:
        return 0.0, 0.0, 0.0
    cosang = float(np.clip(np.dot(u, w) / (lu * lw), -1, 1))
    inner = math.acos(cosang)  # 两段之间的夹角
    theta = math.pi - inner  # 转角
    if theta < 1e-12:
        return 0.0, 0.0, 0.0
    t = R * math.tan(theta / 2)
    return t, theta, R * theta


class Polyline:
    """一条三维折线：points；radii[i] 是第 i 个点的圆角半径（两端忽略）。"""

    def __init__(self, points, radii=None, name=""):
        self.points = [tuple(map(float, p)) for p in points]
        n = len(self.points)
        self.radii = [float(x) for x in (radii if radii is not None else [0.0] * n)]
        if len(self.radii) != n:
            raise ValueError(tr("圆角半径个数要和点数一样", "There must be one bend radius per point"))
        self.name = name


class Network:
    """线束路径网。节点 = 折线的端点和分支点（被别的折线端点碰到的内点），边 = 两个节点之间的一段“链”。
    链里的内点可以倒圆角；节点处不倒（分支点是尖的）。"""

    def __init__(self, polylines, tol=1e-3):
        self.tol = tol
        self.polys = list(polylines)
        self.nodes = []  # 坐标
        self.edges = []  # dict: a, b, length, pts, fillets[(点, R, t, θ, 弧长)], poly, span
        self._build()

    def node_at(self, p, tol=None):
        tol = self.tol if tol is None else tol
        p = _v(p)
        for i, q in enumerate(self.nodes):
            if np.linalg.norm(_v(q) - p) <= tol:
                return i
        return None

    def _add_node(self, p):
        i = self.node_at(p)
        if i is None:
            self.nodes.append(tuple(map(float, p)))
            i = len(self.nodes) - 1
        return i

    def _build(self):
        ends = []
        for pl in self.polys:
            if len(pl.points) < 2:
                raise ValueError(tr("折线至少 2 个点", "A path needs at least 2 points"))
            ends += [pl.points[0], pl.points[-1]]
        # 别的折线的端点落在这条折线某一段中间：在那里插一个点（分支点）
        for pl in self.polys:
            P, Rr = list(pl.points), list(pl.radii)
            i = 0
            while i < len(P) - 1:
                a, b = _v(P[i]), _v(P[i + 1])
                ab = b - a
                L2 = float(np.dot(ab, ab))
                hit = None
                for e in ends:
                    if L2 < TOL:
                        break
                    t = float(np.dot(_v(e) - a, ab) / L2)
                    if 0 < t < 1 and np.linalg.norm(a + t * ab - _v(e)) <= self.tol \
                            and np.linalg.norm(_v(e) - a) > self.tol and np.linalg.norm(_v(e) - b) > self.tol:
                        if hit is None or t < hit[0]:
                            hit = (t, tuple(map(float, e)))
                if hit:
                    P.insert(i + 1, hit[1])
                    Rr.insert(i + 1, 0.0)
                i += 1
            pl.points, pl.radii = P, Rr
        for pl in self.polys:
            P = pl.points
            # 这条折线上哪些点是节点：两端 + 碰到别的端点的内点
            idx = [0]
            for i in range(1, len(P) - 1):
                if any(np.linalg.norm(_v(P[i]) - _v(e)) <= self.tol for e in ends):
                    idx.append(i)
            idx.append(len(P) - 1)
            for k in range(len(idx) - 1):
                i0, i1 = idx[k], idx[k + 1]
                self._add_chain(pl, i0, i1)

    def _add_chain(self, pl, i0, i1):
        P, Rr = pl.points, pl.radii
        a, b = self._add_node(P[i0]), self._add_node(P[i1])
        ts = {}
        fillets = []
        for i in range(i0 + 1, i1):
            t, th, arc = fillet_info(P[i - 1], P[i], P[i + 1], Rr[i])
            ts[i] = t
            if arc > 0:
                fillets.append({"point": P[i], "R": Rr[i], "t": t, "theta": th, "arc": arc, "index": i})
        length = 0.0
        for i in range(i0, i1):
            seg = float(np.linalg.norm(_v(P[i + 1]) - _v(P[i])))
            cut = ts.get(i, 0.0) + ts.get(i + 1, 0.0)
            if cut > seg + 1e-9:
                raise ValueError(tr("{} 第 {} 段太短，放不下两头的圆角（段长 {:.3f}，要 {:.3f}）", "{}: segment {} is too short for the bends at its ends (length {:.3f}, needs {:.3f})").format(
                    pl.name or tr("路径", "Path"), i + 1, seg, cut))
            length += seg - cut
        length += sum(f["arc"] for f in fillets)
        self.edges.append({"a": a, "b": b, "length": length, "pts": P[i0:i1 + 1], "fillets": fillets,
                           "poly": pl.name, "span": (i0, i1)})

    def total_length(self):
        return sum(e["length"] for e in self.edges)

    def adjacency(self):
        adj = {i: [] for i in range(len(self.nodes))}
        for k, e in enumerate(self.edges):
            adj[e["a"]].append((e["b"], k))
            adj[e["b"]].append((e["a"], k))
        return adj

    def shortest(self, a, b):
        """迪杰斯特拉：节点 a 到 b 的最短路。返回 (长度, [边号])；走不通返回 (None, [])。"""
        adj = self.adjacency()
        dist = {a: 0.0}
        prev = {}
        pq = [(0.0, a)]
        seen = set()
        while pq:
            d, u = heapq.heappop(pq)
            if u in seen:
                continue
            seen.add(u)
            if u == b:
                break
            for v, k in adj[u]:
                nd = d + self.edges[k]["length"]
                if nd < dist.get(v, float("inf")) - 1e-12:
                    dist[v] = nd
                    prev[v] = (u, k)
                    heapq.heappush(pq, (nd, v))
        if b not in dist:
            return None, []
        path = []
        u = b
        while u != a:
            u, k = prev[u]
            path.append(k)
        return dist[b], list(reversed(path))

    def nearest_end(self, p):
        """离点 p 最近的端点节点（只连一条边的节点）。返回 (节点号, 距离)。"""
        adj = self.adjacency()
        best = None
        for i, q in enumerate(self.nodes):
            if len(adj[i]) != 1:
                continue
            d = float(np.linalg.norm(_v(q) - _v(p)))
            if best is None or d < best[1]:
                best = (i, d)
        return best if best else (None, None)


# ---------------------------------------------------------------- 按接线表布线

WIRE_FIELDS = ["wire", "from", "to", "type"]


def load_wirelist(text):
    """接线表 CSV：wire（线号）、from（接插件-针，如 J1-3）、to、type（线型）。返回 [dict(行号, …)]。"""
    out = []
    for i, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        rec = {k: (row.get(k) or "").strip() for k in WIRE_FIELDS}
        rec["line"] = i
        if any(rec.values()):
            out.append(rec)
    return out


def split_end(s):
    """“J1-3” → ("J1", "3")：最后一个“-”前是接插件名、后是针号。"""
    if "-" not in s:
        return s, ""
    c, p = s.rsplit("-", 1)
    return c.strip(), p.strip()


def route(network, points, wires, library, extra=None):
    """布线。
    points：{(接插件, 针): (坐标, 方向)}；wires：load_wirelist 的结果；library：导线库。
    extra：余量规则 {"mm": 固定加多少, "pct": 再按长度加百分之几}。
    返回 {"wires": [...], "errors": [(行号, 中文, 英文)], "edges": {边号: [线号]}}。
    每根线长度 = 路径长（最短路） + 两头出线长度（连接点到路径端点的直线距离） + 余量。"""
    extra = extra or {"mm": 0.0, "pct": 0.0}
    res = {"wires": [], "errors": [], "edges": {}}
    for w in wires:
        ends = []
        bad = False
        for key in ("from", "to"):
            c, p = split_end(w[key])
            if (c, p) not in points:
                res["errors"].append((w["line"], "第 {} 行：{} 找不到（接插件 {} 没有针 {}）".format(w["line"], w[key], c, p),
                                      "Line {}: {} not found".format(w["line"], w[key])))
                bad = True
                continue
            pos, _dir = points[(c, p)]
            n, d = network.nearest_end(pos)
            if n is None:
                res["errors"].append((w["line"], "路径没有端点", "Route has no end points"))
                bad = True
                continue
            ends.append((n, d))
        if bad:
            continue
        if w["type"] not in library:
            res["errors"].append((w["line"], "第 {} 行：线型 {} 不在导线库里".format(w["line"], w["type"]),
                                  "Line {}: wire type {} not in library".format(w["line"], w["type"])))
            continue
        L, path = network.shortest(ends[0][0], ends[1][0])
        if L is None:
            res["errors"].append((w["line"], "第 {} 行：路径网上两头不连通".format(w["line"]),
                                  "Line {}: route not connected".format(w["line"])))
            continue
        base = L + ends[0][1] + ends[1][1]
        total = base + float(extra.get("mm", 0.0)) + base * float(extra.get("pct", 0.0)) / 100.0
        rec = dict(w)
        rec.update(path=path, route_length=L, lead=(ends[0][1], ends[1][1]), length=total,
                   color=library[w["type"]].get("color", ""))
        res["wires"].append(rec)
        for k in path:
            res["edges"].setdefault(k, []).append(w["wire"])
    return res


def bundle(edge_wires, wires, library):
    """每段线束直径。返回 {边号: (直径 或 None, 原因)}：有线缺外径 → None（unknown）。"""
    by = {w["wire"]: w for w in wires}
    out = {}
    for k, ids in edge_wires.items():
        ods = [library[by[i]["type"]].get("od_mm") for i in ids]
        if any(o is None for o in ods):
            out[k] = (None, "unknown：有线缺外径")
            continue
        out[k] = (pack_circles_cached([o / 2 for o in ods]), "")
    return out


def bend_check(network, edge_wires, wires, library, diameters):
    """每个圆角：R ≥ k·D（k = 这一段各线最小弯曲倍数的最大值，D = 这一段线束直径）。
    返回 [(边号, 点, R, 要求, 结果 "pass" / "fail" / "unknown")]。"""
    by = {w["wire"]: w for w in wires}
    out = []
    for k, e in enumerate(network.edges):
        ids = edge_wires.get(k, [])
        if not ids:
            continue
        D = diameters.get(k, (None, ""))[0]
        ks = [library[by[i]["type"]].get("min_bend_factor") for i in ids]
        for f in e["fillets"]:
            if D is None or any(x is None for x in ks):
                out.append((k, f["point"], f["R"], None, "unknown"))
                continue
            need = max(ks) * D
            out.append((k, f["point"], f["R"], need, "pass" if f["R"] >= need - 1e-9 else "fail"))
        # 没倒圆角的拐点（尖角）：R = 0，也算不合格
        P = e["pts"]
        for i in range(1, len(P) - 1):
            if not any(f["index"] == e["span"][0] + i for f in e["fillets"]):
                u, v = _v(P[i]) - _v(P[i - 1]), _v(P[i + 1]) - _v(P[i])
                if np.linalg.norm(np.cross(u, v)) > TOL * np.linalg.norm(u) * np.linalg.norm(v):
                    need = None if (D is None or any(x is None for x in ks)) else max(ks) * D
                    out.append((k, P[i], 0.0, need, "unknown" if need is None else "fail"))
    return out


# ---------------------------------------------------------------- 展平


def flatten(network, root=None):
    """把路径网摊平成二维：从根节点出发宽度优先，每条边按真实长度画成直线；
    一个节点上的多条分支按 0°、+45°、−45°、+90°、−90°…… 相对来向展开。
    有环时只摊平生成树，多出来的边记在 "skipped" 里。
    返回 {"nodes": {节点: (x, y)}, "edges": {边号: ((x0, y0), (x1, y1))}, "skipped": [边号]}。"""
    adj = network.adjacency()
    if not network.nodes:
        return {"nodes": {}, "edges": {}, "skipped": []}
    if root is None:
        ends = [i for i in adj if len(adj[i]) == 1]
        root = ends[0] if ends else 0
    pos = {root: (0.0, 0.0)}
    heading = {root: 0.0}
    out_edges = {}
    used = set()
    queue = [root]
    offsets = [0, 45, -45, 90, -90, 135, -135]
    while queue:
        u = queue.pop(0)
        kids = [(v, k) for v, k in adj[u] if k not in used]
        for j, (v, k) in enumerate(kids):
            used.add(k)
            if v in pos:
                continue  # 环：这条边不画（记在 skipped）
            ang = math.radians(heading[u] + offsets[j % len(offsets)])
            L = network.edges[k]["length"]
            x0, y0 = pos[u]
            pos[v] = (x0 + L * math.cos(ang), y0 + L * math.sin(ang))
            heading[v] = math.degrees(ang)
            out_edges[k] = (pos[u], pos[v])
            queue.append(v)
    skipped = [k for k in range(len(network.edges)) if k not in out_edges]
    return {"nodes": pos, "edges": out_edges, "skipped": skipped}


def bom(wires, library):
    """线束 BOM：每种线型总长（mm）、根数。"""
    out = {}
    for w in wires:
        r = out.setdefault(w["type"], {"type": w["type"], "count": 0, "length": 0.0,
                                       "color": library.get(w["type"], {}).get("color", "")})
        r["count"] += 1
        r["length"] += w["length"]
    return list(out.values())
