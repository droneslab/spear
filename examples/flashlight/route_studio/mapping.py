# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Bounded, cached native collision maps for interactive route planning.

Coordinates are Unreal world metres. ``origin_xy_m`` is the centre of cell
row 0, column 0; columns increase +X and rows increase +Y. Free cells already
include the calibrated rig sphere. Consumers must not inflate them again.
"""

from collections import defaultdict, deque
import hashlib
from functools import lru_cache
import io
import json
import math
import os
from pathlib import Path
import time

import numpy as np


FORMAT = 'spear.route_studio.map.v1'
CACHE_ROOT = Path('/mnt/share/local/eph/clid-sim-dataset/route-studio/maps')
SEWER_SEEDS = Path('/mnt/share/local/eph/clid-sim-dataset/sequences/three-60s-20261212T0454Z/routes/sewer/floor-support.json')
DEFAULTS = {
    'resolution_m': 0.1,
    'tile_size_m': 1.0,
    'camera_height_m': 1.0,
    'floor_step_m': 0.2,
    'max_fine_cells': 120000,
    'deadline_seconds': 1200.0,
    'frame_batch_size': 64,
    'seed_columns': 256,
    'max_floor_layers': 12,
    'max_array_cells': 25000000,
}


def _hash_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _config(value):
    result = dict(DEFAULTS)
    result.update(value or {})
    for key in ('resolution_m', 'tile_size_m', 'camera_height_m', 'floor_step_m', 'deadline_seconds'):
        if not math.isfinite(float(result[key])) or result[key] <= 0:
            raise ValueError(f'{key} must be finite and positive')
    for key in ('max_fine_cells', 'frame_batch_size', 'seed_columns', 'max_floor_layers', 'max_array_cells'):
        if int(result[key]) != result[key] or result[key] < 1:
            raise ValueError(f'{key} must be a positive integer')
    if result['frame_batch_size'] < 16:
        raise ValueError('Native frame batches must contain at least 16 operations')
    ratio = result['tile_size_m']/result['resolution_m']
    if not math.isclose(ratio, round(ratio)) or ratio < 1:
        raise ValueError('tile_size_m must be an integer multiple of resolution_m')
    # CollisionQueries.raw_camera_point has a calibrated 20 cm support window.
    if result['floor_step_m'] > 0.2:
        raise ValueError('floor_step_m exceeds the native support tolerance')
    return result


def _identity(environment, config):
    import clid_sim_capture as capture
    environment = 'shopping_mall_scene' if environment == 'mall' else environment
    env = capture.dataset.EnvironmentSpec.from_id(environment)
    map_file = capture.REPO/'cpp/unreal_projects/SpearSim/Content'/f'{env.map_path.removeprefix("/Game/")}.umap'
    rig = Path(config.get('rig', capture.DEFAULT_RIG)).expanduser().resolve()
    identity = {
        'format': FORMAT,
        'environment': environment,
        'map_path': env.map_path,
        'map_source': str(map_file.resolve()),
        'map_sha256': _hash_file(map_file),
        'rig_source': str(rig/'calibration/rig.json'),
        'rig_sha256': _hash_file(rig/'calibration/rig.json'),
        'mapper_sha256': _hash_file(__file__),
        'collision_query_sha256': _hash_file(capture.REPO/'examples/flashlight/component_sequence_pipeline.py'),
        'capture_source_sha256': _hash_file(capture.REPO/'examples/flashlight/clid_sim_capture.py'),
        'discovery_source_sha256': _hash_file(capture.REPO/'examples/flashlight/clid_auto_discovery.py'),
        'config': { key:value for key,value in config.items() if key not in ('rig', 'editor', 'force', 'seeds_file', 'seed_points_cm') },
    }
    seeds = config.get('seeds_file', SEWER_SEEDS if environment == 'sewer' else None)
    if seeds and Path(seeds).is_file():
        identity['seed_source'] = str(Path(seeds).resolve())
        identity['seed_sha256'] = _hash_file(seeds)
    if 'seed_points_cm' in config:
        identity['seed_points_cm'] = np.asarray(config['seed_points_cm'], dtype=float).tolist()
    return env, identity


def _make_runtime(environment, config):
    """Launch the actual map only after the shared simulator idle guard passes."""
    import clid_sim_capture as capture
    import component_sequence_pipeline as pipeline
    import sewer_stereo_raw as stereo
    rig = Path(config.get('rig', capture.DEFAULT_RIG)).expanduser().resolve()
    editor = Path(config.get('editor', capture.DEFAULT_EDITOR)).expanduser().resolve()
    calibration = stereo.load_calibration(rig)
    pipeline.require_idle_runtime()
    instance, game, _ = capture._make_runtime(environment, capture.CapturePolicy(), rig, editor)
    try:
        pipeline.verify_map(instance, game, environment.map_path)
        query = pipeline.CollisionQueries(instance, game, calibration, config['deadline_seconds'])
        return instance, game, query
    except BaseException:
        instance.close()
        raise


def _seeds(query, environment, config, deadline):
    """Old support nodes are candidates only; every dense cell is queried anew."""
    if 'seed_points_cm' in config:
        points = np.asarray(config['seed_points_cm'], dtype=float)
    else:
        path = config.get('seeds_file', SEWER_SEEDS if environment == 'sewer' else None)
        if path and Path(path).is_file():
            points = np.asarray(json.loads(Path(path).read_text())['nodes_cm'], dtype=float)
        else:
            import clid_auto_discovery as discovery
            bounds = query._query(lambda: query.capture._world_actor_bounds(query.game, {}))
            if not bounds:
                raise RuntimeError('No colliding scene bounds for floor seeds')
            columns, _ = discovery.grid_columns(bounds, 100.0, 0, config['seed_columns'], padding_cm=100.0)
            top = max(float(origin[2] + extent[2]) for origin,extent in bounds) + 100.0
            bottom = min(float(origin[2] - extent[2]) for origin,extent in bounds) - 100.0
            discovery_config = dict(discovery.DEFAULTS, max_floor_layers=config['max_floor_layers'], camera_height_m=config['camera_height_m'])
            points = []
            batch = config['frame_batch_size']
            for begin in range(0, len(columns), batch):
                if time.monotonic() >= deadline:
                    break
                def probe():
                    found = []
                    for x,y in columns[begin:begin + batch]:
                        for row in discovery._floor_layers(query.game, (x*100.0,y*100.0), top, bottom, discovery_config, query.capture):
                            point = np.asarray(row['point_cm'])
                            camera = query.raw_camera_point(point, config['camera_height_m']*100.0)
                            if (camera is not None and query.raw_clear(camera, camera)
                                    and discovery._interior(query.game, point, discovery_config, query.capture)['accepted']):
                                found.append(row['point_cm'])
                    return found
                points.extend(query._query(probe))
            points = np.asarray(points, dtype=float)
    if points.size == 0:
        raise RuntimeError('No candidate floor seeds within the mapping budget')
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError('Floor seeds must be finite XYZ centimetres')
    return points


def _explore(query, seeds, config, deadline, progress=None):
    """Expand 1 m tiles in breadth-first order, with a 10 cm local frontier.

    Only a supported, sphere-clear cell reached by a swept edge expands the
    frontier. This reaches beyond sparse seed nodes without crossing walls or
    treating the rest of a tile as known. Every native batch uses one paired
    frame through CollisionQueries._query.
    """
    resolution = config['resolution_m']
    spacing_cm = resolution*100.0
    height_cm = config['camera_height_m']*100.0
    step_cm = config['floor_step_m']*100.0
    tile_cells = round(config['tile_size_m']/resolution)
    cells, by_xy, edges, checked_edges = [], defaultdict(list), set(), set()
    tiles, order, queued = {}, deque(), set()
    begun, last_update = time.monotonic(), 0.0

    def enqueue(x, y, z, parent):
        key = (x,y,round(z/max(step_cm,1.e-6)),parent)
        if key in queued:
            return
        queued.add(key)
        tile = (x//tile_cells,y//tile_cells)
        if tile not in tiles:
            tiles[tile] = deque()
            order.append(tile)
        tiles[tile].append((x,y,z,parent))

    for point in seeds:
        x,y = np.rint(point[:2]/spacing_cm).astype(int)
        enqueue(int(x), int(y), float(point[2]), None)

    exhausted = False
    while order:
        if time.monotonic() >= deadline or len(cells) >= config['max_fine_cells']:
            exhausted = True
            break
        tile = order.popleft()
        requests = [ tiles[tile].popleft() for _ in range(min(config['frame_batch_size'],len(tiles[tile]))) ]

        def probe():
            expand = []
            for x,y,z,parent in requests:
                matches = [ index for index in by_xy[(x,y)] if abs(cells[index]['z'] - z) <= step_cm + 1.e-6 ]
                if matches:
                    index = min(matches, key=lambda i: abs(cells[i]['z'] - z))
                else:
                    if len(cells) >= config['max_fine_cells']:
                        continue
                    camera = query.raw_camera_point(np.array([x*spacing_cm,y*spacing_cm,z]), height_cm)
                    floor = None if camera is None else float(camera[2] - height_cm)
                    free = camera is not None and query.raw_clear(camera, camera)
                    index = len(cells)
                    cells.append({'x':x,'y':y,'z':z if floor is None else floor,
                                  'floor':floor,'state':1 if free else 2,'expanded':False})
                    by_xy[(x,y)].append(index)
                cell = cells[index]
                if cell['state'] != 1:
                    continue
                connected = parent is None
                if parent is not None and abs(cells[parent]['z'] - cell['z']) <= step_cm + 1.e-6:
                    edge = tuple(sorted((parent,index)))
                    if edge not in checked_edges:
                        a, b = cells[parent], cell
                        start = np.array([a['x']*spacing_cm,a['y']*spacing_cm,a['z'] + height_cm])
                        end = np.array([b['x']*spacing_cm,b['y']*spacing_cm,b['z'] + height_cm])
                        if query.raw_clear(start, end):
                            edges.add(edge)
                        checked_edges.add(edge)
                    connected = edge in edges
                if connected and not cell['expanded']:
                    cell['expanded'] = True
                    expand.append(index)
            return expand

        for index in query._query(probe):
            cell = cells[index]
            for dx,dy in ((-1,0),(1,0),(0,-1),(0,1)):
                enqueue(cell['x'] + dx, cell['y'] + dy, cell['z'], index)
        if tiles[tile]:
            order.appendleft(tile)
        else:
            del tiles[tile]
        if progress and time.monotonic() - last_update >= 1.0:
            progress({'stage':'mapping','queried_cells':len(cells),'free_cells':sum(c['state'] == 1 for c in cells),
                      'pending_tiles':len(tiles),'elapsed_seconds':round(time.monotonic() - begun,1)})
            last_update = time.monotonic()

    # Close graph cycles, including contacts between independently seeded tiles.
    # A time-limited unqueried edge stays false, never an inferred passage.
    pairs = []
    for index,cell in enumerate(cells):
        if cell['state'] != 1:
            continue
        for xy in ((cell['x'] + 1,cell['y']),(cell['x'],cell['y'] + 1)):
            for other in by_xy.get(xy, ()):
                edge = tuple(sorted((index,other)))
                if (cells[other]['state'] == 1 and abs(cell['z'] - cells[other]['z']) <= step_cm + 1.e-6
                        and edge not in checked_edges):
                    pairs.append(edge)
    for begin in range(0, len(pairs), config['frame_batch_size']):
        if time.monotonic() >= deadline:
            exhausted = True
            break
        def sweep():
            for a,b in pairs[begin:begin + config['frame_batch_size']]:
                start = np.array([cells[a]['x']*spacing_cm,cells[a]['y']*spacing_cm,cells[a]['z'] + height_cm])
                end = np.array([cells[b]['x']*spacing_cm,cells[b]['y']*spacing_cm,cells[b]['z'] + height_cm])
                if query.raw_clear(start, end):
                    edges.add((a,b))
                checked_edges.add((a,b))
        query._query(sweep)
    return cells, edges, {'budget_exhausted':exhausted,'pending_tiles':len(tiles),
                          'queried_cells':len(cells),'queried_edges':len(checked_edges),
                          'native_swept_edges':len(edges)}


def _arrays(cells, edges, config):
    from scipy.ndimage import distance_transform_edt
    free = { index for index,cell in enumerate(cells) if cell['state'] == 1 }
    if not free:
        raise RuntimeError('Native queries found no supported rig-clear cells')
    neighbors = defaultdict(list)
    for a,b in edges:
        neighbors[a].append(b)
        neighbors[b].append(a)
    groups = []
    while free:
        start = min(free)
        free.remove(start)
        pending, group = [start], []
        while pending:
            index = pending.pop()
            group.append(index)
            for other in neighbors[index]:
                if other in free:
                    free.remove(other)
                    pending.append(other)
        groups.append(group)
    groups.sort(key=lambda group: (-len(group),np.mean([ cells[i]['z'] for i in group ])))
    padding = round(config['tile_size_m']/config['resolution_m'])
    low = np.min([ [cell['x'],cell['y']] for cell in cells ], axis=0) - padding
    high = np.max([ [cell['x'],cell['y']] for cell in cells ], axis=0) + padding
    width,height = map(int, high - low + 1)
    shape = (len(groups),height,width)
    if math.prod(shape) > config['max_array_cells']:
        raise RuntimeError('Mapped extent exceeds max_array_cells; reduce seed extent or increase the explicit array budget')
    occupancy = np.zeros(shape, dtype=np.uint8)
    floor_z = np.full(shape, np.nan, dtype=np.float32)
    components = np.full(shape, -1, dtype=np.int32)
    clearance = np.zeros(shape, dtype=np.float32)
    edge_clear = np.zeros((*shape,2), dtype=bool)
    layers, membership = [], {}
    for layer,group in enumerate(groups):
        points = np.array([ [cells[i]['x'],cells[i]['y'],cells[i]['z']] for i in group ])
        low_xy, high_xy = points[:,:2].min(axis=0) - padding, points[:,:2].max(axis=0) + padding
        z_low, z_high = points[:,2].min(), points[:,2].max()
        for cell in cells:
            if (cell['state'] == 2 and z_low - config['floor_step_m']*100.0 <= cell['z'] <= z_high + config['floor_step_m']*100.0
                    and np.all([cell['x'],cell['y']] >= low_xy) and np.all([cell['x'],cell['y']] <= high_xy)):
                row,col = int(cell['y'] - low[1]), int(cell['x'] - low[0])
                occupancy[layer,row,col] = 2
                if cell['floor'] is not None:
                    floor_z[layer,row,col] = cell['floor']/100.0
        for index in group:
            cell = cells[index]
            row,col = int(cell['y'] - low[1]), int(cell['x'] - low[0])
            occupancy[layer,row,col] = 1
            floor_z[layer,row,col] = cell['z']/100.0
            components[layer,row,col] = layer
            membership[index] = (layer,row,col)
        mask = occupancy[layer] == 1
        # Additional grid clearance, beyond the already calibrated sphere.
        # Unknown cells and map edges are obstacles; a full cell diagonal is
        # subtracted as a conservative discretization inset, without erosion.
        clearance[layer] = np.maximum(0.0, distance_transform_edt(np.pad(mask,1))[1:-1,1:-1]*config['resolution_m'] - math.sqrt(2.0)*config['resolution_m'])
        layers.append({'id':layer,'mean_floor_m':float(points[:,2].mean()/100.0),
                       'min_floor_m':float(z_low/100.0),'max_floor_m':float(z_high/100.0),
                       'free_cells':len(group),'area_m2':len(group)*config['resolution_m']**2,
                       'connected_component':layer})
    for a,b in edges:
        layer,row,col = membership[a]
        other_layer,other_row,other_col = membership[b]
        if layer != other_layer:
            raise ValueError('Swept edge crosses assigned connected layers')
        if row == other_row and abs(col - other_col) == 1:
            edge_clear[layer,row,min(col,other_col),0] = True
        elif col == other_col and abs(row - other_row) == 1:
            edge_clear[layer,min(row,other_row),col,1] = True
    arrays = {'occupancy':occupancy,'traversable':occupancy == 1,'floor_z_m':floor_z,
              'clearance_m':clearance,'connected_component':components,'edge_clear':edge_clear}
    return arrays, layers, (low*config['resolution_m']).tolist()


def _png(occupancy):
    from PIL import Image
    palette = np.array([[25,31,43,255],[75,194,165,255],[93,103,122,255]], dtype=np.uint8)
    stream = io.BytesIO()
    Image.fromarray(palette[occupancy], mode='RGBA').save(stream, format='PNG')
    return stream.getvalue()


def _metric_png(values, mask, low, high):
    from PIL import Image
    fraction = np.zeros(values.shape, dtype=float)
    fraction[mask] = np.clip((values[mask] - low)/max(high - low,1.e-6), 0, 1)
    rgba = np.zeros((*values.shape,4), dtype=np.uint8)
    rgba[:,:,:] = [25,31,43,255]
    rgba[mask,0] = (64 + 180*fraction[mask]).astype(np.uint8)
    rgba[mask,1] = (105 + 110*fraction[mask]).astype(np.uint8)
    rgba[mask,2] = (210 - 130*fraction[mask]).astype(np.uint8)
    stream = io.BytesIO()
    Image.fromarray(rgba, mode='RGBA').save(stream, format='PNG')
    return stream.getvalue()


def _atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f'Writing {path}', flush=True)
    temporary = path.with_name('.' + path.name + '.tmp')
    with temporary.open('wb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def build_map(environment, output=None, config=None, progress=None):
    """Build or reuse an identity-checked map; never modify existing datasets.

    ``output`` names the environment's cache parent; the builder appends its
    identity version. Omitting it uses ``maps/<environment>/<identity>``.
    A bounded partial map is useful:
    unknown coverage remains 0 and is never converted into a wall or passage.
    """
    config = _config(config)
    env, identity = _identity(environment, config)
    identifier = hashlib.sha256(_canonical(identity).encode()).hexdigest()[:20]
    root = Path(output or CACHE_ROOT/env.environment_id).expanduser().resolve()/identifier
    if root.is_relative_to('/mnt/share/nas'):
        raise ValueError('Route Studio map cache must be local')
    manifest_path = root/'manifest.json'
    if manifest_path.is_file() and not config.get('force'):
        manifest, _ = load_map(manifest_path)
        if manifest.get('identity') != identity:
            raise ValueError('Existing map cache identity differs; select a new version directory')
        if progress:
            progress({'stage':'cached','map_id':manifest['id'],'output':str(root)})
        return manifest
    if manifest_path.exists():
        raise ValueError('Map versions are immutable; choose a new output directory')
    root.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    deadline = started + config['deadline_seconds']
    instance = None
    try:
        if progress:
            progress({'stage':'launching','environment':env.environment_id,'output':str(root)})
        instance, _, query = _make_runtime(env, config)
        seeds = _seeds(query, env.environment_id, config, deadline)
        cells, edges, coverage = _explore(query, seeds, config, deadline, progress)
        arrays, layers, origin = _arrays(cells, edges, config)
        coverage.update({'free_cells':sum(cell['state'] == 1 for cell in cells),
                         'blocked_cells':sum(cell['state'] == 2 for cell in cells),
                         'candidate_seed_count':len(seeds),'elapsed_seconds':time.monotonic() - started,
                         'complete_environment':False,
                         'scope':'Reachable native probes from seed candidates; all unqueried cells remain unknown. No claim of complete environment coverage.'})
        grid = io.BytesIO()
        np.savez_compressed(grid, **arrays)
        _atomic_bytes(root/'grid.npz', grid.getvalue())
        png_files = []
        for layer in layers:
            index = layer['id']
            mask = arrays['occupancy'][index] == 1
            layer['files'] = { kind:f'layers/{index}-{kind}.png' for kind in ('occupancy','elevation','clearance') }
            layer['elevation_range_m'] = [layer['min_floor_m'],layer['max_floor_m']]
            layer['clearance_range_m'] = [0.0,float(arrays['clearance_m'][index].max())]
            images = {
                'occupancy':_png(arrays['occupancy'][index]),
                'elevation':_metric_png(arrays['floor_z_m'][index], mask, *layer['elevation_range_m']),
                'clearance':_metric_png(arrays['clearance_m'][index], mask, *layer['clearance_range_m']),
            }
            for kind,data in images.items():
                relative = layer['files'][kind]
                _atomic_bytes(root/relative, data)
                png_files.append({'layer':index,'kind':kind,'path':relative,'sha256':_hash_file(root/relative)})
        manifest = {
            'format':FORMAT,'id':identifier,'environment':env.environment_id,
            'map_path':env.map_path,'map_sha256':identity['map_sha256'],'rig_sha256':identity['rig_sha256'],
            'resolution_m':config['resolution_m'],'origin_xy_m':origin,'shape':list(arrays['occupancy'].shape[1:]),
            'camera_height_m':config['camera_height_m'],'rig_radius_m':float(query.radius_cm/100.0),
            'floor_step_m':config['floor_step_m'],'layers':layers,'identity':identity,'coverage':coverage,
            'coordinate_system':'Unreal world metres; origin is row0/col0 cell centre; +X columns, +Y rows',
            'occupancy_values':{'unknown':0,'free':1,'queried_blocked':2},
            'occupancy_includes_rig_clearance':True,'edge_clear_axes':['+X','+Y'],
            'clearance_scope':'Conservative discretized additional clearance beyond the swept rig sphere; unknown treated as obstacle. Do not inflate occupancy again.',
            'support_query':'central downward ray with upward normal >=0.7 and 10 cm sphere fallback for grating; floor tolerance 20 cm',
            'support_counts':dict(query.support_counts),
            'files':{'grid':'grid.npz','grid_sha256':_hash_file(root/'grid.npz'),'layers':png_files},
            'directory':str(root),'created_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
        }
        _atomic_bytes(manifest_path, (_canonical(manifest) + '\n').encode())
        if progress:
            progress({'stage':'complete','map_id':identifier,'output':str(root),'coverage':coverage})
        return manifest
    finally:
        if instance is not None:
            instance.close()


def load_map(path):
    """Load a map version and verify the saved array artifact checksum."""
    path = Path(path).expanduser().resolve()
    path = path/'manifest.json' if path.is_dir() else path
    manifest = json.loads(path.read_text())
    if manifest.get('format') != FORMAT:
        raise ValueError('Unsupported Route Studio map format')
    grid_path = path.parent/manifest['files']['grid']
    if _hash_file(grid_path) != manifest['files']['grid_sha256']:
        raise ValueError('Map grid checksum mismatch')
    with np.load(grid_path, allow_pickle=False) as saved:
        arrays = { key:saved[key] for key in saved.files }
    expected = (len(manifest['layers']),*manifest['shape'])
    for key in ('occupancy','traversable','floor_z_m','clearance_m','connected_component'):
        if key not in arrays or arrays[key].shape != expected:
            raise ValueError(f'Invalid map grid array: {key}')
    if not np.array_equal(arrays['traversable'], arrays['occupancy'] == 1):
        raise ValueError('Map traversable mask does not match rig-clear occupancy')
    return manifest, arrays


def tile_png(path, layer, tile_x=0, tile_y=0, tile_size=256):
    """Return a tile in saved grid orientation, padding out-of-map as unknown."""
    manifest, arrays = load_map(path)
    if int(layer) != layer or not 0 <= layer < len(manifest['layers']):
        raise ValueError('Unknown map layer')
    if any(int(value) != value or value < 0 for value in (tile_x,tile_y)) or not 1 <= tile_size <= 2048 or int(tile_size) != tile_size:
        raise ValueError('Invalid map tile coordinates or size')
    source = arrays['occupancy'][int(layer)]
    tile = np.zeros((int(tile_size),int(tile_size)), dtype=np.uint8)
    x,y = int(tile_x*tile_size), int(tile_y*tile_size)
    selected = source[y:y + int(tile_size),x:x + int(tile_size)]
    tile[:selected.shape[0],:selected.shape[1]] = selected
    return _png(tile)


@lru_cache(maxsize=8)
def overview_metric(folder,kind):
    # At stacked XY cells both maps use the same highest supported surface.
    manifest,arrays=load_map(folder)
    mask=arrays['traversable']
    heights=np.where(mask,arrays['floor_z_m'],-np.inf)
    top=np.argmax(heights,axis=0)[None,:,:]
    key='floor_z_m' if kind=='elevation' else 'clearance_m'
    values=np.take_along_axis(arrays[key],top,axis=0)[0]
    ranges=[layer[kind+'_range_m'] for layer in manifest['layers']]
    return _metric_png(values,mask.any(axis=0),min(v[0] for v in ranges),max(v[1] for v in ranges))
