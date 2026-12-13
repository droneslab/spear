/*
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
*/
'use strict';

window.floorAnalysis = (() => {
  const $ = id => document.getElementById(id);
  const palette = ['#60a5fa','#a78bfa','#42c9c1','#c6de72','#ffc45d','#fb9162','#6bc5ff','#a795ff','#ee88bf','#42d6a1','#e8db88','#7bb6dd','#ff6898','#8892a1'];
  let data,buffer,redraw,focus,group=-1,region=-1;
  const active = () => !$('floor-panel').hidden && Boolean(data);
  const selected = r => (group<0 || r.group===group) && (region<0 || r.id===region);
  const color = i => palette[i%palette.length];
  function histogram() {
    const canvas=$('hist'),ctx=canvas.getContext('2d');
    const w=canvas.clientWidth,h=canvas.clientHeight;
    const ratio=window.devicePixelRatio;
    canvas.width=w*ratio;canvas.height=h*ratio;
    ctx.scale(ratio,ratio);
    const step=w/data.bins.length,peak=Math.max(...data.raw);
    const y=v=>h-22-(h-40)*Math.sqrt(v/peak);
    data.bins.forEach((z,i)=>{
      ctx.fillStyle='#8296b27a';
      ctx.fillRect(i*step,y(data.raw[i]),Math.max(1,step),h-22-y(data.raw[i]));
      ctx.fillStyle='#65cfc3';
      ctx.fillRect(i*step,y(data.hist[i]),Math.max(1,step),h-22-y(data.hist[i]));
    });
    ctx.strokeStyle='#a1d8d4';ctx.beginPath();
    data.smooth.forEach((v,i)=>ctx.lineTo((i+.5)*step,y(v)));
    ctx.stroke();
    ctx.font='10px monospace';ctx.textAlign='center';ctx.fillStyle='#a3afbc';
    for (let z=-8;z<=24;z+=4) ctx.fillText(z+' m',(z+10)*step*10,h-6);
    data.groups.forEach((g,i)=>{
      if (g.height===undefined) return;
      const x=(g.height+10)*step*10;
      ctx.fillStyle=color(i);
      ctx.globalAlpha=group===i || group<0 ? 1 : .38;
      ctx.fillRect(x-.5,14,1,h-36);
      ctx.beginPath();ctx.arc(x,10,group===i?5:3,0,Math.PI*2);ctx.fill();
    });
    ctx.globalAlpha=1;
  }
  function update(reset=false) {
    group=Number($('floor-group').value);
    const rows=data.regions.filter(r=>group<0 || r.group===group);
    if (reset) {
      $('floor-region').replaceChildren(new Option('All '+rows.length+' regions','-1'));
      rows.forEach((r,i)=>$('floor-region').add(new Option('#'+(i+1)+' · '+r.area.toFixed(1)+' m² · '+r.min.toFixed(1)+' to '+r.max.toFixed(1)+' m',r.id)));
    }
    region=Number($('floor-region').value);
    const chosen=rows.filter(selected);
    const area=chosen.reduce((a,r)=>a+r.area,0);
    const overlap=chosen.reduce((a,r)=>a+r.matched*r.area,0)/area;
    const cuts=chosen.reduce((a,r)=>a+r.cuts,0);
    const g=data.groups[group];
    const stats=[['Support area',area.toFixed(1)+' m²'],['Largest region',chosen[0].area.toFixed(1)+' m²'],['RGB-D overlap',(100*overlap).toFixed(1)+'%'],['Old cuts within regions',cuts]];
    if (g?.stability) stats.push(['Peak stability',g.stability+' / 4']);
    if (region<0) stats.push(['Prior scenes within 20 cm',g?g.scenes:data.matchedScenes+' / 120']);
    $('floor-stats').innerHTML=stats.map(([k,v])=>'<div>'+k+'<strong>'+v+'</strong></div>').join('');
    $('floor-fit').disabled=group<0 && region<0;
    histogram();redraw();
  }
  function pick(index) {
    $('floor-group').value=index;
    update(true);
  }
  function bin(e) {
    const rect=$('hist').getBoundingClientRect();
    return Math.max(0,Math.min(data.bins.length-1,Math.floor((e.clientX-rect.left)/rect.width*data.bins.length)));
  }
  function setup() {
    const options=$('floor-group');
    options.replaceChildren(new Option('All candidates','-1'));
    data.groups.forEach((g,i)=>options.add(new Option(g.label+' · '+g.regions+' regions',i)));
    options.onchange=()=>update(true);
    $('floor-region').onchange=()=>update();
    $('hist').onpointermove=e=>{
      const k=bin(e);
      $('hist-value').textContent=(data.bins[k]+.05).toFixed(2)+' m · '+data.hist[k].toFixed(1)+' m² flat / '+data.raw[k].toFixed(1)+' m² total';
    };
    $('hist').onclick=e=>{
      const z=data.bins[bin(e)]+.05;
      const heights=data.groups.filter(g=>g.height!==undefined);
      pick(heights.reduce((best,g,i)=>Math.abs(g.height-z)<Math.abs(heights[best].height-z)?i:best,0));
    };
    $('floor-count').textContent=data.groups.length-2+' elevation peaks · '+data.regions.length+' regions · '+data.cuts+' old cuts';
    $('floor-opacity').oninput=redraw;
    $('floor-cuts').onchange=redraw;
    $('floor-overlay').onchange=redraw;
    const showSelected=()=>focus(data.regions.filter(selected),$('floor-angle').value);
    $('floor-fit').onclick=showSelected;
    $('floor-angle').onchange=showSelected;
    $('floor-all').onclick=()=>{pick(-1);$('floor-angle').value='orbit';focus(null);};
    new ResizeObserver(()=>{if(active()) histogram();}).observe($('hist'));
    update(true);
    const query=new URLSearchParams(location.search);
    const requested=data.regions.find(r=>String(r.id)===query.get('surface'));
    if (requested) {
      pick(requested.group);
      $('floor-region').value=requested.id;
      update();
      if (['x','y'].includes(query.get('axis'))) $('floor-angle').value=query.get('axis');
      showSelected();
    }
  }
  async function show(gl,url,render,fit) {
    redraw=render;focus=fit;
    if (!data) {
      const [meta,points]=await Promise.all(['floors.json','floors.bin'].map(s=>fetch(url+s)));
      if (!meta.ok || !points.ok) throw Error('No floor analysis for this survey');
      const report=await meta.json(), bytes=await points.arrayBuffer();
      if (bytes.byteLength!==6*(report.cutStart+report.cuts)) throw Error('Incomplete support data');
      buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,bytes,gl.STATIC_DRAW);
      data=report;setup();
    }
    histogram();redraw();
  }
  function draw(gl,uniform) {
    if (!active()) return;
    gl.clear(gl.DEPTH_BUFFER_BIT);
    gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
    gl.vertexAttribPointer(0,3,gl.SHORT,false,6,0);
    gl.disableVertexAttribArray(1);
    gl.uniform1f(uniform('byHeight'),0);
    gl.uniform1f(uniform('brightness'),1);
    gl.uniform1f(uniform('diameter'),.155);
    gl.uniform2f(uniform('clipHeights'),-30,40);
    for (const r of data.regions) {
      if (!$('floor-overlay').checked || !selected(r)) continue;
      const rgb=parseInt(color(r.group).slice(1),16);
      gl.vertexAttrib3f(1,(rgb>>16)/255,((rgb>>8)&255)/255,(rgb&255)/255);
      gl.drawArrays(gl.POINTS,r.start,r.count);
    }
    if ($('floor-cuts').checked) {
      gl.disable(gl.DEPTH_TEST);
      gl.vertexAttrib3f(1,1,.12,.12);
      gl.uniform1f(uniform('diameter'),.45);
      gl.drawArrays(gl.POINTS,data.cutStart,data.cuts);
      gl.enable(gl.DEPTH_TEST);
    }
    gl.enableVertexAttribArray(1);
  }
  return {show,active,draw,regionId:()=>active() && region>=0 ? region : null};
})();
