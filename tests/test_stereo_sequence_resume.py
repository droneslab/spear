# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import contextlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'python'), str(ROOT/'examples/flashlight')]
import finalize_saved_stereo_sequence as finalizer
import inspect_stereo_sequence as inspector
import render_stereo_sequence as render
import sewer_stereo_raw as stereo


class SequenceResumeTests(unittest.TestCase):
    @contextlib.contextmanager
    def fixture(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
            root = Path(directory)
            rig = root/'rig/calibration'
            rig.mkdir(parents=True)
            (rig/'rig.json').write_text('{"fixture": true}\n')
            path = root/'route.json'
            samples = [dict(time_seconds=t, camera=dict(
                camera_location=dict(x=x, y=0., z=100.),
                camera_rotation=dict(pitch=0., yaw=0., roll=0.)))
                for t, x in ((0., 0.), (.2, 20.))]
            path.write_text(json.dumps(dict(samples=samples)))
            user_config = root/'editor.yaml'
            user_config.write_text('fixture: true\n')
            camera = dict(image_size=[4, 4], K=[[4., 0., 2.], [0., 4., 2.], [0., 0., 1.]], D=[0.]*5)
            calibration = dict(cameras=dict(flir_left=camera, flir_right=camera),
                R_left_to_right=np.eye(3).tolist(), T_left_to_right_m=[-.16, 0., 0.],
                source_sha256=stereo.sha256_file(rig/'rig.json'))
            args = render.parse_args(['--path-file', str(path), '--output-dir', str(root/'output'),
                '--rig-dir', str(rig.parent), '--user-config', str(user_config),
                '--startup-frames', '1', '--main-view-warmup-frames', '1', '--settle-captures', '1'])
            context = SimpleNamespace(root=root, args=args, calibration=calibration, sessions=[],
                fail_at=None, failed=False)

            class Session:
                def __init__(self, *_args):
                    self.calls = []
                    self.counter = 0
                    self.warps = {eye: stereo.lens_warp(camera, args.overscan) for eye in ('left', 'right')}
                    context.sessions.append(self)

                def open(self, _pose):
                    pass

                def warmup(self, _pose, _count):
                    pass

                def set_paused(self, _paused):
                    pass

                def close(self):
                    pass

                def capture(self, pose, _power, require_paused=True):
                    x = pose['location']['x']
                    if require_paused:
                        self.calls.append(x)
                        if x == context.fail_at and not context.failed:
                            context.failed = True
                            raise KeyboardInterrupt('fixture interruption')
                    self.counter += 1
                    original, linear = {}, {}
                    for eye in ('left', 'right'):
                        warp = self.warps[eye]
                        original[eye] = np.full((warp['height'], warp['width'], 4),
                                                .1 + x/100., dtype='<f2')
                        linear[eye] = stereo.warp_linear_rgb(original[eye], warp).astype('<f2')
                    actual = dict(location=dict(actual=pose['location']), rotation=dict(actual=pose['rotation']))
                    record = dict(actual_eye_transforms=dict(left=actual), transaction_identity=self.counter)
                    return linear, record, original

            stack.enter_context(mock.patch.multiple(stereo, WIDTH=4, HEIGHT=4))
            stack.enter_context(mock.patch.object(stereo, 'load_calibration', return_value=calibration))
            stack.enter_context(mock.patch.object(render.replay.path_recording, 'validate_recorded_path'))
            stack.enter_context(mock.patch.object(render.replay, 'build_config', return_value=SimpleNamespace(
                SPEAR=SimpleNamespace(INSTANCE=SimpleNamespace(EDITOR_EXECUTABLE='/fixture/editor')))))
            context.dependencies = stack.enter_context(mock.patch.object(render.static, '_render_dependencies',
                                                                         return_value={'engine': 'fixture'}))
            stack.enter_context(mock.patch.object(render.spear, 'configure_system'))
            context.instance = stack.enter_context(mock.patch.object(render.spear, 'Instance'))
            stack.enter_context(mock.patch.object(render.replay.flashlight_live, 'get_player_controller'))
            stack.enter_context(mock.patch.object(render.replay.flashlight_live,
                                                 'apply_live_runtime_render_config', return_value={}))
            stack.enter_context(mock.patch.object(render.replay.flashlight_live,
                                                 'scale_scene_light_intensities', return_value=[1, 0]))
            stack.enter_context(mock.patch.object(render, 'StereoCaptureSession', Session))
            stack.enter_context(mock.patch('inspect_stereo_sequence.audit_sequence', return_value={'verdict': 'pass'}))
            yield context

    def interrupt(self, context):
        context.fail_at = 10.
        with self.assertRaisesRegex(KeyboardInterrupt, 'fixture interruption'):
            render.run(context.args)
        root = Path(context.args.output_dir)
        manifest = json.loads((root/'manifest.json').read_text())
        self.assertEqual(manifest['status'], 'failed')
        self.assertEqual(len(manifest['frames']), 1)
        return root, manifest

    def test_capture_resume_reuses_verified_prefix_and_complete_resume_is_noop(self):
        with self.fixture() as context:
            root, before = self.interrupt(context)
            raw = root/before['frames'][0]['eyes']['left']['raw']['path']
            original = raw.read_bytes(), raw.stat().st_mtime_ns
            orphan = root/'frames/000001_left_renderer.npy'
            orphan.write_bytes(b'interrupted uncommitted write')
            context.args.resume = True
            render.run(context.args)
            self.assertEqual((raw.read_bytes(), raw.stat().st_mtime_ns), original)
            self.assertEqual(context.sessions[1].calls, [10., 20.])
            manifest = json.loads((root/'manifest.json').read_text())
            self.assertEqual(manifest['status'], 'complete')
            self.assertEqual([frame['index'] for frame in manifest['frames']], [0, 1, 2])
            self.assertEqual(len(manifest['capture_sessions']), 2)
            self.assertTrue(any(path.read_bytes() == b'interrupted uncommitted write'
                                for path in (root/'interrupted_artifacts').rglob('*.npy')))
            context.instance.reset_mock()
            render.run(context.args)
            context.instance.assert_not_called()

    def test_corrupt_saved_frame_fails_with_path_and_preserves_checkpoint(self):
        with self.fixture() as context:
            root, before = self.interrupt(context)
            raw = root/before['frames'][0]['eyes']['left']['raw']['path']
            raw.write_bytes(b'corrupt')
            checkpoint = (root/'manifest.json').read_bytes()
            context.args.resume = True
            context.instance.reset_mock()
            with self.assertRaisesRegex(ValueError, str(raw)):
                render.run(context.args)
            context.instance.assert_not_called()
            self.assertEqual((root/'manifest.json').read_bytes(), checkpoint)
            self.assertEqual(raw.read_bytes(), b'corrupt')

    def test_resume_rejects_route_bytes_settings_calibration_and_source_drift(self):
        for field in ('route', 'settings', 'calibration', 'source'):
            with self.subTest(field=field), self.fixture() as context:
                root, _before = self.interrupt(context)
                if field == 'route':
                    with Path(context.args.path_file).open('a') as stream:
                        stream.write('\n')
                elif field == 'settings':
                    context.args.exposure_us = 8000
                elif field == 'calibration':
                    context.calibration['source_sha256'] = 'changed'
                else:
                    context.dependencies.return_value = {'engine': 'changed'}
                context.args.resume = True
                context.instance.reset_mock()
                with self.assertRaisesRegex(ValueError, 'identity mismatch'):
                    render.run(context.args)
                context.instance.assert_not_called()

    def test_export_interruption_resumes_without_unreal_and_preserves_partial_bag(self):
        with self.fixture() as context:
            with mock.patch.object(render, 'write_video', side_effect=RuntimeError('encode interrupted')):
                with self.assertRaisesRegex(RuntimeError, 'encode interrupted'):
                    render.run(context.args)
            root = Path(context.args.output_dir)
            self.assertTrue((root/'bag/metadata.yaml').is_file())
            saved = (root/'frames/000000_left_raw.npy').read_bytes()
            context.instance.reset_mock()
            context.args.resume = True
            render.run(context.args)
            context.instance.assert_not_called()
            self.assertEqual((root/'frames/000000_left_raw.npy').read_bytes(), saved)
            self.assertTrue(list((root/'interrupted_artifacts').rglob('metadata.yaml')))
            self.assertEqual(json.loads((root/'manifest.json').read_text())['export']['state'], 'complete')

    def test_manual_export_recovery_uses_shared_verified_frame_path(self):
        with self.fixture() as context:
            with mock.patch.object(render, 'write_video', side_effect=RuntimeError('encode interrupted')):
                with self.assertRaisesRegex(RuntimeError, 'encode interrupted'):
                    render.run(context.args)
            root = Path(context.args.output_dir)
            context.instance.reset_mock()
            finalizer.finalize(root)
            context.instance.assert_not_called()
            self.assertTrue((root/'interrupted_manifest.json').is_file())
            self.assertFalse(json.loads((root/'manifest.json').read_text())['finalization_recovery']['rendering_repeated'])

    def test_completed_export_corruption_is_not_silently_rebuilt(self):
        with self.fixture() as context:
            root = render.run(context.args)
            video = root/'stereo_preview.mp4'
            video.write_bytes(b'corrupt')
            context.args.resume = True
            with self.assertRaisesRegex(ValueError, str(video)):
                render.run(context.args)
            self.assertEqual(video.read_bytes(), b'corrupt')

    def test_runtime_identity_and_frozen_time_are_qualified_by_capture_session(self):
        frames = [dict(capture_session_id=key, runtime=dict(transaction_identity=1,
            world_times={eye: dict(actual=value) for eye in ('left', 'right')}))
            for key, value in (('first', 1.), ('resumed', 2.))]
        manifest = dict(capture_sessions=[dict(id='first'), dict(id='resumed')], frames=frames)
        self.assertEqual(inspector.verify_capture_sessions(manifest), 2)
        frames.append(frames[1].copy())
        with self.assertRaisesRegex(ValueError, 'Repeated capture transaction'):
            inspector.verify_capture_sessions(manifest)
        frames.pop()
        frames[1]['runtime']['world_times']['right']['actual'] = 2.1
        with self.assertRaisesRegex(ValueError, 'animation time advanced'):
            inspector.verify_capture_sessions(manifest)


if __name__ == '__main__':
    unittest.main()
