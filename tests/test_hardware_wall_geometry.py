import sys
from pathlib import Path
import unittest
import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import reconstruct_wall_geometry as geometry
import fit_physical_wall_beam as beam


class GeometryTests(unittest.TestCase):
    def test_oblique_metric_plane(self):
        camera=dict(K=[[1450.,0,960],[0,1450,600],[0,0,1]],D=[0.]*5)
        rotation=np.array([2.9,.15,.2])
        translation=np.array([.1,-.2,2.4])
        tags=[]
        for i,(x,y) in enumerate(((0,0),(.5,0),(0,.5),(.5,.5))):
            corners=cv2.projectPoints(geometry.SQUARE+[x,y,0],rotation,translation,
                np.array(camera['K']),np.array(camera['D']))[0].reshape(4,2)
            tags.append(dict(tag_id=i,corners_px=corners.tolist()))
        result=geometry.fit_plane(tags,camera)
        self.assertTrue(result['accepted'])
        self.assertLess(result['reprojection_rms_px'],1.e-5)
        expected=cv2.Rodrigues(rotation)[0][:,2]@translation
        self.assertAlmostEqual(result['signed_plane_distance_m'],expected,places=4)

    def test_insufficient_tags_rejected(self):
        self.assertFalse(geometry.fit_plane([], {})['accepted'])

    def test_midpoint_uses_full_transform(self):
        r=cv2.Rodrigues(np.array([.1,.2,.3]))[0]
        center=np.array([.16,.002,.004])
        rig=dict(root_transforms=dict(flir_right=dict(R=r.tolist(),T_m=(-r@center).tolist())))
        np.testing.assert_allclose(beam.midpoint(rig),center/2,atol=1e-12)

    def test_shared_scale_recovers_known_beam(self):
        theta=np.linspace(0,40,100)
        samples=[]
        for scale in (200.,400.,800.,1200.):
            physical=np.full_like(theta,scale)
            samples.append(dict(theta=theta,physical=physical,
                signal=.37*physical*beam.profile(theta,18.,12.)))
        result=beam.fit_model(samples)
        np.testing.assert_allclose(result,[18.,12.,np.log(.37)],atol=1e-4)


if __name__=='__main__':
    unittest.main()
