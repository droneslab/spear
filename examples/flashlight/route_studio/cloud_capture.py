# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Capture calibrated RGB-D observations of a saved Route Studio map."""
import argparse
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from route_studio import mapping, runtime
import component_sequence_pipeline as pipeline
import clid_sim_capture as capture
from clid_scout_session import LowresScoutSession
import sewer_stereo_raw as stereo


def stations(manifest, grid):
    order = sorted(manifest['layers'],key=lambda layer:-layer['area_m2'])
    occupied = []
    for layer in order:
        k = layer['id']
        components = grid['connected_component'][k]
        sizes = np.bincount(components[components >= 0])
        if not len(sizes):
            continue
        y,x = np.where((components >= 0) & (sizes[components] >= 100))
        if not len(x):
            continue
        xy = np.column_stack((x,y))*manifest['resolution_m'] + manifest['origin_xy_m']
        xyz = np.column_stack((xy,grid['floor_z_m'][k,y,x]+1.0))
        tree = cKDTree(xyz)
        taken = np.zeros(len(x),bool)
        if occupied:
            taken = cKDTree(occupied).query(xyz)[0] < 2
        for i in np.argsort(-grid['clearance_m'][k,y,x],kind='stable'):
            if taken[i]:
                continue
            taken[tree.query_ball_point(xyz[i],2)] = True
            occupied.append(xyz[i])
            yield dict(layer=k,xyz_m=xyz[i].tolist())


def run(folder, output, progress=None):
    output = pipeline.local(output)

    manifest,grid = mapping.load_map(folder)
    identity = runtime.current_identity(manifest['environment'])
    if any(manifest[k]!=v for k,v in identity.items()):
        raise ValueError('Stale map or rig')
    views = output/'views'
    views.mkdir(parents=True,exist_ok=True)
    poses = list(stations(manifest,grid))
    if not poses:
        raise ValueError('No connected surface large enough for RGB-D scouting')
    old = json.loads((output/'plan.json').read_text()) if (output/'plan.json').exists() else None
    if old and (old['identity']!=identity or old['map_id']!=manifest['id'] or old['stations']!=poses):
        raise ValueError('RGB-D checkpoints belong to another survey')
    if old and (output/'capture-complete.json').is_file() and all((views/f'{i:05d}.npz').is_file() for i in range(len(poses)*6)):
        return
    calibration = stereo.load_calibration(runtime.RIG)
    instance = scout = None
    started = time.monotonic()
    with pipeline.lock(Path('/tmp/spear-component-native-writer.lock')):
        pipeline.require_idle_runtime()
        try:
            env = capture.dataset.EnvironmentSpec.from_id(manifest['environment'])
            instance,game,controls = capture._make_runtime(env,capture.CapturePolicy(),Path(runtime.RIG),Path(runtime.EDITOR))
            pipeline.verify_map(instance,game,manifest['map_path'])
            runtime.configure_world(instance,game,manifest['environment'])
            scout = LowresScoutSession(instance,game,calibration,controls,output/'scratch',960,600)
            camera = calibration['cameras']['flir_left']
            plan = dict(map_id=manifest['id'],identity=identity,stations=poses,headings=6,light_percent=50,
                        K=scout.warp['target_K'].tolist(),D=camera['D'],width=960,height=600,stride=4,offset=2,
                        depth_unit='mm',depth_type='optical axis',pose_unit='UE cm',started_utc=runtime.now())
            pipeline.write_json(output/'plan.json',plan)
            print('Stations',len(poses),flush=True)
            checks = json.loads((output/'checks.json').read_text()) if old and (output/'checks.json').exists() else {}
            for n,station in enumerate(poses):
                for direction in range(6):
                    index = n*6+direction
                    path = views/f'{index:05d}.npz'
                    if old and path.is_file():
                        continue
                    pose = dict(location=dict(zip('xyz',[v*100 for v in station['xyz_m']])),
                                rotation=dict(pitch=12 if (direction+n)%2 else -14,yaw=direction*60+(n*137.508)%60,roll=0))
                    rgb,depth,transaction = scout.capture_rgbd(pose)
                    if str(station['layer']) not in checks:
                        evidence = scout.validate_depth({'pose':pose},depth)
                        if evidence['failure_kind']=='backend_invalid':
                            raise RuntimeError('Invalid native depth')
                        if evidence['accepted']:
                            checks[str(station['layer'])] = evidence
                            pipeline.write_json(output/'checks.json',checks)
                    sl = np.s_[2::4,2::4]
                    z = depth[sl]
                    valid = np.isfinite(z) & (z>.2) & (z<14)
                    samples = np.maximum(rgb[sl],0)
                    meter = float(np.median(samples[valid] @ np.array([.2126,.7152,.0722],np.float32))) if valid.any() else 0
                    ev = float(np.clip(np.log2(.18/max(meter,1.e-6)),-8,8))
                    exposed = samples*2**ev
                    color = np.round(255*(exposed/(1+exposed))**(1/2.2)).astype(np.uint8)
                    with path.with_suffix('.tmp').open('wb') as stream:
                        np.savez(stream,z=np.rint(np.where(valid,z*1000,0)).astype(np.uint16),rgb=color,
                                 pose=json.dumps(pose),ev=ev,transaction=transaction)
                    path.with_suffix('.tmp').replace(path)
                if progress and (n%3==0 or n+1==len(poses)):
                    progress(dict(phase='RGB-D viewpoints',completed=n+1,total=len(poses)))
                if n%10==0 or n+1==len(poses):
                    pipeline.write_json(output/'progress.json',dict(stations=n+1,total=len(poses),elapsed_s=time.monotonic()-started,layer=station['layer']))
            if not checks:
                raise RuntimeError('No RGB-D depth spot check passed')
            pipeline.write_json(output/'capture-complete.json',dict(stations=len(poses),checked_layers=list(checks)))
        finally:
            if scout is not None:
                scout.close()
            if instance is not None:
                instance.close()


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('map',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    run(args.map,args.output)
