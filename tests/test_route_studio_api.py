# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import component_sequence_pipeline as pipeline
from route_studio import runtime
from route_studio.api import create_app
from route_studio.store import Store


class StudioAPITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Store(self.root)
        self.client = TestClient(create_app(self.root))
        self.addCleanup(self.client.close)
        self.identity = {'map_sha256':'map-original','rig_sha256':'rig-original'}
        patch = mock.patch.object(runtime,'current_identity',return_value=self.identity)
        patch.start()
        self.addCleanup(patch.stop)
        self.store.save('maps',{'id':'map-one','environment':'sewer',**self.identity})
        self.document = {
            'contract':pipeline.ROUTE_CONTRACT,'environment':'sewer','map_path':'/Game/Test','map_sha256':'map-original',
            'duration_seconds':1,'fps':2,'camera_height_m':1,
            'samples':[ {'index':i,'timestamp_ns':i*500000000,
                         'pose':{'location':{'x':i*10.0,'y':0.0,'z':100.0},
                                 'rotation':{'pitch':0.0,'yaw':0.0,'roll':0.0}}} for i in range(2) ],
        }
        self.document['sha256'] = pipeline.digest(self.document)
        self.document_path = self.root/'routes/route-one.json'
        self.document_path.write_text(json.dumps(self.document))
        self.store.save('routes',{'id':'route-one','map_id':'map-one','environment':'sewer',
                                 'document_path':str(self.document_path),'sha256':self.document['sha256'],
                                 'version':1,'state':'proposed','validation':{},'approval':None})

    def validation(self):
        return {'passed':True,'native':True,'route_sha256':self.document['sha256'],
                'map_id':'map-one','identity':dict(self.identity)}

    def approve(self):
        self.store.update('routes','route-one',validation=self.validation())
        response = self.client.post('/api/routes/route-one/approve',json={})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def test_approval_requires_current_native_validation_and_binds_exact_version(self):
        stale_identity = dict(self.identity,map_sha256='old-map')
        variants = [{},dict(self.validation(),passed=False),dict(self.validation(),native=False),dict(self.validation(),map_id='old-map'),
                    dict(self.validation(),route_sha256='old-route'),
                    dict(self.validation(),identity=stale_identity)]
        for validation in variants:
            with self.subTest(validation=validation):
                self.store.update('routes','route-one',validation=validation)
                response = self.client.post('/api/routes/route-one/approve',json={})
                self.assertEqual(response.status_code,409,response.text)
                self.assertIsNone(self.store.get('routes','route-one')['approval'])
        approved = self.approve()
        self.assertEqual(approved['state'],'approved')
        self.assertEqual(approved['approval']['route_sha256'],self.document['sha256'])
        self.assertEqual(approved['approval']['map_id'],'map-one')
        self.assertIn('approved_utc',approved['approval'])
        with mock.patch.object(runtime,'current_identity',return_value=stale_identity):
            response = self.client.post('/api/batches',json={'route_ids':['route-one']})
        self.assertEqual(response.status_code,409,response.text)
        self.assertEqual(self.store.all('jobs'),[])

    def test_fresh_validation_does_not_override_stale_survey_calibration(self):
        self.store.update('routes','route-one',validation=self.validation())
        self.store.update('maps','map-one',rig_sha256='old-rig')
        response=self.client.post('/api/routes/route-one/approve',json={})
        self.assertEqual(response.status_code,409)
        self.assertIn('route survey',response.json()['error'])
        self.assertEqual(self.store.decisions(),[])

    def test_changed_route_document_cannot_reuse_review_validation_or_approval(self):
        self.approve()
        changed = copy.deepcopy(self.document)
        changed['samples'][1]['pose']['location']['x'] = 20.0
        changed.pop('sha256')
        changed['sha256'] = pipeline.digest(changed)
        self.document_path.write_text(json.dumps(changed))
        for method,path,body in [('get','/api/routes/route-one',None),
                                 ('post','/api/routes/route-one/approve',{}),
                                 ('post','/api/batches',{'route_ids':['route-one']})]:
            with self.subTest(path=path):
                response = getattr(self.client,method)(path,**({'json':body} if body is not None else {}))
                self.assertEqual(response.status_code,409,response.text)
                self.assertIn('changed after review',response.json()['error'])
        self.assertEqual(self.store.all('jobs'),[])

    def test_queue_requires_approval_deduplicates_and_rejection_cancels_pending_capture(self):
        self.store.update('routes','route-one',validation=self.validation())
        response = self.client.post('/api/batches',json={'route_ids':['route-one']})
        self.assertEqual(response.status_code,409,response.text)
        self.approve()
        mixed=self.client.post('/api/batches',json={'route_ids':['route-one','missing-route']})
        self.assertEqual(mixed.status_code,409,mixed.text)
        self.assertEqual(self.store.all('jobs'),[])
        response = self.client.post('/api/batches',json={'route_ids':['route-one']})
        self.assertEqual(response.status_code,202,response.text)
        job = response.json()[0]
        self.assertEqual(job['kind'],'collect')
        self.assertEqual(self.store.get('routes','route-one')['state'],'queued')
        duplicate = self.client.post('/api/batches',json={'route_ids':['route-one']})
        self.assertEqual(duplicate.status_code,409,duplicate.text)
        self.assertEqual(len(self.store.all('jobs')),1)
        rejected = self.client.post('/api/routes/route-one/reject',json={})
        self.assertEqual(rejected.status_code,200,rejected.text)
        self.assertEqual(rejected.json()['state'],'rejected')
        self.assertIsNone(rejected.json()['approval'])
        self.assertEqual(self.store.get('jobs',job['id'])['status'],'cancelled')
        response = self.client.post('/api/batches',json={'route_ids':['route-one']})
        self.assertEqual(response.status_code,409,response.text)

    def test_decisions_survive_reopening_and_keep_prior_versions(self):
        self.store.update('routes','route-one',validation=self.validation())
        url='/api/routes/route-one/'
        self.assertEqual(self.client.post(url+'approve',json={'route_sha256':'stale'}).status_code,409)
        self.assertEqual(self.client.get('/api/decisions').json(),[])
        approved=self.approve()
        self.assertEqual(self.client.post(url+'approve',json={}).status_code,200)
        self.assertEqual(self.client.post(url+'reject',json={'note':'Too dark'}).status_code,200)
        self.store.update('routes','route-one',version=2,sha256='new-version')
        with TestClient(create_app(self.root)) as reopened:
            rows=reopened.get('/api/decisions').json()
        self.assertEqual([row['decision'] for row in rows],['rejected','approved'])
        self.assertEqual(rows[0]['note'],'Too dark')
        self.assertEqual(rows[1]['id'],approved['approval']['decision_id'])
        self.assertEqual(rows[1]['route_sha256'],self.document['sha256'])
        self.assertEqual(rows[1]['validation'],self.validation())
        self.assertEqual(rows[0]['version'],1)

    def test_manual_batch_checks_geometry_before_reserving_any_routes(self):
        first=self.approve()
        def another(identifier,z):
            doc=copy.deepcopy(self.document)
            for sample in doc['samples']:
                pos=sample['pose']['location']
                pos.update(x=10-pos['x'],y=pos['y']+15,z=z)
            doc.pop('sha256')
            doc['sha256']=pipeline.digest(doc)
            path=self.root/'routes'/(identifier+'.json')
            path.write_text(json.dumps(doc))
            self.store.save('routes',dict(first,id=identifier,sha256=doc['sha256'],document_path=str(path),
                validation=dict(self.validation(),route_sha256=doc['sha256']),state='validated',approval=None))
            self.assertEqual(self.client.post('/api/routes/'+identifier+'/approve',json={}).status_code,200)
        another('reverse',100)
        another('other-deck',400)
        self.assertEqual(self.store.all('jobs'),[])
        self.assertEqual(self.client.post('/api/queue',json={'route_ids':['route-one']}).status_code,404)
        bad=self.client.post('/api/batches',json={'route_ids':['route-one','reverse']})
        self.assertEqual(bad.status_code,409)
        self.assertIn('overlaps',bad.text)
        self.assertEqual(self.store.all('jobs'),[])
        self.assertEqual(self.store.get('routes','route-one')['state'],'approved')
        jobs=self.client.post('/api/batches',json={'route_ids':['route-one','other-deck']}).json()
        self.assertEqual([ j['arguments']['position'] for j in jobs ],[1,2])
        self.assertEqual(len({ j['arguments']['batch_id'] for j in jobs }),1)
        self.assertEqual(self.client.post('/api/batches',json={'route_ids':['reverse'],'repeat':True}).status_code,409)
        self.assertEqual(self.store.claim()['id'],jobs[0]['id'])
        self.assertEqual(self.client.post('/api/jobs/'+jobs[0]['id']+'/cancel').status_code,409)
        self.assertIsNone(self.store.claim())
        held=self.client.post('/api/jobs/'+jobs[0]['id']+'/pause',json={'boundary':'sequence'})
        self.assertEqual(held.json()['id'],jobs[1]['id'])
        self.store.update('jobs',jobs[0]['id'],status='complete')
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.client.post('/api/jobs/'+jobs[1]['id']+'/resume').status_code,200)
        self.assertEqual(self.store.claim()['id'],jobs[1]['id'])

    def test_pause_controls_follow_batch_and_hold_only_next_job(self):
        def add(position):
            return self.store.enqueue('collect',batch_id='b',position=position,output=str(self.root/str(position)))
        first=add(1)
        self.store.claim()
        def active():
            return self.store.state()['active_job']
        self.assertFalse(active()['can_pause_sequence'])
        second=add(2)
        third=add(3)
        self.assertTrue(active()['can_pause_sequence'])
        path='/api/jobs/'+first['id']+'/pause'
        for _ in range(2):
            held=self.client.post(path,json={'boundary':'sequence'})
            self.assertEqual(held.json()['id'],second['id'])
        self.assertEqual(active()['pause_requested'],'sequence')
        self.assertEqual(self.store.get('jobs',third['id'])['status'],'queued')
        self.store.update('jobs',second['id'],status='queued')
        self.assertFalse(active().get('pause_requested'))
        with mock.patch('component_sequence_jobs.pause',return_value={'pause_requested':'position'}):
            self.assertEqual(self.client.post(path,json={'boundary':'position'}).status_code,200)
        self.assertEqual(active()['pause_requested'],'position')

    def test_preview_waits_for_validation_then_precedes_mapping_and_collection(self):
        collection = self.store.enqueue('collect',route_id='route-one',output=str(self.root/'capture'))
        mapping = self.store.enqueue('map',environment='sewer',config={})
        proposal = self.store.enqueue('propose',map_id='map-one',config={})
        response = self.client.post('/api/routes/route-one/preview',json={'light_percent':50})
        self.assertEqual(response.status_code,202,response.text)
        preview = response.json()
        dependencies = preview['arguments']['depends_on']
        self.assertEqual(len(dependencies),1)
        validator = self.store.get('jobs',dependencies[0])
        self.assertEqual(validator['kind'],'validate')
        self.assertEqual(self.store.claim(offline=True)['id'],proposal['id'])
        self.assertEqual(self.store.claim()['id'],validator['id'])
        self.store.update('jobs',validator['id'],status='complete')
        self.assertEqual(self.store.claim()['id'],preview['id'])
        self.store.update('jobs',preview['id'],status='complete')
        self.assertEqual(self.store.claim()['id'],mapping['id'])
        self.store.update('jobs',mapping['id'],status='complete')
        self.assertEqual(self.store.claim()['id'],collection['id'])

    def test_failed_preview_prerequisite_prevents_render_and_duplicate_validation(self):
        first = self.client.post('/api/routes/route-one/preview',json={}).json()
        second = self.client.post('/api/routes/route-one/preview',json={}).json()
        self.assertEqual(first['id'],second['id'])
        validators = [ job for job in self.store.all('jobs') if job['kind'] == 'validate' ]
        self.assertEqual(len(validators),1)
        self.store.update('jobs',validators[0]['id'],status='failed',error='Unsupported floor')
        self.assertIsNone(self.store.claim())
        preview = self.store.get('jobs',first['id'])
        self.assertEqual(preview['status'],'failed')
        self.assertIn('prerequisite',preview['error'])


if __name__ == '__main__':
    unittest.main()
