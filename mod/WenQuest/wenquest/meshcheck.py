"""有限元网格：曲边单元优化缺省打开，划完就查坏单元（细则-对标SW-30 第一批，卡点 75）。

二阶单元的中间节点要贴到圆弧上，圆角碰到平面的尖角处常把单元拧翻：雅可比（单元形状的扭曲程度）≤ 0，那附近的应力是假的。
FreeCAD 缺省不优化，也不查。改成：
- 新建的 Gmsh 网格缺省曲边优化“Optimization”加 Netgen 优化：只用前一种，有的零件修不好那个单元，gmsh 还报错退出，
  FreeCAD 就把整张网格丢了；两种一起用修得好。线程数没人设过时用 1，同一个零件每次划出来一样；
- 划完逐个单元算雅可比；有坏的，自动换一种优化重划，最多两次，留最好的一次；
- 还有坏的：写明个数、位置，三维里标红球，提示附近的应力不可信。不拦求解。
"""

import os
import re
import subprocess
import time

import FreeCAD

from .i18n import tr

RATIO = 0.02                                          # 一个单元里最小 / 最大雅可比低于它就算坏的（正常网格 ≥ 0.1）
RETRY = 2
CODES = {"None": "0", "Optimization": "1", "Elastic+Optimization": "2", "Elastic": "3", "Fast curving": "4"}
ORDER = (("Optimization", True), ("Elastic+Optimization", True), ("Optimization", False))   # (曲边优化, Netgen 优化)
MARK = "WQBadElements"
GMSH = "User parameter:BaseApp/Preferences/Mod/Fem/Gmsh"
_last = {}                                            # (文档, 网格对象) → (指纹, bad 的结果)


def bad_elements(fm):
    """四面体（4 / 10 节点）里的坏单元：[(单元号, 最小 / 最大雅可比, (x, y, z) 中心, 边长)]，最坏的在前。"""
    import numpy as np

    groups = {}
    for i in fm.Volumes:
        n = fm.getElementNodes(i)
        if len(n) in (4, 10):
            groups.setdefault(len(n), []).append((i, n))
    if not groups:
        return []
    nodes = fm.Nodes
    ids = np.array(sorted(nodes))
    xyz = np.array([(nodes[k].x, nodes[k].y, nodes[k].z) for k in ids.tolist()])
    grad = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    edges = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]
    big, small = 0.5854101966249685, 0.1381966011250105   # CalculiX 四点积分的位置；另加四个角点
    pts = [tuple(float(i == k) for i in range(4)) for k in range(4)]
    pts += [tuple(big if i == k else small for i in range(4)) for k in range(4)]
    out = []
    for count, rows in groups.items():
        el = [r[0] for r in rows]
        c = xyz[np.searchsorted(ids, np.array([r[1] for r in rows]))]
        dets = []
        for p in pts if count == 10 else pts[:1]:
            d = np.zeros((count, 3))
            if count == 4:
                d[:] = grad
            else:
                for i in range(4):
                    d[i] = (4 * p[i] - 1) * grad[i]
                for m, (i, j) in enumerate(edges):
                    d[4 + m] = 4 * (p[i] * grad[j] + p[j] * grad[i])
            dets.append(np.linalg.det(np.einsum("nai,aj->nij", c, d)))
        det = np.array(dets)
        if np.median(np.linalg.det(np.einsum("nai,aj->nij", c[:, :4], grad))) < 0:   # 节点编号方向相反的网格格式（只看四个角点）
            det = -det
        top = np.maximum(det.max(0), 1e-300)
        ratio = det.min(0) / top
        ratio[det.max(0) <= 0] = -1.0
        for k in np.nonzero(ratio < RATIO)[0].tolist():
            q = c[k][:4]
            out.append((el[k], float(ratio[k]), tuple(q.mean(0).tolist()), float(np.linalg.norm(q[1:] - q[0], axis=1).max())))
    return sorted(out, key=lambda r: r[1])


def _print(fm):
    return (fm.NodeCount, fm.VolumeCount, tuple(round(x, 6) for n in list(fm.Volumes)[:1] for x in fm.getNodeById(fm.getElementNodes(n)[0])))


def check(obj):
    """一个网格对象的坏单元；网格没变就用上次的结果。"""
    key = (obj.Document.Name, obj.Name)
    p = _print(obj.FemMesh)
    if _last.get(key, (None,))[0] != p:
        _last[key] = (p, bad_elements(obj.FemMesh))
    return _last[key][1]


def summary(obj):
    """一行话。没有实体单元返回空。"""
    if obj is None or not obj.FemMesh.VolumeCount:
        return ""
    bad = check(obj)
    if not bad:
        return tr("网格质量：{} 个单元，没有坏单元", "Mesh quality: {} elements, no bad elements").format(obj.FemMesh.VolumeCount)
    where = "、".join("({:.2f}, {:.2f}, {:.2f})".format(*b[2]) for b in bad[:5])
    return tr("网格质量：有 {} 个坏单元，在 {}{} 附近，那里的应力不可信。请在该处加密网格，或去掉很小的圆角、尖角",
              "Mesh quality: {} bad elements near {}{}; stress there cannot be trusted. Refine the mesh there or remove tiny fillets and sharp corners").format(
        len(bad), where, tr(" 等处", " and others") if len(bad) > 5 else "")


def mark(obj, bad):
    """三维里用红球标出坏单元（最多 50 个）；没有就把旧的收掉。"""
    import Part

    doc = obj.Document
    old = [o for o in doc.Objects if o.Name.startswith(MARK) and getattr(o, "WQMesh", "") == obj.Name]
    if not bad:
        for o in old:
            doc.removeObject(o.Name)
        return None
    o = old[0] if old else doc.addObject("Part::Feature", MARK)
    if not old:
        o.addProperty("App::PropertyString", "WQMesh", "WenQuest")
        o.WQMesh = obj.Name
    low = obj.Shape.Shape.BoundBox.DiagonalLength * 0.004
    o.Shape = Part.makeCompound([Part.makeSphere(max(low, b[3]), FreeCAD.Vector(*b[2])) for b in bad[:50]])
    o.Label = tr("坏单元（{} 个）", "Bad elements ({})").format(len(bad))
    if FreeCAD.GuiUp:
        o.ViewObject.ShapeColor = (0.9, 0.05, 0.05)
        o.ViewObject.LineColor = (0.9, 0.05, 0.05)
    return o


def _run(tool, code, netgen):
    """照原来的输入文件，只换优化方式，再划一次。返回新网格或 None。"""
    import Fem

    with open(tool.temp_file_geo, encoding="utf-8", errors="surrogateescape") as f:
        text = f.read()
    new, n = re.subn(r"Mesh\.HighOrderOptimize = \d;", "Mesh.HighOrderOptimize = {};".format(code), text)
    new, k = re.subn(r"Mesh\.OptimizeNetgen = \d;", "Mesh.OptimizeNetgen = {};".format(int(netgen)), new)
    if n != 1 or k != 1:
        return None
    with open(tool.temp_file_geo, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(new)
    if os.path.isfile(tool.temp_file_mesh):
        os.remove(tool.temp_file_mesh)
    p = subprocess.Popen([tool.gmsh_bin, "-v", "2", "-", tool.temp_file_geo], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    while p.poll() is None:
        if FreeCAD.GuiUp:
            from PySide import QtCore

            QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents)   # 界面照常刷新，但不收点击
        time.sleep(0.03)
    if not os.path.isfile(tool.temp_file_mesh):       # 优化没达标时 gmsh 报错退出，但网格照样写出来了：好坏由我们自己查
        return None
    fm = Fem.read(tool.temp_file_mesh)
    return fm if fm.VolumeCount else None


def after_mesh(tool):
    """划完一次后：查，有坏的换办法重划，标记，写一行话。"""
    obj = tool.mesh_obj
    key = (obj.Document.Name, obj.Name)
    _last.pop(key, None)                              # 刚划的一定重查
    if not obj.FemMesh.VolumeCount:
        mark(obj, [])
        return
    bad = check(obj)
    if bad and tool.order == "2":
        used = (obj.HighOrderOptimize, bool(obj.OptimizeNetgen))
        for way in [w for w in ORDER if w != used][:RETRY]:
            FreeCAD.Console.PrintMessage(tr("网格里有 {} 个坏单元，换“{}{}”重划……\n", "{} bad elements; meshing again with “{}{}”...\n").format(
                len(bad), way[0], " + Netgen" if way[1] else ""))
            fm = _run(tool, CODES[way[0]], way[1])
            if fm is None:
                continue
            b = bad_elements(fm)
            if len(b) < len(bad):
                obj.FemMesh = fm
                tool.rename_groups()
                obj.HighOrderOptimize, obj.OptimizeNetgen = way
                bad = b
                _last[key] = (_print(obj.FemMesh), b)
            if not bad:
                break
    mark(obj, bad)
    (FreeCAD.Console.PrintWarning if bad else FreeCAD.Console.PrintMessage)(summary(obj) + "\n")


def install():
    """包住：新建网格对象、读回网格、划网格面板的日志；装过就不再装。"""
    try:
        import ObjectsFem
        from femmesh import gmshtools
    except Exception:
        return False
    if getattr(gmshtools.GmshTools, "_wq_check", False):
        return True
    pref = FreeCAD.ParamGet(GMSH)
    if "NumOfThreads" not in pref.GetInts():
        pref.SetInt("NumOfThreads", 1)
    make = ObjectsFem.makeMeshGmsh

    def makeMeshGmsh(doc, name="MeshGmsh"):
        obj = make(doc, name)
        obj.HighOrderOptimize, obj.OptimizeNetgen = ORDER[0]
        return obj

    ObjectsFem.makeMeshGmsh = makeMeshGmsh
    read = gmshtools.GmshTools.update_properties

    def update_properties(self):
        read(self)
        try:
            after_mesh(self)
        except Exception as e:                        # 检查出错不许挡住划网格
            FreeCAD.Console.PrintWarning("WenQuest mesh check: {}\n".format(e))

    gmshtools.GmshTools.update_properties = update_properties
    end = gmshtools.GmshTools._process_finished

    def _process_finished(self, code, status):
        """gmsh 因为“优化没达标”报错退出时，网格已经写好：照样读进来，由上面的检查决定要不要重划。"""
        self._wq_read = False
        f, g = self.temp_file_mesh, self.temp_file_geo
        if code != 0 and status == type(status).NormalExit and self.order == "2" and os.path.isfile(f) and os.path.getmtime(f) >= os.path.getmtime(g):
            try:
                self.update_properties()
                self._wq_read = self.mesh_obj.FemMesh.VolumeCount > 0
                return
            except Exception as e:
                FreeCAD.Console.PrintWarning("WenQuest mesh check: {}\n".format(e))
        end(self, code, status)

    gmshtools.GmshTools._process_finished = _process_finished
    gmshtools.GmshTools._wq_check = True
    if FreeCAD.GuiUp:
        from femtaskpanels import task_mesh_gmsh

        P = task_mesh_gmsh._TaskPanel
        done = P.process_finished

        def process_finished(self, code, status):
            if getattr(self.tool, "_wq_read", False):
                code = 0
            done(self, code, status)
            try:
                if code == 0:
                    from PySide import QtGui

                    text = summary(self.obj)
                    if text:
                        self.write_log(text + "\n", QtGui.QColor("#c00000" if check(self.obj) else "#107010"))
            except Exception as e:
                FreeCAD.Console.PrintWarning("WenQuest mesh check: {}\n".format(e))

        P.process_finished = process_finished
    return True
