# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'examples/flashlight'))
import clid_sim_dataset as sim
import clid_sim_export as export


class GainScheduleTests(unittest.TestCase):
    def spec(self):
        return sim.DatasetSpec(width=4, height=4, exposures_us=(250,1000,4000,16667,66667),
                               gains_db=(0,6,12,18))

    def begin(self, root, spec):
        environment = sim.EnvironmentSpec('sewer', 'Sewerage', sim.ENVIRONMENTS['sewer']['map_path'], 1, 'test')
        writer = sim.DatasetWriter(root, spec=spec,
                                   manifest=sim.default_manifest(spec=spec, environments=(environment,)))
        pose = {'location': {'x': 1, 'y': 2, 'z': 100},
                'rotation': {'pitch': 0, 'yaw': 0, 'roll': 0}}
        scene = writer.begin_scene(environment_id='sewer', scene_id='scene-000001',
                                   pose=pose, map_path=environment.map_path)
        return writer, scene, pose

    def pixels(self, power, exposure, gain):
        return np.full((4,4), 1 + power + exposure//250 + int(gain)*100, dtype='<u2')

    def complete(self, scene):
        spec = scene.dataset.spec
        for power in spec.light_levels_percent:
            for exposure in spec.exposures_us:
                for gain in spec.gain_values:
                    for eye in sim.SUPPORTED_EYES:
                        if not scene.has_capture(power_percent=power, exposure_us=exposure, gain_db=gain, eye=eye):
                            scene.write_array(power_percent=power, exposure_us=exposure, gain_db=gain, eye=eye,
                                              array=self.pixels(power, exposure, gain),
                                              transaction_identity=f'parent-{power}')
        return scene.complete()

    def test_legacy_schedule_identity_and_keys_remain_unchanged(self):
        spec = sim.DatasetSpec()
        self.assertEqual(spec.gain_values, (12.0,))
        self.assertEqual((spec.pair_count, spec.array_count), (55,110))
        self.assertNotIn('gains_db', spec.to_json())
        self.assertEqual(spec.capture_key(50,4000,'left'), (50,4000,'left'))
        self.assertEqual(sim.spec_from_schedule(spec.to_json()).to_json(), spec.to_json())
        self.assertEqual(sim._capture_stem('scene',50,4000,'left'), 'scene_P0.50_E004000_left')

    def test_explicit_gains_normalize_and_validate_schedule_counts(self):
        spec = sim.DatasetSpec(width=4, height=4, gains_db=[0,6,12,18])
        self.assertEqual(spec.gains_db, (0.0,6.0,12.0,18.0))
        self.assertEqual(spec.capture_key(50,4000,'left',6), (50,4000,6.0,'left'))
        self.assertEqual((spec.pair_count, spec.array_count), (220,440))
        self.assertEqual(sim.spec_from_schedule(spec.to_json()).to_json(), spec.to_json())
        for gains in ((), (6,0), (0,0), (0,float('nan')), (-1,0), 'invalid'):
            with self.subTest(gains=gains), self.assertRaises(sim.DatasetValidationError):
                sim.DatasetSpec(gains_db=gains)
        bad = sim.default_manifest(spec=spec)
        bad['schedule']['pairs_per_scene'] = 55
        with self.assertRaisesRegex(sim.DatasetValidationError, 'counts'):
            sim.validate_manifest(bad)

    def test_full_real_grid_survives_single_eye_resume_and_strict_audit(self):
        spec = self.spec()
        with tempfile.TemporaryDirectory() as directory:
            writer, scene, pose = self.begin(directory, spec)
            first = scene.write_array(power_percent=0, exposure_us=250, gain_db=0, eye='left',
                                      array=self.pixels(0,250,0), transaction_identity='parent-0')
            before = first.read_bytes()
            resumed = sim.DatasetWriter(directory, spec=spec).begin_scene(
                environment_id='sewer', scene_id='scene-000001', pose=pose,
                map_path=sim.ENVIRONMENTS['sewer']['map_path'])
            self.assertTrue(resumed.has_capture(power_percent=0, exposure_us=250, gain_db=0, eye='left'))
            self.assertFalse(resumed.has_capture(power_percent=0, exposure_us=250, gain_db=6, eye='left'))
            self.assertFalse(resumed.has_capture(power_percent=0, exposure_us=250, gain_db=0, eye='right'))
            final = self.complete(resumed)
            audit = sim.audit_dataset(directory, strict=True, require_targets=True)
            self.assertEqual((audit['scene_count'],audit['pair_count'],audit['array_count']), (1,220,440))
            self.assertEqual((final/'P0.00'/first.name).read_bytes(), before)
            self.assertEqual(len(list(final.glob('P*/*_G*_R001_*.npy'))), 440)
            record = json.loads((final/'scene.json').read_text())
            self.assertEqual({item['gain_db'] for item in record['captures']}, {0,6,12,18})
            for item in record['captures']:
                sidecar = json.loads((final/item['sidecar']).read_text())
                self.assertEqual(sidecar['gain_db'], item['gain_db'])

    def test_missing_or_mislabeled_gain_cannot_pass_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            writer, scene, _ = self.begin(directory, self.spec())
            final = self.complete(scene)
            manifest_path = final/'scene.json'
            original = json.loads(manifest_path.read_text())
            for damage in ('missing_gain', 'null_gain', 'wrong_gain', 'sidecar_gain'):
                with self.subTest(damage=damage):
                    value = json.loads(json.dumps(original))
                    item = value['captures'][0]
                    if damage == 'missing_gain':
                        item.pop('gain_db')
                    elif damage == 'null_gain':
                        item['gain_db'] = None
                    elif damage == 'wrong_gain':
                        item['gain_db'] = 99
                    else:
                        side_path = final/item['sidecar']
                        side = json.loads(side_path.read_text())
                        side['gain_db'] = 6
                        side_path.write_text(json.dumps(side))
                    manifest_path.write_text(json.dumps(value))
                    with self.assertRaises(sim.DatasetValidationError):
                        sim.audit_dataset(directory, strict=True)

    def test_unindexed_completed_write_is_recovered_without_overwriting_pixels(self):
        with tempfile.TemporaryDirectory() as directory:
            writer, scene, pose = self.begin(directory, self.spec())
            original_write = sim._atomic_json

            def fail_scene_manifest(path, payload):
                if path == scene.manifest_path:
                    raise OSError('simulated interruption after array/sidecar commit')
                return original_write(path, payload)

            with mock.patch.object(sim, '_atomic_json', side_effect=fail_scene_manifest):
                with self.assertRaises(OSError):
                    scene.write_array(power_percent=0, exposure_us=250, gain_db=0, eye='left',
                                      array=self.pixels(0,250,0), transaction_identity='parent-0')
            orphan = next(scene.path.glob('P*/*.npy'))
            before = (orphan.read_bytes(),orphan.stat().st_mtime_ns)
            resumed = writer.begin_scene(environment_id='sewer', scene_id='scene-000001', pose=pose,
                                          map_path=sim.ENVIRONMENTS['sewer']['map_path'])
            resumed.write_array(power_percent=0, exposure_us=250, gain_db=0, eye='left',
                                array=self.pixels(0,250,0), transaction_identity='parent-0')
            self.assertEqual((orphan.read_bytes(),orphan.stat().st_mtime_ns), before)
            with self.assertRaisesRegex(sim.DatasetValidationError, 'duplicate'):
                resumed.write_array(power_percent=0, exposure_us=250, gain_db=0, eye='left',
                                    array=self.pixels(0,250,0), transaction_identity='parent-0')

    def test_conflicting_unindexed_pixels_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            writer, scene, _ = self.begin(directory, self.spec())
            path = scene.path/'P0.00'/'scene-000001_P0.00_E000250_G00.00_R001_left.npy'
            sim._atomic_npy(path, np.zeros((4,4),dtype='<u2'))
            before = path.read_bytes()
            with self.assertRaisesRegex(sim.DatasetValidationError, 'conflicts'):
                scene.write_array(power_percent=0, exposure_us=250, gain_db=0, eye='left',
                                  array=self.pixels(0,250,0), transaction_identity='parent-0')
            self.assertEqual(path.read_bytes(),before)

    @unittest.skipUnless(export.DEFAULT_CLID_REPO.is_dir() and importlib.util.find_spec('jsonschema'),
                         'CLID tools checkout and jsonschema are required')
    def test_full_gain_sweep_exports_to_actual_strict_consumer(self):
        with tempfile.TemporaryDirectory() as directory:
            source, publication = Path(directory)/'source', Path(directory)/'publication'
            writer, scene, _ = self.begin(source, self.spec())
            final = self.complete(scene)
            source_hashes = {str(p.relative_to(source)):sim.sha256_file(p) for p in source.rglob('*') if p.is_file()}
            result = export.export_dataset(source, publication)
            self.assertEqual((result['scene_count'],result['pair_count']), (1,220))
            self.assertEqual(source_hashes, {str(p.relative_to(source)):sim.sha256_file(p) for p in source.rglob('*') if p.is_file()})
            _, loader, _, _ = export._load_clid(export.DEFAULT_CLID_REPO)
            published = loader.ClidDataset(publication)
            self.assertEqual(len(published),220)
            self.assertEqual({pair.coordinate.gain_db for pair in published.pairs}, {0,6,12,18})
            self.assertEqual(published.scenes[0].manifest['resolved_schedules']['gains_db'], [0,6,12,18])
            for sample in published:
                coordinate = sample['coordinate']
                expected = self.pixels(round(coordinate.light*100), int(coordinate.exposure_us), coordinate.gain_db)
                np.testing.assert_array_equal(sample['left'], expected)
                self.assertEqual(sample['left_metadata']['camera']['set_gain_db'],coordinate.gain_db)
            for array in final.glob('P*/*.npy'):
                self.assertEqual(array.read_bytes(), (publication/array.relative_to(source)).read_bytes())


if __name__ == '__main__':
    unittest.main()
