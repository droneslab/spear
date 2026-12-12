# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from component_sequence_measurements import ResourceMonitor


class MeasurementTests(unittest.TestCase):
    def test_resource_thread_stops_and_labels_measurement_scope(self):
        observed = threading.Event()
        def refresh(state):
            state['resources'] = {'rss_bytes':1024,'peak_rss_bytes':2048,'gpu':{'status':'unavailable'}}
            observed.set()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'resources.jsonl'
            with mock.patch('component_sequence_jobs.refresh_resources',side_effect=refresh):
                with ResourceMonitor(path,interval=1) as monitor:
                    self.assertTrue(observed.wait(2))
                self.assertFalse(monitor.thread.is_alive())
            sample = json.loads(path.read_text().splitlines()[0])
            self.assertEqual(sample['rss_bytes'],1024)
            self.assertIn('other host workloads',sample['scope'])
            self.assertIn('observed',sample['peak_rss_scope'])


if __name__ == '__main__':
    unittest.main()
