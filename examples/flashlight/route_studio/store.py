# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import datetime
import json
import shutil
from pathlib import Path
import sqlite3
import uuid

DEFAULT_ROOT = '/mnt/share/local/eph/clid-sim-dataset/route-studio'


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class Store:
    def __init__(self, root=DEFAULT_ROOT):
        self.root = Path(root).expanduser().resolve()
        if self.root.is_relative_to('/mnt/share/nas'):
            raise ValueError('Use local Studio storage')
        for folder in ('maps','routes','previews','validations','jobs','logs'):
            (self.root/folder).mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            for table in ('maps','routes','jobs'):
                db.execute(f'CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, payload TEXT)')

    def connect(self):
        db = sqlite3.connect(self.root/'studio.sqlite3',timeout=30)
        return db

    def all(self, table):
        assert table in ('maps','routes','jobs')
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute(f'SELECT payload FROM {table} ORDER BY rowid DESC')]

    def get(self, table, identifier):
        assert table in ('maps','routes','jobs')
        with self.connect() as db:
            row = db.execute(f'SELECT payload FROM {table} WHERE id=?',(identifier,)).fetchone()
        if row is None:
            raise ValueError('Unknown '+table.rstrip('s')+' '+identifier)
        return json.loads(row[0])

    def save(self, table, value):
        assert table in ('maps','routes','jobs')
        value['updated_utc'] = now()
        text = json.dumps(value,allow_nan=False)
        with self.connect() as db:
            db.execute(f'INSERT INTO {table}(id,payload) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(value['id'],text))
            db.execute('INSERT INTO events(created,payload) VALUES(?,?)',(now(),json.dumps({'table':table,'id':value['id'],'status':value.get('status',value.get('state'))})))
        return value

    def update(self, table, identifier, **fields):
        value = self.get(table,identifier)
        value.update(fields)
        return self.save(table,value)

    def enqueue(self, kind, **arguments):
        priorities = {'preview':10,'validate':20,'map':30,'propose':0,'collect':100}
        for value in self.all('jobs'):
            if value['kind']==kind and value['arguments']==arguments and value['status'] in ('queued','running'):
                return value
        value = {'id':kind+'-'+uuid.uuid4().hex[:12],'kind':kind,'arguments':arguments,'priority':priorities[kind],
                 'status':'queued','created_utc':now(),'progress':{},'error':None,'pid':None}
        return self.save('jobs',value)

    def claim(self, offline=False):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            rows = [json.loads(row[0]) for row in db.execute('SELECT payload FROM jobs')]
            candidates = [r for r in rows if r['status']=='queued' and ((r['kind']=='propose') == offline)]
            for value in sorted(candidates,key=lambda r:(r['priority'],r['created_utc'])):
                dependencies = value['arguments'].get('depends_on',[])
                statuses = {r['id']:r['status'] for r in rows}
                if any(statuses.get(key) in ('failed','cancelled','interrupted') for key in dependencies):
                    value.update(status='failed',error='A prerequisite did not complete')
                    db.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(value),value['id']))
                    continue
                if not all(statuses.get(key)=='complete' for key in dependencies):
                    continue
                value.update(status='running',started_utc=now(),updated_utc=now(),progress={})
                db.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(value),value['id']))
                return value
        return None

    def state(self):
        jobs = self.all('jobs')
        disk = shutil.disk_usage(self.root)
        for job in jobs:
            if job['kind']=='preview':
                job.get('result',{}).pop('frames',None)
        return {'maps':self.all('maps'),'routes':self.all('routes'),'jobs':jobs,
                'storage':{'free':disk.free,'total':disk.total,'path':str(self.root.parent/'sequences')},
                'active_job':next((job for job in jobs if job['status']=='running' and job['kind']!='propose'),None)}
