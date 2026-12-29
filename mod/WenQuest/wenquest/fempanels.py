"""有限元面板的小毛病（细则-对标SW-30 第二批）。

- 卡点 54：划网格面板直接点“确定”，没划过就先划，划完再关（原来直接关，网格是空的，也不提示）；“Apply”写成“划网格”。
- 卡点 49：看振型时变形倍数按零件大小定，最大变形显示成零件最长尺寸的 10 %（原来沿用上一次的倍数，轴弯得飞出屏幕）。
  振型只有形状、没有真实大小，倍数不带到静力结果里去。
- 卡点 50：同一个分析里从静力改算模态（或反过来），求解前先问旧结果怎么办：另存一份、覆盖、取消（原来不声不响就删了）。
"""

import FreeCAD

from .i18n import tr

SHARE = 0.10


def mode_scale(res, share=SHARE):
    """变形倍数：最大位移 × 倍数 = 零件最长尺寸 × share。"""
    ds = res.DisplacementVectors
    top = max((v.Length for v in ds), default=0.0)
    if top <= 0:
        return 1.0
    b = res.Mesh.FemMesh.BoundBox
    return share * max(b.XLength, b.YLength, b.ZLength) / top


def _mesh_panel():
    from femtaskpanels import task_mesh_gmsh
    from PySide import QtCore, QtWidgets

    P = task_mesh_gmsh._TaskPanel
    init, accept, finished, buttons = P.__init__, P.accept, P.process_finished, P.getStandardButtons

    def __init__(self, obj):
        init(self, obj)
        self._wq_close = False

    def getStandardButtons(self):
        def rename(n=0):
            for box in self.form.window().findChildren(QtWidgets.QDialogButtonBox):
                b = box.button(QtWidgets.QDialogButtonBox.Apply)
                if b is not None and box.isVisible():
                    b.setText(tr("划网格", "Mesh"))
                    return
            if n < 10:
                QtCore.QTimer.singleShot(100, lambda: rename(n + 1))

        QtCore.QTimer.singleShot(0, rename)
        return buttons(self)

    def accept_(self):
        if not self._wq_close and self.obj.FemMesh.NodeCount == 0 and not self._thread.isRunning() \
                and self.tool.process.state() == QtCore.QProcess.ProcessState.NotRunning:
            self._wq_close = True                     # 划完由 process_finished 来关
            self.apply()                              # 和点“划网格”同一条路；26.3 的 run_process 只写文件、不划
            return None
        return accept(self)

    def process_finished(self, code, status):
        finished(self, code, status)
        if self._wq_close:
            if self.obj.FemMesh.NodeCount:
                QtCore.QTimer.singleShot(0, lambda: accept(self))
            else:                                     # 没划成：面板留着，日志里有原因
                self._wq_close = False

    P.__init__, P.accept, P.process_finished, P.getStandardButtons = __init__, accept_, process_finished, getStandardButtons


def _result_panel():
    from femtaskpanels import task_result_mechanical as T

    P = T._TaskPanel
    init, reject = P.__init__, P.reject

    def __init__(self, obj):
        self._wq_factor = None
        init(self, obj)
        if getattr(obj, "Eigenmode", 0) > 0:
            d = FreeCAD.FEM_dialog
            self._wq_factor = (d.get("disp_factor", 5.0), d.get("disp_factor_max", 100.0))
            f = mode_scale(obj)
            self.result_widget.sb_displacement_factor_max.setValue(5 * f)
            self.result_widget.sb_displacement_factor.setValue(f)

    def reject_(self):
        out = reject(self)
        if self._wq_factor is not None:
            FreeCAD.FEM_dialog["disp_factor"], FreeCAD.FEM_dialog["disp_factor_max"] = self._wq_factor
        return out

    P.__init__, P.reject = __init__, reject_


def _results(an):
    return [o for o in an.Group if o.isDerivedFrom("Fem::FemResultObject")]


def kind_name(modal):
    return tr("模态", "modal") if modal else tr("静力", "static")


def other_kind(solver):
    """分析里已有、而且和这次要算的不是一种的结果：返回 (分析, 旧结果是不是模态)；没有返回 None。"""
    an = next((a for a in solver.Document.Objects if a.TypeId == "Fem::FemAnalysis" and solver in a.Group), None)
    rs = _results(an) if an else []
    if not rs or getattr(solver, "AnalysisType", "") not in ("static", "frequency"):
        return None
    old = any(getattr(r, "Eigenmode", 0) > 0 for r in rs)
    return None if old == (solver.AnalysisType == "frequency") else (an, old)


def set_aside(an, modal):
    """把现有结果（云图、数值、核对文字）搬到一个单独的分析里，原来的分析照常往下算。"""
    import FemGui
    import ObjectsFem

    doc = an.Document
    keep = ObjectsFem.makeAnalysis(doc, "SavedResults")
    keep.Label = tr("{}（{}结果）", "{} ({} results)").format(an.Label, kind_name(modal))
    for o in list(an.Group):
        if o.isDerivedFrom("Fem::FemResultObject") or o.TypeId in ("Fem::FemPostPipeline", "App::TextDocument"):
            if o.TypeId == "Fem::FemPostPipeline":
                o.ViewObject.Visibility = False
            an.removeObject(o)
            keep.addObject(o)
    FemGui.setActiveAnalysis(an)
    return keep


def may_solve(solver):
    """求解前问一句。返回可不可以往下算。"""
    found = other_kind(solver)
    if found is None or not FreeCAD.GuiUp:
        return True
    import FreeCADGui as Gui
    from PySide import QtWidgets

    an, modal = found
    b = QtWidgets.QMessageBox(Gui.getMainWindow())
    b.setObjectName("WQ_KeepResults")
    b.setIcon(QtWidgets.QMessageBox.Question)
    b.setWindowTitle(tr("已有{}结果", "{} results exist").format(kind_name(modal)))
    b.setText(tr("这个分析里已有{}结果，这次要算{}。旧结果怎么办？", "This analysis already has {} results; the new run is {}. What about the old results?")
              .format(kind_name(modal), kind_name(not modal)))
    save = b.addButton(tr("另存一份", "Keep a copy"), QtWidgets.QMessageBox.AcceptRole)
    over = b.addButton(tr("覆盖", "Replace"), QtWidgets.QMessageBox.DestructiveRole)
    b.addButton(tr("取消", "Cancel"), QtWidgets.QMessageBox.RejectRole)
    b.setDefaultButton(save)
    b.exec()
    if b.clickedButton() is save:
        set_aside(an, modal)
        return True
    return b.clickedButton() is over


def _solve():
    from femsolver import run
    from femtaskpanels import task_solver_ccxtools as S

    old = run.run_fem_solver

    def run_fem_solver(solver, working_dir=None, blocking=False):
        if may_solve(solver):
            return old(solver, working_dir, blocking)
        FreeCAD.Console.PrintMessage(tr("没有求解：保留原来的结果\n", "Not solved: old results kept\n"))
        return None

    run.run_fem_solver = run_fem_solver
    P = S._TaskPanel
    go = P.runCalculix

    def runCalculix(self):
        if may_solve(self.fea.solver):
            go(self)

    P.runCalculix = runCalculix


def install():
    try:
        from femtaskpanels import task_result_mechanical as T
    except Exception:
        return False
    if not getattr(T._TaskPanel, "_wq_panels", False):
        T._TaskPanel._wq_panels = True
        _mesh_panel()
        _result_panel()
        _solve()
    return True
