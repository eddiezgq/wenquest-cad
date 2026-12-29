"""有限元网格：划完逐个单元查好坏，坏的当场修（细则-对标SW-30 第一批，卡点 75）。

二阶单元的中间节点要贴到圆弧上，圆角碰到平面的尖角、网格相对圆弧偏粗时，常把单元拧翻：雅可比（单元形状的扭曲程度）≤ 0，
那附近的应力是假的。FreeCAD 不查也不修。改成：
- 划完逐个单元算雅可比；坏单元的中间节点拉回直边（两端点的中点），直边单元不会翻；反复到没有坏的为止。
  只动坏单元的那几条边，那里的圆弧用直线段代替，偏差只有弦高那么大；
- 修不好的（四个角点本身就错）：写明个数、位置，三维里标红球，提示附近的应力不可信。不拦求解；
- 新建的 Gmsh 网格缺省打开 Netgen 优化；线程数没人设过时用 1，同一个零件每次划出来一样。
gmsh 自己的曲边优化（HighOrderOptimize）不用作缺省：网格相对圆弧偏粗时它算不完（上轴 6 mm 网格 5 分钟不停），
修不好时还报错退出，FreeCAD 就把整张网格丢了。用户自己选了照他选的，报错退出时已写好的网格照样读进来。
"""

import os

import FreeCAD

from .i18n import tr

RATIO = 0.02                                          # 一个单元里最小 / 最大雅可比低于它就算坏的（正常网格 ≥ 0.1）
PASSES = 10
EDGES = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]      # 二阶四面体第 5～10 个节点各在哪条边上
MARK = "WQBadElements"
GMSH = "User parameter:BaseApp/Preferences/Mod/Fem/Gmsh"
_last = {}                                            # (文档, 网格对象) → (指纹, bad 的结果)


def _arrays(fm):
    """四面体网格 → (节点号, 坐标, {每个单元的节点数: (单元号, 节点下标)})。"""
    import numpy as np

    groups = {}
    for i in fm.Volumes:
        n = fm.getElementNodes(i)
        if len(n) in (4, 10):
            groups.setdefault(len(n), []).append((i, n))
    nodes = fm.Nodes
    ids = np.array(sorted(nodes))
    xyz = np.array([(nodes[k].x, nodes[k].y, nodes[k].z) for k in ids.tolist()])
    return ids, xyz, {c: (np.array([r[0] for r in rows]), np.searchsorted(ids, np.array([r[1] for r in rows]))) for c, rows in groups.items()}


def _ratios(xyz, el):
    """每个单元里最小 / 最大雅可比（四个角点加 CalculiX 的四个积分点）。直边单元是 1，≤ 0 是翻过去的。"""
    import numpy as np

    count = el.shape[1]
    c = xyz[el]
    grad = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    flat = np.linalg.det(np.einsum("nai,aj->nij", c[:, :4], grad))
    way = -1.0 if np.median(flat) < 0 else 1.0        # 节点编号方向相反的网格格式
    if count == 4:
        return np.where(flat * way > 0, 1.0, -1.0)
    big, small = 0.5854101966249685, 0.1381966011250105
    pts = [tuple(float(i == k) for i in range(4)) for k in range(4)]
    pts += [tuple(big if i == k else small for i in range(4)) for k in range(4)]
    dets = []
    for p in pts:
        d = np.zeros((count, 3))
        for i in range(4):
            d[i] = (4 * p[i] - 1) * grad[i]
        for m, (i, j) in enumerate(EDGES):
            d[4 + m] = 4 * (p[i] * grad[j] + p[j] * grad[i])
        dets.append(np.linalg.det(np.einsum("nai,aj->nij", c, d)) * way)
    det = np.array(dets)
    ratio = det.min(0) / np.maximum(det.max(0), 1e-300)
    ratio[det.max(0) <= 0] = -1.0
    return ratio


def bad_elements(fm):
    """四面体（4 / 10 节点）里的坏单元：[(单元号, 最小 / 最大雅可比, (x, y, z) 中心, 边长)]，最坏的在前。"""
    import numpy as np

    _ids, xyz, groups = _arrays(fm)
    out = []
    for no, el in groups.values():
        r = _ratios(xyz, el)
        for k in np.nonzero(r < RATIO)[0].tolist():
            q = xyz[el[k][:4]]
            out.append((int(no[k]), float(r[k]), tuple(q.mean(0).tolist()), float(np.linalg.norm(q[1:] - q[0], axis=1).max())))
    return sorted(out, key=lambda r: r[1])


def straighten(fm):
    """把坏单元的中间节点拉回直边，拉完旁边的单元变坏就接着拉。返回 ({节点号: (x, y, z)}, 最大移动距离 mm)。"""
    import numpy as np

    ids, xyz, groups = _arrays(fm)
    if 10 not in groups:
        return {}, 0.0
    el = groups[10][1]
    old = xyz.copy()
    for _i in range(PASSES):
        bad = el[_ratios(xyz, el) < RATIO]
        if not len(bad):
            break
        was = xyz.copy()
        for m, (i, j) in enumerate(EDGES):
            xyz[bad[:, 4 + m]] = (xyz[bad[:, i]] + xyz[bad[:, j]]) / 2
        if np.abs(xyz - was).max() < 1e-12:
            break
    gone = np.linalg.norm(xyz - old, axis=1)
    moved = np.nonzero(gone > 1e-12)[0]
    return {int(ids[k]): tuple(xyz[k].tolist()) for k in moved.tolist()}, float(gone.max())


def rewrite(path, moved):
    """改网格文件里这几个节点的坐标，返回改了几个。1.1.4 的中转文件是 .unv，26.3 是 .vtk。"""
    return (rewrite_vtk if path.lower().endswith(".vtk") else rewrite_unv)(path, moved)


def rewrite_vtk(path, moved):
    """文字格式的 .vtk：POINTS 后面第 k 行就是第 k 号节点（26.3 实测逐点吻合）。"""
    with open(path, encoding="latin-1") as f:
        lines = f.read().split("\n")
    i = next(k for k, x in enumerate(lines) if x.startswith("POINTS "))
    count = int(lines[i].split()[1])
    n = 0
    for no, p in moved.items():
        if 1 <= no <= count and len(lines[i + no].split()) == 3:
            lines[i + no] = " ".join("%.16g" % v for v in p)
            n += 1
    with open(path, "w", encoding="latin-1", newline="\n") as f:
        f.write("\n".join(lines))
    return n


def rewrite_unv(path, moved):
    """改 .unv 网格文件里这几个节点的坐标（2411 段：一行节点号，一行坐标）。返回改了几个。"""
    with open(path, encoding="latin-1") as f:
        lines = f.read().split("\n")
    i = next(k for k, x in enumerate(lines) if x.strip() == "2411" and lines[k - 1].strip() == "-1") + 1
    n = 0
    while lines[i].strip() != "-1":
        no = int(lines[i].split()[0])
        if no in moved:
            lines[i + 1] = "".join("%25.16E" % v for v in moved[no]).replace("E", "D")
            n += 1
        i += 2
    with open(path, "w", encoding="latin-1", newline="\n") as f:
        f.write("\n".join(lines))
    return n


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


def _mesh_of(tool):
    """划网格工具手里的网格对象：1.1.4 叫 mesh_obj，26.3 叫 obj。"""
    return tool.mesh_obj if hasattr(tool, "mesh_obj") else tool.obj


def after_mesh(tool):
    """划完一次后：查，坏单元拉直，标记，写一行话。"""
    obj = _mesh_of(tool)
    key = (obj.Document.Name, obj.Name)
    _last.pop(key, None)                              # 刚划的一定重查
    if not obj.FemMesh.VolumeCount:
        mark(obj, [])
        return
    bad = check(obj)
    if bad:
        moved, far = straighten(obj.FemMesh)
        if moved and rewrite(tool.temp_file_mesh, moved) == len(moved):
            type(tool)._wq_read_back(tool)            # FreeCAD 自己的读回（连网格组一起），两版做法不同
            _last.pop(key, None)
            left = check(obj)
            FreeCAD.Console.PrintMessage(tr("网格里有 {} 个坏单元：{} 个中间节点拉回直边（最多移动 {:.3g} mm），还剩 {} 个\n",
                                            "{} bad elements: {} mid-side nodes moved to straight edges (at most {:.3g} mm), {} left\n").format(
                len(bad), len(moved), far, len(left)))
            bad = left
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
        obj.OptimizeNetgen = True
        return obj

    ObjectsFem.makeMeshGmsh = makeMeshGmsh
    read = gmshtools.GmshTools.update_properties

    def update_properties(self):
        read(self)
        try:
            after_mesh(self)
        except Exception as e:                        # 检查出错不许挡住划网格
            FreeCAD.Console.PrintWarning("WenQuest mesh check: {}\n".format(e))

    gmshtools.GmshTools._wq_read_back = read
    gmshtools.GmshTools.update_properties = update_properties
    end = gmshtools.GmshTools._process_finished

    def _process_finished(self, code, status):
        """gmsh 因为“优化没达标”报错退出时，网格已经写好：照样读进来，由上面的检查修。"""
        self._wq_read = False
        f, g = self.temp_file_mesh, getattr(self, "temp_file_geo", None) or self.model_file      # 26.3 改名 model_file
        if code != 0 and status == type(status).NormalExit and self.order == "2" and os.path.isfile(f) and os.path.getmtime(f) >= os.path.getmtime(g):
            try:
                self.update_properties()
                self._wq_read = _mesh_of(self).FemMesh.VolumeCount > 0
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
