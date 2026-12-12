# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Publish validated simulated still scenes for the existing CLID dataset loader.

The source collection stays unchanged. Arrays are copied byte for byte into a
fresh publication with the real CLID metadata schema and explicit synthetic
provenance; physical camera chunks and unavailable sensors are never invented.
"""

import argparse
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import clid_sim_dataset as sim


DEFAULT_CLID_REPO = Path('/home/yashturkar/Workspace/clid-dataset')


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n')


def _load_clid(repository):
    jsonschema = importlib.import_module('jsonschema')
    repository = Path(repository).expanduser().resolve()
    if not (repository / 'clid_dataset/dataset.py').is_file():
        raise ValueError(f'CLID tools repository not found: {repository}')
    sys.path.insert(0, str(repository))
    loader = importlib.import_module('clid_dataset.dataset')
    auditor = importlib.import_module('clid_capture.visualization')
    for module in (loader, auditor):
        if not Path(module.__file__).resolve().is_relative_to(repository):
            raise ValueError(f'Already imported a different CLID checkout: {module.__file__}')
    schemas = {
        name: jsonschema.Draft202012Validator(
            json.loads((repository / 'schemas' / f'{name}.schema.json').read_text()))
        for name in ('scene-manifest', 'flir-metadata', 'dataset-index')
    }
    return repository, loader, auditor, schemas


def _export_scene(root, output, entry, schedule, schemas, array_writer=None):
    relative = Path(entry['path'])
    source = root / relative
    destination = output / relative
    print(f'Exporting scene: {source} -> {destination}', flush=True)
    record = json.loads((source / sim.SCENE_MANIFEST_NAME).read_text())
    destination.mkdir(parents=True)
    provenance = {
        'synthetic': True,
        'native_sensor_raw': False,
        'pixel_provenance': 'renderer_scene_color_hdr_then_rggb_sample',
        'source_format': sim.FORMAT_ID,
        'source_scene_sha256': sim.sha256_file(source / sim.SCENE_MANIFEST_NAME),
        'source_map_path': record['map_path'],
        'source_pose_sha256': record['pose_sha256'],
        'hardware_radiometrically_certified': False,
        'capture_quality': {
            'integration_samples': schedule['integration_samples'],
            'render_scale': schedule['render_scale'],
        },
    }
    if record.get('gain_response_model') is not None:
        provenance['gain_response_model'] = record['gain_response_model']
    if record.get('parent_checkpoint_contract') is not None:
        provenance['parent_checkpoint_contract'] = record['parent_checkpoint_contract']
    coordinates = sorted({
        (item['power_percent'], item['exposure_us'], float(item.get('gain_db', schedule['gain_db'])))
        for item in record['captures']
    })
    indices = {coordinate: index + 1 for index, coordinate in enumerate(coordinates)}
    for capture in record['captures']:
        source_array = source / capture['path']
        target_array = destination / capture['path']
        target_array.parent.mkdir(parents=True, exist_ok=True)
        if array_writer is None:
            shutil.copy2(source_array, target_array)
            if sim.sha256_file(target_array) != capture['sha256']:
                raise ValueError(f'Exported array checksum mismatch: {target_array}')
        else:
            array_writer(source_array,target_array,capture)
        eye = capture['eye']
        gain = float(capture.get('gain_db', schedule['gain_db']))
        metadata = {
            'camera': {
                'side': eye,
                'serial': f'spear-synthetic-{eye}',
                'pixel_format': 'BayerRG16',
                'set_exposure_time_us': capture['exposure_us'],
                'set_gain_db': gain,
            },
            'capture': {
                'index': indices[(capture['power_percent'], capture['exposure_us'], gain)],
                'repeat': 1,
                'timestamp': record['completed_at'],
            },
            'light': {'set_intensity': capture['power_percent']/100.0},
            'chunk_data': {},
            'provenance': provenance,
            'simulation': {
                'transaction_identity': capture.get('transaction_identity'),
                'array_sha256': capture['sha256'],
                'timestamp_source': 'scene completion; not a hardware exposure timestamp',
            },
        }
        schemas['flir-metadata'].validate(metadata)
        _write_json(target_array.with_name(target_array.stem + '_metadata.json'), metadata)
    manifest = {
        'schema_version': 3,
        'group': record['environment_id'],
        'scene': record['scene_id'],
        'status': 'complete',
        'started_at': record['created_at'],
        'finished_at': record['completed_at'],
        'session_manifest': None,
        'expected_pairs': schedule['pairs_per_scene'],
        'completed_pairs': len(coordinates),
        'resolved_schedules': {
            'lights': [ value/100.0 for value in schedule['light_levels_percent'] ],
            'exposures_us': schedule['exposures_us'],
            'gains_db': list(schedule.get('gains_db', [schedule['gain_db']])),
            'repeats': 1,
        },
        'provenance': provenance,
        'simulation': {
            'pose': record['pose'],
            'pose_provenance': record.get('pose_provenance', {}),
            'interior_evidence': record.get('interior_evidence'),
            'visual_quality': record.get('visual_quality'),
        },
    }
    for modality in ('zed', 'ouster', 'light_sensors'):
        manifest[modality] = {'enabled': False, 'status': 'skipped'}
    schemas['scene-manifest'].validate(manifest)
    _write_json(destination / 'run_manifest.json', manifest)
    return record


def export_dataset(root, output, clid_repo=DEFAULT_CLID_REPO):
    """Copy a verified collection into a fresh, strict-loader-compatible export.

    Recorded route splits are retained; scenes without split provenance default
    to train. Export never completes a capture or certifies physical radiometry.
    """
    root = Path(root).expanduser().resolve()
    output = Path(output).expanduser().resolve()
    if output.exists():
        raise FileExistsError(f'Refusing to overwrite export: {output}')
    if output.is_relative_to(root):
        raise ValueError('Export must be outside the source collection')
    if output.is_relative_to('/mnt/share/nas'):
        raise ValueError('Choose a local export directory; NAS is read-only')
    repository, loader, auditor, schemas = _load_clid(clid_repo)
    manifest = sim.validate_manifest(json.loads((root / sim.MANIFEST_NAME).read_text()))
    audit = sim.audit_dataset(root, strict=True)
    if not manifest['scenes']:
        raise ValueError('No complete scenes to export')
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f'.{output.name}.export-', dir=output.parent))
    splits = {'train': [], 'validation': [], 'test': []}
    routes = {}
    try:
        for entry in manifest['scenes']:
            record = _export_scene(root, temporary, entry, manifest['schedule'], schemas)
            pose_source = record.get('pose_provenance', {})
            split = pose_source.get('split', 'train')
            if split not in splits:
                raise ValueError(f'Invalid recorded split: {split}')
            route = (record['environment_id'], pose_source.get('route_sha256'))
            if route[1] is not None:
                if route in routes and routes[route] != split:
                    raise ValueError(f'Route crosses export splits: {route}')
                routes[route] = split
            splits[split].append(entry['path'])
        calibration = temporary / 'calibration'
        calibration.mkdir()
        _write_json(calibration / 'simulation_rig.json', manifest.get('calibration', {}))
        (calibration / 'README.md').write_text(
            '# Simulation calibration\n\n'
            'simulation_rig.json preserves the source rig model used by the simulator. '
            'It is not an independent calibration of rendered images or sensor radiometry.\n')
        scenes, problems = auditor.discover_scenes(temporary)
        if problems or len(scenes) != len(manifest['scenes']):
            raise ValueError(f'CLID export discovery failed: {problems}')
        thresholds = auditor.QualityThresholds()
        for scene in scenes:
            scene_audit = auditor.audit_scene(scene, thresholds)
            if scene_audit.error_count or scene_audit.warning_count:
                raise ValueError(f'CLID export audit failed: {scene.name}: {scene_audit.issues}')
            auditor.write_persisted_audit(scene, scene_audit, thresholds)
        index = {
            'schema_version': 1,
            'generated_at': sim.utc_now(),
            'scene_count': len(scenes),
            'calibration': 'calibration',
            'synthetic': True,
            'native_sensor_raw': False,
            'scenes': [
                {'group': scene.group, 'scene': scene.name,
                 'path': str(scene.path.relative_to(temporary)),
                 'manifest': str(scene.manifest_path.relative_to(temporary)),
                 'status': 'complete', 'schema_version': 3,
                 'audit': 'healthy', 'eligible': True}
                for scene in scenes
            ],
        }
        schemas['dataset-index'].validate(index)
        _write_json(temporary / 'dataset-index.json', index)
        _write_json(temporary / 'splits.json', {
            'schema_version': 1, 'unit': 'scene', 'splits': splits,
            'policy': 'Preserved recorded splits; unassigned scenes default to train',
        })
        (temporary / 'docs').mkdir()
        shutil.copy2(repository / 'docs/dataset-schema.md', temporary / 'docs/dataset-schema.md')
        shutil.copytree(repository / 'schemas', temporary / 'schemas')
        shutil.copy2(repository / 'publication/DATASET_LICENSE.md', temporary / 'DATASET_LICENSE.md')
        (temporary / 'README.md').write_text(
            '# Synthetic CLID still scenes\n\n'
            'Load with clid_dataset.ClidDataset. Arrays are renderer-derived synthetic '
            'BayerRG16, not physical FLIR measurements. Hardware modalities are unavailable. '
            'See DATASET_CARD.md and calibration/README.md.\n')
        (temporary / 'DATASET_CARD.md').write_text(
            '# Synthetic CLID dataset card\n\n'
            f'Scenes: {len(scenes)}. Stereo pairs: {audit["pair_count"]}.\n\n'
            'Pixel arrays are copied unchanged from a strictly audited SPEAR collection. '
            'Metadata follows the CLID still-scene schema. Technical integrity does not '
            'establish visual acceptance, physical sensor response, or hardware radiometry. '
            'Splits preserve recorded assignments; missing assignments default to train.\n')
        published = loader.ClidDataset(temporary)
        if len(published.scenes) != len(scenes) or len(published) != audit['pair_count']:
            raise ValueError('Strict CLID loader rejected exported scenes or pairs')
        os.rename(temporary, output)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    print(f'Export complete: {output}', flush=True)
    return {'output': str(output), 'scene_count': len(scenes), 'pair_count': len(published),
            'synthetic': True, 'splits': {key: len(value) for key, value in splits.items()}}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--clid-repo', default=str(DEFAULT_CLID_REPO))
    args = parser.parse_args(argv)
    print(json.dumps(export_dataset(args.input, args.output, args.clid_repo), indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
