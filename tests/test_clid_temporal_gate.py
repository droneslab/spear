# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_parent_checkpoint as parents
import clid_sensor_response as response
import clid_sim_dataset as dataset
import clid_temporal_gate as gate


class TemporalGateTests(unittest.TestCase):
    def make_scene(self, root, start_codes=0., end_codes=0., right_end_codes=None, size=8):
        spec = dataset.DatasetSpec(width=size,height=size,exposures_us=(4000,),light_levels_percent=(0,100),
                                   gains_db=(12.,),integration_samples=8,render_scale=2)
        pose = {'location':{'x':0.,'y':0.,'z':100.},'rotation':{'pitch':0.,'yaw':0.,'roll':0.}}
        model = response.response_model(True)
        identity = {'scene_id':'fixture','environment_id':'sewer','map_path':'/Game/Test',
                    'pose_sha256':dataset.pose_sha256(pose),'schedule':spec.to_json(),
                    'gain_response_model':model,'temporal_qa':parents.temporal_protocol(8)}
        def rgb(codes):
            source = np.broadcast_to(np.asarray(codes,dtype=np.float32),(size,size))
            return np.repeat((source/4096.0)[:,:,np.newaxis],3,axis=2).astype('<f2')
        start_pixels = {eye:rgb(start_codes) for eye in ('left','right')}
        end_pixels = {'left':rgb(end_codes),'right':rgb(end_codes if right_end_codes is None else right_end_codes)}
        def runtime(transaction):
            return {'location':'fixture','power_percent':0,'actual_intensity_cd':0.,'actual_intensity_units':'candela',
                    'transaction_identity':transaction,'rig_pose':pose,'actual_eye_transforms':{'left':pose,'right':pose},
                    'actual_light_transform':pose,'effective_projection':{'left':'fixed','right':'fixed'},
                    'world_times':{eye:{'state':'verified','actual':1.25} for eye in ('left','right')}}
        first,second = runtime(1),runtime(2)
        sampling = {'contract':'spear.sequence_fixed_pose_mean.v1','samples':8,
                    'records':[dict(first) for _ in range(8)]}
        start = parents.ParentCheckpoint(root,identity,size,size).commit(0,start_pixels,first,sampling)
        end_sampling = {'contract':'spear.sequence_fixed_pose_mean.v1','samples':8,
                        'records':[dict(second) for _ in range(8)],
                        'temporal_settle_records':[dict(second) for _ in range(5)],
                        'temporal_protocol':identity['temporal_qa']}
        end = parents.temporal_store(root,identity,spec).commit(0,end_pixels,second,end_sampling)
        record = dict(identity,state='complete',parent_checkpoint_contract=parents.CONTRACT,
                      parent_checkpoint_identity=identity,pose=pose,
                      temporal_qa={'protocol':identity['temporal_qa'],'start_checkpoint':start[3],
                                   'end_checkpoint':end[3],'drift':parents.temporal_drift(start_pixels,end_pixels)})
        path = root/'scene.json'
        path.write_text(json.dumps(record))
        return path,record

    def test_identical_dark_off_states_pass_and_are_read_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_scene(root,start_codes=4.,end_codes=4.)
            files = [path for path in root.rglob('*') if path.is_file()]
            before = {str(path):(path.read_bytes(),path.stat().st_mtime_ns) for path in files}
            result = gate.scene_temporal_gate(root)
            self.assertTrue(result['passed'])
            self.assertEqual(result['status'],gate.STATUS)
            self.assertEqual(result['errors'],[])
            self.assertEqual(result['per_eye']['left']['limits']['q50_dn'],8.)
            self.assertEqual(result['per_eye']['left']['source_off']['q50_dn'],4.)
            self.assertEqual(len(result['input_sha256']['source_parent_manifest']),64)
            after = {str(path):(path.read_bytes(),path.stat().st_mtime_ns) for path in files}
            self.assertEqual(before,after)

    def test_large_afterglow_fails_both_eyes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_scene(root,end_codes=200.)
            result = gate.scene_temporal_gate(root)
            self.assertFalse(result['passed'])
            self.assertEqual(result['errors'],[])
            self.assertFalse(result['per_eye']['left']['checks']['q50_dn'])
            self.assertFalse(result['per_eye']['right']['checks']['rms_dn'])

    def test_bright_ambient_relative_noise_passes_above_absolute_floors(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_scene(root,start_codes=10000.,end_codes=10100.)
            result = gate.scene_temporal_gate(root)
            self.assertTrue(result['passed'])
            eye = result['per_eye']['left']
            self.assertGreater(eye['absolute_drift']['rms_dn'],64.)
            self.assertGreater(eye['limits']['rms_dn'],eye['absolute_drift']['rms_dn'])
            self.assertGreater(eye['limits']['q50_dn'],8.)

    def test_one_bad_eye_fails_the_scene(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_scene(root,end_codes=0.,right_end_codes=200.)
            result = gate.scene_temporal_gate(root)
            self.assertFalse(result['passed'])
            self.assertTrue(result['per_eye']['left']['passed'])
            self.assertFalse(result['per_eye']['right']['passed'])

    def test_quantizer_saturation_cannot_hide_drift(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_scene(root,start_codes=70000.,end_codes=80000.)
            result = gate.scene_temporal_gate(root)
            self.assertFalse(result['passed'])
            self.assertGreater(result['per_eye']['left']['absolute_drift']['q50_dn'],9000.)

    def test_sparse_afterglow_is_caught_by_tail_and_rms(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            end = np.zeros((32,32),dtype=np.float32)
            end.ravel()[:12] = 1024.
            self.make_scene(root,end_codes=end,size=32)
            result = gate.scene_temporal_gate(root)
            self.assertFalse(result['passed'])
            checks = result['per_eye']['left']['checks']
            self.assertTrue(checks['q50_dn'])
            self.assertTrue(checks['q95_dn'])
            self.assertFalse(checks['q99_dn'])
            self.assertFalse(checks['rms_dn'])

    def test_missing_or_incomplete_qa_fails_closed(self):
        for failure in ('missing_summary','missing_protocol','incomplete_scene','missing_end_parent'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                path,record = self.make_scene(root)
                if failure == 'missing_summary':
                    del record['temporal_qa']
                elif failure == 'missing_protocol':
                    del record['parent_checkpoint_identity']['temporal_qa']
                elif failure == 'incomplete_scene':
                    record['state'] = 'in_progress'
                else:
                    shutil.rmtree(root/'qa/end_off')
                path.write_text(json.dumps(record))
                result = gate.scene_temporal_gate(root)
                self.assertFalse(result['passed'])
                self.assertTrue(result['errors'])

    def test_hash_corruption_is_preserved_and_rejected(self):
        for relative in ('linear_parents/P0.00/left.npy','qa/end_off/right.npy'):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                self.make_scene(root)
                parent = root/relative
                parent.write_bytes(b'corrupt-parent')
                result = gate.scene_temporal_gate(root)
                self.assertFalse(result['passed'])
                self.assertIn('checksum',' '.join(result['errors']).lower())
                self.assertEqual(parent.read_bytes(),b'corrupt-parent')

    def test_stored_statistics_and_scene_identity_are_verified(self):
        for failure in ('drift','scene_id','pose'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                path,record = self.make_scene(root,end_codes=20.)
                if failure == 'drift':
                    record['temporal_qa']['drift']['eyes']['left']['absolute_drift_dn_q50'] = 0.
                elif failure == 'scene_id':
                    record['scene_id'] = 'different-scene'
                else:
                    record['pose']['location']['z'] = 200.
                path.write_text(json.dumps(record))
                result = gate.scene_temporal_gate(root)
                self.assertFalse(result['passed'])
                self.assertTrue(result['errors'])

    def test_result_stays_stable_when_persisted_as_external_assessment(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path,record = self.make_scene(root,start_codes=4.,end_codes=4.)
            first = gate.scene_temporal_gate(root)
            self.assertTrue(first['passed'])
            (root/'qa/temporal_gate.json').write_text(json.dumps(first))
            self.assertEqual(first,gate.scene_temporal_gate(root))

    def test_invalid_config_and_malformed_scene_fail_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_scene(root)
            for config in ({'unknown':1},{'q50_absolute_dn':float('inf')},{'rms_relative':-1},{'q99_relative':2}):
                with self.subTest(config=config):
                    self.assertFalse(gate.scene_temporal_gate(root,config)['passed'])
            (root/'scene.json').write_text('{broken-json')
            self.assertFalse(gate.scene_temporal_gate(root)['passed'])


if __name__ == '__main__':
    unittest.main()
