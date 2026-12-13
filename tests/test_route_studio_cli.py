# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import contextlib
import hashlib
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
from route_studio import cli
from route_studio.store import Store


class RouteStudioCliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.store = Store(self.root)

    def add_map(self, identifier='map-sewer', environment='sewer'):
        return self.store.save('maps', {'id':identifier, 'environment':environment,
                                       'map_sha256':'native-map-sha', 'path':str(self.root/'maps'/identifier)})

    def run_cli(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()):
            return cli.main([*argv,'--root',str(self.root)])

    def route_file(self):
        value = {'contract':'spear.component_route.v1', 'environment':'sewer', 'map_path':'/Game/Test',
                 'map_sha256':'native-map-sha', 'duration_seconds':0.2, 'fps':10,
                 'speed_mps':0.5, 'camera_height_m':1.0, 'samples':[
                     {'index':i, 'timestamp_ns':i*100_000_000,
                      'pose':{'location':{'x':i*5.0,'y':0.0,'z':100.0},
                              'rotation':{'pitch':0.0,'yaw':0.0,'roll':0.0}}}
                     for i in range(2)
                 ]}
        value['sha256'] = hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False).encode()).hexdigest()
        path = self.root/'input.json'
        path.write_text(json.dumps(value))
        return path

    def test_propose_requires_a_map_and_queues_explicit_motion_constraints(self):
        with self.assertRaisesRegex(ValueError, 'build-map sewer'):
            self.run_cli('propose','--env','sewer')
        self.add_map()
        job = self.run_cli('propose', '--env','sewer','--duration','30','--fps','5','--candidates','12',
                           '--count','3','--start','1','2','--heading','45','--waypoint','3','4',
                           '--waypoints','[[2,3]]','--layer','2','--output-dir',str(self.root/'export'))
        self.assertEqual(job['kind'], 'propose')
        arguments = job['arguments']
        self.assertEqual(arguments['map_id'], 'map-sewer')
        self.assertEqual(arguments['output_dir'], str(self.root/'export'))
        config = arguments['config']
        self.assertEqual(config['duration_seconds'], 30)
        self.assertEqual(config['fps'], 5)
        self.assertEqual(config['candidates'], 12)
        self.assertEqual(config['count'], 3)
        self.assertEqual(config['start_m'], [1.0,2.0])
        self.assertEqual(config['heading_deg'], 45)
        self.assertEqual(config['waypoints'], [[2.0,3.0],[3.0,4.0]])
        self.assertEqual(config['layer_id'], 2)
        self.assertEqual(config['max_yaw_rate_deg_s'], 15)
        self.assertEqual(config['max_yaw_accel_deg_s2'], 10)
        self.assertEqual(config['min_turn_radius_m'], 0.8)
        self.assertEqual(self.store.all('routes'), [])

    def test_preview_imports_one_immutable_unapproved_document_and_queues_dependencies(self):
        self.add_map()
        source = self.route_file()
        original = source.read_bytes()
        first = self.run_cli('preview','--route',str(source),'--light-percent','70')
        second = self.run_cli('preview','--route',str(source),'--light-percent','70')
        self.assertEqual(first['id'], second['id'])
        routes = self.store.all('routes')
        self.assertEqual(len(routes), 1)
        row = routes[0]
        self.assertEqual(row['state'], 'proposed')
        self.assertIsNone(row['approval'])
        self.assertEqual(row['validation'], {})
        self.assertEqual(source.read_bytes(), original)
        self.assertNotEqual(Path(row['document_path']), source)
        self.assertEqual(json.loads(Path(row['document_path']).read_text()), json.loads(original))
        validate = next(job for job in self.store.all('jobs') if job['kind'] == 'validate')
        self.assertEqual(first['arguments']['depends_on'], [validate['id']])
        self.assertEqual(first['arguments']['light_percent'], 70)
        self.assertFalse(any(job['kind'] == 'collect' for job in self.store.all('jobs')))

    def test_preview_rejects_changed_route_or_wrong_map_identity(self):
        self.add_map()
        source = self.route_file()
        value = json.loads(source.read_text())
        value['samples'][0]['pose']['location']['x'] = 100
        source.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, 'checksum'):
            self.run_cli('preview','--route',str(source))
        source = self.route_file()
        self.store.update('maps','map-sewer',map_sha256='different-map')
        with self.assertRaisesRegex(ValueError, 'map hash differs'):
            self.run_cli('preview','--route',str(source))
        self.assertEqual(self.store.all('routes'), [])

    def test_build_map_normalizes_mall_and_preserves_budgets(self):
        job = self.run_cli('build-map','--env','mall','--resolution-m','.2','--max-fine-cells','1000',
                           '--deadline-seconds','120','--force')
        self.assertEqual(job['arguments']['environment'], 'shopping_mall_scene')
        self.assertEqual(job['arguments']['config'], {'resolution_m':0.2, 'max_fine_cells':1000,
                                                     'deadline_seconds':120.0, 'force':True})

    def test_occupied_port_is_skipped(self):
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1',0))
            original = occupied.getsockname()[1]
            selected = cli._available_port('127.0.0.1',original)
        self.assertNotEqual(selected, original)

    def test_start_reuses_persisted_endpoint_without_another_server(self):
        endpoint = {'host':'100.90.92.76', 'port':8782, 'url':'http://100.90.92.76:8782/'}
        (self.root/'endpoint.json').write_text(json.dumps(endpoint))
        response = mock.MagicMock()
        response.__enter__.return_value.status = 200
        args = SimpleNamespace(root=str(self.root),host=None,port=None)
        with mock.patch.object(cli,'_has_session',return_value=True), mock.patch.object(cli,'_run') as run, \
                mock.patch.object(cli,'_available_port') as available, \
                mock.patch.object(cli.urllib.request,'urlopen',return_value=response), \
                contextlib.redirect_stdout(io.StringIO()):
            result = cli._start(args)
        run.assert_not_called()
        available.assert_not_called()
        self.assertEqual(result['url'], endpoint['url'])
        saved = json.loads((self.root/'endpoint.json').read_text())
        self.assertEqual(saved['port'], 8782)
        self.assertIn('worker_session', saved)
        self.assertIn('web_session', saved)


if __name__ == '__main__':
    unittest.main()
