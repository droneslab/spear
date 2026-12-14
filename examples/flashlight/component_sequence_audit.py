# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Independent committed-data audit for arbitrary-length component routes."""
import hashlib
import io
import json
from pathlib import Path

import numpy as np

import clid_parent_checkpoint as parents
from spear_component_sequence import CONTRACT, artifact

PROTOCOL = 'calibrated_rig_sphere_and_supported_floor_v1'


def finite_vector(value, size, label):
    array = np.asarray(value, dtype=float)
    if array.shape != (size,) or not np.isfinite(array).all():
        raise ValueError(f'Invalid {label}')
    return array


def route_binding(manifest, root):
    route = manifest['route']
    digest = hashlib.sha256(parents.canonical_json({k:v for k,v in route.items() if k != 'sha256'}).encode()).hexdigest()
    if route.get('contract') != 'spear.component_route.v1' or route.get('sha256') != digest or manifest['identity'].get('route_sha256') != digest:
        raise ValueError('Route checksum or identity differs')
    source = root/'source-route.json'
    if source.exists() and json.loads(source.read_text()) != route:
        raise ValueError('Saved source route differs from manifest')
    fps, duration = route['fps'], route['duration_seconds']
    if not np.isfinite([fps,duration]).all() or fps <= 0 or duration <= 0 or len(route['samples']) != round(fps*duration):
        raise ValueError('Route duration or cadence differs')
    for i,sample in enumerate(route['samples']):
        finite_vector([sample['pose']['location'][key] for key in 'xyz'],3,'route position')
        finite_vector([sample['pose']['rotation'][key] for key in ('pitch','yaw','roll')],3,'route rotation')
        if sample['index'] != i or sample['timestamp_ns'] != round(i*1.e9/fps):
            raise ValueError('Route index or timestamp differs')
    if len(manifest['frames']) > len(route['samples']):
        raise ValueError('Manifest has more positions than its route')
    return route


def rig_radius(calibration):
    from sewer_stereo_raw import stereo_eye_poses
    zero = {'location':dict.fromkeys('xyz',0.0),'rotation':dict.fromkeys(('pitch','yaw','roll'),0.0)}
    rig = stereo_eye_poses(zero,calibration)
    origin = finite_vector([rig['left']['location'][key] for key in 'xyz'],3,'rig origin')
    return 30.0 + max(np.linalg.norm(finite_vector([rig[eye]['location'][key] for key in 'xyz'],3,'rig offset') - origin) for eye in ('right','light'))


def collision_receipt(value, expected, previous, radius):
    point = finite_vector([expected['pose']['location'][key] for key in 'xyz'],3,'collision point')
    start = point if previous is None else finite_vector([previous['pose']['location'][key] for key in 'xyz'],3,'collision start')
    actual_radius = float(value['radius_cm'])
    if (value.get('accepted') is not True or value.get('method') != PROTOCOL or value.get('coordinate_frame') != 'UE world centimetres'
        or not np.isfinite(actual_radius) or actual_radius < radius - 1.e-6 or value.get('segment_checked') is not (previous is not None)):
        raise ValueError('Collision receipt protocol or calibrated rig clearance differs')
    for name,wanted in (('start_cm',start),('end_cm',point)):
        if not np.allclose(finite_vector(value[name],3,name),wanted,atol=1.e-6,rtol=0):
            raise ValueError('Collision receipt does not bind the route segment')
    if np.linalg.norm(finite_vector(value['supported_camera_cm'],3,'floor support') - point) > 20:
        raise ValueError('Floor support does not bind the route position')
    if value.get('support_probe') not in ('central_ray','support_sphere_10cm'):
        raise ValueError('Unknown floor support protocol')
    return value['support_probe']


def depth_receipt(value):
    errors = []
    for sample in value['samples']:
        collision, rendered = sample['collision_depth_m'], sample['rendered_depth_m']
        if collision is not None and rendered is not None and np.isfinite([collision,rendered]).all() and 0 < collision <= 20 and 0 < rendered < 19.9:
            errors.append(abs(collision - rendered)/(.1 + .05*collision))
    if value.get('method') == 'dense_9x9_depth_retry_v1':
        pixels = { (round(x/10*1919),round(y/10*1199)) for x in range(1,10) for y in range(1,10) }
        if len(errors) < 27 or len(value['samples']) != 81 or {tuple(s['pixel_xy']) for s in value['samples']} != pixels:
            raise ValueError('Dense depth retry requires the full grid and at least 27 correspondences')
    if value.get('accepted') is not True or len(errors) < 3 or np.median(errors) > 1 or np.mean(np.asarray(errors) <= 1) < .6:
        raise ValueError('Depth/collision ray criterion fails on recomputation')


def stereo_depth_evidence(arrays, calibration, eye, dense, footprint=False):
    """Reproject optical-axis depth in both directions and at disputed rays."""
    import cv2
    from clid_scout_session import compare_depth_samples
    rays = dense['samples']
    pixels = {(round(x/10*1919),round(y/10*1199)) for x in range(1,10) for y in range(1,10)}
    measured = compare_depth_samples([r for r in rays if r['rendered_depth_m'] is not None])
    if (dense.get('method') != 'dense_9x9_depth_retry_v1' or len(rays) != 81
            or {tuple(r['pixel_xy']) for r in rays} != pixels
            or measured['failure_kind'] != 'local_geometry_disagreement'
            or measured['comparable_samples'] < 27):
        raise ValueError('Stereo fallback requires a complete local disagreement check')
    bad = []
    anchors = 0
    for ray in rays:
        x,y = map(int,ray['pixel_xy'])
        z = ray['rendered_depth_m']
        c = ray['collision_depth_m']
        if z is not None and 0 < z < 19.9 and c is not None and 0 < c <= 20:
            if abs(float(arrays[eye+'_depth'][y,x])-z) > 1.e-5:
                raise ValueError('Depth receipt does not match the image')
            if abs(z-c) <= .1+.05*c:
                anchors += 1
            else:
                bad.append([x,y])
    if anchors < 9 or not bad:
        raise ValueError('Insufficient independent metric anchors')
    R = np.asarray(calibration['R_left_to_right'],float)
    T = np.asarray(calibration['T_left_to_right_m'],float)
    result = dict(anchors=anchors)
    for source, target in [('left','right'),('right','left')]:
        a,b = [calibration['cameras']['flir_'+k] for k in (source,target)]
        rotation,offset = (R,T) if source=='left' else (R.T,-R.T@T)
        depth = arrays[source+'_depth']
        other = arrays[target+'_depth']
        if np.ptp(depth[depth>0]) < 1.e-4:
            raise ValueError('Constant depth cannot establish stereo consistency')
        def agreement(uv,minimum,required,edges=False):
            z = depth[uv[:,1],uv[:,0]]
            ideal = cv2.undistortPoints(uv.astype(float).reshape(-1,1,2),np.array(a['K'],float),np.array(a['D'],float)).reshape(-1,2)
            xyz = (np.column_stack((ideal,np.ones(len(z))))*z[:,None])@rotation.T+offset
            valid = (z>0)&(z<19.9)&(xyz[:,2]>.05)&(xyz[:,2]<20)
            xyz = xyz[valid]
            if len(xyz)<minimum:
                raise ValueError('Insufficient stereo depth coverage')
            uv2 = cv2.projectPoints(xyz,np.zeros(3),np.zeros(3),np.array(b['K'],float),np.array(b['D'],float))[0].reshape(-1,2)
            x,y = np.rint(uv2).astype(int).T
            inside = (x>=0)&(x<1920)&(y>=0)&(y<1200)
            expected = xyz[inside,2]
            observed = other[y[inside],x[inside]]
            matches = int(np.sum((observed>0)&(np.abs(observed-expected)<=.03+.02*expected)))
            counts = dict(matches=matches,overlap=len(expected))
            if edges:
                # Preserve the nearest result. At a silhouette, check the four
                # enclosing texels without inventing depth between two surfaces.
                points = uv2[inside]
                low = np.floor(points).astype(int)
                high = np.ceil(points).astype(int)
                full = ((low>=0)&(high<[1920,1200])).all(axis=1)
                u,v = low[full].T
                U,V = high[full].T
                patch = np.stack([other[v,u],other[v,U],other[V,u],other[V,U]],axis=1)
                limit = .03+.02*expected[full,None]
                edge = (patch.min(axis=1)>0)&(np.ptp(patch,axis=1)>limit[:,0])
                supported = (np.abs(patch-expected[full,None])<=limit).any(axis=1)
                nearest = np.abs(observed[full]-expected[full])<=limit[:,0]
                counts['nearest_matches'] = matches
                counts['edge_matches'] = int(np.sum(edge & supported & ~nearest))
                matches += counts['edge_matches']
                counts['matches'] = matches
            if len(expected)<minimum or matches<required*len(expected):
                raise ValueError(f'Stereo depth disagreement from {source}: {matches}/{len(expected)}')
            return counts
        grid = np.mgrid[10:1200:20,10:1920:20].reshape(2,-1)[::-1].T
        result[source] = agreement(grid,len(grid)//4,.90)
        if source==eye:
            result['disputed'] = agreement(np.asarray(bad),max(3,len(bad)//2),.75,edges=footprint)
    return result


def verified_buffers(root, frame, required):
    if not required.issubset(frame['artifacts']):
        raise ValueError('Missing required native frame artifacts')
    buffers = {}
    for name,entry in frame['artifacts'].items():
        path = artifact(root,entry['path'])
        if name in required:
            value = path.read_bytes()
            digest = hashlib.sha256(value).hexdigest()
            buffers[name] = value
        else:
            digest = parents.sha256_file(path)
        if digest != entry['sha256']:
            raise ValueError(f'Artifact checksum mismatch: {path}')
    return buffers


def payload(root, frame, eye, height, width, buffers=None):
    def entry(name):
        key = eye + '_' + name
        if buffers is None:
            return artifact(root,frame['artifacts'][key]['path'])
        else:
            return io.BytesIO(buffers[key])
    with np.load(entry('components'),allow_pickle=False) as archive:
        if set(archive.files) != {'A','F','C1','C2'}:
            raise ValueError('Component archive entries differ')
        for key in ('A','F','C1','C2'):
            array = archive[key]
            if array.shape != (4,height//2,width//2) or array.dtype != np.float32 or not np.isfinite(array).all():
                raise ValueError('Native component shape, dtype or values differ')
            with np.errstate(over='ignore'):
                if not np.isfinite(array.astype(np.float16)).all():
                    raise ValueError('Components overflow consumer FP16')
    arrays = [np.load(entry(name),allow_pickle=False) for name in ('reference','depth','valid','normals')]
    for array,shape,dtype in zip(arrays,((height,width),(height,width),(height,width),(height,width,3)),(np.uint16,np.float32,np.uint8,np.float16)):
        if array.shape != shape or array.dtype != dtype or not np.isfinite(array).all():
            raise ValueError('Native payload shape, dtype or values differ')
    raw,depth,mask,normals = arrays
    if not np.isin(mask,[0,1]).all() or not mask.any() or np.any(depth < 0) or np.any(depth >= 20):
        raise ValueError('Invalid metric depth or validity mask')
    valid = mask.astype(bool)
    if np.any(depth[valid] <= 0) or np.any(normals[~valid] != 0):
        raise ValueError('Invalid depth/normal support')
    if not np.allclose(np.linalg.norm(normals[valid].astype(np.float32),axis=-1),1,atol=.01,rtol=0):
        raise ValueError('Valid normals are not unit length')
    return float(mask.mean())


def gpu_mean_receipts(metadata, qa):
    from integrated_stereo_capture import require_same_state
    powers = {0,30,50,70,100} | ({10,90} if qa else set())
    runtime = metadata['runtime']
    if set(runtime) != {str(power) for power in powers}:
        raise ValueError('GPU mean light schedule changed')
    for power in powers:
        sampling = runtime[str(power)]['sampling']
        records = sampling['records']
        if sampling['contract'] != 'spear.sequence_gpu_mean.v1' or sampling['samples'] != 8 or len(records) != 8:
            raise ValueError('Invalid GPU mean receipt')
        require_same_state(records)
        for eye in ('left','right'):
            if len(bytes.fromhex(sampling['mean_rgb_sha256'][eye])) != 32:
                raise ValueError('Missing GPU mean digest')
            for index,record in enumerate(records):
                evidence = record['capture_runtime_evidence'][eye]
                if (record['power_percent'] != power or evidence['mean_samples'] != index+1 or
                        (evidence.get('output_kind') == 'render_only') != (index < 7) or
                        evidence['readbacks']['capture_transaction_identity']['actual'] != record['transaction_identity']):
                    raise ValueError('GPU accumulation transaction mismatch')


def audit(directory):
    root = Path(directory).resolve()
    manifest = json.loads((root/'manifest.json').read_text())
    if manifest.get('contract') != CONTRACT:
        raise ValueError('Not a simulator component sequence')
    frames = manifest['frames']
    for index,frame in enumerate(frames):
        if frame['index'] != index:
            raise ValueError('Noncontiguous frames')
        if index and frame['timestamp_ns'] <= frames[index-1]['timestamp_ns']:
            raise ValueError('Non-increasing timestamps')
    count = len(frames)
    protocol = manifest.get('identity',{}).get('recipe',{}).get('collision_protocol')
    report = {'status':manifest['status'],'verified_frames':count,'collision_and_depth_verified_frames':0,
              'complete':False,'scope':'All committed artifact SHA256 values; legacy recipe has no native collision/geometry protocol',
              'manifest_semantic_sha256':hashlib.sha256(parents.canonical_json(manifest).encode()).hexdigest()}
    if protocol is None:
        for frame in frames:
            verified_buffers(root,frame,set())
        requested = len(manifest.get('route',{}).get('samples',frames))
        report['complete'] = manifest['status'] == 'complete' and count == requested
        return report
    if protocol != PROTOCOL:
        raise ValueError('Unsupported collision receipt protocol')
    route = route_binding(manifest,root)
    if manifest.get('image_size') != [1920,1200] or manifest.get('native_sensor_raw') is not False or manifest.get('synthetic') is not True:
        raise ValueError('Native simulator geometry or synthetic identity differs')
    from stereo_sequence_io import trajectory_kinematics
    truth = trajectory_kinematics([sample['pose'] for sample in route['samples']],[sample['timestamp_ns']/1.e9 for sample in route['samples']])
    radius = rig_radius(manifest['calibration'])
    minimum = 1.0
    supports = {}
    required = {'metadata'} | {eye + '_' + name for eye in ('left','right') for name in ('components','reference','depth','valid','normals')}
    for i,frame in enumerate(frames):
        expected = route['samples'][i]
        if frame['index'] != i or frame['timestamp_ns'] != expected['timestamp_ns'] or frame['pose'] != expected['pose']:
            raise ValueError('Frame pose or timestamp does not bind the route')
        buffers = verified_buffers(root,frame,required)
        metadata = json.loads(buffers['metadata'])
        identity = next((h['identity'] for h in manifest.get('identity_history',[])
                         if h['first_frame'] <= i <= h['last_frame']),manifest['identity'])
        if identity['recipe'].get('processing') == 'gpu_mean_batch_persistent_v1':
            gpu_mean_receipts(metadata,i in (0,len(route['samples'])//2,len(route['samples'])-1))
        support = collision_receipt(metadata['collision'],expected,None if i == 0 else route['samples'][i-1],radius)
        supports[support] = supports.get(support,0) + 1
        gt = metadata['ground_truth']
        quaternion = finite_vector(gt['quaternion_xyzw'],4,'ground-truth quaternion')
        if not np.isclose(np.linalg.norm(quaternion),1,atol=1.e-6,rtol=0) or not np.isclose(abs(np.dot(quaternion,truth[i]['quaternion_xyzw'])),1,atol=1.e-6,rtol=0):
            raise ValueError('Ground-truth orientation differs from route')
        for key in ('position','linear_velocity','angular_velocity'):
            if not np.allclose(finite_vector(gt[key],3,'ground-truth ' + key),truth[i][key],atol=1.e-7,rtol=0):
                raise ValueError('Ground-truth units, handedness or motion differ')
        for eye in ('left','right'):
            minimum = min(minimum,payload(root,frame,eye,1200,1920,buffers))
            value = metadata['geometry'][eye]['depth_validation']
            if value.get('method') in ('stereo_reprojection_v1','stereo_reprojection_v2'):
                depths = {k+'_depth':np.load(io.BytesIO(buffers[k+'_depth']),allow_pickle=False) for k in ('left','right')}
                evidence = stereo_depth_evidence(depths,manifest['calibration'],eye,value['collision_check'],
                                                 footprint=value['method']=='stereo_reprojection_v2')
                if value.get('accepted') is not True or evidence != value['evidence']:
                    raise ValueError('Stereo fallback receipt mismatch')
            else:
                depth_receipt(value)
        del buffers
    report.update(complete=manifest['status'] == 'complete' and count == len(route['samples']),
                  collision_and_depth_verified_frames=count,requested_frames=len(route['samples']),
                  scope='All committed artifact hashes; native components/reference/depth/masks/normals; exact route/time/ROS ground-truth binding; calibrated rig collision receipts; recomputed depth rays or calibrated bidirectional stereo fallback',
                  minimum_valid_normal_fraction=None if count == 0 else minimum,support_probe_counts=supports)
    return report
