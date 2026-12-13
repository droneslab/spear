/*
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
*/
'use strict';

window.bindPlanTools = function({state, $, worldToScreen, screenToWorld, currentRoute, mode, mapRoutes, points, number, routeName, setTool, updateConstraints, drawMap, fitMap, fitRoute, focusRoute, overview, zoom, toast}) {
    const canvas = $('map-canvas');
    const pointers = new Map();
    let drag = null;
    function remember() {
      state.pinHistory ||= [];
      state.pinHistory.push(structuredClone(state.constraints));
      if (state.pinHistory.length>50) state.pinHistory.shift();
    }
    function pinAt(x,y) {
      const pins=[state.constraints.start,...state.constraints.waypoints];
      return pins.findIndex(pin=>{
        if (!pin) return false;
        const [px,py]=worldToScreen(pin);
        return Math.hypot(px-x,py-y)<=12;
      });
    }
    canvas.oncontextmenu=e=>{
      e.preventDefault();
      const rect=canvas.getBoundingClientRect();
      const pin=pinAt(e.clientX-rect.left,e.clientY-rect.top);
      if(pin<0 || mode()!=='plan')return;
      remember();
      if(pin===0) state.constraints.start=null;
      else state.constraints.waypoints.splice(pin-1,1);
      updateConstraints();
    };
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
      drag.pin=mode()==='plan' ? pinAt(...position) : -1;
      if (drag.pin===0 && state.tool==='start') drag.pin=-1;
      if (drag.pin>=0) return;
      if (state.tool === 'start' && state.map) { remember(); state.constraints.start = screenToWorld(...position); updateConstraints(); }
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
      if (drag.pin>=0) {
        if (drag.moved) {
          if (!drag.saved) {remember();drag.saved=true;}
          if (drag.pin===0) state.constraints.start=world;
          else state.constraints.waypoints[drag.pin-1]=world;
          updateConstraints();
        }
        return;
      }
      if (state.tool === 'pan') { state.viewport.x = drag.viewport.x - (x - drag.x)/state.viewport.scale; state.viewport.y = drag.viewport.y + (y - drag.y)/state.viewport.scale; drawMap(); }
      if (state.tool === 'start' && state.constraints.start && drag.moved) { state.constraints.heading_deg = (Math.atan2(world[1] - state.constraints.start[1], world[0] - state.constraints.start[0])*180/Math.PI + 360) % 360; updateConstraints(); }
    });
    const end = (event) => {
      pointers.delete(event.pointerId);
      if (!drag) return;
      const previous = drag;
      drag = null;
      if (event.type === 'pointercancel' || previous.type === 'pinch' || previous.pin>=0) return;
      const rect = canvas.getBoundingClientRect();
      const position = [event.clientX - rect.left, event.clientY - rect.top];
      if (state.tool === 'waypoint' && !previous.moved && state.map) { remember(); state.constraints.waypoints.push(screenToWorld(...position)); updateConstraints(); }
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
    $('fit-map').addEventListener('click',()=>{fitMap();toast('Full map centered');});
    $('fit-route').addEventListener('click',()=>{fitRoute();toast('Centered on '+routeName(currentRoute()));});
    document.querySelectorAll('[data-tool]').forEach((button) => button.addEventListener('click', () => setTool(button.dataset.tool)));
    for (const id of ['layer-occupancy', 'layer-floor', 'layer-clearance', 'grid-visible']) $(id).addEventListener('change', () => {
      if (id!=='grid-visible' && overview() && $(id).checked && id!=='layer-occupancy') toast('Showing uppermost measured support at each XY location');
      if (id !== 'grid-visible' && $(id).checked) for (const other of ['layer-occupancy', 'layer-floor', 'layer-clearance']) if (other !== id) $(other).checked = false;
      drawMap();
    });
    $('undo-pin').onclick=()=>{if (state.pinHistory?.length) {state.constraints=state.pinHistory.pop();updateConstraints();}};
    $('coverage').onchange=()=>{drawMap();if($('coverage').checked)toast('Purple · proposed, amber · approved, red · collected');};
    $('clear-constraints').addEventListener('click', () => { remember(); state.constraints = { start: null, heading_deg: 0, waypoints: [] }; updateConstraints(); });
  };
