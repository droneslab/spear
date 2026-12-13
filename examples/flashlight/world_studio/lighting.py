# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Estimate direct illuminance on an upward plane, without the beacon."""
import numpy as np


def estimate(scene):
    points=[]
    names=[]
    for name,(x0,y0,x1,y1) in scene['rooms'].items():
        for x in np.arange(x0+.5,x1,1):
            for y in np.arange(y0+.5,y1,1):
                a,b,c,d=scene['basin']
                if a-.5<=x<=c+.5 and b-.5<=y<=d+.5:
                    continue
                points.append([x,y,1.])
                names.append(name)
    p=np.array(points)
    lights=scene['lights']
    delta=np.array([v['at'] for v in lights])[None,:,:]-p[:,None,:]
    visible=np.ones(delta.shape[:2],bool)
    usable=np.ones(len(p),bool)
    for obj in scene['objects']:
        if not obj['solid'] or obj['kind'] not in ('Wall','Tank','Locker','Column','Motor'):
            continue
        half=np.asarray(obj['size'])/2
        v=np.asarray(obj['at'])-p[:,None,:]
        outside=np.any(np.abs(v)>half+.47,axis=2).reshape(-1)
        usable &= outside
        safe=np.where(abs(delta)<1.e-8,1.e-8,delta)
        t0=(v-half)/safe
        t1=(v+half)/safe
        visible &= np.maximum(np.minimum(t0,t1).max(2),0)>=np.minimum(np.maximum(t0,t1).min(2),1)
    valid=usable
    radius=np.linalg.norm(delta,axis=2)
    energy=visible*delta[:,:,2]/radius**3*np.maximum(0,1-(radius/15)**4)**2
    raw=energy@np.array([v['weight'] for v in lights])
    target=scene['spec']['lighting']['ambient_target_lux']
    scale=target/raw[valid].mean()
    lux=raw*scale
    for light in lights:
        light['candela']=round(light['weight']*scale/.5,5)
    return dict(target_lux=target,estimated_mean_lux=float(lux[valid].mean()),samples=int(valid.sum()),
                method='Direct point lights, inverse-square, approximate occlusion, 1 m grid at 1 m, upward. No GI or beacon.',
                runtime_scene_scale=.5,room_means={name:round(float(lux[valid & (np.array(names)==name)].mean()),2) for name in scene['rooms']},
                percentiles_10_50_90=np.percentile(lux[valid],[10,50,90]).tolist())
