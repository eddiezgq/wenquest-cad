"""FreeCAD 接口在各版之间的差别，集中放在这里（细则-升级FreeCAD26.3，切主线第 5 条）。

26.3 标了“27.2 要取消”的旧写法，换成 1.1.4 和 26.3 都有的写法。圆弧的 Center 直接改写成 Location，不用这里的函数。

FreeCAD 在函数里才导入：不带 FreeCAD 的纯 Python 测试也能导入用到这里的模块。"""

import contextlib


@contextlib.contextmanager
def scratch_doc(name):
    """临时开一个看不见的文件读点东西，用完关掉，把用户的当前文件、选中的东西还回去。
    关掉当前文件时 FreeCAD 把“当前文件”清空，不会自己换回来：命令区按钮全变灰，点视图也救不回来；换当前文件时选择也会清掉
    （12-31：启动 1.5 秒后写沉孔表时就是这样，双击文件启动的人正好撞上）。"""
    import FreeCAD

    prev = FreeCAD.ActiveDocument.Name if FreeCAD.ActiveDocument else None
    picked = []
    if FreeCAD.GuiUp:
        import FreeCADGui as Gui

        picked = [(s.DocumentName, s.ObjectName, sub) for s in Gui.Selection.getSelectionEx("*", 0) for sub in (s.SubElementNames or ("",))]
    doc = FreeCAD.newDocument(name, hidden=True, temp=True)
    try:
        yield doc
    finally:
        FreeCAD.closeDocument(doc.Name)
        if prev and prev in FreeCAD.listDocuments():
            FreeCAD.setActiveDocument(prev)
        if picked and not Gui.Selection.hasSelection():
            for d, o, sub in picked:
                if d in FreeCAD.listDocuments() and FreeCAD.getDocument(d).getObject(o) is not None:
                    Gui.Selection.addSelection(d, o, sub)


def is_geo(o):
    """有自己位置的对象（草图、零件、体、装配）。链接（App::Link）不算，和原来 hasattr(o, "getGlobalPlacement") 一样。"""
    return o is not None and hasattr(o, "isDerivedFrom") and o.isDerivedFrom("App::GeoFeature")


def global_placement(o):
    """对象在文件里的总位置：自己的位置，一层层乘上所在的体、零件、装配。原来的 o.getGlobalPlacement() 就是这样算的。"""
    import FreeCAD

    pl = FreeCAD.Placement(o.Placement)
    seen = {o.Name}
    g = o.getParentGeoFeatureGroup()
    while g is not None and g.Name not in seen:
        seen.add(g.Name)
        if hasattr(g, "Placement"):
            pl = g.Placement.multiply(pl)
        g = g.getParentGeoFeatureGroup()
    return pl


def view_message(text):
    """让当前窗口执行一个视图命令（ViewFit、ViewSelection）。没有窗口就不做。"""
    import FreeCADGui as Gui

    doc = Gui.activeDocument()
    view = doc.activeView() if doc else None
    if view is not None and hasattr(view, "sendMessage"):
        view.sendMessage(text)
