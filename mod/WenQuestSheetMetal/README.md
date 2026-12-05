# 问渠钣金扩展（WenQuest SheetMetal extension）

问渠 CAD 给 FreeCAD 钣金插件（SheetMetal，shaise 等，`addons.txt` 里固定版本）加的东西：转折、折弯扣除 / 折弯余量换算、折弯表、平板型式进工程图、成形工具库（对标 SolidWorks 第五轮，`docs/细则-对标SW-5.md`）。

**许可证：GPL-2.0-or-later（全文见 LICENSE）。** 钣金插件里有文件按 GPL-2.0-or-later 发布，本扩展直接调用它们，所以本扩展整体按 GPL-2.0-or-later 开源（2026-12-04 Eddie 定）。问渠 CAD 的其他部分不调用这里的代码，只按命令名使用这里注册的命令。

Copyright (C) 2026 WenQuest

This program is free software; you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation; either version 2 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.
