# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
from route_studio.store import Store
from world_studio import generator, lighting, pipeline, registry


class PoolTests(unittest.TestCase):
    def test_clutter_only(self):
        original = generator.generate({})
        self.assertEqual(original, generator.generate(json.loads(json.dumps(original['spec']))))
        variant = generator.generate({'seeds': {'clutter': 17}})
        self.assertNotEqual(original['objects'], variant['objects'])
        for key in ('rooms', 'supports', 'lights', 'loop', 'basin'):
            self.assertEqual(original[key], variant[key])
        def permanent(scene):
            return [o for o in scene['objects'] if o['kind'] != 'Debris']
        self.assertEqual(permanent(original), permanent(variant))

    def test_layout_limits_and_light(self):
        for spec in ({'building': {'floors': 2}}, {'seed': -1}, {'pool': {'width_m': 18}}):
            with self.assertRaises(ValueError):
                generator.generate(spec)
        scene = generator.generate({'lighting': {'ambient_target_lux': 8}})
        self.assertEqual(scene['loop'][0], scene['loop'][-1])
        report = lighting.estimate(scene)
        self.assertAlmostEqual(report['estimated_mean_lux'], 8)
        self.assertGreater(report['samples'], 100)
        self.assertTrue(all(lamp['candela'] > 0 for lamp in scene['lights']))

    def test_worker_reservation(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(pipeline, 'plan', return_value={
                'alias': 'ws_pool_test', 'spec': generator.resolve({})}):
            store = Store(folder)
            job = pipeline.enqueue(store, {})
            self.assertEqual(job['id'], pipeline.enqueue(store, {})['id'])
            self.assertIsNone(store.claim(offline=True))
            store.cancel(job['id'])
            retry = pipeline.enqueue(store, {})
            self.assertEqual(store.claim()['id'], retry['id'])
            self.assertEqual(store.all('routes'), [])
            self.assertIsNone(store.claim())

    def test_changed_dependency(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(registry, 'PROJECT', Path(folder)):
            material = Path(folder)/'surface.uasset'
            material.write_bytes(b'first')
            record = {'dependencies': {material.name: registry.sha(material)}}
            material.write_bytes(b'changed')
            with patch.object(registry, 'manifest', return_value=record):
                with self.assertRaisesRegex(ValueError, 'dependency changed'):
                    registry.verify('ws_pool_test')
