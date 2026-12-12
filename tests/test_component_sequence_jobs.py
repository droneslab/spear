# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
import shutil
import subprocess
import time
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import component_sequence_jobs as jobs


STUB = '''import argparse,hashlib,json,pathlib,sys
p=argparse.ArgumentParser()
p.add_argument('action');p.add_argument('--output');p.add_argument('--route');p.add_argument('--control-file');p.add_argument('--pause-during');p.add_argument('--profile');p.add_argument('--telemetry-dir');p.add_argument('--audit-report')
a,extra=p.parse_known_args();out=pathlib.Path(a.output);out.mkdir(parents=True,exist_ok=True)
if a.action=='audit':
 m=json.loads((out/'manifest.json').read_text())
 if m['route'].get('audit_fail'):sys.exit(4)
 report={'complete':m['status']=='complete' and len(m['frames'])==len(m['route']['samples']),'verified_frames':len(m['frames']),'manifest_semantic_sha256':hashlib.sha256(json.dumps(m,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()}
 if m['route'].get('incomplete_audit_report'):report['complete']=False
 if a.audit_report and not m['route'].get('missing_audit_report'):pathlib.Path(a.audit_report).write_text(json.dumps(report))
 if m['route'].get('mutate_after_audit'):
  m['post_audit_mutation']=True;(out/'manifest.json').write_text(json.dumps(m))
 (out/'audited').write_text('yes')
else:
 route=json.loads(pathlib.Path(a.route).read_text())
 if route.get('fail'):sys.exit(3)
 status='complete';frames=route['samples']
 if a.action=='collect' and a.pause_during:
  pathlib.Path(a.control_file).write_text(json.dumps({'pause_after':a.pause_during}))
  if a.pause_during=='position':status='paused';frames=frames[:1]
 (out/'manifest.json').write_text(json.dumps({'status':status,'frames':frames,'route':route}))
'''


class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root/'capture'
        self.pipeline = self.root/'pipeline.py'
        self.pipeline.write_text(STUB)

    def route(self, name='one', **values):
        p = self.root/(name + '.json')
        p.write_text(json.dumps(dict(environment='sewer',samples=[{'index':0},{'index':1}],**values)))
        return p

    def run_job(self, routes, options=None, **values):
        folder = jobs.create_job(self.output,routes,options or [],**values)
        jobs.run_job(folder,self.pipeline)
        return jobs.read(folder/'job.json')

    def test_complete_foreground_job_audits_and_publishes_dashboard(self):
        state = self.run_job([self.route()])
        self.assertEqual(state['status'],'complete')
        self.assertTrue(state['sequences'][0]['audit_passed'])
        self.assertTrue((self.output/'audited').is_file())
        timing = state['sequences'][0]['timings']
        self.assertGreaterEqual(timing['total_seconds'],timing['initialization_and_capture_seconds'] + timing['audit_seconds'])
        self.assertGreater(timing['audit_seconds'],0)
        folder = jobs.job_directory(self.output)
        self.assertEqual(jobs.read(folder/'progress.json')['completed_sequences'],1)
        self.assertIn('complete',(folder/'index.html').read_text())

    def test_stop_after_one_never_launches_second_and_resume_advances(self):
        one,two,three = self.route('one'),self.route('two'),self.route('three')
        state = self.run_job([one,two,three],stop_after=1)
        self.assertEqual(state['status'],'paused')
        self.assertFalse((self.output/'two').exists())
        state = self.run_job([one,two,three],stop_after=1,resume=True)
        self.assertEqual(state['status'],'paused')
        self.assertTrue((self.output/'two/audited').exists())
        self.assertFalse((self.output/'three').exists())
        state = self.run_job([one,two,three],resume=True)
        self.assertEqual(state['status'],'complete')

    def test_position_pause_is_resumable_and_does_not_audit_partial(self):
        route = self.route()
        state = self.run_job([route],['--pause-during','position'])
        self.assertEqual(state['status'],'paused')
        self.assertFalse((self.output/'audited').exists())
        state = self.run_job([route],['--pause-during','position'],resume=True)
        self.assertEqual(state['status'],'complete')
        self.assertTrue((self.output/'audited').exists())

    def test_sequence_pause_audits_current_before_holding_next(self):
        state = self.run_job([self.route('one'),self.route('two')],['--pause-during','sequence'])
        self.assertEqual(state['status'],'paused')
        self.assertTrue((self.output/'one/audited').exists())
        self.assertFalse((self.output/'two').exists())

    def test_failed_collection_never_launches_next(self):
        with self.assertRaises(RuntimeError):
            self.run_job([self.route('one',fail=True),self.route('two')])
        self.assertEqual(jobs.status(self.output)['status'],'failed')
        self.assertFalse((self.output/'two').exists())

    def test_failed_audit_is_not_marked_complete(self):
        with self.assertRaises(RuntimeError):
            self.run_job([self.route(audit_fail=True)])
        state = jobs.status(self.output)
        self.assertEqual(state['status'],'failed')
        self.assertFalse(state['sequences'][0]['audit_passed'])

    def test_exit_zero_incomplete_audit_report_cannot_accept_sequence(self):
        with self.assertRaises(RuntimeError):
            self.run_job([self.route(incomplete_audit_report=True)])
        state = jobs.status(self.output)
        self.assertEqual(state['status'],'failed')
        self.assertFalse(state['sequences'][0]['audit_passed'])

    def test_manifest_changed_after_audit_cannot_accept_sequence(self):
        with self.assertRaises(RuntimeError):
            self.run_job([self.route(mutate_after_audit=True)])
        state = jobs.status(self.output)
        self.assertEqual(state['status'],'failed')
        self.assertFalse(state['sequences'][0]['audit_passed'])

    def test_exit_zero_missing_report_cannot_accept_sequence(self):
        with self.assertRaises(RuntimeError):
            self.run_job([self.route(missing_audit_report=True)])
        self.assertFalse(jobs.status(self.output)['sequences'][0]['audit_passed'])

    def test_pipeline_cli_writes_bound_atomic_audit_report(self):
        from spear_component_sequence import CONTRACT
        import clid_parent_checkpoint as parents
        import hashlib
        self.output.mkdir()
        manifest = {'contract':CONTRACT,'status':'complete','route':{'samples':[{}]},
                    'frames':[{'index':0,'timestamp_ns':0,'artifacts':{}}]}
        (self.output/'manifest.json').write_text(json.dumps(manifest))
        path = self.root/'proof/audit.json'
        pipeline = Path(jobs.__file__).with_name('component_sequence_pipeline.py')
        subprocess.run([sys.executable,str(pipeline),'audit','--output',str(self.output),
                        '--audit-report',str(path)],capture_output=True,text=True,check=True)
        report = json.loads(path.read_text())
        self.assertIs(report['complete'],True)
        self.assertEqual(report['verified_frames'],1)
        self.assertEqual(report['manifest_semantic_sha256'],hashlib.sha256(parents.canonical_json(manifest).encode()).hexdigest())
        self.assertFalse(path.with_suffix('.json.tmp').exists())

    def test_changed_route_and_options_reject_resume(self):
        route = self.route()
        self.run_job([route])
        route.write_text(route.read_text() + '\n')
        with self.assertRaises(ValueError):
            jobs.create_job(self.output,[route],[],resume=True)
        with self.assertRaises(ValueError):
            jobs.create_job(self.output,[route],['--max-seconds','100'],resume=True)

    def test_resume_inherits_recipe_and_allows_budget_overrides(self):
        result = jobs.resume_options(['--rig','/tmp/rig','--max-seconds','10'],['--max-seconds=20'])
        self.assertEqual(result,['--rig','/tmp/rig','--max-seconds','20'])
        self.assertEqual(jobs.resume_options(['--rig','/tmp/rig'],[]),['--rig','/tmp/rig'])
        with self.assertRaises(ValueError):
            jobs.resume_options(['--rig','/tmp/rig'],['--rig','/tmp/other'])

    def test_stale_worker_identity_reports_interrupted(self):
        folder = jobs.create_job(self.output,[self.route()],[])
        state = jobs.read(folder/'job.json')
        state.update(status='collecting',worker={'pid':999999999,'start_ticks':'1'})
        jobs.atomic(folder/'job.json',state)
        self.assertEqual(jobs.status(self.output)['status'],'interrupted')
        self.assertEqual(jobs.read(folder/'job.json')['status'],'collecting')

    def test_duplicate_owner_and_invalid_profile_are_rejected(self):
        route = self.route()
        folder = jobs.create_job(self.output,[route],[])
        state = jobs.read(folder/'job.json')
        state['worker'] = jobs.process_identity(__import__('os').getpid())
        jobs.atomic(folder/'job.json',state)
        with self.assertRaises(ValueError):
            jobs.create_job(self.output,[route],[],resume=True)
        with self.assertRaises(ValueError):
            jobs.create_job(self.root/'other',[route],[],profile='fast')
        with jobs.lock(folder/'worker.lock'):
            with self.assertRaises(ValueError):
                jobs.run_job(folder,self.pipeline)

    def test_orphan_live_child_blocks_resume(self):
        route = self.route()
        folder = jobs.create_job(self.output,[route],[])
        state = jobs.read(folder/'job.json')
        state.update(status='collecting',child=jobs.process_identity(__import__('os').getpid()))
        jobs.atomic(folder/'job.json',state)
        with self.assertRaises(ValueError):
            jobs.create_job(self.output,[route],[],resume=True)

    def test_queued_startup_reservation_blocks_immediate_duplicate(self):
        route = self.route()
        jobs.create_job(self.output,[route],[])
        with self.assertRaises(ValueError):
            jobs.create_job(self.output,[route],[],resume=True)

    def test_pause_command_updates_only_control_file(self):
        folder = jobs.create_job(self.output,[self.route()],[])
        before = (folder/'job.json').read_bytes()
        jobs.pause(self.output,'sequence')
        self.assertEqual(jobs.read(folder/'control.json')['pause_after'],'sequence')
        self.assertEqual((folder/'job.json').read_bytes(),before)

    def test_detached_launch_quotes_and_uses_tmux(self):
        route = self.route('route with spaces')
        with mock.patch.object(jobs.subprocess,'run') as run:
            run.side_effect = [mock.Mock(returncode=1),mock.Mock(returncode=0)]
            jobs.launch(self.output,[route],[],detached=True)
        argv = run.call_args_list[-1].args[0]
        self.assertEqual(argv[:3],['tmux','new-session','-d'])
        self.assertIn('component_sequence_jobs.py work --job-dir',argv[-1])

    @unittest.skipUnless(shutil.which('tmux'),'tmux unavailable')
    def test_real_detached_worker_finishes_without_caller(self):
        scripts = self.root/'mini/examples/flashlight'
        scripts.mkdir(parents=True)
        shutil.copy2(Path(jobs.__file__),scripts/'component_sequence_jobs.py')
        shutil.copy2(Path(jobs.__file__).with_name('component_sequence_dashboard.py'),scripts/'component_sequence_dashboard.py')
        (scripts/'clid_parent_checkpoint.py').write_text('import json\ndef canonical_json(value):\n return json.dumps(value,sort_keys=True,separators=(\",\",\":\"),allow_nan=False)\n')
        (scripts/'component_sequence_pipeline.py').write_text(STUB)
        route = self.route()
        result = subprocess.run([sys.executable,str(scripts/'component_sequence_jobs.py'),'collect',
                                 '--route',str(route),'--output',str(self.output),'--detach'],
                                capture_output=True,text=True,check=True)
        launched = json.loads(result.stdout.splitlines()[-1])
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                state = jobs.status(self.output)
                if state and state['status'] in jobs.TERMINAL:
                    break
                time.sleep(.05)
            self.assertEqual(state['status'],'complete')
            self.assertTrue(state['sequences'][0]['audit_passed'])
            self.assertTrue((self.output/'audited').is_file())
        finally:
            subprocess.run(['tmux','kill-session','-t',launched['session']],
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    def test_resources_sample_process_tree_and_optional_gpu(self):
        state = {'output':str(self.output),'child':jobs.process_identity(__import__('os').getpid())}
        with mock.patch.object(jobs.subprocess,'run',return_value=mock.Mock(stdout='40, 128, 256\n')):
            jobs.refresh_resources(state)
        resources = state['resources']
        self.assertGreater(resources['rss_bytes'],0)
        self.assertGreaterEqual(resources['peak_rss_bytes'],resources['rss_bytes'])
        self.assertEqual(resources['gpu']['devices'][0]['memory_used_mib'],128)
        self.assertGreater(resources['disk_free_bytes'],0)
        with mock.patch.object(jobs.subprocess,'run',side_effect=FileNotFoundError):
            jobs.refresh_resources(state)
        self.assertEqual(state['resources']['gpu']['status'],'unavailable')

    def test_nas_writes_are_rejected(self):
        with self.assertRaises(ValueError):
            jobs.job_directory('/mnt/share/nas/blocked')

    def test_same_route_filenames_have_distinct_ordered_outputs(self):
        first = self.route()
        second = self.root/'another-map'/first.name
        second.parent.mkdir()
        second.write_bytes(first.read_bytes())
        state = self.run_job([first,second])
        self.assertEqual(state['status'],'complete')
        self.assertTrue((self.output/'000-one/manifest.json').is_file())
        self.assertTrue((self.output/'001-one/manifest.json').is_file())
        self.assertNotEqual(state['sequences'][0]['output'],state['sequences'][1]['output'])


if __name__ == '__main__':
    unittest.main()
