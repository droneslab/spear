import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import yaml
from rosbags.rosbag2 import Reader
from rosbags.typesys import Stores, get_typestore

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'examples/flashlight')]
import stereo_sequence_io as sequence


def calibration():
    camera = dict(image_size=[16, 12], K=[[12., 0., 8.], [0., 12., 6.], [0., 0., 1.]], D=[0.]*5)
    return dict(cameras=dict(flir_left=camera, flir_right=camera),
                R_left_to_right=np.eye(3).tolist(), T_left_to_right_m=[-.16, 0., 0.],
                source_sha256='fixture')


def pose(x=0., y=0., yaw=0.):
    return dict(location=dict(x=x, y=y, z=100.), rotation=dict(pitch=0., yaw=yaw, roll=0.))


class SequenceIOTests(unittest.TestCase):
    def test_teach_resampling_preserves_time_endpoint_and_shortest_rotation(self):
        doc = dict(samples=[dict(time_seconds=t, camera=dict(camera_location=p['location'],
            camera_rotation=p['rotation'])) for t,p in [(5., pose(x=0,yaw=170)),(6.25,pose(x=125,yaw=-170))]])
        samples = sequence.sample_teach_path(doc, fps=2.)
        self.assertEqual([s['time_seconds'] for s in samples], [0., .5, 1., 1.25])
        self.assertAlmostEqual(samples[1]['pose']['location']['x'], 50.)
        self.assertGreater(abs(samples[1]['pose']['rotation']['yaw']), 170.)
        self.assertAlmostEqual(samples[-1]['pose']['location']['x'], 125.)
        doc['samples'][1]['time_seconds'] = 5.
        with self.assertRaisesRegex(ValueError, 'strictly increasing'):
            sequence.sample_teach_path(doc)

    def test_units_handedness_and_body_velocity(self):
        p, r = sequence.ros_rig_pose(pose(x=100, y=200, yaw=90))
        np.testing.assert_allclose(p, [1., -2., 1.])
        np.testing.assert_allclose(r.apply([1., 0., 0.]), [0., -1., 0.], atol=1e-10)
        k = sequence.trajectory_kinematics([pose(y=0, yaw=90), pose(y=100, yaw=90)], [0., 1.])
        for frame in k:
            np.testing.assert_allclose(frame['linear_velocity'], [1., 0., 0.], atol=1e-10)
            np.testing.assert_allclose(frame['angular_velocity'], 0., atol=1e-10)
        k = sequence.trajectory_kinematics([pose(yaw=0), pose(yaw=90)], [0., 1.])
        np.testing.assert_allclose(k[0]['angular_velocity'], [0., 0., -np.pi/2], atol=1e-10)

    def test_invalid_times_and_nas_symlinks_rejected(self):
        for times in ([0, 0], [1, 0], [0, float('nan')]):
            with self.assertRaises(ValueError):
                sequence.trajectory_kinematics([pose(), pose()], times)
        with self.assertRaisesRegex(ValueError, 'NAS is read-only'):
            sequence.local_output('/mnt/share/nas/eph/never-write-here')
        with tempfile.TemporaryDirectory() as directory:
            alias = Path(directory) / 'alias'
            alias.symlink_to('/mnt/share/nas', target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'NAS is read-only'):
                sequence.local_output(alias / 'eph/never-write-here')

    def test_mcap_roundtrip_pixels_synchronization_calibration_tf_and_odometry(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'bag'
            raw = np.arange(192, dtype=np.uint16).reshape(12, 16)*300
            k = sequence.trajectory_kinematics([pose(), pose(x=10)], [0., .1])
            with sequence.StereoBagWriter(output, calibration()) as writer:
                writer.write_frame(1_000_000_000, dict(left=raw, right=raw+1), k[0], dict(frame=0))
                writer.write_frame(1_100_000_000, dict(left=raw+2, right=raw+3), k[1], dict(frame=1))
            manifest = json.loads((output / 'spear_manifest.json').read_text())
            self.assertEqual(manifest['status'], 'complete')
            self.assertEqual(manifest['beacon_percent'], 50.)
            store = get_typestore(Stores.ROS2_HUMBLE)
            messages = {}
            with Reader(output) as reader:
                self.assertEqual(yaml.safe_load((output/'metadata.yaml').read_text())['rosbag2_bagfile_information']['storage_identifier'], 'mcap')
                for connection, stamp, data in reader.messages():
                    messages.setdefault(connection.topic, []).append((stamp, store.deserialize_cdr(data, connection.msgtype)))
            for cam in (0, 1):
                records = messages[f'/cam_sync/cam{cam}/image_raw']
                self.assertEqual([s for s, _ in records], [1_000_000_000, 1_100_000_000])
                for index, (stamp, image) in enumerate(records):
                    self.assertEqual(image.encoding, 'bayer_rggb16')
                    self.assertEqual(image.step, 32)
                    self.assertEqual(image.header.stamp.sec*10**9+image.header.stamp.nanosec, stamp)
                    np.testing.assert_array_equal(image.data.view('<u2').reshape(12,16), raw+index*2+cam)
                info = messages[f'/cam_sync/cam{cam}/camera_info'][0][1]
                np.testing.assert_allclose(info.k.reshape(3,3), calibration()['cameras']['flir_left']['K'])
            tf = messages['/tf_static'][0][1].transforms
            self.assertEqual(tf[1].child_frame_id, 'cam1_optical')
            self.assertAlmostEqual(tf[1].transform.translation.y, -.16)
            odom = messages['/spear/ground_truth/odometry'][1][1]
            self.assertAlmostEqual(odom.pose.pose.position.x, .1)
            self.assertAlmostEqual(odom.twist.twist.linear.x, 1.)
            self.assertEqual(odom.child_frame_id, 'rig')
            metadata = json.loads(messages['/spear/capture_metadata'][0][1].data)
            self.assertEqual(metadata['intensity_cd'], 1700.)
            self.assertFalse(metadata['native_sensor_raw'])
            with self.assertRaisesRegex(ValueError, 'overwrite'):
                sequence.StereoBagWriter(output, calibration())

    def test_partial_bag_marked_failed_on_invalid_input(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'bag'
            k = sequence.trajectory_kinematics([pose()], [0.])[0]
            with self.assertRaisesRegex(ValueError, 'uint16 RGGB'):
                with sequence.StereoBagWriter(output, calibration()) as writer:
                    writer.write_frame(0, dict(left=np.zeros((12,16), np.uint8), right=np.zeros((12,16), np.uint8)), k, {})
            self.assertEqual(json.loads((output / 'spear_manifest.json').read_text())['status'], 'failed')

    def test_nonlinear_power_and_resolved_gain_survive_bag_roundtrip(self):
        curve = dict(curve=dict(contract='spear.beacon_power_response.v1',
            commands_percent=list(range(0, 101, 10)), center_cd=3400,
            output_fractions=[0., .2, .3, .4, .5, .64, .7, .8, .9, .95, 1.]),
            source_sha256='a'*64)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/'bag'
            raw = np.zeros((12, 16), dtype='<u2')
            kinematics = sequence.trajectory_kinematics([pose()], [0.])[0]
            with sequence.StereoBagWriter(output, calibration(), gain_db=6., power_response=curve) as writer:
                writer.write_frame(0, dict(left=raw, right=raw), kinematics, {})
            store = get_typestore(Stores.ROS2_HUMBLE)
            with Reader(output) as reader:
                for connection, _stamp, data in reader.messages():
                    if connection.topic == '/spear/capture_metadata':
                        metadata = json.loads(store.deserialize_cdr(data, connection.msgtype).data)
                        self.assertEqual(metadata['gain_db'], 6.)
                        self.assertEqual(metadata['intensity_cd'], 2176.)
                        self.assertEqual(metadata['power_response'], curve)
                        self.assertFalse(metadata['native_sensor_raw'])


if __name__ == '__main__':
    unittest.main()
