"""Compare line-based AprilTag refinement with frozen SUBPIX training geometry."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from reconstruct_wall_geometry import fit_plane
from inspect_wall_calibration import sha256


def run(source,output):
    original=json.loads(source.read_text())
    params=cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod=cv2.aruco.CORNER_REFINE_APRILTAG
    detector=cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11),params)
    report=dict(contract='spear.training_tag_refinement_diagnostic.v1',
        validation_pixels_read=False,method='CORNER_REFINE_APRILTAG',sessions=[])
    for session in original['sessions']:
        if session['split']!='train':continue
        frames=[]
        for src in session['inputs']:
            if src['power'] not in (50,100):continue
            if sha256(src['path'])!=src['sha256']:raise ValueError('Hardware input changed')
            frame=cv2.imread(src['path'],0)
            corners,ids,_=detector.detectMarkers(frame)
            tags=[dict(tag_id=int(i),corners_px=c.reshape(4,2).tolist()) for i,c in
                  zip([] if ids is None else ids.ravel(),corners)]
            tags.sort(key=lambda t:t['tag_id'])
            geometry=fit_plane(tags,original['camera'])
            frames.append(dict(source=src,tags=tags,geometry=geometry))
        report['sessions'].append(dict(session=session['session'],split='train',frames=frames))
        print(session['session'],[(f['source']['power'],f['source']['exposure_us'],
            round(f['geometry'].get('reprojection_rms_px',999),3),f['geometry']['accepted']) for f in frames],flush=True)
    with output.open('x') as stream:json.dump(report,stream,indent=2,allow_nan=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--geometry',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path);a=p.parse_args();run(a.geometry,a.output)
