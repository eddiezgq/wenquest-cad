# 填充分析材料库

每种材料一个目录：OpenFOAM 物性文件（`thermophysicalProperties.poly`、`cpTable`、`kappaTable`、`solidificationProperties`）
加 `material.json`（名字、出处、推荐熔体 / 模具温度）。只收有公开出处、参数齐全的牌号；缺参数的不收，不估。

- `ps_styron678e`：聚苯乙烯 Styron 678E。粘度 Cross-WLF 参数出自 Vietri 2011；Tait、比热、导热表取自
  openInjMoldSim v7.1 的 `tutorials/demo/fill_pack`（GPLv3），该算例和实测型腔压力对照过（问渠预研 `docs/对标实测/模流预研`）。
- 下面四种由 `tools/moldflow_import_mat.py` 从供应商公开的 Moldflow 材料测试报告（Summary 页）照抄生成：Cross-WLF 7 个、
  两域 Tait 13 个、比热表、导热表、密度、推荐料温模温、力学和线胀系数；TnoFlow 取报告的转变温度 Ttrans，
  固相剪切模量取 G12；求解器数值设置（etaMin、etaMax、viscLimEl 等）同聚苯乙烯。比热、导热表只有报告给的点，表外由求解器取端点值。
  - `pp_isofil_kcw4024d`：PP + 20 % 碳酸钙，Sirmax ISOFIL KCW 4024D，报告 MAT9532（Beaumont 实验室，2019）。
  - `pp_isofil_hk30txh0`：PP + 30 % 滑石，Sirmax ISOFIL HK 30 TXH0 NAT01，报告 SN6641（Autodesk Moldflow 实验室，2012）。
  - `pp_isoglass_h3v6009d`：PP + 15 % 玻纤 + 15 % 滑石，Sirmax ISOGLASS H3V 6009D，报告 SN7636（Autodesk Moldflow 实验室）。
  - `pa12_vestamid_cw1688`：PA12（含填料，成分保密），Evonik VESTAMID CW1688 nc，报告 MAT9841（Beaumont 实验室，2020）。
  报告地址见各目录 `material.json` 的 `source_url`。
- `abs_polylac_pa757`：ABS，奇美 Polylac PA757。出处是开放获取论文 Kastelic 等，Polymers 2026, 18, 1310（CC BY 4.0）附录 A：Cross-WLF、两域 Tait 13 个、比热表、导热表、弹性模量、泊松比、线胀系数，论文作者从 Moldex3D 材料库原样取用。论文没给顶出温度和密度，不填；TnoFlow 取 Tait 转变温度 b5；推荐料温、模温取论文的实验条件（240 / 50 °C）。
- PC、POM、PA6：还没找到同一出处里参数齐全的牌号（12-17 继续在查），不收、不估。
- 测试用牛顿流体不在这里，由 `moldflow.newtonian_files()` 生成（标明“不是真材料”）。
