// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
'use strict';
const $=id=>document.getElementById(id);
const views=[
 ['3_066','Drone match','Near portal','mouth.jpg','May 9, 2025 · DJI 0003 / 66 s','Compare the metal edges with the drone photo. The camera fit is approximate. Lighting, textures and vegetation were chosen for realism.',-2.94],
 ['Creek','Wooded creek','Looking out of the inlet','creek.jpg','May 9, 2025 · DJI 0001 / 145 s · crop','The light stones mark the bend in the creek. Before / after compares the two woodland renders. The drone looked down from the bank. Plant species and the distant trees are approximate.',-.66],
 ['Runoff','Waterline','At water level','phone0239.jpg','October 9, 2024 · Phone 0239','A simulated camera 0.35 m above the inlet datum looks toward the opening. The phone photo shows a closer view in autumn.',-3.12],
 ['1_170','Overhead','From the bank','phone7978.jpg','August 23, 2025 · Phone 7978','The drone camera pose is from May. The August photo shows the gravel margin when the bed was dry. View angles differ.',-2.25],
 ['Field','Approach','North bank approach','phone7978.jpg','August 23, 2025 · Phone 7978','Notice the dry apron and exposed lip in August. The render imagines the bank in May with tall weeds and shallow runoff.',-3.52],
 ['Entry','Flare','Across the apron','image_330.png','August 23, 2025 · VISION','The reference looks into the dry opening. The reconstruction uses a continuous formed metal end with a rolled edge and sediment bed.',-2.74],
 ['Phone','Inlet','At the rolled seam','phone7251.jpg','May 9, 2025 · Phone 7251','An inspection light reveals coatings and deposits in the render. The phone shows the same metal seams under field illumination.',-1.08],
 ['Inside','2.3 m','Corrugated lining','nh479.png','March 11, 2025 · NightHawk','Compare light levels at the same location. The helical pattern is estimated from the scan. The exact stains and deposit locations are simulated.',2.3],
 ['Station5','5 m','Water channel','image_440.png','August 23, 2025 · VISION','The field image shows how the narrow stream follows the ribs. The water level and light response here are illustrative.',5],
 ['Seam','13.9 m','Change in lining','nh1436.png','March 11, 2025 · NightHawk','The gray metal changes to a smoother ochre surface near 14.5 m. The joints beyond the first change are inferred.',13.88]
];
const videoPath='real/passage.mp4',sphereDir='real/';
let view=0,mode='render',light='',serial=0,pano;
const params=new URLSearchParams(location.search);
function fit(){
  const w=$('photoStage').clientWidth,h=$('photoStage').clientHeight;
  const aspect=mode==='sphere'?w/h:16/9;
  $('bounds').style.width=Math.min(w,h*aspect)+'px';
  $('bounds').style.height=Math.min(h,w/aspect)+'px';
  if(mode==='sphere'&&pano)pano.size();
}
new ResizeObserver(fit).observe($('photoStage'));
function divider(){
  const value=+$('divider').value, comparing=mode==='split'||mode==='previous';
  $('actual').style.clipPath=comparing?'inset(0 '+(100-value)+'% 0 0)':'none';
  $('swipe').style.left=value+'%';
  $('tabL').hidden=!comparing||value<12;
  $('tabR').hidden=!comparing||value>76;
}
$('divider').oninput=divider;
const marked=(node,on)=>node.setAttribute('aria-pressed',String(on));
async function display(i,m='render'){
  const diff=view!==i;
  view=i;mode=m;
  const [id,title,heading,ref,credit,caption,x]=views[i];
  const canPan=['3_066','Runoff','Creek','Phone','Inside','Station5','Seam'].includes(id);
  if(!canPan&&mode==='sphere')mode='render';
  const url=new URL(location.href);
  url.searchParams.set('shot',id);
  if(mode==='render')url.searchParams.delete('mode');else url.searchParams.set('mode',mode);
  history.replaceState(null,'',url);
  const film=mode==='film',sphere=mode==='sphere',split=mode==='split',source=mode==='source';
  const previous=mode==='previous',comparing=split||previous;
  if(diff||sphere)light='';
  const file=id+(id==='Inside'?light:'')+'.png';
  const src=(id==='Creek'?'grove/':'real/')+file;
  const spherePath=(['Creek','Phone','3_066','Runoff'].includes(id)?'grove/':sphereDir)+id+'-sphere.jpg';
  const instance=++serial;
  $('movie').pause();$('movie').hidden=!film;
  $('sphere').hidden=!sphere;
  $('mtype').hidden=film;
  $('sphereBtn').hidden=!canPan;
  $('beamPane').hidden=id!=='Inside'||film||sphere||source;
  $('swipe').hidden=$('divider').hidden=!comparing;
  $('tabL').textContent=previous?'Before':'Field';
  $('tabR').textContent=previous?'After':'Render';
  $('divider').setAttribute('aria-label',previous?'Earlier and latest render split':'Field and render split');
  $('actual').alt=previous?'Earlier Blender Cycles render':'Field image';
  $('bounds').className=mode;
  $('sim').hidden=film||sphere||source;$('actual').hidden=!comparing&&!source;
  $('heading').textContent=film?'Through the inlet':heading;
  $('subtitle').textContent=film?'−3.85 to +5.00 m':(x>0?'+':'')+x.toFixed(2)+' m';
  $('reference').textContent=film?'Approach and lip':title+' · field view';
  $('refdetail').textContent=film?views[0][4]:credit;
  $('caveat').textContent=film?'A camera path rendered in Blender. The light and exposure rise as the camera enters the pipe. All 162 frames are rendered from the model.':caption;
  $('ref').src='field/'+(film?views[0][3]:ref);
  $('legend').textContent=film?'Cycles · 1280 × 720 · 18 fps · 9 seconds':
     sphere?'Cycles · Fixed 360° view · Drag to look · Wheel to zoom · Double-click to reset':
     previous?'Earlier render on left · Latest on right · Same camera · Independent lighting and exposure':
     split?(i===0?'Field on left · Model on right · Drag to compare the estimated camera match':'Field on left · Model on right · Different poses and exposure · Photo cropped to fit'):
     source?credit:'Blender Cycles · 1920 × 1080 · '+(x<0&&id!=='Phone'?'Daylight':'Inspection light '+(light==='-off'?'off':light==='-low'?'low':'on'));
  $('enter').href=id==='Creek'&&!film?'explore.html?face=creek':'explore.html?m='+(film?-3.85:x);
  $('enter').textContent=id==='Creek'&&!film?'Walk the creek →':'Enter 3D view →';
  $('full').href=sphere?spherePath:film?videoPath:source?'field/'+ref:src;
  $('full').textContent=film?'Open clip ↗':sphere?'Panorama ↗':'Full size ↗';
  marked($('stills'),!film);marked($('film'),film);
  for(const b of document.querySelectorAll('[data-mode]'))marked(b,b.dataset.mode===mode);
  for(const b of document.querySelectorAll('[data-light]'))marked(b,b.dataset.light===light);
  const rail=$('rail');
  [...rail.children].forEach((el,j)=>marked(el,!film&&i===j));
  if(!film&&rail.scrollWidth>rail.clientWidth){
    const thumb=rail.children[i].getBoundingClientRect(),frame=rail.getBoundingClientRect();
    if(thumb.left<frame.left||thumb.right>frame.right)rail.scrollLeft+=thumb.left-frame.left+(thumb.width-frame.width)/2;
  }
  $('pending').hidden=false;$('pending').textContent='Loading…';
  divider();fit();
  try{
    if(film){
      if(!$('movie').getAttribute('src'))$('movie').src=videoPath;
      $('movie').play().catch(()=>{});
    }else if(sphere){
      const img=new Image();img.src=spherePath;await img.decode();
      if(instance!==serial)return;
      pano??=createSphere();pano.set(img);
    }else{
      $('sim').src=src;
      $('actual').src=previous?(id==='Creek'?'real/':'look/')+file:'field/'+ref;
      await Promise.all([$('sim').decode(),...((source||comparing)?[$('actual').decode()]:[])]);
    }
    if(instance===serial)$('pending').hidden=true;
  }catch(e){if(instance===serial)$('pending').textContent='Unable to load this view. '+e.message;}
}
for(const [i,[id,title]] of views.entries()){
  const b=document.createElement('button'),img=new Image(),label=document.createElement('span');
  img.src=(id==='Creek'?'grove/':'real/')+id+'-thumb.jpg';img.alt='';label.textContent=title;b.append(img,label);
  b.onclick=()=>display(i,mode==='film'?'render':mode);$('rail').append(b);
}
for(const b of document.querySelectorAll('[data-mode]'))b.onclick=()=>display(view,b.dataset.mode);
for(const b of document.querySelectorAll('[data-light]'))b.onclick=()=>{light=b.dataset.light;display(view,mode);};
$('movie').onerror=()=>{$('pending').hidden=false;$('pending').textContent='Video could not load.'};
$('film').onclick=()=>display(view,'film');$('stills').onclick=()=>display(view);
$('info').onclick=()=>$('notes').showModal();
$('toggle').onclick=()=>document.body.classList.toggle('wide');
$('expand').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('photoStage').requestFullscreen();
$('photo').onclick=$('refZoom').onclick=()=>{$('large').src=$('ref').src;$('source').textContent=$('refdetail').textContent;$('detail').showModal()};
for(const b of document.querySelectorAll('.x'))b.onclick=()=>b.closest('dialog').close();
window.addEventListener('keydown',e=>{
 if(document.querySelector('dialog[open]')||e.target.tagName==='INPUT'||mode==='film')return;
 if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
  e.preventDefault();display((view+(e.key==='ArrowRight'?1:-1)+views.length)%views.length,mode);
 }
});
function createSphere(){
 const canvas=$('sphere'),gl=canvas.getContext('webgl2',{alpha:false});
 if(!gl)throw Error('Enable WebGL 2 for 360°.');
 const pr=gl.createProgram();
 function shader(type,src){
   const sh=gl.createShader(type);gl.shaderSource(sh,'#version 300 es\n'+src);gl.compileShader(sh);
   if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));
   gl.attachShader(pr,sh);
 }
 shader(gl.VERTEX_SHADER,`out vec2 uv;
 void main(){uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2)*2.-1.;gl_Position=vec4(uv,0.,1.);}`);
 shader(gl.FRAGMENT_SHADER,`precision highp float;
 in vec2 uv;out vec4 color;uniform sampler2D pano;uniform vec4 ctrl;
 void main(){
   vec3 ray=vec3(uv*vec2(ctrl.z,1.)*ctrl.w,1.);
   float c=cos(ctrl.y),s=sin(ctrl.y);
   ray.yz=mat2(c,-s,s,c)*ray.yz;
   float a=atan(ray.x,ray.z)+ctrl.x;
   vec2 q=vec2(a/6.2831853+.5,.5-asin(normalize(ray).y)/3.14159265);
   color=textureLod(pano,q,0.);
 }`);
 gl.linkProgram(pr);if(!gl.getProgramParameter(pr,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(pr));
 gl.useProgram(pr);
 const controls=gl.getUniformLocation(pr,'ctrl');
 gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
 let yaw=0,pitch=0,fov=.68,drag;
 function draw(){gl.uniform4f(controls,yaw,pitch,canvas.width/canvas.height,fov);gl.drawArrays(gl.TRIANGLES,0,3)}
 function size(){
   const factor=Math.min(2,devicePixelRatio);
   canvas.width=Math.max(1,canvas.clientWidth*factor);canvas.height=Math.max(1,canvas.clientHeight*factor);
   gl.viewport(0,0,canvas.width,canvas.height);draw();
 }
 function reset(){
   const pose={Creek:[.153,-.215,.6],Runoff:[.20,.055,.45],'3_066':[.61,-.195,.42]}[views[view][0]];
   [yaw,pitch,fov]=pose||[0,0,.68];size();
 }
 canvas.onpointerdown=e=>{drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)};
 canvas.onpointermove=e=>{if(!drag)return;const scale=2*fov/canvas.clientHeight;
   yaw-=(e.clientX-drag[0])*scale;pitch=Math.max(-1.55,Math.min(1.55,pitch+(e.clientY-drag[1])*scale));drag=[e.clientX,e.clientY];draw();};
 canvas.onlostpointercapture=()=>drag=null;canvas.ondblclick=reset;
 canvas.onwheel=e=>{e.preventDefault();fov=Math.max(.23,Math.min(1.2,fov*Math.exp(.001*e.deltaY)));draw()};
 return {size,set(img){gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB,gl.RGB,gl.UNSIGNED_BYTE,img);reset()}};
}
display(Math.max(0,views.findIndex(v=>v[0]===params.get('shot'))),['film','split','sphere','source','previous'].includes(params.get('mode'))?params.get('mode'):'render');
