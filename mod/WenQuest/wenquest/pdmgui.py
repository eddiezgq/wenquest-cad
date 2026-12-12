"""PDM 界面（细则-对标SW-10 第 5 步）：命令区“PDM”页的命令、“库”浮动面板、历史和数据卡窗口、没检出不让保存。

核心逻辑在 pdm.py（纯 Python）；这里只是把它接到 FreeCAD 界面上。
命令作用在：库面板里右键的那一行；从命令区点时，作用在当前文档的文件。
"""

import os
import tempfile

import FreeCAD

from . import pdm
from .i18n import tr

PARAM = "User parameter:BaseApp/Preferences/Mod/WenQuest/PDM"
_STATE = {"vault": None, "panel": None, "observer": None, "log": []}

# 测试把这些换掉（不弹真对话框）
ASK = {}


def _W():
    from PySide import QtGui

    return getattr(__import__("PySide", fromlist=["QtWidgets"]), "QtWidgets", QtGui)


def _main():
    import FreeCADGui as Gui

    return Gui.getMainWindow()


def _ask_text(title, label, text=""):
    v, ok = _W().QInputDialog.getText(_main(), title, label, text=text)
    return v if ok else None


def _ask_folder(title):
    return _W().QFileDialog.getExistingDirectory(_main(), title) or None


def _ask_files(title, folder):
    fs, _f = _W().QFileDialog.getOpenFileNames(_main(), title, folder)
    return fs or None


def _warn(text):
    _W().QMessageBox.warning(_main(), "PDM", text)


def _info(text):
    _W().QMessageBox.information(_main(), "PDM", text)


def _confirm(text):
    W = _W()
    return W.QMessageBox.question(_main(), "PDM", text, W.QMessageBox.Yes | W.QMessageBox.No) == W.QMessageBox.Yes


ASK.update(text=_ask_text, folder=_ask_folder, files=_ask_files, warn=_warn, info=_info, confirm=_confirm)


def say(text):
    """状态栏 + 报告视图；测试从 _STATE["log"] 里看。"""
    _STATE["log"].append(text)
    FreeCAD.Console.PrintMessage("PDM: " + text + "\n")
    try:
        _main().statusBar().showMessage("PDM: " + text, 8000)
    except Exception:
        pass


# ---------------------------------------------------------------- 当前库、当前文件

def set_vault(v):
    _STATE["vault"] = v
    if v is not None:
        FreeCAD.ParamGet(PARAM).SetString("LastVault", v.root)
    refresh_panel()
    return v


def vault(path=None):
    """文件所在的库；没给文件时：当前文档所在的库，再不然上次打开的库。"""
    p = path
    if p is None:
        d = FreeCAD.ActiveDocument
        p = d.FileName if d is not None and d.FileName else None
    if p:
        r = pdm.find_vault(p)
        if r:
            cur = _STATE["vault"]
            return cur if cur is not None and cur.root == r else pdm.Vault(r)
    if _STATE["vault"] is not None:
        return _STATE["vault"]
    last = FreeCAD.ParamGet(PARAM).GetString("LastVault", "")
    if last and pdm.find_vault(last) == os.path.abspath(last):
        _STATE["vault"] = pdm.Vault(last)
        return _STATE["vault"]
    return None


def active_file():
    d = FreeCAD.ActiveDocument
    if d is None or not d.FileName:
        raise pdm.PdmError("当前文档还没存盘，先存到库文件夹里", "Save the document into the vault folder first")
    return d.FileName


def _modified(doc):
    """文档有没有没存的修改（界面上标题带 *）。重算会清 isTouched，所以先看界面文档的 Modified。"""
    try:
        import FreeCADGui as Gui

        g = Gui.getDocument(doc.Name)
        if g is not None and g.Modified:
            return True
    except Exception:
        pass
    return doc.isTouched()


def _doc_of(path):
    p = os.path.normcase(os.path.abspath(path))
    for d in FreeCAD.listDocuments().values():
        if d.FileName and os.path.normcase(os.path.abspath(d.FileName)) == p:
            return d
    return None


# ---------------------------------------------------------------- 动作（命令和面板共用）

def _run(fn):
    try:
        return fn()
    except pdm.PdmError as e:
        ASK["warn"](e.text())
        say(e.text())
        return None
    finally:
        refresh_panel()


def new_vault(folder=None):
    folder = folder or ASK["folder"](tr("新建库：选一个空文件夹（本机或共享盘）", "New vault: choose a folder"))
    if not folder:
        return None
    v = _run(lambda: pdm.Vault.create(folder))
    if v is not None:
        set_vault(v)
        say(tr("新建库：", "Vault created: ") + v.root)
        show_panel()
    return v


def open_vault(folder=None):
    folder = folder or ASK["folder"](tr("打开库：选库文件夹（里面有 pdm.yaml）", "Open vault: choose the vault folder"))
    if not folder:
        return None
    v = _run(lambda: pdm.Vault(folder))
    if v is not None:
        set_vault(v)
        show_panel()
    return v


def add(paths=None, comment=""):
    v = vault()
    if v is None:
        ASK["warn"](tr("先新建或打开一个库", "Create or open a vault first"))
        return []
    if paths is None:
        d = FreeCAD.ActiveDocument
        if d is not None and d.FileName and pdm.find_vault(d.FileName) == v.root and not v.has(d.FileName):
            paths = [d.FileName]
        else:
            paths = ASK["files"](tr("加入库：选库文件夹里的文件", "Add to vault"), v.root) or []
    out = []
    for p in paths:
        d = _doc_of(p)
        if d is not None and _modified(d):
            d.save()
        r = _run(lambda p=p: v.add(p, comment))
        if r is not None:
            out.append(r)
            say(tr("加入库：", "Added: ") + r["path"])
    return out


def checkout(path=None):
    def go():
        p = path or active_file()
        v = vault(p)
        _need(v)
        r = v.checkout(p)
        d = _doc_of(p)
        if d is not None and _differs(d, v, r):
            say(tr("注意：打开的文档和库里最新版本不一样，已重新打开最新版本", "Reopened the latest version"))
            _reopen(d)
        say(tr("已检出：", "Checked out: ") + r["path"])
        return r
    return _run(go)


def _differs(doc, v, rec):
    try:
        return pdm.sha256_file(doc.FileName) != rec["versions"][-1]["sha"]
    except OSError:
        return False


def _reopen(doc):
    fn = doc.FileName
    FreeCAD.closeDocument(doc.Name)
    return FreeCAD.openDocument(fn)


def _need(v):
    if v is None:
        raise pdm.PdmError("这个文件不在任何库里", "This file is not in a vault")


def write_meta(doc, v):
    """把数据卡、状态、修订版写进文档的元数据（doc.Meta，键 PDM:*），标题栏和别的工具读得到。"""
    try:
        s = v.status(doc.FileName)
    except pdm.PdmError:
        return False
    meta = {k: val for k, val in dict(doc.Meta).items() if not k.startswith("PDM:")}
    for k, val in s["card"].items():
        meta["PDM:" + k] = str(val)
    if s["revision"]:
        meta["PDM:revision"] = s["revision"]
    if dict(doc.Meta) != meta:
        doc.Meta = meta
        return True
    return False


def checkin(path=None, comment=None, keep=False):
    def go():
        p = path or active_file()
        v = vault(p)
        _need(v)
        if not v.is_mine(p):
            v._require_mine(v.record(p))
        warns = v.checkin_warnings(p)
        if warns:
            text = "\n".join(tr(z, e) for _r, z, e in warns)
            if not ASK["confirm"](text + "\n\n" + tr("还要检入吗？", "Check in anyway?")):
                return None
        c = comment if comment is not None else ASK["text"](tr("检入", "Check in"), tr("这次改了什么：", "What changed:"))
        if c is None:
            return None
        d = _doc_of(p)
        if d is not None:
            if write_meta(d, v) or _modified(d):
                d.save()
        r = v.checkin(p, c, keep=keep)
        say(tr("已检入：{}，第 {} 版", "Checked in: {}, version {}").format(r["path"], r["versions"][-1]["n"]))
        return r
    return _run(go)


def undo_checkout(path=None):
    def go():
        p = path or active_file()
        v = vault(p)
        _need(v)
        if not ASK["confirm"](tr("撤销检出：没检入的修改都会丢掉，恢复成最新版本。继续？",
                                 "Undo check-out: unsaved changes are lost. Continue?")):
            return None
        d = _doc_of(p)
        r = v.undo_checkout(p)
        if d is not None:
            _reopen(d)
        say(tr("已撤销检出：", "Check-out undone: ") + r["path"])
        return r
    return _run(go)


def transition(key, path=None, comment=None):
    def go():
        p = path or active_file()
        v = vault(p)
        _need(v)
        t = v.config["transitions"].get(key, {})
        name = tr(t.get("zh", key), t.get("en", key))
        c = comment if comment is not None else ASK["text"](name, tr("意见：", "Comment:"))
        if c is None:
            return None
        r = v.transition(p, key, c)
        d = _doc_of(p)
        if d is not None:
            write_meta(d, v)  # 文件已只读，不存；打开着的文档、标题栏马上看得到
            _refresh_drawings(d)
        say(tr("{}：{} → {}", "{}: {} → {}").format(name, r["path"], v.state_name(r["state"]))
            + (tr("，修订版 ", ", revision ") + r["revision"] if t.get("revision") else ""))
        return r
    return _run(go)


def _refresh_drawings(doc):
    from . import drawing

    for o in doc.Objects:
        if o.isDerivedFrom("TechDraw::DrawPage"):
            try:
                drawing.autofill_title_block(o)
            except Exception:
                pass


def set_card(path=None, **fields):
    def go():
        p = path or active_file()
        v = vault(p)
        _need(v)
        r = v.set_card(p, **fields)
        d = _doc_of(p)
        if d is not None:
            write_meta(d, v)
            _refresh_drawings(d)
        say(tr("数据卡已改：", "Data card updated: ") + r["path"])
        return r
    return _run(go)


def open_file(path, version=None):
    """打开库里的文件：检出的人（或没人检出）开工作文件；被别人检出时开最新检入版本的只读副本；
    给了 version 就开那一版的只读副本。"""
    v = vault(path)
    _need(v)
    rec = v.record(path)
    o = v.lock_owner(rec)
    if version is None and (o is None or o.get("user") == pdm.current_user()):
        d = _doc_of(path)
        return d if d is not None else FreeCAD.openDocument(v.abspath(rec["path"]))
    n = version or rec["versions"][-1]["n"]
    base, ext = os.path.splitext(os.path.basename(rec["path"]))
    tmp = os.path.join(tempfile.mkdtemp(prefix="wqpdm-"), "{}_v{}{}".format(base, n, ext))
    v.get_version(path, n, tmp)
    say(tr("只读打开第 {} 版：{}", "Opened version {} read-only: {}").format(n, rec["path"]))
    return FreeCAD.openDocument(tmp)


def rollback(path, n, comment=None):
    def go():
        v = vault(path)
        _need(v)
        c = comment if comment is not None else ASK["text"](tr("回退", "Roll back"),
                                                            tr("说明：", "Comment:"), tr("回退到第 {} 版", "Back to v{}").format(n))
        if c is None:
            return None
        d = _doc_of(path)
        r = v.rollback(path, n, c)
        if d is not None:
            _reopen(d)
        say(tr("已回退：{} 现在是第 {} 版（= 第 {} 版）", "Rolled back: {} is now v{} (= v{})").format(
            r["path"], r["versions"][-1]["n"], n))
        return r
    return _run(go)


def verify():
    v = vault()
    if v is None:
        ASK["warn"](tr("先新建或打开一个库", "Create or open a vault first"))
        return None
    probs = v.verify()
    if not probs:
        ASK["info"](tr("库校验通过：历史链完整，每个版本指纹对得上，没检出的文件没被改过。",
                       "Vault OK: history chain intact, all versions match their fingerprints."))
    else:
        lines = ["{} {} {}".format(a, "" if b is None else b, c) for a, b, c in probs]
        ASK["warn"](tr("库校验发现问题：\n", "Vault problems:\n") + "\n".join(lines))
    return probs


# ---------------------------------------------------------------- 没检出不能保存

def _not_mine(filename):
    """库里的文件、而且不是我检出的：返回 (库, 记录, 锁)；否则 None。"""
    r = pdm.find_vault(filename)
    if not r:
        return None
    v = pdm.Vault(r)
    if not v.has(filename) or v.is_mine(filename):
        return None
    rec = v.record(filename)
    return v, rec, v.lock_owner(rec)


def _not_mine_msg(o):
    return tr("这个文件没检出，不能保存（{}）；库里的文件没变，先检出再改。",
              "Not checked out, cannot save ({}); vault file unchanged. Check out first.").format(
        tr("被 {} 检出", "checked out by {}").format(o["user"]) if o else tr("没人检出", "not checked out"))


class SaveGuard:
    """保存库里的文件但没检出：先提示（没检出的文件是只读属性，FreeCAD 自己会拒绝保存）；
    万一只读属性被人去掉、保存成功了，保存后马上恢复成最新版本（FreeCAD 没有“拦住保存”的钩子）。"""

    def slotStartSaveDocument(self, doc, filename):
        try:
            got = _not_mine(filename)
            if got:
                msg = _not_mine_msg(got[2])
                say(msg)
                ASK["warn"](msg)
        except Exception as e:
            FreeCAD.Console.PrintWarning("PDM save guard: {}\n".format(e))

    def slotFinishSaveDocument(self, doc, filename):
        try:
            got = _not_mine(filename)
            if not got:
                return
            v, rec, _o = got
            if pdm.sha256_file(v.abspath(rec["path"])) != rec["versions"][-1]["sha"]:
                v._copy_version(rec, rec["versions"][-1]["n"], v.abspath(rec["path"]))
                pdm._set_readonly(v.abspath(rec["path"]), True)
                say(tr("已恢复成库里的最新版本：", "Restored the latest vault version: ") + rec["path"])
        except Exception as e:  # 兜底不能把保存弄崩
            FreeCAD.Console.PrintWarning("PDM save guard: {}\n".format(e))

    def slotFinishRestoreDocument(self, doc):
        try:
            if doc.FileName and pdm.find_vault(doc.FileName):
                v = pdm.Vault(pdm.find_vault(doc.FileName))
                if v.has(doc.FileName):
                    s = v.status(doc.FileName)
                    if s["checked_out_by"] != pdm.current_user():
                        say(tr("{}：只读（{}）", "{}: read-only ({})").format(
                            s["path"], tr("被 {} 检出", "checked out by {}").format(s["checked_out_by"])
                            if s["checked_out_by"] else tr("要改先检出", "check out to edit")))
        except Exception:
            pass


def install_guard():
    if _STATE["observer"] is None:
        _STATE["observer"] = SaveGuard()
        FreeCAD.addDocumentObserver(_STATE["observer"])


# ---------------------------------------------------------------- 库面板

STATE_COLORS = {"wip": "#fff3c4", "review": "#d6e8ff", "released": "#d8f5d8"}
COLUMNS = [("名称", "Name"), ("图号", "Number"), ("状态", "State"), ("版本", "Ver."), ("修订版", "Rev."),
           ("检出", "Checked out"), ("路径", "Path")]


class Panel:
    def __init__(self):
        from PySide import QtCore, QtGui

        W = _W()
        self.dock = W.QDockWidget(tr("库", "Vault"), _main())
        self.dock.setObjectName("WQ_PdmPanel")
        # 挂到主窗口上（双击标题栏可以停到右边）；浮着时放在主窗口右下角（见 _place）。原来没挂、也没定位置，
        # 浮在屏幕左上角、盖住命令区和设计树（12-11 录帮助第 25 课查出：点“检出”点到了面板上）
        _main().addDockWidget(QtCore.Qt.RightDockWidgetArea, self.dock)
        w = W.QWidget()
        lay = W.QVBoxLayout(w)
        self.where = W.QLabel()
        self.where.setWordWrap(True)
        lay.addWidget(self.where)
        self.search = W.QLineEdit()
        self.search.setObjectName("WQ_PdmSearch")
        self.search.setPlaceholderText(tr("搜索：名称、图号、材料……；state=released、revision=B",
                                          "Search: name, number…; state=released, revision=B"))
        self.search.textChanged.connect(lambda *_a: self.refresh())
        lay.addWidget(self.search)
        self.table = W.QTableWidget(0, len(COLUMNS))
        self.table.setObjectName("WQ_PdmTable")
        self.table.setHorizontalHeaderLabels([tr(z, e) for z, e in COLUMNS])
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.open_row(r))
        lay.addWidget(self.table)
        self.dock.setWidget(w)
        self.dock.setFloating(True)
        self.dock.resize(760, 420)
        self._place()
        self.paths = []
        self._QtGui = QtGui

    def _place(self):
        """浮着的面板放到三维视图那一块（主窗口中间区域）的右下角，不盖命令区、设计树。

        小屏（1024×728）上 760×420 放不下，先缩到中间区域里（12-11 小屏界面测试查出盖住了设计树）。"""
        from PySide import QtCore

        mw = _main()
        cw = mw.centralWidget()
        if cw is not None and cw.width() > 0 and cw.height() > 0:
            r = QtCore.QRect(cw.mapToGlobal(QtCore.QPoint(0, 0)), cw.size())
        else:
            r = mw.geometry()
        m = 12
        fw = self.dock.frameGeometry().width() - self.dock.width()
        fh = self.dock.frameGeometry().height() - self.dock.height()
        w = max(200, min(self.dock.width(), r.width() - 2 * m - fw))
        h = max(160, min(self.dock.height(), r.height() - 2 * m - fh))
        self.dock.resize(w, h)
        self.dock.move(max(r.left() + m, r.right() - w - fw - m), max(r.top() + m, r.bottom() - h - fh - m))

    def show(self):
        if self.dock.isFloating() and not self.dock.isVisible():
            self._place()
        self.dock.show()
        self.dock.raise_()
        self.refresh()
        return self

    def refresh(self):
        from PySide import QtGui

        W = _W()
        v = vault()
        self.table.setRowCount(0)
        self.paths = []
        if v is None:
            self.where.setText(tr("还没有库：点“新建库”或“打开库”", "No vault: create or open one"))
            return
        self.where.setText(tr("库：", "Vault: ") + v.root + "    " + tr("我是 ", "I am ") + pdm.current_user())
        rows = v.search(self.search.text())
        me = pdm.current_user()
        for s in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            vals = [s["name"], s["number"], s["state_name"], str(s["version"]), s["revision"],
                    s["checked_out_by"], s["path"]]
            for j, val in enumerate(vals):
                it = W.QTableWidgetItem(val)
                it.setBackground(QtGui.QColor(STATE_COLORS.get(s["state"], "#eeeeee")))
                if s["checked_out_by"] and s["checked_out_by"] != me:
                    f = it.font()
                    f.setItalic(True)
                    it.setFont(f)
                    it.setForeground(QtGui.QColor("#777777"))
                elif s["checked_out_by"] == me:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.table.setItem(i, j, it)
            self.paths.append(v.abspath(s["path"]))
        self.table.resizeColumnsToContents()

    def selected(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return self.paths[rows[0]] if rows else None

    def open_row(self, r):
        if 0 <= r < len(self.paths):
            _run(lambda: open_file(self.paths[r]))

    def actions(self, path):
        """右键菜单：[(文字, 函数)]；None 是分隔线。"""
        v = vault(path)
        s = v.status(path)
        me = pdm.current_user()
        out = [(tr("打开", "Open"), lambda: _run(lambda: open_file(path))), None]
        if not s["checked_out_by"] and v.config["states"].get(s["state"], {}).get("checkout"):
            out.append((tr("检出", "Check out"), lambda: checkout(path)))
        if s["checked_out_by"] == me:
            out.append((tr("检入…", "Check in…"), lambda: checkin(path)))
            out.append((tr("撤销检出", "Undo check-out"), lambda: undo_checkout(path)))
            out.append((tr("数据卡…", "Data card…"), lambda: card_dialog(path)))
        trs = v.transitions(path)
        if trs:
            out.append(None)
            for k in trs:
                t = v.config["transitions"][k]
                out.append((tr(t.get("zh", k), t.get("en", k)) + "…", lambda k=k: transition(k, path)))
        out += [None, (tr("历史…", "History…"), lambda: history_dialog(path)),
                (tr("用在哪里", "Where used"), lambda: show_refs(path, "where")),
                (tr("包含哪些", "Contains"), lambda: show_refs(path, "contains"))]
        return out

    def menu(self, pos):
        W = _W()
        r = self.table.rowAt(pos.y())
        if r < 0:
            return
        self.table.selectRow(r)
        m = W.QMenu(self.table)
        m.setObjectName("WQ_PdmMenu")
        for a in self.actions(self.paths[r]):
            if a is None:
                m.addSeparator()
            else:
                m.addAction(a[0]).triggered.connect(lambda *_x, f=a[1]: f())
        self._menu = m
        m.popup(self.table.viewport().mapToGlobal(pos))
        return m


def show_panel():
    p = _STATE["panel"]
    if p is None:
        p = _STATE["panel"] = Panel()
    return p.show()


def refresh_panel():
    p = _STATE["panel"]
    if p is not None and p.dock.isVisible():
        p.refresh()


def show_refs(path, kind):
    v = vault(path)
    lst = v.where_used(path) if kind == "where" else v.contains(path)
    head = tr("用在这些文件里：", "Used in:") if kind == "where" else tr("引用了这些文件：", "References:")
    ASK["info"](head + "\n" + ("\n".join(lst) if lst else tr("（没有）", "(none)")))
    return lst


# ---------------------------------------------------------------- 历史、数据卡窗口

class HistoryDialog:
    def __init__(self, path):
        W = _W()
        self.path = path
        v = vault(path)
        rec = v.record(path)
        d = self.dlg = W.QDialog(_main())
        d.setObjectName("WQ_PdmHistory")
        d.setWindowTitle(tr("历史：", "History: ") + rec["path"])
        lay = W.QVBoxLayout(d)
        lay.addWidget(W.QLabel(tr("版本", "Versions")))
        self.vt = W.QTableWidget(0, 5)
        self.vt.setHorizontalHeaderLabels([tr("版本", "Ver."), tr("谁", "User"), tr("时间", "Time"),
                                           tr("说明", "Comment"), tr("指纹", "SHA-256")])
        self.vt.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.vt.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        for x in reversed(rec["versions"]):
            i = self.vt.rowCount()
            self.vt.insertRow(i)
            for j, val in enumerate([str(x["n"]), x["user"], x["time"], x["comment"], x["sha"][:12]]):
                self.vt.setItem(i, j, W.QTableWidgetItem(val))
        self.vt.resizeColumnsToContents()
        lay.addWidget(self.vt)
        row = W.QHBoxLayout()
        self.b_get = W.QPushButton(tr("只读打开这一版", "Open this version"))
        self.b_roll = W.QPushButton(tr("回退到这一版", "Roll back to this version"))
        self.b_get.clicked.connect(lambda *_a: self.get())
        self.b_roll.clicked.connect(lambda *_a: self.roll())
        row.addWidget(self.b_get)
        row.addWidget(self.b_roll)
        lay.addLayout(row)
        lay.addWidget(W.QLabel(tr("流程与操作记录（只增不改）", "Workflow and events (append-only)")))
        self.et = W.QTableWidget(0, 4)
        self.et.setHorizontalHeaderLabels([tr("时间", "Time"), tr("谁", "User"), tr("做了什么", "Event"),
                                           tr("内容", "Details")])
        self.et.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        for e in v.history(path):
            i = self.et.rowCount()
            self.et.insertRow(i)
            data = e.get("data", {})
            det = "  ".join("{}={}".format(k, data[k]) for k in sorted(data) if k != "sha")
            for j, val in enumerate([e["time"], e["user"], e["event"], det]):
                self.et.setItem(i, j, W.QTableWidgetItem(val))
        self.et.resizeColumnsToContents()
        lay.addWidget(self.et)
        d.resize(760, 520)

    def version(self):
        rows = sorted({i.row() for i in self.vt.selectedIndexes()})
        return int(self.vt.item(rows[0], 0).text()) if rows else None

    def get(self):
        n = self.version()
        if n is not None:
            return _run(lambda: open_file(self.path, n))

    def roll(self):
        n = self.version()
        if n is not None:
            return rollback(self.path, n)

    def show(self):
        self.dlg.show()
        return self


def history_dialog(path=None):
    try:
        p = path or active_file()
        _STATE["history"] = HistoryDialog(p).show()
        return _STATE["history"]
    except pdm.PdmError as e:
        ASK["warn"](e.text())
        return None


class CardDialog:
    def __init__(self, path):
        W = _W()
        self.path = path
        v = vault(path)
        rec = v.record(path)
        mine = v.is_mine(path)
        d = self.dlg = W.QDialog(_main())
        d.setObjectName("WQ_PdmCard")
        d.setWindowTitle(tr("数据卡：", "Data card: ") + rec["path"])
        form = W.QFormLayout(d)
        info = W.QLabel("{}  {}  {}{}".format(v.state_name(rec["state"]), tr("第 {} 版", "v{}").format(
            rec["versions"][-1]["n"]), tr("修订版 ", "rev. ") if rec.get("revision") else "", rec.get("revision") or ""))
        form.addRow(info)
        self.edits = {}
        for k, z, e in pdm.Vault.CARD_FIELDS:
            le = W.QLineEdit(rec["card"].get(k, ""))
            le.setObjectName("WQ_PdmCard_" + k)
            le.setReadOnly(not mine or k in ("approver", "approver_date"))
            form.addRow(tr(z, e), le)
            self.edits[k] = le
        bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.ok)
        bb.rejected.connect(d.reject)
        self.ok_button = bb.button(W.QDialogButtonBox.Ok)
        self.ok_button.setEnabled(mine)
        if not mine:
            form.addRow(W.QLabel(tr("要改数据卡先检出", "Check out to edit the data card")))
        form.addRow(bb)

    def ok(self):
        v = vault(self.path)
        rec = v.record(self.path)
        changed = {k: le.text().strip() for k, le in self.edits.items()
                   if k not in ("approver", "approver_date") and le.text().strip() != rec["card"].get(k, "")}
        if changed:
            set_card(self.path, **changed)
        self.dlg.accept()

    def show(self):
        self.dlg.show()
        return self


def card_dialog(path=None):
    try:
        p = path or active_file()
        _STATE["card"] = CardDialog(p).show()
        return _STATE["card"]
    except pdm.PdmError as e:
        ASK["warn"](e.text())
        return None


# ---------------------------------------------------------------- 命令

def _icon(name):
    from . import surfeval

    return surfeval.icon(name)


class Cmd:
    def __init__(self, name, zh, en, tip_zh, tip_en, fn, needs_vault=True):
        self.name, self.zh, self.en, self.tz, self.te, self.fn, self.needs = name, zh, en, tip_zh, tip_en, fn, needs_vault

    def GetResources(self):
        return {"Pixmap": _icon(self.name), "MenuText": tr(self.zh, self.en), "ToolTip": tr(self.tz, self.te)}

    def IsActive(self):
        return True

    def Activated(self):
        return self.fn()


COMMANDS = [
    ("WQ_PdmNewVault", "新建库", "New Vault", "选一个文件夹（本机或共享盘）建库", "Create a vault in a folder", new_vault),
    ("WQ_PdmOpenVault", "打开库", "Open Vault", "打开已有的库文件夹", "Open an existing vault", open_vault),
    ("WQ_PdmPanel", "库面板", "Vault Panel", "列出库里的文件：状态、版本、修订版、谁检出了；搜索；右键操作",
     "List vault files with state, version, revision and check-outs", show_panel),
    ("WQ_PdmAdd", "加入库", "Add to Vault", "把当前文档（或选的文件）加入库，存成第 1 版", "Add the file to the vault", add),
    ("WQ_PdmCheckOut", "检出", "Check Out", "加锁：只有你能改，别人只读", "Lock the file for editing", checkout),
    ("WQ_PdmCheckIn", "检入", "Check In", "存成新版本、写说明、解锁", "Store a new version and unlock", checkin),
    ("WQ_PdmUndoCheckOut", "撤销检出", "Undo Check Out", "丢掉没检入的修改，恢复最新版本，解锁",
     "Discard changes and unlock", undo_checkout),
    ("WQ_PdmSubmit", "提交审核", "Submit", "编辑中 → 待审核", "Work in progress → In review", lambda: transition("submit")),
    ("WQ_PdmApprove", "批准", "Approve", "待审核 → 已批准，升修订版", "In review → Released, next revision",
     lambda: transition("approve")),
    ("WQ_PdmReject", "退回", "Reject", "待审核 → 编辑中", "In review → Work in progress", lambda: transition("reject")),
    ("WQ_PdmChange", "变更", "Change", "已批准 → 编辑中（批准后升下一个修订版）", "Released → Work in progress",
     lambda: transition("change")),
    ("WQ_PdmCard", "数据卡", "Data Card", "图号、名称、材料、设计、审核、批准……（标题栏自动填）",
     "Number, name, material, designer, approver… (fills the title block)", card_dialog),
    ("WQ_PdmHistory", "历史", "History", "每个版本和每一步审批；取旧版本、回退", "Versions and workflow history", history_dialog),
    ("WQ_PdmWhereUsed", "用在哪里", "Where Used", "这个文件被哪些装配引用", "Assemblies that reference this file",
     lambda: _run(lambda: show_refs(active_file(), "where"))),
    ("WQ_PdmVerify", "校验库", "Verify Vault", "核历史链、每个版本的指纹、有没有绕过问渠改文件",
     "Check history chain, fingerprints, and out-of-band edits", verify),
]


def register():
    import FreeCADGui as Gui

    for name, zh, en, tz, te, fn in COMMANDS:
        Gui.addCommand(name, Cmd(name, zh, en, tz, te, fn))
    install_guard()
