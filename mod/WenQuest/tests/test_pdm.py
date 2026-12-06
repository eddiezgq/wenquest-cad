"""PDM 核心（细则-对标SW-10 第三节）：不要 FreeCAD 的测试。每条都是“该发生的一定发生、不该发生的一定不发生”。"""

import hashlib
import json
import os
import zipfile

import pytest

from wenquest import pdm


@pytest.fixture
def user(monkeypatch):
    def as_(name):
        monkeypatch.setenv(pdm.USER_ENV, name)
    as_("甲")
    return as_


@pytest.fixture
def vault(tmp_path, user):
    cfg = pdm.DEFAULT_CONFIG.replace('reviewer: ["*"]', "reviewer: [乙]")
    return pdm.Vault.create(str(tmp_path / "库"), cfg)


def write(v, rel, data):
    p = v.abspath(rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p):
        pdm._set_readonly(p, False)
    with open(p, "wb") as f:
        f.write(data)
    return p


def writable(p):
    import stat

    return bool(os.stat(p).st_mode & stat.S_IWUSR)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def fcstd(links):
    """假的 FCStd：Document.xml 里有 XLink（问渠只读这个）。"""
    import io

    xml = "<Document>" + "".join('<XLink file="{}" stamp="" name="Box"/>'.format(l) for l in links) + \
          '<XLink file="" stamp="" name=""/></Document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Document.xml", xml)
    return buf.getvalue()


def test_revision_letters_skip_I_O():
    nx = pdm.next_revision
    assert nx(None) == "A" and nx("A") == "B" and nx("H") == "J" and nx("N") == "P"
    assert nx("Z") == "AA" and nx("AZ") == "BA" and nx("ZZ") == "AAA"
    assert "I" not in pdm.revision_letters() and "O" not in pdm.revision_letters()


def test_not_a_vault_and_outside(tmp_path, vault):
    with pytest.raises(pdm.PdmError):
        pdm.Vault(str(tmp_path))
    with pytest.raises(pdm.PdmError):
        vault.rel(str(tmp_path / "别处.txt"))
    assert pdm.find_vault(vault.abspath("a/b/c.txt")) == vault.root
    assert pdm.find_vault(str(tmp_path)) is None


def test_lock_second_user_refused(vault, user):
    write(vault, "零件/轴.FCStd", b"v1")
    vault.add("零件/轴.FCStd")
    w = vault.abspath("零件/轴.FCStd")
    assert not writable(w)  # 没检出：只读
    vault.checkout("零件/轴.FCStd")
    assert writable(w)
    user("乙")
    with pytest.raises(pdm.Locked) as e:
        vault.checkout("零件/轴.FCStd")
    assert e.value.user == "甲" and "被 甲 检出" in e.value.zh
    with pytest.raises(pdm.Locked):
        vault.checkin("零件/轴.FCStd")
    with pytest.raises(pdm.Locked):
        vault.undo_checkout("零件/轴.FCStd")
    assert vault.status("零件/轴.FCStd")["checked_out_by"] == "甲"


def test_versions_get_and_rollback(vault, tmp_path):
    data = [b"first", b"second", b"third"]
    write(vault, "p.FCStd", data[0])
    vault.add("p.FCStd", "建")
    for d in data[1:]:
        vault.checkout("p.FCStd")
        write(vault, "p.FCStd", d)
        vault.checkin("p.FCStd", "改")
    rec = vault.record("p.FCStd")
    assert [v["n"] for v in rec["versions"]] == [1, 2, 3]
    assert [v["sha"] for v in rec["versions"]] == [sha(d) for d in data]
    out = str(tmp_path / "v2.FCStd")
    vault.get_version("p.FCStd", 2, out)
    assert open(out, "rb").read() == b"second" and not writable(out)
    # 内容没变的检入不多存版本
    vault.checkout("p.FCStd")
    vault.checkin("p.FCStd")
    assert len(vault.record("p.FCStd")["versions"]) == 3
    # 回退到第 2 版 → 第 4 版 = 第 2 版，第 3 版还在
    vault.checkout("p.FCStd")
    vault.rollback("p.FCStd", 2)
    rec = vault.record("p.FCStd")
    assert len(rec["versions"]) == 4 and rec["versions"][3]["sha"] == sha(b"second")
    assert open(vault.abspath("p.FCStd"), "rb").read() == b"second"
    vault.get_version("p.FCStd", 3, out)
    assert open(out, "rb").read() == b"third"


def test_undo_checkout_restores(vault):
    write(vault, "p.txt", b"orig")
    vault.add("p.txt")
    vault.checkout("p.txt")
    write(vault, "p.txt", b"scribbled")
    vault.undo_checkout("p.txt")
    assert open(vault.abspath("p.txt"), "rb").read() == b"orig"
    assert vault.lock_owner("p.txt") is None and len(vault.record("p.txt")["versions"]) == 1


def test_tampered_archive_refused(vault, tmp_path):
    write(vault, "p.txt", b"good")
    vault.add("p.txt")
    a = vault._archive(vault.record("p.txt"), 1)
    pdm._set_readonly(a, False)
    with open(a, "wb") as f:
        f.write(b"evil")
    with pytest.raises(pdm.PdmError) as e:
        vault.get_version("p.txt", 1, str(tmp_path / "x.txt"))
    assert "指纹" in e.value.zh
    assert any(p[2].startswith("版本副本被改过") for p in vault.verify())


def test_bypass_detected(vault):
    write(vault, "p.txt", b"good")
    vault.add("p.txt")
    write(vault, "p.txt", b"changed behind PDM's back")
    assert any("绕过" in p[2] for p in vault.verify())


def test_workflow_roles_and_revisions(vault, user):
    write(vault, "p.FCStd", b"1")
    vault.add("p.FCStd")
    assert vault.transitions("p.FCStd") == ["submit"]
    vault.checkout("p.FCStd")
    with pytest.raises(pdm.PdmError):
        vault.transition("p.FCStd", "submit")  # 先检入
    vault.checkin("p.FCStd")
    with pytest.raises(pdm.PdmError):
        vault.transition("p.FCStd", "approve")  # 不在待审核
    vault.transition("p.FCStd", "submit", "请审")
    with pytest.raises(pdm.PdmError) as e:
        vault.transition("p.FCStd", "approve")  # 甲不是审核者
    assert "权限" in e.value.zh
    user("乙")
    assert set(vault.transitions("p.FCStd")) == {"approve", "reject"}
    vault.transition("p.FCStd", "reject", "尺寸不对")
    user("甲")
    vault.transition("p.FCStd", "submit")
    user("乙")
    rec = vault.transition("p.FCStd", "approve", "可以")
    assert rec["state"] == "released" and rec["revision"] == "A"
    assert rec["card"]["approver"] == "乙"
    assert not writable(vault.abspath("p.FCStd"))
    user("甲")
    with pytest.raises(pdm.PdmError):
        vault.checkout("p.FCStd")  # 已批准不能检出
    vault.transition("p.FCStd", "change", "加一个孔")
    vault.checkout("p.FCStd")
    write(vault, "p.FCStd", b"2")
    vault.checkin("p.FCStd")
    vault.transition("p.FCStd", "submit")
    user("乙")
    assert vault.transition("p.FCStd", "approve")["revision"] == "B"
    events = [e["event"] for e in vault.history("p.FCStd")]
    assert events == ["add", "checkout", "unlock", "transition:submit", "transition:reject", "transition:submit", "transition:approve",
                      "transition:change", "checkout", "checkin", "transition:submit", "transition:approve"]
    tv = vault.title_values("p.FCStd")
    assert tv["rev_mark"] == "B" and tv["rev_sign"] == "乙" and tv["approver"] == "乙" and tv["designer"] == "甲"


def test_self_approve_refused(tmp_path, user):
    v = pdm.Vault.create(str(tmp_path / "v"))  # 默认：人人都是审核者，但不能批自己的
    write(v, "p.txt", b"1")
    v.add("p.txt")
    v.transition("p.txt", "submit")
    with pytest.raises(pdm.PdmError) as e:
        v.transition("p.txt", "approve")
    assert "自己" in e.value.zh
    user("乙")
    assert v.transition("p.txt", "approve")["revision"] == "A"


def test_history_chain_detects_edit(vault):
    write(vault, "p.txt", b"1")
    vault.add("p.txt")
    vault.checkout("p.txt")
    write(vault, "p.txt", b"2")
    vault.checkin("p.txt", "第二版")
    assert vault.verify_history() == []
    hp = vault._history_path()
    lines = open(hp, encoding="utf-8").read().splitlines()
    e = json.loads(lines[2])
    e["user"] = "冒名"
    lines[2] = json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    open(hp, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    assert vault.verify_history() == [(3, "内容被改过 / entry modified")]
    # 删掉一条：后面那条的链断了
    lines = open(hp, encoding="utf-8").read().splitlines()
    del lines[2]
    open(hp, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    assert vault.verify_history()[0][0] == 3 and "链断了" in vault.verify_history()[0][1]


def test_card_rules(vault, user):
    write(vault, "p.txt", b"1")
    vault.add("p.txt")
    with pytest.raises(pdm.PdmError):
        vault.set_card("p.txt", material="钢")  # 没检出
    vault.checkout("p.txt")
    vault.set_card("p.txt", material="S235JR", drawing_number="WQ-001")
    with pytest.raises(pdm.PdmError):
        vault.set_card("p.txt", approver="我")
    vault.checkin("p.txt")
    c = vault.record("p.txt")["card"]
    assert c["material"] == "S235JR" and c["drawing_number"] == "WQ-001" and c["designer"] == "甲"


def test_references_where_used_and_warnings(vault, user):
    for n in ("p1", "p2", "p3"):
        write(vault, "零件/{}.FCStd".format(n), fcstd([]))
    write(vault, "装配/A.FCStd", fcstd(["../零件/p1.FCStd", "../零件/p2.FCStd", "../零件/p3.FCStd"]))
    vault.add("零件/p1.FCStd")
    vault.add("零件/p2.FCStd")
    vault.add("装配/A.FCStd")
    assert vault.contains("装配/A.FCStd") == ["零件/p1.FCStd", "零件/p2.FCStd", "零件/p3.FCStd"]
    assert vault.where_used("零件/p1.FCStd") == ["装配/A.FCStd"]
    user("乙")
    vault.checkout("零件/p2.FCStd")
    user("甲")
    vault.checkout("装配/A.FCStd")
    w = vault.checkin_warnings("装配/A.FCStd")
    msgs = {r: z for r, z, _e in w}
    assert set(msgs) == {"零件/p2.FCStd", "零件/p3.FCStd"}
    assert "被 乙 检出" in msgs["零件/p2.FCStd"] and "不在库里" in msgs["零件/p3.FCStd"]


def test_search(vault, user):
    for n, num in (("轴", "WQ-1"), ("齿轮", "WQ-2"), ("箱体", "WQ-3")):
        write(vault, n + ".txt", n.encode())
        vault.add(n + ".txt", card={"drawing_number": num})
    vault.transition("齿轮.txt", "submit")
    user("乙")
    vault.transition("齿轮.txt", "approve")
    assert [s["name"] for s in vault.search("WQ-2")] == ["齿轮"]
    assert [s["name"] for s in vault.search("state=released")] == ["齿轮"]
    assert [s["name"] for s in vault.search("state=已批准")] == ["齿轮"]
    assert [s["name"] for s in vault.search("revision=A")] == ["齿轮"]
    assert len(vault.search("")) == 3 and vault.search("不存在") == []


def test_lock_race_exactly_one_winner(vault):
    """20 个进程同时抢锁，重复多次，每次正好 1 个赢（细则第三节“抢锁”）。"""
    write(vault, "p.txt", b"x")
    vault.add("p.txt")
    if pdm.python_exe() is None:
        pytest.skip("找不到 python 解释器")
    wins = pdm.race(vault.root, "p.txt", 20, int(os.environ.get("WQ_PDM_RACE_ROUNDS", "10")))
    assert set(wins) == {1}, wins
    assert vault.lock_owner("p.txt") is None
