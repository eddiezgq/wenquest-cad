"""自动跟版：把一套补丁逐个试打到新版 FreeCAD 源码上（细则-升级FreeCAD26.3 第 6 步）。

    python upstream_try.py <源码目录> <补丁目录（有 series.txt）> <结果.json>

只认精确匹配（git apply，不用模糊匹配、不用三方合并）：12-29 用模糊匹配试打，31 号“打上了”，其实贴到了文件末尾，那个文件一用就报错。
打不上的记下原因，跳过它接着打后面的。每打上一个就把它改过的 Python 文件编译一遍，编译不过也算没打上、退回去。
位置挪了很多行的单独列出来，要人看一眼。打完后源码目录里留着打上的那些（已 git add），可以直接拿去编译。"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

FAR = 300      # 挪动超过这么多行，提醒人看


def git(src, *a):
    return subprocess.run(["git", "-C", str(src), *a], capture_output=True, text=True, errors="replace", check=False)


def _bad_python(src, patch: Path) -> str:
    for f in re.findall(r"^\+\+\+ b/(\S+\.py)\s*$", patch.read_text(encoding="utf-8", errors="replace"), re.MULTILINE):
        p = Path(src) / f
        if p.exists():
            try:
                compile(p.read_text(encoding="utf-8"), f, "exec")
            except SyntaxError as e:
                return f"{f} 第 {e.lineno} 行语法错误：{e.msg}"
    return ""


def _reason(err: str) -> str:
    """git apply 的报错里，哪些文件、哪一段对不上"""
    lines = [x[7:] for x in err.splitlines() if x.startswith("error: ") and "while searching for" not in x]
    return "；".join(dict.fromkeys(lines))[:400] or err.strip()[-400:]


def try_series(src, patches) -> list[dict]:
    out = []
    for line in (Path(patches) / "series.txt").read_text(encoding="utf-8").splitlines():
        name, _, desc = line.partition("\t")
        if not name.strip():
            continue
        f = (Path(patches) / name).resolve()
        r = {"patch": name, "desc": desc.strip(), "ok": False, "why": "", "far": 0}
        if git(src, "apply", "--index", "--check", "--reverse", "--whitespace=nowarn", str(f)).returncode == 0:
            r.update(ok=True, why="新版里已经有了，不用打")
            out.append(r)
            continue
        a = git(src, "apply", "--index", "--verbose", "--whitespace=nowarn", str(f))
        if a.returncode:
            r["why"] = _reason(a.stderr)
        else:
            r["far"] = max([abs(int(x)) for x in re.findall(r"\(offset (-?\d+) lines?\)", a.stderr)] or [0])
            r["why"] = _bad_python(src, f)
            r["ok"] = not r["why"]
            if r["why"]:
                git(src, "apply", "--index", "--reverse", "--whitespace=nowarn", str(f))
        out.append(r)
    return out


def report(tag: str, rows: list[dict]) -> str:
    bad = [r for r in rows if not r["ok"]]
    have = [r for r in rows if r["ok"] and r["why"]]
    far = [r for r in rows if r["ok"] and r["far"] > FAR]
    t = [f"# FreeCAD {tag} 试打补丁", "",
         f"共 {len(rows)} 个：打上 {len(rows) - len(bad) - len(have)} 个，新版已有 {len(have)} 个，**要移植 {len(bad)} 个**。", ""]
    if bad:
        t += ["## 要移植的", "", "| 补丁 | 干什么用 | 为什么打不上 |", "| --- | --- | --- |"]
        t += ["| {} | {} | {} |".format(r["patch"], r["desc"].replace("|", "／"), r["why"].replace("|", "／").replace("\n", " ")) for r in bad] + [""]
    for title, rs in (("新版已有、可以去掉的（去掉前先跑它的测试）", have), (f"打上了，但位置挪了 {FAR} 行以上，要看一眼", far)):
        if rs:
            t += [f"## {title}", ""] + [f"- {r['patch']}（{r['desc']}）" + (f"：挪了 {r['far']} 行" if r["far"] > FAR else "") for r in rs] + [""]
    return "\n".join(t)


if __name__ == "__main__":
    rows = try_series(sys.argv[1], sys.argv[2])
    Path(sys.argv[3]).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print("打上" if r["ok"] else "没打上", r["patch"], r["why"], f"挪了 {r['far']} 行" if r["far"] else "")
