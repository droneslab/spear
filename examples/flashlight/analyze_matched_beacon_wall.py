"""Independent saved-pixel checks and unclipped display for the wall A/B."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
import sewer_stereo_raw as stereo
import matched_beacon
from export_beacon_ies import radial_distribution
from verified_array_io import load_verified_npy


def analyze(root):
    root=Path(root).resolve();m=json.loads((root/'manifest.json').read_text())
    if m['status']!='captured_requires_analysis': raise ValueError('Incomplete wall probe')
    calibration=stereo.load_calibration(root)
    result=dict(contract='spear.matched_beacon_wall_analysis.v1',hardware_calibrated=False,eyes={})
    state={(s['mode'],s['power']):s for s in m['states']}
    if len(m['states'])!=5 or set(state)!={('original',0),('original',100),('matched',0),('matched',50),('matched',100)}:
        raise ValueError('Unexpected wall capture matrix')
    for s in state.values():
        matched_beacon.require_cones(s['runtime'])
    for eye in ('left','right'):
        arrays={}
        for key,s in state.items():
            paths=s['eyes'][eye]
            for kind in ('original','linear'):
                item=paths[kind];a=load_verified_npy(root/item['path'],item['sha256'])
                if not np.isfinite(a).all(): raise ValueError('Nonfinite wall pixels')
                if kind=='linear': arrays[key]=a.astype(np.float32)
            preview=root/f'{key[0]}_{key[1]:03d}_{eye}_1ms.png'
            preview.write_bytes(stereo._preview_png(stereo.rggb_from_linear(arrays[key],1000)))
        old=arrays['original',100]-arrays['original',0]
        new=arrays['matched',100]-arrays['matched',0]
        half=arrays['matched',50]-arrays['matched',0]
        camera=calibration['cameras']['flir_'+eye]
        y,x=np.mgrid[12:1200:24,12:1920:24]
        xy=cv2.undistortPoints(np.stack([x,y],axis=-1).astype(float).reshape(-1,1,2),
            np.asarray(camera['K']),np.asarray(camera['D'])).reshape(-1,2)
        # Transform calibrated eye rays into world using the recorded applied
        # rig pose, intersect the front face of the 3m wall, then measure angle
        # from the actual stereo-midpoint light (not camera-centered pixels).
        r=state['matched',100]['runtime'];rig=r['rig_pose']
        rotation=stereo._ue_rotator_matrix(rig[eye]['rotation'])
        origin=np.array([rig[eye]['location'][k] for k in 'xyz'])
        light=np.array([rig['light']['location'][k] for k in 'xyz'])
        rays=(rotation @ stereo.CV_FROM_UE.T @ np.column_stack([xy,np.ones(len(xy))]).T).T
        points=origin+rays*((300-origin[0])/rays[:,0])[:,None]
        direction=points-light;distance=np.linalg.norm(direction,axis=1)
        theta=np.degrees(np.arccos(np.clip(direction[:,0]/distance,-1,1)))
        old_s=old[y,x].mean(axis=2).ravel();new_s=new[y,x].mean(axis=2).ravel()
        half_s=half[y,x].mean(axis=2).ravel()
        plateau=(theta<24)&(old_s>1)
        # Locked candidate parameters, independently read from the source fit
        # would be stronger provenance; these are the exported radial v1 values.
        expected=radial_distribution(33.18392744943455,2.207400424277906,theta)
        ratio=new_s[plateau]/old_s[plateau]
        relative=np.abs(ratio-expected[plateau])/expected[plateau]
        center=(theta<3)&(old_s>1)
        power=np.abs(new_s-2*half_s)/np.maximum(new_s,1)
        corrected=new_s*distance**3/direction[:,0]
        corrected/=np.median(corrected[center])
        field=(theta<38)&(expected>.05)
        field_error=np.abs(corrected[field]-expected[field])/expected[field]
        report=dict(center_new_over_old=float(np.median(new_s[center]/old_s[center])),
            median_profile_ratio_error=float(np.median(relative)),
            p95_profile_ratio_error=float(np.percentile(relative,95)),
            median_doubling_error=float(np.median(power[theta<30])),
            valid_plateau_samples=int(plateau.sum()),
            full_field_median_shape_error=float(np.median(field_error)),
            full_field_p95_shape_error=float(np.percentile(field_error,95)),
            full_field_max_angle_degrees=float(theta[field].max()),
            scope='Profile ratio inside old flat cone and geometry-corrected shape to 38 degrees; not absolute lux certification')
        report['pass']=(abs(report['center_new_over_old']-1)<.02 and
            report['p95_profile_ratio_error']<.03 and report['median_doubling_error']<.02
            and report['full_field_p95_shape_error']<.05)
        result['eyes'][eye]=report
    result['pass']=all(e['pass'] for e in result['eyes'].values())
    (root/'analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    page='''<!doctype html><meta charset="utf-8"><title>Matched beacon wall A/B</title>
<style>body{background:#151515;color:white;font:16px system-ui;margin:24px}img{width:48%}a{color:#9df}</style>
<h1>Unreal wall: original → matched beacon</h1><p>Both at100%, fixed1ms display. Same linear RAW derivation, no frame normalization. This checks the imported beam; it does not certify full hardware radiometry or sewer realism.</p>
<img src="original_100_left_1ms.png"><img src="matched_100_left_1ms.png">
<h2>Measured checks</h2><pre>'''+json.dumps(result,indent=2)+'''</pre><a href="analysis.json">Analysis</a> · <a href="manifest.json">Runtime evidence</a>'''
    (root/'index.html').write_text(page)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root')
    print(json.dumps(analyze(p.parse_args().root),indent=2))
