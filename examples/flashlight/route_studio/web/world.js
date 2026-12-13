/*
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
*/
'use strict';

window.surveyWorld = (() => {
  const $ = id => document.getElementById(id);
  const canvas = $('cloud'), mini = $('cloud-minimap');
  const tau = Math.PI*2, clamp = (x,a,b) => Math.min(b, Math.max(a,x));
  const shift = (a,b,t) => a.map((v,i) => v+b[i]*t);
  const camera = {target:[0,0,0],yaw:0,pitch:0,distance:0};
  const keys = new Set(), buffers = new Map(), pending = new Set(), pointers = new Map();
  const failed = new Set();
  let gl, program, map, survey, floorImage, mapUrl, refresh, frame, visible = false, view = 'inside';
  let flights = 0, epoch = 0, previous = 0, lastLocation;
  let route, playing = false, playStart = 0, onFrame, opening;
  let minZ = -30, maxZ = 40;
  function basis() {
    const c = Math.cos(camera.yaw), s = Math.sin(camera.yaw), p = Math.cos(camera.pitch), q = Math.sin(camera.pitch);
    const forward = [c*p,s*p,q];
    return {forward,right:view==='inside' ? [-s,c,0] : [s,-c,0],up:[-c*q,-s*q,p],eye:shift(camera.target,forward,-camera.distance)};
  }
  function message(value) {
    $('cloud-note').textContent = value;
    $('cloud-note').hidden = !value;
  }
  function loading(phase, ready=0, total=0, errors=0) {
    const box=$('cloud-loading'), bar=$('cloud-progress');
    box.hidden=!phase;
    if (!phase) return;
    box.classList.toggle('initial',!total || (!ready && !errors && !buffers.size));
    box.classList.toggle('failed',Boolean(errors));
    if ($('cloud-phase').textContent!==phase) $('cloud-phase').textContent=phase;
    $('cloud-counts').textContent=total ? ready+' / '+total+' tiles' : '';
    $('cloud-retry').hidden=!errors;
    if (total) { bar.max=total;bar.value=ready; }
    else bar.removeAttribute('value');
  }
  $('cloud-retry').onclick=()=>{failed.clear();redraw();};
  function createGL() {
    gl = canvas.getContext('webgl2',{alpha:true,antialias:false});
    if (!gl) throw Error('WebGL 2 is unavailable. Enable browser hardware acceleration for 3D viewing.');
    program = gl.createProgram();
    function shader(type,source) {
      const item = gl.createShader(type);
      gl.shaderSource(item,source);
      gl.compileShader(item);
      if (!gl.getShaderParameter(item,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(item));
      gl.attachShader(program,item);
    }
    shader(gl.VERTEX_SHADER,`#version 300 es
      layout(location=0) in vec3 position;
      layout(location=1) in vec3 rgb;
      uniform vec3 origin,eye,forward,rightAxis,upAxis;
      uniform vec2 clipHeights,viewport;
      uniform float diameter,byHeight,brightness;
      out vec3 color;
      void main(){
        vec3 world=position*.01+origin;
        vec3 v=world-eye;
        float z=dot(v,forward);
        if(world.z<clipHeights.x || world.z>clipHeights.y || z<.08){
          gl_Position=vec4(2.,2.,2.,1.);
          gl_PointSize=1.;
          return;
        }
        float focal=viewport.y*.9;
        gl_Position=vec4(2.*focal*vec2(dot(v,rightAxis),dot(v,upAxis))/viewport,z*1.0004-.16,z);
        gl_PointSize=clamp(diameter*focal/z,1.3,48.);
        float t=clamp((world.z+8.)/29.,0.,1.);
        vec3 elevation=mix(mix(vec3(.22,.4,.96),vec3(.19,.86,.71),min(1.,t*2.)),vec3(1.,.68,.21),max(0.,2.*t-1.));
        color=mix(rgb,elevation,byHeight)*brightness;
      }`);
    shader(gl.FRAGMENT_SHADER,`#version 300 es
      precision mediump float;
      in vec3 color;
      out vec4 outputColor;
      void main(){
        vec2 p=gl_PointCoord-.5;
        if(dot(p,p)>.25) discard;
        outputColor=vec4(color,1.);
      }`);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);
    gl.clearColor(.026,.041,.055,1);
    gl.enableVertexAttribArray(0);
    gl.enableVertexAttribArray(1);
  }
  const uniforms = {};
  const uniform = name => uniforms[name] ??= gl.getUniformLocation(program,name);
  function redraw() {
    if (visible && !frame) frame = requestAnimationFrame(draw);
  }
  function dist(tile, eye) {
    return Math.hypot(tile.x+6-eye[0],tile.y+6-eye[1]);
  }
  function urlFor(tile,high) {
    if (survey.transport==='byte-planes-v1') return high ? tile.count_file : tile.low_file;
    return tile.name+(high ? '' : '.low')+'.bin?v='+tile.version;
  }
  function unpack(bytes,count) {
    const src=new Uint8Array(bytes), dst=new Uint8Array(bytes.byteLength);
    for (let channel=0;channel<10;channel++) {
      let index=channel*count;
      for (let out=channel;out<dst.length;out+=10) dst[out]=src[index++];
    }
    return dst;
  }
  async function fetchTile(tile,high) {
    const id = urlFor(tile,high), generation = epoch;
    pending.add(id);
    flights++;
    try {
      const response = await fetch(mapUrl+id);
      if (!response.ok) throw Error('Missing tile ' + tile.name);
      const bytes = await response.arrayBuffer();
      if (epoch !== generation) return;
      const count=high ? tile.count : tile.low;
      if (bytes.byteLength!==count*10) throw Error('Incomplete point buffer');
      const vertices=id.endsWith('.gz') ? unpack(bytes,count) : bytes;
      const buffer = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
      gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.STATIC_DRAW);
      buffers.set(id,{buffer,count:bytes.byteLength/10,high,used:performance.now()});
    } catch(error) {
      if (epoch===generation) failed.add(id);
    } finally {
      flights--;
      if (epoch===generation) pending.delete(id);
      redraw();
    }
  }
  function visibleTiles(eye,forward,right,up,w,h) {
    let budget = 5500000;
    const wanted = [];
    // Same perspective as the vertex shader. Keep a tile if any part of
    // its bounding box could cross a frustum plane.
    const planes=[forward,shift(right,forward,w/(1.8*h)),shift(right.map(x=>-x),forward,w/(1.8*h)),
      shift(up,forward,1/1.8),shift(up.map(x=>-x),forward,1/1.8)];
    const sorted = survey.tiles.map(t => ({t,d:dist(t,eye)})).sort((a,b)=>a.d-b.d);
    for (const {t,d} of sorted) {
      if (view==='inside') {
        const ahead=(t.x+6-eye[0])*forward[0]+(t.y+6-eye[1])*forward[1];
        if (d>65 || (Math.abs(forward[2])<.12 && ahead < -13)) continue;
      }
      const high = camera.distance<=45 && d<20 && budget>0;
      if (high) budget-=t.count;
      if (t.bounds && planes.some(n=>n.reduce((sum,v,i)=>sum+v*(t.bounds[v>0?1:0][i]-eye[i]),0)<-.2)) continue;
      wanted.push([t,high]);
    }
    return wanted;
  }
  function stream(wanted) {
    // Fill the initial view with small tiles before downloading detail.
    const quick = wanted.slice(0,5).filter(([t,high])=>high && !buffers.has(urlFor(t,true)));
    const firstPass = quick.filter(([t])=>!buffers.has(urlFor(t,false)) && !pending.has(urlFor(t,false)) && !failed.has(urlFor(t,false)));
    for (const [t,high] of firstPass.length ? firstPass.map(([t])=>[t,false]) : wanted) {
      if (flights>=5) break;
      const id = urlFor(t,high);
      if (!pending.has(id) && !buffers.has(id) && !failed.has(id)) fetchTile(t,high);
    }
    // Keep nearby detail resident while bounding GPU memory on long flights.
    const cached = Array.from(buffers).sort((a,b)=>b[1].used-a[1].used);
    let points=0;
    for (const [id,item] of cached) {
      points+=item.count;
      if (points>12000000 && performance.now()-item.used>3000) {
        gl.deleteBuffer(item.buffer);
        buffers.delete(id);
      }
    }
  }
  function draw(time) {
    frame = 0;
    if (!visible || !survey) return;
    if (playing && route) {
      const index = Math.floor((time-playStart)*route.fps/1000);
      follow(clamp(index,0,route.samples.length-1));
      if (index >= route.samples.length-1) stop();
      else redraw();
    }
    const dt = Math.min(.07,(time-previous)/1000);
    previous=time;
    const {forward,right,up} = basis();
    if (keys.size) {
      const speed=dt*(keys.has('shift') ? 9 : 3);
      for (const [key,axis,k] of [['w',forward,1],['s',forward,-1],['a',right,-1],['d',right,1],['q',[0,0,1],-1],['e',[0,0,1],1]]) {
        if (keys.has(key)) camera.target=shift(camera.target,axis,k*speed);
      }
      redraw();
    }
    const {eye}=basis();
    cameraListener?.({mapId:map.id,eye,forward});
    const ratio=Math.min(devicePixelRatio,1.6);
    const w=Math.round(canvas.clientWidth*ratio), h=Math.round(canvas.clientHeight*ratio);
    if (canvas.width!==w || canvas.height!==h) {canvas.width=w;canvas.height=h;}
    gl.viewport(0,0,w,h);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    gl.uniform3fv(uniform('origin'),survey.origin_m || [0,0,0]);
    gl.uniform3fv(uniform('eye'),eye);
    gl.uniform3fv(uniform('forward'),forward);
    gl.uniform3fv(uniform('rightAxis'),right);
    gl.uniform3fv(uniform('upAxis'),up);
    gl.uniform2f(uniform('viewport'),w,h);
    gl.uniform2f(uniform('clipHeights'),minZ,Math.min(maxZ,$('cloud-cut').checked ? +$('cloud-z').value : 1e6));
    gl.uniform1f(uniform('byHeight'),+$('cloud-color').value);
    gl.uniform1f(uniform('brightness'),floorAnalysis.active() ? Number($('floor-opacity').value)/100 : 1);
    let count=0, detail=0, ready=0, errors=0;
    const wanted=visibleTiles(eye,forward,right,up,w,h);
    for (const [tile,high] of wanted) {
      const id=urlFor(tile,high);
      if (buffers.has(id)) ready++;
      if (failed.has(id)) errors++;
      const item = buffers.get(id) || buffers.get(urlFor(tile,!high));
      if (!item) continue;
      item.used=time;
      gl.bindBuffer(gl.ARRAY_BUFFER,item.buffer);
      gl.vertexAttribPointer(0,3,gl.SHORT,false,10,0);
      gl.vertexAttribPointer(1,3,gl.UNSIGNED_BYTE,true,10,6);
      gl.uniform1f(uniform('diameter'),(item.high ? .04 : .16)*$('cloud-size').value/100);
      gl.drawArrays(gl.POINTS,0,item.count);
      count+=item.count;
      if (item.high) detail+=item.count;
    }
    floorAnalysis.draw(gl,uniform);
    const phase=errors ? 'Some tiles failed' : ready===wanted.length ? '' : count ? 'Loading detail' : 'Loading 3D view';
    loading(phase,ready,wanted.length,errors);
    $('cloud-position').textContent=['X','Y','Z'].map((k,i)=>k+' '+eye[i].toFixed(1)).join('   ')+' m';
    $('cloud-detail').textContent=count ? (detail ? '4 cm detail' : '16 cm overview') : '';
    if ($('cloud-nav').offsetWidth) navigatorMap(eye,forward);
    if (flights<5) stream(wanted);
  }

  function mapXY(x,y) {
    return [(x-map.origin_xy_m[0])*mini.width/(map.shape[1]*map.resolution_m),mini.height-(y-map.origin_xy_m[1])*mini.height/(map.shape[0]*map.resolution_m)];
  }
  function navigatorMap(eye,forward) {
    const ctx=mini.getContext('2d');
    ctx.clearRect(0,0,mini.width,mini.height);
    if (floorImage?.naturalWidth) {
      ctx.save();ctx.translate(0,mini.height);ctx.scale(1,-1);
      ctx.globalAlpha=.52;ctx.drawImage(floorImage,0,0,mini.width,mini.height);ctx.restore();
    }
    ctx.fillStyle='#b5ece4';
    for (const station of survey.stations) {
      if (!inLayer(station)) continue;
      const [x,y]=mapXY(...station.xyz_m);
      ctx.fillRect(x-1,y-1,3,3);
    }
    if (route) {
      ctx.strokeStyle='#ffb94a';ctx.lineWidth=5;ctx.beginPath();
      for (const sample of route.samples) {
        const pos=sample.pose.location;
        ctx.lineTo(...mapXY(pos.x/100,pos.y/100));
      }
      ctx.stroke();
    }
    const [x,y]=mapXY(...(view==='inside'?eye:camera.target));
    ctx.save();ctx.translate(x,y);ctx.rotate(-Math.atan2(forward[1],forward[0]));
    ctx.fillStyle='#ffbb42';ctx.strokeStyle='#131b22';ctx.lineWidth=3;
    ctx.beginPath();ctx.moveTo(18,0);ctx.lineTo(-10,-10);ctx.lineTo(-6,0);ctx.lineTo(-10,10);ctx.closePath();ctx.fill();ctx.stroke();ctx.restore();
  }
  function inLayer(station) {
    return $('cloud-layer').value==='all' || String(station.layer)===$('cloud-layer').value;
  }
  function nearest(x,y) {
    let best, distance=Infinity;
    for (const station of survey.stations) {
      if (!inLayer(station)) continue;
      const d=Math.hypot(x-station.xyz_m[0],y-station.xyz_m[1]);
      if (d<distance) { best=station; distance=d; }
    }
    return best;
  }
  function stop() {
    playing=false;
    $('cloud-play').textContent='Play';
  }
  function freeFlight() {
    stop();
    route=null;
    onFrame=null;
    $('cloud-route').value='';
    $('cloud-playback').hidden=true;
  }
  function follow(index) {
    const {location,rotation}=route.samples[index].pose;
    camera.target=[location.x/100,location.y/100,location.z/100];
    camera.yaw=rotation.yaw*Math.PI/180;
    camera.pitch=rotation.pitch*Math.PI/180;
    camera.distance=0;
    $('cloud-time').value=index;
    $('cloud-frame').value=(index/route.fps).toFixed(1)+' / '+route.duration_seconds+' s';
    onFrame?.(index/route.fps);
  }
  function replay(doc,seconds,callback,id) {
    if (!visible || !survey || !doc) return;
    if (route?.sha256===doc.sha256 && onFrame===callback) return;
    stop();
    route=doc;
    $('cloud-route').value=id;
    onFrame=callback;
    view='inside';
    $('cloud-layer').value='all';
    $('cloud-cut').checked=false;
    minZ=-1e6;maxZ=1e6;
    $('cloud-time').max=route.samples.length-1;
    $('cloud-playback').hidden=false;
    follow(clamp(Math.round(seconds*route.fps),0,route.samples.length-1));
    redraw();
  }
  $('cloud-time').oninput=()=>{stop();follow(+$('cloud-time').value);redraw();};
  $('cloud-play').onclick=()=>{
    if (playing) {stop();return;}
    if (+$('cloud-time').value>=route.samples.length-1) follow(0);
    playStart=performance.now()-1000*$('cloud-time').value/route.fps;
    playing=true;
    $('cloud-play').textContent='Pause';
    redraw();
  };
  function perspective(name,point) {
    freeFlight();
    if (!survey) return;
    const old=basis().eye;
    if (name==='inside') {
      const station=point || nearest(old[0],old[1]);
      if (!station) {message('No observations on this level yet');return;}
      camera.target=station.xyz_m.slice();
      lastLocation=station;
      camera.distance=0;camera.pitch=-.055;
      camera.yaw=(station.heading ?? 90)*Math.PI/180;
    } else {
      const [x,y]=map.origin_xy_m;
      camera.target=[x+map.shape[1]*map.resolution_m/2,y+map.shape[0]*map.resolution_m/2,survey.stations[0].xyz_m[2]];
      camera.yaw=Math.PI/2;
      camera.pitch=name==='top' ? -Math.PI/2 : -1.06;
      camera.distance=1.25*map.resolution_m*Math.max(map.shape[0],map.shape[1]*canvas.clientHeight/Math.max(1,canvas.clientWidth));
    }
    view=name;
    document.querySelectorAll('#perspectives button').forEach((button,i)=>button.setAttribute('aria-pressed',['inside','orbit','top'][i]===name));
    $('world-help').textContent=name==='inside'?'Drag to look · Scroll to move · WASD fly · Q/E down/up':'Drag to orbit · Right drag to pan · Scroll to zoom';
    redraw();
  }
  function layerChanged() {
    if (!survey) return;
    const layer=map.layers.find(l=>String(l.id)===$('cloud-layer').value);
    minZ=layer ? layer.min_floor_m-.25 : -1e6;
    maxZ=layer ? layer.max_floor_m+2.5 : 1e6;
    floorImage=new Image();
    floorImage.onload=redraw;
    floorImage.src='/api/maps/'+map.id+'/tiles/'+(layer ? layer.id+'/occupancy' : '0/overview')+'.png';
    const point=nearest(...(lastLocation?.xyz_m || survey.stations[0].xyz_m));
    if (!point) message('No observations on this level yet');
    else {
      message('');

    }
    redraw();
  }
  function reset() {
    if (!survey) return;
    $('cloud-layer').value='all';$('cloud-cut').checked=false;
    $('cloud-color').value='0';$('cloud-size').value=135;
    camera.yaw=Math.PI/2;
    failed.clear();
    layerChanged();
    // Start in the central hall on the main walkway.
    const hall=map.environment==='sewer' && survey.stations.find(s=>s.layer===3 && Math.hypot(s.xyz_m[0]+31.4,s.xyz_m[1]+42.2)<.5);
    perspective('inside',hall || survey.stations[0]);
    if (hall) camera.yaw=-Math.PI/2;
  }
  async function load(first) {
    const generation=epoch;
    try {
      const [response,responseYaw]=await Promise.all(['cloud.json?packed=1','headings.json'].map(file=>fetch(mapUrl+file,{cache:'no-store'})));
      if (!response.ok) throw Error('This map has no RGB-D survey yet.');
      const data=await response.json();
      if (generation!==epoch || !visible) return;
      if (data.map_id!==map.id || data.identity.map_sha256!==map.map_sha256 || data.identity.rig_sha256!==map.rig_sha256) throw Error('Survey and map calibration differ.');
      const headings=responseYaw.ok ? await responseYaw.json() : [];
      if (generation!==epoch || !visible) return;
      data.stations.forEach((station,i)=>station.heading=headings[i]);
      survey=data;
      $('cloud-count').textContent=(data.count/1e6).toFixed(2)+' M points · '+data.stations.length.toLocaleString()+' viewpoints';
      $('survey-badge').textContent=map.environment.toUpperCase();
      $('survey-status').textContent=data.complete ? 'RGB-D survey' : 'Building · '+Math.floor(100*data.views/data.total)+'%';
      if (first) {
        $('cloud-z').min=Math.floor(Math.min(...map.layers.map(l=>l.min_floor_m))-1);
        $('cloud-z').max=Math.ceil(Math.max(...map.layers.map(l=>l.max_floor_m))+10);
        $('cloud-z').value=survey.stations[0].xyz_m[2]+2;
        $('cut-m').value=numberZ();
        $('cloud-layer').replaceChildren(new Option('All heights','all'));
        map.layers.forEach(l=>$('cloud-layer').add(new Option(l.name || 'Layer '+l.id,l.id)));
        reset();
      }
      if (!data.complete) refresh=setTimeout(()=>load(false),30000);
      redraw();
    } catch(error) {
      if (generation===epoch) { loading('');message(error.message); }
    }
  }
  function fitRegions(rows,axis='orbit') {
    perspective('orbit');
    if (!rows) return;
    const low=[0,1,2].map(k=>Math.min(...rows.map(r=>r.bounds[0][k])));
    const high=[0,1,2].map(k=>Math.max(...rows.map(r=>r.bounds[1][k])));
    camera.target=low.map((v,i)=>(v+high[i])/2);
    camera.distance=Math.max(6,1.45*Math.hypot(...high.map((v,i)=>v-low[i])));
    camera.pitch=axis==='orbit' ? -.83 : 0;
    camera.yaw=axis==='y' ? Math.PI : Math.PI/2;
    if (axis!=='orbit') {
      const along=axis==='y'?1:0;
      camera.distance=Math.max(5,(high[1-along]-low[1-along])/2+1.2*Math.max(high[2]-low[2],(high[along]-low[along])*canvas.clientHeight/canvas.clientWidth));
    }
    redraw();
  }
  async function analysis(enabled) {
    $('floor-panel').hidden=!enabled;
    $('world').classList.toggle('analyzing',enabled);
    $('floor-toggle').setAttribute('aria-pressed',enabled);
    if (enabled) {
      $('cloud-layer').value='all';$('cloud-cut').checked=false;
      layerChanged();
      perspective('orbit');
      try { await floorAnalysis.show(gl,mapUrl,redraw,fitRegions); }
      catch(error) { message(error.message); }
    }
    redraw();
  }
  $('floor-toggle').onclick=()=>{if (survey) analysis($('floor-panel').hidden);};
  $('cloud-settings').onclick=()=>{
    const expanded=$('world').classList.toggle('show-controls');
    $('cloud-settings').setAttribute('aria-expanded',expanded);
    redraw();
  };
  document.addEventListener('fullscreenchange',redraw);
  let initialAnalysis = new URLSearchParams(location.search).get('view')==='floors';
  let cameraListener;
  function close() {
    cameraListener?.(null);
    loading('');
    analysis(false);
    freeFlight();
    visible=false;
    clearTimeout(refresh);
    keys.clear();pointers.clear();
  }
  async function open(next,routes) {
    if (visible && map?.id===next?.id && opening) return opening;
    if (visible && survey && map?.id===next?.id) return;
    close();
    visible=true;
    $('cloud-route').replaceChildren(new Option('Free flight',''));
    for (const row of routes) $('cloud-route').add(new Option(row.name+' · '+(row.visual_scout?.samples?.some(s=>s.observable?.valid_depth_fraction_0_20m<.6) ? 'Check coverage' : row.state),row.id));
    if (!next) {message('Choose a map first.');return;}
    try {
      if (!program) createGL();
      if (next.id!==map?.id) {
        epoch++;
        for (const item of buffers.values()) gl.deleteBuffer(item.buffer);
        buffers.clear();pending.clear();failed.clear();survey=null;
        map=next;lastLocation=null;$('floor-toggle').hidden=true;
        mapUrl='/api/clouds/'+map.id+'/';
        $('cloud-count').textContent='';$('survey-status').textContent='';
        gl.clear(gl.COLOR_BUFFER_BIT);
        mini.getContext('2d').clearRect(0,0,mini.width,mini.height);
        message('');
      }
      if (!survey?.complete) {
        loading('Opening 3D survey');
        opening=load(!survey);
        const request=opening;
        await request;
        if (opening!==request) return;
        opening=null;
        if (!visible || map?.id!==next.id) return;
      } else redraw();
      if (survey && initialAnalysis && map.id==='1be2be1c8fa1f54756ab') {
        $('floor-toggle').hidden=false;
        initialAnalysis=false;
        await analysis(true);
      }
    } catch(error) { message(error.message); }
  }
  function zoom(delta) {
    if (route) freeFlight();
    if (view==='inside') camera.target=shift(camera.target,basis().forward,clamp(-delta*.006,-2,2));
    else camera.distance=clamp(camera.distance*Math.exp(delta*.0015),1,230);
    redraw();
  }
  canvas.addEventListener('wheel',event=>{event.preventDefault();zoom(event.deltaY);},{passive:false});
  canvas.oncontextmenu=event=>event.preventDefault();
  canvas.onpointerdown=event=>{
    canvas.focus({preventScroll:true});
    canvas.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId,[event.clientX,event.clientY]);
  };
  canvas.onpointermove=event=>{
    const old=pointers.get(event.pointerId);
    if (!old) return;
    if (route) freeFlight();
    const dx=event.clientX-old[0],dy=event.clientY-old[1];
    if (pointers.size>1) {
      const other=Array.from(pointers.values()).find(v=>v!==old);
      zoom(4*(Math.hypot(other[0]-old[0],other[1]-old[1])-Math.hypot(other[0]-event.clientX,other[1]-event.clientY)));
    } else if (event.buttons===2 || event.shiftKey) {
      const {right,up}=basis(), scale=Math.max(4,camera.distance)/canvas.clientHeight;
      camera.target=shift(shift(camera.target,right,-dx*scale),up,dy*scale);
    } else {
      camera.yaw+=dx*(view==='inside' ? .005 : -.005);
      camera.pitch=clamp(camera.pitch-dy*.005,-Math.PI/2,Math.PI/2);
    }
    pointers.set(event.pointerId,[event.clientX,event.clientY]);
    redraw();
  };
  canvas.onlostpointercapture=event=>pointers.delete(event.pointerId);
  window.addEventListener('keydown',e=>{
    if (!visible || (document.body.dataset.mode==='review' && document.activeElement!==canvas) || document.querySelector('dialog[open]') || e.altKey || e.ctrlKey || e.metaKey || ['INPUT','SELECT'].includes(e.target.tagName)) return;
    const key=e.key.toLowerCase();
    if (['w','a','s','d','q','e','shift'].includes(key)) {if (route) freeFlight();keys.add(key);redraw();}
  });
  window.addEventListener('keyup',e=>keys.delete(e.key.toLowerCase()));
  window.addEventListener('blur',()=>keys.clear());
  mini.onclick=e=>{
    if (!survey) return;
    const rect=mini.getBoundingClientRect();
    const x=(e.clientX-rect.left)/rect.width*map.shape[1]*map.resolution_m+map.origin_xy_m[0];
    const y=(rect.bottom-e.clientY)/rect.height*map.shape[0]*map.resolution_m+map.origin_xy_m[1];
    const station=nearest(x,y);
    if (station) { $('cloud-cut').checked=false;perspective('inside',station); }
  };
  $('inside').onclick=()=>perspective('inside',lastLocation);
  $('orbit-view').onclick=()=>perspective('orbit');
  $('top-view').onclick=()=>perspective('top');
  $('cloud-layer').onchange=()=>{ $('cloud-cut').checked=false; layerChanged(); };
  $('cloud-cut').onchange=redraw;
  $('cloud-z').oninput=()=>{ $('cloud-cut').checked=true;$('cut-m').value=numberZ();redraw(); };
  function numberZ() {return Number($('cloud-z').value).toFixed(2)+' m';}
  $('cloud-size').oninput=redraw;
  $('cloud-color').onchange=redraw;
  $('cloud-reset').onclick=()=>{if (floorAnalysis.active()) fitRegions(null); else reset();};
  $('cloud-full').onclick=()=>document.fullscreenElement ? document.exitFullscreen() : $('world').requestFullscreen();
  $('minimize').onclick=()=>{
    const small=$('cloud-nav').classList.toggle('small-nav');
    $('minimize').setAttribute('aria-expanded',!small);$('minimize').textContent=small?'+':'−';
  };
  new ResizeObserver(redraw).observe(canvas);
  function seek(seconds) {
    if (!route) return;
    follow(clamp(Math.floor(seconds*route.fps+1.e-6),0,route.samples.length-1));
    redraw();
  }
  return {onCamera(listener){cameraListener=listener;},open,close,replay,freeFlight,stop,seek,exitAnalysis:()=>analysis(false)};
})();
