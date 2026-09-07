"""Training-only common tag layout and fixed-shape aim ablations; no promotion."""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from scipy.optimize import least_squares
from reconstruct_wall_geometry import SQUARE
from fit_physical_wall_beam import wall_points, midpoint, profile
from fit_wall_response import WALL_ROIS, inverse_response
from inspect_wall_calibration import sha256


def shared_geometry(records,camera):
    k,d=np.asarray(camera['K']),np.asarray(camera['D'])
    layouts=[];poses=[]
    for record in records:
        frame=record['frame']; geometry=frame['geometry']
        ids=[t['tag_id'] for t in frame['tags']]
        if not set(ids)<=set(range(4)) or ids[0]!=0:raise ValueError('Require known IDs with common anchor 0')
        corners=np.asarray(geometry['tag_corners_wall_m'])
        local=[]
        for tag in corners[1:]:
            center=tag.mean(axis=0); edge=tag[1]-tag[0]
            local.extend([center[0],center[1],np.arctan2(edge[1],edge[0])])
        if ids==[0,1,2,3]:layouts.append(local)
        poses.extend(geometry['wall_to_camera_rvec']+geometry['wall_to_camera_translation_m'])
    initial=np.r_[np.median(layouts,axis=0),poses]
    def object_points(p):
        values=[SQUARE]
        for x,y,angle in p[:9].reshape(3,3):
            c,s=np.cos(angle),np.sin(angle)
            rotation=np.array([[c,-s,0],[s,c,0],[0,0,1]])
            values.append(SQUARE@rotation.T+[x,y,0])
        return np.concatenate(values)
    def residual(p):
        points=object_points(p); errors=[]
        for i,record in enumerate(records):
            pose=p[9+i*6:15+i*6]
            ids=[t['tag_id'] for t in record['frame']['tags']]
            visible=np.concatenate([points[4*i:4*i+4] for i in ids])
            predicted=cv2.projectPoints(visible,pose[:3],pose[3:],k,d)[0].reshape(-1,2)
            observed=np.concatenate([t['corners_px'] for t in record['frame']['tags']])
            errors.extend((predicted-observed).ravel())
        return np.asarray(errors)
    fit=least_squares(residual,initial,max_nfev=100,loss='linear')
    residuals=residual(fit.x).reshape(-1,2);offset=0
    result=[]
    for i,record in enumerate(records):
        p=fit.x[9+i*6:15+i*6]; rotation=cv2.Rodrigues(p[:3])[0]
        count=4*len(record['frame']['tags'])
        error=np.linalg.norm(residuals[offset:offset+count],axis=1);offset+=count
        depths=(object_points(fit.x)@rotation.T+p[3:])[:,2]
        result.append(dict(session=record['session'],observed_ids=[t['tag_id'] for t in record['frame']['tags']],geometry=dict(
            accepted=bool(fit.success and error.max()<=5 and np.sqrt(np.mean(error**2))<=2 and depths.min()>0),
            reprojection_rms_px=float(np.sqrt(np.mean(error**2))),maximum_corner_error_px=float(error.max()),
            wall_to_camera_rvec=p[:3].tolist(),wall_to_camera_translation_m=p[3:].tolist(),
            wall_normal_camera=rotation[:,2].tolist(),signed_plane_distance_m=float(rotation[:,2]@p[3:]),
            tag_corners_wall_m=object_points(fit.x).reshape(4,4,3).tolist())))
    return dict(optimizer_success=bool(fit.success),sessions=result,
                all_geometry_pass=all(r['geometry']['accepted'] for r in result))


def prediction(sample,p,beam,mode):
    axis=np.array([0.,0.,1.])
    if mode=='aim':
        axis=np.r_[np.tan(np.radians(p[1:3])),1.];axis/=np.linalg.norm(axis)
    theta=np.degrees(np.arccos(np.clip(sample['direction']@axis,-1,1)))
    result=np.exp(p[0])*sample['physical']*profile(theta,beam['core_degrees'],beam['transition_degrees'])
    if mode=='lens':
        result*=np.exp(-p[1]*sample['camera_radius_squared'])
    return result


def fit_fixed_shape(samples,beam,mode):
    initial=[np.log(beam['global_scale'])]
    lower,upper=[-30.],[30.]
    if mode=='aim':initial += [0.,0.];lower += [-5.,-5.];upper += [5.,5.]
    if mode=='lens':initial += [0.];lower += [0.];upper += [2.]
    def residual(p):
        return np.concatenate([np.log(np.maximum(prediction(s,p,beam,mode),1e-12))-np.log(s['signal']) for s in samples])
    fit=least_squares(residual,initial,bounds=(lower,upper),loss='soft_l1',f_scale=.1,max_nfev=100)
    if not fit.success:raise ValueError('Diagnostic fit exhausted')
    return fit.x


def run(geometry_path,refinement_path,beam_path,output):
    source=json.loads(geometry_path.read_text());refined=json.loads(refinement_path.read_text())
    beam=json.loads(beam_path.read_text());camera=source['camera']
    selected=[]
    for record in refined['sessions']:
        if record['split']!='train':raise ValueError('Training only')
        candidates=[f for f in record['frames'] if f['geometry']['accepted'] and len(f['tags'])>=3
                    and f['tags'][0]['tag_id']==0 and set(t['tag_id'] for t in f['tags'])<=set(range(4))]
        if not candidates:continue
        frame=min(candidates,key=lambda f:(-len(f['tags']),f['geometry']['reprojection_rms_px']))
        selected.append(dict(session=record['session'],frame=frame))
    shared=shared_geometry(selected,camera)
    # Shared geometry may be adopted for diagnostics only if every pose passes.
    selected_geometries={r['session']:r['geometry'] for r in shared['sessions']} if shared['all_geometry_pass'] else {}
    rig_path=Path(source['rig_path'])
    if sha256(rig_path)!=source['rig_sha256']:raise ValueError('Rig changed')
    emitter=midpoint(json.loads(rig_path.read_text()))
    yy,xx=np.mgrid[20:1200:24,20:1920:24];pixels=np.column_stack([xx.ravel(),yy.ravel()])
    samples=[]
    for record in selected:
        original=next(r for r in source['sessions'] if r['session']==record['session'])
        if original['split']!='train':raise ValueError('Training only')
        images={}
        for src in original['inputs']:
            if src['power'] in (0,100) and src['exposure_us']==3999:
                if sha256(src['path'])!=src['sha256']:raise ValueError('Hardware changed')
                images[src['power']]=cv2.imread(src['path'],0)[yy,xx].ravel()
        label=record['session'].removeprefix('light_calib_out_').split('_')[0]
        x0,y0,x1,y1=WALL_ROIS[label]
        valid=(pixels[:,0]>=x0)&(pixels[:,0]<x1)&(pixels[:,1]>=y0)&(pixels[:,1]<y1)
        for tag in record['frame']['tags']:
            corners=np.asarray(tag['corners_px'],np.float32);center=corners.mean(axis=0)
            poly=(center+2.4*(corners-center)).astype(np.float32)
            valid &= np.array([cv2.pointPolygonTest(poly,tuple(map(float,p)),False)<0 for p in pixels])
        signal=(inverse_response(images[100],*beam['response_parameters'])-
                inverse_response(images[0],*beam['response_parameters']))/3999
        valid &= (images[100]<240)&(images[100].astype(float)-images[0]>10)&(signal>0)
        geometry=selected_geometries.get(record['session'],record['frame']['geometry'])
        points=wall_points(pixels,camera,geometry);vectors=points-emitter
        distance=np.linalg.norm(vectors,axis=1);direction=vectors/distance[:,None]
        physical=3400*np.abs(direction@np.asarray(geometry['wall_normal_camera']))/distance**2
        camera_radius=np.sum((points[:,:2]/points[:,2:3])**2,axis=1)
        samples.append(dict(session=record['session'],direction=direction[valid],physical=physical[valid],
            signal=signal[valid],camera_radius_squared=camera_radius[valid],
            was_originally_accepted=original['geometry']['accepted']))
        if original['geometry']['accepted']:
            old_points=wall_points(pixels,camera,original['geometry'])
            old_vectors=old_points-emitter;old_distance=np.linalg.norm(old_vectors,axis=1)
            old_direction=old_vectors/old_distance[:,None]
            old_physical=3400*np.abs(old_direction@np.asarray(
                original['geometry']['wall_normal_camera']))/old_distance**2
            samples[-1]['original_geometry_sample']=dict(session=record['session'],
                direction=old_direction[valid],physical=old_physical[valid],signal=signal[valid],
                camera_radius_squared=camera_radius[valid])
    comparisons=[]
    for cohort_name,cohort in [('old_geometry_four',[s['original_geometry_sample'] for s in samples if s['was_originally_accepted']]),
                             ('original_four',[s for s in samples if s['was_originally_accepted']]),('all_six',samples)]:
        for mode in ('fixed','aim','lens'):
            fitted=fit_fixed_shape(cohort,beam,mode);folds=[]
            for i,sample in enumerate(cohort):
                p=fit_fixed_shape(cohort[:i]+cohort[i+1:],beam,mode)
                pred=prediction(sample,p,beam,mode)
                error=float(np.median(np.abs(pred-sample['signal']))/np.median(sample['signal']))
                folds.append(dict(session=sample['session'],error=error,parameters=p.tolist()))
            comparisons.append(dict(cohort=cohort_name,mode=mode,parameters=fitted.tolist(),folds=folds,
                                     pose_count=len(cohort),
                                     mean_training_cv_error=float(np.mean([f['error'] for f in folds]))))
    report=dict(contract='spear.training_geometry_aim_diagnostics.v1',status='diagnostic_only',
        validation_pixels_read=False,shared_geometry=shared,ablations=comparisons,
        selected_frames=[dict(session=r['session'],source=r['frame']['source'],tags=r['frame']['tags']) for r in selected],
        frozen_beam=dict(core=beam['core_degrees'],transition=beam['transition_degrees']),
        interpretation='One nuisance hypothesis at a time; beam shape and response frozen. Not a new accepted profile.',
        limitations=['Training CV uses response/beam shape previously fitted from these training poses',
                     'Lens attenuation and aim are diagnostic confounds, not identified hardware parameters'])
    with output.open('x') as stream:json.dump(report,stream,indent=2,allow_nan=False)
    print(json.dumps(dict(shared_geometry_pass=shared['all_geometry_pass'],
        ablations=[{k:v for k,v in r.items() if k!='folds'} for r in comparisons]),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('geometry','refinement','beam','output'):p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args();run(a.geometry,a.refinement,a.beam,a.output)
