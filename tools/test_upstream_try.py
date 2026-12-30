"""upstream_try.py 的测试：抓得住“打不上”和“贴错地方”两种情况；流水线每次先跑它。"""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import upstream_try as U

OLD = "import os\n\n\ndef a():\n    x = 1\n    return x\n\n\ndef b():\n    y = 2\n    return y\n"


def _git(d, *a):
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """旧版上做好三个补丁，返回 make(新版内容) → 试打结果"""
    d, P = tmp_path / "src", tmp_path / "p"
    d.mkdir()
    P.mkdir()
    _git(d, "init", "-q")
    (d / "m.py").write_text(OLD)
    _git(d, "add", "-A")
    _git(d, "commit", "-qm", "old")
    for n, (x, y) in {"1": ("x = 1", "x = 10"), "2": ("y = 2", "y = 20")}.items():
        (d / "m.py").write_text(OLD.replace(x, y))
        (P / f"{n}.patch").write_bytes(subprocess.run(["git", "-C", str(d), "diff", "-U1"], capture_output=True, check=True).stdout)
        _git(d, "checkout", "-q", "--", "m.py")
    (P / "series.txt").write_text("1.patch\t改 x\n2.patch\t改 y\n", encoding="utf-8")

    def make(new):
        (d / "m.py").write_text(new)
        _git(d, "add", "-A")
        _git(d, "commit", "-qm", "new", "--allow-empty")
        return {r["patch"]: r for r in U.try_series(d, P)}, d

    return make


def test_all_apply(repo):
    r, d = repo(OLD)
    assert all(x["ok"] and not x["why"] for x in r.values())
    assert "x = 10" in (d / "m.py").read_text() and "y = 20" in (d / "m.py").read_text()


def test_changed_line_is_reported_and_the_rest_goes_on(repo):
    r, _ = repo(OLD.replace("x = 1", "x = 1.5"))
    assert not r["1.patch"]["ok"] and "m.py" in r["1.patch"]["why"] and r["2.patch"]["ok"]
    t = U.report("99.1", list(r.values()))
    assert "要移植 1 个" in t and "1.patch" in t and "改 x" in t


def test_already_upstream(repo):
    r, _ = repo(OLD.replace("x = 1", "x = 10"))
    assert r["1.patch"]["ok"] and "已经有了" in r["1.patch"]["why"]


def test_no_fuzzy_match(repo):
    """上下文变了：patch 命令的模糊匹配会硬贴，这里必须报打不上"""
    r, d = repo(OLD.replace("def a():\n", "def a(k):\n"))
    assert not r["1.patch"]["ok"] and "x = 10" not in (d / "m.py").read_text()


def test_pasted_in_the_wrong_place_is_caught(repo):
    """补丁精确打上了，但新版里那几行搬进了别的结构，打完语法不对：要退回并报出来"""
    new = 'S = """\n' + OLD + '"""\n'
    r, d = repo(new)
    assert r["1.patch"]["ok"]                     # 字符串里改一个数，语法没坏
    P = d.parent / "p"
    (P / "1.patch").write_text((P / "1.patch").read_text().replace("+    x = 10", '+    x = """'))
    subprocess.run(["git", "-C", str(d), "reset", "-q", "--hard"], check=True)
    r = {x["patch"]: x for x in U.try_series(d, P)}
    assert not r["1.patch"]["ok"] and "语法错误" in r["1.patch"]["why"] and (d / "m.py").read_text().count("x = 1\n") == 1
    assert r["2.patch"]["ok"]


def test_far_move_is_listed(repo):
    r, _ = repo("# 新加的说明\n" * 500 + OLD)
    assert r["1.patch"]["ok"] and r["1.patch"]["far"] == 500 and "要看一眼" in U.report("99.1", list(r.values()))
