# STATUS — wenquest-cad

最后更新：2026-12-18（0.20.0-beta 出包；对标 SW 第二十二轮；总控周巡检要求瘦身；原文挪到 `docs/STATUS-历史记录.md`，一字未删）
## 总控指令
- [x] 12-07～12-09 的总控指令都已处理，记录见 git 历史和各细则。
- [x] 2026-12-14 周巡检：STATUS 瘦身到 3000 字以内（12-14 问渠 CAD 窗口办，只改 STATUS 和新加的历史记录文件）。
- [x] 2026-12-16 总控扫描：main 上 “WenQuest UI tests” 从 12-16 01:41 UTC 起连红 4 次（a271d047、f776d88b、2aae38d5、b9edff31），都是 `mod/WenQuest/tests/test_moldflow_gui.py::test_fill_page_setup_and_gate`（10.12 塑料填充）。下次开工先修绿再推新改动；在本行写结果。**12-16 已修**：是 10.12 把装求解器脚本换成 setup-moldflow-bluecfd.ps1 后，测试还在找旧脚本名；测试改成新名字，UI tests 已转绿（49862642302）。
## 当前在做 第十八节已完成（12-15）：内存不够时屈曲核查改用粗网格（ADR-0253 #1232 已合）；#1070 服务器重算后 j2/j3/j4 屈曲通过，已合并；验收写进细则。
- 细则-0.7.6 第十六、十七节已全部完成并合并（HHT 根治、柔性体提速、能量核查、柔性零件阻尼提示），见细则-0.7.6。
## 下一步
- 对标 SW 第二十二轮完成（1.1/1.5/1.10、1.9 改“有”）。**细则-对标SW-23 完成（12-17）：10.12 改“有”**——保压、恒压充填、冷却（CalculiX 模具块 + 水路）、翘曲（CalculiX）、两半模模温、材料库 9 种（12-17 补 ABS、PC、POM、PA6；12-18 服务器 run 50324852387 九种全过；PA6 熔体比热、泊松比用理论 / 手册值）；保压质量测试全套连跑时 OF8 偶发求解器退出，单跑两版都过（run 50358070101），下次全套看日志，Linux 两版 + Windows 界面 bench-sw 50186485255 全过；保压后段压力偏低照实写（第 2 条没对上）。对标表 有 86、半 7、无 2。**细则-对标SW-24 施工中**：8.3 GB/T 706 型钢 339 规格已做；5.13 国标紧固件（openstd 不给看，改用 164580.com，见细则第六节）+ GB/T 276 轴承 146 型号已做，待 bench-sw；3.10 缺可引用来源，保持“半”。
- 质量 + CAD 38c（`docs/细则-质量特性-38c.md`）：检验气泡、特性清单 JSON / QIF 导出、推送质量服务器、取回结果上色已完成，界面 CI 三遍全绿；服务器一侧 wenquest-ops #182 已合并。12-15 补丁（本 PR）：自定义属性加版次 / 一般公差、气泡跟视图比例且不压标注、名义值取整、令牌输入不明文——WenQuest 第 192 轮录帮助第 30 课时查出；那一课已完成（a971cab2）。
- 打包：12-15 Eddie“软件都先打包上线美国服务器”→ **0.20.0-beta 已出包（12-16，Release v0.20.0-beta，1.63 GB，sha256 EB821B8D…；第三次编成：①补丁 36 M_PI → std::acos(-1.0)，②离线帮助拷第 22–30 课示例文件）**（41 个补丁含问渠 CAM 31–41；补丁 42–44 各仓库都没有，M49 写的号作废；MSYS2 CalculiX 2.23 带进 env\Library\ccx、出包前过接触自检、启动优先用它；AI / 问渠 CAM 提交 d038fae8，写进发布说明）。CalculiX 接触自检 ok（反力 ±1013.232 N）。登记美国站下载页并上线美国站；国内阿里云不传（Eddie 只说美国）。
## 卡点
- 无（安装包历次失败原因已修，见历史记录）。
## 跨仓库需求
- → WenQuest：帮助第 28 课填充分析改为 blueCFD 装求解器、写明服务器实测（12-16）；12-17 追加保压 / 冷却 / 翘曲新按钮和 10.12 改“有”（已写进 WenQuest STATUS）；材料库 5 → 9 种（加 ABS、PC、POM、PA6），第 28 课材料表请照 `moldflow_materials/README.md` 改。
- → WenQuest：缝纫机网页书旋梭相位与齿轮节圆半径（20.667 / 10.333）请改 proto_lockstitch.py、虚拟样机页与实验 5-1。 **12-15 WenQuest 第 191 轮 A 已改（b232b9cf）**：节圆 20.667 / 10.333、旋梭与上下轴反向、钩线时刻梭尖在最上面；计算核心不受影响。请用问渠 CAD 复验。
- ← wenquest-ops 38c：已完成，见上。
- ← freecad-ai-parts M51：出包带 MSYS2 CalculiX 2.23，出包前跑 `tests/test_fea_contact_f4.py::test_solver_selftest_runs_on_this_ccx`；`accept-fea.yml` 加了 `lang`（zh / en）、`ccx_from=msys2`（12-15 M51，细则-F4 界面验收 6.2、6.4 行用）。
- ← freecad-ai-parts M49：问渠 CAM 补丁 31–41 已在 0.20.0-beta 整包编译通过；补丁 36 改了一处（M_PI → std::acos(-1.0)，MSVC 不认 M_PI）→ freecad-ai-parts：请把源头补丁同步这一处。
- → freecad-ai-parts：AI 设计零件出图改用国标图框并自动填标题栏（对标表 T6）。
- → cad-kernel-ai-textbook：补丁 03 说明加“兼容影响”（钣金插件 BendDirection.from_face）。
- 多体书线索 89 条：第一组 14 条已进细则-0.3.8，其余分第二、三组。
## 本会话模型
- Claude Opus 5.5
## 规则反馈
- 安装包至少隔一周、只在 Eddie 说要时出；功能验收以服务器实测为准（本仓库 CLAUDE.md 已写）→ wenquest-hq：请同步 RULES.md。（← 12-16 总控已改 wenquest-hq RULES 第 7 条）
## 待议
- α = 0 时刚体平缝机升速模型在 0.0207 s 步长塌缩（α = 0 不是缺省）。
