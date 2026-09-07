"""Persistent single-attempt limits and an external, owned-process watchdog."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

GIB = 1024**3
LIMITS = dict(total_seconds=5400, calibration_seconds=1800,
              calibration_bytes=12*GIB, total_bytes=60*GIB,
              free_floor_bytes=100*GIB, candidates=3)
STAGES = dict(asset=180, wall=300, fit=300, static=900, sequence=1500, finalize=1200)


def effective_limits(data):
    limits=dict(LIMITS)
    for key,value in data.get('limits',{}).items():
        if key not in LIMITS or not isinstance(value,(int,float)) or value<0:
            raise ValueError('Ledger limits must not exceed configured ceilings')
        if (key=='free_floor_bytes' and value<LIMITS[key]) or (key!='free_floor_bytes' and value>LIMITS[key]):
            raise ValueError('Ledger limits must not relax configured guards')
        limits[key]=value
    return limits


def allocated_bytes(root):
    """Do not follow links into baselines or count hardlinks twice."""
    total, seen = 0, set()
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            stat = (Path(base)/name).lstat()
            key = (stat.st_dev, stat.st_ino)
            if key not in seen:
                seen.add(key)
                total += stat.st_blocks*512
    return total


def save(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, indent=2)+'\n')
    temp.replace(path)


def check(data, root, now=None):
    limits=effective_limits(data)
    now = time.time() if now is None else now
    if now >= data['started_at'] + limits['total_seconds']:
        raise RuntimeError('Attempt deadline exhausted; explicit new authorization required')
    if allocated_bytes(root) >= limits['total_bytes']:
        raise RuntimeError('Attempt storage limit reached')
    if allocated_bytes(root/'calibration') >= limits['calibration_bytes']:
        raise RuntimeError('Calibration storage limit reached')
    if shutil.disk_usage(root).free < limits['free_floor_bytes']:
        raise RuntimeError('Free-space floor reached')


def stop_group(process):
    # start_new_session makes the subprocess PID its owned process-group ID.
    for sig, grace in ((signal.SIGINT, 5), (signal.SIGTERM, 3), (signal.SIGKILL, 1)):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            break
        deadline = time.monotonic()+grace
        while time.monotonic() < deadline:
            process.poll()
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                return
            time.sleep(.1)
    process.wait(timeout=5)


def run(root, stage, command, candidate=False, reserve_bytes=0):
    root = Path(root).resolve()
    if not command or stage not in STAGES:
        raise ValueError('Stage and command required')
    path = root/'budget.json'
    with (root/'watchdog.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data = json.loads(path.read_text())
        if data.get('status')=='diagnostics_complete':
            raise RuntimeError('Completed diagnostic attempt cannot restart')
        limits=effective_limits(data)
        if data.get('diagnostic_only') and (stage not in ('fit','finalize') or candidate):
            raise RuntimeError('Diagnostic authorization excludes engine/render/production stages')
        if data.get('bounded_implementation') and stage in ('static','sequence'):
            raise RuntimeError('Bounded implementation excludes production captures')
        if data.get('status') == 'stopped_failed_validation' and stage != 'finalize':
            raise RuntimeError('Validation gate failed; only evidence finalization is allowed')
        check(data, root)
        if reserve_bytes < 0 or allocated_bytes(root)+reserve_bytes > limits['total_bytes']:
            raise RuntimeError('Insufficient attempt storage reservation')
        if shutil.disk_usage(root).free-reserve_bytes < limits['free_floor_bytes']:
            raise RuntimeError('Reservation violates free-space floor')
        if candidate and data['candidate_count'] >= limits['candidates']:
            raise RuntimeError('Engine candidate limit reached')
        now = time.time()
        deadline = min(now+STAGES[stage], data['started_at']+limits['total_seconds'])
        if stage in ('asset', 'wall', 'fit'):
            deadline = min(deadline, data['started_at']+limits['calibration_seconds'])
        # Total fitting/finalization allowance survives multiple invocations.
        if stage in ('fit', 'finalize'):
            used = sum(j.get('elapsed_seconds', 0) for j in data['jobs'] if j['stage']==stage)
            deadline = min(deadline, now+STAGES[stage]-used)
        if deadline <= now:
            raise RuntimeError('Stage allowance exhausted')
        job = dict(stage=stage, command=command, started_at=now, deadline=deadline,
                   status='starting', reserved_bytes=reserve_bytes)
        data['jobs'].append(job)
        data['candidate_count'] += int(candidate)
        save(path, data)
        log_path = root/f'job-{len(data["jobs"]):03d}.log'
        process = None
        previous_term = signal.getsignal(signal.SIGTERM)
        def interrupted(signum, frame):
            raise KeyboardInterrupt(f'Watchdog received signal {signum}')
        signal.signal(signal.SIGTERM, interrupted)
        try:
            with log_path.open('xb') as log:
                process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                           start_new_session=True)
                job.update(pid=process.pid, status='running', log=str(log_path))
                save(path, data)
                while process.poll() is None:
                    check(data, root)
                    if time.time() >= deadline:
                        raise RuntimeError('Stage deadline reached')
                    if log_path.stat().st_size > 32*1024**2:
                        raise RuntimeError('Log exceeds 32 MiB cap')
                    time.sleep(1)
                job.update(returncode=process.returncode,
                           status='complete' if process.returncode==0 else 'failed')
        except BaseException as exc:
            job.update(status='stopped', error=str(exc))
            raise
        finally:
            try:
                if process is not None:
                    stop_group(process)  # also remove descendants left by an exited parent
            finally:
                job['elapsed_seconds'] = time.time()-now
                save(path, data)
                signal.signal(signal.SIGTERM, previous_term)
        return job['returncode']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--initialize-start', type=float)
    parser.add_argument('--diagnostic-only',action='store_true')
    parser.add_argument('--bounded-implementation',action='store_true')
    parser.add_argument('--stage', choices=STAGES)
    parser.add_argument('--candidate', action='store_true')
    parser.add_argument('--reserve-gib', type=float, default=0)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.initialize_start is not None:
        root = args.root.resolve()
        allowed = Path('/mnt/share/local/eph/infinigen-worlds/_spear_capture_validation')
        if allowed not in root.parents or args.initialize_start > time.time():
            raise ValueError('Require local run subdirectory and non-future start')
        root.mkdir(exist_ok=False)
        (root/'calibration').mkdir()
        limits=dict(LIMITS)
        if args.diagnostic_only or args.bounded_implementation:
            limits.update(total_seconds=1800,calibration_bytes=2*GIB,total_bytes=2*GIB,
                          candidates=0 if args.diagnostic_only else 3)
        save(root/'budget.json', dict(started_at=args.initialize_start, limits=limits,
             diagnostic_only=args.diagnostic_only,bounded_implementation=args.bounded_implementation,
             candidate_count=0, jobs=[], status='active'))
    else:
        command = args.command[1:] if args.command[:1]==['--'] else args.command
        raise SystemExit(run(args.root, args.stage, command, args.candidate,
                             int(args.reserve_gib*GIB)))
