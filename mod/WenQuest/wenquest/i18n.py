"""中英两套文字：跟着 FreeCAD 界面语言走（特色 T8）。

不用 .ts/.qm：本模块的文字都成对写在代码里（tr("中文", "English")），切换语言后重建界面即可。
"""

_forced = None


def force(lang):
    """测试用：强制 "zh" 或 "en"；None 恢复跟随界面语言。"""
    global _forced
    _forced = lang


def lang():
    if _forced:
        return _forced
    try:
        import FreeCADGui

        loc = FreeCADGui.getLocale() or ""
    except Exception:
        loc = ""
    if not loc or loc == "C":
        try:
            import FreeCAD

            loc = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/General").GetString("Language")
        except Exception:
            loc = ""
    return "zh" if loc.lower().startswith(("zh", "chinese")) else "en"


def tr(zh, en):
    return zh if lang() == "zh" else en
