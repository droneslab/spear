"""Bounded empirical Mono8 response and conditional beam fit; never edits RAW.

Power-law inverse response is fitted from static exposure triplets, BEFORE
off subtraction. Beam is a conditional effective profile, not an identified
luminaire: camera vignetting, light offset and wall BRDF are not known.
"""
import argparse
import base64
import csv
import html
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares

from inspect_wall_calibration import EXPOSURES, sha256

HOLDOUT = ('mc2l2_', 'mcr_', 'mm_')
# Conservative main-wall rectangles selected by visual inspection of the nine
# source 100%/3999us images; exclude side walls, doors, baseboards and floor.
WALL_ROIS = {'mc2':(32,32,1888,1168), 'mc2l2':(100,32,1580,1060),
    'mc2l':(32,32,1888,1168), 'mc2r2':(32,32,1888,1168),
    'mc2r':(32,32,1888,1168), 'mc':(300,32,1888,1100),
    'mcl':(300,32,1500,980), 'mcr':(32,32,1330,1030), 'mm':(640,32,1800,950)}


def inverse_response(dn, exponent, black):
    return np.maximum(np.asarray(dn, float)-black, 0.)**exponent


def response_residual(parameters, triplets):
    values = inverse_response(triplets, *parameters)
    rates = np.maximum(values, 1.e-9) / np.asarray(EXPOSURES)
    return (np.log(rates[:,1:])-np.log(rates[:,:1])).ravel()


def fit_response(triplets):
    triplets = np.asarray(triplets, float)
    if triplets.ndim != 2 or triplets.shape[1] != 3 or len(triplets) < 30:
        raise ValueError('Need at least 30 static exposure triplets')
    if not np.isfinite(triplets).all() or triplets.min() <= 3 or triplets.max() >= 240:
        raise ValueError('Use finite unsaturated triplets in (3,240)')
    result = least_squares(response_residual, [1.25,0.], args=(triplets,),
        bounds=([.5,-10.],[2.5,min(10.,float(triplets.min())-1)]),
        loss='soft_l1', f_scale=.03, max_nfev=100)
    if not result.success:
        raise ValueError('Response fit did not converge within budget')
    return result.x


def angular_profile(xy, parameters):
    cx,cy,wx,wy,shape = parameters
    radius2=((xy[:,0]-cx)/wx)**2+((xy[:,1]-cy)/wy)**2
    return np.exp(-np.minimum(radius2**shape, 80.))


def current_spot_profile(xy):
    # UE5.5.4 DynamicLightingCommon.ush SpotAttenuation: squared cosine ramp.
    tangents=np.tan(np.radians(xy))
    cosine=1/np.sqrt(1+np.sum(tangents*tangents,axis=1))
    outer,inner=np.cos(np.radians([30.,26.]))
    return np.clip((cosine-outer)/(inner-outer),0,1)**2


def fit_beam(samples, radial=False):
    # Per-pose log amplitude is a nuisance fit: geometry/wall scale is not
    # silently mistaken for absolute sensitivity or a measured candela value.
    def residual(p):
        if radial:
            p=np.array([p[0],p[1],p[2],p[2],p[3]])
        residuals=[]
        for xy,signal in samples:
            diff=np.log(np.maximum(angular_profile(xy,p),1.e-9))-np.log(signal)
            residuals.extend(diff-np.median(diff))
        return residuals
    result=least_squares(residual,[0.,0.,30.,2.] if radial else [0.,0.,30.,30.,2.],
        bounds=([-20.,-20.,5.,.3],[20.,20.,80.,8.]) if radial else
               ([-20.,-20.,5.,5.,.3],[20.,20.,80.,80.,8.]),
        loss='soft_l1',f_scale=.1,max_nfev=100)
    if not result.success:
        raise ValueError('Beam fit did not converge within budget')
    p=result.x
    return np.array([p[0],p[1],p[2],p[2],p[3]]) if radial else p


def beam_error(xy,signal,parameters):
    predicted=angular_profile(xy,parameters)
    scale=np.exp(np.median(np.log(signal)-np.log(np.maximum(predicted,1.e-9))))
    return float(np.median(np.abs(predicted*scale-signal))/np.median(signal))


def run(inspection_path, output, wall_region_mode='tag_hull', radial=False):
    output=Path(output).resolve()
    if output==Path('/mnt/share/nas') or Path('/mnt/share/nas') in output.parents:
        raise ValueError('NAS is read-only')
    if output.exists():
        raise ValueError('Choose a fresh output directory')
    inspection=json.loads(Path(inspection_path).read_text())
    if inspection['camera_model_selection']!='left':
        raise ValueError('Use the explicitly assumed-left inspection')
    rig_path=Path(inspection['rig_source'])
    if sha256(rig_path)!=inspection['rig_sha256']:
        raise ValueError('Rig hash changed')
    camera=json.loads(rig_path.read_text())['cameras']['flir_left']
    sessions=[]
    for record in inspection['sessions']:
        root=Path(record['inspected_images'][0]['path']).parent.parent
        if sha256(root/'captures.csv')!=record['csv_sha256']:
            raise ValueError('Capture CSV changed')
        for source in record['inspected_images']:
            if sha256(source['path'])!=source['sha256']:
                raise ValueError('Inspected image changed')
        rows=list(csv.DictReader((root/'captures.csv').open()))
        images={}; sources=[]
        for row in rows:
            key=(int(float(row['level_percent'])),int(float(row['actual_exposure_us'])))
            path=(root/'sweep'/Path(row['path']).name).resolve()
            if root.resolve() not in path.parents:
                raise ValueError('Image outside session')
            image=cv2.imread(str(path),cv2.IMREAD_UNCHANGED)
            if image is None or image.dtype!=np.uint8 or image.shape!=(1200,1920):
                raise ValueError('Expected native Mono8')
            images[key]=image
            sources.append(dict(path=str(path),sha256=sha256(path)))
        expected={(p,e) for p in range(0,101,10) for e in EXPOSURES}
        if len(rows)!=33 or set(images)!=expected:
            raise ValueError('Incomplete/duplicate matrix')
        # Fixed grid, equal number of samples per session/power; no random
        # train/validation pixel mixing from the same physical pose.
        triplets=[]
        for power in range(0,101,10):
            values=np.stack([images[power,e][20::40,20::40].ravel() for e in EXPOSURES],axis=1)
            values=values[(values.min(axis=1)>3)&(values.max(axis=1)<240)]
            triplets.extend(values[::max(1,len(values)//120)][:120])
        heldout=any(record['session'].startswith('light_calib_out_'+prefix) for prefix in HOLDOUT)
        sessions.append(dict(name=record['session'],heldout=heldout,triplets=np.asarray(triplets),
            images=images,record=record,sources=sources))
    train=np.concatenate([s['triplets'] for s in sessions if not s['heldout']])
    response=fit_response(train)
    report=dict(contract='spear.wall_empirical_fit.v1',hardware_calibrated=False,
        wall_region_mode=wall_region_mode,
        beam_symmetry='radial assumption' if radial else 'elliptical candidate',
        installed_in_sim=False,implementation_sha256=sha256(__file__),inspection_sha256=sha256(inspection_path),
        response=dict(inverse_exponent=float(response[0]),black_offset_dn=float(response[1]),
            formula='max(DN-black_offset_dn,0)**inverse_exponent; arbitrary radiance scale',
            scope='empirical Mono8 response, not proof of Gamma/LUT settings'),
        limitations=['Assumed left FLIR; camera identity not logged',
            'Fit assumes static irradiance during each exposure triplet',
            'Conditional beam assumes camera-coincident light and planar Lambertian wall',
            'Lens shading, light offset/aim and wall reflectance are not independently identified',
            'Per-pose amplitude is normalized, including held-out poses; shape validation only',
            '3400 cd center anchor is user supplied, not recovered from images',
            'No modification of renderer linear RAW or software default beam'],sessions=[])
    for s in sessions:
        old=response_residual([1.,0.],s['triplets'])
        new=response_residual(response,s['triplets'])
        rec=dict(name=s['name'],split='held_out' if s['heldout'] else 'train',
            response_median_relative_error_before=float(np.median(np.abs(np.expm1(old)))),
            response_median_relative_error_after=float(np.median(np.abs(np.expm1(new)))),
            sources=s['sources'],triplets=len(s['triplets']))
        # Only the conservative tag-hull interior is known to lie on the wall.
        # Avoid assuming image corners belong to the same wall plane.
        tags=s['record']['conditional_camera_models']['flir_left']['tags']
        s['beam']=None
        if len(tags)>=3:
            corners=np.concatenate([t['corners_px'] for t in tags]).astype(np.float32)
            mask=np.zeros((1200,1920),np.uint8)
            cv2.fillConvexPoly(mask,cv2.convexHull(corners).astype(np.int32),1)
            if wall_region_mode=='reviewed_wall':
                label=s['name'].removeprefix('light_calib_out_').split('_')[0]
                x0,y0,x1,y1=WALL_ROIS[label]
                mask[:]=0; mask[y0:y1,x0:x1]=1
                rec['visually_reviewed_main_wall_roi_xyxy']=[x0,y0,x1,y1]
            exclusion_corners=[np.array(t['corners_px']) for t in tags]
            detector=cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11))
            for exposure in EXPOSURES:
                extra,_,_=detector.detectMarkers(s['images'][100,exposure])
                exclusion_corners.extend(np.asarray(c).reshape(4,2) for c in extra)
            for points in exclusion_corners:
                center=points.mean(axis=0)
                cv2.fillConvexPoly(mask,(center+2.4*(points-center)).astype(np.int32),0)
            y,x=np.mgrid[20:1200:24,20:1920:24]; valid=mask[y,x]>0
            on=s['images'][100,3999][y,x]; off=s['images'][0,3999][y,x]
            signal=inverse_response(on,*response)-inverse_response(off,*response)
            valid &= (on<240)&(on.astype(float)-off>10)&(signal>0)
            xy=cv2.undistortPoints(np.stack([x,y],axis=-1).reshape(-1,1,2).astype(float),
                np.asarray(camera['K']),np.asarray(camera['D'])).reshape(*x.shape,2)
            rays=np.concatenate([xy,np.ones((*x.shape,1))],axis=-1)
            rays/=np.linalg.norm(rays,axis=-1,keepdims=True)
            normals=np.array([t['tag_normal_optical'] for t in tags])
            normals=np.where(normals[:,2:3]<0,-normals,normals)
            normal=np.median(normals,axis=0); normal/=np.linalg.norm(normal)
            agreement=np.degrees(np.arccos(np.clip(normals@normal,-1,1)))
            distance=np.median([t['camera_to_tag_plane_normal_distance_m'] for t in tags])
            cosine=rays@normal; valid &= cosine>.2
            corrected=signal*distance**2/np.maximum(cosine,.2)**3
            angles=np.degrees(np.arctan(xy))
            rec['plane_normal_spread_degrees']=float(agreement.max())
            if valid.sum()>=50 and agreement.max()<10:
                s['beam']=(angles[valid],corrected[valid])
                rec['beam_samples']=int(valid.sum())
                rec['angular_coverage_degrees']=[angles[valid].min(axis=0).tolist(),angles[valid].max(axis=0).tolist()]
        s['summary']=rec; report['sessions'].append(rec)
    beam_train=[s['beam'] for s in sessions if not s['heldout'] and s['beam'] is not None]
    if len(beam_train)<2:
        raise ValueError('Not enough reliable training wall planes')
    beam=fit_beam(beam_train,radial=radial)
    report['conditional_beam']=dict(parameter_names=['center_x_deg','center_y_deg','width_x_deg','width_y_deg','shape'],
        parameters=beam.tolist(),center_intensity_cd_user_anchor=3400.,
        status='candidate_only_not_installed')
    for s in sessions:
        if s['beam'] is not None:
            s['summary']['beam_shape_median_relative_error']=beam_error(*s['beam'],beam)
            xy,signal=s['beam']; old=current_spot_profile(xy)
            # Same nuisance amplitude procedure for old and candidate profiles.
            scale=np.exp(np.median(np.log(signal)-np.log(np.maximum(old,1.e-9))))
            s['summary']['current_spot_shape_median_relative_error']=float(np.median(np.abs(old*scale-signal))/np.median(signal))
    report['conditional_beam']['installation_blockers']=[
        'Profile is sensitive to wall-region selection; tag-hull and full-wall fits disagree',
        'Camera lens shading and hardware emitter offset remain confounded with beam shape',
        'No real-RHI wall comparison yet; do not replace default light from this candidate']
    output.mkdir(parents=True)
    (output/'fit.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    rows=''.join('<tr><td>'+html.escape(s['name'])+'</td><td>'+s['summary']['split']+'</td><td>'+
        f"{s['summary']['response_median_relative_error_before']:.1%} → {s['summary']['response_median_relative_error_after']:.1%}"+
        '</td><td>'+f"{s['summary'].get('current_spot_shape_median_relative_error',float('nan')):.1%} → {s['summary'].get('beam_shape_median_relative_error',float('nan')):.1%}"+'</td></tr>' for s in sessions)
    # Original hardware PNGs are embedded unchanged. Curves are analytical SVG,
    # not regenerated hardware or purported simulator captures.
    options=''.join(f'<option value="{i}">{html.escape(s["name"])}</option>' for i,s in enumerate(sessions))
    data=[]
    for s in sessions:
        source=next(p['path'] for p in s['sources'] if 'bracket_00_' in p['path'] and 'level_100pct' in p['path'])
        data.append('data:image/png;base64,'+base64.b64encode(Path(source).read_bytes()).decode())
    points=' '.join(f'{x:.1f},{240-200*y:.1f}' for x,y in zip(np.linspace(0,600,121),
        angular_profile(np.column_stack([np.linspace(-45,45,121),np.zeros(121)]),beam)))
    old_points=' '.join(f'{x:.1f},{240-200*y:.1f}' for x,y in zip(np.linspace(0,600,121),
        current_spot_profile(np.column_stack([np.linspace(-45,45,121),np.zeros(121)]))))
    page=f'''<!doctype html><meta charset="utf-8"><title>Wall fit review</title>
<style>body{{background:#151515;color:#eee;font:16px system-ui;margin:24px}}td,th{{padding:8px;text-align:left}}img{{max-width:100%;max-height:65vh}}svg{{background:#222}}a{{color:#9cf}}</style>
<h1>Wall fit: candidate, not installed</h1><p>Offline hardware analysis, NOT a simulator before/after. Originals and linear RAW are untouched.</p>
<p>Response exponent {response[0]:.4f}; fitted DN offset {response[1]:.3f}. No claim that these are the hardware Gamma/black settings.</p>
<table><tr><th>Pose</th><th>Split</th><th>Exposure error before → after</th><th>Beam shape error: current → candidate</th></tr>{rows}</table>
<p>Beam evaluation fits a nuisance brightness scale per pose; not absolute photometric validation. Mask mode: {html.escape(wall_region_mode)}. Tag sheets excluded; edge coverage may be insufficient.</p>
<p>White: current spot model. Blue: conditional fit. Profiles may be extrapolated outside sampled coverage. Do NOT install: mask sensitivity and lens/emitter ambiguity unresolved.</p>
<svg viewBox="0 0 600 260" width="600"><polyline fill="none" stroke="white" stroke-width="2" points="{old_points}"/><polyline fill="none" stroke="#8df" stroke-width="2" points="{points}"/><text x="10" y="255" fill="white">Horizontal angle −45° to +45°; center intensity reference 3400 cd</text></svg>
<p>Select original hardware pose (100%, 3999 µs): <select id="scene">{options}</select></p><img id="original">
<p><a href="fit.json">Full fit, masks, splits and provenance</a></p><script>const images={json.dumps(data)};const s=document.getElementById('scene'),im=document.getElementById('original');function update(){{im.src=images[+s.value]}}s.onchange=update;update();</script>'''
    (output/'index.html').write_text(page)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inspection',required=True,type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    parser.add_argument('--wall-region-mode',choices=('tag_hull','reviewed_wall'),default='tag_hull')
    parser.add_argument('--radial',action='store_true',help='Explicit radial-symmetry assumption; removes unobserved independent vertical width')
    args=parser.parse_args()
    result=run(args.inspection,args.output_dir,args.wall_region_mode,radial=args.radial)
    print(json.dumps({k:v for k,v in result.items() if k not in ('sessions',)},indent=2))
    for s in result['sessions']:
        print(s['name'],s['split'],s['response_median_relative_error_before'],s['response_median_relative_error_after'],s.get('beam_shape_median_relative_error'))
