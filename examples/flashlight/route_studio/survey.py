# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Full static collision survey for any registered local SPEAR map."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import time

import numpy as np
from scipy.ndimage import distance_transform_edt
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

import component_sequence_pipeline as pipeline
import sewer_stereo_raw as stereo
from route_studio import mapping, regions, runtime

HERE = Path(__file__).resolve().parent
PROJECT = pipeline.REPO/'cpp/unreal_projects/SpearSim'
ENGINE = Path(runtime.EDITOR).parents[2]
RESPONSE = PROJECT/'Intermediate/Build/Linux/x64/UnrealEditor/Development/SpearSim/SpDummyActor.cpp.o.rsp'


def compiler():
    return next(iter(sorted(ENGINE.glob('Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/*/x86_64-unknown-linux-gnu/bin/clang++'))),None)


def compile_scanner(root, log):
    cc = compiler()
    if not cc or not RESPONSE.exists():
        raise RuntimeError('Build SpearSimEditor for Linux before running the survey')
    flags = []
    for line in RESPONSE.read_text().splitlines():
        if line.endswith('SpDummyActor.cpp"'):
            break
        if not line.startswith('-g'):
            flags.append('-O2' if line=='-O0' else line)
    else:
        raise RuntimeError('Unrecognized editor compile response')
    (root/'scan.rsp').write_text('\n'.join(flags)+'\n')
    libs = [ ENGINE/f'Binaries/Linux/libUnrealEditor-{lib}.so' for lib in ('Core','CoreUObject','Engine','PhysicsCore') ]
    libs += [ ENGINE/'Source/ThirdParty/Unix/LibCxx/lib/Unix/x86_64-unknown-linux-gnu'/lib for lib in ('libc++.a','libc++abi.a') ]
    for args in [[cc,'@'+str(root/'scan.rsp'),HERE/'survey.cpp','-o',root/'scan.o'],
                 [cc,'-shared','-nostdlib++','-fuse-ld=lld',root/'scan.o',*libs,'-o',root/'scan.so']]:
        print(shlex.join(map(str,args)),file=log,flush=True)
        subprocess.run(args,cwd=ENGINE/'Source',stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)


def native(env, root, options, progress):
    pipeline.require_idle_runtime()
    root.mkdir(parents=True,exist_ok=True)
    if (root/'scan-complete.json').exists():
        return
    calibration = stereo.load_calibration(runtime.RIG)
    rig = stereo.stereo_eye_poses({'location':dict.fromkeys('xyz',0.),'rotation':dict.fromkeys(('pitch','roll','yaw'),0.)},calibration)
    radius = 30+100*rig['baseline_m']
    pipeline.write_json(root/'request.json',dict(map_path=env.map_path,radius_cm=radius,max_columns=options['max_columns']))
    error=root/'error.json'
    error.unlink(missing_ok=True)
    with (root/'scan.log').open('a') as log:
        progress(dict(phase='compiling scanner',output=str(root)))
        compile_scanner(root,log)
        args=[runtime.EDITOR,PROJECT/'SpearSim.uproject',env.map_path,'-RenderOffscreen','-NoSplash','-unattended','-nosound','-nop4','-stdout','-ExecutePythonScript='+str(HERE/'survey_editor.py')]
        print(shlex.join(map(str,args)),file=log,flush=True)
        progress(dict(phase='opening '+env.environment_id,output=str(root)))
        deadline=time.monotonic()+options['deadline_seconds']
        with subprocess.Popen(args,env=dict(os.environ,SPEAR_SURVEY_DIR=str(root)),stdout=log,stderr=subprocess.STDOUT) as child:
            try:
                while child.poll() is None:
                    if time.monotonic()>deadline:
                        raise TimeoutError('Map scan timed out. Resume to reuse finished strips.')
                    if (root/'progress.json').exists():
                        progress(json.loads((root/'progress.json').read_text()))
                    time.sleep(2)
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        child.kill()
    if error.exists():
        raise RuntimeError(json.loads(error.read_text())['error'])
    if child.returncode or not (root/'scan-complete.json').exists():
        raise RuntimeError('Editor failed. See '+str(root/'scan.log'))

def assemble(root, folder, env, identity, identifier):
    info=json.loads((root/'scan-complete.json').read_text())
    low,high=np.array(info['low']),np.array(info['high'])
    width,height=(high-low+1)[:2].tolist()
    source=root/'native.bin'
    with source.open('wb') as dst:
        for row in range(0,height,32):
            with (root/f'strip-{row:07d}.bin').open('rb') as src:
                shutil.copyfileobj(src,dst)
    raw=np.fromfile(source,dtype='i4,i4,f4,u1')
    free=raw[raw['f3']>0]
    if not len(free):
        raise ValueError('The loaded world has no measured rig-clear surfaces')
    x,y=free['f0']-low[0],free['f1']-low[1]
    z,b=free['f2'],free['f3']
    key=y*width+x
    pairs=[]
    # An adjacency bit only identifies the neighbor if exactly one height fits.
    for mask,offset in ((2,1),(4,width)):
        u=np.flatnonzero(b&mask)
        start=np.searchsorted(key,key[u]-offset)
        end=np.searchsorted(key,key[u]-offset,side='right')
        matched=np.full(len(u),-1)
        for k in range(int((end-start).max(initial=0))):
            indices=np.flatnonzero(start+k<end)
            v=start[indices]+k
            indices=indices[np.abs(z[u[indices]]-z[v])<=20]
            matched[indices]=np.where(matched[indices]==-1,start[indices]+k,-2)
        pairs.append((u[matched>=0],matched[matched>=0]))
    i,j=[ np.concatenate(values) for values in zip(*pairs) ]
    def labels(a,d):
        graph=coo_matrix((np.ones(len(a),np.uint8),(a,d)),shape=(len(x),len(x)))
        return connected_components(graph,directed=False)[1]
    c=labels(i,j)
    sizes=np.bincount(c)
    covered=np.bincount(c,weights=(b&8)>0,minlength=len(sizes))
    keep=(b>=8) | (covered[c]>=sizes[c]*.5)
    if keep.sum()<100:
        # Open-air maps need no ceiling. Preserve measured collision limits.
        keep=np.ones(len(x),bool)
    if env.environment_id.startswith(('ws_pool_','ws_indoor_')):
        from world_studio.registry import manifest as world_manifest
        world=world_manifest(env.environment_id)
        px,py=free['f0']/10,free['f1']/10
        intended=np.zeros(len(x),bool)
        for a,b0,c0,d in world['supports']:
            intended |= (px>=a)&(px<=c0)&(py>=b0)&(py<=d)
        if 'basin' in world:
            a,b0,c0,d=world['basin']
            intended &= ~((px>=a-.5)&(px<=c0+.5)&(py>=b0-.5)&(py<=d+.5))
        keep &= intended & (np.abs(z)<3)
    u=np.flatnonzero(keep)
    keep[u[1:][(key[u[1:]]==key[u[:-1]]) & (z[u[:-1]]-z[u[1:]]<150)]]=False
    valid=keep[i]&keep[j]
    components=labels(i[valid],j[valid])
    # A cropped planning graph has one height per XY. Split only ambiguous
    # columns where the same component folds over itself.
    unique=components.astype(np.int64)*width*height+key
    _,idx,multiplicity=np.unique(unique,return_inverse=True,return_counts=True)
    keep &= multiplicity[idx.reshape(-1)]==1
    valid=keep[i]&keep[j]
    components=labels(i[valid],j[valid])
    keep &= np.bincount(components)[components]>=2
    if not keep.any():
        raise ValueError('No connected rig-clear ground found')
    u=np.flatnonzero(keep)
    # Separate stacked surfaces for display. The routing graph is independent.
    level=np.zeros(len(x),int)
    level[u]=np.arange(len(u))-np.maximum.accumulate(np.where(np.r_[True,np.diff(key[u])!=0],np.arange(len(u)),0))
    shape=(int(level.max())+1,height,width)
    if np.prod(shape)>30000000:
        raise ValueError('Display grid exceeds 30 million cells. Use a smaller map or coarser survey.')
    occ=np.zeros(shape,np.uint8)
    floors=np.full(shape,np.nan,np.float32)
    comp=np.full(shape,-1,np.int32)
    clearance=np.zeros(shape,np.float32)
    edges=np.zeros((*shape,2),bool)
    blocked=raw[raw['f3']==0]
    occ[0,blocked['f1']-low[1],blocked['f0']-low[0]]=2
    coords=(level[u],y[u],x[u])
    occ[coords]=1
    floors[coords]=z[u]/100
    comp[coords]=components[u]
    same=valid & (level[i]==level[j])
    p=j[same]
    edges[level[p],y[p],x[p],(key[i[same]]-key[p]==width).astype(int)]=True
    layers=[]
    images=[]
    folder.mkdir(parents=True,exist_ok=True)
    for k in range(shape[0]):
        mask=occ[k]==1
        clearance[k]=np.maximum(0,distance_transform_edt(np.pad(mask,1))[1:-1,1:-1]-np.sqrt(2))*.1
        mn,mx=float(np.nanmin(floors[k])),float(np.nanmax(floors[k]))
        maximum=float(clearance[k].max())
        layer=dict(id=k,name='Uppermost support' if not k else f'Below surface {k}',area_m2=float(mask.sum()/100),
                   free_cells=int(mask.sum()),mean_floor_m=float(np.nanmean(floors[k])),min_floor_m=mn,max_floor_m=mx,
                   clearance_range_m=[0,maximum],elevation_range_m=[mn,mx],files={})
        for kind,data in [('occupancy',mapping._png(occ[k])),('elevation',mapping._metric_png(floors[k],mask,mn,mx)),
                          ('clearance',mapping._metric_png(clearance[k],mask,0,maximum))]:
            name=f'{k}-{kind}.png'
            mapping._atomic_bytes(folder/name,data)
            images.append(dict(layer=k,kind=kind,path=name,sha256=mapping._hash_file(folder/name)))
            layer['files'][kind]=name
        layers.append(layer)
    layers[0]['files']['overview']=layers[0]['files']['occupancy']
    grid=folder/'grid.npz'
    np.savez_compressed(grid,occupancy=occ,traversable=occ==1,floor_z_m=floors,connected_component=comp,clearance_m=clearance,edge_clear=edges)
    coverage=dict(queried_columns=width*height,free_cells=len(u),projected_area_m2=layers[0]['area_m2'],
                  native_swept_edges=int(valid.sum()),regions=len(np.unique(components[u])),budget_exhausted=False,
                  scope='Collision bounds of loaded PIE world. Unmeasured cells stay blocked.')
    manifest=dict(format=mapping.FORMAT,id=identifier,environment=env.environment_id,name=env.display_name+' · '+identifier[:6],
                  map_path=env.map_path,map_sha256=identity['map_sha256'],rig_sha256=identity['rig_sha256'],
                  identity=dict(identity,native_sha256=mapping._hash_file(source)),resolution_m=.1,origin_xy_m=(low[:2]/10).tolist(),
                  shape=[height,width],camera_height_m=1,rig_radius_m=json.loads((root/'request.json').read_text())['radius_cm']/100,
                  floor_step_m=.2,layers=layers,coverage=coverage,directory=str(folder),occupancy_includes_rig_clearance=True,
                  edge_clear_axes=['+X','+Y'],files=dict(grid='grid.npz',grid_sha256=mapping._hash_file(grid),layers=images),
                  created_at=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
    pipeline.write_json(folder/'manifest.json',manifest)
    points=np.column_stack((free['f0']*10.,free['f1']*10.,z))
    regions.export(folder,source,dict(map_id=identifier),points,keep,i,j,valid,components,np.empty((0,3)))
    return manifest


def build(store,job,progress):
    from route_studio import cloud_capture,cloud_fusion,cloud_headings,stream_tiles
    request=job['arguments']
    config=request.get('config',{})
    if config.get('resolution_m',.1)!=.1:
        raise ValueError('Full survey uses a 0.1 m grid')
    env,identity=mapping._identity(request['environment'],mapping._config({'seeds_file':None}))
    options=dict(deadline_seconds=float(config.get('deadline_seconds',3600)),max_columns=int(config.get('max_columns',8000000)))
    if not 0<options['deadline_seconds']<=86400 or not 0<options['max_columns']<=30000000:
        raise ValueError('Invalid survey budget')
    identity['survey_sources']={ name:mapping._hash_file(HERE/name) for name in
        ('survey.cpp','survey_editor.py','survey.py','regions.py','cloud_capture.py','cloud_fusion.py','cloud_headings.py') }
    identity['revision']=job['id']
    identifier=hashlib.sha256(mapping._canonical(identity).encode()).hexdigest()[:20]
    folder=store.root/'maps'/env.environment_id/identifier
    root=store.root/'runs'/job['id']/identifier
    cloud=store.root/'clouds'/identifier
    if not (folder/'network.npz').is_file():
        with pipeline.lock(Path('/tmp/spear-component-native-writer.lock')):
            native(env,root,options,progress)
        progress(dict(phase='Connecting surfaces'))
        assemble(root,folder,env,identity,identifier)
    manifest,_=mapping.load_map(folder)
    progress(dict(phase='Preparing 3D survey',coverage=manifest['coverage']))
    cloud_capture.run(folder,cloud,progress)
    if not (cloud/'public/cloud.json').is_file():
        # Only expose a complete, consistent tile set. A failed fusion can be
        # retried directly from its immutable RGB-D checkpoints.
        staging=cloud/'fusion-work'
        if staging.exists():
            staging.rename(cloud/('interrupted-'+str(time.time_ns())))
        cloud_fusion.fuse(cloud,staging/'public',progress)
        (staging/'public').rename(cloud/'public')
    cloud_headings.main(cloud)
    progress(dict(phase='Preparing browser tiles'))
    stream_tiles.prepare(cloud/'public')
    summary=json.loads((cloud/'public/cloud.json').read_text())
    if not summary['complete'] or not summary['count']:
        raise RuntimeError('No complete cloud was produced')
    manifest.update(path=str(folder),cloud_ready=True,points=summary['count'],viewpoints=len(summary['stations']),
                    build_seconds=round(time.time()-(root/'request.json').stat().st_mtime,1))
    pipeline.write_json(folder/'manifest.json',manifest)
    progress(dict(phase='Published',completed=summary['total'],total=summary['total']))
    return manifest
