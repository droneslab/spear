# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import copy
import dataclasses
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
import clid_scene_integrity as integrity
import clid_sim_dataset as dataset
import sequence_sampling
import test_clid_parent_capture as parent_fixtures


class SceneIntegrityTests(unittest.TestCase):
    def fixture(self,root,parents=False):
        helper = parent_fixtures.ClidParentCaptureTests()
        spec = helper.spec() if parents else dataset.DatasetSpec(
            width=4,height=4,exposures_us=(1000,4000),light_levels_percent=(0,50),gains_db=(12.,))
        environment = dataclasses.replace(dataset.EnvironmentSpec.from_id('sewer'),target_scene_count=1)
        writer = dataset.DatasetWriter(root,spec=spec,
                                       manifest=dataset.default_manifest(spec=spec,environments=(environment,)),
                                       reconcile=False)
        if parents:
            session,mean = helper.temporal_session_and_mean(drift=0.)
            with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean):
                path = helper.run_capture(writer,session=session,temporal_qa=True)
        else:
            scene = writer.begin_scene(environment_id='sewer',scene_id='scene-000001',
                                       pose=helper.pose(),map_path=environment.map_path)
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in dataset.SUPPORTED_EYES:
                        scene.write_array(power_percent=power,exposure_us=exposure,gain_db=12.,eye=eye,
                                          array=np.full((4,4),power + exposure//1000,dtype='<u2'),
                                          transaction_identity=f'parent-{power}')
            path = scene.complete()
        return writer,path,json.loads((path/'scene.json').read_text())

    def test_deep_audit_then_stat_reuse_and_force(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,path,record = self.fixture(Path(temporary)/'data')
            with mock.patch.object(dataset,'audit_scene',wraps=dataset.audit_scene) as audit:
                first = integrity.audit_scene_cached(path,writer.spec)
                self.assertEqual(audit.call_count,1)
                self.assertFalse(first['cache_reused'])
                source = path/record['captures'][0]['path']
                os.link(source,Path(temporary)/'another-payload-link.npy')
                second = integrity.audit_scene_cached(path,writer.spec)
                self.assertTrue(second['cache_reused'])
                self.assertEqual(audit.call_count,1)
                self.assertEqual(first['input_fingerprints'],second['input_fingerprints'])
                integrity.audit_scene_cached(path,writer.spec,force=True)
                self.assertEqual(audit.call_count,2)
            self.assertEqual(first['audit']['array_count'],8)
            self.assertEqual(first['audit']['pair_count'],4)
            self.assertIn('scene.json',first['input_fingerprints'])

    def test_changed_valid_metadata_reaudits_without_rewriting_scene(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,path,record = self.fixture(Path(temporary)/'data')
            before = (path/'scene.json').read_bytes()
            integrity.audit_scene_cached(path,writer.spec)
            (path/'review-note.json').write_text('{"note":"independent metadata"}')
            with mock.patch.object(dataset,'audit_scene',wraps=dataset.audit_scene) as audit:
                result = integrity.audit_scene_cached(path,writer.spec)
                self.assertEqual(audit.call_count,1)
                self.assertFalse(result['cache_reused'])
                self.assertIn('review-note.json',result['input_fingerprints'])
            self.assertEqual((path/'scene.json').read_bytes(),before)

    def test_corrupt_array_is_preserved_and_stale_receipt_cannot_hide_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,path,record = self.fixture(Path(temporary)/'data')
            receipt = integrity.audit_scene_cached(path,writer.spec)
            proof_path = Path(receipt['receipt_path'])
            previous_proof = proof_path.read_bytes()
            target = path/record['captures'][0]['path']
            np.save(target,np.full((4,4),65535,dtype='<u2'))
            damaged = target.read_bytes()
            with self.assertRaisesRegex(dataset.DatasetValidationError,'hash mismatch'):
                integrity.audit_scene_cached(path,writer.spec)
            self.assertEqual(target.read_bytes(),damaged)
            self.assertEqual(proof_path.read_bytes(),previous_proof)
            with self.assertRaisesRegex(integrity.IntegrityError,'stale'):
                integrity.aggregate_native_audit(writer,[receipt])

    def test_missing_extra_and_symlink_inputs_fail_closed(self):
        for damage in ('missing','extra_npy','extra_sidecar','extra_parent','symlink','escaping_path'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                writer,path,record = self.fixture(Path(temporary)/'data')
                integrity.audit_scene_cached(path,writer.spec)
                target = path/record['captures'][0]['path']
                if damage == 'missing':
                    target.unlink()
                elif damage == 'extra_npy':
                    np.save(path/'undeclared.npy',np.ones((4,4),dtype='<u2'))
                elif damage == 'extra_sidecar':
                    (path/'undeclared.npy.json').write_text('{}')
                elif damage == 'extra_parent':
                    (path/'parent.json').write_text('{}')
                elif damage == 'symlink':
                    outside = Path(temporary)/'external.npy'
                    shutil.copy2(target,outside)
                    target.unlink()
                    target.symlink_to(outside)
                else:
                    record['captures'][0]['path'] = '../escape.npy'
                    (path/'scene.json').write_text(json.dumps(record))
                with self.assertRaises((ValueError,OSError)):
                    integrity.audit_scene_cached(path,writer.spec)

    def test_receipt_covers_the_exact_inventory_and_current_implementation(self):
        for damage in ('fingerprints','implementation','counts'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                writer,path,record = self.fixture(Path(temporary)/'data')
                receipt = integrity.audit_scene_cached(path,writer.spec)
                changed = copy.deepcopy(receipt)
                if damage == 'fingerprints':
                    del changed['input_fingerprints'][record['captures'][0]['sidecar']]
                elif damage == 'implementation':
                    changed['native_audit_implementation_sha256'] = '0'*64
                else:
                    changed['audit']['array_count'] = 440
                changed['receipt_identity_sha256'] = integrity._receipt_identity(changed)
                Path(receipt['receipt_path']).write_text(json.dumps(changed))
                with mock.patch.object(dataset,'audit_scene',wraps=dataset.audit_scene) as audit:
                    result = integrity.audit_scene_cached(path,writer.spec)
                    self.assertFalse(result['cache_reused'])
                    self.assertEqual(audit.call_count,1)

    def test_receipt_cannot_self_reference_or_escape_through_symlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,path,record = self.fixture(Path(temporary)/'data')
            with self.assertRaisesRegex(integrity.IntegrityError,'outside the scene'):
                integrity.audit_scene_cached(path,writer.spec,receipt_path=path/'proof.json')
            elsewhere = Path(temporary)/'elsewhere'
            elsewhere.mkdir()
            (writer.root/'.integrity-receipts').symlink_to(elsewhere,target_is_directory=True)
            with self.assertRaisesRegex(integrity.IntegrityError,'Symlink'):
                integrity.audit_scene_cached(path,writer.spec)
            self.assertEqual(list(elsewhere.iterdir()),[])

    def test_import_links_only_npys_and_transfers_one_real_source_audit(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,source,record = self.fixture(Path(temporary)/'source',parents=True)
            target = Path(temporary)/'target/sewer'/source.name
            scene_sha = dataset.sha256_file(source/'scene.json')
            with mock.patch.object(dataset,'audit_scene',wraps=dataset.audit_scene) as audit:
                result = integrity.import_scene(source,target,scene_sha,spec=writer.spec)
                self.assertEqual(audit.call_count,1)
                self.assertFalse(result['target_pixels_reread'])
                self.assertEqual(result['native_receipt']['audit']['scope'],'transferred_verified_bytes')
                cached = integrity.audit_scene_cached(target,writer.spec)
                self.assertTrue(cached['cache_reused'])
                self.assertEqual(audit.call_count,1)
            for relative in result['native_receipt']['input_fingerprints']:
                first,second = source/relative,target/relative
                self.assertEqual(first.read_bytes(),second.read_bytes())
                self.assertEqual(first.stat().st_mtime_ns,second.stat().st_mtime_ns)
                if relative.endswith('.npy'):
                    self.assertEqual((first.stat().st_dev,first.stat().st_ino),(second.stat().st_dev,second.stat().st_ino))
                else:
                    self.assertNotEqual((first.stat().st_dev,first.stat().st_ino),(second.stat().st_dev,second.stat().st_ino))
            self.assertIn('qa/end_off/parent.json',cached['input_fingerprints'])
            self.assertIn('qa/end_off/left.npy',cached['input_fingerprints'])
            sidecar = record['captures'][0]['sidecar']
            original = (source/sidecar).read_bytes()
            (target/sidecar).write_bytes(original + b' ')
            self.assertEqual((source/sidecar).read_bytes(),original)
            self.assertEqual(dataset.sha256_file(source/'scene.json'),scene_sha)

    def test_import_refuses_wrong_approved_hash_corruption_and_existing_targets(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,source,record = self.fixture(Path(temporary)/'source')
            target = Path(temporary)/'target/sewer'/source.name
            sha = dataset.sha256_file(source/'scene.json')
            with self.assertRaisesRegex(integrity.IntegrityError,'approved source'):
                integrity.import_scene(source,target,'0'*64)
            self.assertFalse(target.exists())
            target.mkdir(parents=True)
            (target/'do-not-overwrite').write_bytes(b'protected')
            with mock.patch.object(dataset,'audit_scene',side_effect=AssertionError('collision should fail before reads')):
                with self.assertRaisesRegex(integrity.IntegrityError,'overwrite'):
                    integrity.import_scene(source,target,sha)
            self.assertEqual((target/'do-not-overwrite').read_bytes(),b'protected')
            bad_target = Path(temporary)/'bad-target/sewer'/source.name
            array = source/record['captures'][0]['path']
            array.write_bytes(b'corrupt original payload')
            with self.assertRaisesRegex(dataset.DatasetValidationError,'hash mismatch'):
                integrity.import_scene(source,bad_target,sha)
            self.assertFalse(bad_target.exists())
            self.assertEqual(array.read_bytes(),b'corrupt original payload')

    def test_retained_canonical_and_end_off_parents_cannot_hide_behind_cache(self):
        for relative in ('linear_parents/P0.00/left.npy','qa/end_off/right.npy'):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                writer,path,record = self.fixture(Path(temporary)/'data',parents=True)
                integrity.audit_scene_cached(path,writer.spec)
                target = path/relative
                target.write_bytes(b'corrupt retained parent')
                with self.assertRaisesRegex(dataset.DatasetValidationError,'checksum'):
                    integrity.audit_scene_cached(path,writer.spec)
                self.assertEqual(target.read_bytes(),b'corrupt retained parent')

    def test_import_late_metadata_change_cannot_receive_transferred_proof(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,source,record = self.fixture(Path(temporary)/'source')
            target = Path(temporary)/'target/sewer'/source.name
            original = integrity._rename_no_replace
            sidecar = record['captures'][0]['sidecar']
            source_bytes = (source/sidecar).read_bytes()
            def changing_metadata(stage,destination):
                original(stage,destination)
                (destination/sidecar).write_bytes(source_bytes + b' ')
            with mock.patch.object(integrity,'_rename_no_replace',side_effect=changing_metadata):
                with self.assertRaisesRegex(integrity.IntegrityError,'changed during verified import'):
                    integrity.import_scene(source,target,dataset.sha256_file(source/'scene.json'))
            self.assertTrue(target.exists())
            self.assertEqual((source/sidecar).read_bytes(),source_bytes)
            self.assertFalse((target.parents[1]/'.integrity-receipts'/f'sewer__{source.name}.json').exists())

    def test_import_publication_has_no_directory_overwrite_race(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,source,record = self.fixture(Path(temporary)/'source')
            target = Path(temporary)/'target/sewer'/source.name
            original = integrity._rename_no_replace
            def collide(stage,destination):
                destination.mkdir()
                (destination/'protected').write_bytes(b'other writer')
                original(stage,destination)
            with mock.patch.object(integrity,'_rename_no_replace',side_effect=collide):
                with self.assertRaisesRegex(integrity.IntegrityError,'overwrite'):
                    integrity.import_scene(source,target,dataset.sha256_file(source/'scene.json'))
            self.assertEqual((target/'protected').read_bytes(),b'other writer')
            self.assertEqual(len(list(target.parent.glob(f'.{source.name}.import-*'))),1)

    def test_import_detects_changed_source_and_preserves_failed_staging(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,source,record = self.fixture(Path(temporary)/'source')
            target = Path(temporary)/'target/sewer'/source.name
            original = os.link
            calls = []
            def changing_link(src,dst):
                original(src,dst)
                if not calls:
                    calls.append(str(src))
                    np.save(src,np.full((4,4),65432,dtype='<u2'))
            with mock.patch.object(integrity.os,'link',side_effect=changing_link):
                with self.assertRaisesRegex(integrity.IntegrityError,'inode|Source changed'):
                    integrity.import_scene(source,target,dataset.sha256_file(source/'scene.json'))
            self.assertFalse(target.exists())
            self.assertEqual(len(list(target.parent.glob(f'.{source.name}.import-*'))),1)

    def test_aggregate_matches_native_counts_without_deep_reads(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,path,record = self.fixture(Path(temporary)/'data',parents=True)
            expected = dataset.audit_dataset(writer.root,strict=True,require_targets=True)
            receipt = integrity.audit_scene_cached(path,writer.spec)
            original = dataset.sha256_file
            def no_pixel_hash(path):
                if Path(path).suffix == '.npy':
                    raise AssertionError('Aggregate must not hash NPY payload bytes')
                return original(path)
            with mock.patch.object(dataset,'audit_scene',side_effect=AssertionError('Unexpected duplicate deep audit')), \
                    mock.patch.object(dataset,'sha256_file',side_effect=no_pixel_hash):
                result = integrity.aggregate_native_audit(writer,{path.name:receipt})
            for key in ('state','scene_count','complete_scene_count','array_count','pair_count','environment_counts',
                        'interior_evidence_scene_count','legacy_unverified_scene_count'):
                self.assertEqual(result[key],expected[key])
            self.assertFalse(result['RAW_pixels_rehashed'])

    def test_aggregate_rejects_missing_extra_stale_and_wrong_index_metadata(self):
        for damage in ('missing_receipt','extra_receipt','extra_scene','missing_scene','wrong_map','wrong_pose',
                       'wrong_schedule','wrong_counts','loose_array','changed_raw','wrong_target'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                writer,path,record = self.fixture(Path(temporary)/'data')
                receipt = integrity.audit_scene_cached(path,writer.spec)
                proofs = [receipt]
                if damage == 'missing_receipt':
                    proofs = []
                elif damage == 'extra_receipt':
                    other = copy.deepcopy(receipt)
                    other['scene_id'] = 'unindexed'
                    proofs.append(other)
                elif damage == 'extra_scene':
                    (path.parent/'undeclared-final').mkdir()
                elif damage == 'missing_scene':
                    path.rename(path.with_name('.hidden-original'))
                elif damage == 'wrong_map':
                    writer.manifest['scenes'][0]['map_path'] = '/Game/Wrong'
                elif damage == 'wrong_pose':
                    writer.manifest['scenes'][0]['pose_sha256'] = '0'*64
                elif damage == 'wrong_schedule':
                    writer.manifest['schedule']['width'] = 8
                elif damage == 'wrong_counts':
                    writer.manifest['scenes'][0]['array_count'] = 440
                elif damage == 'loose_array':
                    np.save(writer.root/'loose.npy',np.ones((4,4),dtype='<u2'))
                elif damage == 'changed_raw':
                    os.utime(path/record['captures'][0]['path'],None)
                else:
                    writer.manifest['environments'][0]['target_scene_count'] = 2
                writer._write_manifest()
                with self.assertRaises((ValueError,OSError)):
                    integrity.aggregate_native_audit(writer,proofs)
                if damage == 'wrong_target':
                    self.assertEqual(integrity.aggregate_native_audit(writer,proofs,require_targets=False)['scene_count'],1)

    def test_aggregate_compares_the_persisted_json_semantics(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,path,record = self.fixture(Path(temporary)/'data')
            writer.manifest['source_version_tuple'] = ('frozen','v1')
            writer._write_manifest()
            proof = integrity.audit_scene_cached(path,writer.spec)
            self.assertEqual(integrity.aggregate_native_audit(writer,[proof])['scene_count'],1)

    def test_force_detects_deliberate_edit_with_restored_stat_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            writer,path,record = self.fixture(Path(temporary)/'data')
            integrity.audit_scene_cached(path,writer.spec)
            target = path/record['captures'][0]['path']
            before = target.stat()
            data = bytearray(target.read_bytes())
            data[-1] ^= 1
            target.write_bytes(data)
            os.utime(target,ns=(before.st_atime_ns,before.st_mtime_ns))
            # Restored metadata is explicitly outside stat-cache trust. The
            # requested force path must still do the real byte/CRC audit.
            with self.assertRaisesRegex(dataset.DatasetValidationError,'hash mismatch'):
                integrity.audit_scene_cached(path,writer.spec,force=True)


if __name__ == '__main__':
    unittest.main()
