# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Propose exploration routes separately from resumable component collection."""

import argparse
import contextlib
import copy
import fcntl
import hashlib
from html import escape
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import cv2
import numpy as np

import clid_parent_checkpoint as parents
import clid_sensor_response as response
from clid_component_reconstruction import fit_components, packed_signal, psnr
from spear_component_sequence import CONTRACT, CALIBRATION, ComponentSequence, artifact

ROUTE_CONTRACT = 'spear.component_route.v1'
REPO = Path(__file__).resolve().parents[2]


def digest(value):
    return hashlib.sha256(parents.canonical_json(value).encode()).hexdigest()


def local(path):
    path = Path(path).expanduser().resolve()
    if path.is_relative_to('/mnt/share/nas'):
        raise ValueError('NAS is read-only')
    return path


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f'Writing {path}', flush=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w') as stream:
        stream.write(parents.canonical_json(value) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary,path)
    descriptor = os.open(path.parent,os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@contextlib.contextmanager
def lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as stream:
        fcntl.flock(stream,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def smooth_route_samples(points, duration, fps, speed, height, query):
    count = round(duration*fps)
    if count < 2 or not math.isclose(count,duration*fps):
        raise ValueError('Duration times FPS must be an integer >=2')
    points = np.asarray(points,dtype=float)
    distance = np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
    targets = np.arange(count)*speed*100.0/fps
    if distance[-1] < targets[-1]:
        raise ValueError('Route too short')
    xyz = np.column_stack([ np.interp(targets,distance,points[:,i]) for i in range(3) ])
    # Collision-check a rounded path, never assume smoothing preserves safety.
    from scipy.ndimage import gaussian_filter1d
    xyz = gaussian_filter1d(xyz,sigma=max(1.0,fps*0.8),axis=0,mode='nearest')
    direction = np.gradient(xyz,axis=0)
    yaw = np.unwrap(np.arctan2(direction[:,1],direction[:,0]))
    if np.max(np.abs(np.diff(yaw)))*fps > math.radians(60):
        raise ValueError('Route turns faster than60 degrees/s')
    if hasattr(query,'validate_points'):
        xyz = query.validate_points(xyz,height*100)
    else:
        for i,p in enumerate(xyz):
            floor = query.camera_point(p-[0,0,height*100],height*100)
            if floor is None or np.linalg.norm(np.asarray(floor)-p)>20:
                raise ValueError('Smoothed route lost support or clearance')
            xyz[i] = floor
            if not query.clear(xyz[i],xyz[i]) or (i and not query.clear(xyz[i-1],xyz[i])):
                raise ValueError('Smoothed route crosses obstacle')
    return [ {'index':i,'timestamp_ns':round(i*1.e9/fps),
              'pose':{'location':dict(zip('xyz',map(float,p))),
                      'rotation':{'pitch':0.0,'yaw':float(math.degrees(yaw[i])),'roll':0.0}}}
             for i,p in enumerate(xyz) ]


def route_samples(points, duration, fps, speed, height, query):
    try:
        return smooth_route_samples(points,duration,fps,speed,height,query)
    except ValueError as error:
        if str(error) not in ('Smoothed route lost support or clearance','Smoothed route crosses obstacle','Route turns faster than60 degrees/s') and not str(error).startswith(('Route lost support','Route failed rig clearance')):
            raise
        print(f'Fillet unsuitable ({error}); using checked segments and smooth in-place turns',flush=True)
        from route_motion import pivot_samples
        return pivot_samples(points,duration,fps,speed,height,query)


def document_points(document):
    # Recorded-path documents use Unreal's X/Y/Z casing.
    result = []
    for sample in document['samples']:
        point = {k.lower():v for k,v in sample['camera']['camera_location'].items()}
        result.append([point[a] for a in 'xyz'])
    return result


def load_route(path):
    value = json.loads(Path(path).read_text())
    payload = { k:v for k,v in value.items() if k != 'sha256' }
    if value.get('contract') != ROUTE_CONTRACT or value.get('sha256') != digest(payload):
        raise ValueError('Route contract/checksum mismatch')
    samples = value['samples']
    if len(samples) != round(value['duration_seconds']*value['fps']):
        raise ValueError('Route sample count mismatch')
    for i,sample in enumerate(samples):
        xyz = list(sample['pose']['location'].values()) + list(sample['pose']['rotation'].values())
        if sample['index'] != i or sample['timestamp_ns'] != round(i*1.e9/value['fps']) or not np.isfinite(xyz).all():
            raise ValueError('Invalid route sample')
    return value


def route_observability(data, assessment):
    appearance = assessment.get('metrics',{}).get('appearance',{})
    depth = np.asarray(data['depth_meters'])
    valid = np.isfinite(depth) & (depth > 0) & (depth < 20)
    fraction = float(np.mean(valid))
    passed = bool(appearance.get('has_signal') and appearance.get('edge_fraction',0) >= 0.012
                  and appearance.get('texture_tile_coverage',0) >= 0.15 and fraction >= 0.6
                  and data['provenance']['depth_validation']['accepted'])
    return {'passed':passed,'contract':'spear.route_observability.v1','valid_depth_fraction_0_20m':fraction,
            'policy':{'minimum_edge_fraction':0.012,'minimum_texture_tile_coverage':0.15,'minimum_depth_fraction':0.6},
            'scope':'Route texture/depth evidence; not fixed-scene object acceptance or human review'}


def largest_component(count, edges):
    neighbors = {i:set() for i in range(count)}
    for a,b in edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    unseen = set(neighbors)
    groups = []
    while unseen:
        pending = [min(unseen)]
        group = set()
        while pending:
            i = pending.pop()
            if i not in unseen:
                continue
            unseen.remove(i)
            group.add(i)
            pending.extend(neighbors[i])
        groups.append(sorted(group))
    return max(groups,key=lambda g:(len(g),-g[0])) if groups else []


class CollisionQueries:
    """Primitive calibrated-rig queries, independent of navigation data."""
    def __init__(self, instance, game, calibration, timeout):
        import clid_sim_capture as capture
        import sewer_stereo_raw as stereo
        from clid_scout_session import paired_frame
        self.capture,self.instance,self.game = capture,instance,game
        self.deadline = time.monotonic()+timeout
        pose = {'location':dict.fromkeys('xyz',0.0),'rotation':dict.fromkeys(('pitch','yaw','roll'),0.0)}
        rig = stereo.stereo_eye_poses(pose,calibration)
        origin = np.array([rig['left']['location'][a] for a in 'xyz'])
        self.radius_cm = 30.0 + max(np.linalg.norm(np.array([rig[eye]['location'][a] for a in 'xyz'])-origin) for eye in ('right','light'))
        self.height_cm = 100.0
        self._query = lambda operation: paired_frame(instance,operation)
        self.support_counts = {}

    def check(self):
        if time.monotonic()>self.deadline:
            raise TimeoutError('Collision query budget exceeded')

    def raw_camera_point(self, point, height):
        c = self.capture
        start,end = point+[0,0,25],point-[0,0,100]
        hit = c._line_trace(self.game,start,end)
        p,n = c._hit_point_from_trace(hit),c._hit_normal_from_trace(hit)
        mode = 'central_ray'
        if p is None or n is None or n[2]<0.7 or abs(p[2]-point[2])>20:
            hit = c._sphere_trace(self.game,start,end,10.0)
            p,n = c._hit_point_from_trace(hit),c._hit_normal_from_trace(hit)
            mode = 'support_sphere_10cm'
        if p is None or n is None or n[2]<0.7 or abs(p[2]-point[2])>20:
            return None
        self.support_probe = mode
        self.support_counts[mode] = self.support_counts.get(mode,0)+1
        return np.array([point[0],point[1],p[2]+height])

    def raw_clear(self, start, end):
        hit = self.capture._sphere_trace(self.game,start,end,self.radius_cm)
        return not bool(hit['ReturnValue']) and not self.capture._trace_blocks(hit)

    def camera_point(self, point, height):
        self.check()
        return self._query(lambda:self.raw_camera_point(np.asarray(point),height))

    def clear(self, start, end):
        self.check()
        return self._query(lambda:self.raw_clear(start,end))

    def validate_points(self, points, height):
        result = np.asarray(points,dtype=float).copy()
        for begin in range(0,len(result),16):
            self.check()
            def validate():
                for i in range(begin,min(begin+16,len(result))):
                    floor = self.raw_camera_point(result[i]-[0,0,height],height)
                    if floor is None or np.linalg.norm(floor-result[i])>20:
                        raise ValueError(f'Route lost support at sample{i}: {result[i].tolist()}')
                    result[i] = floor
                    if not self.raw_clear(floor,floor) or (i and not self.raw_clear(result[i-1],floor)):
                        raise ValueError(f'Route failed rig clearance at sample{i}')
            self._query(validate)
        return result


class FloorNavigation(CollisionQueries):
    """Fallback over probed support cells; every graph edge is swept."""
    def __init__(self, instance, game, calibration, timeout, max_columns=256, seeds_file=None):
        import clid_auto_discovery as discovery
        super().__init__(instance,game,calibration,timeout)
        capture = self.capture
        self._bounds = self._query(lambda: capture._world_actor_bounds(game,{}))
        if not self._bounds:
            raise RuntimeError('No colliding bounds for floor discovery')
        self.nodes = []
        if seeds_file:
            proposed = np.asarray(json.loads(Path(seeds_file).read_text())['nodes_cm'],dtype=float)
            if proposed.ndim != 2 or proposed.shape[1] != 3 or not np.isfinite(proposed).all():
                raise ValueError('Invalid floor seed candidates')
            for point in proposed:
                self.check()
                def qualify():
                    return (discovery._support_footprint(game,point,discovery.DEFAULTS,capture)[0]
                            and discovery._interior(game,point,discovery.DEFAULTS,capture)['accepted'])
                if self._query(qualify):
                    self.nodes.append(point)
            print(f'Revalidated {len(self.nodes)}/{len(proposed)} floor seed candidates',flush=True)
        else:
            columns,_ = discovery.grid_columns(self._bounds,100.0,0,max_columns,padding_cm=100)
            top = max(float(o[2]+e[2]) for o,e in self._bounds)+100
            bottom = min(float(o[2]-e[2]) for o,e in self._bounds)-100
            for begin in range(0,len(columns),16):
                self.check()
                def scan():
                    found = []
                    for x,y in columns[begin:begin+16]:
                        for row in discovery._floor_layers(game,(x*100,y*100),top,bottom,discovery.DEFAULTS,capture):
                            point = row['point_cm']
                            if (discovery._support_footprint(game,point,discovery.DEFAULTS,capture)[0]
                                and discovery._interior(game,point,discovery.DEFAULTS,capture)['accepted']):
                                found.append(np.array(point))
                    return found
                self.nodes.extend(self._query(scan))
                print(f'Floor probes {min(begin+16,len(columns))}/{len(columns)}; supported samples {len(self.nodes)}',flush=True)
        if not self.nodes:
            raise RuntimeError('No supported floor nodes')
        nodes = np.unique(np.asarray(self.nodes),axis=0)
        edges = []
        # Build physical connectivity before choosing a start, not just XY adjacency.
        clear_nodes = []
        for begin in range(0,len(nodes),16):
            self.check()
            def probe_nodes():
                result = []
                for point in nodes[begin:begin+16]:
                    camera = point + [0,0,self.height_cm]
                    hit = capture._sphere_trace(game,camera,camera,self.radius_cm)
                    result.append(not bool(hit['ReturnValue']) and not capture._trace_blocks(hit))
                return result
            clear_nodes.extend(self._query(probe_nodes))
        nodes = nodes[np.asarray(clear_nodes,dtype=bool)]
        pairs = [(i,j) for i in range(len(nodes)) for j in range(i+1,len(nodes))
                 if np.linalg.norm(nodes[i,:2]-nodes[j,:2]) <= 101 and abs(nodes[i,2]-nodes[j,2]) <= 20]
        for begin in range(0,len(pairs),16):
            self.check()
            def probe_edges():
                result = []
                for i,j in pairs[begin:begin+16]:
                    hit = capture._sphere_trace(game,nodes[i]+[0,0,self.height_cm],nodes[j]+[0,0,self.height_cm],self.radius_cm)
                    result.append(not bool(hit['ReturnValue']) and not capture._trace_blocks(hit))
                return result
            edges.extend(pair for pair,passed in zip(pairs[begin:begin+16],self._query(probe_edges)) if passed)
        chosen = largest_component(len(nodes),edges)
        if len(chosen) < 2:
            raise RuntimeError('Floor probes found no connected rig-clear component; increase --floor-columns')
        remap = {old:new for new,old in enumerate(chosen)}
        self.nodes = nodes[chosen]
        self.edge_cache = {(min(remap[i],remap[j]),max(remap[i],remap[j]),self.height_cm):True
                           for i,j in edges if i in remap and j in remap}
        self.verified_edges = True
        low,high = self.nodes.min(axis=0),self.nodes.max(axis=0)
        self._bounds = [((low+high)/2.0,np.maximum((high-low)/2.0,1))]
        print(f'Selected connected floor component: {len(self.nodes)} nodes, radius {self.radius_cm:.2f}cm',flush=True)

    def bounds(self):
        return self._bounds

    def project(self, point):
        self.check()
        return self.nodes[np.argmin(np.linalg.norm(self.nodes - point,axis=1))]

    def path(self, start, end):
        import heapq
        if not hasattr(self,'edge_cache'):
            self.edge_cache = {}
        a = int(np.argmin(np.linalg.norm(self.nodes-start,axis=1)))
        b = int(np.argmin(np.linalg.norm(self.nodes-end,axis=1)))
        queue, costs, previous = [(0,a)],{a:0},{}
        while queue:
            self.check()
            _,index = heapq.heappop(queue)
            if index == b:
                result = [b]
                while result[-1] != a:
                    result.append(previous[result[-1]])
                return [ self.nodes[i] for i in reversed(result) ]
            delta = self.nodes-self.nodes[index]
            neighbors = np.flatnonzero((np.linalg.norm(delta[:,:2],axis=1) <= 101) & (np.abs(delta[:,2]) <= 20))
            for other in neighbors:
                cost = costs[index] + float(np.linalg.norm(delta[other]))
                if cost >= costs.get(int(other),float('inf')):
                    continue
                key = (min(index,int(other)),max(index,int(other)),self.height_cm)
                if key not in self.edge_cache and getattr(self,'verified_edges',False):
                    continue
                if key not in self.edge_cache:
                    p = self.camera_point(self.nodes[index],self.height_cm)
                    q = self.camera_point(self.nodes[other],self.height_cm)
                    self.edge_cache[key] = p is not None and q is not None and self.clear(p,q)
                if not self.edge_cache[key]:
                    continue
                costs[int(other)],previous[int(other)] = cost,index
                heapq.heappush(queue,(cost + float(np.linalg.norm(self.nodes[other]-self.nodes[b])),int(other)))
        return None


def navigation(instance,game,calibration,timeout):
    from generate_camera_route import RuntimeNavigation
    try:
        native = RuntimeNavigation(instance,game,calibration,timeout)
        queries = CollisionQueries(instance,game,calibration,timeout)
        queries.bounds,queries.project,queries.path = native.bounds,native.project,native.path
        return queries
    except RuntimeError as error:
        if 'No navigation data' not in str(error):
            raise
        return FloorNavigation(instance,game,calibration,timeout)


def generate_with_fallback(query, instance, game, calibration, args, env, seed):
    from generate_camera_route import generate_document
    query = getattr(query,'floor_fallback',query)
    try:
        document = generate_document(query,args.map,env.map_path,args.duration*args.speed,args.speed,args.height,seed)
        return query,document
    except RuntimeError as error:
        if isinstance(query,FloorNavigation) or 'safe connected route after' not in str(error):
            raise
        print(f'Navigation cannot produce a route: {error}; probing supported floors',flush=True)
        fallback = FloorNavigation(instance,game,calibration,args.timeout,getattr(args,'floor_columns',256),getattr(args,'floor_seeds',None))
        fallback.height_cm = args.height*100
        query.floor_fallback = fallback
        if getattr(args,'output',None):
            write_json(Path(args.output)/'floor-support.json',{'nodes_cm':fallback.nodes,'rig_radius_cm':fallback.radius_cm})
        document = generate_document(fallback,args.map,env.map_path,args.duration*args.speed,args.speed,args.height,seed)
        return fallback,document


def require_idle_runtime():
    for process in Path('/proc').iterdir():
        if not process.name.isdigit():
            continue
        try:
            executable = Path((process/'cmdline').read_bytes().split(b'\0')[0].decode()).name
        except (OSError,UnicodeError):
            continue
        if executable in ('UnrealEditor','SpearSim','SpearSim-Linux-Shipping'):
            raise RuntimeError(f'Existing simulator process {process.name}; no process was stopped')


def verify_map(instance, game, expected):
    from clid_scout_session import paired_frame
    def query():
        library = game.get_unreal_object(uclass='UGameplayStatics')
        return library.call('GetCurrentLevelName',args={'bRemovePrefixString':True},as_value=True)
    observed = paired_frame(instance,query)
    if str(observed) != expected.rsplit('/',1)[-1]:
        raise ValueError(f'Unexpected runtime map: {observed}')


def propose(args):
    import clid_sim_capture as capture
    import sewer_stereo_raw as stereo
    from generate_camera_route import generate_document
    from clid_scout_session import LowresScoutSession
    import clid_scene_content as content
    require_idle_runtime()
    root = local(args.output)
    if root.exists():
        raise ValueError('Proposal directory already exists')
    root.mkdir(parents=True)
    env = capture.dataset.EnvironmentSpec.from_id(args.map)
    calibration = stereo.load_calibration(args.rig)
    instance = None
    scout = None
    proposals = []
    used_cells = set()
    diagnostics = {'status':'in_progress','arguments':vars(args),'candidates':[]}
    write_json(root/'diagnostics.json',diagnostics)
    try:
        instance,game,controls = capture._make_runtime(env,capture.CapturePolicy(),Path(args.rig),Path(args.editor))
        verify_map(instance,game,env.map_path)
        query = navigation(instance,game,calibration,args.timeout)
        if isinstance(query,FloorNavigation):
            query.height_cm = args.height*100
        scout = LowresScoutSession(instance,game,calibration,controls,root/'previews')
        for index in range(args.count):
            candidates = []
            for attempt in range(args.candidates):
                seed = args.seed + index*args.candidates + attempt
                stage = 'generate'
                outcome = {'route_index':index,'seed':seed}
                try:
                    query,document = generate_with_fallback(query,instance,game,calibration,args,env,seed)
                    points = document_points(document)
                    stage = 'smooth_and_validate'
                    samples = route_samples(points,args.duration,args.fps,args.speed,args.height,query)
                    stage = 'content_scout'
                    previews, passed = [],0
                    assessments = []
                    for i in np.linspace(0,len(samples)-1,min(12,len(samples))).astype(int):
                        data = scout({'id':f'{index}-{attempt}-{i}','pose':samples[i]['pose']})
                        assessment = content.content_assessment(data['rgb'],data['depth_meters'],scout.warp['target_K'],calibration['cameras']['flir_left']['D'])
                        observable = route_observability(data,assessment)
                        assessment['route_observability'] = observable
                        assessments.append({'sample':int(i),'assessment':assessment})
                        passed += bool(observable['passed'])
                        previews.append(str(Path(data['preview_path']).relative_to(root)))
                    outcome['content'] = assessments
                    if not passed:
                        outcome['reason'] = 'No content samples passed'
                        continue
                    cells = { tuple(round(s['pose']['location'][a]/100) for a in 'xyz') for s in samples }
                    if cells-used_cells:
                        candidates.append((len(cells-used_cells),passed,seed,samples,previews))
                        outcome['qualified'] = True
                except (ValueError,RuntimeError) as error:
                    outcome['reason'] = str(error)
                    print(f'Candidate {seed} rejected in {stage}: {error}',flush=True)
                finally:
                    outcome['stage'] = stage
                    diagnostics['candidates'].append(outcome)
                    write_json(root/'diagnostics.json',diagnostics)
            if not candidates:
                raise RuntimeError(f'No route qualified. See {root}/diagnostics.json; ' + '; '.join(str(c.get('reason','not novel')) for c in diagnostics['candidates']))
            _,passed,seed,samples,previews = max(candidates,key=lambda c:(c[0],c[1],-c[2]))
            used_cells.update(tuple(round(s['pose']['location'][a]/100) for a in 'xyz') for s in samples)
            value = {'contract':ROUTE_CONTRACT,'environment':args.map,'map_path':env.map_path,
                     'map_sha256':parents.sha256_file(capture.REPO/'cpp/unreal_projects/SpearSim/Content'/f'{env.map_path.removeprefix("/Game/")}.umap'),
                     'seed':seed,'duration_seconds':args.duration,'fps':args.fps,'speed_mps':args.speed,
                     'camera_height_m':args.height,'samples':samples,'preview_paths':previews,
                     'motion_summary':{'distance_m':float(sum(np.linalg.norm(np.array([b['pose']['location'][k] for k in 'xyz'])-np.array([a['pose']['location'][k] for k in 'xyz'])) for a,b in zip(samples,samples[1:]))/100),'turn_samples':sum(s.get('motion')=='turn' for s in samples),'speed_mps_is_nominal_maximum':True},
                     'validation':{'backend':type(query).__name__,'content_samples_passed':passed,'human_reviewed':False}}
            value['sha256'] = digest(value)
            file = root/f'route-{index:03d}.json'
            write_json(file,value)
            proposals.append(value)
        diagnostics['status'] = 'complete'
        write_json(root/'diagnostics.json',diagnostics)
        write_json(root/'catalog.json',{'routes':[ f'route-{i:03d}.json' for i in range(len(proposals)) ]})
        sections = []
        for i,value in enumerate(proposals):
            xy = np.array([ [s['pose']['location'][a] for a in 'xy'] for s in value['samples'] ])
            xy = 20 + (xy-xy.min(axis=0))/max(float(np.ptp(xy,axis=0).max()),1)*560
            points = ' '.join(f'{x:.1f},{y:.1f}' for x,y in xy)
            sections.append(f'<section><h2>Route {i} · seed {value["seed"]}</h2><a href="route-{i:03d}.json">Route file</a><svg viewBox="0 0 600 600"><polyline fill="none" stroke="#80ddba" stroke-width="3" points="{points}"/><circle cx="{xy[0,0]}" cy="{xy[0,1]}" r="8" fill="#f7bd80"/></svg>' + ''.join(f'<img src="{escape(p)}" width="240">' for p in value['preview_paths'])+'</section>')
        (root/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Exploration routes</title><style>body{background:#111d29;color:#ddd;font:16px system-ui;max-width:1200px;margin:30px auto}a{color:#80ddba}svg{display:block;width:500px;max-width:100%}img{margin:5px}</style><h1>Route proposals</h1><p>Inspection is optional. Orange=start; trace is in world XY, with map geometry checked separately. No human review is claimed.</p>'+''.join(sections))
    except BaseException as error:
        diagnostics['status'],diagnostics['error'] = 'failed',str(error)
        write_json(root/'diagnostics.json',diagnostics)
        raise
    finally:
        if scout is not None:
            scout.close()
        if instance is not None:
            instance.close()


def qa_statistics(direct, predicted, renderer):
    from skimage.metrics import structural_similarity
    d = cv2.resize(renderer.display_bayer(direct),(960,600),interpolation=cv2.INTER_AREA)
    r = cv2.resize(renderer.display_bayer(predicted),(960,600),interpolation=cv2.INTER_AREA)
    raw_equal, display_equal = np.array_equal(direct,predicted), np.array_equal(d,r)
    return {'raw_psnr_db':None if raw_equal else psnr(direct,predicted,65535),
            'raw_byte_identical':raw_equal,
            'display_psnr_db':None if display_equal else psnr(d,r,255),
            'display_byte_identical':display_equal,
            'display_ssim':float(structural_similarity(d,r,data_range=255,channel_axis=2,gaussian_weights=True,sigma=1.5,use_sample_covariance=False))}


def geometry_rays(camera, width, height):
    pixels = np.stack(np.meshgrid(np.arange(width,dtype=np.float32),np.arange(height,dtype=np.float32)),axis=-1)
    return cv2.undistortPoints(pixels.reshape(-1,1,2),np.array(camera['K'],float),np.array(camera['D'],float)).reshape(height,width,2)


def geometry(depth, camera, rays=None):
    height,width = depth.shape
    if rays is None:
        rays = geometry_rays(camera,width,height)
    if rays.shape != (height,width,2) or not np.isfinite(rays).all():
        raise ValueError('Cached geometry rays differ from depth dimensions')
    xyz = np.dstack((rays,np.ones_like(depth)))*depth[:,:,np.newaxis]
    normal = np.cross(np.gradient(xyz,axis=1),np.gradient(xyz,axis=0))
    norm = np.linalg.norm(normal,axis=2)
    valid = np.isfinite(depth) & (depth > 0) & (depth < 20) & np.isfinite(norm) & (norm > 1.e-8)
    # Reject derivatives spanning depth discontinuities, then face normals toward camera.
    valid &= (np.abs(np.gradient(depth,axis=0)) < 0.1 + depth*0.05) & (np.abs(np.gradient(depth,axis=1)) < 0.1 + depth*0.05)
    normal /= np.maximum(norm[:,:,np.newaxis],1.e-8)
    normal[np.sum(normal*xyz,axis=2) > 0] *= -1
    normal[~valid] = 0
    return np.where(np.isfinite(depth) & (depth > 0) & (depth < 20),depth,0).astype(np.float32),valid.astype(np.uint8),normal.astype(np.float16)


def runtime_collision_check(query, pose, previous, height):
    point = np.array([pose['location'][a] for a in 'xyz'])
    supported = query.camera_point(point-[0,0,height],height)
    if supported is None or np.linalg.norm(np.asarray(supported)-point) > 20 or not query.clear(point,point):
        raise ValueError('Runtime pose clearance/support failed')
    if previous is not None and not query.clear(previous,point):
        raise ValueError('Runtime segment clearance failed')
    return {'accepted':True,'method':'calibrated_rig_sphere_and_supported_floor_v1',
            'support_probe':getattr(query,'support_probe','central_ray'),'coordinate_frame':'UE world centimetres','radius_cm':float(query.radius_cm),
            'start_cm':point if previous is None else previous,'end_cm':point,
            'supported_camera_cm':np.asarray(supported),'segment_checked':previous is not None}


def check_capture_depth(scout, candidate, data, defer_stereo=False):
    initial = data['provenance']['depth_validation']
    if initial['accepted'] is True:
        return
    result = initial
    if initial['failure_kind'] == 'local_geometry_disagreement':
        # Reuse the captured depth and pose. The wider grid includes all nine original pixels.
        grid = tuple(i/10 for i in range(1,10))
        result = scout.validate_depth(candidate,data['depth_meters'],grid=grid)
        result.update(method='dense_9x9_depth_retry_v1',initial_check=initial)
        if result['comparable_samples'] < 27:
            result.update(accepted=False,failure_kind='insufficient_dense_correspondences')
        data['provenance']['depth_validation'] = result
    for check in (initial,result):
        for ray in check['samples']:
            for key in ('collision_depth_m','rendered_depth_m'):
                if ray[key] is not None and not math.isfinite(ray[key]):
                    ray[key] = None
    receipt = scout.output/f"{candidate['id']}-depth-check-{time.time_ns()}.json"
    write_json(receipt,dict(candidate=candidate,validation=result))
    if defer_stereo and result['failure_kind']=='local_geometry_disagreement':
        return
    if result['accepted'] is not True:
        raise ValueError(f"Native depth validation failed ({result['failure_kind']}). See {receipt}")


class Runtime:
    def __init__(self, route, args, scratch):
        import clid_sim_capture as capture
        import sewer_stereo_raw as stereo
        from stereo_capture_session import StereoCaptureSession
        from static_render_settings import StaticRenderSettings
        require_idle_runtime()
        self.capture,self.stereo = capture,stereo
        self.height = route['camera_height_m']*100
        self.previous = None
        self.telemetry = getattr(args, '_telemetry', None)
        self.accelerated = getattr(args, 'accelerated', False)
        self.warmup_mode = 'render-only' if self.accelerated else getattr(args, 'warmup_mode', 'readback')
        self.scout = None
        self.route = route
        self.calibration = stereo.load_calibration(args.rig)
        if any(list(self.calibration['cameras']['flir_'+eye]['image_size']) != [1920,1200] for eye in ('left','right')):
            raise ValueError('This capture recipe requires native1920x1200 calibration')
        self.instance,self.game,self.controls = capture._make_runtime(capture.dataset.EnvironmentSpec.from_id(route['environment']),capture.CapturePolicy(),Path(args.rig),Path(args.editor))
        self.scout_warps, self.geometry_maps = {}, {}
        self.session = None
        self.settings = None
        self.textures = None
        try:
            verify_map(self.instance,self.game,route['map_path'])
            self.settings = StaticRenderSettings(self.instance,self.game,{'r.Shadow.Virtual.MaxPhysicalPages':8192,'r.LumenScene.Lighting.ForceLightingUpdate':1,'r.LumenScene.Radiosity.Temporal':0,'r.Lumen.ScreenProbeGather.Temporal':0,'r.Lumen.Reflections.Temporal':0,'r.Lumen.ScreenProbeGather.ScreenTraces':0,'r.Lumen.Reflections.ScreenTraces':0})
            self.settings.apply()
            from clid_scout_session import paired_frame
            import render_recorded_path as replay
            def configure():
                pc = replay.flashlight_live.get_player_controller(self.game)
                replay.flashlight_live.apply_live_runtime_render_config(self.game,pc,self.controls)
                replay.flashlight_live.scale_scene_light_intensities(self.game,0.5)
            paired_frame(self.instance,configure)
            self.session = StereoCaptureSession(self.instance,self.game,self.calibration,self.controls,1.12)
            if self.telemetry is not None:
                self.session.timing_callback = lambda name,seconds:self.telemetry.record('session_' + name,seconds)
            self.session.batch_evidence = self.accelerated
            self.session.gpu_mean = self.accelerated
            self.session.open(route['samples'][0]['pose'])
            self.session.set_paused(True)
            from capture_texture_readiness import CaptureTextureReadiness
            self.textures = CaptureTextureReadiness(self.instance,self.game)
            self.textures.apply()
            self.textures.prepare(self.session,route['samples'][0]['pose'])
            self.session.warmup(route['samples'][0]['pose'],90)
            self.query = CollisionQueries(self.instance,self.game,self.calibration,args.max_seconds)
            self.scratch = scratch
            if isinstance(self.query,FloorNavigation):
                self.query.height_cm = self.height
        except BaseException:
            self.close()
            raise

    def frame(self, sample, qa):
        from sequence_sampling import capture_mean
        from clid_scout_session import LowresScoutSession, scout_warp
        pose = sample['pose']
        p = np.array([pose['location'][a] for a in 'xyz'])
        if self.previous is None and sample['index']:
            self.previous = np.array([self.route['samples'][sample['index']-1]['pose']['location'][a] for a in 'xyz'])
        tick = time.perf_counter()
        collision = runtime_collision_check(self.query,pose,self.previous,self.height)
        self.measure_stage('collision',tick)
        self.previous = p.copy()
        print(f'Frame {sample["index"]}: warmup and64 beacon-off captures',flush=True)
        tick = time.perf_counter()
        self.session.warmup(pose,30)
        self.measure_stage('viewport_warmup',tick)
        tick = time.perf_counter()
        for _ in range(64):
            self.session.capture(dict(pose,id=str(sample['index'])), 0, pixels='render_only' if self.warmup_mode == 'render-only' else 'discard')
        self.measure_stage('lighting_warmup',tick)
        anchors, records = {},{}
        powers = sorted(set([0,30,50,70,100] + ([10,90] if qa else [])))
        for power in powers:
            print(f'Frame {sample["index"]}: HDR P{power}',flush=True)
            tick = time.perf_counter()
            linear,record,_,sampling = capture_mean(self.session,dict(pose,id=str(sample['index'])),power,8,original_only=True)
            self.measure_stage('hdr_integration',tick)
            if records:
                parents.require_same_scene_state(next(iter(records.values())),record)
            anchors[power],records[power] = linear,dict(record,sampling=sampling)
        arrays,metrics = {},[]
        geometry_metadata = {}
        for eye in ('left','right'):
            tick = time.perf_counter()
            values = fit_components({p:packed_signal(anchors[p][eye]) for p in (0,30,70,100)})
            arrays[eye+'_components'] = values
            arrays[eye+'_reference'] = response.rggb_from_linear(anchors[50][eye],4000,12)
            from clid_component_reconstruction import shared_renderer
            renderer = shared_renderer('/home/yashturkar/Workspace/VSLAM-LAB')
            quantized = {k:v.astype(np.float16) for k,v in values.items()}
            if qa:
                for power in (10,50,90):
                    for exposure in (250,1000,4000,16667,66667):
                        direct = response.rggb_from_linear(anchors[power][eye],exposure,12)
                        predicted = renderer.synthetic_bayer(quantized,CALIBRATION,power/100,math.log2(exposure/4000))
                        metrics.append(dict(eye=eye,power=power,exposure_us=exposure,
                                            **qa_statistics(direct,predicted,renderer)))
                    arrays[f'{eye}_qa_P{power}'] = anchors[power][eye]
                for power in (0,30,70,100):
                    arrays[f'{eye}_anchor_P{power}'] = anchors[power][eye]
            self.measure_stage('component_fit_and_qa',tick)
            tick = time.perf_counter()
            print(f'Frame {sample["index"]}: {eye} native depth and normals',flush=True)
            eye_pose = self.stereo.stereo_eye_poses(pose,self.calibration)[eye]
            calibration = copy.deepcopy(self.calibration)
            calibration['cameras']['flir_left'] = calibration['cameras']['flir_'+eye]
            if eye not in self.scout_warps:
                self.scout_warps[eye] = scout_warp(calibration['cameras']['flir_left'],1920,1200)
                self.geometry_maps[eye] = geometry_rays(calibration['cameras']['flir_left'],1920,1200)
            if self.scout is None:
                scout = LowresScoutSession(self.instance,self.game,calibration,self.controls,self.scratch/eye,1920,1200,warp=self.scout_warps[eye])
                if self.accelerated:
                    self.scout = scout
            else:
                # The native capture is serialized. Rebind each eye's intrinsics,
                # distortion map and output before capture_rgbd sets its projection.
                scout = self.scout
                warp = self.scout_warps[eye]
                if any(warp[k] != scout.warp[k] for k in ('width','height')):
                    raise ValueError('Shared geometry sensor requires matching target extents')
                scout.warp, scout.calibration, scout.output = warp, calibration, self.scratch/eye
                scout.output.mkdir(parents=True, exist_ok=True)
            try:
                candidate = {'id':str(sample['index']),'pose':eye_pose}
                data = scout(candidate)
                check_capture_depth(scout,candidate,data,defer_stereo=True)
                geometry_metadata[eye] = data['provenance']
                depth,mask,normals = geometry(data['depth_meters'],calibration['cameras']['flir_left'],rays=self.geometry_maps[eye])
                arrays[eye+'_depth'],arrays[eye+'_valid'],arrays[eye+'_normals'] = depth,mask,normals
            finally:
                if not self.accelerated:
                    scout.close()
                elif eye == 'right' and scout.spot is not None:
                    # A live scout beacon must never illuminate the next HDR block.
                    from clid_scout_session import paired_frame
                    paired_frame(self.instance,lambda:scout.spot.SetVisibility(bNewVisibility=False,bPropagateToChildren=True))
            self.measure_stage('geometry',tick)
        for eye in ('left','right'):
            check = geometry_metadata[eye]['depth_validation']
            if not check['accepted']:
                from component_sequence_audit import stereo_depth_evidence
                evidence = stereo_depth_evidence(arrays,self.calibration,eye,check,footprint=True)
                geometry_metadata[eye]['depth_validation'] = dict(method='stereo_reprojection_v2',
                    accepted=True,collision_check=check,evidence=evidence)
                print(f"Frame {sample['index']} {eye} stereo fallback passed: {evidence}",flush=True)
        return arrays,{'runtime':records,'qa':metrics,'collision':collision,'geometry':geometry_metadata,'eye_poses':self.stereo.stereo_eye_poses(pose,self.calibration)}

    def measure_stage(self, name, tick):
        if self.telemetry is not None:
            self.telemetry.record(name, time.perf_counter() - tick)

    def close(self):
        try:
            if self.scout is not None:
                self.scout.close()
            if self.session is not None:
                self.session.close()
            if self.textures is not None:
                self.textures.restore()
            if self.settings is not None:
                self.settings.restore()
        finally:
            self.instance.close()


def validate_frame(arrays, size):
    width,height = size
    for eye in ('left','right'):
        values = arrays[eye+'_components']
        for key in ('A','F','C1','C2'):
            value = values[key]
            if value.shape != (4,height//2,width//2) or value.dtype != np.float32 or not np.isfinite(value).all():
                raise ValueError('Invalid component payload')
        for name,dtype,shape in [('reference',np.uint16,(height,width)),('depth',np.float32,(height,width)),
                                 ('valid',np.uint8,(height,width)),('normals',np.float16,(height,width,3))]:
            value = arrays[eye+'_'+name]
            if value.shape != shape or value.dtype != dtype or not np.isfinite(value).all():
                raise ValueError('Invalid stereo geometry/reference payload')
        mask = arrays[eye+'_valid']
        if not np.isin(mask,[0,1]).all() or not mask.any():
            raise ValueError('Invalid or empty geometry mask')
        normal = arrays[eye+'_normals'][mask.astype(bool)].astype(np.float32)
        if not np.allclose(np.linalg.norm(normal,axis=1),1,atol=0.01):
            raise ValueError('Normals are not unit vectors')


def identity(route, args):
    files = sorted(Path(__file__).parent.glob('*.py'))
    files.append(Path('/home/yashturkar/Workspace/VSLAM-LAB/Utilities/clid_renderer.py'))
    import clid_sim_capture as capture
    env = capture.dataset.EnvironmentSpec.from_id(route['environment'])
    map_file = capture.REPO/'cpp/unreal_projects/SpearSim/Content'/f'{env.map_path.removeprefix("/Game/")}.umap'
    if route['map_path'] != env.map_path or route['map_sha256'] != parents.sha256_file(map_file):
        raise ValueError('Route map identity changed')
    accelerated = getattr(args, 'accelerated', False)
    return {'route_sha256':route['sha256'],'map_sha256':route['map_sha256'],
            'rig_sha256':parents.sha256_file(Path(args.rig)/'calibration/rig.json'),
            'implementation':{str(p):parents.sha256_file(p) for p in files},'response':CALIBRATION,
            'native_sha256':parents.sha256_file(REPO/'cpp/unreal_projects/SpearSim/Binaries/Linux/libUnrealEditor-SpServices.so'),
            'native_modules':{p.name:parents.sha256_file(p) for p in sorted((REPO/'cpp/unreal_projects/SpearSim/Binaries/Linux').glob('libUnrealEditor-Sp*.so'))},
            'recipe':{'collision_protocol':'calibrated_rig_sphere_and_supported_floor_v1','samples':8,'render_scale':2,'warmup_off':64,'anchors':[0,30,70,100],
                      'warmup_mode':'render-only' if accelerated else getattr(args,'warmup_mode','readback'),
                      'processing':'gpu_mean_batch_persistent_v1' if accelerated else 'mean_then_warp_v2'}}


def collect(args, backend_factory=Runtime):
    route = load_route(args.route)
    root = local(args.output)
    if root.exists() and any(root.iterdir()) and not (root/'manifest.json').is_file():
        raise ValueError('Nonempty output has no sequence manifest; choose a fresh directory')
    root.mkdir(parents=True,exist_ok=True)
    with lock(root/'.writer.lock'),lock(Path(tempfile.gettempdir())/'spear-component-native-writer.lock'):
        frozen = identity(route,args)
        manifest_path = root/'manifest.json'
        if manifest_path.exists():
            if not args.resume:
                raise ValueError('Output exists; use resume')
            sequence = ComponentSequence(root,require_complete=False)
            manifest = sequence.manifest
            if manifest['identity'] != frozen:
                raise ValueError('Resume identity changed')
            if manifest['status'] == 'complete':
                return
        else:
            if args.resume:
                raise ValueError('No checkpoint to resume')
            import sewer_stereo_raw as stereo
            manifest = {'contract':CONTRACT,'status':'in_progress','identity':frozen,
                        'image_size':[1920,1200],'response':CALIBRATION,'calibration':stereo.load_calibration(args.rig),
                        'route':route,'frames':[],'sessions':[],
                        'geometry':{'depth':'optical-axis Z,meters;0 invalid;range0..20m',
                                    'normals':'depth-derived camera XYZ: right/down/forward;unit normals face camera;not GBuffer material normals',
                                    'validity':'uint8;depth and local normal support;edges invalid'},
                        'schedule':{'powers_percent':list(range(10,101,10)),'exposures_us':[250,1000,4000,16667,66667],'gain_db':12},
                        'synthetic':True,'motion_blur':False,'native_sensor_raw':False}
            write_json(manifest_path,manifest)
        if (root/'staging').exists():
            os.rename(root/'staging',root/f'orphan-{time.time_ns()}')
        write_json(root/'source-route.json',route)
        manifest['status'] = 'in_progress'
        manifest.pop('error',None)
        write_json(manifest_path,manifest)
        from stereo_sequence_io import trajectory_kinematics
        ground_truth = trajectory_kinematics([s['pose'] for s in route['samples']],[s['timestamp_ns']/1.e9 for s in route['samples']])
        from component_sequence_storage import OrderedWriter
        from component_sequence_progress import Telemetry
        telemetry = Telemetry(getattr(args, 'telemetry_dir', None) or root.parent/(root.name + '.telemetry'), len(route['samples']), len(manifest['frames']))
        args._telemetry = telemetry
        runtime = None
        writer = OrderedWriter(root, manifest, telemetry.committed_frame, max_bytes=args.max_bytes)
        writer.account([root/'source-route.json'])
        start = time.monotonic()
        paused = False
        def pause_requested():
            control = getattr(args, 'control_file', None)
            if control and Path(control).is_file():
                return json.loads(Path(control).read_text()).get('pause_after') == 'position'
            else:
                return False
        telemetry.publish('initializing')
        try:
            if len(manifest['frames']) < len(route['samples']) and not pause_requested():
                with telemetry.measure('initialization'):
                    runtime = backend_factory(route,args,root/'geometry-previews')
                manifest['sessions'].append({'first_frame':len(manifest['frames']),'started_unix_ns':time.time_ns(),
                                             'limitation':'Renderer history may reset after engine restart'})
            for sample in route['samples'][len(manifest['frames']):]:
                with telemetry.measure('writer_backpressure'):
                    writer.wait_for_slot()
                if pause_requested():
                    paused = True
                    break
                if (time.monotonic()-start > args.max_seconds or shutil.disk_usage(root).free < args.minimum_free_bytes
                    or writer.bytes > args.max_bytes):
                    raise RuntimeError('Capture resource budget reached')
                telemetry.index = sample['index']
                telemetry.publish('collecting')
                qa = sample['index'] in (0,len(route['samples'])//2,len(route['samples'])-1)
                with telemetry.measure('position_production'):
                    arrays,metadata = runtime.frame(sample,qa)
                with telemetry.measure('payload_validation'):
                    validate_frame(arrays,manifest['image_size'])
                metadata['ground_truth'] = ground_truth[sample['index']]
                metadata['ground_truth_convention'] = 'ROS world/rig;position meters;quaternion xyzw;body linear m/s,angular rad/s'
                writer.account([root/'geometry-previews'/eye/name for eye in ('left','right')
                    for name in (f'{sample["index"]}.jpg',f'{sample["index"]}-depth.npy')])
                writer.submit(sample, arrays, metadata)
            telemetry.publish('draining')
            writer.drain()
            if identity(route,args) != frozen:
                raise ValueError('Capture inputs changed during collection')
            manifest['status'] = 'paused' if paused and len(manifest['frames']) < len(route['samples']) else 'complete'
            manifest.pop('error', None)
            write_json(manifest_path,manifest)
            telemetry.publish(manifest['status'])
        except BaseException as error:
            try:
                writer.drain()
            except BaseException as storage_error:
                error = storage_error
            manifest['status'],manifest['error'] = 'interrupted',str(error)
            write_json(manifest_path,manifest)
            telemetry.publish('interrupted', error)
            raise error
        finally:
            try:
                writer.close()
            finally:
                if runtime is not None:
                    runtime.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command')
    parser.add_argument('--map')
    parser.add_argument('--route',nargs='+')
    parser.add_argument('--output',required=True)
    parser.add_argument('--count',type=int,default=1)
    parser.add_argument('--candidates',type=int,default=4)
    parser.add_argument('--seed',type=int,default=0)
    parser.add_argument('--duration',type=float,default=60)
    parser.add_argument('--fps',type=float,default=10)
    parser.add_argument('--speed',type=float,default=0.5)
    parser.add_argument('--height',type=float,default=1)
    parser.add_argument('--timeout',type=float,default=600)
    parser.add_argument('--floor-columns',type=int,default=256)
    parser.add_argument('--floor-seeds')
    parser.add_argument('--rig',default='/home/yashturkar/Downloads/camera-rig_20260816_145419')
    parser.add_argument('--editor',default='/home/yashturkar/UnrealEngine-5.5.4-source/Engine/Binaries/Linux/UnrealEditor')
    parser.add_argument('--max-seconds',type=float,default=7200)
    parser.add_argument('--max-bytes',type=int,default=100*1024**3)
    parser.add_argument('--minimum-free-bytes',type=int,default=500*1024**3)
    parser.add_argument('--control-file')
    parser.add_argument('--telemetry-dir')
    parser.add_argument('--audit-report')
    parser.add_argument('--profile',default='quality')
    parser.add_argument('--warmup-mode',default='readback')
    parser.add_argument('--accelerated',action='store_true',help='Render-only warmup, GPU mean, batched evidence and persistent geometry')
    args = parser.parse_args()
    assert args.command in ('plan','propose','collect','resume','audit','status')
    assert args.profile == 'quality'
    assert args.warmup_mode in ('readback','render-only')
    if not np.isfinite([args.duration,args.fps,args.speed,args.height,args.timeout,args.max_seconds]).all() or min(args.duration,args.fps,args.speed,args.height,args.timeout,args.max_seconds,args.count,args.candidates,args.floor_columns,args.max_bytes,args.minimum_free_bytes) <= 0:
        raise ValueError('Limits must be finite and positive')
    if args.command == 'plan':
        routes = [load_route(path) for path in (args.route or [])]
        print(json.dumps({'routes':len(routes),'positions':sum(len(r['samples']) for r in routes),
            'output':str(local(args.output)),'opens_simulator':False,
            'uncompressed_components_bytes':sum(len(r['samples']) for r in routes)*2*4*1920*1200*4,
            'limits':{'seconds':args.max_seconds,'bytes':args.max_bytes}},indent=2))
    elif args.command == 'propose':
        if not args.map:
            raise ValueError('--map required')
        with lock(Path(tempfile.gettempdir())/'spear-component-native-writer.lock'):
            propose(args)
    elif args.command in ('collect','resume'):
        if not args.route:
            raise ValueError('--route required')
        if len({Path(p).stem for p in args.route}) != len(args.route):
            raise ValueError('Route filenames in a batch must have unique stems')
        args.resume = args.command == 'resume'
        for path in args.route:
            item = copy.copy(args)
            item.route = path
            item.output = str(local(args.output)/Path(path).stem) if len(args.route) > 1 else args.output
            collect(item)
    elif args.command == 'audit':
        from component_sequence_audit import audit
        report = audit(args.output)
        if args.audit_report:
            write_json(local(args.audit_report),report)
        print(json.dumps(report))
    else:
        value = json.loads((Path(args.output)/'manifest.json').read_text())
        print(json.dumps({'status':value['status'],'completed':len(value['frames']),'requested':len(value['route']['samples'])}))


if __name__ == '__main__':
    main()
