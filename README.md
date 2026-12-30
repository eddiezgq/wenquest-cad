# 问渠 CAD

基于 FreeCAD 的自用发行版。方案：`docs/问渠CAD方案.md`；在 Windows 上构建：`使用说明.md`。

- **主线是 FreeCAD 26.3（2026-12-30 起）**：补丁在 `patches/26.3/`（FreeCAD 51 个、OCCT 6 个、装配求解器 1 个），安装包由 `installer.yml` 在服务器上打。`patches/` 顶层那套是 1.1.4 的，只修错，不加新补丁。
- `build-wqcad.ps1`（1.1.4，本机构建的老办法，不再更新）：取 FreeCAD 1.1.4 → 打 `patches/` 里的 27 个补丁（来自《FreeCAD 内核解密、验证与修正》）→ pixi 编译安装 → 测试 → 桌面快捷方式。
- `tests/`：本书的 FreeCAD 测试；`run_book_tests.py`：在 FreeCADCmd 里逐个运行。
- `branding.xml`：窗口标题。
