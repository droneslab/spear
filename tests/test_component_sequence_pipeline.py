# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import contextlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import component_sequence_pipeline as pipeline
from spear_component_sequence import ComponentSequence, CONTRACT, CALIBRATION


class Query:
    def camera_point(self,p,h):
        return np.asarray(p) + [0,0,h]

    def clear(self,a,b):
        return True


class PipelineTests(unittest.TestCase):
    def test_stereo_depth_checks_disputed_region(self):
        from component_sequence_audit import stereo_depth_evidence
        camera = dict(K=[[1450,0,960],[0,1450,600],[0,0,1]],D=[0.]*5)
        rig = dict(cameras=dict(flir_left=camera,flir_right=camera),
                   R_left_to_right=np.eye(3),T_left_to_right_m=[-.16,0,0])
        z = np.broadcast_to(np.linspace(3,6,1200,dtype=np.float32)[:,None],(1200,1920))
        rays = []
        for y in range(1,10):
            for x in range(1,10):
                u,v = round(x/10*1919),round(y/10*1199)
                rays.append(dict(pixel_xy=[u,v],collision_depth_m=2 if y<=4 else z[v,u],rendered_depth_m=z[v,u]))
        receipt = dict(samples=rays,method='dense_9x9_depth_retry_v1')
        arrays = dict(left_depth=z,right_depth=z.copy())
        evidence = stereo_depth_evidence(arrays,rig,'left',receipt)
        self.assertEqual(evidence['disputed']['matches'],36)
        for ray in rays[:36]:
            u,v = ray['pixel_xy']
            arrays['right_depth'][v,round(u-232/z[v,u])] = 8
        with self.assertRaisesRegex(ValueError,'Stereo depth disagreement'):
            stereo_depth_evidence(arrays,rig,'left',receipt)

        edge = stereo_depth_evidence(arrays,rig,'left',receipt,footprint=True)['disputed']
        self.assertEqual(edge['nearest_matches'],0)
        self.assertEqual(edge['edge_matches'],36)
        for ray in rays[:36]:
            u,v = ray['pixel_xy']
            x = int(np.floor(u-232/z[v,u]))
            arrays['right_depth'][v:v+2,x:x+2] = 8
        with self.assertRaisesRegex(ValueError,'Stereo depth disagreement'):
            stereo_depth_evidence(arrays,rig,'left',receipt,footprint=True)

    def test_depth_retry_rechecks_same_image_and_audits_grid(self):
        from clid_scout_session import compare_depth_samples
        from component_sequence_audit import depth_receipt
        rays = [dict(pixel_xy=[round(x/10*1919),round(y/10*1199)],collision_depth_m=2.,rendered_depth_m=2.)
                for x in range(1,10) for y in range(1,10)]
        for ray in rays[:4]:
            ray['rendered_depth_m'] = 5.
        with tempfile.TemporaryDirectory() as directory:
            scout = SimpleNamespace(output=Path(directory),validate_depth=mock.Mock(return_value=compare_depth_samples(rays)))
            data = dict(provenance=dict(depth_validation=compare_depth_samples(rays[:9])),depth_meters=object())
            candidate = dict(id='172')
            pipeline.check_capture_depth(scout,candidate,data)
            self.assertIs(scout.validate_depth.call_args.args[1],data['depth_meters'])
            result = data['provenance']['depth_validation']
            self.assertFalse(result['initial_check']['accepted'])
            depth_receipt(result)
            result['samples'] = rays[:26]
            with self.assertRaises(ValueError):
                depth_receipt(result)
            scout.validate_depth.return_value = compare_depth_samples(rays[:26])
            data['provenance']['depth_validation'] = compare_depth_samples(rays[:9])
            with self.assertRaisesRegex(ValueError,'insufficient_dense'):
                pipeline.check_capture_depth(scout,candidate,data)
            scout.validate_depth.reset_mock()
            data['provenance']['depth_validation'] = compare_depth_samples([])
            with self.assertRaisesRegex(ValueError,'backend_invalid'):
                pipeline.check_capture_depth(scout,candidate,data)
            scout.validate_depth.assert_not_called()
            self.assertEqual(len(list(Path(directory).glob('172-depth-check-*.json'))),3)

    def route(self):
        samples = pipeline.route_samples([[0,0,100],[3000,0,100]],1,10,0.5,1,Query())
        value = {'contract':pipeline.ROUTE_CONTRACT,'duration_seconds':1,'fps':10,'samples':samples}
        value['sha256'] = pipeline.digest(value)
        return value

    def test_exact_timestamped_route_and_collision_rejection(self):
        r = self.route()
        self.assertEqual(len(r['samples']),10)
        self.assertEqual(r['samples'][-1]['timestamp_ns'],900000000)
        q = Query()
        q.clear = lambda a,b:False
        with self.assertRaises(ValueError):
            pipeline.route_samples([[0,0,100],[3000,0,100]],1,10,0.5,1,q)

    def test_generated_document_unreal_coordinate_casing(self):
        document = {'samples':[{'camera':{'camera_location':{'X':1,'Y':2,'Z':3}}}]}
        self.assertEqual(pipeline.document_points(document),[[1,2,3]])

    def test_present_but_unusable_navmesh_uses_floor_fallback(self):
        args = SimpleNamespace(map='sewer',duration=3,speed=0.5,height=1,timeout=30)
        env = SimpleNamespace(map_path='/Game/Test')
        document = {'samples':[]}
        failure = RuntimeError('Only0m of safe connected route after256 attempts')
        with mock.patch('generate_camera_route.generate_document',side_effect=[failure,document]) as generate, mock.patch.object(pipeline.FloorNavigation,'__init__',return_value=None):
            query,result = pipeline.generate_with_fallback(Query(),None,None,{},args,env,0)
            self.assertIsInstance(query,pipeline.FloorNavigation)
            self.assertIs(result,document)
            self.assertEqual(generate.call_count,2)


    def test_connected_start_selection_discards_isolated_floor(self):
        self.assertEqual(pipeline.largest_component(6,[(1,2),(2,3),(4,5)]),[1,2,3])
        self.assertEqual(pipeline.largest_component(0,[]),[])

    def test_failed_floor_candidate_does_not_rescan_next_seed(self):
        args = SimpleNamespace(map='sewer',duration=3,speed=0.5,height=1,timeout=30)
        env = SimpleNamespace(map_path='/Game/Test')
        nav = Query()
        failure = RuntimeError('Only0m of safe connected route after256 attempts')
        with mock.patch('generate_camera_route.generate_document',side_effect=[failure,failure,{'samples':[]}]), mock.patch.object(pipeline.FloorNavigation,'__init__',return_value=None) as constructor:
            with self.assertRaises(RuntimeError):
                pipeline.generate_with_fallback(nav,None,None,{},args,env,0)
            pipeline.generate_with_fallback(nav,None,None,{},args,env,1)
            self.assertEqual(constructor.call_count,1)

    def test_textured_corridor_route_is_distinct_from_static_object_gate(self):
        data = {'depth_meters':np.ones((12,16)), 'provenance':{'depth_validation':{'accepted':True}}}
        assessment = {'passed':False,'metrics':{'appearance':{'has_signal':True,'edge_fraction':0.1,'texture_tile_coverage':0.5}}}
        self.assertTrue(pipeline.route_observability(data,assessment)['passed'])
        self.assertFalse(assessment['passed'])
        assessment['metrics']['appearance']['has_signal'] = False
        self.assertFalse(pipeline.route_observability(data,assessment)['passed'])
        assessment['metrics']['appearance']['has_signal'] = True
        data['provenance']['depth_validation']['accepted'] = False
        self.assertFalse(pipeline.route_observability(data,assessment)['passed'])

    def test_runtime_collision_receipt_rejects_blocked_segment(self):
        query = Query()
        query.radius_cm = 46.5
        pose = self.route()['samples'][0]['pose']
        previous = np.array([-100,0,100])
        receipt = pipeline.runtime_collision_check(query,pose,previous,100)
        self.assertTrue(receipt['accepted'])
        self.assertTrue(receipt['segment_checked'])
        query.clear = lambda a,b: np.array_equal(a,b)
        with self.assertRaises(ValueError):
            pipeline.runtime_collision_check(query,pose,previous,100)

    def test_narrow_corner_uses_in_place_turn_without_cutting_obstacle(self):
        query = Query()
        query.clear = lambda a,b: all(abs(p[1])<1.e-6 or abs(p[0]-1500)<1.e-6 for p in (a,b))
        samples = pipeline.route_samples([[0,0,100],[1500,0,100],[1500,1500,100]],60,10,0.5,1,query)
        self.assertEqual(len(samples),600)
        self.assertTrue(any(s.get('motion')=='turn' for s in samples))
        yaws = np.unwrap(np.radians([s['pose']['rotation']['yaw'] for s in samples]))
        self.assertLessEqual(np.max(abs(np.diff(yaws)))*10, np.radians(60)+1.e-7)
        xyz = np.array([[s['pose']['location'][k] for k in 'xyz'] for s in samples])
        self.assertLessEqual(np.max(np.linalg.norm(np.diff(xyz,axis=0),axis=1))*10,50.0001)

    def test_support_sphere_recovers_grating_without_accepting_wall(self):
        query = pipeline.CollisionQueries.__new__(pipeline.CollisionQueries)
        query.game = None
        query.support_counts = {}
        query.capture = SimpleNamespace(_line_trace=lambda *a:None,_sphere_trace=lambda *a:True,
            _hit_point_from_trace=lambda hit:np.array([5,0,0]) if hit else None,
            _hit_normal_from_trace=lambda hit:np.array([0,0,1]) if hit else None)
        np.testing.assert_array_equal(query.raw_camera_point(np.array([0,0,0]),100),[0,0,100])
        self.assertEqual(query.support_probe,'support_sphere_10cm')
        query.capture._hit_normal_from_trace = lambda hit:np.array([1,0,0]) if hit else None
        self.assertIsNone(query.raw_camera_point(np.array([0,0,0]),100))

    def test_route_changes_are_rejected_without_replanning(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/'route.json'
            value = self.route()
            p.write_text(json.dumps(value))
            self.assertEqual(pipeline.load_route(p),value)
            value['samples'][0]['pose']['location']['x'] = 1
            p.write_text(json.dumps(value))
            with self.assertRaises(ValueError):
                pipeline.load_route(p)

    def test_plane_depth_normals_and_invalid_mask(self):
        depth = np.full((8,12),2,dtype=np.float32)
        depth[0,0] = np.nan
        z,mask,normals = pipeline.geometry(depth,{'K':[[10,0,6],[0,10,4],[0,0,1]],'D':[0,0,0,0,0]})
        self.assertEqual(mask[0,0],0)
        self.assertEqual(z[0,0],0)
        np.testing.assert_allclose(normals[4,6],[0,0,-1],atol=1.e-4)

    def test_native_reader_renders_without_hardware_bag_and_checks_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            values = {k:np.full((4,6,8),0.1 if k=='A' else 0,dtype=np.float32) for k in ('A','F','C1','C2')}
            np.savez(root/'left.npz',**values)
            entry = {'path':'left.npz','sha256':pipeline.parents.sha256_file(root/'left.npz')}
            manifest = {'contract':CONTRACT,'status':'complete','image_size':[16,12],'response':CALIBRATION,
                        'frames':[{'index':0,'timestamp_ns':0,'artifacts':{'left_components':entry}}]}
            pipeline.write_json(root/'manifest.json',manifest)
            sequence = ComponentSequence(root)
            raw = sequence.render(0,'left',0.5,4000)
            self.assertEqual(raw.shape,(12,16))
            self.assertEqual(raw.dtype,np.uint16)
            (root/'left.npz').write_bytes(b'corrupt')
            with self.assertRaises(ValueError):
                ComponentSequence(root)

    def test_payload_validation_requires_both_eyes_and_unit_normals(self):
        arrays = {}
        for eye in ('left','right'):
            arrays[eye+'_components'] = {k:np.zeros((4,4,6),np.float32) for k in ('A','F','C1','C2')}
            arrays[eye+'_reference'] = np.zeros((8,12),np.uint16)
            arrays[eye+'_depth'] = np.ones((8,12),np.float32)
            arrays[eye+'_valid'] = np.ones((8,12),np.uint8)
            arrays[eye+'_normals'] = np.zeros((8,12,3),np.float16)
            arrays[eye+'_normals'][:,:,2] = -1
        pipeline.validate_frame(arrays,[12,8])
        arrays['right_normals'] *= 2
        with self.assertRaises(ValueError):
            pipeline.validate_frame(arrays,[12,8])

    def test_floor_graph_does_not_connect_cells_across_blocked_edge(self):
        query = pipeline.FloorNavigation.__new__(pipeline.FloorNavigation)
        query.nodes = np.array([[0,0,0],[100,0,0],[200,0,0]],float)
        query.height_cm = 100
        query.check = lambda:None
        query.camera_point = lambda p,h:p+[0,0,h]
        query.clear = lambda a,b:not (min(a[0],b[0]) < 150 < max(a[0],b[0]))
        self.assertIsNone(query.path(query.nodes[0],query.nodes[-1]))
        query.clear = lambda a,b:True
        query.edge_cache.clear()
        self.assertEqual(len(query.path(query.nodes[0],query.nodes[-1])),3)


    def test_interruption_resume_and_finished_resume_does_not_open_runtime(self):
        class Backend:
            calls = []
            fail = True
            def __init__(self,*args):
                pass
            def frame(self,sample,qa):
                self.calls.append(sample['index'])
                if self.fail and sample['index']==2:
                    raise RuntimeError('interrupted')
                return {'left_reference':np.zeros((4,4),np.uint16)}, {'qa':[]}
            def close(self):
                pass
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            route = root/'route.json'
            route.write_text(json.dumps(self.route()))
            args = SimpleNamespace(route=route,output=root/'data',resume=False,rig=root,max_seconds=60,
                                   minimum_free_bytes=1,max_bytes=10000000)
            with mock.patch.object(pipeline,'lock',return_value=contextlib.nullcontext()), mock.patch.object(pipeline,'validate_frame'), mock.patch.object(pipeline,'identity',return_value={'test':'frozen'}), mock.patch('sewer_stereo_raw.load_calibration',return_value={}):
                with self.assertRaises(RuntimeError):
                    pipeline.collect(args,Backend)
                self.assertEqual(len(ComponentSequence(args.output,False).frames),2)
                prefix = (args.output/'frames/000000/left_reference.npy').read_bytes()
                Backend.fail = False
                args.resume = True
                pipeline.collect(args,Backend)
                self.assertEqual(len(ComponentSequence(args.output).frames),10)
                self.assertEqual(prefix,(args.output/'frames/000000/left_reference.npy').read_bytes())
                with mock.patch.object(pipeline,'Runtime',side_effect=AssertionError):
                    pipeline.collect(args,lambda *a: (_ for _ in ()).throw(AssertionError()))
                self.assertEqual(Backend.calls.count(0),1)

    def test_pause_before_capture_opens_no_runtime_and_resumes(self):
        class Backend:
            def __init__(self,*args):
                pass
            def frame(self,sample,qa):
                return {'left_reference':np.zeros((4,4),np.uint16)}, {'qa':[]}
            def close(self):
                pass
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            route = root/'route.json'
            route.write_text(json.dumps(self.route()))
            control = root/'control.json'
            control.write_text(json.dumps({'pause_after':'position'}))
            args = SimpleNamespace(route=route,output=root/'data',resume=False,rig=root,max_seconds=60,
                minimum_free_bytes=1,max_bytes=10000000,control_file=control)
            with mock.patch.object(pipeline,'lock',return_value=contextlib.nullcontext()), mock.patch.object(pipeline,'validate_frame'), mock.patch.object(pipeline,'identity',return_value={'test':'frozen'}), mock.patch('sewer_stereo_raw.load_calibration',return_value={}):
                pipeline.collect(args,lambda *a: (_ for _ in ()).throw(AssertionError('Runtime opened during initial pause')))
                manifest = json.loads((args.output/'manifest.json').read_text())
                self.assertEqual(manifest['status'],'paused')
                self.assertEqual(len(manifest['frames']),0)
                control.write_text('{}')
                args.resume = True
                pipeline.collect(args,Backend)
                self.assertEqual(len(ComponentSequence(args.output).frames),10)

    def test_perfect_quality_metrics_are_finite_json_with_explicit_infinity_flag(self):
        image = np.zeros((8,12),np.uint16)
        renderer = SimpleNamespace(display_bayer=lambda x:np.zeros((8,12,3),np.uint8))
        result = pipeline.qa_statistics(image,image,renderer)
        self.assertTrue(result['raw_byte_identical'])
        self.assertIsNone(result['raw_psnr_db'])
        self.assertTrue(result['display_byte_identical'])
        self.assertEqual(result['display_ssim'],1)
        json.dumps(result,allow_nan=False)

    def test_cached_geometry_maps_preserve_depth_masks_and_normals(self):
        camera = {'K':[[10,0,6],[0,10,4],[0,0,1]],'D':[.02,-.01,0,0,0]}
        depth = np.full((8,12),2,np.float32)
        depth[:,6:] = 3
        depth[0,0] = np.nan
        expected = pipeline.geometry(depth,camera)
        rays = pipeline.geometry_rays(camera,12,8)
        actual = pipeline.geometry(depth,camera,rays=rays)
        for a,b in zip(expected,actual):np.testing.assert_array_equal(a,b)
        with self.assertRaises(ValueError):pipeline.geometry(depth,camera,rays=rays[:1])


if __name__ == '__main__':
    unittest.main()
