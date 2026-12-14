/* Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel */
import * as T from './kit/three.js';
const $=id=>document.getElementById(id);
const canvas=$('draft-view'),floor=$('draft-map'),ctx=floor.getContext('2d');
const renderer=new T.WebGLRenderer({canvas,antialias:true});
renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));
const camera=new T.PerspectiveCamera(68,1,.045,350);
const loader=new T.GLTFLoader(), assets=new Map(), mats={},box=new T.BoxGeometry(),cylinder=new T.CylinderGeometry(.5,.5,1,20);
let snapshotWidth=0,topView=false,scene,data,pose,orbit=false,distance,drag,frame,previous,revision=0;
const keys=new Set();
for(const name of ['wood','oak','metal','plaster','ceiling','fabric']){
  let ready;const done=new Promise(resolve=>ready=resolve);
  const map=new T.TextureLoader().load('kit/'+name+'.jpg',ready,undefined,ready);
  map.userData.ready=done;
  map.colorSpace=T.SRGBColorSpace;
  map.wrapS=map.wrapT=T.RepeatWrapping;
  map.repeat.set(1,1);
  mats[name]=new T.MeshStandardMaterial({map,roughness:.85});
}
mats.rust=new T.MeshStandardMaterial({color:0x954129});
const light=new T.SpotLight(0xfff6df,120,28,.54,.7);
const target=new T.Object3D();
for(const [name,color] of Object.entries({steel:0x777d81,tiles:0x8baaa6,glass:0xdceef7,blue:0x255075,wet:0x334451,stain:0x57463b}))
  mats[name]=new T.MeshStandardMaterial({color});
light.target=target;
function draw(){
  if(!frame && scene && canvas.offsetWidth)frame=requestAnimationFrame(render);
}
function plan(){
  const {width:w,length:h}=data.spec;
  const scale=Math.min(560/w,300/h);
  floor.width=w*scale;floor.height=h*scale;
  ctx.setTransform(scale,0,0,-scale,0,floor.height);
  ctx.fillStyle='#22414a';ctx.fillRect(0,0,w,h);
  if(data.basin){const [x,y,X,Y]=data.basin;ctx.fillStyle='#11262e';ctx.fillRect(x,y,X-x,Y-y);}
  for(const o of data.objects){
    const [x,y,z]=o.at,[a,b,c]=o.size;
    if(z-c/2>1.5 || z+c/2<.1)continue;
    ctx.fillStyle=o.kind==='Wall'?'#b8caca':'#47747c';
    ctx.fillRect(x-a/2,y-b/2,Math.max(a,.22),Math.max(b,.22));
  }
  for(const [name,[x,y,X,Y]] of Object.entries(data.rooms)){
    ctx.save();ctx.translate((x+X)/2,(y+Y)/2);ctx.scale(1/scale,-1/scale);
    ctx.font='bold 16px sans-serif';ctx.textAlign='center';ctx.fillStyle='white';ctx.shadowBlur=4;ctx.shadowColor='#000';
    ctx.fillText(name,0,5,(X-x)*scale-6);ctx.restore();
  }
  ctx.translate(pose[0],pose[1]);ctx.rotate(pose[3]*Math.PI/180);ctx.scale(1/scale,1/scale);
  ctx.fillStyle='#63eeff';ctx.strokeStyle='#13212a';ctx.lineWidth=2;
  ctx.beginPath();ctx.moveTo(20,0);ctx.lineTo(-10,10);ctx.lineTo(-6,0);ctx.lineTo(-10,-10);ctx.closePath();ctx.fill();ctx.stroke();
}
function free(x,y){
  if(data.basin){const [a,b,c,d]=data.basin;if(x>a-.5&&x<c+.5&&y>b-.5&&y<d+.5)return false;}
  return x>.5 && y>.5 && x<data.spec.width-.5 && y<data.spec.length-.5 &&
    !data.objects.some(({solid,at:[a,b,c],size:[u,v,t]})=>solid && Math.abs(c-1)<t/2+.45 &&
      Math.hypot(Math.max(0,Math.abs(a-x)-u/2),Math.max(0,Math.abs(b-y)-v/2))<.465);
}
function render(t){
  frame=0;
  const w=canvas.clientWidth||snapshotWidth,h=canvas.clientHeight||snapshotWidth/1.6;
  if(!w||!h)return;
  const dt=Math.min(.055,(t-previous)/1000)||0;previous=t;
  const yaw=pose[3]*Math.PI/180,pitch=pose[4]*Math.PI/180;
  const c=Math.cos(yaw),s=Math.sin(yaw);
  if(keys.size&&!orbit){
    const f=keys.has('w')-keys.has('s'),r=keys.has('d')-keys.has('a'),speed=dt*(keys.has('shift')?8:+$('draft-speed').value);
    const x=pose[0]+(c*f-s*r)*speed,y=pose[1]+(s*f+c*r)*speed;
    if(free(x,pose[1]))pose[0]=x;
    if(free(pose[0],y))pose[1]=y;
    draw();
  }
  if(renderer.domElement.width!==Math.floor(w*renderer.getPixelRatio())||renderer.domElement.height!==Math.floor(h*renderer.getPixelRatio()))renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();
  camera.position.set(pose[0],pose[2],-pose[1]);
  target.position.set(c*Math.cos(pitch),Math.sin(pitch),-s*Math.cos(pitch)).add(camera.position);
  light.position.copy(camera.position);
  light.intensity=orbit?0:+$('draft-torch').value*2;
  if(orbit){
    target.position.set(data.spec.width/2,0,-data.spec.length/2);
    camera.position.set(c,.95,-s).multiplyScalar(distance).add(target.position);
  }
  camera.lookAt(target.position);
  renderer.toneMapping=T.ACESFilmicToneMapping;
  renderer.toneMappingExposure=2**(+$('draft-ev').value);
  if(topView){
    const w=data.spec.width,h=data.spec.length;
    const k=Math.max(w/camera.aspect,h)*.56;
    const top=new T.OrthographicCamera(-k*camera.aspect,k*camera.aspect,k,-k,.1,200);
    top.position.set(w/2,60,-h/2);top.scale.x=-1;top.up.set(0,0,-1);top.lookAt(w/2,0,-h/2);
    renderer.render(scene,top);
  }else renderer.render(scene,camera);
  plan();
}
function reset(){
  if(data.basin){pose=[...data.spawn,25,0];orbit=false;draw();return;}
  const [x,y]=data.loop[1];
  const [a,b,X,Y]=Object.values(data.rooms)[0];
  pose=[x,y,1, X-a>14?12:90,2];orbit=false;draw();
}
export async function load(d,retain){
  const gen=++revision;
  const names=[...new Set(d.props.map(p=>p.name))];
  for(const name of names)if(!assets.has(name))assets.set(name,loader.loadAsync('kit/'+name+'.glb'));
  await Promise.all(names.map(n=>assets.get(n)));
  await Promise.all(Object.values(mats).filter(m=>m.map).map(m=>m.map.userData.ready));
  if(gen!==revision)return;
  scene?.traverse(o=>{if(o.isInstancedMesh)o.dispose();if(o.material?.userData.surface){o.material.map.dispose();o.material.dispose();}});
  data=d;scene=new T.Scene();scene.background=new T.Color(0x12202a);
  scene.add(light,target,new T.HemisphereLight(0xfff7e3,0x8399ae,1.15*Math.sqrt(d.spec.lux/10)));
  const sun=new T.DirectionalLight(0xffedd6,1.5*Math.sqrt(d.spec.lux/10));
  sun.position.set(6,12,-4);scene.add(sun);
  const batches=new Map();
  function add(geo,mat,matrix,roof=false,prop=null){
    const key=geo.uuid+mat.uuid+roof;
    if(!batches.has(key))batches.set(key,{geo,mat,roof,items:[],props:[]});
    batches.get(key).items.push(matrix);batches.get(key).props.push(prop);
  }
  const surfaces=new Map();
  for(const o of d.objects){
    if(names.includes(o.kind))continue;
    const [x,y,z]=o.at,[a,b,c]=o.size;
    let material=mats[o.material];
    if(material.map){
      const u=Math.max(a,b),v=c<.3?Math.min(a,b):c;
      const key=[o.material,u,v].join('/');
      if(!surfaces.has(key)){
        const clone=material.clone();
        clone.map=material.map.clone();
        clone.map.repeat.set(u/3,v/3);
        clone.map.needsUpdate=true;
        clone.userData.surface=true;
        surfaces.set(key,clone);
      }
      material=surfaces.get(key);
    }
    const [pitch,yaw,roll]=o.rotation.map(T.MathUtils.degToRad);
    const transform=new T.Matrix4().makeRotationFromEuler(new T.Euler(-roll,yaw,pitch,'YZX')).scale(new T.Vector3(a,c,b)).setPosition(x,z,-y);
    add(o.shape==='Cylinder'?cylinder:box,material,transform,o.kind==='Roof');
  }
  for(const p of d.props){
    const [x,y,z]=p.at;
    const obj=(await assets.get(p.name)).scene;
    obj.updateMatrixWorld();
    obj.traverse(o=>{if(o.isMesh){
      o.material.metalness=.08;
      if(p.name==='lamp')o.material.emissive.setHex(0x938963);
      add(o.geometry,o.material,new T.Matrix4().makeTranslation(x,z,-y).multiply(o.matrixWorld),p.name==='lamp',p);
    }});
  }
  for(const {geo,mat,items,roof,props} of batches.values()){
    const inst=new T.InstancedMesh(geo,mat,items.length);
    items.forEach((m,i)=>inst.setMatrixAt(i,m));inst.userData.roof=roof;inst.userData.props=props;scene.add(inst);
  }
  distance=Math.max(d.spec.width,d.spec.length)*.86;
  if(!retain||!pose||!free(...pose))reset();
  setOrbit(false);
}
function setOrbit(on){
  topView=false;orbit=on;scene.children.forEach(o=>{if(o.userData.roof)o.visible=!on;});
  $('draft-orbit').textContent=on?'Walk':'Orbit';draw();
}
export function bookmark(){if(orbit)throw Error('Switch to Walk to save a viewpoint');return [...pose];}
canvas.onpointerdown=e=>{canvas.focus();drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId);};
canvas.onlostpointercapture=()=>drag=null;
canvas.onpointermove=e=>{
  if(!drag||!pose)return;
  pose[3]=(pose[3]+(e.clientX-drag[0])*.28)%360;
  pose[4]=Math.max(-82,Math.min(82,pose[4]-(e.clientY-drag[1])*.25));
  drag=[e.clientX,e.clientY];draw();
};
canvas.onwheel=e=>{e.preventDefault();if(orbit)distance=Math.max(4,Math.min(160,distance+e.deltaY*.03));
  else if(pose){const a=pose[3]*Math.PI/180,k=Math.sign(e.deltaY)*.45,x=pose[0]-k*Math.cos(a),y=pose[1]-k*Math.sin(a);if(free(x,y)){pose[0]=x;pose[1]=y;}}draw();};
canvas.onkeydown=e=>{keys.add(e.key.toLowerCase());draw();};
canvas.onkeyup=e=>keys.delete(e.key.toLowerCase());
canvas.onblur=()=>keys.clear();
floor.onclick=e=>{
  const r=floor.getBoundingClientRect(),x=(e.clientX-r.left)/r.width*data.spec.width,y=(r.bottom-e.clientY)/r.height*data.spec.length;
  if(free(x,y)){pose[0]=x;pose[1]=y;setOrbit(false);canvas.focus();}
};
$('draft-orbit').onclick=()=>setOrbit(!orbit);
$('draft-reset').onclick=()=>{reset();setOrbit(false);};
$('draft-torch').oninput=$('draft-ev').oninput=draw;
new ResizeObserver(draw).observe(canvas);

export function jump(point){pose=[...point];setOrbit(false);}
function capture(width,height){
  const out=document.createElement('canvas');out.width=width;out.height=height;
  const c=out.getContext('2d');c.translate(width,0);c.scale(-1,1);
  c.drawImage(canvas,0,0,width,height);return out.toDataURL('image/jpeg',.85);
}
export function thumbnail(){render(performance.now());return capture(120,75);}
export function snapshot(point,power){
  const before=pose,wasOrbit=orbit,wasTop=topView;
  const size=renderer.getSize(new T.Vector2()),ev=$('draft-ev').value,torch=$('draft-torch').value;
  keys.clear();pose=point;setOrbit(false);$('draft-ev').value=0;$('draft-torch').value=power;
  snapshotWidth=960;render(performance.now());snapshotWidth=0;renderer.setSize(960,600,false);camera.aspect=1.6;camera.updateProjectionMatrix();
  renderer.render(scene,camera);const url=capture(960,600);
  renderer.setSize(size.x,size.y,false);$('draft-ev').value=ev;$('draft-torch').value=torch;pose=before;
  setOrbit(wasOrbit);topView=wasTop;return url;
}
$('draft-top').onclick=()=>{setOrbit(true);topView=true;};
$('draft-full').onclick=()=>$('draft-screen').requestFullscreen();
floor.ondblclick=()=>floor.classList.toggle('large');
canvas.ondblclick=e=>{
  if(orbit||data.basin)return;
  const r=canvas.getBoundingClientRect(),ray=new T.Raycaster();
  ray.setFromCamera(new T.Vector2(1-2*(e.clientX-r.left)/r.width,1-2*(e.clientY-r.top)/r.height),camera);
  const hit=ray.intersectObjects(scene.children,false)[0],prop=hit?.object.userData.props?.[hit.instanceId];
  if(!prop)return;
  const [x,y]=prop.at;
  const room=Object.entries(data.rooms).find(([, [a,b,c,d]])=>x>=a&&x<=c&&y>=b&&y<=d);
  $('draft-prompt').value='In '+(room?.[0]||'the hall')+', change the '+prop.name+' at ('+x.toFixed(2)+', '+y.toFixed(2)+') m. ';
  $('draft-prompt').focus();
};
