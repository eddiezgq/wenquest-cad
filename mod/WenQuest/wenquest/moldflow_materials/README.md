# 填充分析材料库

每种材料一个目录：OpenFOAM 物性文件（`thermophysicalProperties.poly`、`cpTable`、`kappaTable`、`solidificationProperties`）
加 `material.json`（名字、出处、推荐熔体 / 模具温度）。只收有公开出处、参数齐全的牌号；缺参数的不收，不估。

- `ps_styron678e`：聚苯乙烯 Styron 678E。粘度 Cross-WLF 参数出自 Vietri 2011；Tait、比热、导热表取自
  openInjMoldSim v7.1 的 `tutorials/demo/fill_pack`（GPLv3），该算例和实测型腔压力对照过（问渠预研 `docs/对标实测/模流预研`）。
- 测试用牛顿流体不在这里，由 `moldflow.newtonian_files()` 生成（标明“不是真材料”）。
