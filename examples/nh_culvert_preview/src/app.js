// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
import * as T from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import {U} from './surface.js';
import {stream} from './creek.js';
import {build,detail,loadDetail,cullPlants,lod,main,raw,survey,env,bore,flow,section,vegetation,scanned,originals,ground} from './model.js';
import {reflectionPass} from './reflection.js';
import {cameraPipeline} from './optical.js';
const $=id=>document.getElementById(id);
const canvas=$('scene'),renderer=new T.WebGLRenderer({canvas,antialias:true,powerPreference:'high-performance'});
const scene=build(),camera=new T.PerspectiveCamera(61,1,.014,450), orbit=new OrbitControls(camera,canvas);
const reflectBanks=reflectionPass(renderer,camera,scene,detail,flow,U);
const develop=cameraPipeline(renderer,camera,scene,U);
orbit.enableDamping=false;orbit.minDistance=.16;orbit.maxDistance=165;
const clamp=(v,a,b)=>Math.max(a,Math.min(v,b));
const keys=new Set();
const entry={x:-3.01,yaw:.40,lateral:-.74,pitch:-.16};
let creekCamera=false;
let mode='',station=entry.x,angle=entry.yaw,side=entry.lateral,pitch=entry.pitch,direction=1,playing=false,frame=0,prev=0,stamp=-1,refIndex=-1,manual=false;
const records=[
 ['mouth.jpg','Flared entrance','INSPECTOR · May 2025','A thin, curved lip opens to a trapezoidal apron. The approach and stream level vary with season.','INSPECTOR/Canals-Media-WFR++/DJI_202505091310_002/DJI_20250509132030_0003_V.MP4 · 66 s'],
 ['image_330.png','Approach','VISION · August 2025','The apron is dry in this pass. Dense weeds flank the entry.','VISION-Data/8-23-2025/outdoor-area-1-images/image_330.png'],
 ['nh479.png','Metal lining','NightHawk · March 2025','Damp corrugations and a shallow channel. The original entrance scan covers only the first part.','NightHawk-Data/ros2-bags/3-11-2025/c2_s3_fixed-images/image_479.png'],
 ['image_440.png','Runoff and deposits','VISION · August 2025','Estimated rib pitch 67 mm. The profile comes from the scanned inlet and carries into the first 14.5 m.','VISION-Data/8-23-2025/run1-images/image_440.png'],
 ['image_806.png','Lining change','VISION · August 2025','The orange, smoother lining comes into view. We place the junction at about 14.5 m.','VISION-Data/8-23-2025/run1-images/image_806.png'],
 ['nh1436.png','Interior joint','NightHawk · March 2025','The smoother conduit has regular circular seams. Their spacing in this model is approximate.','NightHawk-Data/ros2-bags/3-11-2025/c2_s3_fixed-images/image_1436.png'],
 ['image_1097.png','Beyond the seam','VISION · August 2025','Evidence ends near 16.5 m. Farther lining, water, outlet and vegetation are inferred.','VISION-Data/8-23-2025/run1-images/image_1097.png'],
 ['creek.jpg','Wooded creek','INSPECTOR · May 2025','Looking away from the mouth. The first stepping stones and trees follow the drone imagery. The distant channel and canopy are inferred.','INSPECTOR/Canals-Media-WFR++/DJI_202505091310_002/DJI_20250509131308_0001_V.MP4 · 145 s · cropped']
];
function ref(i){
 refIndex=(i+records.length)%records.length;
 const [file,name,src,desc,path]=records[refIndex];
 $('ref').src='field/'+file;$('reftitle').textContent=name;$('refdetail').textContent=src;$('caveat').textContent=desc;
 $('source').textContent='/mnt/share/nas/per/'+path;
 $('pairshot').src='field/'+file;
 $('pairtitle').textContent=name+' · '+src;
}
function update(){
 const x=station;
 $('seek').value=x;$('pointer').style.left=(x+6)/78*100+'%';
 $('station').textContent=x.toFixed(1)+' m';
 $('location').textContent=x<0?'Approach':x<1.5?'Scanned inlet':x<14.5?'Corrugated barrel':x<16.5?'Smooth lining':x<66?'Inferred barrel':'Inferred outlet';
 if(!manual){
  const i=x<1.2&&Math.cos(angle)<-.33?7:x<-.6?0:x<0?1:x<3?2:x<10?3:x<14.5?4:x<16.5?5:6;
  if(i!==refIndex)ref(i);
 }
 $('viewname').textContent=({site:'Fitted site',section:'Longitudinal cutaway',raw:'Blender source · local axes',walk:!$('fill').checked?'Fitted scan only':x<1.2&&Math.cos(angle)<-.33?'Wooded creek':x<-2.2?'Rebuilt approach':x<1.5?'Field-guided entrance':x<16.5?'Field-guided lining':'Inferred geometry'})[mode];
 $('inset').textContent=mode==='raw'?'100 m wire guide · 2 scan meshes':mode==='walk'?('Ø 1.20 m   /   '+(direction===1?'→ 66 m':'← 0 m')):'66 m traverse  /  1.20 m bore';
}
function position(){
 const x=station,k=clamp((Math.min(x,66-x)+2.2)/2.2,0,1);
 const h=+$('height').value;
 const limit=Math.sqrt(Math.max(.0,.515**2-(h-.6)**2));
 side=clamp(side,-limit-.7*(1-k),limit+.7*(1-k));
 const lift=creekCamera?clamp(-x/.66,0,1)*clamp((x+2.1)/1.44,0,1):0;
 // The access stream curves across the approach just behind the drone camera.
 const endX=Math.min(x,66-x);
 const drift=clamp((-endX-3.12)/1.5,0,1),centre=endX< -3.12?stream(endX)[0]:0;
 const lateral=side*(1-.73*drift)+centre*drift;
 camera.position.set(x,h+.48*(1-k)+.556*lift,lateral);
 camera.fov=51+13*k+1.75*lift;
 camera.rotation.order='YXZ';camera.rotation.set(pitch,-Math.PI/2-angle,0);
}
function invalidate(){if(!frame)frame=requestAnimationFrame(render)}
window.invalidate=invalidate;
orbit.addEventListener('change',invalidate);
function labels(){
 const layer=$('pinlayer');
 layer.hidden=mode!=='site'&&mode!=='section';
 if(layer.hidden)return;
 const rect=canvas.getBoundingClientRect(),width=rect.width,height=rect.height;
 for(const n of layer.children){
   const x=n.id?station:+n.dataset.at;
   const y=mode==='section'?.60:Math.max(ground(x,0),x>19.3&&x<47?7.8:1.29);
   const q=new T.Vector3(x,y,0).project(camera);
   const px=width*(1+q.x)*.5,py=height*(1-q.y)*.5;
   n.hidden=q.z>1||q.z<-1||px<0||px>width||py<0||py>height;
   if(!n.id && (px<38||px>width-38||py<78))n.hidden=true;
   n.style.left=px+'px';n.style.top=py+'px';
 }
}
function render(time){
 frame=0;
 const elapsed=Math.min(.20,Math.max(0,(time-prev)/1000)), dt=Math.min(.11,elapsed);prev=time;
 if(mode==='walk'){
  const f=+keys.has('w')-keys.has('s'),r=+keys.has('d')-keys.has('a'),vel=dt*(keys.has('shift')?3:.94);
  station=clamp(station+vel*(f*Math.cos(angle)-r*Math.sin(angle))+(playing?direction*elapsed*+$('pace').value:0),-6,72);
  side+=vel*(f*Math.sin(angle)+r*Math.cos(angle))*.5;
  if(playing && (station>=72||station<=-6))play(false);
  if(playing&&station<.1&&direction===1){
    side*=Math.exp(-elapsed*1.4);pitch*=Math.exp(-elapsed*.9);
    if(Math.abs(angle)<.59&&!drag)angle*=Math.exp(-elapsed*.9);
  }
  position();
  if(keys.size||playing)invalidate();
 }
 if(stamp!==station||(!manual&&station<1.2&&((Math.cos(angle)<-.33)!==(refIndex===7)))){stamp=station;update()}
 const w=canvas.clientWidth,h=canvas.clientHeight;
 const ratio=playing||keys.size||drag?Math.min(1,1440/w):Math.min(devicePixelRatio,1.65,2560/w,1536/h);
 if(renderer.getPixelRatio()!==ratio)renderer.setPixelRatio(ratio);
 if(!w||!h)return;
 camera.aspect=w/h;camera.updateProjectionMatrix();
 if(renderer.domElement.width!==Math.round(w*renderer.getPixelRatio())||renderer.domElement.height!==Math.round(h*renderer.getPixelRatio()))renderer.setSize(w,h,false);
 camera.getWorldDirection(U.forward.value);
 const inside=mode==='walk',filled=$('fill').checked;
 const improved=detailReady&&filled&&inside&&(station<7||station>59);
 const outlet=improved&&station>59;
 U.outlet.value=outlet?1:0;
 detail.position.x=outlet?66:0;detail.scale.x=outlet?-1:1;
 detail.updateMatrixWorld();
 detail.visible=improved;
 for(const item of detail.children)item.visible=(item.name==='grass'||item.name==='briar')?$('brush').checked:item.name==='water'?$('stream').checked:true;
 const internal=inside&&station>3&&station<63&&filled;
 // The buried tube occludes the bank and canopy. Retain actual portal geometry near either end.
 env.visible=filled&&!internal&&!improved;
 flow.visible=filled&&$('stream').checked;
 for(const child of flow.children){
   const trim=improved?Math.ceil(19/102*1100)*7*6:0;
   child.geometry.setDrawRange(outlet?0:trim,child.geometry.index.count-trim);
 }
 lod.visible=inside&&filled;
 survey.visible=(!internal || station<7)&&!improved;

 const lookingEast=Math.cos(angle)>.75;
 const lookingWest=Math.cos(angle)<-.75;
 if(improved&&$('brush').checked)cullPlants(camera,(outlet?station<65.45&&lookingWest:station>.55&&lookingEast)&&Math.abs(pitch)<.61);
 for(const mesh of survey.children){
   if(mesh.name==='banks')mesh.visible=!internal;
   if(mesh.name==='mouth')mesh.visible=!(station>3&&lookingEast&&mode==='walk');
 }
 for(const mesh of bore.children){
   if(!mesh.geometry.boundingSphere)mesh.geometry.computeBoundingSphere();
   const b=mesh.geometry.boundingSphere;
   const {a,b:end,low}=mesh.userData;
   const visible=(!improved||a!==undefined||mesh.name==='Joint'||(outlet?b.center.x<16:b.center.x>50)) && (!inside||!((lookingEast&&b.center.x+b.radius<station)||(lookingWest&&b.center.x-b.radius>station)));
   if(low){
     const distant=inside && (station<a-5.1||station>end+5.1);
     low.visible=distant&&visible;mesh.visible=!distant&&visible;
   }else mesh.visible=visible;
 }
 reflectBanks(improved&&Math.min(station,66-station)<.14&&flow.visible&&!U.evidence.value&&$('reflection').checked);
 if(inside&&filled&&!U.evidence.value)develop($('lens').checked,+$('ev').value);
 else renderer.render(scene,camera);
 labels();
}
function layers(){
 const fill=$('fill').checked;
 survey.visible=true;env.visible=fill;vegetation.visible=$('brush').checked;bore.visible=fill;
 flow.visible=fill&&$('stream').checked;section.visible=mode==='section'&&fill;
 U.damp.value=+flow.visible;U.evidence.value=+$('tint').checked;
 U.cut.value=+(mode==='section');U.walk.value=+(mode==='walk');
 for(const key of ['beam','ev','height'])$(''+key+'Out').textContent=key==='beam'?$('beam').value+'%':key==='height'?Number($('height').value).toFixed(2)+' m':(+$('ev').value).toFixed(2)+' EV';
 U.afternoon.value=$('lightMode').value==='sun'?1:0;
 U.beam.value=+$('beam').value/100;U.bias.value=mode==='walk'&&(!fill||U.evidence.value)?2**(+$('ev').value*.5):1;
 // Do not draw the whole exterior while deep in the conduit.
 update();invalidate();
}
function play(on){if(on)prev=performance.now();playing=on;$('play').textContent=on?'Ⅱ   Pause':'▶   Traverse';invalidate()}
function focus(eye,aim){camera.position.set(...eye);orbit.target.set(...aim);orbit.update();invalidate()}
function setMode(name){
 mode=name;play(false);keys.clear();orbit.enabled=name!=='walk';
 main.visible=name!=='raw';raw.visible=!main.visible;
 camera.fov=name==='walk'?64:39;camera.near=name==='walk'?.008:.04;
 $('lighting').hidden=name!=='walk';$('rawnotes').hidden=name!=='raw';$('layers').hidden=name==='raw';
 $('help').textContent=name==='walk'?'Drag to look · W A S D to move · Scroll to travel':'Drag to orbit · Right drag to pan · Scroll to zoom';
 for(const b of document.querySelectorAll('[data-mode]'))b.setAttribute('aria-pressed',String(b.dataset.mode===mode));
 orbit.maxPolarAngle=mode==='raw'?Math.PI:Math.PI*.495;
 const range=Math.max(1,1.65*canvas.clientHeight/canvas.clientWidth);
 if(name==='site')focus([33-20*range,7+86*range,59*range],[33,4,0]);
 if(name==='section')focus([33,4+18*range,78*range],[33,4,0]);
 if(name==='raw'){
  focus([45,4+93*range,67*range],[45,4,0]);
  $('progress').hidden=false;$('progress').textContent='Loading both original scan meshes…';
  originals().then(()=>{if(mode==='raw')$('progress').hidden=true;invalidate()});
 }else if(loaded)$('progress').hidden=true;
 $('creek').hidden=name!=='walk';
 if(name==='walk')position();
 if(name!=='walk'&&!$('pairview').hidden)$('pair').click();
 $('pair').hidden=name!=='walk';
 layers();
}
function move(x){
 play(false);creekCamera=false;manual=false;station=clamp(x,-6,72);side=0;
 angle=direction<0?Math.PI:0;pitch=0;
 if(mode!=='walk')setMode('walk');invalidate();update();
}
function reset(){
 if(mode==='walk'){direction=1;move(entry.x);angle=entry.yaw;side=entry.lateral;pitch=entry.pitch;position()}
 else setMode(mode);
}
for(const b of document.querySelectorAll('[data-mode]'))b.onclick=()=>setMode(b.dataset.mode);
for(const b of document.querySelectorAll('[data-at]'))b.onclick=()=>move(+b.dataset.at);
for(const k of ['beam','ev','height','tint','stream','brush','fill','lightMode','lens','reflection'])$(k).oninput=layers;
$('seek').oninput=()=>{
 if(mode==='section'||mode==='site'){station=+$('seek').value;manual=false;update();invalidate()}
 else move(+$('seek').value)
};
$('play').onclick=()=>{
 if(playing){play(false);return}
 if(station>=72&&direction>0||station<=-6&&direction<0)direction*=-1;
 if(mode!=='walk')setMode('walk');
 manual=false;if(Math.cos(angle)*direction<.1){angle=direction<0?Math.PI:0;pitch=0}play(true);
};
$('reverse').onclick=()=>{
 direction*=-1;
 manual=false;
 if(mode!=='walk')setMode('walk');
 angle=direction<0?Math.PI:0;
 pitch=0;
 if(station<-.025){
  position();
  const aimingIn=direction>0;
  const target=aimingIn?[.12,.58,0]:[station-4,.38,stream(station-4)[0]];
  const [x,y,z]=target.map((n,i)=>n-camera.position.getComponent(i));
  angle=Math.atan2(z,x);pitch=Math.atan2(y,Math.hypot(x,z));
 }
 update();invalidate();
};
$('home').onclick=reset;
$('pair').onclick=()=>{
 const enabled=$('pairview').hidden;
 $('pairview').hidden=!enabled;
 $('pair').setAttribute('aria-pressed',enabled);
 $('pair').textContent=enabled?'Single view':'Compare';
 invalidate();
};
$('toggle').onclick=()=>document.body.classList.toggle('wide');
$('rawinlet').onclick=()=>focus([-7.9,1.16,.94],[-1,.19,0]);
$('expand').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('viewport').requestFullscreen();
$('info').onclick=()=>$('notes').showModal();
$('photo').onclick=$('photoExpand').onclick=()=>{$('large').src=$('ref').src;$('detail').showModal()};
for(const b of document.querySelectorAll('.x'))b.onclick=()=>b.closest('dialog').close();
$('next').onclick=()=>{manual=true;ref(refIndex+1)};$('prev').onclick=()=>{manual=true;ref(refIndex-1)};
let drag;
canvas.addEventListener('pointerdown',e=>{if(mode==='walk'){canvas.focus();canvas.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY]}});
canvas.addEventListener('pointermove',e=>{
 if(mode!=='walk'||!drag)return;
 angle+=(e.clientX-drag[0])*.004;pitch=clamp(pitch-(e.clientY-drag[1])*.004,-1.51,1.51);
 drag=[e.clientX,e.clientY];invalidate()
});
canvas.addEventListener('lostpointercapture',()=>{drag=null;invalidate()});
canvas.addEventListener('wheel',e=>{
 if(mode!=='walk')return;
 e.preventDefault();play(false);station=clamp(station-clamp(e.deltaY,-180,180)*.005*direction,-6,72);invalidate();
},{passive:false});
window.addEventListener('keydown',e=>{
 if(mode!=='walk'||document.querySelector('dialog[open]')||e.ctrlKey||e.metaKey||e.altKey)return;
 const k=e.key.toLowerCase();
 if('wasd'.includes(k)&&k.length===1){keys.add(k);play(false);invalidate()}
 if(k==='shift')keys.add(k);
 if(e.code==='Space'&&e.target===canvas){e.preventDefault();$('play').click()}
 if(k==='f'){$('beam').value=+$('beam').value?0:55;layers()}
});
window.addEventListener('keyup',e=>{keys.delete(e.key.toLowerCase());invalidate()});window.addEventListener('blur',()=>{keys.clear();drag=null;play(false)});
new ResizeObserver(invalidate).observe(canvas);
renderer.setPixelRatio(Math.min(devicePixelRatio,1.65));
let loaded=false,detailReady=false;
const q=new URLSearchParams(location.search);
if(q.get('light')==='cloud')$('lightMode').value='cloud';
if(q.has('m')){station=clamp(Number(q.get('m'))||0,-6,72);angle=pitch=side=0}
function faceCreek(){
 direction=-1;move(-.66);creekCamera=true;side=-.08;angle=Math.PI+.153;pitch=-.214;
 position();update();invalidate();
}
$('creek').onclick=faceCreek;
if(q.get('face')==='creek')faceCreek();
if(q.get('face')==='trees'){
 direction=-1;station=-5.78;angle=Math.PI+.1;pitch=.073;side=0;
}
if(q.get('face')==='outlet'){
 direction=-1;station=69.8;angle=Math.PI-.105;pitch=-.138;side=-.47;
}
setMode(['site','section','raw'].includes(q.get('view'))?q.get('view'):'walk');
scanned.then(async()=>{
 if(mode==='walk')$('progress').textContent='Loading woodland, light and materials…';
 if(mode!=='raw'&&mode!=='walk')$('progress').hidden=true;
 try{await loadDetail();detailReady=true;}catch(e){console.warn(e)}
 loaded=true;if(mode!=='raw')$('progress').hidden=true;update();invalidate()}).catch(e=>{$('progress').textContent=e.message});
