# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Deterministic floor discovery and dense-depth selection for CLID scenes.

Collision queries belong to this module's paired engine frames. A caller-owned
``scout_callback(candidate)`` runs between those frames and supplies a metric
depth image rendered at the candidate pose. Collision rays only prune views;
they never substitute for dense-depth matching evidence.
"""

from collections import Counter, defaultdict, deque
from bisect import bisect_right
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import time

import numpy as np


FORMAT = 'spear.clid_auto_discovery.v1'
DEFAULTS = {
    'target_count': 34,
    'seed': 20261209,
    'grid_spacing_m': 1.0,
    'compact_xy_span_m': 200.0,
    'aoi_padding_m': 10.0,
    'camera_height_m': 1.0,
    'minimum_room_headroom_m': 2.0,
    'minimum_separation_m': 1.5,
    'max_columns': 4096,
    'max_floor_layers': 12,
    'floor_normal_z': 0.7,
    'floor_height_tolerance_m': 0.20,
    'floor_step_tolerance_m': 0.35,
    'minimum_component_cells': 8,
    'minimum_component_area_m2': 8.0,
    'support_footprint_radius_m': 0.35,
    'frame_batch_size': 16,
    'headings': 8,
    'dense_headings_per_location': 2,
    'scout_location_multiplier': 6,
    'max_scout_locations': 0,
    'max_qualified_locations': 0,
    'region_size_m': 20.0,
    'split_boundary_buffer_m': 1.5,
    'pitch_degrees': 0.0,
    'world_padding_m': 1.0,
    'minimum_depth_valid_fraction': 0.25,
    'max_consecutive_depth_validation_failures': 3,
    'deadline_seconds': 1800.0,
}
GATE_NAMES = (
    'floor_support', 'expected_camera_height', 'ceiling_enclosure',
    'rig_collision_clearance', 'left_near_plane', 'right_near_plane',
    'beacon_footprint_clearance', 'segment_wall_intersection',
)


class DiscoveryCapacityError(RuntimeError):
    pass


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _identity(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def _atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    print(f'Writing {path}', flush=True)


def _config(value):
    result = dict(DEFAULTS)
    result.update(value or {})
    for key in ('grid_spacing_m', 'camera_height_m', 'minimum_room_headroom_m', 'minimum_separation_m',
                'floor_height_tolerance_m', 'floor_step_tolerance_m',
                'support_footprint_radius_m', 'region_size_m', 'deadline_seconds',
                'minimum_component_area_m2', 'compact_xy_span_m'):
        if not math.isfinite(float(result[key])) or float(result[key]) <= 0:
            raise ValueError(f'{key} must be finite and positive')
    for key in ('target_count', 'max_columns', 'max_floor_layers',
                'minimum_component_cells', 'frame_batch_size', 'headings',
                'dense_headings_per_location', 'scout_location_multiplier',
                'max_consecutive_depth_validation_failures'):
        if int(result[key]) != result[key] or int(result[key]) < 1:
            raise ValueError(f'{key} must be a positive integer')
    if result['dense_headings_per_location'] > result['headings']:
        raise ValueError('dense_headings_per_location exceeds headings')
    if result['split_boundary_buffer_m'] < 0 or 2*result['split_boundary_buffer_m'] >= result['region_size_m']:
        raise ValueError('split boundary buffer must fit inside a region')
    if not math.isfinite(float(result['aoi_padding_m'])) or result['aoi_padding_m'] < 0:
        raise ValueError('aoi_padding_m must be finite and nonnegative')
    if not 0 < result['minimum_depth_valid_fraction'] <= 1:
        raise ValueError('minimum_depth_valid_fraction must be in (0, 1]')
    if not result['max_scout_locations']:
        result['max_scout_locations'] = result['target_count']*result['scout_location_multiplier']
    if int(result['max_scout_locations']) < result['target_count']:
        raise ValueError('max_scout_locations must cover target_count')
    if not result['max_qualified_locations']:
        result['max_qualified_locations'] = 3*result['max_scout_locations']
    if int(result['max_qualified_locations']) < result['max_scout_locations']:
        raise ValueError('max_qualified_locations must cover max_scout_locations')
    return result


def _query(instance, operation):
    error, value = None, None
    with instance.begin_frame():
        try:
            value = operation()
        except BaseException as caught:
            error = caught
    with instance.end_frame():
        pass
    if error is not None:
        raise error
    else:
        return value


def _check_deadline(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError('Automatic discovery exhausted its fixed time budget')


def _union_bands(rectangles):
    """Exact integer-cell rectangle union without allocating individual cells."""
    events = defaultdict(list)
    for x0,x1,y0,y1 in rectangles:
        events[x0].append((y0,y1,1))
        events[x1].append((y0,y1,-1))
    xs = sorted(events)
    active, bands, strips, cumulative = Counter(), [], [], []
    area = 0
    for index,x in enumerate(xs[:-1]):
        for y0,y1,change in events[x]:
            active[(y0,y1)] += change
            if not active[(y0,y1)]:
                del active[(y0,y1)]
        intervals = []
        for y0,y1 in sorted(active):
            if intervals and y0 <= intervals[-1][1]:
                intervals[-1][1] = max(intervals[-1][1],y1)
            else:
                intervals.append([y0,y1])
        end = xs[index + 1]
        if not intervals:
            continue
        bands.append({'x0':x,'x1':end,'intervals':intervals,'y_starts':[value[0] for value in intervals]})
        for y0,y1 in intervals:
            strips.append((x,end,y0,y1))
            area += (end - x)*(y1 - y0)
            cumulative.append(area)
        if len(strips) > 200000:
            raise DiscoveryCapacityError('Scene AOI rectangle union exceeds its bounded complexity')
    return bands,strips,cumulative,area


def grid_columns(bounds, spacing_cm, seed, maximum, *, compact_xy_span_cm=20000.0,
                 padding_cm=0.0, diagnostics=None):
    """Sample bounded connected patches from the union of compact scene AOIs.

    Huge sky/background bounds do not expand candidate XY when compact scene
    geometry is available. They remain collision-query geometry and contribute
    to the vertical trace range. If every actor is huge, exact rectangle-union
    ranks distribute bounded 8x8 patches over that union instead of allocating
    its potentially billions of cells.
    """
    compact = [ (origin,extent) for origin,extent in bounds if 2*max(np.asarray(extent)[:2]) <= compact_xy_span_cm ]
    chosen = compact or bounds
    rectangles = set()
    for origin,extent in chosen:
        low = np.floor((np.asarray(origin)[:2] - np.asarray(extent)[:2] - padding_cm)/spacing_cm).astype(np.int64)
        high = np.ceil((np.asarray(origin)[:2] + np.asarray(extent)[:2] + padding_cm)/spacing_cm).astype(np.int64)
        rectangles.add((int(low[0]),int(high[0]) + 1,int(low[1]),int(high[1]) + 1))
    bands,strips,cumulative,total = _union_bands(sorted(rectangles))
    if diagnostics is not None:
        diagnostics.update({'mode':'compact_geometry_padded_aoi' if compact else 'all_large_union_hierarchy',
                            'colliding_bounds_count':len(bounds),'compact_bounds_count':len(compact),
                            'large_bounds_count':len(bounds) - len(compact),'candidate_rectangle_count':len(rectangles),
                            'compact_xy_span_limit_cm':compact_xy_span_cm,'aoi_padding_cm':padding_cm,
                            'total_candidate_cells':total,'full_candidate_aoi_coverage':total <= maximum,
                            'coverage_limit':'Candidate AOIs are bounded samples, not a claim of complete map coverage. All colliding geometry stays active for traces.'})
    if not total:
        return [],0
    if total <= maximum:
        return [ (x,y) for x0,x1,y0,y1 in strips for x in range(x0,x1) for y in range(y0,y1) ],total
    starts = [band['x0'] for band in bands]
    def inside(x,y):
        index = bisect_right(starts,x) - 1
        if index < 0 or x >= bands[index]['x1']:
            return False
        band = bands[index]
        interval = bisect_right(band['y_starts'],y) - 1
        return interval >= 0 and y < band['intervals'][interval][1]
    output,used,blocks = [],set(),set()
    patches = max(1,math.ceil(maximum/64))
    # Each round spans the entire union area. More rounds fill overlap and AOI
    # boundary gaps; memory depends on the requested count, not world extent.
    for round_index in range(32):
        for index in range(patches):
            random = int(_identity([int(seed),round_index,index]),16)%total
            rank = (index*total + random)//patches
            strip_index = bisect_right(cumulative,rank)
            before = 0 if not strip_index else cumulative[strip_index - 1]
            x0,x1,y0,y1 = strips[strip_index]
            offset = rank - before
            x,y = x0 + offset//(y1 - y0),y0 + offset%(y1 - y0)
            block = (x//8,y//8)
            if block in blocks:
                continue
            blocks.add(block)
            for px in range(8*block[0],8*block[0] + 8):
                for py in range(8*block[1],8*block[1] + 8):
                    if (px,py) not in used and inside(px,py):
                        used.add((px,py))
                        output.append((px,py))
                        if len(output) >= maximum:
                            return output,total
    return output,total


def _colliding_bounds(game, capture, diagnostics=None, compact_xy_span_cm=20000.0):
    try:
        actors = game.unreal_service.find_actors_by_class(uclass='AActor', as_unreal_object=True)
    except TypeError:
        actors = game.unreal_service.find_actors_by_class(uclass='AActor')
    bounds = []
    for actor in list(actors or []):
        result = actor.call('GetActorBounds', args={'bOnlyCollidingComponents':True,'bIncludeFromChildActors':True}, as_dict=True)
        if not isinstance(result,dict):
            continue
        fields = {str(key).lower():value for key,value in result.items()}
        origin = capture._vector_value(fields.get('origin'))
        extent = capture._vector_value(fields.get('boxextent'))
        if origin is not None and extent is not None and np.all(np.isfinite(origin)) and np.all(np.isfinite(extent)) and np.all(extent[:2] > 1.0):
            bounds.append((origin,extent))
            if diagnostics is not None and 2*max(extent[:2]) > compact_xy_span_cm:
                row = {'origin_cm':origin.tolist(),'extent_cm':extent.tolist(),'actor_handle':str(getattr(actor,'uobject','unavailable'))}
                try:
                    row['stable_name'] = game.unreal_service.get_stable_name_for_actor(actor=actor,include_unreal_name=True)
                    actor_class = game.unreal_service.get_class(uobject=actor,as_unreal_class=True)
                    row['class'] = game.unreal_service.get_type_for_class_as_string(uclass=actor_class)
                except Exception as error:
                    row['identity_lookup_error'] = f'{type(error).__name__}: {error}'
                diagnostics.setdefault('large_actors',[]).append(row)
    return bounds


def _floor_layers(game, xy, z_top, z_bottom, config, capture):
    results, start = [], float(z_top)
    for _ in range(config['max_floor_layers']):
        if start <= z_bottom:
            break
        result = capture._line_trace(game, np.array([xy[0], xy[1], start]), np.array([xy[0], xy[1], z_bottom]))
        point = capture._hit_point_from_trace(result)
        if point is None:
            break
        normal = capture._hit_normal_from_trace(result)
        # Re-start below the first blocking surface so roofs and furniture do
        # not hide floors underneath. Never ignore the entire hit actor.
        next_start = float(point[2]) - 5.0
        if next_start >= start:
            break
        start = next_start
        if normal is not None and float(normal[2]) >= config['floor_normal_z']:
            results.append({'point_cm': point.tolist(), 'normal': normal.tolist()})
    return results


def supported_components(points, spacing_cm, step_cm, minimum_cells):
    """Connect adjacent support cells without merging vertically stacked floors."""
    by_cell = defaultdict(list)
    for index, point in enumerate(points):
        by_cell[tuple(point['cell'])].append(index)
    unseen = set(range(len(points)))
    accepted, rejected = [], []
    while unseen:
        start = min(unseen)
        unseen.remove(start)
        queue, members = deque([start]), []
        while queue:
            index = queue.popleft()
            members.append(index)
            x, y = points[index]['cell']
            z = points[index]['point_cm'][2]
            for cell in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                for neighbor in by_cell.get(cell, ()):
                    if neighbor in unseen and abs(points[neighbor]['point_cm'][2] - z) <= step_cm:
                        unseen.remove(neighbor)
                        queue.append(neighbor)
        component = [ points[index] for index in sorted(members) ]
        region_id = _identity([ sorted([*point['cell'], round(point['point_cm'][2], 1)] for point in component) ])[:16]
        for point in component:
            point['support_component_id'] = region_id
            point['support_component_cells'] = len(component)
            point['support_component_area_m2'] = len(component)*(spacing_cm/100.0)**2
        if len(component) >= minimum_cells:
            accepted.extend(component)
        else:
            rejected.extend(dict(point, rejection_reason='isolated_support_region') for point in component)
    return accepted, rejected


def _support_footprint(game, point, config, capture):
    radius = 100*config['support_footprint_radius_m']
    tolerance = 100*config['floor_height_tolerance_m']
    evidence = []
    for dx, dy in ((0,0), (-radius,0), (radius,0), (0,-radius), (0,radius)):
        start = np.asarray(point) + np.array([dx, dy, tolerance + 5.0])
        end = np.asarray(point) + np.array([dx, dy, -tolerance - 5.0])
        result = capture._line_trace(game, start, end)
        hit = capture._hit_point_from_trace(result)
        normal = capture._hit_normal_from_trace(result)
        accepted = hit is not None and normal is not None and normal[2] >= config['floor_normal_z'] and abs(hit[2] - point[2]) <= tolerance
        evidence.append({'offset_cm': [dx,dy], 'accepted': bool(accepted), 'point_cm': None if hit is None else hit.tolist()})
    return all(row['accepted'] for row in evidence), evidence


def _interior(game, point, config, capture):
    camera = np.asarray(point) + np.array([0.,0.,100*config['camera_height_m']])
    result = capture._line_trace(game, camera, camera + np.array([0.,0.,capture.INTERIOR_CEILING_MAX_CM]))
    ceiling = capture._hit_point_from_trace(result)
    normal = capture._hit_normal_from_trace(result)
    distance = None if ceiling is None else float(np.linalg.norm(ceiling - camera))
    minimum_clearance = max(capture.INTERIOR_CEILING_MIN_CM,100*(config['minimum_room_headroom_m'] - config['camera_height_m']))
    ceiling_ok = ceiling is not None and normal is not None and normal[2] <= -0.5 and minimum_clearance <= distance <= capture.INTERIOR_CEILING_MAX_CM
    rays = []
    for heading in range(config['headings']):
        yaw = 2*math.pi*heading/config['headings']
        direction = np.array([math.cos(yaw),math.sin(yaw),0.0])
        hit_result = capture._line_trace(game, camera, camera + direction*capture.INTERIOR_HORIZONTAL_RAY_CM)
        hit = capture._hit_point_from_trace(hit_result)
        hit_distance = None if hit is None else float(np.linalg.norm(hit - camera))
        rays.append({'heading_degrees': 360.0*heading/config['headings'], 'distance_cm': hit_distance})
    hits = sum(row['distance_cm'] is not None for row in rays)
    clearance = all(row['distance_cm'] is None or row['distance_cm'] >= capture.POSE_CLEARANCE_CM for row in rays)
    opposing = 0
    if len(rays)%2 == 0:
        opposing = sum(rays[i]['distance_cm'] is not None and rays[i + len(rays)//2]['distance_cm'] is not None for i in range(len(rays)//2))
    enclosure = hits >= capture.INTERIOR_MIN_HORIZONTAL_HITS and (opposing >= capture.INTERIOR_MIN_OPPOSING_PAIRS or hits >= capture.INTERIOR_MIN_ENCLOSURE_HITS)
    return {'accepted': bool(ceiling_ok and clearance and enclosure),
            'ceiling': {'accepted': bool(ceiling_ok), 'distance_cm': distance,
                        'room_headroom_cm':None if distance is None else 100*config['camera_height_m'] + distance,
                        'minimum_room_headroom_cm':100*config['minimum_room_headroom_m'],
                        'minimum_camera_to_ceiling_cm':minimum_clearance},
            'horizontal': {'clearance_ok': clearance, 'enclosure_ok': enclosure, 'rays': rays},
            'camera_height_cm': 100*config['camera_height_m']}


def _live_height(probe, candidate, point, config, thresholds):
    location = _position(candidate)
    actual_floor,normal,result = probe._floor(location)
    actual_height = float(location[2] - actual_floor[2])
    wanted = 100*config['camera_height_m']
    tolerance = float(thresholds.get('camera_height_tolerance_cm',15.0))
    floor_error = float(abs(actual_floor[2] - point[2]))
    accepted = abs(actual_height - wanted) <= tolerance and floor_error <= 100*config['floor_height_tolerance_m']
    return accepted, {'requested_height_cm':wanted,'observed_height_cm':actual_height,
                      'actual_floor_point_cm':actual_floor.tolist(),'sampled_floor_point_cm':np.asarray(point).tolist(),
                      'height_tolerance_cm':tolerance,'support_height_error_cm':floor_error}


def _depth_failure_kind(rendered, validation):
    supplied = validation.get('failure_kind')
    if supplied in ('backend_invalid','local_geometry_disagreement'):
        return supplied
    depth = np.asarray(rendered.get('depth_meters',()),dtype=np.float32)
    values = depth[np.isfinite(depth) & (depth > 0)]
    if not values.size or values.size < 0.25*depth.size:
        return 'backend_invalid'
    q10,q50,q90 = np.percentile(values,[10,50,90])
    if q90 - q10 < 1.0e-4 and abs(q50 - 0.3) < 0.01:
        return 'backend_invalid'
    else:
        return 'local_geometry_disagreement'


def _preparation_cache(path, identity_sha256):
    path = Path(path)
    if not path.exists():
        return None
    value = json.loads(path.read_text())
    if (value.get('contract') != 'spear.clid_discovery_preparation.v1'
            or value.get('identity_sha256') != identity_sha256
            or value.get('payload_sha256') != _identity(value.get('payload'))):
        raise ValueError(f'Preparation cache identity or content checksum differs: {path}')
    else:
        return value['payload']


def _save_preparation_cache(path, identity_sha256, payload):
    _atomic_json(path,{'contract':'spear.clid_discovery_preparation.v1','identity_sha256':identity_sha256,
                       'payload_sha256':_identity(payload),'payload':payload})


def _source_map_identity(map_path):
    content = Path(__file__).resolve().parents[2]/'cpp/unreal_projects/SpearSim/Content'
    path = (content/(map_path.removeprefix('/Game/') + '.umap')).resolve()
    if not path.is_relative_to(content.resolve()):
        raise ValueError('Map path escaped the project content directory')
    return {'virtual_path':map_path,'local_map_sha256':hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None}


def _qualify_support(instance, game, points, environment_id, config, capture, deadline):
    qualified,rejected = [],[]
    for begin in range(0,len(points),config['frame_batch_size']):
        _check_deadline(deadline)
        if len(qualified) >= config['max_qualified_locations']:
            break
        batch = []
        for point in points[begin:begin + config['frame_batch_size']]:
            region_id,split,inside = _region(point['point_cm'],environment_id,config)
            if inside:
                batch.append(dict(point,region_id=region_id,split=split))
            else:
                rejected.append({'cell':point['cell'],'reason':'split_region_boundary_buffer'})
        if not batch:
            continue
        def query():
            results = []
            for point in batch:
                accepted,footprint = _support_footprint(game,point['point_cm'],config,capture)
                interior = _interior(game,point['point_cm'],config,capture) if accepted else {'accepted':False}
                results.append((accepted,footprint,interior))
            return results
        # All points in this batch observe one world frame; neither numerical
        # thresholds nor the order of qualified points changes with batching.
        outcomes = _query(instance,query)
        for point,(accepted,footprint,interior) in zip(batch,outcomes):
            if len(qualified) >= config['max_qualified_locations']:
                break
            if accepted and interior['accepted']:
                qualified.append(dict(point,footprint=footprint,interior=interior))
            else:
                rejected.append({'cell':point['cell'],'floor_point_cm':point['point_cm'],
                                 'reason':'floor_support_footprint' if not accepted else 'ceiling_enclosure',
                                 'footprint':footprint,'interior':interior})
    return qualified,rejected


def _region(point_cm, environment_id, config):
    size = 100*config['region_size_m']
    x, y, z = point_cm
    block = [math.floor(x/size), math.floor(y/size), round(z/25.0)]
    identifier = environment_id + ':' + ':'.join(map(str, block))
    percentile = int(hashlib.sha256(identifier.encode()).hexdigest()[:8],16)%100
    split = 'train' if percentile < 80 else ('validation' if percentile < 90 else 'test')
    buffer_cm = 100*config['split_boundary_buffer_m']
    boundary_distance = min(x%size, size - x%size, y%size, size - y%size)
    return identifier, split, boundary_distance >= buffer_cm


def dense_descriptor(depth_meters):
    depth = np.asarray(depth_meters, dtype=np.float32)
    if depth.ndim == 3 and depth.shape[2] == 1:
        depth = depth[:,:,0]
    if depth.ndim != 2 or min(depth.shape) < 8:
        raise ValueError('Dense scout depth must be a two-dimensional metric image')
    valid = np.isfinite(depth) & (depth > 0)
    values = depth[valid]
    if not values.size:
        raise ValueError('Dense scout depth has no finite positive pixels')
    q10, q25, q50, q75, q90 = np.percentile(values, [10,25,50,75,90])
    height, width = depth.shape
    center = depth[height//4:height - height//4,width//4:width - width//4]
    center_values = center[np.isfinite(center) & (center > 0)]
    # The reference edge descriptor uses ~480 horizontal samples. Lower
    # resolution scouts keep edge matching unavailable instead of silently
    # substituting much larger angular jumps.
    edge = None
    stride = max(1, int(round(width/480.0)))
    coarse = depth[::stride,::stride]
    if width >= 480:
        a = np.concatenate((coarse[:,:-1].ravel(),coarse[:-1,:].ravel()))
        b = np.concatenate((coarse[:,1:].ravel(),coarse[1:,:].ravel()))
        neighbors = np.isfinite(a) & np.isfinite(b) & (a > 0) & (b > 0) & (a < 19.9) & (b < 19.9)
        if neighbors.any():
            edge = float(np.mean(np.abs(a[neighbors] - b[neighbors]) > np.maximum(0.15,0.1*np.minimum(a[neighbors],b[neighbors]))))
    features = {
        'depth_q10_m': float(q10), 'depth_q50_m': float(q50), 'depth_q90_m': float(q90),
        'depth_iqr_m': None if q75 >= 19.9 else float(q75 - q25),
        'within_1m_fraction': float(np.mean(values <= 1)),
        'within_2m_fraction': float(np.mean(values <= 2)),
        'within_5m_fraction': float(np.mean(values <= 5)),
        'center_50pct_q50_m': None if not center_values.size else float(np.median(center_values)),
        'relative_depth_edge_fraction': edge,
        'valid_depth_fraction': float(valid.mean()),
        'censored_depth_fraction': float(np.mean(values >= 19.9)),
    }
    return {'features': features, 'shape': list(depth.shape),
            'method': 'dense_rendered_metric_depth_finite_positive_pixels',
            'edge_sample_stride': stride,
            'diagnostics': {'q90_minus_q10_m':float(q90 - q10),
                            'constant_depth_flag':bool(q90 - q10 < 1.0e-4),
                            'constant_depth_interpretation':'A planar wall can be valid; callback collision validation decides whether this is physical or a broken channel.'},
            'comparison_limit': 'Real ZED and synthetic camera views are not calibrated to each other; scene-distance proxy only.'}


def _feature_distance(left, right, policy):
    score, total = 0.0, 0.0
    for name, settings in policy.items():
        a, b = left.get(name), right.get(name)
        if a is None or b is None or not math.isfinite(float(a)) or not math.isfinite(float(b)):
            continue
        weight = float(settings['weight'])
        score += weight*abs(float(a) - float(b))/max(float(settings['robust_scale']),1.0e-9)
        total += weight
    if total <= 0:
        raise ValueError('No comparable dense reference features')
    else:
        return score/total


def _position(value):
    return np.asarray([ value['pose']['location'][axis] for axis in 'xyz' ],dtype=float)


def _image_signature(rgb):
    if rgb is None:
        return None
    array = np.asarray(rgb,dtype=np.float32)
    if array.ndim != 3 or array.shape[2] < 3 or not np.isfinite(array[:,:,:3]).all():
        raise ValueError('Scout RGB must be a finite HxWx3 image')
    # Fixed spatial bins retain view structure; normalization is used solely
    # for near-duplicate detection, never photometric matching or display.
    gray = np.maximum(array[:,:,:3],0).mean(axis=2)
    coarse = np.asarray([ [float(tile.mean()) for tile in np.array_split(row,16,axis=1)] for row in np.array_split(gray,10,axis=0) ])
    scale = float(np.linalg.norm(coarse))
    if scale <= 1.0e-8:
        return None
    else:
        return (coarse.ravel()/scale).tolist()


def _same_view(left, right):
    a,b = left.get('view_signature'),right.get('view_signature')
    if a is None or b is None:
        return False
    angle = abs((left['pose']['rotation']['yaw'] - right['pose']['rotation']['yaw'] + 180)%360 - 180)
    if angle > 15 or np.linalg.norm(_position(left) - _position(right)) > 400:
        return False
    else:
        return float(np.dot(np.asarray(a),np.asarray(b))) > 0.9995 and abs(left['descriptor']['features']['depth_q50_m'] - right['descriptor']['features']['depth_q50_m']) < 0.15


def select_candidates(candidates, references, policy, count, separation_cm, existing=None, cross_split_separation_cm=300):
    """Match reference rows systematically, with global location deduplication."""
    if not references:
        raise ValueError('Real-reference table is empty')
    ordered_reference = sorted(references,key=lambda row:(row['features']['depth_q50_m'],row.get('scene_path','')))
    target_indices = np.floor((np.arange(count) + 0.5)*len(ordered_reference)/count).astype(int)
    available = { row['id']: row for row in candidates }
    if len(available) != len(candidates):
        raise ValueError('Duplicate candidate identity')
    used = list(existing or [])
    used_ids = { row.get('location_id') for row in used if row.get('location_id') }
    selected = []
    for target_index in target_indices:
        target = ordered_reference[int(target_index)]
        ranked = sorted(available.values(),key=lambda row:(_feature_distance(row['descriptor']['features'],target['features'],policy),row['id']))
        chosen = None
        for row in ranked:
            if row['location_id'] in used_ids:
                continue
            if any(np.linalg.norm(_position(row) - _position(other)) < separation_cm for other in used):
                continue
            if any(row.get('split') != other.get('split') and np.linalg.norm(_position(row) - _position(other)) < cross_split_separation_cm for other in used):
                continue
            if any(_same_view(row,other) for other in used):
                continue
            chosen = dict(row)
            chosen['reference_scene_path'] = target.get('scene_path')
            chosen['reference_match_distance'] = _feature_distance(row['descriptor']['features'],target['features'],policy)
            break
        if chosen is None:
            break
        selected.append(chosen)
        used.append(chosen)
        used_ids.add(chosen['location_id'])
        available = { identifier: row for identifier,row in available.items() if row['location_id'] != chosen['location_id'] }
    reserve = sorted(available.values(),key=lambda row:(min(_feature_distance(row['descriptor']['features'],reference['features'],policy) for reference in ordered_reference),row['id']))
    return selected, reserve


def _environment(value):
    if isinstance(value, dict):
        return value['environment_id'], value['map_path']
    else:
        return value.environment_id, value.map_path


def discover(instance, game, environment, reference_profile, output, *, scout_callback, calibration,
             config=None, existing=None):
    """Return selected poses and a frozen catalog; never run full sweeps here."""
    import clid_sim_capture as capture
    if not callable(scout_callback):
        raise ValueError('Automatic discovery requires a dense scout callback')
    if calibration is None:
        raise ValueError('Automatic discovery requires calibrated stereo rig geometry')
    settings = _config(config)
    environment_id, map_path = _environment(environment)
    output = Path(output)
    output.mkdir(parents=True,exist_ok=True)
    profile_path = Path(reference_profile).resolve()
    profile_payload = profile_path.read_bytes()
    profile = json.loads(profile_payload)
    reference_path = profile_path.parent/profile['records_file']
    reference_payload = reference_path.read_bytes()
    references = json.loads(reference_payload)['records']
    policy = profile['matching_policy_proposal']['features']
    identity = {'environment_id':environment_id,'map_path':map_path,'config':settings,
                'reference_profile_sha256':hashlib.sha256(profile_payload).hexdigest(),
                'reference_records_sha256':hashlib.sha256(reference_payload).hexdigest(),
                'calibration_sha256':_identity(calibration),'source_map':_source_map_identity(map_path),
                'discovery_implementation_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'existing_views_sha256':_identity(list(existing or []))}
    identity_sha256 = _identity(identity)
    catalog_path = output/'catalog.json'
    cached = {}
    if catalog_path.exists():
        saved = json.loads(catalog_path.read_text())
        if saved.get('identity_sha256') != identity_sha256:
            raise ValueError('Discovery catalog inputs differ; use a new output directory')
        if saved.get('status') == 'complete':
            return saved
        cached = {row['id']:row for row in saved.get('candidates',[])}
    start = time.monotonic()
    deadline = start + settings['deadline_seconds']
    rejected, dense = [], []
    timings = {'bounds':0.0,'floor_scan':0.0,'support_checks':0.0,'view_gates':0.0,'dense_scout':0.0,'descriptor_extraction':0.0,'selection':0.0}
    catalog = {'schema_version':FORMAT,'identity':identity,'identity_sha256':identity_sha256,
               'status':'in_progress','selected':[],'reserve':[],'candidates':dense,'rejected':rejected,
               'timings':timings,'catalog_path':str(catalog_path),
               'discovery_count_unit':'one supported location; headings are alternatives, never additional locations',
               'reference_limit':'ZED-to-FLIR alignment unavailable; scene-distance proxy only',
               'split_policy':'Stable20m spatialblocks by default, with1.5m boundary buffer; source-supported floor layers retained.'}

    def save():
        catalog['elapsed_seconds'] = time.monotonic() - start
        catalog['rejection_counts'] = dict(Counter(row['reason'] for row in rejected))
        _atomic_json(catalog_path,catalog)

    try:
        floor_cache_path = output/'floor-preparation.json'
        cached_floor = _preparation_cache(floor_cache_path,identity_sha256)
        catalog['preparation_cache'] = {'floor_reused':cached_floor is not None,'support_reused':False}
        if cached_floor is None:
            tick = time.monotonic()
            bounds_diagnostics = {}
            bounds = _query(instance,lambda:_colliding_bounds(game,capture,bounds_diagnostics,100*settings['compact_xy_span_m']))
            if not bounds:
                raise DiscoveryCapacityError('No colliding scene bounds')
            timings['bounds'] += time.monotonic() - tick
            spacing = 100*settings['grid_spacing_m']
            aoi_diagnostics = {}
            columns, total_columns = grid_columns(bounds,spacing,settings['seed'],settings['max_columns'],
                                                   compact_xy_span_cm=100*settings['compact_xy_span_m'],
                                                   padding_cm=100*settings['aoi_padding_m'],diagnostics=aoi_diagnostics)
            bounds_diagnostics['candidate_aoi'] = aoi_diagnostics
            bounds_diagnostics['vertical_bounds_policy'] = 'All colliding actor bounds retained for vertical trace range; giant actors only restricted for candidate XY sampling.'
            catalog['bounds_diagnostics'] = bounds_diagnostics
            _atomic_json(output/'bounds-diagnostics.json',bounds_diagnostics)
            z_top = max(float(origin[2] + extent[2]) for origin,extent in bounds) + 100*settings['world_padding_m']
            z_bottom = min(float(origin[2] - extent[2]) for origin,extent in bounds) - 100*settings['world_padding_m']
            catalog['grid'] = {'total_unique_columns':total_columns,'bounded_columns':len(columns),'spacing_cm':spacing,
                               'z_top_cm':z_top,'z_bottom_cm':z_bottom,'max_floor_layers':settings['max_floor_layers'],
                               'candidate_aoi':aoi_diagnostics}
            save()
            floor_points = []
            tick = time.monotonic()
            for begin in range(0,len(columns),settings['frame_batch_size']):
                _check_deadline(deadline)
                batch = columns[begin:begin + settings['frame_batch_size']]
                def scan():
                    found = []
                    for x,y in batch:
                        for point in _floor_layers(game,(x*spacing,y*spacing),z_top,z_bottom,settings,capture):
                            found.append(dict(point,cell=[x,y]))
                    return found
                floor_points.extend(_query(instance,scan))
            # Multiple surfaces separated by <=5cm may be repeated triangles;
            # keep one physical support per XY and quantized height.
            floor_points = list({(*point['cell'],round(point['point_cm'][2]/5.0)):point for point in floor_points}.values())
            minimum_cells = max(settings['minimum_component_cells'],math.ceil(settings['minimum_component_area_m2']/settings['grid_spacing_m']**2))
            supported, isolated = supported_components(floor_points,spacing,100*settings['floor_step_tolerance_m'],minimum_cells)
            rejected.extend({'cell':point['cell'],'floor_point_cm':point['point_cm'],'reason':'isolated_support_region'} for point in isolated)
            timings['floor_scan'] += time.monotonic() - tick
            catalog['grid']['floor_points'] = len(floor_points)
            catalog['grid']['connected_support_points'] = len(supported)
            catalog['grid']['minimum_support_component_cells'] = minimum_cells
            _save_preparation_cache(floor_cache_path,identity_sha256,{
                'supported':supported,'rejected':list(rejected),'grid':catalog['grid'],
                'bounds_diagnostics':catalog['bounds_diagnostics'],'stage_seconds':dict(timings)})
        else:
            supported = cached_floor['supported']
            rejected.extend(cached_floor['rejected'])
            catalog['grid'] = cached_floor['grid']
            catalog['bounds_diagnostics'] = cached_floor['bounds_diagnostics']
            catalog['preparation_cache']['original_floor_stage_seconds'] = cached_floor['stage_seconds']
            save()
        # A stable hashed order spans independent regions before filling any
        # one support component with neighboring locations.
        supported.sort(key=lambda point:_identity([settings['seed'],environment_id,point['point_cm']]))
        support_cache_path = output/'support-preparation.json'
        cached_support = _preparation_cache(support_cache_path,identity_sha256)
        catalog['preparation_cache']['support_reused'] = cached_support is not None
        support_rejection_start = len(rejected)
        if cached_support is None:
            tick = time.monotonic()
            qualified,support_rejections = _qualify_support(instance,game,supported,environment_id,settings,capture,deadline)
            rejected.extend(support_rejections)
            timings['support_checks'] += time.monotonic() - tick
            _save_preparation_cache(support_cache_path,identity_sha256,{
                'qualified':qualified,'rejected':rejected[support_rejection_start:],
                'stage_seconds':timings['support_checks']})
        else:
            qualified = cached_support['qualified']
            rejected.extend(cached_support['rejected'])
            catalog['preparation_cache']['original_support_stage_seconds'] = cached_support['stage_seconds']
        if cached_support is not None:
            tick = time.monotonic()
            qualified,fresh_rejections = _qualify_support(instance,game,qualified,environment_id,settings,capture,deadline)
            timings['support_checks'] += time.monotonic() - tick
            rejected.extend(dict(row,cache_recheck=True) for row in fresh_rejections)
        catalog['qualified_location_count'] = len(qualified)
        probe = capture.RecordedPathRuntimeEvidence(game,calibration=calibration)
        thresholds = dict(settings.get('gate_thresholds',{}))
        consecutive_depth_failures = 0
        scouted_locations = 0
        for point in qualified:
            _check_deadline(deadline)
            if scouted_locations >= settings['max_scout_locations']:
                break
            floor = np.asarray(point['point_cm'])
            location_id = _identity([environment_id,[round(float(v),2) for v in floor]])[:20]
            # The collision rays only prioritize headings; misses stay missing.
            headings = point['interior']['horizontal']['rays']
            headings = sorted(headings,key=lambda ray:(abs((ray['distance_cm'] if ray['distance_cm'] is not None else 2000)/100.0 - 2.85),ray['heading_degrees']))
            attempted_views = 0
            for heading in headings:
                if attempted_views >= settings['dense_headings_per_location']:
                    break
                pose = {'location':dict(zip('xyz',(floor + np.array([0.,0.,100*settings['camera_height_m']])).tolist())),
                        'rotation':{'pitch':float(settings['pitch_degrees']),'yaw':float(heading['heading_degrees']),'roll':0.0}}
                candidate = {'id':_identity([location_id,pose['rotation']])[:20], 'location_id':location_id,
                             'environment_id':environment_id,'map_path':map_path,'pose':pose,
                             'floor_point_cm':point['point_cm'],'region_id':point['region_id'],'split':point['split'],
                             'support_component_id':point['support_component_id'],
                             'support_component_cells':point['support_component_cells'],
                             'interior_evidence':point['interior']}
                tick = time.monotonic()
                def gates():
                    outcomes = {}
                    for name in GATE_NAMES:
                        if name == 'expected_camera_height':
                            accepted,evidence = _live_height(probe,candidate,floor,settings,thresholds)
                        elif name == 'ceiling_enclosure':
                            accepted,evidence = point['interior']['accepted'],point['interior']
                        else:
                            accepted,evidence = probe.check(name,candidate,thresholds)
                        outcomes[name] = {'accepted':bool(accepted),'evidence':evidence}
                        if not accepted:
                            break
                    return outcomes
                outcomes = _query(instance,gates)
                timings['view_gates'] += time.monotonic() - tick
                candidate['clearance_evidence'] = outcomes
                failed = next((name for name,row in outcomes.items() if not row['accepted']),None)
                if failed is not None:
                    rejected.append({'candidate_id':candidate['id'],'reason':failed,'evidence':outcomes[failed]['evidence']})
                    continue
                if candidate['id'] in cached:
                    previous = cached[candidate['id']]
                    if previous['pose'] != candidate['pose']:
                        raise ValueError('Cached scout pose differs despite matching identity')
                    if settings.get('require_content_validation') and previous.get('content_validation',{}).get('passed') is not True:
                        raise ValueError('Cached content-qualified scout has no matching content evidence')
                    dense.append(previous)
                    attempted_views += 1
                    continue
                tick = time.monotonic()
                rendered = scout_callback(candidate)
                attempted_views += 1
                timings['dense_scout'] += time.monotonic() - tick
                validation = rendered.get('depth_validation',rendered.get('provenance',{}).get('depth_validation'))
                if not isinstance(validation,dict) or 'accepted' not in validation:
                    raise ValueError('Dense scout callback omitted rendered-versus-collision validation')
                if validation['accepted'] is not True:
                    kind = _depth_failure_kind(rendered,validation)
                    consecutive_depth_failures = consecutive_depth_failures + 1 if kind == 'backend_invalid' else 0
                    rejected.append({'candidate_id':candidate['id'],'pose':candidate['pose'],
                                     'reason':'dense_depth_collision_disagreement','evidence':validation,
                                     'failure_kind':kind,'preview_path':rendered.get('preview_path')})
                    if consecutive_depth_failures >= settings['max_consecutive_depth_validation_failures']:
                        raise RuntimeError('Consecutive dense depth validation failures reached the fixed limit')
                    continue
                consecutive_depth_failures = 0
                content = rendered.get('content_validation')
                if settings.get('require_content_validation'):
                    if not isinstance(content,dict) or type(content.get('passed')) is not bool:
                        raise ValueError('Scout omitted required content validation')
                    if not content['passed']:
                        rejected.append({'candidate_id':candidate['id'],'location_id':location_id,
                                         'pose':pose,'reason':'scene_content','content_validation':content,
                                         'preview_path':rendered.get('preview_path')})
                        continue
                tick = time.monotonic()
                descriptor = dense_descriptor(rendered['depth_meters'])
                timings['descriptor_extraction'] += time.monotonic() - tick
                if descriptor['features']['valid_depth_fraction'] < settings['minimum_depth_valid_fraction']:
                    rejected.append({'candidate_id':candidate['id'],'reason':'dense_depth_insufficient_validity','descriptor':descriptor})
                    continue
                candidate['descriptor'] = descriptor
                if content is not None:
                    candidate['content_validation'] = content
                candidate['scout_provenance'] = dict(rendered.get('provenance',{}))
                candidate['depth_validation'] = validation
                candidate['preview_path'] = rendered.get('preview_path')
                candidate['view_signature'] = _image_signature(rendered.get('rgb'))
                candidate['dense_depth_sha256'] = hashlib.sha256(np.asarray(rendered['depth_meters'],dtype='<f4').tobytes()).hexdigest()
                dense.append(candidate)
            if attempted_views:
                scouted_locations += 1
                catalog['scouted_location_count'] = scouted_locations
            if len(dense)%20 < settings['dense_headings_per_location']:
                save()
            minimum_pool = int(settings.get('early_stop_content_locations',0))
            if minimum_pool and len({row['location_id'] for row in dense}) >= minimum_pool:
                early_selected,unused_reserve = select_candidates(
                    dense,references,policy,settings['target_count'],100*settings['minimum_separation_m'],existing)
                if len(early_selected) == settings['target_count']:
                    catalog['early_stop'] = {'content_locations':minimum_pool,'selection_target_satisfied':True}
                    break
        tick = time.monotonic()
        selected,reserve = select_candidates(dense,references,policy,settings['target_count'],100*settings['minimum_separation_m'],existing)
        timings['selection'] += time.monotonic() - tick
        catalog['selected'],catalog['reserve'] = selected,reserve
        catalog['selected_location_count'] = len(selected)
        catalog['status'] = 'complete' if len(selected) == settings['target_count'] else 'capacity_shortfall'
        catalog['distribution'] = {
            'selected_median_depth_m':[row['descriptor']['features']['depth_q50_m'] for row in selected],
            'selected_mean_reference_distance':None if not selected else float(np.mean([row['reference_match_distance'] for row in selected])),
            'acceptance':'Discovery candidates only; full sweep/file/visual acceptance is evaluated by the capture runner.'}
        save()
        if len(selected) < settings['target_count']:
            raise DiscoveryCapacityError(f'{environment_id}: found {len(selected)} of {settings["target_count"]} distinct qualified locations; no duplicate or safety relaxation applied')
        return catalog
    except BaseException as error:
        catalog['error'] = f'{type(error).__name__}: {error}'
        if catalog['status'] == 'in_progress':
            catalog['status'] = 'interrupted'
        save()
        raise
