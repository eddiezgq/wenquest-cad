"""细则-对标SW-23：问渠流程用真材料、冷模时充填发散，逐项换设法找原因。
用法：python3 tools/moldflow_variant.py <变体名> <工作目录>；结果一行 JSON（算到哪、充满多少、退出码、用时）。"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mod", "WenQuest"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mod", "WenQuest", "tests"))
from test_moldflow import box_stl
from wenquest import moldflow as MF

# 基线：40 × 2 × 2 直条、聚苯乙烯、料 230 °C、模 50 °C、1 s 充满、粗网格、自动出气口
BASE = {"level": "coarse", "Q": 0.16, "T_mold": 50.0, "gate_r": None, "h_mold": 1250.0, "p_air": None, "vents": None}
VARIANTS = {
    "base": {},
    "isothermal": {"T_mold": 230.0},          # 模温 = 料温：不冷却
    "hot_mold": {"T_mold": 150.0},            # 模温高于转变温度：不固化
    "low_h": {"h_mold": 100.0},               # 换热弱
    "big_gate": {"gate_r": 1.0},              # 浇口半边长 1 mm（整个端面 2 × 2）
    "no_vent": {"vents": []},
    "air_atm": {"p_air": 1e5},
    "medium": {"level": "medium"},
    "elastic_off": {"_viscLimEl": "1e30"},
    "eta_max_low": {"_etaMax": "1e5"},
    "fast": {"Q": 1.6},                        # 0.1 s 充满
    # 第二批（49911218931 之后）：空气初始按模温（_air_mold）为底，叠加其它改法
    "airT": {"_air_mold": True},
    "airT_atm": {"_air_mold": True, "p_air": 1e5},
    "airT_atm_eta": {"_air_mold": True, "p_air": 1e5, "_etaMax": "1e5"},
    "airT_atm_eta_medium": {"_air_mold": True, "p_air": 1e5, "_etaMax": "1e5", "level": "medium"},
    "airT_atm_eta_fast": {"_air_mold": True, "p_air": 1e5, "_etaMax": "1e5", "Q": 1.6},
    "airT_atm_eta_novent": {"_air_mold": True, "p_air": 1e5, "_etaMax": "1e5", "vents": []},
    "airT_atm_eta_gate": {"_air_mold": True, "p_air": 1e5, "_etaMax": "1e5", "gate_r": 1.0},
    "airT_medium": {"_air_mold": True, "level": "medium"},
    # 第三批：1 kPa 空气（缺省）+ 空气按模温 + 粘度上限 1e5（12-16 定的缺省）
    "airT_eta": {"_air_mold": True, "_etaMax": "1e5"},
    "airT_eta_medium": {"_air_mold": True, "_etaMax": "1e5", "level": "medium"},
    "airT_eta_fast": {"_air_mold": True, "_etaMax": "1e5", "Q": 1.6},
    "airT_eta_vent": {"_air_mold": True, "_etaMax": "1e5", "vents": None},
    # 第四批：同第三批，但不留出气口（问渠缺省 vents=[]，靠 1 kPa 空气近似“从分型面跑掉”）
    "nv": {"_air_mold": True, "_etaMax": "1e5", "vents": []},
    "nv_medium": {"_air_mold": True, "_etaMax": "1e5", "vents": [], "level": "medium"},
    "nv_fast": {"_air_mold": True, "_etaMax": "1e5", "vents": [], "Q": 1.6},
}


def main(name, work):
    v = dict(BASE)
    v.update(VARIANTS[name])
    os.makedirs(work, exist_ok=True)
    if v.get("_air_mold"):
        os.environ["WQ_AIR_T"] = "mold"
    stl = box_stl(os.path.join(work, "b.stl"), 40, 2, 2)
    kw = {k: v[k] for k in ("Q", "T_mold", "h_mold") if v.get(k) is not None}
    if v["gate_r"] is not None:
        kw["gate_r"] = v["gate_r"]
    if v["p_air"] is not None:
        kw["p_air"] = v["p_air"]
    s = MF.make_setup(stl=stl, inside=(20.013, 1.011, 1.007), gates=[(0, 1, 1, -1, 0, 0)], vents=v["vents"],
                      cell=MF.cell_size(2.0, v["level"]), volume=160, material="ps_styron678e", T_melt=230.0, nproc=1, **kw)
    case = MF.write_case(s, os.path.join(work, "c"))
    for key, f in (("_viscLimEl", "solidificationProperties"), ("_etaMax", "thermophysicalProperties.poly")):
        if key in v:
            p = os.path.join(case, "constant", f)
            with open(p, encoding="utf-8") as fh:
                txt = fh.read()
            txt = re.sub(rf"^(\s*){key[1:]}\s+[^;\n]+;", rf"\g<1>{key[1:]} {v[key]};", txt, flags=re.MULTILINE)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(txt)
    t0 = time.time()
    rc = MF.run(case, poll=2.0, timeout=3 * 3600)
    _, t, frac = MF.progress(case)
    print(json.dumps({"variant": name, "rc": rc, "t": t, "filled": frac, "s": round(time.time() - t0)}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
