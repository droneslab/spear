// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
// Fixed-world, orthographic shadow and contact visibility for the inlet and creek.
import * as T from 'three';

export const bankUniforms = {
  bankSunDepth: {value:null},
  bankAmbient: {value:null},
  bankSunReady: {value:0},
  bankAOReady: {value:0}
};

if(typeof document!=='undefined'){
  const loader=new T.TextureLoader();
  function load(file,flag){
    const texture=loader.load('shadow/'+file+'.webp',()=>{
      flag.value=1;
      window.invalidate?.();
    });
    texture.flipY=false;
    texture.colorSpace=T.NoColorSpace;
    texture.generateMipmaps=false;
    texture.minFilter=texture.magFilter=T.LinearFilter;
    return texture;
  }
  bankUniforms.bankSunDepth.value=load('sun',bankUniforms.bankSunReady);
  bankUniforms.bankAmbient.value=load('ao',bankUniforms.bankAOReady);
}

export const bankHeader=`
uniform sampler2D bankSunDepth,bankAmbient;
uniform float bankSunReady,bankAOReady;

// (x, -z) in the viewer is (x, y) in Blender. Subtract the sun's
// horizontal displacement above ground from that location.
vec2 bankSunUV(vec3 p){
  return (vec2(p.x,-p.z)+vec2(11.5,8.5)+vec2(.20,-.42)*p.y)/17.0;
}
float bankFade(vec2 uv){
  vec2 edge=min(uv,1.0-uv);
  return smoothstep(.002,.038,min(edge.x,edge.y));
}
float bankHeight(vec2 rg){
  // 12-bit fixed-point elevation. Low nibble expanded to a whole channel.
  return dot(rg,vec2(4080.,15.))/512.-1.;
}

// Single texture tap for volumetric sun shafts. Fade out tree canopy influence
// above the domain of this ground-level approximation.
float rayVisibility(vec3 p){
  vec2 uv=bankSunUV(p);
  float k=bankFade(uv)*bankSunReady;
  if(k<=0.)return 1.;
  vec3 t=texture2D(bankSunDepth,uv).rgb;
  float canopyVis=mix(t.b,1.,smoothstep(2.5,7.,p.y));
  float localVis=1.-smoothstep(.004,.034,bankHeight(t.rg)-p.y);
  return mix(1.,canopyVis*localVis,k);
}

// The heightfield AO fades as the receiver rises above the local terrain.
// Four comparison-filter taps avoid thickening sun silhouettes with a max filter.
vec2 bankLight(vec3 p){
  vec2 uv=(vec2(p.x,-p.z)+vec2(11.5,8.5))/17.;
  vec2 st=bankSunUV(p);
  float ak=bankFade(uv)*bankAOReady;
  float sk=bankFade(st)*bankSunReady;
  float ao=1.,direct=1.;
  if (ak>0.){
    vec3 layer=texture2D(bankAmbient,uv).rgb;
    float base=layer.g*6.-1.;
    float overhang=max(0.,base-p.y);
    float rise=max(0.,p.y-base);
    float coverage=smoothstep(.018,.18,layer.b*6.-1.-p.y);
    float visibility=layer.r*(1.-coverage*.10);
    visibility=mix(visibility,.47,smoothstep(.045,.55,overhang));
    ao=mix(1.,visibility,ak*(1.-smoothstep(.012,.40,rise)));
  }
  if(sk>0.){
    // Decode individual samples before comparison to avoid mixing blocker depths.
    vec2 grid=st*4096.-.5;
    vec2 f=fract(grid);
    vec2 a=(floor(grid)+.5)/4096.;
    vec2 o=vec2(1./4096.,0.);
    vec3 aa=texture2D(bankSunDepth,a).rgb;
    vec3 ba=texture2D(bankSunDepth,a+o.xy).rgb;
    vec3 ab=texture2D(bankSunDepth,a+o.yx).rgb;
    vec3 bb=texture2D(bankSunDepth,a+o.xx).rgb;
    vec4 dz=vec4(bankHeight(aa.rg),bankHeight(ba.rg),bankHeight(ab.rg),bankHeight(bb.rg))-p.y;
    vec4 lit=1.-smoothstep(vec4(.005),vec4(.017),dz);
    float localVis=mix(mix(lit.x,lit.y,f.x),mix(lit.z,lit.w,f.x),f.y);
    float cover=mix(mix(aa.b,ba.b,f.x),mix(ab.b,bb.b,f.x),f.y);
    direct=mix(1.,localVis*mix(cover,1.,smoothstep(2.5,7.,p.y)),sk);
  }
  return vec2(ao,direct);
}
`;
