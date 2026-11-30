"""问渠 CAD 0.5 细则第五节：OCCT 读回 STEP 后 B 样条实体体积偏小——诊断脚本（同一脚本在不同 OCCT 版本上跑）"""
import sys, json
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeBox
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
from OCP.STEPControl import STEPControl_Writer, STEPControl_Reader, STEPControl_AsIs
from OCP.IFSelect import IFSelect_RetDone
from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
import importlib.metadata as _md

def _has(p):
    try:
        _md.version(p); return True
    except Exception:
        return False

def vol(s, eps=None):
    p = GProp_GProps()
    if eps is None:
        BRepGProp.VolumeProperties_s(s, p)
    else:
        BRepGProp.VolumeProperties_s(s, p, eps)
    c = p.CentreOfMass()
    return p.Mass(), (c.X(), c.Y(), c.Z())

def flange():
    # 舵盘法兰一类：圆盘 + 凸台 + 中心孔 + 全部棱边倒圆
    disk = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 30, 6).Shape()
    boss = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 6), gp_Dir(0, 0, 1)), 12, 8).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -1), gp_Dir(0, 0, 1)), 5, 20).Shape()
    s = BRepAlgoAPI_Cut(BRepAlgoAPI_Fuse(disk, boss).Shape(), hole).Shape()
    f = BRepFilletAPI_MakeFillet(s)
    ex = TopExp_Explorer(s, TopAbs_EDGE)
    while ex.More():
        f.Add(1.0, TopoDS.Edge_s(ex.Current()))
        ex.Next()
    return f.Shape()

out = {"occt": next((_md.version(p) for p in ("cadquery-ocp-novtk", "cadquery-ocp") if _has(p)), "?")}
shp = flange()
nb = BRepBuilderAPI_NurbsConvert(shp, True).Shape()
out["analytic"] = vol(shp)[0]
out["bspline"] = vol(nb)[0]
out["bspline_eps1e-6"] = vol(nb, 1e-6)[0]
fn = sys.argv[1]
if sys.argv[2] == "write":
    w = STEPControl_Writer(); w.Transfer(nb, STEPControl_AsIs); w.Write(fn)
r = STEPControl_Reader()
assert r.ReadFile(fn) == IFSelect_RetDone
r.TransferRoots(); back = r.OneShape()
out["readback"] = vol(back)[0]
out["readback_eps1e-6"] = vol(back, 1e-6)[0]
out["readback_eps1e-9"] = vol(back, 1e-9)[0]
print(json.dumps(out))
