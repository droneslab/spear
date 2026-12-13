# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Fuse saved left-camera RGB-D frames into spatially tiled WebGL point buffers."""
import argparse
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import component_sequence_pipeline as pipeline


def rays(plan):
    u,v = np.meshgrid(np.arange(plan['offset'],plan['width'],plan['stride']),
                      np.arange(plan['offset'],plan['height'],plan['stride']))
    pixels = np.stack((u,v),axis=-1).astype(np.float64)
    xy = cv2.undistortPoints(pixels.reshape(-1,1,2),np.array(plan['K']),np.array(plan['D']))
    xy = xy.reshape(*u.shape,2)
    return np.stack((np.ones_like(u),xy[:,:,0],-xy[:,:,1]),axis=-1).astype(np.float32)


def project(path, directions):
    with np.load(path,allow_pickle=False) as data:
        pose = json.loads(str(data['pose']))
        z = data['z'].astype(np.float32)/1000
        rgb = data['rgb']
    # Reject silhouette pixels where neighboring rays hit distant surfaces.
    kernel = np.ones((3,3),np.uint8)
    valid = (z>0) & (cv2.dilate(z,kernel)-cv2.erode(z,kernel) < .12+.08*z)
    rotation = pose['rotation']
    matrix = Rotation.from_euler('xyz',[-rotation['roll'],-rotation['pitch'],rotation['yaw']],degrees=True).as_matrix()
    origin = np.array([ pose['location'][axis] for axis in 'xyz' ])/100
    xyz = (directions[valid]*z[valid,None])@matrix.T + origin
    return xyz,rgb[valid]


def keys(xyz, size):
    v = np.floor(xyz/size).astype(np.int64) + 32768
    return (v[:,0]<<32) | (v[:,1]<<16) | v[:,2]


def merge(path, points):
    if path.exists():
        points = np.concatenate((np.load(path,allow_pickle=False),points))
    # A row stores the running XYZ/RGB centroid plus observation count.
    key = keys(points[:,:3],.04)
    order = key.argsort()
    points = points[order]
    starts = np.r_[0,1+np.flatnonzero(np.diff(key[order]))]
    points[:,:6] *= points[:,6:]
    points = np.add.reduceat(points,starts,axis=0,dtype=np.float64)
    points[:,:6] /= points[:,6:]
    np.save(path,points.astype(np.float32),allow_pickle=False)
    return points


def encode(path, points):
    # Signed UE centimetres followed by RGB and padding, 10 bytes per vertex.
    data = np.zeros(len(points),dtype=[('xyz','<i2',3),('rgb','u1',3),('pad','u1')])
    cm=np.rint(points[:,:3]*100)
    if cm.min()<-32768 or cm.max()>32767:
        raise ValueError('RGB-D tile exceeds local coordinate precision')
    data['xyz'] = cm
    data['rgb'] = np.rint(points[:,3:6])
    temp = path.with_suffix('.tmp')
    temp.write_bytes(data.tobytes())
    temp.replace(path)


def fuse(root, dest, progress=None):
    root,dest = pipeline.local(root),pipeline.local(dest)
    plan = json.loads((root/'plan.json').read_text())
    directions = rays(plan)
    dest.mkdir(parents=True,exist_ok=True)
    cache = dest.parent/'centroids' if progress else root/'centroids'
    if cache.exists() or (dest/'cloud.json').exists():
        raise ValueError('Existing voxel sums or published cloud. Use a fresh survey directory.')
    cache.mkdir(exist_ok=True)
    total = len(plan['stations'])*plan['headings']
    stations=np.asarray([s['xyz_m'] for s in plan['stations']])
    origin=np.round((stations.max(axis=0)+stations.min(axis=0))/2)
    tiles = {}
    started = time.monotonic()
    for start in range(0,total,120):
        end = min(start+120,total)
        while not (root/'views'/f'{end-1:05d}.npz').is_file():
            if time.monotonic()-started > 5400:
                raise TimeoutError('Missing input views')
            time.sleep(4)
        rows = []
        for i in range(start,end):
            xyz,rgb = project(root/'views'/f'{i:05d}.npz',directions)
            rows.append(np.column_stack((xyz-origin,rgb,np.ones(len(xyz)))).astype(np.float32))
        batch = np.concatenate(rows)
        offsets = np.floor(batch[:,:2]/12).astype(int)
        codes = offsets[:,0].astype(np.int64)*1000000 + offsets[:,1]
        order = codes.argsort()
        for indices in np.split(order,1+np.flatnonzero(np.diff(codes[order]))):
            if not len(indices):
                continue
            x,y = offsets[indices[0]]
            name = f'{x}_{y}'
            points = merge(cache/(name+'.npy'),batch[indices])
            sample = np.unique(keys(points[:,:3],.16),return_index=True)[1]
            encode(dest/(name+'.bin'),points)
            encode(dest/(name+'.low.bin'),points[sample])
            tiles[name] = dict(name=name,x=float(origin[0]+x*12),y=float(origin[1]+y*12),count=len(points),low=len(sample),version=end)
        manifest = dict(origin_m=origin.tolist(),map_id=plan['map_id'],identity=plan['identity'],views=end,total=total,complete=end==total,
                        voxel_m=.04,overview_m=.16,light_percent=plan['light_percent'],tiles=list(tiles.values()),
                        count=sum(t['count'] for t in tiles.values()),stations=plan['stations'][:end//6],
                        source='960 × 600 · calibrated left RGB-D · 4 px sample spacing · per-view display exposure')
        pipeline.write_json(dest/'cloud.json',manifest)
        if progress:
            progress(dict(phase='Fusing views',completed=end,total=total))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('dest',type=Path)
    args = parser.parse_args()
    fuse(args.root,args.dest)
