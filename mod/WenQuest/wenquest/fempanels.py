"""有限元面板的小毛病（细则-对标SW-30 第二批）。

- 卡点 54：划网格面板直接点“确定”，没划过就先划，划完再关（原来直接关，网格是空的，也不提示）；“Apply”写成“划网格”。
- 卡点 49：看振型时变形倍数按零件大小定，最大变形显示成零件最长尺寸的 10 %（原来沿用上一次的倍数，轴弯得飞出屏幕）。
  振型只有形状、没有真实大小，倍数不带到静力结果里去。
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
            self.run_process()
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


def install():
    try:
        from femtaskpanels import task_result_mechanical as T
    except Exception:
        return False
    if not getattr(T._TaskPanel, "_wq_panels", False):
        T._TaskPanel._wq_panels = True
        _mesh_panel()
        _result_panel()
    return True
