import numpy as np
from PIL import Image
im=np.asarray(Image.open('/home/claude/matsrc/s3/pcA2.png').convert('RGB')).astype(int)
H,W,_=im.shape
blk=(im.sum(2)<150)
# find frame boxes: columns with long black vertical runs
colrun=blk.sum(0); rowrun=blk.sum(1)
vc=[x for x in range(W) if colrun[x]>500]; hr=[y for y in range(H) if rowrun[y]>1000]
print('vcols',vc[:3],vc[-3:], 'hrows',hr[:3],hr[-3:])
import itertools
def groups(v):
    g=[];
    for k,grp in itertools.groupby(enumerate(v),lambda t:t[1]-t[0]): g.append([x for _,x in grp])
    return [(a[0],a[-1]) for a in g]
print(groups(vc), groups(hr))
r,g,b=im[...,0],im[...,1],im[...,2]
red=(r>200)&(g<160)&(b<150)
blue=(b>170)&(r<160)&(b-r>50)
def curve(mask,x0,x1,y0,y1,v0,v1):
    pts=[]
    for x in range(x0+3,x1-3):
        ys=np.where(mask[y0+3:y1-3,x])[0]
        if len(ys): pts.append((x,ys.mean()+y0+3))
    P=np.array(pts)
    T=50+(P[:,0]-x0)*(270/(x1-x0)); V=v0+(P[:,1]-y0)*((v1-v0)/(y1-y0))
    return np.c_[T,V]
def dp(P,eps):
    if len(P)<3: return P
    a,b=P[0],P[-1]; u=b-a;w=P-a;d=np.abs(u[0]*w[:,1]-u[1]*w[:,0])/np.linalg.norm(b-a)
    i=d.argmax()
    if d[i]>eps: return np.vstack([dp(P[:i+1],eps)[:-1],dp(P[i:],eps)])
    return np.vstack([a,b])
L=curve(red,206,1487,194,884,0.28,0.19)
R=curve(blue,1841,3122,194,884,2500,1000)
# normalize for dp: scale values to pixel-ish
Ls=dp(np.c_[L[:,0],L[:,1]*3000],0.8); Rs=dp(np.c_[R[:,0],R[:,1]*0.18],0.8)
print('k:',[(round(t,1),round(v/3000,4)) for t,v in Ls])
print('cp:',[(round(t,1),round(v/0.18)) for t,v in Rs])
