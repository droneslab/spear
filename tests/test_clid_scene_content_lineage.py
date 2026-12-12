# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_scene_content_lineage as lineage


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    payload = lineage.canonical(value)
    path.write_bytes(payload)
    return lineage.digest(payload)


class ScoutContentLineageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.config_sha = 'c'*64
        self.pose = {'location':{'x':0,'y':0,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}}
        preview = self.root/'discovery/sewer/stages/example/preview.jpg'
        preview.parent.mkdir(parents=True)
        preview.write_bytes(b'fixture actual scout preview')
        linear,depth = preview.with_name('linear.npy'),preview.with_name('depth.npy')
        linear.write_bytes(b'fixture actual linear RGB bytes')
        depth.write_bytes(b'fixture actual metric depth bytes')
        evidence = self.root/'operations/manual-content/evidence.json'
        page = self.root/'operations/manual-content/page.jpg'
        page.parent.mkdir(parents=True)
        page.write_bytes(b'fixture independent actual-image page')
        evidence_sha = write(evidence,{'review_page_path':str(page),'review_page_sha256':lineage.digest(page.read_bytes())})
        self.candidate = {'id':'candidate','location_id':'location','environment_id':'sewer','pose':self.pose,
                          'preview_path':str(preview),'content_validation':{'passed':False,'reason':'conservative_metric'},
                          'scout_provenance':{'linear_rgb_path':str(linear),'raw_depth_path':str(depth)},
                          'manual_content_override':{'approved':True,'review_evidence_path':str(evidence),
                                                     'review_evidence_sha256':evidence_sha}}
        self.build_generation()

    def tearDown(self):
        self.temporary.cleanup()

    def build_generation(self,approved=True):
        catalog_path = self.root/'discovery/sewer/catalog.json'
        catalog_sha = write(catalog_path,{'status':'complete','identity_sha256':'i'*64,
                                         'selected':[self.candidate],'reserve':[]})
        page_path = self.root/'review-sheets/scout/sewer/page.jpg'
        page_path.parent.mkdir(parents=True,exist_ok=True)
        page_path.write_bytes(b'fixture formal actual scout contact sheet')
        thumbnail = page_path.with_name('thumbnail.jpg')
        thumbnail.write_bytes(b'fixture thumbnail')
        index_path = page_path.with_name('index.json')
        index = {'contract':lineage.review.CONTRACT,'kind':'scout','environment_id':'sewer',
                 'config_sha256':self.config_sha,'catalog_sha256':catalog_sha,
                 'reviewer_implementation_sha256':lineage.digest(Path(lineage.review.__file__).read_bytes()),
                 'rows':[{'candidate_id':'candidate','candidate_row_sha256':lineage.digest(lineage.canonical(self.candidate)),
                          'preview_sha256':lineage.digest(Path(self.candidate['preview_path']).read_bytes()),
                          'thumbnail':str(thumbnail),'thumbnail_sha256':lineage.digest(thumbnail.read_bytes())}],
                 'pages':[{'path':str(page_path),'sha256':lineage.digest(page_path.read_bytes()),'row_ids':['candidate']}]}
        index_sha = write(index_path,index)
        approval_path = self.root/'scout-review/sewer.json'
        approval_sha = write(approval_path,{'config_sha256':self.config_sha,'catalog_sha256':catalog_sha,
            'auto_accept':False,'reviewer':'fixture actual-image reviewer','approved_candidate_ids':['candidate'] if approved else [],
            'rejected_candidate_ids':[] if approved else ['candidate'],'review_sheet_index_path':str(index_path),
            'review_sheet_index_sha256':index_sha})
        self.directory = self.root/'scout-generations/sewer'/f'{catalog_sha}__{approval_sha}'
        files = []
        for source,role in ((catalog_path,'catalog'),(approval_path,'scout_approval'),(index_path,'scout_index'),
                            (page_path,'review_page'),(thumbnail,'review_thumbnail')):
            payload = source.read_bytes()
            target = self.directory/'files'/f'{lineage.digest(payload)}{source.suffix}'
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(payload)
            files.append({'source_path':str(source),'archive_path':str(target),'role':role,
                          'sha256':lineage.digest(payload),'size_bytes':len(payload)})
        write(self.directory/'receipt.json',{'contract':'spear.scout_generation.v1','environment_id':'sewer',
            'config_sha256':self.config_sha,'catalog_sha256':catalog_sha,'approval_sha256':approval_sha,'files':files})
        self.record = {'scene_id':'scene','environment_id':'sewer','pose':copy.deepcopy(self.pose),
                       'pose_provenance':{'candidate_id':'candidate','location_id':'location',
                         'scout_content_validation':copy.deepcopy(self.candidate['content_validation']),
                         'catalog_identity':{'environment_id':'sewer','catalog_sha256':catalog_sha,
                           'identity_sha256':'i'*64,'human_scout_approval_sha256':approval_sha}}}
        self.assignment = {'scene_id':'scene','environment_id':'sewer','status':'accepted',
                           'candidate_id':'candidate','location_id':'location','candidate':copy.deepcopy(self.candidate)}

    def checker(self):
        return lineage.ScoutContentLineage(self.root,{},self.config_sha)

    def successful_manual(self):
        scout = self.candidate['scout_provenance']
        bindings = {key:lineage.digest(Path(scout[path]).read_bytes()) for key,path in
                    (('linear_rgb_sha256','linear_rgb_path'),('raw_depth_sha256','raw_depth_path'))}
        return mock.patch.object(lineage.review,'validate_manual_content_override',
                                 return_value={'valid':True,'original_content_passed':False,'bindings':bindings})

    def test_original_false_is_preserved_and_requires_real_manual_validator(self):
        before = copy.deepcopy((self.record,self.assignment))
        checker = self.checker()
        with self.successful_manual() as validator:
            proof = checker.validate(self.record,self.assignment)
        validator.assert_called_once_with(self.root,self.assignment['candidate'])
        self.assertFalse(proof['original_content_passed'])
        self.assertEqual(before,(self.record,self.assignment))
        self.assertEqual(checker.finish()['manual_content_scene_count'],1)
        with mock.patch.object(lineage.review,'validate_manual_content_override',side_effect=lineage.review.ReviewError('Weak evidence')):
            with self.assertRaises(lineage.ContentLineageError):
                self.checker().validate(self.record,self.assignment)

    def test_missing_manual_evidence_does_not_gain_automatic_acceptance(self):
        with self.assertRaises(lineage.ContentLineageError):
            self.checker().validate(self.record,self.assignment)

    def test_true_metric_still_requires_exact_formal_actual_image_approval(self):
        self.candidate['content_validation']['passed'] = True
        self.candidate.pop('manual_content_override')
        self.build_generation()
        with mock.patch.object(lineage.review,'validate_manual_content_override',side_effect=AssertionError('No false-negative override')):
            proof = self.checker().validate(self.record,self.assignment)
        self.assertTrue(proof['original_content_passed'])
        self.build_generation(approved=False)
        with self.assertRaises(lineage.ContentLineageError):
            self.checker().validate(self.record,self.assignment)

    def test_archives_survive_later_default_catalog_and_sheet_replacement(self):
        for name in ('discovery/sewer/catalog.json','scout-review/sewer.json','review-sheets/scout/sewer/index.json',
                     'review-sheets/scout/sewer/page.jpg','review-sheets/scout/sewer/thumbnail.jpg'):
            (self.root/name).write_bytes(b'later unrelated generation')
        with self.successful_manual():
            self.assertFalse(self.checker().validate(self.record,self.assignment)['original_content_passed'])

    def test_candidate_pose_score_assignment_and_status_cannot_be_substituted(self):
        for field in ('pose','score','status','candidate'):
            with self.subTest(field=field):
                record,assignment = copy.deepcopy((self.record,self.assignment))
                if field == 'pose':record['pose']['location']['x'] += 100
                elif field == 'score':record['pose_provenance']['scout_content_validation']['passed'] = True
                elif field == 'status':assignment['status'] = 'awaiting_visual_review'
                else:assignment['candidate']['unapproved_extra'] = True
                with self.successful_manual(),self.assertRaises(lineage.ContentLineageError):
                    self.checker().validate(record,assignment)

    def test_archive_preview_config_and_source_implementation_tampering_fail(self):
        receipt = json.loads((self.directory/'receipt.json').read_text())
        for row in receipt['files']:
            path = Path(row['archive_path']);before = path.read_bytes();path.write_bytes(before+b'x')
            with self.assertRaises(lineage.ContentLineageError):
                self.checker().validate(self.record,self.assignment)
            path.write_bytes(before)
        preview = Path(self.candidate['preview_path']);before = preview.read_bytes();preview.write_bytes(before+b'x')
        with self.assertRaises(lineage.ContentLineageError):self.checker().validate(self.record,self.assignment)
        preview.write_bytes(before)
        with self.assertRaises(lineage.ContentLineageError):
            lineage.ScoutContentLineage(self.root,{},'wrong').validate(self.record,self.assignment)
        checker = self.checker();checker.implementation[Path(lineage.review.__file__).name] = 'changed'
        with self.assertRaises(lineage.ContentLineageError):checker.validate(self.record,self.assignment)

    def test_archive_paths_cannot_escape_or_alias_symlinks(self):
        path = self.directory/'receipt.json';document = json.loads(path.read_text())
        document['files'][0]['archive_path'] = str(self.root/'outside-generation.json')
        write(path,document)
        with self.assertRaises(lineage.ContentLineageError):self.checker().validate(self.record,self.assignment)

    def test_cached_generation_cannot_hide_another_identity_or_later_evidence_edit(self):
        checker = self.checker()
        with self.successful_manual():
            checker.validate(self.record,self.assignment)
            changed = copy.deepcopy(self.record)
            changed['pose_provenance']['catalog_identity']['identity_sha256'] = 'different'
            with self.assertRaises(lineage.ContentLineageError):checker.validate(changed,self.assignment)
        page = next(path for path in checker.inputs if path.endswith('.jpg'))
        (self.root/page).write_bytes(b'changed after first verification')
        with self.assertRaises(lineage.ContentLineageError):checker.finish()

    def test_actual_manual_scout_RGB_and_depth_are_pinned_until_completion(self):
        for name in ('linear_rgb_path','raw_depth_path'):
            checker = self.checker()
            with self.successful_manual():checker.validate(self.record,self.assignment)
            path = Path(self.candidate['scout_provenance'][name])
            self.assertIn(str(path.relative_to(self.root)),checker.inputs)
            before = path.read_bytes();path.write_bytes(before+b'changed')
            with self.assertRaises(lineage.ContentLineageError):checker.finish()
            path.write_bytes(before)

    def test_frozen_writer_pose_rounding_is_exactly_preserved(self):
        self.candidate['pose']['location']['z'] = 331.02880010791637
        self.candidate['pose']['rotation']['yaw'] = 318.1627591246228
        self.build_generation()
        self.record['pose'] = lineage.dataset.canonical_pose(self.candidate['pose'])
        with self.successful_manual():self.checker().validate(self.record,self.assignment)
        self.record['pose']['location']['z'] += 1e-8
        with self.successful_manual(),self.assertRaises(lineage.ContentLineageError):
            self.checker().validate(self.record,self.assignment)


if __name__ == '__main__':
    unittest.main()
