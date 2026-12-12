# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import dataclasses
import json
import multiprocessing
import os
from pathlib import Path
import queue
import tempfile
import threading
import unittest
from unittest import mock

import numpy as np

from examples.flashlight import clid_sim_capture as capture
import clid_encoding_pipeline as pipeline
import clid_parent_checkpoint as parents
import sequence_sampling
import test_clid_parent_capture as fixtures


def event_writer(parameters, requests, responses, cancelled, parent_pid):
    """Exercise the real spawn/IPC protocol without inheriting patched state."""
    started = parameters['cpu_started']
    producing = parameters['second_power_produced']
    finished = parameters['first_power_finished']
    responses.put({'event':'ready','worker_pid':os.getpid()})
    try:
        first = True
        while not cancelled.is_set() and os.getppid() == parent_pid:
            try:
                request = requests.get(timeout=0.2)
            except queue.Empty:
                continue
            if request.get('stop'):
                return
            if first:
                started.set()
                # Timeout is a deadlock guard, not a throughput assertion.
                if not producing.wait(15):
                    raise RuntimeError('Producer never overlapped the first writer task')
                first = False
                finished.set()
            responses.put({'event':'done','job_id':request['job_id'],
                           'worker_pid':os.getpid(),'stage_seconds':{'probe_completed':1}})
    except BaseException as error:
        responses.put({'event':'error','error_type':type(error).__name__,'error':str(error)})


class ClidEncodingOverlapTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ClidParentCaptureTests()

    def run_capture(self, writer, overlap, session=None, temporal_qa=False):
        return capture._capture_one_scene(
            object() if session is None else session,writer,capture.dataset.EnvironmentSpec.from_id('sewer'),'pilot-000001',
            self.fixture.pose(),capture.CapturePolicy(),pose_source='automatic_scene_discovery',
            provenance={'candidate_id':'candidate-1'},overlap_encoding=overlap,temporal_qa=temporal_qa)

    def test_full_sweep_serial_and_spawned_writer_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as serial_directory, tempfile.TemporaryDirectory() as parallel_directory:
            spec = self.fixture.spec(full=True)
            serial_writer = capture.dataset.DatasetWriter(serial_directory,spec=spec)
            parallel_writer = capture.dataset.DatasetWriter(parallel_directory,spec=spec)
            producer_pid = os.getpid()
            producer_thread = threading.get_ident()
            def mean(session, pose, power, samples):
                self.assertEqual(os.getpid(),producer_pid)
                self.assertEqual(threading.get_ident(),producer_thread)
                return self.fixture.mean(session,pose,power,samples)
            with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean):
                serial = self.run_capture(serial_writer,False)
                parallel = self.run_capture(parallel_writer,True)
            first = json.loads((serial/'scene.json').read_text())
            second = json.loads((parallel/'scene.json').read_text())
            self.assertEqual(first['captures'],second['captures'])
            self.assertEqual(first['parent_checkpoints'],second['parent_checkpoints'])
            self.assertEqual(len(first['captures']),440)
            for row in first['captures']:
                self.assertEqual((serial/row['path']).read_bytes(),(parallel/row['path']).read_bytes())
                self.assertEqual((serial/row['sidecar']).read_bytes(),(parallel/row['sidecar']).read_bytes())
            for power in range(0,101,10):
                directory = f'linear_parents/P{power/100.0:.2f}'
                for name in ('parent.json','left.npy','right.npy'):
                    self.assertEqual((serial/directory/name).read_bytes(),(parallel/directory/name).read_bytes())
            self.assertEqual(parents.audit_parent_checkpoints(parallel,second,spec),[])
            self.assertEqual(capture.dataset.audit_scene(parallel,spec,strict=True)['array_count'],440)

    def test_spawned_cpu_owner_allows_second_production_before_first_writer_completes(self):
        context = multiprocessing.get_context('spawn')
        started = context.Event()
        producing = context.Event()
        finished = context.Event()
        timings = []
        parameters = {'identity_sha256':'test-identity', 'cpu_started':started,
                      'second_power_produced':producing,'first_power_finished':finished}
        encoding = pipeline.ProcessPowerEncodingPipeline(parameters,timing_callback=timings.append,
                                                        worker_target=event_writer)
        try:
            self.assertNotEqual(encoding.worker_pid,os.getpid())
            with encoding.reserve() as first:
                first.submit(0)
            self.assertTrue(started.wait(15))
            self.assertFalse(finished.is_set())
            with encoding.reserve() as second:
                self.assertEqual(encoding.in_flight,2)
                self.assertFalse(finished.is_set())
                producing.set()
                second.submit(50)
            encoding.finish()
            self.assertTrue(finished.is_set())
            self.assertEqual(encoding.maximum_in_flight_seen,2)
            self.assertEqual(encoding.in_flight,0)
            self.assertEqual(len(timings),2)
            self.assertFalse(encoding.process.is_alive())
        finally:
            encoding.finish(abort=True)

    def conflicting_right(self, writer):
        scene = writer.begin_scene(environment_id='sewer',scene_id='pilot-000001',pose=self.fixture.pose(),
                                   map_path=capture.dataset.ENVIRONMENTS['sewer']['map_path'])
        filename = capture.dataset._capture_stem('pilot-000001',0,1000,'right',0) + '.npy'
        path = scene.path/'P0.00'/filename
        capture.dataset._atomic_npy(path,np.full((4,4),65535,dtype='<u2'))
        return path

    def fail_actual_writer(self, writer):
        conflict = self.conflicting_right(writer)
        before = conflict.read_bytes()
        captured = []
        producer_pid,producer_thread = os.getpid(),threading.get_ident()
        def mean(session, pose, power, samples):
            self.assertEqual(os.getpid(),producer_pid)
            self.assertEqual(threading.get_ident(),producer_thread)
            captured.append(power)
            return self.fixture.mean(session,pose,power,samples)
        with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean):
            with self.assertRaisesRegex(pipeline.RemoteEncodingError,'unindexed array conflicts'):
                self.run_capture(writer,True)
        self.assertGreaterEqual(len(captured),1)
        self.assertLessEqual(len(captured),2)
        self.assertNotIn(100,captured)
        self.assertEqual(conflict.read_bytes(),before)
        self.assertFalse(writer.scene_path('sewer','pilot-000001').exists())
        self.assertFalse(any(child.name == 'clid-power-writer' and child.is_alive()
                             for child in multiprocessing.active_children()))
        pending = self.fixture.pending(writer.root)
        record = json.loads((pending/'scene.json').read_text())
        self.assertEqual(len(record['captures']),1)
        self.assertEqual(record['captures'][0]['eye'],'left')
        self.assertEqual(record['captures'][0]['gain_db'],0)
        return conflict,record

    def test_real_worker_failure_is_bounded_and_missing_eye_resumes_from_saved_parents(self):
        with tempfile.TemporaryDirectory() as directory:
            spec = dataclasses.replace(self.fixture.spec(),light_levels_percent=(0,50,100))
            writer = capture.dataset.DatasetWriter(directory,spec=spec)
            conflict,record = self.fail_actual_writer(writer)
            pending = self.fixture.pending(directory)
            first = pending/record['captures'][0]['path']
            content,modified = first.read_bytes(),first.stat().st_mtime_ns
            saved_powers = { power for power in spec.light_levels_percent
                             if (pending/f'linear_parents/P{power/100.0:.2f}/parent.json').is_file() }
            preserved = Path(directory)/'preserved-conflicting-right.npy'
            conflict.rename(preserved)
            conflict_bytes = preserved.read_bytes()
            with mock.patch.object(sequence_sampling,'capture_mean',side_effect=self.fixture.mean) as rendered:
                final = self.run_capture(writer,True)
            self.assertEqual([call.args[2] for call in rendered.call_args_list],
                             [power for power in spec.light_levels_percent if power not in saved_powers])
            restored = final/record['captures'][0]['path']
            self.assertEqual(restored.read_bytes(),content)
            self.assertEqual(restored.stat().st_mtime_ns,modified)
            self.assertEqual(preserved.read_bytes(),conflict_bytes)
            self.assertEqual(capture.dataset.audit_scene(final,spec,strict=True)['array_count'],24)

    def test_spawn_resume_preserves_corrupt_parent_and_rejects_it_without_new_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            spec = dataclasses.replace(self.fixture.spec(),light_levels_percent=(0,50,100))
            writer = capture.dataset.DatasetWriter(directory,spec=spec)
            self.fail_actual_writer(writer)
            damaged = self.fixture.pending(directory)/'linear_parents/P0.00/left.npy'
            damaged.write_bytes(b'corrupt immutable parent')
            with mock.patch.object(sequence_sampling,'capture_mean') as rendered:
                with self.assertRaisesRegex(parents.ParentCheckpointError,'checksum'):
                    self.run_capture(writer,True)
            rendered.assert_not_called()
            self.assertEqual(damaged.read_bytes(),b'corrupt immutable parent')
            self.assertFalse(writer.scene_path('sewer','pilot-000001').exists())

    def test_spawn_writer_is_joined_before_temporal_qa_uses_the_gpu(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = capture.dataset.DatasetWriter(directory,spec=self.fixture.spec())
            producer_pid,producer_thread = os.getpid(),threading.get_ident()
            session,temporal_mean = self.fixture.temporal_session_and_mean()
            original_settle = session.capture.side_effect
            powers = []
            def require_completed_writer():
                record = json.loads((self.fixture.pending(directory)/'scene.json').read_text())
                self.assertEqual(len(record['captures']),writer.spec.array_count)
                for row in record['captures']:
                    self.assertTrue((self.fixture.pending(directory)/row['path']).is_file())
                self.assertFalse(any(child.name == 'clid-power-writer' and child.is_alive()
                                     for child in multiprocessing.active_children()))
            def mean(active_session, pose, power, samples):
                self.assertEqual(os.getpid(),producer_pid)
                self.assertEqual(threading.get_ident(),producer_thread)
                if power == 0 and 0 in powers:
                    require_completed_writer()
                powers.append(power)
                return temporal_mean(active_session,pose,power,samples)
            def settle(pose, power):
                self.assertEqual(os.getpid(),producer_pid)
                self.assertEqual(threading.get_ident(),producer_thread)
                require_completed_writer()
                return original_settle(pose,power)
            session.capture.side_effect = settle
            with mock.patch.object(sequence_sampling,'capture_mean',side_effect=mean):
                final = self.run_capture(writer,True,session=session,temporal_qa=True)
            self.assertEqual(powers,[0,50,0])
            self.assertEqual(session.capture.call_count,5)
            record = json.loads((final/'scene.json').read_text())
            self.assertEqual(len(record['captures']),16)
            self.assertEqual(parents.audit_parent_checkpoints(final,record,writer.spec),[])


if __name__ == '__main__':
    unittest.main()
