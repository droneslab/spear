# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Pure metric scene compiler. Unreal is only needed by the builder."""
import hashlib
import json
import math
from pathlib import Path
import random

import numpy as np

HERE = Path(__file__).resolve().parent
DEFAULT = json.loads((HERE/'presets/abandoned_pool.json').read_text())
STREAMS = ('layout','materials','clutter','lighting')


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def resolve(spec):
    if not isinstance(spec,dict) or set(spec)-set(DEFAULT):
        raise ValueError('Unknown world settings')
    cfg=json.loads(json.dumps(DEFAULT))
    for key,item in spec.items():
        if isinstance(cfg[key],dict):
            if not isinstance(item,dict) or set(item)-set(STREAMS if key=='seeds' else cfg[key]):
                raise ValueError('Invalid '+key)
            cfg[key].update(item)
        else:
            cfg[key]=item
    if cfg['family']!='abandoned_pool' or cfg['schema_version']!=1 or cfg['workflow']!=DEFAULT['workflow']:
        raise ValueError('Expected the v1 pool workflow')
    for index,key in enumerate(STREAMS):
        cfg['seeds'].setdefault(key,(cfg['seed']+index)%2**32)
    for v in [cfg['seed'],*cfg['seeds'].values()]:
        if type(v)!=int or not 0<=v<2**32:
            raise ValueError('Seeds must be unsigned 32-bit integers')
    a,b,p,l=[cfg[k] for k in ('appearance','building','pool','lighting')]
    if b['floors']!=1 or p['water']!='drained' or a['condition']!='long_abandoned' or l['profile']!='dim_ambient':
        raise ValueError('Only the single-level drained pool preset is available')
    for value,lo,hi in [(b['width_m'],38,80),(b['length_m'],28,60),(p['length_m'],15,50),(p['width_m'],8,25),
                        (a['damage'],0,1),(a['dampness'],0,1),(l['ambient_target_lux'],1,100)]:
        if type(value) not in (int,float) or not lo<=value<=hi:
            raise ValueError(f'Expected a number in {lo}–{hi}')
    if b['width_m']-p['length_m']<12 or b['length_m']-p['width_m']<16:
        raise ValueError('Increase footprint for the pool deck and service rooms')
    if a['clutter'] not in ('low','medium','high'):
        raise ValueError('Choose low, medium or high clutter')
    for group in (b,p,a,l):
        for key,value in group.items():
            if isinstance(value,float) and value.is_integer():
                group[key]=int(value)
    return cfg


def generate(spec):
    cfg=resolve(spec)
    layout,materials,clutter,light=[random.Random(cfg['seeds'][s]) for s in STREAMS]
    w,h=cfg['building']['width_m'],cfg['building']['length_m']
    hall=h-9
    length,width=cfg['pool']['length_m'],cfg['pool']['width_m']
    x=(w-length)/2+layout.uniform(-.8,.8)
    y=(hall-width)/2+layout.uniform(-.3,.3)
    X,Y=x+length,y+width
    pump=w-layout.uniform(10,12)
    corridor=hall+layout.uniform(3,3.5)
    left=layout.uniform(2.8,4)
    right=w-layout.uniform(2.8,4)
    rooms={'Deck':[0,0,w,hall],'Service':[0,hall,pump,corridor],
           'Storage':[0,corridor,pump,h],'Pump room':[pump,hall,w,h]}
    paths=[[left,1.7],[right,1.7],[right,(hall+corridor)/2],[left,(hall+corridor)/2],[left,1.7]]
    result=dict(spec=cfg,rooms=rooms,basin=[x,y,X,Y],loop=paths,objects=[],lights=[],spawn=[left,3,1],
                supports=[[0,0,x,hall],[X,0,w,hall],[x,0,X,y],[x,Y,X,hall],[0,hall,w,h]])
    def add(kind,at,size,mat,rot=(0,0,0),solid=True,shape='Cube'):
        result['objects'].append(dict(id=f'{kind}_{len(result["objects"]):04}',kind=kind,at=at,size=size,material=mat,
                                      rotation=list(rot),solid=solid,shape=shape))
    def slab(kind,rect,z,t,mat):
        a,b,c,d=rect
        add(kind,[(a+c)/2,(b+d)/2,z-t/2],[c-a,d-b,t],mat)
    def wall(axis,a,b,fixed,height,mat,doors=(),base=0):
        def segment(start,end,z,t):
            if end-start<.01:return
            at=[(start+end)/2,fixed,z+t/2]
            size=[end-start,.16,t]
            if axis=='y':
                at[:2]=at[1::-1]; size[:2]=size[1::-1]
            add('Wall',at,size,mat)
        for door in doors:
            segment(a,door-1.15,base,height)
            segment(door-1.15,door+1.15,base+2.6,height-2.6)
            a=door+1.15
        segment(a,b,base,height)
    for rect in result['supports']:
        slab('Floor',rect,0,.16,'tiles' if rect[1]<hall else 'plaster')
    for end in [0,hall]:
        wall('x',0,w,end,7,'plaster',() if not end else [left,right])
    for end in [0,w]:
        wall('y',0,hall,end,7,'plaster')
        wall('y',hall,h,end,3.5,'plaster')
    wall('x',0,w,h,3.5,'plaster')
    wall('x',0,pump,corridor,3.5,'plaster',[left,pump-3])
    wall('y',hall,h,pump,3.5,'plaster',[(hall+corridor)/2])
    slab('Roof',rooms['Deck'],7.2,.2,'ceiling')
    slab('Roof',[0,hall,w,h],3.7,.2,'ceiling')
    slope=1.2/length
    add('Basin',[(x+X)/2,(y+Y)/2,-1.88],[math.hypot(length,1.2),width,.16],'tiles',[-math.degrees(math.atan(slope)),0,0])
    for j in range(5):
        add('Lane',[(x+X)/2,y+width*(j+.5)/5,-1.793],[length-.4,.17,.008],'blue',[-math.degrees(math.atan(slope)),0,0],False)
    for end in [x,X]:
        wall('y',y,Y,end,2.6,'tiles',base=-2.6)
    for end in [y,Y]:
        wall('x',x,X,end,2.6,'tiles',base=-2.6)
        add('Waterline',[(x+X)/2,end+(.09 if end==y else -.09),-.24],[length,.02,.16],'blue',solid=False)
        add('Drain',[(x+X)/2,end+(-.25 if end==y else .25),.005],[length,.12,.01],'metal',solid=False)
    for end in [x+.19,X-.19]:
        for dy in [-.24,.24]:
            add('Ladder',[end,y+1+dy,-.45],[.065,.065,2.4],'steel',shape='Cylinder')
        for j in range(7):
            add('Rung',[end,y+1,-j*.22],[.04,.04,.5],'steel',[0,0,90],shape='Cylinder')
    for t in np.linspace(1,w-1,layout.randint(8,11)).tolist():
        add('Truss',[t,hall/2,6.55],[.22,hall,.35],'metal')
        add('Column',[t,.29,3.4],[.35,.48,6.8],'plaster')
        for j in range(3):
            add('Clerestory',[t+(j-1)*.87,.11,4.6],[.82,.06,2.0],'glass')
        add('Frame',[t,.22,3.55],[2.88,.28,.12],'steel')
        for side in [y/2,Y+(hall-Y)/2]:
            add('Fixture',[t,side,5.9],[1.65,.28,.14],'steel')
            add('Diffuser',[t,side,5.82],[1.54,.24,.025],'glass',solid=False)
    for j in range(4):
        add('Pipe',[w/2,hall+.38+j*.25,3.12],[.12,.12,w-.25],'rust',[90,0,0],shape='Cylinder')
    for i in range(3):
        a=pump+2+i*2.6; b=h-1.35
        add('Plinth',[a,b,.16],[2,1.8,.32],'plaster')
        add('Tank',[a,b,1.5],[1.1,1.1,2.3],'metal',shape='Cylinder')
        for z in [.55,2.35]:
            add('Collar',[a,b,z],[1.18,1.18,.09],'rust',shape='Cylinder')
        add('Intake',[a,b-1,1],[.28,.28,1.6],'steel',[0,0,90],shape='Cylinder')
        add('Motor',[a,b-1.62,.75],[.74,.74,1.4],'blue',[90,0,0],shape='Cylinder')
        for j in range(7):
            add('Fin',[a-.5+j*.15,b-1.62,.75],[.8,.8,.035],'metal',[90,0,0],shape='Cylinder')
        add('Gauge',[a,b-.59,1.8],[.22,.22,.08],'glass',[0,0,90],shape='Cylinder')
        add('Needle',[a,b-.64,1.83],[.012,.01,.1],'rust',[30,0,0],False)
    for i in range(5):
        a=2+i*3
        add('Locker',[a,h-.46,1],[1.4,.7,2],'metal')
        for j in range(6):
            add('Vent',[a,h-.825,1.55+j*.045],[.95,.02,.016],'steel',solid=False)
    for i in range(3):
        b=hall*(i+1)/4
        add('Bench',[.54,b,.47],[.56,2.7,.13],'wood')
        for d in [-1,1]:
            add('Leg',[.54,b+d,.21],[.15,.1,.42],'steel')
    for j in range(int(cfg['appearance']['dampness']*65)):
        a=materials.uniform(1,w-1)
        b=materials.choice([y-.7,Y+.7])
        add('Damp',[a,b,.002+j*.00002],[materials.uniform(.3,1.7),materials.uniform(.2,.8),.002],'wet',[0,materials.uniform(0,180),0],False,'Cylinder')
    for j in range(int(cfg['appearance']['damage']*100)):
        a=materials.uniform(.5,w-.5)
        add('Spall',[a,.086+j*.0001,materials.uniform(.2,3.3)],[materials.uniform(.07,.7),materials.uniform(.08,.75),.01],'rust' if j%5==0 else 'stain',[materials.uniform(-15,15),0,90],False,'Cylinder')
    for j in range({'low':25,'medium':75,'high':145}[cfg['appearance']['clutter']]):
        a=clutter.uniform(.45,w-.45)
        if min(abs(a-left),abs(a-right))<1.6:continue
        b=clutter.uniform(.29,.69)
        size=clutter.uniform(.06,.23)
        add('Debris',[a,b,.025],[size,size*.7,.05],clutter.choice(['tiles','rust','plaster']),[0,clutter.randrange(180),0])
    for a in np.linspace(2,w-2,max(4,round(w/6))).tolist():
        for b,z in [(.8,4.55),(hall*.76,5.6),((hall+corridor)/2,3),(h-2.9,3)]:
            result['lights'].append(dict(at=[a,b,z],weight=light.uniform(.65,1.35)*(.45 if b>hall else 1),kelvin=light.randrange(3800,5600)))
    return result
