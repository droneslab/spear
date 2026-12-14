# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Render a private package, then survey the approved package in place."""
import json
import os
from pathlib import Path
import subprocess
import time

import clid_sim_dataset as dataset
import component_sequence_pipeline as capture
from route_studio import runtime, survey, ledger
from world_studio import drafts, generator, registry, validation


def package(scene,folder,progress):
    pool='basin' in scene
    script=generator.HERE/('build_world.py' if pool else 'build_indoor.py')
    target=registry.PROJECT/(scene['map_path'][6:]+'.umap')
    receipt=folder/'manifest.json'
    if receipt.exists():
        return json.loads(receipt.read_text())
    if not pool and registry.sha(script)!=scene['version']:
        raise ValueError('Builder changed. Save a fresh revision.')
    for name,digest in scene['asset_hashes'].items():
        if registry.sha(registry.PROJECT/name)!=digest:raise ValueError('Material changed. Save a fresh revision.')
    if pool:
        from world_studio import pipeline
        if pipeline.plan(scene['spec'])['alias']!=scene['alias']:raise ValueError('Pool generator changed')
        pipeline.prepare(scene)
    else:
        registry.write(folder/'geometry.json',scene)
    if not (folder/'built.json').exists():
        if target.exists():raise ValueError('Incomplete package. Inspect '+str(folder))
        progress(dict(phase='Building private Unreal level'))
        with capture.lock(Path('/tmp/spear-component-native-writer.lock')), (folder/'build.log').open('a') as log:
            capture.require_idle_runtime()
            argv=[runtime.EDITOR,survey.PROJECT/'SpearSim.uproject','-RenderOffscreen','-NoSplash','-unattended',
                  '-nosound','-nop4','-stdout','-ExecutePythonScript='+str(script)]
            print(*argv,file=log,flush=True)
            subprocess.run(argv,env=dict(os.environ,SPEAR_WORLD_DIR=str(folder)),stdout=log,stderr=subprocess.STDOUT,timeout=1200,check=True)
    if not (folder/'built.json').exists():raise ValueError('Missing build receipt. Inspect '+str(folder))
    record={k:scene[k] for k in ('alias','revision','spec','supports','loop','map_path','kit','version','basin') if k in scene}
    record.update(map_sha256=registry.sha(target),dependencies=scene['asset_hashes']|{
        str(p.relative_to(registry.PROJECT)):registry.sha(p) for p in target.parent.parent.rglob('*.uasset')})
    registry.write(receipt,record)
    return record


def run(store,job,progress):
    start=time.monotonic()
    args=job['arguments']
    scene=drafts.get(args['draft'])['scene']
    alias=scene['alias']
    private=drafts.folder(args['draft'])
    base={k:v for k,v in scene.items() if k not in ('alias','name','map_path','revision')}
    if alias!=args['environment'] or alias!=('ws_pool_%04d_'%scene['spec']['seed'] if 'basin' in scene else 'ws_indoor_')+generator.digest(base)[:16]:
        raise ValueError('Draft identity changed')
    if args['action']=='approve':
        decision=json.loads((private/('approval-'+job['id']+'.json')).read_text())
        if any(decision[k]!=v for k,v in args.items()):raise ValueError('Approval mismatch')
    folder=registry.ROOT/'worlds'/alias
    if 'basin' in scene:
        folder=registry.ROOT/'worlds'/('pool_%04d'%scene['spec']['seed'])/scene['revision']
    record=package(scene,folder,progress)
    previous=dataset.ENVIRONMENTS.get(alias)
    registry.PRIVATE[alias]=record
    dataset.ENVIRONMENTS[alias]=dict(map_path=scene['map_path'],display_name=scene['name'],target_scene_count=1,usability='private')
    try:
        registry.verify(alias)
        if args['action']=='preview':
            progress(dict(phase='Rendering bookmarked views'))
            validation.check(scene,private/job['id'],args['views'],progress)
            return json.loads((private/job['id']/'light-check.json').read_text())
        request=dict(id=job['id'],arguments=dict(environment=alias,config=ledger.settings(store.root)['survey']))
        manifest=survey.build(store,request,progress)
        report=validation.report(scene,manifest)
        report['seconds']=time.monotonic()-start
        registry.write(folder/'validation.json',report)
        if not report['connected']:raise ValueError('Room centres failed native connectivity. Revise layout.')
        registry.verify(alias)
    finally:
        registry.PRIVATE.pop(alias,None)
        if previous:dataset.ENVIRONMENTS[alias]=previous
        else:dataset.ENVIRONMENTS.pop(alias,None)
    registry.publish(scene,folder)
    store.save('maps',manifest)
    proposal=store.enqueue('propose',map_id=manifest['id'],config=dict(seed=scene['spec']['seed'],candidates=30,count=5,duration_seconds=60,fps=10),constraints={})
    return dict(map_id=manifest['id'],proposal_job=proposal['id'],report=report,folder=str(folder))
