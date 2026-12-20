# 填充分析材料库

每种材料一个目录：OpenFOAM 物性文件（`thermophysicalProperties.poly`、`cpTable`、`kappaTable`、`solidificationProperties`）
加 `material.json`（名字、出处、推荐熔体 / 模具温度）。只收有公开出处、参数齐全的牌号；缺参数的不收，不估（12-17 Eddie：实在找不到的单项可用理论 / 手册值，写进 `supplemented`）。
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
- `pom_hostaform_c9021`：POM，塞拉尼斯 Hostaform C 9021，全部是塞拉尼斯公开的数据：CAMPUS 数据表（2024 版，矢量图）粘度 180/200/220 °C 拟合 Cross-WLF（D2 = 213.15 K、A2 = 51.6 K 固定，误差均方根 0.67 %），pvT 六条线拟合两域 Tait 13 个（误差 5e-7），熔体导热 0.155、顶出 127 °C、23 °C 动态剪切模量 865 MPa；2018 版数据表熔体比热 2210、ISO 294 料温 205 / 模温 90 °C；产品手册 20 °C 导热 0.31、比热 1.47 kJ/(kg·K)，图 39 焓曲线（含熔融潜热）拟合成比热表，对正文焓值差 −0.7 %。导热只有 20 °C 和熔体两点，中间线性。没有泊松比，不算翘曲。读数和脚本见 `docs/对标实测/材料曲线/`。
- `pa6_ultramid_b3s`：PA6，巴斯夫 Ultramid B3S。粘度、两域 Tait 拟合自 CAMPUS 数据表矢量曲线（误差 0.58 % / 0.06 %），顶出 145 °C、推荐 260 / 60 °C；室温比热 1700、模量 3500 MPa、线胀出自巴斯夫数据表；导热取开放论文对 B3S 的实测（Polymers 2024, 16, 1265）；结晶潜热 62 J/g 由开放论文 B3S 冷却 DSC 曲线积分（Nanomaterials 2021, 11, 2127）。**两项用理论/手册值**（Eddie 12-17：找不到就按理论值）：熔体比热取 ATHAS 尼龙 6 熔体推荐值（NIST 免费的 J. Phys. Chem. Ref. Data 1983），泊松比 0.39 取手册值；在 `material.json` 的 `supplemented` 里标明。
- `ps_styron678e_relax`：聚苯乙烯 Styron 678E，**比容随冷却速率松弛**（细则-对标SW-26）。原样取自 Krebelj、Halilovič、Mole 2019（Int J Adv Manuf Technol 103:1175）公开的算例 openInjMoldDyMSimAmClr v1.0 `tutorials/relaxVolume`（GPL-3.0，Zenodo 10.5281/zenodo.4308518）：状态方程 taitTg（松弛时间 2 s，WLF 平移）、作者重新拟合的两域 Tait、线性比热、固化参数；粘度同 Vietri 2011。只把文件里注释掉的 b7–b9 打开为 0（求解器不读，问渠按两域 Tait 估质量时用）。要 wq26 版求解器。作者用同一模具的实测型腔压力验证；问渠复现：近端测点保压 1–6 s 差 ≤ 6 %，远端低 12–34 %（作者模型本身的残差，见细则-26）。
- 测试用牛顿流体不在这里，由 `moldflow.newtonian_files()` 生成（标明“不是真材料”）。
