# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Private designs. Only explicit approval can schedule a survey."""
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import urllib.request
import urllib.error
import threading
import sys

from world_studio import indoor, registry, generator, pipeline
from world_studio.kit import ASSETS
from route_studio.store import now

KEY=Path.home()/'.config/spear/openai.key'
MODELS=['gpt-6.2-sol','gpt-5.4-mini']
LOCK=threading.Lock()
API_LOCK=threading.Lock()


def configure():
    if not sys.stdin.isatty():raise ValueError("Run configure in an interactive SSH terminal")
    key=getpass.getpass('OpenAI API key (hidden): ').strip()
    if not key.startswith('sk-') or not key.isascii() or any(c.isspace() for c in key):
        raise ValueError('Expected an OpenAI secret key')
    KEY.parent.mkdir(mode=0o700,exist_ok=True,parents=True)
    temp=KEY.with_suffix('.'+secrets.token_hex(6))
    with os.fdopen(os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:
        stream.write(key)
    temp.replace(KEY)
    return dict(configured=True,path=str(KEY))


def settings(model=None):
    path=registry.ROOT/'model.json'
    if model is not None:
        if model not in MODELS:raise ValueError('Unsupported model')
        with LOCK:registry.write(path,dict(model=model))
    return dict(model=json.loads(path.read_text())['model'] if path.exists() else MODELS[0],
                models=MODELS,configured=KEY.is_file())


def request(payload=None):
    if not KEY.is_file():raise ValueError('Configure your API key over SSH in Settings first.')
    if KEY.stat().st_mode & 0o077:raise ValueError('Restrict the API key file to mode 600')
    if not API_LOCK.acquire(False):raise ValueError('A generation request is already running')
    try:
        endpoint='responses' if payload else 'models/'+settings()['model']
        req=urllib.request.Request('https://api.openai.com/v1/'+endpoint,
            data=json.dumps(payload).encode() if payload else None,
            headers={'Content-Type':'application/json','Authorization':'Bearer '+KEY.read_text().strip()})
        with urllib.request.urlopen(req,timeout=100) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        raise ValueError(f'OpenAI HTTP {e.code}. Check model access, quota and key.') from None
    except OSError:
        raise ValueError('OpenAI connection failed or timed out') from None
    finally:API_LOCK.release()


def interpret(prompt,previous):
    if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=4000:raise ValueError('Enter up to 4000 characters')
    model=settings()['model']
    result=request(dict(model=model,store=False,max_output_tokens=5500,
        instructions="""Design one furnished, single-storey indoor building. Output the entire brief. For edits preserve untouched
rooms, names, dimensions, order, seed and props. Units metres. Width 12–100 length 12–80, corridor 2–8 leaving 4m per wing.
One east-west corridor. List rooms west to east per side (north or south), max 24, min frontage 4m per room.
weight 0.1–100 divides remaining frontage proportionally. connects lists requested direct doors to immediate neighbours on
same side only. All rooms already have corridor doors. Room height 2.7–12 (racks need 5, shutters 4.5).
floor oak/wood/plaster/metal. props is a furnishing palette repeated to fill space. Repeat shutter per loading bay.
Only use these props: """+', '.join(indoor.KIT)+""". Lux 1–150 default 10, damage and clutter 0–1. Seed 42 by default.
Put unsupported requests and substitutions in warnings. Never include executable code.""",
        input=json.dumps(dict(previous=previous,instruction=prompt)),
        text=dict(format=dict(type='json_schema',name='building',strict=True,schema=indoor.Brief.model_json_schema()))))
    if result.get('status')!='completed':raise ValueError('Incomplete model response. Try a shorter brief.')
    for item in result['output']:
        for field in item.get('content',[]):
            if field.get('type')=='output_text':
                return indoor.Brief.model_validate_json(field['text']),dict(model=model,usage=result.get('usage'))
    raise ValueError('No usable building brief returned')


def folder(identifier):
    if not re.fullmatch('[a-f0-9]{16}',identifier):raise ValueError('Invalid draft ID')
    return registry.ROOT/'projects'/identifier


def published_pools():
    return {alias.split('_')[-1]:item for alias,item in registry.entries().items()
            if alias.startswith('ws_pool_')}


def get(identifier):
    path=folder(identifier)/'draft.json'
    if path.exists():
        return json.loads(path.read_text())
    item=published_pools()[identifier]
    base=Path(item['world_manifest']).parent
    return dict(id=identifier,project=identifier,parent=None,alias=item['alias'],
                name=item['display_name'].split(' · ')[0],created='',metadata={},
                prompt='Published pool',scene=json.loads((base/'geometry.json').read_text()))


def listing(store=None):
    rows=[json.loads(p.read_text()) for p in (registry.ROOT/'projects').glob('*/summary.json')]
    # CLI pools have no draft folder. Keep the original library card even
    # when a duplicate references its package, without adding a second
    # card for a pool published through the indoor editor.
    legacy={job['arguments']['environment'] for job in store.all('jobs')
            if job['kind']=='world' and job['status']=='complete'} if store else set()
    for identifier,item in published_pools().items():
        if item['alias'] in legacy or not any(row['alias']==item['alias'] for row in rows):
            rows.append(dict(id=identifier,project=identifier,parent=None,created='',alias=item['alias'],
                             name=item['display_name'].split(' · ')[0]))
    rows.sort(key=lambda r:r['created'],reverse=True)
    projects={}
    for row in rows:
        key=row['project']
        if key not in projects:
            path=folder(key)/'library.json'
            projects[key]=json.loads(path.read_text()) if path.exists() else {}
        row.update(projects[key])
        data=get(row['id'])
        scene=data['scene']
        row.update(prompt=data['prompt'],rooms=list(scene['rooms']),objects=len(scene.get('props',scene['objects'])),
                   area=scene.get('area'),spec=scene['spec'])
    return rows


def save_pool(spec,parent=None):
    scene=pipeline.plan(spec)
    identifier=secrets.token_hex(8)
    summary=dict(id=identifier,project=parent['project'] if parent else identifier,
                 parent=parent['id'] if parent else None,created=now(),alias=scene['alias'],
                 name=scene['name'].split(' · ')[0])
    data=dict(**summary,scene=scene,prompt='Pool design',metadata={})
    registry.write(folder(identifier)/'draft.json',data)
    registry.write(folder(identifier)/'summary.json',summary)
    return data


def save(brief,prompt,parent=None,metadata=None,seeds=None):
    if seeds is None and parent:
        seeds=parent['scene'].get('seeds',{})
    if not seeds:seeds={k:brief.seed for k in ('lighting','materials','clutter')}
    scene=indoor.compile_scene(brief,seeds)
    scene['library']={k:'/Game/SPEAR/MaterialLibrary/PolyHaven/Materials/MI_PH_'+v for k,v in
        (pipeline.LIBRARY|dict(oak='WoodFloor_Floors',fabric='RoughLinen_Fabric')).items()}
    scene['asset_hashes']={str(p.relative_to(registry.PROJECT)):registry.sha(p)
                           for p in (registry.PROJECT/'SPEAR/MaterialLibrary/PolyHaven').rglob('*.uasset')}
    scene['kit']={p.name:registry.sha(p) for p in ASSETS.iterdir() if p.is_file()}
    scene['version']=registry.sha(generator.HERE/'build_indoor.py')
    revision=generator.digest(scene)[:16]
    identifier=secrets.token_hex(8)
    scene.update(alias='ws_indoor_'+revision,name=brief.name+' · '+revision[:6],revision=revision)
    scene['map_path']='/Game/SPEAR/Scenes/Generated/'+scene['alias']+'/Maps/'+scene['alias']
    summary=dict(id=identifier,project=parent['project'] if parent else identifier,parent=parent['id'] if parent else None,
                 name=brief.name,created=now(),alias=scene['alias'])
    data=dict(**summary,scene=scene,prompt=prompt,metadata=metadata or {})
    json.dumps(data,allow_nan=False)
    registry.write(folder(identifier)/'draft.json',data)
    registry.write(folder(identifier)/'summary.json',summary)
    return data


def submit(store,draft,action,views):
    if action=='preview':
        if not 1<=len(views)<=8:raise ValueError('Choose 1–8 viewpoints')
        for pose in views:
            if len(pose)!=5 or not all(isinstance(x,(int,float)) and abs(x)<=360 for x in pose):
                raise ValueError('Invalid pose')
    else:views=[]
    args=dict(environment=draft['alias'],draft=draft['id'],action=action,views=views)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for payload, in db.execute('SELECT payload FROM jobs'):
            j=json.loads(payload)
            a=j['arguments']
            if j['kind']=='indoor' and a==args and j['status']!='cancelled':
                return j
        job=store._job('indoor',args)
        if action=='preview':job['priority']=10
        if action=='approve':
            registry.write(folder(draft['id'])/('approval-'+job['id']+'.json'),dict(**args,time=now()))
        return store._save(db,'jobs',job)


def dispatch(store,path,method,body):
    from starlette.responses import FileResponse
    action=path.split('/')[-1]
    if method=='GET':
        if action=='drafts':return dict(rows=listing(store),settings=settings())
        if len(path.split('/'))==6:
            job=store.get('jobs',path.split('/')[-2])
            if job['arguments'].get('action')!='preview' or not re.fullmatch('v[0-7]-(0|10|50|100).jpg',action):
                raise ValueError('Invalid preview')
            return FileResponse(folder(job['arguments']['draft'])/job['id']/'previews'/action)
        return get(action)
    if action=='model':return settings(body['model'])
    if action=='test':return dict(model=request()['id'])
    current=get(body['id']) if body.get('id') else None
    if action=='pool':
        return save_pool(body['spec'],current)
    if action=='library' and current:
        path=folder(current['project'])/'library.json'
        with LOCK:
            values=json.loads(path.read_text()) if path.exists() else {}
            if 'label' in body:
                label=body['label'].strip()
                if not 1<=len(label)<=80:raise ValueError('Use a name of 1–80 characters')
                values['label']=label
            if 'archived' in body:values['archived']=bool(body['archived'])
            registry.write(path,values)
        return values
    if action=='prompt':
        brief,info=interpret(body['prompt'],current['scene']['spec'] if current else None)
        return save(brief,body['prompt'],current,info)
    if not current:raise ValueError('Select a draft')
    if action in ('preview','approve'):return submit(store,current,action,body.get('views',[]))
    if action=='duplicate':
        duplicate=dict(current,id=secrets.token_hex(8),parent=None,created=now(),prompt='Duplicate')
        duplicate['project']=duplicate['id']
        root=folder(duplicate['id'])
        registry.write(root/'draft.json',duplicate)
        registry.write(root/'summary.json',{k:duplicate[k] for k in ('id','project','parent','created','name','alias')})
        return duplicate
    if action=='discard':
        if any(j['arguments'].get('draft')==current['id'] and j['status']!='cancelled' for j in store.all('jobs')):
            raise ValueError('Approved revisions are retained')
        (folder(current['id'])/'summary.json').rename(folder(current['id'])/'archived.json')
        return dict(archived=True)
    if action=='edit':
        brief=indoor.Brief.model_validate(body['spec'])
        return save(brief,'Parameter edit',current,seeds=body.get('seeds'))
    raise ValueError('Unknown draft action')
