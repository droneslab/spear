# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Verify archived scout approval and truthful content overrides for final data."""

import hashlib
import json
from pathlib import Path

import clid_scene_review as review
import clid_sim_dataset as dataset


CONTRACT = 'spear.scene_scout_content_lineage.v1'


class ContentLineageError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ContentLineageError(message)


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False).encode()


class ScoutContentLineage:
    def __init__(self,root,config,config_sha256):
        self.root = Path(root).resolve()
        self.config = config
        self.config_sha256 = config_sha256
        self.inputs = {}
        self.generations = {}
        self.scenes = {}
        self.implementation = {Path(path).name:digest(Path(path).read_bytes()) for path in (__file__,review.__file__)}

    def local(self,value,base=None):
        path = Path(value)
        if not path.is_absolute():
            path = (self.root if base is None else base)/path
        require(not any(item.is_symlink() for item in (path,*path.parents)),'Scout evidence cannot use symlinks')
        path = path.resolve()
        require(path.is_relative_to(self.root),'Scout evidence escaped the campaign root')
        return path

    def pin(self,path,expected=None,size=None):
        path = self.local(path)
        payload = path.read_bytes()
        actual = digest(payload)
        require(expected is None or actual == expected,'Archived scout evidence checksum differs')
        require(size is None or len(payload) == size,'Archived scout evidence size differs')
        self.inputs[str(path.relative_to(self.root))] = actual
        return payload

    def generation(self,environment,identity):
        catalog_sha,approval_sha = identity['catalog_sha256'],identity['human_scout_approval_sha256']
        require(identity.get('environment_id') == environment,'Captured scout environment differs')
        require(all(isinstance(value,str) and len(value) == 64 and set(value) <= set('0123456789abcdef')
                    for value in (catalog_sha,approval_sha)),'Scout generation needs exact SHA256 identities')
        key = (environment,catalog_sha,approval_sha)
        if key in self.generations:
            require(self.generations[key]['identity_sha256'] == identity.get('identity_sha256'),
                    'Captured scout identity differs from its cached generation')
            return self.generations[key]
        directory = self.root/'scout-generations'/environment/f'{catalog_sha}__{approval_sha}'
        receipt = json.loads(self.pin(directory/'receipt.json'))
        require(receipt.get('contract') == 'spear.scout_generation.v1'
                and receipt.get('environment_id') == environment and receipt.get('config_sha256') == self.config_sha256
                and receipt.get('catalog_sha256') == catalog_sha and receipt.get('approval_sha256') == approval_sha,
                'Scout generation receipt belongs to another capture')
        files = {}
        for row in receipt['files']:
            source,archive = self.local(row['source_path']),self.local(row['archive_path'])
            require(source not in files and archive.is_relative_to(directory),'Scout archive mapping is duplicate or outside its generation')
            payload = self.pin(archive,row['sha256'],row['size_bytes'])
            files[source] = (row,payload)
        def archived(source,role,expected=None):
            row,payload = files[self.local(source)]
            require(row.get('role') == role and (expected is None or digest(payload) == expected),
                    'Scout archive role or anchored checksum differs')
            return payload
        catalog = json.loads(archived(f'discovery/{environment}/catalog.json','catalog',catalog_sha))
        approval = json.loads(archived(f'scout-review/{environment}.json','scout_approval',approval_sha))
        require(catalog.get('status') in ('complete','capacity_shortfall')
                and catalog.get('identity_sha256') == identity['identity_sha256']
                and identity.get('environment_id') == environment,'Captured scout catalog identity differs')
        require(approval.get('config_sha256') == self.config_sha256 and approval.get('catalog_sha256') == catalog_sha
                and approval.get('auto_accept') is False and isinstance(approval.get('reviewer'),str)
                and bool(approval['reviewer'].strip()),'Captured scout approval is absent, automatic or stale')
        index = json.loads(archived(approval['review_sheet_index_path'],'scout_index',approval['review_sheet_index_sha256']))
        require(index.get('contract') == review.CONTRACT and index.get('kind') == 'scout'
                and index.get('environment_id') == environment and index.get('config_sha256') == self.config_sha256
                and index.get('catalog_sha256') == catalog_sha
                and index.get('reviewer_implementation_sha256') == self.implementation[Path(review.__file__).name],
                'Captured scout review index or implementation differs')
        approved,rejected = approval.get('approved_candidate_ids'),approval.get('rejected_candidate_ids')
        require(all(isinstance(values,list) and len(values) == len(set(values)) for values in (approved,rejected))
                and not set(approved).intersection(rejected),'Captured scout approval has ambiguous candidate decisions')
        shown = {row['candidate_id']:row for row in index['rows']}
        require(len(shown) == len(index['rows']) and set(approved).union(rejected) <= set(shown),
                'Scout decisions were not presented in the archived index')
        covered = set()
        for page in index['pages']:
            archived(page['path'],'review_page',page['sha256'])
            covered.update(page['row_ids'])
        require(set(approved).union(rejected) <= covered,'Scout decisions lack actual archived review pages')
        for row in index['rows']:
            archived(row['thumbnail'],'review_thumbnail',row['thumbnail_sha256'])
        result = {'catalog':review._candidate_table(catalog),'approval':approval,'shown':shown,
                  'receipt_path':str(directory/'receipt.json'),'identity_sha256':catalog['identity_sha256']}
        self.generations[key] = result
        return result

    def validate(self,record,assignment):
        try:
            environment,scene_id = record['environment_id'],record['scene_id']
            provenance = record['pose_provenance']
            candidate = assignment['candidate']
            require(assignment.get('status') == 'accepted' and not assignment.get('reused')
                    and assignment.get('scene_id') == scene_id and assignment.get('environment_id') == environment,
                    'Final content proof requires the exact accepted fresh assignment')
            require(candidate.get('id') == assignment.get('candidate_id') == provenance.get('candidate_id')
                    and candidate.get('location_id') == assignment.get('location_id') == provenance.get('location_id')
                    and candidate.get('environment_id') == environment
                    and dataset.canonical_pose(candidate['pose']) == record.get('pose')
                    and candidate.get('content_validation') == provenance.get('scout_content_validation'),
                    'Captured pose, candidate or original content score differs from its assignment')
            generation = self.generation(environment,provenance['catalog_identity'])
            require(generation['catalog'].get(candidate['id']) == candidate
                    and candidate['id'] in generation['approval']['approved_candidate_ids'],
                    'Captured candidate was not the exact formally approved scout row')
            shown = generation['shown'][candidate['id']]
            require(shown['candidate_row_sha256'] == digest(canonical(candidate)),
                    'Actual scout presentation differs from the captured candidate')
            preview = self.local(candidate['preview_path'],self.root/'discovery'/environment)
            self.pin(preview,shown['preview_sha256'])
            review._current_content_policy(self.config,candidate)
            original = candidate['content_validation'].get('passed')
            if original is True:
                kind = 'automatic_prescreen_and_actual_image_approval'
            else:
                require(original is False,'Original scout content result must be an explicit boolean')
                proof = review.validate_manual_content_override(self.root,candidate)
                require(proof.get('valid') is True and proof.get('original_content_passed') is False,
                        'Manual content evidence did not validate the original false result')
                scout = candidate['scout_provenance']
                self.pin(scout['linear_rgb_path'],proof['bindings']['linear_rgb_sha256'])
                self.pin(scout['raw_depth_path'],proof['bindings']['raw_depth_sha256'])
                override = candidate['manual_content_override']
                evidence = json.loads(self.pin(override['review_evidence_path'],override['review_evidence_sha256']))
                self.pin(evidence['review_page_path'],evidence['review_page_sha256'])
                kind = 'original_false_preserved_with_verified_manual_content_evidence'
            result = {'scene_id':scene_id,'candidate_id':candidate['id'],'original_content_passed':original,
                      'content_evidence':kind,'scout_generation_receipt':generation['receipt_path'],
                      'actual_stereo_acceptance_required_separately':True}
            self.scenes[scene_id] = result
            return result
        except ContentLineageError:
            raise
        except (KeyError,TypeError,ValueError,OSError) as error:
            raise ContentLineageError('Captured scout content lineage is incomplete or invalid') from error

    def finish(self):
        current = {Path(path).name:digest(Path(path).read_bytes()) for path in (__file__,review.__file__)}
        require(current == self.implementation,'Content lineage verification implementation changed')
        for relative,expected in list(self.inputs.items()):
            self.pin(self.root/relative,expected)
        return {'contract':CONTRACT,'scene_count':len(self.scenes),'generation_count':len(self.generations),
                'manual_content_scene_count':sum(row['original_content_passed'] is False for row in self.scenes.values()),
                'original_content_scores_preserved':True,'implementation_sha256':self.implementation,
                'scenes':self.scenes,'acceptance_changed':False}
