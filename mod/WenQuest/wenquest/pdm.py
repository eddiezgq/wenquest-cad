"""PDM（细则-对标SW-10）：库、检入检出、版本与修订版、审批流程、数据卡、引用关系、搜索、历史。

这一层是纯 Python（不 import FreeCAD），界面在 pdmgui.py。

库就是一个文件夹（本机或共享盘），里面：
    pdm.yaml                      流程、角色、修订版规则（配置数据，公司之间不同的改这里）
    <任意子文件夹>/<文件>          工作文件：没检出时是最新版本、只读；检出的人在这里改
    .pdm/records/<id>.json        每个文件一条记录：路径、版本表（指纹）、状态、修订版、数据卡、引用
    .pdm/archive/<id>/v0001.<ext> 每个版本的副本
    .pdm/locks/<id>.lock          检出锁（独占创建，共享盘上也是原子的）：谁、哪台电脑、什么时候
    .pdm/history.log              历史，一行一条 JSON，只增不改；每条带上一条的指纹（链式）

不是安全系统：用户就是登录名（测试和服务器实测可用环境变量 WQ_PDM_USER 冒充另一个人），
有文件夹写权限的人绕过问渠直接改文件，问渠拦不住，“校验”能查出来。
"""

import contextlib
import datetime
import getpass
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import time
import uuid
import zipfile

META = ".pdm"
CONFIG = "pdm.yaml"
USER_ENV = "WQ_PDM_USER"

DEFAULT_CONFIG = """\
# 问渠 PDM 库配置（细则-对标SW-10）。公司之间不同的东西写在这里，不写进程序。
revision:
  first: A          # 第一次批准得到的修订版
  skip: [I, O]      # 跳过的字母（容易和 1、0 混）
roles:
  designer: ["*"]   # "*" = 所有人
  reviewer: ["*"]   # 审核者的登录名；"*" = 所有人
self_approve: false # 能不能批准自己最后检入的文件
states:
  wip: {zh: 编辑中, en: Work in progress, checkout: true}
  review: {zh: 待审核, en: In review}
  released: {zh: 已批准, en: Released, readonly: true}
initial: wip
transitions:
  submit: {zh: 提交审核, en: Submit for review, from: wip, to: review, roles: [designer]}
  approve: {zh: 批准, en: Approve, from: review, to: released, roles: [reviewer], revision: next}
  reject: {zh: 退回, en: Reject, from: review, to: wip, roles: [reviewer]}
  change: {zh: 变更, en: Change, from: released, to: wip, roles: [designer]}
"""


class PdmError(Exception):
    """PDM 拒绝做的事：中文、英文两种说法。"""

    def __init__(self, zh, en=None):
        super().__init__(zh)
        self.zh, self.en = zh, en or zh

    def text(self):
        try:
            from .i18n import tr

            return tr(self.zh, self.en)
        except Exception:
            return self.zh


class Locked(PdmError):
    def __init__(self, user, host=""):
        super().__init__("被 {} 检出".format(user) + ("（电脑 {}）".format(host) if host else ""),
                         "Checked out by {}".format(user) + (" (on {})".format(host) if host else ""))
        self.user = user


def current_user():
    return os.environ.get(USER_ENV) or getpass.getuser()


def python_exe():
    """能跑纯 Python 的解释器（FreeCAD 界面里 sys.executable 是 freecad.exe）：抢锁测试、两个用户的实测用。"""
    import sys

    exe = sys.executable
    if os.path.basename(exe).lower().startswith("python"):
        return exe
    cands = [os.path.join(sys.prefix, "python.exe"), os.path.join(sys.prefix, "bin", "python3"),
             os.path.join(os.path.dirname(exe), "python.exe"), os.path.join(os.path.dirname(exe), "python3")]
    try:
        import FreeCAD

        home = os.path.abspath(FreeCAD.getHomePath())
        cands += [os.path.join(os.path.dirname(home), "python.exe"), os.path.join(home, "bin", "python.exe"),
                  os.path.join(home, "bin", "python3")]
    except ImportError:
        pass
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


RACE_SCRIPT = r"""
import os, sys, time
sys.path.insert(0, sys.argv[1])
os.environ["WQ_PDM_USER"] = sys.argv[3]
from wenquest import pdm
v = pdm.Vault(sys.argv[2])
go = float(sys.argv[4])
while time.time() < go:
    pass
try:
    v.checkout(sys.argv[5]); print("WIN")
except pdm.Locked:
    print("LOST")
"""


def no_window():
    """Windows 上从界面程序起 python.exe 子进程：不弹控制台窗口（否则每个子进程开一个终端窗口，
    Eddie 电脑上这样起 20 个会卡住，12-07 实测）。"""
    import subprocess
    import sys

    if sys.platform == "win32":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


def race(vault_root, rel, n=20, rounds=10, delay=8.0):
    """n 个进程同时检出同一个文件，重复 rounds 次；返回每次赢的个数（应该全是 1）。"""
    import subprocess

    py = python_exe()
    if py is None:
        raise PdmError("找不到 python 解释器", "No python interpreter found")
    mod = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    v = Vault(vault_root)
    wins = []
    for _ in range(rounds):
        try:
            os.remove(v._lock_path(v.record(rel)))
        except FileNotFoundError:
            pass
        go = time.time() + delay
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        ps = [subprocess.Popen([py, "-c", RACE_SCRIPT, mod, v.root, "u{}".format(i), str(go), rel], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, **no_window())
              for i in range(n)]
        outs = []
        for p in ps:
            try:
                outs.append(p.communicate(timeout=120)[0].decode("utf-8", "replace").strip())
            except subprocess.TimeoutExpired:
                for q in ps:  # 不留下卡住的进程
                    if q.poll() is None:
                        q.kill()
                raise PdmError("抢锁测试有进程 2 分钟没结束", "Race helper timed out")
        if outs.count("WIN") + outs.count("LOST") != n:
            raise PdmError("抢锁测试有进程出错：{}".format(outs), "Race helper failed")
        wins.append(outs.count("WIN"))
    try:
        os.remove(v._lock_path(v.record(rel)))
    except FileNotFoundError:
        pass
    _set_readonly(v.abspath(rel), True)
    return wins


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _canon(d):
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# ---------- 修订版 ----------

def revision_letters(skip=("I", "O")):
    return [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in set(skip)]


def next_revision(rev, first="A", skip=("I", "O")):
    """None → first；A → B；H → J（跳过 I）；Z → AA；AZ → BA。"""
    letters = revision_letters(skip)
    if not rev:
        return first
    digits = [letters.index(c) for c in rev]
    i = len(digits) - 1
    while i >= 0:
        if digits[i] + 1 < len(letters):
            digits[i] += 1
            return "".join(letters[d] for d in digits)
        digits[i] = 0
        i -= 1
    return letters[0] + "".join(letters[d] for d in digits)


# ---------- 引用 ----------

XLINK = re.compile(r'<XLink\s+file="([^"]+)"')


def references(path):
    """FCStd 里指向别的文件的链接（App::Link / XLink），返回相对这个文件所在文件夹的路径（去重、排序）。"""
    if not path.lower().endswith(".fcstd"):
        return []
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("Document.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return []
    out = set()
    for f in XLINK.findall(xml):
        f = f.replace("\\", "/")
        if f and not f.startswith("/") and ":" not in f:
            out.add(f)
        elif f:
            out.add(f)  # 绝对路径：照记，解析时看在不在库里
    return sorted(out)


# ---------- 互斥 ----------

@contextlib.contextmanager
def _mutex(path, timeout=20.0, stale=60.0):
    """短时间的互斥（改记录、写历史时用）：独占创建一个文件，用完删掉；超过 stale 秒的当作死锁清掉。"""
    t0 = time.time()
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(path) > stale:
                    os.remove(path)
                    continue
            except OSError:
                pass
            if time.time() - t0 > timeout:
                raise PdmError("库正忙（{}），稍后再试".format(os.path.basename(path)), "Vault busy, try again")
            time.sleep(0.02)
    try:
        yield
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _set_readonly(path, ro):
    try:
        mode = os.stat(path).st_mode
        os.chmod(path, (mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)) if ro else (mode | stat.S_IWUSR))
    except OSError:
        pass


def _write_json(path, data):
    tmp = "{}.{}.tmp".format(path, uuid.uuid4().hex[:8])
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def find_vault(path):
    """文件（或文件夹）在哪个库里：往上找有 pdm.yaml 和 .pdm 的文件夹；不在库里返回 None。"""
    p = os.path.abspath(path)
    if os.path.isfile(p):
        p = os.path.dirname(p)
    while True:
        if os.path.isfile(os.path.join(p, CONFIG)) and os.path.isdir(os.path.join(p, META)):
            return p
        up = os.path.dirname(p)
        if up == p:
            return None
        p = up


class Vault:
    def __init__(self, root):
        root = os.path.abspath(root)
        if not (os.path.isfile(os.path.join(root, CONFIG)) and os.path.isdir(os.path.join(root, META))):
            raise PdmError("不是 PDM 库：{}".format(root), "Not a PDM vault: {}".format(root))
        self.root = root
        self.meta = os.path.join(root, META)
        self.config = self._load_config()

    # ----- 建库、配置 -----

    @classmethod
    def create(cls, root, config_text=None):
        root = os.path.abspath(root)
        os.makedirs(root, exist_ok=True)
        if os.path.isdir(os.path.join(root, META)):
            raise PdmError("这里已经是库了", "Already a vault")
        for d in ("records", "archive", "locks"):
            os.makedirs(os.path.join(root, META, d), exist_ok=True)
        with open(os.path.join(root, CONFIG), "w", encoding="utf-8") as f:
            f.write(config_text or DEFAULT_CONFIG)
        v = cls(root)
        v._log("vault", None, {"config_sha": hashlib.sha256((config_text or DEFAULT_CONFIG).encode()).hexdigest()})
        return v

    def _load_config(self):
        import yaml

        with open(os.path.join(self.root, CONFIG), encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        for k in ("states", "transitions", "initial"):
            if k not in cfg:
                raise PdmError("pdm.yaml 缺 {}".format(k), "pdm.yaml lacks {}".format(k))
        cfg.setdefault("roles", {})
        cfg.setdefault("revision", {})
        cfg.setdefault("self_approve", False)
        return cfg

    def state_name(self, key):
        s = self.config["states"].get(key, {})
        try:
            from .i18n import tr

            return tr(s.get("zh", key), s.get("en", key))
        except Exception:
            return s.get("zh", key)

    def roles_of(self, user):
        out = []
        for role, users in self.config["roles"].items():
            users = users or []
            if "*" in users or user in users:
                out.append(role)
        return out

    # ----- 路径与记录 -----

    def rel(self, path):
        p = os.path.abspath(path if os.path.isabs(path) else os.path.join(self.root, path))
        r = os.path.relpath(p, self.root)
        if r.startswith("..") or os.path.isabs(r):
            raise PdmError("文件不在库里：{}".format(path), "File is not in the vault: {}".format(path))
        if r.split(os.sep)[0] == META:
            raise PdmError("不能管 .pdm 文件夹里的文件", "Files inside .pdm cannot be managed")
        return r.replace(os.sep, "/")

    def abspath(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def _index(self):
        out = {}
        d = os.path.join(self.meta, "records")
        for n in os.listdir(d):
            if n.endswith(".json"):
                try:
                    with open(os.path.join(d, n), encoding="utf-8") as f:
                        r = json.load(f)
                    out[r["path"].lower()] = r
                except (OSError, ValueError, KeyError):
                    pass
        return out

    def record(self, path):
        r = self._index().get(self.rel(path).lower())
        if r is None:
            raise PdmError("还没加入库：{}".format(self.rel(path)), "Not in the vault yet: {}".format(self.rel(path)))
        return r

    def has(self, path):
        try:
            return self.rel(path).lower() in self._index()
        except PdmError:
            return False

    def _rec_path(self, rid):
        return os.path.join(self.meta, "records", rid + ".json")

    def _rec_mutex(self, rid):
        return _mutex(os.path.join(self.meta, "locks", rid + ".rec"))

    def _save(self, rec):
        _write_json(self._rec_path(rec["id"]), rec)

    def _reload(self, rid):
        with open(self._rec_path(rid), encoding="utf-8") as f:
            return json.load(f)

    def _archive(self, rec, n):
        ext = os.path.splitext(rec["path"])[1]
        return os.path.join(self.meta, "archive", rec["id"], "v{:04d}{}".format(n, ext))

    # ----- 历史（链式指纹） -----

    def _history_path(self):
        return os.path.join(self.meta, "history.log")

    def _log(self, event, rec, data=None):
        hp = self._history_path()
        with _mutex(hp + ".lock"):
            prev, seq = "0" * 64, 0
            if os.path.exists(hp):
                with open(hp, "rb") as f:
                    lines = f.read().splitlines()
                if lines:
                    last = json.loads(lines[-1].decode("utf-8"))
                    prev, seq = last["hash"], last["seq"]
            e = {"seq": seq + 1, "time": now(), "user": current_user(), "host": socket.gethostname(),
                 "event": event, "file": rec["path"] if rec else None, "id": rec["id"] if rec else None,
                 "data": data or {}, "prev": prev}
            e["hash"] = hashlib.sha256(_canon(e).encode("utf-8")).hexdigest()
            with open(hp, "a", encoding="utf-8", newline="\n") as f:
                f.write(_canon(e) + "\n")
        return e

    def history(self, path=None):
        hp = self._history_path()
        if not os.path.exists(hp):
            return []
        rid = self.record(path)["id"] if path else None
        out = []
        with open(hp, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if rid is None or e.get("id") == rid:
                    out.append(e)
        return out

    def verify_history(self):
        """逐条核历史：每条的指纹、和上一条的链。返回问题列表 [(第几条, 说明)]，空 = 没问题。"""
        hp = self._history_path()
        bad = []
        if not os.path.exists(hp):
            return bad
        prev = "0" * 64
        with open(hp, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                line = line.rstrip("\n")
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    bad.append((i, "不是合法的记录 / malformed"))
                    prev = None
                    continue
                h = e.pop("hash", None)
                if hashlib.sha256(_canon(e).encode("utf-8")).hexdigest() != h:
                    bad.append((i, "内容被改过 / entry modified"))
                elif prev is not None and e.get("prev") != prev:
                    bad.append((i, "链断了（前面有记录被删或插入）/ chain broken"))
                prev = h
        return bad

    def verify(self):
        """校验整个库：历史链、每个版本副本的指纹、没检出的工作文件是不是还等于最新版本。"""
        problems = [("history", i, m) for i, m in self.verify_history()]
        for rec in self._index().values():
            for v in rec["versions"]:
                a = self._archive(rec, v["n"])
                if not os.path.exists(a):
                    problems.append((rec["path"], v["n"], "版本副本不见了 / archived copy missing"))
                elif sha256_file(a) != v["sha"]:
                    problems.append((rec["path"], v["n"], "版本副本被改过 / archived copy modified"))
            if self.lock_owner(rec) is None:
                w = self.abspath(rec["path"])
                if not os.path.exists(w):
                    problems.append((rec["path"], None, "工作文件不见了 / working file missing"))
                elif sha256_file(w) != rec["versions"][-1]["sha"]:
                    problems.append((rec["path"], None, "没检出却被改过（绕过了问渠）/ modified without check-out"))
        return problems

    # ----- 锁 -----

    def _lock_path(self, rec):
        return os.path.join(self.meta, "locks", rec["id"] + ".lock")

    def lock_owner(self, rec_or_path):
        rec = rec_or_path if isinstance(rec_or_path, dict) else self.record(rec_or_path)
        try:
            with open(self._lock_path(rec), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return {"user": "?", "host": "", "time": ""}

    def is_mine(self, path):
        o = self.lock_owner(path)
        return o is not None and o.get("user") == current_user()

    # ----- 加入、检出、检入 -----

    def add(self, path, comment="", card=None):
        rel = self.rel(path)
        src = self.abspath(rel)
        if not os.path.isfile(src):
            raise PdmError("文件不存在：{}".format(rel), "File not found: {}".format(rel))
        with _mutex(os.path.join(self.meta, "locks", "add.lock")):
            if rel.lower() in self._index():
                raise PdmError("已经在库里：{}".format(rel), "Already in the vault: {}".format(rel))
            rid = uuid.uuid4().hex[:12]
            user = current_user()
            rec = {"id": rid, "path": rel, "state": self.config["initial"], "revision": None,
                   "versions": [], "card": {}, "refs": [], "created": now(), "created_by": user,
                   "revisions": []}
            os.makedirs(os.path.join(self.meta, "archive", rid), exist_ok=True)
            self._new_version(rec, src, comment or "加入库 / added")
            rec["card"] = {"name": os.path.splitext(os.path.basename(rel))[0], "designer": user,
                           "designer_date": rec["created"][:10]}
            rec["card"].update(card or {})
            self._save(rec)
        _set_readonly(src, True)
        self._log("add", rec, {"version": 1, "sha": rec["versions"][0]["sha"], "comment": comment})
        return rec

    def _new_version(self, rec, src, comment):
        n = len(rec["versions"]) + 1
        dst = self._archive(rec, n)
        shutil.copyfile(src, dst)
        sha = sha256_file(dst)
        _set_readonly(dst, True)
        v = {"n": n, "sha": sha, "size": os.path.getsize(dst), "user": current_user(),
             "host": socket.gethostname(), "time": now(), "comment": comment}
        rec["versions"].append(v)
        rec["refs"] = self._refs_of(rec["path"], dst)
        return v

    def _refs_of(self, rel, file_path):
        base = os.path.dirname(self.abspath(rel))
        out = []
        for f in references(file_path):
            p = os.path.normpath(f if os.path.isabs(f) else os.path.join(base, f))
            try:
                out.append(self.rel(p))
            except PdmError:
                out.append(p.replace(os.sep, "/"))  # 库外
        return out

    def checkout(self, path):
        rec = self.record(path)
        st = self.config["states"].get(rec["state"], {})
        if not st.get("checkout"):
            raise PdmError("“{}”状态不能检出（已批准的先走“变更”）".format(self.state_name(rec["state"])),
                           "Cannot check out in state '{}' (use Change first)".format(self.state_name(rec["state"])))
        lp = self._lock_path(rec)
        info = {"user": current_user(), "host": socket.gethostname(), "time": now()}
        try:
            fd = os.open(lp, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            o = self.lock_owner(rec) or {}
            if o.get("user") == current_user():
                return rec  # 已经是我检出的
            raise Locked(o.get("user", "?"), o.get("host", ""))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False)
        w = self.abspath(rec["path"])
        _set_readonly(w, False)
        self._log("checkout", rec, {})
        return rec

    def _require_mine(self, rec):
        o = self.lock_owner(rec)
        if o is None:
            raise PdmError("没检出：{}".format(rec["path"]), "Not checked out: {}".format(rec["path"]))
        if o.get("user") != current_user():
            raise Locked(o.get("user", "?"), o.get("host", ""))

    def checkin_warnings(self, path):
        """检入前看引用：引用的文件不在库里、被别人检出。返回 [(引用路径, 中文, 英文)]。"""
        rec = self.record(path)
        out = []
        for r in self._refs_of(rec["path"], self.abspath(rec["path"])):
            if os.path.isabs(r) or not self.has(r):
                out.append((r, "引用的 {} 不在库里，先加入库".format(r), "Referenced {} is not in the vault".format(r)))
                continue
            o = self.lock_owner(r)
            if o and o.get("user") != current_user():
                out.append((r, "引用的 {} 被 {} 检出，装配里是它最后检入的版本".format(r, o.get("user")),
                            "Referenced {} is checked out by {}".format(r, o.get("user"))))
        return out

    def checkin(self, path, comment="", keep=False):
        """检入：存新版本（内容没变就不存）、解锁（keep=True 留着锁接着改）。返回记录。"""
        rec = self.record(path)
        self._require_mine(rec)
        w = self.abspath(rec["path"])
        with self._rec_mutex(rec["id"]):
            rec = self._reload(rec["id"])
            changed = sha256_file(w) != rec["versions"][-1]["sha"]
            if changed:
                v = self._new_version(rec, w, comment)
                self._save(rec)
        if changed:
            self._log("checkin", rec, {"version": v["n"], "sha": v["sha"], "comment": comment})
        if not keep:
            self._unlock(rec, "unlock" if not changed else None)
        return rec

    def _unlock(self, rec, event):
        w = self.abspath(rec["path"])
        _set_readonly(w, True)
        try:
            os.remove(self._lock_path(rec))
        except FileNotFoundError:
            pass
        if event:
            self._log(event, rec, {})

    def undo_checkout(self, path):
        """撤销检出：工作文件恢复成最新版本，解锁。"""
        rec = self.record(path)
        self._require_mine(rec)
        w = self.abspath(rec["path"])
        _set_readonly(w, False)
        self._copy_version(rec, rec["versions"][-1]["n"], w)
        self._unlock(rec, "undo_checkout")
        return rec

    def _copy_version(self, rec, n, dest):
        vs = [v for v in rec["versions"] if v["n"] == n]
        if not vs:
            raise PdmError("没有第 {} 版".format(n), "No version {}".format(n))
        a = self._archive(rec, n)
        if not os.path.exists(a) or sha256_file(a) != vs[0]["sha"]:
            raise PdmError("第 {} 版的副本指纹对不上（被改过或坏了），不取".format(n),
                           "Version {} fails its fingerprint check".format(n))
        tmp = dest + ".wqtmp"
        shutil.copyfile(a, tmp)
        _set_readonly(tmp, False)
        if os.path.exists(dest):
            _set_readonly(dest, False)
        os.replace(tmp, dest)
        return dest

    def get_version(self, path, n, dest):
        """取第 n 版到 dest（只读）。指纹对不上就报错。"""
        rec = self.record(path)
        self._copy_version(rec, n, dest)
        _set_readonly(dest, True)
        return dest

    def rollback(self, path, n, comment=""):
        """回退：把第 n 版检入成新版本（旧版本都还在）。要先检出。"""
        rec = self.record(path)
        self._require_mine(rec)
        self._copy_version(rec, n, self.abspath(rec["path"]))
        return self.checkin(path, comment or "回退到第 {} 版 / rolled back to v{}".format(n, n))

    # ----- 流程 -----

    def transitions(self, path, user=None):
        """当前状态下这个用户能做的转换：[(键, 显示名)]。"""
        rec = self.record(path)
        user = user or current_user()
        roles = self.roles_of(user)
        out = []
        for k, t in self.config["transitions"].items():
            if t.get("from") == rec["state"] and set(t.get("roles", [])) & set(roles):
                out.append(k)
        return out

    def transition(self, path, key, comment=""):
        rec = self.record(path)
        t = self.config["transitions"].get(key)
        if t is None:
            raise PdmError("没有这一步：{}".format(key), "No such transition: {}".format(key))
        name = t.get("zh", key)
        if t.get("from") != rec["state"]:
            raise PdmError("“{}”只能从“{}”状态做，现在是“{}”".format(name, self.state_name(t.get("from")),
                                                         self.state_name(rec["state"])),
                           "'{}' needs state '{}'".format(t.get("en", key), t.get("from")))
        user = current_user()
        if not set(t.get("roles", [])) & set(self.roles_of(user)):
            raise PdmError("{} 没有“{}”的权限（要 {}）".format(user, name, "、".join(t.get("roles", []))),
                           "{} may not '{}'".format(user, t.get("en", key)))
        if self.lock_owner(rec) is not None:
            raise PdmError("先检入再{}".format(name), "Check in first")
        if t.get("revision") == "next" and not self.config.get("self_approve") \
                and rec["versions"][-1]["user"] == user:
            raise PdmError("不能批准自己最后检入的文件（pdm.yaml: self_approve: false）",
                           "Cannot approve your own check-in (self_approve: false)")
        with self._rec_mutex(rec["id"]):
            rec = self._reload(rec["id"])
            old = rec["state"]
            rec["state"] = t["to"]
            data = {"from": old, "to": t["to"], "comment": comment}
            if t.get("revision") == "next":
                rc = self.config["revision"]
                rec["revision"] = next_revision(rec["revision"], rc.get("first", "A"), rc.get("skip", ["I", "O"]))
                day = now()[:10]
                rec["card"].update({"approver": user, "approver_date": day})
                rec["revisions"].append({"revision": rec["revision"], "version": rec["versions"][-1]["n"],
                                         "user": user, "time": now(), "comment": comment})
                data.update(revision=rec["revision"], version=rec["versions"][-1]["n"])
            self._save(rec)
        _set_readonly(self.abspath(rec["path"]), True)
        self._log("transition:" + key, rec, data)
        return rec

    # ----- 数据卡 -----

    CARD_FIELDS = [("drawing_number", "图号", "Number"), ("name", "名称", "Name"), ("material", "材料", "Material"),
                   ("designer", "设计", "Designer"), ("designer_date", "设计日期", "Design date"),
                   ("checker", "审核", "Checker"), ("checker_date", "审核日期", "Check date"),
                   ("approver", "批准", "Approver"), ("approver_date", "批准日期", "Approval date"),
                   ("description", "说明", "Description")]

    def set_card(self, path, **fields):
        """改数据卡：只有检出的人能改（已批准的不能改，批准人、批准日期由流程写）。"""
        rec = self.record(path)
        self._require_mine(rec)
        with self._rec_mutex(rec["id"]):
            rec = self._reload(rec["id"])
            for k, v in fields.items():
                if k in ("approver", "approver_date"):
                    raise PdmError("批准人、批准日期由流程写，不能手改", "Approver is set by the workflow")
                if v is None or v == "":
                    rec["card"].pop(k, None)
                else:
                    rec["card"][k] = str(v)
            self._save(rec)
        self._log("card", rec, {k: v for k, v in fields.items()})
        return rec

    def title_values(self, path):
        """给工程图标题栏的值（只给有的）。"""
        rec = self.record(path)
        c = rec["card"]
        out = {k: c[k] for k in ("drawing_number", "designer", "designer_date", "checker", "checker_date",
                                 "approver", "approver_date") if c.get(k)}
        if rec.get("revision") and rec["revisions"]:
            last = rec["revisions"][-1]
            out["rev_mark"] = rec["revision"]
            out["rev_sign"] = last["user"]
            out["rev_date"] = last["time"][:10]
        return out

    # ----- 引用、搜索、列表 -----

    def contains(self, path):
        return list(self.record(path)["refs"])

    def where_used(self, path):
        rel = self.rel(path).lower()
        return sorted(r["path"] for r in self._index().values() if rel in [x.lower() for x in r["refs"]])

    def status(self, rec_or_path):
        rec = rec_or_path if isinstance(rec_or_path, dict) else self.record(rec_or_path)
        o = self.lock_owner(rec)
        return {"path": rec["path"], "name": rec["card"].get("name", ""), "number": rec["card"].get("drawing_number", ""),
                "state": rec["state"], "state_name": self.state_name(rec["state"]),
                "version": rec["versions"][-1]["n"], "revision": rec.get("revision") or "",
                "checked_out_by": o.get("user") if o else "", "card": dict(rec["card"])}

    def files(self):
        return [self.status(r) for r in sorted(self._index().values(), key=lambda r: r["path"].lower())]

    def search(self, query=""):
        """搜索：空格分开的词都要命中（名称、路径、图号、状态、修订版、数据卡任一项）；
        “键=值”只比那一项（state=released、revision=B、material=钢、checked_out_by=甲）。"""
        terms = [t for t in query.split() if t]
        out = []
        for s in self.files():
            hay = [s["path"], s["name"], s["number"], s["state"], s["state_name"], s["revision"],
                   s["checked_out_by"]] + list(s["card"].values())
            hay = [str(h).lower() for h in hay]
            ok = True
            for t in terms:
                if "=" in t:
                    k, v = t.split("=", 1)
                    got = s.get(k, s["card"].get(k, ""))
                    names = [str(got)]
                    if k == "state":
                        st = self.config["states"].get(s["state"], {})
                        names += [st.get("zh", ""), st.get("en", "")]
                    if v.lower() not in [n.lower() for n in names]:
                        ok = False
                        break
                elif not any(t.lower() in h for h in hay):
                    ok = False
                    break
            if ok:
                out.append(s)
        return out
