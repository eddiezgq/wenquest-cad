"""插入零件时，装配树里用零件的真名（细则-对标SW-30 卡点 30）。

FreeCAD 拿零件对象的标签当名字：自己画的都叫 Body、Body001（轴向导做的叫“轴”），STEP 进来的叫 “Open CASCADE STEP translator 7.8 1”。
改成：标签是这类通用名时，用零件文件的名字；同一个零件插第二次起加 “-2”“-3”（SolidWorks 的写法）。起过名字的照旧。"""

import os
import re

GENERIC = re.compile(r"^(Body|Part|Solid|Shape|Compound|实体|零件|零件体|主体|轴|Shaft)\s*\d*$|Open CASCADE|STEP translator|^=>|^NONE$", re.I)


def real_name(obj):
    """给人看的零件名。"""
    if obj.Label.strip() and not GENERIC.search(obj.Label.strip()):
        return obj.Label
    d = obj.Document
    return os.path.splitext(os.path.basename(d.FileName))[0] if d.FileName else d.Label


def rename(link, target):
    """给刚插入的实例起名。标签本来就是真名的不动。"""
    name = real_name(target)
    if name == target.Label:
        return link.Label
    used = {o.Label for o in link.Document.Objects if o is not link}
    n, want = 1, name
    while want in used:
        n += 1
        want = "{}-{}".format(name, n)
    link.Label = want
    return want


def install():
    try:
        import CommandInsertLink as C
    except Exception:
        return False
    P = C.TaskAssemblyInsertLink
    if getattr(P, "_wq_names", False):
        return True
    old = P.onItemClicked

    def onItemClicked(self, item):
        n = len(self.insertionStack)
        old(self, item)
        for d in self.insertionStack[n:]:
            o = d.get("addedObject")
            t = getattr(o, "LinkedObject", None)
            if t is not None:
                rename(o, t)

    P.onItemClicked = onItemClicked
    P._wq_names = True
    return True
