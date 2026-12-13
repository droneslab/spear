# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Compare absolute 3D paths, independent of frame rate, direction and route IDs."""
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree


def settings(root):
    from route_studio.planner import DEFAULTS
    defaults = dict(distance_m=.5,overlap_fraction=.85,reverse_is_duplicate=True,
                    sequence_root=str(root.parent/'sequences'),imports=[],
                    server=dict(host='tailscale',port=8782),planner=dict(DEFAULTS),
                    collection=dict(profile='quality',minimum_free_gib=500,automatic_start=False),
                    survey=dict(max_columns=8000000,deadline_seconds=3600))
    path = root/'studio.json'
    if path.exists():
        data = json.loads(path.read_text())
        dedup = data.pop('deduplication',{})
        if set(dedup)-{'distance_m','overlap_fraction','reverse_is_duplicate'}:
            raise ValueError('Unknown deduplication setting')
        data.update(dedup)
        if set(data)-set(defaults):
            raise ValueError('Unknown Studio configuration key in '+str(path))
        for key in ('server','collection','planner','survey'):
            values=data.pop(key,{})
            if key=='planner' and 'shortlist' in values:
                values['count']=values.pop('shortlist')
            if not isinstance(values,dict) or set(values)-set(defaults[key]):
                raise ValueError('Invalid '+key+' settings')
            defaults[key].update(values)
        defaults.update(data)
    collection=defaults['collection']
    if collection['profile']!='quality' or collection['automatic_start'] is not False or collection['minimum_free_gib']<0:
        raise ValueError('Use quality, manual start and a nonnegative disk reserve')
    if defaults['reverse_is_duplicate'] is not True:
        raise ValueError('Reverse travel is included in the path ledger')
    if not 0<int(defaults['server']['port'])<65536:
        raise ValueError('Invalid server port')
    from route_studio.planner import _configuration
    _configuration(defaults['planner'])
    if not 0 < defaults['distance_m'] <= 5 or not 0 < defaults['overlap_fraction'] <= 1:
        raise ValueError('Invalid path duplicate thresholds')
    output = Path(defaults['sequence_root'])
    if not output.is_absolute() or output.resolve().is_relative_to('/mnt/share/nas'):
        raise ValueError('Use an absolute local sequence root')
    return defaults


def samples(doc):
    points = np.array([ [s['pose']['location'][axis]/100 for axis in 'xyz'] for s in doc['samples'] ])
    length = np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
    positions = np.linspace(0,length[-1],max(2,int(np.ceil(length[-1]/.2))+1))
    return np.column_stack([ np.interp(positions,length,column) for column in points.T ])


class Paths:
    def __init__(self, config):
        self.radius = config['distance_m']
        self.threshold = config['overlap_fraction']
        self.entries = []

    def add(self, identifier, doc):
        self.entries.append((identifier,doc['environment'],cKDTree(samples(doc))))

    def match(self, doc):
        points = samples(doc)
        for identifier,environment,tree in self.entries:
            if environment!=doc['environment']:
                continue
            if np.any(points.max(0)+self.radius < tree.mins) or np.any(points.min(0)-self.radius > tree.maxes):
                continue
            forward = np.mean(tree.query(points)[0]<=self.radius)
            if forward>=self.threshold:
                reverse = np.mean(cKDTree(points).query(tree.data)[0]<=self.radius)
                if reverse>=self.threshold:
                    return identifier
        return None


def history(store, rows):
    from route_studio.runtime import document
    from route_studio.library import load
    config=settings(store.root)
    paths = Paths(config)
    for entry in config['imports']:
        paths.add(entry['id'],load(entry).manifest['route'])
    for row in rows:
        paths.add(row['id'],document(store,row))
    return paths


def catalog(store):
    from route_studio.runtime import document
    paths=history(store,[])
    records=[]
    jobs=store.all('jobs')
    for row in reversed(store.all('routes')):
        doc=document(store,row)
        match=paths.match(doc)
        paths.add(row['id'],doc)
        collections=[ dict(job_id=j['id'],status=j['status'],**j['arguments']) for j in jobs
                      if j['kind']=='collect' and j['arguments']['route_id']==row['id'] ]
        records.append(dict(route_id=row['id'],environment=row['environment'],route_sha256=row['sha256'],
                            document_path=row['document_path'],state=row['state'],decision_id=row.get('decision_id'),
                            overlaps=match,collections=collections))
    return records
