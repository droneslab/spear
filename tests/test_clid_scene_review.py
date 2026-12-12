# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import copy
import dataclasses
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import warnings

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_scene_content as content
import clid_scene_review as review
import clid_sim_dataset as dataset


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,sort_keys=True)+'\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SceneReviewTests(unittest.TestCase):
    def root(self,temporary,with_policy=False):
        root = Path(temporary)
        config = {'pilot_quotas':{'sewer':100,'museum':100,'shopping_mall_scene':100}}
        if with_policy:
            config['content_policy'] = content.default_content_policy()
        write(root/'pilot-config.json',config)
        return root,sha(root/'pilot-config.json'),config

    def scout_fixture(self,temporary,with_policy=False):
        root,config_sha,config = self.root(temporary,with_policy)
        rows = []
        for i in range(4):
            path = root/f'discovery/sewer/previews/candidate{i}.jpg'
            path.parent.mkdir(parents=True,exist_ok=True)
            Image.fromarray(np.full((120,160,3),40 + i*25,dtype=np.uint8)).save(path)
            validation = {'passed':i != 3,'reason':'fixture_content',
                          'metrics':{'geometry':{'dominant_plane_fraction':0.2,'bounded_foreground_fraction':0.3},
                                     'appearance':{'edge_fraction':0.1,'texture_tile_coverage':0.5}}}
            provenance = {'preview_exposure_us':250,'preview_gain_db':0}
            if with_policy:
                policy = config['content_policy']
                digest = review._sha(review._canonical(policy))
                validation.update(contract=content.CONTRACT,policy=policy,policy_sha256=digest)
                provenance['content_policy_sha256'] = digest
            rows.append({'id':f'candidate{i}','location_id':f'location{i}',
                         'environment_id':'sewer','region_id':str(i%2),'split':'train',
                         'pose':{'location':{'x':i*200,'y':100,'z':100},
                                 'rotation':{'pitch':0,'yaw':0,'roll':0}},
                         'descriptor':{'features':{'depth_q50_m':2+i/10.0}},
                         'preview_path':str(path),'content_validation':validation,
                         'scout_provenance':provenance})
        selected = dict(rows[0],reference_scene_path='/reference/example',reference_match_distance=0.1)
        catalog = {'status':'complete','candidates':rows,'selected':[selected],'reserve':rows[1:]}
        path = root/'discovery/sewer/catalog.json'
        write(path,catalog)
        return root,config_sha,catalog,path

    def approval(self,root,config_sha,result):
        return {'config_sha256':config_sha,'catalog_sha256':result['index']['catalog_sha256'],
                'approved_candidate_ids':['candidate0'],'rejected_candidate_ids':['candidate1'],
                'auto_accept':False,'reviewer':'explicit human reviewer',
                'review_sheet_index_path':result['path'],'review_sheet_index_sha256':result['sha256']}

    def manual_fixture(self,temporary,shape=(12,16)):
        root,unused,catalog,catalog_path = self.scout_fixture(temporary,with_policy=True)
        config = json.loads((root/'pilot-config.json').read_text())
        config.update(minimum_scene_depth_m=1.0,maximum_scene_depth_m=6.5,renderer_overrides={
            'r.LumenScene.Lighting.ForceLightingUpdate':1,'r.LumenScene.Radiosity.Temporal':0,
            'r.Lumen.ScreenProbeGather.Temporal':0,'r.Lumen.Reflections.Temporal':0,
            'r.Lumen.ScreenProbeGather.ScreenTraces':0,'r.Lumen.Reflections.ScreenTraces':0})
        write(root/'pilot-config.json',config)
        candidate = catalog['selected'][0]
        candidate['content_validation'].update(passed=False,reason='insufficient_object_or_texture_evidence')
        candidate['content_validation']['metrics'].update(depth_supplied=True)
        candidate['content_validation']['metrics']['appearance']['has_signal'] = True
        candidate['content_validation']['metrics']['geometry'].update(usable=True,valid_depth_fraction=1.0)
        height,width = shape
        rgb = np.full((height,width,3),0.01,dtype='<f2')
        rgb[height//6:3*height//4,width//4:5*width//8] = [0.4,0.2,0.08]
        rgb[height//2:3*height//4,width//16:width//4] = [0.1,0.5,0.7]
        depth = np.full((height,width),3.,dtype='<f4')
        depth[height//6:3*height//4,width//4:5*width//8] = 2.
        preview = Path(candidate['preview_path'])
        Image.fromarray(np.round(np.clip(rgb,0,1)*255).astype(np.uint8)).save(preview)
        linear = preview.with_name('candidate0-linear.npy')
        depth_path = preview.with_name('candidate0-depth.npy')
        np.save(linear,rgb)
        np.save(depth_path,depth)
        samples = [{'pixel_xy':[float(x),float(y)],'collision_depth_m':float(depth[y,x]),
                    'rendered_depth_m':float(depth[y,x])}
                   for y in [round(value*(height - 1)) for value in (0.2,0.5,0.8)]
                   for x in [round(value*(width - 1)) for value in (0.2,0.5,0.8)]]
        validation = review.compare_depth_samples(samples)
        requested = dict(config['renderer_overrides'],**{'r.Shadow.Virtual.MaxPhysicalPages':8192})
        renderer = {'requested':requested,'readbacks':{name:{'available':True,'readback_ok':True,
                    'error':None,'value':value} for name,value in requested.items()}}
        candidate.update(known_wall_match=False,depth_validation=validation,
                         descriptor=review.discovery.dense_descriptor(depth),
                         dense_depth_sha256=review._sha(depth.tobytes()),
                         clearance_evidence={name:{'accepted':True,'evidence':{'native_probe':'verified'}}
                                             for name in review.discovery.GATE_NAMES})
        candidate['scout_provenance'].update(contract='spear.clid_calibrated_scout.v1',
            content_contract=content.CONTRACT,depth_units='meter',depth_validation=validation,
            linear_rgb_path=str(linear),linear_rgb_sha256=sha(linear),raw_depth_path=str(depth_path),
            target_shape=list(depth.shape),renderer_overrides=renderer)
        bindings = review.manual_content_bindings(root,candidate)
        reason = 'Visible stacked crates and pipework provide clear object content despite conservative metric failure.'
        page = root/'ops/manual-content/actual-review-page.jpg'
        page.parent.mkdir(parents=True,exist_ok=True)
        page.write_bytes(preview.read_bytes())
        evidence = dict(bindings,contract=review.MANUAL_CONTENT_CONTRACT,scope='content_only',
                        reviewer='explicit image reviewer',reason=reason,verdict='clear_object_content',
                        ambiguous=False,visible_objects=['stacked crates','industrial pipes'],
                        review_page_path=str(page),review_page_sha256=sha(page))
        evidence_path = root/'ops/manual-content/candidate0.json'
        write(evidence_path,evidence)
        override = dict(bindings,contract=review.MANUAL_CONTENT_CONTRACT,approved=True,scope='content_only',
                        reviewer=evidence['reviewer'],reason=reason,review_evidence_path=str(evidence_path),
                        review_evidence_sha256=sha(evidence_path))
        candidate['manual_content_override'] = override
        write(catalog_path,catalog)
        return root,catalog,catalog_path,candidate,evidence,evidence_path

    def capture_fixture(self,temporary):
        root,config_sha,config = self.root(temporary)
        spec = dataset.DatasetSpec(width=4,height=4,exposures_us=(250,4000),
                                   light_levels_percent=(50,),gains_db=(0.,12.))
        environment = dataclasses.replace(dataset.EnvironmentSpec.from_id('sewer'),target_scene_count=1)
        manifest = dataset.default_manifest(spec=spec,environments=(environment,))
        manifest['auto_pilot'] = {'config_sha256':config_sha}
        writer = dataset.DatasetWriter(root/'dataset',spec=spec,manifest=manifest,reconcile=False)
        pose = {'location':{'x':100,'y':200,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}}
        scene = writer.begin_scene(environment_id='sewer',scene_id='sewer-fixture',pose=pose,map_path=environment.map_path)
        statistics = {}
        for exposure in spec.exposures_us:
            for gain in spec.gain_values:
                for eye in ('left','right'):
                    pixels = (np.arange(16).reshape(4,4)*100 + 1000 + gain*100 + exposure/10).astype('<u2')
                    capture = scene.write_array(power_percent=50,exposure_us=exposure,gain_db=gain,eye=eye,
                                                 array=pixels,transaction_identity=1)
                    relative = str(capture.relative_to(scene.path))
                    statistics[relative] = {'uint16_ceiling_fraction':0,'p50_code':float(np.median(pixels)),
                                             'p01_code':float(pixels.min()),'p99_code':float(pixels.max())}
        identity = {'config_sha256':config_sha,'contract':'test.capture.source','implementation_sha256':{'capture.py':'fixed'}}
        scene.update_metadata(pose_provenance={'source_identity':identity},sweep_quality={'code_statistics':statistics})
        directory = scene.complete()
        write(root/'capture-input-freeze.json',{'identity':identity})
        record = json.loads((directory/'scene.json').read_text())
        progress = {'scenes':[{'scene_id':'sewer-fixture','environment_id':'sewer','qualified':True,
                              'path':str(directory),'scene_manifest_sha256':sha(directory/'scene.json'),
                              'depth_features':{'depth_q50_m':2.5}}]}
        write(root/'progress.json',progress)
        return root,config_sha,writer,directory,record,progress

    def update_scene(self,root,directory,record,progress):
        write(directory/'scene.json',record)
        progress['scenes'][0]['scene_manifest_sha256'] = sha(directory/'scene.json')
        write(root/'progress.json',progress)

    def test_scout_index_is_bounded_current_and_never_approves(self):
        with tempfile.TemporaryDirectory() as temporary:
            root,config_sha,catalog,catalog_path = self.scout_fixture(temporary)
            before = catalog_path.read_bytes()
            result = review.build_scout_review(root,['sewer'],page_size=16,stops=2,limit=2)[0]
            index = result['index']
            self.assertEqual(index['row_count'],2)
            self.assertEqual(index['rows'][0]['candidate_id'],'candidate0')
            self.assertEqual(index['rows'][0]['pool_role'],'selected')
            self.assertEqual(index['rows'][0]['candidate_row_sha256'],review._sha(review._canonical(catalog['selected'][0])))
            self.assertEqual(index['rows'][0]['preview_sha256'],sha(Path(catalog['selected'][0]['preview_path'])))
            self.assertFalse(index['auto_accept'])
            self.assertFalse(index['acceptance_changed'])
            self.assertEqual(catalog_path.read_bytes(),before)
            self.assertFalse((root/'scout-review').exists())

    def test_scout_approval_binds_catalog_candidate_preview_and_actual_page(self):
        for damage in ('none','catalog','preview','page','row'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                root,config_sha,catalog,catalog_path = self.scout_fixture(temporary)
                result = review.build_scout_review(root,['sewer'])[0]
                approval = self.approval(root,config_sha,result)
                if damage == 'catalog':
                    catalog_path.write_bytes(catalog_path.read_bytes() + b' ')
                elif damage == 'preview':
                    Image.new('RGB',(160,120),'red').save(catalog['selected'][0]['preview_path'])
                elif damage == 'page':
                    Path(result['index']['pages'][0]['path']).write_bytes(b'changed contact sheet')
                elif damage == 'row':
                    catalog['selected'][0]['pose']['location']['x'] = 555
                    write(catalog_path,catalog)
                    changed = copy.deepcopy(result['index'])
                    changed['catalog_sha256'] = sha(catalog_path)
                    write(Path(result['path']),changed)
                    approval['catalog_sha256'] = sha(catalog_path)
                    approval['review_sheet_index_sha256'] = sha(Path(result['path']))
                if damage == 'none':
                    self.assertTrue(review.validate_scout_approval(root,'sewer',approval)['valid'])
                    self.assertFalse((root/'scout-review').exists())
                else:
                    with self.assertRaises(review.ReviewError):
                        review.validate_scout_approval(root,'sewer',approval)

    def test_scout_approval_cannot_approve_unseen_or_automatic_decisions(self):
        for damage in ('unseen','automatic','foreign','overlap','unfinished'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                root,config_sha,catalog,catalog_path = self.scout_fixture(temporary)
                result = review.build_scout_review(root,['sewer'],limit=2)[0]
                approval = self.approval(root,config_sha,result)
                if damage == 'unseen':
                    approval['approved_candidate_ids'] = ['candidate2']
                elif damage == 'automatic':
                    approval['auto_accept'] = True
                elif damage == 'foreign':
                    approval['config_sha256'] = '0'*64
                elif damage == 'overlap':
                    approval['rejected_candidate_ids'] = ['candidate0']
                else:
                    catalog['status'] = 'in_progress'
                    write(catalog_path,catalog)
                with self.assertRaises(review.ReviewError):
                    review.validate_scout_approval(root,'sewer',approval)

    def test_scout_paths_and_current_content_policy_fail_closed(self):
        for damage in ('outside','policy'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                root,config_sha,catalog,catalog_path = self.scout_fixture(temporary,with_policy=True)
                if damage == 'outside':
                    outside = root/'outside-preview.jpg'
                    Image.new('RGB',(16,16),'white').save(outside)
                    catalog['selected'][0]['preview_path'] = str(outside)
                else:
                    catalog['selected'][0]['content_validation']['policy_sha256'] = '0'*64
                write(catalog_path,catalog)
                with self.assertRaises(review.ReviewError):
                    review.build_scout_review(root,['sewer'])

    def test_pair_selection_never_mixes_eye_coordinates(self):
        record = {'schedule':{'gain_db':12},'captures':[],
                  'sweep_quality':{'code_statistics':{}}}
        for exposure in (250,4000):
            for eye in ('left','right'):
                path = f'{exposure}-{eye}.npy'
                record['captures'].append({'power_percent':50,'exposure_us':exposure,'gain_db':0,'eye':eye,'path':path})
                record['sweep_quality']['code_statistics'][path] = {
                    'uint16_ceiling_fraction':0,'p50_code':0 if exposure==250 and eye=='right' else 3000,
                    'p01_code':0,'p99_code':4000}
        coordinate,eyes = review.choose_pair(record)
        self.assertEqual(coordinate['exposure_us'],4000)
        self.assertEqual({item['exposure_us'] for item in eyes.values()},{4000})
        self.assertFalse(coordinate['display_fallback'])

    def test_capture_hashes_actual_raws_and_caches_without_acceptance_mutation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root,config_sha,writer,directory,record,progress = self.capture_fixture(temporary)
            before = (directory/'scene.json').read_bytes()
            first = review.build_capture_review(root,['sewer'])
            self.assertEqual(first['index']['row_count'],1)
            self.assertFalse(first['index']['display']['per_image_normalization'])
            self.assertFalse(first['index']['auto_accept'])
            row = first['index']['rows'][0]
            self.assertEqual(row['scene_manifest_sha256'],sha(directory/'scene.json'))
            page = Path(first['index']['pages'][0]['path'])
            stamp = page.stat().st_mtime_ns
            second = review.build_capture_review(root,['sewer'])
            self.assertEqual(page.stat().st_mtime_ns,stamp)
            self.assertEqual(second['sha256'],first['sha256'])
            self.assertEqual((directory/'scene.json').read_bytes(),before)
            self.assertFalse((root/'visual-review.json').exists())
            target = Path(row['raw_inputs']['left']['path'])
            np.save(target,np.full((4,4),123,dtype='<u2'))
            with self.assertRaisesRegex(review.ReviewError,'RAW checksum'):
                review.build_capture_review(root,['sewer'])

    def test_old_config_capture_requires_exact_root_reused_source_pin(self):
        for pin in ('missing','wrong','valid'):
            with self.subTest(pin=pin), tempfile.TemporaryDirectory() as temporary:
                root,config_sha,writer,directory,record,progress = self.capture_fixture(temporary)
                record['pose_provenance']['source_identity']['config_sha256'] = 'old-campaign'
                self.update_scene(root,directory,record,progress)
                if pin != 'missing':
                    writer.manifest['reused_sources'] = {'sewer-fixture':{'environment_id':'sewer',
                        'scene_manifest_sha256':sha(directory/'scene.json') if pin=='valid' else '0'*64}}
                    writer._write_manifest()
                if pin == 'valid':
                    result = review.build_capture_review(root,['sewer'])
                    self.assertTrue(result['index']['rows'][0]['reused'])
                else:
                    with self.assertRaises(review.ReviewError):
                        review.build_capture_review(root,['sewer'])

    def test_new_capture_requires_entire_current_frozen_source_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root,config_sha,writer,directory,record,progress = self.capture_fixture(temporary)
            record['pose_provenance']['source_identity']['implementation_sha256']['capture.py'] = 'foreign-code'
            self.update_scene(root,directory,record,progress)
            with mock.patch.object(review,'_raw_thumbnail',side_effect=AssertionError('foreign source must fail before pixels')):
                with self.assertRaisesRegex(review.ReviewError,'foreign or missing'):
                    review.build_capture_review(root,['sewer'])

    def test_pending_only_uses_current_sha_bound_review_without_auto_acceptance(self):
        with tempfile.TemporaryDirectory() as temporary:
            root,config_sha,writer,directory,record,progress = self.capture_fixture(temporary)
            receipt = {'config_sha256':config_sha,'auto_accept':False,'accepted_scene_ids':['sewer-fixture'],
                       'scene_manifest_sha256':{'sewer-fixture':sha(directory/'scene.json')}}
            path = root/'visual-review.json'
            write(path,receipt)
            before = path.read_bytes()
            with mock.patch.object(review,'_raw_thumbnail',side_effect=AssertionError('accepted pixels need not reload')):
                result = review.build_capture_review(root,['sewer'],pending_only=True)
            self.assertEqual(result['index']['rows'],[])
            self.assertEqual(path.read_bytes(),before)
            receipt['scene_manifest_sha256']['sewer-fixture'] = '0'*64
            write(path,receipt)
            with self.assertRaisesRegex(review.ReviewError,'review references changed'):
                review.build_capture_review(root,['sewer'],pending_only=True)

    def test_capture_declared_path_cannot_escape_the_scene(self):
        with tempfile.TemporaryDirectory() as temporary:
            root,config_sha,writer,directory,record,progress = self.capture_fixture(temporary)
            coordinate,captures = review.choose_pair(record)
            old = captures['left']['path']
            outside = root/'outside.npy'
            outside.write_bytes((directory/old).read_bytes())
            captures['left']['path'] = str(outside)
            stats = record['sweep_quality']['code_statistics']
            stats[str(outside)] = stats.pop(old)
            self.update_scene(root,directory,record,progress)
            with self.assertRaisesRegex(review.ReviewError,'escapes'):
                review.build_capture_review(root,['sewer'])

    def test_genuine_manual_content_evidence_preserves_metric_and_needs_separate_approval(self):
        with tempfile.TemporaryDirectory() as temporary:
            root,catalog,catalog_path,candidate,evidence,evidence_path = self.manual_fixture(temporary)
            original = copy.deepcopy(candidate['content_validation'])
            before = catalog_path.read_bytes()
            validated = review.validate_manual_content_override(root,candidate)
            self.assertTrue(validated['valid'])
            self.assertTrue(validated['final_scout_capture_approval_required'])
            self.assertFalse(validated['original_content_passed'])
            result = review.build_scout_review(root,['sewer'])[0]
            row = next(item for item in result['index']['rows'] if item['candidate_id']=='candidate0')
            self.assertEqual(row['content_validation'],original)
            self.assertFalse(row['content_validation']['passed'])
            self.assertEqual(row['content_admission'],'manual_content_only_evidence')
            self.assertFalse((root/'scout-review').exists())
            self.assertEqual(catalog_path.read_bytes(),before)
            approval = self.approval(root,sha(root/'pilot-config.json'),result)
            self.assertTrue(review.validate_scout_approval(root,'sewer',approval)['valid'])
            self.assertEqual(candidate['content_validation'],original)

    def test_actual_scout_sized_fp16_signal_has_no_numeric_warnings_or_payload_changes(self):
        with tempfile.TemporaryDirectory() as temporary, warnings.catch_warnings():
            warnings.simplefilter('error',RuntimeWarning)
            root,catalog,catalog_path,candidate,evidence,evidence_path = self.manual_fixture(temporary,shape=(300,480))
            paths = [Path(candidate['preview_path']),Path(candidate['scout_provenance']['linear_rgb_path']),
                     Path(candidate['scout_provenance']['raw_depth_path']),catalog_path,evidence_path]
            before = {str(path):sha(path) for path in paths}
            rgb = np.load(candidate['scout_provenance']['linear_rgb_path'],allow_pickle=False)
            self.assertEqual(rgb.shape,(300,480,3))
            self.assertEqual(rgb.dtype,np.dtype('<f2'))
            self.assertTrue(review.validate_manual_content_override(root,candidate)['valid'])
            self.assertEqual({str(path):sha(path) for path in paths},before)

    def test_nonfinite_computed_signal_statistics_fail_closed(self):
        for statistic in (float('nan'),float('inf')):
            with self.subTest(statistic=statistic), tempfile.TemporaryDirectory() as temporary:
                root,catalog,catalog_path,candidate,evidence,evidence_path = self.manual_fixture(temporary)
                with mock.patch.object(review.np,'percentile',return_value=statistic):
                    with self.assertRaisesRegex(review.ReviewError,'Blank/invalid RGB'):
                        review.manual_content_bindings(root,candidate)

    def test_manual_override_rejects_forged_or_changed_input_bindings(self):
        for damage in ('preview_hash','rgb_hash','pose_hash','physics_hash','scout_hash',
                       'actual_preview','actual_rgb','actual_depth','metric_values'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                root,catalog,catalog_path,candidate,evidence,evidence_path = self.manual_fixture(temporary)
                override = candidate['manual_content_override']
                if damage.endswith('_hash'):
                    field = {'preview_hash':'preview_sha256','rgb_hash':'linear_rgb_sha256',
                             'pose_hash':'candidate_pose_sha256','physics_hash':'physical_evidence_sha256',
                             'scout_hash':'scout_provenance_sha256'}[damage]
                    override[field] = '0'*64
                elif damage == 'actual_preview':
                    Image.new('RGB',(16,12),'red').save(candidate['preview_path'])
                elif damage == 'actual_rgb':
                    np.save(candidate['scout_provenance']['linear_rgb_path'],np.ones((12,16,3),dtype='<f2'))
                elif damage == 'actual_depth':
                    np.save(candidate['scout_provenance']['raw_depth_path'],np.full((12,16),4,dtype='<f4'))
                else:
                    candidate['content_validation']['metrics']['appearance']['edge_fraction'] = 0.99
                with self.assertRaises(review.ReviewError):
                    review.validate_manual_content_override(root,candidate)

    def test_manual_override_rejects_failed_or_incomplete_hard_guards(self):
        cases = list(review.discovery.GATE_NAMES) + ['known_wall','known_wall_missing','depth_failed',
                'depth_samples','range','invalid_rgb','invalid_depth','invalid_content_reason','policy',
                'renderer_requested','renderer_readback']
        for damage in cases:
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                root,catalog,catalog_path,candidate,evidence,evidence_path = self.manual_fixture(temporary)
                if damage in review.discovery.GATE_NAMES:
                    candidate['clearance_evidence'][damage]['accepted'] = False
                elif damage == 'known_wall':
                    candidate['known_wall_match'] = True
                elif damage == 'known_wall_missing':
                    del candidate['known_wall_match']
                elif damage == 'depth_failed':
                    candidate['depth_validation']['accepted'] = False
                elif damage == 'depth_samples':
                    del candidate['depth_validation']['samples']
                elif damage == 'range':
                    candidate['descriptor']['features']['depth_q50_m'] = 0.6
                elif damage == 'invalid_rgb':
                    path = Path(candidate['scout_provenance']['linear_rgb_path'])
                    np.save(path,np.full((12,16,3),np.nan,dtype='<f2'))
                    candidate['scout_provenance']['linear_rgb_sha256'] = sha(path)
                elif damage == 'invalid_depth':
                    candidate['content_validation']['metrics']['geometry']['usable'] = False
                elif damage == 'invalid_content_reason':
                    candidate['content_validation']['reason'] = 'matches_previously_rejected_wall_view'
                elif damage == 'policy':
                    candidate['content_validation']['policy_sha256'] = '0'*64
                elif damage == 'renderer_requested':
                    candidate['scout_provenance']['renderer_overrides']['requested']['r.Lumen.Reflections.Temporal'] = 1
                else:
                    candidate['scout_provenance']['renderer_overrides']['readbacks']['r.Lumen.Reflections.Temporal']['value'] = 1
                with self.assertRaises(review.ReviewError):
                    review.validate_manual_content_override(root,candidate)

    def test_manual_override_rejects_ambiguous_incomplete_or_reused_final_approval_evidence(self):
        for damage in ('ambiguous','verdict','subjects_empty','subjects_generic','reviewer','scope',
                       'missing_page','changed_page','final_approval_fields','final_approval_path'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temporary:
                root,catalog,catalog_path,candidate,evidence,evidence_path = self.manual_fixture(temporary)
                if damage == 'ambiguous':
                    evidence['ambiguous'] = True
                elif damage == 'verdict':
                    evidence['verdict'] = 'possibly_useful'
                elif damage == 'subjects_empty':
                    evidence['visible_objects'] = []
                elif damage == 'subjects_generic':
                    evidence['visible_objects'] = ['unknown']
                elif damage == 'reviewer':
                    candidate['manual_content_override']['reviewer'] = ''
                elif damage == 'scope':
                    evidence['scope'] = 'waive_depth_checks'
                elif damage == 'missing_page':
                    del evidence['review_page_path']
                elif damage == 'changed_page':
                    Image.new('RGB',(16,12),'blue').save(evidence['review_page_path'])
                elif damage == 'final_approval_fields':
                    evidence['approved_candidate_ids'] = ['candidate0']
                else:
                    evidence_path = root/'scout-review/sewer.json'
                    candidate['manual_content_override']['review_evidence_path'] = str(evidence_path)
                write(evidence_path,evidence)
                candidate['manual_content_override']['review_evidence_sha256'] = sha(evidence_path)
                with self.assertRaises(review.ReviewError):
                    review.validate_manual_content_override(root,candidate)


if __name__ == '__main__':
    unittest.main()
