# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Checksummed scout/capture contact sheets; this module never accepts scenes.

Human scout decisions belong in scout-review/<environment>.json. In addition
to explicit approved/rejected IDs, reviewer and auto_accept:false, bind that
decision to review_sheet_index_path and review_sheet_index_sha256 returned by
this helper. validate_scout_approval rechecks catalog, rows, previews and pages.
"""

import argparse
from collections import defaultdict, deque
import hashlib
import io
import json
import math
import os
from pathlib import Path
import tempfile

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import clid_scene_content as content
import clid_auto_discovery as discovery
from clid_scout_session import compare_depth_samples


ENVIRONMENTS = ('sewer','museum','shopping_mall_scene')
CONTRACT = 'spear.scene_review_sheets.v1'
IMAGE_RECIPE = 'rggb-shared-dn65535-gamma2.2-v1'
MANUAL_CONTENT_CONTRACT = 'spear.manual_content_override.v1'
OVERRIDABLE_CONTENT_REASONS = {
    'shallow_or_single_surface','dominant_plane_without_objects',
    'empty_multiplane_structure','insufficient_object_or_texture_evidence',
    'rgb_only_insufficient_or_repetitive_content',
}


class ReviewError(ValueError):
    pass


def _sha(payload):
    return hashlib.sha256(payload).hexdigest()


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',', ':'),allow_nan=False).encode()


def _inside(root,value):
    path = Path(value)
    if not path.is_absolute():
        path = root/path
    path = path.resolve()
    if not path.is_relative_to(root.resolve()):
        raise ReviewError(f'Review input/output escapes its allowed root: {path}')
    return path


def _read(path):
    payload = Path(path).read_bytes()
    value = json.loads(payload)
    if not isinstance(value,dict):
        raise ReviewError(f'Expected JSON object: {path}')
    return value,payload


def _write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('wb',prefix='.'+path.name+'.',dir=path.parent,delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(json.dumps(value,indent=2,allow_nan=False).encode() + b'\n')
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _save_image(path,image,format):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('wb',prefix='.'+path.name+'.',dir=path.parent,delete=False) as handle:
            temporary = Path(handle.name)
            image.save(handle,format=format,**({'quality':94} if format == 'JPEG' else {}))
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _context(root,environments):
    root = Path(root).expanduser().resolve()
    if root.is_relative_to('/mnt/share/nas'):
        raise ReviewError('Review artifacts must stay off the read-only reference NAS')
    config,config_bytes = _read(_inside(root,'pilot-config.json'))
    if environments is None or environments == 'all' or environments == ['all']:
        selected = list(ENVIRONMENTS)
    else:
        selected = [environments] if isinstance(environments,str) else list(environments)
    if not selected or len(set(selected)) != len(selected) or set(selected) - set(ENVIRONMENTS):
        raise ReviewError('Only Sewer, Museum and Shopping Mall review environments are supported')
    return root,config,_sha(config_bytes),selected


def _options(page_size,stops):
    if page_size not in (12,16) or stops not in (0,2):
        raise ReviewError('Review pages must have12/16 rows and display0/+2 stops')


def _candidate_table(catalog):
    rows = catalog.get('selected',[]) + catalog.get('reserve',[])
    if not rows:
        rows = catalog.get('candidates',[])
    result = {}
    for row in rows:
        identifier = row['id']
        if identifier in result:
            raise ReviewError('Duplicate candidate identity in the selected/reserve pool')
        result[identifier] = row
    return result


def _content_passed(row,root=None,config=None):
    assessment = row.get('content_validation')
    if not isinstance(assessment,dict):
        return False
    if assessment.get('passed') is True:
        return True
    override = row.get('manual_content_override')
    if not isinstance(override,dict) or override.get('approved') is not True or root is None or config is None:
        return False
    validate_manual_content_override(root,row)
    return True


def _current_content_policy(config,candidate):
    configured = config.get('content_policy')
    if configured is None:
        return
    if not isinstance(configured,dict):
        raise ReviewError('Current content policy must be an explicit object')
    expected = content.default_content_policy()
    expected.update(configured)
    assessment = candidate['content_validation']
    if (assessment.get('contract') != content.CONTRACT or assessment.get('policy') != expected
            or assessment.get('policy_sha256') != _sha(_canonical(expected))
            or candidate.get('scout_provenance',{}).get('content_policy_sha256') != _sha(_canonical(configured))):
        raise ReviewError('Scout content evidence belongs to another policy')


def _manual_bindings(root,config,config_sha,candidate):
    if not isinstance(config.get('content_policy'),dict):
        raise ReviewError('An explicit current content policy is mandatory for manual content evidence')
    assessment = candidate.get('content_validation',{})
    if (assessment.get('passed') is not False or assessment.get('reason') not in OVERRIDABLE_CONTENT_REASONS
            or candidate.get('known_wall_match') is not False):
        raise ReviewError('Only a conservative content failure with explicit no-known-wall match can be overridden')
    _current_content_policy(config,candidate)
    metrics = assessment.get('metrics',{})
    if (metrics.get('depth_supplied') is not True or metrics.get('input_error')
            or metrics.get('appearance',{}).get('has_signal') is not True
            or metrics.get('geometry',{}).get('usable') is not True):
        raise ReviewError('Invalid or incomplete RGB/depth evidence cannot receive a content override')
    clearance = candidate.get('clearance_evidence',{})
    if any(not isinstance(clearance.get(name),dict) or clearance[name].get('accepted') is not True
           or not isinstance(clearance[name].get('evidence'),dict) or not clearance[name]['evidence']
           for name in discovery.GATE_NAMES):
        raise ReviewError('Every physical clearance gate needs complete accepted evidence')
    if 'room_headroom' in clearance and clearance['room_headroom'].get('accepted') is not True:
        raise ReviewError('Room headroom failure cannot be overridden')
    validation = candidate.get('depth_validation',{})
    if validation.get('accepted') is not True or not isinstance(validation.get('samples'),list):
        raise ReviewError('Accepted native depth/collision evidence is mandatory')
    checked = compare_depth_samples(validation['samples'])
    if checked['accepted'] is not True or any(validation.get(name) != checked[name] for name in
            ('comparable_samples','fraction_within_tolerance','median_normalized_error','failure_kind')):
        raise ReviewError('Depth/collision evidence is invalid or internally inconsistent')
    provenance = candidate.get('scout_provenance',{})
    if (provenance.get('contract') != 'spear.clid_calibrated_scout.v1'
            or provenance.get('content_contract') != content.CONTRACT
            or provenance.get('depth_units') != 'meter'
            or provenance.get('depth_validation') != validation):
        raise ReviewError('Fresh matching calibrated scout provenance is mandatory')
    renderer = provenance.get('renderer_overrides',{})
    requested = renderer.get('requested',{})
    expected = dict(config.get('renderer_overrides',{}))
    if not expected or any(type(value) is not int for value in expected.values()):
        raise ReviewError('Explicit unchanged renderer policy is mandatory')
    if requested.get('r.Shadow.Virtual.MaxPhysicalPages') == 8192:
        expected['r.Shadow.Virtual.MaxPhysicalPages'] = 8192
    if requested != expected:
        raise ReviewError('Renderer policy differs from the current capture configuration')
    for name,value in expected.items():
        observed = renderer.get('readbacks',{}).get(name,{})
        if (observed.get('available') is not True or observed.get('readback_ok') is not True
                or observed.get('error') is not None or type(observed.get('value')) is not int
                or observed['value'] != value):
            raise ReviewError('Renderer runtime readback is missing or changed')
    preview = _inside(root,candidate['preview_path'])
    preview_payload = preview.read_bytes()
    with Image.open(io.BytesIO(preview_payload)) as image:
        image.verify()
    linear = _inside(root,provenance['linear_rgb_path'])
    linear_payload = linear.read_bytes()
    if _sha(linear_payload) != provenance.get('linear_rgb_sha256'):
        raise ReviewError('Linear scout RGB differs from its recorded checksum')
    rgb = np.load(io.BytesIO(linear_payload),allow_pickle=False)
    depth_path = _inside(root,provenance['raw_depth_path'])
    depth_payload = depth_path.read_bytes()
    depth = np.load(io.BytesIO(depth_payload),allow_pickle=False)
    if (rgb.ndim != 3 or rgb.shape[2] != 3 or depth.ndim != 2 or rgb.shape[:2] != depth.shape
            or list(depth.shape) != provenance.get('target_shape') or min(depth.shape) < 8
            or not np.issubdtype(rgb.dtype,np.floating) or not np.issubdtype(depth.dtype,np.floating)
            or not np.isfinite(rgb).all()):
        raise ReviewError('Actual RGB/depth payloads are invalid or unmatched')
    if _sha(np.asarray(depth,dtype='<f4').tobytes()) != candidate.get('dense_depth_sha256'):
        raise ReviewError('Dense depth payload differs from the candidate checksum')
    positive = depth[np.isfinite(depth) & (depth > 0)]
    minimum = float(config.get('minimum_scene_depth_m',1.0))
    maximum = float(config.get('maximum_scene_depth_m',6.5))
    declared = candidate.get('descriptor',{}).get('features',{}).get('depth_q50_m')
    fraction = float(np.mean(np.isfinite(depth) & (depth > 0) & (depth <= config['content_policy']['maximum_depth_m'])))
    if (not 1.0 <= minimum <= maximum <= 6.5 or not positive.size
            or fraction < config['content_policy']['minimum_valid_depth_fraction']
            or declared is None or not math.isfinite(float(declared))
            or not minimum <= float(declared) <= maximum
            or not math.isclose(float(np.median(positive)),float(declared),rel_tol=1e-6,abs_tol=1e-6)):
        raise ReviewError('Depth validity or unchanged scene-distance range failed')
    # Large FP16 arrays can overflow NumPy's percentile virtual-index math;
    # widen before both channel reduction and percentile evaluation.
    with np.errstate(over='ignore',invalid='ignore'):
        signal = np.maximum(np.asarray(rgb,dtype=np.float32),0).mean(axis=2,dtype=np.float64)
    if not np.isfinite(signal).all():
        raise ReviewError('Computed scout RGB signal is nonfinite')
    signal_q99 = float(np.percentile(signal,99))
    if not math.isfinite(signal_q99) or signal_q99 <= 1e-12:
        raise ReviewError('Blank/invalid RGB cannot receive a content override')
    for sample in validation['samples']:
        pixel = sample.get('pixel_xy')
        if not isinstance(pixel,list) or len(pixel) != 2:
            raise ReviewError('Depth evidence omits its native pixel coordinates')
        x,y = (int(value) for value in pixel)
        if not 0 <= x < depth.shape[1] or not 0 <= y < depth.shape[0]:
            raise ReviewError('Depth sample pixel is outside the actual payload')
        if not math.isclose(float(depth[y,x]),float(sample['rendered_depth_m']),rel_tol=1e-6,abs_tol=1e-6):
            raise ReviewError('Depth validation does not describe this actual depth image')
    physical = {name:candidate[name] for name in ('clearance_evidence','depth_validation','descriptor','known_wall_match')}
    return {'candidate_id':candidate['id'],'config_sha256':config_sha,
            'preview_sha256':_sha(preview_payload),'linear_rgb_sha256':_sha(linear_payload),
            'raw_depth_sha256':_sha(depth_payload),'candidate_pose_sha256':_sha(_canonical(candidate['pose'])),
            'content_validation_sha256':_sha(_canonical(assessment)),
            'scout_provenance_sha256':_sha(_canonical(provenance)),
            'renderer_overrides_sha256':_sha(_canonical(renderer)),
            'physical_evidence_sha256':_sha(_canonical(physical))}


def manual_content_bindings(root,candidate):
    """Return current evidence hashes after hard checks; never approve or write."""
    try:
        root,config,config_sha,unused = _context(root,[candidate['environment_id']])
        return _manual_bindings(root,config,config_sha,candidate)
    except ReviewError:
        raise
    except (KeyError,TypeError,ValueError,OSError,IndexError) as error:
        raise ReviewError('Manual content evidence is incomplete or invalid') from error


def validate_manual_content_override(root,candidate):
    bindings = manual_content_bindings(root,candidate)
    root = Path(root).expanduser().resolve()
    override = candidate.get('manual_content_override')
    if (not isinstance(override,dict) or override.get('contract') != MANUAL_CONTENT_CONTRACT
            or override.get('approved') is not True or override.get('scope') != 'content_only'
            or not isinstance(override.get('reviewer'),str) or not override['reviewer'].strip()
            or not isinstance(override.get('reason'),str) or not override['reason'].strip()
            or any(override.get(name) != value for name,value in bindings.items())):
        raise ReviewError('Manual content override is incomplete, forged or bound to changed inputs')
    value = override.get('review_evidence_path')
    if not isinstance(value,(str,Path)):
        raise ReviewError('Manual override must name its independent evidence file')
    path = _inside(root,value)
    if path.is_relative_to(_inside(root,'scout-review')):
        raise ReviewError('Content override evidence must be independent of final scout capture approval')
    evidence,payload = _read(path)
    if (_sha(payload) != override.get('review_evidence_sha256')
            or evidence.get('contract') != MANUAL_CONTENT_CONTRACT
            or evidence.get('scope') != 'content_only' or evidence.get('verdict') != 'clear_object_content'
            or evidence.get('ambiguous') is not False or evidence.get('reviewer') != override['reviewer']
            or evidence.get('reason') != override['reason']
            or any(evidence.get(name) != value for name,value in bindings.items())
            or 'approved_candidate_ids' in evidence or 'rejected_candidate_ids' in evidence):
        raise ReviewError('Independent manual evidence is ambiguous, incomplete or stale')
    subjects = evidence.get('visible_objects')
    generic = {'object','objects','content','geometry','texture','wall','blank wall','plain wall','surface','unknown','unclear','empty room'}
    if (not isinstance(subjects,list) or not subjects or any(not isinstance(item,str) or not item.strip()
            or item.strip().lower() in generic or item.strip().lower().startswith(('maybe ','unknown ','unclear ')) for item in subjects)):
        raise ReviewError('Manual content evidence must name clear concrete visible subjects')
    value = evidence.get('review_page_path')
    if not isinstance(value,(str,Path)):
        raise ReviewError('Independent evidence must name its actual-image review page')
    page = _inside(root,value)
    page_payload = page.read_bytes()
    if _sha(page_payload) != evidence.get('review_page_sha256'):
        raise ReviewError('The independent actual-image review page changed')
    with Image.open(io.BytesIO(page_payload)) as image:
        image.verify()
    return {'valid':True,'scope':'content_only','reviewer':override['reviewer'],
            'visible_objects':list(subjects),'bindings':bindings,'evidence_sha256':_sha(payload),
            'original_content_passed':False,'final_scout_capture_approval_required':True}


def _review_pool(catalog,limit,root=None,config=None):
    table = _candidate_table(catalog)
    selected_ids = {row['id'] for row in catalog.get('selected',[])}
    priority = [row for row in table.values() if row['id'] in selected_ids and _content_passed(row,root,config)]
    others = [row for row in table.values() if row['id'] not in selected_ids and _content_passed(row,root,config)]
    used_ids,used_locations = set(),set()
    result = []
    def add(row,role):
        if len(result) >= limit or row['id'] in used_ids:
            return
        used_ids.add(row['id'])
        used_locations.add(row.get('location_id',row['id']))
        result.append((row,role))
    for row in priority:
        add(row,'selected')
    # Review distinct locations across regions before using alternate headings
    # at an already represented location. This is presentation, not admission.
    regions = defaultdict(deque)
    for row in others:
        regions[str(row.get('region_id',''))].append(row)
    while any(regions.values()) and len(result) < limit:
        for region in sorted(regions):
            queue = regions[region]
            while queue and queue[0].get('location_id',queue[0]['id']) in used_locations:
                queue.popleft()
            if queue:
                add(queue.popleft(),'reserve_new_location')
    for row in others:
        add(row,'reserve_alternate_view')
    return result


def _xyz(pose):
    value = pose.get('location',{})
    return [float(value[axis])/100.0 for axis in 'xyz'] if all(axis in value for axis in 'xyz') else None


def _scout_thumbnail(root,payload,stops):
    source_sha = _sha(payload)
    cache = _inside(root,f'review-sheets/.thumbs/scout-{source_sha}-s{stops}-v1.png')
    if not cache.exists():
        image = Image.open(io.BytesIO(payload)).convert('RGB')
        if stops:
            # Existing scout JPEGs already contain independently labeled E/G.
            # This inverse-gamma expansion is approximate display-only gain.
            encoded = np.asarray(image,dtype=np.float32)/255.0
            shown = np.power(np.clip(np.power(encoded,2.2)*2.0**stops,0,1),1.0/2.2)
            image = Image.fromarray(np.round(shown*255).astype(np.uint8))
        image.thumbnail((500,338),Image.Resampling.LANCZOS)
        _save_image(cache,image,'PNG')
    return cache


def choose_pair(record):
    """Choose one jointly usable declared P50 stereo bracket from saved stats."""
    statistics = record.get('sweep_quality',{}).get('code_statistics',{})
    pairs = {}
    for capture in record.get('captures',[]):
        if capture.get('power_percent') != 50:
            continue
        coordinate = (int(capture['exposure_us']),float(capture.get('gain_db',record['schedule']['gain_db'])))
        eyes = pairs.setdefault(coordinate,{})
        if capture.get('eye') not in ('left','right') or capture['eye'] in eyes:
            raise ReviewError('Duplicate or invalid eye in P50 stereo coordinates')
        eyes[capture['eye']] = capture
    ranked = []
    for (exposure,gain),eyes in pairs.items():
        if set(eyes) != {'left','right'}:
            continue
        stats = [statistics.get(eyes[eye]['path']) for eye in ('left','right')]
        if all(isinstance(item,dict) for item in stats):
            try:
                clip = max(float(item['uint16_ceiling_fraction']) for item in stats)
                median = min(float(item['p50_code']) for item in stats)
                contrast = min(float(item['p99_code']) - float(item['p01_code']) for item in stats)
            except (KeyError,TypeError,ValueError):
                raise ReviewError('Malformed stored bracket statistics')
            if not all(math.isfinite(value) for value in (clip,median,contrast)) or not 0 <= clip <= 1 or min(median,contrast) < 0:
                raise ReviewError('Invalid stored bracket statistics')
            useful = clip <= 0.01 and median >= 64 and contrast >= 128
            score = 50*clip + abs(math.log2((median + 1)/3000.0))
            ranked.append((0 if useful else 1,score,exposure,gain,eyes))
        else:
            ranked.append((2,abs(exposure - 4000)/4000.0 + abs(gain - 12)/12.0,exposure,gain,eyes))
    if not ranked:
        raise ReviewError('No complete declared P50 stereo pair')
    tier,unused,exposure,gain,eyes = min(ranked,key=lambda row:row[:4])
    return {'power_percent':50,'exposure_us':exposure,'gain_db':gain,
            'display_fallback':tier != 0,'selection_is_not_acceptance':True},eyes


def _raw_thumbnail(root,directory,record,capture,stops):
    path = _inside(directory,capture['path'])
    payload = path.read_bytes()
    digest = _sha(payload)
    if digest != capture.get('sha256'):
        raise ReviewError(f'Actual RAW checksum differs: {path}')
    raw = np.load(io.BytesIO(payload),allow_pickle=False)
    schedule = record['schedule']
    if raw.dtype != np.dtype('<u2') or raw.shape != (schedule['height'],schedule['width']):
        raise ReviewError('Actual RAW shape/dtype differs from the scene schedule')
    cache = _inside(root,f'review-sheets/.thumbs/capture-{digest}-s{stops}-{IMAGE_RECIPE}.png')
    if not cache.exists():
        rgb = cv2.cvtColor(raw,cv2.COLOR_BayerRGGB2RGB)
        display = np.power(np.clip(rgb.astype(np.float32)/65535.0*2.0**stops,0,1),1.0/2.2)
        image = Image.fromarray(np.round(display*255).astype(np.uint8))
        image.thumbnail((320,200),Image.Resampling.LANCZOS)
        _save_image(cache,image,'PNG')
    stats = {'median_dn':float(np.median(raw)),'p99_dn':float(np.percentile(raw,99)),
             'quantizer_clip_fraction':float(np.mean(raw == 65535))}
    return {'path':str(path),'sha256':digest,'thumbnail':str(cache),
            'thumbnail_sha256':_sha(cache.read_bytes()),'actual_raw_statistics':stats}


def _label(value,percent=False):
    if value is None:
        return 'n/a'
    return f'{100*float(value):.1f}%' if percent else f'{float(value):.2f}'


def _pages(root,output,rows,kind,page_size,stops):
    columns = 3 if page_size == 12 else 4
    width,height = (520,465) if kind == 'scout' else (660,300)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',14)
    small = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',12)
    pages = []
    for number,begin in enumerate(range(0,len(rows),page_size),1):
        subset = rows[begin:begin + page_size]
        signature = _sha(_canonical({'rows':subset,'kind':kind,'size':page_size,'stops':stops,'recipe':IMAGE_RECIPE}))
        path = _inside(root,output/f'{kind}-page{number:03d}.jpg')
        sidecar = path.with_suffix('.json')
        existing = _read(sidecar)[0] if sidecar.exists() else {}
        if (not path.exists() or existing.get('input_signature') != signature
                or existing.get('sha256') != _sha(path.read_bytes())):
            canvas = Image.new('RGB',(columns*width,90 + height*math.ceil(len(subset)/columns)),'#111923')
            draw = ImageDraw.Draw(canvas)
            draw.text((10,8),f'{kind.title()} content review | rows{begin+1}–{begin+len(subset)} | display{stops:+d}stops | no automatic acceptance',font=font,fill='#edf2f5')
            line = ('Scout JPEG exposure/gain are independently selected and labeled; +2stops is approximate display gain.' if kind == 'scout'
                    else 'Actual P50 stereo RAW; shared DN/65535, gamma1/2.2; selected capture E/G labeled; no per-image normalization.')
            draw.text((10,32),line,font=small,fill='#adbfcb')
            draw.text((10,54),'Depth is a scene-distance proxy; world XYZ are meters. Human decisions must bind this exact sheet/index.',font=small,fill='#adbfcb')
            for offset,row in enumerate(subset):
                x,y=offset%columns*width,90 + offset//columns*height
                label = row['candidate_id'] if kind == 'scout' else row['scene_id']
                draw.text((x+5,y),f'[{begin+offset+1:03d}] {row["environment_id"]} / {label}',font=small,fill='#edf2f5')
                if kind == 'scout':
                    image = Image.open(row['thumbnail']).convert('RGB')
                    canvas.paste(image,(x+5,y+22))
                    c=row['preview_coordinate'];position=row['world_xyz_m'];p='n/a' if position is None else ','.join(f'{v:.1f}' for v in position)
                    draw.text((x+5,y+367),f'XYZ[m]({p}) | depthq50 {_label(row["depth_q50_m"])}m | {row["pool_role"]}',font=small,fill='#edf2f5')
                    draw.text((x+5,y+388),f'SCOUT P50 E{c.get("exposure_us","label-in-preview")}us G{c.get("gain_db","label-in-preview")}dB | display{stops:+d}',font=small,fill='#adbfcb')
                    m=row['content_metrics'];g=m.get('geometry',{});a=m.get('appearance',{})
                    draw.text((x+5,y+409),f'plane {_label(g.get("dominant_plane_fraction"),True)} | object {_label(g.get("bounded_foreground_fraction"),True)} | edge {_label(a.get("edge_fraction"),True)}',font=small,fill='#adbfcb')
                    draw.text((x+5,y+430),f'nonplanar {_label(g.get("nonplanar_fraction"),True)} | texture {_label(a.get("texture_tile_coverage"),True)} | review required',font=small,fill='#adbfcb')
                    admission = 'Automatic prescreen pass' if row['content_admission']=='automatic_prescreen' else 'MANUAL CONTENT EVIDENCE; original metric remains FAIL'
                    draw.text((x+5,y+450),admission+' | final scout approval required',font=small,fill='#adbfcb')
                else:
                    for eye,dx in (('left',0),('right',328)):
                        canvas.paste(Image.open(row['raw_inputs'][eye]['thumbnail']).convert('RGB'),(x+dx,y+22))
                    c=row['coordinate'];l=row['raw_inputs']['left']['actual_raw_statistics'];r=row['raw_inputs']['right']['actual_raw_statistics']
                    draw.text((x+5,y+229),f'P50 E{c["exposure_us"]/1000:g}ms G{c["gain_db"]:g}dB | display{stops:+d} | depth {_label(row["depth_q50_m"])}m',font=small,fill='#edf2f5')
                    draw.text((x+5,y+249),f'RAW clip L/R{100*l["quantizer_clip_fraction"]:.2f}/{100*r["quantizer_clip_fraction"]:.2f}% | {"imported" if row["reused"] else "new capture"} | {"accepted" if row["already_accepted"] else "PENDING HUMAN REVIEW"}',font=small,fill='#adbfcb')
            print(f'Writing review page: {path}',flush=True)
            _save_image(path,canvas,'JPEG')
            _write_json(sidecar,{'input_signature':signature,'sha256':_sha(path.read_bytes()),
                                 'row_ids':[row.get('candidate_id',row.get('scene_id')) for row in subset]})
        pages.append({'path':str(path),'sha256':_sha(path.read_bytes()),'input_signature':signature,
                      'row_ids':[row.get('candidate_id',row.get('scene_id')) for row in subset]})
    return pages


def build_scout_review(root,environments=None,page_size=12,stops=0,limit=None):
    _options(page_size,stops)
    root,config,config_sha,environments = _context(root,environments)
    indexes = []
    for environment in environments:
        catalog_path = _inside(root,f'discovery/{environment}/catalog.json')
        if not catalog_path.exists():
            continue
        catalog,payload = _read(catalog_path)
        maximum = max(4*page_size,2*int(config.get('pilot_quotas',{}).get(environment,100))) if limit is None else limit
        if type(maximum) is not int or maximum < 1:
            raise ReviewError('Scout display limit must be a positive integer')
        rows = []
        for candidate,role in _review_pool(catalog,maximum,root,config):
            if candidate.get('environment_id') != environment:
                raise ReviewError('Scout candidate belongs to another environment')
            _current_content_policy(config,candidate)
            preview = _inside(catalog_path.parent,candidate['preview_path'])
            image_bytes = preview.read_bytes()
            thumbnail = _scout_thumbnail(root,image_bytes,stops)
            provenance = candidate.get('scout_provenance',{})
            rows.append({'candidate_id':candidate['id'],'environment_id':environment,
                         'location_id':candidate.get('location_id'),'region_id':candidate.get('region_id'),
                         'split':candidate.get('split'),'pool_role':role,'pose':candidate['pose'],
                         'world_xyz_m':_xyz(candidate['pose']),
                         'depth_q50_m':candidate.get('descriptor',{}).get('features',{}).get('depth_q50_m'),
                         'candidate_row_sha256':_sha(_canonical(candidate)),
                         'preview_path':str(preview),'preview_sha256':_sha(image_bytes),
                         'thumbnail':str(thumbnail),'thumbnail_sha256':_sha(thumbnail.read_bytes()),
                         'preview_coordinate':{'power_percent':50,'exposure_us':provenance.get('preview_exposure_us'),
                                               'gain_db':provenance.get('preview_gain_db')},
                         'content_metrics':candidate['content_validation'].get('metrics',{}),
                         'content_validation':candidate['content_validation'],
                         'manual_content_override':candidate.get('manual_content_override'),
                         'content_admission':'automatic_prescreen' if candidate['content_validation'].get('passed') is True else 'manual_content_only_evidence'})
        output = _inside(root,f'review-sheets/scout/{environment}/stops{stops}')
        pages = _pages(root,output,rows,'scout',page_size,stops)
        index = {'contract':CONTRACT,'kind':'scout','config_sha256':config_sha,'environment_id':environment,
                 'reviewer_implementation_sha256':_sha(Path(__file__).read_bytes()),
                 'catalog_path':str(catalog_path),'catalog_sha256':_sha(payload),'catalog_status':catalog.get('status'),
                 'catalog_changed_during_build':_sha(catalog_path.read_bytes()) != _sha(payload),
                 'selection':'selected priority; reserve distinct locations across regions before alternate views',
                 'display_limit':maximum,'display':{'stops':stops,'gamma':2.2,'per_image_normalization':False,
                    'scope':'Existing independently E/G-labeled scout JPEG; +2stops uses approximate inverse gamma, not new capture.'},
                 'row_count':len(rows),'unique_location_count':len({row['location_id'] for row in rows}),
                 'rows':rows,'pages':pages,'auto_accept':False,'acceptance_changed':False,
                 'approval_instructions':'Human writes scout-review/<environment>.json with config/catalog SHA, approved/rejected IDs, reviewer, auto_accept:false, review_sheet_index_path and review_sheet_index_sha256.'}
        path = output/'index.json'
        _write_json(path,index)
        print(f'Writing scout review index: {path}',flush=True)
        indexes.append({'path':str(path),'sha256':_sha(path.read_bytes()),'index':index})
    return indexes


def _accepted_review(root,config_sha,review_path):
    path = _inside(root,review_path) if review_path is not None else root/'visual-review.json'
    if not path.exists():
        return set(),{}
    review,unused = _read(path)
    accepted = review.get('accepted_scene_ids',[])
    if (not isinstance(accepted,list) or any(not isinstance(value,str) for value in accepted)
            or len(set(accepted)) != len(accepted)):
        raise ReviewError('Invalid accepted-scene review IDs')
    if accepted and (review.get('config_sha256') != config_sha or review.get('auto_accept') is not False):
        raise ReviewError('Existing visual review is foreign or does not explicitly disable automatic acceptance')
    hashes = review.get('scene_manifest_sha256',{})
    if not isinstance(hashes,dict):
        raise ReviewError('Visual-review hashes must be an explicit mapping')
    return set(accepted),hashes


def build_capture_review(root,environments=None,page_size=12,stops=0,pending_only=False,review_path=None):
    _options(page_size,stops)
    root,config,config_sha,environments = _context(root,environments)
    manifest,manifest_bytes = _read(_inside(root,'dataset/run_manifest.json'))
    progress,progress_bytes = _read(_inside(root,'progress.json'))
    if manifest.get('auto_pilot',{}).get('config_sha256') != config_sha:
        raise ReviewError('Root manifest belongs to another campaign configuration')
    accepted,accepted_hashes = _accepted_review(root,config_sha,review_path)
    index = {row['scene_id']:row for row in manifest.get('scenes',[])}
    if len(index) != len(manifest.get('scenes',[])):
        raise ReviewError('Duplicate indexed scene ID')
    reused = manifest.get('reused_sources',{})
    if not isinstance(reused,dict):
        raise ReviewError('Root reused_sources must be an explicit SHA-bound mapping')
    freeze = root/'capture-input-freeze.json'
    frozen = _read(freeze)[0].get('identity') if freeze.exists() else None
    rows = []
    seen = set()
    qualified = [row for row in progress.get('scenes',[]) if row.get('qualified') is True]
    if not accepted <= {row['scene_id'] for row in qualified}:
        raise ReviewError('Visual review references a missing or unqualified scene')
    for entry in qualified:
        identifier,environment = entry['scene_id'],entry['environment_id']
        if identifier in seen:
            raise ReviewError('Duplicate qualified scene ID')
        seen.add(identifier)
        if environment not in environments:
            continue
        indexed = index.get(identifier)
        if (indexed is None or indexed.get('environment_id') != environment or indexed.get('state') != 'complete'
                or indexed.get('path') != f'{environment}/{identifier}'):
            raise ReviewError('Qualified scene is not an exact completed root-manifest entry')
        directory = _inside(root/'dataset',entry['path'])
        if directory != _inside(root/'dataset',indexed['path']):
            raise ReviewError('Progress scene path differs from the indexed scene')
        record,payload = _read(directory/'scene.json')
        scene_sha = _sha(payload)
        if (record.get('state') != 'complete' or record.get('scene_id') != identifier
                or record.get('environment_id') != environment or record.get('map_path') != indexed.get('map_path')
                or record.get('schedule') != manifest.get('schedule')):
            raise ReviewError('Immutable capture identity/map/schedule differs from its current index')
        if entry.get('scene_manifest_sha256') is not None and entry['scene_manifest_sha256'] != scene_sha:
            raise ReviewError('Qualified progress row references changed scene metadata')
        if identifier in reused:
            source = reused[identifier]
            if source.get('scene_manifest_sha256') != scene_sha or source.get('environment_id') != environment:
                raise ReviewError('Imported scene is not exactly pinned by root reused_sources')
        else:
            source = record.get('pose_provenance',{}).get('source_identity')
            if (not isinstance(source,dict) or source.get('config_sha256') != config_sha
                    or frozen is None or source != frozen):
                raise ReviewError('New capture has a foreign or missing frozen source/config identity')
        is_accepted = identifier in accepted
        if is_accepted and accepted_hashes.get(identifier) != scene_sha:
            raise ReviewError('Existing visual review references changed scene bytes')
        if pending_only and is_accepted:
            continue
        coordinate,captures = choose_pair(record)
        raw_inputs = {eye:_raw_thumbnail(root,directory,record,captures[eye],stops) for eye in ('left','right')}
        if _sha((directory/'scene.json').read_bytes()) != scene_sha:
            raise ReviewError('Scene metadata changed while rendering its review')
        rows.append({'scene_id':identifier,'environment_id':environment,'scene_path':str(directory),
                     'scene_manifest_sha256':scene_sha,'created_at':record.get('created_at',''),
                     'coordinate':coordinate,'raw_inputs':raw_inputs,'reused':identifier in reused,
                     'already_accepted':is_accepted,'world_xyz_m':_xyz(record.get('pose',{})),
                     'depth_q50_m':entry.get('depth_features',{}).get('depth_q50_m'),
                     'content_assessment':entry.get('content_assessment'),'review_decision':None})
    rows.sort(key=lambda row:(row['created_at'],row['scene_id']))
    scope = environments[0] if len(environments) == 1 else 'all'
    output = _inside(root,f'review-sheets/capture/{scope}/stops{stops}')
    pages = _pages(root,output,rows,'capture',page_size,stops)
    result = {'contract':CONTRACT,'kind':'capture','config_sha256':config_sha,
              'reviewer_implementation_sha256':_sha(Path(__file__).read_bytes()),
              'native_manifest_sha256':_sha(manifest_bytes),'progress_sha256':_sha(progress_bytes),
              'pending_only':pending_only,'environments':environments,
              'display':{'stops':stops,'gamma':2.2,'denominator_dn':65535,'per_image_normalization':False,
                         'display_exposure_is_independent_of_capture_exposure':True},
              'row_count':len(rows),'rows':rows,'pages':pages,'auto_accept':False,'acceptance_changed':False}
    path = output/'index.json'
    _write_json(path,result)
    print(f'Writing capture review index: {path}',flush=True)
    return {'path':str(path),'sha256':_sha(path.read_bytes()),'index':result}


def validate_scout_approval(root,environment,review=None,index_path=None):
    root,config,config_sha,unused = _context(root,[environment])
    if review is None:
        review,unused = _read(_inside(root,f'scout-review/{environment}.json'))
    if (not isinstance(review,dict) or review.get('auto_accept') is not False
            or not isinstance(review.get('reviewer'),str) or not review['reviewer'].strip()
            or review.get('config_sha256') != config_sha):
        raise ReviewError('Scout approval requires an explicit reviewer, current config and auto_accept:false')
    value = index_path if index_path is not None else review.get('review_sheet_index_path')
    if not isinstance(value,(str,Path)):
        raise ReviewError('Scout approval must name its pinned review sheet index')
    path = _inside(root,value)
    index,payload = _read(path)
    catalog_path = _inside(root,f'discovery/{environment}/catalog.json')
    catalog,catalog_bytes = _read(catalog_path)
    catalog_sha = _sha(catalog_bytes)
    if (index.get('contract') != CONTRACT or index.get('kind') != 'scout'
            or index.get('reviewer_implementation_sha256') != _sha(Path(__file__).read_bytes())
            or index.get('environment_id') != environment or index.get('config_sha256') != config_sha
            or index.get('catalog_sha256') != catalog_sha or review.get('catalog_sha256') != catalog_sha
            or review.get('review_sheet_index_sha256') != _sha(payload)
            or catalog.get('status') not in ('complete','capacity_shortfall')):
        raise ReviewError('Scout approval references changed catalog/index/config bytes or an unfinished catalog')
    approved,rejected = review.get('approved_candidate_ids'),review.get('rejected_candidate_ids')
    if any(not isinstance(values,list) or any(not isinstance(value,str) for value in values)
           or len(set(values)) != len(values) for values in (approved,rejected)):
        raise ReviewError('Scout decisions must be unique explicit candidate ID lists')
    if set(approved) & set(rejected):
        raise ReviewError('A scout candidate cannot be both approved and rejected')
    table = _candidate_table(catalog)
    shown = {row['candidate_id']:row for row in index['rows']}
    decided = set(approved) | set(rejected)
    if not decided or not decided <= set(shown):
        raise ReviewError('Scout decisions must reference actually presented candidate IDs')
    for identifier in decided:
        candidate = table.get(identifier)
        row = shown[identifier]
        if (candidate is None or not _content_passed(candidate,root,config)
                or row['candidate_row_sha256'] != _sha(_canonical(candidate))):
            raise ReviewError('Approved/rejected scout row differs from its current content-prescreened candidate')
        _current_content_policy(config,candidate)
        preview = _inside(catalog_path.parent,candidate['preview_path'])
        if row['preview_sha256'] != _sha(preview.read_bytes()):
            raise ReviewError('Scout preview changed after the human review sheet was built')
    covered = set()
    for page in index['pages']:
        relevant = decided & set(page['row_ids'])
        if relevant:
            if _sha(_inside(root,page['path']).read_bytes()) != page['sha256']:
                raise ReviewError('Scout review page changed after approval')
            covered.update(relevant)
    if covered != decided:
        raise ReviewError('Scout decisions are not covered by the pinned contact sheets')
    return {'valid':True,'environment_id':environment,'config_sha256':config_sha,'catalog_sha256':catalog_sha,
            'review_sheet_index_sha256':_sha(payload),'approved_candidate_ids':list(approved),
            'rejected_candidate_ids':list(rejected),'auto_accept':False,'acceptance_changed':False}


def main(argv=None):
    cv2.setNumThreads(1)
    parser = argparse.ArgumentParser()
    parser.add_argument('--root',required=True)
    parser.add_argument('--kind',required=True)
    parser.add_argument('--environment')
    parser.add_argument('--page-size',type=int,default=12)
    parser.add_argument('--stops',type=int,default=0)
    parser.add_argument('--pending-only',action='store_true')
    parser.add_argument('--review')
    parser.add_argument('--limit',type=int)
    args = parser.parse_args(argv)
    assert args.kind in ('scout','capture')
    environments = None if args.environment in (None,'all') else [args.environment]
    if args.kind == 'scout':
        if args.pending_only or args.review is not None:
            raise ReviewError('pending-only/review apply only to capture review')
        results = build_scout_review(args.root,environments,args.page_size,args.stops,args.limit)
        summary = [{'index_path':item['path'],'index_sha256':item['sha256'],
                    'rows':item['index']['row_count'],'pages':item['index']['pages']} for item in results]
    else:
        if args.limit is not None:
            raise ReviewError('limit applies only to scout review')
        item = build_capture_review(args.root,environments,args.page_size,args.stops,args.pending_only,args.review)
        summary = {'index_path':item['path'],'index_sha256':item['sha256'],
                   'rows':item['index']['row_count'],'pages':item['index']['pages']}
    print(json.dumps({'review_outputs':summary,'auto_accept':False,'acceptance_changed':False},indent=2),flush=True)
    return summary


if __name__ == '__main__':
    main()
