# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'examples/flashlight'))
import clid_sim_dataset as sim
import clid_sim_export as export


@unittest.skipUnless(export.DEFAULT_CLID_REPO.is_dir() and importlib.util.find_spec('jsonschema'),
                     'CLID tools checkout and jsonschema are required')
class ClidSimExportTests(unittest.TestCase):
    def collection(self, root, scenes=1):
        spec = sim.DatasetSpec(width=4, height=4)
        writer = sim.DatasetWriter(root, spec=spec)
        for index in range(scenes):
            scene = writer.begin_scene(
                environment_id='sewer', scene_id=f'scene-{index:06d}',
                pose={'location': {'x': index, 'y': 0, 'z': 100},
                      'rotation': {'pitch': 0, 'yaw': 0, 'roll': 0}},
                map_path=sim.ENVIRONMENTS['sewer']['map_path'])
            scene.update_metadata(pose_provenance={'route_sha256': 'a'*64, 'split': 'train'})
            for power in spec.light_levels_percent:
                for exposure in spec.exposures_us:
                    for eye in sim.SUPPORTED_EYES:
                        scene.write_array(power_percent=power, exposure_us=exposure,
                                          eye=eye, array=np.arange(16, dtype='<u2').reshape(4, 4),
                                          transaction_identity=f'{power}-{exposure}')
            scene.complete()
        return writer

    def test_full_sweep_loads_with_real_loader_and_preserves_source_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root, output = Path(directory) / 'source', Path(directory) / 'export'
            self.collection(root)
            before = {str(p.relative_to(root)): sim.sha256_file(p)
                      for p in root.rglob('*') if p.is_file()}
            result = export.export_dataset(root, output)
            self.assertEqual((result['scene_count'], result['pair_count']), (1, 55))
            self.assertEqual(before, {str(p.relative_to(root)): sim.sha256_file(p)
                                      for p in root.rglob('*') if p.is_file()})
            _, loader, _, _ = export._load_clid(export.DEFAULT_CLID_REPO)
            dataset = loader.ClidDataset(output, split='train')
            self.assertEqual(len(dataset), 55)
            sample = dataset[0]
            np.testing.assert_array_equal(sample['left'], np.arange(16, dtype='<u2').reshape(4, 4))
            self.assertEqual(sample['coordinate'].repeat, 1)
            sidecar = sample['left_metadata']
            self.assertEqual(sidecar['camera']['serial'], 'spear-synthetic-left')
            self.assertEqual(sidecar['chunk_data'], {})
            self.assertTrue(sidecar['provenance']['synthetic'])
            self.assertFalse(sidecar['provenance']['native_sensor_raw'])
            self.assertEqual(dataset.scenes[0].manifest['zed'], {'enabled': False, 'status': 'skipped'})
            self.assertTrue((output / 'dataset-index.json').is_file())
            for source_array in root.glob('sewer/*/P*/*.npy'):
                self.assertEqual(source_array.read_bytes(), (output / source_array.relative_to(root)).read_bytes())
            # The real loader must not silently accept a publication modified after audit.
            sample['paths']['left'].write_bytes(b'corrupt')
            self.assertEqual(len(loader.ClidDataset(output)), 0)

    def test_corrupt_or_missing_source_array_is_rejected_without_publication(self):
        for mutation in ('corrupt', 'missing'):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                root, output = Path(directory) / 'source', Path(directory) / 'export'
                self.collection(root)
                array = next(root.glob('sewer/*/P*/*.npy'))
                if mutation == 'corrupt':
                    array.write_bytes(b'corrupt')
                else:
                    array.unlink()
                with self.assertRaises((sim.DatasetValidationError, ValueError)):
                    export.export_dataset(root, output)
                self.assertFalse(output.exists())

    def test_existing_or_nested_output_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root, output = Path(directory) / 'source', Path(directory) / 'export'
            self.collection(root)
            output.mkdir()
            marker = output / 'keep.txt'
            marker.write_text('keep')
            with self.assertRaises(FileExistsError):
                export.export_dataset(root, output)
            self.assertEqual(marker.read_text(), 'keep')
            with self.assertRaisesRegex(ValueError, 'outside'):
                export.export_dataset(root, root / 'publication')

    def test_route_split_conflict_is_rejected_and_partial_export_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            root, output = Path(directory) / 'source', Path(directory) / 'export'
            self.collection(root, scenes=2)
            path = root / 'sewer/scene-000001/scene.json'
            value = json.loads(path.read_text())
            value['pose_provenance']['split'] = 'test'
            path.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError, 'Route crosses'):
                export.export_dataset(root, output)
            self.assertFalse(output.exists())
            self.assertFalse(list(Path(directory).glob('.export.export-*')))


if __name__ == '__main__':
    unittest.main()
