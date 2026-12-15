// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
// Work in linear radiance for exposure, atmospheric scattering and glare.
// Surface shaders store square root radiance until the final display pass.
import * as T from 'three';
import {bankHeader} from './bake.js';

const quadVertex=`
varying vec2 tc;
void main(){tc=uv;gl_Position=vec4(position.xy,0.,1.);}`;
const common=`
uniform sampler2D film,depth;
varying vec2 tc;
uniform vec2 pixel,clipZ;
uniform float outside,afternoon;
float distanceZ(vec2 uv){
 float z=texture2D(depth,uv).r;
 return clipZ.x/(1.-z*(1.-clipZ.x/clipZ.y));
}
vec3 sceneRGB(vec2 uv){vec3 c=texture2D(film,uv).rgb;return c*c;}`;
const scatter=`
${common}
${bankHeader}
uniform mat4 rayBasis;
uniform vec3 eye;
uniform float outlet;
float jitter(vec2 v){return fract(52.982*fract(dot(v,vec2(.06711056,.00583715))));}
void main(){
 vec3 dir=(rayBasis*vec4(tc*2.-1.,1.,1.)).xyz;
 dir.x*=1.-2.*outlet;
 float span=min(14.,distanceZ(tc)*length(dir));
 vec3 ray=normalize(dir);
 float sun=0.;
 if(outside>.001&&afternoon>.01){
   // Sample the same occluders used by leaf and terrain shading.
   float f=jitter(gl_FragCoord.xy);
   for(int i=0;i<16;i++){
      vec3 p=eye+ray*(float(i)+f)*(span/16.);
      sun+=rayVisibility(p)*smoothstep(-.14,.76,-p.x);
   }
   float cosine=dot(ray,normalize(vec3(-.2,1.,-.42)));
   float phase=.72+.75*max(0.,cosine)+4.*pow(max(0.,cosine),6.);
   sun*=.010*span/16.*phase*outside*mix(.23,1.,smoothstep(.06,.65,-ray.x));
 }
 vec3 glow=vec3(0.);
 for(int j=0;j<4;j++){
  vec2 offset=vec2(float(j%2)-.5,float(j/2)-.5)*2.7;
  vec3 c=sceneRGB(tc+offset*pixel);
  glow+=max(c-.48,0.)*.25;
 }
 gl_FragColor=vec4(min(glow,vec3(2.)),sun);
}`;
const display=`
${common}
uniform sampler2D lowPass;
uniform float ev,lens;
float hash(vec2 st){return fract(52.982*fract(dot(st,vec2(.06711056,.00583715))));}
void main(){
 vec2 at=tc-.5;
 float r2=dot(at,at);
 vec2 uv=.5+at*(1.-.046*r2*lens);
 vec3 v=sceneRGB(uv);
 vec2 ca=at*r2*.0029*lens;
 if(lens>.5){
    v.r=sceneRGB(uv+ca).r;
    v.b=sceneRGB(uv-ca).b;
 }
 float d=distanceZ(uv);
 vec3 surround=vec3(0.);
 float contact=0.;
 vec4 veil=texture2D(lowPass,uv)*.2;
 float seed=hash(gl_FragCoord.xy);
 // Horizon darkening on fine rocks, roots and the underside of the rim.
 for(int i=0;i<8;i++){
    float angle=float(i)*2.399963+.65*seed;
    vec2 direction=vec2(cos(angle),sin(angle));
    vec2 tap=uv+direction*pixel*min(13.,(3.+float(i)*1.1)/max(d*.33,.6));
    float drop=d-distanceZ(tap);
    contact+=smoothstep(.008,.085,drop)*(1.-smoothstep(.14,.68,drop));
    veil+=texture2D(lowPass,uv+direction*pixel*(2.+float(i)*.8))*.10;
    surround+=texture2D(lowPass,uv+direction*pixel*(9.+float(i)*3.4)).rgb*.125;
 }
 v*=1.-.049*outside*contact;
 // Warm shafts attenuate toward the shadowed interior.
 v+=vec3(1.,.765,.476)*afternoon*min(.37,veil.a)*.72;
 v+=lens*(.096*veil.rgb+.077*surround);
 v*=ev*mix(1.,1.21-1.04*r2,lens);
 // A cool sky, warm direct light and a gentle shoulder on clipped highlights.
 float l=dot(v,vec3(.22,.68,.10));
 v=mix(vec3(l),v,1.-.075*outside);
 v*=mix(vec3(1.),mix(vec3(.89,.984,1.095),vec3(1.09,1.,.88),smoothstep(.035,.61,l)),outside*afternoon);
 v=pow(max(vec3(0.),v),vec3(.5+.049*outside));
 v=min(v,vec3(.69))+.31*(1.-exp(-max(v-.69,0.)/.31));
 v+=lens*(seed-.5)*.008;
 gl_FragColor=vec4(v,1.);
}`;

export function cameraPipeline(renderer,camera,scene,U){
 const half=renderer.extensions.has('EXT_color_buffer_float')&&renderer.extensions.has('OES_texture_float_linear');
 const format=half?T.HalfFloatType:T.UnsignedByteType;
 const depthTexture=new T.DepthTexture(1,1,T.UnsignedIntType);
 const frame=new T.WebGLRenderTarget(1,1,{type:format,depthTexture,samples:4});
 const fog=new T.WebGLRenderTarget(1,1,{type:format,depthBuffer:false});
 const quad=new T.PlaneGeometry(2,2),passCamera=new T.OrthographicCamera(-1,1,1,-1,0,1);
 const settings={
   ...U,film:{value:frame.texture},depth:{value:depthTexture},lowPass:{value:fog.texture},
   rayBasis:{value:new T.Matrix4()},eye:{value:new T.Vector3()},pixel:{value:new T.Vector2()},
   clipZ:{value:new T.Vector2()},outside:{value:1},lens:{value:1},ev:{value:1}
 };
 function pass(fragmentShader){
  const m=new T.Mesh(quad,new T.ShaderMaterial({uniforms:settings,vertexShader:quadVertex,fragmentShader,depthTest:false,depthWrite:false}));
  m.frustumCulled=false;return m;
 }
 const atmosphere=pass(scatter),sensor=pass(display);
 return (lens,ev)=>{
   const w=renderer.domElement.width,h=renderer.domElement.height;
   if(frame.width!==w||frame.height!==h){
     frame.setSize(w,h);fog.setSize(Math.ceil(w/4),Math.ceil(h/4));
     settings.pixel.value.set(1/w,1/h);
   }
   const eye=settings.eye.value.copy(camera.position);
   if(U.outlet.value)eye.x=66.-eye.x;
   settings.outside.value=1.-T.MathUtils.smoothstep(Math.min(eye.x,66.-eye.x),-.78,.56);
   settings.lens.value=Number(lens);
   settings.ev.value=2**ev;
   settings.clipZ.value.set(camera.near,camera.far);
   settings.rayBasis.value.extractRotation(camera.matrixWorld).multiply(camera.projectionMatrixInverse);
   renderer.setRenderTarget(frame);renderer.render(scene,camera);
   renderer.setRenderTarget(fog);renderer.render(atmosphere,passCamera);
   renderer.setRenderTarget(null);renderer.render(sensor,passCamera);
 };
}
