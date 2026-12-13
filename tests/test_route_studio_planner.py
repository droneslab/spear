# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from scipy.ndimage import distance_transform_edt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
from route_studio import planner


class RouteStudioPlannerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)

    def write_map(self, occupancy, floors=None, clearance=None, edges=None):
        occupancy = np.asarray(occupancy, dtype=np.uint8)
        if occupancy.ndim == 2:
            occupancy = occupancy[np.newaxis,:,:]
        if floors is None:
            floors = np.zeros(occupancy.shape)
        if clearance is None:
            clearance = np.zeros(occupancy.shape)
        manifest = {'resolution_m':0.1, 'origin_xy_m':[0.0,0.0], 'environment':'test',
                    'map_path':'/Game/Test', 'map_sha256':'measured-map-hash',
                    'layers':[ {'id':i} for i in range(len(occupancy)) ], 'files':{'grid':'grid.npz'}}
        (self.folder/'manifest.json').write_text(json.dumps(manifest))
        arrays = {'occupancy':occupancy, 'floor_z_m':floors, 'clearance_m':clearance}
        if edges is not None:
            arrays['edge_clear'] = edges
        np.savez(self.folder/'grid.npz', **arrays)

    def straight_map(self, layers=1, length=401):
        occupancy = np.zeros((layers,3,length), dtype=np.uint8)
        occupancy[:,1,:] = 1
        floors = np.full(occupancy.shape, np.nan)
        for layer in range(layers):
            floors[layer,1,:] = layer*4.0 + 2.0
        self.write_map(occupancy, floors)

    def test_exact_si_motion_and_native_centimetre_export_without_double_inflation(self):
        # The single row is already rig-clear. Its zero *additional* clearance
        # must not erase it by inflating a second time.
        self.straight_map()
        result = planner.propose_routes(self.folder, {'candidates':1, 'start_m':[1.0,0.1], 'heading_deg':0})
        self.assertEqual(result['rejections'], [])
        self.assertEqual(result['attempted'], 1)
        entry = result['routes'][0]
        route = entry['route']
        self.assertEqual(route['contract'], 'spear.component_route.v1')
        self.assertEqual(len(route['samples']), 600)
        self.assertEqual(route['samples'][0]['timestamp_ns'], 0)
        self.assertEqual(route['samples'][-1]['timestamp_ns'], 59_900_000_000)
        self.assertEqual(route['samples'][0]['pose']['location'], {'x':100.0, 'y':10.0, 'z':300.0})
        self.assertTrue(all(sample['clearance_m'] == 0.0 for sample in route['samples']))
        measured = planner.motion_metrics(route['samples'], route['fps'])
        self.assertGreaterEqual(measured['min_speed_mps'], 0.2 - 2.e-5)
        self.assertLessEqual(measured['max_speed_mps'], 0.5 + 1.e-8)
        self.assertLessEqual(measured['max_accel_mps2'], 0.3 + 1.e-8)
        self.assertEqual(measured['stationary_samples'], 0)
        self.assertEqual(measured['reverse_samples'], 0)
        self.assertIsNone(entry['score_components']['texture'])
        self.assertEqual(route['validation']['native_validation_status'], 'pending')
        payload = { key:value for key,value in route.items() if key != 'sha256' }
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        self.assertEqual(route['sha256'], digest)

    def test_all_valid_candidates_are_returned_and_progress_counts_attempts(self):
        self.straight_map()
        progress = []
        result = planner.propose_routes(self.folder, {'candidates':3, 'count':1, 'duration_seconds':6,
                                                    'start_m':[1.0,0.1], 'heading_deg':0}, progress.append)
        self.assertEqual(len(result['routes']), 3)
        self.assertEqual([ item['attempted'] for item in progress ], [1,2,3])
        self.assertEqual(sorted(entry['candidate_index'] for entry in result['routes']), [0,1,2])
        self.assertGreaterEqual(result['routes'][0]['score'], result['routes'][1]['score'])

    def test_environment_route_climbs_steps_without_switching_to_overlapping_deck(self):
        from route_studio import regions
        self.straight_map(layers=2)
        source = self.folder/'native.bin'
        source.write_bytes(b'test survey')
        path = self.folder/'manifest.json'
        manifest = json.loads(path.read_text())
        manifest.update(id='survey',identity={'native_sha256':hashlib.sha256(source.read_bytes()).hexdigest()})
        path.write_text(json.dumps(manifest))
        # Two decks overlap for 8 m. The lower one continues up twenty 10 cm
        # steps, with a swept edge across each riser. Only it reaches both pins.
        lower = np.arange(401)
        upper = np.arange(80,161)
        x = np.r_[lower,upper]
        z = np.r_[np.clip((lower-60)//4,0,20)*10,np.full(len(upper),600)]
        points = np.column_stack((x*10,np.full(len(x),10),z))
        ends = np.r_[lower[1:],401+np.arange(1,len(upper))]
        def build(links):
            regions.export(self.folder,source,{'map_id':'survey'},points,np.ones(len(x),bool),
                           links,links-1,np.ones(len(links),bool),np.r_[lower*0,upper*0+1],points[:1])
        build(ends)
        config = {'candidates':1,'start_m':[1,.1],'waypoints':[[16,.1]],'heading_deg':0}
        route = planner.propose_routes(self.folder,config)['routes'][0]
        self.assertAlmostEqual(route['metrics']['elevation_change_m'],2,places=2)
        self.assertLessEqual(route['metrics']['max_accel_mps2'],.301)
        self.assertLessEqual(route['metrics']['max_speed_mps'],.501)
        self.assertEqual(route['metrics']['stationary_samples'],0)
        build(ends[ends!=104])
        with self.assertRaisesRegex(ValueError,'No connected region'):
            planner.propose_routes(self.folder,config)

    def test_unknown_gap_and_failed_native_edge_are_never_connected(self):
        for unknown in (True,False):
            with self.subTest(unknown=unknown):
                occupancy = np.ones((1,3,151), dtype=np.uint8)
                edges = np.ones(occupancy.shape + (2,), dtype=bool)
                if unknown:
                    occupancy[:,:,50] = 0
                else:
                    edges[:,:,50,0] = False
                self.write_map(occupancy, edges=edges)
                result = planner.propose_routes(self.folder, {'candidates':1, 'duration_seconds':10,
                                                            'start_m':[1.0,0.1], 'waypoints':[[10.0,0.1]]})
                self.assertEqual(result['routes'], [])
                self.assertIn('disconnected', result['rejections'][0]['reason'])

    def test_continuous_subsample_collision_checks_crossed_native_edges(self):
        self.write_map(np.ones((1,3,151), dtype=np.uint8))
        grid = planner._Grid(self.folder, planner._configuration({}))
        grid.edges[:,50,0] = False
        state = np.array([[5.02,0.1,0.0,0.5,0.0]])
        _,valid,_ = planner._advance(grid, state, np.array([[0.5,0.0]]), 0.2, planner._configuration({}))
        self.assertFalse(valid[0])

    def test_ambiguous_stacked_floor_requires_layer_and_exports_correct_height(self):
        self.straight_map(layers=2)
        with self.assertRaisesRegex(ValueError, 'multiple floors'):
            planner.propose_routes(self.folder, {'candidates':1, 'start_m':[1,0.1]})
        result = planner.propose_routes(self.folder, {'candidates':1, 'duration_seconds':6,
                                                    'start_m':[1,0.1], 'heading_deg':0, 'layer':1})
        self.assertEqual(len(result['routes']), 1)
        self.assertTrue(all(sample['pose']['location']['z'] == 700.0 for sample in result['routes'][0]['route']['samples']))
        self.assertEqual(result['routes'][0]['route']['validation']['map_layer'], 1)

    def test_short_map_rejects_instead_of_stationary_padding_or_reversing(self):
        self.straight_map(length=51)
        result = planner.propose_routes(self.folder, {'candidates':1, 'start_m':[1,0.1], 'heading_deg':0})
        self.assertEqual(result['routes'], [])
        self.assertIn('refusing stationary padding or reversing', result['rejections'][0]['reason'])

    def test_measured_grid_checksum_is_checked_before_planning(self):
        self.straight_map()
        manifest_path = self.folder/'manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['files']['grid_sha256'] = hashlib.sha256((self.folder/'grid.npz').read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest))
        planner._Grid(self.folder, planner._configuration({}))
        with (self.folder/'grid.npz').open('ab') as stream:
            stream.write(b'modified-cache')
        with self.assertRaisesRegex(ValueError, 'grid checksum mismatch'):
            planner.propose_routes(self.folder, {'candidates':1})

    def height_samples(self):
        return [
            {'index':i, 'timestamp_ns':i*100_000_000,
             'pose':{'location':{'x':i*3.0,'y':0.0,'z':100.0}, 'rotation':{'pitch':0.0,'yaw':0.0,'roll':0.0}}}
            for i in range(600)
        ]

    def test_grating_support_height_fit_preserves_trajectory_and_motion_limits(self):
        samples = self.height_samples()
        original = json.dumps(samples)
        native = np.array([ [sample['pose']['location'][axis] for axis in 'xyz'] for sample in samples ])
        native[1::2,2] += 7.2
        xyz,evidence = planner.fit_supported_height(samples, native, {})
        np.testing.assert_array_equal(xyz[:,:2], native[:,:2])
        self.assertEqual(json.dumps(samples), original)
        self.assertEqual(evidence['sigma_seconds'], 0.8)
        self.assertLess(evidence['max_support_deviation_m'], 0.2)
        self.assertLessEqual(evidence['motion_metrics']['max_speed_mps'], 0.5 + 1.e-3)
        self.assertLessEqual(evidence['motion_metrics']['max_accel_mps2'], 0.3 + 1.e-3)
        self.assertTrue(evidence['native_sweeps_required'])

    def test_true_excessive_floor_step_is_rejected_by_height_fit(self):
        samples = self.height_samples()
        native = np.array([ [sample['pose']['location'][axis] for axis in 'xyz'] for sample in samples ])
        native[300:,2] += 100.0
        with self.assertRaisesRegex(ValueError, '0.20m support tolerance'):
            planner.fit_supported_height(samples, native, {})

    def test_ninety_degree_bend_preserves_continuous_forward_motion_limits(self):
        row,col = np.mgrid[0:241,0:241]
        free = (((row >= 10) & (row <= 30) & (col >= 10) & (col <= 210))
                | ((col >= 190) & (col <= 210) & (row >= 10) & (row <= 230)))
        self.write_map(free, clearance=distance_transform_edt(free)[np.newaxis,:,:]*0.1)
        result = planner.propose_routes(self.folder, {'candidates':1, 'start_m':[2,2], 'heading_deg':0,
                                                    'waypoints':[[20,10]], 'seed':2})
        self.assertEqual(result['rejections'], [])
        route = result['routes'][0]['route']
        measured = planner.motion_metrics(route['samples'], 10)
        yaw = np.array([ sample['pose']['rotation']['yaw'] for sample in route['samples'] ])
        self.assertGreater(np.max(yaw), 80)
        self.assertLessEqual(measured['max_yaw_rate_deg_s'], 15.0 + 1.e-7)
        self.assertLessEqual(measured['max_yaw_accel_deg_s2'], 10.0 + 1.e-7)
        self.assertLessEqual(measured['max_accel_mps2'], 0.3 + 1.e-7)
        self.assertGreaterEqual(measured['min_turn_radius_m'], 0.8 - 2.e-4)
        self.assertEqual(measured['stationary_samples'], 0)
        self.assertEqual(measured['reverse_samples'], 0)
        self.assertTrue(all(sample['motion'] == 'forward' for sample in route['samples']))

    def test_invalid_configuration_is_rejected_before_loading_map(self):
        for config in ({'min_speed_mps':0}, {'duration_seconds':1.05}, {'heading_deg':float('nan')},
                       {'max_yaw_rate_deg_s':float('inf')}, {'candidates':0}, {'waypoints':[[1,2,3]]}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                planner.propose_routes(self.folder, config)


if __name__ == '__main__':
    unittest.main()
