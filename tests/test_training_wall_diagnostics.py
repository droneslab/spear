import sys
from pathlib import Path
import unittest
import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import diagnose_training_geometry_aim as diagnostic
from reconstruct_wall_geometry import SQUARE,fit_plane


class TrainingDiagnosticsTests(unittest.TestCase):
    def test_shared_layout_accepts_missing_tag_without_inventing_observations(self):
        camera=dict(K=[[1400.,0,960.],[0,1400.,600.],[0,0,1.]],D=[0.]*5)
        centers=[(0,0),(.8,0),(.8,.6),(0,.6)]
        records=[]
        for i in range(3):
            r=np.array([2.9,.1+i*.07,.04]);t=np.array([-.2,.2,2.+i*.4])
            ids=[0,1,2,3] if i<2 else [0,1,3]
            tags=[]
            for tag in ids:
                points=SQUARE+[*centers[tag],0]
                corners=cv2.projectPoints(points,r,t,np.array(camera['K']),np.array(camera['D']))[0]
                tags.append(dict(tag_id=tag,corners_px=corners.reshape(4,2).tolist()))
            records.append(dict(session=str(i),frame=dict(tags=tags,geometry=fit_plane(tags,camera))))
        result=diagnostic.shared_geometry(records,camera)
        self.assertTrue(result['all_geometry_pass'])
        self.assertEqual(result['sessions'][-1]['observed_ids'],[0,1,3])
        self.assertLess(max(s['geometry']['reprojection_rms_px'] for s in result['sessions']),1e-5)

    def test_fixed_shape_aim_recovery(self):
        beam=dict(core_degrees=17.,transition_degrees=14.,global_scale=.001)
        x,y=np.meshgrid(np.linspace(-.8,.8,30),np.linspace(-.5,.5,20))
        vectors=np.column_stack([x.ravel(),y.ravel(),np.ones(x.size)])
        vectors/=np.linalg.norm(vectors,axis=1)[:,None]
        sample=dict(direction=vectors,physical=np.full(x.size,500.),camera_radius_squared=x.ravel()**2+y.ravel()**2)
        truth=np.array([np.log(.001),-1.5,-2.])
        sample['signal']=diagnostic.prediction(sample,truth,beam,'aim')
        fitted=diagnostic.fit_fixed_shape([sample],beam,'aim')
        np.testing.assert_allclose(fitted,truth,atol=1e-4)


if __name__=='__main__':unittest.main()
