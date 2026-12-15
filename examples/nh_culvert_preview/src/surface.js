// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
import * as T from 'three';

import {interior,interiorHeader,interiorUniforms,boreWater} from './interior.js';
import {bankUniforms} from './bake.js';
import {sunlight,localCoordinates} from './daylight.js';
const tex=new T.TextureLoader();
function field(name){
 if(typeof document==="undefined")return null;
 const t=tex.load(name.endsWith('.webp')?name:name+'.jpg',()=>window.invalidate?.());
 t.wrapS=t.wrapT=T.RepeatWrapping;t.anisotropy=4;t.flipY=false;
 return t;
}
export const U={
 ...bankUniforms,...interiorUniforms,afternoon:{value:1},outlet:{value:0},grove:{value:field('grove/horizon')},
 waterMirror:{value:null},mirrorTransform:{value:new T.Matrix4()},hasReflection:{value:0},reflecting:{value:0},
 shrub:{value:field('bank/weed_plant_02.webp')},streamProbe:{value:field('forest/bounce')},leafLitter:{value:field('forest/forest_leaves_03')},
 meadow:{value:field('bank/meadow')},bankMap:{value:field('ground')},plateL:{value:field('left')},plateR:{value:field('right')},siltMap:{value:field('mud')},
 zinc:{value:field('zinc')},liner:{value:field('liner')},
 forward:{value:new T.Vector3()},beam:{value:.55},bias:{value:1},cut:{value:0},
 evidence:{value:0},walk:{value:0},damp:{value:1},sun:{value:1}
};
const vertex=`
attribute float shaded;
varying vec3 p,normalW,col;
varying float shade;
void main(){
  shade=shaded;
  p=position;
  col=color;
  normalW=normal;
  gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
}`;
const envMap=`
uniform sampler2D grove;
${localCoordinates}
vec3 environment(vec3 d) {
 vec3 eye=localEye();
 if(eye.x<9.){
   // Intersect a 23 m sphere centred at the offline woodland probe.
   vec3 shift=eye-vec3(-.66,1.32,-.08);
   float k=dot(shift,d);
   vec3 q=normalize(shift+d*(sqrt(max(.01,k*k+529.-dot(shift,shift)))-k));
   // The embankment in front of the camera crests against the open canal sky.
   q=normalize(q+vec3(0.,.73*smoothstep(.56,.98,q.x),0.));
   vec2 uv=vec2(.5+atan(-q.z,-q.x)/6.283185,.5-asin(clamp(q.y,-1.,1.))/3.141593);
   vec2 dx=dFdx(uv),dy=dFdy(uv);
   dx.x-=round(dx.x);dy.x-=round(dy.x);
   vec3 c=textureGrad(grove,uv,dx,dy).rgb;
   return c*mix(vec3(.79,.81,.85),vec3(1.62,1.48,1.32),smoothstep(.58,.96,c.g));
 }
 return texture2D(meadow,vec2(.5+(atan(d.z,d.x)+1.24)/6.283185,.5-asin(clamp(d.y,-1.,1.))/3.141593)).rgb;
}`;
const fragment=`
uniform float reflecting,hasReflection;
uniform mat4 mirrorTransform;
uniform sampler2D waterMirror;
uniform sampler2D shrub,streamProbe,meadow,zinc,liner,bankMap,plateL,plateR,siltMap;
${envMap}
${sunlight}
${interiorHeader}
uniform vec3 forward;
uniform float beam,bias,cut,evidence,walk,damp,sun;
varying vec3 p,normalW,col;
varying float shade;
float hash(vec2 p){
  vec3 p3=fract(p.xyx*.1031);
  p3+=dot(p3,p3.yzx+33.33);
  return fract((p3.x+p3.y)*p3.z);
}
float noise(vec2 p){
  vec2 f=fract(p);p=floor(p);f=f*f*(3.-2.*f);
  return mix(mix(hash(p),hash(p+vec2(1,0)),f.x),mix(hash(p+vec2(0,1)),hash(p+vec2(1)),f.x),f.y);
}
float mult(vec2 p){return .55*noise(p)+.27*noise(p*3.21)+.13*noise(p*9.37)+.05*noise(p*31.9);}
void main(){
  if(cut>0.5 && p.z>.001)discard;
  if(reflecting>.5 && p.y<.039)discard;
  #if KIND>=13
    vec3 ray=p-localEye();
    vec3 viewDirection=localRay(forward);
  #else
    vec3 ray=p-cameraPosition;
    vec3 viewDirection=forward;
  #endif
  float dist=max(length(ray),.01);ray/=dist;
  vec3 N=normalize(normalW);
  if(dot(N,ray)>0.)N=-N;
  vec3 base=col;
  vec3 tint=vec3(.97,.66,.26);
  float spec=0.,rough=0.,wet=0.;
  float x=p.x, y=p.y, z=p.z, h=y-.60;
  float nearEnd=min(x,66.-x);
  #if KIND == 19 || KIND == 16 || KIND == 13
    if(x< -1.987)discard;
  #elif KIND == 18 || KIND == 17
    if(x< -2.22)discard;
  #endif
  vec3 sunDir=solar;
  float daylight=1.;
  float diffuse=.68+.4*max(0.,dot(N,sunDir));
  float ao=1.;
  float fl=0.;
  #if KIND == 0
    gl_FragColor=vec4(base,1.);return;
  #elif KIND == 1
    tint=vec3(.15,.85,.74);
    diffuse=.90+.1*max(0.,N.y);
    base*=vec3(.99,1.03,.98);
    if(walk>.5 && nearEnd<6. && y<5. && abs(z)<3.)discard;
    if(x>51. && y>8. && noise(p.xz*4.5)<.13)discard;
    if(x<14.)base*=vec3(.93,1.045,.97);
  #elif KIND == 2
    tint=vec3(.15,.85,.74);
    if(x<0. && (abs(z)>.66-.23*x || y>1.212+.245*x-.099*x*x || y<.088))discard;
    base=mix(base,vec3(.50,.48,.42),.16);
    if(x>.05)base=clamp(base*1.42+.15,.23,.85);
    else base=mix(base,vec3(.45,.45,.43),.57);
    base=mix(base,vec3(.23,.29,.085),.58*smoothstep(.34,.7,mult(p.zy*13.+x))*smoothstep(.03,.09,y)*(1.-smoothstep(.23,.58,y)));
    diffuse=.83+.17*abs(N.y);
    daylight=.95*exp(-max(0.,x+.6)*1.95);
    spec=.35;wet=.3;
    float detail=texture2D(zinc,vec2(x*.23,atan(z,-h)/6.283+.5)).r;
    base*=.68+.64*detail;
  #elif KIND == 3
    ${interior}
  #elif KIND == 4
    if(nearEnd<2. && nearEnd>-.42 && length(vec2(h,z))<.639)discard;
    if(nearEnd> -2.15 && nearEnd<.0 && y<1.225 && abs(z)<.619-nearEnd*.219)discard;
    vec2 q=p.xz + p.y*.35;
    float f=mult(q*.54),g=mult(q*4.54),a=noise(q*102.);
    float gravel=mult(q*24.);
    float path=1.-smoothstep(1.55,1.78,abs(x-17.05)+(f-.5)*.7);
    float bed=1.-smoothstep(.69,1.27,abs(z)+(g-.5)*.48);
    bed*=1.-smoothstep(-.32,.1,nearEnd);
    vec3 grass=mix(vec3(.21,.255,.104),vec3(.61,.617,.316),f+(g-.5)*1.12);
    base=mix(grass,vec3(.53,.496,.433),path);
    base=mix(base,vec3(.29,.245,.18)+(f+g-1.)*.38,bed);
    base*=.91+.43*(gravel-.5)+.21*(a-.5);
    ao=.74+.26*smoothstep(-.15,1.5,y);
    if(abs(z)<1.5 && nearEnd<1. && nearEnd>-2.6)ao*=.8;
  #elif KIND == 5
    float d=mult(p.xz*vec2(3.,1.4)),r=mult(p.xz*vec2(14.,3.));
    float sky=1.-abs(ray.y);
    base=mix(vec3(.15,.26,.26),vec3(.49,.61,.63),sky*.85)+(d-.5)*.17+(r-.5)*.09;
    base+=vec3(.82,.8,.62)*smoothstep(.643,.821,r)*pow(sky,1.4);
    diffuse=1.;
  #elif KIND == 6 || KIND == 19 || KIND == 24
    ${boreWater}
    float d=mult(vec2(x*6.,z*11.)),a=noise(p.xz*124.);
    float crest=smoothstep(.74,.88,d+.07*a);
    base=vec3(.13,.105,.083)+.105*(d-.47)+.08*(a-.5);
    base+=vec3(.4,.46,.5)*crest*.29;
    float waterglint=pow(clamp(1.-abs(ray.y),0.,1.),8.);
    if(nearEnd>0.)base+=vec3(.17,.19,.22)*waterglint*(.45+d);
    base+=.077*smoothstep(.89,.99,noise(vec2(x*210.,z*109.))+.18*(a-.5));
    if(nearEnd<0.){
      vec3 ref=reflect(ray,vec3(0,1,0));
      float sky=smoothstep(.29,.69,mult(ref.xz*6.+.27*d+vec2(.33,.72)));
      base+=vec3(.137,.100,.051)+vec3(.30,.35,.41)*pow(1.-abs(ray.y),3.)*(.1+sky*.74)*(.5+d*.45);
    }
    daylight=exp(-max(0.,nearEnd+.6)*1.7);
    spec=.80;rough=d;wet=1.;
    tint=vec3(.42,.65,1.);
    #if KIND == 19 || KIND == 24
      vec3 soil=texture2D(siltMap,vec2(-x/1.8,.5+z*.5)).rgb;
      vec3 rippleN=normalize(N+vec3((d-.47)*.32,0.,(a-.5)*.091));
      vec3 reflected=reflect(ray,rippleN);
      vec3 sceneColor=environment(reflected);
      if(reflected.x>.0 && nearEnd<0.){
        vec2 atMouth=p.yz-x*reflected.yz/reflected.x;
        float opening=length(atMouth-vec2(.6,0.));
        sceneColor*=.08+.92*smoothstep(.59,.63,opening);
        float wall=smoothstep(.53,.69,abs(atMouth.y))*(1.-smoothstep(.65,1.2,atMouth.x));
        sceneColor=mix(sceneColor,vec3(.49,.54,.55),wall);
      }
      float fresnel=.021+.979*pow(1.-clamp(dot(-ray,rippleN),0.,1.),5.);
      vec3 bed=mix(base,soil,.68)*vec3(.85,.85,.80);
      base=sqrt(mix(bed*bed,sceneColor*sceneColor,fresnel));
      #if KIND == 24
        base=mix(base,soil*vec3(.61,.56,.52),.21);
        // A local Cycles probe over the creek reflects actual branches and the inlet.
        vec3 flowN=normalize(vec3(.04*(d-.47),1.,.018*(a-.51))+.39*(rippleN-vec3(0,1,0)));
        vec3 mirror=reflect(ray,flowN);
        vec3 q=normalize(p-vec3(-.66,1.32,-.08)+mirror*mix(4.,13.,smoothstep(.0,.54,-mirror.x)));
        vec2 coord=vec2(.5+atan(-q.z,-q.x)/6.283185,.5-asin(clamp(q.y,-1.,1.))/3.141593);
        vec3 trees=texture2D(streamProbe,coord).rgb;
        float glint=.09+.83*pow(1.-abs(ray.y),3.8);
        vec3 gravel=soil*vec3(.72,.69,.61)*(.61+.51*mult(p.xz*2.04));
        base=sqrt(mix(gravel*gravel,trees*trees,glint));
      #endif
      if(hasReflection>.5 && x<0.){
        vec4 proj=mirrorTransform*vec4(mix(p.x,66.-p.x,outlet),.043,p.z,1.);
        vec2 uv=.5+.5*proj.xy/max(.01,proj.w);
        float wave=smoothstep(.18,1.4,dist);
        uv+=wave*(vec2(d-.5,noise(p.xz*vec2(53.,10.))-.5)*vec2(.018,.045)+.004*(a-.5));
        vec2 k=smoothstep(vec2(.0),vec2(.04),min(uv,1.-uv));
        vec3 seen=texture2D(waterMirror,uv).rgb;
        float sheen=.085+.81*pow(1.-abs(ray.y),3.14);
        vec3 earth=soil*vec3(.71,.67,.58)*(.81+.27*mult(p.xz*2.04));
        vec3 clear=sqrt(mix(earth*earth,seen*seen,sheen));
        #if KIND == 24
          // Keep the distant sky in the probe for steep ripples outside the mirror frustum.
          base=mix(base,clear,k.x*k.y*.56);
        #else
          base=mix(base,clear,k.x*k.y*.91);
        #endif
      }
      ao*=1.-shade*.33;
      tint=vec3(.42,.65,1.);
    #endif
  #elif KIND == 7
    base*=.84+.37*mult(p.xy*13.+p.z);
    diffuse=.55+.46*abs(dot(N,sunDir));
    if(nearEnd>0. && y<.19 && abs(z)<.8)daylight=exp(-max(0.,nearEnd+.2)*1.5);
  #elif KIND == 8
    vec2 q=vec2(x*3.5,z*3.+y*1.9);
    float a=mult(q),b=mult(q*11.);
    base=mix(vec3(.36,.365,.36),vec3(.60,.59,.56),a+(b-.5)*.5);
    base=mix(base,vec3(.3,.19,.094)+(a-.5)*.3,1.-smoothstep(.07,.21,y+.13*(b-.5)));
    spec=.16;daylight=exp(-max(0.,nearEnd+.25)*1.1);
  #elif KIND == 9
    float a=mult(p.xy*.75)+.25*noise(p.xy*128.);
    base=mix(vec3(.24,.204,.174),vec3(.44,.378,.296),a);
    if(y<1.22 && y>-.09 && x>-.3 && x<66.3)discard;
    if(x>19.6 && x<47.4 && y>7.72)discard;
    base+=.029*sin(y*5.6+mult(p.xy*.26)*6.);
    diffuse=1.;
  #elif KIND == 10
    base=vec3(.22,.34,.36)+.075*mult(p.xy*9.);
  #elif KIND == 11
    base*=.88+.18*N.y;
    diffuse=.71+.47*abs(dot(sunDir,N));
  #elif KIND == 13
    base=texture2D(bankMap,vec2((p.x+4.)/7.,(p.z+3.5)/7.)).rgb*vec3(.83,.84,.79);
    ao=.89-.32*shade;diffuse=.78+.34*abs(dot(N,sunDir));
    tint=vec3(.42,.65,1.);
  #elif KIND == 14 || KIND == 15
    #if KIND == 14
      base=texture2D(plateL,col.rg).rgb;
    #else
      base=texture2D(plateR,col.rg).rgb;
    #endif
    diffuse=.81+.29*abs(dot(N,sunDir));ao=1.-.31*shade;
    base*=mix(vec3(.71,.77,.85),vec3(.98,1.,1.),smoothstep(.07,1.1,-x));
    tint=vec3(.42,.65,1.);
    base=mix(base,vec3(dot(base,vec3(.31,.54,.15))),.22);
    spec=.46;rough=.35;wet=.27;
  #elif KIND == 16
    base=texture2D(siltMap,vec2(p.x*.55,p.z*.5)).rgb;
    ao=1.-.42*shade;
  #elif KIND == 25
    if(p.x< -3.2&&p.x> -7.4&&abs(p.z+1.08)<.56&&p.y>.28)discard;
    // Keep the thin branch skeleton, with real veins on the leaf blades.
    if(col.b>.5){
      vec4 leaf=texture2D(shrub,vec2(col.r,1.-col.g));
      if(leaf.a<.48||length(ray*dist)<.235)discard;
      base=leaf.rgb*vec3(.98,1.13,.94);
    }else base=vec3(.26,.201,.15);
    diffuse=(.65+.45*abs(dot(N,sunDir)))*(.7+.67*mult(p.xz*2.+p.y*.44));
    ao=.66+.34*smoothstep(.1,1.72,y);
  #elif KIND == 17
    base=mix(base,vec3(dot(base,vec3(.25,.59,.16))),.26);diffuse=.59+.62*abs(dot(N,sunDir));ao=.93-.35*shade;
  #elif KIND == 18
    diffuse=.71+.36*abs(dot(N,sunDir));ao=.89-.39*shade;
    if(nearEnd>0. && abs(z)<.9 && y<1.24)daylight=.92*exp(-max(0.,nearEnd+.65)*1.6);
  #elif KIND == 12
    diffuse=.70+.50*abs(dot(sunDir,N));
    base*=.63+.72*noise(p.xy*6.+p.z*3.);
    if(mult(p.xy*8.+p.z*4.)<.31)discard;
  #endif
  if(cut>.5)daylight=max(.72,daylight);
  if(walk<.5 && abs(z)>31.)diffuse*=.94;
  if(walk>.5 && abs(z)>1.2 && nearEnd<0.)ao*=.80+.23*mult(p.xz*1.56);
  #if KIND == 4 || KIND == 1
    if(walk<.5 && (x<2.||x>52.) && y<7.)ao*=.7+.36*smoothstep(.3,.8,mult(p.xz*.57));
  #endif
  vec3 color=base*diffuse*sqrt(sun*daylight)*ao;
  #if KIND >= 13
    vec2 vis=bankLight(p+N*.003);
    #if KIND == 19 || KIND == 24
      float cosView=clamp(abs(ray.y),0.,1.);
      vec3 bottom=daylightRGB(p,N,0.,1.,vis);
      color=base*sqrt(mix(vec3(1.),bottom,smoothstep(.0,.46,cosView)*.77));
      float sunHit=dot(normalize(solar-ray),rippleN);
      color+=vec3(1.74,1.46,.88)*vis.g*pow(max(0.,sunHit),194.)*afternoon;
    #else
      float transmission=0.;
      #if KIND == 17 || KIND == 25
        transmission=.73;
      #endif
      vec3 irr=daylightRGB(p,N,transmission,1.,vis);
      #if KIND == 14 || KIND == 15
        irr+=vec3(.13,.16,.14)*vis.x;
        vec3 r=reflect(ray,N);
        vec3 env=environment(r);
        float f=.04+.31*pow(1.-clamp(dot(-ray,N),0.,1.),4.);
        float wetting=1.-smoothstep(.08,.23,p.y);
        base=sqrt(mix(base*base,env*env,f*(.49+.51*wetting)));
        irr+=vec3(.57,.49,.40)*vis.y*pow(max(0.,dot(solar,r)),11.);
      #endif
      color=base*sqrt(irr);
      #if KIND == 18
        if(nearEnd>0.&&abs(p.z)<.9)color*=sqrt(daylight);
      #endif
    #endif
    color=air(color,p-localEye());
  #endif
  if(walk>.5){
    float cone=dot(ray,viewDirection);
    float spot=smoothstep(.50,.942,cone)*(.43+.57*smoothstep(.886,.998,cone));
    float ndl=clamp(dot(N,-ray),0.,1.);
    fl=beam*spot*(.18+ndl*.82)*4.4/(.24+dist*dist);
    if(nearEnd>.0)fl+=beam*(.06+.7*spot)/(.48+.54*dist*dist);
    if(nearEnd<=0.)fl*=.12;
    vec3 lit=base*sqrt(fl)*vec3(1.02,1.,.966);
    float sparkle=spec*fl*(wet+.25)*pow(ndl,6.+rough*25.);
    lit+=vec3(.86,.94,1.)*sparkle;
    color=sqrt(color*color+lit*lit);
    if(nearEnd>.0 && y<1.28 && abs(z)<.71)color+=spec*beam*vec3(.34,.38,.4)*pow(max(0.,1.-abs(N.y)),1.6)*max(0.,rough+.18)*spot/(.3+dist*.3);
  }
  #if KIND == 3 || KIND == 6 || KIND == 18 || KIND == 19
    // With the eye still out in daylight, the bore falls below the adaptation level.
    float exterior=1.-smoothstep(-2.6,.0,min(cameraPosition.x,66.-cameraPosition.x));
    if(walk>.5&&abs(z)<.64&&y<1.22)color*=1.-.63*exterior*smoothstep(-.1,.45,x);
  #endif
  if(evidence>.5)color=mix(tint*.48+color*.44,tint,.22);
  color*=bias;
  if(walk<.5)color=clamp(color,0.,.77)+.23*(1.-exp(-max(vec3(0.),color-.77)/.23));
  float mist=walk>.5 ? (smoothstep(24.,96.,dist)*.21*step(0.,-nearEnd)) : smoothstep(45.,195.,dist)*.55;
  gl_FragColor=vec4(mix(color,vec3(.70,.79,.81),mist),1.);
}`;
const mats=[];
export function surface(kind){
 return mats[kind]??=new T.ShaderMaterial({defines:{KIND:kind},uniforms:U,vertexColors:true,side:T.DoubleSide,vertexShader:vertex,fragmentShader:fragment});
}
export function sky(){
 return new T.Mesh(new T.SphereGeometry(310,40,20),new T.ShaderMaterial({
  side:T.BackSide,uniforms:U,vertexShader:`varying vec3 r;void main(){r=position-cameraPosition;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
  fragmentShader:`varying vec3 r;uniform float sun,bias,afternoon;uniform sampler2D meadow;${envMap}void main(){
    vec3 d=localRay(normalize(r));
    vec3 bg=environment(d);
    float angle=max(dot(d,normalize(vec3(-.20,1.,-.42))),0.);
    bg+=vec3(1.,.70,.37)*(pow(angle,32.)*.46+pow(angle,640.)*3.)*afternoon;

    gl_FragColor=vec4(bg*sqrt(sun)*bias,1.);
  }`}));
}

export function foliage(leaves,heights){
 return new T.ShaderMaterial({
  side:T.DoubleSide,alphaToCoverage:true,uniforms:{...U,leaves:{value:leaves},heights:{value:heights}},
  vertexShader:`
    uniform float outlet;
    varying vec2 coord;
    varying vec3 point;
    varying vec3 leafN;
    varying float luminosity;
    void main(){
      vec4 world=instanceMatrix*vec4(position,1.);
      point=world.xyz;
      vec3 n=normalize(mat3(instanceMatrix)*normal);
      leafN=n;
      float rise=smoothstep(.0,.23,point.y-instanceMatrix[3].y);
      float vigor=fract(sin(dot(instanceMatrix[3].xz,vec2(17.13,114.73)))*225.823);
      luminosity=(.74+.48*rise)*(.89+.28*vigor);
      coord=uv;
      gl_Position=projectionMatrix*modelViewMatrix*world;
    }`,
    fragmentShader:`
    ${sunlight}
    ${localCoordinates}
    uniform sampler2D leaves;
    uniform float sun,bias,evidence,beam;
    uniform vec3 forward;
    varying vec2 coord;
    varying vec3 point;
    varying vec3 leafN;
    varying float luminosity;
    void main(){
      vec4 leaf=texture2D(leaves,coord);
      float edge=clamp(fwidth(leaf.a),.08,.42);
      float coverage=smoothstep(.42-edge,.42+edge,leaf.a);
      if(coverage==0.)discard;
      vec3 base=mix(leaf.rgb,vec3(dot(leaf.rgb,vec3(.28,.56,.16))),.13);
      vec3 delta=point-localEye();
      if(length(delta)<.22)discard;
      if(outlet>.5&&point.x< -1.67&&abs(point.z-1.8)<.57)discard;
      vec3 normal=normalize(leafN);
      vec2 vis=bankLight(point);
      float nl=dot(normal,solar);
      vec3 lighting=daylightRGB(point,normal,.76,luminosity,vis);
      // Forward scattering through backlit grass, with a cooler sky in shade.
      lighting+=vec3(1.,.91,.38)*vis.y*.51*pow(max(0.,dot(normalize(delta),solar)),2.);
      base*=mix(vec3(.96,1.01,1.04),vec3(1.02,.98,.81),vis.y);
      if(point.x< -2.28)base*=.93;
      if(outlet>.5)base*=vec3(1.19,1.03,.87);
      float light=.32*beam*smoothstep(.54,.95,dot(normalize(delta),localRay(forward)))/(.35+dot(delta,delta));
      vec3 color=air(base*sqrt(sun*lighting+light)*luminosity,delta)*bias;
      if(evidence>.5)color=mix(vec3(.97,.66,.26),color,.39);
      gl_FragColor=vec4(color,coverage);
    }`
 });
}
