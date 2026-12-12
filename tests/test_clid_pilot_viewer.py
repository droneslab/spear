# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'examples/flashlight'))
import clid_pilot_viewer as viewer
import clid_sim_dataset as sim


class PilotViewerTests(unittest.TestCase):
    def test_default_preview_uses_joint_useful_bracket_instead_of_clipped_reference(self):
        record = {'schedule':{'gain_db':12},'captures':[],'sweep_quality':{'code_statistics':{}}}
        for exposure,gain,median,clipping in [(4000,12,65535,0.96),(250,0,3000,0.0),(1000,6,20000,0.02)]:
            for eye in ('left','right'):
                path = f'{exposure}-{gain}-{eye}.npy'
                record['captures'].append({'path':path,'power_percent':50,'exposure_us':exposure,'gain_db':gain,'eye':eye})
                record['sweep_quality']['code_statistics'][path] = {
                    'uint16_ceiling_fraction':clipping,'p50_code':median,'p99_code':max(5000,median),'p01_code':0}
        self.assertEqual(viewer.PilotStore.default_coordinate(None,record),{'power':50,'exposure':250,'gain':0.0})

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)/'pilot'
        cls.root.mkdir()
        spec = sim.DatasetSpec(width=4, height=4, exposures_us=(250,1000,4000,16667,66667),
                               gains_db=(0,6,12,18))
        writer = sim.DatasetWriter(cls.root/'dataset', spec=spec)
        cls.scene_id = 'scene-000001'
        cls.identifier = f'sewer/{cls.scene_id}'
        cls.config_path = cls.root/'pilot-config.json'
        cls.config_path.write_text(json.dumps({'authorized_limit':100, 'campaign_total':1000}))
        cls.config_sha256 = sim.sha256_file(cls.config_path)
        writer.manifest['auto_pilot'] = {'config_sha256':cls.config_sha256}
        writer._write_manifest()
        (cls.root/'pilot-state.json').write_text(json.dumps({'config_sha256':cls.config_sha256}))
        scene = writer.begin_scene(environment_id='sewer', scene_id=cls.scene_id,
                                   pose={'location':{'x':0,'y':0,'z':100},'rotation':{'pitch':0,'yaw':0,'roll':0}},
                                   map_path=sim.ENVIRONMENTS['sewer']['map_path'])
        for power in spec.light_levels_percent:
            for exposure in spec.exposures_us:
                for gain in spec.gain_values:
                    for eye in sim.SUPPORTED_EYES:
                        base = 1000 + power*10 + exposure//1000 + int(gain)*100 + (7 if eye == 'right' else 0)
                        scene.write_array(power_percent=power, exposure_us=exposure, gain_db=gain,
                                          eye=eye, array=np.arange(16,dtype='<u2').reshape(4,4) + base,
                                          transaction_identity=f'parent-{power}')
        cls.final = scene.complete()
        (cls.root/'progress.json').write_text(json.dumps({'state':'pilot_complete_review_pending',
            'authorized_limit':100, 'campaign_total':1000,
            'accepted_scene_count':100, 'scenes':[{'scene_id':cls.scene_id,'qualified':True}]}))
        (cls.root/'visual-review.json').write_text('{}')
        cls.reference = Path(cls.temporary.name)/'reference.json'
        cls.reference.write_text(json.dumps({'scene_count':249,'median_depth_bins':{'counts':[1,32,111,56,38,11]}}))
        cls.store = viewer.PilotStore(cls.root,cls.reference)
        cls.server = viewer.ThreadingHTTPServer(('127.0.0.1',0),viewer.handler_for(cls.store))
        cls.thread = threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'
        cls.client = build_opener(ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temporary.cleanup()

    def request(self, route, **query):
        url = self.url + route + ('?' + urlencode(query) if query else '')
        try:
            with self.client.open(url,timeout=10) as response:
                return response.status,response.read(),response.headers.get('Content-Type')
        except HTTPError as error:
            return error.code,error.read(),error.headers.get('Content-Type')

    def receipt(self):
        return {'accepted_scene_ids':[self.scene_id], 'config_sha256':self.config_sha256,
                'scene_manifest_sha256':{self.scene_id:sim.sha256_file(self.final/'scene.json')}}

    def test_initial_html_uses_verified_counts_before_javascript_runs(self):
        try:
            for valid in (True, False):
                with self.subTest(valid=valid):
                    receipt = self.receipt()
                    if not valid:
                        receipt['scene_manifest_sha256'][self.scene_id] = '0'*64
                    (self.root/'visual-review.json').write_text(json.dumps(receipt))
                    status, body, mime = self.request('/')
                    html = body.decode()
                    self.assertEqual((status, mime), (200, 'text/html; charset=utf-8'))
                    self.assertIn('<strong id="qualified">1 / 100</strong>', html)
                    self.assertIn(f'<strong id="accepted">{int(valid)}</strong>', html)
                    self.assertIn(f'<strong id="remaining">{1000 - int(valid):,}</strong>', html)
                    self.assertNotIn('Connecting', html)
                    self.assertNotIn('Becomes 900 after 100 are accepted', html)
                    self.assertNotIn('{{', html)
                    self.assertIn('<noscript>', html)
        finally:
            (self.root/'visual-review.json').write_text('{}')

    def test_catalog_never_accepts_qualified_or_progress_counter_alone(self):
        (self.root/'visual-review.json').write_text('{}')
        status,body,_ = self.request('/api/catalog')
        result = json.loads(body)
        self.assertEqual(status,200)
        self.assertEqual(result['counts']['qualified'],1)
        self.assertEqual(result['counts']['accepted'],0)
        self.assertEqual(result['counts']['campaign_remaining'],1000)
        (self.root/'visual-review.json').write_text(json.dumps(self.receipt()))
        status,body,_ = self.request('/api/catalog')
        self.assertEqual(json.loads(body)['counts']['accepted'],1)
        self.assertEqual(json.loads(body)['counts']['campaign_remaining'],999)
        (self.root/'visual-review.json').write_text('{}')

    def test_gallery_catalog_excludes_bulk_diagnostics_but_inspector_keeps_them(self):
        status, body, _ = self.request('/api/catalog')
        self.assertEqual(status, 200)
        self.assertLess(len(body), 10000)
        row = json.loads(body)['scenes'][0]
        for name in ('sweep_quality', 'pilot_signal_gate', 'temporal_qa'):
            self.assertNotIn(name, row)
        status, body, _ = self.request('/api/scene', id=self.identifier)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), json.loads((self.final/'scene.json').read_text()))

    def test_initial_gallery_links_and_stereo_page_work_without_javascript(self):
        (self.root/'visual-review.json').write_text(json.dumps(self.receipt()))
        try:
            status, body, _ = self.request('/', map='sewer', page=999)
            html = body.decode()
            self.assertEqual(status, 200)
            self.assertIn('<a class="card" href="/scene?', html)
            self.assertIn('<img src="/api/image?', html)
            self.assertIn('1–1 of 1', html)
            self.assertIn('value="sewer" selected', html)
            self.assertLess(html.index('<div id="gallery"'), html.index('<h2>Live progress'))
            self.assertEqual(self.request('/', page='not-a-page')[0], 422)
            self.assertNotIn('<a class="card"', self.request('/', map='museum')[1].decode())
            status, body, _ = self.request('/scene', id=self.identifier)
            self.assertEqual(status, 200)
            self.assertIn('/ 220 stereo pairs', body.decode())
            self.assertEqual(body.decode().count('<img src="/api/image?'), 2)
            self.assertIn('<button type="submit">Show pair</button>', body.decode())
            self.assertNotIn('<script>', body.decode())
            self.assertEqual(self.request('/scene', id='../../etc/passwd')[0], 404)
            self.assertEqual(self.request('/scene', id=self.identifier, power=50, exposure=4000, gain=99)[0], 404)
        finally:
            (self.root/'visual-review.json').write_text('{}')

    def test_missing_or_stale_review_bindings_do_not_count_as_accepted(self):
        for damage in ('missing_config', 'wrong_config', 'missing_scene_hash', 'wrong_scene_hash',
                       'unknown_scene', 'malformed_accepted_ids'):
            with self.subTest(damage=damage):
                receipt = self.receipt()
                if damage == 'missing_config':
                    receipt.pop('config_sha256')
                elif damage == 'wrong_config':
                    receipt['config_sha256'] = '0'*64
                elif damage == 'missing_scene_hash':
                    receipt.pop('scene_manifest_sha256')
                elif damage == 'wrong_scene_hash':
                    receipt['scene_manifest_sha256'][self.scene_id] = '0'*64
                elif damage == 'unknown_scene':
                    receipt['accepted_scene_ids'].append('unknown-scene')
                else:
                    receipt['accepted_scene_ids'] = None
                (self.root/'visual-review.json').write_text(json.dumps(receipt))
                status,body,_ = self.request('/api/catalog')
                result = json.loads(body)
                self.assertEqual(status,200)
                self.assertEqual(result['counts']['accepted'],0)
                self.assertEqual(result['counts']['campaign_remaining'],1000)
                self.assertTrue(result['review_receipt']['issues'])
        (self.root/'visual-review.json').write_text('{}')

    def test_changed_scene_or_config_invalidates_a_previous_review(self):
        for path in (self.config_path,self.final/'scene.json'):
            with self.subTest(path=path):
                original = path.read_bytes()
                (self.root/'visual-review.json').write_text(json.dumps(self.receipt()))
                self.assertEqual(self.store.catalog()['counts']['accepted'],1)
                try:
                    path.write_bytes(original + b'\n ')
                    result = self.store.catalog()
                    self.assertEqual(result['counts']['accepted'],0)
                    self.assertTrue(result['review_receipt']['issues'])
                finally:
                    path.write_bytes(original)
                self.assertEqual(self.store.catalog()['counts']['accepted'],1)
        (self.root/'visual-review.json').write_text('{}')

    def test_unchanged_review_hashes_are_cached_between_catalog_polls(self):
        (self.root/'visual-review.json').write_text(json.dumps(self.receipt()))
        self.store.hash_cache.clear()
        with mock.patch.object(viewer.hashlib,'sha256',wraps=viewer.hashlib.sha256) as hasher:
            self.assertEqual(self.store.catalog()['counts']['accepted'],1)
            self.assertEqual(hasher.call_count,2)
            self.assertEqual(self.store.catalog()['counts']['accepted'],1)
            self.assertEqual(hasher.call_count,2)
        (self.root/'visual-review.json').write_text('{}')

    def test_scene_has_all_220_pairs_and_each_gain_selects_its_actual_pixels(self):
        status,body,_ = self.request('/api/scene',id=self.identifier)
        record = json.loads(body)
        self.assertEqual(status,200)
        self.assertEqual(len(record['captures']),440)
        medians = []
        for gain in (0,6,12,18):
            status,body,_ = self.request('/api/sample',scene=self.identifier,power=50,exposure=4000,gain=gain,stops=0)
            sample = json.loads(body)
            self.assertEqual(status,200)
            self.assertEqual(sample['coordinate']['gain'],gain)
            left = sample['eyes']['left']['stats']['quantiles_dn'][2]
            right = sample['eyes']['right']['stats']['quantiles_dn'][2]
            self.assertEqual(left,1511.5 + gain*100)
            self.assertEqual(right-left,7)
            medians.append(left)
        self.assertEqual(len(set(medians)),4)

    def test_display_stops_change_preview_only_and_cache_stays_local(self):
        before = {str(p):sim.sha256_file(p) for p in self.final.rglob('*') if p.is_file()}
        images = []
        for stops in (0,2,4):
            status,body,mime = self.request('/api/image',scene=self.identifier,power=50,
                                            exposure=4000,gain=12,eye='left',stops=stops)
            self.assertEqual((status,mime),(200,'image/jpeg'))
            self.assertTrue(body.startswith(b'\xff\xd8'))
            images.append(body)
        self.assertEqual(len(set(images)),3)
        self.assertTrue(list((self.root/'viewer-cache').glob('*.jpg')))
        self.assertEqual(before,{str(p):sim.sha256_file(p) for p in self.final.rglob('*') if p.is_file()})

    def test_arbitrary_paths_traversal_bad_coordinates_and_posts_are_denied(self):
        for route,query,expected in [
            ('/api/file',{'path':'/etc/passwd'},404),
            ('/api/scene',{'id':'../../etc/passwd'},404),
            ('/api/catalog',{'path':'/mnt/share/nas/eph/clid-v2-dataset'},400),
            ('/api/sample',{'scene':self.identifier,'power':50,'exposure':4000,'gain':'nan'},422),
            ('/api/sample',{'scene':self.identifier,'power':50,'exposure':4000,'gain':99},404),
            ('/api/image',{'scene':self.identifier,'power':50,'exposure':4000,'gain':12,'eye':'other'},422),
            ('/api/sample',{'scene':self.identifier,'power':50,'exposure':4000,'gain':12,'stops':3},422),
        ]:
            with self.subTest(route=route,query=query):
                self.assertEqual(self.request(route,**query)[0],expected)
        with self.assertRaises(HTTPError) as error:
            self.client.open(Request(self.url+'/api/catalog',data=b'{}',method='POST'))
        self.assertEqual(error.exception.code,405)

    def test_declared_array_or_scout_symlinks_cannot_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            outside = path/'outside.npy'
            outside.write_bytes(b'preserve')
            pilot = path/'pilot'
            pilot.mkdir()
            (pilot/'link.npy').symlink_to(outside)
            with self.assertRaises(viewer.RequestError):
                viewer.inside(pilot,'link.npy')
            (pilot/'dataset').symlink_to(path)
            with self.assertRaises(viewer.RequestError):
                viewer.PilotStore(pilot,self.reference)


if __name__ == '__main__':
    unittest.main()
