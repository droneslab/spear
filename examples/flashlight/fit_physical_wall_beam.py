"""Training-only beam proposal using frozen planes and stereo-midpoint light.

One global photometric scale, no pose normalization, no held-out evaluation.
This proposal is never an accepted or installed hardware calibration.
"""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from scipy.optimize import least_squares
from fit_wall_response import WALL_ROIS, fit_response, inverse_response
from inspect_wall_calibration import EXPOSURES, sha256
import beacon_power_response


def midpoint(rig):
    transform=rig['root_transforms']['flir_right']
    return -np.asarray(transform['R']).T@np.asarray(transform['T_m'])/2


def wall_points(pixels,camera,geometry):
    xy=cv2.undistortPoints(np.asarray(pixels,float).reshape(-1,1,2),
        np.asarray(camera['K']),np.asarray(camera['D'])).reshape(-1,2)
    rays=np.column_stack([xy,np.ones(len(xy))])
    normal=np.asarray(geometry['wall_normal_camera'])
    scale=geometry['signed_plane_distance_m']/(rays@normal)
    if np.any(scale<=0):
        raise ValueError('Wall intersections behind camera')
    return rays*scale[:,None]


def profile(theta,core,transition):
    # Flat core followed by a smooth monotonic Gaussian falloff. Transition is
    # independently fitted, not tied to the hardware's unspecified 60deg label.
    return np.exp(-np.maximum(theta-core,0.)**2/transition**2)


def fit_model(samples):
    theta=np.concatenate([s['theta'] for s in samples])
    measured=np.concatenate([s['signal'] for s in samples])
    physical=np.concatenate([s['physical'] for s in samples])
    def residual(p):
        predicted=np.exp(p[2])*physical*profile(theta,p[0],p[1])
        return np.log(np.maximum(predicted,1e-12))-np.log(measured)
    scale=float(np.median(measured/physical))
    fits=[least_squares(residual,[core,edge,np.log(scale)],
        bounds=([0.,.5,-30.],[45.,40.,30.]),loss='soft_l1',f_scale=.1,max_nfev=100)
        for core,edge in [(10.,15.),(22.,8.)]]
    good=[f for f in fits if f.success]
    if not good:
        raise ValueError('Training optimizer exhausted')
    return min(good,key=lambda f:f.cost).x


KNOTS=np.arange(0.,49.,6.)


def spline_profile(theta,parameters):
    # Positive decrements enforce nonincreasing intensity and fixed unit peak.
    log_values=np.r_[0.,-np.cumsum(np.exp(parameters[:8]))]
    return np.exp(np.interp(theta,KNOTS,log_values))


def fit_spline(samples,seed):
    theta=np.concatenate([s['theta'] for s in samples])
    measured=np.concatenate([s['signal'] for s in samples])
    physical=np.concatenate([s['physical'] for s in samples])
    initial=np.r_[np.log(np.maximum(-np.diff(np.log(np.maximum(
        profile(KNOTS,seed[0],seed[1]),1e-12))),1e-4)),seed[2]]
    def residual(p):
        prediction=np.exp(p[8])*physical*spline_profile(theta,p)
        errors=np.log(np.maximum(prediction,1e-12))-np.log(measured)
        curvature=np.diff(np.r_[0.,-np.cumsum(np.exp(p[:8]))],n=2)
        return np.r_[errors,curvature*np.sqrt(len(errors))*.05]
    result=least_squares(residual,initial,bounds=([-12.]*8+[-30.],[3.]*8+[30.]),
                         loss='soft_l1',f_scale=.1,max_nfev=100)
    if not result.success:
        raise ValueError('Spline optimization did not converge')
    return result.x


def ring_profile(theta,parameters):
    return np.exp(np.interp(theta,KNOTS,np.r_[0.,parameters[:8]]))


def fit_ring(samples,seed):
    theta=np.concatenate([s['theta'] for s in samples])
    measured=np.concatenate([s['signal'] for s in samples])
    physical=np.concatenate([s['physical'] for s in samples])
    initial=np.r_[np.clip(np.log(np.maximum(profile(KNOTS[1:],seed[0],seed[1]),1e-12)),-15,1.5),seed[2]]
    def residual(p):
        errors=np.log(np.maximum(np.exp(p[8])*physical*ring_profile(theta,p),1e-12))-np.log(measured)
        return np.r_[errors,np.diff(np.r_[0.,p[:8]],n=2)*np.sqrt(len(errors))*.05]
    fit=least_squares(residual,initial,bounds=([-15.]*8+[-30.],[1.5]*8+[30.]),
                      loss='soft_l1',f_scale=.1,max_nfev=100)
    if not fit.success:raise ValueError('Ring profile optimizer exhausted')
    return fit.x


def run(geometry_path,output):
    geometry=json.loads(geometry_path.read_text())
    rig_path=Path(geometry['rig_path'])
    if sha256(rig_path)!=geometry['rig_sha256']:
        raise ValueError('Rig changed')
    rig=json.loads(rig_path.read_text())
    emitter=midpoint(rig)
    camera=geometry['camera']
    loaded=[]
    yy,xx=np.mgrid[20:1200:24,20:1920:24]
    pixels=np.column_stack([xx.ravel(),yy.ravel()])
    for record in geometry['sessions']:
        if record['split']!='train' or not record['geometry']['accepted']:
            continue  # Held-out pixels never loaded by proposal fitting.
        images={}
        for source in record['inputs']:
            if sha256(source['path'])!=source['sha256']:
                raise ValueError('Hardware source changed')
            images[source['power'],source['exposure_us']]=cv2.imread(source['path'],0)[yy,xx].ravel()
        label=record['session'].removeprefix('light_calib_out_').split('_')[0]
        x0,y0,x1,y1=WALL_ROIS[label]
        mask=(pixels[:,0]>=x0)&(pixels[:,0]<x1)&(pixels[:,1]>=y0)&(pixels[:,1]<y1)
        for tag in record.get('mask_tags',record['tags']):
            corners=np.asarray(tag['corners_px'],np.float32)
            center=corners.mean(axis=0)
            expanded=(center+2.4*(corners-center)).astype(np.float32)
            mask &= np.array([cv2.pointPolygonTest(expanded,tuple(map(float,p)),False)<0 for p in pixels])
        triplets=[]
        for power in range(0,101,10):
            values=np.column_stack([images[power,e] for e in EXPOSURES])
            valid=mask&(values.min(axis=1)>3)&(values.max(axis=1)<240)
            triplets.extend(values[valid][::max(1,int(valid.sum())//120)][:120])
        loaded.append(dict(record=record,images=images,mask=mask,triplets=triplets))
    if len(loaded)<4:
        raise ValueError('Insufficient accepted training geometry')
    response=fit_response(np.concatenate([s['triplets'] for s in loaded]))
    fractions=[]
    for item in loaded:
        values=[]
        for power in range(0,101,10):
            ratios=[]
            for exposure in EXPOSURES:
                current,off,full=[item['images'][p,exposure] for p in (power,0,100)]
                valid=item['mask']&(current<240)&(full<240)&(off<240)&(full.astype(float)-off>10)
                signal=inverse_response(current,*response)-inverse_response(off,*response)
                total=inverse_response(full,*response)-inverse_response(off,*response)
                ratios.extend((signal[valid]/total[valid]).tolist())
            if not ratios:raise ValueError('Insufficient power-response training evidence')
            values.append(float(np.median(ratios)))
        fractions.append(values)
    power_curve=beacon_power_response.from_training_fractions(fractions,sha256(geometry_path))
    samples=[]
    for item in loaded:
        images=item['images']
        on,off=images[100,3999],images[0,3999]
        signal=(inverse_response(on,*response)-inverse_response(off,*response))/3999
        valid=item['mask']&(on<240)&(on.astype(float)-off>10)&(signal>0)
        points=wall_points(pixels,camera,item['record']['geometry'])
        vectors=points-emitter
        distance=np.linalg.norm(vectors,axis=1)
        direction=vectors/distance[:,None]
        normal=np.asarray(item['record']['geometry']['wall_normal_camera'])
        incidence=np.abs(direction@normal)
        theta=np.degrees(np.arccos(np.clip(direction[:,2],-1,1)))
        physical=3400*incidence/distance**2
        samples.append(dict(name=item['record']['session'],theta=theta[valid],
            signal=signal[valid],physical=physical[valid],
            angular_xy=np.degrees(np.arctan2(direction[valid,:2],direction[valid,2:3]))))
    p=fit_model(samples)
    cv=[];spline_cv=[];ring_cv=[]
    for i,held in enumerate(samples):
        q=fit_model(samples[:i]+samples[i+1:])
        pred=np.exp(q[2])*held['physical']*profile(held['theta'],q[0],q[1])
        cv.append(dict(session=held['name'],error=float(np.median(np.abs(pred-held['signal']))/
                       np.median(held['signal'])),parameters=q.tolist()))
        sp=fit_spline(samples[:i]+samples[i+1:],q)
        predicted=np.exp(sp[8])*held['physical']*spline_profile(held['theta'],sp)
        spline_cv.append(dict(session=held['name'],error=float(np.median(
            np.abs(predicted-held['signal']))/np.median(held['signal']))))
        rp=fit_ring(samples[:i]+samples[i+1:],q)
        predicted=np.exp(rp[8])*held['physical']*ring_profile(held['theta'],rp)
        ring_cv.append(dict(session=held['name'],error=float(np.median(
            np.abs(predicted-held['signal']))/np.median(held['signal']))))
    sp=fit_spline(samples,p)
    spline_better=np.mean([v['error'] for v in spline_cv]) < .95*np.mean([v['error'] for v in cv])
    rp=fit_ring(samples,p)
    selected='monotonic_spline' if spline_better else 'flat_core_gaussian_transition'
    best_cv=spline_cv if spline_better else cv
    if np.mean([v['error'] for v in ring_cv]) < .95*np.mean([v['error'] for v in best_cv]):selected='radial_ring_spline'
    report=dict(contract='spear.physical_wall_proposal.v1',status='training_proposal_only',
        geometry_sha256=sha256(geometry_path),response_parameters=response.tolist(),
        model='flat_core_gaussian_transition',core_degrees=float(p[0]),transition_degrees=float(p[1]),
        global_scale=float(np.exp(p[2])),center_cd=3400.,emitter_camera_xyz_m=emitter.tolist(),
        emitter_position_provenance='stereo_midpoint',aim_assumption='parallel_left_optical_axis',
        leave_one_training_pose_out=cv,validation_evaluated=False,accepted=False,
        spline=dict(knots_degrees=KNOTS.tolist(),parameters=sp.tolist(),
                    leave_one_training_pose_out=spline_cv),
        ring=dict(knots_degrees=KNOTS.tolist(),parameters=rp.tolist(),leave_one_training_pose_out=ring_cv),
        selected_training_model=selected,
        power_response_status='training_fitted_not_certified',power_response=power_curve,
        coverage=[dict(session=s['name'],radial_min_max=[float(s['theta'].min()),float(s['theta'].max())],
            xy_min=s['angular_xy'].min(axis=0).tolist(),xy_max=s['angular_xy'].max(axis=0).tolist()) for s in samples],
        limitations=['Unknown Gamma/LUT and lens shading','Uniform fixed wall reflectance assumption',
                     'Global scale is empirical, not absolute sensor calibration'])
    with output.open('x') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
    with output.with_suffix('.power.json').open('x') as stream:
        json.dump(power_curve,stream,indent=2,allow_nan=False)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--geometry',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(a.geometry,a.output)
