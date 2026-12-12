# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Durable route queues for component collection, without an agent capture loop."""
import argparse
import contextlib
import datetime
import fcntl
from html import escape
import hashlib
import json
import os
from pathlib import Path
import shlex
import signal
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
TERMINAL = ('paused','complete','failed','interrupted')


def read(path, default=None):
    if path.is_file():
        return json.loads(path.read_text())
    else:
        return default


def atomic(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w') as stream:
        json.dump(value,stream,indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def job_directory(output):
    output = Path(output).expanduser().resolve()
    if output.is_relative_to('/mnt/share/nas'):
        raise ValueError('Use a local output directory')
    return output.with_name(output.name + '.job')


def process_identity(pid):
    try:
        stat = (Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()
        if stat[0] == 'Z':
            return None
        return {'pid':pid,'start_ticks':stat[19]}
    except (OSError,IndexError):
        return None


def live(identity):
    return bool(identity) and process_identity(identity['pid']) == identity


@contextlib.contextmanager
def lock(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a') as stream:
        try:
            fcntl.flock(stream,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Component job already has a live owner')
        yield


def publish(folder, state, status=None, **values):
    if status:
        state['status'] = status
    state.update(values)
    if state['status'] in TERMINAL:
        state['worker'] = None
    state['updated_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    atomic(folder/'job.json',state)
    dashboard(folder,state)
    with (folder/'events.jsonl').open('a') as stream:
        stream.write(json.dumps({'updated_utc':state['updated_utc'],'status':state['status'],
                                 'active_index':state.get('active_index'),'error':state.get('error')}) + '\n')


def dashboard(folder, state):
    payload = dict(state)
    payload['completed_sequences'] = sum(row.get('audit_passed',False) for row in state['sequences'])
    atomic(folder/'progress.json',payload)
    from component_sequence_dashboard import page, previews
    try:
        preview, images = previews(folder,state)
    except (OSError,ValueError,KeyError) as error:
        preview, images = {'error':str(error)}, []
    routes = []
    for row in state['sequences']:
        route = read(Path(row['route']),{})
        routes.append([[sample['pose']['location'][key]/100 for key in ('x','y')]
                       for sample in route.get('samples',[]) if 'pose' in sample])
    html = page(payload, preview, routes)
    targets = [folder]
    if state.get('dashboard_dir'):
        targets.append(Path(state['dashboard_dir']))
    for target in targets:
        target.mkdir(parents=True,exist_ok=True)
        if target != folder:
            atomic(target/'progress.json',payload)
            import shutil
            for image in images:
                temporary = target/(image.name + '.tmp')
                shutil.copyfile(image,temporary)
                temporary.replace(target/image.name)
        temporary = target/'index.html.tmp'
        temporary.write_text(html)
        temporary.replace(target/'index.html')


def route_specifications(paths, output):
    paths = [ Path(path).expanduser().resolve() for path in paths ]
    repeated_names = len({path.stem for path in paths}) != len(paths)
    result = []
    for index,path in enumerate(paths):
        data = path.read_bytes()
        route = json.loads(data)
        if not route.get('samples'):
            raise ValueError('Route has no samples')
        name = f'{index:03d}-{path.stem}' if repeated_names else path.stem
        target = output if len(paths) == 1 else output/name
        result.append({'route':str(path),'route_file_sha256':hashlib.sha256(data).hexdigest(),
                       'output':str(target),'requested_positions':len(route['samples']),
                       'environment':route.get('environment'),'status':'queued','audit_passed':False})
    return result


def split_options(options):
    budgets = {}
    capture = []
    index = 0
    while index < len(options):
        option,separator,value = options[index].partition('=')
        if option in ('--max-seconds','--max-bytes','--minimum-free-bytes'):
            if not separator:
                index += 1
                if index == len(options):
                    raise ValueError('Missing budget value for ' + option)
                value = options[index]
            budgets[option] = value
        else:
            capture.append(options[index])
        index += 1
    return capture,budgets


def resume_options(previous, requested):
    capture,budgets = split_options(previous)
    requested_capture,requested_budgets = split_options(requested)
    if requested_capture and requested_capture != capture:
        raise ValueError('Resume capture options changed')
    budgets.update(requested_budgets)
    return capture + [value for pair in budgets.items() for value in pair]


def create_job(output, routes, options, stop_after=None, resume=False, profile='quality', dashboard_dir=None):
    if profile != 'quality':
        raise ValueError('Only the validated quality profile is available')
    if stop_after is not None and stop_after <= 0:
        raise ValueError('stop-after must be positive')
    output = Path(output).expanduser().resolve()
    folder = job_directory(output)
    folder.mkdir(parents=True,exist_ok=True)
    specifications = route_specifications(routes,output)
    old = read(folder/'job.json')
    if old:
        if not resume:
            raise ValueError('Job exists; use resume-components')
        if live(old.get('worker')) or live(old.get('child')):
            raise ValueError('Component job already has a live owner')
        if old['status'] == 'queued' and not old.get('worker'):
            age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(old['updated_utc'])
            if age.total_seconds() < 30:
                raise ValueError('Queued worker is still starting; inspect its log before resuming')
        signature = lambda rows:[ (row['route'],row['route_file_sha256'],row['output']) for row in rows ]
        if signature(old['sequences']) != signature(specifications) or old['profile'] != profile:
            raise ValueError('Resume route, profile or capture options changed')
        state = old
        state['capture_options'] = resume_options(old['capture_options'],options)
        state['worker'] = None
        state['child'] = None
        state['stop_after'] = stop_after
        state['resume'] = True
        state['error'] = None
    else:
        state = {'contract':'spear.component_job.v1','status':'queued','output':str(output),
                 'profile':profile,'capture_options':options,'sequences':specifications,
                 'stop_after':stop_after,'resume':resume,'worker':None,'child':None,'error':None}
    state['dashboard_dir'] = str(Path(dashboard_dir).expanduser().resolve()) if dashboard_dir else state.get('dashboard_dir')
    if state['dashboard_dir'] and Path(state['dashboard_dir']).is_relative_to('/mnt/share/nas'):
        raise ValueError('Use a local dashboard directory')
    atomic(folder/'control.json',{})
    publish(folder,state,'queued')
    return folder


def command(folder, state, argv, logfile, progress=False):
    print(shlex.join(argv),flush=True)
    with logfile.open('a') as stream:
        stream.write(shlex.join(argv) + '\n')
        stream.flush()
        limits = dict(OPENCV_FOR_THREADS_NUM='2',OPENBLAS_NUM_THREADS='2',OMP_NUM_THREADS='2')
        state['thread_limits'] = limits
        child = subprocess.Popen(argv,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,env=dict(os.environ,**limits))
        try:
            state['child'] = process_identity(child.pid)
            refresh_resources(state)
            publish(folder,state)
            while True:
                try:
                    code = child.wait(timeout=30)
                    break
                except subprocess.TimeoutExpired:
                    if progress:
                        refresh_progress(folder,state)
                    else:
                        refresh_resources(state)
                        publish(folder,state)
        except BaseException:
            child.send_signal(signal.SIGINT)
            try:
                child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            raise
    publish(folder,state,child=None)
    if code:
        raise RuntimeError('Command failed with exit code ' + str(code) + '; see ' + str(logfile))


def refresh_resources(state):
    sample = {'sample_monotonic':time.monotonic(),'cpu_percent':None,'rss_bytes':0,'cpu_seconds':0.0,
              'gpu':{'status':'unavailable'},'processes':0,'peak_rss_bytes':state.get('resources',{}).get('peak_rss_bytes',0)}
    if state.get('child') and live(state['child']):
        pending = [state['child']['pid']]
        while pending:
            pid = pending.pop()
            base = Path('/proc')/str(pid)
            try:
                stats = (base/'stat').read_text().rsplit(')',1)[1].split()
                sample['cpu_seconds'] += (int(stats[11]) + int(stats[12]))/os.sysconf('SC_CLK_TCK')
                memory = next(line for line in (base/'status').read_text().splitlines() if line.startswith('VmRSS:'))
                sample['rss_bytes'] += int(memory.split()[1])*1024
                sample['processes'] += 1
                pending.extend(int(value) for value in (base/'task'/str(pid)/'children').read_text().split())
            except (OSError,StopIteration,IndexError,ValueError):
                continue
    previous = state.get('resources',{})
    if previous.get('child_identity') == state.get('child') and previous.get('sample_monotonic'):
        elapsed = sample['sample_monotonic'] - previous['sample_monotonic']
        delta = sample['cpu_seconds'] - previous['cpu_seconds']
        if elapsed > 0 and delta >= 0:
            sample['cpu_percent'] = round(100*delta/elapsed,2)
    sample['child_identity'] = state.get('child')
    sample['peak_rss_bytes'] = max(sample['rss_bytes'],sample['peak_rss_bytes'])
    sample['peak_rss_scope'] = 'Largest observed process-tree RSS sample, sampled every 30 seconds'
    try:
        sample['disk_free_bytes'] = shutil.disk_usage(job_directory(state['output']).parent).free
    except OSError:
        sample['disk_free_bytes'] = None
    try:
        argv = ['nvidia-smi','--query-gpu=utilization.gpu,memory.used,memory.total','--format=csv,noheader,nounits']
        result = subprocess.run(argv,capture_output=True,text=True,timeout=2,check=True)
        devices = []
        for line in result.stdout.splitlines():
            utilization,used,total = [float(value.strip()) for value in line.split(',')]
            devices.append({'utilization_percent':utilization,'memory_used_mib':used,'memory_total_mib':total})
        sample['gpu'] = {'status':'available','devices':devices,'scope':'Host GPUs including other workloads'}
    except (OSError,ValueError,subprocess.SubprocessError):
        pass
    state['resources'] = sample


def refresh_progress(folder, state):
    index = state.get('active_index')
    if index is None:
        return
    row = state['sequences'][index]
    manifest = read(Path(row['output'])/'manifest.json',{})
    row['committed_positions'] = len(manifest.get('frames',[]))
    row['manifest_status'] = manifest.get('status')
    phase = 'collecting' if manifest else 'initializing'
    telemetry = read(folder/'telemetry'/str(index)/'progress.json',{})
    if telemetry.get('phase') in ('initializing','collecting','draining'):
        phase = telemetry['phase']
    row['telemetry'] = telemetry
    refresh_resources(state)
    publish(folder,state,phase)


def run_job(folder, pipeline=None):
    folder = Path(folder)
    with lock(folder/'worker.lock'):
        state = read(folder/'job.json')
        if not state:
            raise ValueError('Job metadata missing')
        if state['status'] != 'queued':
            raise ValueError('Job is not queued')
        state['worker'] = process_identity(os.getpid())
        started_completed = 0
        pipeline = Path(pipeline or ROOT/'examples/flashlight/component_sequence_pipeline.py')
        try:
            for index,row in enumerate(state['sequences']):
                if hashlib.sha256(Path(row['route']).read_bytes()).hexdigest() != row['route_file_sha256']:
                    raise ValueError('Route file changed after queue creation')
                manifest_path = Path(row['output'])/'manifest.json'
                manifest = read(manifest_path,{})
                control = read(folder/'control.json',{})
                if control.get('pause_after') in ('position','sequence'):
                    publish(folder,state,'paused',active_index=None)
                    return
                if state['stop_after'] is not None and started_completed >= state['stop_after']:
                    publish(folder,state,'paused',active_index=None)
                    return
                sequence_started = time.monotonic()
                row['attempt_started_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
                row['timings'] = {'initialization_and_capture_seconds':0.0,'audit_seconds':0.0,'total_seconds':0.0}
                previously_audited = row['audit_passed'] and manifest.get('status') == 'complete'
                row['audit_passed'] = False
                publish(folder,state,'initializing',active_index=index)
                row['status'] = 'collecting'
                if manifest.get('status') != 'complete':
                    action = 'resume' if manifest else 'collect'
                    if manifest and not state['resume']:
                        raise ValueError('Output exists; use resume-components')
                    argv = [sys.executable,str(pipeline),action,'--output',row['output'],'--route',row['route'],
                            '--control-file',str(folder/'control.json'),'--telemetry-dir',str(folder/'telemetry'/str(index)),
                            '--profile',state['profile'],'--max-seconds','86400',*state['capture_options']]
                    command(folder,state,argv,folder/(str(index) + '-collect.log'),progress=True)
                row['timings']['initialization_and_capture_seconds'] = time.monotonic() - sequence_started
                manifest = read(manifest_path,{})
                row['committed_positions'] = len(manifest.get('frames',[]))
                if manifest.get('status') == 'paused':
                    row['timings']['total_seconds'] = time.monotonic() - sequence_started
                    row['status'] = 'paused'
                    publish(folder,state,'paused')
                    return
                if manifest.get('status') != 'complete' or len(manifest.get('frames',[])) != row['requested_positions']:
                    raise RuntimeError('Collector exited without a complete sequence')
                audit_started = time.monotonic()
                publish(folder,state,'auditing')
                report_path = folder/(str(index) + '-audit.json')
                if report_path.exists():
                    report_path.unlink()
                command(folder,state,[sys.executable,str(pipeline),'audit','--output',row['output'],
                                     '--audit-report',str(report_path)],folder/(str(index) + '-audit.log'))
                report = read(report_path,{})
                manifest_bytes = manifest_path.read_bytes()
                audited_manifest = json.loads(manifest_bytes)
                import clid_parent_checkpoint as parents
                semantic_sha256 = hashlib.sha256(parents.canonical_json(audited_manifest).encode()).hexdigest()
                if (report.get('complete') is not True or report.get('verified_frames') != row['requested_positions']
                    or audited_manifest.get('status') != 'complete'
                    or len(audited_manifest.get('frames',[])) != row['requested_positions']
                    or report.get('manifest_semantic_sha256') != semantic_sha256):
                    raise RuntimeError('Audit report does not prove the current complete sequence')
                row['audit_report'] = str(report_path)
                row['manifest_semantic_sha256'] = semantic_sha256
                row['timings']['audit_seconds'] = time.monotonic() - audit_started
                row['timings']['total_seconds'] = time.monotonic() - sequence_started
                row['status'] = 'complete'
                row['audit_passed'] = True
                row['manifest_sha256'] = hashlib.sha256(manifest_bytes).hexdigest()
                if not previously_audited:
                    started_completed += 1
                publish(folder,state,'collecting')
            publish(folder,state,'complete',active_index=None)
        except (KeyboardInterrupt,SystemExit):
            publish(folder,state,'interrupted',error='Worker interrupted',child=None)
            raise
        except BaseException as error:
            publish(folder,state,'failed',error=str(error),child=None)
            raise


def status(output):
    folder = job_directory(output)
    state = read(folder/'job.json')
    if not state:
        return None
    if state['status'] not in TERMINAL and state.get('worker') and not live(state['worker']):
        state['status'] = 'interrupted'
        state['error'] = 'Worker process is no longer live; resume the committed checkpoint'
    return state


def pause(output, after):
    if after not in ('position','sequence'):
        raise ValueError('Pause boundary must be position or sequence')
    folder = job_directory(output)
    state = read(folder/'job.json')
    if not state:
        raise ValueError('No managed component job at this output')
    atomic(folder/'control.json',{'pause_after':after,'requested_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})
    return {'pause_requested':after,'job_directory':str(folder),'status':state['status']}


def launch(output, routes, options, stop_after=None, resume=False, profile='quality', detached=False, dashboard_dir=None):
    folder = job_directory(output)
    with lock(folder/'launch.lock'):
        session = 'spear-components-' + hashlib.sha256(str(folder).encode()).hexdigest()[:12]
        if detached and subprocess.run(['tmux','has-session','-t',session],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode == 0:
            raise ValueError('Component job already has a tmux session')
        folder = create_job(output,routes,options,stop_after,resume,profile,dashboard_dir)
        if detached:
            argv = [sys.executable,str(Path(__file__).resolve()),'work','--job-dir',str(folder)]
            shell = shlex.join(argv) + ' >> ' + shlex.quote(str(folder/'worker.log')) + ' 2>&1'
            command_argv = ['tmux','new-session','-d','-s',session,'-c',str(ROOT),shell]
            print(shlex.join(command_argv),flush=True)
            try:
                subprocess.run(command_argv,check=True)
            except BaseException as error:
                state = read(folder/'job.json')
                publish(folder,state,'failed',error='Could not launch worker: ' + str(error))
                raise
            print(json.dumps({'status':'queued','session':session,'job_directory':str(folder)}))
        else:
            previous = signal.signal(signal.SIGTERM,interrupt_worker)
            try:
                run_job(folder)
            finally:
                signal.signal(signal.SIGTERM,previous)


def interrupt_worker(signum, frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command')
    parser.add_argument('--output')
    parser.add_argument('--route',nargs='+')
    parser.add_argument('--job-dir')
    parser.add_argument('--stop-after',type=int)
    parser.add_argument('--profile',default='quality')
    parser.add_argument('--detach',action='store_true')
    parser.add_argument('--dashboard-dir')
    parser.add_argument('--after',default='sequence')
    args,options = parser.parse_known_args()
    assert args.command in ('collect','resume','work','status','pause')
    if args.command == 'work':
        signal.signal(signal.SIGTERM,interrupt_worker)
        run_job(Path(args.job_dir))
    elif args.command == 'pause':
        print(json.dumps(pause(args.output,args.after),indent=2))
    elif args.command == 'status':
        result = status(args.output)
        if result is None:
            result = read(Path(args.output)/'manifest.json',{})
            result = {'status':result.get('status','not_started'),'completed':len(result.get('frames',[])),
                      'requested':len(result.get('route',{}).get('samples',[]))}
        print(json.dumps(result,indent=2))
    else:
        if not args.route or not args.output:
            parser.error('--route and --output are required')
        launch(args.output,args.route,options,args.stop_after,args.command == 'resume',args.profile,args.detach,args.dashboard_dir)


if __name__ == '__main__':
    main()
