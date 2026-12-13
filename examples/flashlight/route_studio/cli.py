# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Start Route Studio and enqueue its persistent map, proposal and preview jobs."""

import argparse
import hashlib
import json
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'examples/flashlight'))
from route_studio.store import Store, DEFAULT_ROOT, now
from route_studio import operations,ledger


def _environment(value):
    return 'shopping_mall_scene' if value == 'mall' else value


def _latest_map(store, environment, identifier=None):
    environment = _environment(environment)
    maps = [ value for value in store.all('maps') if _environment(value.get('environment', '')) == environment ]
    if identifier is not None:
        maps = [ value for value in maps if value['id'] == identifier ]
    if not maps:
        raise ValueError(f'No cached map for {environment}; run spear sequence build-map {environment} first')
    return max(maps, key=lambda value:value.get('updated_utc', value.get('created_utc', '')))


def _route(store, source):
    if source is None:
        raise ValueError('preview requires --route FILE or Studio route ID')
    path = Path(source).expanduser()
    if not path.is_file():
        return store.get('routes', source)
    value = json.loads(path.read_text())
    payload = { key:item for key,item in value.items() if key != 'sha256' }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    if value.get('contract') != 'spear.component_route.v1' or value.get('sha256') != digest:
        raise ValueError('Route contract/checksum mismatch')
    for row in store.all('routes'):
        if row['sha256'] == digest:
            return row
    mapping = _latest_map(store, value['environment'])
    if mapping.get('map_sha256') and value.get('map_sha256') != mapping['map_sha256']:
        raise ValueError('Imported route map hash differs from the measured Studio map')
    from route_studio.planner import DEFAULTS, motion_metrics
    identifier = 'route-' + uuid.uuid4().hex[:12]
    folder = store.root/'routes'/identifier
    folder.mkdir()
    destination = folder/(digest + '.json')
    print(f'Writing {destination}', flush=True)
    destination.write_text(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n')
    config = dict(DEFAULTS)
    config.update(value.get('planner_config', {}))
    for key in ('duration_seconds', 'fps', 'speed_mps', 'camera_height_m'):
        config[key] = value[key]
    points = [ [sample['pose']['location'][axis]/100.0 for axis in 'xy'] for sample in value['samples'] ]
    return store.save('routes', {'id':identifier, 'map_id':mapping['id'], 'environment':value['environment'],
                                'state':'proposed', 'document_path':str(destination), 'sha256':digest, 'version':1,
                                'metrics':motion_metrics(value['samples'], value['fps']), 'score':0.0,
                                'score_components':{}, 'shortlisted':False,
                                'polyline':points[::max(1,len(points)//200)], 'config':config,
                                'validation':{}, 'approval':None, 'preview':None, 'created_utc':now(),
                                'imported_from':str(path.resolve())})


def _run(argv, **kwargs):
    print(shlex.join(argv), flush=True)
    return subprocess.run(argv, **kwargs)


def _has_session(name):
    return _run(['tmux','has-session','-t',name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def _available_port(host, requested):
    for port in range(requested, requested + 100) if requested else [0]:
        with socket.socket() as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                server.bind((host,port))
                return server.getsockname()[1]
            except OSError:
                continue
    raise ValueError('No available Studio port near ' + str(requested))


def _start(args):
    store = Store(args.root)
    options=ledger.settings(store.root)['server']
    endpoint_path = store.root/'endpoint.json'
    day=time.strftime('%Y%m%d',time.gmtime())
    if not any((store.root/'backups').glob('daily-'+day+'*.sqlite3')):
        store.backup('daily-'+day)
    endpoint = json.loads(endpoint_path.read_text()) if endpoint_path.is_file() else {}
    worker_session,web_session = operations.names(store)
    web_running = _has_session(web_session)
    host=args.host or options['host']
    if web_running and endpoint.get('host'):
        host=endpoint['host']
    elif host=='tailscale':
        host=subprocess.check_output(['tailscale','ip','-4'],text=True).strip().splitlines()[0]
    port=args.port if args.port is not None else int(options['port'])
    if web_running:
        host = endpoint.get('host', host)
        port = endpoint.get('port', port)
    else:
        port = _available_port(host, port)
    for session,tail in ((worker_session,['worker']), (web_session,['serve','--host',host,'--port',str(port)])):
        if (web_running if session == web_session else _has_session(session)):
            continue
        argv = [sys.executable,'-u',str(Path(__file__).resolve()),*tail,'--root',str(store.root)]
        logfile=store.root/'logs'/(session+'.log')
        if logfile.exists() and logfile.stat().st_size>50*1024**2:
            logfile.replace(logfile.with_suffix('.log.1'))
        command = ('env OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 OPENCV_FOR_THREADS_NUM=2 '
                   + shlex.join(argv) + ' >> ' + shlex.quote(str(store.root/'logs'/(session + '.log'))) + ' 2>&1')
        _run(['tmux','new-session','-d','-s',session,'-c',str(ROOT),command], check=True)
    url = f'http://{host}:{port}/'
    deadline = time.monotonic() + 15
    while True:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    break
        except (OSError, urllib.error.URLError):
            pass
        if time.monotonic() >= deadline:
            raise ValueError('Studio did not become reachable at ' + url + '; inspect ' + str(store.root/'logs'))
        time.sleep(0.2)
    endpoint = {'host':host, 'port':port, 'url':url, 'root':str(store.root),
                'worker_session':worker_session, 'web_session':web_session, 'verified_utc':now()}
    print(f'Writing {endpoint_path}', flush=True)
    endpoint_path.write_text(json.dumps(endpoint, indent=2) + '\n')
    print('Route Studio ' + url, flush=True)
    return endpoint


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('command')
    parser.add_argument('--root', default=DEFAULT_ROOT)
    parser.add_argument('--host')
    parser.add_argument('--port', type=int)
    parser.add_argument('--job-id')
    parser.add_argument('--env', default='sewer')
    parser.add_argument('--map-id')
    parser.add_argument('--route')
    parser.add_argument('--light-percent', type=float, default=50)
    parser.add_argument('--output-dir')
    parser.add_argument('--motion-profile', default='slam')
    parser.add_argument('--duration', '--duration-seconds', dest='duration_seconds', type=float)
    parser.add_argument('--fps', '--sample-rate-hz', dest='fps', type=float)
    parser.add_argument('--count', '--shortlist-count', dest='count', type=int)
    parser.add_argument('--candidates', '--candidate-count', dest='candidates', type=int)
    parser.add_argument('--height', '--camera-height-m', dest='camera_height_m', type=float)
    parser.add_argument('--speed', '--speed-mps', dest='speed_mps', type=float)
    parser.add_argument('--min-speed-mps', type=float)
    parser.add_argument('--max-yaw-rate-deg-s', type=float)
    parser.add_argument('--max-yaw-accel-deg-s2', type=float)
    parser.add_argument('--max-accel-mps2', type=float)
    parser.add_argument('--min-turn-radius-m', type=float)
    parser.add_argument('--preferred-turn-radius-m', type=float)
    parser.add_argument('--seed', type=int)
    parser.add_argument('--start', '--start-m', dest='start_m', type=float, nargs=2)
    parser.add_argument('--heading', '--heading-deg', dest='heading_deg', type=float)
    parser.add_argument('--waypoint', type=float, nargs=2, action='append', default=[])
    parser.add_argument('--waypoints', type=json.loads, default=[])
    parser.add_argument('--layer', '--layer-id', dest='layer_id', type=int)
    parser.add_argument('--region',dest='region_id',type=int)
    parser.add_argument('--resolution-m', type=float)
    parser.add_argument('--deadline-seconds', type=float)
    parser.add_argument('--max-fine-cells', type=int)
    parser.add_argument('--max-columns',type=int)
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args(argv)
    if Path(args.root).resolve()==Path(DEFAULT_ROOT) and not Path('/mnt/share/local').is_mount():
        raise ValueError('Dataset volume /mnt/share/local is not mounted')
    if args.command in ('doctor','status','stop','restart','backup'):
        store=Store(args.root)
        if args.command=='backup':
            return store.backup()
        if args.command in ('doctor','status'):
            print(json.dumps(operations.status(store,args.command=='doctor'),indent=2))
            return
        operations.stop(store)
        if args.command=='stop':
            return
        return _start(args)
    if args.command == 'worker':
        from route_studio.worker import run
        return run(args.root)
    elif args.command == 'run-job':
        from route_studio.worker import execute
        store = Store(args.root)
        return execute(store,store.get('jobs',args.job_id))
    elif args.command == 'serve':
        import uvicorn
        from route_studio.api import create_app
        return uvicorn.run(create_app(args.root), host=args.host or '127.0.0.1', port=args.port or 8782, log_level='warning')
    elif args.command == 'start':
        return _start(args)
    elif args.command == 'build-map':
        config = { key:getattr(args,key) for key in ('resolution_m','deadline_seconds','max_fine_cells') if getattr(args,key) is not None }
        if args.max_columns is not None:
            config['max_columns']=args.max_columns
        if args.force:
            config['force'] = True
        job = Store(args.root).enqueue('map', environment=_environment(args.env), config=config)
    elif args.command == 'propose':
        if args.motion_profile != 'slam':
            raise ValueError('Route Studio supports --motion-profile slam')
        from route_studio.planner import DEFAULTS, _configuration
        store = Store(args.root)
        mapping = _latest_map(store, args.env, args.map_id)
        config = ledger.settings(store.root)['planner']
        config['seed']=None
        config.update({key:getattr(args,key) for key in DEFAULTS if getattr(args,key) is not None})
        config.update(start_m=args.start_m, heading_deg=args.heading_deg, waypoints=args.waypoints + args.waypoint)
        if args.layer_id is not None:
            config['layer_id'] = args.layer_id
        if args.region_id is not None:
            config['region_id'] = args.region_id
        if config['seed'] is None:
            import secrets
            config['seed']=secrets.randbits(32)
        config = _configuration(config)
        arguments = {'map_id':mapping['id'], 'config':config, 'constraints':{}}
        if args.output_dir is not None:
            output = Path(args.output_dir).expanduser().resolve()
            if output.is_relative_to('/mnt/share/nas'):
                raise ValueError('Use local proposal storage')
            arguments['output_dir'] = str(output)
        job = store.enqueue('propose', **arguments)
    elif args.command in ('preview','preview-route'):
        if not 0 <= args.light_percent <= 100:
            raise ValueError('Light percentage must be within 0..100')
        store = Store(args.root)
        row = _route(store,args.route)
        dependencies = []
        if row.get('validation',{}).get('route_sha256') != row['sha256']:
            dependencies = [store.enqueue('validate', route_id=row['id'])['id']]
        job = store.enqueue('preview', route_id=row['id'], light_percent=args.light_percent, depends_on=dependencies)
    else:
        raise ValueError('Unknown Studio command')
    print(json.dumps(job), flush=True)
    return job


if __name__ == '__main__':
    main()
