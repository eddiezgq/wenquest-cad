# 填充分析算例模板

这里的 OpenFOAM 字典（fvSchemes、fvSolution、空气物性、湍流设置、重力）取自 openInjMoldSim v7.1 的
`tutorials/demo/fill_pack`（https://github.com/krebeljk/openInjMoldSim ，GPLv3），只改了最低压力 `pMin`（10000 → 100 Pa，
因为问渠把型腔里空气的初压取 1 kPa，见 `moldflow.py` 的 `P_AMB`）。问渠 CAD 只把它们当输入文件写进算例，再调用单独的求解器程序。
