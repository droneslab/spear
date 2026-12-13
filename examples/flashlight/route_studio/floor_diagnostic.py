# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Offline support analysis for the 10 cm Sewer native survey."""
import argparse
import json
import numpy as np
from pathlib import Path
from scipy.ndimage import gaussian_filter1d, maximum_filter, minimum_filter
from scipy.signal import find_peaks
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


parser=argparse.ArgumentParser()
parser.add_argument('root',type=Path)
parser.add_argument('public',type=Path)
parser.add_argument('--network-map',type=Path)
args=parser.parse_args()
root=args.root
public=args.public
cloud=json.loads((public/'cloud.json').read_text())
if cloud['map_id']!='1be2be1c8fa1f54756ab' or not cloud['complete']:
    raise ValueError('Finish RGB-D fusion first')
raw=np.fromfile(root/'native.bin',dtype='i2,i2,f4,u1')
a=raw[raw['f3']>0]
x,y,z,b=a['f0'].astype(int)+1160,a['f1'].astype(int)+1220,a['f2'],a['f3']
width,height=1601,1361
key=y*width+x
edges=[]
for mask,offset in [(2,1),(4,width)]:
    u=np.flatnonzero(b&mask)
    pos=np.searchsorted(key,key[u]-offset)
    end=np.searchsorted(key,key[u]-offset,side='right')
    while len(u):
        valid=(pos<end)
        pos,u,end=pos[valid],u[valid],end[valid]
        good=np.abs(z[pos]-z[u])<=20.001
        edges.append((u[good],pos[good],mask))
        pos,u,end=pos[~good]+1,u[~good],end[~good]
i,j=[np.concatenate([e[k] for e in edges]) for k in (0,1)]
graph=coo_matrix((np.ones(len(i),np.uint8),(i,j)),shape=(len(x),len(x)))
n,c=connected_components(graph,directed=False)
sizes=np.bincount(c)
roofs=np.bincount(c,weights=(b&8)>0,minlength=n)

inside=(b>=8) | (roofs[c]>=sizes[c]*0.5)

def components(valid):
    return connected_components(coo_matrix((np.ones(valid.sum(),np.uint8),(i[valid],j[valid])),shape=graph.shape),directed=False)[1]



# reject lower duplicate surfaces in same walkable column
u=np.flatnonzero(inside)
higher=np.r_[False,(key[u][1:]==key[u][:-1]) & (np.diff(z[u])>-150)]
single=inside.copy()
single[u[higher]]=False
valid=single[i]&single[j]
ids=components(valid)
area=np.bincount(ids)
large=single & (area[ids]>=500)
bins=np.arange(-1000,2601,10)
def peaks(mask,sigma=3):
 hist=np.histogram(z[mask],bins)[0]/100
 smooth=gaussian_filter1d(hist,sigma)
 idx=find_peaks(smooth,prominence=1.5,distance=9)[0]
 return idx,smooth,hist

flat=np.zeros_like(large)
for k in np.flatnonzero(area>=500):
 u=np.flatnonzero(ids==k)
 xx=x[u]-x[u].min()
 yy=y[u]-y[u].min()
 depth=np.full((yy.max()+1,xx.max()+1),np.inf)
 depth[yy,xx]=z[u]
 lo=minimum_filter(depth,7)
 depth[depth==np.inf]=-np.inf
 hi=maximum_filter(depth,7)
 flat[u]=(hi-lo)[yy,xx]<=16
plateau=flat & large
idx,s,h=peaks(plateau,3)
centres=bins[idx]+5


# Compare supports to actual fused surfaces, independently of the old floor bands.
ref=np.array(json.loads((root/'reference.json').read_text()))
ref[:,2]-=100
points=np.column_stack(((x-1160)*10,(y-1220)*10,z))
if args.network_map:
    import regions as routing
    routing.export(args.network_map,root/'native.bin',cloud,points,single,i,j,valid,ids,ref)
    raise SystemExit
hit=np.zeros(len(x),bool)
for tile in cloud['tiles']:
    low=np.array([tile['x'],tile['y']])*100
    sub=np.flatnonzero(large & (points[:,0]>=low[0]) & (points[:,0]<low[0]+1200)
                       & (points[:,1]>=low[1]) & (points[:,1]<low[1]+1200))
    if len(sub):
        buf=np.fromfile(public/(tile['name']+'.bin'),dtype=[('xyz','<i2',3),('rest','u1',4)])
        hit[sub]=cKDTree(buf['xyz']).query(points[sub],distance_upper_bound=15)[0]<15
# Keep the original connectivity for assigning a whole region. Large changes
# in height with a substantial slope fraction are transition candidates.
regions=[]
sensitivity=[bins[peaks(plateau,sig)[0]]+5 for sig in [2,3,4,5]]
groups=[dict(label=f'{v/100:+.2f} m',height=v/100,stability=sum(int(np.min(abs(test-v))<=30) for test in sensitivity)) for v in centres]
groups.extend([dict(label='Possible transitions'),dict(label='Unassigned')])
labels=np.full(len(x),-1,int)
for k in np.flatnonzero(area>=500):
    u=np.flatnonzero(ids==k)
    support=z[u[flat[u]]]
    low,high=np.percentile(z[u],[5,95])
    median=float(np.median(support if len(support) else z[u]))
    index=int(abs(centres-median).argmin())
    if high-low>150 and len(support)<.8*len(u):
        index=len(centres)
    elif abs(centres[index]-median)>60 or len(support)<.35*len(u):
        index=len(centres)+1
    labels[u]=index
    regions.append(dict(id=int(k),group=index,area=len(u)/100,min=float(z[u].min()/100),max=float(z[u].max()/100),
                        flat=float(flat[u].mean()),matched=float(hit[u].mean()),bounds=[(points[u].min(0)/100).tolist(),(points[u].max(0)/100).tolist()]))
dist,loc=cKDTree(points[large]).query(ref)
refids=labels[large][loc]
for k,g in enumerate(groups):
    m=labels==k
    g.update(area=int(m.sum())/100,flatArea=int(flat[m].sum())/100,matched=round(float(hit[m].mean()),3) if m.any() else None,
             scenes=int(((dist<=20)&(refids==k)).sum()),regions=int(len(np.unique(ids[m]))))

# Reproduce the old band packing to isolate links dropped by its boundaries.
bounds=[-24,-5,-.6,1,3.5,7.5,10,12,14,17,28]
old=np.searchsorted(bounds,z/100,side='right')-1
keep=np.zeros(len(x),bool)
for k in range(len(bounds)-1):
    sel=np.flatnonzero((old==k)&inside)
    sel=sel[np.argsort(-sizes[c[sel]],kind='stable')]
    keep[sel[np.unique(key[sel],return_index=True)[1]]]=True
cut=keep[i]&keep[j]&(old[i]!=old[j])
split=np.bincount(ids[i[cut & valid]],minlength=len(area))
regions.sort(key=lambda r:-r['area'])
chunks=[]
start=0
for region in regions:
    u=np.flatnonzero(ids==region['id'])
    region.update(start=start,count=len(u),cuts=int(split[region['id']]))
    chunks.append(points[u])
    start+=len(u)
chunks.append((points[i[cut]]+points[j[cut]])/2)
data=np.rint(np.concatenate(chunks)).astype('<i2')
meta=dict(map_id=cloud['map_id'],groups=groups,regions=regions,cutStart=start,cuts=int(cut.sum()),
          old=bounds[1:-1],bins=(bins[:-1]/100).tolist(),hist=h.tolist(),smooth=s.tolist(),
          raw=(np.histogram(z[inside],bins)[0]/100).tolist(),
          profiles=[(values/100).tolist() for values in sensitivity],single=int(single.sum()),inside=int(inside.sum()),
          flat=int(plateau.sum()),matchedScenes=int((dist<=20).sum()))
print('Writing',public/'floors.bin',public/'floors.json')
data.tofile(public/'floors.bin')
(public/'floors.json').write_text(json.dumps(meta,allow_nan=False))
