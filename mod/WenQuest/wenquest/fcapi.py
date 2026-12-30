"""FreeCAD 接口在各版之间的差别，集中放在这里（细则-升级FreeCAD26.3，切主线第 5 条）。

26.3 标了“27.2 要取消”的旧写法，换成 1.1.4 和 26.3 都有的写法。圆弧的 Center 直接改写成 Location，不用这里的函数。

FreeCAD 在函数里才导入：不带 FreeCAD 的纯 Python 测试也能导入用到这里的模块。"""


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
