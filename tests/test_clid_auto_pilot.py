# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from examples.flashlight import clid_auto_pilot as pilot
import test_clid_temporal_gate as temporal_fixtures


class ClidAutoPilotTests(unittest.TestCase):
    def test_preflight_limit_is_apportioned_across_maps_and_cannot_expand_campaign(self):
        quotas = {'sewer':34,'museum':33,'shopping_mall_scene':33}
        self.assertEqual(pilot.limited_targets(quotas,3),{'sewer':1,'museum':1,'shopping_mall_scene':1})
        self.assertEqual(pilot.limited_targets(quotas,100),quotas)
        self.assertEqual(sum(pilot.limited_targets(quotas,1000).values()),100)
        with self.assertRaisesRegex(ValueError,'remaining900'):
            pilot.main(['--config','unused','--limit','101'])

    def test_map_verification_lets_sdk_inject_world_context(self):
        game = mock.Mock()
        library = game.get_unreal_object.return_value
        library.call.return_value = 'Sewerage'
        environment = pilot.dataset.EnvironmentSpec.from_id('sewer')
        self.assertTrue(pilot.verify_level(game,environment)['accepted'])
        library.call.assert_called_once_with(
            'GetCurrentLevelName',args={'bRemovePrefixString':True},as_value=True)
        self.assertNotIn('WorldContextObject',library.call.call_args.kwargs['args'])
        library.call.return_value = 'WrongWorld'
        with self.assertRaisesRegex(RuntimeError,'map mismatch'):
            pilot.verify_level(game,environment)

    def test_storage_checks_do_not_rescan_outputs_and_renames_are_not_double_counted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root/'old'
            old.mkdir()
            (old/'raw').write_bytes(b'x'*64)
            guard = pilot.StorageGuard(root,1000,0)
            self.assertEqual(guard.bytes,64)
            with mock.patch.object(Path,'rglob',side_effect=AssertionError('guard rescanned files')):
                guard.check()
                guard.check(power_percent=50,exposure_us=4000)
            guard.account(old)
            self.assertEqual(guard.bytes,64)
            old.rename(root/'quarantine')
            guard.account(root/'quarantine')
            self.assertEqual(guard.bytes,64)
            (root/'quarantine'/'new').write_bytes(b'y'*32)
            guard.account(root/'quarantine')
            self.assertEqual(guard.bytes,96)
            with self.assertRaisesRegex(RuntimeError,'cap'):
                guard.check(reserve=1000)

    def signal_scene(self, root, right_usable=True, same_coordinate=True):
        records = []
        for eye in ('left','right'):
            path = root/f'{eye}.json'
            stats = {'p50_code':100,'p01_code':20,'p99_code':300,
                     'uint16_ceiling_fraction':0.0 if eye == 'left' or right_usable else 0.9}
            path.write_text(json.dumps({'gain_db':0,'metadata':{'raw_code_statistics':stats}}))
            records.append({'eye':eye,'power_percent':50,
                            'exposure_us':4000 if eye == 'left' or same_coordinate else 1000,
                            'sidecar':path.name})
        (root/'scene.json').write_text(json.dumps({'captures':records}))

    def test_signal_gate_requires_a_usable_bracket_in_both_eyes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.signal_scene(root)
            good = pilot.scene_signal_gate(root)
            self.assertTrue(good['passed'])
            self.assertEqual(good['joint_useful_coordinate_count'],1)
            self.signal_scene(root,right_usable=False)
            self.assertFalse(pilot.scene_signal_gate(root)['passed'])
            self.signal_scene(root,same_coordinate=False)
            self.assertFalse(pilot.scene_signal_gate(root)['passed'])

    def test_cached_loose_temporal_gate_does_not_qualify_strict_current_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scene = root/'sewer/fixture'
            scene.mkdir(parents=True)
            manifest,record = temporal_fixtures.TemporalGateTests().make_scene(scene,end_codes=200.)
            record['pilot_signal_gate'] = {'passed':True}
            manifest.write_text(json.dumps(record))
            writer = SimpleNamespace(root=root,manifest={'scenes':[{'path':'sewer/fixture','scene_id':'fixture',
                                                                    'environment_id':'sewer'}]})
            loose = {name:1000 for name in ('q50_absolute_dn','q95_absolute_dn','q99_absolute_dn','rms_absolute_dn')}
            self.assertEqual(len(pilot.current_scenes({'temporal_quality_gate':loose},writer)),1)
            before = manifest.read_bytes()
            self.assertEqual(pilot.current_scenes({},writer),[])
            assessment = pilot.read_json(scene/'qa/temporal_gate.json')
            self.assertFalse(assessment['passed'])
            self.assertEqual(assessment['status'],pilot.temporal_gate.STATUS)
            self.assertEqual(assessment['thresholds'],pilot.temporal_gate._thresholds(None))
            self.assertEqual(manifest.read_bytes(),before)

    def test_temporal_cache_reuses_unchanged_inputs_and_rechecks_changed_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            scene = Path(directory)
            manifest,record = temporal_fixtures.TemporalGateTests().make_scene(scene,start_codes=4.,end_codes=4.)
            result = pilot.temporal_assessment({},scene,record)
            self.assertTrue(result['passed'])
            with mock.patch.object(pilot.temporal_gate,'scene_temporal_gate',side_effect=AssertionError('Unchanged inputs reloaded pixels')):
                self.assertTrue(pilot.temporal_assessment({},scene,record)['passed'])
            target = scene/'qa/end_off/left.npy'
            target.write_bytes(b'corrupt retained parent')
            failed = pilot.temporal_assessment({},scene,record)
            self.assertFalse(failed['passed'])
            self.assertTrue(failed['errors'])

    def qualified_fixture(self, directory, count):
        root = Path(directory)
        data = root/'dataset'
        data.mkdir()
        scenes,entries = [],[]
        for index in range(count):
            name = f'pilot-{index}'
            path = data/'sewer'/name
            path.mkdir(parents=True)
            (path/'scene.json').write_text(json.dumps({'scene_id':name}))
            scenes.append({'scene_id':name,'environment_id':'sewer','path':str(path),
                           'qualified':True,'accepted':False})
        writer = SimpleNamespace(root=data,manifest={'scenes':entries})
        config = {'_run_root':str(root),'_config_sha256':'config',
                  'pilot_quotas':{'sewer':100,'museum':0,'shopping_mall_scene':0}}
        state = {'timing':[],'failures':[]}
        return root,config,writer,state,scenes

    def test_qualified_scenes_do_not_become_accepted_without_bound_visual_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root,config,writer,state,scenes = self.qualified_fixture(directory,100)
            with mock.patch.object(pilot,'current_scenes',return_value=scenes):
                pending = pilot.update_progress(config,writer,state,'review_pending')
            self.assertEqual(pending['qualified_scene_count'],100)
            self.assertEqual(pending['accepted_scene_count'],0)
            self.assertEqual(pending['campaign_remaining'],1000)
            review = {'config_sha256':'config','accepted_scene_ids':[row['scene_id'] for row in scenes],
                      'scene_manifest_sha256':{row['scene_id']:pilot.parents.sha256_file(Path(row['path'])/'scene.json') for row in scenes}}
            (root/'visual-review.json').write_text(json.dumps(review))
            with mock.patch.object(pilot,'current_scenes',return_value=scenes):
                accepted = pilot.update_progress(config,writer,state,'complete')
            self.assertEqual(accepted['accepted_scene_count'],100)
            self.assertEqual(accepted['campaign_remaining'],900)
            (Path(scenes[0]['path'])/'scene.json').write_text('{}')
            with mock.patch.object(pilot,'current_scenes',return_value=scenes):
                with self.assertRaisesRegex(ValueError,'checksum mismatch'):
                    pilot.update_progress(config,writer,state,'complete')

    def test_unknown_visual_review_scene_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root,config,writer,state,scenes = self.qualified_fixture(directory,1)
            (root/'visual-review.json').write_text(json.dumps({'accepted_scene_ids':['unknown']}))
            with mock.patch.object(pilot,'current_scenes',return_value=scenes):
                with self.assertRaisesRegex(ValueError,'not technically qualified'):
                    pilot.update_progress(config,writer,state,'complete')

    def test_changed_frozen_source_inputs_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {'_run_root':directory}
            with mock.patch.object(pilot,'source_identity',return_value={'source':'one'}):
                pilot.freeze_inputs(config,'capture')
                pilot.freeze_inputs(config,'capture')
            with mock.patch.object(pilot,'source_identity',return_value={'source':'two'}):
                with self.assertRaisesRegex(ValueError,'inputs changed'):
                    pilot.freeze_inputs(config,'capture')

    def candidate(self, identifier, location, x, signature=None):
        return {'id':identifier,'location_id':location,'environment_id':'sewer','split':'train',
                'pose':{'location':{'x':x,'y':0,'z':100},'rotation':{'yaw':0,'pitch':0,'roll':0}},
                'view_signature':signature}

    def test_replacements_retain_spatial_and_view_deduplication(self):
        prior = self.candidate('prior','location-1',0)
        same_place = self.candidate('same','location-1',0)
        too_close = self.candidate('close','location-2',50)
        same_view = self.candidate('same-view','location-3',400)
        valid = self.candidate('valid','location-4',800)
        catalog = {'candidates':[prior,same_place,too_close,same_view,valid],
                   'selected':[same_place,too_close,same_view],'reserve':[valid]}
        qualified = [{'environment_id':'sewer','location_id':'location-1','candidate_id':'prior',
                      'pose':prior['pose'],'split':'train'}]
        state = {'assignments':[]}
        with mock.patch.object(pilot.discovery,'_same_view',side_effect=lambda a,b:a['id'] == 'same-view'):
            chosen,assignment = pilot.next_candidate(catalog,state,qualified,'sewer',1.5)
        self.assertEqual(chosen['id'],'valid')
        self.assertEqual(assignment['status'],'pending')

    def test_quarantine_moves_failed_payloads_without_overwriting_or_deleting_them(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root/'dataset'
            pending = data/'sewer'/'.failed.in_progress'
            pending.mkdir(parents=True)
            (pending/'raw').write_bytes(b'preserved failed pixels')
            writer = SimpleNamespace(manifest={'scenes':[{'scene_id':'failed'}]},
                                     scene_path=lambda env,scene:data/env/scene,_write_manifest=mock.Mock())
            assignment = {'environment_id':'sewer','scene_id':'failed','status':'pending'}
            destination = pilot.quarantine({'_run_root':str(root)},writer,assignment,'test failure')
            self.assertEqual((destination/'raw').read_bytes(),b'preserved failed pixels')
            self.assertEqual(writer.manifest['scenes'],[])
            self.assertEqual(assignment['status'],'rejected')
            self.assertFalse(pending.exists())


if __name__ == '__main__':
    unittest.main()
