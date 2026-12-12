# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Bounded CPU encoding behind one caller-owned GPU producer."""

from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import os
from pathlib import Path
import queue
import shutil
import time
import traceback


class EncodingCancelled(RuntimeError):
    pass


class RemoteEncodingError(RuntimeError):
    pass


def _process_writer(parameters, requests, responses, cancelled, parent_pid):
    """Spawned CPU-only owner of array/sidecar/scene-manifest writes."""
    try:
        import clid_parent_checkpoint as parents
        import clid_path_collection as paths
        import clid_sim_capture as capture
        import clid_sim_dataset as dataset
        spec = dataset.spec_from_schedule(parameters['schedule'])
        writer = dataset.DatasetWriter(parameters['dataset_root'],spec=spec,reconcile=False)
        scene = writer.begin_scene(
            environment_id=parameters['environment_id'],scene_id=parameters['scene_id'],
            pose=parameters['pose'],map_path=parameters['map_path'],
            interior_evidence=parameters['interior_evidence'])
        if scene.path.resolve() != Path(parameters['scene_path']).resolve():
            raise ValueError('CPU writer scene path differs from the producer')
        if scene.record.get('parent_checkpoint_identity') != parameters['identity']:
            raise ValueError('CPU writer parent identity differs from the producer')
        policy = capture.CapturePolicy(**parameters['policy'])
        store = parents.ParentCheckpoint(scene.path,parameters['identity'],spec.width,spec.height)
        limits = parameters.get('limits',{})
        deadline = limits.get('deadline_monotonic')
        last_free_check = 0.0
        def check():
            if cancelled.is_set() or os.getppid() != parent_pid:
                raise EncodingCancelled('The GPU producer stopped')
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError('CPU encoding exceeded the scene deadline')
        def storage_check(**unused):
            nonlocal last_free_check
            check()
            now = time.monotonic()
            if now - last_free_check >= 1.0:
                if shutil.disk_usage(scene.path).free < int(limits.get('minimum_free_bytes',0)):
                    raise RuntimeError('CPU writer filesystem free-space floor would be exceeded')
                last_free_check = now
            maximum_raw = spec.array_count*(spec.width*spec.height*2 + 128)
            if sum(item['size_bytes'] for item in scene.record['captures']) > maximum_raw:
                raise RuntimeError('CPU writer exceeded its reserved full-scene RAW budget')
        responses.put({'event':'ready','worker_pid':os.getpid()})
        while not cancelled.is_set() and os.getppid() == parent_pid:
            try:
                request = requests.get(timeout=0.2)
            except queue.Empty:
                continue
            if request.get('stop'):
                return
            check()
            if request.get('identity_sha256') != store.identity_sha256:
                raise ValueError('CPU encoding task identity mismatch')
            power = int(request['power'])
            if power not in spec.light_levels_percent:
                raise ValueError('CPU encoding power is outside the frozen schedule')
            parent = store.load(power)
            if parent is None:
                raise ValueError('CPU encoding task has no committed power parent')
            linear,record,sampling,checkpoint = parent
            for array in linear.values():
                array.setflags(write=False)
            timing = paths.StageTimings()
            capture._encode_power(scene,spec,linear,record,power,policy,sampling,checkpoint,
                                  parameters['gain_response_model'],check,storage_check,timing,check)
            responses.put({'event':'done','job_id':request['job_id'],'power':power,
                           'stage_seconds':timing.json(),'worker_pid':os.getpid()})
    except BaseException as error:
        responses.put({'event':'error','error_type':type(error).__name__,'error':str(error),
                       'traceback':traceback.format_exc()[-12000:]})


class _ProcessReservation:
    def __init__(self, pipeline, job_id):
        self.pipeline = pipeline
        self.job_id = job_id
        self.transferred = False
        self.released = False

    def __enter__(self):
        return self

    def __exit__(self, kind, value, trace):
        if not self.transferred:
            self.release()

    def release(self):
        if not self.released:
            self.released = True
            self.pipeline.in_flight -= 1

    def submit(self, power):
        self.pipeline.check()
        if self.transferred:
            raise RuntimeError('Encoding reservation was already submitted')
        self.pipeline.requests.put({'job_id':self.job_id,'power':int(power),
                                    'identity_sha256':self.pipeline.identity_sha256},timeout=1)
        self.transferred = True
        self.pipeline.jobs[self.job_id] = self


class ProcessPowerEncodingPipeline:
    """Spawn one CPU writer; pass only tiny path/identity/power messages.

    The two-power bound includes the producer's currently rendered power.
    Dataset/SPEAR objects and image arrays are never sent to the child. Its
    fresh interpreter avoids inheriting the producer's native client handles.
    """

    def __init__(self, parameters, timing_callback=None, worker_target=None):
        context = multiprocessing.get_context('spawn')
        self.requests = context.Queue(maxsize=2)
        self.responses = context.Queue(maxsize=4)
        self.cancelled = context.Event()
        self.process = context.Process(
            target=worker_target or _process_writer,
            args=(parameters,self.requests,self.responses,self.cancelled,os.getpid()),
            name='clid-power-writer')
        self.identity_sha256 = parameters['identity_sha256']
        self.timing_callback = timing_callback
        self.jobs = {}
        self.error = None
        self.ready = False
        self.closed = False
        self.in_flight = 0
        self.maximum_in_flight_seen = 0
        self.next_job = 0
        self.worker_pid = None
        try:
            self.process.start()
            startup_deadline = time.monotonic() + 60
            while not self.ready:
                self.check()
                if time.monotonic() > startup_deadline:
                    raise TimeoutError('Spawned CPU writer did not initialize within60seconds')
                self._receive(0.1)
        except BaseException:
            self._shutdown(True)
            raise

    def _receive(self, timeout=0):
        try:
            message = self.responses.get(timeout=timeout)
        except queue.Empty:
            return False
        event = message.get('event')
        if event == 'ready':
            self.ready = True
            self.worker_pid = message['worker_pid']
        elif event == 'done':
            reservation = self.jobs.pop(message['job_id'],None)
            if reservation is None:
                raise RuntimeError('CPU writer returned an unknown encoding task')
            reservation.release()
            if self.timing_callback is not None:
                self.timing_callback(message.get('stage_seconds',{}))
        elif event == 'error':
            self.error = RemoteEncodingError(
                f"CPU writer {message['error_type']}: {message['error']}\n{message.get('traceback','')}")
        else:
            raise RuntimeError('CPU writer returned an unknown message')
        return True

    def check(self):
        if self.closed:
            if self.error is not None:
                raise self.error
            return
        while self._receive():
            pass
        if self.error is not None:
            raise self.error
        if self.cancelled.is_set():
            raise EncodingCancelled('CPU encoding was cancelled')
        if self.process.pid is not None and not self.process.is_alive() and not self.closed:
            raise RemoteEncodingError(f'CPU writer exited unexpectedly: {self.process.exitcode}')

    def reserve(self, deadline_check=None):
        if self.closed:
            raise RuntimeError('Encoding pipeline is closed')
        while self.in_flight >= 2:
            self.check()
            if deadline_check is not None:
                deadline_check()
            self._receive(0.1)
        self.check()
        self.in_flight += 1
        self.maximum_in_flight_seen = max(self.maximum_in_flight_seen,self.in_flight)
        result = _ProcessReservation(self,self.next_job)
        self.next_job += 1
        return result

    def _shutdown(self, abort):
        if self.closed:
            return
        if abort:
            self.cancelled.set()
        if self.process.pid is not None:
            if self.process.is_alive():
                try:
                    self.requests.put({'stop':True},timeout=0.2)
                except queue.Full:
                    pass
                self.process.join(timeout=30)
                if self.process.is_alive():
                    self.process.terminate()
                    self.process.join(timeout=5)
            else:
                self.process.join()
        while self._receive():
            pass
        for reservation in self.jobs.values():
            reservation.release()
        self.jobs.clear()
        self.closed = True
        self.requests.cancel_join_thread()
        self.requests.close()
        self.responses.close()

    def finish(self, abort=False):
        if self.closed:
            if not abort and self.error is not None:
                raise self.error
            return
        try:
            if not abort:
                while self.jobs:
                    self.check()
                    self._receive(0.1)
                self.check()
        finally:
            self._shutdown(abort or self.error is not None)
        if not abort and self.error is not None:
            raise self.error
