"""有限元求解器“缺省”改成明写 SPOOLES（细则-平缝机全流程实战 卡点 27）。

安装包里的 CalculiX 2.23（MSYS2）缺省用 PaStiX 解方程；Windows 上中等大小的模型（上轴，34.6 万方程）直接崩溃
（0xC0000005，1 / 2 / 4 线程都一样），SPOOLES 都正常（37–50 s）——服务器实测 run 50945034185，2026-12-21。
FreeCAD 的求解器选“default”时算例文件里不写求解器，这里补上 SOLVER=SPOOLES；用户自己选了别的照他选的。

Windows 上还只许用一个核解方程（细则-对标SW-30 卡点 75）：这个 CalculiX 多核解方程偶尔解错，不报错，峰值应力能差 20 倍。
服务器实测 2026-12-25，同一个输入文件反复解：全部多核 234 次错 2 次，只有解方程多核 239 次错 3 次，全部单核 115 次全对。
代价是慢：上轴 26 s → 53 s。Linux 没有这个问题，不管。自己设过 CCX_NPROC_* 的照他设的。"""

import os

KEYWORDS = ("*STATIC", "*FREQUENCY", "*BUCKLE", "*HEAT TRANSFER", "*COUPLED TEMPERATURE-DISPLACEMENT",
            "*UNCOUPLED TEMPERATURE-DISPLACEMENT")


def add_solver(text, solver="SPOOLES"):
    """给没写求解器的分析步那一行补上 SOLVER=…"""
    out = []
    for line in text.split("\n"):
        if line.upper().startswith(KEYWORDS) and "SOLVER=" not in line.upper():
            line = line.rstrip() + ", SOLVER=" + solver
        out.append(line)
    return "\n".join(out)


ONE_CORE = ("CCX_NPROC_EQUATION_SOLVER", "CCX_NPROC_STIFFNESS", "CCX_NPROC_RESULTS")


def one_core(env=None, windows=None):
    """Windows：CalculiX 单核。比 FreeCAD 给的 OMP_NUM_THREADS 优先。"""
    env = os.environ if env is None else env
    if os.name == "nt" if windows is None else windows:
        for k in ONE_CORE:
            env.setdefault(k, "1")


def install():
    """包住 FreeCAD 写分析步的函数；装过就不再装。返回是否装上。"""
    one_core()
    try:
        from femsolver.calculix import write_step_equation as wse
    except Exception:                                        # 没有有限元模块（裁剪版）
        return False
    if getattr(wse, "_wq_spooles", False):
        return True
    orig = wse.write_step_equation

    def write_step_equation(f, ccxwriter):
        if getattr(ccxwriter.solver_obj, "MatrixSolverType", "default") != "default":
            return orig(f, ccxwriter)
        import io

        buf = io.StringIO()
        orig(buf, ccxwriter)
        f.write(add_solver(buf.getvalue()))

    wse.write_step_equation = write_step_equation
    wse._wq_spooles = True
    return True
