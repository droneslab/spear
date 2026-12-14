/* Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel */
'use strict';
window.draftStudio=(()=>{
 const $=k=>document.getElementById('draft-'+k),panel=document.getElementById('world-builder');
 panel.innerHTML=`
 <div class="ws-heading"><div><h1 id="draft-name">Worlds</h1><p id="draft-info">Design environments and review them before route planning.</p></div>
 <div class="ws-row" id="draft-actions"><button id="draft-new">New world</button></div></div>
 <div id="draft-status" role="status"></div>
 <div id="draft-library">
 <div class="ws-bar"><label>Show <select id="draft-filter"><option>All worlds</option><option>Drafts</option><option>In review</option><option>Published</option><option>Archived</option></select></label>
 <input type="search" id="draft-search" placeholder="Find a world" aria-label="Find a world"></div>
 <div id="draft-summary" class="ws-stats"></div>
 <div id="draft-cards"></div></div>
 <div id="draft-main" hidden>
 <div class="ws-bar" id="draft-controls"><button id="draft-back">← Library</button>
 <label>Revision <select id="draft-history"></select></label><button id="draft-undo">Undo</button><button id="draft-redo">Redo</button>
 <button id="draft-params">Parameters</button><button id="draft-preview">Unreal preview</button><button class="primary" id="draft-approve">Approve for Plan</button></div>
 <div id="draft-progress"></div>
 <div class="draft-grid" id="draft-grid">
 <aside id="draft-chat"><h2>Design history</h2><div id="draft-thread"></div>
 <textarea id="draft-prompt" maxlength="4000" placeholder="Describe the next change…"></textarea>
 <button id="draft-submit">Update with GPT</button></aside>
 <div id="draft-stage"><div id="draft-screen"><canvas id="draft-view" tabindex="0" aria-label="Walk through draft"></canvas>
 <canvas id="draft-map" title="Click to move · double-click to resize"></canvas><span>Browser draft · approximate lighting</span></div>
 <div class="ws-row"><button id="draft-orbit">Orbit</button><button id="draft-top">Top</button><button id="draft-reset">Reset</button><button id="draft-full">Fullscreen</button>
 <label>Light <input type="range" min="0" max="100" value="45" id="draft-torch"></label>
 <label>EV <input type="range" min="-3" max="3" value="0" step=".25" id="draft-ev"></label>
 <label>Speed <select id="draft-speed"><option value="1">1 m/s</option><option value="3" selected>3 m/s</option><option value="6">6 m/s</option></select></label></div>
 <p>Drag to look · WASD to walk · Double-click a prop to reference it · Click the map to jump</p>
 <div class="ws-row"><button id="draft-pin">Save viewpoint</button><button id="draft-clear">Clear</button><div id="draft-pins"></div></div></div>
 </div>
 <div id="draft-review" hidden>
 <div class="ws-row"><select id="draft-shot" aria-label="Viewpoint"></select><select id="draft-power" aria-label="Flashlight"></select><button id="draft-render">Render new views</button></div>
 <div id="draft-images"></div></div>
 <div id="draft-warning"></div><div id="draft-stats" class="ws-stats"></div>
 </div>
 <dialog id="draft-parameters"><div class="ws-row"><h2>Parameters</h2><button id="draft-closeparams">Cancel</button></div><div id="draft-fields"></div><details><summary>Advanced seeds</summary><div id="draft-seeds"></div></details><button id="draft-save">Save revision</button></dialog>
 <dialog id="draft-create"><h2>New world</h2><label>Start with <select id="draft-kind"><option value="brief">English description</option><option value="pool">Municipal pool template</option></select></label><textarea id="draft-brief" maxlength="4000" placeholder="A library with a reading hall, quiet study rooms and a storage room…"></textarea><p id="draft-guide"></p><div class="ws-row"><button id="draft-cancel">Cancel</button><button class="primary" id="draft-generate">Create draft</button></div></dialog>
 <dialog id="draft-settings"><h2>World generation</h2><p id="draft-key"></p>
 <code>/home/yashturkar/Workspace/spear/tools/spear-run world configure</code><p>Run over SSH. Only submitted briefs and edits go to OpenAI.</p>
 <select id="draft-model" aria-label="GPT model"></select><button id="draft-test">Test connection</button><p id="draft-result"></p><button id="draft-close">Close</button></dialog>`;
 let current,rows=[],jobs=[],routes=[],views=[],walk,loading=false,started=false,redo=[],review=false,preview,approval,last='',configured=false;
 const notify=s=>$('status').textContent=s;
 const button=(name,fn)=>{const el=document.createElement('button');el.textContent=name;el.onclick=fn;return el;};
 const menu=(el,items)=>el.replaceChildren(...items.map(([name,id])=>new Option(name,id)));
 function metrics(el,values){
   el.replaceChildren(...values.map(([value,name])=>{const d=document.createElement('div'),b=document.createElement('strong');b.textContent=value;d.append(b,name);return d;}));
 }
 async function api(action='',body){
    const res=await fetch('/api/worlds/drafts'+(action?'/'+action:''),body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
    const value=await res.json();
    if(!res.ok)throw Error(value.error||'Request failed');
    return value;
 }
 async function run(fn,msg='Loading…'){
    if(loading)return;
    loading=true;notify(msg);$('main').inert=true;
    try{await fn();notify('');}catch(e){notify(e.message);}
    finally{loading=false;$('main').inert=false;}
 }
 async function refresh(){
    const data=await api();rows=data.rows;
    const {model,models}=data.settings;configured=data.settings.configured;
    $('key').textContent=configured?'Key configured · '+model:'No API key configured';
    menu($('model'),models.map(m=>[m,m]));$('model').value=model;
    $('test').disabled=!configured;$('result').textContent='';
 }
 function state(r){
   // Geometry is reusable. Preview and approval belong to a specific revision.
   const match=jobs.filter(j=>j.status!=='cancelled' && j.arguments.environment===r.alias &&
     (j.kind==='indoor' ? j.arguments.draft===r.id : j.kind==='world' && r.id===r.alias.split('_').at(-1)));
   const a=match.find(j=>j.kind==='world'||j.arguments.action==='approve'),v=match.find(j=>j.arguments.action==='preview');
   const j=v&&v.status!=='complete'?v:a||v,done=a?.result?.map_id;
   const status=done&&j===a?'Published':!j?'Draft':j.error||['failed','interrupted'].includes(j.status)?'Needs attention':
     j.status==='complete'?'Ready for review':(a?'Survey':'Preview')+(j.status==='running'?' running':' queued');
   return {a,v,j,status,done};
 }
 function library(){
   current=null;review=false;redo=[];$('main').hidden=true;$('library').hidden=false;$('new').hidden=false;
   $('name').textContent='Worlds';$('info').textContent='Design environments and review them before route planning.';
   cards();
 }
 function cards(){
   const all=rows.filter((r,i)=>rows.findIndex(t=>t.project===r.project)===i);
   const visible=all.filter(r=>!r.archived);
   const group=r=>r.archived?'Archived':state(r).done?'Published':state(r).j?'In review':'Drafts';
   metrics($('summary'),[[visible.length,'worlds'],...['Drafts','In review','Published'].map(k=>[visible.filter(r=>group(r)===k).length,k.toLowerCase()])]);
   const container=$('cards');container.replaceChildren();
   for(const r of all){
     const title=r.label||r.name;
     if(!title.toLowerCase().includes($('search').value.toLowerCase())||($('filter').value==='All worlds'?r.archived:group(r)!==$('filter').value))continue;
     const {a,v,status,done}=state(r);
     const box=document.createElement('article'),head=document.createElement('h2'),info=document.createElement('p'),foot=document.createElement('div');
     head.textContent=title;foot.className='ws-row';
     const open=()=>select(r.id);
     const cover=button('',open);cover.className='ws-cover';cover.setAttribute('aria-label','Open '+title);
     if(a?.kind==='world'&&done||v?.result?.views){
       const img=new Image();img.alt=title;img.src=v?.result?.views?'/api/worlds/drafts/'+v.id+'/v0-50.jpg':'/api/worlds/'+r.alias+'/deck-50.jpg';cover.append(img);
     }else{
       const canvas=document.createElement('canvas');cover.append(canvas);
       api(r.id).then(d=>thumbnail(canvas,d.scene)).catch(()=>cover.textContent='Open design');
     }
     const revisions=rows.filter(t=>t.project===r.project).length;
     const area=a?.result?.report?.largest_region_m2||r.area;
     info.textContent=[status,area?Math.round(area)+' m²'+(done?'':' estimated'):'',done?routes.filter(t=>t.map_id===done).length+' routes':revisions+' revisions'].filter(Boolean).join(' · ');
     const options=document.createElement('select');options.setAttribute('aria-label','Manage '+title);
     menu(options,[['Manage',''],['Rename','rename'],['Duplicate','copy'],[r.archived?'Restore':'Archive','archive']]);
     options.onchange=()=>run(async()=>{
       const action=options.value;options.value='';
       if(action==='copy'){
         const d=await api('duplicate',{id:r.id});
         await api('library',{id:d.id,label:(title+' copy').slice(0,80)});
         await refresh();await show(d);return;
       }
       const data=action==='rename'?{label:prompt('World name',title)}:{archived:!r.archived};
       if(data.label===null)return;
       await api('library',{id:r.id,...data});await refresh();cards();
     });
     foot.append(button('Open',open),options);
     if(done)foot.append(button('Open in Plan ↗',()=>plan(done)));
     box.append(cover,head,info,foot);container.append(box);
   }
   if(!container.children.length)container.textContent='No worlds match this view.';
 }
 function thumbnail(canvas,s){
   const w=s.spec.width||s.spec.building.width_m,h=s.spec.length||s.spec.building.length_m;
   const c=canvas.getContext('2d');canvas.width=960;canvas.height=420;
   const k=Math.min(880/w,360/h);c.translate(480-k*w/2,210+k*h/2);c.scale(k,-k);
   c.fillStyle='#253741';c.fillRect(0,0,w,h);
   for(const o of s.objects){
     const [x,y,z]=o.at,[a,b,t]=o.size;if(z-t/2>1.6||z+t/2<.1)continue;
     c.fillStyle=o.kind==='Wall'?'#bdd3e1':o.kind==='rack'?'#80b4cb':'#bc9d63';
     c.fillRect(x-a/2,y-b/2,Math.max(.22,a),Math.max(.22,b));
   }
 }
 const plan=id=>location.assign('?view=split&map='+encodeURIComponent(id));
 $('search').oninput=$('filter').onchange=cards;
 $('new').onclick=()=>{$('kind').onchange();$('create').showModal();};
 $('kind').onchange=()=>{
   const pool=$('kind').value==='pool';$('brief').hidden=pool;
   $('guide').textContent=pool?'Start with a drained pool, then adjust dimensions and materials.':configured?'One GPT request · Single floor with connected rooms':'Add an API key in Settings to enable English descriptions.';
   $('generate').disabled=!pool&&!configured;
 };
 $('cancel').onclick=()=>$('create').close();
 $('generate').onclick=()=>run(async()=>{
   const pool=$('kind').value==='pool';$('create').close();
   const d=pool?await api('pool',{spec:{seed:crypto.getRandomValues(new Uint32Array(1))[0]}}):await api('prompt',{prompt:$('brief').value});
   $('brief').value='';await refresh();await show(d);
 },'Creating draft…');
 const poolSpec=b=>({width:b.building.width_m,length:b.building.length_m,poolLength:b.pool.length_m,poolWidth:b.pool.width_m,lux:b.lighting.ambient_target_lux,damage:b.appearance.damage,dampness:b.appearance.dampness,clutter:['low','medium','high'].indexOf(b.appearance.clutter),...b.seeds});
 function params(){
   const s=current.scene,pool=!!s.basin;
   const fields=pool?poolSpec(s.spec):{width:s.spec.width,length:s.spec.length,corridor:s.spec.corridor,lux:s.spec.lux,clutter:s.spec.clutter,damage:s.spec.damage,layout:s.spec.seed,materials:s.seeds?.materials??s.spec.seed,objects:s.seeds?.clutter??s.spec.seed,lighting:s.seeds?.lighting??s.spec.seed};
   $('fields').replaceChildren();$('seeds').replaceChildren();
   for(const [key,val] of Object.entries(fields)){
     const advanced=['layout','materials','objects','lighting'].includes(key);
     const input=document.createElement('input'),label=document.createElement('label');
     const limits={width:[pool?38:12,pool?80:100,1],length:[pool?28:12,pool?60:80,1],poolLength:[15,50,.5],poolWidth:[8,25,.5],lux:[1,pool?100:150,1],damage:[0,1,.05],dampness:[0,1,.05],clutter:[0,pool?2:1,pool?1:.05],corridor:[2,8,.25]};
     Object.assign(input,{name:key,type:'number',value:val,step:advanced?1:'any'});
     label.append(key+(advanced?' seed':key==='lux'?'':key==='clutter'&&pool?' (0–2)':''),input);
     if(!advanced){
       const [min,max,step]=limits[key],slider=document.createElement('input');
       Object.assign(slider,{type:'range',min,max,step,value:val});
       slider.oninput=()=>input.value=slider.value;
       input.oninput=()=>slider.value=input.value;
       input.before(slider);
     }
     $(advanced?'seeds':'fields').append(label);
   }
   $('parameters').showModal();
 }
 $('params').onclick=params;$('closeparams').onclick=()=>$('parameters').close();
 $('save').onclick=()=>run(async()=>{
   const f=Object.fromEntries([...$('parameters').querySelectorAll('input[name]')].map(i=>[i.name,+i.value]));
   const s=structuredClone(current.scene.spec);
   $('parameters').close();
   if(current.scene.basin){
     Object.assign(s.building,{width_m:f.width,length_m:f.length});
     Object.assign(s.pool,{length_m:f.poolLength,width_m:f.poolWidth});
     Object.assign(s.appearance,{clutter:['low','medium','high'][f.clutter],damage:f.damage,dampness:f.dampness});
     s.lighting.ambient_target_lux=f.lux;s.seeds={layout:f.layout,materials:f.materials,lighting:f.lighting,clutter:f.objects};
     await change('pool',{spec:s});
   }else{
     const {layout,materials,lighting,objects,...values}=f;
     await change('edit',{spec:{...s,...values,seed:layout},seeds:{materials,lighting,clutter:objects}});
   }
 });
 function conversation(history){
   $('thread').replaceChildren();
   for(const [i,r] of [...history].reverse().entries()){
     const prev=history.find(x=>x.id===r.parent);
     const diff=prev?Object.keys(r.spec).filter(k=>JSON.stringify(r.spec[k])!==JSON.stringify(prev.spec[k])):[];
     const b=button('Revision '+(i+1)+' · '+new Date(r.created||Date.now()).toLocaleDateString(),()=>select(r.id));
     b.setAttribute('aria-pressed',current.id===r.id);
     const p=document.createElement('p'),small=document.createElement('small');
     p.textContent=r.prompt;if(r.id===current.id&&current.metadata.model)p.textContent+=' · '+current.metadata.model+' · '+(current.metadata.usage?.total_tokens||0)+' tokens';
     const changes=diff.map(k=>typeof r.spec[k]==='number'?k+' '+prev.spec[k]+' → '+r.spec[k]:k);
     small.textContent=(changes.length?changes.join(' · '):prev?'Updated scene':'Created '+r.rooms.length+' rooms')+' · '+r.objects+' objects';
     b.append(p,small);$('thread').append(b);
   }
   const selected=$('thread').querySelector('[aria-pressed=true]');
   if(selected)$('thread').scrollTop=selected.offsetTop;
 }
 async function show(d){
   const retain=current?.project===d.project;
   current=d;review=false;$('new').hidden=$('library').hidden=true;$('main').hidden=false;
   const history=rows.filter(r=>r.project===d.project);
   const s=d.scene;
   $('name').textContent=history[0]?.label||d.name;
   $('info').textContent=[s.basin?'Municipal pool':'Indoor design',d.metadata.model,d.metadata.usage?.total_tokens&&d.metadata.usage.total_tokens+' tokens'].filter(Boolean).join(' · ');
   menu($('history'),history.map((r,i)=>['Rev '+(history.length-i),r.id]));
   $('history').value=d.id;$('undo').disabled=!history.some(r=>r.id===d.parent);$('redo').disabled=!redo.length;
   $('prompt').value='';$('submit').hidden=$('prompt').hidden=!!s.basin;
   conversation(history);
   const b=s.basin?poolSpec(s.spec):s.spec;
   metrics($('stats'),[[b.width+' × '+b.length,'footprint (m)'],[Object.keys(s.rooms).length,'rooms'],[s.props?.length??s.objects.length,'objects'],[b.lux,'target lux']]);
   $('warning').textContent=s.warnings?.join(' / ')||'';
   views=JSON.parse(localStorage.getItem('views-'+d.id)||'[]');
   renderPins();update(jobs);design();
   walk=await import('./walk.js');
   await walk.load(s.basin?{...s,spec:b,props:[]}:s,retain);
 }
 function renderPins(){
   $('pins').replaceChildren();
   views.forEach(({name,pose,image})=>{
     const b=button(name,()=>walk.jump(pose));const img=new Image();img.src=image;b.prepend(img);$('pins').append(b);
   });
   $('clear').disabled=!views.length;
   $('pin').textContent='Save viewpoint · '+views.length+'/8';
 }
 function savePins(){localStorage.setItem('views-'+current.id,JSON.stringify(views));renderPins();}
 $('pin').onclick=()=>run(()=>{
   if(views.length>=8)throw Error('Eight viewpoints saved');
   const pose=walk.bookmark(),name=prompt('Viewpoint name','View '+(views.length+1));
   if(name){views.push({name,pose,image:walk.thumbnail()});savePins();}
 });
 $('clear').onclick=()=>{views=[];savePins();};
 function select(id,undo=false){return run(async()=>{
   if(!undo)redo=[];
   const comparePrevious=review;
   await show(await api(id));
   if(comparePrevious && (preview?.result?.views || approval?.kind==='world'&&approval.result?.map_id))await reviewShots();
 });}
 $('back').onclick=()=>run(async()=>{await refresh();library();});
 $('history').onchange=()=>select($('history').value);
 $('undo').onclick=()=>{redo.push(current.id);select(current.parent,true);};
 $('redo').onclick=()=>select(redo.pop(),true);
 async function change(action,extra){
   const d=await api(action,{id:current.id,...extra});redo=[];await refresh();await show(d);
 }
 $('submit').onclick=()=>run(()=>change('prompt',{prompt:$('prompt').value}),'Updating with GPT…');
 function design(){
   review=false;$('grid').hidden=false;$('review').hidden=true;$('images').replaceChildren();update(jobs);
 }

 const jobsPanel=()=>document.getElementById('show-jobs').click();
 async function queue(action){
   const points=views.length?views.map(v=>v.pose):current.scene.loop.slice(0,3).map(([x,y],i)=>[x,y,1,i?90:0,0]);
   const job=await api(action,{id:current.id,views:points});
   update([job,...jobs.filter(j=>j.id!==job.id)]);
 }
 $('approve').onclick=()=>run(async()=>{
    if(approval?.result?.map_id){plan(approval.result.map_id);return;}
    if(approval){jobsPanel();return;}
    if(confirm('Approve this revision for a full Unreal survey, route proposals and validation? Collection stays manual.'))await queue('approve');
 });
 let shots=[];
 function compare(){
   const v=shots[+$('shot').value],power=+$('power').value;
   const frame=shots.find(x=>x.zone===v.zone&&x.power===power),loc=frame.pose.location,rot=frame.pose.rotation;
   const pose=[loc.x/100,loc.y/100,loc.z/100,rot.yaw,rot.pitch];
   const src=preview?.result?.views?'/api/worlds/drafts/'+preview.id+'/':'/api/worlds/'+current.alias+'/';
   $('images').replaceChildren();
   for(const [title,url] of [['Browser · approximate',walk.snapshot(pose,power)],['Unreal · fixed exposure',src+v.zone+'-'+power+'.jpg']]){
     const a=document.createElement('a'),img=new Image();
     img.src=url;a.href=url;a.target='_blank';a.append(img,title);$('images').append(a);
     if(url.startsWith('data:'))a.download='browser-preview.jpg';
   }
 }
 $('shot').onchange=$('power').onchange=compare;
 $('render').onclick=()=>run(async()=>{design();await queue('preview');});
 $('preview').onclick=()=>run(reviewShots);
 async function reviewShots(){
   if(review){design();return;}
   if(preview&&!preview.result?.views){jobsPanel();return;}
   if(preview?.result?.views)shots=preview.result.views;
   else if(approval?.kind==='world'&&approval.result?.map_id){
     const res=await fetch('/api/worlds/'+current.alias);shots=(await res.json())['light-check'].views;
   }else{await queue('preview');return;}
   menu($('shot'),shots.flatMap((v,i)=>v.power===0?[[views.find(t=>JSON.stringify(t.pose)===JSON.stringify(preview?.arguments.views[i/4]))?.name||v.zone,i]]:[]));
   menu($('power'),[0,10,50,100].map(n=>[n+'% flashlight',n]));$('power').value='50';
   compare();review=true;$('grid').hidden=true;$('review').hidden=false;update(jobs);
 }
 function update(list,allRoutes=routes){
   jobs=list;routes=allRoutes;
   if(panel.hidden)return;
   if(!current){
     const sig=JSON.stringify(jobs.filter(j=>['world','indoor'].includes(j.kind)).map(j=>[j.id,j.status]))+routes.length;
     if(last!==sig&&started){last=sig;cards();}
     return;
   }
   const {a,v,status,done,j}=state(current);approval=a;preview=v;
   $('approve').textContent=done?'Open in Plan →':a?'View job':'Approve for Plan';
   $('render').hidden=!views.length;
   $('preview').textContent=review?'Return to design':v?.result?.views||a?.kind==='world'&&done?'Review renders':v?'Track preview':'Unreal preview';
   const running=jobs.find(t=>t.kind==='collect'&&t.status==='running');
   const waiting=['queued','pending'].includes(j?.status);
   const parts=[status,j?.error||(!done&&waiting&&running?'Waiting for active collection':done?'':j?.progress?.phase),
     j?.arguments.views?.length?j.arguments.views.length+' viewpoints · '+4*j.arguments.views.length+' renders':'',
     done?routes.filter(r=>r.map_id===done).length+' routes':''];
   $('progress').textContent=parts.filter(Boolean).join(' · ');
   if(j&&(!done||j===v)){
     $('progress').append(button('Jobs',jobsPanel));
     if(j.progress?.total&&j.status==='running')$('progress').append(' · '+j.progress.completed+' / '+j.progress.total);
     const bar=document.createElement('progress');
     if(j.progress?.total){bar.max=j.progress.total;bar.value=j.progress.completed||0;}
     if(j.status==='running')$('progress').append(bar);
   }
 }
 async function settings(){await refresh();$('settings').showModal();}
 function open(){if(!started||!current)run(async()=>{await refresh();library();started=true;});else update(jobs);}
  $('close').onclick=()=>$('settings').close();
  $('model').onchange=async()=>{try{await api('model',{model:$('model').value});await refresh();}catch(e){$('result').textContent=e.message;}};
  $('test').onclick=async()=>{try{$('result').textContent='Checking…';$('result').textContent='Connected · '+(await api('test',{})).model;}catch(e){$('result').textContent=e.message;}};
 return {open,update,settings:()=>run(settings)};
})();
