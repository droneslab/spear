"""Training-only capture motion, single-frame geometry and power diagnostics.

Read-only hardware inputs; no candidate promotion or held-out pixel access.
"""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np

from reconstruct_wall_geometry import fit_plane
from fit_wall_response import WALL_ROIS, inverse_response
from inspect_wall_calibration import EXPOSURES, sha256


def run(geometry_path,fit_path,output):
    if output.exists():raise ValueError('Fresh diagnostic output required')
    reconstruction=json.loads(geometry_path.read_text())
    fitted=json.loads(fit_path.read_text())
    response=fitted['response_parameters']
    parameters=cv2.aruco.DetectorParameters()
    parameters.cornerRefinementMethod=cv2.aruco.CORNER_REFINE_SUBPIX
    detector=cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(
        cv2.aruco.DICT_APRILTAG_36h11),parameters)
    records=[]
    for session in reconstruction['sessions']:
        if session['split']!='train':continue
        images={}; detections={}; sources=[]
        for source in session['inputs']:
            if sha256(source['path'])!=source['sha256']:raise ValueError('Hardware source changed')
            key=(source['power'],source['exposure_us'])
            frame=cv2.imread(source['path'],cv2.IMREAD_UNCHANGED)
            if frame is None or frame.dtype!=np.uint8 or frame.shape!=(1200,1920):
                raise ValueError('Expected native Mono8')
            images[key]=frame
            corners,ids,_=detector.detectMarkers(frame)
            detections[key]={int(i):c.reshape(4,2) for i,c in zip(
                [] if ids is None else ids.ravel(),corners)}
            sources.append(source)
        reference=detections[100,3999]
        if len(reference)<3:raise ValueError('Reference frame missing tags')
        motion=[]
        for key,tags in detections.items():
            common=sorted(set(tags)&set(reference))
            if len(common)<3:continue
            a=np.concatenate([reference[t] for t in common])
            b=np.concatenate([tags[t] for t in common])
            delta=np.linalg.norm(b-a,axis=1)
            homography,_=cv2.findHomography(a,b,0)
            residual=np.linalg.norm(cv2.perspectiveTransform(a[:,None,:],homography)[:,0]-b,axis=1)
            motion.append(dict(power=key[0],exposure_us=key[1],ids=common,
                tags=[dict(tag_id=int(i),corners_px=tags[i].tolist()) for i in sorted(tags)],
                median_corner_displacement_px=float(np.median(delta)),max_corner_displacement_px=float(delta.max()),
                homography_residual_rms_px=float(np.sqrt(np.mean(residual**2))),
                reference_to_frame_homography=homography.tolist()))
        reference_tags=[dict(tag_id=i,corners_px=c.tolist()) for i,c in sorted(reference.items())]
        single=fit_plane(reference_tags,reconstruction['camera'])
        label=session['session'].removeprefix('light_calib_out_').split('_')[0]
        x0,y0,x1,y1=WALL_ROIS[label]
        yy,xx=np.mgrid[y0:y1:24,x0:x1:24]
        points=np.column_stack([xx.ravel(),yy.ravel()]).astype(np.float32)
        keep=np.ones(len(points),bool)
        for corners in reference.values():
            center=corners.mean(axis=0); expanded=(center+2.4*(corners-center)).astype(np.float32)
            keep &= np.array([cv2.pointPolygonTest(expanded,tuple(map(float,p)),False)<0 for p in points])
        points=points[keep]
        sampled={}
        registration=[]
        motions={(m['power'],m['exposure_us']):m for m in motion}
        for key,frame in images.items():
            usable=key in motions and motions[key]['homography_residual_rms_px']<=1.
            projected=cv2.perspectiveTransform(points[:,None,:],np.asarray(
                motions[key]['reference_to_frame_homography']))[:,0] if usable else points
            registration.append(dict(power=key[0],exposure_us=key[1],
                method='tag_homography' if usable else 'identity_static_session_assumption'))
            samples=cv2.remap(frame,projected[:,0:1],projected[:,1:2],cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,borderValue=255).ravel()
            sampled[key]=samples
        power=[]
        for level in range(0,101,10):
            ratios=[];bracket_ratios=[]
            for exposure in EXPOSURES:
                if not all(k in sampled for k in ((level,exposure),(0,exposure),(100,exposure))):continue
                current,off,full=[sampled[k,exposure] for k in (level,0,100)]
                valid=(current<240)&(full<240)&(off<240)&(full.astype(float)-off>10)
                signal=inverse_response(current,*response)-inverse_response(off,*response)
                total=inverse_response(full,*response)-inverse_response(off,*response)
                if valid.sum()>30:
                    values=signal[valid]/total[valid]
                    ratios.extend(values.tolist())
                    bracket_ratios.append(dict(exposure_us=exposure,samples=int(valid.sum()),
                        median_full_power_fraction=float(np.median(values))))
            power.append(dict(command_percent=level,samples=len(ratios),
                brackets=bracket_ratios,
                median_full_power_fraction=float(np.median(ratios)) if ratios else None,
                p10_p90=np.percentile(ratios,[10,90]).tolist() if ratios else None))
        brackets=[]
        for level in (50,100):
            if not all((level,e) in sampled for e in EXPOSURES):continue
            values=np.column_stack([sampled[level,e] for e in EXPOSURES])
            valid=(values.min(axis=1)>3)&(values.max(axis=1)<240)
            rates=inverse_response(values[valid],*response)/np.asarray(EXPOSURES)
            inconsistency=np.abs(rates[:,1:]/rates[:,:1]-1)
            brackets.append(dict(power=level,registered_exposure_rate_error=float(np.median(inconsistency)),
                                 valid_samples=int(valid.sum())))
        result=dict(session=session['session'],split='train',source_hashes=sources,
            motion=motion,power_response=power,registered_exposure_checks=brackets,
            registration=registration,
            original_geometry=session['geometry'],same_frame_geometry=single,reference_tags=reference_tags)
        records.append(result)
        print(session['session'],'motion max',max(m['max_corner_displacement_px'] for m in motion),
            'original/single RMS',session['geometry'].get('reprojection_rms_px'),single.get('reprojection_rms_px'),flush=True)
    report=dict(contract='spear.training_wall_diagnostics.v1',status='diagnostic_only',
        geometry_source_sha256=sha256(geometry_path),frozen_response=response,
        validation_pixels_read=False,validation_metrics_read=False,profile_installed=False,
        sessions=records,limitations=['Registration uses distorted-image homographies; diagnostics only',
        'Motion includes detection jitter and does not by itself prove physical camera movement',
        'Power ratios assume no light aim/position movement independent of camera'])
    with output.open('x') as stream:json.dump(report,stream,indent=2,allow_nan=False)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--geometry',type=Path,required=True)
    p.add_argument('--fit',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(a.geometry,a.fit,a.output)
