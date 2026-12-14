# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import contextlib
import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import time

import cv2
import numpy as np
import component_sequence_pipeline as pipeline
from route_studio.store import now

RIG = '/home/yashturkar/Downloads/camera-rig_20260816_145419'
EDITOR = '/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor'


def busy():
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            argv = (p/'cmdline').read_bytes().split(b'\0')
            if argv and argv[0].rsplit(b'/',1)[-1] in (b'UnrealEditor',b'SpearSim',b'SpearSim-Linux-Shipping'):
                return True
        except OSError:
            continue
    return False


def configure_world(instance,game,environment):
    if environment.startswith(('ws_pool_','ws_indoor_')):
        import render_recorded_path as replay
        from clid_scout_session import paired_frame
        paired_frame(instance,lambda:replay.flashlight_live.scale_scene_light_intensities(game,.5))


def current_identity(environment):
    if environment.startswith(('ws_pool_','ws_indoor_')):
        from world_studio import registry
        registry.install()
        registry.verify(environment)
    import clid_sim_capture as capture
    env = capture.dataset.EnvironmentSpec.from_id(environment)
    file = capture.REPO/'cpp/unreal_projects/SpearSim/Content'/(env.map_path.removeprefix('/Game/')+'.umap')
    return {'map_sha256':pipeline.parents.sha256_file(file),'rig_sha256':pipeline.parents.sha256_file(Path(RIG)/'calibration/rig.json')}


def document(store, row):
    value = pipeline.load_route(row['document_path'])
    if value['sha256'] != row['sha256']:
        raise ValueError('Route document changed after review')
    return value


def survey_identity(store, row, value):
    mapping = store.get('maps',row['map_id'])
    identity = current_identity(value['environment'])
    if (mapping['environment'] != value['environment'] or row['environment'] != value['environment']
        or value.get('map_sha256') != identity['map_sha256']
        or any(mapping.get(k) != v for k,v in identity.items())):
        raise ValueError('Map or calibration differs from the route survey. Rebuild the map and generate a new route.')
    return identity


def valid_approval(store, row):
    value = document(store,row)
    identity = survey_identity(store,row,value)
    validation = row.get('validation',{})
    approval = row.get('approval') or {}
    if (validation.get('passed') is not True or validation.get('native') is not True or validation.get('map_id') != row['map_id'] or validation.get('route_sha256') != value['sha256']
        or approval.get('route_sha256') != value['sha256'] or approval.get('map_id') != row['map_id']
        or validation.get('identity') != identity):
        raise ValueError('Route requires current native validation and explicit approval')
    return value


def validate(store, row, progress):
    import clid_sim_capture as capture
    from route_studio.planner import fit_supported_height,motion_metrics
    value = document(store,row)
    identity = survey_identity(store,row,value)
    instance,scout = None,None
    with pipeline.lock(Path('/tmp/spear-component-native-writer.lock')):
        if busy():
            raise RuntimeError('Unreal is busy')
        try:
            instance,game,controls = capture._make_runtime(capture.dataset.EnvironmentSpec.from_id(value['environment']),capture.CapturePolicy(),Path(RIG),Path(EDITOR))
            pipeline.verify_map(instance,game,value['map_path'])
            configure_world(instance,game,value['environment'])
            query = pipeline.CollisionQueries(instance,game,__import__('sewer_stereo_raw').load_calibration(RIG),1800)
            height = value['camera_height_m']*100
            points = np.asarray([[sample['pose']['location'][key] for key in 'xyz'] for sample in value['samples']])
            projected = []
            for start in range(0,len(points),32):
                def check():
                    for i in range(start,min(start+32,len(points))):
                        floor = query.raw_camera_point(points[i]-[0,0,height],height)
                        if floor is None:
                            raise ValueError('Native floor support failed at position '+str(i))
                        projected.append(floor)
                query._query(check)
                progress({'phase':'native_support','completed':len(projected),'total':len(points)})
            fitted,height_profile = fit_supported_height(value['samples'],np.asarray(projected),row.get('config',{}))
            for start in range(0,len(fitted),32):
                def sweep():
                    for i in range(start,min(start+32,len(fitted))):
                        supported=query.raw_camera_point(fitted[i]-[0,0,height],height)
                        if (supported is None or np.linalg.norm(supported-fitted[i])>20
                            or not query.raw_clear(fitted[i],fitted[i]) or (i and not query.raw_clear(fitted[i-1],fitted[i]))):
                            raise ValueError('Native fitted-route collision/support failed at position '+str(i))
                        projected[i]=supported
                query._query(sweep)
                progress({'phase':'native_collision','completed':min(start+32,len(fitted)),'total':len(fitted)})
            offsets=(fitted[:,2]-np.asarray(projected)[:,2])/100
            height_profile.update(max_support_deviation_m=float(np.abs(offsets).max()),camera_height_min_m=value['camera_height_m']+float(offsets.min()),camera_height_max_m=value['camera_height_m']+float(offsets.max()),native_sweeps_completed=True)
            final = copy.deepcopy(value)
            for sample,point,supported in zip(final['samples'],fitted,projected):
                sample['pose']['location'] = dict(zip('xyz',map(float,point)))
                sample['native_support_floor_m'] = float((supported[2]-height)/100)
                sample['height_above_native_support_m'] = float((point[2]-supported[2]+height)/100)
            final['validation'].update(native_validation_status='passed',native_collision_positions=len(points),rig_radius_cm=query.radius_cm,height_profile=height_profile)
            metrics = motion_metrics(final['samples'],final['fps'])
            if 'region_id' in value['validation']:
                metrics.update(height_range_m=float(np.ptp(fitted[:,2])/100),
                               elevation_change_m=float((fitted[-1,2]-fitted[0,2])/100))
            config = row.get('config',{})
            for field,key,default in [('max_speed_mps','speed_mps',.5),('max_yaw_rate_deg_s','max_yaw_rate_deg_s',15),('max_yaw_accel_deg_s2','max_yaw_accel_deg_s2',10),('max_accel_mps2','max_accel_mps2',.3)]:
                if metrics.get(field,0) > config.get(key,default)+1.e-3:
                    raise ValueError('Final floor-projected motion exceeds '+key)
            if (metrics['min_planar_speed_mps'] < config.get('min_speed_mps',.2)-1.e-3
                or (metrics['min_turn_radius_m'] is not None and metrics['min_turn_radius_m'] < config.get('min_turn_radius_m',.8)-1.e-3)
                or metrics['stationary_samples'] or metrics['reverse_samples']):
                raise ValueError('Final floor-projected route violates forward motion or minimum speed/radius')
            final.pop('sha256');final['sha256'] = pipeline.digest(final)
            if final['sha256'] != row['sha256']:
                path = Path(row['document_path']).parent/(final['sha256']+'.json')
                pipeline.write_json(path,final)
                row.update(document_path=str(path),sha256=final['sha256'],version=row.get('version',1)+1,approval=None,preview=None,decision_id=None)
            from clid_scout_session import LowresScoutSession
            import clid_scene_content as content
            scout = LowresScoutSession(instance,game,__import__('sewer_stereo_raw').load_calibration(RIG),controls,store.root/'validations'/row['id'])
            observations = []
            previous_gray = None
            flow = []
            for index in np.linspace(0,len(final['samples'])-1,min(12,len(final['samples']))).astype(int):
                data = scout({'id':str(index),'pose':final['samples'][index]['pose']})
                assessment = content.content_assessment(data['rgb'],data['depth_meters'],scout.warp['target_K'],scout.calibration['cameras']['flir_left']['D'])
                observable = pipeline.route_observability(data,assessment)
                appearance = assessment.get('metrics',{}).get('appearance',{})
                depth = data['depth_meters']
                valid_depth = depth[np.isfinite(depth) & (depth > 0) & (depth < 20)]
                depth_relief = float(np.subtract(*np.percentile(valid_depth,[75,25]))) if valid_depth.size else 0.0
                median_depth = float(np.median(valid_depth)) if valid_depth.size else None
                rgb = np.maximum(data['rgb'],0)
                meter = max(float(np.percentile(rgb,75)),1.e-6)
                gray = cv2.cvtColor(np.clip(rgb/meter*128,0,255).astype(np.uint8),cv2.COLOR_RGB2GRAY)
                features = cv2.goodFeaturesToTrack(gray,300,.01,8)
                if previous_gray is not None:
                    old = cv2.goodFeaturesToTrack(previous_gray,150,.01,8)
                    if old is not None:
                        tracked,status,unused = cv2.calcOpticalFlowPyrLK(previous_gray,gray,old,None)
                        if tracked is not None and status.any():
                            flow.extend(np.linalg.norm((tracked-old)[status[:,0] == 1],axis=2).ravel().tolist())
                previous_gray = gray
                observations.append({'sample':int(index),'observable':observable,'feature_count':0 if features is None else len(features),
                                     'edge_fraction':appearance.get('edge_fraction',0),'texture_tile_coverage':appearance.get('texture_tile_coverage',0),
                                     'median_depth_m':median_depth,'depth_iqr_m':depth_relief,
                                     'preview_path':data['preview_path']})
                progress({'phase':'visual_scout','completed':len(observations),'total':min(12,len(final['samples']))})
            visual = {'samples':observations,'passed_samples':sum(x['observable']['passed'] for x in observations),
                      'mean_feature_count':float(np.mean([x['feature_count'] for x in observations])),
                      'median_sampled_flow_px':float(np.median(flow)) if flow else None,
                      'flow_scope':'Sparse optical flow between spaced scout images; diagnostic, not per-frame SLAM flow',
                      'scope':'Texture and calibrated depth scouting; user review remains separate'}
            components = dict(row.get('score_components',{}))
            components.update(texture=float(np.mean([x['texture_tile_coverage'] for x in observations])),
                              depth_parallax=float(np.mean([x['observable']['valid_depth_fraction_0_20m']*min(1,x['depth_iqr_m']/max(.5,x['median_depth_m'] or .5)) for x in observations])))
            score = sum(components.get(key,0)*weight for key,weight in [('smoothness',.3),('exploration',.25),('clearance',.1),('texture',.2),('depth_parallax',.15)])
            if identity != survey_identity(store,row,final):
                raise ValueError('Map or calibration changed during validation')
            evidence = {'passed':True,'status':'passed','native':True,'route_sha256':final['sha256'],'map_id':row['map_id'],'identity':identity,'positions':len(points),'validated_utc':now(),'rig_radius_cm':query.radius_cm,'height_profile':height_profile}
            state = 'approved' if row.get('approval') else 'validated'
            row.update(state=state,validation=evidence,visual_scout=visual,score=score,score_components=components,
                       metrics={**row.get('metrics',{}),**metrics,'scout_pass_fraction':visual['passed_samples']/len(observations),'scout_features_mean':visual['mean_feature_count'],
                                'texture_status':'native_scouted','depth_parallax_status':'depth_relief_proxy_scouted','native_validation_status':'passed',
                                'depth_parallax_scope':'Valid depth fraction times interquartile depth relief divided by median depth; approximation, not triangulated parallax'})
            store.save('routes',row)
            pipeline.write_json(store.root/'validations'/(row['id']+'.json'),evidence)
            return evidence
        finally:
            if scout is not None:
                scout.close()
            if instance is not None:
                instance.close()


@contextlib.contextmanager
def preview_camera(value,folder,power):
    import clid_sim_capture as capture
    import render_recorded_path as replay
    import stereo_capture_session as session
    import sewer_stereo_raw as stereo
    from clid_scout_session import LowresScoutSession,paired_frame
    instance=scout=None
    with pipeline.lock(Path('/tmp/spear-component-native-writer.lock')):
        if busy():
            raise RuntimeError('Unreal is busy')
        try:
            instance,game,controls = capture._make_runtime(capture.dataset.EnvironmentSpec.from_id(value['environment']),capture.CapturePolicy(),Path(RIG),Path(EDITOR))
            pipeline.verify_map(instance,game,value['map_path'])
            configure_world(instance,game,value['environment'])
            scout = LowresScoutSession(instance,game,stereo.load_calibration(RIG),controls,folder/'scratch',960,600)
            scout.open(value['samples'][0]['pose'])
            orbit = replay.orbit_collection
            import beacon_power_response
            command = orbit.LightCommand(True,beacon_power_response.intensity(power,None),0.,0.)
            def capture_rgb(pose):
                w=scout.warp
                rig = stereo.stereo_eye_poses(pose,scout.calibration)
                def begin():
                    desc = session._desc(pose,w['width'],w['height'],scout.volumes)
                    replay.align_structured_scene_capture(game,scout.sensor,[scout.components[0]],[scout.descs[0]],desc,w['width'],w['height'],apply_post_process_volumes=False)
                    scout.components[0].ConfigureLumenRawLinearCapture()
                    session._configure_projection(scout.components[0],w)
                    scout.flashlight.K2_SetActorLocationAndRotation(NewLocation=rig['light']['location'],NewRotation=rig['light']['rotation'],bSweep=False,bTeleport=True)
                    orbit.set_light_enabled(scout.spot,command)
                    orbit.capture_scene([scout.components[0]],component_descs=[scout.descs[0]],disable_render_history=True)
                def end(unused):
                    raw = scout.components[0].read_pixels()['arrays']['data'].copy()
                    session._capture_evidence(scout.components[0],w)
                    return raw
                raw = paired_frame(instance,begin,end)
                rgb = cv2.remap(np.asarray(raw[:,:,:3],dtype=np.float32),w['map_x'],w['map_y'],cv2.INTER_LINEAR)
                if not np.isfinite(rgb).all():raise ValueError('Preview contains nonfinite pixels')
                return rgb
            yield capture_rgb
        finally:
            if scout is not None:scout.close()
            if instance is not None:instance.close()


def preview_display(rgb,ev,fps):
    luminance = np.maximum(rgb@np.array([.2126,.7152,.0722],np.float32),1.e-6)
    meter = float(np.percentile(luminance,60));target=float(np.clip(math.log2(.18/meter),-8,8))
    ev = target if ev is None else ev+(target-ev)*(1-math.exp(-1/fps/.8))
    exposed = np.maximum(rgb,0)*2**ev
    display = np.power(exposed/(1+exposed),1/2.2)
    image = np.clip(display*255+.5,0,255).astype(np.uint8)
    return image,ev,meter


def preview(store, row, job, progress):
    import imageio_ffmpeg
    value = document(store,row)
    if row.get('validation',{}).get('route_sha256') != value['sha256']:
        raise ValueError('Preview requires current native route validation')
    power = float(job['arguments'].get('light_percent',50))
    if not 0 <= power <= 100:
        raise ValueError('Light percentage must be within0..100')
    key = pipeline.digest({'route':value['sha256'],'identity':current_identity(value['environment']),'light_percent':power,'width':900,'height':600,'auto_exposure':'log_luminance_tau0.8_v1'})
    folder = store.root/'previews'/key
    folder.mkdir(exist_ok=True)
    if (folder/'preview.json').is_file() and (folder/'preview.mp4').is_file():
        return json.loads((folder/'preview.json').read_text())
    encoder = None
    frames = []
    fps = value['fps']
    with preview_camera(value,folder,power) as capture_rgb:
        try:
            argv = [imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size','900x600','-framerate',str(fps),'-i','pipe:0','-an','-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',str(folder/'preview.partial.mp4')]
            import shlex
            print(shlex.join(argv),flush=True)
            with (folder/'ffmpeg.log').open('w') as log:
                encoder = subprocess.Popen(argv,stdin=subprocess.PIPE,stderr=log)
                ev = None
                for i,sample in enumerate(value['samples']):
                    image,ev,meter=preview_display(capture_rgb(sample['pose'])[:,30:930],ev,fps)
                    encoder.stdin.write(image.tobytes())
                    frames.append({'index':i,'timestamp_ns':sample['timestamp_ns'],'exposure_ev':ev,'meter_luminance':meter})
                    if i%10==0:progress({'phase':'preview_render','completed':i+1,'total':len(value['samples'])})
                encoder.stdin.close();code=encoder.wait();encoder=None
                if code:raise RuntimeError('Video encoding failed')
            (folder/'preview.partial.mp4').replace(folder/'preview.mp4')
            result={'status':'complete','route_sha256':value['sha256'],'key':key,'path':str(folder/'preview.mp4'),'fps':fps,'width':900,'height':600,'crop_left_px':30,'light_percent':power,'frame_count':len(frames),'exposure_mode':'temporally smoothed preview display auto exposure','frames':frames}
            pipeline.write_json(folder/'preview.json',result)
            progress({'phase':'preview_complete','completed':len(frames),'total':len(frames)})
            return result
        finally:
            if encoder is not None:
                if encoder.stdin:encoder.stdin.close()
                encoder.terminate();encoder.wait()
