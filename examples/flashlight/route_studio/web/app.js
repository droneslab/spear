/*
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
*/
'use strict';

(() => {
  const $ = (id) => document.getElementById(id);
  const states = {
    proposed: { label: 'Proposed', color: '#8a9ba8', dash: [5, 5] },
    selected: { label: 'Selected', color: '#f2c266', dash: [] },
    validated: { label: 'Validated', color: '#7fc7bb', dash: [8, 3] },
    approved: { label: 'Approved', color: '#72c69b', dash: [] },
    queued: { label: 'Queued', color: '#8bbfed', dash: [2, 4] },
    collecting: { label: 'Collecting', color: '#8bbfed', dash: [9, 3] },
    complete: { label: 'Complete', color: '#bfabe9', dash: [] },
    legacy_unapproved: { label: 'Original', color: '#aa99a0', dash: [6, 4] },
    rejected: { label: 'Rejected', color: '#c87878', dash: [2, 7] }
  };
  const state = {
    maps: [], routes: [], jobs: [], active_job: null, map: null, focused: null,
    selected: new Set(), filters: new Set(Object.keys(states).filter((key) => key !== 'rejected')),
    documents: new Map(), images: new Map(), currentTime: 0, playing: false, speed: 1,
    tool: 'pan', constraints: { start: null, heading_deg: 0, waypoints: [] },
    viewport: { x: 0, y: 0, scale: 12 }, mapSize: { width: 800, height: 440 },
    generation: 0, refreshing: false, ready: false, previewUrl: '', previewMetadata: null,
    pendingRequests: new Set(), tickTime: 0, eventTimer: null,
    initialRoute: new URLSearchParams(window.location.search).get('route'), initialRouteApplied: false
  };
  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[character]));
  const finite = (value, fallback = 0) => Number.isFinite(Number(value)) ? Number(value) : fallback;
  const number = (value, digits = 1) => value !== undefined && value !== null && Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : '—';
  const title = (value) => String(value || '').replaceAll('_', ' ').replace(/\b\w/g, (character) => character.toUpperCase());
  const routeState = (route) => route?.state === 'completed' ? 'complete' : (route?.state || 'proposed');
  const routeName = (route) => route.name || route.title || String(route.id).replace(/^(route|candidate)[-_]?/i, 'Route ');
  const currentRoute = () => state.routes.find((route) => route.id === state.focused);
  const routeDocument = (route) => state.documents.get(route?.id) || route?.document || null;
  const samples = (route) => routeDocument(route)?.samples || routeDocument(route)?.route?.samples || [];
  const fps = (route) => finite(routeDocument(route)?.sample_rate_hz || routeDocument(route)?.fps || routeDocument(route)?.config?.fps || route?.preview?.fps, 10);
  const routeDuration = (route) => finite(route?.metrics?.duration_seconds ?? route?.metrics?.duration_s ?? routeDocument(route)?.duration_seconds, samples(route).length ? samples(route).length/fps(route) : 60);
  const metric = (route, ...keys) => keys.map((key) => route?.metrics?.[key] ?? routeDocument(route)?.metrics?.[key] ?? route?.[key]).find((value) => value !== undefined && value !== null);
  const floorHeight = (layer) => layer?.mean_floor_m ?? layer?.height_m ?? (Number.isFinite(layer?.min_floor_m) && Number.isFinite(layer?.max_floor_m) ? (layer.min_floor_m + layer.max_floor_m)/2 : undefined);
  const overview = () => $('floor-select').value === 'all';
  const activeLayer = () => state.map?.layers?.find((layer) => String(layer.id) === $('floor-select').value) || state.map?.layers?.[0];

  function toast(message, error = false) {
    const element = document.createElement('div');
    element.className = `toast${error ? ' error' : ''}`;
    element.textContent = message;
    $('toasts').append(element);
    setTimeout(() => element.remove(), error ? 9000 : 5000);
  }

  async function request(path, body) {
    const options = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const response = await fetch(path, options);
    if (!response.ok) {
      let error;
      try { error = await response.json(); } catch { error = { detail: response.statusText }; }
      throw new Error(typeof error.detail === 'string' ? error.detail : JSON.stringify(error.detail || error.error || error));
    }
    return response.status === 204 ? {} : response.json();
  }

  async function action(path, body = {}, message = 'Request accepted') {
    if (state.pendingRequests.has(path)) return;
    state.pendingRequests.add(path);
    updateActions();
    try {
      const result = await request(path, body);
      toast(message);
      await refreshState();
      if (state.focused) await loadRoute(state.focused, true);
      return result;
    } catch (error) {
      toast(error.message, true);
    } finally {
      state.pendingRequests.delete(path);
      updateActions();
    }
  }

  function nativePassed(route) {
    const validation = route?.validation || routeDocument(route)?.validation || {};
    const passed = validation.passed === true || ['passed', 'valid', 'accepted'].includes(validation.status);
    const native = validation.native === true || (validation.native && typeof validation.native === 'object' && validation.native.passed === true) || /native/i.test([validation.kind, validation.source, validation.method].join(' '));
    return Boolean(passed && native);
  }

  function normalizeMap(map) {
    if (!map) return null;
    return {
      ...map,
      resolution_m: finite(map.resolution_m || map.config?.resolution_m, 0.1),
      origin_xy_m: map.origin_xy_m || map.origin_m || [0, 0],
      shape: map.shape || map.shape_hw || [1, 1],
      layers: map.layers || []
    };
  }

  async function refreshState() {
    if (state.refreshing) return;
    state.refreshing = true;
    try {
      const next = await request('/api/state');
      state.storage = next.storage;
      state.maps = next.maps || [];
      state.routes = (next.routes || []).map((route) => ({ ...route, id: String(route.id) }));
      state.jobs = next.jobs || [];
      let numberAssigned = 0;
      for (const route of [...state.routes].reverse()) {

        if (!route.name) {
          route.name = 'Route ' + String(++numberAssigned).padStart(2,'0');
        }
      }
      state.active_job = next.active_job;
      for (const route of state.routes) if (route.document) state.documents.set(route.id, route.document);
      for (const id of state.selected) if (!state.routes.some((route) => route.id === id)) state.selected.delete(id);
      if (state.focused && !currentRoute()) state.focused = null;
      if (state.focused && routeDocument(currentRoute())?.sha256 && routeDocument(currentRoute()).sha256 !== currentRoute().sha256) state.documents.delete(state.focused);
      updateMapOptions();
      const available = state.maps.filter((map) => environmentOf(map) === $('environment').value);
      if (!state.map && available.length) {
        const query = new URLSearchParams(window.location.search);
        const requested = available.find(map => map.id === query.get('map'));
        await loadMap((requested || available[0]).id);
        const layer = query.get('layer');
        if (requested && requested.layers.some(item => String(item.id) === layer)) {
          $('floor-select').value = layer;
          updateFloor();
        }
      }
      const initial = !state.initialRouteApplied && state.routes.find((route) => route.id === state.initialRoute);
      if (initial) {
        state.initialRouteApplied = true;
        $('environment').value = environmentOf(initial) || $('environment').value;
        updateMapOptions();
        if (state.map?.id !== initial.map_id) await loadMap(initial.map_id);
        const layer = initial.layer_id ?? initial.config?.layer;
        if (layer !== undefined) { $('floor-select').value = String(layer); updateFloor(); }
        await focusRoute(initial.id);
        showMode('review');
      }
      $('connection').className = 'connection live';
      $('connection').innerHTML = '<i></i>Workspace online';
      $('updated-at').textContent = `Updated ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
      $('notice').hidden = true;
      state.ready = true;
      renderRoutes();
      renderInspector();
      renderJobs();
      if (state.focused && !state.documents.has(state.focused)) await loadRoute(state.focused);
      drawMap();
      drawChart();
    } catch (error) {
      $('connection').className = 'connection offline';
      $('connection').innerHTML = '<i></i>Reconnecting';
      $('notice').hidden = false;
      $('notice').textContent = `The workspace is unavailable: ${error.message}. Retrying automatically.`;
      $('notice').className = 'notice error';
    } finally {
      state.refreshing = false;
    }
  }

  function environmentOf(map) {
    return String(map.environment || map.environment_id || '').toLowerCase().replace(/^.*\//, '').replace(/\.umap$/, '').replace(/[^a-z]/g, '').replace(/^(.*?)(sewer|museum|mall).*$/, '$2');
  }

  function updateMapOptions() {
    const maps = state.maps.filter((map) => environmentOf(map) === $('environment').value);
    const value = state.map?.id || $('map-select').value;
    $('map-select').innerHTML = maps.length ? maps.map((map) => `<option value="${escapeHtml(map.id)}">${escapeHtml(map.name || String(map.id).replace(/_/g, ' '))}</option>`).join('') : '<option value="">No map built</option>';
    if (maps.some((map) => String(map.id) === String(value))) $('map-select').value = value;
    $('build-map-empty').textContent = `Build ${title($('environment').value)} map`;
    const building = state.jobs.some((job) => job.kind === 'map' && ['running', 'queued', 'pending'].includes(job.status) && job.arguments?.environment === $('environment').value);
    $('build-map').disabled = building;
    $('build-map-empty').disabled = building;
    $('build-map-empty').textContent = building ? 'Map build in progress…' : `Build ${title($('environment').value)} map`;
    $('generate-submit').disabled = !state.map;
  }

  async function loadMap(id) {
    const generation = ++state.generation;
    try {
      const map = normalizeMap(await request(`/api/maps/${encodeURIComponent(id)}`));
      if (generation !== state.generation) return;
      pause();
      state.focused = null;
      state.selected.clear();
      state.map = map;
      renderInspector();
      drawChart();
      state.constraints = { start: null, heading_deg: 0, waypoints: [] };
      $('map-select').value = id;
      $('floor-select').innerHTML = map.layers.length ? map.layers.map((layer, index) => `<option value="${escapeHtml(layer.id)}">${escapeHtml(layer.name || `Floor ${index + 1} · ${number(floorHeight(layer), 2)} m`)}</option>`).join('') : '<option value="">No floor layers</option>';
      if (map.layers[0]?.files?.overview) {
        $('floor-select').prepend(new Option('All levels · overview', 'all'));
        $('floor-select').value = 'all';
      }
      $('map-resolution').textContent = `${number(map.resolution_m*100, 1)} cm / cell`;
      $('map-extent').textContent = `${number(map.shape[1]*map.resolution_m, 1)} × ${number(map.shape[0]*map.resolution_m, 1)} m`;
      $('map-heading').textContent = `${title($('environment').value)} floor map`;
      $('map-empty').hidden = true;
      updateFloor();
      fitMap();
      renderRoutes();
      updateConstraints();
    } catch (error) { toast(`Map could not load: ${error.message}`, true); }
  }

  function updateFloor() {
    renderRun();
    const layer = activeLayer();
    for (const id of ['layer-floor','layer-clearance']) {
      $(id).disabled = overview();
      if (overview()) $(id).checked = false;
    }
    if (overview()) $('layer-occupancy').checked = true;
    $('floor-label').textContent = overview() ? 'All levels · select a height band to plan' : layer ? `${layer.name || `Floor ${state.map.layers.indexOf(layer) + 1}`} · Z ${number(floorHeight(layer), 2)} m` : 'No floor layer';
    loadTiles();
    renderRoutes();
    drawMap();
  }

  function loadTiles() {
    if (!state.map || !activeLayer()) return;
    const mapId = state.map.id;
    const layerId = activeLayer().id;
    for (const kind of overview() ? ['overview'] : ['occupancy', 'elevation', 'clearance']) {
      const key = `${mapId}/${layerId}/${kind}`;
      if (state.images.has(key)) continue;
      const image = new Image();
      state.images.set(key, image);
      image.onload = () => drawMap();
      image.onerror = () => { image.datasetFailed = true; drawMap(); };
      image.src = `/api/maps/${encodeURIComponent(mapId)}/tiles/${encodeURIComponent(layerId)}/${kind}.png`;
    }
  }

  function mapRoutes() {
    return state.routes.filter((route) => {
      const document = routeDocument(route);
      const layer = route.layer_id ?? route.floor_layer_id ?? route.config?.layer ?? document?.validation?.map_layer;
      const environmentMatch = state.map ? route.map_id === state.map.id : environmentOf(route) === $('environment').value;
      return environmentMatch && (overview() || layer === undefined || String(layer) === String(activeLayer()?.id)) && (state.filters.has(routeState(route)) || state.filters.has('selected') && state.selected.has(route.id));
    });
  }

  function visibleRoutes() {
    const search = $('route-search').value.toLowerCase().trim();
    return mapRoutes().filter((route) => !search || `${routeName(route)} ${route.id} ${routeState(route)}`.toLowerCase().includes(search)).sort((a, b) => {
      if ($('route-sort').value === 'distance') return finite(metric(b, 'distance_m', 'length_m')) - finite(metric(a, 'distance_m', 'length_m'));
      if ($('route-sort').value === 'newest') return String(b.created_utc || b.created_at || b.id).localeCompare(String(a.created_utc || a.created_at || a.id));
      return finite(metric(b, 'score', 'total_score', 'quality_score')) - finite(metric(a, 'score', 'total_score', 'quality_score'));
    });
  }

  function points(route) {
    if (!samples(route).length && route?.polyline?.length) return route.polyline.map((point) => [finite(point[0]), finite(point[1])]);
    return samples(route).map((sample) => {
      const location = sample.pose?.location || sample.location || sample.position_cm;
      if (Array.isArray(location)) return [finite(location[0])/100, finite(location[1])/100];
      if (location) return [finite(location.x ?? location.X)/100, finite(location.y ?? location.Y)/100];
      const position = sample.position_m || sample.xy_m;
      return position ? [finite(position[0]), finite(position[1])] : null;
    }).filter(Boolean);
  }

  function sparkline(route) {
    const path = points(route);
    if (path.length < 2) return '';
    const xs = path.map((point) => point[0]);
    const ys = path.map((point) => point[1]);
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0.01);
    const x0 = (Math.min(...xs) + Math.max(...xs))/2;
    const y0 = (Math.min(...ys) + Math.max(...ys))/2;
    const positions = path.filter((_, index) => index % Math.max(1, Math.floor(path.length/45)) === 0).map((point) => `${29 + (point[0] - x0)/span*42},${13 - (point[1] - y0)/span*20}`).join(' ');
    return `<svg class="route-card-spark" viewBox="0 0 58 26" aria-hidden="true"><polyline points="${positions}" fill="none" stroke="${states[routeState(route)]?.color || states.proposed.color}" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }

  function renderRoutes() {
    const routes = visibleRoutes();
    $('route-count').textContent = routes.length;
    for (const button of $('state-filters').children) {
      button.classList.toggle('active', state.filters.has(button.dataset.state));
      button.setAttribute('aria-pressed', String(state.filters.has(button.dataset.state)));
    }
    if (overview() && !routes.length) {
      $('route-list').innerHTML = '<div class="empty-state"><h3>Explore all levels</h3><p>Choose a floor layer to place pins and generate routes. Earlier routes are under their original map revision.</p></div>';
    } else if (!routes.length) {
      $('route-list').innerHTML = `<div class="empty-state"><span class="empty-glyph" aria-hidden="true">⌁</span><h3>${state.routes.length ? 'No matching routes' : 'Your next sequence starts here'}</h3><p>${state.routes.length ? 'Adjust the state filters, environment, or search to see more routes.' : 'Build a floor map, then generate a set of camera routes to compare.'}</p></div>`;
    } else {
      $('route-list').innerHTML = routes.map((route) => {
        const key = routeState(route);
        const info = states[key] || states.proposed;
        const check = openJob('validate',route.id);
        const tag = check ? (check.status === 'queued' ? 'Validation queued' : 'Validating…') : route.validation?.error ? 'Check failed' : route.shortlisted ? 'Shortlisted' : '';
        const score = metric(route, 'score', 'total_score', 'quality_score');
        return `<article class="route-card${state.focused === route.id ? ' focused' : ''}" data-route="${escapeHtml(route.id)}" tabindex="0" aria-label="Inspect ${escapeHtml(routeName(route))}" ${state.focused === route.id ? 'aria-current="true"' : ''}><input type="checkbox" data-select-route="${escapeHtml(route.id)}" aria-label="Select ${escapeHtml(routeName(route))}" ${state.selected.has(route.id) ? 'checked' : ''}><div class="route-card-top"><h3>${escapeHtml(routeName(route))}</h3><span class="route-score">${score === undefined ? '' : number(score, 2)}</span></div><div class="route-card-meta"><span>${number(metric(route, 'distance_m', 'length_m'), 1)} m</span><span>${number(routeDuration(route), 0)} s</span><span>${number(metric(route, 'mean_speed_mps', 'speed_mean_mps', 'average_speed_mps'), 2)} m/s</span></div><div class="route-card-bottom"><span><span class="state-badge" style="--state-color:${info.color}">${escapeHtml(info.label)}</span>${tag ? '<br><span class="native-tag">' + tag + '</span>' : ''}${route.preview?.status === 'complete' ? '<br><span class="preview-ready">▷ Preview ready</span>' : ''}</span>${sparkline(route)}</div></article>`;
      }).join('');
    }
    const selected = state.selected.size;
    $('compare').disabled = selected !== 2;
    $('selection-count').textContent = `${selected} selected`;
    const checked = routes.filter((route) => state.selected.has(route.id)).length;
    $('select-all').checked = routes.length > 0 && checked === routes.length;
    $('select-all').indeterminate = checked > 0 && checked < routes.length;
    $('queue-selected').disabled = !state.routes.some((route) => state.selected.has(route.id) && routeState(route) === 'approved' && nativePassed(route));
    drawMap();
  }

  async function loadRoute(id, refresh = false) {
    if (!refresh && state.documents.has(id)) return;
    try {
      const detail = await request(`/api/routes/${encodeURIComponent(id)}`);
      const document = detail.document || detail.route || detail;
      state.documents.set(id, document);
      const index = state.routes.findIndex((route) => route.id === id);
      if (index !== -1) state.routes[index] = { ...state.routes[index], ...detail, id, document };
      if (state.focused === id) {
        renderInspector();
        updatePlayback();
        drawMap();
        drawChart();
      }
    } catch (error) { toast(`Route could not load: ${error.message}`, true); }
  }

  async function focusRoute(id) {
    if (state.focused !== id) {
      pause();
      state.currentTime = 0;
      state.previewMetadata = null;
    }
    state.focused = id;
    renderRoutes();
    renderInspector();
    updatePlayback();
    drawChart();
    await loadRoute(id);
    if (mode() === 'review' && id === state.focused) fitRoute();
  }

  function renderInspector() {
    const route = currentRoute();
    window.document.body.classList.toggle('has-focus',Boolean(route));
    $('inspector-empty').hidden = Boolean(route);
    $('inspector-content').hidden = !route;
    $('inspector-state').hidden = !route;
    $('fit-route').disabled = !route;
    $('inspector-title').textContent = route ? routeName(route) : 'No route selected';
    $('frustum-note').hidden = !route;
    const fov = routeDocument(route)?.fov_x_deg || route?.fov_x_deg;
    $('frustum-note').textContent = fov ? `Viewing cone: ${number(fov, 1)}° horizontal` : 'Viewing cone: 70° horizontal · display approximation';
    if (!route) {
      setPreview(null);
      updateActions();
      return;
    }
    const key = routeState(route);
    $('inspector-state').textContent = states[key]?.label || title(key);
    $('inspector-state').style.setProperty('--state-color', (states[key] || states.proposed).color);
    $('route-description').textContent = route.id + (route.shortlisted ? ' · Shortlisted' : '');
    const motion = motionSeries(route);
    const calculatedDistance = motion.positions.reduce((total, point, index, all) => index ? total + Math.hypot(point[0] - all[index - 1][0], point[1] - all[index - 1][1], finite(point[2]) - finite(all[index - 1][2])) : 0, 0);
    const metrics = [
      [metric(route, 'distance_m', 'length_m') ?? (motion.positions.length ? calculatedDistance : undefined), 'm', 'Path length', 1],
      [routeDuration(route), 's', 'Duration', 0],
      [metric(route, 'mean_speed_mps', 'speed_mean_mps', 'average_speed_mps') ?? (motion.positions.length ? calculatedDistance/routeDuration(route) : undefined), 'm/s', 'Average speed', 2],
      [metric(route, 'max_yaw_rate_deg_s', 'max_turn_rate_deg_s', 'yaw_rate_max_deg_s', 'max_angular_speed_deg_s') ?? (motion.turn.length ? Math.max(...motion.turn) : undefined), '°/s', 'Peak turn rate', 1],
      [metric(route, 'min_clearance_m', 'clearance_min_m', 'minimum_clearance_m') ?? (motion.clearance.some(Number.isFinite) ? Math.min(...motion.clearance.filter(Number.isFinite)) : undefined), 'm', 'Extra rig clearance', 2],
      [metric(route, 'min_turn_radius_m', 'turn_radius_min_m'), 'm', 'Minimum turn radius', 2],
      [metric(route, 'max_accel_mps2', 'accel_max_mps2'), 'm/s²', 'Peak acceleration', 2],
      [metric(route, 'max_yaw_accel_deg_s2', 'yaw_accel_max_deg_s2'), '°/s²', 'Peak yaw acceleration', 1],
      [metric(route, 'score', 'total_score', 'quality_score'), '', 'Route score', 2]
    ];
    $('route-metrics').innerHTML = metrics.map(([value, unit, label, digits]) => `<div><div class="metric-value">${number(value, digits)}<small>${unit}</small></div><div class="metric-label">${label}</div></div>`).join('');
    const validation = route.validation || {};
    const pass = nativePassed(route);
    const failure = validation.passed === false || ['failed', 'rejected', 'error'].includes(validation.status);
    $('validation-status').className = `validation-status${pass ? ' pass' : failure ? ' fail' : ''}`;
    const validationText = pass ? '✓ Native collision check passed' : failure ? '× Native validation did not pass' : ['running', 'queued', 'pending'].includes(validation.status) ? '◷ Native validation in progress' : '○ Native validation required';
    $('validation-status').innerHTML = `<span>${validationText}</span>${validation.message || validation.reason || validation.error ? `<span>${escapeHtml(validation.message || validation.reason || validation.error)}</span>` : ''}`;
    const scout = route.visual_scout;
    const components = route.score_components || {};
    $('native-scout').innerHTML = scout ? `<h3>Native visual scout</h3><p><strong>${scout.passed_samples ?? '—'} / ${scout.samples?.length ?? '—'}</strong> observable samples · <strong>${number(scout.mean_feature_count ?? metric(route, 'scout_features_mean'), 0)}</strong> mean corner features</p><div class="score-components">${[['smoothness','Smoothness'],['exploration','Exploration'],['clearance','Clearance'],['texture','Texture'],['depth_parallax','Depth relief proxy']].map(([key,label]) => `<div><span>${label}</span><i><b style="width:${Math.max(0, Math.min(1, finite(components[key])))*100}%"></b></i><span>${number(components[key],2)}</span></div>`).join('')}</div><p class="scout-scope">Depth relief is an approximation of scene structure. Sampled scouting and its score do not establish SLAM suitability.</p>` : '<h3>Visual content</h3><p>Texture and depth metrics will appear after native scouting.</p>';
    const document = routeDocument(route) || {};
    const provenance = [ ['Route ID', route.id], ['Route file', route.document_path || '—'], ...(route.dataset_path ? [['Dataset', route.dataset_path]] : []), ['Map ID', route.map_id], ['Samples', document.samples?.length || route.sample_count || '—'], ['Sample rate', `${number(fps(route), 0)} Hz`], ['Nominal camera height', `${number(document.camera_height_m || document.config?.camera_height_m || 1, 2)} m`], ['Created', route.created_at || route.created_utc || '—'] ];
    $('route-provenance').innerHTML = provenance.map(([key, value]) => `<dt>${key}</dt><dd>${escapeHtml(value)}</dd>`).join('');
    $('route-json').href = `/api/routes/${encodeURIComponent(route.id)}`;
    setPreview(route.preview);
    updateActions();
  }

  function updateActions() {
    const route = currentRoute();
    const key = routeState(route);
    const busy = Boolean(route && [...state.pendingRequests].some((path) => path.includes(`/routes/${encodeURIComponent(route.id)}/`)));
    const terminal = ['queued', 'complete', 'rejected', 'collecting', 'running'].includes(key);
    const checking = route && openJob('validate',route.id);
    const waitingPreview = route && openJob('preview',route.id);
    let reason = '';
    if (route && checking) {
      const {stage,completed,total} = jobStats(checking);
      reason = checking.status === 'queued' ? 'Validation queued. Approval unlocks after it passes.' : stage + (total ? ' · ' + completed + '/' + total : '') + ' · Waiting for validation';
    } else if (route && terminal) reason = 'Route ' + title(key).toLowerCase();
    else if (key === 'approved') reason = 'Approved. Ready to queue.';
    else if (route && !nativePassed(route)) reason = route.validation?.error || 'Run validation to unlock approval. Preview is optional.';
    else if (route) reason = 'Validation passed. Preview is optional.';
    $('approval-reason').textContent = reason;
    $('validate-route').disabled = !route || busy || terminal || Boolean(checking);
    $('validate-route').textContent = checking ? title(checking.status) : nativePassed(route) ? 'Revalidate' : 'Validate';
    if (checking) {
      $('validation-status').textContent = reason;
      $('validation-status').className = 'validation-status';
    }
    $('preview-route').textContent = waitingPreview ? 'Preview ' + waitingPreview.status : route?.preview?.video_url ? 'Play preview' : 'Render preview';
    $('preview-route').disabled = !route || busy || Boolean(waitingPreview);
    $('preview-empty-action').disabled = $('preview-route').disabled;
    $('approve-route').disabled = !route || busy || terminal || Boolean(checking) || key === 'approved' || !nativePassed(route);
    $('approve-route').title = reason;
    $('approve-route').textContent = key === 'approved' ? '✓ Route approved' : 'Approve route';
    $('queue-route').disabled = !route || busy || key !== 'approved' || !nativePassed(route);
    $('reject-route').disabled = !route || busy || terminal;
    $('play').disabled = !route;
    $('previous-frame').disabled = !route;
    $('next-frame').disabled = !route;
  }

  function setPreview(preview) {
    const url = preview?.video_url || preview?.mp4_url || preview?.url || '';
    if (url !== state.previewUrl) {
      state.previewUrl = url;
      const video = $('preview-video');
      if (url) { video.src = url; video.load(); } else { video.removeAttribute('src'); video.load(); }
      if (preview?.metadata_url) {
        const metadataUrl = preview.metadata_url;
        request(metadataUrl).then((metadata) => {
          if (state.previewUrl === url) { state.previewMetadata = metadata; updatePlayback(); }
        }).catch(() => {});
      }
    }
    $('video-empty').hidden = Boolean(url);
    if (!url) {
      const pending = currentRoute() && openJob('preview',currentRoute().id);
      $('video-empty').querySelector('h3').textContent = pending ? (pending.status === 'queued' ? 'Preview queued' : 'Rendering preview') : 'Motion preview';
      $('video-empty').querySelector('p').textContent = preview?.error || (pending ? 'The preview will appear here when the managed job completes.' : 'Render a preview or play the route on the map.');
    }
  }

  function renderRun() {
    const run = state.jobs.find(job => job.kind === 'propose' && job.arguments.map_id === state.map?.id);
    $('run').hidden = !run || mode() !== 'plan';
    $('workspace-name').textContent = title($('environment').value);
    if (!run) return;
    const p = run.progress || {};
    const result = run.result || {};
    const ids = result.route_ids || [];
    const routes = state.routes.filter(route => ids.includes(route.id));
    const shortlist = routes.filter(route => route.shortlisted);
    const checks = state.jobs.filter(job => job.kind === 'validate' && shortlist.some(route => route.id === job.arguments.route_id));
    const active = checks.find(job => job.status === 'running');
    const pending = checks.filter(job => job.status === 'queued').length;
    const passed = shortlist.filter(nativePassed).length;
    const failed = shortlist.filter(route => route.validation?.error).length;
    const total = p.candidates ?? run.arguments.config.candidates ?? 30;
    const tried = p.attempted ?? 0;
    const kept = result.route_ids ? ids.length : p.accepted_count ?? 0;
    const done = run.status === 'complete';
    const layer = run.arguments.config.layer ?? run.arguments.config.layer_id ?? routes[0]?.layer_id;
    const floor = state.map.layers.find(item => String(item.id) === String(layer));
    const progress = active?.progress || {};
    const stages = {native_support:'Checking floor support', native_collision:'Checking clearance', visual_scout:'Scouting views'};
    const status = !done ? (run.status === 'running' ? 'Generating routes' : title(run.status)) :
      active ? (stages[progress.phase] || 'Starting Unreal') : pending ? 'Validation queued' : 'Generation complete';
    const stageCount = active && progress.total ? ' · ' + progress.completed + '/' + progress.total : '';
    $('run-stage').textContent = status + stageCount;
    $('run-summary').textContent = [floor?.name, tried + '/' + total + ' tried', kept + ' kept', (tried-kept) + ' rejected',
      shortlist.length ? passed + '/' + shortlist.length + ' validated' : '', failed ? failed + ' failed' : '', pending ? pending + ' queued' : ''].filter(Boolean).join('  ·  ');
    $('run-bar').max = done && shortlist.length ? shortlist.length : total;
    $('run-bar').value = done && shortlist.length ? passed + failed : tried;
    const link = $('run-results');
    link.hidden = !floor || (!overview() && floor.id === activeLayer()?.id);
    link.href = '?map=' + encodeURIComponent(state.map.id) + '&layer=' + encodeURIComponent(layer);
    const reasons = new Map();
    for (const {reason} of result.rejections || []) reasons.set(reason, (reasons.get(reason) || 0) + 1);
    const lines = Array.from(reasons, ([reason, count]) => escapeHtml(count + ' × ' + reason));
    if (run.error) lines.push(escapeHtml(run.error));
    for (const route of shortlist) {
      const check = checks.find(job => job.arguments.route_id === route.id);
      const label = route.validation?.error || (nativePassed(route) ? 'Validated' : title(check?.status || 'pending'));
      lines.push('<a href="?route=' + encodeURIComponent(route.id) + '">' + escapeHtml(routeName(route)) + '</a> · ' + escapeHtml(label));
    }
    const report = $('run-report');
    report.hidden = !lines.length;
    $('run-lines').innerHTML = lines.map(line => '<li>' + line + '</li>').join('');
  }


  function renderJobs() {
    renderRun();
    activity();
    renderCollections();
    const terminal = ['complete', 'completed', 'failed', 'cancelled', 'canceled', 'interrupted', 'error'];
    const live = state.jobs.filter((job) => !terminal.includes(job.status));
    const recent = state.jobs.filter((job) => terminal.includes(job.status));
    const jobs = [...live.filter(j => j.status === 'running'), ...live.filter(j => j.status !== 'running').reverse(), ...recent];
    $('queue-count').textContent = live.length;
    if (!jobs.length) {
      $('job-list').innerHTML = '<div class="queue-empty">Your queue is clear. Approve a route, then queue its sequence.</div>';
      return;
    }
    $('job-list').innerHTML = jobs.map((job, index) => {
      const progress = job.progress || {};
      const managed = progress.managed || job.result?.managed || {};
      const sequence = managed.sequences?.[managed.active_index ?? 0] || {};
      const completed = finite(progress.attempted ?? progress.completed ?? progress.queried_cells ?? sequence.committed_positions ?? managed.completed_positions ?? managed.committed_positions ?? managed.completed ?? job.completed, 0);
      const total = finite(progress.candidates ?? progress.total ?? sequence.requested_positions ?? managed.total_positions ?? managed.total ?? job.total, 0);
      const percent = total > 0 ? Math.min(100, completed/total*100) : finite(progress.percent ?? progress.progress_percent, 0);
      const running = ['running', 'active', 'pausing'].includes(job.status);
      const paused = ['paused', 'interrupted', 'failed'].includes(job.status) && job.kind === 'collect';
      const pending = ['queued', 'pending'].includes(job.status);
      const finished = terminal.includes(job.status);
      const matched = state.routes.find(r => r.id === job.arguments.route_id);
      const name = title(job.kind) + (matched ? ' · ' + routeName(matched) : '');
      const phase = job.error || progress.phase || progress.stage || managed.phase || managed.stage || job.phase || job.message || '';
      const runtime = finished && job.started_utc ? ' · ' + duration(jobStats(job).elapsed) : '';
      return `<div class="job-row"><span class="job-number">${String(index + 1).padStart(2, '0')}</span><div><div class="job-name">${escapeHtml(name)} <span class="job-status ${escapeHtml(job.status)}">· ${escapeHtml(title(job.status))}</span></div><div class="job-subtitle">${escapeHtml(job.route_id || job.arguments?.route_id || job.environment || job.arguments?.environment || job.id)}${phase ? ` · ${escapeHtml(phase)}` : ''}${runtime}</div></div><div class="job-progress"><span>${total ? `${completed} / ${total} ${job.kind === 'collect' || job.kind === 'collection' ? 'positions' : job.kind === 'propose' ? 'candidates' : 'steps'}` : escapeHtml(job.message || (finished ? title(job.status) : progress.queried_cells ? `${progress.queried_cells.toLocaleString()} cells queried · ${progress.pending_tiles || 0} pending tiles` : 'Waiting for a progress update'))}</span><div><i style="width:${finished && ['complete', 'completed'].includes(job.status) ? 100 : percent}%"></i></div></div><div class="job-controls"><button data-log="${escapeHtml(job.id)}">Details</button>${running && job.kind === 'collect' ? `<select data-pause-boundary="${escapeHtml(job.id)}" aria-label="Pause boundary"><option value="position">After position</option><option value="sequence">After sequence</option></select><button data-job-action="pause" data-job="${escapeHtml(job.id)}" type="button">Pause</button>` : ''}${paused ? `<button data-job-action="resume" data-job="${escapeHtml(job.id)}" type="button">Resume</button>` : ''}${pending ? `<button data-job-action="cancel" data-job="${escapeHtml(job.id)}" class="quiet danger" type="button">Cancel</button>` : ''}${job.log_url ? `<a href="${escapeHtml(job.log_url)}" target="_blank" rel="noopener">Log ↗</a>` : ''}</div></div>`;
    }).join('');
  }

  function worldToScreen(point) {
    return [state.mapSize.width/2 + (point[0] - state.viewport.x)*state.viewport.scale, state.mapSize.height/2 - (point[1] - state.viewport.y)*state.viewport.scale];
  }

  function screenToWorld(x, y) {
    return [state.viewport.x + (x - state.mapSize.width/2)/state.viewport.scale, state.viewport.y - (y - state.mapSize.height/2)/state.viewport.scale];
  }

  function fitBounds(bounds) {
    state.viewport.x = (bounds[0] + bounds[2])/2;
    state.viewport.y = (bounds[1] + bounds[3])/2;
    state.viewport.scale = Math.max(0.1, Math.min((state.mapSize.width - 80)/Math.max(bounds[2] - bounds[0], 1), (state.mapSize.height - 80)/Math.max(bounds[3] - bounds[1], 1)));
    drawMap();
  }

  function fitMap() {
    if (!state.map) { state.viewport = { x: 0, y: 0, scale: 20 }; drawMap(); return; }
    const map = state.map;
    const x = finite(map.origin_xy_m[0]) - map.resolution_m/2;
    const y = finite(map.origin_xy_m[1]) - map.resolution_m/2;
    fitBounds([x, y, x + map.shape[1]*map.resolution_m, y + map.shape[0]*map.resolution_m]);
  }

  function fitRoute() {
    const path = points(currentRoute());
    if (!path.length) return;
    const xs = path.map((point) => point[0]);
    const ys = path.map((point) => point[1]);
    fitBounds([Math.min(...xs) - 1, Math.min(...ys) - 1, Math.max(...xs) + 1, Math.max(...ys) + 1]);
  }

  function resizeCanvas(canvas) {
    const rect = canvas.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;
    const width = Math.round(rect.width*ratio);
    const height = Math.round(rect.height*ratio);
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    const context = canvas.getContext('2d');
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    return { context, width: rect.width, height: rect.height };
  }

  function niceGrid(scale) {
    const target = 65/scale;
    const exponent = Math.pow(10, Math.floor(Math.log10(target)));
    const value = target/exponent;
    return (value < 2 ? 1 : value < 5 ? 2 : value < 10 ? 5 : 10)*exponent;
  }

  function drawMap() {
    const { context: context, width, height } = resizeCanvas($('map-canvas'));
    if (!width || !height) return;
    state.mapSize = { width, height };
    context.clearRect(0, 0, width, height);
    context.fillStyle = '#11171c';
    context.fillRect(0, 0, width, height);
    const map = state.map;
    if (map && activeLayer()) {
      const scale = state.viewport.scale;
      const origin = worldToScreen([finite(map.origin_xy_m[0]) - map.resolution_m/2, finite(map.origin_xy_m[1]) - map.resolution_m/2]);
      for (const [kind, checkbox] of [['occupancy', 'layer-occupancy'], ['elevation', 'layer-floor'], ['clearance', 'layer-clearance']]) {
        if (!$(checkbox).checked) continue;
        const image = state.images.get(`${map.id}/${activeLayer().id}/${overview() ? 'overview' : kind}`);
        if (!image?.complete || !image.naturalWidth) continue;
        context.save();
        context.translate(origin[0], origin[1]);
        context.scale(1, -1);
        context.globalAlpha = 1;
        context.imageSmoothingEnabled = false;
        context.drawImage(image, 0, 0, map.shape[1]*map.resolution_m*scale, map.shape[0]*map.resolution_m*scale);
        context.restore();
      }
    }
    const scalarKind = $('layer-floor').checked ? 'elevation' : $('layer-clearance').checked ? 'clearance' : null;
    document.querySelectorAll('.occupancy-key').forEach((key) => { key.hidden = Boolean(scalarKind); });
    $('scalar-map-legend').hidden = !scalarKind;
    if (scalarKind) {
      const range = activeLayer()?.[`${scalarKind}_range_m`];
      $('scalar-map-legend').innerHTML = `<i class="metric-gradient"></i>${scalarKind === 'elevation' ? 'Floor height' : 'Extra rig clearance'} · ${number(range?.[0], 2)} → ${number(range?.[1], 2)} m`;
    }
    $('map-coverage').hidden = !map;
    if (map) $('map-coverage').textContent = `${map.coverage?.free_cells ? `${Number(map.coverage.free_cells).toLocaleString()} free cells measured · ` : ''}Reachable sampled coverage; unqueried space remains unknown.`;
    if (map?.coverage?.queried_columns) {
      const area = overview() ? map.coverage.projected_area_m2 : activeLayer().area_m2;
      $('map-coverage').textContent = number(area, 1) + ' m² ' + (overview() ? 'across all levels, overlaps counted once' : 'on this layer') + ' · Gray marks blocked ground. Dark areas have no mapped interior floor.';
    }
    const grid = niceGrid(state.viewport.scale);
    if ($('grid-visible').checked) {
      const minimum = screenToWorld(0, height);
      const maximum = screenToWorld(width, 0);
      context.strokeStyle = '#afc5d013';
      context.lineWidth = 1;
      context.fillStyle = '#93a8b17a';
      context.font = '8px "Atkinson Hyperlegible Mono",monospace';
      context.beginPath();
      for (let x = Math.ceil(minimum[0]/grid)*grid; x <= maximum[0]; x += grid) {
        const screen = worldToScreen([x, 0]);
        context.moveTo(screen[0], 0); context.lineTo(screen[0], height);
        if (screen[0] > 50 && screen[0] < width - 50) context.fillText(`${number(x, grid < 1 ? 1 : 0)}`, screen[0] + 4, height - 43);
      }
      for (let y = Math.ceil(minimum[1]/grid)*grid; y <= maximum[1]; y += grid) {
        const screen = worldToScreen([0, y]);
        context.moveTo(0, screen[1]); context.lineTo(width, screen[1]);
        if (screen[1] > 45 && screen[1] < height - 55) context.fillText(`${number(y, grid < 1 ? 1 : 0)}`, 8, screen[1] - 4);
      }
      context.stroke();
    }
    const routes = (mode() === 'review' && currentRoute() ? [currentRoute()] : mapRoutes()).sort((a, b) => (a.id === state.focused ? 1 : 0) - (b.id === state.focused ? 1 : 0));
    for (const route of routes) drawRoute(context, route);
    if (mode() === 'plan') {
      const labels = [];
      for (const route of routes) {
        if (!route.shortlisted || route.id === state.focused) continue;
        const start = points(route)[0];
        if (!start) continue;
        const [x,y] = worldToScreen(start);
        if (labels.some(([a,b]) => Math.hypot(a-x,b-y)<24)) continue;
        labels.push([x,y]);
        context.save();
        context.fillStyle = '#10161c';
        context.strokeStyle = nativePassed(route) ? '#94e0cf' : '#b3c1cf';
        context.lineWidth = 1.5;
        context.beginPath(); context.arc(x,y,11,0,2*Math.PI); context.fill(); context.stroke();
        context.fillStyle = '#fff'; context.font = 'bold 10px sans-serif'; context.textAlign = 'center';
        context.fillText(routeName(route).replace('Route ',''),x,y+3);
        context.restore();
      }
    }
    drawConstraints(context);
    const scaleLength = niceGrid(state.viewport.scale*0.8);
    $('scale-bar').style.width = `${scaleLength*state.viewport.scale}px`;
    $('scale-label').textContent = scaleLength < 1 ? `${number(scaleLength*100, 0)} cm` : `${number(scaleLength, scaleLength < 1 ? 1 : 0)} m`;
  }

  function drawRoute(context, route) {
    const path = points(route);
    if (path.length < 2) return;
    const focused = route.id === state.focused;
    const selected = state.selected.has(route.id);
    const style = focused || selected ? states.selected : (states[routeState(route)] || states.proposed);
    context.save();
    context.strokeStyle = style.color;
    context.lineWidth = focused ? 3 : selected ? 2.5 : routeState(route) === 'complete' ? 2.3 : 1.4;
    context.globalAlpha = focused ? 1 : selected ? 0.9 : state.focused ? 0.33 : 0.65;
    context.lineJoin = 'round'; context.lineCap = 'round'; context.setLineDash(style.dash);
    if (focused) { context.shadowColor = '#f2c26666'; context.shadowBlur = 9; }
    context.beginPath();
    path.forEach((point, index) => { const screen = worldToScreen(point); if (index) context.lineTo(...screen); else context.moveTo(...screen); });
    context.save();
    context.strokeStyle = '#071722';
    context.lineWidth += focused || selected ? 3 : 2;
    context.stroke();
    context.restore();
    context.stroke();
    context.shadowBlur = 0;
    context.setLineDash([]);
    if (focused || selected) {
      const first = worldToScreen(path[0]);
      const last = worldToScreen(path.at(-1));
      context.fillStyle = '#11171c'; context.lineWidth = 2;
      context.beginPath(); context.arc(...first, 5, 0, Math.PI*2); context.fill(); context.stroke();
      context.fillStyle = style.color; context.fillRect(last[0] - 4, last[1] - 4, 8, 8);
      for (let index = Math.max(1, Math.floor(path.length/8)); index < path.length - 1; index += Math.max(1, Math.floor(path.length/8))) {
        const point = worldToScreen(path[index]);
        const prior = worldToScreen(path[index - 1]);
        const angle = Math.atan2(point[1] - prior[1], point[0] - prior[0]);
        context.save(); context.translate(...point); context.rotate(angle); context.beginPath(); context.moveTo(-5, -3); context.lineTo(0, 0); context.lineTo(-5, 3); context.stroke(); context.restore();
      }
    }
    if (focused) {
      const index = Math.min(path.length - 1, Math.max(0, Math.floor(state.currentTime*fps(route) + 1.e-6)));
      const point = worldToScreen(path[index]);
      const angle = routeHeading(route, index, path);
      const fov = Math.PI*finite(routeDocument(route)?.fov_x_deg || route?.fov_x_deg, 70)/180;
      const radius = 35;
      context.save(); context.translate(...point); context.rotate(-angle);
      context.beginPath(); context.moveTo(0, 0); context.arc(0, 0, radius, -fov/2, fov/2); context.closePath();
      context.fillStyle = '#f2c26624'; context.fill(); context.strokeStyle = '#f2c26699'; context.lineWidth = 1; context.stroke();
      context.fillStyle = '#f2c266'; context.strokeStyle = '#11171c'; context.lineWidth = 2;
      context.beginPath(); context.moveTo(9, 0); context.lineTo(-5, -5); context.lineTo(-3, 0); context.lineTo(-5, 5); context.closePath(); context.fill(); context.stroke();
      context.restore();
    }
    context.restore();
  }

  function routeHeading(route, index, path) {
    const data = samples(route);
    const sampleIndex = Math.min(data.length - 1, Math.round(index/Math.max(1, path.length - 1)*Math.max(0, data.length - 1)));
    const sample = data[sampleIndex];
    const rotation = sample?.pose?.rotation || sample?.rotation;
    const yaw = sample?.heading_deg ?? sample?.yaw_deg ?? (Array.isArray(rotation) ? rotation[1] : rotation?.yaw ?? rotation?.Yaw);
    if (yaw !== undefined) return finite(yaw)*Math.PI/180;
    const next = path[Math.min(path.length - 1, index + 1)];
    const previous = path[Math.max(0, index - 1)];
    return Math.atan2(next[1] - previous[1], next[0] - previous[0]);
  }

  function drawConstraints(context) {
    context.save();
    const pins = [...(state.constraints.start ? [{ point: state.constraints.start, label: 'S' }] : []), ...state.constraints.waypoints.map((point, index) => ({ point, label: String(index + 1) }))];
    if (pins.length > 1) {
      context.strokeStyle = '#e9cb8299'; context.setLineDash([3, 6]); context.beginPath();
      pins.forEach((pin, index) => { const point = worldToScreen(pin.point); if (index) context.lineTo(...point); else context.moveTo(...point); });
      context.stroke(); context.setLineDash([]);
    }
    pins.forEach((pin) => {
      const point = worldToScreen(pin.point);
      context.beginPath(); context.arc(...point, 10, 0, Math.PI*2); context.fillStyle = '#f2c266'; context.fill(); context.strokeStyle = '#11171c'; context.lineWidth = 2; context.stroke();
      context.fillStyle = '#24211a'; context.font = 'bold 9px "Atkinson Hyperlegible Mono",monospace'; context.textAlign = 'center'; context.textBaseline = 'middle'; context.fillText(pin.label, ...point);
    });
    if (state.constraints.start) {
      const point = worldToScreen(state.constraints.start);
      const angle = -state.constraints.heading_deg*Math.PI/180;
      context.strokeStyle = '#f2c266'; context.lineWidth = 2;
      context.beginPath(); context.moveTo(...point); context.lineTo(point[0] + Math.cos(angle)*35, point[1] + Math.sin(angle)*35); context.stroke();
    }
    context.restore();
  }

  function zoom(factor, x = state.mapSize.width/2, y = state.mapSize.height/2) {
    const before = screenToWorld(x, y);
    state.viewport.scale = Math.max(0.15, Math.min(1200, state.viewport.scale*factor));
    const after = screenToWorld(x, y);
    state.viewport.x += before[0] - after[0]; state.viewport.y += before[1] - after[1];
    drawMap();
  }

  function motionSeries(route) {
    const data = samples(route);
    const path = data.length ? data.map((sample) => {
      const location = sample.pose?.location || sample.location;
      return Array.isArray(location) ? [finite(location[0])/100, finite(location[1])/100, finite(location[2])/100] : location ? [finite(location.x ?? location.X)/100, finite(location.y ?? location.Y)/100, finite(location.z ?? location.Z)/100] : sample.position_m || [0, 0, 0];
    }) : [];
    const speed = [], turn = [], clearance = [];
    for (let index = 0; index < data.length; index++) {
      const previous = Math.max(0, index - 1);
      const next = index === 0 ? Math.min(1, data.length - 1) : index;
      const delta = 1/fps(route);
      const distance = Math.hypot(path[next][0] - path[previous][0], path[next][1] - path[previous][1], finite(path[next][2]) - finite(path[previous][2]))/delta;
      speed.push(finite(data[index].speed_mps ?? data[index].metrics?.speed_mps, distance));
      let angle = routeHeading(route, next, path) - routeHeading(route, previous, path);
      angle = Math.atan2(Math.sin(angle), Math.cos(angle));
      turn.push(Math.abs(finite(data[index].turn_rate_deg_s ?? data[index].angular_speed_deg_s, angle*180/Math.PI/delta)));
      const value = data[index].clearance_m ?? data[index].metrics?.clearance_m ?? data[index].minimum_clearance_m;
      clearance.push(value === undefined ? NaN : finite(value));
    }
    return { speed, turn, clearance, positions: path };
  }

  function drawChart() {
    const { context, width, height } = resizeCanvas($('motion-canvas'));
    if (!width || !height) return;
    context.clearRect(0, 0, width, height);
    const route = currentRoute();
    const colors = getComputedStyle(document.documentElement);
    const muted = colors.getPropertyValue('--color-muted').trim();
    const rule = colors.getPropertyValue('--color-rule').trim();
    const series = motionSeries(route);
    const margin = { left: 35, right: 15, top: 20, bottom: 24 };
    const plotWidth = width - margin.left - margin.right;
    const bandHeight = (height - margin.top - margin.bottom)/3;
    const all = [ ['Speed', 'm/s', series.speed, colors.getPropertyValue('--color-accent').trim(), 0.5], ['Turn', '°/s', series.turn, colors.getPropertyValue('--color-cool').trim(), 15], ['Clearance', 'm', series.clearance, colors.getPropertyValue('--color-ok').trim(), 1] ];
    context.font = '8px "Atkinson Hyperlegible Mono",monospace';
    all.forEach(([name, unit, values, color, minimum], band) => {
      const y = margin.top + band*bandHeight;
      const valid = values.filter(Number.isFinite);
      const maximum = Math.max(minimum, ...valid)*1.1;
      context.strokeStyle = rule; context.lineWidth = 0.5; context.setLineDash([2, 4]);
      for (const fraction of [0, 0.5, 1]) { context.beginPath(); context.moveTo(margin.left, y + fraction*(bandHeight - 22)); context.lineTo(width - margin.right, y + fraction*(bandHeight - 22)); context.stroke(); }
      context.setLineDash([]); context.fillStyle = muted;
      context.fillText(number(maximum, maximum > 10 ? 0 : 1), 1, y + 3);
      context.fillText('0', 20, y + bandHeight - 21);
      context.fillStyle = color; context.font = '9px "Host Grotesk",sans-serif'; context.fillText(`${name} · ${unit}`, margin.left, y - 7);
      if (valid.length) {
        context.strokeStyle = color; context.lineWidth = 1.4; context.beginPath();
        let started = false;
        values.forEach((value, index) => {
          if (!Number.isFinite(value)) { started = false; return; }
          const x = margin.left + index/Math.max(1, values.length - 1)*plotWidth;
          const py = y + (1 - value/maximum)*(bandHeight - 22);
          if (started) context.lineTo(x, py); else context.moveTo(x, py);
          started = true;
        });
        context.stroke();
        const frame = Math.min(values.length - 1, Math.round(state.currentTime*fps(route)));
        context.fillStyle = color; context.textAlign = 'right'; context.fillText(Number.isFinite(values[frame]) ? number(values[frame], 2) : '—', width - margin.right, y - 7); context.textAlign = 'left';
      } else {
        context.font = '9px "Host Grotesk",sans-serif'; context.fillStyle = muted; context.fillText(route ? 'No sample data recorded' : 'Select a route to inspect', margin.left, y + (bandHeight - 22)/2 + 3);
      }
      context.font = '8px "Atkinson Hyperlegible Mono",monospace';
    });
    const duration = routeDuration(route);
    const x = margin.left + Math.min(1, state.currentTime/duration)*plotWidth;
    context.strokeStyle = colors.getPropertyValue('--color-ink-2').trim(); context.lineWidth = 1; context.globalAlpha = 0.6;
    context.beginPath(); context.moveTo(x, 6); context.lineTo(x, height - margin.bottom); context.stroke(); context.globalAlpha = 1;
    context.fillStyle = muted; context.textAlign = 'center';
    for (const fraction of [0, 0.25, 0.5, 0.75, 1]) context.fillText(`${number(duration*fraction, 0)} s`, margin.left + plotWidth*fraction, height - 7);
    context.textAlign = 'left';
  }

  function setTime(time, seekVideo = true) {
    const route = currentRoute();
    const duration = routeDuration(route);
    state.currentTime = Math.max(0, Math.min(duration - 1/fps(route), time));
    if (seekVideo && state.previewUrl && Math.abs($('preview-video').currentTime - state.currentTime) > 0.025) {
      try { $('preview-video').currentTime = state.currentTime; } catch {}
    }
    updatePlayback(); drawMap(); drawChart();
  }

  function updatePlayback() {
    const route = currentRoute();
    const rate = fps(route);
    const duration = routeDuration(route);
    const frames = samples(route).length || finite(route?.preview?.frame_count ?? route?.preview?.frames, Math.round(duration*rate));
    $('timeline').disabled = !route;
    $('timeline').max = Math.max(0, frames - 1);
    $('timeline').value = Math.min(frames - 1, Math.floor(state.currentTime*rate + 1.e-6));
    $('time-readout').textContent = `${number(state.currentTime, 1)} / ${number(duration, 1)} s`;
    $('frame-readout').textContent = route ? `Frame ${Math.min(frames, Math.floor(state.currentTime*rate + 1.e-6) + 1)} / ${frames}` : 'Frame — / —';
    $('duration-label').textContent = `${number(duration, 0)} s`;
    $('play').textContent = state.playing ? 'Ⅱ' : '▶';
    $('play').setAttribute('aria-label', state.playing ? 'Pause route' : 'Play route');
    const exposure = state.previewMetadata?.frames?.[Math.floor(state.currentTime*rate + 1.e-6)]?.exposure_ev ?? state.previewMetadata?.exposure_ev?.[Math.floor(state.currentTime*rate + 1.e-6)] ?? route?.preview?.exposure_ev?.[Math.floor(state.currentTime*rate + 1.e-6)];
    const recipe = $('preview-panel').querySelector('.preview-recipe');
    recipe.children[0].textContent = `${route?.preview?.width || 960} × ${route?.preview?.height || 600} · ${number(route?.preview?.fps || 10, 0)} Hz`;
    recipe.children[1].textContent = `${route?.preview?.light_percent ?? 50}% light · auto exposure${exposure !== undefined ? ` · EV ${number(exposure, 1)}` : ''}`;
  }

  function pause() {
    state.playing = false;
    $('preview-video').pause();
    updatePlayback();
  }

  function togglePlay() {
    if (!currentRoute()) return;
    if (state.playing) { pause(); return; }
    if (state.currentTime >= routeDuration(currentRoute()) - 2/fps(currentRoute())) setTime(0);
    state.playing = true;
    state.tickTime = performance.now();
    if (state.previewUrl) {
      $('preview-video').playbackRate = state.speed;
      $('preview-video').play().catch((error) => { pause(); toast(`Preview playback failed: ${error.message}`, true); });
    }
    updatePlayback();
  }

  function animate(now) {
    if (state.playing) {
      const elapsed = Math.min((now - state.tickTime)/1000, 0.1);
      state.tickTime = now;
      const time = state.previewUrl ? $('preview-video').currentTime : state.currentTime + elapsed*state.speed;
      if (time >= routeDuration(currentRoute()) - 1/fps(currentRoute())) pause();
      setTime(time, false);
    }
    requestAnimationFrame(animate);
  }

  function updateConstraints() {
    const count = state.constraints.waypoints.length;
    const start = state.constraints.start;
    const text = start ? `Start X ${number(start[0], 2)} m, Y ${number(start[1], 2)} m · heading ${number(state.constraints.heading_deg, 0)}° · ${count} waypoint${count === 1 ? '' : 's'}` : count ? `${count} waypoint${count === 1 ? '' : 's'} · automatic start and heading` : 'No map pins. The planner will choose a start and heading.';
    $('constraint-summary').hidden = !start && !count;
    $('constraint-summary').textContent = text;
    $('generate-constraints').textContent = text;
    drawMap();
  }

  function setTool(tool) {
    state.tool = tool;
    for (const button of document.querySelectorAll('[data-tool]')) { button.classList.toggle('active', button.dataset.tool === tool); button.setAttribute('aria-pressed', String(button.dataset.tool === tool)); }
    $('map-stage').classList.toggle('canvas-pin', tool !== 'pan');
  }

  function bindMap() {
    const canvas = $('map-canvas');
    const pointers = new Map();
    let drag = null;
    canvas.addEventListener('pointerdown', (event) => {
      if (event.button !== 0) return;
      const rect = canvas.getBoundingClientRect();
      const position = [event.clientX - rect.left, event.clientY - rect.top];
      pointers.set(event.pointerId, position);
      canvas.setPointerCapture(event.pointerId);
      if (pointers.size === 2) {
        const values = [...pointers.values()];
        drag = { type: 'pinch', distance: Math.hypot(values[0][0] - values[1][0], values[0][1] - values[1][1]) };
        return;
      }
      drag = { x: position[0], y: position[1], viewport: { ...state.viewport }, moved: false, pointerId: event.pointerId };
      if (state.tool === 'start' && state.map) { state.constraints.start = screenToWorld(...position); updateConstraints(); }
    });
    canvas.addEventListener('pointermove', (event) => {
      const rect = canvas.getBoundingClientRect();
      const x = event.clientX - rect.left, y = event.clientY - rect.top;
      const world = screenToWorld(x, y);
      $('map-coordinates').textContent = `X ${number(world[0], 2)} m · Y ${number(world[1], 2)} m`;
      if (pointers.has(event.pointerId)) pointers.set(event.pointerId, [x, y]);
      if (!drag) return;
      if (drag.type === 'pinch') {
        if (pointers.size < 2) return;
        const values = [...pointers.values()];
        const distance = Math.hypot(values[0][0] - values[1][0], values[0][1] - values[1][1]);
        zoom(distance/Math.max(1, drag.distance), (values[0][0] + values[1][0])/2, (values[0][1] + values[1][1])/2);
        drag.distance = distance;
        return;
      }
      if (Math.hypot(x - drag.x, y - drag.y) > 4) drag.moved = true;
      if (state.tool === 'pan') { state.viewport.x = drag.viewport.x - (x - drag.x)/state.viewport.scale; state.viewport.y = drag.viewport.y + (y - drag.y)/state.viewport.scale; drawMap(); }
      if (state.tool === 'start' && state.constraints.start && drag.moved) { state.constraints.heading_deg = (Math.atan2(world[1] - state.constraints.start[1], world[0] - state.constraints.start[0])*180/Math.PI + 360) % 360; updateConstraints(); }
    });
    const end = (event) => {
      if (!drag) return;
      const previous = drag;
      pointers.delete(event.pointerId);
      drag = null;
      if (event.type === 'pointercancel' || previous.type === 'pinch') return;
      const rect = canvas.getBoundingClientRect();
      const position = [event.clientX - rect.left, event.clientY - rect.top];
      if (state.tool === 'waypoint' && !previous.moved && state.map) { state.constraints.waypoints.push(screenToWorld(...position)); updateConstraints(); }
      if (state.tool === 'pan' && !previous.moved) {
        let nearest = null, distance = 15;
        for (const route of mode() === 'review' && currentRoute() ? [currentRoute()] : mapRoutes()) {
          for (const point of points(route)) { const screen = worldToScreen(point); const current = Math.hypot(screen[0] - position[0], screen[1] - position[1]); if (current < distance) { nearest = route; distance = current; } }
        }
        if (nearest) focusRoute(nearest.id);
      }
    };
    canvas.addEventListener('pointerup', end);
    canvas.addEventListener('pointercancel', end);
    canvas.addEventListener('wheel', (event) => { event.preventDefault(); const rect = canvas.getBoundingClientRect(); zoom(Math.exp(-event.deltaY*0.0015), event.clientX - rect.left, event.clientY - rect.top); }, { passive: false });
    canvas.addEventListener('dblclick', (event) => { if (state.tool !== 'pan') return; const rect = canvas.getBoundingClientRect(); zoom(1.8, event.clientX - rect.left, event.clientY - rect.top); });
    canvas.addEventListener('keydown', (event) => {
      if (['+', '=', '-', 'f', 'F', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) event.preventDefault();
      if (['+', '='].includes(event.key)) zoom(1.3);
      if (event.key === '-') zoom(1/1.3);
      if (event.key.toLowerCase() === 'f') fitMap();
      if (event.key === 'ArrowLeft') state.viewport.x -= 35/state.viewport.scale;
      if (event.key === 'ArrowRight') state.viewport.x += 35/state.viewport.scale;
      if (event.key === 'ArrowUp') state.viewport.y += 35/state.viewport.scale;
      if (event.key === 'ArrowDown') state.viewport.y -= 35/state.viewport.scale;
      drawMap();
    });
    $('zoom-in').addEventListener('click', () => zoom(1.4));
    $('zoom-out').addEventListener('click', () => zoom(1/1.4));
    $('fit-map').addEventListener('click', fitMap);
    $('fit-route').addEventListener('click', fitRoute);
    document.querySelectorAll('[data-tool]').forEach((button) => button.addEventListener('click', () => setTool(button.dataset.tool)));
    for (const id of ['layer-occupancy', 'layer-floor', 'layer-clearance', 'grid-visible']) $(id).addEventListener('change', () => {
      if (id !== 'grid-visible' && $(id).checked) for (const other of ['layer-occupancy', 'layer-floor', 'layer-clearance']) if (other !== id) $(other).checked = false;
      drawMap();
    });
    $('clear-constraints').addEventListener('click', () => { state.constraints = { start: null, heading_deg: 0, waypoints: [] }; updateConstraints(); });
  }

  async function fullscreen(element) {
    try { if (document.fullscreenElement) await document.exitFullscreen(); else await element.requestFullscreen(); } catch (error) { toast(`Fullscreen is unavailable: ${error.message}`, true); }
  }

  const queuePanel = document.querySelector('.queue-panel');
  const mode = () => document.body.dataset.mode;
  const openJob = (kind, id) => state.jobs.find(job => job.kind === kind && job.arguments.route_id === id && ['queued','running'].includes(job.status));
  const routeLink = route => '<a href="?route=' + encodeURIComponent(route.id) + '">' + escapeHtml(routeName(route)) + '</a>';
  const duration = seconds => seconds < 60 ? Math.floor(seconds) + 's' : Math.floor(seconds/60) + 'm ' + Math.floor(seconds%60) + 's';
  const stageNames = {native_support:'Floor support',native_collision:'Collision checks',visual_scout:'Visual scouting',preview_render:'Rendering preview',propose:'Generating routes',validate:'Starting Unreal',map:'Mapping',preview:'Preparing preview',collect:'Starting capture'};

  function jobStats(job) {
    const progress = job.progress || {};
    const managed = progress.managed || job.result?.managed;
    const sequence = managed?.sequences?.[managed.active_index ?? 0];
    const completed = progress.attempted ?? progress.completed ?? sequence?.committed_positions ?? 0;
    const total = progress.candidates ?? progress.total ?? sequence?.requested_positions ?? 0;
    const phase = progress.phase || progress.stage || job.kind;
    const elapsed = Math.max(0, (Date.parse(job.finished_utc || job.updated_utc) - Date.parse(job.started_utc || job.created_utc))/1000);
    const remaining = completed >= 5 && completed < total && ['propose','preview_render','collecting'].includes(phase) && !managed?.resume && job.started_utc
      ? elapsed*(total-completed)/completed : null;
    return {completed,total,stage:stageNames[phase] || title(phase),elapsed,remaining};
  }

  function activity() {
    const live = state.jobs.filter(job => ['running','queued'].includes(job.status));
    $('job-total').textContent = live.length;
    const job = live.find(j => j.kind === 'propose' && j.status === 'running') || live.find(j => j.status === 'running') || live.at(-1);
    const bar = $('activity');
    bar.hidden = !job;
    if (!job) return;
    const {completed,total,stage,remaining} = jobStats(job);
    const route = state.routes.find(r => r.id === job.arguments.route_id);
    const timer = Math.max(0,(Date.now()-Date.parse(job.started_utc || job.created_utc))/1000);
    bar.querySelector('strong').textContent = (job.status === 'queued' ? title(job.kind) + ' queued' : stage) + (route ? ' · ' + routeName(route) : '');
    const meter = bar.querySelector('progress');
    if (total) meter.value = completed*100/total; else meter.removeAttribute('value');
    bar.querySelector('span').textContent = [total ? completed + '/' + total + ' · ' + Math.floor(completed*100/total) + '%' : '',duration(timer) + (job.status === 'queued' ? ' waiting' : ' elapsed'),remaining !== null ? '~' + duration(remaining) + ' left in stage' : '',live.length > 1 ? '+' + (live.length-1) + ' more' : ''].filter(Boolean).join('   ·   ');
  }

  function showMode(next) {
    if (next !== 'review') pause();
    if (next === 'review') setTool('pan');
    const previous = mode();
    document.body.dataset.mode = next;
    if (previous !== next) {
      document.body.classList.toggle('rail-hidden',next === 'review' && Boolean(currentRoute() || visibleRoutes().length));
      $('toggle-list').setAttribute('aria-expanded',!document.body.classList.contains('rail-hidden'));
    }
    document.querySelectorAll('#modes button').forEach(button => button.setAttribute('aria-pressed',button.dataset.mode === next));
    $('workspace').hidden = next === 'collect';
    $('collect').hidden = next !== 'collect';
    if (next === 'review' && !currentRoute()) {
      const routes = visibleRoutes();
      const first = routes.find(r => r.preview?.video_url) || routes.find(nativePassed) || routes[0];
      if (first) focusRoute(first.id);
      else toast('Choose a route or generate candidates in Plan.');
    }
    renderJobs();
    requestAnimationFrame(() => {
      drawMap();
      if (next === 'review' && currentRoute()) fitRoute(); else if (next === 'plan') fitMap();
      drawChart();
    });
  }

  function renderCollections() {
    const storage = state.storage;
    if (storage) $('disk').innerHTML = '<strong>' + number(storage.free/2**30,0) + ' GiB free</strong><progress max="' + storage.total + '" value="' + (storage.total-storage.free) + '"></progress><span>' + escapeHtml(storage.path) + '</span>';
    const jobs = state.jobs.filter(j => j.kind === 'collect');
    const ready = state.routes.filter(r => r.state === 'approved' && !jobs.some(j => j.arguments.route_id === r.id && j.status === 'paused'));
    $('datasets').innerHTML = ready.map(r => '<div>' + routeLink(r) + '<span>Approved · ' + number(routeDuration(r),0) + ' s</span><button data-queue="' + escapeHtml(r.id) + '">Queue sequence</button></div>').join('') +
      jobs.map(job => {
        const route = state.routes.find(r => r.id === job.arguments.route_id);
        const managed = job.progress?.managed || job.result?.managed;
        const seq = managed?.sequences?.[0];
        return '<div>' + (route ? routeLink(route) : escapeHtml(job.id)) + '<span>' + title(job.status) + (seq?.audit_passed ? ' · Audit passed' : '') + '</span><code>' + escapeHtml(job.arguments.output) + '</code></div>';
      }).join('') || '<p>Approved routes and saved collections will appear here. Choose a validated route in Review to approve it.</p>';
  }

  function openDrawer(name, content) {
    if ($('drawer-content').contains(queuePanel)) $('queue-home').append(queuePanel);
    $('drawer-title').textContent = name;
    if (typeof content === 'string') $('drawer-content').innerHTML = content;
    else $('drawer-content').replaceChildren(content);
    if (!$('drawer').open) $('drawer').showModal();
  }

  function history() {
    const runs = state.jobs.filter(j => j.kind === 'propose');
    openDrawer('Generation history',runs.map(job => {
      const config = job.arguments.config;
      const map = state.maps.find(m => m.id === job.arguments.map_id);
      const ids = job.result?.route_ids || [];
      const routes = state.routes.filter(r => ids.includes(r.id));
      const reasons = new Map();
      for (const rejection of job.result?.rejections || []) reasons.set(rejection.reason,1+(reasons.get(rejection.reason)||0));
      const layer = config.layer ?? config.layer_id ?? routes[0]?.layer_id;
      return '<section><h3>' + escapeHtml(map?.name || job.arguments.map_id) + ' · ' + new Date(job.created_utc).toLocaleString() + '</h3><p>' +
        title(job.status) + ' · ' + (job.progress.attempted || 0) + ' tried · ' + ids.length + ' kept · ' + routes.filter(nativePassed).length + ' validated</p>' +
        Array.from(reasons,([reason,count]) => '<p>' + count + ' × ' + escapeHtml(reason) + '</p>').join('') +
        '<p>' + escapeHtml(job.error || '') + '</p><a href="?map=' + encodeURIComponent(job.arguments.map_id) + '&layer=' + encodeURIComponent(layer) + '">Open layer ↗</a><details><summary>Routes and checks</summary>' +
        routes.map(r => '<p>' + routeLink(r) + ' · ' + escapeHtml(r.validation?.error || openJob('validate',r.id)?.status || routeState(r)) + '</p>').join('') + '</details></section>';
    }).join('') || 'No generation runs yet.');
  }

  function compare() {
    const pair = state.routes.filter(r => state.selected.has(r.id));
    if (pair.length !== 2) return;
    const rows = [
      ['Distance · m', r => number(metric(r,'distance_m'))],
      ['Mean speed · m/s',r => number(metric(r,'mean_speed_mps','speed_mean_mps'),2)],
      ['Peak turn · °/s',r => number(metric(r,'max_yaw_rate_deg_s','yaw_rate_max_deg_s'))],
      ['Peak acceleration · m/s²',r => number(metric(r,'max_accel_mps2','accel_max_mps2'),3)],
      ['Minimum radius · m',r => number(metric(r,'min_turn_radius_m','turn_radius_min_m'),2)],
      ['Extra clearance · m',r => number(metric(r,'clearance_min_m'),2)],
      ['Distinct 1 m cells',r => number(metric(r,'coverage_1m_cells'),0)],
      ['Observable views',r => r.visual_scout ? r.visual_scout.passed_samples + '/' + r.visual_scout.samples.length : '—'],
      ['Mean corners',r => number(r.visual_scout?.mean_feature_count,0)],
      ['Texture score',r => number(r.score_components?.texture,2)],
      ['Depth relief proxy',r => number(r.score_components?.depth_parallax,2)]
    ];
    openDrawer('Compare routes','<table><thead><tr><th>Metric</th>' + pair.map(r => '<th>' + routeLink(r) + sparkline(r) + '</th>').join('') +
      '</tr></thead><tbody>' + rows.map(([name,value]) => '<tr><td>' + name + '</td>' + pair.map(r => '<td>' + value(r) + '</td>').join('') + '</tr>').join('') +
      '</tbody></table><p>Visual metrics use sampled views. A dash means the measurement is unavailable.</p>');
  }

  function setupWorkspace() {
    $('queue-home').append(queuePanel);
    const actions = document.querySelector('.route-actions');
    $('route-metrics').before(actions);
    $('validation-status').after($('native-scout'));
    $('modes').onclick = event => {
      const button = event.target.closest('button');
      if (button) showMode(button.dataset.mode);
    };
    $('open-review').onclick = () => showMode('review');
    $('toggle-list').onclick = () => {
      const hidden = document.body.classList.toggle('rail-hidden');
      $('toggle-list').setAttribute('aria-expanded',!hidden);
    };
    $('split').oninput = () => {
      $('workspace').style.setProperty('--map-share',$('split').value + '%');
      requestAnimationFrame(() => { if (currentRoute()) fitRoute(); });
    };
    $('compare').onclick = compare;
    $('history').onclick = history;
    $('activity').onclick = $('show-jobs').onclick = () => openDrawer('Jobs',queuePanel);
    $('close-drawer').onclick = () => $('drawer').close();
    $('drawer').onclose = () => $('queue-home').append(queuePanel);
    $('datasets').onclick = event => {
      const id = event.target.dataset.queue;
      if (id) action('/api/queue',{route_ids:[id]},'Approved route queued for collection');
    };
    $('job-list').addEventListener('click',async event => {
      const id = event.target.dataset.log;
      if (!id) return;
      try {
        const {job,logs} = await request('/api/jobs/' + encodeURIComponent(id) + '/log');
        const {frames,...result} = job.result || {};
        const info = JSON.stringify({...job,result},null,2);
        openDrawer('Job details','<button id="back-jobs">← Jobs</button><pre>' + escapeHtml(info) + '</pre>' +
          logs.map(log => '<h3>' + escapeHtml(log.path) + '</h3><pre>' + escapeHtml(log.tail) + '</pre>').join(''));
        $('back-jobs').onclick = () => $('show-jobs').click();
      } catch (error) { toast(error.message,true); }
    });
    setInterval(activity,1000);
  }


  function setup() {
    setupWorkspace();
    $('state-filters').innerHTML = Object.entries(states).map(([key, info]) => `<button class="filter-chip${state.filters.has(key) ? ' active' : ''}" data-state="${key}" style="--state-color:${info.color}" aria-pressed="${state.filters.has(key)}" type="button"><i></i>${info.label}</button>`).join('');
    $('route-legend').innerHTML = ['proposed', 'selected', 'approved', 'queued', 'complete'].map((key) => `<span class="${key}" style="--state-color:${states[key].color}"><i></i>${states[key].label}</span>`).join('');
    $('state-filters').addEventListener('click', (event) => { const button = event.target.closest('[data-state]'); if (!button) return; if (state.filters.has(button.dataset.state)) state.filters.delete(button.dataset.state); else state.filters.add(button.dataset.state); renderRoutes(); });
    $('route-search').addEventListener('input', renderRoutes);
    $('route-sort').addEventListener('change', renderRoutes);
    $('route-list').addEventListener('click', (event) => {
      const checkbox = event.target.closest('[data-select-route]');
      if (checkbox) { if (checkbox.checked) { state.selected.add(checkbox.dataset.selectRoute); focusRoute(checkbox.dataset.selectRoute); } else { state.selected.delete(checkbox.dataset.selectRoute); renderRoutes(); } return; }
      const card = event.target.closest('[data-route]');
      if (card) focusRoute(card.dataset.route);
    });
    $('route-list').addEventListener('keydown', (event) => { const card = event.target.closest('[data-route]'); if (card && event.target === card && ['Enter', ' '].includes(event.key)) { event.preventDefault(); focusRoute(card.dataset.route); } });
    $('select-all').addEventListener('change', () => { for (const route of visibleRoutes()) { if ($('select-all').checked) state.selected.add(route.id); else state.selected.delete(route.id); } renderRoutes(); });
    $('clear-selection').addEventListener('click', () => { state.selected.clear(); renderRoutes(); });
    $('queue-selected').addEventListener('click', () => {
      const ids = state.routes.filter((route) => state.selected.has(route.id) && routeState(route) === 'approved' && nativePassed(route)).map((route) => route.id);
      if (ids.length) action('/api/queue', { route_ids: ids }, `${ids.length} approved route${ids.length === 1 ? '' : 's'} queued`);
    });
    $('refresh').addEventListener('click', refreshState);
    $('environment').addEventListener('change', async () => {
      pause(); state.map = null; state.focused = null; state.constraints = { start: null, heading_deg: 0, waypoints: [] }; $('map-empty').hidden = false;
      $('floor-select').innerHTML = '<option value="">No floor layers</option>'; $('floor-label').textContent = 'No floor layer'; $('map-heading').textContent = 'Floor map'; $('map-resolution').textContent = '—'; $('map-extent').textContent = 'Build a map to begin';
      updateMapOptions(); renderRun(); renderRoutes(); renderInspector(); updateConstraints(); drawChart();
      const maps = state.maps.filter((map) => environmentOf(map) === $('environment').value);
      if (maps.length) await loadMap(maps[0].id); else fitMap();
    });
    $('map-select').addEventListener('change', () => { if ($('map-select').value) loadMap($('map-select').value); });
    $('floor-select').addEventListener('change', () => {
      pause();
      state.focused = null;
      state.selected.clear();
      state.constraints = { start: null, heading_deg: 0, waypoints: [] };
      updateConstraints();
      updateFloor();
      renderInspector();
      drawChart();
    });
    const buildMap = () => action(`/api/maps/${encodeURIComponent($('environment').value)}/build`, { config: { resolution_m: 0.1 } }, `${title($('environment').value)} map build queued`);
    $('build-map').addEventListener('click', buildMap); $('build-map-empty').addEventListener('click', buildMap);
    $('generate-open').addEventListener('click', () => { if (overview()) { toast('Choose a floor layer before generating routes.'); $('floor-select').focus(); return; } updateConstraints(); $('generate-submit').disabled = !state.map; $('generate-dialog').showModal(); });
    const closeDialog = () => $('generate-dialog').close();
    $('generate-close').addEventListener('click', closeDialog); $('generate-cancel').addEventListener('click', closeDialog);
    $('generate-dialog').addEventListener('click', (event) => { if (event.target === $('generate-dialog')) { const rect = $('generate-dialog').getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) closeDialog(); } });
    $('generate-form').elements.candidate_count.addEventListener('input', (event) => { $('generate-submit').textContent = `Generate ${event.target.value || 30} candidates`; });
    $('generate-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!state.map) { toast('Build a floor map before generating routes.', true); return; }
      const config = Object.fromEntries(new FormData($('generate-form')).entries());
      for (const key of Object.keys(config)) if (key !== 'motion_style') config[key] = Number(config[key]);
      if (config.shortlist_count > config.candidate_count) { toast('The shortlist cannot exceed the candidate count.', true); return; }
      config.layer = activeLayer()?.id;
      const constraints = { ...state.constraints, waypoints: [...state.constraints.waypoints] };
      if (!constraints.start) { delete constraints.start; delete constraints.heading_deg; }
      const result = await action('/api/routes/propose', { map_id: state.map.id, config, constraints }, 'Route generation queued');
      if (result) { closeDialog(); showMode('plan'); }
    });
    for (const kind of ['validate', 'preview', 'approve', 'reject']) {
      $(kind === 'validate' ? 'validate-route' : `${kind}-route`).addEventListener('click', () => {
        const route = currentRoute(); if (!route) return;
        if (kind === 'preview' && route.preview?.video_url) { showMode('review'); if (!state.playing) togglePlay(); return; }
        action(`/api/routes/${encodeURIComponent(route.id)}/${kind}`, kind === 'preview' ? { light_percent: 50 } : {}, { validate: 'Native validation queued', preview: '50% light preview queued', approve: 'Route explicitly approved', reject: 'Candidate rejected' }[kind]);
      });
    }
    $('preview-empty-action').addEventListener('click', () => $('preview-route').click());
    $('queue-route').addEventListener('click', () => { const route = currentRoute(); if (route && routeState(route) === 'approved' && nativePassed(route)) action('/api/queue', { route_ids: [route.id] }, 'Approved route queued for collection'); });
    $('job-list').addEventListener('click', (event) => {
      const button = event.target.closest('[data-job-action]'); if (!button) return;
      const boundary = button.closest('.job-controls').querySelector('[data-pause-boundary]')?.value || 'position';
      action(`/api/jobs/${encodeURIComponent(button.dataset.job)}/${button.dataset.jobAction}`, button.dataset.jobAction === 'pause' ? { boundary } : {}, `Job ${button.dataset.jobAction === 'pause' ? `will pause after the current ${boundary}` : button.dataset.jobAction === 'resume' ? 'resumed' : 'cancelled'}`);
    });
    $('play').addEventListener('click', togglePlay);
    $('previous-frame').addEventListener('click', () => { pause(); setTime(state.currentTime - 1/fps(currentRoute())); });
    $('next-frame').addEventListener('click', () => { pause(); setTime(state.currentTime + 1/fps(currentRoute())); });
    $('timeline').addEventListener('input', () => { const time = Number($('timeline').value)/fps(currentRoute()); pause(); setTime(time); });
    $('playback-speed').addEventListener('change', () => { state.speed = Number($('playback-speed').value); $('preview-video').playbackRate = state.speed; });
    $('preview-video').addEventListener('loadedmetadata', () => { try { $('preview-video').currentTime = state.currentTime; } catch {} });
    $('preview-video').addEventListener('ended', pause);
    $('preview-video').addEventListener('error', () => { if (state.previewUrl) toast('The preview video could not be loaded. The route and metrics remain available.', true); });
    $('motion-canvas').addEventListener('click', (event) => { if (!currentRoute()) return; const rect = $('motion-canvas').getBoundingClientRect(); pause(); setTime((event.clientX - rect.left - 35)/Math.max(1, rect.width - 50)*routeDuration(currentRoute())); });
    document.addEventListener('keydown', (event) => {
      if (event.defaultPrevented || ['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON'].includes(event.target.tagName) || $('drawer').open || mode() !== 'review' || $('generate-dialog').open || event.target === $('map-canvas')) return;
      if (event.code === 'Space') { event.preventDefault(); togglePlay(); }
      if (event.key === 'ArrowLeft') { event.preventDefault(); pause(); setTime(state.currentTime - 1/fps(currentRoute())); }
      if (event.key === 'ArrowRight') { event.preventDefault(); pause(); setTime(state.currentTime + 1/fps(currentRoute())); }
    });
    $('map-fullscreen').addEventListener('click', () => fullscreen($('map-stage').closest('.map-panel')));
    $('video-fullscreen').addEventListener('click', () => fullscreen($('preview-panel')));
    bindMap();
    const resize = new ResizeObserver(() => { drawMap(); drawChart(); });
    resize.observe($('map-stage')); resize.observe($('motion-chart'));
    window.addEventListener('themechange', () => { drawChart(); drawMap(); });
    refreshState(); updateActions(); updatePlayback();
    const events = new EventSource('/api/events');
    const update = () => { clearTimeout(state.eventTimer); state.eventTimer = setTimeout(refreshState, 250); };
    events.onmessage = update;
    for (const name of ['state', 'update', 'job', 'route', 'map', 'changed']) events.addEventListener(name, update);
    setInterval(refreshState, 15000);
    requestAnimationFrame(animate);
  }

  setup();
})();
