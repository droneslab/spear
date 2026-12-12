# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Deep scene audits with immutable local-file inventory reuse.

NPY payloads imported by this module are hardlinked and must never be edited
in place. Metadata is copied to separate inodes. Replacing a payload, adding
or removing a file, or changing its size/mtime invalidates the receipt.

This is a trusted-local-filesystem cache, not an adversarial integrity scheme:
an actor deliberately restoring an edited file's size, mtime, device and inode
can defeat stat-only reuse. Use force=True for untrusted inputs. Audit sources
must remain frozen within a process; restart after editing their source files.
"""

from collections import Counter
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import tempfile

import numpy as np

import clid_parent_checkpoint as parents
import clid_sensor_response as response
import clid_sim_dataset as dataset


CONTRACT = 'spear.clid_scene_integrity.v1'
COLLECTION_CONTRACT = 'spear.clid_verified_collection_integrity.v1'
IMPORT_CONTRACT = 'spear.clid_immutable_scene_import.v1'
HERE = Path(__file__).resolve().parent
AUDIT_SOURCES = ('clid_scene_integrity.py','clid_sim_dataset.py',
                 'clid_parent_checkpoint.py','clid_sensor_response.py')
VOLATILE_RECEIPT_KEYS = {'receipt_identity_sha256','cache_reused','validated_at','receipt_path'}


class IntegrityError(dataset.DatasetValidationError):
    pass


def _hash(payload):
    return hashlib.sha256(payload).hexdigest()


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False).encode()


def _source_hashes():
    paths = { Path(module.__file__).name:Path(module.__file__).resolve() for module in (dataset,parents,response) }
    paths[Path(__file__).name] = Path(__file__).resolve()
    if any(paths.get(name) != HERE/name for name in AUDIT_SOURCES):
        raise IntegrityError('Native auditor dependencies were imported from unexpected package paths')
    return { name:dataset.sha256_file(paths[name]) for name in AUDIT_SOURCES }


LOADED_AUDIT_SOURCES = _source_hashes()


def audit_implementation_sha256():
    current = _source_hashes()
    if current != LOADED_AUDIT_SOURCES:
        raise IntegrityError('Audit implementation changed after import; restart before auditing')
    return _hash(_canonical(current))


def _runtime_identity():
    return {'python':platform.python_version(),'numpy':np.__version__}


def _path(path):
    value = Path(path).expanduser().absolute()
    for item in (value,*value.parents):
        if item.is_symlink():
            raise IntegrityError(f'Symlink is not an immutable input: {item}')
    return value.resolve()


def _relative(value):
    return dataset._portable_relative_path(value,'integrity input')


def _read_object(path):
    payload = Path(path).read_bytes()
    value = json.loads(payload)
    if not isinstance(value,dict):
        raise IntegrityError(f'Expected an object: {path}')
    return value,payload


def _inventory(root):
    result = {}
    if not root.is_dir():
        raise IntegrityError(f'Missing scene directory: {root}')
    for directory,dirs,files in os.walk(root,followlinks=False):
        base = Path(directory)
        for name in dirs:
            path = base/name
            if path.is_symlink():
                raise IntegrityError(f'Symlink directory is not permitted: {path}')
        for name in files:
            path = base/name
            observed = path.lstat()
            if not stat.S_ISREG(observed.st_mode) or path.is_symlink():
                raise IntegrityError(f'Nonregular input is not permitted: {path}')
            relative = path.relative_to(root).as_posix()
            _relative(relative)
            result[relative] = [observed.st_size,observed.st_mtime_ns,observed.st_dev,observed.st_ino]
    return dict(sorted(result.items()))


def _digest_string(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9a-f]{64}',value):
        raise IntegrityError('Expected an explicit SHA256 digest')
    return value


def _declared_inputs(root,record,spec):
    required = {dataset.SCENE_MANIFEST_NAME}
    npys,sidecars,manifests,expected_hashes = set(),set(),set(),{}
    for capture in record.get('captures',[]):
        path,sidecar = _relative(capture['path']),_relative(capture['sidecar'])
        if not path.endswith('.npy') or path in npys or sidecar in sidecars or path == sidecar:
            raise IntegrityError('Duplicate or invalid declared capture paths')
        npys.add(path)
        sidecars.add(sidecar)
        expected_hashes[path] = _digest_string(capture['sha256'])
        required.update((path,sidecar))
    if record.get('parent_checkpoint_contract') is not None:
        if record['parent_checkpoint_contract'] != parents.CONTRACT:
            raise IntegrityError('Unknown parent checkpoint contract')
        manifests.update(f'linear_parents/P{power/100.0:.2f}/parent.json' for power in spec.light_levels_percent)
        if record.get('parent_checkpoint_identity',{}).get('temporal_qa') is not None:
            manifests.add('qa/end_off/parent.json')
        for relative in sorted(manifests):
            parent,unused = _read_object(root/relative)
            for eye in dataset.SUPPORTED_EYES:
                item = parent['eyes'][eye]
                if item.get('path') != f'{eye}.npy':
                    raise IntegrityError('Parent payload path differs from its fixed eye name')
                path = (Path(relative).parent/item['path']).as_posix()
                if path in npys:
                    raise IntegrityError('Parent and capture paths alias')
                npys.add(path)
                expected_hashes[path] = _digest_string(item['sha256'])
                required.add(path)
        required.update(manifests)
    return required,npys,sidecars,manifests,expected_hashes


def _snapshot(scene_path,spec,check_directory_identity=True):
    root = _path(scene_path)
    first = _inventory(root)
    record,payload = _read_object(root/dataset.SCENE_MANIFEST_NAME)
    if (record.get('state') != 'complete' or record.get('schema_version') != dataset.FORMAT_VERSION
            or record.get('format') != dataset.FORMAT_ID or record.get('document_type') != 'clid_sim_scene'
            or record.get('schedule') != spec.to_json()):
        raise IntegrityError('Scene format/state/schedule is not the requested complete contract')
    if check_directory_identity and (record.get('scene_id') != root.name or record.get('environment_id') != root.parent.name):
        raise IntegrityError('Scene identity differs from its directory')
    if dataset.pose_sha256(record['pose']) != record.get('pose_sha256'):
        raise IntegrityError('Scene pose differs from its declared checksum')
    required,npys,sidecars,manifests,hashes = _declared_inputs(root,record,spec)
    missing = required - set(first)
    if missing:
        raise IntegrityError(f'Missing declared inputs: {sorted(missing)}')
    actual_npys = { name for name in first if name.endswith('.npy') }
    actual_sidecars = { name for name in first if name.endswith(('.npy.json','_metadata.json')) }
    actual_parents = { name for name in first if Path(name).name == 'parent.json' }
    if actual_npys != npys or actual_sidecars - sidecars or actual_parents != manifests:
        raise IntegrityError('Undeclared NPY, capture sidecar or parent manifest in scene')
    if first != _inventory(root):
        raise IntegrityError('Scene inventory changed during metadata validation')
    return {'root':root,'record':record,'scene_manifest_sha256':_hash(payload),
            'input_fingerprints':first,'required_inputs':sorted(required),
            'npy_inputs':sorted(npys),'declared_input_sha256':hashes}


def _receipt_destination(root,receipt_path):
    value = receipt_path if receipt_path is not None else root.parents[1]/'.integrity-receipts'/f'{root.parent.name}__{root.name}.json'
    target = _path(value)
    if target.is_relative_to(root) or target.is_relative_to('/mnt/share/nas'):
        raise IntegrityError('Integrity receipt must be outside the scene and off the reference NAS')
    return target


def _receipt_identity(receipt):
    return _hash(_canonical({key:value for key,value in receipt.items() if key not in VOLATILE_RECEIPT_KEYS}))


def _matches(receipt,snapshot,spec):
    if not isinstance(receipt,dict):
        return False
    audit = receipt.get('audit',{})
    return (receipt.get('contract') == CONTRACT and receipt.get('state') == 'complete'
            and receipt.get('scene_path') == str(snapshot['root'])
            and receipt.get('scene_id') == snapshot['record']['scene_id']
            and receipt.get('environment_id') == snapshot['record']['environment_id']
            and receipt.get('scene_manifest_sha256') == snapshot['scene_manifest_sha256']
            and receipt.get('schedule') == spec.to_json()
            and receipt.get('native_audit_implementation_sha256') == audit_implementation_sha256()
            and receipt.get('audit_implementation_sources_sha256') == LOADED_AUDIT_SOURCES
            and receipt.get('runtime_identity') == _runtime_identity()
            and receipt.get('input_fingerprints') == snapshot['input_fingerprints']
            and receipt.get('required_inputs') == snapshot['required_inputs']
            and receipt.get('npy_inputs') == snapshot['npy_inputs']
            and receipt.get('declared_input_sha256') == snapshot['declared_input_sha256']
            and audit.get('state') == 'complete' and audit.get('errors') == []
            and audit.get('scene_id') == snapshot['record']['scene_id']
            and audit.get('environment_id') == snapshot['record']['environment_id']
            and audit.get('array_count') == spec.array_count and audit.get('pair_count') == spec.pair_count
            and receipt.get('receipt_identity_sha256') == _receipt_identity(receipt))


def _make_receipt(snapshot,spec,audit,scope,verified_source=None):
    hashes = dict(snapshot['declared_input_sha256'])
    for relative in snapshot['input_fingerprints']:
        if relative not in hashes:
            hashes[relative] = dataset.sha256_file(snapshot['root']/relative)
    if snapshot['input_fingerprints'] != _inventory(snapshot['root']):
        raise IntegrityError('Scene changed while its receipt was constructed')
    result = {'contract':CONTRACT,'state':'complete','scene_path':str(snapshot['root']),
              'scene_id':snapshot['record']['scene_id'],'environment_id':snapshot['record']['environment_id'],
              'scene_manifest_sha256':snapshot['scene_manifest_sha256'],'schedule':spec.to_json(),
              'audit':dict(audit,scope=scope),'native_audit_implementation_sha256':audit_implementation_sha256(),
              'audit_implementation_sources_sha256':dict(LOADED_AUDIT_SOURCES),
              'runtime_identity':_runtime_identity(),'input_fingerprints':snapshot['input_fingerprints'],
              'required_inputs':snapshot['required_inputs'],'npy_inputs':snapshot['npy_inputs'],
              'declared_input_sha256':snapshot['declared_input_sha256'],'input_sha256':hashes,
              'deep_audited_at':dataset.utc_now(),'cache_reused':False,
              'trust_boundary':'Trusted local immutable files. Stat reuse excludes ctime/nlink so hardlinking does not invalidate it; deliberate same-size writes with restored mtime require force=True.'}
    if verified_source is not None:
        result['verified_source'] = verified_source
    result['receipt_identity_sha256'] = _receipt_identity(result)
    return result


def _deep_receipt(scene_path,spec):
    implementation = audit_implementation_sha256()
    before = _snapshot(scene_path,spec)
    audit = dataset.audit_scene(before['root'],spec,strict=True)
    if audit.get('state') != 'complete' or audit.get('errors'):
        raise IntegrityError('Deep native scene audit did not complete successfully')
    after = _snapshot(scene_path,spec)
    if before['input_fingerprints'] != after['input_fingerprints'] or before['scene_manifest_sha256'] != after['scene_manifest_sha256']:
        raise IntegrityError('Scene changed during its deep native audit')
    if implementation != audit_implementation_sha256():
        raise IntegrityError('Audit implementation changed during validation')
    return _make_receipt(after,spec,audit,'deep_pixels_parents_metadata')


def validate_scene_receipt(scene_path,spec,receipt):
    """Validate a complete trusted receipt with fresh metadata/stat inventory only."""
    snapshot = _snapshot(scene_path,spec)
    if not _matches(receipt,snapshot,spec):
        raise IntegrityError('Scene integrity receipt is stale or does not match its complete input inventory')
    return dict(receipt,cache_reused=True,validated_at=dataset.utc_now())


def audit_scene_cached(scene_path,spec,force=False,receipt_path=None):
    root = _path(scene_path)
    destination = _receipt_destination(root,receipt_path)
    if not force and destination.exists():
        try:
            cached,unused = _read_object(destination)
            result = validate_scene_receipt(root,spec,cached)
            result['receipt_path'] = str(destination)
            return result
        except (OSError,ValueError,KeyError,TypeError):
            pass
    result = _deep_receipt(root,spec)
    print(f'Writing integrity receipt: {destination}',flush=True)
    dataset._atomic_json(destination,result)
    return dict(result,receipt_path=str(destination))


def _rename_no_replace(source,target):
    # Linux renameat2 publishes the completed directory without an overwrite
    # race or a briefly visible empty target directory.
    function = getattr(ctypes.CDLL(None,use_errno=True),'renameat2',None)
    if function is None:
        raise IntegrityError('Atomic immutable import requires Linux renameat2')
    function.argtypes = [ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    function.restype = ctypes.c_int
    result = function(-100,os.fsencode(source),-100,os.fsencode(target),1)
    if result != 0:
        code = ctypes.get_errno()
        if code in (errno.EEXIST,errno.ENOTEMPTY):
            raise IntegrityError(f'Refusing to overwrite import target: {target}')
        else:
            raise OSError(code,os.strerror(code),str(target))


def import_scene(source_scene,target_scene,expected_scene_sha,spec=None,receipt_path=None):
    """Import immutable NPYs, copy metadata, and transfer one fresh source audit.

    The target receipt explicitly records transferred verified bytes; target
    pixels are not claimed to have been reread. Failed staging is preserved.
    The caller still owns dataset indexing and visual/physics qualification.
    """
    source,target = _path(source_scene),_path(target_scene)
    _digest_string(expected_scene_sha)
    if (source.is_relative_to('/mnt/share/nas') or target.is_relative_to('/mnt/share/nas')
            or target.is_relative_to(source) or source.is_relative_to(target)):
        raise IntegrityError('Import must use separate local scene trees; the reference NAS is read-only')
    if target.exists():
        raise IntegrityError(f'Refusing to overwrite import target: {target}')
    record,payload = _read_object(source/dataset.SCENE_MANIFEST_NAME)
    if _hash(payload) != expected_scene_sha:
        raise IntegrityError('Source scene checksum differs from the explicitly approved source')
    spec = dataset.spec_from_schedule(record['schedule']) if spec is None else spec
    if record.get('scene_id') != target.name or record.get('environment_id') != target.parent.name:
        raise IntegrityError('Immutable metadata cannot be imported under a different scene/environment ID')
    destination = _receipt_destination(target,receipt_path)
    if destination.is_relative_to(source):
        raise IntegrityError('Import receipt cannot modify the source scene')
    proof = _deep_receipt(source,spec)
    if proof['scene_manifest_sha256'] != expected_scene_sha:
        raise IntegrityError('Source scene changed before import')
    target.parent.mkdir(parents=True,exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f'.{target.name}.import-',dir=target.parent))
    print(f'Importing immutable scene: {source} -> {target}; staging={stage}',flush=True)
    for relative in proof['input_fingerprints']:
        src,dst = source/relative,stage/relative
        dst.parent.mkdir(parents=True,exist_ok=True)
        if relative in proof['npy_inputs']:
            os.link(src,dst)
            observed = dst.stat()
            if [observed.st_size,observed.st_mtime_ns,observed.st_dev,observed.st_ino] != proof['input_fingerprints'][relative]:
                raise IntegrityError(f'Imported NPY does not share the verified immutable inode: {relative}')
        else:
            shutil.copy2(src,dst)
            if src.stat().st_ino == dst.stat().st_ino and src.stat().st_dev == dst.stat().st_dev:
                raise IntegrityError('Imported metadata must have an independent inode')
            if dataset.sha256_file(dst) != proof['input_sha256'][relative]:
                raise IntegrityError(f'Imported metadata bytes differ: {relative}')
    if _inventory(source) != proof['input_fingerprints']:
        raise IntegrityError(f'Source changed during import; staging preserved at {stage}')
    staged = _snapshot(stage,spec,check_directory_identity=False)
    if staged['scene_manifest_sha256'] != expected_scene_sha or set(staged['input_fingerprints']) != set(proof['input_fingerprints']):
        raise IntegrityError('Imported staging does not preserve the exact source scene inventory')
    _rename_no_replace(stage,target)
    snapshot = _snapshot(target,spec)
    transferred = _make_receipt(snapshot,spec,proof['audit'],'transferred_verified_bytes',verified_source=proof)
    if (transferred['input_sha256'] != proof['input_sha256']
            or any(transferred['input_fingerprints'][relative] != proof['input_fingerprints'][relative]
                   for relative in proof['npy_inputs'])
            or _inventory(source) != proof['input_fingerprints']):
        raise IntegrityError('Source or target changed during verified import; target preserved without a new receipt')
    print(f'Writing transferred integrity receipt: {destination}',flush=True)
    dataset._atomic_json(destination,transferred)
    return {'contract':IMPORT_CONTRACT,'state':'complete','source_scene':str(source),'target_scene':str(target),
            'scene_manifest_sha256':expected_scene_sha,'NPY_link_policy':'hardlink_immutable_no_in_place_edits',
            'metadata_policy':'copy2_independent_inodes_identical_bytes','source_pixels_deep_audited':True,
            'target_pixels_reread':False,'receipt_path':str(destination),
            'native_receipt':dict(transferred,receipt_path=str(destination))}


def aggregate_native_audit(writer,receipts,require_targets=True):
    """Validate current index/targets and every deep receipt without pixel rereads."""
    root = _path(writer.root)
    manifest,payload = _read_object(root/dataset.MANIFEST_NAME)
    manifest = dataset.validate_manifest(manifest)
    spec = writer.spec
    if manifest != json.loads(dataset.canonical_json(writer.manifest)) or manifest['schedule'] != spec.to_json():
        raise IntegrityError('Writer and persisted dataset identity/schedule differ')
    values = list(receipts.values()) if isinstance(receipts,dict) else list(receipts)
    indexed_receipts = {}
    for receipt in values:
        key = (receipt.get('environment_id'),receipt.get('scene_id'))
        if key in indexed_receipts:
            raise IntegrityError('Duplicate scene integrity receipt')
        indexed_receipts[key] = receipt
    environments = { item['environment_id']:item for item in manifest['environments'] }
    declared = set()
    validated = []
    receipt_hashes = {}
    for entry in manifest['scenes']:
        key = (entry['environment_id'],entry['scene_id'])
        relative = _relative(entry['path'])
        environment = environments.get(key[0])
        if (key in declared or environment is None or relative != '/'.join(key)
                or entry.get('state') != 'complete' or entry.get('map_path') != environment.get('map_path')
                or entry.get('array_count') != spec.array_count or entry.get('pair_count') != spec.pair_count):
            raise IntegrityError('Dataset scene index identity/map/state/counts differ')
        declared.add(key)
        path = _path(root/relative)
        if not path.is_relative_to(root) or key not in indexed_receipts:
            raise IntegrityError('Dataset scene escapes its root or lacks an integrity receipt')
        proof = validate_scene_receipt(path,spec,indexed_receipts[key])
        record,unused = _read_object(path/dataset.SCENE_MANIFEST_NAME)
        if (record.get('map_path') != environment.get('map_path')
                or entry.get('pose_sha256') != record.get('pose_sha256')):
            raise IntegrityError('Dataset index differs from the verified scene map/pose')
        validated.append(proof)
        receipt_hashes[relative] = proof['receipt_identity_sha256']
    if set(indexed_receipts) != declared:
        raise IntegrityError('Receipt set differs from the exact indexed scene set')
    actual = set()
    for environment in root.iterdir():
        if environment.is_symlink():
            raise IntegrityError('Symlink dataset child is not permitted')
        if environment.is_file() and environment.name.endswith(('.npy','.npy.json','_metadata.json')):
            raise IntegrityError('Unindexed payload outside a scene')
        if (not environment.is_dir() or environment.name.startswith(('.','_quarantine_'))
                or environment.name in ('pose_selection','qa_review')):
            continue
        for scene in environment.iterdir():
            if scene.is_symlink():
                raise IntegrityError('Symlink scene is not permitted')
            if scene.is_dir() and not scene.name.startswith('.'):
                actual.add((environment.name,scene.name))
            elif scene.is_file() and scene.name.endswith(('.npy','.npy.json','_metadata.json')):
                raise IntegrityError('Unindexed payload outside a scene')
    if actual != declared:
        raise IntegrityError('Dataset has undeclared or missing final scene directories')
    counts = Counter(proof['environment_id'] for proof in validated)
    if require_targets:
        for name,environment in environments.items():
            if counts[name] != int(environment['target_scene_count']):
                raise IntegrityError(f'{name}: expected {environment["target_scene_count"]} scenes, found {counts[name]}')
    implementation = audit_implementation_sha256()
    return {'contract':COLLECTION_CONTRACT,'schema_version':dataset.FORMAT_VERSION,'format':dataset.FORMAT_ID,
            'state':'complete','errors':[],'scene_count':len(validated),'complete_scene_count':len(validated),
            'array_count':sum(proof['audit']['array_count'] for proof in validated),
            'pair_count':sum(proof['audit']['pair_count'] for proof in validated),
            'interior_evidence_scene_count':sum(proof['audit']['interior_evidence_state']=='required' for proof in validated),
            'legacy_unverified_scene_count':sum(proof['audit']['interior_evidence_state']=='legacy_unverified' for proof in validated),
            'environment_counts':{name:counts[name] for name in environments},
            'quarantine':dataset._quarantine_summary(root),'checked_at':dataset.utc_now(),
            'native_manifest_sha256':_hash(payload),'native_audit_implementation_sha256':implementation,
            'scene_integrity_receipt_sha256':receipt_hashes,
            'scope':'Fresh complete metadata/inventory validation of immutable deep-audit proofs; not visual or physical acceptance.',
            'RAW_pixels_rehashed':False}
