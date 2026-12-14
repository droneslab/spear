/*
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
*/
'use strict';

window.sequenceExplorer=(()=>{
  const $=name=>document.getElementById('seq-'+name);
  let pinned=null, sequence, generation=0, playing=false, loading=false, timer, desired, imageURL, pixels=[];
  const index=()=>Number($('frame').value);
  const power=()=>sequence.schedule.powers_percent[+$('light').value];
  const exposure=()=>sequence.schedule.exposures_us[+$('exposure').value];
  const url=id=>'/api/sequences/'+encodeURIComponent(id);
  let activeFrame,prefetchTimer;
  const frames=new Map();
  function frameData(path) {
    if (frames.has(path)) return frames.get(path);
    const controller=new AbortController();
    activeFrame={path,controller};
    const request=fetchOK(path,controller.signal).then(r=>r.blob()).catch(error=>{
      frames.delete(path);
      throw error;
    });
    frames.set(path,request);
    if (frames.size>6) frames.delete(frames.keys().next().value);
    return request;
  }
  async function fetchOK(path,signal) {
    const response=await fetch(path,{signal});
    if (!response.ok) throw Error((await response.json()).error || 'Sequence unavailable');
    return response;
  }
  function draw() {
    const stage=$('map-stage'), w=stage.clientWidth, h=stage.clientHeight;
    if (!sequence || w<=56 || h<=56) return;
    // Size the bitmap from its container so it cannot resize its own flex row.
    const canvas=$('map'), ctx=canvas.getContext('2d'), ratio=window.devicePixelRatio || 1;
    const width=Math.round(w*ratio), height=Math.round(h*ratio);
    if (canvas.width!==width) canvas.width=width;
    if (canvas.height!==height) canvas.height=height;
    ctx.setTransform(width/w,0,0,height/h,0,0);
    ctx.clearRect(0,0,w,h);
    const samples=sequence.route.samples;
    const xs=samples.map(s=>s.pose.location.x/100),ys=samples.map(s=>s.pose.location.y/100);
    const left=Math.min(...xs),right=Math.max(...xs),low=Math.min(...ys),high=Math.max(...ys);
    const scale=Math.min((w-56)/Math.max(1,right-left),(h-56)/Math.max(1,high-low));
    const point=(x,y)=>[w/2+(x-(left+right)/2)*scale,h/2-(y-(low+high)/2)*scale];
    pixels=xs.map((x,i)=>point(x,ys[i]));
    const step=Math.max(1,Math.ceil(35/scale));
    ctx.strokeStyle='#293540';ctx.lineWidth=1;ctx.beginPath();
    for (let x=Math.floor((left-30/scale)/step)*step;x<right+30/scale;x+=step) {
      const px=point(x,0)[0];ctx.moveTo(px,0);ctx.lineTo(px,h);
    }
    for (let y=Math.floor((low-30/scale)/step)*step;y<high+30/scale;y+=step) {
      const py=point(0,y)[1];ctx.moveTo(0,py);ctx.lineTo(w,py);
    }
    ctx.stroke();
    ctx.fillStyle='#bdc9d0';ctx.font='11px monospace';ctx.fillText('XY · '+step+' m grid',10,17);
    function path(points,color) {
      ctx.lineWidth=3;ctx.strokeStyle=color;ctx.beginPath();points.forEach(p=>ctx.lineTo(...p));ctx.stroke();
    }
    path(pixels,'#72bcb9');path(pixels.slice(0,index()+1),'#ffc359');
    ctx.fillStyle='#eee';ctx.fillText('S',pixels[0][0]+10,pixels[0][1]);ctx.fillText('E',pixels.at(-1)[0]+10,pixels.at(-1)[1]);
    const pose=samples[index()].pose;
    ctx.translate(...pixels[index()]);ctx.rotate(-pose.rotation.yaw*Math.PI/180);
    ctx.beginPath();ctx.moveTo(12,0);ctx.lineTo(-7,-7);ctx.lineTo(-4,0);ctx.lineTo(-7,7);ctx.closePath();
    ctx.strokeStyle='#0a0e12';ctx.lineWidth=2;ctx.stroke();ctx.fillStyle='#ffc359';ctx.fill();
    $('pose').textContent=['x','y','z'].map(k=>k.toUpperCase()+' '+(pose.location[k]/100).toFixed(2)+' m').join(' · ')+' · yaw '+pose.rotation.yaw.toFixed(1)+'°';
  }
  function stop() {playing=false;$('play').textContent='Play';}
  function update() {
    if (!sequence) return;
    const mode=$('mode').value,relit=['relight','direct','error'].includes(mode),ref=mode==='reference';
    const photo=['A','F','A+F'].includes(mode),signed=['C1','C2'].includes(mode);
    $('channel').hidden=!(photo||signed);
    $('channel').options[0].textContent=signed?'Mean · RGGB':'RGB · Demosaiced';
    $('amplification').hidden=$('signed').hidden=!signed;
    $('signed').firstElementChild.textContent='−'+1/$('amplification').value;
    $('signed').lastElementChild.textContent='+'+1/$('amplification').value;
    $('stats').hidden=photo||signed;
    $('light').disabled=!relit;
    $('exposure').disabled=$('reset').disabled=!(relit||photo);
    $('light-value').value=relit?power()+'%':ref?'50%':photo?(mode==='A'?'0%':'100%'):'—';
    $('exposure-value').value=(relit||photo)?exposure().toLocaleString()+' µs':ref?'4,000 µs':'—';
    $('depth-row').hidden=mode!=='depth';
    $('range-value').value=$('range').value+' m';
    const frame=sequence.route.samples[index()];
    $('time-value').value='Frame '+(index()+1)+' / '+sequence.frames+' · '+(frame.timestamp_ns/1e9).toFixed(2)+' s';
    draw();
    const params=new URLSearchParams({mode,eye:$('eye').value,light:power(),exposure:exposure(),range:$('range').value});
    if (photo||signed) params.set('channel',$('channel').value);
    if (signed) params.set('amplification',$('amplification').value);
    if (pinned && mode==='relight') {
      params.set('compare',1);params.set('lightB',pinned.light);params.set('exposureB',pinned.exposure);
    }
    $('compare').disabled=mode!=='relight';
    $('compare').textContent=pinned?'Unpin '+pinned.light+'% · '+pinned.exposure+' µs':'Pin settings for comparison';
    $('measures').hidden=true;
    if ($('native').checked) params.set('native',1);
    desired=url(sequence.id)+'/frames/'+index()+'?'+params;
    clearTimeout(prefetchTimer);
    if(activeFrame && activeFrame.path!==desired) activeFrame.controller.abort();
    $('export').href=desired+'&native=1';
    $('export').download=sequence.id+'-'+index()+'-'+mode+((photo||signed)?'-'+$('channel').value:'')+(photo?'-'+exposure()+'us':signed?'-'+$('amplification').value+'x':'')+'.png';
    $('csv').href=url(sequence.id)+'/trajectory.csv';
    $('busy').textContent='Loading frame '+(index()+1)+'…';
    $('busy').hidden=false;
    $('stage').classList.add('loading');
    clearTimeout(timer);
    timer=setTimeout(render,playing?0:65);
  }
  async function render() {
    if (!desired || loading) return;
    const target=desired,started=performance.now();
    loading=true;
    try {
      const blob=await frameData(target);
      if (target!==desired) return;
      const src=URL.createObjectURL(blob);
      const img=new Image();img.src=src;
      try {await img.decode();} catch(error){URL.revokeObjectURL(src);throw error;}
      if (target!==desired) {URL.revokeObjectURL(src);return;}
      $('image').src=src;$('image').hidden=false;
      if (imageURL) URL.revokeObjectURL(imageURL);
      imageURL=src;
      $('busy').hidden=true;$('stage').classList.remove('loading');
      const mode=$('mode').value;
      const channel=$('channel').value;
      const photo={A:'Ambient · flashlight off',F:'Flashlight only · 100% minus 0% · negatives clipped for display','A+F':'Full light · 100%'};
      const source=photo[mode]?photo[mode]+' · '+(channel==='all'?'Demosaiced RGB':channel+' plane · grayscale')+' · '+exposure().toLocaleString()+' µs':
        ['C1','C2'].includes(mode)?mode+' · '+(channel==='all'?'RGGB mean':channel+' plane')+' · signed linear coefficient · '+$('amplification').value+'× display · blue negative / orange positive':
        {direct:'Direct simulation at selected settings',error:'Absolute synthetic RAW error · black to yellow · 0–255 DN, clipped',sweep:'Sampled sweep · columns 10–100% · rows 250 to 66,667 µs',depth:'Optical-axis depth · blue near → red far · 0–'+$('range').value+' m · black invalid',valid:'White = valid geometry',normals:'Camera XYZ mapped to RGB · black invalid',
        reference:'Saved synthetic RAW · 50% · 4,000 µs',relight:'Reconstructed from coefficients · '+power()+'% · '+exposure().toLocaleString()+' µs'}[mode];
      $('caption').textContent=($('eye').value==='stereo'?'Left / Right':$('eye').value)+' · '+source+(['reference','relight','A','F','A+F'].includes(mode)?' · 12 dB · fixed gamma 1/2.2':'');
      if (pinned && mode==='relight') $('caption').textContent+=' · Top current / bottom '+pinned.light+'% at '+pinned.exposure+' µs';
      if (!$('native').checked && index()+1<sequence.frames && mode==='relight' && !pinned) {
        const next=target.replace('/frames/'+index()+'?', '/frames/'+(index()+1)+'?');
        prefetchTimer=setTimeout(()=>{if(desired===target) frameData(next).catch(()=>{});},playing?0:600);
      }
      if (playing) {
        if (index()===sequence.frames-1) stop();
        else timer=setTimeout(()=>{if(playing){$('frame').value=index()+1;update();}},Math.max(0,1000/sequence.route.fps-(performance.now()-started)));
      }
    } catch(error) {
      if (target===desired) {stop();$('image').hidden=true;$('busy').textContent=error.message;}
    } finally {
      loading=false;
      if (desired && target!==desired) {clearTimeout(timer);timer=setTimeout(render,0);}
    }
  }
  function close() {
    activeFrame?.controller.abort();frames.clear();clearTimeout(prefetchTimer);
    pinned=null;generation++;stop();desired=null;clearTimeout(timer);sequence=null;
    if (imageURL) URL.revokeObjectURL(imageURL);
    imageURL=null;$('image').hidden=true;
  }
  function reset() {
    $('light').value=sequence.schedule.powers_percent.indexOf(50);
    $('exposure').value=sequence.schedule.exposures_us.indexOf(4000);
    update();
  }
  async function choose() {
    close();
    const active=generation;
    $('view').hidden=true;$('error').textContent='Opening audited sequence…';
    try {
      const data=await (await fetchOK(url($('list').value))).json();
      if (generation!==active) return;
      sequence=data;
      $('frame').max=data.frames-1;$('frame').value=0;
      $('light').max=data.schedule.powers_percent.length-1;
      $('exposure').max=data.schedule.exposures_us.length-1;
      $('summary').textContent=data.frames+' poses · '+data.route.fps+' Hz · '+data.image_size.join(' × ')+' source · playback speed depends on rendering time';
      $('meta').textContent=JSON.stringify({directory:data.path,audit:data.audit,route_sha256:data.route.sha256,geometry:data.geometry,schedule:data.schedule,calibration:data.calibration},null,2);
      $('error').textContent='';$('view').hidden=false;reset();
    } catch(error) {if(generation===active) $('error').textContent=error.message;}
  }
  async function open(id) {
    close();
    const active=generation;
    $('view').hidden=true;$('error').textContent='Loading library…';
    try {
      const entries=await (await fetchOK('/api/sequences')).json();
      if (generation!==active) return;
      $('list').replaceChildren(...entries.map(entry=>new Option(entry.name,entry.id)));
      $('library').replaceChildren();
      for (const entry of entries) {
        const card=document.createElement('button');
        const thumbnail=new Image();thumbnail.loading='lazy';thumbnail.src=url(entry.id)+'/frames/0?mode=reference&eye=left';
        card.append(thumbnail,document.createTextNode(entry.name+' · Audited'));
        card.onclick=()=>{$('list').value=entry.id;choose();};
        $('library').append(card);
      }
      if (!entries.length) { $('error').textContent='Completed, audited sequences will appear here.';return; }
      if (id) $('list').value=id;
      if (!$('list').value) throw Error('Sequence not found');
      await choose();
    } catch(error) {if(active===generation) $('error').textContent=error.message;}
  }
  $('list').onchange=choose;
  $('native').onchange=update;
  $('compare').onclick=()=>{stop();pinned=pinned?null:{light:power(),exposure:exposure()};update();};
  $('stats').onclick=async ()=>{
    stop();
    const request=desired;
    const panel=$('measures');panel.hidden=false;panel.textContent='Computing native statistics…';
    try {
      const stats=await (await fetchOK(request.replace('/frames/','/statistics/'))).json();
      if (request!==desired) return;
      const qa=stats.qa;
      panel.textContent=stats.eye+' · '+stats.dark.toFixed(2)+'% below 1% signal · '+stats.clipped.toFixed(2)+'% clipped · '+
        (qa?'RAW PSNR '+(qa.raw_psnr_db?.toFixed(2) ?? '∞')+' dB · display SSIM '+qa.display_ssim.toFixed(5):'No direct reference for these settings');
      for (const [title,values] of [['Depth · 0–20 m · 1 m bins',stats.depth_histogram],['Sampled mean signal · 10–100% light',stats.brightness]]) {
        const bars=document.createElement('div');bars.className='seq-bars';
        values.forEach((v,i)=>{const bar=document.createElement('span');bar.title=title+' · bin '+(i+1)+' · '+v.toFixed(2);bar.style.height=Math.max(1,100*v/Math.max(1,...values))+'%';bars.append(bar);});
        const name=document.createElement('p');name.textContent=title;panel.append(name,bars);
      }
    } catch(error){panel.textContent=error.message;}
  };
  for (const name of ['frame','light','exposure','mode','eye','range','channel','amplification']) $(name).oninput=()=>{stop();update();};
  $('reset').onclick=()=>{stop();reset();};
  $('prev').onclick=()=>{stop();$('frame').value=index()-1;update();};
  $('next').onclick=()=>{stop();$('frame').value=index()+1;update();};
  $('play').onclick=()=>{
    if(playing){stop();return;}
    if(index()===sequence.frames-1) $('frame').value=0;
    playing=true;$('play').textContent='Pause';update();
  };
  $('map').onclick=e=>{
    const rect=$('map').getBoundingClientRect();
    let best=Infinity,nearest=0;
    pixels.forEach(([x,y],i)=>{const d=Math.hypot(e.clientX-rect.left-x,e.clientY-rect.top-y);if(d<best){best=d;nearest=i;}});
    stop();$('frame').value=nearest;update();
  };
  $('expand').onclick=()=>document.fullscreenElement ? document.exitFullscreen() : $('stage').requestFullscreen();
  new ResizeObserver(draw).observe($('map-stage'));
  return {open,close};
})();
