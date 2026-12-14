# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import datetime
import json
import shutil
from pathlib import Path
import sqlite3
import uuid
import secrets
import os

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
            version=db.execute('PRAGMA user_version').fetchone()[0]
            if version>1:
                raise ValueError('Studio database is newer than this software')
            if version==0 and db.execute("SELECT 1 FROM sqlite_master WHERE name='routes'").fetchone():
                self.backup('before-v1')
            for table in ('maps','routes','jobs'):
                db.execute(f'CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, payload TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS decisions (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL)')
            for operation in ('UPDATE','DELETE'):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS decisions_no_{operation}
                               BEFORE {operation} ON decisions BEGIN
                               SELECT RAISE(ABORT,'Route decisions are append-only'); END""")

            if version==0:
                db.execute('BEGIN IMMEDIATE')
                for index,payload in db.execute('SELECT rowid,payload FROM routes').fetchall():
                    route=json.loads(payload)
                    route.setdefault('name',f"{route['environment']}_{index:04d}")
                    db.execute('UPDATE routes SET payload=? WHERE rowid=?',(json.dumps(route),index))
                db.execute('PRAGMA user_version=1')

    def backup(self,label='manual'):
        path=self.root/'backups'/(label+'-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.sqlite3')
        path.parent.mkdir(exist_ok=True)
        print('Writing '+str(path),flush=True)
        with self.connect() as source,sqlite3.connect(path) as target:
            source.backup(target)
            if target.execute('PRAGMA quick_check').fetchone()[0]!='ok':
                raise ValueError('Database backup did not pass quick_check')
        return path

    def connect(self):
        db = sqlite3.connect(self.root/'studio.sqlite3',timeout=30)
        return db

    def all(self, table):
        assert table in ('maps','routes','jobs')
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute(f'SELECT payload FROM {table} ORDER BY rowid DESC')]

    def get(self, table, identifier):
        with self.connect() as db:
            return self._get(db,table,identifier)

    def _get(self, db, table, identifier):
        assert table in ('maps','routes','jobs')
        row = db.execute(f'SELECT payload FROM {table} WHERE id=?',(identifier,)).fetchone()
        if row is None:
            raise ValueError('Unknown '+table.rstrip('s')+' '+identifier)
        return json.loads(row[0])

    def _save(self, db, table, value):
        assert table in ('maps','routes','jobs')
        if table=='routes' and not value.get('name'):
            if not db.in_transaction:
                db.execute('BEGIN IMMEDIATE')
            existing=db.execute('SELECT rowid FROM routes WHERE id=?',(value['id'],)).fetchone()
            index=existing[0] if existing else db.execute('SELECT COALESCE(MAX(rowid),0)+1 FROM routes').fetchone()[0]
            value['name']=f"{value['environment']}_{index:04d}"
        value['updated_utc'] = now()
        text = json.dumps(value,allow_nan=False)
        db.execute(f'INSERT INTO {table}(id,payload) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(value['id'],text))
        db.execute('INSERT INTO events(created,payload) VALUES(?,?)',(now(),json.dumps({'table':table,'id':value['id'],'status':value.get('status',value.get('state'))})))
        return value

    def save(self, table, value):
        with self.connect() as db:
            return self._save(db,table,value)

    def update(self, table, identifier, **fields):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            value = self._get(db,table,identifier)
            value.update(fields)
            return self._save(db,table,value)

    def decisions(self):
        with self.connect() as db:
            return [ dict(json.loads(payload),id=key) for key,payload in db.execute('SELECT id,payload FROM decisions ORDER BY id DESC') ]

    def decide(self, reviewed, action, note):
        if action not in ('approve','reject') or not isinstance(note,str) or len(note)>1000:
            raise ValueError('Expected a decision and an optional note of up to 1000 characters')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = self._get(db,'routes',reviewed['id'])
            if row != reviewed:
                raise ValueError('Route changed during review. Refresh and review it again.')
            state = 'approved' if action=='approve' else 'rejected'
            if row['state']==state:
                return row
            if row['state'] in ('collecting','complete') or (action=='approve' and row['state']=='queued'):
                raise ValueError('Collection already queued or completed')
            for payload, in db.execute('SELECT payload FROM jobs').fetchall():
                job = json.loads(payload)
                if job['arguments'].get('route_id')!=row['id'] or job['status'] not in ('queued','running'):
                    continue
                if job['kind']=='validate':
                    raise ValueError('Wait for validation or cancel the pending check before deciding')
                if job['kind']=='collect':
                    if job['status']=='running' or action=='approve':
                        raise ValueError('Pause or cancel collection before deciding')
                    job['status']='cancelled'
                    self._save(db,'jobs',job)
            stamp=now()
            record=dict(route_id=row['id'],version=row['version'],route_sha256=row['sha256'],
                        environment=row['environment'],map_id=row['map_id'],document_path=row['document_path'],
                        decision=state,decided_utc=stamp,previous_state=row['state'],note=note.strip(),
                        validation=row.get('validation'),source='Route Studio')
            decision_id=db.execute('INSERT INTO decisions(payload) VALUES(?)',(json.dumps(record,allow_nan=False),)).lastrowid
            row.update(state=state,decision_id=decision_id,approval=None)
            if action=='approve':
                row['approval']=dict(route_sha256=row['sha256'],map_id=row['map_id'],approved_utc=stamp,
                                     actor='explicit local user action',decision_id=decision_id)
            return self._save(db,'routes',row)

    def enqueue(self, kind, **arguments):
        if kind=='propose':
            from route_studio.ledger import settings
            config = settings(self.root)['planner'] | {'seed':None} | arguments.get('config',{})
            if config.get('seed') is None:
                config['seed']=secrets.randbits(32)
            arguments['config']=config
        for value in self.all('jobs'):
            if value['kind']==kind and value['arguments']==arguments and value['status'] in ('pending','queued','running'):
                return value
        return self.save('jobs',self._job(kind,arguments))

    def _job(self,kind,arguments):
        priorities = {'still':10,'preview':10,'validate':20,'map':30,'world':40,'indoor':40,'propose':0,'collect':100}
        return {'id':kind+'-'+uuid.uuid4().hex[:12],'kind':kind,'arguments':arguments,'priority':priorities[kind],
                'status':'pending' if kind in ('world','indoor') else 'queued','created_utc':now(),'progress':{},'error':None,'pid':None}

    def start_batch(self, identifiers):
        from route_studio import runtime,ledger
        if not isinstance(identifiers,list) or not identifiers or not all(isinstance(k,str) for k in identifiers):
            raise ValueError('Select approved routes to start collection')
        if len(set(identifiers))!=len(identifiers):
            raise ValueError('Duplicate route in batch')
        config=ledger.settings(self.root)
        if self.root==Path(DEFAULT_ROOT):
            from route_studio import operations
            if not Path('/mnt/share/local').is_mount() or not Path(runtime.EDITOR).is_file() or not shutil.which('tmux'):
                raise ValueError('Capture dependencies unavailable. Run spear sequence studio doctor.')
            if not operations.gpu():
                raise ValueError('Cannot read NVIDIA GPU status')
        output_root=Path(config['sequence_root'])
        volume=next(p for p in (output_root,*output_root.parents) if p.exists())
        if not os.access(volume,os.W_OK):
            raise ValueError('Output is not writable: '+str(volume))
        batch='batch-'+uuid.uuid4().hex[:12]
        result=[]
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            jobs=[ json.loads(p) for p, in db.execute('SELECT payload FROM jobs') ]
            reserved={ j['arguments']['route_id'] for j in jobs if j['kind']=='collect' and j['status']!='cancelled' }
            routes=[ json.loads(p) for p, in db.execute('SELECT payload FROM routes') ]
            paths=ledger.history(self,[ r for r in routes if r['id'] in reserved or r.get('dataset_path') ])
            requested=0
            for index,identifier in enumerate(identifiers):
                row=self._get(db,'routes',identifier)
                if identifier in reserved:
                    raise ValueError('Already started or collected. Resume the original job if needed.')
                doc=runtime.valid_approval(self,row)
                if row['state']!='approved':
                    raise ValueError('Route requires explicit approval')
                if any(j['kind']=='validate' and j['status'] in ('queued','running') and j['arguments']['route_id']==identifier for j in jobs):
                    raise ValueError('Wait for route validation to finish')
                duplicate=paths.match(doc)
                if duplicate:
                    raise ValueError('Route '+identifier+' overlaps '+duplicate+'. Remove one from the batch.')
                paths.add(identifier,doc)
                requested+=len(doc['samples'])
                if shutil.disk_usage(volume).free/2**30<config['collection']['minimum_free_gib']+requested*73/600:
                    raise ValueError('Estimated batch size exceeds free space after disk reserve')
                output=Path(config['sequence_root'])/batch/f'{index+1:03d}-{identifier}'
                if output.exists() or Path(str(output)+'.job').exists():
                    raise ValueError('Collection output already exists')
                job=self._job('collect',dict(route_id=identifier,route_sha256=doc['sha256'],output=str(output),
                                             batch_id=batch,position=index+1,batch_size=len(identifiers)))
                result.append(self._save(db,'jobs',job))
                row.update(state='queued')
                self._save(db,'routes',row)
        return result

    def cancel(self,identifier):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            job=self._get(db,'jobs',identifier)
            if job['status'] not in ('pending','queued'):
                raise ValueError('Only pending jobs can be cancelled')
            if job['kind']=='collect':
                row=self._get(db,'routes',job['arguments']['route_id'])
                row['state']='approved'
                self._save(db,'routes',row)
            job['status']='cancelled'
            return self._save(db,'jobs',job)

    def batch_edit(self,identifier,action):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            selected=self._get(db,'jobs',identifier)
            batch=selected['arguments'].get('batch_id')
            if selected['kind']!='collect' or not batch:
                raise ValueError('Choose a collection batch')
            pending=[ json.loads(row[0]) for row in db.execute('SELECT payload FROM jobs') ]
            pending=sorted([ j for j in pending if j['arguments'].get('batch_id')==batch and
                             j['status']=='queued' and not j.get('started_utc') ],key=lambda j:j['arguments']['position'])
            if action=='stop-remaining':
                for job in pending:
                    job['status']='cancelled'
                    route=self._get(db,'routes',job['arguments']['route_id'])
                    route['state']='approved'
                    self._save(db,'routes',route)
                    self._save(db,'jobs',job)
                return dict(cancelled=len(pending))
            if selected not in pending or action not in ('earlier','later'):
                raise ValueError('Choose a pending sequence')
            index=pending.index(selected)+(-1 if action=='earlier' else 1)
            if not 0<=index<len(pending):
                raise ValueError('Already at the end of the queue')
            a,b=selected['arguments'],pending[index]['arguments']
            a['position'],b['position']=b['position'],a['position']
            self._save(db,'jobs',pending[index])
            return self._save(db,'jobs',selected)

    @staticmethod
    def next_sequence(active,jobs):
        args=active['arguments']
        if not args.get('batch_id'):
            return None
        return min((job for job in jobs if job['kind']=='collect'
                    and job['arguments'].get('batch_id')==args['batch_id']
                    and job['arguments']['position']>args['position']
                    and job['status'] not in ('complete','cancelled')),
                   key=lambda job:job['arguments']['position'],default=None)

    def pause_next(self,identifier):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            active=self._get(db,'jobs',identifier)
            if active['status']!='running':
                raise ValueError('Collection is no longer active')
            jobs=[json.loads(p) for p, in db.execute('SELECT payload FROM jobs')]
            job=self.next_sequence(active,jobs)
            if job and job['status']=='paused':
                return job
            if not job or job['status']!='queued':
                raise ValueError('No remaining queued sequence in this batch')
            job.update(status='paused',progress={'phase':'waiting for manual resume'})
            return self._save(db,'jobs',job)

    def claim(self, offline=False, stills_only=False):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            rows = [json.loads(row[0]) for row in db.execute('SELECT payload FROM jobs')]
            candidates = [r for r in rows if (r['status']=='queued' or (r['kind'] in ('world','indoor') and r['status']=='pending')) and ((r['kind']=='propose') == offline)]
            if stills_only:
                candidates=[j for j in candidates if j['kind']=='still']
            for value in sorted(candidates,key=lambda r:(r['priority'],r['created_utc'])):
                batch=value['arguments'].get('batch_id')
                if batch and any(r['arguments'].get('batch_id')==batch
                                 and r['arguments']['position']<value['arguments']['position']
                                 and r['status'] not in ('complete','cancelled') for r in rows):
                    continue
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
        from route_studio.ledger import settings
        config=settings(self.root)
        jobs = self.all('jobs')
        target=Path(config['sequence_root'])
        disk = shutil.disk_usage(next(p for p in (target,*target.parents) if p.exists()))
        for job in jobs:
            if job['kind']=='collect' and job['status']=='running':
                following=self.next_sequence(job,jobs)
                job['can_pause_sequence']=bool(following and following['status']=='queued')
                if following and following['status']=='paused' and not job.get('pause_requested'):
                    job['pause_requested']='sequence'
            if job['kind']=='preview':
                job.get('result',{}).pop('frames',None)
        return {'maps':self.all('maps'),'routes':self.all('routes'),'jobs':jobs,
                'planner':config['planner'],'reserve_gib':config['collection']['minimum_free_gib'],
                'storage':{'free':disk.free,'total':disk.total,'path':str(target)},
                'ledger':{'database':str(self.root/'studio.sqlite3'),'config':str(self.root/'studio.json'),
                          'distance_m':config['distance_m'],'overlap_fraction':config['overlap_fraction']},
                'active_job':next((job for job in jobs if job['status']=='running' and job['kind']!='propose'),None)}
