# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Convert supplied metric vertex-colour meshes into inspection and fitted layers."""
from survey import get,origin,basis
from pathlib import Path
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
import json

def mesh(name,v,f,c,cell=0,keep=None):
    if keep is not None:f=f[np.all(keep[f],axis=1)]
    if cell:
        q=np.rint(v/cell).astype('i8')
        q-=q.min(axis=0)
        _,rev,count=np.unique((q[:,0]*65536+q[:,1])*65536+q[:,2],return_inverse=True,return_counts=True)
        def avg(x):
            return np.stack([np.bincount(rev,x[:,k])/count for k in range(3)],1)
        v=avg(v)
        c=np.rint(avg(c)).astype('uint8')
        f=rev[f]
        f=f[(f[:,0]!=f[:,1])&(f[:,1]!=f[:,2])&(f[:,0]!=f[:,2])]
    ids,rev=np.unique(f,return_inverse=True)
    v=v[ids];c=c[ids];f=rev.reshape(-1,3)
    point=np.column_stack([v[:,0],v[:,2],-v[:,1]])
    print(name,len(v),len(f),point.min(0),point.max(0))
    # Store millimetre-scale quantized positions and sRGB survey colours.
    lo=point.min(0)
    scale=np.maximum(point.ptp(0),.001)/65535
    data=np.zeros((len(point),12),'u1')
    data[:,:6]=np.rint((point-lo)/scale).astype('<u2').view('u1')
    data[:,6:9]=c
    data.tofile('work/'+name+'.v')
    f.astype('<u4').tofile('work/'+name+'.f')
    info[name]=dict(lo=lo.tolist(),scale=scale.tolist(),count=len(point),faces=len(f))

info={}
v,f,c=get('110-split')
mesh('original',v,f,c)
# Align in a *separate* coordinate space. Leave the source unscaled for comparison.
s,t,z=v.T
x=(s+1.1)*66/91.1
y=t-.06
h=z+.32
# Remove scan outliers below grade and low returns through the passage
keep=(h>-.14)&(h<26)&~((x<2.6)&(abs(y)<2.35))&~((x>59)&(abs(y)<2.7)&(h<3.5))
# Keep the physical bore clear throughout. A low scan return at x=58.32
# lay in the passage, although the survey only sampled the surface here.
keep &= ~((x>-1)&(x<67)&(abs(y)<1.05)&(h<1.265))
i,j,k=f.T
graph=coo_matrix((np.ones(2*len(i),dtype='u1'),(np.r_[i,j],np.r_[j,k])),shape=(len(v),len(v)))
_,label=connected_components(graph,directed=False)
keep &= np.bincount(label)[label]>=120
mesh('banks',np.c_[x,y,h],f,c,.112,keep)
w,g,b=get('culvert-1')
mesh('inlet',w,g,b)
s,t,z=w.T
x=(s+1.1)*1.09
y=(t-.06)*1.09
h=(z-.246+.012*s)*1.09+.6
r=np.hypot(y,h-.60)
# Keep the actual flared end and first corrugations; join the analytical bore before mesh drift.
keep=(x<1.56)&(x>-2.17)&((x<.09)|(r<.65))&(h>-.085)
mesh('mouth',np.c_[x,y,h],g,b,.008,keep)
guide={}
for name in ('Plane','Cylinder'):
    guide[name]=((np.load('work/'+name+'.npz')['v']-origin)@basis).tolist()
Path('site/manifest.json').write_text(json.dumps(dict(meshes=info,origin=origin.tolist(),basis=basis.tolist(),plane=guide['Plane'],guide=[np.mean([a for a in guide['Cylinder'] if test(a[0])],0).tolist() for test in (lambda x:x<.1,lambda x:x>99.9)]),indent=1))
