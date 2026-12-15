"""检验气泡与特性清单（细则-质量特性-38c；wenquest-ops ADR-0038 38c）。

从工程图上已有的标注读特性：TechDraw 尺寸、问渠形位公差框格（WQGeomTol）、表面粗糙度符号（取 Ra）。给每项放检验气泡
（TechDraw 气泡，形状“Inspection”，属性 WQCharSource 记对应的标注；和明细表序号分开），导出特性清单 JSON / QIF 3.0
和带气泡的 PDF，推送到质量服务器（得到一份草稿清单，由质量工程师核对接受），取回首件检验结果给气泡上色。
上下限和合格与否都由质量服务器算；这里只读标注、显示结果。纯计算在 charlist.py。
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

import FreeCAD

from . import PARAM_PATH, charlist
from .i18n import tr

TAG = "WQCharSource"


def _views(page):
    return [v for v in page.Views if v.TypeId in ("TechDraw::DrawViewPart", "TechDraw::DrawProjGroupItem")
            or v.isDerivedFrom("TechDraw::DrawViewPart")]


def _xy(obj):
    try:
        return float(obj.X), float(obj.Y)
    except Exception:
        return 0.0, 0.0


def _page_xy(view):
    x, y = _xy(view)
    grp = getattr(view, "InList", [])
    for g in grp:  # 投影组里的视图：位置相对组
        if g.TypeId == "TechDraw::DrawProjGroup":
            gx, gy = _xy(g)
            return x + gx, y + gy
    return x, y


GAP = (12.0, 14.0)   # 气泡放在标注右上方多远（图纸毫米）：离开尺寸文字和形位公差框格，不压住


def _scale(view):
    try:
        k = float(view.getScale()) if hasattr(view, "getScale") else float(view.Scale)
    except Exception:
        k = 1.0
    return k if k > 0 else 1.0


def _q(v):
    try:
        return float(v.Value)
    except AttributeError:
        try:
            return float(v)
        except (TypeError, ValueError):
            return None


def _nearest_view(page, x, y):
    best, d = None, None
    for v in _views(page):
        vx, vy = _page_xy(v)
        dd = (vx - x) ** 2 + (vy - y) ** 2
        if d is None or dd < d:
            best, d = v, dd
    return best


def collect(page):
    """图上的标注 → 记录（charlist 的格式），加 _obj、_view（FreeCAD 对象）和视图里的位置 ox、oy。"""
    out = []
    for o in page.Views:
        tid = o.TypeId
        if tid == "TechDraw::DrawViewDimension":
            refs = o.References2D
            view = refs[0][0] if refs else None
            if view is None:
                continue
            try:
                value = float(o.getRawValue())
            except Exception:
                continue
            ox, oy = _xy(o)
            vx, vy = _page_xy(view)
            out.append({"source": o.Name, "kind": "dimension", "view": view.Label, "x": vx + ox, "y": vy + oy,
                        "type": o.Type, "value": value, "spec": o.FormatSpec,
                        "over": _q(o.OverTolerance), "under": _q(o.UnderTolerance),
                        "equal": bool(getattr(o, "EqualTolerance", False)),
                        "basic": bool(getattr(o, "TheoreticalExact", False)),
                        "_obj": o, "_view": view, "ox": ox, "oy": oy})
        elif tid == "TechDraw::DrawViewSymbol":
            owner = getattr(o, "Owner", None)
            ox, oy = _xy(o)
            if owner is not None:
                vx, vy = _page_xy(owner)
                px, py = vx + ox, vy + oy
            else:
                px, py = ox, oy
            if "WQGeomTol" in o.PropertiesList:
                try:
                    tag = json.loads(o.WQGeomTol)
                    data = tag["data"]
                except (ValueError, KeyError):
                    continue
                if not data or data[0] == "datum":
                    continue
                key, value, diameter, modifier, datums = (list(data) + [None] * 5)[:5]
                view = owner or page.Document.getObject(tag.get("view", ""))
                rec = {"kind": "gdt", "key": key, "value": value, "diameter": bool(diameter),
                       "modifier": modifier or "", "datums": list(datums or [])}
                fr = tag.get("frame")
                if fr:   # 符号中心在框格和引线之间：气泡指到框格上沿中点，放在框格右上方
                    px += float(fr["dx"]) + float(fr["w"]) / 2
                    py += float(fr["dy"]) + float(fr["h"]) / 2
                    rec["gap"] = (float(fr["w"]) / 2 + 6.0, 10.0)
            elif charlist.ra_of(o.Symbol) is not None:
                view = owner or _nearest_view(page, px, py)
                rec = {"kind": "roughness", "svg": o.Symbol, "gap": (-GAP[0], GAP[1])}   # 粗糙度的字在右边：气泡放左上
            else:
                continue
            if view is None:
                continue
            vx, vy = _page_xy(view)
            out.append({**rec, "source": o.Name, "view": view.Label, "x": px, "y": py, "_obj": o, "_view": view,
                        "ox": px - vx, "oy": py - vy})
    return out


def _balloons(page):
    return {getattr(b, TAG): b for b in page.Views
            if b.TypeId == "TechDraw::DrawViewBalloon" and TAG in b.PropertiesList}


def place(page):
    """给每项特性放检验气泡（已有的号不变）；对应标注删掉了的气泡也删掉。返回 {标注名: 号}。"""
    doc = page.Document
    recs = collect(page)
    have = _balloons(page)
    nos = charlist.number(recs, {s: b.Text for s, b in have.items()})
    for r in recs:
        if r["source"] not in nos:
            continue
        b = have.get(r["source"])
        if b is None:
            b = doc.addObject("TechDraw::DrawViewBalloon", "InspectionBalloon")
            b.addProperty("App::PropertyString", TAG, "WenQuest", tr("这个检验气泡对应的标注", "The annotation this "
                                                                     "inspection balloon belongs to"))
            setattr(b, TAG, r["source"])
            b.SourceView = r["_view"]
            page.addView(b)
            # 气泡的位置按所在视图的比例画（视图 2:1 时放大一倍），标注的位置是图纸上的毫米：除掉比例
            k = _scale(r["_view"])
            b.OriginX, b.OriginY = r["ox"] / k, r["oy"] / k
            gx, gy = r.get("gap", GAP)
            b.X, b.Y = (r["ox"] + gx) / k, (r["oy"] + gy) / k
            try:
                b.BubbleShape = "Inspection"
            except Exception:
                b.BubbleShape = "Circular"
            b.Label = tr("检验气泡", "Inspection balloon") + " " + nos[r["source"]]
        b.Text = nos[r["source"]]
    for s, b in have.items():
        if s not in nos:
            doc.removeObject(b.Name)
    doc.recompute()
    return nos


def part_info(page):
    from . import custprops, drawing

    vals = drawing.title_values(page)
    src = drawing.page_source(page)
    cp = custprops.get(src) if src is not None else {}
    rev = cp.get("Revision") or vals.get("revision") or ""
    code = cp.get("PartNumber") or vals.get("drawing_number") or (src.Label if src is not None else page.Label)
    return {"code": code, "name": vals.get("title", ""), "drawing_no": vals.get("drawing_number") or code,
            "drawing_rev": rev, "material": vals.get("material", ""),
            "general_tolerance": cp.get("GeneralTolerance", "")}


def characteristics(page):
    """当前图的特性清单（按已放的气泡号；还没放气泡的先放）。"""
    recs = collect(page)
    nos = {s: b.Text for s, b in _balloons(page).items()}
    if any(r["source"] not in nos and charlist.characteristic(r) is not None for r in recs):
        nos = place(page)
    return charlist.build(part_info(page), recs, nos)


def export(page, folder):
    """导出 JSON、QIF、带气泡的 PDF 到 folder；返回三个文件的路径。"""
    doc = characteristics(page)
    base = os.path.join(folder, (doc["part"].get("drawing_no") or page.Label).replace(os.sep, "_"))
    paths = {"json": base + ".characteristics.json", "qif": base + ".qif", "pdf": base + ".pdf"}
    with open(paths["json"], "w", encoding="utf-8") as fh:
        fh.write(charlist.to_json(doc))
    with open(paths["qif"], "w", encoding="utf-8") as fh:
        fh.write(charlist.to_qif(doc))
    try:
        import TechDrawGui

        TechDrawGui.exportPageAsPdf(page, paths["pdf"])
    except Exception:
        paths.pop("pdf")
    return paths


# ---------------------------------------------------------------- 质量服务器
def server():
    p = FreeCAD.ParamGet(PARAM_PATH)
    url = p.GetString("QualityServer", "").rstrip("/")
    token = os.environ.get("WQO_TOKEN") or p.GetString("QualityToken", "")
    return url, token


def set_server(url, token):
    p = FreeCAD.ParamGet(PARAM_PATH)
    p.SetString("QualityServer", (url or "").strip().rstrip("/"))
    if token is not None:
        p.SetString("QualityToken", token.strip())


def _call(method, path, body=None, opener=None):
    url, token = server()
    if not url or not token:
        raise RuntimeError(tr("先在“质量服务器”里填地址和接口令牌", "Set the quality server address and token first"))
    req = urllib.request.Request(url + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with (opener or urllib.request.urlopen)(req, timeout=30) as r:
        return json.loads(r.read().decode() or "{}")


def push(page, opener=None):
    """推送特性清单；质量服务器生成一份草稿清单。返回服务器的回答。"""
    return _call("POST", "/api/integration/v1/characteristics", {"doc": characteristics(page)}, opener)


def pull_results(page, opener=None):
    """取回这张图最近一份首件报告的逐项判定，给气泡上色；返回 {号: 判定}。"""
    p = part_info(page)
    q = urllib.parse.urlencode({"drawing_no": p["drawing_no"], "drawing_rev": p["drawing_rev"]})
    res = _call("GET", "/api/integration/v1/characteristics/results?" + q, None, opener).get("results", {})
    paint(page, res)
    return res


def paint(page, results):
    for b in _balloons(page).values():
        c = charlist.colour(results.get(b.Text))
        vo = getattr(b, "ViewObject", None)
        if c is not None and vo is not None and hasattr(vo, "Color"):
            vo.Color = c


# ---------------------------------------------------------------- 命令
def _page():
    from . import drawing

    return drawing.active_page()


def _say(text):
    FreeCAD.Console.PrintMessage(text + "\n")
    try:
        from PySide import QtGui

        QtGui.QMessageBox.information(None, tr("检验特性", "Inspection"), text)
    except Exception:
        pass


class _Base:
    def IsActive(self):
        return _page() is not None


class BalloonsCommand(_Base):
    def GetResources(self):
        return {"MenuText": tr("检验气泡", "Inspection Balloons"),
                "ToolTip": tr("给图上的尺寸、形位公差、粗糙度编检验气泡（和明细表序号分开；已有的号不变）",
                              "Number the dimensions, geometric tolerances and surface finish on the drawing with "
                              "inspection balloons (separate from BOM balloons; existing numbers stay)"),
                "Pixmap": "TechDraw_Balloon"}

    def Activated(self):
        nos = place(_page())
        _say(tr("共 {} 项检验特性", "{} inspection characteristics").format(len(nos)))


class ExportCommand(_Base):
    def GetResources(self):
        return {"MenuText": tr("导出特性清单", "Export Characteristics"),
                "ToolTip": tr("导出特性清单（JSON、QIF 3.0）和带气泡的 PDF", "Export the characteristic list "
                              "(JSON, QIF 3.0) and the ballooned PDF"),
                "Pixmap": "TechDraw_ExportPageSVG"}

    def Activated(self):
        from PySide import QtGui

        folder = QtGui.QFileDialog.getExistingDirectory(None, tr("导出到", "Export to"))
        if folder:
            paths = export(_page(), folder)
            _say("\n".join(paths.values()))


class PushCommand(_Base):
    def GetResources(self):
        return {"MenuText": tr("推送到质量服务器", "Send to Quality"),
                "ToolTip": tr("把特性清单送到问渠质量服务器，生成草稿清单，由质量工程师核对接受",
                              "Send the characteristic list to the WenQuest quality server as a draft list a "
                              "quality engineer checks and accepts"),
                "Pixmap": "TechDraw_ExportPageDXF"}

    def Activated(self):
        try:
            r = push(_page())
            _say(tr("已推送：草稿清单 #{}，{} 项", "Sent: draft list #{}, {} items").format(
                r.get("list_id"), r.get("characteristics")))
        except Exception as exc:
            _say(tr("推送没成功：", "Not sent: ") + str(exc))


class ResultsCommand(_Base):
    def GetResources(self):
        return {"MenuText": tr("取回检验结果", "Inspection Results"),
                "ToolTip": tr("取回这张图最近一份首件检验报告的结果，气泡上色：合格绿、不合格红、未知黄",
                              "Get the latest first article results for this drawing and colour the balloons: "
                              "pass green, fail red, unknown amber"),
                "Pixmap": "TechDraw_Balloon"}

    def Activated(self):
        try:
            res = pull_results(_page())
            n = {k: sum(1 for v in res.values() if v == k) for k in ("pass", "fail", "unknown")}
            _say(tr("合格 {pass}、不合格 {fail}、未知 {unknown}", "pass {pass}, fail {fail}, unknown {unknown}")
                 .format(**n) if res else tr("这张图还没有首件检验报告", "No first article report for this drawing yet"))
        except Exception as exc:
            _say(tr("没取到：", "Not fetched: ") + str(exc))


class ServerCommand:
    def GetResources(self):
        return {"MenuText": tr("质量服务器", "Quality Server"),
                "ToolTip": tr("填问渠质量服务器的地址和接口令牌（范围 chars:send，在质量服务器的接口中心建）",
                              "Set the WenQuest quality server address and access token (scope chars:send)"),
                "Pixmap": "preferences-system"}

    def IsActive(self):
        return True

    def Activated(self):
        from PySide import QtGui

        url, token = server()
        u, ok = QtGui.QInputDialog.getText(None, tr("质量服务器", "Quality Server"), tr("地址", "Address"), text=url)
        if not ok:
            return
        t, ok = QtGui.QInputDialog.getText(None, tr("质量服务器", "Quality Server"),
                                           tr("接口令牌（不改就留空）", "Access token (blank: keep)"),
                                           QtGui.QLineEdit.Password)        # 令牌不在屏幕上露出来
        set_server(u, t if ok and t else None)
