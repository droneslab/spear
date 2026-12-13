# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Local status, environment registry and recovery for Route Studio."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request
import numpy as np

from route_studio.store import DEFAULT_ROOT
from route_studio import runtime


def environments():
    from world_studio import registry
    registry.install()
    import clid_sim_dataset as dataset
    import component_sequence_pipeline as pipeline
    content=pipeline.REPO/'cpp/unreal_projects/SpearSim/Content'
    return [ dict(id=alias,name=item['display_name'],path=item['map_path'],
                  available=(content/(item['map_path'].removeprefix('/Game/')+'.umap')).is_file())
             for alias,item in dataset.ENVIRONMENTS.items() ]


def map_summary(store,mapping):
    directory=Path(mapping['path'])
    graph=directory/'network.npz'
    if graph.is_file():
        with np.load(graph,allow_pickle=False) as network:
            regions=json.loads(str(network['regions']))
        if regions:
            mapping['support_bounds']=[min(r['low'][k] for r in regions) for k in range(2)] + [max(r['high'][k] for r in regions) for k in range(2)]
            mapping['region_count']=len(regions)
    path=store.root/'clouds'/mapping['id']/'public/cloud.json'
    if path.exists():
        cloud=json.loads(path.read_text())
        mapping.update(cloud_ready=cloud['complete'],points=cloud['count'],viewpoints=len(cloud['stations']))
    mapping['stale']=any(mapping[key]!=value for key,value in runtime.current_identity(mapping['environment']).items())
    return mapping


def names(store):
    suffix='' if store.root == Path(DEFAULT_ROOT).resolve() else '-'+hashlib.sha256(str(store.root).encode()).hexdigest()[:8]
    return ['spear-route-studio-'+service+suffix for service in ('worker','web')]


def gpu():
    if not shutil.which('nvidia-smi'):
        return None
    try:
        result=subprocess.run(['nvidia-smi','--query-gpu=utilization.gpu,memory.used,memory.total','--format=csv,noheader,nounits'],
                              timeout=4,capture_output=True,text=True,check=True)
        return list(map(int,result.stdout.splitlines()[0].split(',')))
    except (ValueError,IndexError,subprocess.SubprocessError):
        return None


def status(store, doctor=False):
    from route_studio import ledger,survey
    config=ledger.settings(store.root)
    endpoint=store.root/'endpoint.json'
    address=json.loads(endpoint.read_text())['url'] if endpoint.is_file() else None
    sessions={s:subprocess.run(['tmux','has-session','-t','='+s],capture_output=True).returncode==0 for s in names(store)}
    try:
        web=bool(address and urllib.request.urlopen(address+'api/health',timeout=4).status==200)
    except OSError:
        web=False
    report=dict(root=str(store.root),url=address,sessions=sessions,web_reachable=web,
                active=[ (j['id'],j['status']) for j in store.all('jobs') if j['status'] in ('queued','running','paused') ])
    if doctor:
        with store.connect() as db:
            report['database']=db.execute('PRAGMA quick_check').fetchone()[0]
        report.update(storage=store.state()['storage'],editor=Path(runtime.EDITOR).is_file(),
                      calibration=(Path(runtime.RIG)/'calibration/rig.json').is_file(),
                      compiler=bool(survey.compiler() and survey.RESPONSE.is_file()),
                      gpu=gpu(),simulator_busy=runtime.busy(),environments=environments(),
                      writable=os.access(store.root,os.W_OK),config=config)
    return report


def stop(store):
    if any(j['status'] in ('queued','running') for j in store.all('jobs')):
        raise ValueError('Jobs are active. Pause or finish them and cancel pending jobs before stopping Studio.')
    for session in names(store):
        if subprocess.run(['tmux','has-session','-t','='+session],capture_output=True).returncode==0:
            print('Stopping '+session,flush=True)
            subprocess.run(['tmux','kill-session','-t','='+session],check=True)
