# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import dataclasses
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import numpy as np

from examples.flashlight import clid_sim_capture as capture
import clid_parent_checkpoint as parents
import clid_sensor_response as response
import sequence_sampling
import sewer_stereo_raw as stereo


class ClidParentCaptureTests(unittest.TestCase):
    def pose(self):
        return {'location': {'x': 0, 'y': 0, 'z': 100},
                'rotation': {'pitch': 0, 'yaw': 0, 'roll': 0}}

    def spec(self, full=False):
        return capture.dataset.DatasetSpec(
            width=4, height=4,
            exposures_us=(250,1000,4000,16667,66667) if full else (1000,4000),
            light_levels_percent=tuple(range(0,101,10)) if full else (0,50),
            gains_db=(0.,6.,12.,18.) if full else (0.,12.),
            integration_samples=8, render_scale=2)

    def mean(self, session, pose, power, samples):
        image = ((np.arange(48).reshape(4,4,3) + 1)/48.0 + power/100.0).astype('<f2')
        linear = {'left': image, 'right': (image + np.float16(0.125)).astype('<f2')}
        record = {
            'location': pose['id'], 'power_percent': power, 'transaction_identity': 1000 + power,
            'rig_pose': self.pose(), 'actual_eye_transforms': {'left': self.pose(), 'right': self.pose()},
            'actual_light_transform': self.pose(), 'effective_projection': {'left': 'fixed', 'right': 'fixed'},
            'world_times': { eye: {'state':'verified', 'actual':1.25} for eye in ('left','right') },
            'actual_intensity_cd': power*34.0, 'actual_intensity_units': 'candela',
        }
        sampling = {'contract':'spear.sequence_fixed_pose_mean.v1', 'samples':samples,
                    'records':[ dict(record) for _ in range(samples) ],
                    'constituent_array_sha256':[], 'constituents_retained':False}
        return linear, record, linear, sampling

    def run_capture(self, writer, policy=None, session=None, temporal_qa=False):
        return capture._capture_one_scene(
            object() if session is None else session, writer, capture.dataset.EnvironmentSpec.from_id('sewer'),
            'pilot-000001', self.pose(), policy or capture.CapturePolicy(),
            pose_source='automatic_scene_discovery', provenance={'candidate_id':'candidate-1'},temporal_qa=temporal_qa)

    def pending(self, root):
        return Path(root)/'sewer'/'.pilot-000001.in_progress'

    def interrupt_after_first_eye(self, writer):
        original = capture.dataset.SceneWriter.write_array
        calls = []
        def interrupted(scene, **kwargs):
            result = original(scene, **kwargs)
            calls.append(kwargs)
            if len(calls) == 1:
                raise RuntimeError('test interruption after committed left eye')
            return result
        with mock.patch.object(sequence_sampling, 'capture_mean', side_effect=self.mean), \
                mock.patch.object(capture.dataset.SceneWriter, 'write_array', interrupted):
            with self.assertRaisesRegex(RuntimeError, 'test interruption'):
                self.run_capture(writer)

    def test_gain_response_preserves_legacy_reference_pixels_and_is_not_relabeling(self):
        image = (np.arange(48).reshape(4,4,3)/19.0).astype('<f2')
        with mock.patch.multiple(stereo, WIDTH=4, HEIGHT=4):
            expected = stereo.rggb_from_linear(image.astype(np.float32), 4000)
        np.testing.assert_array_equal(response.rggb_from_linear(image, 4000), expected)
        np.testing.assert_array_equal(response.rggb_from_linear(image, 4000, 12), expected)
        first = response.rggb_from_linear(image, 4000, 0)
        last = response.rggb_from_linear(image, 4000, 18)
        self.assertFalse(np.array_equal(first, last))
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            response.rggb_from_linear(image, 4000, 9)
        self.assertFalse(response.response_model(True)['physically_calibrated'])

    def test_full_real_grid_has_440_derived_arrays_and_22_exact_parents(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory, spec=self.spec(full=True))
            with mock.patch.object(sequence_sampling, 'capture_mean', side_effect=self.mean) as rendered:
                final = self.run_capture(writer)
            record = json.loads((final/'scene.json').read_text())
            self.assertEqual(rendered.call_count, 11)
            self.assertEqual(len(record['captures']), 440)
            self.assertEqual(len(list((final/'linear_parents').glob('P*/*.npy'))), 22)
            self.assertEqual(parents.audit_parent_checkpoints(final, record, writer.spec), [])
            self.assertEqual(capture.dataset.audit_scene(final, writer.spec, strict=True)['array_count'], 440)
            self.assertEqual(record['sweep_quality']['array_count'], 440)
            self.assertIn('review_pending', record['sweep_quality']['assessment_status'])
            same_power = [ row for row in record['captures'] if row['power_percent'] == 50 and row['exposure_us'] == 4000 and row['eye'] == 'left' ]
            self.assertEqual(len({ row['sha256'] for row in same_power }), 4)
            identity = record['parent_checkpoint_identity']
            store = parents.ParentCheckpoint(final, identity, 4, 4)
            linear, runtime, sampling, checkpoint = store.load(50)
            expected = self.mean(None, {'id':'pilot-000001'}, 50, 8)[0]
            np.testing.assert_array_equal(linear['left'], expected['left'])
            self.assertEqual(linear['left'].dtype, np.dtype('<f2'))

    def test_mid_pair_resume_uses_saved_parent_and_preserves_first_eye(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory, spec=self.spec())
            self.interrupt_after_first_eye(writer)
            pending = self.pending(directory)
            before = json.loads((pending/'scene.json').read_text())
            first = pending/before['captures'][0]['path']
            content, modified = first.read_bytes(), first.stat().st_mtime_ns
            with mock.patch.object(sequence_sampling, 'capture_mean', side_effect=self.mean) as rendered:
                final = self.run_capture(writer)
            self.assertEqual([ call.args[2] for call in rendered.call_args_list ], [50])
            final_first = final/before['captures'][0]['path']
            self.assertEqual(final_first.read_bytes(), content)
            self.assertEqual(final_first.stat().st_mtime_ns, modified)
            self.assertEqual(capture.dataset.audit_scene(final, writer.spec, strict=True)['array_count'], 16)

    def test_unindexed_array_recovers_from_saved_parent_without_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory, spec=self.spec())
            original = capture.dataset._atomic_json
            failed = []
            def interrupt(path, value):
                if str(path).endswith('.npy.json') and not failed:
                    failed.append(str(path))
                    raise RuntimeError('test interruption before sidecar commit')
                return original(path, value)
            with mock.patch.object(sequence_sampling, 'capture_mean', side_effect=self.mean), \
                    mock.patch.object(capture.dataset, '_atomic_json', side_effect=interrupt):
                with self.assertRaisesRegex(RuntimeError, 'test interruption'):
                    self.run_capture(writer)
            raw = Path(failed[0][:-5])
            before, modified = raw.read_bytes(), raw.stat().st_mtime_ns
            with mock.patch.object(sequence_sampling, 'capture_mean', side_effect=self.mean) as rendered:
                final = self.run_capture(writer)
            self.assertEqual([ call.args[2] for call in rendered.call_args_list ], [50])
            recovered = final/raw.relative_to(self.pending(directory))
            self.assertEqual(recovered.read_bytes(), before)
            self.assertEqual(recovered.stat().st_mtime_ns, modified)

    def test_corrupt_parent_is_preserved_and_rejected_before_render(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory, spec=self.spec())
            self.interrupt_after_first_eye(writer)
            parent = self.pending(directory)/'linear_parents/P0.00/left.npy'
            parent.write_bytes(b'damaged-parent')
            with mock.patch.object(sequence_sampling, 'capture_mean') as rendered:
                with self.assertRaisesRegex(parents.ParentCheckpointError, 'checksum'):
                    self.run_capture(writer)
            rendered.assert_not_called()
            self.assertEqual(parent.read_bytes(), b'damaged-parent')

    def test_changed_recipe_cannot_reuse_saved_parents(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory, spec=self.spec())
            self.interrupt_after_first_eye(writer)
            changed = dataclasses.replace(capture.CapturePolicy(), scene_light_scale=0.25)
            with mock.patch.object(sequence_sampling, 'capture_mean') as rendered:
                with self.assertRaisesRegex(parents.ParentCheckpointError, 'identity'):
                    self.run_capture(writer, changed)
            rendered.assert_not_called()

    def test_world_time_change_between_powers_is_not_mixed_into_scene(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory, spec=self.spec())
            def drift(session, pose, power, samples):
                result = self.mean(session, pose, power, samples)
                if power == 50:
                    result[1]['world_times']['left']['actual'] = 1.5
                return result
            with mock.patch.object(sequence_sampling, 'capture_mean', side_effect=drift):
                with self.assertRaisesRegex(ValueError, 'world time'):
                    self.run_capture(writer)
            self.assertFalse((self.pending(directory)/'linear_parents/P0.50').exists())

    def test_parent_reference_tampering_fails_independent_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory, spec=self.spec())
            with mock.patch.object(sequence_sampling, 'capture_mean', side_effect=self.mean):
                final = self.run_capture(writer)
            record = json.loads((final/'scene.json').read_text())
            path = final/record['captures'][0]['sidecar']
            side = json.loads(path.read_text())
            side['metadata']['parent_checkpoint']['sha256'] = '0'*64
            path.write_text(json.dumps(side))
            with self.assertRaisesRegex(capture.dataset.DatasetValidationError, 'parent'):
                capture.dataset.audit_scene(final, writer.spec, strict=True)

    def test_atomic_parent_failure_never_publishes_partial_stereo_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            store = parents.ParentCheckpoint(directory, {'gain_response_model':{}}, 4, 4)
            linear, record, mean, sampling = self.mean(None, {'id':'x'}, 0, 8)
            original = np.save
            count = []
            def failed(handle, value, **kwargs):
                count.append(1)
                if len(count) == 2:
                    raise OSError('test write failure')
                return original(handle, value, **kwargs)
            with mock.patch.object(np, 'save', side_effect=failed):
                with self.assertRaisesRegex(OSError, 'test write failure'):
                    store.commit(0, linear, record, sampling)
            self.assertIsNone(store.load(0))
            self.assertEqual(list((Path(directory)/'linear_parents').iterdir()), [])

    def temporal_session_and_mean(self, drift=0.125, change_world_time=False):
        calls = []
        def mean(session, pose, power, samples):
            result = self.mean(session,pose,power,samples)
            image = (np.arange(48).reshape(4,4,3)/16.0 + 0.25 + power/100.0).astype('<f2')
            linear = {'left':image,'right':(image + np.float16(0.125)).astype('<f2')}
            if power == 0 and 0 in calls:
                linear = { eye:(array + np.float16(drift)).astype('<f2') for eye,array in linear.items() }
                if change_world_time:
                    result[1]['world_times']['left']['actual'] = 1.5
            calls.append(power)
            return linear,result[1],linear,result[3]
        session = mock.Mock()
        def settle(pose, power):
            result = self.mean(None,pose,power,8)
            return result[0],result[1],result[2]
        session.capture.side_effect = settle
        return session,mean

    def test_temporal_probe_retains_extra_parents_and_reports_nonzero_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory,spec=self.spec())
            session,mean = self.temporal_session_and_mean()
            with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean):
                final = self.run_capture(writer,session=session,temporal_qa=True)
            record = json.loads((final/'scene.json').read_text())
            self.assertEqual(len(record['captures']),16)
            self.assertEqual(len(list((final/'linear_parents').glob('P*/*.npy'))),4)
            self.assertEqual(len(list((final/'qa/end_off').glob('*.npy'))),2)
            self.assertEqual(session.capture.call_count,5)
            drift = record['temporal_qa']['drift']['eyes']['left']
            self.assertEqual(drift['absolute_drift_dn_q99'],512.0)
            self.assertEqual(drift['rms_drift_dn'],512.0)
            self.assertIn('diagnostic_pending',record['temporal_qa']['assessment_status'])
            self.assertEqual(parents.audit_parent_checkpoints(final,record,writer.spec),[])

    def test_temporal_probe_rejects_changed_frozen_world_state(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory,spec=self.spec())
            session,mean = self.temporal_session_and_mean(change_world_time=True)
            with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean):
                with self.assertRaisesRegex(ValueError,'world time'):
                    self.run_capture(writer,session=session,temporal_qa=True)
            self.assertFalse((self.pending(directory)/'qa/end_off').exists())

    def test_unclipped_temporal_drift_is_not_hidden_by_uint16_saturation(self):
        start = { eye:np.full((4,4,3),20,dtype='<f2') for eye in ('left','right') }
        end = { eye:(array + np.float16(0.125)).astype('<f2') for eye,array in start.items() }
        drift = parents.temporal_drift(start,end)['eyes']['left']
        self.assertEqual(drift['absolute_drift_dn_q99'],512.0)
        self.assertEqual(drift['quantized_absolute_drift_dn_q50_q95_q99'],[0.,0.,0.])
        self.assertEqual(drift['start_quantizer_ceiling_fraction'],1.0)

    def test_temporal_qa_corruption_is_detected_by_independent_scene_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory,spec=self.spec())
            session,mean = self.temporal_session_and_mean()
            with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean):
                final = self.run_capture(writer,session=session,temporal_qa=True)
            damaged = final/'qa/end_off/left.npy'
            damaged.write_bytes(b'damaged QA parent')
            with self.assertRaisesRegex(capture.dataset.DatasetValidationError,'checksum'):
                capture.dataset.audit_scene(final,writer.spec,strict=True)
            self.assertEqual(damaged.read_bytes(),b'damaged QA parent')

    def test_committed_temporal_qa_is_reused_on_resume_without_new_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory,spec=self.spec())
            session,mean = self.temporal_session_and_mean()
            with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean), \
                    mock.patch.object(capture.dataset.SceneWriter,'complete',side_effect=RuntimeError('test stop after QA commit')):
                with self.assertRaisesRegex(RuntimeError,'after QA commit'):
                    self.run_capture(writer,session=session,temporal_qa=True)
            checkpoint = self.pending(directory)/'qa/end_off/parent.json'
            content,modified = checkpoint.read_bytes(),checkpoint.stat().st_mtime_ns
            session = mock.Mock()
            with mock.patch.object(sequence_sampling,'capture_mean') as rendered:
                final = self.run_capture(writer,session=session,temporal_qa=True)
            rendered.assert_not_called()
            session.capture.assert_not_called()
            self.assertEqual((final/'qa/end_off/parent.json').read_bytes(),content)
            self.assertEqual((final/'qa/end_off/parent.json').stat().st_mtime_ns,modified)

    def test_failed_temporal_parent_staging_is_preserved_and_retry_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            identity = {'gain_response_model':{},'parent_role':'end_beacon_off_probe'}
            store = parents.ParentCheckpoint(directory,identity,4,4,relative_directory='qa/end_off',
                                              preserve_failed_staging=True)
            linear,record,mean,sampling = self.mean(None,{'id':'x'},0,8)
            original = np.save
            count = []
            def failed(handle, value, **kwargs):
                count.append(1)
                if len(count) == 2:
                    raise OSError('test QA write failure')
                return original(handle,value,**kwargs)
            with mock.patch.object(np,'save',side_effect=failed):
                with self.assertRaisesRegex(OSError,'QA write failure'):
                    store.commit(0,linear,record,sampling)
            pending = list((Path(directory)/'qa').glob('.end_off.pending-*'))
            self.assertEqual(len(pending),1)
            self.assertTrue((pending[0]/'left.npy').is_file())
            self.assertIsNone(store.load(0))
            store.commit(0,linear,record,sampling)
            self.assertTrue((Path(directory)/'qa/end_off/right.npy').is_file())
            self.assertTrue((pending[0]/'left.npy').is_file())


if __name__ == '__main__':
    unittest.main()
