# SPDX-License-Identifier: GPL-2.0-or-later
# 问渠钣金扩展：注册命令（按命令名给问渠命令区用）。钣金插件不在就什么都不注册。
def _wq_sheetmetal_setup():
    try:
        import SheetMetalTools  # noqa: F401  # 钣金插件
    except ImportError:
        return
    from wqsheetmetal import commands

    commands.register()


_wq_sheetmetal_setup()
