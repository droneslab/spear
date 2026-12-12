# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_parent_checkpoint as parents
import clid_scene_verification as verification
import clid_scene_integrity as integrity
import clid_scene_publication as publication
import clid_sensor_response as response
import clid_sim_capture as capture
import clid_sim_dataset as dataset
import sequence_sampling


def write(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,sort_keys=True,indent=2) + '\n')


class SceneDerivativeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.spec = dataset.DatasetSpec(width=4,height=4,exposures_us=(250,1000,4000,16667,66667),
            light_levels_percent=tuple(range(0,101,10)),gains_db=(0.,6.,12.,18.),integration_samples=8,render_scale=2)
        self.writer = dataset.DatasetWriter(self.root/'dataset',spec=self.spec)
        pose = {'location':{'x':0,'y':0,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}}
        def mean(session, location, power, samples):
            image = ((np.arange(48).reshape(4,4,3) - 3)/19.0 + power/100.0).astype('<f2')
            linear = {'left':image,'right':(image + np.float16(0.125)).astype('<f2')}
            record = {'location':location['id'],'power_percent':power,'transaction_identity':1000 + power,
                      'rig_pose':pose,'actual_eye_transforms':{'left':pose,'right':pose},
                      'actual_light_transform':pose,'effective_projection':{'left':'fixed','right':'fixed'},
                      'world_times':{eye:{'state':'verified','actual':1.25} for eye in ('left','right')},
                      'actual_intensity_cd':power*34.0,'actual_intensity_units':'candela'}
            sampling = {'contract':'spear.sequence_fixed_pose_mean.v1','samples':samples,
                        'records':[dict(record) for unused in range(samples)],
                        'constituent_array_sha256':[],'constituents_retained':False}
            return linear,record,linear,sampling
        with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean):
            self.scene = capture._capture_one_scene(object(),self.writer,dataset.EnvironmentSpec.from_id('sewer'),
                'fixture',pose,capture.CapturePolicy(),pose_source='automatic_scene_discovery',provenance={'candidate_id':'fixture'})
        self.receipt = self.root/'derivative-receipts/sewer__fixture.json'

    def tearDown(self):
        self.temporary.cleanup()

    def prove(self, force=False):
        return verification.verify_scene_derivatives(self.scene,self.receipt,force)

    def record(self):
        return json.loads((self.scene/'scene.json').read_text())

    def sampled_capture(self):
        return next(row for row in self.record()['captures'] if row['power_percent'] == 50
                    and row['exposure_us'] == 250 and row['gain_db'] == 0 and row['eye'] == 'left')

    def test_all24_independent_derivatives_and_metadata_joins_pass(self):
        with mock.patch.object(response,'rggb_from_linear',side_effect=AssertionError('Do not call producer encoder')):
            result = self.prove()
        self.assertTrue(result['passed'],result['errors'])
        self.assertEqual((result['check_count'],result['exact_count']),(24,24))
        self.assertEqual(len(result['input_fingerprints']),58)
        self.assertEqual(set(result['input_fingerprints']),set(result['input_sha256']))
        self.assertEqual({(row['power_percent'],row['exposure_us'],row['gain_db'],row['eye'])
                          for row in result['samples']},verification.COORDINATES)

    def test_unchanged_cache_never_loads_pixels_and_hardlink_creation_does_not_invalidate_it(self):
        first = self.prove()
        capture_row = self.sampled_capture()
        os.link(self.scene/capture_row['path'],self.root/'another-immutable-view.npy')
        with mock.patch.object(np,'load',side_effect=AssertionError('Cached proof must not load pixels')):
            second = self.prove()
            checked = verification.validate_scene_derivative_receipt(self.scene,first)
        self.assertTrue(second['cache_reused'])
        self.assertTrue(checked['cache_reused'])
        self.assertEqual(first['receipt_identity_sha256'],second['receipt_identity_sha256'])

    def test_force_and_changed_inode_or_mtime_require_a_fresh_proof(self):
        first = self.prove()
        self.assertFalse(self.prove(force=True)['cache_reused'])
        path = self.scene/self.sampled_capture()['path']
        before = path.stat()
        os.utime(path,ns=(before.st_atime_ns,before.st_mtime_ns + 1000000))
        touched = self.prove()
        self.assertTrue(touched['passed'])
        self.assertFalse(touched['cache_reused'])
        changed = path.with_name('replacement.npy')
        changed.write_bytes(path.read_bytes())
        os.utime(changed,ns=(before.st_atime_ns,path.stat().st_mtime_ns))
        changed.replace(path)
        replaced = self.prove()
        self.assertTrue(replaced['passed'])
        self.assertFalse(replaced['cache_reused'])
        self.assertNotEqual(first['input_fingerprints'],replaced['input_fingerprints'])

    def test_metadata_consistent_wrong_pixels_are_rejected_by_independent_formula(self):
        self.prove()
        record = self.record()
        row = next(item for item in record['captures'] if item == self.sampled_capture())
        path = self.scene/row['path']
        array = np.load(path,allow_pickle=False)
        array[0,0] = np.uint16(int(array[0,0]) + 1)
        np.save(path,array,allow_pickle=False)
        payload = path.read_bytes()
        row['sha256'] = hashlib.sha256(payload).hexdigest()
        side_path = self.scene/row['sidecar']
        side = json.loads(side_path.read_text());side['sha256'] = row['sha256']
        write(side_path,side);write(self.scene/'scene.json',record)
        result = self.prove()
        self.assertFalse(result['passed'])
        self.assertEqual(result['check_count'],24)
        self.assertEqual(result['exact_count'],23)
        self.assertTrue(any('independent declared response' in error for error in result['errors']))

    def test_sidecar_transaction_and_parent_reference_are_not_only_pixel_hashes(self):
        self.prove()
        row = self.sampled_capture();path = self.scene/row['sidecar'];before = path.read_bytes()
        for field in ('transaction','parent','gain'):
            with self.subTest(field=field):
                side = json.loads(before)
                if field == 'transaction':side['transaction_identity'] += 1
                elif field == 'parent':side['metadata']['parent_checkpoint']['eye_parent_sha256'] = 'a'*64
                else:side['gain_db'] = 18
                write(path,side)
                result = self.prove()
                self.assertFalse(result['passed'])
                path.write_bytes(before)

    def test_corrupt_parent_and_incomplete_or_forged_receipt_fail_closed(self):
        first = self.prove()
        malformed = copy.deepcopy(first)
        del malformed['input_fingerprints']['scene.json']
        with self.assertRaises(verification.VerificationError):
            verification.validate_scene_derivative_receipt(self.scene,malformed)
        malformed = copy.deepcopy(first);malformed['implementation_sha256'] = '0'*64
        write(self.receipt,malformed)
        self.assertFalse(self.prove()['cache_reused'])
        path = self.scene/'linear_parents/P0.50/left.npy'
        payload = bytearray(path.read_bytes());payload[-1] ^= 1;path.write_bytes(payload)
        failed = self.prove()
        self.assertFalse(failed['passed'])
        self.assertTrue(any('Parent checksum differs' in error for error in failed['errors']))

    def test_changed_verification_implementation_cannot_claim_cached_success(self):
        self.prove()
        changed = dict(verification.LOADED_IMPLEMENTATION_SOURCES)
        changed['clid_scene_verification.py'] = 'a'*64
        with mock.patch.object(verification,'_source_hashes',return_value=changed):
            with self.assertRaisesRegex(verification.VerificationError,'changed after import'):
                self.prove()

    def test_receipts_cannot_mutate_scene_and_symlink_or_model_changes_fail(self):
        with self.assertRaises(verification.VerificationError):
            verification.verify_scene_derivatives(self.scene,self.scene/'proof.json')
        row = self.sampled_capture();path = self.scene/row['sidecar'];saved = path.read_bytes()
        other = self.root/'metadata.json';other.write_bytes(saved);path.unlink();path.symlink_to(other)
        self.assertFalse(self.prove()['passed'])
        path.unlink();path.write_bytes(saved)
        record = self.record();record['gain_response_model']['codes_per_linear_at_reference'] = 8192
        write(self.scene/'scene.json',record)
        self.assertFalse(self.prove()['passed'])

    def test_published_hardlinks_and_independent_metadata_are_checked_without_pixel_reads(self):
        proof = integrity.audit_scene_cached(self.scene,self.spec,receipt_path=self.root/'native-proof.json')
        publisher = publication.ScenePublication(self.writer.root,self.root/'publication')
        entry = self.writer.manifest['scenes'][0]
        prepared = publisher.publish(entry,proof)
        publisher.update_index([entry],self.writer.manifest.get('calibration'))
        target = self.root/'publication'/entry['path']
        receipt = json.loads(publisher._receipt_path(Path(entry['path'])).read_text())
        native_json = {tuple(stamp[2:]) for name,stamp in proof['input_fingerprints'].items() if name.endswith('.json')}
        def check():
            return verification._verify_published_scene(target,entry,self.record(),proof,receipt,publisher.identity,native_json)
        with mock.patch.object(np,'load',side_effect=AssertionError('No global pixel reread')), \
                mock.patch.object(dataset,'audit_scene',side_effect=AssertionError('No deep audit during final checks')):
            result = check()
        self.assertEqual(result['linked_arrays'],440)
        capture_row = self.sampled_capture()
        source = self.scene/capture_row['path']
        public = target/capture_row['path']
        replacement = public.with_name('copy.npy')
        shutil.copy2(public,replacement)
        replacement.replace(public)
        receipt['export_fingerprints'] = integrity._inventory(target)
        with self.assertRaisesRegex(verification.VerificationError,'immutable native inode'):
            check()
        public.unlink();os.link(source,public)
        exported_sidecar = public.with_name(public.stem + '_metadata.json')
        exported_sidecar.unlink();os.link(self.scene/capture_row['sidecar'],exported_sidecar)
        receipt['export_fingerprints'] = integrity._inventory(target)
        with self.assertRaisesRegex(verification.VerificationError,'metadata aliases native'):
            check()


class CampaignVerificationPreconditions(unittest.TestCase):
    def test_location_count_cannot_hide_duplicate_poses_or_cross_split_leakage(self):
        def record(name,x,split='train'):
            return {'scene_id':name,'environment_id':'sewer','pose':{'location':{'x':x,'y':0,'z':100}},
                    'pose_provenance':{'location_id':name,'split':split}}
        values = {'one':record('one',0),'two':record('two',200)}
        self.assertEqual(verification._validate_locations(values,1.5)['sewer']['minimum_spacing_m'],2.0)
        values['two'] = record('two',0)
        with self.assertRaisesRegex(verification.VerificationError,'physical spacing'):
            verification._validate_locations(values,1.5)
        values['two'] = record('two',200,'test')
        with self.assertRaisesRegex(verification.VerificationError,'splits'):
            verification._validate_locations(values,1.5)

    def test_incomplete_campaign_never_constructs_a_consumer_or_writes_completion(self):
        for count in (0,55,299):
            with self.subTest(count=count),tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                write(root/'pilot-config.json',{'authorized_limit':300,'campaign_total':1000,
                      'pilot_quotas':dict.fromkeys(verification.ENVIRONMENTS,100),'camera_height_cm':100})
                write(root/'progress.json',{'authorized_limit':300,'qualified_scene_count':count,'accepted_scene_count':count})
                write(root/'visual-review.json',{})
                write(root/'dataset/run_manifest.json',{})
                write(root/'export-receipt.json',{})
                with mock.patch('clid_sim_export._load_clid',side_effect=AssertionError('No premature consumer import')):
                    with self.assertRaisesRegex(verification.VerificationError,'waits for300'):
                        verification.validate_campaign(root)
                self.assertFalse((root/'final-completion-receipt.json').exists())


if __name__ == '__main__':
    unittest.main()
