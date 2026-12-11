"""第 187 轮（docs/细则-第187轮-电子与轴承进问渠CAD.md）：问渠电子、问渠贴片、问渠轴承在问渠 CAD 里本机运行。

本机要有 WenQuestApps（wenquest 仓库 services/localapps/pack.py 打出来的；环境变量 WQ_APPS_DIR 指过去，
安装包里在 Library\\Mod\\WenQuestApps）和它要的 Python 包；没有就跳过（服务器实测 bench-sw 带 wenquest_apps 时一定有）。
"""

import json
import math
import os
import sys
import urllib.parse
import urllib.request

import pytest

from fcutil import close_all, new_doc, pump

from test_round15b_gui import _click

pytestmark = pytest.mark.gui


def _apps():
    from wenquest import localapps

    root = localapps.apps_root()
    if root is None:
        pytest.skip("没有 WenQuestApps（WQ_APPS_DIR）")
    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
    except ImportError:
        pytest.skip("没装 fastapi / uvicorn")
    return root


@pytest.fixture(autouse=True)
def _clean():
    close_all()
    from wenquest import localapps

    opened = []
    localapps.OPEN[:] = [opened.append]
    del localapps.ERRORS[:]
    yield opened
    for b in list(localapps._BOXES):
        b.close()
    localapps.OPEN[:] = []
    localapps.stop_all()
    close_all()


def _get(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def _same(a, b, path=""):
    """逐项相同（数值相对误差 ≤ 1e-9）。"""
    if isinstance(a, dict):
        assert isinstance(b, dict) and set(a) == set(b), path
        for k in a:
            _same(a[k], b[k], path + "/" + str(k))
    elif isinstance(a, (list, tuple)):
        assert isinstance(b, (list, tuple)) and len(a) == len(b), path
        for i, (x, y) in enumerate(zip(a, b)):
            _same(x, y, "{}[{}]".format(path, i))
    elif isinstance(a, float) or isinstance(b, float):
        if a is None or b is None:
            assert a is None and b is None, path
        else:
            assert abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(a))), (path, a, b)
    else:
        assert a == b, (path, a, b)


def _kernel(root):
    p = os.path.join(root, "services", "bearing")
    if p not in sys.path:
        sys.path.insert(0, p)


# ---------------------------------------------------------------- 轴承：本机网页
def test_bearing_local_service_matches_kernel_and_textbook(_clean):
    """命令区“问渠工具 → 问渠轴承”：本机起服务（127.0.0.1），示例 demo-deep-groove 的校核结果和直接调内核逐项相同；
    钢球压平面 R10、Q 1000 N：a = (3QR/4E*)^(1/3)、p_max = 3Q/(2πa²)；209 型零游隙 Fr 8900 N：Z·Qmax/Fr 在 4.3–4.45。"""
    root = _apps()
    _click("tools", "WQ_BearingWeb")
    from wenquest import localapps

    assert _clean, localapps.ERRORS
    u = urllib.parse.urlparse(_clean[-1])
    assert u.hostname == "127.0.0.1"
    base = "{}://{}".format(u.scheme, u.netloc)
    ids = [e["id"] for e in _get(base + "/api/examples")]
    assert "demo-deep-groove" in ids
    proj = _get(base + "/api/examples/demo-deep-groove")
    st, res = _post(base + "/api/analyse", {"project": proj})
    assert st == 200, res
    _kernel(root)
    import numpy as np
    from bearingkit import ball as B
    from bearingkit import hertz as H
    from bearingkit.analyze import analyse

    def plain(x):
        return json.loads(json.dumps(x, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o)))

    _same(plain(analyse(proj)), res)
    es = H.e_star(206000, 0.3, 206000, 0.3)
    R, Q = 10.0, 1000.0
    c = H.solve(Q, (1 / R, 1 / R, 0, 0), es)
    a = (3 * Q * R / (4 * es)) ** (1 / 3)
    assert abs(c.a - a) < 1e-12 * a and abs(c.p_max - 3 * Q / (2 * math.pi * a * a)) < 1e-9 * c.p_max
    b = B.bearing({"D": 12.7, "Z": 9, "dm": 65.0, "fi": 0.52, "fo": 0.52, "Pd": 0.0})
    r = B.distribute(b, Fr=8900)
    cs = np.cos(np.radians(r["psi_deg"]))
    assert abs(r["Qmax"] - 8900 / np.sum(np.where(cs > 0, cs, 0) ** 2.5)) < 1e-9 * r["Qmax"]
    assert 4.3 < b.Z * r["Qmax"] / 8900 < 4.45


# ---------------------------------------------------------------- 轴承：FreeCAD 表单
def test_bearing_form_builds_rings_and_balls():
    """“轴承表单”打开；示例 demo-deep-groove 建模：内圈、外圈、Z 个钢球，体积与解析一致，钢球中心都在节圆上，不干涉。"""
    root = _apps()
    import FreeCAD

    _click("tools", "WQ_BearingForm")
    pump(1.0)
    import wq_bearing
    import wq_bearing_form

    assert wq_bearing_form.Form is not None
    p = wq_bearing.load(os.path.join(root, "services", "bearing", "examples", "demo-deep-groove.json"))
    doc = new_doc("Bearing")
    objs, _notes, info = wq_bearing.build(doc, p, log=lambda *a: None)
    g = info["geometry"]
    z = len(objs["elements"])
    assert z == int(g["Z"]) and z > 3
    for key in ("inner", "outer", "element"):
        assert abs(info["shapes"][key].Volume - info["volumes"][key]) <= 1e-6 * info["volumes"][key], key
    assert info["overlap"]["inner"] < 1e-6 and info["overlap"]["outer"] < 1e-6
    rad = [math.hypot(e.Shape.CenterOfMass.x, e.Shape.CenterOfMass.y) for e in objs["elements"]]  # 钢球球心
    dm = float(g["dm"])
    assert max(abs(x - dm / 2) for x in rad) < 1e-6
    _ = FreeCAD


# ---------------------------------------------------------------- 电子、贴片
def _multipart(fields, files):
    import uuid

    bnd = uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append("--{}\r\nContent-Disposition: form-data; name=\"{}\"\r\n\r\n{}\r\n".format(bnd, k, v).encode())
    for k, (name, data, mime) in files.items():
        out.append("--{}\r\nContent-Disposition: form-data; name=\"{}\"; filename=\"{}\"\r\nContent-Type: {}\r\n\r\n"
                   .format(bnd, k, name, mime).encode() + data + b"\r\n")
    out.append("--{}--\r\n".format(bnd).encode())
    return b"".join(out), "multipart/form-data; boundary=" + bnd


def test_pcba_and_eda_run_locally(_clean):
    """“问渠贴片”：示例资料包（漏了 C47 物料编号）→ D1 不合格、指出 C47；贴片 + 通孔 89 个、物料 39 种；T1 未知。
    “问渠电子”：母线 400 V 超范围被拒；只填 48 V → 不判、缺相电流两项。"""
    root = _apps()
    _click("tools", "WQ_Pcba")
    u = urllib.parse.urlparse(_clean[-1])
    assert u.hostname == "127.0.0.1" and u.path == "/factory/"
    base = "{}://{}".format(u.scheme, u.netloc)

    def rb(*rel):
        with open(os.path.join(root, *rel), "rb") as f:
            return f.read()

    body, ctype = _multipart({"factory": "example-smt"}, {
        "gerber": ("gerber.zip", rb("factory", "designs", "drv-joint", "out", "gerber.zip"), "application/zip"),
        "bom": ("bom.csv", rb("eda", "examples", "pcba-demo", "bom.csv"), "text/csv"),
        "cpl": ("pos.csv", rb("eda", "examples", "pcba-demo", "pos.csv"), "text/csv")})
    req = urllib.request.Request(base + "/api/factory/check", data=body, method="POST", headers={"content-type": ctype})
    with urllib.request.urlopen(req, timeout=300) as r:
        j = json.loads(r.read().decode("utf-8"))
    d1 = [x for x in j["results"] if x["key"] == "D1"][0]
    assert d1["status"] == "fail" and d1["refs"] == ["C47"]
    assert {x["key"]: x["status"] for x in j["results"]}["T1"] == "unknown"
    q = {x["name"]: x["value"] for x in j["quantity"]["rows"]}
    assert q["贴片元件"] + q["通孔元件"] == 89 and q["物料种类"] == 39

    _click("tools", "WQ_Eda")
    u2 = urllib.parse.urlparse(_clean[-1])
    assert u2.netloc == u.netloc and u2.path == "/"                      # 同一个电子服务
    st, r = _post(base + "/api/evaluate", {"values": {"spec": {"bus_voltage_v": 400}}})
    assert st == 400 and "超出" in r["detail"]["zh"]
    st, r = _post(base + "/api/evaluate", {"values": {"spec": {"bus_voltage_v": 48}}})
    assert st == 200 and r["result"] is None
    assert set(r["report"]["missing"]) == {"phase_current_a", "phase_current_peak_a"}


def test_services_listen_locally_and_stop():
    """三个服务都只在 127.0.0.1 上；停掉以后端口没人听。"""
    _apps()
    from wenquest import localapps

    u = localapps.url("bearing")
    gw = localapps.PROCS["gw"][1]
    assert urllib.parse.urlparse(u).hostname == "127.0.0.1" and localapps._healthy(gw)
    ports = [p for _proc, p in localapps.PROCS.values()]
    localapps.stop_all()
    assert not any(localapps._healthy(p, 0.5) for p in ports)


# ---------------------------------------------------------------- 凸轮（第 187 轮补）
def test_cam_runs_locally_and_builds_in_cad(_clean):
    """“问渠凸轮”：本机服务（127.0.0.1）摆线规律 Cv = 2、Ca = 2π；示例 packaging-plate 的校核和直接调内核逐项相同；
    “凸轮建模”打开示例 barrel-feed（圆柱凸轮）：凸轮实体有效，滚子在槽里不干涉。"""
    root = _apps()
    from wenquest import localapps

    _click("tools", "WQ_CamWeb")
    assert _clean, localapps.ERRORS
    u = urllib.parse.urlparse(_clean[-1])
    assert u.hostname == "127.0.0.1"
    base = "{}://{}".format(u.scheme, u.netloc)
    cyc = [x for x in _get(base + "/api/laws") if x["key"] == "cycloidal"][0]
    assert abs(cyc["Cv"] - 2) < 1e-12 and abs(cyc["Ca"] - 2 * math.pi) < 1e-12
    proj = _get(base + "/api/examples/packaging-plate")
    st, res = _post(base + "/api/analyse", {"project": proj})
    assert st == 200, res
    p = os.path.join(root, "services", "cam")
    if p not in sys.path:
        sys.path.insert(0, p)
    from camkit.analyze import analyse

    def plain(x):
        return json.loads(json.dumps(x, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o)))

    _same(plain(analyse(proj)), res)

    path = os.path.join(root, "services", "cam", "examples", "barrel-feed.json")  # 圆柱凸轮：凸轮 + 滚子
    keep = dict(localapps.ASK)
    localapps.ASK["cam_path"] = lambda: path
    try:
        _click("tools", "WQ_CamModel")
    finally:
        localapps.ASK.update(keep)
    assert not localapps.ERRORS, localapps.ERRORS
    import FreeCAD

    doc = FreeCAD.getDocument("WenQuestCam")
    cam = doc.getObject("Cam")
    assert cam is not None and cam.Shape.isValid() and cam.Shape.Volume > 0
    rollers = [o for o in doc.Objects if o.Name.startswith("Roller")]
    assert rollers, [o.Name for o in doc.Objects]
    for r in rollers:
        assert cam.Shape.common(r.Shape).Volume < 1e-3 * r.Shape.Volume
