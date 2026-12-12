# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import copy
import contextlib
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_scene_campaign as campaign
import clid_scene_content as content
import clid_sim_dataset as dataset


def write(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,sort_keys=True)+'\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SceneCampaignTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        campaign._DESCRIPTOR_CACHE.clear()
        campaign._SCENE_CACHE.clear()

    def config_fixture(self):
        profile = self.root/'reference.json'
        write(profile,{'frozen_reference':True})
        plan = self.root/'reuse.json'
        write(plan,{'retained_scenes':[],'excluded_scenes':[]})
        config = {
            'authorized_limit':300,'campaign_total':1000,
            'pilot_quotas':dict.fromkeys(campaign.pilot.ENVIRONMENTS,100),
            'integration_samples':8,'render_scale':2,
            'exposures_us':[250,1000,4000,16667,66667],'gains_db':[0,6,12,18],
            'powers_percent':list(range(0,101,10)),'camera_height_cm':100,
            'scene_light_scale':0.5,'beacon_curve':None,
            'initial_capture_warmup_frames':64,'reference_profile':str(profile),
            'reference_profile_sha256':sha(profile),'reuse_plan':plan.name,'reuse_plan_sha256':sha(plan),
            'renderer_overrides':{
                'r.LumenScene.Lighting.ForceLightingUpdate':1,'r.LumenScene.Radiosity.Temporal':0,
                'r.Lumen.ScreenProbeGather.Temporal':0,'r.Lumen.Reflections.Temporal':0,
                'r.Lumen.ScreenProbeGather.ScreenTraces':0,'r.Lumen.Reflections.ScreenTraces':0},
            'temporal_quality_gate':dict(campaign.pilot.temporal_gate.DEFAULT_THRESHOLDS),
            'content_policy':content.default_content_policy(),
            'minimum_scene_depth_m':1.0,'maximum_scene_depth_m':6.0,
        }
        path = self.root/'pilot-config.json'
        write(path,config)
        return path,config

    def view(self, name, x=0,y=0,z=100,split='train',yaw=0,signature=None,depth=2.8,environment='sewer'):
        return {'id':name,'location_id':'location-'+name,'environment_id':environment,'split':split,
                'pose':{'location':{'x':x,'y':y,'z':z},'rotation':{'pitch':0,'yaw':yaw,'roll':0}},
                'descriptor':{'features':{'depth_q50_m':depth}},'view_signature':signature}

    def state(self, assignments=None):
        return {'config_sha256':'config','assignments':list(assignments or []),
                'failures':[],'timing':[],'publication':{},'consecutive_failures':0}

    def review_fixture(self):
        directory = self.root/'dataset/sewer/new-scene'
        record = {'scene_id':'new-scene','environment_id':'sewer',
                  'pose':self.view('fixture')['pose'],
                  'pose_provenance':{'candidate_id':'candidate','location_id':'location','split':'train'}}
        write(directory/'scene.json',record)
        entry = {'scene_id':'new-scene','environment_id':'sewer','path':'sewer/new-scene'}
        writer = SimpleNamespace(root=self.root/'dataset',spec=SimpleNamespace(),
                                 manifest={'scenes':[entry]},scene_path=lambda *unused:directory,
                                 _write_manifest=mock.Mock())
        assignment = {'scene_id':'new-scene','environment_id':'sewer','location_id':'location',
                      'candidate_id':'candidate','status':'awaiting_visual_review'}
        config = {'_run_root':str(self.root),'_config_sha256':'config'}
        write(self.root/'visual-review.json',{'config_sha256':'config','accepted_scene_ids':[],
              'reviewed_scene_ids':[],'scene_manifest_sha256':{},'review_batches':[]})
        proof = campaign.receipt_path(config,'sewer','new-scene')
        write(proof,{'state':'complete'})
        return config,writer,self.state([assignment]),directory

    def decide(self, config, directory, accepted, digest=None):
        write(self.root/'review-decisions.json',{'config_sha256':config['_config_sha256'],'scenes':{
            'new-scene':{'accepted':accepted,'scene_manifest_sha256':digest or sha(directory/'scene.json'),
                         'reason':'actual stereo content review'}}})

    def test_config_requires_exact_authorized_total_and_production_grid(self):
        path,original = self.config_fixture()
        valid = campaign.load_config(path)
        self.assertEqual(valid['_config_sha256'],sha(path))
        changes = [
            {'authorized_limit':301},{'authorized_limit':1000},{'campaign_total':300},
            {'pilot_quotas':{'sewer':101,'museum':100,'shopping_mall_scene':99}},
            {'integration_samples':1},{'render_scale':1},{'camera_height_cm':120},
            {'initial_capture_warmup_frames':8},{'powers_percent':[0,50,100]},
            {'exposures_us':[1000,2000,4000,8000,16000]},{'gains_db':[12]},
        ]
        for change in changes:
            with self.subTest(change=change):
                write(path,dict(original,**change))
                with self.assertRaises(ValueError):campaign.load_config(path)

    def test_config_pins_real_reference_and_content_reuse_plan_bytes(self):
        path,original = self.config_fixture()
        for name in ['reference_profile','reuse_plan']:
            value = Path(original[name]) if name=='reference_profile' else self.root/original[name]
            before = value.read_bytes();value.write_bytes(before+b' ')
            with self.subTest(name=name), self.assertRaises(ValueError):campaign.load_config(path)
            value.write_bytes(before)

    def test_config_rejects_renderer_gate_and_content_policy_changes(self):
        path,original = self.config_fixture()
        changed = copy.deepcopy(original);changed['renderer_overrides']['r.Lumen.Reflections.Temporal'] = 1
        loose = copy.deepcopy(original);loose['temporal_quality_gate']['q95_absolute_dn'] = 320
        unknown = copy.deepcopy(original);unknown['content_policy']['invented_option'] = 1
        wrong_range = copy.deepcopy(original);wrong_range['minimum_scene_depth_m'] = 7
        wrong_light = copy.deepcopy(original);wrong_light['scene_light_scale'] = 1
        wrong_curve = copy.deepcopy(original);wrong_curve['beacon_curve'] = 'other-response.json'
        for value in [changed,loose,unknown,wrong_range,wrong_light,wrong_curve]:
            write(path,value)
            with self.subTest(value=value), self.assertRaises(ValueError):campaign.load_config(path)

    def test_spacing_uses_centimeters_three_dimensions_and_strict_boundaries(self):
        used = self.view('used')
        self.assertFalse(campaign.compatible(self.view('close',x=149.9),[used],set(),[]))
        self.assertTrue(campaign.compatible(self.view('boundary',x=150),[used],set(),[]))
        self.assertTrue(campaign.compatible(self.view('upper_floor',z=250),[used],set(),[]))
        self.assertFalse(campaign.compatible(self.view('cross_split',x=299.9,split='test'),[used],set(),[]))
        self.assertTrue(campaign.compatible(self.view('split_boundary',x=300,split='test'),[used],set(),[]))
        self.assertFalse(campaign.compatible(self.view('cross_floor',z=399.9,split='test'),[used],set(),[]))
        self.assertTrue(campaign.compatible(self.view('floor_boundary',z=400,split='test'),[used],set(),[]))
        self.assertTrue(campaign.compatible(self.view('other_map',environment='museum'),[used],set(),[]))

    def test_location_failed_location_and_near_view_deduplication(self):
        used = self.view('used',signature=[1,0],yaw=350)
        same_location = self.view('elsewhere',x=1000);same_location['location_id'] = used['location_id']
        self.assertFalse(campaign.compatible(same_location,[used],set(),[]))
        failed = self.view('failed',x=1000)
        self.assertFalse(campaign.compatible(failed,[],{failed['location_id']},[]))
        duplicate = self.view('duplicate',x=350,signature=[1,0],yaw=5)
        self.assertFalse(campaign.compatible(duplicate,[used],set(),[]))
        duplicate['pose']['rotation']['yaw'] = 6
        self.assertTrue(campaign.compatible(duplicate,[used],set(),[]))
        duplicate['pose']['rotation']['yaw'] = 5;duplicate['pose']['location']['x'] = 401
        self.assertTrue(campaign.compatible(duplicate,[used],set(),[]))
        near = self.view('new_heading',signature=[0,1],yaw=90)
        self.assertTrue(campaign.compatible(near,[],set(),[used]))
        self.assertFalse(campaign.compatible(self.view('bad_view',x=350,signature=[1,0],yaw=5),[],set(),[used]))

    def test_progress_counts_retained_and_new_scenes_once_and_stops_at300(self):
        config = {'_run_root':str(self.root)}
        rows = [{'scene_id':f'{name}-{index}','environment_id':name,'accepted':True}
                for name in campaign.pilot.ENVIRONMENTS for index in range(100)]
        with mock.patch.object(campaign,'scene_rows',return_value=rows):
            progress = campaign.update_progress(config,None,self.state(),'complete')
        self.assertEqual((progress['qualified_scene_count'],progress['accepted_scene_count'],progress['campaign_remaining']),
                         (300,300,700))
        self.assertTrue(all(row['qualified']==row['accepted']==100 for row in progress['per_environment'].values()))
        for damaged in [rows+[{'scene_id':'extra','environment_id':'sewer','accepted':False}],
                        [dict(row,environment_id='sewer') if row['scene_id']=='museum-0' else row for row in rows]]:
            with mock.patch.object(campaign,'scene_rows',return_value=damaged):
                with self.assertRaises(ValueError):campaign.update_progress(config,None,self.state(),'invalid')

    def test_pending_assignment_cannot_bypass_changed_approval_or_current_spacing(self):
        pending_view = self.view('pending')
        other = self.view('other',x=1000)
        assignment = {'scene_id':'pending-scene','environment_id':'sewer','candidate_id':pending_view['id'],
                      'location_id':pending_view['location_id'],'candidate':pending_view,'status':'pending','attempts':0}
        for reason in ('approval_removed','current_conflict','candidate_bytes_changed'):
            with self.subTest(reason=reason):
                state = self.state([copy.deepcopy(assignment)])
                retained = [self.view('retained',x=100)] if reason=='current_conflict' else []
                approved = [other] if reason=='approval_removed' else [copy.deepcopy(pending_view),other]
                if reason=='candidate_bytes_changed':approved[0]['pose']['rotation']['yaw'] = 90
                with mock.patch.object(campaign,'descriptor_tables',return_value={'retained':retained,'excluded':[]}):
                    chosen,replacement = campaign.next_assignment({},'sewer',state,approved)
                self.assertEqual(chosen['id'],other['id'])
                self.assertEqual(state['assignments'][0]['status'],'rejected')
                self.assertEqual(replacement['status'],'pending')

    def test_unchanged_approved_pending_assignment_is_reused_without_duplication(self):
        view = self.view('pending')
        assignment = {'scene_id':'pending-scene','environment_id':'sewer','candidate_id':view['id'],
                      'location_id':view['location_id'],'candidate':view,'status':'pending','attempts':0}
        state = self.state([assignment])
        with mock.patch.object(campaign,'descriptor_tables',return_value={'retained':[],'excluded':[]}):
            chosen,same = campaign.next_assignment({},'sewer',state,[view])
        self.assertIs(same,assignment)
        self.assertEqual(chosen,view)
        self.assertEqual(len(state['assignments']),1)

    def test_review_acceptance_is_idempotent_and_never_mutates_scene_bytes(self):
        config,writer,state,directory = self.review_fixture()
        before = (directory/'scene.json').read_bytes()
        self.decide(config,directory,True)
        with mock.patch.object(campaign.integrity,'validate_scene_receipt') as validated:
            campaign.apply_review_decisions(config,writer,state)
            first = (self.root/'visual-review.json').read_bytes()
            campaign.apply_review_decisions(config,writer,state)
        review = json.loads(first)
        self.assertEqual(state['assignments'][0]['status'],'accepted')
        self.assertEqual(review['accepted_scene_ids'],['new-scene'])
        self.assertEqual(len(review['review_batches']),1)
        self.assertEqual((self.root/'visual-review.json').read_bytes(),first)
        self.assertEqual((directory/'scene.json').read_bytes(),before)
        validated.assert_called_once()

    def test_stale_review_sha_fails_before_acceptance_or_pixel_metadata_writes(self):
        config,writer,state,directory = self.review_fixture()
        self.decide(config,directory,True,digest='f'*64)
        before = (self.root/'visual-review.json').read_bytes()
        with mock.patch.object(campaign.integrity,'validate_scene_receipt') as validated:
            with self.assertRaisesRegex(ValueError,'immutable scene'):
                campaign.apply_review_decisions(config,writer,state)
        self.assertEqual(state['assignments'][0]['status'],'awaiting_visual_review')
        self.assertEqual((self.root/'visual-review.json').read_bytes(),before)
        validated.assert_not_called()

    def test_review_rejection_preserves_payload_and_is_not_applied_twice(self):
        config,writer,state,directory = self.review_fixture()
        before = (directory/'scene.json').read_bytes()
        payload = directory/'test.npy';payload.write_bytes(b'preserved immutable payload')
        self.decide(config,directory,False)
        campaign.apply_review_decisions(config,writer,state)
        campaign.apply_review_decisions(config,writer,state)
        target = self.root/'quarantine/sewer/new-scene'
        self.assertEqual((target/'scene.json').read_bytes(),before)
        self.assertEqual((target/'test.npy').read_bytes(),b'preserved immutable payload')
        self.assertEqual(len(state['visual_rejections']),1)
        self.assertEqual(state['assignments'][0]['status'],'rejected')
        self.assertEqual(writer.manifest['scenes'],[])
        self.assertFalse(directory.exists())

    def test_changed_accepted_scene_cannot_inherit_visual_acceptance(self):
        config,writer,state,directory = self.review_fixture()
        self.decide(config,directory,True)
        with mock.patch.object(campaign.integrity,'validate_scene_receipt'):
            campaign.apply_review_decisions(config,writer,state)
        with mock.patch.object(campaign,'descriptor_tables',return_value={'retained':[],'excluded':[]}):
            self.assertTrue(campaign.scene_rows(config,writer,state)[0]['accepted'])
            with (directory/'scene.json').open('a') as handle:handle.write(' ')
            with self.assertRaisesRegex(ValueError,'changed scene bytes'):
                campaign.scene_rows(config,writer,state)

    def test_completed_map_never_opens_a_simulator_or_requires_another_scout(self):
        config = {'_run_root':str(self.root)}
        writer = SimpleNamespace(manifest={'scenes':[]},root=self.root/'dataset',spec=SimpleNamespace())
        progress = {'per_environment':{'sewer':{'accepted':100,'qualified':100}},'review_pending_scene_count':0}
        with mock.patch.object(campaign,'freeze_recipe',return_value={}), \
                mock.patch.object(campaign,'writer_for',return_value=writer), \
                mock.patch.object(campaign,'load_state',return_value=self.state()), \
                mock.patch.object(campaign,'apply_review_decisions'), \
                mock.patch.object(campaign,'update_progress',return_value=progress), \
                mock.patch.object(campaign,'candidates_for') as candidates, \
                mock.patch.object(campaign.pilot,'runtime',side_effect=AssertionError('GPU must stay closed')) as runtime:
            self.assertEqual(campaign.capture_map(config,'sewer','unused-editor'),progress)
        candidates.assert_not_called()
        runtime.assert_not_called()

    def test_global_native_metadata_lock_excludes_a_second_writer(self):
        config = {'_run_root':str(self.root)}
        with campaign.native_writer_lock(config):
            with self.assertRaisesRegex(RuntimeError,'Another native metadata writer'):
                with campaign.native_writer_lock(config):
                    self.fail('Second metadata writer acquired the lock')

    def test_postqualification_failure_quarantines_under_the_publication_scene_lock(self):
        config = {'_run_root':str(self.root),'maximum_run_bytes':10*1024**3,'minimum_free_bytes':0,
                  'reference_profile_sha256':'reference','scene_light_scale':0.5,'beacon_curve':None}
        candidate = dict(self.view('candidate'),region_id='region',content_validation={'passed':True})
        assignment = {'scene_id':'new-scene','environment_id':'sewer','candidate_id':candidate['id'],
                      'location_id':candidate['location_id'],'candidate':candidate,'status':'pending','attempts':0}
        state = self.state([assignment])
        final = self.root/'dataset/sewer/new-scene'
        writer = SimpleNamespace(root=self.root/'dataset',manifest={'scenes':[]},spec=SimpleNamespace(),
                                 scene_path=lambda *unused:final)
        progress = {'per_environment':{'sewer':{'accepted':0,'qualified':0}},'review_pending_scene_count':0}
        session = mock.Mock()
        session.capture.return_value = (None,{'power_percent':0,'actual_intensity_cd':0,
                                              'actual_intensity_units':'candela'},None)
        held = []
        @contextlib.contextmanager
        def lock(*unused):
            held.append(True)
            try:
                yield
            finally:
                saved = json.loads((self.root/'pilot-state.json').read_text())
                self.assertEqual(saved['assignments'][0]['status'],'rejected')
                held.pop()
        def quarantine(unused_config,unused_writer,current,unused_reason):
            self.assertTrue(held,'The publisher and rejection must share the scene lock')
            current['status'] = 'rejected'
        def captured(*unused_args,**unused_kwargs):
            write(final/'scene.json',{'state':'complete'})
            return final
        def updated(unused_config,unused_writer,unused_state,status):
            if status=='awaiting_actual_stereo_review':
                self.assertEqual(state['assignments'][0]['status'],'awaiting_visual_review')
                raise ValueError('Reporting failed after the eligible status was saved')
            return progress
        with mock.patch.object(campaign,'freeze_recipe',return_value={}), \
                mock.patch.object(campaign,'recipe_identity',return_value={}), \
                mock.patch.object(campaign,'writer_for',return_value=writer), \
                mock.patch.object(campaign,'load_state',return_value=state), \
                mock.patch.object(campaign,'apply_review_decisions'), \
                mock.patch.object(campaign,'update_progress',side_effect=updated), \
                mock.patch.object(campaign,'candidates_for',return_value=({'identity_sha256':'catalog'},[candidate])), \
                mock.patch.object(campaign,'next_assignment',return_value=(candidate,assignment)), \
                mock.patch.object(campaign.parents,'sha256_file',return_value='catalog'), \
                mock.patch.object(campaign.pilot,'StorageGuard'), \
                mock.patch.object(campaign.pilot,'runtime') as runtime, \
                mock.patch.object(campaign.pilot,'paired_frame',return_value=({},{})), \
                mock.patch.object(campaign.pilot,'scene_signal_gate',return_value={'passed':True}), \
                mock.patch.object(campaign.pilot,'temporal_assessment',return_value={'passed':True}), \
                mock.patch.object(campaign.capture,'_capture_one_scene',side_effect=captured), \
                mock.patch.object(campaign.capture,'runtime_is_healthy',return_value=False), \
                mock.patch.object(campaign.integrity,'audit_scene_cached',return_value={'state':'complete'}), \
                mock.patch.object(campaign,'scene_lock',side_effect=lock), \
                mock.patch.object(campaign.pilot,'quarantine',side_effect=quarantine):
            runtime.return_value.__enter__.return_value = (mock.Mock(),mock.Mock(),session,{}, {})
            with self.assertRaisesRegex(RuntimeError,'Repeated native/quality failures'):
                campaign.capture_map(config,'sewer','unused-editor')

    def test_import_retained_uses_exact_old_scene_bytes_and_does_not_double_count(self):
        spec = dataset.DatasetSpec(width=4,height=4,exposures_us=(4000,),light_levels_percent=(0,),gains_db=(0,))
        environment = dataset.EnvironmentSpec.from_id('sewer')
        old = dataset.DatasetWriter(self.root/'old',spec=spec,
            manifest=dataset.default_manifest(spec=spec,environments=(environment,)))
        pose = self.view('import')['pose']
        scene = old.begin_scene(environment_id='sewer',scene_id='old-object-view',pose=pose,map_path=environment.map_path)
        for eye in ('left','right'):
            scene.write_array(power_percent=0,exposure_us=4000,gain_db=0,eye=eye,
                              array=np.full((4,4),1234,dtype='<u2'),transaction_identity='source-parent')
        source = scene.complete()
        record = json.loads((source/'scene.json').read_text())
        record['pose_provenance'] = {'candidate_id':'old-candidate','location_id':'old-location','split':'train'}
        write(source/'scene.json',record)
        source_files = {path.relative_to(source).as_posix():path.read_bytes()
                        for path in source.rglob('*') if path.is_file()}
        item = {'scene_id':'old-object-view','environment_id':'sewer','source_scene_path':str(source),
                'scene_manifest_sha256':sha(source/'scene.json'),'source_export_path':str(self.root/'old-export')}
        target_writer = dataset.DatasetWriter(self.root/'dataset',spec=spec,
            manifest=dataset.default_manifest(spec=spec,environments=(environment,)))
        config = {'_run_root':str(self.root),'_config_sha256':'config','content_requirement':'visible scene objects'}
        state = self.state()
        with mock.patch.object(campaign,'writer_for',return_value=target_writer), \
                mock.patch.object(campaign,'load_state',return_value=state), \
                mock.patch.object(campaign,'reuse_plan',return_value={'retained_scenes':[item],'excluded_scenes':[]}), \
                mock.patch.object(campaign,'update_progress'):
            campaign.import_retained(config)
            campaign.import_retained(config)
        target = target_writer.scene_path('sewer','old-object-view')
        self.assertEqual(source_files,{path.relative_to(source).as_posix():path.read_bytes()
                                       for path in source.rglob('*') if path.is_file()})
        self.assertEqual((target/'scene.json').read_bytes(),source_files['scene.json'])
        self.assertNotEqual((target/'scene.json').stat().st_ino,(source/'scene.json').stat().st_ino)
        for raw in source.glob('P*/*.npy'):
            self.assertEqual(raw.stat().st_ino,(target/raw.relative_to(source)).stat().st_ino)
        self.assertEqual(len(state['assignments']),1)
        self.assertEqual(len(target_writer.manifest['scenes']),1)
        self.assertEqual(json.loads((self.root/'visual-review.json').read_text())['accepted_scene_ids'],['old-object-view'])

    def descriptor_fixture(self):
        old = self.root/'historical'
        candidate = self.view('old-candidate')
        source = old/'dataset/sewer/old-scene'
        for name in campaign.pilot.ENVIRONMENTS:
            write(old/'discovery'/name/'catalog.json',{'candidates':[candidate] if name=='sewer' else []})
        write(source/'scene.json',{'pose_provenance':{'candidate_id':candidate['id'],
              'catalog_identity':{'catalog_sha256':sha(old/'discovery/sewer/catalog.json')}}})
        item = {'scene_id':'old-scene','environment_id':'sewer','source_scene_path':str(source),
                'scene_manifest_sha256':sha(source/'scene.json')}
        plan = self.root/'reuse.json';write(plan,{'retained_scenes':[item],'excluded_scenes':[]})
        config = {'_run_root':str(self.root),'source_old_run':str(old),'reuse_plan':plan.name,'reuse_plan_sha256':sha(plan)}
        return config,source

    def test_descriptor_snapshot_cache_uses_the_source_and_reuse_hash_key(self):
        config,source = self.descriptor_fixture()
        with mock.patch.object(campaign,'read_json',wraps=campaign.read_json) as read:
            first = campaign.descriptor_tables(config)
            calls = read.call_count
            second = campaign.descriptor_tables(config)
        self.assertIs(first,second)
        self.assertEqual(read.call_count,calls)
        self.assertEqual(first['retained'][0]['source_scene_manifest_sha256'],sha(source/'scene.json'))

    def test_changed_historical_scene_bytes_are_not_used_for_descriptor_lineage(self):
        config,source = self.descriptor_fixture()
        with (source/'scene.json').open('a') as handle:handle.write(' ')
        with self.assertRaises(ValueError):campaign.descriptor_tables(config)


if __name__ == '__main__':
    unittest.main()
