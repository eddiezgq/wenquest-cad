"""有限元载荷核对（细则-对标SW-28 第 6 项，平缝机卡点 21）。

FreeCAD 的力只写数字时按内部单位 mN（mm·kg/s²）——424.17 会变成 0.42417 N，小 1000 倍，算完也不报错。
- 求解前：列出每个载荷的合力（N）；力小于 1 N 时提醒“是不是漏了单位”。
- 求解后（静力）：把所有支承处的反力加起来，和外载比；差超过 1 % 报红。支反力由 CalculiX 直接输出：所有支承的节点
  并成一个集合 WQREACT 再求和，几个约束共用的节点不会算两遍。
重力、离心力没有列进合力（要质量分布），有这两种载荷时只列支反力、不判对错。
"""

import os
import re

import FreeCAD

from .i18n import tr

V = FreeCAD.Vector
SET = "WQREACT"
SMALL = 1.0
_last = {}                                             # 输入文件（不带扩展名）→ (外载合力或 None, 分析名)


def _faces(refs):
    for o, subs in refs:
        for s in ([subs] if isinstance(subs, str) else subs):
            sh = o.Shape.getElement(s) if s else o.Shape
            yield from sh.Faces


def loads(analysis):
    """[(对象, 种类, 合力向量 N 或 None)]；None = 这种载荷不会算合力。"""
    out = []
    for o in analysis.Group:
        t = o.TypeId
        if getattr(o, "Suppressed", False):
            continue
        if t == "Fem::ConstraintForce":
            f = float(o.Force.getValueAs("N"))
            out.append((o, tr("力", "Force"), V(o.DirectionVector) * f))
        elif t == "Fem::ConstraintPressure":
            p = float(o.Pressure.getValueAs("MPa")) * (-1 if o.Reversed else 1)
            tot = V()
            for f in _faces(o.References):
                pts, tris = f.tessellate(max(f.BoundBox.DiagonalLength / 200, 1e-3))
                for a, b, c in tris:
                    n = (pts[b] - pts[a]).cross(pts[c] - pts[a]) * 0.5
                    m = (pts[a] + pts[b] + pts[c]) * (1 / 3)
                    out_ = f.normalAt(*f.Surface.parameter(m))
                    tot -= (n if n.dot(out_) > 0 else n * -1) * p
            out.append((o, tr("压力", "Pressure"), tot))
        elif "SelfWeight" in o.Name or "Centrif" in o.Name or getattr(getattr(o, "Proxy", None), "Type", "") in (
                "Fem::ConstraintSelfWeight", "Fem::ConstraintCentrif"):
            out.append((o, tr("自重 / 离心力", "Self weight / centrifugal"), None))
    return out


def suspicious(rows):
    """合力小得可疑的力。"""
    return [o for o, _k, f in rows if o.TypeId == "Fem::ConstraintForce" and f is not None and 0 < f.Length < SMALL]


def report(analysis):
    """求解前的清单：[文字行]、[可疑的载荷]。"""
    rows = loads(analysis)
    lines = []
    bad = suspicious(rows)
    for o, kind, f in rows:
        if f is None:
            lines.append("{}  {}".format(o.Label, kind))
            continue
        lines.append(tr("{}  {}  合力 {:.6g} N  ({:.4g}, {:.4g}, {:.4g})", "{}  {}  total {:.6g} N  ({:.4g}, {:.4g}, {:.4g})")
                     .format(o.Label, kind, f.Length, f.x, f.y, f.z))
        if o in bad:
            lines.append(tr("    ← 只有 {:.6g} N：是不是漏了单位？只写数字时按 mN 算，{:g} N 要写成 “{:g} N”",
                            "    <- only {:.6g} N: unit missing? A bare number is read as mN; write “{:g} N” for {:g} N")
                         .format(f.Length, f.Length * 1000, f.Length * 1000))
    return lines, bad


def _boxed(title, lines, name):
    """不挡操作的提示框。"""
    if not FreeCAD.GuiUp:
        return None
    try:
        from PySide import QtWidgets
    except ImportError:
        from PySide import QtGui as QtWidgets
    import FreeCADGui as Gui

    b = QtWidgets.QMessageBox(Gui.getMainWindow())
    b.setObjectName(name)
    b.setIcon(QtWidgets.QMessageBox.Warning)
    b.setWindowTitle(title)
    b.setText("\n".join(lines))
    b.setModal(False)
    b.show()
    return b


def mesh_line(analysis):
    """网格质量那一行（细则-对标SW-30）；没有实体网格返回空列表。"""
    from . import meshcheck

    m = next((o for o in analysis.Group if o.isDerivedFrom("Fem::FemMeshObject") and hasattr(o, "Shape")), None)
    text = meshcheck.summary(m) if m is not None else ""
    return [text] if text else []


# ---------------------------------------------------------------- 求解前
def before(writer):
    """写输入文件之前：列载荷，可疑的提醒。"""
    an = writer.analysis
    lines, bad = report(an)
    if lines:
        FreeCAD.Console.PrintMessage(tr("载荷核对：\n  ", "Load check:\n  ") + "\n  ".join(lines) + "\n")
    if bad:
        FreeCAD.Console.PrintWarning(tr("载荷核对：{} 的合力不到 1 N，请检查单位\n", "Load check: {} is below 1 N, check the unit\n")
                                     .format(tr("、", ", ").join(o.Label for o in bad)))
        _boxed(tr("载荷核对", "Load Check"), lines, "WQ_LoadCheckBox")


def supports(writer):
    """所有支承的节点号，去掉重复的（CalculiX 合并集合时不去重，共用的节点反力会算两遍）。"""
    m = writer.member
    out = set()
    for d in m.cons_fixed:
        out |= set(d["Nodes"])
    for d in m.cons_displacement:
        if not (d["Object"].xFree and d["Object"].yFree and d["Object"].zFree):
            out |= set(d["Nodes"])
    return sorted(out)


def ask_reactions(text, nodes):
    """在输入文件里加上“所有支承的节点并成一个集合、输出反力合计”。"""
    if not nodes or "\n*STATIC" not in "\n" + text.upper():
        return text
    lines = text.split("\n")
    i = next((k for k, s in enumerate(lines) if s.upper().startswith("*STEP")), None)
    j = next((k for k, s in enumerate(lines) if s.upper().startswith("*END STEP")), None)
    if i is None or j is None:
        return text
    j = next((k for k in range(j, i, -1) if lines[k].upper().startswith("*OUTPUT")), j)
    lines[j:j] = ["** WenQuest: total reaction of all supports", "*NODE PRINT, NSET={}, TOTALS=ONLY".format(SET), "RF"]
    lines[i:i] = ["** WenQuest: nodes of all supports", "*NSET, NSET={}".format(SET)] + ["%d," % n for n in nodes]
    return "\n".join(lines)


# ---------------------------------------------------------------- 求解后
def reaction(dat):
    """.dat 里支反力合计（最后一个时间步）；没有返回 None。"""
    m = re.findall(r"total force \(fx,fy,fz\) for set " + SET + r"[^\n]*\n\s*\n?\s*(\S+)\s+(\S+)\s+(\S+)", dat, re.I)
    return V(*[float(x) for x in m[-1]]) if m else None


def balance(applied, react):
    """(差, 相对误差)：外载 + 支反力 应为 0。"""
    d = (applied + react).Length
    return d, d / max(applied.Length, react.Length, 1e-12)


def after(base, dat, res=None):
    """求解后核对。res 是逐个节点核对的结果（residual.strip_file）。返回 (文字, 平衡吗 / None)。"""
    key = os.path.normcase(os.path.abspath(base))
    if key not in _last:
        return None
    applied, an_name, doc_name = _last[key]
    r = reaction(dat)
    if r is None:
        return None
    text = tr("支反力合计 {:.6g} N  ({:.4g}, {:.4g}, {:.4g})", "Total reaction {:.6g} N  ({:.4g}, {:.4g}, {:.4g})").format(r.Length, r.x, r.y, r.z)
    ok = None
    if applied is None:
        text += tr("；有自重或离心力，不核对平衡", "; self weight or centrifugal load present, balance not checked")
    else:
        d, e = balance(applied, r)
        ok = e <= 0.01
        text += tr("；外载合计 {:.6g} N，相差 {:.2g} %（{}）", "; applied {:.6g} N, difference {:.2g} % ({})").format(
            applied.Length, e * 100, tr("平衡", "in balance") if ok else tr("不平衡！结果不可信：检查载荷和约束", "NOT in balance: check loads and supports"))
    if res is not None and res[0] > res[2]:
        ok = False
        text += tr("；节点 {} 附近受力不平衡（差外载的 {:.2g} %）：方程没解对，这次的应力不能用，请再求解一次",
                   "; forces do not balance near node {} ({:.2g} % of the load): the equations were not solved correctly, do not use these stresses, "
                   "solve again").format(res[1], res[0] * 100)
    elif res is not None:
        text += tr("；逐个节点受力平衡", "; every node in balance")
    (FreeCAD.Console.PrintError if ok is False else FreeCAD.Console.PrintMessage)(tr("载荷核对：", "Load check: ") + text + "\n")
    doc = FreeCAD.listDocuments().get(doc_name)
    an = doc.getObject(an_name) if doc else None
    if an is not None:
        t = next((o for o in an.Group if o.Name.startswith("WQLoadCheck")), None)
        if t is None:
            t = doc.addObject("App::TextDocument", "WQLoadCheck")
            t.Label = tr("载荷核对", "Load check")
            an.addObject(t)
        t.Text = "\n".join(report(an)[0] + mesh_line(an) + [text])
    if ok is False:
        _boxed(tr("载荷核对", "Load Check"), [text], "WQ_BalanceBox")
    return text, ok


def install():
    """包住 FreeCAD 写输入文件、读结果的两处；装过就不再装。"""
    try:
        from femsolver.calculix import calculixtools, writer
        from femtools import ccxtools
    except Exception:
        return False
    if getattr(writer.FemInputWriterCcx, "_wq_loads", False):
        return True
    from . import residual

    write = writer.FemInputWriterCcx.write_solver_input

    def write_solver_input(self):
        try:
            before(self)
        except Exception as e:                        # 核对出错不许挡住求解
            FreeCAD.Console.PrintWarning("WenQuest load check: {}\n".format(e))
        name = write(self)
        try:
            if name and self.analysis_type == "static" and not self.split_inpfile:
                with open(name, encoding="utf-8") as f:
                    text = f.read()
                new = residual.ask(ask_reactions(text, supports(self)))
                if new != text:
                    with open(name, "w", encoding="utf-8") as f:
                        f.write(new)
                    vs = [f for _o, _k, f in loads(self.analysis)]
                    tot = None
                    if all(v is not None for v in vs):
                        tot = V()
                        for v in vs:
                            tot += v
                    _last[os.path.normcase(os.path.abspath(os.path.splitext(name)[0]))] = (
                        tot, self.analysis.Name, self.analysis.Document.Name)
        except Exception as e:
            FreeCAD.Console.PrintWarning("WenQuest load check: {}\n".format(e))
        return name

    writer.FemInputWriterCcx.write_solver_input = write_solver_input
    writer.FemInputWriterCcx._wq_loads = True

    def strip(base):
        try:
            return residual.strip_file(base)
        except Exception as e:
            FreeCAD.Console.PrintWarning("WenQuest load check: {}\n".format(e))

    def check_file(base, res):
        try:
            if os.path.isfile(base + ".dat"):
                with open(base + ".dat", encoding="utf-8", errors="replace") as f:
                    after(base, f.read(), res)
        except Exception as e:
            FreeCAD.Console.PrintWarning("WenQuest load check: {}\n".format(e))

    old = ccxtools.FemToolsCcx.load_results_ccxdat

    def load_results_ccxdat(self):
        base = os.path.splitext(self.inp_file_name)[0]
        res = strip(base)                             # 先拿掉节点受力那一大段，再让 FreeCAD 读
        old(self)
        check_file(base, res)

    ccxtools.FemToolsCcx.load_results_ccxdat = load_results_ccxdat
    new = calculixtools.CalculiXTools._load_dat_results

    def _load_dat_results(self):
        base = os.path.splitext(self.model_file)[0]
        res = strip(base)
        new(self)
        check_file(base, res)

    calculixtools.CalculiXTools._load_dat_results = _load_dat_results
    return True


class LoadCheckCommand:
    """随时看：每个载荷的合力，上次求解的平衡情况。"""

    def GetResources(self):
        return {"MenuText": tr("载荷核对", "Load Check"),
                "ToolTip": tr("列出每个载荷的合力（N），查单位有没有漏写；求解后看支反力和外载平不平衡",
                              "List the resultant of every load in N, spot missing units, and see whether reactions balance"),
                "Pixmap": "FEM_ConstraintForce"}

    def _analysis(self):
        import FemGui

        a = FemGui.getActiveAnalysis()
        doc = FreeCAD.ActiveDocument
        return a or next((o for o in (doc.Objects if doc else []) if o.TypeId == "Fem::FemAnalysis"), None)

    def IsActive(self):
        try:
            return self._analysis() is not None
        except Exception:
            return False

    def Activated(self):
        an = self._analysis()
        if an is None:
            return None
        lines = report(an)[0] + mesh_line(an)
        t = next((o for o in an.Group if o.Name.startswith("WQLoadCheck")), None)
        if t is not None:
            lines.append(tr("上次求解：", "Last run: ") + t.Text.split("\n")[-1])
        return _boxed(tr("载荷核对", "Load Check"), lines or [tr("还没有载荷", "No loads yet")], "WQ_LoadCheckBox")
