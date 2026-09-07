"""Reused validation geometry with TRAINING-FROZEN tag layout; no layout fit."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from inspect_wall_calibration import sha256


def solve(tags,layout,camera):
    ids=sorted(set(tags)&set(range(4)))
    if len(ids)<3:return None
    points=np.concatenate([layout[i] for i in ids]).astype(float)
    pixels=np.concatenate([tags[i] for i in ids]).astype(float)
    k,d=np.asarray(camera['K']),np.asarray(camera['D'])
    candidates=cv2.solvePnPGeneric(points,pixels,k,d,flags=cv2.SOLVEPNP_IPPE)
    results=[]
    for r,t in zip(candidates[1],candidates[2]):
        r,t=cv2.solvePnPRefineLM(points,pixels,k,d,r,t)
        rotation=cv2.Rodrigues(r)[0];depth=(points@rotation.T+t.ravel())[:,2]
        projected=cv2.projectPoints(points,r,t,k,d)[0].reshape(-1,2)
        error=np.linalg.norm(projected-pixels,axis=1)
        rms=float(np.sqrt(np.mean(error**2)))
        results.append(dict(accepted=bool(depth.min()>0 and rms<=2 and error.max()<=5),
            reprojection_rms_px=rms,maximum_corner_error_px=float(error.max()),observed_ids=ids,
            wall_to_camera_rvec=r.ravel().tolist(),wall_to_camera_translation_m=t.ravel().tolist(),
            wall_normal_camera=rotation[:,2].tolist(),signed_plane_distance_m=float(rotation[:,2]@t.ravel()),
            tag_corners_wall_m=layout.tolist()))
    return min(results,key=lambda g:(not g['accepted'],g['reprojection_rms_px'])) if results else None


def run(training,proposal,output):
    data=json.loads(training.read_text());frozen=json.loads(proposal.read_text())
    if sha256(training)!=frozen['geometry_sha256']:raise ValueError('Frozen proposal/input mismatch')
    params=cv2.aruco.DetectorParameters();params.cornerRefinementMethod=cv2.aruco.CORNER_REFINE_APRILTAG
    detector=cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11),params)
    layout=np.asarray(data['shared_layout']);camera=data['camera']
    for record in data['sessions']:
        if record['split']!='validation':continue
        candidates=[]
        for src in record['inputs']:
            if src['power'] not in (50,100):continue
            if sha256(src['path'])!=src['sha256']:raise ValueError('Validation input changed')
            corners,ids,_=detector.detectMarkers(cv2.imread(src['path'],0))
            tags={int(i):p.reshape(4,2) for i,p in zip([] if ids is None else ids.ravel(),corners)}
            solved=solve(tags,layout,camera)
            if solved and solved['accepted']:candidates.append(dict(geometry=solved,source=src))
        if not candidates:
            record['geometry']=dict(accepted=False,reason='No reliable fixed-layout validation pose');continue
        selected=min(candidates,key=lambda c:(-len(c['geometry']['observed_ids']),c['geometry']['reprojection_rms_px']))
        g=selected['geometry'];record['geometry']=g;record['geometry_source']=selected['source']
        projected=cv2.projectPoints(layout.reshape(-1,3),np.asarray(g['wall_to_camera_rvec']),
            np.asarray(g['wall_to_camera_translation_m']),np.asarray(camera['K']),np.asarray(camera['D']))[0].reshape(4,4,2)
        record['mask_tags']=[dict(tag_id=i,corners_px=p.tolist(),source='projected_shared_layout_not_observation') for i,p in enumerate(projected)]
        print(record['session'],g['reprojection_rms_px'],g['observed_ids'],flush=True)
    data.update(frozen_training_geometry_sha256=sha256(training),frozen_proposal_sha256=sha256(proposal),
                validation_protocol='reused_validation_regression_not_fresh_blind_test')
    with output.open('x') as stream:json.dump(data,stream,indent=2,allow_nan=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('training','proposal','output'):p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args();run(a.training,a.proposal,a.output)
