// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
import * as T from 'three';
import {MeshoptDecoder as decoder} from 'meshoptimizer';
import {woodedReach,cullTrees,scatter} from './woodland.js';
import {surface,sky,foliage} from './surface.js';
export const main=new T.Group(),raw=new T.Group(),survey=new T.Group(),env=new T.Group(),land=new T.Group(),bore=new T.Group(),flow=new T.Group(),section=new T.Group(),vegetation=new T.Group();
main.add(env,survey,bore,flow,section);env.add(land,vegetation);
const V=(...p)=>new T.Vector3(...p);
const TAU=2*Math.PI,clamp=(t,a=0,b=1)=>Math.min(b,Math.max(a,t));
let seed=110;
const rng=()=>((seed=(1664525*seed+1013904223)>>>0)/4294967296);
function geometry(v,f,c){
 const g=new T.BufferGeometry();
 g.setAttribute('position',new T.Float32BufferAttribute(v,3));
 if(c)g.setAttribute('color',new T.Float32BufferAttribute(c,3));
 g.setIndex(new T.Uint32BufferAttribute(f,1));g.computeVertexNormals();
 return g;
}
function show(parent,g,kind,name){
 const obj=new T.Mesh(g,surface(kind));
 obj.name=name;parent.add(obj);return obj;
}
const data=await (await fetch('manifest.json')).json();
export const detail=new T.Group();main.add(detail);detail.visible=false;
async function load(name,kind,parent){
 const [chunk]=await Promise.all([fetch(name+'.bin').then(r=>{if(!r.ok)throw Error('Cannot load '+name);return r.arrayBuffer()}),decoder.ready]);
 const m=data.meshes[name],v=new Uint8Array(12*m.count),i=new Uint32Array(3*m.faces);
 decoder.decodeVertexBuffer(v,m.count,12,new Uint8Array(chunk,0,m.vertexBytes));
 decoder.decodeIndexBuffer(new Uint8Array(i.buffer),i.length,4,new Uint8Array(chunk,m.vertexBytes));
 const q=new Uint16Array(v.buffer),p=new Float32Array(m.count*3),c=new Uint8Array(p.length);
 for(let j=0;j<m.count;j++)for(let k=0;k<3;k++){
   p[j*3+k]=q[j*6+k]*m.scale[k]+m.lo[k];c[j*3+k]=v[j*12+6+k];
 }
 const geo=new T.BufferGeometry();
 const shadow=new Uint8Array(m.count);
 for(let j=0;j<m.count;j++)shadow[j]=v[j*12+9];
 geo.setAttribute('shaded',new T.BufferAttribute(shadow,1,true));
 geo.setAttribute('position',new T.BufferAttribute(p,3));geo.setAttribute('color',new T.BufferAttribute(c,3,true));
 geo.setIndex(new T.BufferAttribute(i,1));if(kind)geo.computeVertexNormals();
 return show(parent,geo,kind,name);
}
export async function loadDetail(){
 const extra=await (await fetch('extra.json')).json();
 Object.assign(data.meshes,extra.meshes);
 const layers=[['ground',13],['left',14],['right',15],['mud',16],['grass',17],['object',18],['water',19]];
 if(data.meshes.briar)layers.push(['briar',25]);
 await Promise.all([woodedReach(detail).catch(e=>console.warn(e)),loadPlants().catch(e=>console.warn(e)),...layers.map(([k,id])=>load(k,id,detail))]);
}
export const lod=new T.Group();main.add(lod);lod.visible=false;
export const scanned=Promise.all([load('mouth',2,survey),load('banks',1,survey)]);
let original;
export function originals(){
 if(!original){
  const helper=new T.Group();raw.add(helper);
  const verts=data.plane.map(([a,b,c])=>[a,c,-b]);
  helper.add(new T.Mesh(geometry(verts.flat(),[0,2,1,2,3,1]),new T.MeshBasicMaterial({side:2,transparent:true,opacity:.44,color:0x539ea6})));
  const g=new T.CylinderGeometry(.50,.5,100,32,22,true);
  const rod=new T.Mesh(g,new T.MeshBasicMaterial({color:0xf6bb5d,wireframe:true,transparent:true,opacity:.56,depthTest:false}));
  rod.position.set(50,-.045,0);rod.rotation.z=-Math.PI/2-.00657;rod.renderOrder=4;helper.add(rod);
  original=Promise.all([load('inlet',0,raw),load('original',0,raw)]);
 }
 return original;
}
function grid(group,name,kind,m,n,fn){
 const vs=[],fs=[],cs=[];
 for(let i=0;i<=m;i++)for(let j=0;j<=n;j++){
  const pt=fn(i/m,j/n);
  vs.push(...pt.slice(0,3));cs.push(...(pt[3]||[1,1,1]));
  const a=i*(n+1)+j,b=a+n+1;
  if(i<m && j<n)fs.push(a,a+1,b,b,a+1,b+1);
 }
 return show(group,geometry(vs,fs,cs),kind,name);
}
const ramp=(x,a,b)=>clamp((x-a)/(b-a));
const profile=[[-28,.32],[-6,.23],[-3.4,.08],[-2,.32],[0,1.27],[2,2.15],[13.9,7.62],[15,7.72],[18.6,7.94],[19.35,8.03],[22,5.54],[44,5.5],[46.2,7.9],[49.6,7.86],[52,7.08],[57,4.73],[61,3.15],[66,1.27],[68,.32],[69.4,.08],[76,.25],[99,.35]];
export function ground(x,z){
 const i=clamp(profile.findIndex(a=>a[0]>x),1,profile.length-1);
 const [a,u]=profile[i-1],[b,v]=profile[i],s=Math.min(x,66-x),d=Math.abs(z);
 const h=u+(v-u)*ramp(x,a,b);
 const shoulder=ramp(d,.8,3.8),bank=ramp(4-s,0,5);
 const wave=.04*Math.sin(z*1.8+x)+.075*Math.cos(x*1.28-z*.2)+.18*Math.sin(z*.34+x*.4);
 return h+bank*shoulder*(.55+.55*Math.sin(x*.5+z*.3)+1.3*ramp(d,2,8))+
  (1-ramp(x,11,15)+ramp(x,51,60))*wave*clamp(shoulder+ramp(s,.3,3))-.18*(1-shoulder)*ramp(-s,1.5,3);
}
function landY(x,z){
 const s=Math.min(x,66-x),w=.59-.225*clamp(s,-2,0),d=Math.abs(z);
 let h=ground(x,z);
 if(s<.02 && s>-4 && d<w+.002)h=-.08;
 else if(s<-3 && d<1.15)h=-.08+.04*Math.sin(z*8+x);
 if(s>=.02 && s<1.7)h=Math.max(h,1.30);
 if(s<.02 && s>=-2.11 && d>w+.002 && d<w+1.2)h=Math.max(h, .60+.602+.245*s-.099*s*s-.05);
 return h;
}
function tube(x,a){
 const metal=x<14.50;
 const rib=.0073*Math.sin(TAU*x/.0665-9*a);
 const join=Math.abs(((x-14.5+101)%2)-1);
 let r=metal?.60+rib:.6-.010*Math.exp(-((join/.018)**2));
 if(x<1.5)r+=.014;
 return [x,.60-r*Math.cos(a),r*Math.sin(a)];
}
function barrel(){
 for(const [a,b] of [[0,1.6],[1.6,5.9],[5.9,10.2],[10.2,14.5],[14.5,18.5],[18.5,32.5],[32.5,48.5],[48.5,66]]){
  const n=Math.ceil((b-a)*(a<14.5?142:52));
  const mesh=grid(bore,'Lining '+a,3,n,96,(t,v)=>tube(a+t*(b-a),v*TAU));
  const low=grid(lod,'Distance '+a,3,Math.ceil((b-a)*1.8),48,(t,v)=>[a+t*(b-a),.6-.60*Math.cos(v*TAU),.60*Math.sin(v*TAU)]);
  mesh.userData={a,b,low};
  // Smooth the shared angular edge of the tube.
  const nor=mesh.geometry.attributes.normal;
  for(let i=0;i<=n;i++){
   const k=i*97,q=V().fromBufferAttribute(nor,k).add(V().fromBufferAttribute(nor,k+96)).normalize();
   nor.setXYZ(k,...q);nor.setXYZ(k+96,...q);
  }
 }
 // Extra metallic lip at the measured material break and an inferred exit collar.
 for(const x of [.15,2.15,4.15,6.15,8.15,10.15,12.15,14.5,65.94]){
   grid(bore,'Joint',3,12,96,(t,v)=>{
    const a=v*TAU,r=.597-.011*Math.sin(t*Math.PI);
    return [x+(t-.5)*.054,.60-r*Math.cos(a),r*Math.sin(a)];
   });
 }
 for(const end of [0,66]){
   const sign=end?-1:1, extra=end?.002:.015;
   // A sloping rim clips both half shells. Only the throat has a closed crown.
   for(const signZ of [-1,1]){
    function wing(u,v){
     const radius=.601+extra;
     const y=-.008+v*(.608+radius-.50*u-.43*u*u);
     const z=Math.sqrt(Math.max(0,radius*radius-Math.max(0,y-.60)**2));
     return [end-sign*u*2.08,y,signZ*(z+.46*u)];
    }
    grid(bore,'Wing',8,94,48,wing);
    grid(bore,'Edge',8,94,5,(u,v)=>{
     const [a,b,c]=wing(u,1);
     return [a,b+.014*Math.sin(v*Math.PI),c+v*signZ*.026];
    });
   }
   grid(bore,'Apron',8,4,4,(u,v)=>[end-sign*u*2.14,.004+u*.031-extra,(2*v-1)*(.64+.48*u)]);
   grid(bore,'Throat return',8,96,4,(u,v)=>{
     const a=TAU*u,r=.593+v*.35;
     return [end+sign*.01,Math.min(1.255,.6-r*Math.cos(a)),r*Math.sin(a)];
   });
   grid(land,'Stream bed',7,64,18,(u,v)=>[end-sign*u*18,-.096+.041*Math.sin(u*24),(v-.5)*3.2,[.231,.186,.12]]);

 }
 // Shallow stream. The bed remains visible when water is hidden.
 grid(flow,'Trickle',6,1100,7,(u,v)=>{
   const x=-18+u*102,s=Math.min(x,66-x),e=ramp(-s,0,2.3);
   const r=.095+.026*Math.sin(x*1.7)+.012*Math.cos(x*4.3)+.008*Math.cos(x*23);
   const z=(2*v-1)*(r+e*(.70+.044*Math.cos(8*x)+.08*Math.sin(x*2.8)))+.015*Math.sin(x*2.7);
   return [x,.017+.052*ramp(-s,0,1.5)+.001*Math.sin(z*23+x*13),z];
 });
}
function terrain(){
 grid(land,'Embankment',4,352,316,(s,t)=>{
   const x=-18+102*s,z=(t-.5)*110;
   return [x,landY(x,z)-.153,z];
 });
 for(const end of [0,66]){
   grid(land,'Portal surround',4,214,212,(s,t)=>{
      const x=end+(end?-1:1)*(-7+11*s),z=(t-.5)*12;
      return [x,landY(x,z)-.006+Math.sin(72*z)*Math.cos(x*43)*.009,z];
   });
 }
 grid(land,'Canal',5,75,165,(s,t)=>[19.6+27.75*s,7.74+.011*Math.sin(s*96+t*134),t*110-55]);
 grid(section,'Soil profile',9,900,2,(s,t)=>{
   const x=-10+86*s;return [x,-2.1+(ground(x,0)+2.1)*t,-.006];
 });
 grid(section,'Canal profile',10,180,2,(s,t)=>{
   const x=19.63+27.68*s,h=Math.min(7.74,ground(x,0));
   return [x,h+(7.74-h)*t,0];
 });
 grid(section,'Invert',9,300,2,(s,t)=>[66*s,-.15+.15*t,0]);
}
function dressing(){
 const rock=new T.IcosahedronGeometry(1,0).attributes.position;
 const xyz=[],colors=[],ids=[];
 function stone(x,y,z,r,bright=1){
   const shade=(.25+.36*rng())*bright;
   for(let i=0;i<rock.count;i++){
     const k=r;
     xyz.push(x+k*rock.getX(i),y+k*.62*rock.getY(i),z+k*rock.getZ(i));
     ids.push(ids.length);colors.push(shade,shade*.91,shade*.8);
   }
 }
 for(let i=0;i<1500;i++){
   const x=rng()<.5?19.15+rng()*.93:46.6+rng()*1.6;
   stone(x,ground(x,0)-.035,rng()*78-39,.08+rng()*.23);
 }
 for(let i=0;i<2300;i++){
   const s=-.05-rng()*10,z=(rng()-.5)*3.85,x=rng()<.5?s:66-s;
   const r=.007+(rng()**5)*.111;
   if(Math.abs(z)>.57||s< -1.92)stone(x,Math.max(.002,landY(x,z))+.013,z,r);
 }
 for(let i=0;i<820;i++){
   const x=rng()*66,z=(rng()-.5)*.57,r=.002+rng()**5*.026;
   stone(x,.60-Math.sqrt(.36-z*z)+.001,z,r,.74);
 }
 show(land,geometry(xyz,ids,colors),7,'Riprap and sediment');
 const stems=[],leaves=[],idx=[];
 function tri(a,b,c,t){
   const j=idx.length;stems.push(...a,...b,...c);idx.push(j,j+1,j+2);
   for(const v of [.73,1.12,.97])leaves.push(t*.72*v,t*v,t*.37*v);
 }
 for(let i=0;i<18500;i++){
   const near=i<11700;
   let x=near?rng()*10-6:rng()*13-2,z=(rng()-.5)*(near?11:46);
   if(i%3===0)x=66-x;
   const s=Math.min(x,66-x),y=landY(x,z);
   if(y<.03 || (Math.abs(z)<.73 && s<.1))continue;
   const h=(.04+rng()**2*.25)*(Math.abs(z)>2?1.65:1);
   for(let a=0;a<4;a++){
     const phi=rng()*TAU,dx=Math.cos(phi),dz=Math.sin(phi),r=h*(.28+.9*rng()),w=.003+.021*rng();
     const t=.24+.36*rng(),u=[x+dz*w,y,z-dx*w],v=[x-dz*w,y,z+dx*w],q=[x+dx*r,y+h*(.6+.65*rng()),z+dz*r];
     tri(u,q,v,t);
   }
 }
 // Bankside brush with stem pairs.
 for(let i=0;i<4900;i++){
   let x=rng()*8-6,z=(1.36+rng()*5.7)*(rng()<.5?-1:1);
   if(i%3===0)x=66-x;
   const y=landY(x,z),h=.2+rng()*.77,phi=rng()*TAU;
   const t=.19+rng()*.32;
   tri([x-.005,y,z],[x+.005,y,z],[x+.1,y+h,z],t*.64);
   for(let j=1;j<6;j++){
     const a=phi+j*2.38,dx=Math.cos(a),dz=Math.sin(a),r=.05+rng()*.18,w=r*.24;
     const origin=[x+j*.019,y+h*j/5,z],l=[origin[0]+dx*r*.5+dz*w,origin[1]+r*.31,z+dz*r*.5-dx*w];
     const b=[l[0]-2*dz*w,l[1],l[2]+2*dx*w],tip=[origin[0]+dx*r,origin[1]+r*.14,z+dz*r];
     tri(origin,l,tip,t);tri(origin,tip,b,t*1.08);
   }
 }
 show(vegetation,geometry(stems,idx,leaves),11,'Grasses and broadleaf weeds');
}
export function build(){
 terrain();barrel();dressing();woodland();
 const scene=new T.Scene();scene.background=new T.Color(0xced8d9);
 scene.add(main,raw,sky());raw.visible=false;section.visible=false;
 return scene;
}

// Extend the missing floodplain with seeded riparian canopy and branching forms.
function woodland(){
 const pos=[],fc=[],cs=[],leaves=[],rgb=[],indices=[];
 function branch(a,b,r1,r2){
   const axis=b.clone().sub(a).normalize(),side=axis.clone().cross(V(.25,.02,1)).normalize(),front=axis.clone().cross(side);
   const n=pos.length/3;
   for(let i=0;i<6;i++){
     const angle=i*TAU/6,d=side.clone().multiplyScalar(Math.cos(angle)).addScaledVector(front,Math.sin(angle));
     pos.push(...a.clone().addScaledVector(d,r1),...b.clone().addScaledVector(d,r2));
     const j=n+i*2,k=n+(i+1)%6*2;
     fc.push(j,k,j+1,j+1,k,k+1);
     const color=.19+rng()*.11;
     cs.push(color,color*.91,color*.82,color*.85,color*.78,color*.7);
   }
 }
 function canopy(centre,size,hue){
   for(let j=0;j<40;j++){
    const u=rng()*TAU,k=rng()*size,v=rng()*2-1,l=k*Math.sqrt(1-v*v);
    const p=centre.clone().add(V(Math.cos(u)*l,v*k*.83,Math.sin(u)*l));
    const a=rng()*TAU,s=size*(.26+.32*rng()),w=V(s*Math.sin(a),s*(rng()-.4),s*Math.cos(a));
    const b=V(-w.z,s*(rng()+.15),w.x).multiplyScalar(.78);
    const n=leaves.length/3;
    const color=hue*(.8+.29*v+rng()*.42);
    for(const [x,y] of [[-1,0],[0,-1],[1,.1],[0,1]]){
      leaves.push(...p.clone().addScaledVector(w,x).addScaledVector(b,y));
      const shade=color*(.88+.12*y);
      rgb.push(shade*.746,shade,shade*.426);
    }
    indices.push(n,n+1,n+2,n+2,n+3,n);
   }
 }
 for(let i=0;i<152;i++){
   const far=i%2===0;
   let s=-.35-rng()*15,z=(2+rng()*43)*(rng()>.5?1:-1);
   if(i<20){s=-9-rng()*6;z=(rng()-.5)*10}
   if(i>=20 && Math.abs(z)<4.1 && s>-5.5)z*=2;
   const x=far?66-s:s;
   const p=V(x,ground(x,z)-.5,z),h=4.3+rng()*8.5,d=.08+rng()*.16,green=.22+rng()*.24;
   const tilt=V((rng()-.5)*.19,1,(rng()-.5)*.18);
   const tip=p.clone().addScaledVector(tilt,h*.88);
   branch(p,tip,d,.045);
   canopy(tip,h*.19,green);
   for(let b=0;b<10;b++){
     const t=.22+rng()*.59;
     const a=p.clone().lerp(tip,t),theta=b*2.4+rng()*.8;
     const r=h*(.36-t*.23)*(.55+rng()*.62),dx=Math.cos(theta),dz=Math.sin(theta);
     const mid=a.clone().add(V(dx*r*.6,r*.56,dz*r*.6));
     branch(a,mid,d*.41,.043);
     for(const sign of [-1,1]){
       const end=mid.clone().add(V((dx+.72*sign*dz)*r*.62,r*(.42+rng()*.61),(dz-.72*sign*dx)*r*.62));
       branch(mid,end,.042,.009);
       canopy(end,h*(.073+rng()*.069),green);
     }
   }
 }
 show(vegetation,geometry(pos,fc,cs),7,'Riparian stand');
 show(vegetation,geometry(leaves,indices,rgb),12,'Canopy');
}

// Shared geometry, alpha-cut leaves and a sun-depth texture for plant-to-plant shadows.
async function loadPlants(){
 const [patches,buffer]=await Promise.all([
   fetch('bank/patches.json').then(r=>r.json()),fetch('bank/patches.bin').then(r=>r.arrayBuffer())
 ]);
 const group=new T.Group(),loader=new T.TextureLoader(),materials=new Map();
 group.name='grass';
 const heights=await loader.loadAsync('bank/depth.png');heights.flipY=false;
 await Promise.all([...new Set(patches.map(p=>p.asset))].map(async asset=>{
   const leaves=await loader.loadAsync('bank/'+asset+'.webp');
   leaves.anisotropy=4;
   materials.set(asset,foliage(leaves,heights));
 }));
 let offset=0;
 const read=(type,count)=>{const array=new type(buffer,offset,count);offset+=array.byteLength;return array};
 for(const [index,patch] of patches.entries()){
   const geo=new T.BufferGeometry();
   const packed=read(Float32Array,patch.vertices*5);
   const pos=new Float32Array(patch.vertices*3),uv=new Float32Array(patch.vertices*2);
   for(let i=0;i<patch.vertices;i++){
     pos.set(packed.subarray(i*5,i*5+3),3*i);
     uv.set(packed.subarray(i*5+3,i*5+5),2*i);
   }
   geo.setAttribute('position',new T.BufferAttribute(pos,3));
   geo.setAttribute('uv',new T.BufferAttribute(uv,2));
   geo.setIndex(new T.BufferAttribute(read(Uint32Array,patch.faces*3),1));
   geo.computeVertexNormals();
   const transforms=scatter(patch.asset,index,read(Float32Array,patch.count*16));
   const mesh=new T.InstancedMesh(geo,materials.get(patch.asset),transforms.length/16);
   // Retain the full list for culling. GPU uploads contain just the visible plants.
   const matrix=new T.Matrix4();
   geo.computeBoundingSphere();
   const bounds=Array.from({length:transforms.length/16},(_,i)=>
     geo.boundingSphere.clone().applyMatrix4(matrix.fromArray(transforms,16*i)));
   mesh.frustumCulled=false;
   mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
   plantBatches.push({mesh,transforms,bounds});
   mesh.name=patch.asset;
   group.add(mesh);
 }
 detail.add(group);
}

const plantBatches=[],frustum=new T.Frustum(),projection=new T.Matrix4();
export function cullPlants(camera,inside){
 camera.updateMatrixWorld();
 frustum.setFromProjectionMatrix(projection.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse).multiply(detail.matrixWorld));
 cullTrees(frustum,inside);
 for(const {mesh,transforms,bounds} of plantBatches){
   let n=0;
   if(!inside){
     const dst=mesh.instanceMatrix.array;
     for(let i=0;i<bounds.length;i++){
       if(!frustum.intersectsSphere(bounds[i]))continue;
       for(let j=0;j<16;j++)dst[16*n+j]=transforms[16*i+j];
       n++;
     }
   }
   mesh.visible=n>0;
   mesh.count=n;
   if(n)mesh.instanceMatrix.needsUpdate=true;
 }
}
