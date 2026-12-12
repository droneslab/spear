# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_scene_publication as publication
import clid_sim_dataset as sim
import clid_sim_export as export


@unittest.skipUnless(export.DEFAULT_CLID_REPO.is_dir() and importlib.util.find_spec('jsonschema'),
                     'Actual CLID checkout and jsonschema are required')
class ScenePublicationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.native = self.root/'native'
        self.output = self.root/'publication'
        self.spec = sim.DatasetSpec(width=4,height=4,exposures_us=(250,1000,4000,16667,66667),gains_db=(0,6,12,18))
        environment = sim.EnvironmentSpec('sewer','Sewerage',sim.ENVIRONMENTS['sewer']['map_path'],1,'test')
        manifest = sim.default_manifest(spec=self.spec,environments=(environment,))
        manifest['calibration'] = {'test_fixture':True}
        writer = sim.DatasetWriter(self.native,spec=self.spec,manifest=manifest)
        pose = {'location':{'x':1,'y':2,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}}
        scene = writer.begin_scene(environment_id='sewer',scene_id='scene-001',pose=pose,map_path=environment.map_path)
        for power in self.spec.light_levels_percent:
            for exposure in self.spec.exposures_us:
                for gain in self.spec.gain_values:
                    for eye in ('left','right'):
                        scene.write_array(power_percent=power,exposure_us=exposure,gain_db=gain,eye=eye,
                                          array=np.full((4,4),1000 + power + int(gain) + exposure//250,dtype='<u2'),
                                          transaction_identity=f'parent-{power}')
        self.scene = scene.complete()
        self.entry = writer.manifest['scenes'][0]
        self.calibration = writer.manifest['calibration']
        self.proof = publication.integrity.audit_scene_cached(self.scene,self.spec)

    def publisher(self, output=None):
        return publication.ScenePublication(self.native,self.output if output is None else output)

    def test_new_scene_has_shared_arrays_independent_metadata_and_explicit_acceptance(self):
        original = {path.relative_to(self.scene).as_posix():path.read_bytes()
                    for path in self.scene.rglob('*') if path.is_file()}
        publisher = self.publisher()
        with mock.patch.object(sim,'audit_dataset',side_effect=AssertionError('No global native re-audit')):
            receipt = publisher.publish(self.entry,self.proof)
        ready = Path(receipt['ready_scene_path'])
        self.assertEqual(receipt['state'],'ready')
        self.assertFalse((self.output/self.entry['path']).exists())
        self.assertEqual(len(publisher.loader.ClidDataset(self.output)),0)
        record = json.loads((self.scene/'scene.json').read_text())
        for item in record['captures']:
            self.assertTrue(os.path.samestat((self.scene/item['path']).stat(),(ready/item['path']).stat()))
        result = publisher.update_index([self.entry],self.calibration)
        self.assertEqual((result['scene_count'],result['pair_count'],result['array_count']),(1,220,440))
        self.assertEqual(result['state'],'in_progress')
        self.assertFalse(json.loads((self.output/'dataset-index.json').read_text())['collection_complete'])
        self.assertEqual(original,{path.relative_to(self.scene).as_posix():path.read_bytes()
                                   for path in self.scene.rglob('*') if path.is_file()})
        self.assertFalse(os.path.samestat((self.scene/'scene.json').stat(),
                                         (self.output/self.entry['path']/'run_manifest.json').stat()))

    def test_changed_or_incomplete_native_proof_fails_before_any_publication(self):
        publisher = self.publisher()
        for kind in ('scene_sha','audit','missing_input','wrong_fingerprint'):
            with self.subTest(kind=kind):
                proof = copy.deepcopy(self.proof)
                if kind == 'scene_sha':proof['scene_manifest_sha256'] = 'f'*64
                elif kind == 'audit':proof['audit']['state'] = 'failed'
                elif kind == 'missing_input':proof['input_fingerprints'].pop('scene.json')
                else:proof['input_fingerprints']['scene.json'][0] += 1
                with self.assertRaises(ValueError):publisher.publish(self.entry,proof)
        self.assertEqual(list(publisher.staging_root.iterdir()),[])
        array = next(self.scene.glob('P*/*.npy'))
        value = bytearray(array.read_bytes());value[-1] ^= 1;array.write_bytes(value)
        with self.assertRaisesRegex(ValueError,'fingerprints'):
            publisher.publish(self.entry,self.proof)

    def test_unexpected_native_array_is_rejected_even_with_a_matching_inventory(self):
        np.save(self.scene/'unexpected.npy',np.zeros((4,4),dtype='<u2'))
        proof = copy.deepcopy(self.proof)
        proof['input_fingerprints'] = publication._inventory(self.scene)
        with self.assertRaisesRegex(ValueError,'Undeclared|unexpected arrays'):
            self.publisher().publish(self.entry,proof)

    def test_publication_resume_does_not_reaudit_or_duplicate_payloads(self):
        publisher = self.publisher()
        first = publisher.publish(self.entry,self.proof)
        array = next(Path(first['ready_scene_path']).glob('P*/*.npy'))
        before = publication._fingerprint(array)
        with mock.patch.object(export,'_export_scene',side_effect=AssertionError('No repeated scene serialization')), \
                mock.patch.object(publisher.auditor,'audit_scene',side_effect=AssertionError('No repeated pixel audit')):
            second = publisher.publish(self.entry,self.proof)
            self.assertEqual(second['export_fingerprints'],first['export_fingerprints'])
            publisher.update_index([self.entry],self.calibration)
            third = publisher.publish(self.entry,self.proof)
        self.assertEqual(third['state'],'published')
        target = self.output/self.entry['path']/array.relative_to(Path(first['ready_scene_path']))
        self.assertEqual(publication._fingerprint(target),before)

    def test_completed_private_scene_recovers_after_receipt_state_write_interrupt(self):
        publisher = self.publisher()
        original = publication._write
        def interrupted(path, value):
            if path.parent.parent == publisher.receipts_root and value.get('state') == 'ready':
                raise OSError('interrupted after private rename')
            original(path,value)
        with mock.patch.object(publication,'_write',side_effect=interrupted):
            with self.assertRaisesRegex(OSError,'private rename'):
                publisher.publish(self.entry,self.proof)
        self.assertTrue((publisher.ready_root/self.entry['path']).exists())
        with mock.patch.object(publisher.auditor,'audit_scene',side_effect=AssertionError('Already audited')):
            receipt = publisher.publish(self.entry,self.proof)
        self.assertEqual(receipt['state'],'ready')

    def test_failed_staging_is_preserved_and_never_discovered_as_a_live_scene(self):
        publisher = self.publisher()
        original = publisher._link_array
        calls = []
        def interrupted(*args):
            calls.append(args)
            if len(calls) == 2:
                raise OSError('interrupted array link')
            original(*args)
        with mock.patch.object(publisher,'_link_array',side_effect=interrupted):
            with self.assertRaisesRegex(OSError,'array link'):
                publisher.publish(self.entry,self.proof)
        failed_payloads = list(publisher.staging_root.rglob('*.npy'))
        self.assertEqual(len(failed_payloads),1)
        self.assertEqual(len(publisher.loader.ClidDataset(self.output)),0)
        receipt = publisher.publish(self.entry,self.proof)
        self.assertEqual(receipt['state'],'ready')
        self.assertTrue(failed_payloads[0].exists())

    def test_old_export_reuses_healthy_metadata_without_loading_array_pixels(self):
        prior = self.root/'old-export'
        export.export_dataset(self.native,prior)
        record = json.loads((self.scene/'scene.json').read_text())
        capture = record['captures'][0]
        old_array = prior/self.entry['path']/capture['path']
        self.assertFalse(os.path.samestat((self.scene/capture['path']).stat(),old_array.stat()))
        publisher = self.publisher()
        with mock.patch.object(publisher.auditor,'audit_scene',side_effect=AssertionError('No cold re-audit')), \
                mock.patch.object(np,'load',side_effect=AssertionError('Reused scene reads metadata only')):
            receipt = publisher.publish(self.entry,self.proof,reused_export=prior)
            publisher.update_index([self.entry],self.calibration)
        target = self.output/self.entry['path']
        for name in ['run_manifest.json','clid_audit.json',capture['path'].replace('.npy','_metadata.json')]:
            self.assertEqual((prior/self.entry['path']/name).read_bytes(),(target/name).read_bytes())
            self.assertFalse(os.path.samestat((prior/self.entry['path']/name).stat(),(target/name).stat()))
        self.assertTrue(os.path.samestat((target/capture['path']).stat(),(self.scene/capture['path']).stat()))
        self.assertIsNotNone(receipt['reused_export'])

    def test_reused_export_with_wrong_source_scene_is_rejected(self):
        prior = self.root/'old-export'
        export.export_dataset(self.native,prior)
        manifest = prior/self.entry['path']/'run_manifest.json'
        value = json.loads(manifest.read_text());value['provenance']['source_scene_sha256'] = 'f'*64
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'validated native scene'):
            self.publisher().publish(self.entry,self.proof,reused_export=prior)

    def test_modified_ready_metadata_is_not_exposed(self):
        publisher = self.publisher()
        receipt = publisher.publish(self.entry,self.proof)
        path = Path(receipt['ready_scene_path'])/'run_manifest.json'
        path.write_text(path.read_text() + ' ')
        with self.assertRaisesRegex(ValueError,'fingerprints'):
            publisher.update_index([self.entry],self.calibration)
        self.assertFalse((self.output/self.entry['path']).exists())

    def test_withdrawal_preserves_payloads_and_updates_the_strict_live_set(self):
        publisher = self.publisher()
        receipt = publisher.publish(self.entry,self.proof)
        publisher.update_index([self.entry],self.calibration)
        result = publisher.update_index([],self.calibration)
        self.assertEqual((result['scene_count'],result['pair_count']),(0,0))
        self.assertTrue(Path(receipt['ready_scene_path']).exists())
        self.assertFalse((self.output/self.entry['path']).exists())
        self.assertEqual(publisher.update_index([self.entry],self.calibration)['pair_count'],220)

    def test_final_and_authorization_guards_reject_partial_or_excess_sets(self):
        publisher = self.publisher()
        with self.assertRaisesRegex(ValueError,'exactly300'):
            publisher.finalize([self.entry],self.calibration)
        with self.assertRaisesRegex(ValueError,'duplicated'):
            publisher.update_index([self.entry,self.entry],self.calibration)
        entries = [dict(self.entry,scene_id=f'scene-{index}',path=f'sewer/scene-{index}') for index in range(301)]
        with self.assertRaisesRegex(ValueError,'exceed300'):
            publisher.update_index(entries,self.calibration)
        with self.assertRaisesRegex(ValueError,'separate roots'):
            publication.ScenePublication(self.native,self.native/'publication')

    def test_existing_unowned_publication_is_never_modified(self):
        self.output.mkdir()
        marker = self.output/'README.md'
        marker.write_bytes(b'Existing historical publication')
        with self.assertRaisesRegex(ValueError,'not owned'):
            self.publisher()
        self.assertEqual(marker.read_bytes(),b'Existing historical publication')
        self.assertEqual(list(self.output.iterdir()),[marker])


if __name__ == '__main__':
    unittest.main()
