# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Per-stage measurements and atomic progress for an unattended collector."""
import collections
import contextlib
import datetime
import os
from pathlib import Path
import threading
import time

import numpy as np
from component_sequence_storage import durable_json


class Telemetry:
    def __init__(self, directory, requested, committed=0):
        self.directory = Path(directory)
        self.requested = requested
        self.committed = committed
        self.started = time.monotonic()
        self.timings = collections.defaultdict(lambda:collections.deque(maxlen=512))
        self.counts = collections.Counter()
        self.totals = collections.Counter()
        self.commits = collections.deque(maxlen=8)
        self.guard = threading.RLock()
        self.phase = 'initializing'
        self.index = committed
        self.storage_bytes = 0
        self.error = None

    def record(self, name, seconds):
        with self.guard:
            self.timings[name].append(float(seconds))
            self.counts[name] += 1
            self.totals[name] += float(seconds)

    @contextlib.contextmanager
    def measure(self, name):
        tick = time.perf_counter()
        try:
            yield
        finally:
            self.record(name, time.perf_counter() - tick)

    def publish(self, phase=None, error=None):
        with self.guard:
            if phase is not None:
                self.phase = phase
            if error is not None:
                self.error = str(error)
            recent = None
            if len(self.commits) >= 2:
                recent = (self.commits[-1] - self.commits[0])/(len(self.commits) - 1)
            value = {'updated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'phase':self.phase, 'pid':os.getpid(), 'committed_positions':self.committed,
                'requested_positions':self.requested, 'current_index':self.index,
                'elapsed_seconds':time.monotonic() - self.started,
                'recent_seconds_per_position':recent,
                'estimated_remaining_seconds':None if recent is None else recent*(self.requested - self.committed),
                'storage_bytes':self.storage_bytes, 'error':self.error,
                'timings':{name:{'count':self.counts[name], 'total_seconds':self.totals[name],
                    'mean_seconds':self.totals[name]/self.counts[name], 'median_seconds':float(np.median(values)), 'p95_seconds':float(np.percentile(values,95)),
                    'p95_recent_samples':len(values)}
                    for name,values in self.timings.items()}}
            durable_json(self.directory/'progress.json', value)

    def committed_frame(self, sample, metadata, seconds, size):
        with self.guard:
            self.committed = sample['index'] + 1
            self.storage_bytes = size
            self.commits.append(time.monotonic())
            self.record('storage_total', seconds)
            for name,value in metadata.get('storage_timing', {}).items():
                self.record(name, value)
            self.publish()
