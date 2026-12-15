"""细则-对标SW-22 第七节：看填充分析的求解器环境（后端、OpenFOAM 版本、PATH 里的库目录、blockMesh 能不能起来）。"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mod", "WenQuest"))
from wenquest import moldflow as MF

print("backend", MF.BACKEND, "OpenFOAM", MF.OF_MAJOR, MF.available())
probe = ("echo FOAM_LIBBIN=$FOAM_LIBBIN FOAM_MPI=$FOAM_MPI; echo $PATH | tr : '\\n' | grep -i -E 'openfoam|mpi'; "
         "blockMesh -help | head -5; which openInjMoldSim")
r = subprocess.run(MF.command(tempfile.gettempdir(), probe), capture_output=True, text=True, check=False)
print(r.returncode, r.stdout[-4000:], r.stderr[-2000:])
