# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Single-storey rooms opening onto a common circulation spine."""
import random
import math
import numpy as np
from scipy import ndimage
from pydantic import BaseModel, ConfigDict

from world_studio.kit import KIT


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)


class Room(Strict):
    name:str
    side:str
    weight:float
    height:float
    props:list[str]
    connects:list[str]
    floor:str


class Brief(Strict):
    name:str
    width:float
    length:float
    corridor:float
    lux:float
    clutter:float
    damage:float
    seed:int
    rooms:list[Room]
    warnings:list[str]


def warehouse():
    rooms=[Room(name=n,side=s,weight=w,height=h,props=p.split(),connects=[],floor='oak' if 'Office' in n else 'plaster') for n,s,w,h,p in [
        ('Storage hall','north',4,8,'rack pallet crate column'),
        ('Loading bays','south',3,6,'shutter shutter pallet crate barrel'),
        ('Workshop','south',2,5,'workbench cabinet barrel pipe'),
        ('Office A','south',1,3.4,'desk chair shelf'),
        ('Office B','south',1,3.4,'desk chair sofa')]]
    rooms[1].connects=['Workshop']
    return Brief(name='East Dock Warehouse',width=60,length=40,corridor=4,lux=10,clutter=.55,damage=.45,
                 seed=42,rooms=rooms,warnings=[])


def layout(b):
    if not (12<=b.width<=100 and 12<=b.length<=80 and 2<=b.corridor<=min(8,b.length-8)
            and 1<=b.lux<=150 and 0<=b.damage<=1 and 0<=b.clutter<=1 and 0<=b.seed<2**32):
        raise ValueError('Use a 12–100 × 12–80 m footprint, 2–8 m corridor, 1–150 lux and 0–1 wear and clutter.')
    if not 1<=len(b.rooms)<=24 or len({r.name for r in b.rooms})!=len(b.rooms):
        raise ValueError('Specify 1–24 uniquely named rooms')
    if any(r.side not in ('north','south') or not 2.7<=r.height<=12 or not .1<=r.weight<=100 or len(r.props)>32 for r in b.rooms):
        raise ValueError('Invalid room dimensions or contents')
    groups=[[r for r in b.rooms if r.side==side] for side in ('north','south')]
    gap=b.corridor
    low=4+(b.length-gap-8)*random.Random(b.seed).uniform(.42,.58) if all(groups) else (0 if groups[0] else b.length-gap)
    high=low+gap
    def arrange(order):
        bounds={}
        for group,y,Y in zip(order,[high,0],[b.length,low]):
            x=0
            for r in group:
                w=4+(b.width-len(group)*4)*r.weight/sum(t.weight for t in group)
                if w<3.999:raise ValueError('Allow 4 m of frontage per room or use both sides of the corridor.')
                bounds[r.name]=[x,y,x+w,Y]
                x+=w
        return bounds
    rng=random.Random(b.seed)
    def score(order):
        return sum(len(set(r.connects)&{s.name for s in group[max(0,i-1):i+2] if s!=r})
                   for group in order for i,r in enumerate(group))
    choices=[groups]+[[rng.sample(g,len(g)) for g in groups] for _ in range(24)]
    return low,high,arrange(max(choices,key=score))


def compile_scene(b,seeds=None):
    seeds=seeds or {}
    if not isinstance(seeds,dict) or set(seeds)-{'materials','lighting','clutter'} or any(type(v)!=int or not 0<=v<2**32 for v in seeds.values()):raise ValueError("Invalid seed")
    lo,hi,rooms=layout(b)
    w,h=b.width,b.length
    objects,props,lights,doors=[],[],[],[]
    warnings=list(b.warnings)
    middle=(lo+hi)/2
    anchors=[[w/2,middle]]
    supports=[[0,lo,w,hi],*rooms.values()]
    grid=np.zeros((round(h*10)+1,round(w*10)+1),bool)
    def box(kind,at,size,mat,solid=True,shape='Cube'):
        objects.append(dict(id=f'{kind}_{len(objects)}',kind=kind,at=at,size=size,shape=shape,
                            material=mat,solid=solid,rotation=[0,0,0]))
        x,y,z=at
        a,d,t=size
        if solid and z-t/2<1.47 and z+t/2>.53:
            grid[max(0,round((y-d/2)*10)):round((y+d/2)*10)+1,max(0,round((x-a/2)*10)):round((x+a/2)*10)+1]=True
    def prop(k,x,y,z=0):
        props.append(dict(name=k,at=[x,y,z]))
        for mat,offset,size,*shape in KIT[k]:
            box(k,[x+offset[0],y+offset[1],z+offset[2]],size,mat,True,shape[0] if shape else 'Cube')
    def wall(x,y,width,height,vertical=False,opening=False):
        def piece(u,l,z,t):
            box('Wall',[x if vertical else x+u,y+u if vertical else y,z+t/2],
                [.16,l,t] if vertical else [l,.16,t],'plaster')
        if opening:
            doors.append([x,y])
            for sign in (-1,1):piece(sign*(width+2)/4,width/2-1,0,height)
            piece(0,2,2.45,height-2.45)
        else:piece(0,width,0,height)
    lights_rng=random.Random(seeds.get('lighting',b.seed))
    def shell(rect,height,mat):
        x,y,X,Y=rect
        u,v=X-x,Y-y
        box('Floor',[(X+x)/2,(Y+y)/2,-.1],[u,v,.2],mat)
        box('Roof',[(X+x)/2,(Y+y)/2,height+.1],[u,v,.2],'ceiling')
        for a in np.linspace(x+u/2/math.ceil(u/8),X-u/2/math.ceil(u/8),math.ceil(u/8)).tolist():
            for c in np.linspace(y+v/2/math.ceil(v/8),Y-v/2/math.ceil(v/8),math.ceil(v/8)).tolist():
                prop('lamp',a,c,height-.2)
                lights.append(dict(at=[a,c,height-.4],kelvin=lights_rng.randint(3700,4800),candela=round(lights_rng.uniform(.8,1.2)*b.lux*2*u*v/(math.pi*math.ceil(u/8)*math.ceil(v/8)),3)))
    shell(supports[0],3.5,'metal')
    for x in (0,w):wall(x,middle,hi-lo,3.5,True)
    for y in (lo,hi):
        if y==0 or y==h:wall(w/2,y,w,3.5)
    linked=set()
    for r in b.rooms:
        x,y,X,Y=rooms[r.name]
        cx,cy=(X+x)/2,(Y+y)/2
        north=r.side=='north'
        edge=hi if north else lo
        anchors.append([cx,cy])
        shell(rooms[r.name],r.height,r.floor if r.floor in ('wood','oak','metal','plaster') else 'plaster')
        wall(cx,edge,X-x,max(r.height,3.5),opening=True)
        wall(cx,Y if north else y,X-x,r.height)
        prev=next((a for a in b.rooms if a.side==r.side and abs(rooms[a.name][2]-x)<.001),None)
        direct=bool(prev and (r.name in prev.connects or prev.name in r.connects))
        if direct:linked.add(frozenset([prev.name,r.name]))
        wall(x,cy,Y-y,max(r.height,prev.height if prev else 0),True,direct)
        if X>w-.001:wall(w,cy,Y-y,r.height,True)
        rng=random.Random(str(seeds.get('clutter',b.seed))+r.name)
        keys=[k for k in r.props if k in KIT and k!='lamp']
        warnings.extend(r.name+' · unavailable '+k for k in r.props if k not in KIT)
        shutters=keys.count('shutter')
        for i in range(shutters):
            if X-x>=4*shutters and r.height>=4:
                prop('shutter',x+(i+.5)*(X-x)/shutters,Y-.21 if north else y+.21)
            else:warnings.append(r.name+' · loading door needs 4 m × 4 m')
        keys=[k for k in keys if k!='shutter']
        cells=[(a,c) for a in np.arange(x+2,X-1.8,3.7) for c in np.arange(y+1.65,Y-1.45,3.25)
               if abs(a-cx)>2.65 and abs(c-cy)>1.9]
        if not cells and X-x>=4 and Y-y>=6 and 'rack' not in keys:
            cells=[(cx,Y-1.15 if north else y+1.15)]

        rng.shuffle(cells)
        if keys:
            count=min(len(cells),max(len(keys),round(len(cells)*(.25+.75*b.clutter))))
            for i,(a,c) in enumerate(cells[:count]):
                key=keys[i%len(keys)] if i<len(keys) or 'rack' not in keys else 'rack'
                if max(v[1][2]+v[2][2]/2 for v in KIT[key])>r.height-.45:
                    warnings.append(r.name+' · insufficient height for '+key)
                    continue
                if key=='column':box('Column',[a,c,r.height/2],[.38,.38,r.height],'metal')
                else:prop(key,float(a),float(c))
            if count<len(keys):warnings.append(r.name+' · some props omitted for circulation')
        rng=random.Random(str(seeds.get('materials',b.seed))+r.name)
        for i in range(round(b.damage*(X-x))):
            box('Wear',[rng.uniform(x+.4,X-.4),Y-.086 if north else y+.086,rng.uniform(.4,2.2)],
                [rng.uniform(.08,.7),.01,rng.uniform(.05,.6)],'rust',False)
    for r in b.rooms:
        for other in r.connects:
            if frozenset([r.name,other]) not in linked:warnings.append(r.name+' → '+other+' · direct connection unavailable')
    labels,_=ndimage.label(ndimage.distance_transform_edt(~grid)>4.65)
    region=labels[round(middle*10),round(w*5)]
    if not region or any(labels[round(y*10),round(x*10)]!=region for x,y in anchors):
        raise ValueError('Disconnected draft. Increase room size or reduce furnishings.')
    return dict(spec=b.model_dump(),seeds=seeds,rooms=rooms,doors=doors,objects=objects,props=props,lights=lights,
                spawn=[w/2,middle,1],loop=anchors,supports=supports,area=round(float((labels==region).sum())/100,1),
                warnings=sorted(set(warnings)),lighting_report=dict(target_lux=b.lux,method='Approximate fixture budget, beacon off'))
