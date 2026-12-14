# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import asyncio
import json
from pathlib import Path

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse,FileResponse,StreamingResponse,Response
from starlette.staticfiles import StaticFiles

from route_studio.store import Store
from route_studio import runtime,operations


def create_app(root):
    store=Store(root);app=FastAPI()
    @app.middleware('http')
    async def refresh_assets(request,call_next):
        response=await call_next(request)
        if not request.url.path.startswith('/api/'):
            response.headers['Cache-Control']='no-cache, must-revalidate'
        return response

    async def endpoint(request):
        path=request.url.path.rstrip('/');parts=path.split('/');method=request.method
        try:
            body=await request.json() if method=='POST' and request.headers.get('content-length','0')!='0' else {}
            if len(parts)==5 and parts[2]=='maps' and parts[4]=='still' and method=='POST':
                from route_studio import still
                mapping=store.get('maps',parts[3])
                return JSONResponse(await run_in_threadpool(still.request,store,mapping,body),status_code=202)
            if len(parts)==4 and parts[2]=='stills' and method=='GET' and parts[3].endswith('.png'):
                from route_studio import still
                job=store.get('jobs',parts[3][:-4])
                if job['kind']!='still' or job['status']!='complete':
                    raise ValueError('Render unavailable')
                return FileResponse(still.image_path(store,job),media_type='image/png')
            if parts[2]=='worlds':
                from world_studio import generator,pipeline as worlds,registry
                if parts[3:4]==['drafts']:
                    from world_studio import drafts
                    if method=='POST' and request.headers.get('origin')!=str(request.base_url).rstrip('/'):
                        raise ValueError('Use the Studio viewer for draft changes')
                    data=await run_in_threadpool(drafts.dispatch,store,path,method,body)
                    return data if isinstance(data,FileResponse) else JSONResponse(data)
                if path=='/api/worlds' and method=='GET':
                    return JSONResponse(dict(preset=generator.DEFAULT,entries=registry.entries()))
                if path=='/api/worlds/plan' and method=='POST':
                    return JSONResponse(await run_in_threadpool(worlds.plan,body))
                if path=='/api/worlds/generate' and method=='POST':
                    return JSONResponse(await run_in_threadpool(worlds.enqueue,store,body),status_code=202)
                if len(parts)==4 and method=='GET':
                    folder=Path(registry.entries()[parts[3]]['world_manifest']).parent
                    return JSONResponse({ f.stem:json.loads(f.read_text()) for f in
                        [folder/(k+'.json') for k in ('manifest','validation','lighting','light-check')] if f.is_file() })
                if len(parts)==5 and method=='GET':
                    folder=Path(registry.entries()[parts[3]]['world_manifest']).parent/'previews'
                    file=(folder/parts[4]).resolve()
                    if file.parent!=folder or file.suffix!='.jpg' or not file.is_file():
                        raise ValueError('Unknown preview')
                    return FileResponse(file,media_type='image/jpeg')
            if path=='/api/decisions' and method=='GET':
                return JSONResponse(store.decisions(),headers={'Cache-Control':'no-store'})
            if path=='/api/paths' and method=='GET':
                from route_studio import ledger
                return JSONResponse(await run_in_threadpool(ledger.catalog,store),headers={'Cache-Control':'no-store'})
            if path=='/api/health':
                import fcntl
                with (store.root/'worker.lock').open('a') as lock:
                    try:
                        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        live=False
                    except BlockingIOError:
                        live=True
                return JSONResponse(dict(worker=live,simulator_busy=runtime.busy(),root=str(store.root)))
            if path=='/api/state':
                with store.connect() as db:
                    version=db.execute('SELECT max(id) FROM events').fetchone()[0]
                tag=f'"studio-v1-{version}"'
                if request.headers.get('if-none-match')==tag:
                    return Response(status_code=304)
                return JSONResponse(dict(store.state(),environments=operations.environments()),headers={'ETag':tag,'Cache-Control':'no-cache'})
            if path=='/api/decisions.csv':
                import csv,io
                stream=io.StringIO()
                writer=csv.DictWriter(stream,fieldnames=['id','route_id','environment','version','map_id','route_sha256','decision','decided_utc','note'],extrasaction='ignore')
                writer.writeheader()
                for row in store.decisions():
                    if row.get('note','').startswith(('=','+','-','@')):
                        row['note']="'"+row['note']
                    writer.writerow(row)
                return Response(stream.getvalue(),media_type='text/csv')
            if path=='/api/gpu':
                return JSONResponse(await run_in_threadpool(operations.gpu))
            if parts[2]=='sequences' and method=='GET':
                from route_studio import library
                entries=library.catalog(store)
                if len(parts)==3:
                    return JSONResponse(entries)
                entry=next((item for item in entries if item['id']==parts[3]),None)
                if not entry:
                    raise ValueError('Unknown sequence')
                if len(parts)==4:
                    return JSONResponse(await run_in_threadpool(library.detail,entry))
                if len(parts)==5 and parts[4]=='trajectory.csv':
                    import csv,io
                    seq=await run_in_threadpool(library.load,entry)
                    data=io.StringIO()
                    writer=csv.writer(data)
                    writer.writerow(['index','timestamp_ns','x_m','y_m','z_m','pitch_deg','yaw_deg','roll_deg'])
                    for frame in seq.frames:
                        pose=frame['pose']
                        writer.writerow([frame['index'],frame['timestamp_ns'],*[pose['location'][k]/100 for k in 'xyz'],
                                         *[pose['rotation'][k] for k in ('pitch','yaw','roll')]])
                    return Response(data.getvalue(),media_type='text/csv')
                if len(parts)==6 and parts[4]=='statistics':
                    return JSONResponse(await run_in_threadpool(library.statistics,entry,int(parts[5]),request.query_params))
                if len(parts)==6 and parts[4]=='frames':
                    data=await run_in_threadpool(library.frame,entry,int(parts[5]),request.query_params)
                    return Response(data,media_type='image/png' if request.query_params.get('native')=='1' else 'image/jpeg',headers={'Cache-Control':'private, no-cache'})
            if len(parts)==5 and parts[2]=='clouds' and method=='GET':
                mapping=store.get('maps',parts[3])
                folder=store.root/'clouds'/mapping['id']/'public'
                name=parts[4]
                if name=='cloud.json' and request.query_params.get('packed')=='1' and 'gzip' in request.headers.get('accept-encoding','') and (folder/'stream.json').is_file():
                    name='stream.json'
                if name not in ('cloud.json','stream.json','headings.json','floors.json') and not name.endswith(('.bin','.gz')):
                    raise ValueError('Unknown cloud resource')
                file=(folder/name).resolve()
                if file.parent!=folder or not file.is_file():
                    return JSONResponse({'error':'No point cloud for this map revision'},status_code=404)
                if name.endswith('.gz'):
                    return FileResponse(file,media_type='application/octet-stream',headers={
                        'Content-Encoding':'gzip','Cache-Control':'private, max-age=31536000, immutable'})
                return FileResponse(file,headers={'Cache-Control':'no-cache'})
            if path=='/api/maps' and method=='GET':return JSONResponse(store.all('maps'))
            if len(parts)==5 and parts[2]=='maps' and parts[4]=='build' and method=='POST':
                import clid_sim_dataset as dataset
                environment='shopping_mall_scene' if parts[3]=='mall' else parts[3]
                dataset.EnvironmentSpec.from_id(environment)
                if not any(r['id']==environment and r['available'] for r in operations.environments()):
                    raise ValueError('Source map is missing for '+environment)
                if set(body.get('config',{}))-{'force','resolution_m','deadline_seconds','max_columns'}:
                    raise ValueError('Unknown build options')
                return JSONResponse(store.enqueue('map',environment=environment,config=body.get('config',{})),status_code=202)
            if len(parts)>=4 and parts[2]=='maps' and method=='GET':
                mapping=store.get('maps',parts[3])
                if len(parts)==4:return JSONResponse(await run_in_threadpool(operations.map_summary,store,mapping))
                if len(parts)==7 and parts[4]=='tiles':
                    layer=next(x for x in mapping['layers'] if str(x['id'])==parts[5]);kind=parts[6].removesuffix('.png')
                    if kind in ('overview-elevation','overview-clearance'):
                        from route_studio.mapping import overview_metric
                        data=await run_in_threadpool(overview_metric,mapping['path'],kind.split('-')[1])
                        return Response(data,media_type='image/png')
                    if kind not in ('occupancy','elevation','clearance','overview'):raise ValueError('Unknown map layer')
                    name=layer.get('files',{}).get(kind)
                    if not name:raise ValueError('Layer image unavailable')
                    file=(Path(mapping['path'])/name).resolve()
                    if not file.is_relative_to(Path(mapping['path']).resolve()):raise ValueError('Invalid tile path')
                    return FileResponse(file,media_type='image/png')
            if path=='/api/routes' and method=='GET':return JSONResponse(store.all('routes'))
            if path=='/api/routes/propose' and method=='POST':
                store.get('maps',body['map_id']);config=body.get('config',{})
                for src,dst in (('candidate_count','candidates'),('shortlist_count','count'),('sample_rate_hz','fps')):
                    if src in config:config[dst]=config.pop(src)
                return JSONResponse(store.enqueue('propose',map_id=body['map_id'],config=config,constraints=body.get('constraints',{})),status_code=202)
            if len(parts)>=4 and parts[2]=='routes':
                row=store.get('routes',parts[3])
                if len(parts)==4 and method=='GET':return JSONResponse(row|{'document':runtime.document(store,row)})
                if len(parts)==6 and parts[4]=='scout' and method=='GET':
                    index=int(parts[5])
                    sample=next(v for v in row['visual_scout']['samples'] if v['sample']==index)
                    file=Path(sample['preview_path']).resolve()
                    if not file.is_relative_to(store.root/'validations') or not file.is_file():
                        raise ValueError('Scout unavailable')
                    return FileResponse(file,media_type='image/jpeg')
                if len(parts)==5 and method=='POST':
                    action=parts[4]
                    if action=='validate' and row['state'] in ('queued','collecting','complete','rejected'):
                        raise ValueError('This route is already reserved, collected or rejected')
                    if action=='validate':return JSONResponse(store.enqueue('validate',route_id=row['id']),status_code=202)
                    if action=='preview':
                        if body.get('native_video'):
                            if not row.get('validation',{}).get('passed') or row['validation'].get('route_sha256')!=row['sha256']:
                                raise ValueError('Validate this route first')
                            return JSONResponse(store.enqueue('preview',route_id=row['id'],native_video=True,
                                route_sha256=row['sha256'],light_percent=50),status_code=202)
                        dependencies=[]
                        if row.get('validation',{}).get('route_sha256')!=row['sha256']:
                            dependencies=[store.enqueue('validate',route_id=row['id'])['id']]
                        job=store.enqueue('preview',route_id=row['id'],light_percent=float(body.get('light_percent',50)),depends_on=dependencies)
                        store.update('routes',row['id'],preview={'status':'queued','job_id':job['id']})
                        return JSONResponse(job,status_code=202)
                    if action=='reconsider':
                        if row['state']!='rejected':
                            raise ValueError('Only rejected routes can be reconsidered')
                        state='validated' if row.get('validation',{}).get('passed') else 'proposed'
                        return JSONResponse(store.update('routes',row['id'],state=state,decision_id=None,approval=None))
                    if action=='approve':
                        doc=runtime.document(store,row);validation=row.get('validation',{})
                        if (validation.get('passed') is not True or validation.get('native') is not True or validation.get('map_id')!=row['map_id']
                            or validation.get('route_sha256')!=doc['sha256'] or validation.get('identity')!=runtime.survey_identity(store,row,doc)):
                            raise ValueError('Native validation must pass before approval')
                    if action in ('approve','reject'):
                        if body.get('route_sha256',row['sha256'])!=row['sha256']:
                            raise ValueError('Route version changed. Refresh before deciding.')
                        return JSONResponse(store.decide(row,action,body.get('note','')))
            if path=='/api/queue' and method=='GET':
                return JSONResponse(store.all('jobs'))
            if path=='/api/batches' and method=='POST':
                return JSONResponse(await run_in_threadpool(store.start_batch,body.get('route_ids')),status_code=202)
            if len(parts)==5 and parts[2]=='jobs' and method=='GET' and parts[4]=='reference':
                job=store.get('jobs',parts[3])
                if job['kind']!='collect':
                    raise ValueError('No collection preview')
                folder=Path(job['arguments']['output']+'.job')
                preview=json.loads((folder/'preview.json').read_text())
                image=(folder/preview['assets']['left-reference']).resolve()
                if image.parent!=folder or not image.is_file():
                    raise ValueError('No reference yet')
                return FileResponse(image,media_type='image/jpeg')
            if len(parts)==5 and parts[2]=='jobs' and method=='GET' and parts[4]=='log':
                job=store.get('jobs',parts[3])
                files=[]
                if job['kind']=='collect':
                    folder=Path(job['arguments']['output']+'.job')
                    files=[folder/name for name in ('worker.log','0-collect.log','0-audit.log')]
                elif job['kind']=='indoor':
                    from world_studio import registry
                    folder=registry.ROOT/'worlds'/job['arguments']['environment']
                    files=[folder/'build.log',folder/'build-error.txt',*(store.root/'runs'/job['id']).glob('*/scan.log')]
                elif job['kind']=='world':
                    from world_studio import registry
                    args=job['arguments']
                    folder=registry.ROOT/'worlds'/f"pool_{args['spec']['seed']:04d}"/args['environment'].split('_')[-1]
                    files=[folder/'build.log',folder/'build-error.txt',*(store.root/'runs'/job['id']).glob('*/scan.log')]
                elif job['kind']=='propose':
                    files=[store.root/'logs'/(job['id']+'.log')]
                logs=[]
                for file in files:
                    if file.is_file():
                        with file.open('rb') as stream:
                            stream.seek(max(0,file.stat().st_size-16384))
                            logs.append({'path':str(file),'tail':stream.read().decode(errors='replace')})
                return JSONResponse({'job':job,'logs':logs})
            if len(parts)==5 and parts[2]=='jobs' and method=='POST':
                job=store.get('jobs',parts[3]);action=parts[4]
                if action in ('earlier','later','stop-remaining'):
                    return JSONResponse(store.batch_edit(job['id'],action))
                if action=='cancel':
                    if job['status']=='running' and job['kind']=='preview' and job['arguments'].get('native_video'):
                        return JSONResponse(store.update('jobs',job['id'],stop_requested=True))
                    return JSONResponse(store.cancel(job['id']))
                if action=='pause':
                    if job['kind']!='collect':raise ValueError('Pause applies to collection jobs')
                    if job['status']!='running':raise ValueError('Collection is no longer active')
                    import component_sequence_jobs as managed
                    after=body.get('after',body.get('boundary','sequence'))
                    if after=='sequence' and job['arguments'].get('batch_id'):
                        return JSONResponse(store.pause_next(job['id']))
                    result=managed.pause(job['arguments']['output'],after)
                    store.update('jobs',job['id'],pause_requested=after)
                    return JSONResponse(result)
                if action=='resume':
                    if job['status'] not in ('failed','interrupted','paused'):raise ValueError('Job is not paused or interrupted')
                    if job['kind']=='collect':runtime.valid_approval(store,store.get('routes',job['arguments']['route_id']))
                    return JSONResponse(store.update('jobs',job['id'],status='queued',error=None,pause_requested=None,stop_requested=False))
            if len(parts)==5 and parts[2]=='previews' and method=='GET':
                job=store.get('jobs',parts[3]);result=job.get('result',{})
                if job['kind']!='preview' or job['status']!='complete':raise ValueError('Preview is not complete')
                if parts[4]=='video':return FileResponse(result['path'],media_type='video/mp4')
                if parts[4]=='metadata':return JSONResponse(result)
            return JSONResponse({'error':'Unknown Studio endpoint'},status_code=404)
        except (ValueError,KeyError,StopIteration,OSError,TypeError,IndexError) as error:
            return JSONResponse({'error':str(error)},status_code=409)

    async def events(request):
        async def stream():
            last=0
            while not await request.is_disconnected():
                with store.connect() as db:
                    rows=db.execute('SELECT id FROM events WHERE id>? ORDER BY id DESC LIMIT 1',(last,)).fetchall()
                if rows:
                    last=rows[-1][0];yield 'data: '+json.dumps({'version':last})+'\n\n'
                else:yield ': keepalive\n\n'
                await asyncio.sleep(2)
        return StreamingResponse(stream(),media_type='text/event-stream')
    app.router.add_route('/api/events',events,methods=['GET'])
    app.router.add_route('/api/{path:path}',endpoint,methods=['GET','POST'])
    app.mount('/',StaticFiles(directory=Path(__file__).with_name('web'),html=True),name='web')
    return app
