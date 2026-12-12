# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import component_sequence_comparison_viewer as viewer


class ComparisonViewerTests(unittest.TestCase):
    def test_document_escapes_script_input_and_handles_missing_metrics(self):
        report = {'positions':[0],'baseline':'</script><script>alert(1)</script>','candidate':'test',
                  'scope':'<unsafe>','comparisons':[]}
        html = viewer.document(report,None,{'0/left':{}})
        self.assertNotIn('</script><script>alert',html)
        self.assertIn('\\u003c/script>',html)
        self.assertIn('No state metrics recorded',html)
        self.assertIn('Geometry metrics unavailable',html)
        self.assertIn('No native runtime benchmark supplied',html)
        self.assertIn('fixed 0–128 DN',html)

    def test_mapped_reference_loads_original_baseline_position(self):
        with tempfile.TemporaryDirectory() as value:
            root = Path(value)
            for name in ('baseline','candidate'):
                (root/name).mkdir()
                (root/name/'manifest.json').write_text('{}')
            report = {'positions':[0],'baseline_indices':[1],'baseline':str(root/'baseline'),
                      'candidate':str(root/'candidate'),'comparisons':[]}
            renderer = mock.Mock()
            renderer.display_bayer.side_effect = lambda array:np.zeros((*array.shape,3),dtype=np.uint8)
            with mock.patch.object(viewer,'reference',return_value=np.zeros((8,12),dtype=np.uint16)) as reference, mock.patch('clid_component_reconstruction.shared_renderer',return_value=renderer):
                viewer.publish(root/'viewer',report)
            baseline = [call.args[2] for call in reference.call_args_list if call.args[0] == root/'baseline']
            candidate = [call.args[2] for call in reference.call_args_list if call.args[0] == root/'candidate']
            self.assertEqual(baseline,[1,1])
            self.assertEqual(candidate,[0,0])
            self.assertIn('baseline_indices',(root/'viewer/index.html').read_text())

    def test_selected_reference_checks_checksum_and_path(self):
        with tempfile.TemporaryDirectory() as value:
            root = Path(value)
            path = root/'reference.npy'
            np.save(path,np.ones((8,12),dtype=np.uint16))
            item = {'path':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
            manifest = {'image_size':[12,8],'frames':[{'artifacts':{'left_reference':item}}]}
            self.assertEqual(viewer.reference(root,manifest,0,'left').shape,(8,12))
            item['sha256'] = 'changed'
            with self.assertRaises(ValueError):
                viewer.reference(root,manifest,0,'left')
            item['path'] = '../outside.npy'
            with self.assertRaises(ValueError):
                viewer.reference(root,manifest,0,'left')


if __name__ == '__main__':
    unittest.main()
