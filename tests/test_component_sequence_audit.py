# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import copy
import collections
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import clid_parent_checkpoint as parents
import component_sequence_audit as auditor
from spear_component_sequence import CONTRACT,CALIBRATION
from stereo_sequence_io import trajectory_kinematics


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        folder = cls.root/'frames/000000'
        folder.mkdir(parents=True)
        pose = {'location':{'x':100,'y':200,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}}
        sample = {'index':0,'timestamp_ns':0,'pose':pose}
        route = {'contract':'spear.component_route.v1','duration_seconds':.1,'fps':10,'samples':[sample]}
        route['sha256'] = hashlib.sha256(parents.canonical_json(route).encode()).hexdigest()
        truth = trajectory_kinematics([pose],[0])[0]
        metadata = {'ground_truth':truth,'collision':{'accepted':True,'method':auditor.PROTOCOL,'coordinate_frame':'UE world centimetres','radius_cm':42,
                    'start_cm':[100,200,100],'end_cm':[100,200,100],'supported_camera_cm':[100,200,100],
                    'segment_checked':False,'support_probe':'central_ray'},
                    'geometry':{eye:{'depth_validation':{'accepted':True,'samples':[{'collision_depth_m':2,'rendered_depth_m':2} for i in range(3)]}} for eye in ('left','right')}}
        artifacts = {}
        for eye in ('left','right'):
            for name,array in [('components',{key:np.zeros((4,600,960),dtype=np.float32) for key in ('A','F','C1','C2')}),
                               ('reference',np.zeros((1200,1920),dtype=np.uint16)),('depth',np.full((1200,1920),2,dtype=np.float32)),
                               ('valid',np.ones((1200,1920),dtype=np.uint8)),('normals',np.tile(np.array([0,0,-1],dtype=np.float16),(1200,1920,1)))]:
                path = folder/(eye + '_' + name + ('.npz' if isinstance(array,dict) else '.npy'))
                if name in ('valid','normals'):
                    array[0,0] = 0
                if isinstance(array,dict):np.savez_compressed(path,**array)
                else:np.save(path,array)
                artifacts[eye + '_' + name] = {'path':str(path.relative_to(cls.root)),'sha256':parents.sha256_file(path)}
        path = folder/'metadata.json'
        path.write_text(parents.canonical_json(metadata))
        artifacts['metadata'] = {'path':str(path.relative_to(cls.root)),'sha256':parents.sha256_file(path)}
        extra = folder/'qa-extra.bin'
        extra.write_bytes(b'additional QA diagnostic bytes')
        artifacts['qa_extra'] = {'path':str(extra.relative_to(cls.root)),'sha256':parents.sha256_file(extra)}
        cls.manifest = {'contract':CONTRACT,'status':'complete','image_size':[1920,1200],'response':CALIBRATION,'native_sensor_raw':False,'synthetic':True,
                        'identity':{'route_sha256':route['sha256'],'recipe':{'collision_protocol':auditor.PROTOCOL}},
                        'route':route,'calibration':{'R_left_to_right':np.eye(3).tolist(),'T_left_to_right_m':[-.12,0,0]},
                        'frames':[dict(sample,artifacts=artifacts)]}
        cls.metadata = json.loads(parents.canonical_json(metadata))

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def setUp(self):
        self.value = copy.deepcopy(self.manifest)
        self.meta = copy.deepcopy(self.metadata)
        self.save()

    def save(self):
        path = self.root/'frames/000000/metadata.json'
        path.write_text(parents.canonical_json(self.meta))
        if self.value['frames']:
            self.value['frames'][0]['artifacts']['metadata']['sha256'] = parents.sha256_file(path)
        (self.root/'manifest.json').write_text(parents.canonical_json(self.value))

    def test_full_native_payload_and_arbitrary_short_route(self):
        report = auditor.audit(self.root)
        self.assertTrue(report['complete'])
        self.assertEqual(report['verified_frames'],1)
        self.assertEqual(report['collision_and_depth_verified_frames'],1)
        self.assertAlmostEqual(report['minimum_valid_normal_fraction'],1 - 1/(1200*1920))

    def test_accepted_depth_flag_cannot_hide_bad_ray_measurements(self):
        for eye in ('left','right'):
            for sample in self.meta['geometry'][eye]['depth_validation']['samples']:sample['rendered_depth_m'] = 10
        self.save()
        with self.assertRaisesRegex(ValueError,'recomputation'):auditor.audit(self.root)

    def test_pose_and_route_hash_binding(self):
        self.value['frames'][0]['pose'] = copy.deepcopy(self.value['frames'][0]['pose'])
        self.value['frames'][0]['pose']['location']['x'] += 1
        self.save()
        with self.assertRaisesRegex(ValueError,'bind the route'):auditor.audit(self.root)
        self.setUp()
        self.value['route']['duration_seconds'] = 1
        self.save()
        with self.assertRaisesRegex(ValueError,'checksum'):auditor.audit(self.root)

    def test_collision_radius_and_segment_binding(self):
        self.meta['collision']['radius_cm'] = 30
        self.save()
        with self.assertRaisesRegex(ValueError,'clearance'):auditor.audit(self.root)
        self.setUp()
        self.meta['collision']['start_cm'][0] += 100
        self.save()
        with self.assertRaisesRegex(ValueError,'route segment'):auditor.audit(self.root)

    def test_ros_units_are_recomputed(self):
        self.meta['ground_truth']['position'][1] *= -1
        self.save()
        with self.assertRaisesRegex(ValueError,'handedness'):auditor.audit(self.root)

    def test_corruption_detected_before_loading_arrays(self):
        path = self.root/'frames/000000/left_reference.npy'
        size = path.stat().st_size
        with path.open('ab') as stream:stream.write(b'corruption')
        try:
            with self.assertRaisesRegex(ValueError,'checksum'):auditor.audit(self.root)
        finally:
            with path.open('r+b') as stream:stream.truncate(size)

    def test_partial_has_explicit_incomplete_result(self):
        self.value['status'] = 'paused'
        self.value['frames'] = []
        self.save()
        report = auditor.audit(self.root)
        self.assertFalse(report['complete'])
        self.assertEqual(report['verified_frames'],0)

    def test_native_required_and_extra_artifacts_are_read_once(self):
        paths = {self.root/entry['path'] for entry in self.value['frames'][0]['artifacts'].values()}
        counts = collections.Counter()
        original = Path.open
        def opened(path, *args, **kwargs):
            if path in paths:
                counts[path] += 1
            return original(path,*args,**kwargs)
        with mock.patch.object(Path,'open',new=opened):
            report = auditor.audit(self.root)
        self.assertTrue(report['complete'])
        self.assertEqual(set(counts),paths)
        self.assertTrue(all(count == 1 for count in counts.values()))
        buffers = auditor.verified_buffers(self.root,self.value['frames'][0],{'metadata'})
        self.assertEqual(set(buffers),{'metadata'})

    def test_malformed_payload_rejected_from_verified_bytes(self):
        frame = self.value['frames'][0]
        entry = frame['artifacts']['left_components']
        path = self.root/entry['path']
        original = path.read_bytes()
        path.write_bytes(b'malformed array with a correct artifact digest')
        entry['sha256'] = parents.sha256_file(path)
        self.save()
        try:
            with self.assertRaises(ValueError):auditor.audit(self.root)
        finally:
            path.write_bytes(original)

    def test_legacy_recipe_keeps_basic_artifact_audit(self):
        self.value['identity']['recipe'].pop('collision_protocol')
        self.save()
        report = auditor.audit(self.root)
        self.assertTrue(report['complete'])
        self.assertEqual(report['collision_and_depth_verified_frames'],0)
        self.assertIn('legacy',report['scope'])


if __name__ == '__main__':
    unittest.main()
