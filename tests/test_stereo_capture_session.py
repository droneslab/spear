from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'python'), str(ROOT/'examples/flashlight')]
import stereo_capture_session as capture
import render_stereo_sequence as render


class CaptureSessionTests(unittest.TestCase):
    def test_profile_switch_clears_previous_ies_and_requests_history_reset(self):
        session=capture.StereoCaptureSession.__new__(capture.StereoCaptureSession)
        session.controls=mock.Mock(matched_beacon=True,matched_beacon_asset=None)
        session.game=mock.Mock();session.spot=mock.Mock();session.profile_selection=None
        session.matched_profile=None
        with mock.patch.object(capture.matched_beacon,'apply',return_value=('profile','hash','asset')):
            self.assertTrue(session._select_beacon_profile())
            self.assertFalse(session._select_beacon_profile())
            session.controls.matched_beacon=False
            self.assertTrue(session._select_beacon_profile())
            self.assertIsNone(session.matched_profile)
            session.spot.SetIESTexture.assert_called_once_with(NewValue=None)
            session.spot.SetInnerConeAngle.assert_called_once_with(NewInnerConeAngle=26.)
            self.assertFalse(session._select_beacon_profile())

    def test_constructor_and_partial_open_cleanup_do_not_close_instance(self):
        instance = mock.MagicMock()
        instance.get_game.return_value.rendering_service.get_current_viewport_desc.return_value = {}
        sensor, component = mock.MagicMock(), mock.MagicMock()
        calibration = dict(cameras=dict(flir_left={},flir_right={}))
        pose = dict(location=dict(x=0,y=0,z=0),rotation=dict(pitch=0,yaw=0,roll=0))
        with mock.patch.object(capture.stereo,'lens_warp',return_value=dict(width=4,height=4)), \
             mock.patch.object(capture.stereo,'stereo_eye_poses',return_value=dict(left=pose,right=pose,light=pose)), \
             mock.patch.object(capture,'_configure_projection'), \
             mock.patch.object(capture.orbit,'setup_camera_sensor',side_effect=[(sensor,[{}],[component]),RuntimeError('right failed')]):
            session = capture.StereoCaptureSession(instance,instance.get_game.return_value,calibration,object())
            instance.get_game.assert_not_called()
            self.assertTrue(session.owns_actors)
            self.assertEqual(session.command.intensity,0.)
            with self.assertRaisesRegex(RuntimeError,'right failed'):
                session.open(pose)
            component.Terminate.assert_called_once()
            instance.get_game.return_value.unreal_service.destroy_actor.assert_called_once_with(actor=sensor)
            instance.close.assert_not_called()

    def test_attached_rig_is_not_destroyed_by_session(self):
        instance = mock.MagicMock()
        session = capture.StereoCaptureSession.attach(instance,instance.get_game.return_value,{},object(),{}, {'left':object()},
                                                     {},{},object(),object(),[])
        session.close()
        instance.get_game.assert_not_called()
        instance.begin_frame.assert_not_called()
        instance.close.assert_not_called()
        with self.assertRaisesRegex(ValueError,'power'):
            session.capture({},float('nan'))

    def test_video_timing_and_terminal_hold(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'previews').mkdir()
            for index in range(3):
                cv2.imwrite(str(root/'previews'/f'{index:06d}.png'),np.full((24,64,3),index*70,np.uint8))
            render.write_video(root,[0.,.1,.15],10.)
            cap = cv2.VideoCapture(str(root/'stereo_preview.mp4'))
            times,means = [],[]
            while True:
                ok,frame = cap.read()
                if not ok: break
                times.append(cap.get(cv2.CAP_PROP_POS_MSEC))
                means.append(frame.mean())
            cap.release()
            np.testing.assert_allclose(times,[0.,100.,150.,250.],atol=1.)
            np.testing.assert_allclose(means,[0.,70.,140.,140.],atol=4.)

    def test_sequence_argument_validation(self):
        args = render.parse_args(['--path-file','path.json','--output-dir','/tmp/out'])
        self.assertEqual(args.exposure_us,4000)
        self.assertEqual(args.fps,10.)
        self.assertTrue(args.user_config[0].endswith('sewer_source_editor_config.yaml'))
        with mock.patch('sys.stderr'), self.assertRaises(SystemExit):
            render.parse_args(['--path-file','x','--output-dir','y','--fps','nan'])

    def test_video_preserves_submillisecond_terminal_pose(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'previews').mkdir()
            for index in range(3):
                cv2.imwrite(str(root/'previews'/f'{index:06d}.png'),np.full((24,64,3),index*70,np.uint8))
            render.write_video(root,[0.,.1,.1001],10.)
            cap = cv2.VideoCapture(str(root/'stereo_preview.mp4'))
            frames=[]
            while True:
                ok,frame=cap.read()
                if not ok: break
                frames.append(frame.mean())
            cap.release()
            np.testing.assert_allclose(frames,[0.,70.,140.,140.],atol=4.)


if __name__ == '__main__':
    unittest.main()
