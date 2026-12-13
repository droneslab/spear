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
    if value.get('accepted') is not True or len(errors) < 3 or np.median(errors) > 1 or np.mean(np.asarray(errors) <= 1) < .6:
        raise ValueError('Depth/collision ray criterion fails on recomputation')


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
            depth_receipt(metadata['geometry'][eye]['depth_validation'])
        del buffers
    report.update(complete=manifest['status'] == 'complete' and count == len(route['samples']),
                  collision_and_depth_verified_frames=count,requested_frames=len(route['samples']),
                  scope='All committed artifact hashes; native components/reference/depth/masks/normals; exact route/time/ROS ground-truth binding; calibrated rig collision receipts; independently recomputed depth-ray criteria',
                  minimum_valid_normal_fraction=None if count == 0 else minimum,support_probe_counts=supports)
    return report
