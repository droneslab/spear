# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Incremental CLID publication of immutable, individually audited scenes.

Only array payloads share inodes. Metadata and publication state are independent
files. Healthy scenes stay in a private warehouse until visual acceptance is
passed explicitly to update_index; the CLID loader discovers scene directories
without consulting dataset-index.json.
"""

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

import clid_scene_integrity as integrity
import clid_sim_dataset as sim
import clid_sim_export as export


CONTRACT = 'spear.clid_scene_publication.v1'
ENVIRONMENTS = ('sewer','museum','shopping_mall_scene')
AUTHORIZED_SCENES = 300


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read(path):
    value = json.loads(Path(path).read_text())
    if not isinstance(value,dict):
        raise ValueError(f'Expected a JSON object: {path}')
    return value


def _write(path, value):
    print(f'Writing {path}',flush=True)
    sim._atomic_json(Path(path),value)


def _inside(root, value):
    relative = Path(value)
    if '..' in relative.parts:
        raise ValueError('Publication input escapes its declared root')
    path = relative if relative.is_absolute() else root/relative
    path = path.resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Publication input escapes its declared root')
    return path


def _fingerprint(path):
    stat = path.stat()
    return [stat.st_size,stat.st_mtime_ns,stat.st_dev,stat.st_ino]


def _inventory(root):
    files = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError(f'Publication refuses a symlink: {path}')
        if path.is_file():
            files[path.relative_to(root).as_posix()] = _fingerprint(path)
    return files


class ScenePublication:
    def __init__(self, native_root, output_root, clid_repo=export.DEFAULT_CLID_REPO):
        self.native_root = Path(native_root).expanduser().resolve()
        self.output_root = Path(output_root).expanduser().resolve()
        if self.native_root.is_relative_to('/mnt/share/nas') or self.output_root.is_relative_to('/mnt/share/nas'):
            raise ValueError('Scene publication uses local data; reference NAS is read-only')
        if (self.output_root.is_relative_to(self.native_root)
                or self.native_root.is_relative_to(self.output_root)):
            raise ValueError('Native and published datasets must have separate roots')
        self.repository,self.loader,self.auditor,self.schemas = export._load_clid(clid_repo)
        self.manifest = sim.validate_manifest(_read(self.native_root/sim.MANIFEST_NAME))
        self.spec = sim.spec_from_schedule(self.manifest['schedule'])
        if (self.spec.pair_count != 220 or self.spec.array_count != 440
                or self.spec.light_levels_percent != tuple(range(0,101,10))
                or self.spec.exposures_us != (250,1000,4000,16667,66667)
                or self.spec.gain_values != (0.0,6.0,12.0,18.0)
                or (self.spec.integration_samples,self.spec.render_scale) != (8,2)):
            raise ValueError('The300-scene publication requires the complete220-pair schedule')
        self.private_root = self.output_root.parent/f'.{self.output_root.name}.publication'
        ownership = self.private_root/'store.json'
        if self.output_root.exists() and any(self.output_root.iterdir()) and not ownership.exists():
            raise ValueError('Existing publication is not owned by this store; choose a fresh output root')
        self.output_root.mkdir(parents=True,exist_ok=True)
        self.ready_root = self.private_root/'ready'
        self.staging_root = self.private_root/'attempts'
        self.receipts_root = self.private_root/'receipts'
        for path in (self.ready_root,self.staging_root,self.receipts_root):
            path.mkdir(parents=True,exist_ok=True)
        self.identity = self._implementation_identity()
        store = {'contract':CONTRACT,'native_root':str(self.native_root),'output_root':str(self.output_root),
                 'schedule':self.spec.to_json(),'publication_implementation_sha256':self.identity,
                 'calibration_sha256':hashlib.sha256(_canonical(self.manifest.get('calibration')).encode()).hexdigest()}
        if ownership.exists():
            if _read(ownership) != store:
                raise ValueError('Publication store source, schedule, calibration or implementation changed')
        else:
            _write(ownership,store)

    def _implementation_identity(self):
        files = [Path(__file__),Path(integrity.__file__),Path(export.__file__),
                 Path(self.loader.__file__),Path(self.auditor.__file__)]
        files.extend(self.repository/'schemas'/f'{name}.schema.json' for name in
                     ('scene-manifest','flir-metadata','dataset-index'))
        hashes = {str(path.resolve()):_sha(path) for path in files}
        return hashlib.sha256(_canonical(hashes).encode()).hexdigest()

    def _require_same_implementation(self):
        if self._implementation_identity() != self.identity:
            raise ValueError('Publication implementation changed during this run')

    def _entry(self, entry):
        environment,scene_id = entry.get('environment_id'),entry.get('scene_id')
        if (environment not in ENVIRONMENTS or not isinstance(scene_id,str) or not scene_id
                or scene_id.startswith('.') or Path(scene_id).name != scene_id):
            raise ValueError('Invalid publication scene/environment identity')
        relative = Path(environment)/scene_id
        source = _inside(self.native_root,entry.get('path',relative))
        if source != self.native_root/relative:
            raise ValueError('Native entry path differs from its scene identity')
        normalized = dict(entry,path=relative.as_posix())
        return normalized,relative,source

    def _receipt_path(self, relative):
        return self.receipts_root/relative.parent/f'{relative.name}.json'

    def _native(self, entry, native_receipt):
        entry,relative,source = self._entry(entry)
        proof = _read(native_receipt) if isinstance(native_receipt,(str,Path)) else native_receipt
        if not isinstance(proof,dict):
            raise ValueError('A completed native validation receipt is required')
        audit = proof.get('audit',{})
        if (proof.get('state') != 'complete' or audit.get('state') != 'complete'
                or audit.get('array_count') != self.spec.array_count or audit.get('pair_count') != self.spec.pair_count):
            raise ValueError('Native receipt is not a healthy full-sweep audit')
        try:
            integrity.validate_scene_receipt(source,self.spec,proof)
        except integrity.IntegrityError as error:
            raise ValueError(f'Native receipt metadata/fingerprints are invalid: {error}') from error
        record = _read(source/sim.SCENE_MANIFEST_NAME)
        scene_sha = _sha(source/sim.SCENE_MANIFEST_NAME)
        if proof.get('scene_manifest_sha256') != scene_sha:
            raise ValueError('Native receipt scene checksum changed')
        if (record.get('state') != 'complete' or record.get('scene_id') != entry['scene_id']
                or record.get('environment_id') != entry['environment_id']
                or record.get('schedule') != self.spec.to_json()):
            raise ValueError('Native scene identity, state or schedule differs')
        current = sim.validate_manifest(_read(self.native_root/sim.MANIFEST_NAME))
        indexed = [item for item in current['scenes'] if item['environment_id'] == entry['environment_id']
                   and item['scene_id'] == entry['scene_id']]
        environment = next((item for item in current['environments']
                            if item['environment_id'] == entry['environment_id']),None)
        if (len(indexed) != 1 or self._entry(indexed[0])[1] != relative
                or environment is None or record.get('map_path') != environment['map_path']):
            raise ValueError('Native scene is not correctly indexed in its source dataset')
        inventory = _inventory(source)
        if inventory != proof.get('input_fingerprints'):
            raise ValueError('Native receipt file fingerprints changed or omit inputs')
        required = {sim.SCENE_MANIFEST_NAME}
        arrays = set()
        for capture in record.get('captures',[]):
            for name in ('path','sidecar'):
                path = _inside(source,capture[name])
                required.add(path.relative_to(source).as_posix())
            arrays.add(capture['path'])
        checkpoints = list(record.get('parent_checkpoints',{}).values())
        end = record.get('temporal_qa',{}).get('end_checkpoint')
        if end is not None:
            checkpoints.append(end)
        for checkpoint in checkpoints:
            parent = _inside(source,checkpoint['path'])
            required.add(parent.relative_to(source).as_posix())
            for eye in ('left','right'):
                name = (parent.parent/f'{eye}.npy').relative_to(source).as_posix()
                required.add(name)
                arrays.add(name)
        if (not required <= set(inventory) or len(record.get('captures',[])) != self.spec.array_count
                or {name for name in inventory if name.endswith('.npy')} != arrays):
            raise ValueError('Native receipt lacks required payloads or has unexpected arrays')
        return entry,relative,source,record,proof,inventory

    def _link_array(self, source, destination, capture, native_source, inventory):
        relative = source.relative_to(native_source).as_posix()
        expected = inventory[relative]
        if source.is_symlink() or _fingerprint(source) != expected:
            raise ValueError('Native array changed before publication link')
        destination.parent.mkdir(parents=True,exist_ok=True)
        os.link(source,destination,follow_symlinks=False)
        if _fingerprint(source) != expected or _fingerprint(destination) != expected:
            raise ValueError('Publication array is not the validated native inode')
        if capture.get('size_bytes',expected[0]) != expected[0]:
            raise ValueError('Native array size differs from its capture record')

    def _strict_one(self, scene_path):
        published = self.loader.ClidDataset(scene_path)
        if len(published.scenes) != 1 or len(published) != self.spec.pair_count:
            raise ValueError('Strict CLID consumer rejected an individual scene')
        return published

    def _check_exported_metadata(self, scene_path, record, scene_sha):
        manifest = _read(scene_path/'run_manifest.json')
        self.schemas['scene-manifest'].validate(manifest)
        if (manifest.get('schema_version') != 3 or manifest.get('scene') != record['scene_id']
                or manifest.get('group') != record['environment_id']
                or manifest.get('provenance',{}).get('source_scene_sha256') != scene_sha
                or manifest.get('simulation',{}).get('pose') != record['pose']):
            raise ValueError('CLID scene does not describe the validated native scene')
        expected = {item['path'] for item in record['captures']}
        if {path.relative_to(scene_path).as_posix() for path in scene_path.rglob('*.npy')} != expected:
            raise ValueError('CLID array inventory differs from the native sweep')
        for capture in record['captures']:
            array = _inside(scene_path,capture['path'])
            side = _read(array.with_name(array.stem + '_metadata.json'))
            self.schemas['flir-metadata'].validate(side)
            if (side.get('provenance',{}).get('source_scene_sha256') != scene_sha
                    or side.get('simulation',{}).get('array_sha256') != capture['sha256']
                    or side.get('simulation',{}).get('transaction_identity') != capture['transaction_identity']
                    or side.get('camera',{}).get('side') != capture['eye']
                    or side.get('camera',{}).get('set_gain_db') != capture.get('gain_db',self.spec.gain_db)
                    or side.get('camera',{}).get('set_exposure_time_us') != capture['exposure_us']
                    or side.get('light',{}).get('set_intensity') != capture['power_percent']/100.0):
                raise ValueError('CLID metadata changed the native coordinate or array provenance')

    def _reuse_export(self, reused_export, destination, source, record, scene_sha, inventory, relative):
        prior = Path(reused_export).expanduser().resolve()
        if not (prior/'run_manifest.json').is_file():
            prior = prior/relative
        if not prior.is_dir() or prior.is_relative_to('/mnt/share/nas'):
            raise ValueError('Reused publication scene is missing or not local')
        self._check_exported_metadata(prior,record,scene_sha)
        self._strict_one(prior)
        prior_inventory = _inventory(prior)
        captures = {item['path']:item for item in record['captures']}
        destination.mkdir(parents=True)
        print(f'Reusing CLID metadata: {prior} -> {destination}',flush=True)
        for path in sorted(prior.rglob('*')):
            if not path.is_file():
                continue
            name = path.relative_to(prior)
            target = destination/name
            target.parent.mkdir(parents=True,exist_ok=True)
            if path.suffix == '.npy':
                native = source/name
                if _fingerprint(path)[:2] != inventory[name.as_posix()][:2]:
                    raise ValueError('Reused audit array timestamp/size differs from native input')
                self._link_array(native,target,captures[name.as_posix()],source,inventory)
            else:
                shutil.copy2(path,target)
                if _sha(path) != _sha(target) or os.path.samestat(path.stat(),target.stat()):
                    raise ValueError('Reused publication metadata is not an independent exact copy')
        if _inventory(prior) != prior_inventory:
            raise ValueError('Reused publication changed while being imported')
        self._strict_one(destination)

    def _verify_receipt(self, receipt, path):
        if (receipt.get('contract') != CONTRACT or receipt.get('publication_implementation_sha256') != self.identity
                or receipt.get('state') not in ('prepared','ready','published')):
            raise ValueError('Publication receipt contract or implementation changed')
        relative = Path(receipt.get('relative_path',''))
        if len(relative.parts) != 2 or relative.parts[0] not in ENVIRONMENTS or relative.parts[1].startswith('.'):
            raise ValueError('Publication receipt scene path is invalid')
        locations = {self.output_root/relative,self.ready_root/relative}
        declared_stage = receipt.get('staging_scene_path')
        if isinstance(declared_stage,str) and declared_stage:
            stage = _inside(self.staging_root,declared_stage)
            parts = stage.relative_to(self.staging_root).parts
            if len(parts) != 3 or not parts[0].startswith('scene-') or tuple(parts[1:]) != relative.parts:
                raise ValueError('Publication receipt staging path is invalid')
            locations.add(stage)
        if path.resolve() not in locations or path.is_symlink():
            raise ValueError('Publication receipt points outside its owned scene directories')
        if _inventory(path) != receipt.get('export_fingerprints'):
            raise ValueError('Published scene fingerprints changed')
        if _sha(path/'run_manifest.json') != receipt.get('export_scene_manifest_sha256'):
            raise ValueError('Published scene manifest changed')
        if _sha(path/'clid_audit.json') != receipt.get('export_audit_sha256'):
            raise ValueError('Published scene audit changed')
        source = _inside(self.native_root,receipt['relative_path'])
        if (_sha(source/sim.SCENE_MANIFEST_NAME) != receipt['scene_manifest_sha256']
                or _inventory(source) != receipt['native_input_fingerprints']):
            raise ValueError('Native scene changed after publication')

    def publish(self, entry, native_receipt, reused_export=None):
        """Prepare one healthy scene privately; this does not grant visual acceptance."""
        self._require_same_implementation()
        entry,relative,source,record,proof,inventory = self._native(entry,native_receipt)
        receipt_path = self._receipt_path(relative)
        ready = self.ready_root/relative
        public = self.output_root/relative
        if receipt_path.exists():
            receipt = _read(receipt_path)
            if receipt.get('scene_manifest_sha256') != proof['scene_manifest_sha256']:
                raise ValueError('Refusing to overwrite a publication with different native scene bytes')
            location = public if public.exists() else ready
            if not location.exists():
                declared_stage = receipt.get('staging_scene_path')
                if not isinstance(declared_stage,str) or not declared_stage:
                    raise ValueError('Publication receipt has no intact prepared scene')
                location = _inside(self.staging_root,declared_stage)
            if not location.is_dir():
                raise ValueError('Publication receipt has no intact prepared scene')
            self._verify_receipt(receipt,location)
            if location != public and location != ready:
                ready.parent.mkdir(parents=True,exist_ok=True)
                os.rename(location,ready)
            receipt['state'] = 'published' if public.exists() else 'ready'
            receipt['native_receipt_sha256'] = hashlib.sha256(_canonical(proof).encode()).hexdigest()
            _write(receipt_path,receipt)
            return receipt
        if public.exists() or ready.exists():
            raise ValueError('Existing publication scene has no verification receipt; refusing overwrite')
        attempt = Path(tempfile.mkdtemp(prefix='scene-',dir=self.staging_root))
        staging = attempt/relative
        scene_sha = proof['scene_manifest_sha256']
        if reused_export is None:
            export._export_scene(self.native_root,attempt,entry,self.spec.to_json(),self.schemas,
                                 array_writer=lambda a,b,item:self._link_array(a,b,item,source,inventory))
            self._check_exported_metadata(staging,record,scene_sha)
            scenes,problems = self.auditor.discover_scenes(staging)
            if problems or len(scenes) != 1:
                raise ValueError('CLID auditor could not discover the prepared scene')
            thresholds = self.auditor.QualityThresholds()
            audit = self.auditor.audit_scene(scenes[0],thresholds)
            if audit.error_count or audit.warning_count:
                raise ValueError(f'CLID scene audit failed: {audit.issues}')
            self.auditor.write_persisted_audit(scenes[0],audit,thresholds)
            self._strict_one(staging)
        else:
            self._reuse_export(reused_export,staging,source,record,scene_sha,inventory,relative)
        # A long consumer check must not silently inherit a concurrently changed
        # native input. Link creation changes ctime/nlink, not these fingerprints.
        self._native(entry,proof)
        receipt = {'contract':CONTRACT,'state':'prepared','scene_id':entry['scene_id'],
                   'environment_id':entry['environment_id'],'relative_path':relative.as_posix(),
                   'scene_manifest_sha256':scene_sha,
                   'native_receipt_sha256':hashlib.sha256(_canonical(proof).encode()).hexdigest(),
                   'native_input_fingerprints':inventory,
                   'publication_implementation_sha256':self.identity,
                   'export_scene_manifest_sha256':_sha(staging/'run_manifest.json'),
                   'export_audit_sha256':_sha(staging/'clid_audit.json'),
                   'export_fingerprints':_inventory(staging),
                   'staging_scene_path':str(staging),'ready_scene_path':str(ready),
                   'published_scene_path':str(public),'array_count':self.spec.array_count,
                   'pair_count':self.spec.pair_count,'native_pixels_modified':False,
                   'array_storage':'immutable_hardlinks','metadata_storage':'independent_files',
                   'reused_export':None if reused_export is None else str(Path(reused_export).resolve()),
                   'prepared_at':sim.utc_now()}
        _write(receipt_path,receipt)
        ready.parent.mkdir(parents=True,exist_ok=True)
        os.rename(staging,ready)
        receipt['state'] = 'ready'
        _write(receipt_path,receipt)
        return receipt

    def _bootstrap(self, calibration):
        current = sim.validate_manifest(_read(self.native_root/sim.MANIFEST_NAME))
        if current['schedule'] != self.spec.to_json() or current.get('calibration') != calibration:
            raise ValueError('Publication schedule or calibration differs from the native dataset')
        calibration_dir = self.output_root/'calibration'
        calibration_dir.mkdir(exist_ok=True)
        _write(calibration_dir/'simulation_rig.json',calibration)
        (calibration_dir/'README.md').write_text(
            '# Simulation calibration\n\nSource rig model, not an independent sensor/radiometric calibration.\n')
        docs = self.output_root/'docs'
        docs.mkdir(exist_ok=True)
        if not (docs/'dataset-schema.md').exists():
            shutil.copy2(self.repository/'docs/dataset-schema.md',docs/'dataset-schema.md')
        if not (self.output_root/'schemas').exists():
            shutil.copytree(self.repository/'schemas',self.output_root/'schemas')
        if not (self.output_root/'DATASET_LICENSE.md').exists():
            shutil.copy2(self.repository/'publication/DATASET_LICENSE.md',self.output_root/'DATASET_LICENSE.md')

    def update_index(self, accepted_entries, calibration, complete=False):
        """Expose only explicitly accepted healthy scenes and verify the live index."""
        self._require_same_implementation()
        entries = [self._entry(entry)[0] for entry in accepted_entries]
        keys = [(entry['environment_id'],entry['scene_id']) for entry in entries]
        if len(set(keys)) != len(keys) or len(entries) > AUTHORIZED_SCENES:
            raise ValueError('Accepted publication IDs are duplicated or exceed300')
        counts = Counter(entry['environment_id'] for entry in entries)
        if any(count > 100 for count in counts.values()):
            raise ValueError('Accepted publication exceeds a100-scene environment quota')
        if complete and (len(entries) != 300 or counts != Counter({name:100 for name in ENVIRONMENTS})):
            raise ValueError('Final publication requires exactly300 scenes,100 per environment')
        prepared = []
        for entry in sorted(entries,key=lambda row:row['path']):
            relative = Path(entry['path'])
            receipt_path = self._receipt_path(relative)
            receipt = _read(receipt_path)
            source = self.output_root/relative
            if not source.exists():
                source = self.ready_root/relative
            self._verify_receipt(receipt,source)
            record = _read(self.native_root/relative/sim.SCENE_MANIFEST_NAME)
            split = record.get('pose_provenance',{}).get('split','train')
            if split not in ('train','validation','test'):
                raise ValueError('Unknown accepted scene split')
            prepared.append((entry,relative,receipt_path,receipt,source,split))
        self._bootstrap(calibration)
        wanted = {entry['path'] for entry in entries}
        # Withdrawals preserve a healthy scene privately; no pixels are deleted.
        for manifest in self.output_root.glob('*/*/run_manifest.json'):
            source = manifest.parent
            relative = source.relative_to(self.output_root)
            if relative.as_posix() not in wanted:
                receipt = _read(self._receipt_path(relative))
                self._verify_receipt(receipt,source)
                target = self.ready_root/relative
                if target.exists():
                    raise ValueError('Refusing to overwrite a private withdrawn publication')
                target.parent.mkdir(parents=True,exist_ok=True)
                os.rename(source,target)
                receipt['state'] = 'ready'
                _write(self._receipt_path(relative),receipt)
        splits = {'train':[],'validation':[],'test':[]}
        index_entries = []
        for entry,relative,receipt_path,receipt,source,split in prepared:
            target = self.output_root/relative
            if source != target:
                target.parent.mkdir(parents=True,exist_ok=True)
                os.rename(source,target)
            splits[split].append(relative.as_posix())
            index_entries.append({'group':entry['environment_id'],'scene':entry['scene_id'],
                                  'path':relative.as_posix(),'manifest':(relative/'run_manifest.json').as_posix(),
                                  'status':'complete','schema_version':3,'audit':'healthy','eligible':True})
            receipt['state'] = 'published'
            _write(receipt_path,receipt)
        index = {'schema_version':1,'generated_at':sim.utc_now(),'scene_count':len(entries),
                 'calibration':'calibration','synthetic':True,'native_sensor_raw':False,
                 'authorized_scene_count':300,'collection_complete':bool(complete),'scenes':index_entries}
        self.schemas['dataset-index'].validate(index)
        _write(self.output_root/'dataset-index.json',index)
        _write(self.output_root/'splits.json',{'schema_version':1,'unit':'scene','splits':splits,
                                             'policy':'Preserved source scene assignments'})
        (self.output_root/'README.md').write_text(
            '# Synthetic CLID still scenes\n\nLoad with clid_dataset.ClidDataset. '
            'Array payloads are immutable hardlinks to retained native data; metadata is independent. '
            'Do not modify payload files in place. These are synthetic RGGB, not native FLIR RAW.\n')
        (self.output_root/'DATASET_CARD.md').write_text(
            f'# Synthetic CLID dataset\n\nAccepted scenes: {len(entries)} /300. '
            f'Stereo pairs: {len(entries)*self.spec.pair_count}. '
            f'Collection complete: {bool(complete)}.\n\n'
            'Each exposed scene passed native validation, the real CLID auditor and explicit visual acceptance. '
            'Technical and visual acceptance are not certified hardware radiometry.\n')
        published = self.loader.ClidDataset(self.output_root)
        actual = {(scene.group,scene.name) for scene in published.scenes}
        if actual != set(keys) or len(published) != len(entries)*self.spec.pair_count:
            raise ValueError('Fresh strict CLID consumer does not match the accepted live scene set')
        if complete and len(published) != 66000:
            raise ValueError('Final publication does not contain66000 stereo pairs')
        result = {'contract':CONTRACT,'state':'complete' if complete else 'in_progress',
                  'output':str(self.output_root),'scene_count':len(entries),'pair_count':len(published),
                  'array_count':len(published)*2,'authorized_scene_count':300,
                  'environment_counts':dict(counts),'splits':{key:len(value) for key,value in splits.items()},
                  'fresh_strict_consumer':True,'publication_implementation_sha256':self.identity,
                  'index_sha256':_sha(self.output_root/'dataset-index.json'),'updated_at':sim.utc_now()}
        _write(self.private_root/'publication-status.json',result)
        return result

    def finalize(self, accepted_entries, calibration):
        return self.update_index(accepted_entries,calibration,complete=True)
