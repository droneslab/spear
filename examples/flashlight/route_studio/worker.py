# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import datetime
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import traceback
import uuid

import component_sequence_pipeline as pipeline
from route_studio.store import Store,now
from route_studio import runtime,route_video


def progress(store, job, value):
    store.update('jobs',job['id'],progress=value)
    dispatch_offline(store)


def dispatch_offline(store):
    if any(job['kind']=='propose' and job['status']=='running' for job in store.all('jobs')):
        return
    job=store.claim(offline=True)
    if job is None:return
    argv=[sys.executable,str(Path(__file__).with_name('cli.py')),'run-job','--root',str(store.root),'--job-id',job['id']]
    print(shlex.join(argv),flush=True)
    with (store.root/'logs'/(job['id']+'.log')).open('a') as log:
        child=subprocess.Popen(argv,stdout=log,stderr=subprocess.STDOUT,env=dict(os.environ,OPENBLAS_NUM_THREADS='2',OMP_NUM_THREADS='2',OPENCV_FOR_THREADS_NUM='2'))
    store.update('jobs',job['id'],pid=child.pid)


def preview_summary(jobid, result):
    return {key:value for key,value in result.items() if key not in ('frames','path')} | {'video_url':'/api/previews/'+jobid+'/video','metadata_url':'/api/previews/'+jobid+'/metadata'}


def execute(store, job, still_session=None):
    kind=job['kind'];args=job['arguments'];callback=lambda value:progress(store,job,value)
    store.update('jobs',job['id'],pid=os.getpid())
    try:
        if kind=='still':
            result=still_session.render(store,job,callback)
        elif kind=='indoor':
            from world_studio import promotion
            result=promotion.run(store,job,callback)
        elif kind=='world':
            from world_studio import pipeline as worlds
            result=worlds.build(store,job,callback)
        elif kind=='map':
            from route_studio import mapping,survey
            config=args.get('config',{})
            if 'max_fine_cells' in config:
                config['max_columns']=config.pop('max_fine_cells')
            identity=runtime.current_identity(args['environment'])
            candidates=[ m for m in store.all('maps') if m['environment']==args['environment']
                         and m['coverage'].get('queried_columns') and all(m[k]==v for k,v in identity.items()) ]
            cached=max(candidates,key=lambda m:m.get('created_at',''),default=None)
            if cached and not config.get('force'):
                manifest,_=mapping.load_map(cached['path'])
                directory=Path(cached['path'])
                cloud=store.root/'clouds'/cached['id']/'public'/'cloud.json'
                if not (directory/'network.npz').is_file() or not cloud.is_file() or not json.loads(cloud.read_text())['complete']:
                    raise ValueError('Incomplete survey files. Use Rebuild map to create a new revision.')
                manifest.update(path=str(directory),cloud_ready=True)
                callback({'stage':'cached','map_id':manifest['id']})
            else:
                from route_studio.ledger import settings
                args['config']=settings(store.root)['survey'] | config
                manifest=survey.build(store,job,callback)
            store.save('maps',manifest)
            result={'map_id':manifest['id']}
        elif kind=='propose':
            from route_studio.planner import propose_routes
            mapping=store.get('maps',args['map_id'])
            if not all(mapping[k]==v for k,v in runtime.current_identity(mapping['environment']).items()):
                raise ValueError('Map or rig changed. Rebuild the map before planning.')
            config=args.get('config',{}) | args.get('constraints',{})
            from route_studio import ledger
            paths=ledger.history(store,store.all('routes'))
            proposed=propose_routes(mapping['path'],config,callback)
            from route_studio import quality
            quality.score(store,mapping,proposed['routes'])
            result={'route_ids':[],'rejections':proposed.get('rejections',[])}
            result['duplicates']=[]
            for entry in proposed['routes']:
                doc=entry['route']
                match=paths.match(doc)
                if match:
                    result['duplicates'].append({'candidate_index':entry['candidate_index'],'matches':match})
                    result['rejections'].append({'candidate_index':entry['candidate_index'],'reason':'Repeated 3D path'})
                    continue
                rank=len(result['route_ids'])
                identifier='route-'+uuid.uuid4().hex[:12]
                paths.add(identifier,doc)
                folder=store.root/'routes'/identifier;folder.mkdir()
                path=folder/(doc['sha256']+'.json');pipeline.write_json(path,doc)
                points=[[sample['pose']['location'][key]/100 for key in ('x','y')] for sample in doc['samples']]
                row={'id':identifier,'map_id':mapping['id'],'environment':doc['environment'],'layer_id':doc['validation'].get('map_layer'),'state':'proposed','document_path':str(path),
                     'sha256':doc['sha256'],'version':1,'metrics':entry.get('metrics',{}),'score':entry['score'],
                     'score_components':entry.get('score_components',{}),'shortlisted':rank<int(config.get('count',5)),
                     'polyline':points[::max(1,len(points)//200)],'config':proposed.get('config',config),'validation':{},'approval':None,'preview':None,'created_utc':now()}
                row=json.loads(pipeline.parents.canonical_json(row));store.save('routes',row);result['route_ids'].append(identifier)
                if row['shortlisted']:store.enqueue('validate',route_id=identifier)
            result['seed']=proposed['config']['seed']
            result['settings']=proposed['config']
            pipeline.write_json(store.root/'jobs'/(job['id']+'.json'),result)
            if args.get('output_dir'):
                output=pipeline.local(args['output_dir']);output.mkdir(parents=True,exist_ok=True)
                pipeline.write_json(output/'studio-proposals.json',result)
        elif kind=='validate':
            row=store.get('routes',args['route_id'])
            result=runtime.validate(store,row,callback)
        elif kind=='preview':
            row=store.get('routes',args['route_id'])
            store.update('routes',row['id'],preview={'status':'running','job_id':job['id']})
            prepare=route_video.prepare if args.get('native_video') else runtime.preview
            result=prepare(store,row,job,callback)
            store.update('routes',row['id'],preview=preview_summary(job['id'],result))
        elif kind=='collect':
            row=store.get('routes',args['route_id']);runtime.valid_approval(store,row)
            import component_sequence_jobs as managed
            if args.get('route_sha256',row['sha256'])!=row['sha256']:
                raise ValueError('Route changed after batch selection')
            output=Path(args['output'])
            session='spear-components-'+hashlib.sha256(str(managed.job_directory(output)).encode()).hexdigest()[:12]
            store.update('jobs',job['id'],tmux_session=session)
            review={key:row.get(key) for key in ('id','sha256','map_id','approval','validation','visual_scout','document_path')}
            pipeline.write_json(managed.job_directory(output)/'route-studio-review.json',review)
            current=managed.status(output)
            abandoned = (current and current['status']=='queued' and not current.get('worker')
                         and (datetime.datetime.fromisoformat(now())-datetime.datetime.fromisoformat(current['updated_utc'])).total_seconds()>30)
            if abandoned or current is None or current.get('status') not in ('queued','initializing','collecting','draining','auditing','complete'):
                action='resume-components' if current or (output/'manifest.json').exists() else 'collect-components'
                from route_studio.ledger import settings
                reserve=int(settings(store.root)['collection']['minimum_free_gib']*2**30)
                argv=[str(pipeline.REPO/'tools/spear-run'),'sequence',action,'--route',row['document_path'],'--output-dir',str(output),'--detach','--profile','quality','--max-seconds','86400','--minimum-free-bytes',str(reserve)]
                if row['environment'].startswith(('ws_pool_','ws_indoor_')):
                    argv=[sys.executable,str(Path(__file__).resolve().parents[1]/'world_studio/managed.py'),
                          action.split('-')[0],'--route',row['document_path'],'--output',str(output),*argv[7:]]
                print(shlex.join(argv),flush=True);subprocess.run(argv,check=True)
            store.update('routes',row['id'],state='collecting')
            while True:
                current=managed.status(output)
                if current is None:raise RuntimeError('Managed collection state is missing')
                callback({'phase':current['status'],'managed':current})
                if current['status'] in ('complete','failed','interrupted','paused'):break
                time.sleep(5)
            if current['status']!='complete':
                store.update('routes',row['id'],state='approved')
                store.update('jobs',job['id'],status=current['status'],result={'output':str(output),'managed':current},error=current.get('error'))
                return
            store.update('routes',row['id'],state='complete',dataset_path=str(output))
            pipeline.write_json(output/'route-studio-review.json',review)
            result={'output':str(output),'managed':current}
        else:raise ValueError('Unknown Studio job kind')
        store.update('jobs',job['id'],status='complete',result=result,finished_utc=now())
    except route_video.Cancelled:
        if args.get('route_id'):
            store.update('routes',args['route_id'],preview=None)
        store.update('jobs',job['id'],status='cancelled',finished_utc=now())
    except BaseException as error:
        if isinstance(error,BlockingIOError):
            store.update('jobs',job['id'],status='queued',error=None)
            return
        if args.get('route_id'):
            row=store.get('routes',args['route_id'])
            if kind=='validate':store.update('routes',row['id'],validation={'passed':False,'error':str(error)},state='proposed')
            elif kind=='collect' and row.get('approval'):
                store.update('routes',row['id'],state='approved')
            elif kind=='preview':store.update('routes',row['id'],preview={'status':'failed','error':str(error)})
        store.update('jobs',job['id'],status='failed',error=str(error),finished_utc=now())
        print('Job failed '+job['id']+': '+str(error),flush=True)
        traceback.print_exc()


def serve_stills(store,job):
    # Reuse the editor briefly. Yield immediately when another native job is due.
    from route_studio.still import Session,IDLE_SECONDS
    session=Session()
    try:
        while job:
            execute(store,job,session)
            if store.get('jobs',job['id'])['status']!='complete':
                return
            deadline=time.monotonic()+IDLE_SECONDS
            job=None
            while time.monotonic()<deadline:
                candidates=[j for j in store.all('jobs') if j['status'] in ('pending','queued') and j['kind']!='propose']
                if any(j['kind']!='still' for j in candidates):
                    return
                if candidates:
                    job=store.claim(stills_only=True)
                    break
                time.sleep(1)
    finally:
        session.close()


def run(root):
    store=Store(root)
    with pipeline.lock(store.root/'worker.lock'):
        for job in store.all('jobs'):
            if job['status']!='running':continue
            pid=job.get('pid')
            # Only the offline planner can outlive the exclusive Studio worker.
            # A reused PID after reboot must not strand a job in "running".
            try:
                argv=(Path('/proc')/str(pid)/'cmdline').read_bytes().split(b'\0') if pid else []
                alive=job['kind']=='propose' and b'run-job' in argv and job['id'].encode() in argv
            except OSError:alive=False
            if not alive:
                if job['kind']=='collect':store.update('jobs',job['id'],status='queued')
                else:store.update('jobs',job['id'],status='interrupted',error='Worker stopped; retry this job')
        while True:
            dispatch_offline(store)
            # Reattach an already running managed capture before scheduling previews.
            import component_sequence_jobs as managed
            active=next((job for job in store.all('jobs') if job['kind']=='collect' and job['status']=='queued'
                         and (managed.status(job['arguments']['output']) or {}).get('status') in ('queued','initializing','collecting','draining','auditing','complete')),None)
            if active is not None:
                store.update('jobs',active['id'],status='running')
                execute(store,store.get('jobs',active['id']))
                continue
            if not runtime.busy():
                job=store.claim()
                if job is not None:
                    if job['kind']=='still':
                        serve_stills(store,job)
                    else:
                        execute(store,job)
                    continue
            time.sleep(1)
