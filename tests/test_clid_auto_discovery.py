# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

from contextlib import contextmanager
import json
import math
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_auto_discovery as discovery


class Frames:
    def __init__(self):
        self.begins = 0
        self.ends = 0
        self.active = False

    @contextmanager
    def begin_frame(self):
        if self.active:
            raise RuntimeError('Nested engine frame')
        self.active = True
        self.begins += 1
        yield

    @contextmanager
    def end_frame(self):
        self.ends += 1
        self.active = False
        yield


class AutoDiscoveryTests(unittest.TestCase):
    def candidate(self, index, x, yaw=0, location=None, split='train'):
        features = {'depth_q50_m':float(index + 1)}
        return {'id':str(index) + ':' + str(yaw), 'location_id':str(index) if location is None else location,
                'pose':{'location':{'x':float(x),'y':0.,'z':100.},'rotation':{'pitch':0.,'yaw':float(yaw),'roll':0.}},
                'split':split,'descriptor':{'features':features}}

    def test_area_grid_is_unchanged_by_duplicate_overlapping_actors(self):
        bounds = [(np.array([0.,0.,0.]),np.array([200.,200.,10.]))]
        first,total = discovery.grid_columns(bounds,100.,17,100)
        second,duplicate_total = discovery.grid_columns(bounds*30,100.,17,100)
        self.assertEqual(first,second)
        self.assertEqual(total,25)
        self.assertEqual(total,duplicate_total)
        self.assertEqual(first,discovery.grid_columns(bounds,100.,17,100)[0])

    def test_giant_background_uses_padded_compact_room_aoi(self):
        giant = (np.zeros(3),np.array([1.0e9,1.0e9,1.0e6]))
        room = (np.array([2000.,3000.,0.]),np.array([200.,200.,30.]))
        diagnostics = {}
        columns,total = discovery.grid_columns([giant,room],100.,17,256,padding_cm=1000.,diagnostics=diagnostics)
        self.assertEqual(total,625)
        self.assertEqual(len(columns),256)
        self.assertTrue(all(8 <= x <= 32 and 18 <= y <= 42 for x,y in columns))
        self.assertEqual(diagnostics['mode'],'compact_geometry_padded_aoi')
        self.assertEqual(diagnostics['large_bounds_count'],1)
        self.assertEqual(columns,discovery.grid_columns([giant]*30 + [room],100.,17,256,padding_cm=1000.)[0])

    def test_all_large_maps_use_bounded_connected_patches(self):
        diagnostics = {}
        columns,total = discovery.grid_columns([(np.zeros(3),np.array([1.0e9,1.0e9,10.]))],100.,19,256,diagnostics=diagnostics)
        self.assertEqual(len(columns),256)
        self.assertEqual(len(set(columns)),256)
        self.assertGreater(total,1.0e12)
        self.assertEqual(diagnostics['mode'],'all_large_union_hierarchy')
        points = [ {'cell':[x,y],'point_cm':[100*x,100*y,0.]} for x,y in columns ]
        supported,rejected = discovery.supported_components(points,100.,35.,8)
        self.assertEqual(len(supported),256)
        self.assertEqual(len(rejected),0)

    def test_rectangle_union_counts_overlap_once(self):
        bounds = [(np.array([0.,0.,0.]),np.array([200.,200.,10.])),
                  (np.array([200.,0.,0.]),np.array([200.,200.,10.]))]
        columns,total = discovery.grid_columns(bounds,100.,17,100)
        self.assertEqual(total,35)
        self.assertEqual(len(set(columns)),35)

    def test_layer_peeling_keeps_floor_below_roof_and_furniture(self):
        hits = [np.array([0.,0.,500.]),np.array([0.,0.,80.]),np.array([0.,0.,0.]),None]
        capture = mock.Mock()
        capture._line_trace.side_effect = [{ 'number':index } for index in range(4)]
        capture._hit_point_from_trace.side_effect = hits
        capture._hit_normal_from_trace.return_value = np.array([0.,0.,1.])
        result = discovery._floor_layers(object(),(0,0),600.,-100.,discovery._config({}),capture)
        self.assertEqual([row['point_cm'][2] for row in result],[500.,80.,0.])
        starts = [ call.args[1][2] for call in capture._line_trace.call_args_list ]
        self.assertEqual(starts,[600.,495.,75.,-5.])

    def test_support_graph_separates_floors_and_rejects_tiny_islands(self):
        points = []
        for z in (0.,300.):
            for x in range(3):
                for y in range(3):
                    points.append({'cell':[x,y],'point_cm':[100*x,100*y,z]})
        points.append({'cell':[12,12],'point_cm':[1200.,1200.,80.]})
        supported,rejected = discovery.supported_components(points,100.,35.,4)
        self.assertEqual(len(supported),18)
        self.assertEqual(len(rejected),1)
        self.assertEqual(len({point['support_component_id'] for point in supported}),2)
        self.assertTrue(all(point['support_component_cells']==9 for point in supported))

    def test_dense_descriptors_preserve_invalid_and_censored_information(self):
        depth = np.tile(np.array([np.nan,0.,1.,2.,20.,np.inf],dtype=np.float32),(16,80))
        descriptor = discovery.dense_descriptor(depth)
        values = descriptor['features']
        self.assertEqual(values['valid_depth_fraction'],0.5)
        self.assertEqual(values['depth_q50_m'],2.)
        self.assertAlmostEqual(values['within_2m_fraction'],2.0/3.0)
        self.assertAlmostEqual(values['censored_depth_fraction'],1.0/3.0)
        self.assertIsNone(values['depth_iqr_m'])
        with self.assertRaises(ValueError):
            discovery.dense_descriptor(np.zeros((32,32)))

    def test_low_resolution_does_not_invent_comparable_edge_density(self):
        self.assertIsNone(discovery.dense_descriptor(np.ones((30,48)))['features']['relative_depth_edge_fraction'])
        self.assertEqual(discovery.dense_descriptor(np.ones((300,480)))['features']['relative_depth_edge_fraction'],0.)

    def test_real_room_headroom_rejects_low_service_voids(self):
        import clid_sim_capture as capture
        config = discovery._config({})
        walls = [np.array([400*math.cos(a),400*math.sin(a),100.]) for a in np.linspace(0,2*math.pi,8,endpoint=False)]
        for ceiling_z,expected in ((150.,False),(200.,True),(250.,True)):
            with mock.patch.object(capture,'_line_trace',return_value={}), \
                    mock.patch.object(capture,'_hit_point_from_trace',side_effect=[np.array([0.,0.,ceiling_z])] + walls), \
                    mock.patch.object(capture,'_hit_normal_from_trace',return_value=np.array([0.,0.,-1.])):
                evidence = discovery._interior(object(),np.zeros(3),config,capture)
            self.assertEqual(evidence['accepted'],expected)
            self.assertEqual(evidence['ceiling']['minimum_room_headroom_cm'],200.)

    def test_height_gate_measures_actual_support_not_constructed_pose(self):
        candidate = self.candidate(0,0)
        probe = mock.Mock()
        probe._floor.return_value = (np.array([0.,0.,75.]),np.array([0.,0.,1.]),{})
        accepted,evidence = discovery._live_height(probe,candidate,np.zeros(3),discovery._config({}),{})
        self.assertFalse(accepted)
        self.assertEqual(evidence['observed_height_cm'],25.)
        probe._floor.return_value = (np.zeros(3),np.array([0.,0.,1.]),{})
        self.assertTrue(discovery._live_height(probe,candidate,np.zeros(3),discovery._config({}),{})[0])

    def test_local_geometry_failure_is_distinct_from_broken_depth_channel(self):
        self.assertEqual(discovery._depth_failure_kind({'depth_meters':np.full((8,8),0.3)},{}),'backend_invalid')
        self.assertEqual(discovery._depth_failure_kind({'depth_meters':np.full((8,8),np.nan)},{}),'backend_invalid')
        varied = np.tile(np.linspace(1,5,8),(8,1))
        self.assertEqual(discovery._depth_failure_kind({'depth_meters':varied},{}),'local_geometry_disagreement')

    def test_support_queries_are_batched_without_changing_point_order(self):
        config = discovery._config({'max_qualified_locations':24,'max_scout_locations':8,'target_count':2,
                                    'frame_batch_size':4,'split_boundary_buffer_m':0})
        points = [{'cell':[i,0],'point_cm':[100*i,0.,0.]} for i in range(10)]
        frames = Frames()
        with mock.patch.object(discovery,'_support_footprint',return_value=(True,[])), \
                mock.patch.object(discovery,'_interior',return_value={'accepted':True}):
            qualified,rejected = discovery._qualify_support(frames,object(),points,'sewer',config,object(),time.monotonic() + 10)
        self.assertEqual([point['cell'][0] for point in qualified],list(range(10)))
        self.assertEqual((frames.begins,frames.ends),(3,3))
        self.assertEqual(rejected,[])

    def test_preparation_cache_rejects_changed_identity_and_corruption(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'floor-preparation.json'
            discovery._save_preparation_cache(path,'map-rig-profile-config-source',{'supported':[{'point_cm':[0.,0.,0.]}]})
            self.assertEqual(discovery._preparation_cache(path,'map-rig-profile-config-source')['supported'][0]['point_cm'],[0.,0.,0.])
            with self.assertRaises(ValueError):
                discovery._preparation_cache(path,'different-map-or-rig')
            value = json.loads(path.read_text())
            value['payload']['supported'][0]['point_cm'][2] = 75.
            path.write_text(json.dumps(value))
            with self.assertRaises(ValueError):
                discovery._preparation_cache(path,'map-rig-profile-config-source')

    def test_selection_never_counts_yaws_as_distinct_locations(self):
        candidates = [self.candidate(0,0,yaw=0),self.candidate(0,0,yaw=90),self.candidate(1,200),self.candidate(2,400)]
        references = [{'scene_path':str(i),'features':{'depth_q50_m':float(i + 1)}} for i in range(3)]
        policy = {'depth_q50_m':{'weight':1.,'robust_scale':1.}}
        selected,reserve = discovery.select_candidates(candidates,references,policy,3,150.)
        self.assertEqual(len(selected),3)
        self.assertEqual(len({row['location_id'] for row in selected}),3)
        self.assertEqual(len(reserve),0)

    def test_selection_excludes_previously_captured_locations_and_near_views(self):
        existing = [self.candidate(0,0)]
        candidates = [self.candidate(0,0),self.candidate(1,100),self.candidate(2,250),self.candidate(3,500)]
        references = [{'features':{'depth_q50_m':2.}}]
        policy = {'depth_q50_m':{'weight':1.,'robust_scale':1.}}
        selected,_ = discovery.select_candidates(candidates,references,policy,2,150.,existing)
        self.assertEqual([row['location_id'] for row in selected],['2','3'])

    def test_selection_separates_neighboring_split_blocks(self):
        candidates = [self.candidate(0,0,split='train'),self.candidate(1,200,split='validation'),self.candidate(2,500,split='validation')]
        references = [{'features':{'depth_q50_m':1.}},{'features':{'depth_q50_m':2.}}]
        policy = {'depth_q50_m':{'weight':1.,'robust_scale':1.}}
        selected,_ = discovery.select_candidates(candidates,references,policy,2,150.)
        self.assertEqual([row['location_id'] for row in selected],['0','2'])

    def test_similar_images_require_position_heading_and_depth_agreement(self):
        a = self.candidate(0,0)
        b = self.candidate(1,200)
        a['view_signature'] = b['view_signature'] = discovery._image_signature(np.ones((40,64,3)))
        b['descriptor']['features']['depth_q50_m'] = 1.0
        self.assertTrue(discovery._same_view(a,b))
        b['pose']['rotation']['yaw'] = 90
        self.assertFalse(discovery._same_view(a,b))

    def test_failed_query_completes_exactly_one_frame(self):
        instance = Frames()
        def fail():
            raise ValueError('expected planning failure')
        with self.assertRaises(ValueError):
            discovery._query(instance,fail)
        self.assertEqual((instance.begins,instance.ends),(1,1))
        self.assertFalse(instance.active)

    def test_region_assignment_and_buffer_are_stable(self):
        config = discovery._config({})
        first = discovery._region([500.,500.,0.],'sewer',config)
        self.assertEqual(first,discovery._region([500.,500.,0.],'sewer',config))
        self.assertTrue(first[2])
        self.assertFalse(discovery._region([0.,500.,0.],'sewer',config)[2])

    def test_configuration_fails_closed_for_invalid_limits(self):
        for config in ({'grid_spacing_m':0},{'camera_height_m':float('nan')},{'dense_headings_per_location':9},{'max_scout_locations':2}):
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    discovery._config(config)

    def test_complete_discovery_uses_dense_callback_outside_frames_and_reuses_catalog(self):
        import clid_sim_capture as capture
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile = root/'target-profile.json'
            profile.write_text(json.dumps({'records_file':'references.json','matching_policy_proposal':{'features':{'depth_q50_m':{'weight':1.,'robust_scale':1.}}}}))
            (root/'references.json').write_text(json.dumps({'records':[{'scene_path':'real-a','features':{'depth_q50_m':2.}},{'scene_path':'real-b','features':{'depth_q50_m':4.}}]}))
            instance = Frames()
            bounds = [(np.array([300.,300.,0.]),np.array([300.,300.,10.]))]
            def floors(game, xy, top, bottom, config, module):
                return [{'point_cm':[float(xy[0]),float(xy[1]),0.],'normal':[0.,0.,1.]}]
            def scout(candidate):
                self.assertFalse(instance.active)
                return {'depth_meters':np.tile(np.linspace(1.,5.,480,dtype=np.float32),(300,1)),
                        'provenance':{'depth_validation':{'accepted':True,'correspondences':5}}}
            callback = mock.Mock(side_effect=scout)
            interior = {'accepted':True,'horizontal':{'rays':[
                {'heading_degrees':0.,'distance_cm':285.},
                {'heading_degrees':45.,'distance_cm':300.},
                {'heading_degrees':90.,'distance_cm':400.},
                {'heading_degrees':135.,'distance_cm':500.},
            ]}}
            config = {'target_count':2,'max_columns':49,'minimum_component_cells':4,'max_scout_locations':6,'split_boundary_buffer_m':0,'camera_height_m':1.5}
            with mock.patch.object(discovery,'_colliding_bounds',return_value=bounds), \
                    mock.patch.object(discovery,'_floor_layers',side_effect=floors), \
                    mock.patch.object(discovery,'_support_footprint',return_value=(True,[])), \
                    mock.patch.object(discovery,'_interior',return_value=interior), \
                    mock.patch.object(capture,'RecordedPathRuntimeEvidence') as probe:
                def gate(name,candidate,thresholds):
                    # The first two cheap-ranked directions are blocked. A
                    # location remains useful when later directions pass.
                    blocked = name == 'left_near_plane' and candidate['pose']['rotation']['yaw'] in (0.,45.)
                    return not blocked,{}
                probe.return_value.check.side_effect = gate
                probe.return_value._floor.side_effect = lambda location:(np.array([location[0],location[1],0.]),np.array([0.,0.,1.]),{})
                catalog = discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'discovery',scout_callback=callback,calibration={'test':True},config=config)
                self.assertEqual(catalog['status'],'complete')
                self.assertEqual(len(catalog['selected']),2)
                self.assertEqual(len({row['location_id'] for row in catalog['selected']}),2)
                self.assertEqual(len(catalog['selected'][0]['clearance_evidence']),len(discovery.GATE_NAMES))
                self.assertTrue(all(row['pose']['location']['z']==150. for row in catalog['selected']))
                self.assertTrue(all(row['pose']['rotation']['yaw'] in (90.,135.) for row in catalog['candidates']))
                self.assertEqual(catalog['scouted_location_count'],6)
                self.assertGreater(catalog['qualified_location_count'],catalog['scouted_location_count'])
                self.assertEqual(instance.begins,instance.ends)
                calls,frames = callback.call_count,instance.begins
                restored = discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'discovery',scout_callback=callback,calibration={'test':True},config=config)
                self.assertEqual(restored['selected'],catalog['selected'])
                self.assertEqual(callback.call_count,calls)
                self.assertEqual(instance.begins,frames)
                with self.assertRaisesRegex(ValueError,'inputs differ'):
                    discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'discovery',scout_callback=callback,calibration={'test':True},config=config,existing=[self.candidate(9,2000)])
                content_config = dict(config,require_content_validation=True,content_policy_sha256='fixed-content-policy')
                with self.assertRaisesRegex(ValueError,'content validation'):
                    discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'missing-content',scout_callback=callback,calibration={'test':True},config=content_config)
                def blank_scout(candidate):
                    return dict(scout(candidate),content_validation={'passed':False,'reason':'dominant_blank_plane'})
                with self.assertRaises(discovery.DiscoveryCapacityError):
                    discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'blank-content',scout_callback=blank_scout,calibration={'test':True},config=content_config)
                blank_catalog = json.loads((root/'blank-content/catalog.json').read_text())
                self.assertEqual(blank_catalog['candidates'],[])
                self.assertGreater(blank_catalog['rejection_counts']['scene_content'],0)
                profile.write_text(profile.read_text() + ' ')
                with self.assertRaises(ValueError):
                    discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'discovery',scout_callback=callback,calibration={'test':True},config=config)
                missing_validation = mock.Mock(return_value={'depth_meters':np.full((300,480),0.3,dtype=np.float32)})
                with self.assertRaisesRegex(ValueError,'omitted'):
                    discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'missing-validation',scout_callback=missing_validation,calibration={'test':True},config=config)
                self.assertEqual(missing_validation.call_count,1)
                wrong_depth = mock.Mock(return_value={'depth_meters':np.full((300,480),0.3,dtype=np.float32),'depth_validation':{'accepted':False,'reason':'known_wrong_native_channel'}})
                with self.assertRaisesRegex(RuntimeError,'fixed limit'):
                    discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'wrong-depth',scout_callback=wrong_depth,calibration={'test':True},config=config)
                rejected_catalog = json.loads((root/'wrong-depth'/'catalog.json').read_text())
                self.assertEqual(wrong_depth.call_count,3)
                self.assertEqual(len(rejected_catalog['candidates']),0)
                self.assertEqual(rejected_catalog['rejection_counts']['dense_depth_collision_disagreement'],3)
                self.assertEqual(instance.begins,instance.ends)
                self.assertFalse(instance.active)
                local_calls = [0]
                def local_then_valid(candidate):
                    local_calls[0] += 1
                    result = scout(candidate)
                    if local_calls[0] <= 3:
                        result['provenance']['depth_validation'] = {'accepted':False,'failure_kind':'local_geometry_disagreement'}
                    return result
                local_catalog = discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'local-failures',scout_callback=local_then_valid,calibration={'test':True},config=config)
                self.assertEqual(local_catalog['status'],'complete')
                self.assertEqual(local_catalog['rejection_counts']['dense_depth_collision_disagreement'],3)
                self.assertEqual(len(local_catalog['selected']),2)
                with mock.patch.object(discovery,'_colliding_bounds',side_effect=AssertionError('cached bounds should be reused')), \
                        mock.patch.object(discovery,'_floor_layers',side_effect=AssertionError('cached floor scan should be reused')):
                    recovered = discovery.discover(instance,object(),{'environment_id':'sewer','map_path':'/Game/Test'},profile,root/'wrong-depth',scout_callback=callback,calibration={'test':True},config=config)
                self.assertEqual(recovered['status'],'complete')
                self.assertTrue(recovered['preparation_cache']['floor_reused'])
                self.assertTrue(recovered['preparation_cache']['support_reused'])


if __name__ == '__main__':
    unittest.main()
