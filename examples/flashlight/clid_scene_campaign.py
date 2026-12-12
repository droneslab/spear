# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Content-reviewed 300-scene collection with immutable historical imports."""

import argparse
from collections import Counter
import dataclasses
import contextlib
import fcntl
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import queue
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0,str(HERE))

import cv2
import numpy as np

import clid_auto_discovery as discovery
import clid_auto_pilot as pilot
import clid_parent_checkpoint as parents
import clid_scene_content as content
import clid_scene_integrity as integrity
import clid_scene_scout as scouting
import clid_sim_capture as capture
import clid_sim_dataset as dataset


read_json = pilot.read_json
write_json = pilot.write_json
_DESCRIPTOR_CACHE = {}
_SCENE_CACHE = {}


@contextlib.contextmanager
def scene_lock(config,environment,scene_id):
    directory = Path(config['_run_root'])/'scene-locks'
    directory.mkdir(exist_ok=True)
    with (directory/f'{environment}__{scene_id}.lock').open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle,fcntl.LOCK_UN)


@contextlib.contextmanager
def native_writer_lock(config):
    path = Path(config['_run_root'])/'native-writer.lock'
    with path.open('a') as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError('Another native metadata writer owns this campaign') from error
        try:
            yield
        finally:
            fcntl.flock(handle,fcntl.LOCK_UN)


def load_config(path):
    path = Path(path).expanduser().resolve()
    config = read_json(path)
    if path.is_relative_to('/mnt/share/nas'):
        raise ValueError('Reference NAS is read-only')
    if config.get('authorized_limit') != 300 or config.get('campaign_total') != 1000:
        raise ValueError('This campaign is authorized for exactly300 accepted scenes')
    if config.get('pilot_quotas') != dict.fromkeys(pilot.ENVIRONMENTS,100):
        raise ValueError('The300-scene campaign requires100 scenes per environment')
    if (config.get('integration_samples'),config.get('render_scale')) != (8,2):
        raise ValueError('Production quality requires8 integration samples and2x rendering')
    if config.get('exposures_us') != [250,1000,4000,16667,66667] or config.get('gains_db') != [0,6,12,18]:
        raise ValueError('The complete5-exposure/4-gain grid is required')
    if config.get('powers_percent') != list(range(0,101,10)) or config.get('camera_height_cm') != 100:
        raise ValueError('The11-power grid and approved1m height are required')
    if config.get('initial_capture_warmup_frames') != 64:
        raise ValueError('New acquisitions require64 actual off-warmup captures')
    expected_flags = {'r.LumenScene.Lighting.ForceLightingUpdate':1,'r.LumenScene.Radiosity.Temporal':0,
                      'r.Lumen.ScreenProbeGather.Temporal':0,'r.Lumen.Reflections.Temporal':0,
                      'r.Lumen.ScreenProbeGather.ScreenTraces':0,'r.Lumen.Reflections.ScreenTraces':0}
    if config.get('renderer_overrides')!=expected_flags:
        raise ValueError('The verified six-flag renderer policy must remain unchanged')
    if config.get('scene_light_scale')!=0.5 or config.get('beacon_curve') is not None:
        raise ValueError('The recorded scene-light scale and linear beacon policy must remain unchanged')
    if pilot.temporal_gate._thresholds(config.get('temporal_quality_gate'))!=pilot.temporal_gate.DEFAULT_THRESHOLDS:
        raise ValueError('The verified temporal-quality limits must remain unchanged')
    if config.get('content_policy')!=content.default_content_policy():
        raise ValueError('Content policy differs from the reviewed implementation defaults')
    low,high = config.get('minimum_scene_depth_m'),config.get('maximum_scene_depth_m')
    if (type(low) not in (int,float) or type(high) not in (int,float)
            or not np.isfinite([low,high]).all() or not 0<low<high<=20):
        raise ValueError('Scene-distance proxy limits must be finite, positive and ordered')
    if parents.sha256_file(config['reference_profile']) != config['reference_profile_sha256']:
        raise ValueError('Frozen real-reference profile changed')
    if parents.sha256_file(path.parent/config['reuse_plan']) != config['reuse_plan_sha256']:
        raise ValueError('Historical content-review/reuse plan changed')
    config['_config_path'] = str(path)
    config['_run_root'] = str(path.parent)
    config['_config_sha256'] = parents.sha256_file(path)
    return config


def reuse_plan(config):
    return read_json(Path(config['_run_root'])/config['reuse_plan'])


def writer_for(config):
    root = Path(config['_run_root'])/'dataset'
    spec = pilot.spec_from_config(config)
    environments = [dataclasses.replace(dataset.EnvironmentSpec.from_id(name),target_scene_count=100) for name in pilot.ENVIRONMENTS]
    manifest = dataset.default_manifest(spec=spec,environments=environments)
    manifest['calibration'] = capture._sanitized_calibration(Path(config['rig']))
    manifest['capture_policy'] = dict(dataclasses.asdict(pilot.policy_from_config(config)),
        camera_height_cm=100,renderer_overrides=config['renderer_overrides'],initial_capture_warmup_frames=64,
        policy_scope='Default for new acquisitions; imported immutable scenes retain their recorded policies')
    manifest['auto_pilot'] = {'campaign_id':config['campaign_id'],'config_sha256':config['_config_sha256'],
                              'authorized_limit':300,'reference_profile_sha256':config['reference_profile_sha256']}
    manifest['reused_sources'] = {row['scene_id']:row for row in reuse_plan(config)['retained_scenes']}
    writer = dataset.DatasetWriter(root,spec=spec,manifest=manifest,reconcile=False)
    if writer.manifest.get('auto_pilot') != manifest['auto_pilot']:
        raise ValueError('Existing campaign config identity differs')
    return writer


def load_state(config):
    path = Path(config['_run_root'])/'pilot-state.json'
    if path.exists():
        state = read_json(path)
        if state.get('config_sha256') != config['_config_sha256']:
            raise ValueError('Campaign state/config identity differs')
        return state
    else:
        return {'config_sha256':config['_config_sha256'],'assignments':[],'failures':[],
                'timing':[],'consecutive_failures':0,'publication':{}}


def save_state(config,state):
    write_json(Path(config['_run_root'])/'pilot-state.json',state)


def recipe_identity(config):
    names = ['clid_scene_campaign.py','clid_scene_content.py','clid_auto_discovery.py','clid_sim_capture.py','clid_sim_dataset.py',
             'clid_parent_checkpoint.py','clid_sensor_response.py','clid_encoding_pipeline.py',
             'clid_temporal_gate.py','stereo_capture_session.py','sequence_sampling.py',
             'sewer_stereo_raw.py','render_recorded_path.py','run_orbit_collection.py',
             'matched_beacon.py','beacon_power_response.py','static_render_settings.py','clid_auto_pilot.py']
    return {'contract':'spear.rich_scene_capture.v1','config_sha256':config['_config_sha256'],
            'implementation_sha256':{name:parents.sha256_file(HERE/name) for name in names},
            'world_map_sha256':{name:parents.sha256_file(pilot.map_file(name)) for name in pilot.ENVIRONMENTS},
            'rig_sha256':parents.sha256_file(Path(config['rig'])/'calibration/rig.json'),
            'native_sp_services_sha256':parents.sha256_file(pilot.REPO/'cpp/unreal_projects/SpearSim/Binaries/Linux/libUnrealEditor-SpServices.so'),
            'capture_recipe_version':config['capture_recipe_version'],'new_acquisition_warmup_captures':64,
            'renderer_overrides':config['renderer_overrides'],'limit':300}


def freeze_recipe(config):
    root = Path(config['_run_root'])
    identity = recipe_identity(config)
    path = root/'capture-input-freeze.json'
    if path.exists():
        if read_json(path)['identity'] != identity:
            raise ValueError('Frozen capture inputs changed; preserve this generation')
    else:
        write_json(path,{'identity':identity,'created_at':dataset.utc_now()})
        snapshot = root/'capture-code-snapshot'
        snapshot.mkdir()
        for name in identity['implementation_sha256']:
            shutil.copy2(HERE/name,snapshot/name)
        shutil.copy2(config['_config_path'],snapshot/'pilot-config.json')
    return identity


def descriptor_tables(config):
    key = (config['source_old_run'],config['reuse_plan_sha256'])
    if key in _DESCRIPTOR_CACHE:
        return _DESCRIPTOR_CACHE[key]
    root = Path(config['source_old_run'])
    tables = {}
    catalog_hashes = {}
    for name in pilot.ENVIRONMENTS:
        catalog_path = root/'discovery'/name/'catalog.json'
        catalog = read_json(catalog_path)
        catalog_hashes[name] = parents.sha256_file(catalog_path)
        for row in catalog['candidates']:
            tables[(name,row['id'])] = row
    plan = reuse_plan(config)
    result = {'retained':[],'excluded':[]}
    for kind,plan_key in [('retained','retained_scenes'),('excluded','excluded_scenes')]:
        for row in plan[plan_key]:
            scene_path = Path(row['source_scene_path'])/'scene.json'
            if parents.sha256_file(scene_path)!=row['scene_manifest_sha256']:
                raise ValueError('Historical content review references changed source scene bytes')
            record = read_json(scene_path)
            if record['pose_provenance']['catalog_identity']['catalog_sha256']!=catalog_hashes[row['environment_id']]:
                raise ValueError('Historical candidate registry differs from the captured scene provenance')
            candidate_id = record['pose_provenance']['candidate_id']
            candidate = dict(tables[(row['environment_id'],candidate_id)])
            candidate['source_scene_id'] = row['scene_id']
            candidate['source_scene_manifest_sha256'] = row['scene_manifest_sha256']
            result[kind].append(candidate)
    _DESCRIPTOR_CACHE[key] = result
    return result


def immutable_scene(path):
    path = Path(path)
    stat = path.stat()
    fingerprint = (stat.st_size,stat.st_mtime_ns,stat.st_dev,stat.st_ino)
    previous = _SCENE_CACHE.get(path)
    if previous is not None and previous[0]==fingerprint:
        return previous[1],previous[2]
    payload = path.read_bytes()
    record,digest = json.loads(payload),hashlib.sha256(payload).hexdigest()
    _SCENE_CACHE[path] = (fingerprint,record,digest)
    return record,digest


def receipt_path(config,environment,scene_id):
    return Path(config['_run_root'])/'integrity-receipts'/f'{environment}__{scene_id}.json'


def _index_scene(writer,record):
    entry = {'scene_id':record['scene_id'],'environment_id':record['environment_id'],
             'path':f"{record['environment_id']}/{record['scene_id']}",'map_path':record['map_path'],
             'pose_sha256':record['pose_sha256'],'state':'complete',
             'array_count':writer.spec.array_count,'pair_count':writer.spec.pair_count}
    previous = [row for row in writer.manifest['scenes'] if row['scene_id'] != record['scene_id']]
    writer.manifest['scenes'] = sorted(previous + [entry],key=lambda row:(row['environment_id'],row['scene_id']))
    writer._write_manifest()
    return entry


def scene_rows(config,writer,state):
    assignments = {row['scene_id']:row for row in state['assignments']}
    candidates = descriptor_tables(config)
    descriptors = {row.get('source_scene_id'):row for row in candidates['retained']}
    review_path = Path(config['_run_root'])/'visual-review.json'
    review = read_json(review_path) if review_path.exists() else {}
    accepted = set(review.get('accepted_scene_ids',[]))
    hashes = review.get('scene_manifest_sha256',{})
    if accepted and review.get('config_sha256') != config['_config_sha256']:
        raise ValueError('Visual-review config identity differs')
    rows = []
    for entry in writer.manifest['scenes']:
        path = writer.root/entry['path']
        record,scene_sha = immutable_scene(path/'scene.json')
        assignment = assignments.get(entry['scene_id'],{})
        if assignment.get('status') not in ('accepted','awaiting_visual_review'):
            continue
        if entry['scene_id'] in accepted and hashes.get(entry['scene_id']) != scene_sha:
            raise ValueError('Visual acceptance references changed scene bytes')
        provenance = record['pose_provenance']
        descriptor = assignment.get('candidate',descriptors.get(entry['scene_id'],{}))
        rows.append({'scene_id':entry['scene_id'],'environment_id':entry['environment_id'],'path':str(path),
            'pose':record['pose'],'candidate_id':provenance.get('candidate_id'),
            'location_id':provenance.get('location_id'),'split':provenance.get('split'),
            'scene_manifest_sha256':scene_sha,'qualified':True,'accepted':entry['scene_id'] in accepted,
            'depth_features':descriptor.get('descriptor',{}).get('features',{}),
            'stage_timings':record.get('stage_timings',{}),'content_assessment':assignment.get('content_assessment'),
            'pilot_signal_gate':record.get('pilot_signal_gate'),'temporal_qa':record.get('temporal_qa'),
            'reused':assignment.get('reused',False)})
    if not accepted <= {row['scene_id'] for row in rows}:
        raise ValueError('Visual acceptance includes a missing or rejected scene')
    return rows


def update_progress(config,writer,state,status):
    rows = scene_rows(config,writer,state)
    per_map = {name:{'target':100,'qualified':sum(row['environment_id']==name for row in rows),
                     'accepted':sum(row['environment_id']==name and row['accepted'] for row in rows)} for name in pilot.ENVIRONMENTS}
    if len(rows)>300 or any(row['qualified']>100 for row in per_map.values()):
        raise ValueError('Authorized300-scene/per-map limit exceeded')
    accepted = sum(row['accepted'] for row in rows)
    timing = [row['duration_seconds'] for row in state['timing'] if row.get('qualified')]
    mean = None if not timing else float(np.mean(timing))
    progress = {'state':status,'authorized_limit':300,'campaign_total':1000,'qualified_scene_count':len(rows),
                'accepted_scene_count':accepted,'review_pending_scene_count':len(rows)-accepted,
                'campaign_remaining':1000-accepted,'per_environment':per_map,'scenes':rows,
                'failures':state['failures'],'updated_at':dataset.utc_now(),
                'timing':{'mean_scene_seconds':mean,'eta_seconds':None if mean is None else (300-len(rows))*mean},
                'publication':state.get('publication',{})}
    write_json(Path(config['_run_root'])/'progress.json',progress)
    return progress


def import_retained(config):
    writer,state = writer_for(config),load_state(config)
    root = Path(config['_run_root'])
    review_path = root/'visual-review.json'
    review = read_json(review_path) if review_path.exists() else {
        'config_sha256':config['_config_sha256'],'accepted_scene_ids':[],'reviewed_scene_ids':[],
        'scene_manifest_sha256':{},'auto_accept':False,'reviewer':'root actual-stereo content review',
        'content_policy':config['content_requirement'],'review_batches':[]}
    for item in reuse_plan(config)['retained_scenes']:
        destination = writer.scene_path(item['environment_id'],item['scene_id'])
        target_receipt = receipt_path(config,item['environment_id'],item['scene_id'])
        if not destination.exists():
            result = integrity.import_scene(item['source_scene_path'],destination,item['scene_manifest_sha256'],
                                            spec=writer.spec,receipt_path=target_receipt)
            write_json(root/'import-receipts'/f"{item['scene_id']}.json",result)
        else:
            integrity.audit_scene_cached(destination,writer.spec,receipt_path=target_receipt)
        record = read_json(destination/'scene.json')
        _index_scene(writer,record)
        assignment = next((row for row in state['assignments'] if row['scene_id']==item['scene_id']),None)
        if assignment is None:
            assignment = {'scene_id':item['scene_id'],'environment_id':item['environment_id'],
                          'location_id':record['pose_provenance']['location_id'],
                          'candidate_id':record['pose_provenance']['candidate_id'],
                          'status':'accepted','reused':True,'source_export_path':item['source_export_path']}
            state['assignments'].append(assignment)
        if item['scene_id'] not in review['accepted_scene_ids']:
            review['accepted_scene_ids'].append(item['scene_id'])
            review['reviewed_scene_ids'].append(item['scene_id'])
        review['scene_manifest_sha256'][item['scene_id']] = item['scene_manifest_sha256']
        review['reviewed_at'] = dataset.utc_now()
        write_json(review_path,review)
        save_state(config,state)
        update_progress(config,writer,state,'importing_content_approved_historical_scenes')
    update_progress(config,writer,state,'content_approved_imports_ready')


def discover_map(config,name,editor):
    existing = descriptor_tables(config)
    retained = [row for row in existing['retained'] if row['environment_id']==name]
    excluded = [row for row in existing['excluded'] if row['environment_id']==name]
    required = 100-len(retained)
    settings = dict(config['scout_settings'],target_count=required+30,
                    camera_height_m=1.0,minimum_room_headroom_m=2.0,minimum_separation_m=1.5,
                    seed=config['seed'],require_content_validation=True,
                    content_policy_sha256=scouting.policy_identity(config['content_policy']),
                    rejected_views_sha256=hashlib.sha256(parents.canonical_json(excluded).encode()).hexdigest())
    root = Path(config['_run_root'])
    budget_path = root/'discovery-budgets.json'
    if budget_path.exists():
        budget = read_json(budget_path).get(name,{})
        allowed = ('max_columns','max_qualified_locations','max_scout_locations','early_stop_content_locations')
        if set(budget)-set(allowed):
            raise ValueError('Discovery work budgets cannot override geometry or content rules')
        for key,value in budget.items():
            if type(value) is not int or value<=0 or value>config['scout_settings'][key]:
                raise ValueError('Discovery work budget exceeds the authorized config maximum')
            settings[key]=value
        settings['operator_budget_sha256']=parents.sha256_file(budget_path)
    with scouting.runtime(config,name,editor,excluded) as (instance,game,scout,calibration,checks):
        result = discovery.discover(instance,game,dataset.EnvironmentSpec.from_id(name),config['reference_profile'],
            root/'discovery'/name,scout_callback=scout,calibration=calibration,config=settings,existing=retained)
        write_json(root/'discovery'/name/'runtime-checks.json',checks)
    return result


def compatible(candidate,used,failed_locations,excluded):
    if candidate['location_id'] in failed_locations:
        return False
    position = discovery._position(candidate)
    for other in used:
        if other['environment_id'] != candidate['environment_id']:
            continue
        if candidate['location_id']==other['location_id'] or np.linalg.norm(position-discovery._position(other))<150:
            return False
        if candidate['split']!=other['split'] and np.linalg.norm(position-discovery._position(other))<300:
            return False
        if discovery._same_view(candidate,other):
            return False
    return not any(discovery._same_view(candidate,other) for other in excluded)


def candidates_for(config,name,state):
    root = Path(config['_run_root'])
    catalog = read_json(root/'discovery'/name/'catalog.json')
    review_path = root/'scout-review'/f'{name}.json'
    if not review_path.exists():
        raise ValueError(f'{name}: actual scout contact-sheet approval is required before capture')
    review = read_json(review_path)
    from clid_scene_review import validate_scout_approval
    validate_scout_approval(root,name,review=review)
    if (review.get('config_sha256')!=config['_config_sha256'] or review.get('auto_accept') is not False
            or not review.get('reviewer')):
        raise ValueError('Scout candidates need explicit human content approval for this configuration')
    if review.get('catalog_sha256') != parents.sha256_file(root/'discovery'/name/'catalog.json'):
        raise ValueError('Scout content approval references a changed catalog')
    approved = set(review['approved_candidate_ids'])
    if not approved:
        raise ValueError('No content-approved scout candidates')
    return catalog,[row for row in catalog['selected']+catalog['reserve'] if row['id'] in approved]


def next_assignment(config,name,state,candidates):
    pending = [row for row in state['assignments'] if row['environment_id']==name and row['status']=='pending']
    tables = descriptor_tables(config)
    used = list(tables['retained'])
    used.extend(row['candidate'] for row in state['assignments'] if not row.get('reused') and row['status'] in ('accepted','awaiting_visual_review'))
    failed = {row['location_id'] for row in state['assignments'] if row['environment_id']==name and row['status']=='rejected'}
    excluded = [row for row in tables['excluded'] if row['environment_id']==name]
    if pending:
        assignment = pending[-1]
        approved = next((row for row in candidates if row['id']==assignment['candidate_id']),None)
        if (approved is not None and approved==assignment['candidate']
                and compatible(approved,used,failed,excluded)):
            return approved,assignment
        assignment['status']='rejected'
        assignment['rejection_reason']='Pending scout approval or current compatibility changed before acquisition'
        failed.add(assignment['location_id'])
    for candidate in candidates:
        if compatible(candidate,used,failed,excluded):
            assignment = {'scene_id':f'{name}-rich300-{candidate["location_id"][:16]}-r01',
                          'environment_id':name,'candidate_id':candidate['id'],'location_id':candidate['location_id'],
                          'candidate':candidate,'status':'pending','attempts':0}
            state['assignments'].append(assignment)
            return candidate,assignment
    raise discovery.DiscoveryCapacityError(f'{name}: content-approved compatible candidate pool exhausted')


def apply_review_decisions(config,writer,state):
    path = Path(config['_run_root'])/'review-decisions.json'
    if not path.exists():
        return
    decisions = read_json(path)
    if decisions.get('config_sha256') != config['_config_sha256']:
        raise ValueError('Review decisions/config mismatch')
    review_path = Path(config['_run_root'])/'visual-review.json'
    review = read_json(review_path)
    for assignment in state['assignments']:
        if assignment['status']!='awaiting_visual_review':
            continue
        decision = decisions.get('scenes',{}).get(assignment['scene_id'])
        if decision is None:
            continue
        directory = writer.scene_path(assignment['environment_id'],assignment['scene_id'])
        digest = parents.sha256_file(directory/'scene.json')
        if decision.get('scene_manifest_sha256') != digest or type(decision.get('accepted')) is not bool:
            raise ValueError('Actual stereo review does not bind the current immutable scene')
        if decision['accepted']:
            proof = read_json(receipt_path(config,assignment['environment_id'],assignment['scene_id']))
            integrity.validate_scene_receipt(directory,writer.spec,proof)
            assignment['status'] = 'accepted'
            if assignment['scene_id'] not in review['accepted_scene_ids']:
                review['accepted_scene_ids'].append(assignment['scene_id'])
            if assignment['scene_id'] not in review['reviewed_scene_ids']:
                review['reviewed_scene_ids'].append(assignment['scene_id'])
            review['scene_manifest_sha256'][assignment['scene_id']] = digest
            if not any(row.get('scene_id')==assignment['scene_id'] for row in review.setdefault('review_batches',[])):
                review['review_batches'].append(dict(decision,scene_id=assignment['scene_id']))
        else:
            with scene_lock(config,assignment['environment_id'],assignment['scene_id']):
                pilot.quarantine(config,writer,assignment,'Actual stereo content review: '+decision.get('reason','rejected'))
                assignment['status']='rejected'
                state.setdefault('visual_rejections',[]).append(dict(decision,scene_id=assignment['scene_id']))
                save_state(config,state)
        review['reviewed_at'] = dataset.utc_now()
    write_json(review_path,review)
    save_state(config,state)


def capture_map(config,name,editor):
    root = Path(config['_run_root'])
    frozen = freeze_recipe(config)
    writer,state = writer_for(config),load_state(config)
    for entry in writer.manifest['scenes']:
        integrity.audit_scene_cached(writer.root/entry['path'],writer.spec,
                                     receipt_path=receipt_path(config,entry['environment_id'],entry['scene_id']))
    while True:
        apply_review_decisions(config,writer,state)
        progress = update_progress(config,writer,state,'preparing_missing_content_scenes')
        if progress['per_environment'][name]['accepted']==100:
            return progress
        if progress['per_environment'][name]['qualified']<100 and progress['review_pending_scene_count']<12:
            break
        time.sleep(5)
    catalog,candidates = candidates_for(config,name,state)
    catalog_identity = {'environment_id':name,'catalog_sha256':parents.sha256_file(root/'discovery'/name/'catalog.json'),
                        'identity_sha256':catalog['identity_sha256'],
                        'human_scout_approval_sha256':parents.sha256_file(root/'scout-review'/f'{name}.json')}
    guard = pilot.StorageGuard(root,config['maximum_run_bytes'],config['minimum_free_bytes'])
    with pilot.runtime(config,name,editor) as (instance,game,session,calibration,checks):
        opened = False
        while True:
            apply_review_decisions(config,writer,state)
            progress = update_progress(config,writer,state,'capturing_content_rich_scenes')
            counts = progress['per_environment'][name]
            if counts['accepted']==100:
                break
            fresh = [row for row in state['assignments'] if row['environment_id']==name
                     and not row.get('reused') and row['status'] in ('accepted','awaiting_visual_review')]
            if fresh:
                approval_path = root/'preflight-approval'/f'{name}.json'
                approval = read_json(approval_path) if approval_path.exists() else {}
                first = fresh[0]
                first_path = writer.scene_path(name,first['scene_id'])/'scene.json'
                if (approval.get('scene_id')!=first['scene_id'] or not approval.get('reviewer')
                        or approval.get('scene_manifest_sha256')!=parents.sha256_file(first_path)
                        or approval.get('config_sha256')!=config['_config_sha256']):
                    update_progress(config,writer,state,'first_actual_stereo_preflight_approval_required')
                    time.sleep(5)
                    continue
            if counts['qualified']>=100 or progress['review_pending_scene_count']>=12:
                time.sleep(5)
                continue
            if recipe_identity(config)!=frozen:
                raise ValueError('Frozen capture source changed')
            if parents.sha256_file(root/'scout-review'/f'{name}.json')!=catalog_identity['human_scout_approval_sha256']:
                raise ValueError('Scout approval changed during capture; restart at a preserved boundary')
            candidate,assignment = next_assignment(config,name,state,candidates)
            save_state(config,state)
            final = writer.scene_path(name,assignment['scene_id'])
            pending = final.with_name('.'+final.name+'.in_progress')
            if not opened and pending.exists():
                with scene_lock(config,name,assignment['scene_id']):
                    pilot.quarantine(config,writer,assignment,'Interrupted acquisition cannot reuse engine-local warmup')
                    save_state(config,state)
                continue
            started = time.monotonic()
            timings = pilot.paths.StageTimings()
            try:
                guard.check(reserve=3*1024**3)
                pose = candidate['pose']
                if not opened:
                    session.open(pose)
                    session.warmup(pose,90)
                    session.set_paused(True)
                    opened = True
                session.warmup(pose,30)
                warm = {'power_percent':0,'frames':64,'records':[],'pixels_retained':False,
                        'purpose':'Actual auxiliary stereo off warmup for content-rich generation'}
                with timings.measure('initial_capture_warmup'):
                    for unused in range(64):
                        unused_pixels,record,unused_original = session.capture(dict(pose,id=assignment['scene_id']),0)
                        parents.require_beacon_off(record)
                        warm['records'].append(record)
                assignment['initial_capture_warmup'] = warm
                save_state(config,state)
                clearance,interior = pilot.paired_frame(instance,lambda:pilot.revalidate_candidate(game,calibration,candidate,100))
                def deadline():
                    if time.monotonic()-started>1800:
                        raise TimeoutError('Scene deadline exceeded')
                final = capture._capture_one_scene(session,writer,dataset.EnvironmentSpec.from_id(name),
                    assignment['scene_id'],pose,pilot.policy_from_config(config),deadline_check=deadline,
                    resource_check=guard.check,pose_source='content_reviewed_automatic_discovery',interior_evidence=interior,
                    provenance={'candidate_id':candidate['id'],'location_id':candidate['location_id'],
                        'region_id':candidate['region_id'],'split':candidate['split'],
                        'reference_profile_sha256':config['reference_profile_sha256'],'catalog_identity':catalog_identity,
                        'source_identity':frozen,'acquisition_generation':'rich_content_300_v1',
                        'clearance_evidence':clearance,'initial_capture_warmup':warm,
                        'scout_content_validation':candidate['content_validation']},
                    stage_timings=timings,temporal_qa=True,overlap_encoding=True,
                    encoding_worker_limits={'deadline_monotonic':started+1800,'minimum_free_bytes':config['minimum_free_bytes']})
                record = read_json(final/'scene.json')
                record['pilot_signal_gate'] = pilot.scene_signal_gate(final)
                record['runtime_map_checks'] = checks
                record['stage_timings'] = timings.json()
                write_json(final/'scene.json',record)
                temporal = pilot.temporal_assessment(config,final,record)
                if not record['pilot_signal_gate']['passed'] or not temporal['passed']:
                    raise ValueError('Unchanged full-sweep signal/temporal qualification failed')
                appearance = {}
                for eye in ('left','right'):
                    pixels = np.load(final/'linear_parents/P0.50'/f'{eye}.npy',allow_pickle=False)
                    reduced = cv2.resize(np.asarray(pixels,dtype=np.float32),(480,300),interpolation=cv2.INTER_AREA)
                    appearance[eye] = content.content_assessment(reduced,policy=config['content_policy'])
                assignment['content_assessment'] = {'actual_P50_rgb':appearance,'human_stereo_review_required':True,
                    'scope':'Conservative image-content evidence; semantic admission requires explicit actual-stereo review'}
                receipt = integrity.audit_scene_cached(final,writer.spec,force=True,
                    receipt_path=receipt_path(config,name,assignment['scene_id']))
                from clid_scene_verification import verify_scene_derivatives
                derivative = verify_scene_derivatives(final)
                if derivative.get('passed') is not True:
                    raise ValueError('Sampled RAW derivatives do not match retained parents')
                assignment['derivative_proof'] = {'passed':True,'check_count':derivative.get('check_count'),
                    'scene_manifest_sha256':derivative['scene_manifest_sha256']}
                assignment['status']='awaiting_visual_review'
                assignment['native_receipt_path']=str(receipt_path(config,name,assignment['scene_id']))
                state['consecutive_failures']=0
                state['timing'].append({'scene_id':assignment['scene_id'],'environment_id':name,
                                       'duration_seconds':time.monotonic()-started,'qualified':True})
                guard.account(final)
                save_state(config,state)
                update_progress(config,writer,state,'awaiting_actual_stereo_review')
            except KeyboardInterrupt:
                save_state(config,state)
                raise
            except Exception as error:
                assignment['attempts']+=1
                state['consecutive_failures']+=1
                failure={'scene_id':assignment['scene_id'],'environment_id':name,
                         'error':f'{type(error).__name__}: {error}','recorded_at':dataset.utc_now()}
                state['failures'].append(failure)
                with scene_lock(config,name,assignment['scene_id']):
                    pilot.quarantine(config,writer,assignment,failure['error'])
                    save_state(config,state)
                update_progress(config,writer,state,'replacing_failed_candidate_without_relaxing_quality')
                if state['consecutive_failures']>=3 or not capture.runtime_is_healthy(instance,session):
                    raise RuntimeError('Repeated native/quality failures; preserved without relaxing gates') from error
    update_progress(config,writer,state,'map_content_collection_complete')


def refresh(config):
    writer,state = writer_for(config),load_state(config)
    apply_review_decisions(config,writer,state)
    return update_progress(config,writer,state,'content_review_progress')


def publish_loop(config,once=False):
    from clid_scene_publication import ScenePublication
    root = Path(config['_run_root'])
    publisher = ScenePublication(root/'dataset',root/'clid-export')
    status_path = root/'publication-progress.json'
    status = read_json(status_path) if status_path.exists() else {'prepared_scene_ids':[],'published_scene_ids':[],'errors':[]}
    prepared = set(status['prepared_scene_ids'])
    published = set(status['published_scene_ids'])
    last_index_update = 0.0
    while True:
        state = load_state(config)
        manifest = dataset.validate_manifest(read_json(root/'dataset/run_manifest.json'))
        index = {row['scene_id']:row for row in manifest['scenes']}
        for assignment in state['assignments']:
            sid = assignment['scene_id']
            if assignment['status'] not in ('accepted','awaiting_visual_review') or sid in prepared or sid not in index:
                continue
            status.update(active_scene_id=sid,updated_at=dataset.utc_now())
            write_json(status_path,status)
            with scene_lock(config,assignment['environment_id'],sid):
                latest = load_state(config)
                current = next(row for row in latest['assignments'] if row['scene_id']==sid)
                if current['status'] not in ('accepted','awaiting_visual_review'):
                    continue
                result = publisher.publish(index[sid],receipt_path(config,assignment['environment_id'],sid),
                                           reused_export=assignment.get('source_export_path'))
            prepared.add(sid)
            status['prepared_scene_ids']=sorted(prepared)
            status.update(active_scene_id=None,last_prepared=result['scene_id'] if 'scene_id' in result else sid,
                          updated_at=dataset.utc_now())
            write_json(status_path,status)
        state = load_state(config)
        manifest = dataset.validate_manifest(read_json(root/'dataset/run_manifest.json'))
        index = {row['scene_id']:row for row in manifest['scenes']}
        accepted = {row['scene_id'] for row in state['assignments'] if row['status']=='accepted' and row['scene_id'] in prepared}
        ready_accepted = accepted & set(index)
        if ready_accepted!=published and (once or len(ready_accepted-published)>=6 or not published or time.monotonic()-last_index_update>90 or len(ready_accepted)==300):
            result = publisher.update_index([index[sid] for sid in sorted(ready_accepted)],manifest.get('calibration'),complete=False)
            published=ready_accepted
            last_index_update=time.monotonic()
            status.update(published_scene_ids=sorted(published),publication=result,updated_at=dataset.utc_now())
            write_json(status_path,status)
        if len(published)==300:
            result = publisher.finalize([index[sid] for sid in sorted(published)],manifest.get('calibration'))
            write_json(root/'export-receipt.json',result)
            status.update(state='complete_300_published',publication=result,active_scene_id=None,updated_at=dataset.utc_now())
            write_json(status_path,status)
            return result
        if once:
            return status
        time.sleep(3)


def finalize(config):
    writer,state = writer_for(config),load_state(config)
    apply_review_decisions(config,writer,state)
    progress = update_progress(config,writer,state,'final_native_validation')
    if progress['accepted_scene_count']!=300 or progress['qualified_scene_count']!=300:
        raise ValueError('Finalization requires300 content-reviewed qualified scenes')
    receipts = {row['scene_id']:read_json(receipt_path(config,row['environment_id'],row['scene_id'])) for row in writer.manifest['scenes']}
    audit = integrity.aggregate_native_audit(writer,receipts,require_targets=True)
    writer.manifest.update(state='complete',completed_at=dataset.utc_now(),audit=audit)
    writer._write_manifest()
    write_json(Path(config['_run_root'])/'campaign-audit.json',audit)
    export = read_json(Path(config['_run_root'])/'export-receipt.json')
    if export.get('scene_count')!=300 or export.get('pair_count')!=66000:
        raise ValueError('Wait for the300-scene strict CLID publication')
    progress = update_progress(config,writer,state,'complete_300_accepted_and_published_700_not_started')
    write_json(Path(config['_run_root'])/'orchestration-completion-receipt.json',{
        'state':progress['state'],'verified_at':dataset.utc_now(),'accepted_scenes':300,
        'stereo_pairs':66000,'RAW_arrays':132000,'environment_counts':dict.fromkeys(pilot.ENVIRONMENTS,100),
        'capture_identity':freeze_recipe(config),'native_audit_sha256':parents.sha256_file(Path(config['_run_root'])/'campaign-audit.json'),
        'export_receipt_sha256':parents.sha256_file(Path(config['_run_root'])/'export-receipt.json'),
        'visual_review_sha256':parents.sha256_file(Path(config['_run_root'])/'visual-review.json'),
        'remaining700_started':False})
    from clid_scene_verification import validate_campaign
    validate_campaign(config)
    return progress


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--config',required=True)
    parser.add_argument('--phase',required=True)
    parser.add_argument('--environments',nargs='+')
    parser.add_argument('--editor',default=pilot.DEFAULT_EDITOR)
    args = parser.parse_args(argv)
    assert args.phase in ('import','scout','capture','refresh','publish','publish-once','finalize')
    config = load_config(args.config)
    environments = args.environments or list(pilot.ENVIRONMENTS)
    if len(set(environments))!=len(environments) or set(environments)-set(pilot.ENVIRONMENTS):
        raise ValueError('Only Sewer, Museum and Mall are allowed')
    cv2.setNumThreads(1)
    if args.phase=='import':
        with native_writer_lock(config):
            import_retained(config)
    elif args.phase=='scout':
        for name in environments:
            discover_map(config,name,args.editor)
    elif args.phase=='capture':
        with native_writer_lock(config):
            for name in environments:
                capture_map(config,name,args.editor)
    elif args.phase in ('publish','publish-once'):
        publish_loop(config,once=args.phase=='publish-once')
    elif args.phase=='finalize':
        with native_writer_lock(config):
            finalize(config)
    else:
        with native_writer_lock(config):
            print(json.dumps(refresh(config),indent=2))


if __name__=='__main__':
    main()
