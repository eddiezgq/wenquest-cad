"""“加工”页（细则-对标SW-29 第 5 步，甲类卡点 60）。

问渠CAM 的加工树（选零件建作业 → 起草工序 → 计算仿真 → 出程序）随 AI 工作台装在问渠 CAD 里，但它的命令只在单独的问渠CAM 版里登记，
问渠 CAD 的用户点不到，只有“数控编程”那个手填各段尺寸的窗口。这里把已有的命令登记上，由命令区“加工”页显示；加工功能本身不改。
"""

import FreeCAD
import FreeCADGui


def register():
    """登记过或没带 AI 工作台就什么也不做。返回能不能用。"""
    if "FAP_CamJob" in FreeCADGui.listCommands():
        return True
    try:
        from freecad_addon.gui import cam_brand, cam_library, cam_tree_panels
    except ImportError:
        return False
    try:
        cam_tree_panels.register()
        cam_library.register()
        FreeCADGui.addCommand("FAP_CamCheck", cam_brand.CamCheckCommand())
    except Exception as e:                            # 加工页接不上不许挡住问渠启动
        FreeCAD.Console.PrintWarning("WenQuest: machining commands not registered: {}\n".format(e))
        return False
    return True
