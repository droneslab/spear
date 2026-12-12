# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from component_sequence_dashboard import previews


class DashboardReferenceTests(unittest.TestCase):
    def test_reference_preview_uses_committed_raw(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)/'dataset'
            frame = root/'frames/000000'
            frame.mkdir(parents=True)
            np.save(frame/'left_reference.npy',np.zeros((1200,1920),np.uint16))
            scout = root/'geometry-previews/left'
            scout.mkdir(parents=True)
            cv2.imwrite(str(scout/'0.jpg'),np.full((12,12,3),255,np.uint8))
            folder = Path(directory)/'job'
            folder.mkdir()
            state = {'active_index':0,'sequences':[{'output':str(root),'committed_positions':1}]}
            renderer = SimpleNamespace(display_bayer=lambda raw:np.zeros((*raw.shape,3),np.uint8))
            with mock.patch('clid_component_reconstruction.shared_renderer',return_value=renderer):
                data,files = previews(folder,state)
            self.assertIn(data['assets']['left-reference'],data['files'])
            self.assertEqual(int(cv2.imread(str(folder/data['assets']['left-reference'])).max()),0)
            self.assertNotIn('right-reference',data['assets'])


if __name__ == '__main__':
    unittest.main()
