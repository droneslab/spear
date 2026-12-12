# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Sampled derivative proof and metadata-only final campaign verification.

Receipts trust local immutable files: size/mtime/device/inode reuse deliberately
ignores ctime/nlink so adding immutable hardlinks does not invalidate a proof.
Deliberate same-size in-place edits with restored mtime require force=True.
No function here grants visual acceptance or starts a simulator.
"""

from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import platform
import time
from types import SimpleNamespace

import numpy as np

import clid_parent_checkpoint as parents
import clid_sensor_response as response
import clid_sim_dataset as dataset


DERIVATIVE_CONTRACT = 'spear.clid_scene_derivatives.v1'
CAMPAIGN_CONTRACT = 'spear.rich_scene_300_completion.v1'
HERE = Path(__file__).resolve().parent
ENVIRONMENTS = ('sewer','museum','shopping_mall_scene')
EXPECTED_MAP_COUNTS = dict.fromkeys(ENVIRONMENTS,100)
POWERS = (0,50,100)
EXPOSURES = (250,66667)
GAINS = (0.0,18.0)
EYES = ('left','right')
COORDINATES = {(power,exposure,gain,eye) for power in POWERS for exposure in EXPOSURES for gain in GAINS for eye in EYES}
VOLATILE_RECEIPT_KEYS = {'receipt_identity_sha256','cache_reused','validated_at','receipt_path'}


class VerificationError(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise VerificationError(message)


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False).encode()


def _hash(payload):
    return hashlib.sha256(payload).hexdigest()


def _read(path):
    payload = Path(path).read_bytes()
    value = json.loads(payload)
    _require(isinstance(value,dict),f'Expected a JSON object: {path}')
    return value,payload


def _path(path):
    value = Path(path).expanduser().absolute()
    for item in (value,*value.parents):
        _require(not item.is_symlink(),f'Symlink is not an immutable input: {item}')
    return value.resolve()


def _inside(root, relative):
    name = dataset._portable_relative_path(relative,'verification input')
    result = _path(root/name)
    _require(result.is_relative_to(root),f'Input escapes its scene: {relative}')
    return result


def _stamp(path):
    value = Path(path).stat()
    _require(Path(path).is_file(),f'Input is not a regular file: {path}')
    return [value.st_size,value.st_mtime_ns,value.st_dev,value.st_ino]


def _source_hashes():
    paths = [Path(__file__),Path(parents.__file__),Path(response.__file__),Path(dataset.__file__)]
    _require(all(path.resolve().parent == HERE for path in paths),'Verifier modules were imported from unexpected package paths')
    return {path.name:parents.sha256_file(path) for path in paths}


LOADED_IMPLEMENTATION_SOURCES = _source_hashes()


def verification_implementation_sha256():
    current = _source_hashes()
    _require(current == LOADED_IMPLEMENTATION_SOURCES,'Verification source changed after import; restart the verifier')
    identity = {'sources_sha256':current,'python':platform.python_version(),'numpy':np.__version__,
                'coordinates':sorted(COORDINATES),'contract':DERIVATIVE_CONTRACT}
    return _hash(_canonical(identity))


def _receipt_identity(receipt):
    return _hash(_canonical({key:value for key,value in receipt.items() if key not in VOLATILE_RECEIPT_KEYS}))


def _receipt_path(scene, receipt_path):
    target = _path(receipt_path if receipt_path is not None else
                   scene.parents[2]/'derivative-receipts'/f'{scene.parent.name}__{scene.name}.json')
    _require(not target.is_relative_to(scene) and not target.is_relative_to('/mnt/share/nas'),
             'Derivative receipts must be outside the immutable scene and off the NAS')
    return target


def _scene_context(scene):
    record,payload = _read(scene/dataset.SCENE_MANIFEST_NAME)
    _require(record.get('state') == 'complete','Derivative proof requires a complete scene')
    _require(record.get('scene_id') == scene.name and record.get('environment_id') == scene.parent.name,
             'Scene identity differs from its directory')
    spec = dataset.spec_from_schedule(record['schedule'])
    _require(spec.pair_count == 220 and spec.array_count == 440
             and spec.light_levels_percent == tuple(range(0,101,10))
             and spec.exposures_us == (250,1000,4000,16667,66667)
             and spec.gain_values == (0.0,6.0,12.0,18.0)
             and (spec.integration_samples,spec.render_scale) == (8,2),'Scene is not the full220-pair recipe')
    model = record.get('gain_response_model')
    _require(model == response.response_model(True),'Declared response differs from the supported empirical model')
    identity = record['parent_checkpoint_identity']
    _require(record.get('parent_checkpoint_contract') == parents.CONTRACT
             and identity.get('gain_response_model') == model and identity.get('schedule') == spec.to_json(),
             'Scene/parent response, schedule or checkpoint contract differs')
    _require(identity.get('pose_provenance') == record.get('pose_provenance'),'Scene/parent acquisition provenance differs')
    for name in ('scene_id','environment_id','map_path','pose_sha256'):
        _require(identity.get(name) == record.get(name) and record.get(name) is not None,
                 f'Scene/parent identity differs: {name}')
    _require(dataset.pose_sha256(record['pose']) == record['pose_sha256'],'Scene pose checksum differs')
    index = {}
    for capture in record['captures']:
        coordinate = (capture['power_percent'],capture['exposure_us'],float(capture.get('gain_db',spec.gain_db)),capture['eye'])
        _require(coordinate not in index,'Duplicate capture coordinate')
        index[coordinate] = capture
    expected = {(power,exposure,gain,eye) for power in spec.light_levels_percent
                for exposure in spec.exposures_us for gain in spec.gain_values for eye in EYES}
    _require(set(index) == expected,'Scene capture coordinates do not match the full grid')
    fingerprints = {dataset.SCENE_MANIFEST_NAME:_stamp(scene/dataset.SCENE_MANIFEST_NAME)}
    hashes = {dataset.SCENE_MANIFEST_NAME:_hash(payload)}
    checkpoints = {}
    parent_identity_sha = _hash(_canonical(identity))
    for power in POWERS:
        reference = record['parent_checkpoints'][str(power)]
        relative = f'linear_parents/P{power/100.0:.2f}/parent.json'
        _require(reference.get('path') == relative,'Parent checkpoint path differs from its power')
        path = _inside(scene,relative)
        parent,parent_payload = _read(path)
        _require(parent.get('contract') == parents.CONTRACT and parent.get('identity') == identity
                 and parent.get('identity_sha256') == parent_identity_sha and parent.get('power_percent') == power,
                 'Retained parent identity, contract or power differs')
        runtime = parent['record']
        _require(parent.get('transaction_identity') == runtime.get('transaction_identity')
                 and runtime.get('transaction_identity') not in (None,'',0)
                 and runtime.get('power_percent') == power,'Retained parent transaction or runtime power differs')
        _require(parent['sampling'].get('samples') == spec.integration_samples,'Retained parent integration differs')
        expected_reference = {'path':relative,'sha256':_hash(parent_payload),'identity_sha256':parent_identity_sha,
                              'power_percent':power,'eye_parent_sha256':{eye:parent['eyes'][eye]['sha256'] for eye in EYES}}
        _require(reference == expected_reference,'Scene parent reference differs from retained parent evidence')
        fingerprints[relative] = _stamp(path)
        hashes[relative] = expected_reference['sha256']
        for eye in EYES:
            entry = parent['eyes'][eye]
            _require(entry.get('path') == f'{eye}.npy' and entry.get('shape') == [spec.height,spec.width,3]
                     and entry.get('dtype') == '<f2','Retained parent declaration is not matching FP16 RGB')
            name = f'linear_parents/P{power/100.0:.2f}/{eye}.npy'
            fingerprints[name] = _stamp(_inside(scene,name))
            hashes[name] = entry['sha256']
        checkpoints[power] = (parent,reference)
    for coordinate in sorted(COORDINATES):
        capture = index[coordinate]
        for name in (capture['path'],capture['sidecar']):
            _require(name not in fingerprints,'Sampled payload/sidecar paths alias')
            fingerprints[name] = _stamp(_inside(scene,name))
        hashes[capture['path']] = capture['sha256']
    _require(len(fingerprints) == 58,'The exact sampled proof input set must contain58files')
    return {'record':record,'scene_manifest_sha256':_hash(payload),'spec':spec,'model':model,
            'model_sha256':_hash(_canonical(model)),'index':index,'parents':checkpoints,
            'input_fingerprints':fingerprints,'declared_input_sha256':hashes}


def _cache_matches(scene, context, receipt, implementation):
    if not isinstance(receipt,dict):
        return False
    try:
        coordinates = {(row['power_percent'],row['exposure_us'],float(row['gain_db']),row['eye']) for row in receipt['samples']}
        return (receipt.get('contract') == DERIVATIVE_CONTRACT and receipt.get('passed') is True
                and receipt.get('scene_path') == str(scene) and receipt.get('check_count') == 24
                and receipt.get('exact_count') == 24 and receipt.get('errors') == []
                and len(receipt['samples']) == 24 and coordinates == COORDINATES
                and all(row.get('passed') is True for row in receipt['samples'])
                and receipt.get('scene_manifest_sha256') == context['scene_manifest_sha256']
                and receipt.get('model_sha256') == context['model_sha256']
                and receipt.get('implementation_sha256') == implementation
                and receipt.get('implementation_sources_sha256') == LOADED_IMPLEMENTATION_SOURCES
                and receipt.get('input_fingerprints') == context['input_fingerprints']
                and set(receipt['input_sha256']) == set(context['input_fingerprints'])
                and all(receipt['input_sha256'].get(name) == digest for name,digest in context['declared_input_sha256'].items())
                and all(isinstance(value,str) and len(value) == 64 for value in receipt['input_sha256'].values())
                and receipt.get('receipt_identity_sha256') == _receipt_identity(receipt))
    except (KeyError,TypeError,ValueError):
        return False


def _expected_rggb(parent, exposure, gain, model):
    """Independent implementation of the declared response; no producer encoder call."""
    values = np.asarray(parent,dtype=np.float64)
    height,width = values.shape[:2]
    mosaic = np.empty((height,width),dtype=np.float64)
    mosaic[0::2,0::2] = values[0::2,0::2,0]
    mosaic[0::2,1::2] = values[0::2,1::2,1]
    mosaic[1::2,0::2] = values[1::2,0::2,1]
    mosaic[1::2,1::2] = values[1::2,1::2,2]
    ratios = model['gain_ratios_to_0db']
    ratio = float(ratios[str(float(gain))])/float(ratios[str(float(model['reference_gain_db']))])
    factor = float(model['codes_per_linear_at_reference'])*float(exposure)/float(model['reference_exposure_us'])*ratio
    return np.clip(np.floor(np.maximum(mosaic,0)*factor + 0.5),0,65535).astype('<u2')


def validate_scene_derivative_receipt(scene_path, receipt):
    """Validate an existing complete proof with fresh metadata/stats, never pixels."""
    scene = _path(scene_path)
    context = _scene_context(scene)
    implementation = verification_implementation_sha256()
    _require(_cache_matches(scene,context,receipt,implementation),'Derivative proof is missing, stale or incomplete')
    return dict(receipt,cache_reused=True,validated_at=dataset.utc_now())


def verify_scene_derivatives(scene_path, receipt_path=None, force=False):
    """Prove24 exact derivatives once; unchanged immutable files may reuse the proof.

    The native deep auditor independently owns complete440-array/parent integrity.
    This sampled proof checks the declared size, even Bayer dimensions, formula,
    hashes and joins. Final campaign verification additionally requires1920×1200.
    """
    started = time.monotonic()
    scene = _path(scene_path)
    _require(not scene.is_relative_to('/mnt/share/nas'),'Synthetic derivative proof uses local data only')
    destination = _receipt_path(scene,receipt_path)
    implementation = verification_implementation_sha256()
    result = {'contract':DERIVATIVE_CONTRACT,'scene_path':str(scene),'scene_id':scene.name,
              'environment_id':scene.parent.name,'passed':False,'check_count':0,'exact_count':0,
              'expected_check_count':24,'samples':[],'errors':[],'cache_reused':False,
              'implementation_sha256':implementation,'implementation_sources_sha256':dict(LOADED_IMPLEMENTATION_SOURCES),
              'scope':'24 sampled derivatives only; complete native integrity, visual review and physical calibration remain separate.',
              'trust_boundary':'Immutable trusted local files; fingerprints omit ctime/nlink for hardlinks. Use force=True against deliberate same-size edits with restored mtime.'}
    try:
        context = _scene_context(scene)
        if not force and destination.exists():
            try:
                cached,unused = _read(destination)
                if _cache_matches(scene,context,cached,implementation):
                    return dict(cached,cache_reused=True,validated_at=dataset.utc_now(),receipt_path=str(destination))
            except (OSError,ValueError,KeyError,TypeError):
                pass
        result.update({'scene_manifest_sha256':context['scene_manifest_sha256'],'model_sha256':context['model_sha256'],
                       'input_fingerprints':context['input_fingerprints'],'input_sha256':{},
                       'shape':[context['spec'].height,context['spec'].width]})
        hashes = result['input_sha256']
        for name,digest in context['declared_input_sha256'].items():
            if name.endswith('.json'):
                payload = _inside(scene,name).read_bytes()
                _require(_hash(payload) == digest,f'Metadata changed during verification: {name}')
                hashes[name] = digest
        for power in POWERS:
            parent,checkpoint = context['parents'][power]
            linear = {}
            for eye in EYES:
                name = f'linear_parents/P{power/100.0:.2f}/{eye}.npy'
                payload = _inside(scene,name).read_bytes()
                actual_sha = _hash(payload)
                _require(actual_sha == context['declared_input_sha256'][name],f'Parent checksum differs: {name}')
                array = np.load(io.BytesIO(payload),allow_pickle=False)
                _require(array.dtype == np.dtype('<f2') and array.shape == (context['spec'].height,context['spec'].width,3)
                         and np.isfinite(array).all(),'Retained parent is not matching finite FP16 RGB')
                linear[eye] = array
                hashes[name] = actual_sha
            for exposure in EXPOSURES:
                for gain in GAINS:
                    for eye in EYES:
                        coordinate = (power,exposure,gain,eye)
                        sample = {'power_percent':power,'exposure_us':exposure,'gain_db':gain,'eye':eye,'passed':False}
                        result['check_count'] += 1
                        try:
                            capture = context['index'][coordinate]
                            path = _inside(scene,capture['path'])
                            side_path = _inside(scene,capture['sidecar'])
                            payload = path.read_bytes()
                            side,side_payload = _read(side_path)
                            actual_sha = _hash(payload)
                            _require(actual_sha == capture['sha256'] == side['sha256'],'RAW hash differs from scene/sidecar')
                            _require(len(payload) == capture['size_bytes'] == side['size_bytes'],'RAW byte size differs from scene/sidecar')
                            for name,value in {'scene_id':scene.name,'environment_id':scene.parent.name,'power_percent':power,
                                               'exposure_us':exposure,'gain_db':gain,'eye':eye}.items():
                                _require(side.get(name) == value,f'Sidecar coordinate/identity differs: {name}')
                            expected_parent = dict(checkpoint,eye_parent_sha256=checkpoint['eye_parent_sha256'][eye])
                            _require(side['metadata'].get('parent_checkpoint') == expected_parent,'Sidecar parent join differs')
                            _require(side['metadata'].get('gain_response_model') == context['model'],'Sidecar response model differs')
                            transaction = parent['record']['transaction_identity']
                            _require(capture.get('transaction_identity') == side.get('transaction_identity') == transaction,
                                     'RAW/sidecar/parent acquisition transaction differs')
                            actual = np.load(io.BytesIO(payload),allow_pickle=False)
                            _require(actual.dtype == np.dtype('<u2') and actual.shape == tuple(result['shape']),
                                     'RAW dtype or dimensions differ from the declared Bayer recipe')
                            expected = _expected_rggb(linear[eye],exposure,gain,context['model'])
                            _require(np.array_equal(actual,expected),'RAW pixels differ from the independent declared response formula')
                            hashes[capture['path']] = actual_sha
                            hashes[capture['sidecar']] = _hash(side_payload)
                            sample.update({'passed':True,'path':capture['path'],'sidecar':capture['sidecar'],
                                           'raw_sha256':actual_sha,'sidecar_sha256':_hash(side_payload),
                                           'parent_sha256':checkpoint['eye_parent_sha256'][eye],'transaction_identity':transaction})
                            result['exact_count'] += 1
                        except (OSError,EOFError,KeyError,TypeError,ValueError) as error:
                            sample['error'] = f'{type(error).__name__}: {error}'
                            result['errors'].append(f'{coordinate}: {sample["error"]}')
                        result['samples'].append(sample)
        _require(_hash((scene/dataset.SCENE_MANIFEST_NAME).read_bytes()) == context['scene_manifest_sha256'],
                 'Scene metadata changed during derivative verification')
        _require(all(_stamp(_inside(scene,name)) == observed for name,observed in context['input_fingerprints'].items()),
                 'Sampled inputs changed during derivative verification')
        _require(verification_implementation_sha256() == implementation,'Verification implementation changed')
        result['passed'] = (result['check_count'] == result['exact_count'] == 24 and not result['errors']
                            and set(hashes) == set(context['input_fingerprints']))
    except (OSError,EOFError,KeyError,TypeError,ValueError) as error:
        result['errors'].append(f'{type(error).__name__}: {error}')
    result['verified_at'] = dataset.utc_now()
    result['seconds'] = time.monotonic() - started
    result['receipt_identity_sha256'] = _receipt_identity(result)
    print(f'Writing derivative receipt: {destination}',flush=True)
    dataset._atomic_json(destination,result)
    return dict(result,receipt_path=str(destination))


def _verify_published_scene(scene, entry, record, proof, receipt, publication_identity, native_json_inodes):
    import clid_scene_integrity as integrity
    import clid_scene_publication as publication

    environment,scene_id = entry['environment_id'],entry['scene_id']
    relative = f'{environment}/{scene_id}'
    source_sha = proof['scene_manifest_sha256']
    _require(receipt.get('contract') == publication.CONTRACT and receipt.get('state') == 'published'
             and receipt.get('relative_path') == relative and receipt.get('scene_manifest_sha256') == source_sha
             and receipt.get('native_input_fingerprints') == proof['input_fingerprints']
             and receipt.get('publication_implementation_sha256') == publication_identity
             and _path(receipt.get('published_scene_path','')) == scene,
             'Published scene receipt differs from its immutable source/generation')
    inventory = integrity._inventory(scene)
    _require(inventory == receipt.get('export_fingerprints'),'Published inventory changed after verification')
    manifest,payload = _read(scene/'run_manifest.json')
    _require(_hash(payload) == receipt.get('export_scene_manifest_sha256')
             and parents.sha256_file(scene/'clid_audit.json') == receipt.get('export_audit_sha256')
             and manifest.get('schema_version') == 3 and manifest.get('scene') == scene_id
             and manifest.get('group') == environment
             and manifest.get('provenance',{}).get('source_scene_sha256') == source_sha,
             'Published schema3manifest/audit/source binding differs')
    expected = {capture['path'] for capture in record['captures']}
    _require({name for name in inventory if name.endswith('.npy')} == expected,'Published RAW coordinate inventory differs')
    raw_bytes = 0
    for name in expected:
        _require(inventory[name] == proof['input_fingerprints'][name],
                 'Published RAW does not share its verified immutable native inode')
        raw_bytes += inventory[name][0]
    independent_json = 0
    for name,stamp in inventory.items():
        if name.endswith('.json'):
            _require(tuple(stamp[2:]) not in native_json_inodes,'Publication metadata aliases native metadata')
            if receipt.get('reused_export') is not None:
                old = _path(receipt['reused_export'])/name
                if old.exists():
                    _require(_stamp(old)[2:] != stamp[2:],'Publication metadata aliases reused publication metadata')
            independent_json += 1
    return {'linked_arrays':len(expected),'independent_JSON_files':independent_json,'RAW_logical_bytes':raw_bytes}


def _validate_locations(records, minimum_separation_m):
    observed = {}
    for environment in ENVIRONMENTS:
        current = [record for record in records.values() if record['environment_id'] == environment]
        positions = np.asarray([[record['pose']['location'][axis] for axis in 'xyz'] for record in current],dtype=np.float64)
        _require(np.isfinite(positions).all(),'Accepted positions are not finite Unreal-centimeter coordinates')
        locations = [record.get('pose_provenance',{}).get('location_id') for record in current]
        _require(None not in locations and len(locations) == len(set(locations)),'Accepted locations are duplicated or unbound')
        splits = [record.get('pose_provenance',{}).get('split') for record in current]
        _require(all(value in ('train','validation','test') for value in splits),'Accepted location split is unknown')
        minimum = None
        cross_minimum = None
        for i in range(len(current)):
            for j in range(i):
                distance_cm = float(np.linalg.norm(positions[i] - positions[j]))
                _require(distance_cm + 1.0e-5 >= 100*minimum_separation_m,'Accepted locations violate physical spacing')
                minimum = distance_cm if minimum is None else min(minimum,distance_cm)
                if splits[i] != splits[j]:
                    _require(distance_cm + 1.0e-5 >= 300,'Different dataset splits are less than3m apart')
                    cross_minimum = distance_cm if cross_minimum is None else min(cross_minimum,distance_cm)
        observed[environment] = {'unique_locations':len(current),'minimum_spacing_m':None if minimum is None else minimum/100.0,
                                 'minimum_cross_split_spacing_m':None if cross_minimum is None else cross_minimum/100.0}
    return observed


def validate_campaign(config_or_root, receipt_path=None, clid_repo=None):
    """Write a completion receipt only after all300 admissions/publications pass.

    Missing/stale per-scene proofs raise VerificationError; this function never
    repairs them or reruns a pixel audit. It validates current deep-audit stat
    inventories,7200 existing derivative checks, publication metadata/hardlink
    identities and a fresh strict consumer at the final public root.
    """
    import clid_scene_integrity as integrity
    import clid_scene_publication as publication
    from clid_scene_content_lineage import ScoutContentLineage
    import clid_sim_export as export

    started = time.monotonic()
    implementation = verification_implementation_sha256()
    if isinstance(config_or_root,dict):
        supplied = config_or_root
        root = _path(supplied['_run_root'])
        config_path = _path(supplied.get('_config_path',root/'pilot-config.json'))
    else:
        supplied = None
        root = _path(config_or_root)
        config_path = root/'pilot-config.json'
    _require(not root.is_relative_to('/mnt/share/nas'),'Final campaign verification uses local data only')
    config,config_payload = _read(config_path)
    config_sha = _hash(config_payload)
    if supplied is not None:
        _require(supplied.get('_config_sha256',config_sha) == config_sha
                 and {name:value for name,value in supplied.items() if not name.startswith('_')} == config,
                 'Loaded config no longer matches its immutable file')
    _require(config.get('authorized_limit') == 300 and config.get('campaign_total') == 1000
             and config.get('pilot_quotas') == EXPECTED_MAP_COUNTS and config.get('camera_height_cm') == 100,
             'Final verification is restricted to the approved300 scenes at1m,100per environment')
    inputs = {'pilot-config.json':config_sha}
    def load(relative):
        path = _inside(root,relative)
        value,payload = _read(path)
        inputs[relative] = _hash(payload)
        return value
    progress = load('progress.json')
    review = load('visual-review.json')
    manifest = load('dataset/run_manifest.json')
    exported = load('export-receipt.json')
    _require(progress.get('authorized_limit') == 300 and progress.get('qualified_scene_count') == 300
             and progress.get('accepted_scene_count') == 300,'Final verification waits for300qualified and300accepted scenes')
    _require(manifest.get('state') == 'complete','Native dataset has not completed finalization')
    _require(review.get('config_sha256') == config_sha and review.get('auto_accept') is False,
             'Visual review config identity differs or automatic acceptance was used')
    accepted = review.get('accepted_scene_ids')
    _require(isinstance(accepted,list) and len(accepted) == len(set(accepted)) == 300,
             'Visual acceptance must contain300unique scene IDs')
    accepted = set(accepted)
    _require(set(review.get('reviewed_scene_ids',[])) >= accepted,'Actual review does not cover the accepted set')
    rows = progress.get('scenes',[])
    _require(len(rows) == 300 and {row['scene_id'] for row in rows} == accepted
             and all(row.get('accepted') is True and row.get('qualified') is True for row in rows),
             'Progress does not describe exactly the300accepted qualified scenes')
    entries = manifest.get('scenes',[])
    _require(len(entries) == 300 and len({entry['scene_id'] for entry in entries}) == 300
             and {entry['scene_id'] for entry in entries} == accepted
             and Counter(entry['environment_id'] for entry in entries) == Counter(EXPECTED_MAP_COUNTS),
             'Native index differs from300accepted scenes/100per environment')
    _require(manifest.get('auto_pilot',{}).get('config_sha256') == config_sha,
             'Native manifest config identity differs')
    spec = dataset.spec_from_schedule(manifest['schedule'])
    _require((spec.width,spec.height,spec.pair_count,spec.array_count) == (1920,1200,220,440)
             and (spec.integration_samples,spec.render_scale) == (8,2)
             and spec.exposures_us == tuple(config['exposures_us'])
             and spec.gain_values == tuple(float(gain) for gain in config['gains_db'])
             and spec.light_levels_percent == tuple(config['powers_percent']),
             'Campaign schedule differs from native1920x1200/full220-pair production quality')
    output = root/'clid-export'
    _require(output.is_dir() and exported.get('state') == 'complete' and exported.get('scene_count') == 300
             and exported.get('pair_count') == 66000 and exported.get('array_count') == 132000
             and exported.get('environment_counts') == EXPECTED_MAP_COUNTS
             and Path(exported.get('output','')).resolve() == output,
             'Final300/66000/132000 publication is not complete')
    index = load('clid-export/dataset-index.json')
    _require(index.get('schema_version') == 1 and index.get('collection_complete') is True
             and index.get('authorized_scene_count') == 300 and index.get('scene_count') == 300,
             'Published collection index is not marked complete300')
    indexed = index.get('scenes',[])
    wanted = {(entry['environment_id'],entry['scene_id']) for entry in entries}
    _require(len(indexed) == 300 and {(row['group'],row['scene']) for row in indexed} == wanted
             and all(row.get('schema_version') == 3 and row.get('eligible') is True and row.get('audit') == 'healthy'
                     and row.get('status') == 'complete' for row in indexed),
             'Publication is not the exact healthy schema3accepted set')
    _require(exported.get('index_sha256') == inputs['clid-export/dataset-index.json'],'Publication index hash differs from its receipt')
    reuse_name = dataset._portable_relative_path(config['reuse_plan'],'reuse plan')
    reuse = load(reuse_name)
    _require(inputs[reuse_name] == config.get('reuse_plan_sha256') and reuse.get('root_final_decision') is True,
             'Explicit historical content-review reuse plan differs')
    retained = {row['scene_id']:row for row in reuse['retained_scenes']}
    excluded = {row['scene_id'] for row in reuse['excluded_scenes']}
    _require(len(retained) == len(reuse['retained_scenes']) == 55 and set(retained) <= accepted
             and not accepted.intersection(excluded),'Historical retained/excluded content decisions were not preserved')
    freeze = load('capture-input-freeze.json')
    capture_identity = freeze['identity']
    _require(capture_identity.get('contract') == 'spear.rich_scene_capture.v1'
             and capture_identity.get('config_sha256') == config_sha and capture_identity.get('limit') == 300,
             'Final acquisition freeze differs from the authorized campaign')
    for name,digest in capture_identity['implementation_sha256'].items():
        _require(Path(name).name == name and parents.sha256_file(HERE/name) == digest,
                 f'Frozen acquisition source changed: {name}')
    repository = HERE.parents[1]
    for environment,digest in capture_identity['world_map_sha256'].items():
        map_path = dataset.EnvironmentSpec.from_id(environment).map_path
        source = repository/'cpp/unreal_projects/SpearSim/Content'/f'{map_path.removeprefix("/Game/")}.umap'
        _require(parents.sha256_file(source) == digest,f'Frozen source map changed: {environment}')
    _require(parents.sha256_file(Path(config['rig'])/'calibration/rig.json') == capture_identity['rig_sha256']
             and parents.sha256_file(repository/'cpp/unreal_projects/SpearSim/Binaries/Linux/libUnrealEditor-SpServices.so')
                 == capture_identity['native_sp_services_sha256'],'Frozen calibration or native runtime changed')
    _require(parents.sha256_file(config['reference_profile']) == config['reference_profile_sha256'],
             'Frozen reference profile changed')
    native_root = root/'dataset'
    state = load('pilot-state.json')
    _require(state.get('config_sha256') == config_sha,'Final assignment state belongs to another configuration')
    fresh = [row for row in state.get('assignments',[]) if not row.get('reused') and row.get('status') == 'accepted']
    assignments = {row['scene_id']:row for row in fresh}
    _require(len(assignments) == len(fresh) == 245 and set(assignments) == accepted-set(retained),
             'Final assignment state differs from the245accepted fresh scenes')
    scout_content = ScoutContentLineage(root,config,config_sha)
    receipts = {}
    records = {}
    scene_hashes = {}
    native_json_inodes = set()
    warmups = Counter()
    source_raw_bytes,parent_bytes = 0,0
    derivative_checks = 0
    derivative_receipt_hashes = {}
    for entry in entries:
        scene_id,environment = entry['scene_id'],entry['environment_id']
        relative = f'{environment}/{scene_id}'
        _require(entry.get('path') == relative,'Native entry path differs from its identity')
        scene = _inside(native_root,relative)
        record,payload = _read(scene/dataset.SCENE_MANIFEST_NAME)
        digest = _hash(payload)
        _require(review['scene_manifest_sha256'].get(scene_id) == digest,'Visual review references changed scene bytes')
        _require(record.get('state') == 'complete' and record.get('scene_id') == scene_id
                 and record.get('environment_id') == environment and record.get('schedule') == spec.to_json(),
                 'Accepted native scene identity/state/schedule differs')
        proof = load(f'integrity-receipts/{environment}__{scene_id}.json')
        integrity.validate_scene_receipt(scene,spec,proof)
        receipts[scene_id] = proof
        records[scene_id] = record
        scene_hashes[scene_id] = digest
        for name,stamp in proof['input_fingerprints'].items():
            if name.endswith('.json'):
                native_json_inodes.add(tuple(stamp[2:]))
        paths = {capture['path'] for capture in record['captures']}
        source_raw_bytes += sum(proof['input_fingerprints'][name][0] for name in paths)
        parent_bytes += sum(proof['input_fingerprints'][name][0] for name in proof['npy_inputs'] if name not in paths)
        provenance = record.get('pose_provenance',{})
        frames = provenance.get('initial_capture_warmup',{}).get('frames')
        warmups[str(frames)] += 1
        if scene_id in retained:
            approved = retained[scene_id]
            _require(approved['environment_id'] == environment and approved['scene_manifest_sha256'] == digest,
                     'Retained scene differs from its approved immutable source')
            original = _path(approved['source_scene_path'])
            _require(parents.sha256_file(original/'scene.json') == digest,'Original retained scene manifest changed')
            for name in proof['npy_inputs']:
                _require(_stamp(original/name) == proof['input_fingerprints'][name],
                         'Retained NPY no longer shares the original immutable verified inode')
            for name in proof['input_fingerprints']:
                if name.endswith('.json'):
                    _require(_stamp(original/name)[2:] != proof['input_fingerprints'][name][2:],
                             'Imported native metadata must remain independent from its original source')
        else:
            _require(provenance.get('source_identity') == capture_identity
                     and provenance.get('acquisition_generation') == config.get('acquisition_generation'),
                     'New scene does not declare the final frozen acquisition generation')
            evidence = provenance.get('initial_capture_warmup',{})
            _require(evidence.get('power_percent') == 0 and frames == 64
                     and len(evidence.get('records',[])) == 64,'New scene lacks64actual off-warmup captures')
            for runtime in evidence['records']:
                parents.require_beacon_off(runtime)
            scout_content.validate(record,assignments[scene_id])
        derivative_name = f'derivative-receipts/{environment}__{scene_id}.json'
        derivative = load(derivative_name)
        valid = validate_scene_derivative_receipt(scene,derivative)
        derivative_checks += valid['exact_count']
        derivative_receipt_hashes[relative] = inputs[derivative_name]
    _require(derivative_checks == 7200,'Final derivative proof does not cover24coordinates per scene')
    locations = _validate_locations(records,float(config['minimum_spatial_separation_m']))
    audit = load('campaign-audit.json')
    _require(audit.get('state') == 'complete' and audit.get('errors') == []
             and all(audit.get(name) == value for name,value in [('scene_count',300),('complete_scene_count',300),
                     ('pair_count',66000),('array_count',132000),('interior_evidence_scene_count',300),('legacy_unverified_scene_count',0)])
             and audit.get('environment_counts') == EXPECTED_MAP_COUNTS,'Final native integrity audit is not complete300')
    aggregate = integrity.aggregate_native_audit(SimpleNamespace(root=native_root,spec=spec,manifest=manifest),receipts,require_targets=True)
    _require(aggregate['scene_integrity_receipt_sha256'] == audit.get('scene_integrity_receipt_sha256'),
             'Current native integrity receipt set differs from final audit')
    private_name = '.clid-export.publication'
    store = load(f'{private_name}/store.json')
    publication_status = load(f'{private_name}/publication-status.json')
    _require(publication_status.get('state') == 'complete' and publication_status.get('scene_count') == 300
             and publication_status.get('pair_count') == 66000,'Publication store is not finalized')
    selected_repo = export.DEFAULT_CLID_REPO if clid_repo is None else clid_repo
    consumer_repo,loader,auditor,unused_schemas = export._load_clid(selected_repo)
    publication_files = [Path(publication.__file__),Path(integrity.__file__),Path(export.__file__),
                         Path(loader.__file__),Path(auditor.__file__)]
    publication_files.extend(consumer_repo/'schemas'/f'{name}.schema.json' for name in ('scene-manifest','flir-metadata','dataset-index'))
    publication_identity = _hash(_canonical({str(path.resolve()):parents.sha256_file(path) for path in publication_files}))
    _require(store.get('publication_implementation_sha256') == publication_identity
             and exported.get('publication_implementation_sha256') == publication_identity
             and publication_status.get('publication_implementation_sha256') == publication_identity,
             'Publication implementation differs from its verified store')
    linked_arrays = 0
    independent_json_files = 0
    published_raw_bytes = 0
    for entry in entries:
        environment,scene_id = entry['environment_id'],entry['scene_id']
        relative = f'{environment}/{scene_id}'
        record = records[scene_id]
        proof = receipts[scene_id]
        scene = _inside(output,relative)
        receipt = load(f'{private_name}/receipts/{environment}/{scene_id}.json')
        verified = _verify_published_scene(scene,entry,record,proof,receipt,publication_identity,native_json_inodes)
        linked_arrays += verified['linked_arrays']
        published_raw_bytes += verified['RAW_logical_bytes']
        independent_json_files += verified['independent_JSON_files']
    _require(linked_arrays == 132000 and published_raw_bytes == source_raw_bytes,
             'Native/published complete RAW array counts or logical bytes differ')
    print('Opening fresh strict CLID consumer at final300-scene published path.',flush=True)
    published = loader.ClidDataset(output)
    _require(len(published.scenes) == 300 and len(published) == 66000
             and {(scene.group,scene.name) for scene in published.scenes} == wanted,
             'Fresh strict CLID consumer does not expose the exact300accepted scenes/66000pairs')
    _require(all(pair.left.resolve().is_relative_to(output) and pair.right.resolve().is_relative_to(output)
                 for pair in published.pairs),'Published consumer still points outside its final root')
    _require(verification_implementation_sha256() == implementation,
             'Verification implementation changed')
    scout_content_proof = scout_content.finish()
    inputs.update(scout_content.inputs)
    result = {'contract':CAMPAIGN_CONTRACT,'passed':True,'state':'complete_300_accepted_and_published_700_not_started',
              'verified_at':dataset.utc_now(),'run_root':str(root),'accepted_scenes':300,'qualified_scenes':300,
              'stereo_pairs':66000,'RAW_arrays':132000,'environment_counts':EXPECTED_MAP_COUNTS,
              'retained_scene_count':len(retained),'new_scene_count':300 - len(retained),
              'location_validation':locations,
              'scout_content_proof':scout_content_proof,
              'actual_warmup_frame_counts':dict(warmups),'scene_manifest_sha256':scene_hashes,
              'derivative_proof':{'scene_count':300,'exact_sampled_arrays':derivative_checks,'arrays_per_scene':24,
                                  'global_pixel_reread':False,'per_scene_receipt_sha256':derivative_receipt_hashes},
              'native_integrity':{'scene_count':300,'array_count':132000,'pair_count':66000,'fresh_current_inventories':True,
                                  'scene_integrity_receipt_sha256':aggregate['scene_integrity_receipt_sha256'],
                                  'post_finalization_native_manifest_sha256':aggregate['native_manifest_sha256']},
              'published_integrity':{'immutable_linked_RAW_arrays':linked_arrays,'independent_JSON_files':independent_json_files,
                                     'fresh_strict_consumer':True,'eligible_scene_count':300,'pair_count':66000,
                                     'consumer_module_sha256':parents.sha256_file(Path(loader.__file__))},
              'logical_NPY_storage':{'native_RAW_bytes':source_raw_bytes,'published_RAW_bytes':published_raw_bytes,
                                     'canonical_and_end_QA_FP16_parent_bytes':parent_bytes,
                                     'note':'Published RAWs share native immutable inodes; logical source/export byte totals must not be added as separate physical storage.'},
              'inputs_sha256':inputs,'verification_implementation_sha256':implementation,
              'units':{'camera_height_m':1.0,'exposure':'microseconds','gain':'dB','beacon_power':'percent',
                       'pixel_array':'1920x1200 little-endian uint16 synthetic RGGB'},
              'scientific_limits':'Renderer-derived synthetic RGGB, not native FLIR RAW or certified hardware radiometry. Linear exposure and empirical relative gain are approximations; real ZED and synthetic depth remain an unaligned scene-distance proxy. Content prescreen is not semantic certification; actual-stereo human review is separate.',
              'cache_trust_boundary':'Trusted local immutable files; size/mtime/device/inode inventories omit ctime/nlink. No adversarial same-size/mtime-restoration guarantee.',
              'remaining_campaign_scenes':700,'remaining700_started':False,'acceptance_changed':False,
              'GPU_used':False,'NAS_writes':False,'seconds':time.monotonic() - started}
    destination = _path(receipt_path if receipt_path is not None else root/'final-completion-receipt.json')
    _require(destination.is_relative_to(root) and not destination.is_relative_to(native_root)
             and not destination.is_relative_to(output),'Final receipt must stay in run evidence, outside immutable datasets')
    print(f'Writing final completion receipt: {destination}',flush=True)
    dataset._atomic_json(destination,result)
    return result
