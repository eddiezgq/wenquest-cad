"""英文界面里报错不带中文（细则-智能尺寸与英文界面 第二节）：不要 FreeCAD。"""

import ast
import copy
import os
import re

import pytest
import yaml

from wenquest import families as F
from wenquest import i18n

HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..", "wenquest")
CJK = re.compile("[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
ETT = os.path.join(HERE, "data", "enterprise_demo", "DEMO-ETT")
STEP = os.path.join(HERE, "data", "enterprise_demo_step", "DEMO-STEP")


def _sources():
    for d, _, fs in os.walk(ROOT):
        for f in fs:
            if f.endswith(".py"):
                yield os.path.join(d, f)


def test_every_message_has_an_english_version():
    """raise 和报告视图里的中文都要写成 tr(中文, 英文)；英文那一句里没有中文"""
    bad = []
    for path in _sources():
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        paired = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) in ("tr", "T", "PdmError") \
                    and len(n.args) == 2:                    # 第一个是中文；第二个（英文）里有中文照样算错
                paired |= {id(m) for m in ast.walk(n.args[0])}
        for n in ast.walk(tree):
            if isinstance(n, ast.Raise) and n.exc is not None:
                top = n.exc
            elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") in ("PrintMessage", "PrintWarning", "PrintError"):
                top = n
            else:
                continue
            bad += ["{}:{} {}".format(os.path.relpath(path, ROOT), m.lineno, m.value[:40]) for m in ast.walk(top)
                    if isinstance(m, ast.Constant) and isinstance(m.value, str) and CJK.search(m.value) and id(m) not in paired]
    assert not bad, "\n".join(bad)


@pytest.fixture
def english(monkeypatch):
    monkeypatch.setattr(i18n, "_forced", "en")


def _load(folder):
    with open(os.path.join(folder, "family.yaml"), encoding="utf-8") as f:
        meta = yaml.safe_load(f)
    path = os.path.join(folder, "sizes.csv")
    text = ""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
    return meta, text


@pytest.mark.parametrize("change", [
    lambda m, t: (m.pop("generator"), t)[1],
    lambda m, t: (m.update(generator="nope"), t)[1],
    lambda m, t: (m["params"].pop("bevel_deg"), t)[1],
    lambda m, t: (m["params"]["connector"].pop("cone_len_mm"), t)[1],
    lambda m, t: (m["params"].update(eye_die=[[9.0, 7.5]]), t)[1],
    lambda m, t: (m["params"].update(line_length_mm=[[8.0, 150]]), t)[1],
    lambda m, t: t.replace("cuff_vol_ml", "other"),
    lambda m, t: t.replace("8.0,8.0,10.8,320,25", "8.0,8.0,10.8,320,"),
    lambda m, t: t.replace("8.0,8.0,10.8,320,25", "8.0,8.0,10.8,320,x"),
    lambda m, t: t.replace("4.0,4.0,5.6", "4.0,6.0,5.6"),
    lambda m, t: t.split("\n")[0] + "\n",
])
def test_table_errors_in_english(english, change):
    meta, text = _load(ETT)
    text = change(meta, text)
    with pytest.raises(F.FamilyError) as e:
        F.parse(ETT, meta, text)
    assert not CJK.search(str(e.value)), str(e.value)


@pytest.mark.parametrize("change", [
    lambda m: m.pop("items"),
    lambda m: m["items"].__setitem__(0, "x"),
    lambda m: m["items"][0].pop("key"),
    lambda m: m["items"][0].pop("name"),
    lambda m: m["items"][1].update(key="cup"),
    lambda m: m["items"][0].update(kind="tool"),
    lambda m: m["items"][0].pop("files"),
    lambda m: m["items"][0]["files"][0].pop("file"),
    lambda m: m["items"][0]["files"][0].update(file="parts/no_such.step"),
    lambda m: m["items"][1]["fits"][0].update(pair="Cup-Nothing"),
])
def test_step_list_errors_in_english(english, change):
    m = copy.deepcopy(_load(STEP)[0])
    change(m)
    with pytest.raises(F.FamilyError) as e:
        F.parse(STEP, m, None)
    assert not CJK.search(str(e.value)), str(e.value)
