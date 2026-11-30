import sys, json
from OCP.STEPControl import STEPControl_Reader
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
r = STEPControl_Reader(); r.ReadFile(sys.argv[1]); r.TransferRoots(); s = r.OneShape()
def v(fn):
    p = GProp_GProps(); fn(p); return p.Mass()
out = {"valid": BRepCheck_Analyzer(s).IsValid(),
       "fixed": v(lambda p: BRepGProp.VolumeProperties_s(s, p)),
       "adaptive1e-9": v(lambda p: BRepGProp.VolumeProperties_s(s, p, 1e-9)),
       "GK1e-9": v(lambda p: BRepGProp.VolumePropertiesGK_s(s, p, 1e-9, False, True, False, False))}
print(json.dumps(out))
