# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Bounded automatic100-scene pilot with reusable full CLID sweeps."""

import argparse
from collections import Counter
import contextlib
import dataclasses
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import numpy as np

import clid_auto_discovery as discovery
import clid_parent_checkpoint as parents
import clid_path_collection as paths
import clid_sim_capture as capture
import clid_sim_dataset as dataset
import clid_temporal_gate as temporal_gate
from clid_scout_session import LowresScoutSession, paired_frame


DEFAULT_EDITOR = '/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor'
ENVIRONMENTS = ('sewer', 'museum', 'shopping_mall_scene')


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, value):
    dataset._atomic_json(Path(path), value)


def append_event(path, value):
    with Path(path).open('a') as handle:
        handle.write(parents.canonical_json(dict(value, recorded_at=dataset.utc_now())) + '\n')
        handle.flush()
        os.fsync(handle.fileno())


def limited_targets(quotas, limit):
    result = { name: 0 for name in quotas }
    for _ in range(min(int(limit), sum(quotas.values()))):
        available = [ name for name in quotas if result[name] < quotas[name] ]
        chosen = min(available, key=lambda name: (result[name], list(quotas).index(name)))
        result[chosen] += 1
    return result


def load_config(path):
    source = Path(path).expanduser().resolve()
    value = read_json(source)
    root = source.parent
    if root.is_relative_to('/mnt/share/nas'):
        raise ValueError('Pilot output must be local; reference NAS is read-only')
    if value.get('authorized_limit') != 100 or value.get('campaign_total') != 1000:
        raise ValueError('This runner is authorized for exactly100 of the1000 campaign scenes')
    if set(value.get('pilot_quotas', {})) != set(ENVIRONMENTS) or sum(value['pilot_quotas'].values()) != 100:
        raise ValueError('Pilot quotas must total100 across Sewer, Museum and Mall only')
    if any(int(count) != count or count < 1 for count in value['pilot_quotas'].values()):
        raise ValueError('Pilot quotas must be positive integers')
    if (value.get('integration_samples'), value.get('render_scale')) != (8,2):
        raise ValueError('Reusable production pilot requires8 samples and2x rendering')
    if type(value.get('overlap_encoding',False)) is not bool:
        raise ValueError('overlap_encoding must be an explicit boolean')
    warmup = value.get('initial_capture_warmup_frames',0)
    if type(warmup) is not int or not 0 <= warmup <= 128:
        raise ValueError('initial_capture_warmup_frames must be an integer0..128')
    overrides = value.get('renderer_overrides',{})
    if not isinstance(overrides,dict) or any(not isinstance(name,str) or type(number) is not int for name,number in overrides.items()):
        raise ValueError('renderer_overrides must map CVar names to explicit integer values')
    temporal_gate._thresholds(value.get('temporal_quality_gate'))
    if value.get('powers_percent') != list(range(0,101,10)):
        raise ValueError('Pilot requires the complete11-power grid')
    if value.get('exposures_us') != [250,1000,4000,16667,66667] or value.get('gains_db') != [0,6,12,18]:
        raise ValueError('Pilot requires the real5-exposure/4-gain grid')
    if not 0 < float(value.get('camera_height_cm', 0)) < 300:
        raise ValueError('Pilot camera height must be explicit and within0..300cm')
    profile = Path(value['reference_profile']).expanduser().resolve()
    if parents.sha256_file(profile) != value['reference_profile_sha256']:
        raise ValueError('Frozen reference profile checksum mismatch')
    rig = Path(value['rig']).expanduser().resolve()
    if not (rig/'calibration/rig.json').is_file():
        raise ValueError('Rig calibration is missing')
    value['_config_path'] = str(source)
    value['_run_root'] = str(root)
    value['_config_sha256'] = parents.sha256_file(source)
    return value


def policy_from_config(config):
    return capture.CapturePolicy(
        scene_light_scale=float(config['scene_light_scale']), integration_samples=8, render_scale=2,
        startup_frames=90, warmup_frames=30, beacon_power_curve=config.get('beacon_curve'))


def spec_from_config(config):
    return dataset.DatasetSpec(
        exposures_us=tuple(config['exposures_us']), gains_db=tuple(float(gain) for gain in config['gains_db']),
        light_levels_percent=tuple(config['powers_percent']), integration_samples=8, render_scale=2)


def map_file(environment):
    path = dataset.EnvironmentSpec.from_id(environment).map_path
    return REPO/'cpp/unreal_projects/SpearSim/Content'/f'{path.removeprefix("/Game/")}.umap'


def source_identity(config):
    names = ('clid_auto_pilot.py', 'clid_auto_discovery.py', 'clid_scout_session.py',
             'clid_sim_capture.py', 'clid_sim_dataset.py', 'clid_sim_export.py',
             'clid_sensor_response.py', 'clid_parent_checkpoint.py', 'clid_encoding_pipeline.py',
             'clid_temporal_gate.py', 'sequence_sampling.py',
             'stereo_capture_session.py', 'sewer_stereo_raw.py', 'render_recorded_path.py',
             'run_orbit_collection.py', 'matched_beacon.py', 'beacon_power_response.py',
             'static_render_settings.py')
    identity = {
        'config_sha256': config['_config_sha256'],
        'reference_profile_sha256': config['reference_profile_sha256'],
        'rig_sha256': parents.sha256_file(Path(config['rig'])/'calibration/rig.json'),
        'world_map_sha256': { name: parents.sha256_file(map_file(name)) for name in ENVIRONMENTS },
        'implementation_sha256': { name: parents.sha256_file(HERE/name) for name in names },
        'native_sp_services_sha256': parents.sha256_file(
            REPO/'cpp/unreal_projects/SpearSim/Binaries/Linux/libUnrealEditor-SpServices.so'),
        'beacon': capture._resolved_beacon_policy(policy_from_config(config)),
        'limit': 100,
    }
    if config.get('_continuation_path'):
        import clid_acquisition_continuation as continuation
        identity['implementation_sha256']['clid_acquisition_continuation.py'] = parents.sha256_file(HERE/'clid_acquisition_continuation.py')
        generation = continuation.validate_continuation(config,config['_continuation_path'],identity)
        config['_acquisition_generation'] = generation
        identity['acquisition_generation'] = generation['identity']
    return identity


def freeze_inputs(config, phase):
    root = Path(config['_run_root'])
    current = source_identity(config)
    target = root/f'{phase}-input-freeze.json'
    generation = config.get('_acquisition_generation')
    if generation is not None:
        if phase != 'capture':
            raise ValueError('Acquisition continuation cannot change frozen discovery inputs')
        target = root/f'capture-input-freeze-{generation["identity"]["generation_id"]}.json'
    if target.exists():
        if read_json(target)['identity'] != current:
            raise ValueError(f'{phase} inputs changed; preserve this run and use a fresh campaign ID')
    else:
        write_json(target, {'identity':current, 'created_at':dataset.utc_now()})
    return current


def verify_level(game, environment):
    library = game.get_unreal_object(uclass='UGameplayStatics')
    observed = library.call('GetCurrentLevelName', args={'bRemovePrefixString':True}, as_value=True)
    expected = environment.map_path.rsplit('/',1)[-1]
    if str(observed) != expected:
        raise RuntimeError(f'Runtime map mismatch: expected{expected}, observed{observed}')
    return {'expected':expected, 'observed':str(observed), 'accepted':True}


@contextlib.contextmanager
def runtime(config, environment_id, editor, scout=False):
    import render_recorded_path as replay
    import sewer_stereo_raw as stereo
    from static_render_settings import StaticRenderSettings
    from stereo_capture_session import StereoCaptureSession
    policy = policy_from_config(config)
    environment = dataset.EnvironmentSpec.from_id(environment_id)
    instance = game = session = settings = None
    try:
        instance, game, controls = capture._make_runtime(environment, policy, Path(config['rig']), Path(editor))
        def configure():
            verified = verify_level(game, environment)
            pc = replay.flashlight_live.get_player_controller(game)
            replay.flashlight_live.apply_live_runtime_render_config(game, pc, controls)
            scaled, skipped = replay.flashlight_live.scale_scene_light_intensities(game, policy.scene_light_scale)
            if int(scaled) < 1:
                raise RuntimeError('No scene light components were available for explicit scaling')
            return dict(verified, scaled_light_components=int(scaled), skipped_light_components=int(skipped))
        checks = paired_frame(instance, configure)
        calibration = stereo.load_calibration(str(config['rig']))
        if scout:
            session = LowresScoutSession(instance, game, calibration, controls,
                                         Path(config['_run_root'])/'discovery'/environment_id/'previews')
        else:
            overrides = {'r.Shadow.Virtual.MaxPhysicalPages':8192}
            overrides.update(config.get('renderer_overrides',{}))
            settings = StaticRenderSettings(instance,game,overrides)
            readbacks = settings.apply()
            checks['renderer_overrides'] = {'requested':overrides,'readbacks':readbacks}
            session = StereoCaptureSession(instance, game, calibration, controls, policy.overscan)
        yield instance, game, session, calibration, checks
    finally:
        primary = sys.exc_info()[0] is not None
        was_healthy = instance is not None and capture.runtime_is_healthy(instance,session)
        errors = []
        for resource, method in ((session,'close'), (settings,'restore'), (instance,'close')):
            if resource is not None:
                try:
                    getattr(resource, method)()
                except BaseException as error:
                    errors.append(f'{method}: {error}')
        if errors:
            append_event(Path(config['_run_root'])/'events.jsonl', {'event':'cleanup_errors', 'errors':errors})
            if not primary and was_healthy:
                raise RuntimeError('; '.join(errors))


class StorageGuard:
    def __init__(self, root, maximum_bytes, minimum_free_bytes):
        self.root = Path(root)
        self.maximum = int(maximum_bytes)
        self.minimum_free = int(minimum_free_bytes)
        files = [ path.stat() for path in self.root.rglob('*') if path.is_file() ]
        self.bytes = sum(item.st_size for item in files)
        self.accounted = { (item.st_dev,item.st_ino) for item in files }
        self.last_check = 0.0

    def check(self, reserve=0, **unused):
        if self.bytes + int(reserve) > self.maximum:
            raise RuntimeError('Pilot storage cap would be exceeded')
        now = time.monotonic()
        if now - self.last_check >= 10.0:
            if shutil.disk_usage(self.root).free - int(reserve) < self.minimum_free:
                raise RuntimeError('Pilot filesystem free-space floor would be exceeded')
            self.last_check = now

    def account(self, path):
        for path in Path(path).rglob('*'):
            if path.is_file():
                item = path.stat()
                key = (item.st_dev,item.st_ino)
                if key not in self.accounted:
                    self.bytes += item.st_size
                    self.accounted.add(key)
        self.check()


def scene_signal_gate(scene_path):
    scene = read_json(Path(scene_path)/dataset.SCENE_MANIFEST_NAME)
    useful = {'left':[], 'right':[]}
    for item in scene['captures']:
        side = read_json(Path(scene_path)/item['sidecar'])
        stats = side['metadata']['raw_code_statistics']
        if (stats['p50_code'] > 64 and stats['p99_code'] - stats['p01_code'] > 128
                and stats['uint16_ceiling_fraction'] < 0.01):
            useful[item['eye']].append([item['power_percent'],item['exposure_us'],side['gain_db']])
    joint = sorted(set(map(tuple,useful['left'])) & set(map(tuple,useful['right'])))
    return {
        'passed':bool(useful['left'] and useful['right'] and joint),
        'useful_coordinate_count':{ eye:len(values) for eye,values in useful.items() },
        'joint_useful_coordinate_count':len(joint), 'joint_examples':[ list(value) for value in joint[:8] ],
        'thresholds':{'median_code_gt':64,'p99_minus_p01_gt':128,'quantizer_ceiling_fraction_lt':0.01},
        'status':'deterministic_signal_check_only_visual_review_pending',
        'limitation':'These synthetic-code heuristics establish basic usable bracket coverage, not physical or perceptual certification. Long-exposure clipping elsewhere is allowed.',
    }


def revalidate_candidate(game, calibration, candidate, camera_height_cm, minimum_room_headroom_m=2.0):
    probe = capture.RecordedPathRuntimeEvidence(game,calibration=calibration)
    thresholds = {'camera_height_cm':float(camera_height_cm)}
    outcomes = {}
    interior = None
    for name in discovery.GATE_NAMES:
        accepted,evidence = probe.check(name,candidate,thresholds)
        outcomes[name] = {'accepted':bool(accepted),'evidence':evidence}
        if not accepted:
            raise ValueError(f'Full-resolution rig revalidation failed: {name}')
        if name == 'ceiling_enclosure':
            interior = evidence
    if interior is None or interior.get('contract') != capture.INTERIOR_EVIDENCE_CONTRACT:
        raise ValueError('Fresh authoritative interior acceptance evidence is missing')
    observed = float(camera_height_cm) + float(interior['ceiling']['distance_cm'])
    outcomes['room_headroom'] = {'accepted':observed >= 100*minimum_room_headroom_m,
                                 'evidence':{'observed_floor_to_ceiling_cm':observed,
                                             'minimum_floor_to_ceiling_cm':100*minimum_room_headroom_m}}
    if not outcomes['room_headroom']['accepted']:
        raise ValueError('Full-resolution rig revalidation failed: insufficient room headroom')
    return outcomes,interior


def open_writer(config, reconcile=True):
    root = Path(config['_run_root'])/'dataset'
    spec = spec_from_config(config)
    environments = [ dataclasses.replace(dataset.EnvironmentSpec.from_id(name), target_scene_count=config['pilot_quotas'][name]) for name in ENVIRONMENTS ]
    manifest = dataset.default_manifest(spec=spec, environments=environments)
    manifest['calibration'] = capture._sanitized_calibration(Path(config['rig']))
    manifest['capture_policy'] = dict(dataclasses.asdict(policy_from_config(config)),
                                      camera_height_cm=config['camera_height_cm'],
                                      minimum_room_headroom_m=2.0,
                                      renderer_overrides=config.get('renderer_overrides',{}),
                                      renderer_policy=config.get('renderer_policy','render_current_light_v2' if config.get('renderer_overrides') else 'legacy_lumen_history'),
                                      initial_capture_warmup_frames=config.get('initial_capture_warmup_frames',0),
                                      temporal_quality_gate=temporal_gate._thresholds(config.get('temporal_quality_gate')),
                                      resolved_beacon=capture._resolved_beacon_policy(policy_from_config(config)))
    manifest['auto_pilot'] = {'campaign_id':config['campaign_id'], 'config_sha256':config['_config_sha256'],
                              'reference_profile_sha256':config['reference_profile_sha256'], 'authorized_limit':100}
    writer = dataset.DatasetWriter(root, spec=spec, manifest=manifest, reconcile=False)
    if writer.manifest.get('auto_pilot') != manifest['auto_pilot']:
        raise ValueError('Existing pilot identity differs from the current config')
    if reconcile:
        writer.reconcile_scenes(strict=True)
    generation = config.get('_acquisition_generation')
    if generation is not None:
        generations = writer.manifest.setdefault('acquisition_generations',[])
        matching = [ row for row in generations if row.get('generation_id') == generation['identity']['generation_id'] ]
        if matching and matching != [generation['identity']]:
            raise ValueError('Recorded acquisition generation identity changed')
        if not matching:
            generations.append(generation['identity'])
            writer._write_manifest()
    return writer


def load_state(config):
    path = Path(config['_run_root'])/'pilot-state.json'
    if path.exists():
        state = read_json(path)
        if state['config_sha256'] != config['_config_sha256']:
            raise ValueError('Pilot state config identity changed')
        return state
    else:
        return {'config_sha256':config['_config_sha256'], 'assignments':[], 'timing':[], 'failures':[],
                'consecutive_failures':0}


def save_state(config, state):
    write_json(Path(config['_run_root'])/'pilot-state.json', state)


def temporal_assessment(config, scene_path, record):
    root = Path(scene_path)
    target = root/'qa/temporal_gate.json'
    thresholds = temporal_gate._thresholds(config.get('temporal_quality_gate'))
    fingerprints,inputs = {},{}
    try:
        names = ('scene.json','linear_parents/P0.00/parent.json','linear_parents/P0.00/left.npy',
                 'linear_parents/P0.00/right.npy','qa/end_off/parent.json',
                 'qa/end_off/left.npy','qa/end_off/right.npy')
        for name in names:
            path = root/name
            if not path.resolve().is_relative_to(root.resolve()):
                raise ValueError('Temporal gate input escapes its scene')
            stat = path.stat()
            fingerprints[name] = [stat.st_size,stat.st_mtime_ns]
        inputs = {
            'scene_manifest':parents.sha256_file(root/dataset.SCENE_MANIFEST_NAME),
            'source_parent_manifest':parents.sha256_file(root/'linear_parents/P0.00/parent.json'),
            'end_parent_manifest':parents.sha256_file(root/'qa/end_off/parent.json'),
            'source_eye_parents':record['temporal_qa']['start_checkpoint']['eye_parent_sha256'],
            'end_eye_parents':record['temporal_qa']['end_checkpoint']['eye_parent_sha256'],
        }
    except (OSError,KeyError,TypeError,ValueError):
        fingerprints,inputs = {},{}
    try:
        cached = read_json(target) if target.exists() else None
    except (OSError,ValueError,TypeError):
        cached = None
    if (inputs and isinstance(cached,dict) and type(cached.get('passed')) is bool
            and cached.get('status') == temporal_gate.STATUS
            and cached.get('thresholds') == thresholds and cached.get('input_sha256') == inputs
            and cached.get('input_fingerprints') == fingerprints):
        return cached
    else:
        result = temporal_gate.scene_temporal_gate(root,config.get('temporal_quality_gate'))
        result['input_fingerprints'] = fingerprints
        write_json(target,result)
        return result


def current_scenes(config, writer):
    result = []
    for entry in writer.manifest['scenes']:
        path = writer.root/entry['path']
        record = read_json(path/dataset.SCENE_MANIFEST_NAME)
        if config.get('_acquisition_generation') is not None:
            import clid_acquisition_continuation as continuation
            continuation.validate_scene_generation(record,config['_acquisition_generation'])
        gate = record.get('pilot_signal_gate')
        if gate is None:
            gate = scene_signal_gate(path)
        if not gate['passed']:
            continue
        temporal = temporal_assessment(config,path,record)
        if (not temporal['passed'] or temporal['input_sha256'].get('scene_manifest')
                != parents.sha256_file(path/dataset.SCENE_MANIFEST_NAME)):
            continue
        provenance = record.get('pose_provenance',{})
        result.append({'scene_id':entry['scene_id'],'environment_id':entry['environment_id'],
                       'path':str(path),'candidate_id':provenance.get('candidate_id'),
                       'location_id':provenance.get('location_id'),'split':provenance.get('split'),
                       'pose':record['pose'],'pilot_signal_gate':gate,'stage_timings':record.get('stage_timings',{}),
                       'temporal_qa':record.get('temporal_qa'),
                       'pilot_temporal_gate':temporal,
                       'qualified':True,'accepted':False})
    return result


def update_progress(config, writer, state, status):
    root = Path(config['_run_root'])
    scenes = current_scenes(config,writer) if writer is not None else []
    review_path = root/'visual-review.json'
    review = read_json(review_path) if review_path.exists() else {}
    accepted_ids = set(review.get('accepted_scene_ids',[]))
    qualified_ids = { row['scene_id'] for row in scenes }
    if not accepted_ids <= qualified_ids:
        raise ValueError('Visual review references a scene that is not technically qualified')
    if accepted_ids:
        if review.get('config_sha256') != config['_config_sha256']:
            raise ValueError('Visual review config checksum mismatch')
        hashes = review.get('scene_manifest_sha256',{})
        for row in scenes:
            if row['scene_id'] in accepted_ids:
                if hashes.get(row['scene_id']) != parents.sha256_file(Path(row['path'])/dataset.SCENE_MANIFEST_NAME):
                    raise ValueError(f'Visual review scene checksum mismatch: {row["scene_id"]}')
    for row in scenes:
        row['accepted'] = row['scene_id'] in accepted_ids
    qualified = len(scenes)
    if qualified > 100 or len(accepted_ids) > 100:
        raise ValueError('Authorized100-scene maximum exceeded')
    durations = [ row['duration_seconds'] for row in state['timing'] if row.get('qualified') ]
    mean = None if not durations else sum(durations)/len(durations)
    per_environment = {
        name:{'target':config['pilot_quotas'][name],
              'qualified':sum(row['environment_id'] == name for row in scenes),
              'accepted':sum(row['environment_id'] == name and row['accepted'] for row in scenes)}
        for name in ENVIRONMENTS
    }
    if any(row['qualified'] > row['target'] for row in per_environment.values()):
        raise ValueError('Authorized per-environment quota exceeded')
    progress = {
        'state':status, 'authorized_limit':100, 'campaign_total':1000,
        'qualified_scene_count':qualified, 'accepted_scene_count':len(accepted_ids),
        'review_pending_scene_count':qualified - len(accepted_ids),
        'campaign_remaining':1000 - len(accepted_ids), 'per_environment':per_environment,
        'scenes':scenes, 'failures':state['failures'], 'updated_at':dataset.utc_now(),
        'timing':{'mean_scene_seconds':mean, 'eta_seconds':None if mean is None else (100 - qualified)*mean,
                  'scene_runs':state['timing']},
        'capture_limit_is_not_campaign_total':True,
    }
    write_json(root/'progress.json',progress)
    return progress


def discover_phase(config, environments, editor):
    root = Path(config['_run_root'])
    freeze_inputs(config,'discovery')
    for name in environments:
        catalog_path = root/'discovery'/name/'catalog.json'
        if catalog_path.exists() and read_json(catalog_path).get('status') == 'complete':
            continue
        started = time.monotonic()
        with runtime(config,name,editor,scout=True) as (instance,game,session,calibration,checks):
            result = discovery.discover(
                instance,game,dataset.EnvironmentSpec.from_id(name),config['reference_profile'],root/'discovery'/name,
                scout_callback=session,calibration=calibration,
                config={'target_count':config['pilot_quotas'][name], 'max_columns':4096,
                        'scout_location_multiplier':6,'camera_height_m':float(config['camera_height_cm'])/100.0,
                        'minimum_separation_m':float(config['minimum_spatial_separation_m']),
                        'seed':int(config['seed'])})
        write_json(root/'discovery'/name/'runner-evidence.json',
                   {'runtime_checks':checks,'total_seconds':time.monotonic() - started,
                    'selected_location_count':result['selected_location_count'],'timings':result['timings']})


def freeze_catalog(config, name):
    root = Path(config['_run_root'])
    path = root/'discovery'/name/'catalog.json'
    catalog = read_json(path)
    if catalog['status'] != 'complete':
        raise ValueError(f'Discovery is incomplete for{name}')
    identity = {'environment_id':name,'catalog_sha256':parents.sha256_file(path),
                'identity_sha256':catalog['identity_sha256']}
    frozen = root/f'catalog-freeze-{name}.json'
    if frozen.exists() and read_json(frozen) != identity:
        raise ValueError(f'Frozen candidate catalog changed for{name}')
    write_json(frozen,identity)
    return catalog,identity


def next_candidate(catalog, state, qualified, environment, separation_m):
    used_locations = { row['location_id'] for row in qualified if row['environment_id'] == environment }
    failed_locations = { row['location_id'] for row in state['assignments'] if row['environment_id'] == environment and row['status'] == 'rejected' }
    pending = [ row for row in state['assignments'] if row['environment_id'] == environment and row['status'] == 'pending' ]
    if pending:
        assignment = pending[-1]
        return next(row for row in catalog['candidates'] if row['id'] == assignment['candidate_id']),assignment
    indexed = { row['id']:row for row in catalog['candidates'] }
    for candidate in catalog['selected'] + catalog['reserve']:
        if candidate['location_id'] in used_locations or candidate['location_id'] in failed_locations:
            continue
        position = discovery._position(candidate)
        nearby = [ row for row in qualified if row['environment_id'] == environment ]
        if any(np.linalg.norm(position - np.asarray([row['pose']['location'][axis] for axis in 'xyz'])) < 100*separation_m for row in nearby):
            continue
        if any(row['split'] != candidate['split'] and np.linalg.norm(position - np.asarray([row['pose']['location'][axis] for axis in 'xyz'])) < 300 for row in nearby):
            continue
        if any(discovery._same_view(candidate,indexed[row['candidate_id']])
               for row in nearby if row.get('candidate_id') in indexed):
            continue
        assignment = {'scene_id':f'{environment}-auto-{candidate["location_id"][:16]}-a01',
                      'environment_id':environment,'candidate_id':candidate['id'],
                      'location_id':candidate['location_id'],'status':'pending','attempts':0}
        state['assignments'].append(assignment)
        return candidate,assignment
    raise discovery.DiscoveryCapacityError(f'{environment}: qualified replacement pool exhausted')


def quarantine(config, writer, assignment, reason):
    name,scene_id = assignment['environment_id'],assignment['scene_id']
    final = writer.scene_path(name,scene_id)
    source = final if final.exists() else final.with_name(f'.{scene_id}.in_progress')
    if source.exists():
        target = Path(config['_run_root'])/'quarantine'/name/scene_id
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():
            raise RuntimeError('Refusing to overwrite an existing quarantined attempt')
        os.rename(source,target)
        append_event(Path(config['_run_root'])/'events.jsonl',
                     {'event':'quarantine','source':str(source),'destination':str(target),'reason':reason})
    else:
        target = None
    writer.manifest['scenes'] = [ row for row in writer.manifest['scenes'] if row['scene_id'] != scene_id ]
    writer._write_manifest()
    assignment['status'] = 'rejected'
    return target


def restart_pending_acquisition(config, writer, state, assignment):
    if config.get('_acquisition_generation') is None or not assignment.get('initial_capture_warmup'):
        return False
    final = writer.scene_path(assignment['environment_id'],assignment['scene_id'])
    if final.exists():
        return False
    pending = final.with_name(f'.{final.name}.in_progress')
    if pending.exists():
        quarantine(config,writer,assignment,'Interrupted acquisition: engine-local lighting warmup cannot be reused')
        save_state(config,state)
        return True
    else:
        assignment.setdefault('superseded_initial_capture_warmups',[]).append(assignment.pop('initial_capture_warmup'))
        save_state(config,state)
        append_event(Path(config['_run_root'])/'events.jsonl',
                     {'event':'repeat_warmup_after_engine_restart','scene_id':assignment['scene_id']})
        return False


def capture_phase(config, environments, editor, limit):
    root = Path(config['_run_root'])
    frozen = freeze_inputs(config,'capture')
    writer = open_writer(config)
    state = load_state(config)
    guard = StorageGuard(root,config['maximum_run_bytes'],config['minimum_free_bytes'])
    targets = limited_targets({name:config['pilot_quotas'][name] for name in environments},limit)
    reserve = int(writer.spec.array_count*(writer.spec.width*writer.spec.height*2 + 128)*1.15
                  + 22*(writer.spec.width*writer.spec.height*3*2 + 128))
    for name in environments:
        catalog,catalog_identity = freeze_catalog(config,name)
        while True:
            progress = update_progress(config,writer,state,'capture_in_progress')
            if progress['per_environment'][name]['qualified'] >= targets[name]:
                break
            if source_identity(config) != frozen:
                raise ValueError('Capture source inputs changed during the pilot')
            candidate,assignment = next_candidate(catalog,state,progress['scenes'],name,
                                                   float(config['minimum_spatial_separation_m']))
            if restart_pending_acquisition(config,writer,state,assignment):
                continue
            save_state(config,state)
            runtime_failed = False
            with runtime(config,name,editor) as (instance,game,session,calibration,checks):
                opened = False
                while True:
                    progress = update_progress(config,writer,state,'capture_in_progress')
                    if progress['per_environment'][name]['qualified'] >= targets[name]:
                        break
                    candidate,assignment = next_candidate(catalog,state,progress['scenes'],name,
                                                           float(config['minimum_spatial_separation_m']))
                    save_state(config,state)
                    guard.check(reserve=reserve)
                    if source_identity(config) != frozen:
                        raise ValueError('Capture source inputs changed during the pilot')
                    scene_id = assignment['scene_id']
                    pose = candidate['pose']
                    timings = paths.StageTimings()
                    started = time.monotonic()
                    try:
                        if not opened:
                            with timings.measure('launch_setup_warmup'):
                                session.open(pose)
                                session.warmup(pose,90)
                                session.set_paused(True)
                            opened = True
                        with timings.measure('warmup'):
                            session.warmup(pose,30)
                        generation = config.get('_acquisition_generation')
                        if generation is not None:
                            import clid_acquisition_continuation as continuation
                            count = continuation.effective_warmup(config,generation,name,scene_id)
                        else:
                            count = config.get('initial_capture_warmup_frames',0)
                        if count and not assignment.get('initial_capture_warmup'):
                            evidence = {'power_percent':0,'frames':count,'records':[],
                                        'pixels_retained':False,'purpose':'Warm the actual auxiliary stereo views before canonical P0'}
                            with timings.measure('initial_capture_warmup'):
                                for _ in range(count):
                                    unused_linear,warm_record,unused_original = session.capture(dict(pose,id=scene_id),0)
                                    parents.require_beacon_off(warm_record)
                                    evidence['records'].append(warm_record)
                            assignment['initial_capture_warmup'] = evidence
                            save_state(config,state)
                        with timings.measure('pose_revalidation'):
                            clearance,interior = paired_frame(
                                instance,lambda:revalidate_candidate(game,calibration,candidate,config['camera_height_cm']))
                        final = writer.scene_path(name,scene_id)
                        if not final.exists():
                            def deadline():
                                if time.monotonic() - started > policy_from_config(config).scene_deadline_seconds:
                                    raise TimeoutError('Pilot scene deadline exceeded')
                            final = capture._capture_one_scene(
                                session,writer,dataset.EnvironmentSpec.from_id(name),scene_id,pose,
                                policy_from_config(config),deadline_check=deadline,resource_check=guard.check,
                                pose_source='automatic_scene_discovery',interior_evidence=interior,
                                provenance={'candidate_id':candidate['id'],'location_id':candidate['location_id'],
                                            'region_id':candidate['region_id'],'split':candidate['split'],
                                            'reference_profile_sha256':config['reference_profile_sha256'],
                                            'catalog_identity':catalog_identity,'source_identity':frozen,
                                            'acquisition_generation':None if generation is None else generation['identity'],
                                            'clearance_evidence':clearance,
                                            'initial_capture_warmup':assignment.get('initial_capture_warmup')},
                                stage_timings=timings,temporal_qa=True,
                                overlap_encoding=config.get('overlap_encoding',False),
                                encoding_worker_limits={'deadline_monotonic':started + policy_from_config(config).scene_deadline_seconds,
                                                        'minimum_free_bytes':config['minimum_free_bytes']})
                            guard.account(final)
                        with timings.measure('signal_gate'):
                            gate = scene_signal_gate(final)
                        record = read_json(final/dataset.SCENE_MANIFEST_NAME)
                        record['pilot_signal_gate'] = gate
                        record['stage_timings'] = timings.json()
                        record['runtime_map_checks'] = checks
                        write_json(final/dataset.SCENE_MANIFEST_NAME,record)
                        with timings.measure('temporal_signal_gate'):
                            temporal = temporal_assessment(config,final,record)
                        if not gate['passed']:
                            raise ValueError('Full-sweep basic signal gate failed')
                        if not temporal['passed']:
                            raise ValueError(f'Beacon-off temporal gate failed: {temporal.get("failed_checks",temporal.get("errors"))}')
                        assignment['status'] = 'qualified'
                        state['consecutive_failures'] = 0
                        state['timing'].append({'scene_id':scene_id,'environment_id':name,
                                                'duration_seconds':time.monotonic() - started,
                                                'stage_seconds':timings.json(),'qualified':True})
                        save_state(config,state)
                        update_progress(config,writer,state,'capture_in_progress')
                    except KeyboardInterrupt:
                        save_state(config,state)
                        update_progress(config,writer,state,'interrupted_recoverable_parents_preserved')
                        raise
                    except Exception as error:
                        assignment['attempts'] += 1
                        failure = {'scene_id':scene_id,'environment_id':name,'error':f'{type(error).__name__}: {error}',
                                   'stage_timings':timings.json(),'attempt':assignment['attempts']}
                        state['failures'].append(failure)
                        state['consecutive_failures'] = state.get('consecutive_failures',0) + 1
                        append_event(root/'events.jsonl',dict(failure,event='capture_failure'))
                        healthy = capture.runtime_is_healthy(instance,session)
                        if (healthy and assignment['attempts'] <= 1 and state['consecutive_failures'] < 3
                                and not writer.scene_path(name,scene_id).exists()
                                and not isinstance(error,parents.ParentCheckpointError)):
                            save_state(config,state)
                            continue
                        quarantined = quarantine(config,writer,assignment,failure['error'])
                        if quarantined is not None:
                            guard.account(quarantined)
                        save_state(config,state)
                        update_progress(config,writer,state,'replacing_failed_candidate')
                        if state['consecutive_failures'] >= 3:
                            raise RuntimeError('Three consecutive pilot failures; stopped without relaxing gates') from error
                        if not healthy:
                            runtime_failed = True
                            break
            if runtime_failed and sum(row['environment_id'] == name for row in state['failures'][-3:]) == 3:
                raise RuntimeError(f'{name}: repeated native runtime failures; stopped without relaxing gates')
    final_progress = update_progress(config,writer,state,'qualified_awaiting_visual_review')
    if final_progress['accepted_scene_count'] == 100:
        final_progress = update_progress(config,writer,state,'pilot_accepted_100_remaining_900_not_started')
    return final_progress


def audit_phase(config):
    freeze_inputs(config,'capture')
    writer = open_writer(config,reconcile=False)
    state = load_state(config)
    progress = update_progress(config,writer,state,'qualified_awaiting_visual_review')
    if progress['accepted_scene_count'] == 100:
        result = writer.finalize_dataset()
        progress = update_progress(config,writer,state,'pilot_accepted_100_remaining_900_not_started')
    else:
        result = dataset.audit_dataset(writer.root,strict=True,require_targets=len(writer.manifest['scenes']) == 100)
    write_json(Path(config['_run_root'])/'pilot-audit.json',result)
    return progress


def export_phase(config):
    import clid_sim_export
    progress = audit_phase(config)
    if progress['qualified_scene_count'] != 100 or progress['accepted_scene_count'] != 100:
        raise ValueError('Export waits until100 complete qualified scenes have recorded visual acceptance')
    root = Path(config['_run_root'])
    output = root/'clid-export'
    if output.exists():
        receipt = root/'export-receipt.json'
        if not receipt.exists():
            raise ValueError('Existing export lacks its verification receipt; refusing overwrite')
        return read_json(receipt)
    guard = StorageGuard(root,config['maximum_run_bytes'],config['minimum_free_bytes'])
    spec = spec_from_config(config)
    guard.check(reserve=int(100*spec.array_count*(spec.width*spec.height*2 + 128)*1.15))
    result = clid_sim_export.export_dataset(root/'dataset',output)
    write_json(root/'export-receipt.json',result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--config',required=True)
    parser.add_argument('--phase',default='all')
    parser.add_argument('--limit',type=int,default=100)
    parser.add_argument('--environments',nargs='+')
    parser.add_argument('--editor',default=DEFAULT_EDITOR)
    parser.add_argument('--continuation')
    args = parser.parse_args(argv)
    assert args.phase in ('discover','capture','audit','export','all')
    if not 1 <= args.limit <= 100:
        raise ValueError('--limit must be1..100; remaining900 are not authorized')
    config = load_config(args.config)
    if args.continuation:
        config['_continuation_path'] = str(Path(args.continuation).expanduser().resolve())
    environments = args.environments or list(ENVIRONMENTS)
    if not environments or len(set(environments)) != len(environments) or set(environments) - set(ENVIRONMENTS):
        raise ValueError('Only unique Sewer/Museum/Mall environments are allowed')
    if args.phase in ('discover','all'):
        discover_phase(config,environments,args.editor)
    if args.phase in ('capture','all'):
        capture_phase(config,environments,args.editor,args.limit)
    if args.phase in ('audit','all'):
        progress = audit_phase(config)
        print(json.dumps({key:progress[key] for key in ('state','qualified_scene_count','accepted_scene_count','campaign_remaining')},indent=2))
        if args.phase == 'all' and progress['accepted_scene_count'] == 100:
            export_phase(config)
    if args.phase == 'export':
        export_phase(config)


if __name__ == '__main__':
    main()
