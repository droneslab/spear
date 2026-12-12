# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Bounded geometric/appearance content prescreen; final visual review is required."""

import hashlib
import json

import cv2
import numpy as np


CONTRACT = 'spear.scene_content_prescreen.v1'


def default_content_policy():
    return {
        'analysis_max_width':160, 'analysis_max_height':100,
        'plane_sample_limit':768, 'plane_trials':48, 'maximum_planes':5,
        'random_seed':20261209, 'maximum_depth_m':100.0,
        'minimum_valid_depth_fraction':0.6,
        'plane_absolute_tolerance_m':0.025, 'plane_relative_tolerance':0.0125,
        'minimum_plane_fraction':0.06, 'dominant_plane_fraction':0.72,
        'structural_explanation_fraction':0.93,
        'minimum_depth_relief_m':0.20,
        'minimum_bounded_foreground_fraction':0.08,
        'minimum_nonplanar_fraction':0.15,
        'minimum_geometry_texture_coverage':0.15,
        'minimum_geometry_edge_fraction':0.012,
        'texture_log_edge_threshold':0.10,
        'texture_tile_edge_fraction':0.04,
        'rgb_only_minimum_texture_coverage':0.42,
        'rgb_only_minimum_edge_fraction':0.04,
        'rgb_only_minimum_bounded_regions':2,
        'rgb_only_minimum_bounded_texture_fraction':0.05,
        'rgb_only_maximum_grid_periodicity':0.70,
        'rgb_only_maximum_edge_anisotropy':0.90,
        'planar_visual_minimum_edge_fraction':0.06,
        'planar_visual_minimum_tile_coverage':0.20,
        'planar_visual_maximum_tile_coverage':0.98,
        'planar_visual_minimum_bounded_texture_fraction':0.12,
        'planar_visual_minimum_bounded_regions':3,
    }


def _policy(value):
    result = default_content_policy()
    if value is not None:
        if not isinstance(value,dict) or set(value) - set(result):
            raise ValueError('Unknown scene-content policy fields')
        result.update(value)
    for name,number in result.items():
        if type(number) not in (int,float) or not np.isfinite(number) or number < 0:
            raise ValueError('Scene-content policy values must be finite nonnegative numbers')
        if name.endswith('fraction') or name.endswith('coverage') or name.endswith('periodicity'):
            if number > 1:
                raise ValueError('Scene-content fractions must be within0..1')
    for name in ('analysis_max_width','analysis_max_height','plane_sample_limit','plane_trials','maximum_planes','random_seed','rgb_only_minimum_bounded_regions','planar_visual_minimum_bounded_regions'):
        if type(result[name]) is not int:
            raise ValueError('Scene-content count fields must be integers')
    if (not 16 <= result['analysis_max_width'] <= 320 or not 16 <= result['analysis_max_height'] <= 200
            or not 64 <= result['plane_sample_limit'] <= 2048 or not 8 <= result['plane_trials'] <= 128
            or not 1 <= result['maximum_planes'] <= 6 or result['maximum_depth_m'] <= 0):
        raise ValueError('Scene-content analysis budget is outside its supported bounds')
    return result


def _result(passed, reason, metrics, policy):
    encoded = json.dumps(policy,sort_keys=True,separators=(',', ':'),allow_nan=False).encode()
    return {'contract':CONTRACT,'passed':bool(passed),'reason':reason,'metrics':metrics,
            'policy':policy,'policy_sha256':hashlib.sha256(encoded).hexdigest(),
            'scope':'Conservative content prescreen, not semantic or physical certification; final stereo visual review remains required.',
            'analysis_normalization':'Relative/log-luminance normalization is analysis only; no RAW pixels or display exposures are changed.'}


def _correlation(first, second):
    a = first.astype(np.float32) - float(np.mean(first))
    b = second.astype(np.float32) - float(np.mean(second))
    denominator = float(np.sqrt(np.sum(a*a)*np.sum(b*b)))
    if denominator > 1.0e-10:
        return float(np.sum(a*b)/denominator)
    else:
        return 0.0


def _components(mask, maximum_fraction=0.5, allow_thin_border=False):
    opened = cv2.morphologyEx(mask.astype(np.uint8),cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    count,labels,stats,unused = cv2.connectedComponentsWithStats(opened,connectivity=8)
    height,width = mask.shape
    pixels = height*width
    selected = np.zeros_like(mask,dtype=bool)
    regions = 0
    for index in range(1,count):
        x,y,w,h,area = stats[index]
        borders = int(x <= 1) + int(y <= 1) + int(x + w >= width - 1) + int(y + h >= height - 1)
        thin = allow_thin_border and borders == 2 and ((w <= 0.15*width and h >= 0.6*height) or (h <= 0.15*height and w >= 0.6*width))
        if 0.004*pixels <= area <= maximum_fraction*pixels and (borders <= 1 or thin):
            selected[labels == index] = True
            regions += 1
    return float(np.mean(selected)),regions


def _appearance(rgb, policy):
    luminance = np.maximum(rgb[:,:,0]*0.2126 + rgb[:,:,1]*0.7152 + rgb[:,:,2]*0.0722,0)
    scale = float(np.percentile(luminance,99))
    if scale <= 1.0e-12:
        return {'has_signal':False,'edge_fraction':0.0,'texture_tile_coverage':0.0,
                'bounded_edge_regions':0,'periodicity_x':0.0,'periodicity_y':0.0,
                'edge_anisotropy':0.0,'bounded_texture_fraction':0.0}
    log_luminance = cv2.GaussianBlur(np.log(np.maximum(luminance/scale,0.001)),(5,5),0.8)
    detail = log_luminance - cv2.blur(log_luminance,(31,31))
    dx = cv2.Sobel(detail,cv2.CV_32F,1,0,ksize=3)/8.0
    dy = cv2.Sobel(detail,cv2.CV_32F,0,1,ksize=3)/8.0
    strength = np.sqrt(dx*dx + dy*dy)
    edges = strength > policy['texture_log_edge_threshold']
    edges[:2] = False
    edges[-2:] = False
    edges[:,:2] = False
    edges[:,-2:] = False
    tiles = [ edges[y0:y1,x0:x1] for y0,y1 in zip(np.linspace(0,edges.shape[0],7,dtype=int)[:-1],np.linspace(0,edges.shape[0],7,dtype=int)[1:])
              for x0,x1 in zip(np.linspace(0,edges.shape[1],9,dtype=int)[:-1],np.linspace(0,edges.shape[1],9,dtype=int)[1:]) ]
    coverage = float(np.mean([ float(tile.mean()) >= policy['texture_tile_edge_fraction'] for tile in tiles ]))
    contours,unused = cv2.findContours(edges.astype(np.uint8),cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    bounded = 0
    height,width = edges.shape
    for contour in contours:
        x,y,w,h = cv2.boundingRect(contour)
        area = cv2.contourArea(contour)
        if (0.001*height*width <= area <= 0.45*height*width
                and x > 3 and y > 3 and x + w < width - 3 and y + h < height - 3):
            bounded += 1
    connected_texture = cv2.dilate(edges.astype(np.uint8),np.ones((5,5),np.uint8))
    bounded_texture,unused_regions = _components(connected_texture,maximum_fraction=0.85)
    x_values = [ _correlation(edges[:,lag:],edges[:,:-lag]) for lag in range(4,min(33,width//3)) ]
    y_values = [ _correlation(edges[lag:,:],edges[:-lag,:]) for lag in range(4,min(33,height//3)) ]
    tensor = np.array([[np.mean(dx*dx),np.mean(dx*dy)],[np.mean(dx*dy),np.mean(dy*dy)]])
    eigenvalues = np.linalg.eigvalsh(tensor)
    anisotropy = float((eigenvalues[-1] - eigenvalues[0])/max(float(eigenvalues.sum()),1.0e-12))
    return {'has_signal':True,'edge_fraction':float(edges.mean()),'texture_tile_coverage':coverage,
            'bounded_edge_regions':bounded,'periodicity_x':max(x_values,default=0.0),
            'periodicity_y':max(y_values,default=0.0),'edge_anisotropy':anisotropy,
            'bounded_texture_fraction':bounded_texture,
            'analysis_luminance_p99':scale}


def _rays(shape, original_shape, intrinsics, distortion):
    height,width = shape
    original_height,original_width = original_shape
    yy,xx = np.mgrid[:height,:width]
    u = (xx.ravel() + 0.5)*original_width/width - 0.5
    v = (yy.ravel() + 0.5)*original_height/height - 0.5
    if intrinsics is None:
        if distortion is not None:
            raise ValueError('Distortion requires matching intrinsics')
        return np.column_stack(((u - original_width/2.0)/original_width,(v - original_height/2.0)/original_width,np.ones(u.size))),False
    if isinstance(intrinsics,dict):
        matrix = intrinsics.get('K',intrinsics.get('camera_matrix'))
        if matrix is None:
            matrix = [[intrinsics['fx'],0,intrinsics['cx']],[0,intrinsics['fy'],intrinsics['cy']],[0,0,1]]
    else:
        matrix = intrinsics
    matrix = np.asarray(matrix,dtype=np.float64)
    if (matrix.shape != (3,3) or not np.isfinite(matrix).all() or matrix[0,0] <= 0 or matrix[1,1] <= 0
            or not np.allclose(matrix[2],[0,0,1])):
        raise ValueError('Intrinsics must be a finite camera matrix in the input pixel coordinates')
    if distortion is None:
        points = np.column_stack((u,v,np.ones(u.size))) @ np.linalg.inv(matrix).T
        return points,True
    if isinstance(distortion,dict):
        coefficients = distortion.get('coefficients')
        if coefficients is None:
            coefficients = [ distortion.get(name,0.0) for name in ('k1','k2','p1','p2','k3') ]
    else:
        coefficients = distortion
    coefficients = np.asarray(coefficients,dtype=np.float64).ravel()
    if coefficients.size not in (4,5,8,12,14) or not np.isfinite(coefficients).all():
        raise ValueError('Distortion must contain finite OpenCV coefficients')
    coordinates = cv2.undistortPoints(np.column_stack((u,v)).reshape(-1,1,2),matrix,coefficients).reshape(-1,2)
    return np.column_stack((coordinates,np.ones(u.size))),True


def _fit_plane(points, depth, tolerance, rng, trials):
    if len(depth) < 12:
        return None
    picks = rng.integers(0,len(depth),size=(trials,3))
    matrices = points[picks]
    good = np.abs(np.linalg.det(matrices)) > 1.0e-9
    if not good.any():
        return None
    models = np.linalg.solve(matrices[good],(1.0/depth[picks[good]])[:,:,np.newaxis])[:,:,0]
    inverse = np.einsum('ij,kj->ik',points,models,optimize=False)
    predicted = np.divide(1.0,inverse,out=np.full_like(inverse,np.inf),where=inverse > 1.0e-9)
    masks = np.abs(predicted - depth[:,np.newaxis]) <= tolerance[:,np.newaxis]
    best = int(np.argmax(masks.sum(axis=0)))
    inliers = masks[:,best]
    if int(inliers.sum()) < 12:
        return None
    refined,unused,rank,unused_values = np.linalg.lstsq(points[inliers],1.0/depth[inliers],rcond=None)
    if rank < 3 or not np.isfinite(refined).all():
        return None
    return refined


def _geometry(depth, original_shape, intrinsics, distortion, policy):
    valid = np.isfinite(depth) & (depth > 0) & (depth <= policy['maximum_depth_m'])
    fraction = float(valid.mean())
    if fraction < policy['minimum_valid_depth_fraction']:
        return {'valid_depth_fraction':fraction,'usable':False}
    points,calibrated = _rays(depth.shape,original_shape,intrinsics,distortion)
    z = depth.ravel().astype(np.float64)
    valid_flat = valid.ravel()
    candidates = np.flatnonzero(valid_flat)
    rng = np.random.default_rng(policy['random_seed'])
    if len(candidates) > policy['plane_sample_limit']:
        sample = np.sort(rng.choice(candidates,policy['plane_sample_limit'],replace=False))
    else:
        sample = candidates
    remaining = np.ones(len(sample),dtype=bool)
    explained = np.zeros(z.size,dtype=bool)
    tolerance = policy['plane_absolute_tolerance_m'] + policy['plane_relative_tolerance']*z
    planes = []
    plane_masks = []
    plane_predictions = []
    first_prediction = None
    bounded_planes = 0.0
    for unused in range(policy['maximum_planes']):
        if int(remaining.sum()) < max(12,policy['minimum_plane_fraction']*len(sample)):
            break
        model = _fit_plane(points[sample][remaining],z[sample][remaining],tolerance[sample][remaining],rng,policy['plane_trials'])
        if model is None:
            break
        inverse = points @ model
        prediction = np.divide(1.0,inverse,out=np.full_like(inverse,np.inf),where=inverse > 1.0e-9)
        inliers = valid_flat & (np.abs(prediction - z) <= tolerance)
        added = inliers & ~explained
        occupancy = float(added.sum()/valid_flat.sum())
        if occupancy < policy['minimum_plane_fraction']:
            break
        if first_prediction is None:
            first_prediction = prediction
        component_fraction,component_count = _components(added.reshape(depth.shape),maximum_fraction=0.18)
        bounded_planes += component_fraction
        normal = model/max(float(np.linalg.norm(model)),1.0e-12)
        planes.append({'fraction':occupancy,'inverse_depth_coefficients':model.tolist(),
                       'normal':normal.tolist(),'bounded_component_fraction':component_fraction,
                       'bounded_components':component_count})
        plane_masks.append(inliers)
        plane_predictions.append(prediction)
        explained |= inliers
        remaining &= ~inliers[sample]
    residual = (valid_flat & ~explained).reshape(depth.shape)
    bounded_residual,residual_components = _components(residual)
    relief = 0.0
    if first_prediction is not None:
        measurable = valid_flat & np.isfinite(first_prediction)
        if measurable.any():
            signed = first_prediction[measurable] - z[measurable]
            relief = float(np.percentile(np.abs(signed),95))
    structural = np.zeros(z.size,dtype=bool)
    for plane,mask in zip(planes,plane_masks):
        if plane['fraction'] >= 0.12 and abs(plane['normal'][2]) < 0.35:
            structural |= mask
    bounded_foreground,foreground_components = 0.0,0
    for plane,prediction in zip(planes,plane_predictions):
        if plane['fraction'] < 0.12 or abs(plane['normal'][2]) < 0.35:
            continue
        candidate = (valid_flat & ~structural & np.isfinite(prediction)
                     & (prediction - z > np.maximum(tolerance,policy['minimum_depth_relief_m']))).reshape(depth.shape)
        candidate_fraction,candidate_count = _components(candidate,allow_thin_border=True)
        if candidate_fraction > bounded_foreground:
            bounded_foreground,foreground_components = candidate_fraction,candidate_count
    return {'usable':True,'valid_depth_fraction':fraction,'calibrated_rays':calibrated,
            'plane_residual_units':'axial-depth meters','planes':planes,
            'dominant_plane_fraction':planes[0]['fraction'] if planes else 0.0,
            'structural_explanation_fraction':float((explained & valid_flat).sum()/valid_flat.sum()),
            'nonplanar_fraction':float(residual.sum()/valid_flat.sum()),
            'bounded_nonplanar_fraction':bounded_residual,'bounded_nonplanar_components':residual_components,
            'bounded_foreground_fraction':bounded_foreground,'bounded_foreground_components':foreground_components,
            'bounded_small_plane_fraction':bounded_planes,'depth_relief_q95_m':relief,
            'sampled_depth_points':len(sample)}


def content_assessment(rgb, depth_meters=None, intrinsics=None, distortion=None, policy=None):
    """Analyze supplied linear RGB and optional matched axial depth without mutation.

    RGB and depth must have the same pixel shape. Intrinsics describe that input
    shape; distortion is optional OpenCV distortion. Without intrinsics, inverse
    depth planes use normalized image coordinates and still test axial-meter
    residuals. The RGB-only path is deliberately conservative and does not prove
    object semantics. Never treat this prescreen as final visual acceptance.
    """
    configured = _policy(policy)
    metrics = {'depth_supplied':depth_meters is not None}
    try:
        source = np.asarray(rgb)
        if (source.ndim != 3 or source.shape[2] != 3 or min(source.shape[:2]) < 8
                or not np.issubdtype(source.dtype,np.number) or np.iscomplexobj(source)
                or not np.isfinite(source).all()):
            return _result(False,'invalid_rgb',metrics,configured)
        height,width = source.shape[:2]
        scale = min(1.0,configured['analysis_max_width']/width,configured['analysis_max_height']/height)
        size = (max(8,int(round(width*scale))),max(8,int(round(height*scale))))
        image = cv2.resize(source.astype(np.float32),size,interpolation=cv2.INTER_AREA)
        appearance = _appearance(image,configured)
        metrics.update({'analysis_shape':[size[1],size[0]],'appearance':appearance})
        if not appearance['has_signal']:
            return _result(False,'no_observable_rgb_content',metrics,configured)
        if depth_meters is None:
            gridlike = (appearance['periodicity_x'] >= configured['rgb_only_maximum_grid_periodicity']
                        and appearance['periodicity_y'] >= configured['rgb_only_maximum_grid_periodicity'])
            passed = (not gridlike and appearance['edge_anisotropy'] <= configured['rgb_only_maximum_edge_anisotropy']
                      and appearance['edge_fraction'] >= configured['rgb_only_minimum_edge_fraction']
                      and appearance['texture_tile_coverage'] >= configured['rgb_only_minimum_texture_coverage']
                      and appearance['bounded_edge_regions'] >= configured['rgb_only_minimum_bounded_regions']
                      and appearance['bounded_texture_fraction'] >= configured['rgb_only_minimum_bounded_texture_fraction'])
            return _result(passed,'rgb_only_content_evidence' if passed else 'rgb_only_insufficient_or_repetitive_content',metrics,configured)
        depth = np.asarray(depth_meters)
        if depth.shape != (height,width) or not np.issubdtype(depth.dtype,np.number) or np.iscomplexobj(depth):
            return _result(False,'invalid_or_unmatched_depth',metrics,configured)
        reduced = cv2.resize(depth.astype(np.float32),size,interpolation=cv2.INTER_NEAREST)
        geometry = _geometry(reduced,(height,width),intrinsics,distortion,configured)
        metrics['geometry'] = geometry
        if not geometry['usable']:
            return _result(False,'insufficient_valid_depth',metrics,configured)
        gridlike = (appearance['periodicity_x'] >= configured['rgb_only_maximum_grid_periodicity']
                    and appearance['periodicity_y'] >= configured['rgb_only_maximum_grid_periodicity'])
        bounded_visual = (not gridlike and appearance['edge_anisotropy'] <= configured['rgb_only_maximum_edge_anisotropy']
                          and appearance['edge_fraction'] >= configured['planar_visual_minimum_edge_fraction']
                          and configured['planar_visual_minimum_tile_coverage'] <= appearance['texture_tile_coverage'] <= configured['planar_visual_maximum_tile_coverage']
                          and appearance['bounded_texture_fraction'] >= configured['planar_visual_minimum_bounded_texture_fraction']
                          and appearance['bounded_edge_regions'] >= configured['planar_visual_minimum_bounded_regions'])
        if bounded_visual:
            metrics['planar_visual_override'] = True
            return _result(True,'bounded_visual_content_requires_review',metrics,configured)
        object_support = geometry['bounded_foreground_fraction']
        if (geometry['depth_relief_q95_m'] < configured['minimum_depth_relief_m']
                and object_support < configured['minimum_bounded_foreground_fraction']):
            return _result(False,'shallow_or_single_surface',metrics,configured)
        if (geometry['dominant_plane_fraction'] >= configured['dominant_plane_fraction']
                and geometry['bounded_foreground_fraction'] < configured['minimum_bounded_foreground_fraction']
                and geometry['nonplanar_fraction'] < configured['minimum_nonplanar_fraction']):
            return _result(False,'dominant_plane_without_objects',metrics,configured)
        if (geometry['structural_explanation_fraction'] >= configured['structural_explanation_fraction']
                and object_support < configured['minimum_bounded_foreground_fraction']):
            return _result(False,'empty_multiplane_structure',metrics,configured)
        strong_geometry = object_support >= configured['minimum_bounded_foreground_fraction']
        appearance_support = (appearance['edge_fraction'] >= configured['minimum_geometry_edge_fraction']
                              and appearance['texture_tile_coverage'] >= configured['minimum_geometry_texture_coverage'])
        passed = strong_geometry and appearance_support
        return _result(passed,'geometry_and_texture_content_evidence' if passed else 'insufficient_object_or_texture_evidence',metrics,configured)
    except (ValueError,TypeError,KeyError,cv2.error,np.linalg.LinAlgError) as error:
        metrics['input_error'] = str(error)
        return _result(False,'invalid_content_input',metrics,configured)
