from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'python'),str(ROOT/'examples/flashlight')]
import integrated_stereo_capture as integration


def record(index):
    result = {key:{} for key in ('rig_pose','actual_eye_transforms','actual_light_transform',
        'actual_light_properties','effective_projection')}
    result.update(location='scene',power_percent=0,actual_intensity_cd=0,
        actual_intensity_units='Candela',actual_inner_half_angle_degrees=26,
        actual_outer_half_angle_degrees=30,transaction_identity=index,
        engine_frame_identities=dict(left=index,right=index),
        world_times={e:dict(state='verified',actual=0.) for e in ('left','right')})
    return result


class IntegratedCaptureTests(unittest.TestCase):
    def session(self, duplicate=False):
        x,y=np.meshgrid(np.arange(4,dtype=np.float32),np.arange(4,dtype=np.float32))
        warp=dict(width=4,height=4,map_x=x,map_y=y,overscan=1.12,map_sha256='test-warp')
        counter=iter(range(1,10))
        def capture(location,power):
            i=next(counter)
            value=1. if i == 1 else 3.
            return ({e:np.full((4,4,3),value,dtype=np.float32) for e in ('left','right')},
                record(1 if duplicate else i),
                {e:np.full((4,4,4),value,dtype='<f2') for e in ('left','right')})
        return types.SimpleNamespace(capture=capture,warps={e:warp for e in ('left','right')})

    def test_native_constituents_recompute_mean_and_last_original_is_not_mean(self):
        with tempfile.TemporaryDirectory() as directory:
            session=self.session()
            sampler=integration.IntegratedStereoCapture(session,directory,2)
            means,r,original=sampler.capture({},0)
            np.testing.assert_array_equal(means['left'],2.)
            np.testing.assert_array_equal(original['left'],3.)
            with mock.patch.object(integration, 'load_verified_npy', wraps=integration.load_verified_npy) as loader:
                derived=integration.audit_block(directory,r['sample_integration'],'left',session.warps['left'],r)
                self.assertEqual(loader.call_count, 2)
            np.testing.assert_array_equal(derived,means['left'])
            with self.assertRaisesRegex(ValueError, 'blocks overlap'):
                integration.require_disjoint_blocks(directory, [r['sample_integration']] * 3)
            path=Path(directory)/'integration_inputs/block_000000/0000_left_rgba.npy'
            np.testing.assert_array_equal(np.load(path),1.)
            path.write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'sample hash'):
                integration.audit_block(directory,r['sample_integration'],'left',session.warps['left'],r)

    def test_reused_readback_fails_with_durable_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            sampler=integration.IntegratedStereoCapture(self.session(duplicate=True),directory,2)
            with self.assertRaisesRegex(ValueError,'reused a transaction'):
                sampler.capture({},0)
            m=integration.json.loads((Path(directory)/'integration_inputs/block_000000/manifest.json').read_text())
            self.assertEqual(m['status'],'failed')
            self.assertEqual(len(m['samples']),2)

    def test_integrated_exposure_export_and_gate_recompute(self):
        stereo = integration.stereo
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(stereo, 'WIDTH', 4), mock.patch.object(stereo, 'HEIGHT', 4):
            root = Path(directory)
            session = self.session()
            means, runtime, original = integration.IntegratedStereoCapture(session, root, 2).capture({}, 0)
            provenance = dict(runtime, eye='left', dataset_name='test_scene')
            parent = stereo.export_parent(root, 'test', 'scene', 0, 'left', means['left'],
                provenance, original['left'], session.warps['left'])
            self.assertEqual(stereo.audit_parent_record(root, parent, session.warps['left'])['raw_checked'], 5)
            with self.assertRaisesRegex(ValueError, 'requires its calibrated warp'):
                stereo.audit_parent_record(root, parent)
            files = dict(renderer_original=parent['renderer_original'],
                renderer_original_sha256=parent['renderer_original_sha256'],
                warped=parent['parent'], warped_sha256=parent['parent_sha256'],
                sample_integration=runtime['sample_integration'], runtime_record=runtime)
            stereo._audit_gate_artifacts(root, {'0': {'left': files}}, session.warps)
            # A self-consistent changed parent hash cannot bypass derivation.
            np.save(root / files['warped'], np.zeros((4, 4, 3), dtype='<f2'))
            files['warped_sha256'] = stereo.sha256_file(root / files['warped'])
            with self.assertRaisesRegex(ValueError, 'do not derive'):
                stereo._audit_gate_artifacts(root, {'0': {'left': files}}, session.warps)

    def test_movement_and_clock_changes_rejected(self):
        records=[record(1),record(2)]
        records[1]['world_times']['right']['actual']=1.
        with self.assertRaisesRegex(ValueError,'advanced world time'):
            integration.require_same_state(records)
        records=[record(1),record(2)]
        records[1]['actual_intensity_cd']=3400
        with self.assertRaisesRegex(ValueError,'lighting changed'):
            integration.require_same_state(records)


if __name__ == '__main__':
    unittest.main()
