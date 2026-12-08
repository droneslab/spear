"""Synthetic stereo ROS2/MCAP export with explicit coordinate conventions.

Camera topics follow the CLID sequence layout. Ground truth describes the
left-camera rig origin, not a simulated Spot chassis or estimated lidar pose.
No hardware metadata, noise model, or radiometric calibration is fabricated.
"""
from pathlib import Path
import json
import math

import cv2
import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from spear.utils import math_utils
import sewer_stereo_raw as stereo

ROS_FROM_UE = np.diag([1., -1., 1.])
OPTICAL_TO_BODY = ROS_FROM_UE @ stereo.CV_FROM_UE.T


def local_output(path):
    path = Path(path).resolve()
    if path == Path('/mnt/share/nas') or Path('/mnt/share/nas') in path.parents:
        raise ValueError('NAS is read-only; choose a local output path')
    return path


def ros_rig_pose(unreal_pose):
    """Unreal cm/X-forward/Y-right/Z-up -> ROS m/X-forward/Y-left/Z-up."""
    location = {k.lower(): v for k, v in unreal_pose['location'].items()}
    position = ROS_FROM_UE @ np.array([location[k] for k in 'xyz'], float) / 100.
    ue_rotation = np.asarray(math_utils.to_numpy_matrix_from_spear_rotator(unreal_pose['rotation']))
    orientation = ROS_FROM_UE @ ue_rotation @ ROS_FROM_UE
    if not np.isfinite(position).all() or not np.isfinite(orientation).all():
        raise ValueError('Nonfinite ground truth pose')
    return position, Rotation.from_matrix(orientation)


def sample_teach_path(document, fps=10.):
    """Preserve taught timing, interpolate translation and shortest-arc rotation.

    Includes the exact final pose; the last interval may be shorter than 1/fps.
    Consumers must use returned timestamps (also for video), not index/fps.
    Source time zero is rebased to the first actual sample.
    """
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError('FPS must be finite and positive')
    source = document['samples']
    times = np.array([s['time_seconds'] for s in source], float)
    if not len(times) or not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
        raise ValueError('Teach samples must have strictly increasing finite timestamps')
    times -= times[0]
    positions, rotations = [], []
    for sample in source:
        camera = sample['camera']
        location = {k.lower(): v for k,v in camera['camera_location'].items()}
        positions.append([location[k] for k in 'xyz'])
        rotations.append(math_utils.to_numpy_matrix_from_spear_rotator(camera['camera_rotation']))
    positions = np.asarray(positions, float)
    if not np.isfinite(positions).all() or not np.isfinite(rotations).all():
        raise ValueError('Nonfinite taught pose')
    if len(times) == 1:
        targets = np.array([0.])
        matrices = np.asarray(rotations)
    else:
        targets = np.arange(int(math.floor(times[-1]*fps))+1, dtype=float) / fps
        if times[-1] - targets[-1] > 1.e-9:
            targets = np.append(targets, times[-1])
        else:
            targets[-1] = times[-1]
        matrices = Slerp(times, Rotation.from_matrix(rotations))(targets).as_matrix()
    sampled_positions = np.stack([np.interp(targets, times, positions[:,i]) for i in range(3)], axis=1)
    return [dict(time_seconds=float(t), pose=dict(location=dict(zip('xyz', map(float, p))),
        rotation={k.lower(): float(v) for k,v in math_utils.to_spear_rotator_from_numpy_matrix(r).items()}))
        for t,p,r in zip(targets, sampled_positions, matrices)]


def trajectory_kinematics(poses, times):
    """Body-frame linear/angular velocities from the rendered pose timeline.

    Central finite differences internally, one-sided at endpoints. These are
    derivatives of sampled ground truth, not engine physics sensor readings.
    """
    times = np.asarray(times, float)
    if len(poses) != len(times) or not len(times) or not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
        raise ValueError('Trajectory requires finite strictly increasing times')
    transformed = [ros_rig_pose(p) for p in poses]
    result = []
    for i, (position, rotation) in enumerate(transformed):
        a, b = max(0, i - 1), min(len(poses) - 1, i + 1)
        linear, angular = np.zeros(3), np.zeros(3)
        if a != b:
            dt = times[b] - times[a]
            linear = rotation.inv().apply((transformed[b][0] - transformed[a][0]) / dt)
            delta = transformed[a][1].inv() * transformed[b][1]
            world_angular = transformed[a][1].apply(delta.as_rotvec() / dt)
            angular = rotation.inv().apply(world_angular)
        result.append(dict(position=position, quaternion_xyzw=rotation.as_quat(),
                           linear_velocity=linear, angular_velocity=angular))
    return result


class StereoBagWriter:
    """Stream native-sized synthetic RGGB16, calibration, TF and GT to ROS2."""
    def __init__(self, output, calibration, exposure_us=4000, power_percent=50, *,
                 gain_db=stereo.GAIN_DB, intensity_cd=None, power_response=None):
        from rosbags.rosbag2 import Writer, StoragePlugin
        from rosbags.typesys import Stores, get_typestore
        self.output = local_output(output)
        if self.output.exists():
            raise ValueError('Refusing to overwrite an existing bag')
        if not math.isfinite(exposure_us) or exposure_us <= 0 or not 0 <= power_percent <= 100:
            raise ValueError('Invalid fixed exposure or beacon power')
        self.calibration = calibration
        self.exposure_us, self.power = float(exposure_us), float(power_percent)
        self.gain_db = float(gain_db)
        self.power_response = power_response
        self.intensity_cd = (stereo.beacon_power_response.intensity(self.power, power_response)
                             if intensity_cd is None else float(intensity_cd))
        if (not math.isfinite(self.gain_db) or self.gain_db < 0
                or not math.isfinite(self.intensity_cd) or self.intensity_cd < 0):
            raise ValueError('Invalid gain or resolved light intensity')
        self.store = get_typestore(Stores.ROS2_HUMBLE)
        self.writer = Writer(self.output, version=8, storage_plugin=StoragePlugin.MCAP)
        self.connections = {}
        self.last_stamp = None
        self.frames = 0
        left, right = [calibration['cameras']['flir_' + e] for e in ('left', 'right')]
        self.width, self.height = map(int, left['image_size'])
        if list(left['image_size']) != list(right['image_size']):
            raise ValueError('Stereo camera sizes differ')
        rect = cv2.stereoRectify(np.array(left['K']), np.array(left['D']),
            np.array(right['K']), np.array(right['D']), (self.width, self.height),
            np.array(calibration['R_left_to_right']), np.array(calibration['T_left_to_right_m']))
        self.rectification = {'left': (rect[0], rect[2]), 'right': (rect[1], rect[3])}

    def make(self, name, *args, **kwargs):
        return self.store.types[name](*args, **kwargs)

    def header(self, stamp, frame):
        return self.make('std_msgs/msg/Header', self.make('builtin_interfaces/msg/Time',
            stamp // 1_000_000_000, stamp % 1_000_000_000), frame)

    def send(self, topic, stamp, message):
        if topic not in self.connections:
            kwargs = {}
            if topic == '/tf_static':
                from rosbags.interfaces import Qos, QosDurability, QosHistory, QosLiveliness, QosReliability
                from rosbags.interfaces import QosTime
                infinite = QosTime(9223372036, 854775807)
                kwargs['offered_qos_profiles'] = [Qos(QosHistory.KEEP_LAST, 1, QosReliability.RELIABLE,
                    QosDurability.TRANSIENT_LOCAL, infinite, infinite, QosLiveliness.AUTOMATIC, infinite, False)]
            self.connections[topic] = self.writer.add_connection(topic, message.__msgtype__,
                typestore=self.store, **kwargs)
        self.writer.write(self.connections[topic], stamp,
            self.store.serialize_cdr(message, message.__msgtype__))

    def transform(self, stamp, parent, child, position, quaternion):
        return self.make('geometry_msgs/msg/TransformStamped', self.header(stamp, parent), child,
            self.make('geometry_msgs/msg/Transform', self.make('geometry_msgs/msg/Vector3', *map(float, position)),
                      self.make('geometry_msgs/msg/Quaternion', *map(float, quaternion))))

    def write_static_tf(self, stamp):
        r = np.array(self.calibration['R_left_to_right'])
        t = np.array(self.calibration['T_left_to_right_m'])
        transforms = [self.transform(stamp, 'rig', 'cam0_optical', np.zeros(3),
            Rotation.from_matrix(OPTICAL_TO_BODY).as_quat()),
            self.transform(stamp, 'rig', 'cam1_optical', OPTICAL_TO_BODY @ (-r.T @ t),
            Rotation.from_matrix(OPTICAL_TO_BODY @ r.T).as_quat())]
        self.send('/tf_static', stamp, self.make('tf2_msgs/msg/TFMessage', transforms))

    def write_frame(self, stamp_ns, raw_by_eye, kinematics, provenance):
        if (isinstance(stamp_ns, bool) or not isinstance(stamp_ns, int) or stamp_ns < 0 or
                stamp_ns // 1_000_000_000 >= 2**31 or
                (self.last_stamp is not None and stamp_ns <= self.last_stamp)):
            raise ValueError('Invalid/nonmonotonic ROS timestamp')
        arrays = {e: np.asarray(raw_by_eye[e]) for e in ('left', 'right')}
        for a in arrays.values():
            if a.shape != (self.height, self.width) or a.dtype.kind != 'u' or a.dtype.itemsize != 2:
                raise ValueError('Expected native-sized uint16 RGGB')
        for key, size in [('position', 3), ('quaternion_xyzw', 4), ('linear_velocity', 3), ('angular_velocity', 3)]:
            a = np.asarray(kinematics[key])
            if a.shape != (size,) or not np.isfinite(a).all():
                raise ValueError('Invalid odometry ' + key)
        if not np.isclose(np.linalg.norm(kinematics['quaternion_xyzw']), 1., atol=1.e-6):
            raise ValueError('Ground truth quaternion is not unit length')
        metadata = json.dumps(dict(synthetic=True, native_sensor_raw=False,
            exposure_us=self.exposure_us, gain_db=self.gain_db, beacon_percent=self.power,
            intensity_cd=self.intensity_cd, power_response=self.power_response,
            sensor_model='ideal uncalibrated RGGB',
            provenance=provenance), allow_nan=False, sort_keys=True)
        if self.frames == 0:
            self.write_static_tf(stamp_ns)
        for index, eye in enumerate(('left', 'right')):
            header = self.header(stamp_ns, f'cam{index}_optical')
            raw = np.ascontiguousarray(arrays[eye], dtype='<u2')
            self.send(f'/cam_sync/cam{index}/image_raw', stamp_ns,
                self.make('sensor_msgs/msg/Image', header, self.height, self.width,
                    'bayer_rggb16', 0, self.width * 2, raw.view(np.uint8).reshape(-1)))
            c = self.calibration['cameras']['flir_' + eye]
            r, p = self.rectification[eye]
            self.send(f'/cam_sync/cam{index}/camera_info', stamp_ns,
                self.make('sensor_msgs/msg/CameraInfo', header, self.height, self.width,
                    'rational_polynomial' if len(c['D']) > 5 else 'plumb_bob',
                    np.asarray(c['D'], float), np.asarray(c['K'], float).reshape(-1),
                    r.reshape(-1), p.reshape(-1), 0, 0,
                    self.make('sensor_msgs/msg/RegionOfInterest', 0, 0, 0, 0, False)))
            rgb = cv2.cvtColor(raw, cv2.COLOR_BayerRGGB2RGB).astype(float) / 65535.
            display = np.rint(np.clip(rgb, 0, 1)**(1/2.2)*255).astype(np.uint8)
            ok, encoded = cv2.imencode('.jpg', cv2.cvtColor(display, cv2.COLOR_RGB2BGR))
            if not ok:
                raise ValueError('Preview encode failed')
            self.send(f'/cam_sync/cam{index}/image_preview/compressed', stamp_ns,
                self.make('sensor_msgs/msg/CompressedImage', header, 'rgb8; jpeg compressed bgr8', encoded.reshape(-1)))
        pose = self.make('geometry_msgs/msg/Pose',
            self.make('geometry_msgs/msg/Point', *map(float, kinematics['position'])),
            self.make('geometry_msgs/msg/Quaternion', *map(float, kinematics['quaternion_xyzw'])))
        twist = self.make('geometry_msgs/msg/Twist',
            self.make('geometry_msgs/msg/Vector3', *map(float, kinematics['linear_velocity'])),
            self.make('geometry_msgs/msg/Vector3', *map(float, kinematics['angular_velocity'])))
        self.send('/spear/ground_truth/odometry', stamp_ns,
            self.make('nav_msgs/msg/Odometry', self.header(stamp_ns, 'world'), 'rig',
                self.make('geometry_msgs/msg/PoseWithCovariance', pose, np.zeros(36)),
                self.make('geometry_msgs/msg/TwistWithCovariance', twist, np.zeros(36))))
        self.send('/tf', stamp_ns, self.make('tf2_msgs/msg/TFMessage', [self.transform(
            stamp_ns, 'world', 'rig', kinematics['position'], kinematics['quaternion_xyzw'])]))
        self.send('/spear/capture_metadata', stamp_ns, self.make('std_msgs/msg/String', metadata))
        self.last_stamp = stamp_ns
        self.frames += 1

    def __enter__(self):
        self.writer.open()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.writer.close()
        (self.output / 'spear_manifest.json').write_text(json.dumps(dict(
            status='complete' if exc_type is None and self.frames else 'failed', frames=self.frames,
            synthetic=True, exposure_us=self.exposure_us, beacon_percent=self.power,
            native_sensor_raw=False, gain_db=self.gain_db, intensity_cd=self.intensity_cd,
            power_response=self.power_response,
            calibration_sha256=self.calibration.get('source_sha256'),
            world_axes='X forward, Y left, Z up; meters; right handed',
            rig_origin='left camera optical center; FLU orientation, not robot chassis',
            velocity='finite difference of sampled poses; expressed in child rig frame',
            covariance='zero for mathematical simulator ground truth, not a sensor estimate',
            white_wall_calibration='owed by user; beam and sensor radiometry remain uncalibrated',
            error=None if exc is None else repr(exc)), indent=2) + '\n')
