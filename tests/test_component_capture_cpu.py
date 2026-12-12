# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import contextlib
import json
import hashlib
import tempfile
from pathlib import Path
import sys
import unittest
from unittest import mock
from types import SimpleNamespace

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import component_sequence_benchmark as benchmark
import sequence_sampling
import stereo_capture_session as capture


class CaptureTests(unittest.TestCase):
    def replay(self):
        width,height = 16,12
        yy,xx = np.indices((height,width),dtype=np.float32)
        warps = {eye:{'width':width,'height':height,'K':np.eye(3),'map_x':xx,'map_y':yy,'render_scale':1} for eye in ('left','right')}
        rng = np.random.default_rng(5)
        buffers = {eye:rng.random((height,width,4),dtype=np.float32).astype('<f2') for eye in warps}
        return buffers,warps

    def test_mean_preserves_every_pixel_and_constituent_hash(self):
        buffers,warps = self.replay()
        old = sequence_sampling.capture_mean(benchmark.ReplaySession(buffers,warps),{},50,8)
        new = sequence_sampling.capture_mean(benchmark.ReplaySession(buffers,warps),{},50,8,original_only=True)
        benchmark.same_replay_outputs(old,new)
        self.assertEqual(old[3]['constituent_array_sha256'],new[3]['constituent_array_sha256'])
        new[2]['left'][0,0,0] += 1
        with self.assertRaises(ValueError):benchmark.same_replay_outputs(old,new)

    def test_mean_rejects_repeated_transactions(self):
        buffers,warps = self.replay()
        session = benchmark.ReplaySession(buffers,warps)
        original = session.capture
        def repeat(*args,**kwargs):
            linear,record,pixels = original(*args,**kwargs)
            record['transaction_identity'] = 1
            return linear,record,pixels
        session.capture = repeat
        with self.assertRaises(ValueError):sequence_sampling.capture_mean(session,{},50,8,original_only=True)

    def test_discard_still_reads_both_eyes_and_checks_evidence(self):
        buffers,warps = self.replay()
        session = capture.StereoCaptureSession.__new__(capture.StereoCaptureSession)
        frame_calls = []
        @contextlib.contextmanager
        def frame(name):
            frame_calls.append(name)
            yield
        session.instance = SimpleNamespace(begin_frame=lambda:frame('begin'),end_frame=lambda **kwargs:frame('end'))
        session.game,session.calibration,session.controls = None,{},SimpleNamespace()
        session.warps = warps
        session.sensors = dict.fromkeys(warps,object())
        session.components = {eye:mock.Mock() for eye in warps}
        for eye,c in session.components.items():c.read_pixels.return_value = {'arrays':{'data':buffers[eye]}}
        session.descs = dict.fromkeys(warps,[{}])
        session.flashlight = mock.Mock()
        session.spot = mock.Mock()
        values = {'Intensity':50,'IntensityUnits':'Candelas','InnerConeAngle':26,'OuterConeAngle':30}
        session.spot.get_property_value.side_effect = lambda key,**kwargs:values.get(key,0)
        session.volumes = []
        session.power_response_path,session.power_response,session.matched_profile = None,None,None
        session._select_beacon_profile = lambda:False
        events = []
        session.timing_callback = lambda name,seconds:events.append((name,seconds))
        pose = {'location':{'x':0,'y':0,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}}
        rig = {eye:pose for eye in ('left','right','light')}
        evidence = ({},{'capture_transaction_identity':1,'engine_frame_identity':1},{},{'actual':0},{})
        with contextlib.ExitStack() as stack:
            for target,value in [('capture.stereo.stereo_eye_poses',rig),('capture.beacon_power_response.intensity',50),('capture._configure_projection',{}),('capture._capture_evidence',evidence),('capture.orbit.read_world_transform',{}),('capture.orbit.make_transform_delta',{'translation_verdict':'pass','rotation_verdict':'pass'})]:
                stack.enter_context(mock.patch(target.replace('capture.','stereo_capture_session.',1),return_value=value))
            for target in ('replay.align_structured_scene_capture','orbit.set_light_enabled','orbit.capture_scene','quality.require_light','matched_beacon.require_cones'):
                stack.enter_context(mock.patch('stereo_capture_session.' + target))
            warp = stack.enter_context(mock.patch('stereo_capture_session.stereo.warp_linear_rgb',side_effect=lambda image,warp:image[...,:3]))
            completion = stack.enter_context(mock.patch('stereo_capture_session.orbit.read_runtime_method',return_value={'state':'verified','actual':True}))
            for mode in ('discard','original','linear','render_only'):
                result = session.capture(dict(pose,id='test'),50,pixels=mode)
                if mode in ('discard','render_only'):self.assertEqual(result[2],{})
                else:
                    self.assertFalse(np.shares_memory(result[2]['left'],buffers['left']))
                self.assertEqual(result[1]['transaction_identity'],1)
            self.assertEqual(warp.call_count,2)
            completion.return_value = {'state':'unavailable'}
            with self.assertRaises(ValueError):session.capture(dict(pose,id='test'),50,pixels='render_only')
            with mock.patch.object(capture.orbit,'capture_scene',side_effect=RuntimeError('Native API unavailable')):
                frame_calls.clear()
                with self.assertRaises(RuntimeError):session.capture(dict(pose,id='test'),50,pixels='render_only')
                self.assertEqual(frame_calls,['begin','end'])
        for c in session.components.values():self.assertEqual(c.read_pixels.call_count,3)
        self.assertTrue(all(seconds >= 0 for _,seconds in events))
        self.assertTrue(set(session.last_capture_timing).issubset({'configuration','render_submission','frame_wait','readback','completion_wait','evidence','warp','validation','total'}))
        with self.assertRaises(ValueError):session.capture(dict(pose,id='test'),50,pixels='unsupported')


class RenderOnlyEvidenceTests(unittest.TestCase):
    def test_render_only_evidence_cannot_pass_pixel_contract(self):
        import render_lumen_raw_path as lumen
        from test_lumen_raw_path import valid_evidence
        evidence = valid_evidence()
        for name in ('row_pitch_bytes','mapped_buffer_height'):
            evidence['readbacks'][name]['actual'] = 0
        state = {'state':'verified','method':'GetRuntimeCompletedCaptureHasPixels','actual':False}
        result = lumen.validate_render_only_evidence(evidence,1920,1280,63.,state)
        self.assertEqual(result['row_pitch_bytes'],0)
        with self.assertRaises(ValueError):lumen.validate_evidence(evidence,1920,1280,63.)
        with self.assertRaises(ValueError):lumen.validate_render_only_evidence(evidence,1920,1280,63.,dict(state,actual=True))
        evidence['readbacks']['capture_transaction_identity']['actual'] = -1
        with self.assertRaises(ValueError):lumen.validate_render_only_evidence(evidence,1920,1280,63.,state)

    def test_capture_scene_render_only_requires_native_api(self):
        orbit = capture.orbit
        component = mock.Mock()
        with mock.patch.object(orbit,'try_call_method',return_value=True) as call:
            orbit.capture_scene([component],component_descs=[{'production_raw':True}],render_only=True)
            self.assertEqual(call.call_args.args[1],'PrepareCLIDRenderOnlyCapture')
            component.CaptureScene.assert_called_once()
        with self.assertRaises(ValueError):orbit.capture_scene([component],render_only=True)
        with mock.patch.object(orbit,'try_call_method',return_value=False):
            with self.assertRaises(RuntimeError):orbit.capture_scene([component],component_descs=[{'production_raw':True}],render_only=True)


class BenchmarkTests(unittest.TestCase):
    def test_compare_all_fifty_states_both_eyes_and_geometry(self):
        from spear_component_sequence import CONTRACT,CALIBRATION
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            folders = [base/'baseline',base/'candidate']
            for folder in folders:
                folder.mkdir()
                artifacts = {}
                for eye in ('left','right'):
                    values = {'components':{key:np.full((4,6,8),.01 if key == 'A' else .001,dtype=np.float32) for key in ('A','F','C1','C2')},
                              'reference':np.zeros((12,16),dtype=np.uint16),'depth':np.full((12,16),2,dtype=np.float32),'valid':np.ones((12,16),dtype=np.uint8),
                              'normals':np.tile(np.array([0,0,-1],dtype=np.float16),(12,16,1))}
                    for name,array in values.items():
                        path = folder/(eye + '_' + name + ('.npz' if isinstance(array,dict) else '.npy'))
                        if isinstance(array,dict):np.savez(path,**array)
                        else:np.save(path,array)
                        artifacts[eye + '_' + name] = {'path':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
                manifest = {'contract':CONTRACT,'status':'complete','image_size':[16,12],'response':CALIBRATION,
                            'route':{'sha256':'same-route','samples':[{}]},
                            'frames':[{'index':0,'pose':{},'timestamp_ns':0,'artifacts':artifacts}]}
                (folder/'manifest.json').write_text(json.dumps(manifest))
            result = benchmark.comparison(*folders)
            self.assertEqual(len(result['comparisons']),100)
            self.assertTrue(result['all_pixels_identical'])
            self.assertEqual(len(result['geometry']),2)
            self.assertEqual(result['geometry'][0]['depth_absolute_error_q95_m'],0)
            self.assertEqual(result['geometry'][0]['normal_angle_q95_degrees'],0)
            self.assertEqual({row['exposure_us'] for row in result['comparisons']},{250,1000,4000,16667,66667})
            manifest['route']['sha256'] = 'different-route'
            (folders[1]/'manifest.json').write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):benchmark.comparison(*folders)

    def test_identical_half_normals_have_exact_zero_angle(self):
        values = np.random.default_rng(9).normal(size=(20,30,3))
        values = (values/np.linalg.norm(values,axis=-1,keepdims=True)).astype(np.float16)
        valid = np.ones((20,30),dtype=bool)
        np.testing.assert_array_equal(benchmark.normal_angles(values,values.copy(),valid),np.zeros(600))
        np.testing.assert_allclose(benchmark.normal_angles(values,-values,valid),180,atol=1.e-5)

    def test_historical_baseline_mapping_and_rebased_timestamps(self):
        import json
        import copy
        from spear_component_sequence import CONTRACT,CALIBRATION
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folders = [root/'baseline',root/'candidate']
            for folder in folders:
                folder.mkdir()
                artifacts = {}
                for eye in ('left','right'):
                    values = {'components':{key:np.full((4,6,8),.01 if key == 'A' else .001,dtype=np.float32) for key in ('A','F','C1','C2')},
                              'reference':np.zeros((12,16),dtype=np.uint16),'depth':np.full((12,16),2,dtype=np.float32),'valid':np.ones((12,16),dtype=np.uint8),
                              'normals':np.tile(np.array([0,0,-1],dtype=np.float16),(12,16,1))}
                    for name,array in values.items():
                        path = folder/(eye + '_' + name + ('.npz' if isinstance(array,dict) else '.npy'))
                        if isinstance(array,dict):np.savez(path,**array)
                        else:np.save(path,array)
                        artifacts[eye + '_' + name] = {'path':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
                samples = [{'index':i,'timestamp_ns':i*100000000,'pose':{'x':i}} for i in range(3)]
                frames = [dict(sample,artifacts=artifacts) for sample in samples]
                manifest = {'contract':CONTRACT,'status':'complete','image_size':[16,12],'response':CALIBRATION,'route':{'sha256':'historical-route','fps':10,'samples':samples},'frames':frames}
                if folder == folders[1]:
                    candidate = copy.deepcopy(frames[2])
                    candidate.update(index=0,timestamp_ns=0)
                    manifest['frames'] = [candidate]
                    manifest['route'] = {'sha256':'subset-route','fps':10,'source_route_sha256':'historical-route','source_frame_indices':[2],
                                         'samples':[{'index':0,'timestamp_ns':0,'pose':candidate['pose']}]}
                (folder/'manifest.json').write_text(json.dumps(manifest))
            result = benchmark.comparison(*folders)
            self.assertEqual(result['baseline_indices'],[2])
            self.assertEqual(result['positions'],[0])
            self.assertEqual(result['artifact_verification']['baseline']['indices'],[2])
            self.assertTrue(result['all_pixels_identical'])
            manifest['frames'][0]['timestamp_ns'] = 200000000
            (folders[1]/'manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError,'timestamp'):benchmark.comparison(*folders)
            manifest['frames'][0]['timestamp_ns'] = 0
            manifest['frames'][0]['pose'] = {'x':1}
            (folders[1]/'manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError,'pose'):benchmark.comparison(*folders)

    def test_native_plan_keeps_explicit_selection_without_execution(self):
        import component_sequence_pipeline as pipeline
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            route = {'contract':pipeline.ROUTE_CONTRACT,'duration_seconds':6,'fps':10,
                     'samples':[{'index':i,'timestamp_ns':i*100000000,'pose':{'location':{'x':i*5,'y':0,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}}} for i in range(60)]}
            route['sha256'] = pipeline.digest(route)
            path = output/'route.json'
            path.write_text(json.dumps(route))
            result = benchmark.native_plan([path],output)
            self.assertFalse(result['executed'])
            self.assertEqual(len(result['routes'][0]['representative_indices']),12)
            self.assertEqual(result['routes'][0]['continuous_indices'],list(range(15,45)))

    def test_native_benchmark_dispatches_bounded_same_route_and_audits(self):
        import component_sequence_pipeline as pipeline
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root/'benchmark'
            output.mkdir()
            snapshot = root/'source'
            snapshot.mkdir()
            (snapshot/'component_sequence_pipeline.py').write_text('baseline source')
            samples = [{'index':i,'timestamp_ns':i*100000000,'pose':{'location':{'x':i*5,'y':0,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}}} for i in range(60)]
            route = {'contract':pipeline.ROUTE_CONTRACT,'duration_seconds':6,'fps':10,'samples':samples}
            route['sha256'] = pipeline.digest(route)
            path = root/'route.json'
            path.write_text(json.dumps(route))
            with mock.patch.object(benchmark.subprocess,'run') as run, mock.patch.object(benchmark,'comparison',return_value={'comparisons':[]}), mock.patch('component_sequence_comparison_viewer.publish') as publish:
                report = benchmark.native([path],output,snapshot,'render-only',positions=30)
            publish.assert_called_once_with(output,{'comparisons':[]},report)
            self.assertEqual(run.call_count,4)
            self.assertNotIn('--warmup-mode',run.call_args_list[0].args[0])
            self.assertEqual(run.call_args_list[2].args[0][-2:],['--warmup-mode','render-only'])
            subset = pipeline.load_route(output/'benchmark-route.json')
            self.assertEqual(subset['duration_seconds'],3)
            self.assertEqual(subset['source_frame_indices'],list(range(15,45)))
            self.assertEqual(subset['samples'][0]['timestamp_ns'],0)
            self.assertEqual(subset['samples'][0]['pose'],samples[15]['pose'])
            self.assertEqual(subset['source_route_sha256'],route['sha256'])
            self.assertFalse(report['quality_accepted'])
            self.assertTrue(report['native_runtime_tested'])


if __name__ == '__main__':
    unittest.main()
