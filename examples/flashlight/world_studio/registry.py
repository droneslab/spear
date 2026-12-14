# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Atomic local extension of the source-map registry."""
import hashlib
import json
import os
from pathlib import Path

ROOT=Path('/mnt/share/local/eph/clid-sim-dataset/world-studio')
PROJECT=Path(__file__).resolve().parents[3]/'cpp/unreal_projects/SpearSim/Content'
REGISTRY=ROOT/'registry.json'


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.'+str(os.getpid())+'.tmp')
    temp.write_text(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n')
    temp.replace(path)


def entries():
    return json.loads(REGISTRY.read_text()) if REGISTRY.is_file() else {}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(scene,folder):
    import component_sequence_pipeline as pipeline
    with pipeline.lock(ROOT/'registry.lock'):
        catalog=entries()
        alias=scene['alias']
        item=dict(alias=alias,display_name=scene['name'],unreal_map_path=scene['map_path'],
                  local_umap_path='cpp/unreal_projects/SpearSim/Content/'+scene['map_path'][6:]+'.umap',
                  package_version=None,status='needs-runtime-visual-validation',world_manifest=str(folder/'manifest.json'))
        if alias in catalog and catalog[alias]!=item:
            raise ValueError('World alias collision')
        catalog[alias]=item
        write(REGISTRY,catalog)
    install()


def install():
    import clid_sim_dataset as dataset
    for alias,item in entries().items():
        if alias in dataset.ENVIRONMENTS and dataset.ENVIRONMENTS[alias]['map_path']!=item['unreal_map_path']:
            raise ValueError('Generated alias shadows a protected map')
        dataset.ENVIRONMENTS[alias]=dict(display_name=item['display_name'],map_path=item['unreal_map_path'],
                                         target_scene_count=1,usability=item['status'])


PRIVATE={}


def manifest(alias):
    if alias in PRIVATE:
        return PRIVATE[alias]
    if not alias.startswith(('ws_pool_','ws_indoor_')):
        return None
    item=entries().get(alias)
    if not item:
        raise ValueError('Unknown generated world')
    return json.loads(Path(item['world_manifest']).read_text())

def verify(alias):
    data=manifest(alias)
    if not data:
        return
    for path,expected in data['dependencies'].items():
        if sha(PROJECT/path)!=expected:
            raise ValueError('Generated world dependency changed: '+path)
    if sha(PROJECT/(data['map_path'][6:]+'.umap'))!=data['map_sha256']:
        raise ValueError('Generated map changed')
