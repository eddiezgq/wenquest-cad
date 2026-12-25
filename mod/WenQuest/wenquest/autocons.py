"""画线时自动加的约束，和后来人加的约束重复时，自动让路（细则-对标SW-30 卡点 29）。

画一条大致水平的线，FreeCAD 自动加“水平”；再加“两端对 Y 轴对称”，水平就多余了，草图报“过定义”，得自己去约束列表里找出来删。
这里记住哪些约束是画线时自动加的：人新加一个约束以后草图过定义，就试着删掉一个自动的，过定义消失才算数，状态栏说一句。
人自己加的约束、尺寸一概不删；删哪个都没用时原样不动，照旧报过定义。"""

import FreeCAD as App

GEOMETRIC = {"Horizontal", "Vertical", "Parallel", "Perpendicular", "Tangent", "PointOnObject", "Equal", "Symmetric", "Coincident"}
NAMES = {"Horizontal": ("水平", "horizontal"), "Vertical": ("竖直", "vertical"), "Parallel": ("平行", "parallel"),
         "Perpendicular": ("垂直", "perpendicular"), "Tangent": ("相切", "tangent"), "PointOnObject": ("点在线上", "point on object"),
         "Equal": ("相等", "equal"), "Symmetric": ("对称", "symmetric"), "Coincident": ("重合", "coincident")}

_auto = {}      # (文档, 草图) → {约束的写法}
_seen = {}      # (文档, 草图) → [几何数, 约束数, 事务号, 事务开始时的几何数]
_st = {"obs": None, "timer": None, "todo": None, "busy": False}


def sig(c):
    return (c.Type, c.First, c.FirstPos, c.Second, c.SecondPos, c.Third, c.ThirdPos)


def _key(sk):
    return (sk.Document.Name, sk.Name)


def over(sk):
    """过定义了没有。返回多余、冲突的约束序号（从 0 起）。"""
    return sorted({abs(i) - 1 for n in ("RedundantConstraints", "ConflictingConstraints", "PartiallyRedundantConstraints") for i in getattr(sk, n)})


def _editing():
    import FreeCADGui as Gui

    d = Gui.ActiveDocument
    v = d.getInEdit() if d else None
    o = getattr(v, "Object", None)
    return o if o is not None and o.TypeId == "Sketcher::SketchObject" else None


class _Observer:
    def slotChangedObject(self, o, prop):
        if prop not in ("Geometry", "Constraints") or _st["busy"] or o.TypeId != "Sketcher::SketchObject":
            return
        try:
            note(o)
        except Exception as e:
            App.Console.PrintWarning("WenQuest autocons: {}\n".format(e))


def note(sk):
    """草图变了：新来的约束是画线带来的，还是人加的。"""
    k, g, n = _key(sk), sk.GeometryCount, sk.ConstraintCount
    t = App.getActiveTransaction() or ("", 0)
    if k not in _seen:
        _seen[k] = [0 if t[1] else g, 0 if t[1] else n, t[1], 0 if t[1] else g]
    s = _seen[k]
    if t[1] != s[2]:
        s[2], s[3] = t[1], s[0]
    if g < s[0]:
        _auto.pop(k, None)                              # 删过线，编号全变了，认不出来就不认
    drawn = bool(t[1]) and (g > s[3] or "auto-constraint" in t[0].lower())
    if n > s[1]:
        if drawn:
            _auto.setdefault(k, set()).update(sig(c) for c in sk.Constraints[s[1]:] if c.Type in GEOMETRIC)
        else:
            _st["todo"] = k
    s[0], s[1] = g, n


def relax(sk):
    """过定义时删掉一个自动加的约束。返回删掉的那个（类型名），没有可删的返回 None。"""
    bad = over(sk)
    autos = _auto.get(_key(sk))
    if not bad or not autos:
        return None
    cs = sk.Constraints
    cand = [i for i, c in enumerate(cs) if sig(c) in autos and i != len(cs) - 1]    # 最后一个是人刚加的
    last = {cs[-1].First, cs[-1].Second, cs[-1].Third}
    cand.sort(key=lambda i: (i not in bad, cs[i].First not in last, -i))
    from .i18n import tr

    _st["busy"] = True
    try:
        for i in cand[:12]:
            typ = cs[i].Type
            sk.Document.openTransaction(tr("去掉多余的自动约束", "Remove a redundant automatic constraint"))
            sk.delConstraint(i)
            if sk.solve() == 0 and not over(sk):
                sk.Document.commitTransaction()
                autos.discard(sig(cs[i]))
                _seen[_key(sk)][1] = sk.ConstraintCount
                return typ
            sk.Document.abortTransaction()
            sk.solve()
        return None
    finally:
        _st["busy"] = False


def _tick():
    k = _st["todo"]
    if k is None or App.getActiveTransaction():
        return
    _st["todo"] = None
    sk = _editing()
    if sk is None or _key(sk) != k:
        return
    typ = relax(sk)
    if typ:
        import FreeCADGui as Gui

        from .i18n import tr

        zh, en = NAMES.get(typ, (typ, typ))
        Gui.getMainWindow().statusBar().showMessage(
            tr("画线时自动加的“{}”约束和刚加的重复，已去掉".format(zh), "Removed the automatic '{}' constraint: the one you just added already implies it".format(en)), 8000)


def install():
    from PySide import QtCore

    import FreeCADGui as Gui

    if _st["obs"] is None:
        _st["obs"] = _Observer()
        App.addDocumentObserver(_st["obs"])
        _st["timer"] = t = QtCore.QTimer(Gui.getMainWindow())
        t.setInterval(200)
        t.timeout.connect(_tick)
        t.start()
