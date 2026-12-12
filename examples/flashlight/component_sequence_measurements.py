# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Bounded local resource observations around native benchmark commands."""
import json
import os
from pathlib import Path
import threading


class ResourceMonitor:
    def __init__(self, path, interval=5):
        self.path = Path(path)
        self.interval = interval
        self.stop = threading.Event()
        self.error = None

    def observe(self):
        from component_sequence_jobs import process_identity, refresh_resources
        state = {'output':str(self.path.parent), 'child':process_identity(os.getpid())}
        try:
            with self.path.open('w') as stream:
                while not self.stop.is_set():
                    refresh_resources(state)
                    sample = dict(state['resources'])
                    sample['scope'] = 'Benchmark process tree, including child collector and Unreal; GPU values include other host workloads'
                    sample['peak_rss_scope'] = 'Largest observed process-tree RSS sample at approximately ' + str(self.interval) + '-second intervals'
                    stream.write(json.dumps(sample) + '\n')
                    stream.flush()
                    self.stop.wait(self.interval)
        except (OSError,ValueError) as error:
            self.error = str(error)

    def __enter__(self):
        self.thread = threading.Thread(target=self.observe, name='benchmark-resources')
        self.thread.start()
        return self

    def __exit__(self, *error):
        self.stop.set()
        self.thread.join(timeout=5)
