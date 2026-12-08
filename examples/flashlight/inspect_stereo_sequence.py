"""Read-only verification of stereo replay pixels, ROS2 payloads and trajectory."""
import argparse
import json
import math
import matched_beacon
from pathlib import Path

import cv2
import numpy as np
from rosbags.rosbag2 import Reader
from rosbags.typesys import Stores, get_typestore
from scipy.spatial.transform import Rotation

import sewer_stereo_raw as stereo
import sewer_capture_quality as quality
import stereo_sequence_io as sequence
import render_lumen_raw_path as lumen
from integrated_stereo_capture import require_same_state


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_capture_sessions(manifest):
    """Transaction counters and frozen animation time belong to one Unreal process."""
    sessions = manifest.get('capture_sessions')
    declared = None if sessions is None else {session['id'] for session in sessions}
    if sessions is not None:
        require(len(declared) == len(sessions), 'Duplicate capture session identifier')
    transactions, world_times = set(), {}
    for entry in manifest['frames']:
        session_id = entry.get('capture_session_id', 'legacy')
        require(declared is None or session_id in declared, 'Unknown capture session')
        record = entry['runtime']
        key = (session_id, record['transaction_identity'])
        require(key not in transactions, 'Repeated capture transaction within session')
        transactions.add(key)
        world_times.setdefault(session_id, []).extend(
            float(record['world_times'][eye]['actual']) for eye in ('left', 'right'))
    require(bool(world_times) and all(np.isfinite(values).all() and max(values)-min(values) <= 1.e-6
                                    for values in world_times.values()),
            'Scene animation time advanced within capture session')
    return len(world_times)


def audit_sequence(root, allow_in_progress=False):
    root = Path(root).resolve()
    m = json.loads((root/'manifest.json').read_text())
    require(m['contract'] == 'spear.stereo_sequence.v1' and
        m['status'] in (('in_progress','complete') if allow_in_progress else ('complete',)), 'Incomplete sequence')
    capture_session_count = verify_capture_sessions(m)
    require(stereo.sha256_file(root/'source_path.json') == m['source_path_sha256'], 'Source path hash mismatch')
    calibration = stereo.load_calibration(root)
    require(calibration['source_sha256'] == m['calibration']['source_sha256'], 'Calibration hash mismatch')
    for key in ('cameras','R_left_to_right','T_left_to_right_m'):
        require(calibration[key] == m['calibration'][key], 'Declared calibration differs from source')
    samples = sequence.sample_teach_path(json.loads((root/'source_path.json').read_text()), m['arguments']['fps'])
    total = len(samples)
    limit = m['arguments'].get('max_frames')
    if limit:
        samples = samples[:limit]
    require(len(m['frames']) == len(samples) == m['requested_frames'] and m['source_frame_count'] == total,
            'Trajectory frame count mismatch')
    require(m['diagnostic_truncation'] == (len(samples) != total), 'Hidden trajectory truncation')
    expected_cd=stereo.beacon_power_response.intensity(50,m.get('power_response'))
    require(m['beacon_percent'] == 50 and math.isclose(m['intensity_cd'],expected_cd,abs_tol=1e-3) and m['exposure_us'] > 0, 'Fixed capture settings mismatch')
    warps = {e:stereo.lens_warp(calibration['cameras']['flir_'+e], m['arguments']['overscan'],m['arguments'].get('render_scale',1)) for e in ('left','right')}
    actual_poses = []
    raw_paths = {}
    for index,(entry,sample) in enumerate(zip(m['frames'],samples)):
        require(entry['index'] == index and math.isclose(entry['time_seconds'],sample['time_seconds'],abs_tol=1.e-9), 'Taught timing changed')
        require(entry['requested_pose'] == sample['pose'], 'Requested trajectory changed')
        stamp = m['start_stamp_ns'] + round(sample['time_seconds']*1.e9)
        require(entry['stamp_ns'] == stamp, 'Dataset timestamp mismatch')
        record = entry['runtime']
        sampling=entry.get('sampling')
        sample_count=m['arguments'].get('integration_samples',1)
        if sample_count>1:
            require(sampling is not None and sampling['contract']=='spear.sequence_fixed_pose_mean.v1','Sampling provenance missing')
            require(sampling['samples']==sample_count and len(sampling['records'])==sample_count,'Sampling count mismatch')
            require_same_state(sampling['records'])
            require(sampling['records'][-1]==record and not sampling['averages_across_route_frames'],'Sampling state join mismatch')
        else:
            require(sampling is None,'Undeclared sample integration')
        quality.require_light(record['actual_light_properties'])
        require(record.get('power_response')==m.get('power_response'), 'Power response provenance mismatch')
        require(math.isclose(record['actual_intensity_cd'],expected_cd,abs_tol=1e-3) and 'candela' in str(record['actual_intensity_units']).lower(), 'Actual light power mismatch')
        matched_beacon.require_cones(record)
        require(record['engine_frame_identities']['left'] == record['engine_frame_identities']['right'], 'Stereo engine frame mismatch')
        rig = stereo.stereo_eye_poses(sample['pose'],calibration)
        for name in ('left','right','light'):
            actual = record['actual_light_transform'] if name == 'light' else record['actual_eye_transforms'][name]
            delta = lumen.orbit.make_transform_delta(lumen.orbit.transform_desc_as_readback(rig[name]),actual,.01,.01)
            require(delta['translation_verdict'] == delta['rotation_verdict'] == 'pass', 'Applied trajectory/rig mismatch')
        actual = record['actual_eye_transforms']['left']
        actual_poses.append(dict(location=actual['location']['actual'], rotation=actual['rotation']['actual']))
        for eye in ('left','right'):
            values = lumen.validate_evidence(record['capture_runtime_evidence'][eye], warps[eye]['width'],warps[eye]['height'],63.)
            require(values['capture_transaction_identity'] == record['transaction_identity'], 'Readback transaction mismatch')
            arrays = {}
            for kind,desc in entry['eyes'][eye].items():
                p = root/desc['path']
                require(stereo.sha256_file(p) == desc['sha256'], 'Frame hash mismatch')
                arrays[kind] = np.load(p,allow_pickle=False)
            require(np.isfinite(arrays['renderer']).all(), 'Nonfinite renderer output')
            require(np.array_equal(stereo.warp_linear_rgb(arrays['renderer'],warps[eye]).astype('<f2'),arrays['linear']), 'Linear warp mismatch')
            require(np.array_equal(stereo.rggb_from_linear(arrays['linear'],m['exposure_us']),arrays['raw']), 'RAW derivation mismatch')
            raw_paths[(stamp,eye)] = root/entry['eyes'][eye]['raw']['path']
    kin = sequence.trajectory_kinematics(actual_poses,[s['time_seconds'] for s in samples])
    expected = {e['stamp_ns']:(e,k) for e,k in zip(m['frames'],kin)}
    for e,k in zip(m['frames'],kin):
        for field,value in k.items():
            require(np.allclose(e['ground_truth'][field],value,atol=1.e-9), 'Declared ground truth mismatch')
    cl,cr = [calibration['cameras']['flir_'+e] for e in ('left','right')]
    r,t = np.asarray(calibration['R_left_to_right']),np.asarray(calibration['T_left_to_right_m'])
    rect = cv2.stereoRectify(np.array(cl['K']),np.array(cl['D']),np.array(cr['K']),np.array(cr['D']),
                           (stereo.WIDTH,stereo.HEIGHT),r,t)
    def check_tf(tf, parent, child, p, q):
        pos,rot = tf.transform.translation,tf.transform.rotation
        require(tf.header.frame_id == parent and tf.child_frame_id == child, 'TF frame names mismatch')
        require(np.allclose([pos.x,pos.y,pos.z],p,atol=1.e-9) and
                np.allclose([rot.x,rot.y,rot.z,rot.w],q,atol=1.e-9), 'TF geometry mismatch')
    store = get_typestore(Stores.ROS2_HUMBLE)
    seen = {}
    with Reader(root/'bag') as reader:
        for conn,stamp,data in reader.messages():
            msg = store.deserialize_cdr(data,conn.msgtype)
            seen.setdefault(conn.topic,[]).append(stamp)
            if conn.topic == '/tf_static':
                require(len(msg.transforms) == 2, 'Missing static stereo transforms')
                check_tf(msg.transforms[0],'rig','cam0_optical',np.zeros(3),Rotation.from_matrix(sequence.OPTICAL_TO_BODY).as_quat())
                check_tf(msg.transforms[1],'rig','cam1_optical',sequence.OPTICAL_TO_BODY@(-r.T@t),
                         Rotation.from_matrix(sequence.OPTICAL_TO_BODY@r.T).as_quat())
                continue
            require(stamp in expected, 'Bag timestamp outside trajectory')
            entry,k = expected[stamp]
            if conn.topic.endswith('/image_raw'):
                eye = 'left' if '/cam0/' in conn.topic else 'right'
                require(msg.encoding == 'bayer_rggb16' and msg.is_bigendian == 0 and msg.step == stereo.WIDTH*2, 'ROS image encoding mismatch')
                raw = np.load(raw_paths[(stamp,eye)],allow_pickle=False)
                require((msg.height,msg.width) == raw.shape and np.array_equal(msg.data,raw.astype('<u2').view(np.uint8).ravel()), 'Bag RAW payload mismatch')
            elif conn.topic.endswith('/camera_info'):
                eye = 'left' if '/cam0/' in conn.topic else 'right'
                c = calibration['cameras']['flir_'+eye]
                require(np.array_equal(msg.k,np.asarray(c['K']).ravel()) and np.array_equal(msg.d,c['D']), 'Bag camera intrinsics mismatch')
                i = 0 if eye == 'left' else 1
                require(np.array_equal(msg.r,rect[i].ravel()) and np.array_equal(msg.p,rect[i+2].ravel()), 'Camera rectification mismatch')
            elif conn.topic == '/spear/ground_truth/odometry':
                p,q = msg.pose.pose.position,msg.pose.pose.orientation
                require(msg.header.frame_id == 'world' and msg.child_frame_id == 'rig', 'Odometry frames mismatch')
                require(np.allclose([p.x,p.y,p.z],k['position'],atol=1.e-9) and np.allclose([q.x,q.y,q.z,q.w],k['quaternion_xyzw'],atol=1.e-9), 'Bag ground truth pose mismatch')
                v,w = msg.twist.twist.linear,msg.twist.twist.angular
                require(np.allclose([v.x,v.y,v.z],k['linear_velocity']) and np.allclose([w.x,w.y,w.z],k['angular_velocity']), 'Ground truth velocity mismatch')
            elif conn.topic == '/spear/capture_metadata':
                metadata = json.loads(msg.data)
                require(metadata['beacon_percent'] == 50 and metadata['exposure_us'] == m['exposure_us'] and metadata['synthetic'] is True, 'Bag capture metadata mismatch')
                require(metadata.get('native_sensor_raw') is False
                        and math.isclose(metadata['gain_db'], m.get('gain_db', stereo.GAIN_DB))
                        and math.isclose(metadata['intensity_cd'], m['intensity_cd'], abs_tol=1.e-3),
                        'Bag gain or realized intensity mismatch')
            elif conn.topic == '/tf':
                require(len(msg.transforms) == 1, 'Dynamic TF count mismatch')
                check_tf(msg.transforms[0],'world','rig',k['position'],k['quaternion_xyzw'])
            if hasattr(msg,'header'):
                require(msg.header.stamp.sec*10**9+msg.header.stamp.nanosec == stamp, 'Header/bag timestamp mismatch')
                if conn.topic.startswith('/cam_sync/'):
                    frame = 'cam0_optical' if '/cam0/' in conn.topic else 'cam1_optical'
                    require(msg.header.frame_id == frame,'Camera header frame mismatch')
    topics = {f'/cam_sync/cam{i}/{suffix}' for i in (0,1) for suffix in ('image_raw','camera_info','image_preview/compressed')}
    topics |= {'/spear/ground_truth/odometry','/spear/capture_metadata','/tf'}
    require(set(seen) == topics | {'/tf_static'}, 'Bag topic set mismatch')
    for topic in topics:
        require(seen[topic] == list(expected), 'Missing/duplicate/unsynchronized bag messages')
    require(len(seen['/tf_static']) == 1, 'Static TF count mismatch')
    cap = cv2.VideoCapture(str(root/'stereo_preview.mp4'))
    count = 0
    while True:
        ok,frame = cap.read()
        if not ok:
            break
        require(frame.shape[:2] == (stereo.HEIGHT,stereo.WIDTH*2), 'Stereo video dimensions mismatch')
        count += 1
    cap.release()
    require(count == len(samples)+1, 'Missing video frames or terminal hold')
    return dict(verdict='pass',frames=len(samples),bag_raw_images=len(raw_paths),video_frames=count,
                capture_session_count=capture_session_count,
                world_animation_frozen_within_capture_session=True,
                cross_session_animation_equivalence_verified=False if capture_session_count > 1 else None,
                integration_samples=m['arguments'].get('integration_samples',1),
                constituent_mean_independently_recomputed=False if m['arguments'].get('integration_samples',1)>1 else None,
                diagnostic_truncation=m['diagnostic_truncation'],hardware_calibrated=False,
                static_sweep_acceptance=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root')
    print(json.dumps(audit_sequence(parser.parse_args().root),indent=2))
