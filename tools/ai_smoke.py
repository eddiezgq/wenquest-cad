"""问渠 CAD 的真 AI 冒烟（总控指令 2026-12-26，自我维护第 1 期）：走产品自己的 AI 代码，真调用 2 次。

由 freecad-ai-parts 的“AI smoke (products)”工作流每晚检出本仓库来跑；本仓库不放密钥，自己的 CI 不跑它。
问渠 CAD 的 AI 代码在 freecad-ai-parts：取环境变量 WQ_FAP_DIR，没有就取本仓库的上一级目录（那个工作流就是这样摆的）。

1. AI 设计零件的第一步（assist.part_loop，用 Claude）：把示范臂 J3 法兰的需求原话列成设计条件，代码逐项核对。
2. 选型的一句话需求（engine.requirement_parse，有 DeepSeek 密钥就用 DeepSeek，否则 Claude）：读出扭矩、转速、供电。

能抓住：模型下线或改名、接口变了、强制调用工具被拒、模型不按格式答、数抄错、密钥失效。抓不住：界面问题（归每晚“真用一遍”）。
最后打印一行 AI_USAGE {"product": …, "calls": n, "usd": x}；两次都对退出 0。密钥只从环境变量 ANTHROPIC_API_KEY / DEEPSEEK_API_KEY 读，不打印。
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
FAP = Path(os.environ.get("WQ_FAP_DIR") or HERE.parents[2])
NEED = {"anthropic": "anthropic", "httpx": "httpx", "yaml": "pyyaml", "jsonschema": "jsonschema", "numpy": "numpy", "pint": "pint", "referencing": "referencing"}
# 美元 / 百万词元（输入, 输出）。Claude 与 WenQuest booklib/wqbooks/ai/llm.py 同一张表（2026-12-25 核对）；
# DeepSeek 按官网价目表里最贵的一档（deepseek-v4-pro 高峰价，2026-12-26 查）；表里没有的按全表最贵的算，宁可多记
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "deepseek-chat": (1.32, 3.96)}
SENTENCE = "六轴机械臂肘关节，连续扭矩 30 N·m，峰值扭矩 36 N·m，输出转速 16 rpm，三相交流 220 V 供电。"
USED: list[tuple[str, int, int]] = []


def cost(model: str, tin: int, tout: int) -> float:
    pi, po = PRICES.get(model, max(PRICES.values()))
    return (tin * pi + tout * po) / 1e6


def meter(backend):
    """记下这一家每次回答用的词元（产品代码不返回用量，在客户端外面量）"""
    if backend.name == "claude":
        stream = backend._client.messages.stream

        class Metered:
            def __init__(self, **kw):
                self.cm = stream(**kw)

            def __enter__(self):
                st = self.cm.__enter__()
                final = st.get_final_message

                def get():
                    m = final()
                    USED.append((backend.model, m.usage.input_tokens, m.usage.output_tokens))
                    return m
                st.get_final_message = get
                return st

            def __exit__(self, *a):
                return self.cm.__exit__(*a)
        backend._client.messages.stream = Metered
    else:
        import httpx

        class Tap(httpx.HTTPTransport):
            def handle_request(self, request):
                r = super().handle_request(request)
                r.read()
                try:
                    u = r.json().get("usage") or {}
                    USED.append((backend.model, int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))))
                except ValueError:
                    pass
                return r
        if backend.transport is None:
            backend.transport = Tap()
    return backend


def design_conditions(gw) -> list[str]:
    from assist import flange_design as F
    from assist import part_loop as L
    from assist.llm import GatewayClient
    from kb.library import JsonLibrary

    text = (FAP / "examples/ai-design/cobot-j2-flange/requirement.txt").read_text(encoding="utf-8")
    r = GatewayClient(gateway=gw).complete(L.conditions_request(F, text, gw.backends[0].model))
    c, rejected, missing, _q = F.check_conditions(r["tool_input"], text, JsonLibrary(FAP / "data" / "library"))
    bad = [f"退回：{x}" for x in rejected] + [f"缺：{x}" for x in missing]
    torque = sorted(x["torque_nm"] for x in c.get("loads", []))
    for what, got, want in (("两个工况的扭矩", torque, [89.5, 284.0]), ("安全系数", c.get("required_safety"), 1.5), ("材料", c.get("material"), "45-QT")):
        if got != want:
            bad.append(f"{what}：读成 {got}，应是 {want}")
    return bad


def requirement(gw) -> list[str]:
    from engine import requirement_parse as P

    out = P.parse(SENTENCE, gw, model=gw.backends[0].model)
    q = out.get("requirement") or {}
    want = {"output_torque_cont_nm": 30, "output_torque_peak_nm": 36, "output_speed_rpm": 16}
    bad = [f"{k}：读成 {q.get(k)}，应是 {v}" for k, v in want.items() if q.get(k) != v]
    if (q.get("supply") or {}).get("voltage_v") != 220:
        bad.append(f"供电：读成 {q.get('supply')}")
    return bad


def main() -> int:
    import importlib.util

    if not (FAP / "assist" / "part_loop.py").is_file():
        print(f"没有 freecad-ai-parts：{FAP}（用 WQ_FAP_DIR 指定）")
        return 2
    lack = [pkg for mod, pkg in NEED.items() if importlib.util.find_spec(mod) is None]
    if lack:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", *lack], check=True)
    sys.path.insert(0, str(FAP))
    from llm_gateway import ClaudeMessages, DeepSeekMessages, Gateway

    second = DeepSeekMessages if os.environ.get("DEEPSEEK_API_KEY") else ClaudeMessages
    failed = False
    for name, make, job in (("AI 设计零件：列设计条件", ClaudeMessages, design_conditions), ("选型：一句话需求", second, requirement)):
        who = make.name
        try:
            b = meter(make())
            who = f"{b.name} {b.model}"
            bad = job(Gateway([b]))                                  # 只用这一家，不自动换：换了就看不出哪家坏了
        except Exception as ex:  # noqa: BLE001 — 冒烟：什么错都要报出来，接着跑下一项
            bad = [f"{type(ex).__name__}: {str(ex)[:500]}"]
        print(f"{'没过' if bad else '通过'}  {name}（{who}）" + "".join(f"\n    {x}" for x in bad), flush=True)
        failed |= bool(bad)
    print("AI_USAGE " + json.dumps({"product": "wenquest-cad", "calls": len(USED), "usd": round(sum(cost(*u) for u in USED), 6)}))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
