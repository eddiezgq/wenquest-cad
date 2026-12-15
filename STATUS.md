# STATUS — wenquest-cad

最后更新：2026-12-15（对标 SW 第二十二轮；总控周巡检要求瘦身；原文挪到 `docs/STATUS-历史记录.md`，一字未删）
## 总控指令
- [x] 12-07～12-09 的总控指令都已处理，记录见 git 历史和各细则。
- [x] 2026-12-14 周巡检：STATUS 瘦身到 3000 字以内（12-14 问渠 CAD 窗口办，只改 STATUS 和新加的历史记录文件）。
## 当前在做 第十八节已完成（12-15）：内存不够时屈曲核查改用粗网格（ADR-0253 #1232 已合）；#1070 服务器重算后 j2/j3/j4 屈曲通过，已合并；验收写进细则。
- 细则-0.7.6 第十六、十七节已全部完成并合并（HHT 根治、柔性体提速、能量核查、柔性零件阻尼提示），见细则-0.7.6。
## 下一步
- 对标 SolidWorks 第二十二轮（`docs/细则-对标SW-22.md`，12-15 Eddie“按建议”）：剩下 14 行逐行定去向；1.1、1.5、1.10 服务器复核后改“有”（bench-sw 进行中）；3.10、5.13、8.3 暂定 C（等国标原文）、6.13、10.5 定 C（DWG 许可）；1.9 术语自查、10.12 Windows 原生求解器待 Eddie 确认。
- 第十四轮塑料填充（10.12）：Linux 服务器验收全过；Windows 服务器验不了（WSL1），等 Eddie 定怎么验。
- 质量 + CAD 38c（`docs/细则-质量特性-38c.md`）：检验气泡、特性清单 JSON / QIF 导出、推送质量服务器、取回结果上色已完成，界面 CI 三遍全绿；服务器一侧 wenquest-ops #182 已合并。
- 打包：两次至少隔一周、只在 Eddie 说要时出；下次出包要带：MSYS2 CalculiX 2.23（过接触自检）、问渠 CAM 补丁 31–44、AI 固定提交 ≥ 25d46c6、安装包写问渠 CAM 提交号。
## 卡点
- 无（安装包历次失败原因已修，见历史记录）。
## 跨仓库需求
- → WenQuest：缝纫机网页书旋梭相位与齿轮节圆半径（20.667 / 10.333）请改 proto_lockstitch.py、虚拟样机页与实验 5-1。
- ← wenquest-ops 38c：已完成，见上。
- ← freecad-ai-parts M51：出包带 MSYS2 CalculiX 2.23，出包前跑 `tests/test_fea_contact_f4.py::test_solver_selftest_runs_on_this_ccx`；`accept-fea.yml` 加了 `lang`（zh / en）、`ccx_from=msys2`（12-15 M51，细则-F4 界面验收 6.2、6.4 行用）。
- ← freecad-ai-parts M49：问渠 CAM 补丁 31–44 随下个测试版整包编译验证（36、37、42 是 C++）。
- → freecad-ai-parts：AI 设计零件出图改用国标图框并自动填标题栏（对标表 T6）。
- → cad-kernel-ai-textbook：补丁 03 说明加“兼容影响”（钣金插件 BendDirection.from_face）。
- 多体书线索 89 条：第一组 14 条已进细则-0.3.8，其余分第二、三组。
## 本会话模型
- Claude Opus 5.5
## 规则反馈
- 安装包至少隔一周、只在 Eddie 说要时出；功能验收以服务器实测为准（本仓库 CLAUDE.md 已写）→ wenquest-hq：请同步 RULES.md。
## 待议
- α = 0 时刚体平缝机升速模型在 0.0207 s 步长塌缩（α = 0 不是缺省）。
