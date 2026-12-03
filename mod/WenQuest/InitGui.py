# 问渠 CAD 界面统一层入口（docs/细则-对标SW-1.md）。
# FreeCAD 用 exec 在一个函数的局部作用域里执行本文件，这里定义的函数看不见这里定义的类，
# 所以本文件只调一句，全部内容放在 wenquest/workbench.py（普通模块）。
import wenquest.workbench

wenquest.workbench.setup()
