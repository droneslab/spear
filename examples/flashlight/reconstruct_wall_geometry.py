"""Freeze per-session metric planar geometry from bracket-selected AprilTags.

Camera intrinsics/tag size stay fixed. All detections and input hashes are kept;
rejected geometry cannot silently enter beam fitting.
"""
import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares

from inspect_wall_calibration import EXPOSURES, sha256
from fit_wall_response import HOLDOUT

SIDE = .1215
SQUARE = np.array([[-1,1,0],[1,1,0],[1,-1,0],[-1,-1,0]], float)*SIDE/2


def candidates(corners, camera):
    k, d = np.asarray(camera['K'], float), np.asarray(camera['D'], float)
    result = cv2.solvePnPGeneric(SQUARE, np.asarray(corners, float), k, d,
                                flags=cv2.SOLVEPNP_IPPE_SQUARE)
    poses = []
    for r, t in zip(result[1], result[2]):
        rotation = cv2.Rodrigues(r)[0]
        if np.min((SQUARE@rotation.T+t.ravel())[:,2]) <= 0:
            continue
        projected = cv2.projectPoints(SQUARE, r, t, k, d)[0].reshape(4,2)
        errors = np.linalg.norm(projected-np.asarray(corners), axis=1)
        poses.append(dict(r=r.ravel(), t=t.ravel(), rotation=rotation,
                          rms=float(np.sqrt(np.mean(errors**2)))))
    return sorted(poses, key=lambda p:p['rms'])


def fit_plane(tags, camera):
    if len(tags) < 3:
        return dict(accepted=False, reason='Fewer than three reliable tag IDs')
    k, d = np.asarray(camera['K'], float), np.asarray(camera['D'], float)
    choices = [candidates(t['corners_px'], camera) for t in tags]
    if not all(choices):
        return dict(accepted=False, reason='No positive-depth tag solution')
    # Try both anchor solutions, choosing other tags by joint normal agreement.
    solutions = []
    for anchor in choices[0]:
        r0, t0 = anchor['rotation'], anchor['t']
        initial = list(anchor['r'])+list(t0)
        for options in choices[1:]:
            pose = min(options, key=lambda p:p['rms']+10*np.linalg.norm(
                p['rotation'][:,2]-r0[:,2]))
            center = r0.T@(pose['t']-t0)
            relative = r0.T@pose['rotation']
            initial.extend([center[0], center[1], np.arctan2(relative[1,0],relative[0,0])])

        def points(parameters):
            all_points = [SQUARE]
            for x,y,yaw in np.asarray(parameters[6:]).reshape(-1,3):
                c,s = np.cos(yaw), np.sin(yaw)
                rotation = np.array([[c,-s,0],[s,c,0],[0,0,1]])
                all_points.append(SQUARE@rotation.T+[x,y,0])
            return np.concatenate(all_points)

        observed = np.concatenate([t['corners_px'] for t in tags])
        def residual(p):
            projected = cv2.projectPoints(points(p),p[:3],p[3:6],k,d)[0].reshape(-1,2)
            return (projected-observed).ravel()
        fit = least_squares(residual, initial, max_nfev=100, loss='linear')
        errors = np.linalg.norm(residual(fit.x).reshape(-1,2),axis=1)
        world = points(fit.x)
        rotation = cv2.Rodrigues(fit.x[:3])[0]
        depth = (world@rotation.T+fit.x[3:6])[:,2]
        solutions.append(dict(accepted=bool(fit.success and depth.min()>0 and
            np.sqrt(np.mean(errors**2))<=2 and errors.max()<=5),
            reprojection_rms_px=float(np.sqrt(np.mean(errors**2))),
            maximum_corner_error_px=float(errors.max()), minimum_depth_m=float(depth.min()),
            wall_to_camera_rvec=fit.x[:3].tolist(), wall_to_camera_translation_m=fit.x[3:6].tolist(),
            wall_normal_camera=rotation[:,2].tolist(),
            signed_plane_distance_m=float(rotation[:,2]@fit.x[3:6]),
            tag_corners_wall_m=world.reshape(-1,4,3).tolist(),
            anchor_tag_id=tags[0]['tag_id'], optimizer_success=bool(fit.success)))
    best = min(solutions, key=lambda s:(not s['accepted'],s['reprojection_rms_px']))
    best['alternative_rms_px'] = [s['reprojection_rms_px'] for s in solutions]
    if not best['accepted']:
        best['reason'] = 'Joint planar reprojection/depth gate failed'
    return best


def run(root, rig_path, output):
    rig = json.loads(rig_path.read_text())
    camera = rig['cameras']['flir_left']
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(
        cv2.aruco.DICT_APRILTAG_36h11), params)
    sessions = sorted(root.glob('light_calib_out_*'))
    if len(sessions)!=9:
        raise ValueError('Expected exactly nine hardware sessions')
    records=[]
    for session in sessions:
        with (session/'captures.csv').open() as stream:
            rows=list(csv.DictReader(stream))
        keys=[(int(float(r['level_percent'])),int(float(r['actual_exposure_us']))) for r in rows]
        if len(keys)!=33 or set(keys)!={(p,e) for p in range(0,101,10) for e in EXPOSURES}:
            raise ValueError('Invalid hardware matrix')
        sources=[]; selected={}
        for row,key in zip(rows,keys):
            path=(session/'sweep'/Path(row['path']).name).resolve()
            if session.resolve() not in path.parents:
                raise ValueError('Source escaped session')
            frame=cv2.imread(str(path),cv2.IMREAD_UNCHANGED)
            if frame is None or frame.dtype!=np.uint8 or frame.shape!=(1200,1920):
                raise ValueError('Not native Mono8')
            sources.append(dict(path=str(path),sha256=sha256(path),power=key[0],exposure_us=key[1]))
            if key[0] not in (0,50,100):
                continue
            corners,ids,_=detector.detectMarkers(frame)
            for tag_id, pixels in zip([] if ids is None else ids.ravel(), corners):
                pixels=pixels.reshape(4,2)
                opts=candidates(pixels,camera)
                if not opts:
                    continue
                x,y,w,h=cv2.boundingRect(pixels)
                patch=frame[max(y,0):min(y+h,1200),max(x,0):min(x+w,1920)]
                saturation=float(np.mean(patch>=250))
                score=opts[0]['rms']+5*saturation
                record=dict(tag_id=int(tag_id),corners_px=pixels.tolist(),score=score,
                    source=str(path),power=key[0],exposure_us=key[1],saturation_fraction=saturation)
                if tag_id not in selected or score<selected[tag_id]['score']:
                    selected[tag_id]=record
        tags=sorted(selected.values(),key=lambda t:t['tag_id'])
        geometry=fit_plane(tags,camera)
        split='validation' if any(session.name.startswith('light_calib_out_'+p) for p in HOLDOUT) else 'train'
        records.append(dict(session=session.name,split=split,inputs=sources,
            csv_sha256=sha256(session/'captures.csv'),tags=tags,geometry=geometry,
            gain_db_range=[min(float(r['gain_db']) for r in rows),max(float(r['gain_db']) for r in rows)]))
        print(session.name,split,len(tags),geometry.get('reprojection_rms_px'),geometry['accepted'],flush=True)
    accepted={split:sum(r['split']==split and r['geometry']['accepted'] for r in records)
              for split in ('train','validation')}
    dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    tag_cells={str(tag['tag_id']):cv2.aruco.generateImageMarker(dictionary,tag['tag_id'],8).tolist()
               for record in records for tag in record['tags']}
    report=dict(contract='spear.hardware_wall_geometry.v1', rig_path=str(rig_path),
        rig_sha256=sha256(rig_path),camera=camera,camera_identity='assumed_left',tag_side_m=SIDE,
        geometry_mode='independent_session_planes',
        shared_layout_status='not_yet_jointly_validated',sessions=records,accepted_counts=accepted,
        count_gate_pass=accepted['train']>=4 and accepted['validation']>=2,
        tag_cells=tag_cells,hardware_calibration_accepted=False)
    with output.open('x') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input-root',type=Path,required=True)
    p.add_argument('--rig-file',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    run(a.input_root,a.rig_file,a.output)
