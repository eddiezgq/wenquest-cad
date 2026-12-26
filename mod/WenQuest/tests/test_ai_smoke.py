"""tools/ai_smoke.py（真 AI 冒烟）自己的测试：用假模型，不联网。答对退出 0、记用量；抄错一个数、模型报错都要退出 1。"""

import importlib.util
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FAP = os.environ.get("WQ_FAP_DIR") or ""
TOOL = os.path.join(HERE, "..", "..", "..", "tools", "ai_smoke.py")
pytestmark = pytest.mark.skipif(not os.path.isdir(os.path.join(FAP, "llm_gateway")) or not os.path.isfile(TOOL), reason="要 freecad-ai-parts（WQ_FAP_DIR）")


def _recorded():
    """真模型对同一段原话的回答（freecad-ai-parts 里的录制）"""
    d = os.path.join(FAP, "tests", "recordings", "flange_design")
    for n in sorted(os.listdir(d)):
        with open(os.path.join(d, n), encoding="utf-8") as f:
            r = json.load(f)
        if isinstance(r, dict) and "loads" in (r.get("response") or {}).get("tool_input", {}):
            return r["response"]["tool_input"]
    raise AssertionError("没有录制")


ITEMS = [{"field": "output_torque_cont_nm", "value": 30, "unit": "N·m", "quote": "连续扭矩 30 N·m"},
         {"field": "output_torque_peak_nm", "value": 36, "unit": "N·m", "quote": "峰值扭矩 36 N·m"},
         {"field": "output_speed_rpm", "value": 16, "unit": "rpm", "quote": "输出转速 16 rpm"},
         {"field": "supply.voltage_v", "value": 220, "unit": "V", "quote": "三相交流 220 V 供电"},
         {"field": "supply.phases", "value": 3, "quote": "三相交流"},
         {"field": "supply.current_type", "value": "ac", "quote": "三相交流"}]


@pytest.fixture
def run(monkeypatch, capsys):
    monkeypatch.setattr(sys, "path", [FAP, *sys.path])
    monkeypatch.setenv("WQ_FAP_DIR", FAP)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "not-a-real-key")
    spec = importlib.util.spec_from_file_location("ai_smoke", TOOL)
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    import llm_gateway as G

    def go(first, second):
        def backend(name, model, out):
            class B:
                def __init__(self):
                    self.name, self.model = name, model

                def create(self, *, tools, **_k):
                    if isinstance(out, Exception):
                        raise out
                    M.USED.append((model, 1000, 500))
                    return {"id": "x", "stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "1", "name": tools[0]["name"], "input": out}]}
            B.name = name
            return B
        monkeypatch.setattr(G, "ClaudeMessages", backend("claude", "claude-sonnet-5-5", first))
        monkeypatch.setattr(G, "DeepSeekMessages", backend("deepseek", "deepseek-chat", second))
        monkeypatch.setattr(M, "meter", lambda b: b)
        M.USED.clear()
        code = M.main()
        out = capsys.readouterr().out
        line = next(x for x in out.splitlines() if x.startswith("AI_USAGE "))
        return code, out, json.loads(line[9:])
    return go


def test_right_answers_pass_and_are_paid_for(run):
    code, out, use = run(_recorded(), {"items": ITEMS})
    assert code == 0, out
    assert use == {"product": "wenquest-cad", "calls": 2, "usd": round((1000 * 2 + 500 * 10 + 1000 * 1.32 + 500 * 3.96) / 1e6, 6)}


def test_one_wrong_number_or_a_dead_model_fails(run):
    wrong = [{**x, "value": 60, "quote": x["quote"]} if x["field"] == "output_torque_peak_nm" else x for x in ITEMS]
    code, out, _u = run(_recorded(), {"items": wrong})
    assert code == 1 and "output_torque_peak_nm" in out
    code, out, use = run(RuntimeError("model not found"), {"items": ITEMS})
    assert code == 1 and "model not found" in out and use["calls"] == 1
