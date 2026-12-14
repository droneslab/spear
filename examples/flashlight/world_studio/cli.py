# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""CLI for deterministic pool layout previews and managed UE builds."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from route_studio.store import Store
from world_studio import generator, pipeline, registry


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command')
    parser.add_argument('identifier',nargs='?')
    parser.add_argument('--type',default='abandoned_pool')
    parser.add_argument('--seed',type=int)
    for key in generator.STREAMS:
        parser.add_argument('--'+key+'-seed',type=int)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--size')
    parser.add_argument('--floors',type=int)
    parser.add_argument('--condition')
    parser.add_argument('--clutter')
    parser.add_argument('--lux',type=float)
    args=parser.parse_args()
    if args.command=='configure':
        from world_studio.drafts import configure
        return configure()
    if args.command=='presets':
        return generator.DEFAULT
    if args.command=='list':
        return registry.entries()
    if args.command in ('status','resume'):
        kinds=('world','indoor')
        store=Store()
        if args.command=='status':
            return [ j for j in store.all('jobs') if j['kind'] in kinds ]
        job=store.get('jobs',args.identifier)
        if job['kind'] not in kinds or job['status'] not in ('failed','interrupted'):
            raise ValueError('Expected a failed or interrupted world job')
        return store.update('jobs',job['id'],status='queued',error=None)
    if args.command in ('regenerate','inspect'):
        found=[r for key,r in registry.entries().items() if key==args.identifier or key.startswith('ws_'+str(args.identifier)+'_')]
        if len(found)!=1:
            raise ValueError('Choose a unique revision alias from spear world list')
        record=json.loads(Path(found[0]['world_manifest']).read_text())
        if args.command=='inspect':
            return record
        if record['alias'].startswith('ws_indoor_'):
            raise ValueError('Duplicate an indoor world from Worlds to create an editable draft')
        spec=record['spec']
    elif args.command in ('plan','generate'):
        spec=json.loads(args.config.read_text()) if args.config else dict(family=args.type)
    else:
        raise ValueError('Use presets, plan, generate, list, status, inspect, regenerate or resume')
    if args.seed is not None:
        spec['seed']=args.seed
    for key in generator.STREAMS:
        value=getattr(args,key+'_seed')
        if value is not None:
            spec.setdefault('seeds',{})[key]=value
    if args.size:
        w,h=map(float,args.size.lower().split('x'))
        spec.setdefault('building',{}).update(width_m=w,length_m=h)
    if args.floors is not None:
        spec.setdefault('building',{})['floors']=args.floors
    if args.clutter:
        spec.setdefault('appearance',{})['clutter']=args.clutter
    if args.condition:
        spec.setdefault('appearance',{})['condition']=args.condition
    if args.lux is not None:
        spec.setdefault('lighting',{})['ambient_target_lux']=args.lux
    if args.command=='plan':
        scene=pipeline.plan(spec)
        return dict(alias=scene['alias'],objects=len(scene['objects']),rooms=scene['rooms'],loop=scene['loop'],spec=scene['spec'],lighting=scene['lighting_report'])
    return pipeline.enqueue(Store(),spec)


if __name__=='__main__':
    try:
        print(json.dumps(main(),indent=2))
    except (OSError,ValueError,TypeError) as error:
        sys.exit(str(error))
