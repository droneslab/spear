# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from component_sequence_storage import OrderedWriter, durable_json
from spear_component_sequence import ComponentSequence, CONTRACT, CALIBRATION


class StorageTests(unittest.TestCase):
    def manifest(self):
        return {'contract':CONTRACT, 'status':'in_progress', 'frames':[], 'response':CALIBRATION}

    def submit(self, writer, index):
        writer.submit({'index':index,'timestamp_ns':index*100000000}, {'left_reference':np.full((8,12),index,dtype=np.uint16)}, {'ground_truth':{'position':np.array([0.,1.,2.])}})

    def test_ordered_durable_payload_and_incremental_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            manifest = self.manifest()
            durable_json(root/'manifest.json',manifest)
            writer = OrderedWriter(root, manifest)
            for i in range(6):
                self.submit(writer,i)
            writer.close()
            reader = ComponentSequence(root,False)
            self.assertEqual([f['index'] for f in reader.frames],list(range(6)))
            self.assertEqual(writer.bytes,sum(p.stat().st_size for p in root.rglob('*') if p.is_file()))
            for i in range(6):
                np.testing.assert_array_equal(np.load(root/f'frames/{i:06d}/left_reference.npy'),np.full((8,12),i))

    def test_queue_backpressure_waits_for_actual_writer(self):
        with tempfile.TemporaryDirectory() as folder:
            entered,release,finished = threading.Event(),threading.Event(),threading.Event()
            writer = OrderedWriter(folder,self.manifest(),capacity=2)
            original = writer.commit
            def slow(*args):
                entered.set()
                release.wait(5)
                return original(*args)
            writer.commit = slow
            self.submit(writer,0)
            self.assertTrue(entered.wait(2))
            self.submit(writer,1)
            thread = threading.Thread(target=lambda:(writer.wait_for_slot(),finished.set()))
            thread.start()
            self.assertFalse(finished.wait(.05))
            release.set()
            thread.join(3)
            self.assertTrue(finished.is_set())
            writer.close()

    def test_writer_error_does_not_commit_later_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            writer = OrderedWriter(folder,self.manifest(),capacity=3)
            original = np.save
            def failing(stream,value,**kwargs):
                if value[0,0] == 1:
                    raise OSError('disk full')
                return original(stream,value,**kwargs)
            with mock.patch('component_sequence_storage.np.save',side_effect=failing):
                try:
                    for i in range(3):self.submit(writer,i)
                    writer.close()
                except OSError:
                    try:writer.close()
                    except OSError:pass
                else:self.fail('Writer error was hidden')
            manifest = json.loads((Path(folder)/'manifest.json').read_text())
            self.assertEqual(len(manifest['frames']),1)
            self.assertFalse((Path(folder)/'frames/000002').exists())

    def test_resumed_preview_replacement_is_not_double_counted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'geometry-previews/left/2.jpg'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'oldpreview')
            writer = OrderedWriter(folder,self.manifest())
            path.write_bytes(b'new')
            writer.account([path])
            self.assertEqual(writer.bytes,3)
            writer.close()

    def test_pending_positions_reserve_storage_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            entered,release = threading.Event(),threading.Event()
            writer = OrderedWriter(folder,self.manifest(),max_bytes=1500000)
            original = writer.commit
            def blocked(*args):
                entered.set()
                release.wait(5)
                return original(*args)
            writer.commit = blocked
            self.submit(writer,0)
            self.assertTrue(entered.wait(2))
            try:
                with self.assertRaisesRegex(RuntimeError,'Storage budget'):
                    self.submit(writer,1)
            finally:
                release.set()
                writer.close()
            self.assertEqual(len(writer.manifest['frames']),1)
            self.assertEqual(writer.reserved_bytes,0)

    def test_crash_after_rename_preserves_orphan_and_recovers_accounting(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            manifest = self.manifest()
            writer = OrderedWriter(root,manifest)
            self.submit(writer,0)
            writer.drain()
            original = durable_json
            def fail_manifest(path,value):
                if Path(path).name == 'manifest.json':
                    raise OSError('checkpoint replace failed')
                return original(path,value)
            with mock.patch('component_sequence_storage.durable_json',side_effect=fail_manifest):
                self.submit(writer,1)
                with self.assertRaises(OSError):writer.close()
            manifest = json.loads((root/'manifest.json').read_text())
            self.assertEqual(len(manifest['frames']),1)
            self.assertTrue((root/'frames/000001').is_dir())
            resumed = OrderedWriter(root,manifest)
            self.submit(resumed,1)
            resumed.close()
            self.assertEqual(len(ComponentSequence(root,False).frames),2)
            self.assertEqual(len(list(root.glob('orphan-frame-1-*'))),1)
            self.assertEqual(resumed.bytes,sum(p.stat().st_size for p in root.rglob('*') if p.is_file()))


if __name__ == '__main__':
    unittest.main()
