# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Generated-map entrypoint for the standard component collector and audit."""
import argparse
import hashlib
from pathlib import Path
import shlex
import signal
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from world_studio import registry
import component_sequence_jobs as jobs
import component_sequence_pipeline as pipeline


def launch():
    parser=argparse.ArgumentParser()
    parser.add_argument('command')
    parser.add_argument('--output',required=True)
    parser.add_argument('--route',required=True)
    parser.add_argument('--profile',default='quality')
    parser.add_argument('--detach',action='store_true')
    args,options=parser.parse_known_args()
    registry.verify(pipeline.load_route(args.route)['environment'])
    folder=jobs.job_directory(args.output)
    with jobs.lock(folder/'launch.lock'):
        session='spear-components-'+hashlib.sha256(str(folder).encode()).hexdigest()[:12]
        folder=jobs.create_job(args.output,[args.route],options,resume=args.command=='resume',profile=args.profile)
        cmd=[sys.executable,str(Path(__file__).resolve()),'run-managed',str(folder)]
        if args.detach:
            cmd=['tmux','new-session','-d','-s',session,'-c',str(jobs.ROOT),shlex.join(cmd)+' >> '+shlex.quote(str(folder/'worker.log'))+' 2>&1']
        print(shlex.join(cmd),flush=True)
        subprocess.run(cmd,check=True)


if __name__=='__main__':
    registry.install()
    if sys.argv[1]=='run-managed':
        signal.signal(signal.SIGTERM,jobs.interrupt_worker)
        jobs.run_job(Path(sys.argv[2]),pipeline=Path(__file__).resolve())
    elif '--detach' in sys.argv:
        launch()
    else:
        pipeline.main()
