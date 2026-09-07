import sys
from pathlib import Path
import unittest
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from prepare_wall_regression_geometry import solve
from reconstruct_wall_geometry import SQUARE


class RegressionGeometryTests(unittest.TestCase):
    def test_frozen_layout_with_partial_observations_recovers_pose(self):
        layout=np.array([SQUARE+[x,y,0] for x,y in ((0,0),(.8,0),(.8,.6),(0,.6))])
        camera=dict(K=[[1450.,0,960],[0,1450.,600],[0,0,1]],D=[0.]*5)
        r=np.array([2.9,.1,.2]);t=np.array([-.1,.2,3.])
        tags={i:cv2.projectPoints(layout[i],r,t,np.array(camera['K']),np.array(camera['D']))[0].reshape(4,2)
              for i in (0,1,3)}
        snapshot=layout.copy();result=solve(tags,layout,camera)
        self.assertTrue(result['accepted']);self.assertEqual(result['observed_ids'],[0,1,3])
        np.testing.assert_allclose(result['wall_to_camera_translation_m'],t,atol=1e-6)
        np.testing.assert_array_equal(snapshot,layout)

    def test_insufficient_tags_rejected(self):
        self.assertIsNone(solve({},None,None))


if __name__=='__main__':unittest.main()
