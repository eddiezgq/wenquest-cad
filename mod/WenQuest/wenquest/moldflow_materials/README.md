# 填充分析材料库

每种材料一个目录：OpenFOAM 物性文件（`thermophysicalProperties.poly`、`cpTable`、`kappaTable`、`solidificationProperties`）
加 `material.json`（名字、出处、推荐熔体 / 模具温度）。只收有公开出处、参数齐全的牌号；缺参数的不收，不估。
同一牌号的参数可以来自几份公开资料（都要是该牌号、该厂家的数据，逐项写明出处）；从官方曲线读数、拟合要写明方法和误差。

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
- `pc_makrolon2405`：PC，科思创 Makrolon 2405，全部是科思创公开的数据，分三处：两域 Tait 10 个系数和弹性模量 2400 MPa 出自 Turk & Svenšek, Polymers 2023, 15, 2841（CC BY 4.0）表 A1、附录 C（注明科思创提供）；比热、导热各 10 点从同文图 A2（科思创材料表征报告的折线）按位置读出折线转折点（温度 ±1 °C、数值 <0.5 %）；粘度从科思创官方 Makrolon 2405 粘度曲线矢量 PDF（290/300/310 °C）取 111 点，固定 D2 = b5、A2 = 51.6 K、D3 = 0 拟合 n、τ*、D1、A1，均方根误差 0.008 %。泊松比 0.38 取科思创 Makrolon 板材数据表，线胀系数取 2405 数据表。推荐 300 / 80 °C；没给顶出温度、密度，不填。
- POM、PA6：还没找到参数齐全的公开数据（POM 有一份 CC BY 预印本给了粘度、Tait、比热和潜热，缺熔体导热；PA6 缺得更多），不收、不估，继续找。
- 测试用牛顿流体不在这里，由 `moldflow.newtonian_files()` 生成（标明“不是真材料”）。
