# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Collision-preserving motion: straight segments with smooth in-place turns."""

import math
import numpy as np


def profile(distance, speed, acceleration):
    ramp = min(speed/acceleration, math.sqrt(distance/acceleration))
    peak = ramp*acceleration
    cruise = max(0.0,(distance-peak*ramp)/peak)
    return ramp,cruise,2*ramp+cruise,peak


def travel(t, distance, speed, acceleration):
    ramp,cruise,duration,peak = profile(distance,speed,acceleration)
    if t <= ramp:
        return 0.5*acceleration*t*t
    elif t <= ramp+cruise:
        return 0.5*acceleration*ramp*ramp+peak*(t-ramp)
    else:
        return distance-0.5*acceleration*max(0.0,duration-t)**2


def pivot_samples(points, duration, fps, speed, height, query):
    points = np.asarray(points,dtype=float)
    vertices = [0]
    for i in range(1,len(points)-1):
        incoming,outgoing = points[i,:2]-points[vertices[-1],:2],points[i+1,:2]-points[i,:2]
        if np.linalg.norm(incoming)<1.e-6 or np.linalg.norm(outgoing)<1.e-6:
            continue
        cross = abs(float(incoming[0]*outgoing[1]-incoming[1]*outgoing[0]))
        if cross/(np.linalg.norm(incoming)*np.linalg.norm(outgoing)) > 1.e-4 or np.dot(incoming,outgoing) < 0:
            vertices.append(i)
    vertices.append(len(points)-1)
    segments = []
    elapsed,yaw = 0.0,None
    for ai,bi in zip(vertices,vertices[1:]):
        path = points[ai:bi+1]
        distances = np.r_[0,np.cumsum(np.linalg.norm(np.diff(path,axis=0),axis=1))]
        a,b = path[0],path[-1]
        length = float(distances[-1])
        if length < 1.e-5:
            continue
        heading = math.atan2(b[1]-a[1],b[0]-a[0])
        if yaw is not None:
            delta = (heading-yaw+math.pi)%(2*math.pi)-math.pi
            if abs(delta)>1.e-6:
                _,_,seconds,_ = profile(abs(delta),math.radians(60),math.radians(120))
                segments.append((elapsed,elapsed+seconds,a,a,yaw,delta,'turn',None,None))
                elapsed += seconds
        yaw = heading
        _,_,seconds,_ = profile(length,speed*100,100.0)
        segments.append((elapsed,elapsed+seconds,a,b,yaw,0.0,'travel',path,distances))
        elapsed += seconds
    count = round(duration*fps)
    if count < 2 or elapsed < (count-1)/fps:
        raise ValueError('Insufficient route motion; refusing stationary padding')
    result = []
    segment = 0
    for i in range(count):
        time = i/fps
        while segment+1<len(segments) and time>segments[segment][1]:
            segment += 1
        begin,end,a,b,angle,delta,mode,path,distances = segments[segment]
        if mode == 'turn':
            value = travel(time-begin,abs(delta),math.radians(60),math.radians(120))
            angle += math.copysign(value,delta)
            point = a.copy()
        else:
            length = float(distances[-1])
            distance = travel(time-begin,length,speed*100,100.0)
            point = np.array([np.interp(distance,distances,path[:,axis]) for axis in range(3)])
        result.append({'index':i,'timestamp_ns':round(time*1.e9),'motion':mode,
                       'pose':{'location':dict(zip('xyz',map(float,point))),
                               'rotation':{'pitch':0.0,'yaw':math.degrees(angle),'roll':0.0}}})
    xyz = np.array([[s['pose']['location'][axis] for axis in 'xyz'] for s in result])
    if hasattr(query,'validate_points'):
        xyz = query.validate_points(xyz,height*100)
    else:
        previous = None
        for i,point in enumerate(xyz):
            floor = query.camera_point(point-[0,0,height*100],height*100)
            if floor is None or np.linalg.norm(floor-point)>20:
                raise ValueError(f'Turn-aware route lost floor support at sample{i}')
            xyz[i] = floor
            if not query.clear(xyz[i],xyz[i]) or (previous is not None and not query.clear(previous,xyz[i])):
                raise ValueError('Turn-aware route failed rig collision check')
            previous = xyz[i]
    for sample,point in zip(result,xyz):
        sample['pose']['location'] = dict(zip('xyz',map(float,point)))
    return result
