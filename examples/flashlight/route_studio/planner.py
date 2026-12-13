# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Forward, continuously steered route proposals on a measured rig-center grid.

The map already includes the calibrated rig sweep. Unknown cells are obstacles;
no second obstacle inflation or turn-in-place fallback is applied here.
"""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter1d
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree


DEFAULTS = {
    'candidates':30, 'count':5, 'duration_seconds':60.0, 'fps':10.0,
    'camera_height_m':1.0, 'speed_mps':0.5, 'min_speed_mps':0.2,
    'max_yaw_rate_deg_s':15.0, 'max_yaw_accel_deg_s2':10.0,
    'max_accel_mps2':0.3, 'min_turn_radius_m':0.8,
    'preferred_turn_radius_m':2.0, 'seed':0,
}


def _configuration(config):
    value = dict(DEFAULTS)
    value.update(config or {})
    # Accept the UI's descriptive candidate-count spelling as well.
    if 'candidate_count' in value:
        value['candidates'] = value['candidate_count']
    for key in DEFAULTS:
        if key not in ('seed', 'count', 'candidates'):
            value[key] = float(value[key])
            if not math.isfinite(value[key]) or value[key] <= 0:
                raise ValueError(f'{key} must be finite and positive')
    for key in ('seed', 'count', 'candidates'):
        original = value[key]
        value[key] = int(original)
        if value[key] != original or (key != 'seed' and value[key] < 1):
            raise ValueError(f'{key} must be an integer' + (' >=1' if key != 'seed' else ''))
    if value['min_speed_mps'] > value['speed_mps']:
        raise ValueError('min_speed_mps exceeds speed_mps')
    if value['preferred_turn_radius_m'] < value['min_turn_radius_m']:
        raise ValueError('preferred_turn_radius_m is below min_turn_radius_m')
    count = value['duration_seconds']*value['fps']
    if count < 2 or not math.isclose(count, round(count), abs_tol=1.e-8):
        raise ValueError('duration_seconds times fps must be an integer >=2')
    if value['min_speed_mps']/value['min_turn_radius_m'] > math.radians(value['max_yaw_rate_deg_s']) + 1.e-10:
        # This is not intrinsically invalid: wider turns remain feasible.
        value['effective_min_turn_radius_m'] = value['min_speed_mps']/math.radians(value['max_yaw_rate_deg_s'])
    else:
        value['effective_min_turn_radius_m'] = value['min_turn_radius_m']
    for key in ('start_m', 'start'):
        if key in value and value[key] is not None:
            point = np.asarray(value[key], dtype=float)
            if point.shape != (2,) or not np.isfinite(point).all():
                raise ValueError(f'{key} must be [x,y] in metres')
            value['start_m'] = point.tolist()
            break
    if value.get('heading_deg') is not None and not math.isfinite(float(value['heading_deg'])):
        raise ValueError('heading_deg must be finite')
    waypoints = np.asarray(value.get('waypoints', value.get('waypoints_m', [])), dtype=float)
    if waypoints.size and (waypoints.ndim != 2 or waypoints.shape[1] != 2 or not np.isfinite(waypoints).all()):
        raise ValueError('waypoints must contain ordered [x,y] points in metres')
    value['waypoints'] = waypoints.reshape(-1, 2).tolist()
    return value


class _Grid:
    @classmethod
    def from_region(cls, network, region):
        grid = cls.__new__(cls)
        grid.manifest = network.manifest
        grid.resolution = grid.manifest['resolution_m']
        grid.layer_id = None
        cells = region['cells']
        low = cells[:,:2].min(0)-1
        grid.origin = np.array(grid.manifest['origin_xy_m']) + low.astype(float)*grid.resolution
        x,y = (cells[:,:2]-low).astype(int).T
        shape = (y.max()+2,x.max()+2)
        grid.floors = np.full(shape,np.nan)
        grid.floors[y,x] = cells[:,2]
        grid.free = np.isfinite(grid.floors)
        grid.clearances = np.maximum(0,distance_transform_edt(grid.free)-math.sqrt(2))*grid.resolution
        grid.edges = np.zeros((*shape,2),bool)
        flags = cells[:,3].astype(int)
        grid.edges[y,x,0] = flags & 1
        grid.edges[y,x,1] = flags & 2
        grid._connect()
        return grid

    def __init__(self, folder, config):
        path = Path(folder)
        if path.is_file():
            manifest_path = path
        else:
            manifest_path = path/'manifest.json'
        self.manifest = json.loads(manifest_path.read_text())
        self.folder = manifest_path.parent
        self.resolution = float(self.manifest['resolution_m'])
        self.origin = np.asarray(self.manifest['origin_xy_m'], dtype=float)
        if self.resolution <= 0 or not math.isfinite(self.resolution) or self.origin.shape != (2,) or not np.isfinite(self.origin).all():
            raise ValueError('Invalid grid resolution/origin')
        grid_name = self.manifest.get('grid_file', self.manifest.get('grid_path', self.manifest.get('files', {}).get('grid', 'grid.npz')))
        grid_path = self.folder/grid_name
        expected_hash = self.manifest.get('files', {}).get('grid_sha256')
        if expected_hash:
            digest = hashlib.sha256()
            with grid_path.open('rb') as stream:
                for block in iter(lambda:stream.read(1024*1024), b''):
                    digest.update(block)
            if digest.hexdigest() != expected_hash:
                raise ValueError('Measured grid checksum mismatch')
        with np.load(grid_path, allow_pickle=False) as arrays:
            occupancy = np.asarray(arrays['occupancy'])
            if occupancy.ndim == 2:
                occupancy = occupancy[np.newaxis,:,:]
            if occupancy.ndim != 3:
                raise ValueError('occupancy must have shape [layers,height,width]')
            floors = np.asarray(arrays['floor_z_m'])
            clearances = np.asarray(arrays['clearance_m'])
            if floors.ndim == 2:
                floors = floors[np.newaxis,:,:]
                clearances = clearances[np.newaxis,:,:]
            if floors.shape != occupancy.shape or clearances.shape != occupancy.shape:
                raise ValueError('Map array shapes disagree')
            if 'edge_clear' in arrays:
                edges = np.asarray(arrays['edge_clear'], dtype=bool)
                if edges.ndim == 3:
                    edges = edges[np.newaxis,:,:,:]
                if edges.shape != occupancy.shape + (2,):
                    raise ValueError('edge_clear must have shape [layers,height,width,2]')
            else:
                edges = None
            layer = config.get('layer', config.get('layer_id', config.get('layer_index')))
            layers = self.manifest.get('layers', list(range(len(occupancy))))
            ids = [ item.get('id', i) if isinstance(item, dict) else item for i,item in enumerate(layers) ]
            if layer is not None:
                if layer in ids:
                    layer = ids.index(layer)
                else:
                    layer = int(layer)
                if not 0 <= layer < len(occupancy):
                    raise ValueError('Requested map layer does not exist')
            elif config.get('start_m') is not None:
                col,row = np.floor((np.asarray(config['start_m']) - self.origin)/self.resolution + 0.5).astype(int)
                valid_layers = []
                if 0 <= row < occupancy.shape[1] and 0 <= col < occupancy.shape[2]:
                    valid_layers = np.flatnonzero((occupancy[:,row,col] == 1) & np.isfinite(floors[:,row,col])).tolist()
                if not valid_layers:
                    raise ValueError('Requested start is unknown, blocked, or outside the measured map')
                if len(valid_layers) > 1:
                    raise ValueError('Requested start intersects multiple floors; specify layer')
                layer = valid_layers[0]
            else:
                layer = int(np.argmax(np.sum(occupancy == 1, axis=(1,2))))
            self.layer = int(layer)
            self.layer_id = ids[layer] if layer < len(ids) else layer
            self.free = (occupancy[layer] == 1) & np.isfinite(floors[layer])
            self.floors = floors[layer].astype(float)
            self.clearances = np.nan_to_num(clearances[layer].astype(float), nan=0.0, posinf=0.0, neginf=0.0)
            self.edges = edges[layer].copy() if edges is not None else np.ones(self.free.shape + (2,), dtype=bool)
        self._connect()

    def _connect(self):
        self.height,self.width = self.free.shape
        # A free center is not proof that the segment to another center is free.
        # When native edge evidence is present it is authoritative.
        self.edges[:,-1,0] = False
        self.edges[-1,:,1] = False
        self.edges[:,:-1,0] &= self.free[:,:-1] & self.free[:,1:]
        self.edges[:-1,:,1] &= self.free[:-1,:] & self.free[1:,:]
        self.cells = np.argwhere(self.free)
        if not len(self.cells):
            raise ValueError('Map has no measured rig-clear cells')
        self.node = np.full(self.free.shape, -1, dtype=np.int32)
        self.node[self.free] = np.arange(len(self.cells))
        rows,cols = np.nonzero(self.edges[:,:,0])
        a = self.node[rows,cols]
        b = self.node[rows,cols + 1]
        rows_y,cols_y = np.nonzero(self.edges[:,:,1])
        a = np.r_[a, self.node[rows_y,cols_y]]
        b = np.r_[b, self.node[rows_y + 1,cols_y]]
        clearance = self.clearances[self.free]
        weights = self.resolution*(1.0 + 0.12/(0.15 + np.minimum(clearance[a], clearance[b])))
        self.graph = coo_matrix((np.r_[weights,weights], (np.r_[a,b],np.r_[b,a])), shape=(len(self.cells),len(self.cells))).tocsr()
        self.clearance = clearance

    def xy(self, nodes):
        return self.origin + self.cells[np.asarray(nodes)][...,::-1]*self.resolution

    def indices(self, xy):
        cells = np.floor((np.asarray(xy) - self.origin)/self.resolution + 0.5).astype(int)
        return cells[...,1],cells[...,0]

    def lookup(self, xy):
        row,col = self.indices(xy)
        inside = (row >= 0) & (row < self.height) & (col >= 0) & (col < self.width)
        bounded_row = np.clip(row, 0, self.height - 1)
        bounded_col = np.clip(col, 0, self.width - 1)
        return inside & self.free[bounded_row,bounded_col], self.clearances[bounded_row,bounded_col]

    def node_at(self, xy):
        row,col = self.indices(xy)
        if row < 0 or row >= self.height or col < 0 or col >= self.width or not self.free[row,col]:
            raise ValueError('Start/waypoint is unknown, blocked, or outside the measured map')
        return int(self.node[row,col])

    def segments_clear(self, start, end):
        valid,_ = self.lookup(end)
        arow,acol = self.indices(start)
        brow,bcol = self.indices(end)
        # Integration is at most resolution/4, so each axis crosses <=1 edge.
        xchange = acol != bcol
        ychange = arow != brow
        safe_arow = np.clip(arow, 0, self.height - 1)
        safe_brow = np.clip(brow, 0, self.height - 1)
        safe_acol = np.clip(acol, 0, self.width - 1)
        safe_bcol = np.clip(bcol, 0, self.width - 1)
        left = np.minimum(safe_acol,safe_bcol)
        lower = np.minimum(safe_arow,safe_brow)
        valid &= (~xchange | (self.edges[safe_arow,left,0] & self.edges[safe_brow,left,0]))
        valid &= (~ychange | (self.edges[lower,safe_acol,1] & self.edges[lower,safe_bcol,1]))
        return valid

    def floor(self, xy):
        # Interpolate measured floor heights; never interpolate across unknown support.
        values = (np.asarray(xy) - self.origin)/self.resolution
        lower = np.floor(values).astype(int)
        fraction = values - lower
        floor = np.zeros(len(values))
        total = np.zeros(len(values))
        for dx,dy in ((0,0), (1,0), (0,1), (1,1)):
            col = np.clip(lower[:,0] + dx, 0, self.width - 1)
            row = np.clip(lower[:,1] + dy, 0, self.height - 1)
            weight = (fraction[:,0] if dx else 1 - fraction[:,0])*(fraction[:,1] if dy else 1 - fraction[:,1])
            weight *= self.free[row,col]
            floor += np.nan_to_num(self.floors[row,col])*weight
            total += weight
        if np.any(total < 1.e-8):
            raise ValueError('Route has no measured floor support')
        return floor/total


def _guide(grid, config, rng, candidate):
    if config.get('start_m') is not None:
        start = grid.node_at(config['start_m'])
        start_xy = np.asarray(config['start_m'], dtype=float)
    else:
        # Sample all measured free centers without imposing another rig margin.
        weights = 0.2 + np.minimum(grid.clearance, 1.0)
        start = int(rng.choice(len(grid.cells), p=weights/weights.sum()))
        start_xy = grid.xy(start)
    waypoints = [ grid.node_at(point) for point in config['waypoints'] ]
    nodes = [start]
    current = start
    requested_indices = []
    required_length = config['speed_mps']*config['duration_seconds'] + 3.0
    total_length = 0.0
    for index in range(len(waypoints) + 1):
        graph = grid.graph
        if index == len(waypoints) and len(nodes) > 1:
            # Extend past the final clicked waypoint through unexplored cells.
            # A shortest path back through the same corridor would demand a
            # U-turn and could make a folded guide look falsely traversable.
            allowed = np.ones(len(grid.cells), dtype=bool)
            allowed[nodes[:-1]] = False
            graph = graph.multiply(allowed[:,np.newaxis]).multiply(allowed[np.newaxis,:]).tocsr()
            graph.eliminate_zeros()
        distances,predecessors = dijkstra(graph, directed=False, indices=current, return_predecessors=True)
        if index < len(waypoints):
            target = waypoints[index]
            if not np.isfinite(distances[target]):
                raise ValueError('Ordered waypoint is disconnected from the start')
        else:
            if total_length >= required_length:
                break
            finite = np.flatnonzero(np.isfinite(distances) & (distances > grid.resolution*2))
            if not len(finite):
                raise ValueError('Connected measured map is too small for forward motion')
            if len(nodes) > 1:
                previous = nodes[max(0,len(nodes) - round(1.0/grid.resolution) - 1)]
                incoming = grid.xy(current) - grid.xy(previous)
                length = np.linalg.norm(incoming)
                if length > 1.e-6:
                    forward = finite[((grid.xy(finite) - grid.xy(current))@incoming/length) > config['effective_min_turn_radius_m']]
                    if len(forward):
                        finite = forward
            # Different far endpoints give genuine alternative corridors, while
            # sufficiently long guides avoid forcing a U-turn at a dead end.
            cutoff = np.quantile(distances[finite], 0.72)
            far = finite[distances[finite] >= cutoff]
            target = int(rng.choice(far))
        path = [int(target)]
        while path[-1] != current:
            previous = int(predecessors[path[-1]])
            if previous < 0:
                raise ValueError('No measured path to the requested target')
            path.append(previous)
        path.reverse()
        nodes.extend(path[1:])
        segment_xy = grid.xy(path)
        total_length += float(np.linalg.norm(np.diff(segment_xy, axis=0), axis=1).sum())
        current = target
        if index < len(waypoints):
            requested_indices.append(len(nodes) - 1)
    points = grid.xy(nodes)
    points[0] = start_xy
    keep = np.r_[True,np.linalg.norm(np.diff(points, axis=0), axis=1) > 1.e-7]
    points = points[keep]
    if len(points) < 2:
        raise ValueError('No forward guide path')
    distances = np.r_[0.0,np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    available_speed = (distances[-1] - max(0.7, grid.resolution*2))/(config['duration_seconds'] - 1/config['fps'])
    if available_speed < config['min_speed_mps']:
        raise ValueError('Measured route is too short; refusing stationary padding or reversing')
    speed = min(config['speed_mps'], available_speed)
    if config.get('heading_deg') is not None:
        heading = math.radians(float(config['heading_deg']))
    else:
        lookahead = min(len(points) - 1, max(1, round(0.6/grid.resolution)))
        direction = points[lookahead] - start_xy
        heading = math.atan2(direction[1], direction[0])
    return points,distances,start_xy,heading,speed


def _advance(grid, states, commands, seconds, config, record=False):
    """Integrate bounded angular/linear acceleration, checking every <=cell/4."""
    states = np.array(states, dtype=float, copy=True)
    commands = np.asarray(commands)
    valid = np.ones(len(states), dtype=bool)
    steps = max(1, math.ceil(seconds/(grid.resolution/(4*config['speed_mps']))), math.ceil(seconds*config['fps']))
    dt = seconds/steps
    yaw_accel = math.radians(config['max_yaw_accel_deg_s2'])
    max_yaw = math.radians(config['max_yaw_rate_deg_s'])
    radius = config['effective_min_turn_radius_m']
    history = []
    for i in range(steps):
        old_xy = states[:,:2].copy()
        old_speed = states[:,3].copy()
        old_omega = states[:,4].copy()
        desired_omega = np.clip(commands[:,1], -max_yaw, max_yaw)
        desired_omega = np.clip(desired_omega, -commands[:,0]/radius, commands[:,0]/radius)
        omega = old_omega + np.clip(desired_omega - old_omega, -yaw_accel*dt, yaw_accel*dt)
        # Reserve the centripetal part of the world acceleration budget.
        centripetal = (old_speed + config['max_accel_mps2']*dt)*np.maximum(np.abs(old_omega), np.abs(omega))
        acceleration = np.sqrt(np.maximum(0.0, (config['max_accel_mps2']*0.995)**2 - centripetal**2))
        speed = old_speed + np.clip(commands[:,0] - old_speed, -acceleration*dt, acceleration*dt)
        # A slowdown must not make an existing steering command violate radius.
        valid &= np.abs(omega) <= speed/radius + 1.e-9
        middle_heading = states[:,2] + (3*old_omega + omega)*dt/8.0
        middle_speed = (old_speed + speed)/2.0
        states[:,0] += middle_speed*np.cos(middle_heading)*dt
        states[:,1] += middle_speed*np.sin(middle_heading)*dt
        states[:,2] += (old_omega + omega)*dt/2.0
        states[:,3] = speed
        states[:,4] = omega
        valid &= grid.segments_clear(old_xy, states[:,:2])
        if record:
            history.append(states.copy())
    return states,valid,history


def _follow(grid, points, distances, start, heading, speed, config):
    """Receding-horizon motion primitives, with a measured-grid A* guide.

    Every branch is a moving unicycle; acceleration-limited steering is carried
    between branches. Planning ahead lets braking/turn-in begin before a bend.
    """
    state = np.array([[start[0],start[1],heading, min(speed, max(config['min_speed_mps'], speed*0.7)),0.0]])
    count = round(config['duration_seconds']*config['fps'])
    samples = [state[0].copy()]
    max_yaw = math.radians(config['max_yaw_rate_deg_s'])
    speeds = np.unique([config['min_speed_mps'], (config['min_speed_mps'] + speed)/2.0, speed])
    controls = np.array([ [v,w] for v in speeds for w in np.linspace(-max_yaw, max_yaw, 7) ])
    plan_seconds = min(1.0, max(1/config['fps'], round(config['fps'])/config['fps']))
    beam_width = int(config.get('beam_width', 32))
    horizon = int(config.get('lookahead_seconds', 8))
    previous_progress = 0.0
    visited = set()
    while len(samples) < count:
        guide_begin = max(0, int(np.searchsorted(distances, previous_progress - 0.6)) - 1)
        guide_end = min(len(points), int(np.searchsorted(distances, previous_progress + horizon*speed + 3.0)) + 1)
        tree = cKDTree(points[guide_begin:guide_end])
        beam = state.copy()
        first_commands = None
        best = None
        for depth in range(horizon):
            expanded = np.repeat(beam, len(controls), axis=0)
            commands = np.tile(controls, (len(beam),1))
            advanced,valid,_ = _advance(grid, expanded, commands, plan_seconds, config)
            if first_commands is None:
                inherited = commands
            else:
                inherited = np.repeat(first_commands, len(controls), axis=0)
            advanced = advanced[valid]
            inherited = inherited[valid]
            if not len(advanced):
                break
            off_path,nearest = tree.query(advanced[:,:2])
            nearest += guide_begin
            progress = distances[nearest]
            # Reject shortcuts that jump to another, spatially adjacent branch
            # of a folded guide, or move backward through ordered waypoints.
            reachable = (progress >= previous_progress - 0.5) & (progress <= previous_progress + (depth + 1)*speed + 2.0)
            advanced = advanced[reachable]
            inherited = inherited[reachable]
            off_path = off_path[reachable]
            nearest = nearest[reachable]
            progress = progress[reachable]
            if not len(advanced):
                break
            target_distance = np.minimum(progress + np.maximum(1.1, advanced[:,3]*3.5), distances[-1])
            target = np.column_stack([ np.interp(target_distance, distances, points[:,axis]) for axis in range(2) ])
            desired = np.arctan2(target[:,1] - advanced[:,1], target[:,0] - advanced[:,0])
            error = np.abs((desired - advanced[:,2] + np.pi)%(2*np.pi) - np.pi)
            _,clearance = grid.lookup(advanced[:,:2])
            score = progress - 1.8*off_path - 0.65*error + 0.12*np.minimum(clearance, 1.0)
            score -= 0.08*np.abs(advanced[:,4])/max_yaw
            # Keep distinct position/heading/steering/speed states, rather than
            # filling the beam with numerically identical straight branches.
            bins = np.column_stack((np.round(advanced[:,:2]/0.16), np.round(advanced[:,2]/0.12), np.round(advanced[:,3]/0.08), np.round(advanced[:,4]/0.06)))
            order = np.argsort(-score, kind='stable')
            _,unique = np.unique(bins[order], axis=0, return_index=True)
            selected = order[np.sort(unique)[:beam_width]]
            beam = advanced[selected]
            first_commands = inherited[selected]
            best = first_commands[0]
        if best is None:
            raise ValueError('No collision-free forward steering continuation within the motion limits')
        # Commit only one second, then inspect another full horizon. Sampling
        # and collision integration remain independent of planning cadence.
        available = count - len(samples)
        batch = min(available, round(plan_seconds*config['fps']))
        for i in range(batch):
            state,valid,_ = _advance(grid, state, best[np.newaxis,:], 1/config['fps'], config)
            if not valid[0]:
                raise ValueError('Committed continuous motion intersects unknown/blocked grid evidence')
            samples.append(state[0].copy())
        _,nearest = tree.query(state[0,:2])
        progress = float(distances[nearest + guide_begin])
        if progress + 0.7 < previous_progress:
            raise ValueError('Forward route would reverse through its guide')
        previous_progress = max(previous_progress, progress)
        visited.add(tuple(np.floor(state[0,:2]).astype(int)))
    samples = np.asarray(samples)
    # Ordered clicks are obligations: a guide alone is not acceptance evidence.
    cursor = 0
    tolerance = max(grid.resolution*2, min(0.6, config['effective_min_turn_radius_m']/2.0))
    for waypoint in config['waypoints']:
        near = np.flatnonzero(np.linalg.norm(samples[cursor:,:2] - waypoint, axis=1) <= tolerance)
        if not len(near):
            raise ValueError('Continuous route did not reach every ordered waypoint within the requested duration')
        cursor += int(near[0])
    return samples


def _metrics(grid, states, config):
    dt = 1/config['fps']
    delta = np.diff(states[:,:2], axis=0)
    speed = np.linalg.norm(delta, axis=1)/dt
    yaw_rate = np.diff(states[:,2])/dt
    yaw_accel = np.diff(yaw_rate)/dt
    acceleration = np.linalg.norm(np.diff(delta/dt, axis=0), axis=1)/dt
    radius = np.divide(speed, np.abs(yaw_rate), out=np.full_like(speed, np.inf), where=np.abs(yaw_rate) > 1.e-8)
    floor = grid.floor(states[:,:2])
    _,clearance = grid.lookup(states[:,:2])
    # Midpoint integration approximates arcs; these tolerances cover only that
    # numerical approximation, never obstacle or user motion-limit relaxation.
    if (speed.min() < config['min_speed_mps'] - 2.e-5 or speed.max() > config['speed_mps'] + 2.e-5
            or np.max(np.abs(yaw_rate)) > math.radians(config['max_yaw_rate_deg_s']) + 1.e-7
            or (len(yaw_accel) and np.max(np.abs(yaw_accel)) > math.radians(config['max_yaw_accel_deg_s2']) + 1.e-7)
            or (len(acceleration) and np.max(acceleration) > config['max_accel_mps2'] + 5.e-4)
            or radius.min() < config['min_turn_radius_m'] - 2.e-4):
        raise ValueError('Sampled route exceeds configured motion limits')
    heading = (states[:-1,2] + states[1:,2])/2.0
    if np.any(delta[:,0]*np.cos(heading) + delta[:,1]*np.sin(heading) <= 0):
        raise ValueError('Route contains stationary or reverse motion')
    distance = float(np.linalg.norm(delta, axis=1).sum())
    coverage = { tuple(point) for point in np.floor(states[:,:2]).astype(int) }
    finite_radius = radius[np.isfinite(radius)]
    metrics = {
        'distance_m':distance, 'duration_seconds':config['duration_seconds'],
        'sample_span_seconds':(len(states) - 1)*dt, 'sample_count':len(states),
        'speed_min_mps':float(speed.min()), 'speed_max_mps':float(speed.max()),
        'speed_mean_mps':float(speed.mean()),
        'yaw_rate_max_deg_s':float(np.degrees(np.abs(yaw_rate).max())),
        'yaw_accel_max_deg_s2':float(np.degrees(np.abs(yaw_accel).max())) if len(yaw_accel) else 0.0,
        'accel_max_mps2':float(acceleration.max()) if len(acceleration) else 0.0,
        'turn_radius_min_m':float(finite_radius.min()) if len(finite_radius) else None,
        'preferred_radius_fraction':float(np.mean(radius >= config['preferred_turn_radius_m'])),
        'clearance_min_m':float(clearance.min()), 'clearance_mean_m':float(clearance.mean()),
        'clearance_scope':'additional clearance beyond the already swept rig',
        'coverage_1m_cells':len(coverage), 'texture_status':'pending_native_scout',
        'depth_parallax_status':'pending_native_scout', 'native_validation_status':'pending',
        'collision_check_max_step_m':grid.resolution/4.0,
        'motion':'forward continuous steering; no pivots, reverse, or stationary padding',
    }
    smoothness = (0.5*metrics['preferred_radius_fraction'] + 0.25*(1 - metrics['yaw_accel_max_deg_s2']/config['max_yaw_accel_deg_s2'])
                  + 0.25*(1 - metrics['accel_max_mps2']/config['max_accel_mps2']))
    exploration = min(1.0, len(coverage)/max(1.0, distance*1.2))
    components = {'smoothness':float(np.clip(smoothness,0,1)), 'exploration':float(exploration),
                  'texture':None, 'depth_parallax':None, 'clearance':float(np.clip(clearance.mean()/0.7,0,1))}
    score = (0.30*components['smoothness'] + 0.25*components['exploration'] + 0.10*components['clearance'])/0.65
    return metrics,components,float(score),floor,coverage


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def motion_metrics(samples, fps):
    """Measure exported poses after native floor projection, in SI units."""
    fps = float(fps)
    if not math.isfinite(fps) or fps <= 0 or len(samples) < 2:
        raise ValueError('Motion metrics require >=2 samples and positive FPS')
    xyz = np.array([ [sample['pose']['location'][axis]/100.0 for axis in 'xyz'] for sample in samples ])
    yaw = np.unwrap(np.radians([ sample['pose']['rotation']['yaw'] for sample in samples ]))
    if not np.isfinite(xyz).all() or not np.isfinite(yaw).all():
        raise ValueError('Nonfinite route pose')
    velocity = np.diff(xyz, axis=0)*fps
    speed = np.linalg.norm(velocity, axis=1)
    planar_speed = np.linalg.norm(velocity[:,:2], axis=1)
    yaw_rate = np.diff(yaw)*fps
    acceleration = np.linalg.norm(np.diff(velocity, axis=0)*fps, axis=1)
    yaw_acceleration = np.diff(yaw_rate)*fps
    radius = np.divide(planar_speed, np.abs(yaw_rate), out=np.full_like(planar_speed, np.inf), where=np.abs(yaw_rate) > 1.e-8)
    finite_radius = radius[np.isfinite(radius)]
    direction = (yaw[1:] + yaw[:-1])/2.0
    forward = velocity[:,0]*np.cos(direction) + velocity[:,1]*np.sin(direction)
    return {'distance_m':float(speed.sum()/fps), 'planar_distance_m':float(planar_speed.sum()/fps),
            'min_speed_mps':float(speed.min()), 'max_speed_mps':float(speed.max()),
            'mean_speed_mps':float(speed.mean()), 'min_planar_speed_mps':float(planar_speed.min()),
            'max_planar_speed_mps':float(planar_speed.max()),
            'max_yaw_rate_deg_s':float(np.degrees(np.abs(yaw_rate).max())),
            'max_yaw_accel_deg_s2':float(np.degrees(np.abs(yaw_acceleration).max())) if len(yaw_acceleration) else 0.0,
            'max_accel_mps2':float(acceleration.max()) if len(acceleration) else 0.0,
            'min_turn_radius_m':float(finite_radius.min()) if len(finite_radius) else None,
            'stationary_samples':int(np.count_nonzero(planar_speed < 1.e-6)),
            'reverse_samples':int(np.count_nonzero(forward <= 0)),
            'sample_count':len(samples), 'sample_span_seconds':(len(samples) - 1)/fps}


def fit_supported_height(samples, native_centres_cm, config):
    """Fit a smooth nominal floor-relative camera height to measured support.

    Only Z is fitted. The caller must independently recheck support and sweep
    the fitted calibrated rig centers/segments before accepting this profile.
    """
    config = _configuration(config)
    native = np.asarray(native_centres_cm, dtype=float)
    requested = np.asarray([ [sample['pose']['location'][axis] for axis in 'xyz'] for sample in samples ], dtype=float)
    if native.shape != requested.shape or native.ndim != 2 or native.shape[1] != 3 or not np.isfinite(native).all():
        raise ValueError('Native support centers must be finite [samples,3] centimetres')
    if not np.allclose(native[:,:2], requested[:,:2], rtol=0, atol=1.e-6):
        raise ValueError('Native support probes changed route XY')
    failures = []
    for seconds in (0.8,1.6,3.2):
        xyz = requested.copy()
        xyz[:,2] = gaussian_filter1d(native[:,2], sigma=seconds*config['fps'], mode='nearest')
        offset_m = (xyz[:,2] - native[:,2])/100.0
        maximum_deviation = float(np.max(np.abs(offset_m)))
        if maximum_deviation > 0.2 + 1.e-10:
            failures.append(f'sigma {seconds}s exceeds 0.20m support tolerance ({maximum_deviation:.6f}m)')
            continue
        fitted = [
            dict(sample, pose=dict(sample['pose'], location=dict(zip('xyz', map(float,point)))))
            for sample,point in zip(samples,xyz)
        ]
        metrics = motion_metrics(fitted, config['fps'])
        exceeded = [
            field for field,key in (('max_speed_mps','speed_mps'), ('max_yaw_rate_deg_s','max_yaw_rate_deg_s'),
                                    ('max_yaw_accel_deg_s2','max_yaw_accel_deg_s2'), ('max_accel_mps2','max_accel_mps2'))
            if metrics[field] > config[key] + 1.e-3
        ]
        if metrics['min_planar_speed_mps'] < config['min_speed_mps'] - 1.e-3:
            exceeded.append('min_speed_mps')
        if metrics['min_turn_radius_m'] is not None and metrics['min_turn_radius_m'] < config['min_turn_radius_m'] - 1.e-3:
            exceeded.append('min_turn_radius_m')
        if metrics['stationary_samples'] or metrics['reverse_samples']:
            exceeded.append('continuous_forward_motion')
        if exceeded:
            failures.append(f'sigma {seconds}s exceeds ' + ', '.join(exceeded))
            continue
        evidence = {'method':'gaussian_native_support_height', 'sigma_seconds':seconds,
                    'sigma_samples':seconds*config['fps'], 'max_support_deviation_m':maximum_deviation,
                    'support_tolerance_m':0.2, 'nominal_camera_height_m':config['camera_height_m'],
                    'camera_height_min_m':float(config['camera_height_m'] + offset_m.min()),
                    'camera_height_max_m':float(config['camera_height_m'] + offset_m.max()),
                    'native_support_samples':len(native), 'motion_metrics':metrics,
                    'native_sweeps_required':True,
                    'scope':'Smooth nominal height within measured support tolerance; native support and rig sweeps remain required'}
        return xyz,evidence
    raise ValueError('No supported smooth height profile satisfies motion limits: ' + '; '.join(failures))


def propose_routes(map_folder, config, progress=None):
    """Return all valid candidates ranked for geometric quality and diversity.

    Texture/depth remain pending until a native scout renders the trajectories.
    Native floor projection and rig validation must precede route approval.
    """
    config = _configuration(config)
    folder = Path(map_folder)
    if folder.is_file():
        folder = folder.parent
    network = None
    if (folder/'network.npz').is_file() and all(config.get(k) is None for k in ('layer','layer_id','layer_index')):
        from route_studio.regions import Network
        network = Network(folder,config)
    elif config.get('region_id') is not None:
        raise ValueError('Region selection requires a connected survey without a layer constraint')
    else:
        grid = _Grid(map_folder, config)
    rng = np.random.default_rng(config['seed'])
    routes = []
    rejections = []
    for candidate in range(config['candidates']):
        try:
            if network:
                region = network.choose(rng)
                grid = _Grid.from_region(network,region)
            points,distances,start,heading,speed = _guide(grid, config, rng, candidate)
            motion = config
            if network:
                # Preserve headroom for vertical velocity and acceleration on
                # inclines. The original 3D limits are checked after fitting.
                relief = np.ptp(grid.floor(points))
                speed = min(speed,max(config['min_speed_mps'],config['speed_mps']*(.72 if relief>.5 else .97)))
                motion = dict(config,max_accel_mps2=config['max_accel_mps2']*.75)
            states = _follow(grid, points, distances, start, heading, speed, motion)
            metrics,components,score,floors,coverage = _metrics(grid, states, config)
            _,clearances = grid.lookup(states[:,:2])
            samples = [
                {'index':i, 'timestamp_ns':round(i*1.e9/config['fps']), 'motion':'forward', 'clearance_m':float(clearances[i]),
                 'pose':{'location':{'x':float(state[0]*100), 'y':float(state[1]*100),
                                     'z':float((floors[i] + config['camera_height_m'])*100)},
                         'rotation':{'pitch':0.0, 'yaw':float(math.degrees(state[2])), 'roll':0.0}}}
                for i,state in enumerate(states)
            ]
            if network:
                native = np.column_stack((states[:,:2],floors+config['camera_height_m']))*100
                fitted,profile = fit_supported_height(samples,native,config)
                for sample,point in zip(samples,fitted):
                    sample['pose']['location']['z'] = float(point[2])
                metrics.update(profile['motion_metrics'])
                metrics.update(region_id=region['id'],height_range_m=float(np.ptp(fitted[:,2])/100),
                               region_reference_count=region['references'],
                               elevation_change_m=float((fitted[-1,2]-fitted[0,2])/100))
                # Favor regions containing a previously reviewed interior view.
                # Unseen surfaces remain eligible for exploration.
                if not region['references']:
                    score *= .8
                coverage = { (region['id'],*cell) for cell in coverage }
            manifest = grid.manifest
            route = {'contract':'spear.component_route.v1',
                     'environment':manifest.get('environment', manifest.get('env', manifest.get('map_id', manifest.get('map', 'unknown')))),
                     'map_path':manifest.get('map_path'), 'map_sha256':manifest.get('map_sha256'),
                     'seed':config['seed'] + candidate, 'duration_seconds':config['duration_seconds'],
                     'fps':config['fps'], 'speed_mps':config['speed_mps'],
                     'camera_height_m':config['camera_height_m'], 'samples':samples, 'preview_paths':[],
                     'motion_summary':{'distance_m':metrics['distance_m'], 'turn_samples':0,
                                       'speed_mps_is_nominal_maximum':True, 'continuous_forward_motion':True},
                     'validation':{'backend':'route_studio_measured_grid', 'native_validation_status':'pending',
                                   'content_samples_passed':0, 'human_reviewed':False,
                                   'map_layer':grid.layer_id, 'grid_resolution_m':grid.resolution,
                                   'collision_step_max_m':grid.resolution/4.0,
                                   'unknown_is_blocked':True, 'additional_obstacle_inflation_m':0.0,
                                   'clearance_scope':'additional clearance beyond the already swept rig'},
                     'planner_config':config}
            if network:
                route['validation'].update(region_id=region['id'],network_sha256=network.digest)
                route['motion_summary']['distance_m']=metrics['distance_m']
            route['sha256'] = hashlib.sha256(_canonical(route).encode()).hexdigest()
            routes.append({'route':route, 'metrics':metrics, 'score':score, 'score_components':components,
                           'candidate_index':candidate, '_coverage':coverage})
            outcome = {'candidate_index':candidate, 'accepted':True, 'score':score, 'metrics':metrics}
        except ValueError as error:
            rejection = {'candidate_index':candidate, 'reason':str(error)}
            rejections.append(rejection)
            outcome = dict(rejection, accepted=False)
        if progress is not None:
            progress(dict(outcome, attempted=candidate + 1, candidates=config['candidates'], accepted_count=len(routes)))
    # Greedy overlap penalty promotes different alternatives in the first five;
    # retain every valid route so native qualification can replace a rejection.
    ranked = []
    covered = set()
    used_regions = set()
    while routes:
        for entry in routes:
            novelty = len(entry['_coverage'] - covered)/max(1,len(entry['_coverage']))
            entry['_rank_score'] = entry['score']*(0.85 + 0.15*novelty)
            if network and entry['metrics']['region_id'] in used_regions:
                entry['_rank_score'] *= .8
            entry['score_components']['diversity'] = novelty
        selected = max(routes, key=lambda entry:(entry['_rank_score'], -entry['candidate_index']))
        routes.remove(selected)
        if network:
            used_regions.add(selected['metrics']['region_id'])
        covered.update(selected.pop('_coverage'))
        selected['score'] = float(selected.pop('_rank_score'))
        ranked.append(selected)
    return {'routes':ranked, 'rejections':rejections, 'attempted':config['candidates'], 'config':config}
