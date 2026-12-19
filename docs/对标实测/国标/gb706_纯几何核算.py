import math,csv,os
D=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','..','mod','WenQuest','wenquest','profile_data')
def fil_area(pts,radii):
    n=len(pts); P=[complex(*p) for p in pts]
    # polygon through tangent points + arc segment correction
    poly=[]; corr=0
    sgn=1 if sum((P[i].real*P[(i+1)%n].imag-P[(i+1)%n].real*P[i].imag) for i in range(n))>0 else -1
    for i in range(n):
        a,b,c=P[i-1],P[i],P[(i+1)%n]; r=radii[i]
        if r<=0: poly.append(b); continue
        u1=(a-b)/abs(a-b); u2=(c-b)/abs(c-b)
        th=math.acos(max(-1,min(1,(u1.conjugate()*u2).real)))/2
        d=r/math.tan(th); t1=b+u1*d; t2=b+u2*d
        poly+= [t1,t2]
        phi=math.pi-2*th  # arc angle
        seg=r*r/2*(phi-math.sin(phi))
        # convex corner (turn same as polygon orientation) removes area: chord inside polygon? 
        cross=((b-a).conjugate()*(c-b)).imag
        convex = (cross>0)==(sgn>0)
        # replacing corner b by arc: area loss = triangle(t1,b,t2) - seg for convex; for concave area gain = triangle - seg
        poly_tri=0  # handled by poly through t1,t2 (corner triangle removed), add segment for convex (arc bulges outward of chord)
        corr+= seg if convex else -seg
    A=0
    for i in range(len(poly)):
        A+=poly[i].real*poly[(i+1)%len(poly)].imag-poly[(i+1)%len(poly)].real*poly[i].imag
    return abs(A)/2+corr
def rows(f): return [r for r in csv.DictReader(l for l in open(os.path.join(D,f)) if not l.startswith('#'))]
res={}
for r in rows('gbt706_2026_A1.csv'):
    H,B,tw,tf,r1,r2=[float(r[k]) for k in 'H B tw tf r1 r2'.split()]; s=1/6; w,h=B/2,H/2; xm=(B+tw)/4
    yin=lambda x:h-tf-(xm-x)*s
    q=[(w,h),(-w,h),(-w,yin(w)),(-tw/2,yin(tw/2)),(-tw/2,-yin(tw/2)),(-w,-yin(w)),(-w,-h),(w,-h),(w,-yin(w)),(tw/2,-yin(tw/2)),(tw/2,yin(tw/2)),(w,yin(w))]
    a=fil_area(q,[0,0,r2,r1,r1,r2,0,0,r2,r1,r1,r2])/100; res.setdefault('A1',[]).append(a/float(r['A'])-1)
for f,s,par in [('gbt706_2026_A2.csv',0.1,1),('gbt706_2026_A3.csv',0,0)]:
    for r in rows(f):
        H,B,tw,tf=[float(r[k]) for k in 'H B tw tf'.split()]; r1=float(r['r1'] if par else r['r']); r2=float(r['r2']) if par else 0
        W,HH=H,B; w,h=W/2,HH/2; ym=-h+tw+(HH-tw)/2; xin=lambda y:w-tf-(ym-y)*s
        q=[(-w,-h),(w,-h),(w,h),(xin(h),h),(xin(-h+tw),-h+tw),(-xin(-h+tw),-h+tw),(-xin(h),h),(-w,h)]
        a=fil_area(q,[0,0,0,r2,r1,r1,r2,0])/100; res.setdefault(f[-6:-4],[]).append(a/float(r['A'])-1)
for f in ('gbt706_2026_A4.csv','gbt706_2026_A5.csv'):
    for r in rows(f):
        if 'BL' in r: BL,BS=float(r['BL']),float(r['BS'])
        else: BL=BS=float(r['B'])
        t,r1=float(r['t']),float(r['r1']); w,h=BS/2,BL/2
        q=[(-w,h),(-w,-h),(w,-h),(w,-h+t),(-w+t,-h+t),(-w+t,h)]
        a=fil_area(q,[0,0,0,t/3,r1,t/3])/100; res.setdefault(f[-6:-4],[]).append(a/float(r['A'])-1)
for k,v in res.items(): print(k,len(v),'max %.3f%%'%(100*max(abs(x) for x in v)),'mean %.3f%%'%(100*sum(v)/len(v)))
