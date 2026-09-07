from pathlib import Path
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import inspect_wall_calibration as wall


class WallInspectionTests(unittest.TestCase):
    def test_known_tag_recovers_metric_plane_distance(self):
        s=.1215/2
        points=np.array([[-s,s,0],[s,s,0],[s,-s,0],[-s,-s,0]],np.float64)
        k=np.array([[1450.,0,960],[0,1450,600],[0,0,1]])
        rotation=np.array([.2,.1,.05]); translation=np.array([.1,.2,2.])
        corners=cv2.projectPoints(points,rotation,translation,k,np.zeros(5))[0]
        result=wall.tag_pose(corners,dict(K=k,D=np.zeros(5)),.1215)
        expected=abs(cv2.Rodrigues(rotation)[0][:,2]@translation)
        self.assertAlmostEqual(result['camera_to_tag_plane_normal_distance_m'],expected,places=7)
        self.assertLess(result['reprojection_rms_px'],1e-6)

    def test_linear_exposure_brackets_recover_known_ratios(self):
        images={e:np.full((20,20),v,np.uint8) for e,v in zip(wall.EXPOSURES,[25,45,85])}
        off={e:np.full((20,20),5,np.uint8) for e in wall.EXPOSURES}
        result=wall.exposure_response(images,off)
        self.assertEqual(result['valid_pixels'],400)
        self.assertEqual([r['observed_signal_ratio'] for r in result['comparisons']],[2.,4.])

    def test_nonlinear_response_is_not_labeled_linear(self):
        images={e:np.full((20,20),round(10*(v**.8)),np.uint8) for e,v in zip(wall.EXPOSURES,[4,8,16])}
        off={e:np.zeros((20,20),np.uint8) for e in wall.EXPOSURES}
        result=wall.exposure_response(images,off)
        self.assertLess(result['comparisons'][0]['relative_error'],-.1)
        self.assertNotIn('gamma',result)  # observed scaling is not a fitted gamma

    def test_clipping_and_wrong_pixel_format_are_not_accepted(self):
        images={e:np.full((20,20),255,np.uint8) for e in wall.EXPOSURES}
        off={e:np.zeros((20,20),np.uint8) for e in wall.EXPOSURES}
        self.assertEqual(wall.exposure_response(images,off)['valid_pixels'],0)
        images[3999]=images[3999].astype(np.uint16)
        with self.assertRaisesRegex(ValueError,'Mono8'):
            wall.exposure_response(images,off)


if __name__ == '__main__':
    unittest.main()
