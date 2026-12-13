# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import asyncio
import hashlib
import json
from pathlib import Path
import uuid

from fastapi import FastAPI
from starlette.responses import JSONResponse,FileResponse,StreamingResponse
from starlette.staticfiles import StaticFiles

from route_studio.store import Store,now
from route_studio import runtime


def create_app(root):
    store=Store(root);app=FastAPI()
    async def endpoint(request):
        path=request.url.path.rstrip('/');parts=path.split('/');method=request.method
        try:
            body=await request.json() if method=='POST' and request.headers.get('content-length','0')!='0' else {}
            if path=='/api/state':return JSONResponse(store.state())
            if path=='/api/maps' and method=='GET':return JSONResponse(store.all('maps'))
            if len(parts)==5 and parts[2]=='maps' and parts[4]=='build' and method=='POST':
                import clid_sim_dataset as dataset
                environment='shopping_mall_scene' if parts[3]=='mall' else parts[3]
                dataset.EnvironmentSpec.from_id(environment)
                return JSONResponse(store.enqueue('map',environment=environment,config=body.get('config',{})),status_code=202)
            if len(parts)>=4 and parts[2]=='maps' and method=='GET':
                mapping=store.get('maps',parts[3])
                if len(parts)==4:return JSONResponse(mapping)
                if len(parts)==7 and parts[4]=='tiles':
                    layer=next(x for x in mapping['layers'] if str(x['id'])==parts[5]);kind=parts[6].removesuffix('.png')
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
                if len(parts)==5 and method=='POST':
                    action=parts[4]
                    if action=='validate':return JSONResponse(store.enqueue('validate',route_id=row['id']),status_code=202)
                    if action=='preview':
                        dependencies=[]
                        if row.get('validation',{}).get('route_sha256')!=row['sha256']:
                            dependencies=[store.enqueue('validate',route_id=row['id'])['id']]
                        job=store.enqueue('preview',route_id=row['id'],light_percent=float(body.get('light_percent',50)),depends_on=dependencies)
                        store.update('routes',row['id'],preview={'status':'queued','job_id':job['id']})
                        return JSONResponse(job,status_code=202)
                    if action=='approve':
                        doc=runtime.document(store,row);validation=row.get('validation',{})
                        if (validation.get('passed') is not True or validation.get('native') is not True or validation.get('map_id')!=row['map_id']
                            or validation.get('route_sha256')!=doc['sha256'] or validation.get('identity')!=runtime.current_identity(doc['environment'])):
                            raise ValueError('Native validation must pass before approval')
                        return JSONResponse(store.update('routes',row['id'],state='approved',approval={'route_sha256':doc['sha256'],'map_id':row['map_id'],'approved_utc':now(),'actor':'explicit local user action'}))
                    if action=='reject':
                        if any(j['kind']=='collect' and j['arguments'].get('route_id')==row['id'] and j['status']=='running' for j in store.all('jobs')):
                            raise ValueError('Pause an active collection before rejecting its route')
                        for job in store.all('jobs'):
                            if job['kind']=='collect' and job['arguments'].get('route_id')==row['id'] and job['status']=='queued':store.update('jobs',job['id'],status='cancelled')
                        return JSONResponse(store.update('routes',row['id'],state='rejected',approval=None))
            if path=='/api/queue':
                if method=='GET':return JSONResponse(store.all('jobs'))
                result=[];routes=[]
                for identifier in dict.fromkeys(body.get('route_ids',[])):
                    row=store.get('routes',identifier);runtime.valid_approval(store,row)
                    if any(j['kind']=='collect' and j['arguments'].get('route_id')==identifier and j['status'] in ('queued','running','complete') for j in store.all('jobs')) and not body.get('repeat',False):
                        raise ValueError('Route is already queued or collected')
                    routes.append(row)
                for row in routes:
                    identifier=row['id']
                    output='/mnt/share/local/eph/clid-sim-dataset/sequences/studio-'+identifier+'-'+uuid.uuid4().hex[:6]
                    result.append(store.enqueue('collect',route_id=identifier,output=output))
                    store.update('routes',identifier,state='queued')
                return JSONResponse(result,status_code=202)
            if len(parts)==5 and parts[2]=='jobs' and method=='GET' and parts[4]=='log':
                job=store.get('jobs',parts[3])
                files=[]
                if job['kind']=='collect':
                    folder=Path(job['arguments']['output']+'.job')
                    files=[folder/name for name in ('worker.log','0-collect.log','0-audit.log')]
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
                if action=='cancel':
                    if job['status']!='queued':raise ValueError('Only pending jobs can be cancelled')
                    result=store.update('jobs',job['id'],status='cancelled')
                    if job['kind']=='collect':store.update('routes',job['arguments']['route_id'],state='approved')
                    return JSONResponse(result)
                if action=='pause':
                    if job['kind']!='collect':raise ValueError('Pause applies to collection jobs')
                    import component_sequence_jobs as managed
                    return JSONResponse(managed.pause(job['arguments']['output'],body.get('after',body.get('boundary','sequence'))))
                if action=='resume':
                    if job['status'] not in ('failed','interrupted','paused'):raise ValueError('Job is not paused or interrupted')
                    if job['kind']=='collect':runtime.valid_approval(store,store.get('routes',job['arguments']['route_id']))
                    return JSONResponse(store.update('jobs',job['id'],status='queued',error=None))
            if len(parts)==5 and parts[2]=='previews' and method=='GET':
                job=store.get('jobs',parts[3]);result=job.get('result',{})
                if job['kind']!='preview' or job['status']!='complete':raise ValueError('Preview is not complete')
                if parts[4]=='video':return FileResponse(result['path'],media_type='video/mp4')
                if parts[4]=='metadata':return JSONResponse(result)
            return JSONResponse({'error':'Unknown Studio endpoint'},status_code=404)
        except (ValueError,KeyError,StopIteration,OSError) as error:
            return JSONResponse({'error':str(error)},status_code=409)

    async def events(request):
        async def stream():
            last=0
            while not await request.is_disconnected():
                with store.connect() as db:
                    rows=db.execute('SELECT id,payload FROM events WHERE id>? ORDER BY id LIMIT 100',(last,)).fetchall()
                if rows:
                    last=rows[-1][0];yield 'data: '+json.dumps({'version':last})+'\n\n'
                else:yield ': keepalive\n\n'
                await asyncio.sleep(2)
        return StreamingResponse(stream(),media_type='text/event-stream')
    app.router.add_route('/api/events',events,methods=['GET'])
    app.router.add_route('/api/{path:path}',endpoint,methods=['GET','POST'])
    app.mount('/',StaticFiles(directory=Path(__file__).with_name('web'),html=True),name='web')
    return app
