// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
import * as T from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {grove,stream,floorY} from './creek.js';
import {sunlight,localCoordinates} from './daylight.js';
import {surface,U} from './surface.js';

function material(name,map,instanced=false){
 const leaves=name==='leaves',soil=name==='bank',rock=name==='rocks';
 const opts={instanced,leaves,soil,rock};
 const defines={};
 for(const [k,on] of Object.entries(opts))if(on)defines[k.toUpperCase()]=1;
 return new T.ShaderMaterial({
   side:T.DoubleSide,defines,alphaToCoverage:leaves,
   uniforms:{...U,atlas:{value:map}},
   vertexShader:`
    varying vec2 tex; varying vec3 pos,N; varying float light,var;
    void main(){
      mat4 m=mat4(1.);
      #ifdef INSTANCED
        m=m*instanceMatrix;
      #endif
      pos=(m*vec4(position,1.)).xyz;
      tex=uv;
      N=normalize(mat3(m)*normal);
      light=dot(N,normalize(vec3(-.32,.92,-.48)));
      var=fract(dot(m[3].xz,vec2(7.994,12.437)));
      gl_Position=projectionMatrix*modelViewMatrix*vec4(pos,1.);
    }`,
   fragmentShader:`
    varying vec2 tex; varying vec3 pos,N; varying float light,var;
    ${sunlight}
    ${localCoordinates}
    uniform float beam,bias,evidence,reflecting;
    uniform vec3 forward;
    uniform sampler2D atlas,leafLitter;
    float hash(vec2 p){
      vec3 q=fract(p.xyx*.1031);
      q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);
    }
    float noise(vec2 p){
      vec2 f=fract(p);p=floor(p);f=f*f*(3.-2.*f);
      return mix(mix(hash(p),hash(p+vec2(1,0)),f.x),mix(hash(p+vec2(0,1)),hash(p+vec2(1)),f.x),f.y);
    }
    void main(){
      if(reflecting>.5&&pos.y<.039)discard;
      vec4 albedo=texture2D(atlas,tex);
      float a=1.;
      #ifdef LEAVES
        float w=clamp(fwidth(albedo.a),.05,.39);
        a=smoothstep(.34-w,.34+w,albedo.a);
        if(a<.02)discard;
      #endif
      vec3 c=albedo.rgb;
      vec3 eye=pos-localEye();
      vec2 xz=pos.xz+vec2(.34,.53)*pos.y;
      float sun=smoothstep(.35,.68,.55*noise(xz*1.9)+.27*noise(xz*5.5)+.18*noise(xz*19.34));
      float sky=smoothstep(-9.,-1.8,pos.x);
      float facing=abs(dot(normalize(N),normalize(vec3(-.31,.9,-.44))));
      vec3 face=normalize(N);
      if(dot(face,eye)>0.)face=-face;
      vec2 vis=bankLight(pos+face*.003);
      float trans=0.;
      float irr=.88+.12*sun;
      #ifdef LEAVES
        trans=.84;
        c*=vec3(.96,1.06,.8)*(.77+.39*var);
        irr*=.84+.52*noise(pos.xy*1.46+pos.z*.82);
      #elif defined(SOIL)
        float mottling=.53*noise(xz*.61)+.29*noise(xz*3.)+.18*noise(xz*21.);
        c=mix(c,texture2D(leafLitter,pos.xz*.79).rgb,smoothstep(.35,.59,mottling));
        c*=mix(vec3(.55,.48,.40),vec3(1.08,1.05,1.),smoothstep(.0,.21,pos.y));
        vis.y*=1.-.74*smoothstep(8.,13.,length(pos.xz));
        c*=mix(vec3(.98,1.08,.97),vec3(.84,.95,.81),mottling);
      #elif defined(ROCK)
        if(outlet>.5&&pos.x> -2.62&&pos.z<-.30)discard;
        c=mix(c,vec3(dot(c,vec3(.3,.56,.14))),.59);
        c*=vec3(1.37,1.34,1.31)*smoothstep(-.092,.106,pos.y);
      #else
        c=mix(c,vec3(dot(c,vec3(.32,.54,.14))),.53);
        c*=vec3(1.33,1.36,1.42);
        irr*=.72+.31*smoothstep(.28,.97,pos.y);
      #endif
      float radius=length(eye);
      float spot=.21*beam*smoothstep(.61,.96,dot(normalize(eye),localRay(forward)))/(.48+radius*radius);
      vec3 illumination=daylightRGB(pos,face,trans,1.,vis);
      c*=sqrt(illumination*irr*irr+spot);
      c=air(c,eye);
      if(evidence>.5)c=c*.4+vec3(.52,.34,.09);
      gl_FragColor=vec4(c*bias,a);
    }`
 });
}

const batches=[];
export async function woodedReach(detail){
 const {trees,meshes}=grove();
 const geometry=new T.Group(),glb=new GLTFLoader(),tex=new T.TextureLoader();
 geometry.name='grass';
 const texture=async name=>{
   const map=await tex.loadAsync('forest/'+name+'.jpg');
   map.wrapS=map.wrapT=T.RepeatWrapping;map.anisotropy=4;return map;
 };
 const [bark,rock,soil]=await Promise.all(['bark','rock','brown_mud_leaves_01'].map(texture));
 for(const [name,surfaceShape] of Object.entries(meshes)){
   const g=surfaceShape.toGeometry();
   let m;
   if(name==='water'){
     g.setAttribute('color',new T.BufferAttribute(new Float32Array(g.attributes.position.count*3),3));
     g.setAttribute('shaded',new T.BufferAttribute(new Float32Array(g.attributes.position.count),1));
     m=surface(24);
   }else m=material(name,({bank:soil,rocks:rock,bark})[name]);
   const mesh=new T.Mesh(g,m);mesh.name=name;
   (name==='bark'?geometry:detail).add(mesh);
 }
 detail.add(geometry);
 await Promise.all(['jacaranda_tree','tree_small_02'].map(async type=>{
  // Grouped shrubs on the two slopes bridge the measured bank to the forest.
  if(type==='tree_small_02'){
   let seed=52348;
   const r=()=>((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
   for(let i=0;i<59;i++){
     const x=-2.22-r()*10.04;
     const z=(i%2===0?1:-1)*(3.6+9.1*r());
     const h=.15+.54*r();
     trees.push([type,x,floorY(x,z)-.09,z,r()*6.28,h*(.81+r()*.4),h]);
   }
  }
  const spec=trees.filter(([t,x,y,z],i)=>t===type&&(x< -7.5||i%3===0||Math.abs(z)>4.1));
  const {scene}=await glb.loadAsync('forest/'+type+'.glb');
  scene.updateMatrixWorld();
  scene.traverse(child=>{
    if(!child.isMesh)return;
    if(child.material.name==='leaves'){
      // Open spring canopy. Thin complete leaf cards, keeping texture cutouts intact.
      const ids=child.geometry.index.array,keep=[];
      for(let i=0;i<ids.length;i+=6)if((i*3119%103)<24)keep.push(...ids.subarray(i,i+6));
      child.geometry.setIndex(keep);
    }
    const map=child.material.map;
    map.colorSpace=T.NoColorSpace;
    const mesh=new T.InstancedMesh(child.geometry,material(child.material.name,map,true),spec.length);
    const matrix=new T.Matrix4(),bounds=[];
    child.geometry.computeBoundingSphere();
    for(const [,x,y,z,angle,s,h] of spec){
      matrix.makeRotationY(angle).scale(new T.Vector3(s,h,s)).setPosition(x,y,z).multiply(child.matrixWorld);
      bounds.push({sphere:child.geometry.boundingSphere.clone().applyMatrix4(matrix),matrix:matrix.clone()});
    }
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);mesh.frustumCulled=false;
    batches.push({mesh,bounds});geometry.add(mesh);
  });
 }));
}
export function cullTrees(frustum,inside){
 for(const {mesh,bounds} of batches){
  let n=0;
  if(!inside)for(const {sphere,matrix} of bounds)if(frustum.intersectsSphere(sphere))mesh.setMatrixAt(n++,matrix);
  mesh.count=n;mesh.visible=n>0;mesh.instanceMatrix.needsUpdate=true;
 }
}
// With local +Z up, the matrix swaps to Three's Y up before translation.
export function scatter(asset,variant,transforms){
 let seed=124703+variant*70013;
 const r=()=>((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
 const n=asset.startsWith('dry')?26:asset.startsWith('grass')?167:asset.startsWith('dandelion')?15:129;
 const copies=[],rot=new T.Matrix4().makeRotationX(-Math.PI/2),m=new T.Matrix4();
 for(let i=0;i<n;i++){
   const x=-2.31-9.8*r()**1.39,[c,w]=stream(x);
   const z=c+(r()<.5?1:-1)*(w+.097+5.6*r()**2.45);
   const h=floorY(x,z);
   if(h<.054||h<.38&&z>1.08&&z<3.71&&x> -5.14&&r()<.79)continue;
   let s=.71+1.5*r();
   if(asset.startsWith('dry'))s*=.19;
   if(asset.startsWith('dandelion'))s*=.56;
   if(asset.startsWith('nettle'))s*=1.33;
   if(x>-3.3&&z<-.65&&z>-1.52)s*=.48;
   m.makeRotationY(6.283*r()).multiply(rot).scale(new T.Vector3(s,s,s*(.84+r()*.46))).setPosition(x,h-.021,z);
   copies.push(...m.elements);
 }
 for(let i=0;i<transforms.length;i+=16)if(transforms[i+12]>=-2.06)copies.push(...transforms.subarray(i,i+16));
 return new Float32Array(copies);
}
