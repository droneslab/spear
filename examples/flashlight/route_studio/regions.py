# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Build compact routing graphs before elevation slices are applied."""

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree


def export(folder, source, cloud, points, single, i, j, valid, original_ids, ref):
    folder = Path(folder)
    manifest = json.loads((folder/'manifest.json').read_text())
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if manifest['id'] != cloud['map_id'] or manifest['identity']['native_sha256'] != digest:
        raise ValueError('Survey identity mismatch')
    # The scan stores a direction bit. Exclude it when more than one stacked
    # neighbor could have been the successful sweep. Input is sorted by XY then Z.
    i,j = i[valid],j[valid]
    ambiguous = np.zeros(len(i),bool)
    for delta in (-1,1):
        other = np.clip(j+delta,0,len(points)-1)
        ambiguous |= np.all(points[j,:2] == points[other,:2],axis=1) & (np.abs(points[i,2]-points[other,2]) <= 20.001)
    i,j = i[~ambiguous],j[~ambiguous]
    graph = coo_matrix((np.ones(len(i),np.uint8),(i,j)),shape=(len(points),len(points))).tocsr()
    labels = connected_components(graph,directed=False)[1]
    # Each original component can split into smaller regions. Preserve the
    # diagnostic id for the largest, and give any fragments separate ids.
    idx = np.flatnonzero(single)
    distance,nearest = cKDTree(points[idx]).query(ref)
    refs = np.bincount(labels[idx[nearest[distance<=20]]],minlength=len(points))
    idx = idx[np.argsort(labels[idx],kind='stable')]
    groups = np.split(idx,1+np.flatnonzero(np.diff(labels[idx])))
    groups.sort(key=len,reverse=True)
    used = set()
    rows = []
    flags = np.zeros(len(points),np.uint8)
    np.bitwise_or.at(flags,j,np.where(points[i,0]!=points[j,0],1,2).astype(np.uint8))
    chunks = []
    for u in groups:
        if len(u)<2:
            continue
        k = int(original_ids[u[0]])
        if k in used:
            k = len(points)+int(u[0])
        used.add(k)
        xyz = points[u]/100
        cells = np.rint((xyz[:,:2]-manifest['origin_xy_m'])/manifest['resolution_m']).astype(int)
        if len(np.unique(cells,axis=0))!=len(u):
            raise ValueError('Overlapping supports in a single component')
        rows.append(dict(id=k,count=len(u),low=xyz.min(0).tolist(),high=xyz.max(0).tolist(),
                         references=int(refs[labels[u[0]]])))
        chunks.append(np.column_stack((cells,xyz[:,2],flags[u])).astype(np.float32))
    path = folder/'network.npz'
    print('Writing',path,flush=True)
    with path.with_suffix('.tmp').open('wb') as stream:
        np.savez_compressed(stream,cells=np.concatenate(chunks),regions=json.dumps(rows),
                            source=digest,map_id=manifest['id'])
    path.with_suffix('.tmp').replace(path)


class Network:
    def __init__(self, folder, config):
        folder = Path(folder)
        self.manifest = json.loads((folder/'manifest.json').read_text())
        path = folder/'network.npz'
        self.digest = hashlib.sha256(path.read_bytes()).hexdigest()
        with np.load(path,allow_pickle=False) as data:
            if str(data['map_id']) != self.manifest['id'] or str(data['source']) != self.manifest['identity']['native_sha256']:
                raise ValueError('Navigation graph belongs to a different survey')
            cells = data['cells']
            rows = json.loads(str(data['regions']))
        pins = ([config['start_m']] if config.get('start_m') is not None else []) + config['waypoints']
        targets = [ np.floor((np.array(p)-self.manifest['origin_xy_m'])/self.manifest['resolution_m']+.5) for p in pins ]
        self.regions = []
        offset = 0
        for row in rows:
            data = cells[offset:offset+row['count']]
            offset += row['count']
            if config.get('region_id') is not None and row['id'] != int(config['region_id']):
                continue
            if any(not np.any(np.all(data[:,:2]==target,axis=1)) for target in targets):
                continue
            span = np.subtract(row['high'],row['low'])
            # Reject only components with too few edges for even a simple
            # forward guide. Prefer long, open areas and known interior views.
            required = config['min_speed_mps']*(config['duration_seconds']-1/config['fps'])+.7
            if (row['count']-1)*self.manifest['resolution_m']<required:
                continue
            row['cells'] = data
            row['weight'] = min(3,np.linalg.norm(span[:2])/required)**2*np.sqrt(row['count'])*(2 if row['references'] else 1)
            self.regions.append(row)
        if not self.regions:
            raise ValueError('No connected region can hold this route and all requested pins')
        self.uses = np.zeros(len(self.regions))

    def choose(self, rng):
        weights = np.array([r['weight'] for r in self.regions])/(1+self.uses)**2
        index = rng.choice(len(weights),p=weights/weights.sum())
        self.uses[index] += 1
        return self.regions[index]
