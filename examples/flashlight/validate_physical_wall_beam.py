"""One-shot frozen-model held-out check. Never refits scale or parameters."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from fit_wall_response import WALL_ROIS, inverse_response, response_residual
from fit_physical_wall_beam import wall_points, profile, spline_profile, ring_profile
from inspect_wall_calibration import sha256, EXPOSURES


def run(geometry_path,proposal_path,output):
    if output.exists():
        raise ValueError('Held-out evaluation already exists; do not optimize against it')
    geometry=json.loads(geometry_path.read_text())
    proposal=json.loads(proposal_path.read_text())
    if sha256(geometry_path)!=proposal['geometry_sha256'] and not (
        geometry.get('frozen_training_geometry_sha256')==proposal['geometry_sha256'] and
        geometry.get('frozen_proposal_sha256')==sha256(proposal_path)):
        raise ValueError('Frozen geometry changed')
    response=proposal['response_parameters']
    emitter=np.asarray(proposal['emitter_camera_xyz_m'])
    scale=proposal['global_scale']
    if proposal['selected_training_model']=='monotonic_spline':
        scale=np.exp(proposal['spline']['parameters'][8])
    if proposal['selected_training_model']=='radial_ring_spline':scale=np.exp(proposal['ring']['parameters'][8])
    yy,xx=np.mgrid[20:1200:24,20:1920:24]
    pixels=np.column_stack([xx.ravel(),yy.ravel()])
    records=[]
    for item in geometry['sessions']:
        if item['split']!='validation' or not item['geometry']['accepted']:
            continue
        images={}
        for src in item['inputs']:
            if src['power'] not in (0,100):continue
            if sha256(src['path'])!=src['sha256']:raise ValueError('Hardware changed')
            images[src['power'],src['exposure_us']]=cv2.imread(src['path'],0)[yy,xx].ravel()
        label=item['session'].removeprefix('light_calib_out_').split('_')[0]
        x0,y0,x1,y1=WALL_ROIS[label]
        mask=(pixels[:,0]>=x0)&(pixels[:,0]<x1)&(pixels[:,1]>=y0)&(pixels[:,1]<y1)
        for tag in item.get('mask_tags',item['tags']):
            corners=np.asarray(tag['corners_px'],np.float32);center=corners.mean(axis=0)
            corners=(center+2.4*(corners-center)).astype(np.float32)
            mask &= np.array([cv2.pointPolygonTest(corners,tuple(map(float,p)),False)<0 for p in pixels])
        triplets=np.column_stack([images[100,e] for e in EXPOSURES])
        valid_triplets=triplets[mask&(triplets.min(axis=1)>3)&(triplets.max(axis=1)<240)]
        response_error=float(np.median(np.abs(np.expm1(response_residual(response,valid_triplets)))))
        on,off=images[100,3999],images[0,3999]
        signal=(inverse_response(on,*response)-inverse_response(off,*response))/3999
        valid=mask&(on<240)&(on.astype(float)-off>10)&(signal>0)
        points=wall_points(pixels,geometry['camera'],item['geometry'])
        vector=points-emitter; distance=np.linalg.norm(vector,axis=1)
        direction=vector/distance[:,None]
        incidence=np.abs(direction@np.asarray(item['geometry']['wall_normal_camera']))
        physical=3400*incidence/distance**2
        theta=np.degrees(np.arccos(np.clip(direction[:,2],-1,1)))
        if proposal['selected_training_model']=='monotonic_spline':
            shape=spline_profile(theta,proposal['spline']['parameters'])
        elif proposal['selected_training_model']=='radial_ring_spline':
            shape=ring_profile(theta,proposal['ring']['parameters'])
        else:shape=profile(theta,proposal['core_degrees'],proposal['transition_degrees'])
        predicted=scale*physical*shape
        error=float(np.median(np.abs(predicted[valid]-signal[valid]))/np.median(signal[valid]))
        records.append(dict(session=item['session'],valid_pixels=int(valid.sum()),
            corrected_signal_error=error,signal_gate_pass=error<=.1,
            response_error=response_error,response_gate_pass=response_error<=.05,
            edge_gate_status='not_yet_measured',radial_coverage_degrees=[
                float(theta[valid].min()),float(theta[valid].max())]))
    report=dict(contract='spear.hardware_wall_validation.v1',
        validation_protocol=geometry.get('validation_protocol','original_held_out'),
        proposal_sha256=sha256(proposal_path),geometry_sha256=sha256(geometry_path),
        sessions=records,scale_refitted=False,parameters_refitted=False,
        signal_and_response_pass=len(records)>=2 and all(r['signal_gate_pass'] and
            r['response_gate_pass'] for r in records),hardware_calibration_accepted=False,
        warning='Single final held-out evaluation. Failed results do not authorize further held-out-guided fitting.')
    with output.open('x') as stream:json.dump(report,stream,indent=2,allow_nan=False)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--geometry',type=Path,required=True)
    p.add_argument('--proposal',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(a.geometry,a.proposal,a.output)
