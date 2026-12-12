# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
from pathlib import Path
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_scene_content as content


def camera(width=160,height=100):
    yy,xx = np.mgrid[:height,:width]
    matrix = np.array([[width/1.6,0,(width - 1)/2.0],[0,width/1.6,(height - 1)/2.0],[0,0,1]])
    return (xx - matrix[0,2])/matrix[0,0],(yy - matrix[1,2])/matrix[1,1],matrix


def image_from_intensity(value):
    return np.repeat(np.asarray(value,dtype=np.float32)[:,:,np.newaxis],3,axis=2)


def object_scene(width=160,height=100):
    x,y,matrix = camera(width,height)
    rgb = np.full((height,width,3),0.18,np.float32)
    depth = np.full((height,width),4.0,np.float32)
    for x0,y0,x1,y1,z,color in [(15,15,45,38,1.7,[0.8,0.2,0.1]),(65,18,95,44,2.3,[0.2,0.7,0.3]),
                                (107,15,141,43,2.9,[0.1,0.3,0.8]),(22,61,57,88,2.0,[0.6,0.6,0.2]),
                                (88,59,133,88,2.6,[0.6,0.2,0.5])]:
        xx0,xx1 = int(x0*width/160),int(x1*width/160)
        yy0,yy1 = int(y0*height/100),int(y1*height/100)
        rgb[yy0:yy1,xx0:xx1] = color
        depth[yy0:yy1,xx0:xx1] = z
    return rgb,depth,matrix


class SceneContentTests(unittest.TestCase):
    def test_flat_and_oblique_walls_are_rejected_under_spotlights(self):
        x,y,matrix = camera()
        spotlight = 0.03 + np.exp(-5*((x + 0.2)**2 + y*y))
        for depth in (np.full(x.shape,3.0),1.0/(0.32 + 0.14*x + 0.06*y)):
            result = content.content_assessment(image_from_intensity(spotlight),depth,matrix)
            self.assertFalse(result['passed'])
            self.assertGreater(result['metrics']['geometry']['dominant_plane_fraction'],0.95)

    def test_busy_brick_and_corrugated_walls_do_not_become_objects(self):
        x,y,matrix = camera()
        yy,xx = np.mgrid[:x.shape[0],:x.shape[1]]
        brick = np.where((yy%12 < 2) | ((xx + (yy//12%2)*12)%24 < 2),0.08,0.6)
        rough = 3.0 + 0.01*np.sin(37*x)*np.sin(31*y)
        corrugated = 3.0 + 0.06*np.sin(40*x)
        for image,depth in [(brick,rough),(0.35 + 0.25*np.cos(40*x),corrugated)]:
            with self.subTest(kind='brick' if image is brick else 'corrugated'):
                self.assertFalse(content.content_assessment(image_from_intensity(image),depth,matrix)['passed'])
                self.assertFalse(content.content_assessment(image_from_intensity(image))['passed'])

    def test_empty_corner_and_room_are_rejected_despite_depth_variation(self):
        x,y,matrix = camera()
        with np.errstate(divide='ignore',invalid='ignore'):
            left = np.where(x < 0,-1.5/x,np.inf)
            right = np.where(x > 0,3/x,np.inf)
            floor = np.where(y > 0,1/y,np.inf)
            ceiling = np.where(y < 0,-2/y,np.inf)
        corner = np.minimum(3.0,left)
        room = np.minimum.reduce([np.full(x.shape,8.0),left,right,floor,ceiling])
        for depth in (corner,room):
            rgb = image_from_intensity(0.2 + 0.5*depth/depth.max())
            result = content.content_assessment(rgb,depth,matrix)
            self.assertFalse(result['passed'],result)

    def test_multiple_bounded_objects_and_shelves_pass(self):
        rgb,depth,matrix = object_scene()
        result = content.content_assessment(rgb,depth,matrix)
        self.assertTrue(result['passed'],result)
        self.assertGreater(result['metrics']['geometry']['bounded_foreground_fraction'],0.1)
        self.assertTrue(content.content_assessment(rgb)['passed'])

    def test_curved_statue_with_plain_backdrop_passes(self):
        x,y,matrix = camera()
        radial = (x/0.32)**2 + (y/0.38)**2
        inside = radial < 1
        depth = np.full(x.shape,5.0,np.float32)
        depth[inside] = 2.0 - 0.4*np.sqrt(1 - radial[inside])
        light = np.full(x.shape,0.12,np.float32)
        light[inside] = 0.25 + 0.4*np.sqrt(1 - radial[inside])
        result = content.content_assessment(image_from_intensity(light),depth,matrix)
        self.assertTrue(result['passed'],result)

    def test_pipes_crossing_image_boundary_still_have_foreground_relief(self):
        x,y,matrix = camera()
        depth = np.full(x.shape,4.0,np.float32)
        light = np.full(x.shape,0.16,np.float32)
        for center in (-0.5,0.0,0.5):
            radial = (x - center)/0.08
            inside = np.abs(radial) < 1
            curve = np.sqrt(1 - radial[inside]**2)
            depth[inside] = 3.5 - 0.3*curve
            light[inside] = 0.3 + 0.3*curve
        result = content.content_assessment(image_from_intensity(light),depth,matrix)
        self.assertTrue(result['passed'],result)

    def test_bounded_framed_art_is_flagged_for_visual_review_instead_of_called_blank(self):
        x,y,matrix = camera()
        image = np.full((100,160,3),0.25,np.float32)
        image[15:85,25:135] = 0.03
        image[20:80,30:130] = 0.4
        rng = np.random.default_rng(72)
        for unused in range(18):
            points = rng.integers([33,23],[127,77],size=(3,2)).astype(np.int32)
            color = tuple(float(value) for value in rng.uniform(0.05,0.9,3))
            cv2.fillConvexPoly(image,points,color)
        result = content.content_assessment(image,np.full(x.shape,4.0),matrix)
        self.assertTrue(result['passed'],result)
        self.assertEqual(result['reason'],'bounded_visual_content_requires_review')

    def test_input_brightness_does_not_decide_content_and_inputs_are_not_mutated(self):
        rgb,depth,matrix = object_scene()
        saved_rgb,saved_depth = rgb.copy(),depth.copy()
        decisions = [content.content_assessment(rgb*scale,depth,matrix)['passed'] for scale in (0.001,1,1000)]
        self.assertEqual(decisions,[True,True,True])
        np.testing.assert_array_equal(rgb,saved_rgb)
        np.testing.assert_array_equal(depth,saved_depth)

    def test_invalid_inputs_fail_closed_with_json_serializable_results(self):
        rgb,depth,matrix = object_scene()
        broken_rgb = rgb.copy();broken_rgb[0,0,0] = np.nan
        cases = [(broken_rgb,depth,None,None),(rgb,np.zeros_like(depth),matrix,None),
                 (rgb,depth[:20],matrix,None),(np.zeros_like(rgb),depth,matrix,None),
                 (rgb,depth,np.eye(2),None),(rgb,depth,None,[0,0,0,0,0])]
        for image,z,k,d in cases:
            result = content.content_assessment(image,z,k,d)
            self.assertFalse(result['passed'])
            json.dumps(result,allow_nan=False)

    def test_deterministic_policy_identity_and_computational_budget(self):
        rgb,depth,matrix = object_scene(480,300)
        first = content.content_assessment(rgb,depth,matrix)
        second = content.content_assessment(rgb,depth,matrix)
        self.assertEqual(first,second)
        self.assertLessEqual(first['metrics']['analysis_shape'][0],100)
        self.assertLessEqual(first['metrics']['analysis_shape'][1],160)
        self.assertLessEqual(first['metrics']['geometry']['sampled_depth_points'],768)
        changed = content.content_assessment(rgb,depth,matrix,policy={'plane_absolute_tolerance_m':0.03})
        self.assertNotEqual(first['policy_sha256'],changed['policy_sha256'])
        with self.assertRaises(ValueError):content.content_assessment(rgb,policy={'unknown':1})
        with self.assertRaises(ValueError):content.content_assessment(rgb,policy={'plane_trials':100000})


if __name__ == '__main__':
    unittest.main()
