# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Explicit warmup-only acquisition generation on an immutable pilot prefix.

The base config, capture freeze, accepted review and scene files stay unchanged.
The caller computes current_base_identity with the normal source-identity code
before adding continuation metadata. This module reads metadata only; it never
walks or rehashes all RAW payloads, changes acceptance, or launches a runtime.
"""

import hashlib
import json
from pathlib import Path
import re

import clid_parent_checkpoint as parents


CONTRACT = 'spear.clid_acquisition_continuation.v1'
HELPER_NAME = 'clid_acquisition_continuation.py'
PILOT_NAME = 'clid_auto_pilot.py'
ENVIRONMENT = 'shopping_mall_scene'


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False)


def _sha(payload):
    return hashlib.sha256(payload).hexdigest()


def _file_sha(path):
    return _sha(Path(path).read_bytes())


def _inside(root, value):
    path = Path(value)
    if not path.is_absolute():
        path = root/path
    path = path.resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Continuation evidence escapes the run root')
    return path


def _object(path):
    payload = Path(path).read_bytes()
    value = json.loads(payload)
    if not isinstance(value,dict):
        raise ValueError('Continuation evidence must be a JSON object')
    return value,payload


def _ids(value, label):
    if not isinstance(value,list) or any(not isinstance(item,str) or not item for item in value) or len(set(value)) != len(value):
        raise ValueError(f'{label} must be unique scene-ID strings')
    return set(value)


def _root_config(config):
    root = Path(config['_run_root']).resolve()
    path = Path(config['_config_path']).resolve()
    if not path.is_relative_to(root) or _file_sha(path) != config['_config_sha256']:
        raise ValueError('Base config bytes differ from the loaded frozen config')
    if config.get('authorized_limit') != 100 or config.get('campaign_total') != 1000:
        raise ValueError('Continuation is restricted to the authorized100-scene pilot')
    if config.get('initial_capture_warmup_frames') != 8:
        raise ValueError('Warmup continuation requires the original8-frame base config')
    return root


def _review(value, config_sha, preserved):
    if value.get('config_sha256') != config_sha:
        raise ValueError('Review does not match the unchanged base config')
    accepted = _ids(value.get('accepted_scene_ids',[]),'Accepted review IDs')
    reviewed = _ids(value.get('reviewed_scene_ids',[]),'Reviewed scene IDs') | accepted
    hashes = value.get('scene_manifest_sha256',{})
    if not isinstance(hashes,dict):
        raise ValueError('Review scene hashes must be a mapping')
    for scene_id in accepted:
        if scene_id in preserved and hashes.get(scene_id) != preserved[scene_id]['scene_manifest_sha256']:
            raise ValueError('Review changed a preserved accepted-scene hash')
    return accepted,reviewed,hashes


def build_receipt(config, continuation_id, review_snapshot_path, to_frames,
                  supporting_probe_path=None):
    """Return a receipt for explicit caller publication; this function writes nothing.

    review_snapshot_path must already be an immutable copy under the run root.
    The qualified progress snapshot chooses the preserved prefix; later loading
    verifies its exact scene bytes and that every existing non-prefix scene
    declares this generation before accepting a continuation.
    """
    root = _root_config(config)
    progress,unused = _object(root/'progress.json')
    preserved = {}
    for row in progress.get('scenes',[]):
        if row.get('qualified') is not True:
            continue
        path = _inside(root/'dataset',row['path'])
        name = row['scene_id']
        if name in preserved:
            raise ValueError('Duplicate preserved scene ID')
        preserved[name] = {'environment_id':row['environment_id'],
                           'path':str(path.relative_to(root/'dataset')),
                           'scene_manifest_sha256':_file_sha(path/'scene.json')}
    review_path = _inside(root,review_snapshot_path)
    value = {
        'contract':CONTRACT,'continuation_id':continuation_id,
        'base_config_sha256':config['_config_sha256'],
        'base_capture_freeze_sha256':_file_sha(root/'capture-input-freeze.json'),
        'preserved_scenes':preserved,
        'base_visual_review':{'path':str(review_path.relative_to(root)),'sha256':_file_sha(review_path)},
        'warmup_override':{'environment_id':ENVIRONMENT,'from_frames':8,'to_frames':to_frames},
        'remaining_limit':{'environment_id':ENVIRONMENT,'scene_count':100 - len(preserved)},
        'authorized_limit':100,
    }
    if supporting_probe_path is not None:
        probe = _inside(root,supporting_probe_path)
        value['supporting_probe'] = {'path':str(probe.relative_to(root)),'sha256':_file_sha(probe)}
    return value


def validate_continuation(config, receipt_path, current_base_identity):
    """Validate metadata and return a compact per-scene generation identity.

    Receipt keys: contract, continuation_id, base_config_sha256,
    base_capture_freeze_sha256, preserved_scenes (ID -> environment_id/path/
    scene_manifest_sha256), base_visual_review (path/sha256), warmup_override
    (environment_id/from_frames/to_frames), remaining_limit
    (environment_id/scene_count), authorized_limit; optional supporting_probe
    (path/sha256). No other recipe change is permitted.
    """
    root = _root_config(config)
    path = _inside(root,receipt_path)
    receipt,payload = _object(path)
    required = {'contract','continuation_id','base_config_sha256','base_capture_freeze_sha256',
                'preserved_scenes','base_visual_review','warmup_override','remaining_limit','authorized_limit'}
    if set(receipt) - (required | {'supporting_probe'}) or required - set(receipt):
        raise ValueError('Unknown or missing acquisition continuation fields')
    if receipt['contract'] != CONTRACT or not isinstance(receipt['continuation_id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]+',receipt['continuation_id']):
        raise ValueError('Invalid acquisition continuation contract/ID')
    if receipt['authorized_limit'] != 100 or receipt['base_config_sha256'] != config['_config_sha256']:
        raise ValueError('Continuation changed the authorized limit or base config')
    base,base_payload = _object(root/'capture-input-freeze.json')
    if _sha(base_payload) != receipt['base_capture_freeze_sha256']:
        raise ValueError('Base capture freeze changed')
    original = base['identity']
    if original.get('config_sha256') != config['_config_sha256']:
        raise ValueError('Base capture freeze/config identity mismatch')
    old_code = dict(original['implementation_sha256'])
    new_code = dict(current_base_identity['implementation_sha256'])
    if HELPER_NAME in old_code or new_code.pop(HELPER_NAME,None) != _file_sha(__file__):
        raise ValueError('Continuation helper is not explicitly pinned as the sole added helper')
    current_pilot = new_code.get(PILOT_NAME)
    if not isinstance(current_pilot,str) or not re.fullmatch(r'[0-9a-f]{64}',current_pilot):
        raise ValueError('Current pilot source hash is missing')
    new_code[PILOT_NAME] = old_code[PILOT_NAME]
    if new_code != old_code:
        raise ValueError('A frozen acquisition helper changed outside the pilot orchestration')
    before = {key:value for key,value in original.items() if key != 'implementation_sha256'}
    after = {key:value for key,value in current_base_identity.items() if key != 'implementation_sha256'}
    if after != before:
        raise ValueError('A frozen map/native/rig/model/config input changed')
    override = receipt['warmup_override']
    if (not isinstance(override,dict) or set(override) != {'environment_id','from_frames','to_frames'}
            or override['environment_id'] != ENVIRONMENT or override['from_frames'] != 8
            or type(override['to_frames']) is not int or not 8 < override['to_frames'] <= 128):
        raise ValueError('Only a Mall warmup increase from8 to an integer<=128 is allowed')
    preserved = receipt['preserved_scenes']
    if not isinstance(preserved,dict) or not 0 < len(preserved) < 100:
        raise ValueError('Continuation requires a nonempty immutable prefix below100 scenes')
    counts = {name:0 for name in config['pilot_quotas']}
    for scene_id,item in preserved.items():
        if not isinstance(scene_id,str) or not isinstance(item,dict) or set(item) != {'environment_id','path','scene_manifest_sha256'}:
            raise ValueError('Malformed preserved scene identity')
        directory = _inside(root/'dataset',item['path'])
        record,scene_payload = _object(directory/'scene.json')
        environment = item['environment_id']
        if (environment not in counts or record.get('state') != 'complete'
                or record.get('scene_id') != scene_id or record.get('environment_id') != environment
                or item['path'] != f'{environment}/{scene_id}'
                or _sha(scene_payload) != item['scene_manifest_sha256']):
            raise ValueError('Preserved scene manifest changed or identity differs')
        provenance = record.get('pose_provenance',{})
        if provenance.get('source_identity') != original or provenance.get('initial_capture_warmup',{}).get('frames') != 8:
            raise ValueError('Preserved scene does not belong to the original8-frame generation')
        counts[environment] += 1
    remaining = receipt['remaining_limit']
    expected_remaining = config['pilot_quotas'][ENVIRONMENT] - counts[ENVIRONMENT]
    if (counts.get('sewer') != config['pilot_quotas'].get('sewer')
            or counts.get('museum') != config['pilot_quotas'].get('museum')
            or expected_remaining != 100 - len(preserved) or expected_remaining < 1
            or remaining != {'environment_id':ENVIRONMENT,'scene_count':expected_remaining}):
        raise ValueError('Continuation may acquire only the exact remaining Mall quota')
    review_ref = receipt['base_visual_review']
    if not isinstance(review_ref,dict) or set(review_ref) != {'path','sha256'}:
        raise ValueError('Malformed historical review snapshot')
    review_path = _inside(root,review_ref['path'])
    historical,historical_payload = _object(review_path)
    if _sha(historical_payload) != review_ref['sha256']:
        raise ValueError('Historical review receipt changed')
    accepted,reviewed,old_hashes = _review(historical,config['_config_sha256'],preserved)
    if not accepted <= set(preserved) or not reviewed <= set(preserved):
        raise ValueError('Historical review references a scene outside the preserved prefix')
    live,unused = _object(root/'visual-review.json')
    live_accepted,live_reviewed,live_hashes = _review(live,config['_config_sha256'],preserved)
    if not accepted <= live_accepted or not reviewed <= live_reviewed or any(live_hashes.get(name) != old_hashes.get(name) for name in accepted):
        raise ValueError('Live review no longer preserves historical accepted scenes')
    if 'supporting_probe' in receipt:
        probe = receipt['supporting_probe']
        if not isinstance(probe,dict) or set(probe) != {'path','sha256'} or _file_sha(_inside(root,probe['path'])) != probe['sha256']:
            raise ValueError('Supporting probe evidence changed')
    identity = {'contract':CONTRACT,'continuation_id':receipt['continuation_id'],
                'generation_id':receipt['continuation_id'],
                'receipt_sha256':_sha(payload),'base_config_sha256':config['_config_sha256'],
                'base_capture_freeze_sha256':receipt['base_capture_freeze_sha256'],
                'preserved_scenes_sha256':_sha(_canonical(preserved).encode()),
                'preserved_scene_count':len(preserved),'remaining_scene_count':expected_remaining,
                'warmup_override':dict(override),'current_pilot_sha256':current_pilot,
                'continuation_helper_sha256':_file_sha(__file__)}
    generation = {'identity':identity,'receipt':receipt,'receipt_path':str(path),
                  'preserved_scene_ids':sorted(preserved),'preserved_scenes':preserved,
                  'environment_id':ENVIRONMENT,'warmup_frames':override['to_frames'],
                  'base_identity':original}
    generation['source_identity'] = json.loads(_canonical(current_base_identity))
    generation['source_identity']['acquisition_generation'] = identity
    manifest,unused = _object(root/'dataset/run_manifest.json')
    indexed = manifest.get('scenes',[])
    seen = set()
    for item in indexed:
        scene_id = item['scene_id']
        if scene_id in seen:
            raise ValueError('Duplicate indexed scene ID during continuation')
        seen.add(scene_id)
        if scene_id in preserved:
            prior = preserved[scene_id]
            if item.get('environment_id') != prior['environment_id'] or item.get('path') != prior['path']:
                raise ValueError('Indexed preserved-scene identity/path changed')
        else:
            record,unused = _object(_inside(root/'dataset',item['path'])/'scene.json')
            if record.get('scene_id') != scene_id or record.get('environment_id') != item.get('environment_id'):
                raise ValueError('Indexed added-scene identity/path differs')
            validate_scene_generation(record,generation)
    if not set(preserved) <= seen or len(indexed) > 100:
        raise ValueError('Preserved prefix is missing or the100-scene cap was exceeded')
    return generation


def effective_warmup(config, generation, environment_id, scene_id=None):
    if scene_id in generation['preserved_scenes']:
        if generation['preserved_scenes'][scene_id]['environment_id'] != environment_id:
            raise ValueError('Preserved scene/environment identity differs')
        return config['initial_capture_warmup_frames']
    elif environment_id != generation['environment_id']:
        raise ValueError('This acquisition generation permits only new Mall scenes')
    else:
        return generation['warmup_frames']


def validate_scene_generation(record, generation):
    """Require exact actual warmup/provenance on every added scene."""
    scene_id = record.get('scene_id')
    if scene_id in generation['preserved_scenes']:
        return 'base'
    provenance = record.get('pose_provenance',{})
    evidence = provenance.get('initial_capture_warmup',{})
    frames = generation['warmup_frames']
    if (record.get('state') != 'complete' or record.get('environment_id') != ENVIRONMENT
            or provenance.get('acquisition_generation') != generation['identity']
            or provenance.get('source_identity') != generation['source_identity']
            or evidence.get('power_percent') != 0 or evidence.get('frames') != frames
            or not isinstance(evidence.get('records'),list) or len(evidence['records']) != frames):
        raise ValueError('Added scene does not declare the exact continuation warmup generation')
    for sample in evidence['records']:
        parents.require_beacon_off(sample)
    parent_provenance = record.get('parent_checkpoint_identity',{}).get('pose_provenance')
    if parent_provenance != provenance:
        raise ValueError('Added scene/parent acquisition provenance differs')
    return 'continuation'
