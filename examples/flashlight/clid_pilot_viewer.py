# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Read-only live pilot review; RAW access is restricted to declared captures."""

import argparse
from collections import Counter
import hashlib
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
from pathlib import Path
import threading
from urllib.parse import parse_qs, urlencode, urlsplit

import cv2
import numpy as np


DEFAULT_REFERENCE = Path('/home/yashturkar/Workspace/reports/spear-real-reference-profile-20261208T233127Z/target-profile.json')


class RequestError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def inside(root, value):
    path = Path(value)
    if not path.is_absolute():
        path = root/path
    path = path.resolve()
    if not path.is_relative_to(root.resolve()):
        raise RequestError(403, 'Declared path escapes its allowed directory')
    return path


class PilotStore:
    def __init__(self, root, reference=DEFAULT_REFERENCE):
        self.root = Path(root).resolve()
        if self.root.is_relative_to('/mnt/share/nas'):
            raise ValueError('Pilot root must be local; NAS is not served')
        self.dataset = self.root/'dataset'
        inside(self.root, self.dataset)
        self.reference = Path(reference).resolve()
        self.cache = self.root/'viewer-cache'
        inside(self.root, self.cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.decode_slots = threading.BoundedSemaphore(3)
        self.json_cache = {}
        self.hash_cache = {}
        self.pixel_cache = {}
        self.warnings = []

    def read_json(self, path):
        try:
            stamp = (path.stat().st_mtime_ns, path.stat().st_size)
            with self.lock:
                cached = self.json_cache.get(path)
                if cached and cached[0] == stamp:
                    return cached[1]
            value = json.loads(path.read_text())
            with self.lock:
                self.json_cache[path] = (stamp, value)
            return value
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            with self.lock:
                message = f'{path.name}: {type(error).__name__}'
                if message not in self.warnings:
                    self.warnings.append(message)
            return {}

    def file_sha256(self, path):
        try:
            stamp = (path.stat().st_mtime_ns, path.stat().st_size)
            with self.lock:
                cached = self.hash_cache.get(path)
                if cached and cached[0] == stamp:
                    return cached[1]
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if stamp != (path.stat().st_mtime_ns, path.stat().st_size):
                return None
            with self.lock:
                self.hash_cache[path] = (stamp, digest)
            return digest
        except OSError:
            return None

    def acceptance_receipt(self, review, indexed, progress_rows):
        requested = review.get('accepted_scene_ids', [])
        if not isinstance(requested, list) or any(not isinstance(value, str) for value in requested):
            return set(), ['Review receipt accepted-scene list is invalid']
        accepted_ids = set(requested)
        if not accepted_ids:
            return set(), []
        errors = []
        config_hash = self.file_sha256(self.root/'pilot-config.json')
        if config_hash is None or review.get('config_sha256') != config_hash:
            errors.append('Review receipt does not match the current pilot configuration')
        manifest = self.read_json(self.dataset/'run_manifest.json')
        state = self.read_json(self.root/'pilot-state.json')
        for frozen_hash in (manifest.get('auto_pilot', {}).get('config_sha256'), state.get('config_sha256')):
            if frozen_hash is not None and frozen_hash != config_hash:
                errors.append('Current pilot configuration differs from the frozen capture configuration')
        qualified = { record['scene_id']: directory for directory, record in indexed.values()
                     if progress_rows.get(record['scene_id'], {}).get('qualified') is True }
        hashes = review.get('scene_manifest_sha256', {})
        if not isinstance(hashes, dict):
            hashes = {}
        for identifier in sorted(accepted_ids):
            directory = qualified.get(identifier)
            if directory is None:
                errors.append(f'Review references a scene that is not currently qualified: {identifier}')
            else:
                digest = self.file_sha256(directory/'scene.json')
                if digest is None or hashes.get(identifier) != digest:
                    errors.append(f'Review receipt is missing or stale for scene: {identifier}')
        return (set() if errors else accepted_ids), errors

    def scene_index(self):
        inside(self.root, self.dataset)
        manifest = self.read_json(self.dataset/'run_manifest.json')
        result = {}
        for item in manifest.get('scenes', []):
            if item.get('state') != 'complete':
                continue
            relative = item.get('path', '')
            if not relative or Path(relative).is_absolute():
                continue
            try:
                directory = inside(self.dataset, relative)
            except RequestError:
                continue
            record = self.read_json(directory/'scene.json')
            if (record.get('state') == 'complete'
                    and record.get('scene_id') == item.get('scene_id')
                    and record.get('environment_id') == item.get('environment_id')):
                result[f"{item['environment_id']}/{item['scene_id']}"] = (directory, record)
        return result

    def discoveries(self):
        result, summaries = {}, []
        for path in sorted((self.root/'discovery').glob('*/catalog.json')):
            value = self.read_json(path)
            environment = value.get('identity', {}).get('environment_id', path.parent.name)
            summaries.append({'environment_id': environment, 'status': value.get('status'),
                              'qualified_locations': value.get('qualified_location_count', 0),
                              'selected_locations': value.get('selected_location_count', 0),
                              'timings': value.get('timings', {}), 'rejection_counts': value.get('rejection_counts', {})})
            rows = value.get('selected') or value.get('candidates', [])
            for row in rows:
                if row.get('id'):
                    result[f"{environment}/{row['id']}"] = dict(row, environment_id=environment)
        return result, summaries

    def scene(self, identifier):
        item = self.scene_index().get(identifier)
        if item is None:
            raise RequestError(404, 'Unknown completed scene')
        return item

    def catalog(self):
        progress = self.read_json(self.root/'progress.json')
        review = self.read_json(self.root/'visual-review.json')
        if not isinstance(review, dict):
            review = {'accepted_scene_ids':None}
        indexed = self.scene_index()
        discoveries, discovery_summary = self.discoveries()
        progress_rows = { row['scene_id']: row for row in progress.get('scenes', []) if row.get('scene_id') }
        requested = review.get('accepted_scene_ids', [])
        requested_ids = set(value for value in requested if isinstance(value, str)) if isinstance(requested, list) else set()
        reviewed = review.get('reviewed_scene_ids', [])
        reviewed_ids = (set(value for value in reviewed if isinstance(value, str)) if isinstance(reviewed, list) else set()) | requested_ids
        accepted_ids, review_errors = self.acceptance_receipt(review, indexed, progress_rows)
        scenes = []
        for identifier, (directory, record) in indexed.items():
            scene_id = record['scene_id']
            state = progress_rows.get(scene_id, {})
            qualified = state.get('qualified') is True
            accepted = qualified and scene_id in accepted_ids
            provenance = record.get('pose_provenance', {})
            candidate_id = state.get('candidate_id') or provenance.get('candidate_id')
            discovery_id = f"{record['environment_id']}/{candidate_id}"
            candidate = discoveries.get(discovery_id, {})
            features = state.get('depth_features') or candidate.get('descriptor', {}).get('features', {})
            captures = record.get('captures', [])
            scenes.append({'id':identifier, 'scene_id':scene_id, 'environment_id':record['environment_id'],
                           'qualified':qualified, 'reviewed':scene_id in reviewed_ids,
                           'accepted':accepted, 'array_count':len(captures), 'depth':features,
                           'coordinate':self.default_coordinate(record), 'candidate_id':discovery_id})
        qualified = sum(row['qualified'] for row in scenes)
        accepted = sum(row['accepted'] for row in scenes)
        reviewed = sum(row['reviewed'] for row in scenes)
        reference = self.read_json(self.reference)
        candidates = [{'id':identifier, 'scene_id':row['id'], 'environment_id':row['environment_id'],
                       'depth':row.get('descriptor', {}).get('features', {}),
                       'depth_validation':row.get('depth_validation', {}),
                       'reference_match_distance':row.get('reference_match_distance'),
                       'preview_available':bool(row.get('preview_path'))}
                      for identifier, row in discoveries.items()]
        total = int(progress.get('campaign_total', 1000))
        limit = int(progress.get('authorized_limit', 100))
        return {'state':progress.get('state', 'initializing'), 'updated_at':progress.get('updated_at'),
                'authorized_limit':limit, 'campaign_total':total,
                'counts':{'complete':len(scenes), 'qualified':qualified, 'visually_reviewed':reviewed,
                          'accepted':accepted, 'review_pending':qualified - accepted,
                          'campaign_remaining':total - accepted},
                'timing':progress.get('timing', {}), 'per_environment':progress.get('per_environment', {}),
                'scenes':scenes, 'candidates':candidates, 'discovery':discovery_summary,
                'reference_bins':reference.get('median_depth_bins', {}),
                'reference_scene_count':reference.get('scene_count'), 'warnings':list(self.warnings),
                'review_receipt':{'valid':bool(accepted_ids), 'issues':review_errors},
                'acceptance_policy':'Qualified captures count only after a visual-review receipt bound to the current config and scene hashes; viewing a preview does not accept a scene.'}

    def default_coordinate(self, record):
        captures = record.get('captures', [])
        statistics = record.get('sweep_quality',{}).get('code_statistics',{})
        pairs = {}
        for capture in captures:
            if capture['power_percent']==50 and capture['path'] in statistics:
                key = (capture['exposure_us'],float(capture.get('gain_db',record['schedule']['gain_db'])))
                pairs.setdefault(key,{})[capture['eye']] = statistics[capture['path']]
        ranked = []
        for (exposure,gain),eyes in pairs.items():
            if set(eyes)!={'left','right'}:
                continue
            clipping = max(row['uint16_ceiling_fraction'] for row in eyes.values())
            median = min(row['p50_code'] for row in eyes.values())
            contrast = min(row['p99_code']-row['p01_code'] for row in eyes.values())
            useful = clipping<=0.01 and median>=64 and contrast>=128
            ranked.append((not useful,50*clipping+abs(math.log2((median+1)/3000)),exposure,gain))
        if ranked:
            unused,unused_score,exposure,gain = min(ranked)
            return {'power':50,'exposure':exposure,'gain':gain}
        preferred = sorted(captures, key=lambda row:(abs(row.get('power_percent', 0) - 50),
                                                   abs(row.get('exposure_us', 0) - 4000),
                                                   abs(row.get('gain_db', record['schedule']['gain_db']) - 12)))
        if not preferred:
            return None
        row = preferred[0]
        return {'power':row['power_percent'], 'exposure':row['exposure_us'],
                'gain':row.get('gain_db', record['schedule']['gain_db'])}

    def sample(self, identifier, power, exposure, gain, stops):
        directory, record = self.scene(identifier)
        result = {'scene_id':record['scene_id'], 'coordinate':{'power':power, 'exposure':exposure, 'gain':gain},
                  'display':{'stops':stops, 'gamma':2.2, 'denominator_dn':65535, 'per_image_normalization':False},
                  'eyes':{}}
        for eye in ('left', 'right'):
            capture = next((row for row in record['captures'] if row['eye'] == eye
                            and row['power_percent'] == power and row['exposure_us'] == exposure
                            and float(row.get('gain_db', record['schedule']['gain_db'])) == gain), None)
            if capture is None:
                raise RequestError(404, 'Coordinate is not a declared complete stereo pair')
            result['eyes'][eye] = self.pixels(directory, record, capture, stops)
        return result

    def pixels(self, directory, record, capture, stops):
        path = inside(directory, capture['path'])
        if path.suffix != '.npy' or not path.is_file():
            raise RequestError(404, 'Declared RAW array is unavailable')
        stat = path.stat()
        if stat.st_size > 32*1024*1024:
            raise RequestError(422, 'RAW array exceeds viewer limit')
        key = hashlib.sha256(f'{path}|{stat.st_size}|{stat.st_mtime_ns}|{capture["sha256"]}|{stops}|preview-v1'.encode()).hexdigest()
        with self.lock:
            cached = self.pixel_cache.get(key)
        if cached and (self.cache/f'{key}.jpg').is_file():
            return cached
        with self.decode_slots:
            payload = path.read_bytes()
            if hashlib.sha256(payload).hexdigest() != capture['sha256']:
                raise RequestError(409, 'RAW checksum differs from scene manifest')
            array = np.load(io.BytesIO(payload), allow_pickle=False)
            schedule = record['schedule']
            if array.dtype != np.dtype('<u2') or array.shape != (schedule['height'], schedule['width']):
                raise RequestError(422, 'RAW dtype/shape differs from scene schedule')
            quantiles = np.percentile(array, [0,1,50,99,100]).tolist()
            stats = {'quantiles_dn':quantiles, 'quantile_percentiles':[0,1,50,99,100],
                     'clipped_fraction':float(np.mean(array == 65535)),
                     'le64_dn_fraction':float(np.mean(array <= 64)),
                     'shape':list(array.shape), 'dtype':str(array.dtype), 'sha256':capture['sha256']}
            rgb = cv2.cvtColor(array, cv2.COLOR_BayerRGGB2RGB)
            display = np.power(np.clip(rgb.astype(np.float32)/65535.0*2.0**stops, 0, 1), 1.0/2.2)
            height, width = display.shape[:2]
            if width > 800:
                display = cv2.resize(display, (800,round(height*800/width)), interpolation=cv2.INTER_AREA)
            bgr = cv2.cvtColor(np.round(display*255).astype(np.uint8), cv2.COLOR_RGB2BGR)
            ok, encoded = cv2.imencode('.jpg', bgr, [cv2.IMWRITE_JPEG_QUALITY,90])
            if not ok:
                raise RequestError(500, 'Preview encoding failed')
            target = self.cache/f'{key}.jpg'
            temporary = self.cache/f'.{key}.{threading.get_ident()}.tmp'
            temporary.write_bytes(encoded.tobytes())
            temporary.replace(target)
            result = {'cache_key':key, 'stats':stats}
            with self.lock:
                self.pixel_cache[key] = result
            return result

    def scout_image(self, identifier):
        rows, _ = self.discoveries()
        row = rows.get(identifier)
        if row is None or not row.get('preview_path'):
            raise RequestError(404, 'Unknown scouted preview')
        path = inside(self.root, row['preview_path'])
        if path.suffix.lower() not in ('.jpg','.jpeg','.png') or not path.is_file():
            raise RequestError(404, 'Declared scout preview is unavailable')
        return path


def coordinate(query):
    try:
        power = int(query['power'][0])
        exposure = int(query['exposure'][0])
        gain = float(query['gain'][0])
        stops = int(query.get('stops', ['0'])[0])
        if (not 0 <= power <= 100 or exposure <= 0 or not math.isfinite(gain)
                or gain < 0 or stops not in (0,2,4)):
            raise ValueError('invalid coordinate')
        return power, exposure, gain, stops
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise RequestError(422, 'Power, exposure, gain and display stops must be valid finite coordinates') from error


def handler_for(store):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, body, content_type='application/json', status=200):
            if not isinstance(body, bytes):
                body = json.dumps(body, allow_nan=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store' if content_type != 'image/jpeg' else 'private,max-age=30')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlsplit(self.path)
            query = parse_qs(parsed.query, keep_blank_values=True)
            try:
                allowed = {'/':{'page','map'}, '/scene':{'id','power','exposure','gain','stops'},
                           '/api/catalog':set(), '/api/scene':{'id'},
                           '/api/sample':{'scene','power','exposure','gain','stops'},
                           '/api/image':{'scene','power','exposure','gain','stops','eye'},
                           '/api/scout-image':{'id'}}
                if parsed.path not in allowed:
                    raise RequestError(404, 'Unknown viewer route')
                if set(query) - allowed[parsed.path] or any(len(values) != 1 for values in query.values()):
                    raise RequestError(400, 'Unknown or repeated query parameter')
                if parsed.path == '/':
                    self.reply(render_html(store.catalog(), query).encode(), 'text/html; charset=utf-8')
                elif parsed.path == '/scene':
                    self.reply(render_scene(store, query).encode(), 'text/html; charset=utf-8')
                elif parsed.path == '/api/catalog':
                    self.reply(store.catalog())
                elif parsed.path == '/api/scene':
                    _, record = store.scene(query.get('id', [''])[0])
                    self.reply(record)
                elif parsed.path in ('/api/sample','/api/image'):
                    values = coordinate(query)
                    sample = store.sample(query.get('scene',[''])[0], *values)
                    if parsed.path == '/api/sample':
                        self.reply(sample)
                    else:
                        eye = query.get('eye',[''])[0]
                        if eye not in ('left','right'):
                            raise RequestError(422, 'Eye must be left or right')
                        path = store.cache/f"{sample['eyes'][eye]['cache_key']}.jpg"
                        self.reply(path.read_bytes(), 'image/jpeg')
                else:
                    path = store.scout_image(query.get('id',[''])[0])
                    self.reply(path.read_bytes(), 'image/png' if path.suffix.lower() == '.png' else 'image/jpeg')
            except RequestError as error:
                self.reply({'error':str(error)}, status=error.status)
            except (OSError, ValueError, KeyError, TypeError, EOFError) as error:
                self.reply({'error':f'Viewer input unavailable: {type(error).__name__}: {error}'}, status=422)

        def do_POST(self):
            self.reply({'error':'Viewer is read-only'}, status=405)

    return Handler


def render_html(catalog, query=None):
    query = query or {}
    try:
        page = max(0, int(query.get('page', ['0'])[0]))
    except ValueError as error:
        raise RequestError(422, 'Page must be an integer') from error
    environment = query.get('map', [''])[0]
    rows = [ row for row in catalog['scenes'] if row['accepted']
             and (not environment or row['environment_id'] == environment) ]
    page = min(page, max(0, (len(rows) - 1)//12))
    start = page*12
    cards = []
    for row in rows[start:start + 12]:
        c = row['coordinate']
        if c is None:
            continue
        params = {'scene':row['id'], 'power':c['power'], 'exposure':c['exposure'],
                  'gain':c['gain'], 'stops':0, 'eye':'left'}
        image_url = escape('/api/image?' + urlencode(params))
        scene_url = escape('/scene?' + urlencode({'id':row['id']}))
        label = escape(row['environment_id'] + ' / ' + row['scene_id'])
        coordinate_label = escape(f"P{c['power']}% · {c['exposure']} µs · G{c['gain']} dB")
        cards.append(f'<a class="card" href="{scene_url}"><img src="{image_url}" alt="{label}" loading="lazy">'
                     f'<div class="card-body"><div class="card-name">{label}</div>'
                     f'<div class="card-meta">Accepted · {coordinate_label}</div></div></a>')
    maps = sorted({ row['environment_id'] for row in catalog['scenes'] + catalog['candidates'] })
    map_options = ['<option value="">All maps</option>']
    for name in maps:
        selected = ' selected' if name == environment else ''
        map_options.append(f'<option value="{escape(name)}"{selected}>{escape(name)}</option>')
    previous_url = '/?' + urlencode({'map':environment, 'page':max(0, page - 1)})
    next_url = '/?' + urlencode({'map':environment, 'page':min(page + 1, max(0, (len(rows) - 1)//12))})
    counts = catalog['counts']
    values = {'limit':catalog['authorized_limit'], 'total':f"{catalog['campaign_total']:,}",
              'state':catalog['state'], 'qualified':counts['qualified'],
              'reviewed':counts['visually_reviewed'], 'accepted':counts['accepted'],
              'remaining':f"{counts['campaign_remaining']:,}", 'updated':catalog.get('updated_at') or '',
              'page':page, 'previous_url':previous_url, 'next_url':next_url,
              'page_label':f'{start + 1}–{min(start + 12, len(rows))} of {len(rows)}' if rows else '0 scenes'}
    result = HTML.replace('{{gallery}}', ''.join(cards) or '<p class="empty">No accepted scenes in this map.</p>')
    result = result.replace('{{map_options}}', ''.join(map_options))
    for name, value in values.items():
        result = result.replace('{{' + name + '}}', escape(str(value)))
    return result


def render_scene(store, query):
    identifier = query.get('id', [''])[0]
    _, record = store.scene(identifier)
    default = store.default_coordinate(record)
    defaults = {'power':default['power'], 'exposure':default['exposure'], 'gain':default['gain'], 'stops':0}
    values = coordinate({ name:query.get(name, [str(value)]) for name, value in defaults.items() })
    power, exposure, gain, stops = values
    captures = record['captures']
    pairs = sorted({ (c['power_percent'], c['exposure_us'], c.get('gain_db', record['schedule']['gain_db'])) for c in captures })
    if (power, exposure, gain) not in pairs:
        raise RequestError(404, 'Coordinate is not a declared complete stereo pair')
    current = pairs.index((power, exposure, gain))
    fields = [('power', 'Light (%)', sorted({ c[0] for c in pairs }), power),
              ('exposure', 'Exposure (µs)', sorted({ c[1] for c in pairs }), exposure),
              ('gain', 'Gain (dB)', sorted({ c[2] for c in pairs }), gain),
              ('stops', 'Display stops', [0,2,4], stops)]
    controls = []
    for name, label, options, selected in fields:
        choices = ''.join(f'<option value="{v}"' + (' selected' if v == selected else '') + f'>{v}</option>' for v in options)
        controls.append(f'<label>{label}<select name="{name}">{choices}</select></label>')
    images = []
    for eye in ('left', 'right'):
        params = dict(scene=identifier, power=power, exposure=exposure, gain=gain, stops=stops, eye=eye)
        source = escape('/api/image?' + urlencode(params))
        images.append(f'<figure><a href="{source}"><img src="{source}" alt="{eye} eye"></a><figcaption>{eye} eye</figcaption></figure>')
    links = []
    for position, label in [(max(0,current - 1),'← Pair'), (min(len(pairs) - 1,current + 1),'Pair →')]:
        p, e, g = pairs[position]
        url = '/scene?' + urlencode(dict(id=identifier, power=p, exposure=e, gain=g, stops=stops))
        links.append(f'<a href="{escape(url)}">{label}</a>')
    style = HTML.split('<style>', 1)[1].split('</style>', 1)[0]
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(record["scene_id"])}</title><style>{style}</style><a href="/">← All scenes</a>'
            f'<h1>{escape(record["scene_id"])}</h1><p>{escape(record["environment_id"])} · Synthetic RGGB stereo sweep</p>'
            f'<form class="controls" method="get"><input type="hidden" name="id" value="{escape(identifier)}">'
            + ''.join(controls) + '<button type="submit">Show pair</button></form>'
            + f'<div class="sweep-nav">{links[0]}<span>{current + 1} / {len(pairs)} stereo pairs</span>{links[1]}</div>'
            + '<div class="stereo">' + ''.join(images) + '</div>'
            + '<p class="note">Preview: DN/65535 × 2^display-stops, gamma 1/2.2. Shared transform for both eyes; '
              'no per-image normalization. Display stops change only the preview; RAW files are unchanged.</p></html>')


HTML = r'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CLID · Scene dataset</title><style>
:root{color-scheme:dark;font:15px/1.6 system-ui;color:#e5edf4;background:#111923;--muted:#a9bdca;--green:#87d9c4;--amber:#f2cda8;--line:#304354}*{box-sizing:border-box}[hidden]{display:none!important}body{max-width:1480px;margin:40px auto;padding:0 28px}h1{font-size:44px;letter-spacing:-1.5px;margin:18px 0 8px;line-height:1.15}h2{font-size:23px;line-height:1.3;margin:0 0 16px}h3,p{margin:0}p,.muted{color:var(--muted)}.eyebrow{font-size:11px;letter-spacing:2px;color:var(--green)}.row{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.space{justify-content:space-between}.status{color:var(--amber);font-size:12px;border:1px solid #785e45;padding:6px 10px;border-radius:5px}.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:22px;padding:28px 0;margin:25px 0;border-block:1px solid var(--line)}.metric{border-right:1px solid var(--line)}.metric:last-child{border:0}.metric span{display:block;color:var(--muted);font-size:12px}.metric strong{font-size:36px;font-weight:500}.panel{background:#192532;border:1px solid var(--line);border-radius:12px;padding:25px;margin:24px 0}.note{color:var(--amber);font-size:12px;line-height:1.8}.controls{display:flex;gap:15px;flex-wrap:wrap;margin:20px 0}label{display:flex;flex-direction:column;gap:6px;color:var(--muted);font-size:11px}select,input,button{font:inherit;color:#e5edf4;background:#101923;border:1px solid #426077;border-radius:6px;padding:8px 12px}select{min-width:120px}button{cursor:pointer}button:hover{border-color:var(--green)}button:disabled{opacity:.4;cursor:default}input{min-width:230px}a{color:var(--green)}.chart{width:100%;height:255px}.chart svg{width:100%;height:100%}.gallery{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}.card{text-decoration:none;padding:0;overflow:hidden;text-align:left;background:#192532;border:1px solid var(--line);border-radius:9px;min-width:0}.card img{width:100%;aspect-ratio:1.6;object-fit:contain;background:#080e15;display:block}.card-body{padding:14px}.card-name{color:var(--green);font-size:11px;word-break:break-word}.card-meta{font-size:11px;color:var(--muted);padding-top:8px}.empty{padding:35px;border:1px dashed var(--line);text-align:center;color:var(--muted);grid-column:1/-1}.pagination{display:flex;justify-content:center;gap:20px;align-items:center;margin:20px 0;font-size:12px;color:var(--muted)}.progress-track{height:7px;background:#0b141d;border-radius:10px;overflow:hidden;margin:16px 0}.progress-fill{height:100%;width:0;background:var(--green)}details{border-top:1px solid var(--line);margin-top:20px;padding-top:15px;font-size:12px}summary{cursor:pointer;color:var(--muted)}pre{font:11px/1.6 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;color:var(--muted)}dialog{width:min(1250px,calc(100% - 24px));max-height:94vh;overflow:auto;color:#e5edf4;background:#111923;border:1px solid #52697b;border-radius:12px;padding:24px}dialog::backdrop{background:#060b11dd;backdrop-filter:blur(5px)}.stereo{display:grid;grid-template-columns:1fr 1fr;gap:16px}.stereo figure{margin:0;background:#15212d;border:1px solid var(--line);border-radius:8px;overflow:hidden}.stereo img{display:block;width:100%;aspect-ratio:1.6;object-fit:contain;background:#070b10}.stereo figcaption{padding:12px;font-size:11px;color:var(--muted)}.close{font-size:23px;line-height:1;width:38px;height:38px;padding:5px}.small{font-size:12px}.chart-caption{font-size:12px;margin-bottom:12px}footer{border-top:1px solid var(--line);padding:22px 0;font-size:11px;color:var(--muted);margin-top:35px}#sample-status{font-size:12px;min-height:24px;color:var(--amber)}.sweep-nav{display:flex;gap:10px;align-items:center;font-size:12px;color:var(--muted);margin:16px 0}.charts{display:grid;grid-template-columns:1fr 1fr;gap:25px}
@media(max-width:850px){body{padding:0 18px;margin-top:28px}.gallery{grid-template-columns:repeat(2,minmax(0,1fr))}.charts{grid-template-columns:1fr}.metrics{grid-template-columns:1fr 1fr}.metric:nth-child(2){border:0}.stereo{grid-template-columns:1fr}h1{font-size:36px}}@media(max-width:460px){.gallery{grid-template-columns:1fr}.panel{padding:18px}input{min-width:0;width:100%}.controls label{flex:1;min-width:100px}select{min-width:0;width:100%}dialog{padding:16px}.metrics{gap:16px}.metric strong{font-size:30px}.row.space{align-items:flex-start}}
</style><header><div class="eyebrow">CLID / SCENE DATASET</div><div class="row space"><h1 id="campaign-title">{{limit}} authorized scenes</h1><span id="state" class="status">{{state}}</span></div><p>Automatic discovery, full stereo sweeps and explicit acceptance.</p></header>
<div class="metrics"><div class="metric"><span>Qualified / authorized</span><strong id="qualified">{{qualified}} / {{limit}}</strong><span>Complete sweep + technical/signal gates</span></div><div class="metric"><span>Visually reviewed</span><strong id="reviewed">{{reviewed}}</strong><span>Explicit review record</span></div><div class="metric"><span>Accepted scenes</span><strong id="accepted">{{accepted}}</strong><span>Counts toward the final campaign</span></div><div class="metric"><span>Campaign remaining</span><strong id="remaining">{{remaining}}</strong><span id="remaining-note">Toward proposed {{total}}-scene total</span></div></div>
<section><div class="row space"><h2>Inspect every sweep coordinate</h2><span id="scene-total" class="muted small"></span></div><form class="controls" method="get"><label>Show<select id="gallery-kind"><option value="accepted">Accepted scenes</option><option value="scenes">All captures · review queue</option><option value="candidates">Scouted locations</option></select></label><label>Map<select id="map-filter" name="map">{{map_options}}</select></label><label>Find a scene<input id="search" placeholder="Scene name or map"></label><label>Global display stops<select id="display-stops"><option value="0" selected>0</option><option value="2">+2</option><option value="4">+4</option></select></label><button type="submit">Apply map</button></form><p class="note" id="display-note">Preview only: shared DN/65535 transform, fixed display stops, gamma 1/2.2. RAW files are unchanged. No per-image normalization.</p><div id="gallery" class="gallery">{{gallery}}</div><div class="pagination"><a id="previous" href="{{previous_url}}">← Previous</a><span id="page-label">{{page_label}}</span><a id="next" href="{{next_url}}">Next →</a></div></section>
<section class="panel"><div class="row space"><h2>Live progress</h2><span id="updated" class="muted small">{{updated}}</span></div><div class="progress-track"><div id="progress-fill" class="progress-fill"></div></div><p id="timing" class="small"></p><p id="review-note" class="note" hidden></p><p class="note">A complete file audit or one attractive preview does not accept a whole sweep. Acceptance is recorded separately after visual review. <span id="scope-note">The current authorized dataset contains at most {{limit}} accepted scenes.</span></p><details><summary>Stage timing and diagnostics</summary><pre id="diagnostics"></pre></details></section>
<noscript><p class="note">Images, map filters, page links and stereo scene pages work without JavaScript. Enable it for live updates, charts and the pop-up inspector.</p></noscript>
<section class="panel"><h2>Does the geometry resemble the real dataset?</h2><p class="chart-caption">One view per location. Real ZED geometry is an unaligned scene-distance proxy; invalid coverage is not a simulator target.</p><div class="charts"><div><div id="histogram" class="chart"></div><p class="small muted">Per-scene median depth (m): real reference <span style="color:#87d9c4">■</span>, pilot/scouted views <span style="color:#f2cda8">■</span></p></div><div><div id="scatter" class="chart"></div><p class="small muted">Median depth (m) versus valid depth pixels within 2 m (%).</p></div></div></section>

<footer>Live viewer is read-only. Source and parent provenance are available inside each scene inspector. No fabricated hardware modalities.</footer>
<dialog id="inspector"><div class="row space"><div><div id="inspect-map" class="eyebrow"></div><h2 id="inspect-title"></h2></div><button id="close" class="close" aria-label="Close inspector">×</button></div><div class="controls" id="sweep-controls"><label>Light (%)<select id="power"></select></label><label>Exposure (µs)<select id="exposure"></select></label><label>Gain (dB)<select id="gain"></select></label><label>Display stops<select id="inspect-stops"><option value="0">0</option><option value="2">+2</option><option value="4">+4</option></select></label></div><div class="sweep-nav"><button id="previous-pair">← Pair</button><span id="pair-position"></span><button id="next-pair">Pair →</button></div><p id="sample-status"></p><div class="stereo"><figure><img id="left-image" alt="Left eye"><figcaption id="left-stats"></figcaption></figure><figure id="right-figure"><img id="right-image" alt="Right eye"><figcaption id="right-stats"></figcaption></figure></div><p class="note">Shared display transform: codes/65535 × 2^display-stops, then gamma 1/2.2. Display stops are not independently captured exposures. Review the whole sweep; low-code and clipping percentages refer to original synthetic RAW.</p><details><summary>Capture quality, parent/source identity and pose</summary><pre id="provenance"></pre></details></dialog>
<script>
'use strict';
const $=s=>document.querySelector(s),state={catalog:null,page:{{page}},size:12,scene:null,record:null,pairs:[],pair:0,serial:0,controller:null};
const fmt=(v,n=2)=>Number.isFinite(v)?v.toFixed(n):'—',pct=v=>Number.isFinite(v)?(100*v).toFixed(2)+'%':'—';
async function get(url,signal){const r=await fetch(url,{cache:'no-store',signal});const d=await r.json();if(!r.ok)throw Error(d.error||r.status);return d;}
function query(row,c,eye){const p=new URLSearchParams({scene:row.id,power:c.power,exposure:c.exposure,gain:c.gain,stops:$('#display-stops').value});if(eye)p.set('eye',eye);return p;}
function visible(){const kind=$('#gallery-kind').value,map=$('#map-filter').value,q=$('#search').value.toLowerCase();const rows=kind==='accepted'?(state.catalog?.scenes||[]).filter(r=>r.accepted):(state.catalog?.[kind]||[]);return rows.filter(r=>(!map||r.environment_id===map)&&(!q||`${r.scene_id} ${r.environment_id}`.toLowerCase().includes(q)));}
function item(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
function drawGallery(){if(!state.catalog)return;const rows=visible();state.page=Math.max(0,Math.min(state.page,Math.ceil(rows.length/state.size)-1));const gallery=$('#gallery');gallery.replaceChildren();const start=state.page*state.size;rows.slice(start,start+state.size).forEach(row=>{const card=item('button','card');const img=item('img');img.loading='lazy';img.alt=row.scene_id;if($('#gallery-kind').value==='candidates')img.src='/api/scout-image?'+new URLSearchParams({id:row.id});else if(row.coordinate)img.src='/api/image?'+query(row,row.coordinate,'left');card.append(img);const body=item('div','card-body');body.append(item('div','card-name',row.environment_id+' / '+row.scene_id));const status=row.accepted?'Accepted':row.qualified?'Qualified · review pending':$('#gallery-kind').value==='candidates'?'Scouted · not a full sweep':'Complete · gates pending';body.append(item('div','card-meta',status));const d=row.depth||{};body.append(item('div','card-meta',`Depth ${fmt(d.depth_q50_m)} m · within 2 m ${pct(d.within_2m_fraction)}`));if(row.coordinate)body.append(item('div','card-meta',`P${row.coordinate.power}% · ${row.coordinate.exposure} µs · G${row.coordinate.gain} dB`));card.append(body);card.onclick=()=>inspect(row);gallery.append(card);});if(!rows.length)gallery.append(item('div','empty','No scenes in this view yet. Progress updates automatically.'));$('#page-label').textContent=rows.length?`${start+1}–${Math.min(start+state.size,rows.length)} of ${rows.length}`:'0 scenes';$('#previous').disabled=state.page===0;$('#next').disabled=start+state.size>=rows.length;$('#scene-total').textContent=`${state.catalog.scenes.length} captured · ${state.catalog.candidates.length} scouted`;}
function svg(tag,attrs={},text){const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n;}
function charts(){const rows=state.catalog.scenes.length?state.catalog.scenes:state.catalog.candidates,features=rows.map(r=>r.depth||{}).filter(d=>Number.isFinite(d.depth_q50_m));const real=state.catalog.reference_bins.counts||[],total=real.reduce((a,b)=>a+b,0);const edges=[0,1,2,3,4,5,Infinity],counts=Array(6).fill(0);features.forEach(d=>{for(let i=0;i<6;i++)if(d.depth_q50_m>=edges[i]&&d.depth_q50_m<edges[i+1])counts[i]++;});const h=svg('svg',{viewBox:'0 0 570 255',role:'img','aria-label':'Real and pilot median-depth distributions'});for(let j=0;j<5;j++){const y=210-j*45;h.append(svg('line',{x1:48,y1:y,x2:560,y2:y,stroke:'#304354'}));h.append(svg('text',{x:4,y:y+4,fill:'#a9bdca','font-size':11},j*15+'%'));}for(let i=0;i<6;i++){const x=60+i*82;for(const[k,v]of [[0,total?real[i]/total:0],[1,features.length?counts[i]/features.length:0]])h.append(svg('rect',{x:x+k*25,y:210-v*300,width:22,height:v*300,fill:k?'#f2cda8':'#87d9c4'}));h.append(svg('text',{x:x+22,y:237,fill:'#a9bdca','font-size':12,'text-anchor':'middle'},['<1','1–2','2–3','3–4','4–5','≥5'][i]));}$('#histogram').replaceChildren(h);const s=svg('svg',{viewBox:'0 0 570 255',role:'img','aria-label':'Pilot median depth and foreground within two meters'});const max=Math.max(7,...features.map(d=>d.depth_q50_m));for(let j=0;j<5;j++){const y=210-j*45;s.append(svg('line',{x1:48,y1:y,x2:560,y2:y,stroke:'#304354'}));s.append(svg('text',{x:4,y:y+4,fill:'#a9bdca','font-size':11},j*25+'%'));}features.forEach(d=>{if(Number.isFinite(d.within_2m_fraction))s.append(svg('circle',{cx:48+d.depth_q50_m/max*500,cy:210-d.within_2m_fraction*180,r:4,fill:'#87d9c4',opacity:.6}));});for(let i=0;i<8;i++)s.append(svg('text',{x:48+i/7*500,y:237,fill:'#a9bdca','font-size':11,'text-anchor':'middle'},fmt(max*i/7,1)));$('#scatter').replaceChildren(s);}
async function refresh(){try{const data=await get('/api/catalog');state.catalog=data;$('#campaign-title').textContent=`${data.authorized_limit} authorized scenes`;$('#scope-note').textContent=`The current authorized dataset contains at most ${data.authorized_limit} accepted scenes.`;$('#state').textContent=data.state;$('#qualified').textContent=data.counts.qualified+' / '+data.authorized_limit;$('#reviewed').textContent=data.counts.visually_reviewed;$('#accepted').textContent=data.counts.accepted;$('#remaining').textContent=data.counts.campaign_remaining.toLocaleString();$('#remaining-note').textContent=`Toward proposed ${data.campaign_total.toLocaleString()}-scene total`;const reviewIssues=data.review_receipt?.issues||[];$('#review-note').hidden=!reviewIssues.length;$('#review-note').textContent=reviewIssues.length?'Review receipt is missing or stale; no scenes are counted as accepted.':'';$('#updated').textContent=data.updated_at||'';$('#progress-fill').style.width=Math.min(100,100*data.counts.qualified/data.authorized_limit)+'%';$('#timing').textContent=Number.isFinite(data.timing.mean_scene_seconds)?`Mean qualified-scene time ${fmt(data.timing.mean_scene_seconds,1)} s · ETA ${fmt(data.timing.eta_seconds/60,1)} min`:'Waiting for measured scene timing.';$('#diagnostics').textContent=JSON.stringify({per_environment:data.per_environment,discovery:data.discovery,warnings:data.warnings,review_receipt:data.review_receipt},null,2);const selected=$('#map-filter').value;const maps=[...new Set([...data.scenes,...data.candidates].map(r=>r.environment_id))].sort();$('#map-filter').replaceChildren(new Option('All maps',''),...maps.map(m=>new Option(m,m)));$('#map-filter').value=maps.includes(selected)?selected:'';drawGallery();charts();}catch(e){$('#state').textContent='Viewer data unavailable';$('#timing').textContent=e.message;}}
function options(id,values,current){$(id).replaceChildren(...values.map(v=>new Option(String(v),String(v))));$(id).value=String(current);}
function clearInspector(){
 state.serial++;
 if(state.controller)state.controller.abort();
 state.controller=null;state.scene=null;state.record=null;state.pairs=[];state.pair=-1;
 for(const eye of ['left','right']){$('#'+eye+'-image').removeAttribute('src');$('#'+eye+'-stats').textContent='';}
 $('#sample-status').textContent='';$('#pair-position').textContent='';$('#provenance').textContent='';
 for(const id of ['#power','#exposure','#gain'])$(id).replaceChildren();
 $('#previous-pair').disabled=true;$('#next-pair').disabled=true;
}
function closeInspector(){clearInspector();if($('#inspector').open)$('#inspector').close();}
function inspectorActive(row,serial,controller){return $('#inspector').open&&state.scene===row&&state.serial===serial&&!controller.signal.aborted;}
async function inspect(row){
 clearInspector();state.scene=row;const serial=state.serial,controller=new AbortController();state.controller=controller;
 $('#inspect-title').textContent=row.scene_id;$('#inspect-map').textContent=row.environment_id;
 if(!$('#inspector').open)$('#inspector').showModal();
 $('#inspect-stops').value=$('#display-stops').value;
 if($('#gallery-kind').value==='candidates'){
  $('#sweep-controls').hidden=true;$('.sweep-nav').hidden=true;$('#right-figure').hidden=true;
  $('#left-image').src='/api/scout-image?'+new URLSearchParams({id:row.id});
  $('#left-stats').textContent='Scout preview only. Not a completed or accepted full sweep; display convention is recorded in scout provenance.';
  $('#sample-status').textContent='Scouting geometry';$('#provenance').textContent=JSON.stringify(row,null,2);return;
 }
 $('#sweep-controls').hidden=false;$('.sweep-nav').hidden=false;$('#right-figure').hidden=false;
 try{
  const record=await get('/api/scene?'+new URLSearchParams({id:row.id}),controller.signal);
  if(!inspectorActive(row,serial,controller))return;
  state.record=record;const r=record,s=r.schedule;
  options('#power',s.light_levels_percent,row.coordinate.power);options('#exposure',s.exposures_us,row.coordinate.exposure);options('#gain',s.gains_db||[s.gain_db],row.coordinate.gain);
  state.pairs=[...new Map(r.captures.map(c=>{const p={power:c.power_percent,exposure:c.exposure_us,gain:c.gain_db??s.gain_db};return[JSON.stringify(p),p];})).values()].sort((a,b)=>a.power-b.power||a.exposure-b.exposure||a.gain-b.gain);
  $('#provenance').textContent=JSON.stringify({pose:r.pose,pose_provenance:r.pose_provenance,capture_policy:r.capture_policy,sweep_quality:r.sweep_quality,visual_quality:r.visual_quality,temporal_qa:r.temporal_qa,parent_checkpoint_contract:r.parent_checkpoint_contract,parent_checkpoint_identity:r.parent_checkpoint_identity,gain_response_model:r.gain_response_model},null,2);
  await sample();
 }catch(e){if(inspectorActive(row,serial,controller))$('#sample-status').textContent=e.message;}
}
async function sample(){
 const row=state.scene,controller=state.controller;
 if(!row||!state.record||!controller||!$('#inspector').open||controller.signal.aborted)return;
 const serial=++state.serial,c={power:+$('#power').value,exposure:+$('#exposure').value,gain:+$('#gain').value};
 state.pair=state.pairs.findIndex(p=>p.power===c.power&&p.exposure===c.exposure&&p.gain===c.gain);
 $('#pair-position').textContent=`${state.pair+1} / ${state.pairs.length} stereo pairs`;
 $('#previous-pair').disabled=state.pair<=0;$('#next-pair').disabled=state.pair>=state.pairs.length-1;
 const p=query(row,c);p.set('stops',$('#inspect-stops').value);
 for(const eye of ['left','right']){$('#'+eye+'-image').removeAttribute('src');$('#'+eye+'-stats').textContent='';}
 $('#sample-status').textContent='Loading original RAW statistics…';
 try{
  const result=await get('/api/sample?'+p,controller.signal);
  if(!inspectorActive(row,serial,controller))return;
  for(const eye of ['left','right']){
   const q=new URLSearchParams(p);q.set('eye',eye);$('#'+eye+'-image').src='/api/image?'+q;
   const s=result.eyes[eye].stats;
   $('#'+eye+'-stats').textContent=`${eye} · min/median/p99/max ${[s.quantiles_dn[0],s.quantiles_dn[2],s.quantiles_dn[3],s.quantiles_dn[4]].map(v=>fmt(v,0)).join(' / ')} DN · ==65535 ${pct(s.clipped_fraction)} · ≤64 DN ${pct(s.le64_dn_fraction)}`;
  }
  $('#sample-status').textContent=`P${c.power}% · exposure ${c.exposure} µs · gain ${c.gain} dB · display ${$('#inspect-stops').value} stops. Original RGGB uint16.`;
 }catch(e){if(inspectorActive(row,serial,controller))$('#sample-status').textContent=e.message;}
}
function movePair(delta){const p=state.pairs[state.pair+delta];if(!p)return;$('#power').value=p.power;$('#exposure').value=p.exposure;$('#gain').value=p.gain;sample();}
$('#previous').onclick=event=>{if(!state.catalog)return;event.preventDefault();state.page--;drawGallery();};$('#next').onclick=event=>{if(!state.catalog)return;event.preventDefault();state.page++;drawGallery();};for(const id of ['#gallery-kind','#map-filter','#search'])$(id).addEventListener(id==='#search'?'input':'change',()=>{state.page=0;drawGallery();});$('#display-stops').onchange=()=>drawGallery();for(const id of ['#power','#exposure','#gain'])$(id).onchange=sample;$('#inspect-stops').onchange=()=>{$('#display-stops').value=$('#inspect-stops').value;drawGallery();sample();};$('#previous-pair').onclick=()=>movePair(-1);$('#next-pair').onclick=()=>movePair(1);$('#close').onclick=closeInspector;$('#inspector').addEventListener('cancel',event=>{event.preventDefault();closeInspector();});$('#inspector').addEventListener('close',()=>{if(!$('#inspector').open)clearInspector();});refresh();setInterval(refresh,15000);
</script></html>'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True)
    parser.add_argument('--reference', default=str(DEFAULT_REFERENCE))
    parser.add_argument('--bind', required=True)
    parser.add_argument('--port', type=int, default=8781)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    store = PilotStore(args.root, args.reference)
    server = ThreadingHTTPServer((args.bind,args.port), handler_for(store))
    print(f'Pilot viewer: http://{args.bind}:{args.port}/', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
