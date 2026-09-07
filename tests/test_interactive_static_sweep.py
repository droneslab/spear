from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'python'), str(ROOT/'examples/flashlight')]
import interactive_static_sweep as sweep


class InteractiveSweepTests(unittest.TestCase):
    def test_bounded_capture_has_exact_budget_and_no_convergence_claim(self):
        session = mock.Mock()
        def frame(value):
            pixels = {eye: np.full((2,2,3),value,dtype=np.float16) for eye in ('left','right')}
            return pixels, dict(transaction_identity=value), pixels
        session.capture.side_effect = [frame(i) for i in range(8)]
        with mock.patch.object(sweep.quality, 'converge', side_effect=AssertionError('strict path')):
            result, observation = sweep.capture_bounded(session, {'id':'scene'}, 100)
        self.assertEqual(session.capture.call_count, 8)
        self.assertEqual(result[1]['transaction_identity'], 7)
        self.assertFalse(observation['certified'])
        self.assertEqual(set(observation['final_pair_comparison']), {'left','right'})

    def test_practical_capture_rejects_expensive_integration_before_creating_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/'out'
            with self.assertRaisesRegex(ValueError, 'requires strict'):
                sweep.run_sweep(mock.Mock(), {}, output, {'native_samples_per_capture':256},
                                validation_mode='capture')
            self.assertFalse(output.exists())

    def test_practical_sweep_exports_full_matrix_without_strict_retry_or_reverse(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rig = root/'rig.json'
            rig.write_text('{}')
            session = mock.MagicMock()
            session.calibration = dict(source=str(rig),source_sha256=sweep.stereo.sha256_file(rig))
            session.warps = {eye:dict(overscan=1.12) for eye in ('left','right')}
            pixels = {eye:np.ones((2,2,3),dtype=np.float16) for eye in ('left','right')}
            record = dict(world_times={},capture_runtime_evidence=dict(left={},right={}))
            session.capture.return_value = pixels,record,pixels
            with mock.patch.object(sweep.quality,'converge',side_effect=AssertionError('strict retry')), \
                 mock.patch.object(sweep.stereo,'export_parent',side_effect=lambda *a: {}) as export, \
                 mock.patch.object(sweep,'audit_sweep',return_value=dict(raw_images=110,verdict='pass',lighting_certified=False)) as audit, \
                 mock.patch.object(sweep.stereo,'write_browser'):
                output = sweep.run_sweep(session,{},root/'out',dict(main_view_warmup_frames=100),
                                         validation_mode='capture')
            self.assertEqual(session.capture.call_count, 88)
            self.assertEqual(export.call_count, 22)
            session.warmup.assert_called_once_with({},30)
            audit.assert_called_once_with(output,allow_in_progress=True,require_lighting=False)
            manifest = sweep.json.loads((output/'manifest.json').read_text())
            self.assertEqual(manifest['status'],'complete')
            self.assertFalse(manifest['lighting_quality']['certified'])
            self.assertEqual(len(manifest['bounded_capture_observations']),11)
            self.assertEqual(manifest['repeat_evidence'],[])
            self.assertEqual(list((output/'gate_evidence').iterdir()),[])

    def test_live_fallback_option_is_scoped_to_sewer(self):
        live = sweep.static.replay.flashlight_live
        args = live.parse_args(['--map-path', '/Game/ASewerage/Maps/Sewerage', '--sewer-decal-fallback'])
        self.assertTrue(args.sewer_decal_fallback)
        with mock.patch('sys.stderr'), self.assertRaises(SystemExit):
            live.parse_args(['--map-path', '/Game/Other', '--sewer-decal-fallback'])

    def test_audit_requires_unique_stereo_transactions_and_complete_matrix(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            calibration = dict(source_sha256='test',cameras=dict(flir_left={},flir_right={}),
                               root_camera='flir_left',transform_convention='test',
                               R_left_to_right=[],T_left_to_right_m=[])
            parents = [dict(capture_provenance=dict(location='scene',power_percent=p,eye=e,
                transaction_identity=p+1,engine_frame_identities=dict(left=p,right=p)))
                for p in sweep.stereo.LIGHT_LEVELS for e in ('left','right')]
            manifest = dict(contract='spear.interactive_static_sweep.v1',status='complete',
                locations=[dict(id='scene')],light_levels_percent=list(sweep.stereo.LIGHT_LEVELS),
                parents=parents,calibration=calibration,overscan=1.12,
                geometry_evidence=dict(records=[]))
            pose = dict(location=dict(x=0,y=0,z=0),rotation=dict(pitch=0,yaw=0,roll=0))
            rig = {name:pose for name in ('left','right','light')}
            manifest['geometry_evidence']['records'] = [dict(
                actual_eye_transforms={e:sweep.static.orbit.transform_desc_as_readback(pose)
                                       for e in ('left','right')},
                actual_light_transform=sweep.static.orbit.transform_desc_as_readback(pose))]
            def write():
                (root/'manifest.json').write_text(sweep.json.dumps(manifest))
            with mock.patch.object(sweep.stereo,'load_calibration',return_value=calibration), \
                 mock.patch.object(sweep.stereo,'lens_warp',return_value={}), \
                 mock.patch.object(sweep.stereo,'stereo_eye_poses',return_value=rig), \
                 mock.patch.object(sweep.quality,'require_frozen'), \
                 mock.patch.object(sweep.stereo,'audit_quality_evidence') as lighting, \
                 mock.patch.object(sweep.stereo,'audit_parent_record',return_value=dict(raw_checked=5)):
                write()
                self.assertEqual(sweep.audit_sweep(root)['raw_images'],110)
                manifest['validation_mode'] = 'capture'
                write()
                with self.assertRaisesRegex(ValueError,'no strict lighting'):
                    sweep.audit_sweep(root)
                lighting.reset_mock()
                practical_audit = sweep.audit_sweep(root, require_lighting=False)
                self.assertFalse(practical_audit['lighting_certified'])
                self.assertEqual(practical_audit['raw_images'], 110)
                lighting.assert_not_called()
                manifest['validation_mode'] = 'strict'
                parents[1]['capture_provenance']['transaction_identity'] = 99
                write()
                with self.assertRaisesRegex(ValueError,'transaction mismatch'):
                    sweep.audit_sweep(root)
                parents[1]['capture_provenance']['transaction_identity'] = 1
                parents[0]['capture_provenance']['engine_frame_identities']['right'] = 99
                write()
                with self.assertRaisesRegex(ValueError,'engine frame mismatch'):
                    sweep.audit_sweep(root)
                parents[0]['capture_provenance']['engine_frame_identities']['right'] = 0
                manifest['geometry_evidence']['records'][0]['actual_light_transform']['location']['actual'] = dict(x=100,y=0,z=0)
                write()
                with self.assertRaisesRegex(ValueError,'rig pose'):
                    sweep.audit_sweep(root)
                parents.pop()
                write()
                with self.assertRaisesRegex(ValueError,'parent matrix'):
                    sweep.audit_sweep(root)

    def controller(self, root):
        controller = sweep.StaticSweepController.__new__(sweep.StaticSweepController)
        controller.instance = mock.MagicMock()
        controller.game = mock.MagicMock()
        controller.args = object()
        controller.calibration = {}
        controller.policy = {}
        controller.output = root
        controller.counter = 0
        controller.live_spot = mock.MagicMock()
        controller.live_spot.get_property_value.side_effect = [1700., True]
        return controller

    def test_restores_live_light_and_realtime_after_success_or_failure(self):
        for failure in (None, RuntimeError('capture failed'), KeyboardInterrupt()):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                controller = self.controller(Path(directory))
                with mock.patch.object(sweep, 'StereoCaptureSession') as factory, \
                     mock.patch.object(sweep, 'run_sweep', side_effect=failure, return_value='result') as run:
                    desc = dict(camera_location=dict(X=1,Y=2,Z=3),
                                camera_rotation=dict(Pitch=4,Yaw=5,Roll=6))
                    if failure is None:
                        self.assertEqual(controller.capture(desc), 'result')
                    else:
                        with self.assertRaises(type(failure)):
                            controller.capture(desc)
                    session = factory.return_value
                    session.set_paused.assert_called_once_with(True)
                    session.close.assert_called_once()
                    controller.live_spot.SetIntensity.assert_has_calls([
                        mock.call(NewIntensity=0.), mock.call(NewIntensity=1700.)])
                    controller.live_spot.SetVisibility.assert_has_calls([
                        mock.call(bNewVisibility=False,bPropagateToChildren=True),
                        mock.call(bNewVisibility=True,bPropagateToChildren=True)])
                    self.assertEqual(controller.instance.end_frame.call_args,
                                     mock.call(single_step=False))
                    controller.instance.close.assert_not_called()
                    self.assertEqual(run.call_args.args[1]['location'], dict(x=1,y=2,z=3))

    def test_partial_open_failure_still_restores_light(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(Path(directory))
            with mock.patch.object(sweep,'StereoCaptureSession') as factory:
                factory.return_value.open.side_effect = RuntimeError('open failed')
                with self.assertRaisesRegex(RuntimeError,'open failed'):
                    controller.capture(dict(camera_location={},camera_rotation={}))
                factory.return_value.close.assert_called_once()
                self.assertEqual(controller.live_spot.SetIntensity.call_args,
                                 mock.call(NewIntensity=1700.))

    def test_collection_refresh_happens_after_restore_and_cannot_invalidate_capture(self):
        for error in (None, OSError('viewer unavailable'), ValueError('existing user page')):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as directory:
                controller = self.controller(Path(directory))
                with mock.patch.object(sweep, 'StereoCaptureSession') as factory, \
                        mock.patch.object(sweep, 'run_sweep', return_value='saved-scene'), \
                        mock.patch.object(sweep, 'write_collection') as browser:
                    def refresh(root):
                        self.assertEqual(root, controller.output)
                        factory.return_value.close.assert_called_once()
                        self.assertEqual(controller.instance.end_frame.call_args,
                                         mock.call(single_step=False))
                        if error:
                            raise error
                    browser.side_effect = refresh
                    self.assertEqual(controller.capture(dict(camera_location={},camera_rotation={})), 'saved-scene')
                    browser.assert_called_once()

    def test_temporary_settings_are_restored_when_sweep_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = self.controller(Path(directory))
            controller.policy = {'offline_lumen_cvars': {'test': 1}}
            with mock.patch.object(sweep, 'StereoCaptureSession'), \
                    mock.patch.object(sweep, 'StaticRenderSettings') as settings, \
                    mock.patch.object(sweep, 'run_sweep', side_effect=RuntimeError('failed')) as run:
                readbacks = {'test': {'readback_ok': True, 'value': 1}}
                settings.return_value.apply.return_value = readbacks
                with self.assertRaises(RuntimeError):
                    controller.capture(dict(camera_location={}, camera_rotation={}))
                self.assertEqual(run.call_args.kwargs['offline_readbacks'], readbacks)
                settings.return_value.restore.assert_called_once()
                self.assertEqual(controller.live_spot.SetIntensity.call_args, mock.call(NewIntensity=1700.))

    def test_failed_convergence_is_durable_not_complete(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rig = root/'rig.json'
            rig.write_text('{}')
            session = mock.MagicMock()
            session.calibration = dict(source=str(rig),source_sha256=sweep.stereo.sha256_file(rig))
            session.warps = dict(left=dict(overscan=1.12))
            pixels = {eye:np.zeros((2,2,3),dtype=np.float16) for eye in ('left','right')}
            frame = (pixels,dict(marker='runtime evidence'),pixels)
            failure = sweep.quality.ConvergenceError(3,[frame]*3,[])
            with mock.patch.object(sweep.quality,'converge',side_effect=failure), \
                 mock.patch.object(sweep.stereo,'write_browser') as browser:
                with self.assertRaises(sweep.quality.ConvergenceError):
                    sweep.run_sweep(session,{},root/'out',dict(main_view_warmup_frames=1))
                manifest = sweep.json.loads((root/'out/manifest.json').read_text())
                self.assertEqual(manifest['status'],'failed')
                self.assertEqual(len(manifest['failed_convergence']['runtime_records']),3)
                self.assertEqual(len(list((root/'out/gate_evidence').glob('*.npy'))),12)
                browser.assert_not_called()
                with self.assertRaisesRegex(ValueError,'not complete'):
                    sweep.audit_sweep(root/'out')


if __name__ == '__main__':
    unittest.main()
