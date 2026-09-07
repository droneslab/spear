"""Geometric tag audit from saved linear pixels; never rerenders or edits RAW."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np


def run(root,geometry_path):
    manifest=json.loads((root/'manifest.json').read_text())
    geometry=json.loads(geometry_path.read_text())
    source=next(r for r in geometry['sessions'] if r['session']==manifest['reference_session'])
    expected={t['tag_id']:np.asarray(t['corners_px']) for t in source['tags']}
    linear=np.load(root/'alignment_left_linear.npy',allow_pickle=False).astype(float)
    # Fixed 400 linear-unit white point for alignment diagnostics ONLY. This is
    # not the training-derived hardware-comparison display or sensor encoding.
    gray=np.mean(linear,axis=2)
    preview=np.round(np.clip(gray/400,0,1)**(1/2.2)*255).astype(np.uint8)
    dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    detector=cv2.aruco.ArucoDetector(dictionary)
    corners,ids,_=detector.detectMarkers(preview)
    findings=[]
    for tag_id,points in zip([] if ids is None else ids.ravel(),corners):
        if tag_id in expected:
            error=np.linalg.norm(points.reshape(4,2)-expected[tag_id],axis=1)
            findings.append(dict(tag_id=int(tag_id),rms_px=float(np.sqrt(np.mean(error**2))),
                                 max_px=float(error.max())))
    overlay=cv2.cvtColor(preview,cv2.COLOR_GRAY2BGR)
    for points in expected.values():
        cv2.polylines(overlay,[np.round(points).astype(np.int32)],True,(0,255,0),1)
    cv2.imwrite(str(root/'alignment_diagnostic.png'),overlay)
    for label in ('measurement_off','measurement_on'):
        data=np.load(root/f'{label}_left_linear.npy',allow_pickle=False).astype(float)
        view=np.round(np.clip(data/400,0,1)**(1/2.2)*255).astype(np.uint8)
        cv2.imwrite(str(root/f'{label}_diagnostic.png'),view[...,::-1])
    report=dict(status='pass' if len(findings)==len(expected) and all(
        f['rms_px']<=2 and f['max_px']<=5 for f in findings) else 'fail',
        expected_ids=sorted(expected),detected_ids=[] if ids is None else ids.ravel().tolist(),
        findings=findings,display='fixed 400 linear-unit white; geometry diagnostic only')
    with (root/'alignment-audit.json').open('x') as stream:
        json.dump(report,stream,indent=2)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--geometry',type=Path,required=True)
    a=p.parse_args();run(a.root,a.geometry)
