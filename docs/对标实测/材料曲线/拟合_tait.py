import json,numpy as np
from scipy.optimize import least_squares
d=json.load(open('pom_pts.json'))['pvt']
D=np.array([(T+273.15,float(p)*1e6,v*1e-3) for p,l in d.items() for T,v in l])
C=0.0894
def tait(q,T,P):
    b1m,b2m,b3m,b4m,b1s,b2s,b3s,b4s,b5,b6,b7,b8,b9=q
    Tt=b5+b6*P; dT=T-b5; melt=T>Tt
    v0=np.where(melt,b1m+b2m*dT,b1s+b2s*dT); B=np.where(melt,b3m*np.exp(-b4m*dT),b3s*np.exp(-b4s*dT))
    vt=np.where(melt,0.0,b7*np.exp(b8*dT-b9*P))
    return v0*(1-C*np.log(1+P/B))+vt
def res(x):
    q=x.copy(); q[[0,1,4,5,6]]*=1e-3; q[[2,6]]; 
    return (tait(unpack(x),D[:,0],D[:,1])-D[:,2])/D[:,2]*1e4
sc=np.array([1e-3,1e-7,1e8,1e-3,1e-3,1e-7,1e8,1e-3,1,1e-7,1e-5,1e-1,1e-8])
def unpack(x): return x*sc
x0=np.array([0.85,4.5,1.0,4.0,0.75,1.5,2.5,3.0,440.,1.0,4.0,1.0,2.0])
r=lambda x:(tait(unpack(x),D[:,0],D[:,1])-D[:,2])/D[:,2]
best=None
for b5 in [438,440,442,444]:
  for b6 in [0.5,1.0,1.5]:
    x0[8]=b5;x0[9]=b6
    s=least_squares(r,x0,x_scale='jac',max_nfev=20000)
    if best is None or s.cost<best.cost: best=s
q=unpack(best.x); e=best.fun
print('coefs',[f"{v:.5g}" for v in q]); print('rms %',100*np.sqrt(np.mean(e**2)),'max %',100*abs(e).max())
json.dump(q.tolist(),open('pom_tait.json','w'))
