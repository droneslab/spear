# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""One serialized editor build, followed by the regular Studio survey and planner."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import time

from world_studio import generator, lighting, materials, registry
from route_studio import runtime
import component_sequence_pipeline as capture

LIBRARY=dict(plaster='PaintedPlasterWall_Walls',metal='MetalPlate_DarkElectronicsMetalGlass',
             wood='WoodPlanksGrey_Furniture',ceiling='CeilingInterior_Ceilings')


def plan(spec):
    scene=generator.generate(spec)
    scene['lighting_report']=lighting.estimate(scene)
    scene['library']={k:'/Game/SPEAR/MaterialLibrary/PolyHaven/Materials/MI_PH_'+v for k,v in LIBRARY.items()}
    library=registry.PROJECT/'SPEAR/MaterialLibrary/PolyHaven'
    files=sorted(library.rglob('*.uasset'))
    assets={str(p.relative_to(registry.PROJECT)):registry.sha(p) for p in files}
    for value in scene['library'].values():
        if value[6:]+'.uasset' not in assets:
            raise ValueError('Missing library asset '+value)
    sources={p.name:registry.sha(p) for p in (generator.HERE/name for name in ('generator.py','lighting.py','build_world.py','materials.py'))}
    scene['version']=generator.digest(sources)
    scene['asset_hashes']=assets
    scene['revision']=generator.digest(scene)[:16]
    scene['name']=f"Pool {scene['spec']['seed']:04d} · {scene['revision'][:6]}"
    scene['alias']=f"ws_pool_{scene['spec']['seed']:04d}_{scene['revision']}"
    scene['map_path']='/Game/SPEAR/Scenes/Generated/'+scene['alias']+'/Maps/'+scene['alias']
    return scene


def prepare(scene):
    folder=registry.ROOT/'worlds'/f"pool_{scene['spec']['seed']:04d}"/scene['revision']
    folder.mkdir(exist_ok=True,parents=True)
    if (folder/'geometry.json').exists() and json.loads((folder/'geometry.json').read_text())!=scene:
        raise ValueError('Revision conflict')
    for name,value in [('specification',scene['spec']),('layout',{k:scene[k] for k in ('basin','rooms','supports','loop','spawn')}),
                       ('lighting',scene['lighting_report']),('geometry',scene)]:
        registry.write(folder/(name+'.json'),value)
    materials.bake(folder,scene['spec'])
    registry.write(folder/'provenance.json',dict(generator=scene['version'],sources=scene['asset_hashes'],
        license='Poly Haven CC0. Original generated architecture and tile maps. Engine basic shapes from UE 5.5.4.',
        reference='https://polyhaven.com/license',textures={f.name:registry.sha(f) for f in folder.glob('Tile*.png')}))
    return folder


def enqueue(store,spec):
    scene=plan(spec)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for payload, in db.execute('SELECT payload FROM jobs'):
            job=json.loads(payload)
            if job['kind']=='world' and job['arguments']['environment']==scene['alias'] and job['status']!='cancelled':
                return job
        job=store._job('world',dict(environment=scene['alias'],spec=scene['spec']))
        return store._save(db,'jobs',job)


def build(store,job,progress):
    from route_studio import survey
    from route_studio.ledger import settings
    from world_studio import validation
    started=time.monotonic()
    scene=plan(job['arguments']['spec'])
    if scene['alias']!=job['arguments']['environment']:
        raise ValueError('Generator or material inputs changed. Preview and build this revision again.')
    folder=prepare(scene)
    target=registry.PROJECT/(scene['map_path'][6:]+'.umap')
    if not (folder/'built.json').exists():
        if target.exists():
            raise ValueError('Existing map without successful build receipt. Inspect '+str(folder))
        with capture.lock(Path('/tmp/spear-component-native-writer.lock')):
            capture.require_idle_runtime()
            progress(dict(phase='Constructing pool in Unreal',output=str(folder)))
            argv=[runtime.EDITOR,survey.PROJECT/'SpearSim.uproject','-RenderOffscreen','-NoSplash','-unattended','-nosound','-nop4','-stdout',
                  '-ExecutePythonScript='+str(generator.HERE/'build_world.py')]
            with (folder/'build.log').open('a') as out:
                print(shlex.join(map(str,argv)),file=out,flush=True)
                subprocess.run(argv,env=dict(os.environ,SPEAR_WORLD_DIR=str(folder)),stdout=out,stderr=subprocess.STDOUT,timeout=1200,check=True)
    if not target.exists() or not (folder/'built.json').exists():
        raise RuntimeError('No successful map receipt. Inspect '+str(folder/'build.log'))
    if not (folder/'manifest.json').exists():
        dependencies={str(p.relative_to(registry.PROJECT)):registry.sha(p) for p in target.parent.parent.rglob('*.uasset')}
        registry.write(folder/'manifest.json',dict(alias=scene['alias'],revision=scene['revision'],map_path=scene['map_path'],
            map_sha256=registry.sha(target),supports=scene['supports'],basin=scene['basin'],loop=scene['loop'],
            spec=scene['spec'],dependencies=scene['asset_hashes']|dependencies))
    registry.publish(scene,folder)
    registry.verify(scene['alias'])
    progress(dict(phase='Reopening and checking light response'))
    validation.check(scene,folder)
    request=dict(id=job['id'],arguments=dict(environment=scene['alias'],config=settings(store.root)['survey']))
    manifest=survey.build(store,request,progress)
    store.save('maps',manifest)
    report=validation.report(scene,manifest)
    report.update(seconds=time.monotonic()-started,bytes=sum(p.stat().st_size for d in (target.parent.parent,folder,Path(manifest['path']),store.root/'clouds'/manifest['id']) for p in d.rglob('*') if p.is_file()))
    registry.write(folder/'validation.json',report)
    if not report['connected']:
        raise ValueError('Deck and service loop are disconnected. See '+str(folder/'validation.json'))
    proposal=store.enqueue('propose',map_id=manifest['id'],config=dict(seed=scene['spec']['seed'],candidates=30,count=5,duration_seconds=60,fps=10),constraints={})
    return dict(map_id=manifest['id'],proposal_job=proposal['id'],report=report,folder=str(folder))
