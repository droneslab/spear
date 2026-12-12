# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from spear_component_sequence import ComponentSequence, CONTRACT


class SelectionTests(unittest.TestCase):
    def test_selected_checksum_scope_and_all_manifest_headers(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            frames = []
            for i in range(2):
                path = root/f'{i}.bin'
                path.write_bytes(bytes([i]))
                frames.append({'index':i,'timestamp_ns':i*100000000,'artifacts':{'payload':{'path':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}}})
            manifest = {'contract':CONTRACT,'status':'complete','frames':frames}
            save = lambda:(root/'manifest.json').write_text(json.dumps(manifest))
            save()
            complete = ComponentSequence(root)
            self.assertEqual(complete.verification_scope,'all_frame_artifacts')
            self.assertEqual(complete.verified_indices,[0,1])
            (root/'1.bin').write_bytes(b'corrupted')
            selected = ComponentSequence(root,verify_indices=[0])
            self.assertEqual(selected.verification_scope,'selected_frame_artifacts')
            self.assertEqual(selected.verified_indices,[0])
            with self.assertRaisesRegex(ValueError,'checksum'):ComponentSequence(root,verify_indices=[1])
            with self.assertRaisesRegex(ValueError,'checksum'):ComponentSequence(root)
            frames[1]['timestamp_ns'] = -1
            save()
            with self.assertRaisesRegex(ValueError,'timestamps'):ComponentSequence(root,verify_indices=[0])


if __name__ == '__main__':
    unittest.main()
