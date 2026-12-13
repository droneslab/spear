/*
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
*/
'use strict';
window.worldBuilder=(()=>{
  const el=k=>document.getElementById('wb-'+k), panel=document.getElementById('world-builder');
  const form=el('form'), fields=form.elements, streams=['layout','materials','clutter','lighting'];
  let loaded=false, existing, rendered, active, jobs=[], revision=0, timer, busy=false;
  async function api(path,spec){
    const response=await fetch('/api/worlds/'+path,spec?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(spec)}:{});
    const result=await response.json();
    if(!response.ok) throw Error(result.error || 'World request failed');
    return result;
  }
  function status(text){el('status').textContent=text;}
  for(const name of streams){
    const row=document.createElement('label');
    row.innerHTML='<input type="checkbox" name="lock_'+name+'"> Lock '+name+' <input type="number" name="'+name+'" min="0" max="4294967295" required>';
    el('seeds').append(row);
  }
  function spec(){
    const seeds={};
    streams.forEach((k,i)=>{
      const locked=fields['lock_'+k].checked;
      fields[k].readOnly=!locked;
      if(!locked)fields[k].value=(+fields.seed.value+i)%4294967296;
      seeds[k]=+fields[k].value;
    });
    return {seed:+fields.seed.value,seeds,building:{width_m:+fields.width.value,length_m:+fields.buildingLength.value},
      pool:{length_m:+fields.poolL.value,width_m:+fields.poolW.value},lighting:{ambient_target_lux:+fields.lux.value},
      appearance:{clutter:fields.clutterLevel.value,damage:+fields.damage.value,dampness:+fields.dampness.value}};
  }
  function populate(s){
    const values={seed:s.seed,width:s.building.width_m,buildingLength:s.building.length_m,poolL:s.pool.length_m,poolW:s.pool.width_m,
      lux:s.lighting.ambient_target_lux,...s.appearance,clutterLevel:s.appearance.clutter,...s.seeds};
    for(const [k,v] of Object.entries(values)) if(fields[k])fields[k].value=v;
    for(const k of streams)fields['lock_'+k].checked=k in s.seeds;
    refresh();
  }
  function draw(s){
    const {width_m:w,length_m:h}=s.spec.building;
    const svg=el('plan');svg.setAttribute('viewBox',[-1,-1,w+2,h+2].join(' '));
    const [x,y,X,Y]=s.basin;
    const rect=(a,b,c,d,color)=>`<rect x="${a}" y="${h-d}" width="${c-a}" height="${d-b}" fill="${color}"/>`;
    const label=(a,b,t)=>`<text x="${a}" y="${h-b}" fill="#f5f3e9" font-size=".91" font-weight="600" text-anchor="middle" paint-order="stroke" stroke="#11212e" stroke-width=".16">${t}</text>`;
    let html=rect(0,0,w,h,'#263c44')+rect(x,y,X,Y,'#12303f');
    for(let i=0;i<5;i++)html+=rect(x+.3,y+(i+.5)*(Y-y)/5,X-.3,y+(i+.5)*(Y-y)/5+.08,'#336278');
    for(const item of s.objects){
      if(!item.solid || item.at[2]-item.size[2]/2>1.9 || ['Roof','Floor','Basin','Truss','Fixture','Pipe'].includes(item.kind))continue;
      const [a,b]=item.at,[c,d]=item.size;
      html+=rect(a-c/2,b-d/2,a+c/2,b+d/2,item.kind==='Wall'?'#a6b6bd':'#ba8156');
    }
    html+='<polygon points="'+s.loop.map(([a,b])=>a+','+(h-b)).join(' ')+'" stroke="#6be3be" stroke-width=".16" stroke-dasharray=".4 .25" fill="none"/>';
    for(const [k,[a,b,c,d]] of Object.entries(s.rooms)) if(k!=='Deck') html+=label((a+c)/2,(b+d)/2+(k==='Service'?.45:0),k);
    svg.innerHTML=html+label((x+X)/2,(y+Y)/2,'DRAINED · '+s.spec.pool.length_m+' × '+s.spec.pool.width_m+' m');
    const report=s.lighting_report;
    el('stats').textContent=s.name+' · '+s.objects.length+' modules · '+s.lights.length+' lights · Mint line shows the planned loop. Direct-light estimate at 1 m with beacon off: '+report.estimated_mean_lux.toFixed(1)+' lux mean. '+Object.entries(report.room_means).map(([k,v])=>k+' '+v.toFixed(1)).join(' · ');
  }
  function refresh(){
    const n=++revision;
    clearTimeout(timer); active=null; existing=null;
    el('state').textContent='Checking design';
    el('build').textContent='Checking design…';
    el('build').disabled=true;
    status('Updating layout…');
    const data=spec();
    if(!form.checkValidity()){el('state').textContent='Invalid settings';el('build').textContent='Fix settings';status('Check parameter ranges');return;}
    timer=setTimeout(async()=>{
      try{
        const s=await api('plan',data);
        if(n!==revision)return;
        active=s;draw(s);status('Checking world history…');update(jobs);
      }catch(e){if(n===revision){el('build').textContent='Check settings';el('state').textContent='Preview unavailable';status(e.message);}}
    },180);
  }
  let routes=[];
  function update(list,currentRoutes=routes){
    if(arguments.length>1)loaded=true;
    routes=currentRoutes;
    jobs=list;
    if(panel.hidden)return;
    const history=jobs.filter(j=>j.kind==='world');
    const blocker=jobs.find(j=>j.kind==='collect' && j.status==='running');
    function progress(job){
      if(job.error)return job.error;
      if(job.result?.map_id){
        const proposal=jobs.find(j=>j.id===job.result.proposal_job);
        const candidates=routes.filter(r=>proposal?.result?.route_ids?.includes(r.id));
        const valid=candidates.filter(r=>r.validation?.native && r.validation.passed).length;
        const report=job.result.report;
        return Math.round(report.largest_region_m2)+' m² connected · '+report.points.toLocaleString()+
          ' points · proposals '+(proposal?.status || 'pending')+' · '+candidates.length+' routes · '+valid+' validated';
      }
      if(job.status==='pending' && blocker)return 'Waiting for '+blocker.id+' to release Unreal';
      return job.progress?.phase || job.progress?.stage || 'waiting for the worker';
    }
    const signature=JSON.stringify(history.map(j=>[j.id,j.status,progress(j)]));
    if(rendered!==signature){
    rendered=signature;
    el('history').replaceChildren();
    for(const job of history){
      const row=document.createElement('div'),button=document.createElement('button');
      const message=progress(job);
      row.textContent='Pool '+job.arguments.spec.seed+' · '+job.arguments.environment.slice(-8)+' · '+job.status+' '+message;
      button.textContent='Load parameters';button.onclick=()=>populate(job.arguments.spec);
      row.append(button);
      if(job.result?.map_id){
        const a=document.createElement('a');a.href='?view=split&map='+job.result.map_id;a.textContent='Open map ↗';row.append(a);
        const b=document.createElement('button');b.textContent='Light check';
        b.onclick=async()=>{
          const report=await api(job.arguments.environment);
          b.remove();
          const caption=document.createElement('p');
          caption.textContent=report['light-check'].display+' · same exposure across all views';
          row.append(caption);
          for(const frame of report['light-check'].views){
            const img=new Image();img.src='/api/worlds/'+job.arguments.environment+'/'+frame.zone+'-'+frame.power+'.jpg';img.title=frame.zone+' '+frame.power+'%';
            const figure=document.createElement('figure'),caption=document.createElement('figcaption');
            caption.textContent=img.title+' · '+Math.round(100*frame.valid_depth)+'% valid depth';
            const a=document.createElement('a');a.href=img.src;a.target='_blank';a.append(img);
            figure.append(a,caption);row.append(figure);
          }
        };
        row.append(b);
      }
      el('history').append(row);
    }
    if(!history.length)el('history').textContent='No builds submitted.';
    }
    if(!active || !loaded)return;
    existing=history.find(j=>j.arguments.environment===active?.alias && j.status!=='cancelled');
    const ready=existing?.status==='complete' && existing.result?.map_id;
    const failed=['failed','interrupted'].includes(existing?.status);
    const label=ready?'Ready for review':failed?'Build stopped':existing?.status==='running'?'Building':existing?'Queued':'New design';
    el('state').textContent=label;
    el('build').disabled=busy;
    el('build').textContent=busy?'Submitting…':ready?'Open in Plan →':existing?(failed?'Review job':'Track build'):'Build world';
    status(existing ? label+' · '+progress(existing) : 'Preview only · Build to create the Unreal map, survey it and propose routes.');
  }
  form.oninput=refresh;form.onsubmit=e=>e.preventDefault();
  el('roll').onclick=()=>{fields.seed.value=crypto.getRandomValues(new Uint32Array(1))[0];refresh();};
  el('save').onclick=()=>{
    if(!active)return;
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(active.spec,null,2)],{type:'application/json'}));
    a.download=active.alias+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
  el('load').onchange=async e=>{try{populate((await api('plan',JSON.parse(await e.target.files[0].text()))).spec);}catch(err){status(err.message);}};
  el('build').onclick=async()=>{
    if(!active||busy)return;
    if(existing?.result?.map_id && existing.status==='complete'){
      location.assign('?view=split&map='+encodeURIComponent(existing.result.map_id));
      return;
    }
    if(existing){el('jobs').click();return;}
    busy=true;update(jobs);
    try{const j=await api('generate',active.spec);update([j,...jobs.filter(v=>v.id!==j.id)]);status(j.id+' · '+j.status);}
    catch(e){busy=false;update(jobs);status(e.message);return;}
    busy=false;update(jobs);
  };
  el('jobs').onclick=()=>document.getElementById('show-jobs').click();
  function open(){if(!active)refresh();update(jobs);}
  return {update,open};
})();
