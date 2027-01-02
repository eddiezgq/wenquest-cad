# CalculiX Windows 版：修 SPOOLES 的整数溢出

依据：freecad-ai-parts `docs/wenquest-fea/细则-F26.md` 决定 3（2027-01-02 Eddie“按建议”）。

- **毛病**：直接法求解库 SPOOLES 2.2 的 `I2Ohash/src/util.c` 把两个波前编号相乘。波前数超过 46341 时乘积超出 32 位，数组下标变负，程序崩溃（0xC0000005，没有错误信息）。二阶四面体实体约 36 万节点就会碰到。
- **现成补丁为什么没用**：MSYS2 的 `spooles.patch` 改用 `long int`，它在 Linux 上是 64 位，在 Windows 上仍是 32 位。
- **这里的改法**：`fix-int64.sh` 把补丁后的那三处改成 `long long`，别的不动；用 MSYS2 原配方编译 SPOOLES 和 CalculiX 2.23。
- **另一处不同**：不编 PaStiX（`no-pastix.sh`）。它在 Windows 上会崩，问渠一直明写 SPOOLES；算例没写求解器时，这一版缺省就是 SPOOLES。
- **怎么编**：手动运行工作流 `build-ccx.yml`。产物 `wenquest-ccx` 里有 `ccx.exe`、它要的 DLL、许可文件、补丁，以及标记文件 `wenquest-ccx.json`（问渠有限元看到它就不再按 33 万节点设限）。
- **验收**：`check_overflow.py` 用同样的算例跑原版和修好的版本：界限以下结果相同；界限以上原版崩、修好的算完。另过接触自检。
- **许可**：SPOOLES 是公有领域；CalculiX 是 GPL v2，源码地址与版本写在标记文件里，改动就是本目录的脚本。
