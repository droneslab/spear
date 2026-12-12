# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import clid_acquisition_continuation as continuation


def write(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,sort_keys=True) + '\n')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config_path = self.root/'pilot-config.json'
        raw = {'authorized_limit':100,'campaign_total':1000,'initial_capture_warmup_frames':8,
               'pilot_quotas':{'sewer':34,'museum':33,'shopping_mall_scene':33}}
        write(self.config_path,raw)
        self.config = dict(raw,_run_root=str(self.root),_config_path=str(self.config_path),
                           _config_sha256=digest(self.config_path))
        self.base = {'config_sha256':self.config['_config_sha256'],'reference_profile_sha256':'1'*64,
                     'rig_sha256':'2'*64,'world_map_sha256':{'sewer':'3'*64,'museum':'4'*64,'shopping_mall_scene':'5'*64},
                     'native_sp_services_sha256':'6'*64,'beacon':{'asset_sha256':'7'*64},'limit':100,
                     'implementation_sha256':{'clid_auto_pilot.py':'8'*64,'clid_sim_capture.py':'9'*64}}
        write(self.root/'capture-input-freeze.json',{'identity':self.base,'created_at':'fixed'})
        self.current = copy.deepcopy(self.base)
        self.current['implementation_sha256']['clid_auto_pilot.py'] = 'a'*64
        self.current['implementation_sha256'][continuation.HELPER_NAME] = digest(Path(continuation.__file__))
        self.rows,self.index,self.scene_hashes = [],[],{}
        for environment,count in [('sewer',34),('museum',33),('shopping_mall_scene',6)]:
            for number in range(count):
                scene_id = f'{environment}-{number:03d}'
                relative = f'{environment}/{scene_id}'
                scene = self.root/'dataset'/relative
                provenance = {'source_identity':copy.deepcopy(self.base),'initial_capture_warmup':{'frames':8}}
                record = {'state':'complete','scene_id':scene_id,'environment_id':environment,
                          'pose_provenance':provenance,'parent_checkpoint_identity':{'pose_provenance':copy.deepcopy(provenance)}}
                write(scene/'scene.json',record)
                self.rows.append({'qualified':True,'scene_id':scene_id,'environment_id':environment,'path':str(scene)})
                self.index.append({'scene_id':scene_id,'environment_id':environment,'path':relative})
                self.scene_hashes[scene_id] = digest(scene/'scene.json')
        write(self.root/'progress.json',{'scenes':self.rows})
        write(self.root/'dataset/run_manifest.json',{'scenes':self.index})
        accepted = [ row['scene_id'] for row in self.rows[:-1] ]
        self.review = {'config_sha256':self.config['_config_sha256'],'accepted_scene_ids':accepted,
                       'reviewed_scene_ids':list(accepted),'scene_manifest_sha256':{name:self.scene_hashes[name] for name in accepted}}
        self.snapshot = self.root/'continuations/base-visual-review.json'
        write(self.snapshot,self.review)
        write(self.root/'visual-review.json',self.review)
        self.path = self.root/'continuations/mall-warmup.json'
        self.receipt = continuation.build_receipt(self.config,'mall-warmup',self.snapshot,64)
        write(self.path,self.receipt)

    def validate(self):
        return continuation.validate_continuation(self.config,self.path,self.current)

    def new_record(self, generation, scene_id='new-mall-001'):
        off = {'power_percent':0,'actual_intensity_cd':0.0,'actual_intensity_units':'candela'}
        provenance = {'acquisition_generation':copy.deepcopy(generation['identity']),
                      'source_identity':copy.deepcopy(generation['source_identity']),
                      'initial_capture_warmup':{'power_percent':0,'frames':generation['warmup_frames'],
                                                 'records':[dict(off) for unused in range(generation['warmup_frames'])]}}
        return {'state':'complete','scene_id':scene_id,'environment_id':'shopping_mall_scene',
                'pose_provenance':provenance,'parent_checkpoint_identity':{'pose_provenance':copy.deepcopy(provenance)}}

    def test_prefix_and_review_are_read_only_and_exact(self):
        before = {path:(path.read_bytes(),path.stat().st_mtime_ns) for path in self.root.rglob('*') if path.is_file()}
        generation = self.validate()
        self.assertEqual(generation['identity']['preserved_scene_count'],73)
        self.assertEqual(generation['identity']['remaining_scene_count'],27)
        self.assertEqual(generation['identity']['generation_id'],'mall-warmup')
        self.assertEqual(generation['identity']['current_pilot_sha256'],'a'*64)
        self.assertEqual(generation['warmup_frames'],64)
        self.assertEqual(generation['source_identity']['acquisition_generation'],generation['identity'])
        after = {path:(path.read_bytes(),path.stat().st_mtime_ns) for path in self.root.rglob('*') if path.is_file()}
        self.assertEqual(before,after)

    def test_warmup_override_is_mall_only_and_not_hardcoded_to64(self):
        generation = self.validate()
        self.assertEqual(continuation.effective_warmup(self.config,generation,'sewer','sewer-000'),8)
        self.assertEqual(continuation.effective_warmup(self.config,generation,'shopping_mall_scene','new-mall'),64)
        with self.assertRaises(ValueError):
            continuation.effective_warmup(self.config,generation,'museum','new-museum')
        for frames in (9,96,128):
            self.receipt['warmup_override']['to_frames'] = frames
            write(self.path,self.receipt)
            self.assertEqual(self.validate()['warmup_frames'],frames)
        for frames in (8,0,129,64.0,True):
            self.receipt['warmup_override']['to_frames'] = frames
            write(self.path,self.receipt)
            with self.assertRaises(ValueError):self.validate()

    def test_all_other_recipe_inputs_remain_frozen(self):
        for kind in ('helper','map','native','rig','beacon','unknown_helper','wrong_added_helper'):
            with self.subTest(kind=kind):
                current = copy.deepcopy(self.current)
                if kind == 'helper':current['implementation_sha256']['clid_sim_capture.py'] = 'b'*64
                elif kind == 'map':current['world_map_sha256']['museum'] = 'b'*64
                elif kind == 'native':current['native_sp_services_sha256'] = 'b'*64
                elif kind == 'rig':current['rig_sha256'] = 'b'*64
                elif kind == 'beacon':current['beacon']['asset_sha256'] = 'b'*64
                elif kind == 'unknown_helper':current['implementation_sha256']['another.py'] = 'b'*64
                else:current['implementation_sha256'][continuation.HELPER_NAME] = 'b'*64
                with self.assertRaises(ValueError):
                    continuation.validate_continuation(self.config,self.path,current)

    def test_changed_base_config_freeze_and_prefix_fail_closed(self):
        paths = [self.config_path,self.root/'capture-input-freeze.json',self.root/'dataset/sewer/sewer-000/scene.json']
        for path in paths:
            before = path.read_bytes()
            path.write_bytes(before + b' ')
            with self.assertRaises(ValueError):self.validate()
            path.write_bytes(before)

    def test_historical_review_is_pinned_and_live_review_can_extend(self):
        live = copy.deepcopy(self.review)
        name = self.rows[-1]['scene_id']
        live['accepted_scene_ids'].append(name)
        live['reviewed_scene_ids'].append(name)
        live['scene_manifest_sha256'][name] = self.scene_hashes[name]
        write(self.root/'visual-review.json',live)
        self.assertEqual(self.validate()['identity']['preserved_scene_count'],73)
        live['accepted_scene_ids'].remove(self.review['accepted_scene_ids'][0])
        write(self.root/'visual-review.json',live)
        with self.assertRaises(ValueError):self.validate()
        write(self.root/'visual-review.json',self.review)
        self.snapshot.write_bytes(self.snapshot.read_bytes() + b' ')
        with self.assertRaises(ValueError):self.validate()

    def test_review_cannot_change_accepted_prefix_hashes(self):
        live = copy.deepcopy(self.review)
        live['scene_manifest_sha256'][live['accepted_scene_ids'][0]] = 'f'*64
        write(self.root/'visual-review.json',live)
        with self.assertRaises(ValueError):self.validate()

    def test_exact_receipt_scope_rejects_other_recipe_changes(self):
        for kind in ('unknown_field','other_environment','extra_override','remaining_count','missing_prefix'):
            with self.subTest(kind=kind):
                value = copy.deepcopy(self.receipt)
                if kind == 'unknown_field':value['gain_db'] = 18
                elif kind == 'other_environment':value['warmup_override']['environment_id'] = 'museum'
                elif kind == 'extra_override':value['warmup_override']['render_scale'] = 1
                elif kind == 'remaining_count':value['remaining_limit']['scene_count'] = 28
                else:
                    del value['preserved_scenes']['shopping_mall_scene-005']
                    value['remaining_limit']['scene_count'] = 28
                write(self.path,value)
                with self.assertRaises(ValueError):self.validate()

    def test_new_scene_requires_exact_generation_and_real_off_records(self):
        generation = self.validate()
        record = self.new_record(generation)
        self.assertEqual(continuation.validate_scene_generation(record,generation),'continuation')
        for kind in ('source','generation','frames','record_count','powered_record','parent_provenance','environment'):
            with self.subTest(kind=kind):
                changed = copy.deepcopy(record)
                provenance = changed['pose_provenance']
                if kind == 'source':provenance['source_identity']['native_sp_services_sha256'] = 'f'*64
                elif kind == 'generation':provenance['acquisition_generation']['remaining_scene_count'] = 99
                elif kind == 'frames':provenance['initial_capture_warmup']['frames'] = 8
                elif kind == 'record_count':provenance['initial_capture_warmup']['records'].pop()
                elif kind == 'powered_record':provenance['initial_capture_warmup']['records'][0]['actual_intensity_cd'] = 1.0
                elif kind == 'parent_provenance':changed['parent_checkpoint_identity']['pose_provenance'] = {}
                else:changed['environment_id'] = 'museum'
                with self.assertRaises(ValueError):continuation.validate_scene_generation(changed,generation)

    def test_indexed_added_scenes_are_validated_without_reauditing_raws(self):
        generation = self.validate()
        record = self.new_record(generation)
        relative = 'shopping_mall_scene/new-mall-001'
        write(self.root/'dataset'/relative/'scene.json',record)
        index = self.index + [{'scene_id':record['scene_id'],'environment_id':'shopping_mall_scene','path':relative}]
        write(self.root/'dataset/run_manifest.json',{'scenes':index})
        original = Path.read_bytes
        def metadata_only(path):
            if path.suffix == '.npy':raise AssertionError('Continuation must not reread RAW/parent arrays')
            return original(path)
        with patch.object(Path,'read_bytes',metadata_only):
            self.assertEqual(self.validate()['identity'],generation['identity'])
        record['pose_provenance']['initial_capture_warmup']['frames'] = 8
        write(self.root/'dataset'/relative/'scene.json',record)
        with self.assertRaises(ValueError):self.validate()

    def test_paths_and_supporting_probe_are_pinned(self):
        probe = self.root/'diagnostics/probe.json'
        write(probe,{'passed':True})
        value = continuation.build_receipt(self.config,'mall-warmup',self.snapshot,96,probe)
        write(self.path,value)
        self.assertEqual(self.validate()['warmup_frames'],96)
        probe.write_text('{}')
        with self.assertRaises(ValueError):self.validate()
        value = copy.deepcopy(self.receipt)
        value['base_visual_review']['path'] = '../elsewhere.json'
        write(self.path,value)
        with self.assertRaises(ValueError):self.validate()


if __name__ == '__main__':
    unittest.main()
