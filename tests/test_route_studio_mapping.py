# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import io
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from route_studio import mapping


class NativeQueries:
    """Two stacked, narrow corridors with an explicitly blocked boundary."""
    radius_cm = 46.47743288001172

    def __init__(self):
        self.support_counts = {}
        self.batches = 0

    def _query(self, operation):
        self.batches += 1
        return operation()

    def raw_camera_point(self, point, height):
        x,y,z = point
        floor = 200.0 if abs(z - 200.0) < 20.01 else 500.0
        if not (-0.01 <= x <= 240.01 and -10.01 <= y <= 10.01 and abs(z - floor) <= 20.01):
            return None
        self.support_counts['central_ray'] = self.support_counts.get('central_ray',0) + 1
        return np.array([x,y,floor + height])

    def raw_clear(self, start, end):
        return True


class MappingTests(unittest.TestCase):
    def test_full_survey_offset_coordinates_stacked_floors_and_clearance(self):
        from route_studio import survey
        from route_studio.planner import _Grid
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'request.json').write_text('{"radius_cm":46.48}')
            (root/'scan-complete.json').write_text('{"low":[4000,-500,0],"high":[4003,-498,100]}')
            records=[]
            for y in range(-500,-497):
                for x in range(4000,4004):
                    for z in (600,200):
                        records.append((x,y,z,9+2*(x>4000)+4*(y>-500)))
            np.array(records,dtype='i4,i4,f4,u1').tofile(root/'strip-0000000.bin')
            env=SimpleNamespace(environment_id='example',map_path='/Game/Example',display_name='Example')
            manifest=survey.assemble(root,root/'map',env,dict(map_sha256='m',rig_sha256='r'),'sample')
            self.assertEqual(manifest['coverage']['queried_columns'],12)
            self.assertEqual(manifest['coverage']['regions'],2)
            self.assertEqual(manifest['origin_xy_m'],[400,-50])
            self.assertEqual(_Grid(root/'map',{'layer':0}).floor([[400,-50]])[0],6)
            self.assertEqual(_Grid(root/'map',{'layer':1}).floor([[400,-50]])[0],2)

    def test_dense_tiles_expand_beyond_seeds_and_preserve_stacked_floors(self):
        config = mapping._config({'max_fine_cells':1000})
        query = NativeQueries()
        cells,edges,coverage = mapping._explore(query, np.array([[0,0,200],[0,0,500]]), config, time.monotonic() + 10)
        arrays,layers,origin = mapping._arrays(cells, edges, config)
        self.assertEqual(len(layers),2)
        self.assertEqual(sorted(round(layer['mean_floor_m']) for layer in layers),[2,5])
        self.assertGreater(max(cell['x'] for cell in cells if cell['state'] == 1)*config['resolution_m'],2.0)
        self.assertTrue(np.any(arrays['occupancy'] == 0))
        self.assertTrue(np.any(arrays['occupancy'] == 2))
        self.assertTrue(np.array_equal(arrays['traversable'],arrays['occupancy'] == 1))
        self.assertEqual(int(arrays['traversable'].sum()),150)
        self.assertGreater(int(arrays['edge_clear'].sum()),100)
        self.assertTrue(np.all(arrays['clearance_m'] >= 0))
        self.assertFalse(coverage['budget_exhausted'])
        # Cell centres, with +X columns and +Y rows, round-trip exactly.
        layer,row,col = np.argwhere(arrays['traversable'])[0]
        xy = np.asarray(origin) + [col*0.1,row*0.1]
        self.assertAlmostEqual(round(xy[0]/0.1)*0.1,xy[0])

    def test_budget_leaves_unknown_and_does_not_infer_unqueried_edges(self):
        config = mapping._config({'max_fine_cells':25})
        cells,edges,coverage = mapping._explore(NativeQueries(), np.array([[0,0,200]]), config, time.monotonic() + 10)
        arrays,_,_ = mapping._arrays(cells, edges, config)
        self.assertEqual(len(cells),25)
        self.assertTrue(coverage['budget_exhausted'])
        self.assertGreater(int((arrays['occupancy'] == 0).sum()),0)
        self.assertTrue(np.all(arrays['connected_component'][~arrays['traversable']] == -1))

    def test_native_sweep_blocks_connection_between_clear_centres(self):
        config = mapping._config({'max_fine_cells':1000})
        query = NativeQueries()
        query.raw_clear = lambda a,b: not (min(a[0],b[0]) < 95 < max(a[0],b[0]))
        cells,edges,_ = mapping._explore(query, np.array([[0,0,200]]), config, time.monotonic() + 10)
        self.assertLessEqual(max(cell['x'] for cell in cells if cell['expanded']),9)
        self.assertFalse(any(min(cells[a]['x'],cells[b]['x']) == 9 and max(cells[a]['x'],cells[b]['x']) == 10 for a,b in edges))

    def test_versioned_cache_manifest_pngs_and_checksum(self):
        query = NativeQueries()
        instance = mock.Mock()
        environment = SimpleNamespace(environment_id='sewer',map_path='/Game/Test')
        identity = {'environment':'sewer','map_sha256':'map','rig_sha256':'rig'}
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(mapping,'_identity',return_value=(environment,identity)), \
                    mock.patch.object(mapping,'_make_runtime',return_value=(instance,None,query)) as launch, \
                    mock.patch.object(mapping,'_seeds',return_value=np.array([[0,0,200]])):
                manifest = mapping.build_map('sewer',directory)
                cached = mapping.build_map('sewer',directory)
                self.assertEqual(cached['id'],manifest['id'])
                self.assertEqual(launch.call_count,1)
            instance.close.assert_called_once()
            root = Path(manifest['directory'])
            self.assertEqual(root.parent,Path(directory))
            saved,arrays = mapping.load_map(root)
            self.assertEqual(saved['shape'],list(arrays['occupancy'].shape[1:]))
            for name in ('occupancy','elevation','clearance'):
                with Image.open(root/manifest['layers'][0]['files'][name]) as image:
                    self.assertEqual(image.size,tuple(reversed(manifest['shape'])))
            with Image.open(io.BytesIO(mapping.tile_png(root,0,tile_size=32))) as image:
                self.assertEqual(image.size,(32,32))
            (root/'grid.npz').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'checksum'):
                mapping.load_map(root)


if __name__ == '__main__':
    unittest.main()
