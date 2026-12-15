// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
// 6.144 m of lining per wrap. Linear slopes from the Blender bump amplitude
// occupy RG in the surface maps. Blue holds the original linear roughness.
import * as T from 'three';
const loader=new T.TextureLoader();
function map(file){
  if(typeof document==='undefined')return null;
  const t=loader.load('bore/'+file,()=>window.invalidate?.());
  t.wrapS=t.wrapT=T.RepeatWrapping;
  t.flipY=false;
  t.anisotropy=4;
  return t;
}
export const interiorUniforms={
  ironAlbedo:{value:map('zinc-base.jpg')},ironSurface:{value:map('zinc-surf.webp')},
  clayAlbedo:{value:map('liner-base.jpg')},claySurface:{value:map('liner-surf.webp')}
};
export const interiorHeader=`
uniform sampler2D ironAlbedo,ironSurface,clayAlbedo,claySurface;
`;
export const interior=`
  {
    const float tau=6.2831853;
    float theta=atan(z,-h);
    float steel=1.-smoothstep(14.48,14.52,x);
    vec2 uv=vec2(x/6.144,theta/tau+.5);
    // Gradients of atan wrap at the crown. Its analytic derivative does not.
    vec2 angleD=vec2(z,-h)/max(dot(p.yz-vec2(.60,0.),p.yz-vec2(.60,0.)),.01);
    vec2 du=vec2(dFdx(uv.x),dot(angleD,dFdx(p.yz))/tau);
    vec2 dv=vec2(dFdy(uv.x),dot(angleD,dFdy(p.yz))/tau);
    vec3 alb=steel>.5?textureGrad(ironAlbedo,uv,du,dv).rgb:textureGrad(clayAlbedo,uv,du,dv).rgb;
    vec3 mat=steel>.5?textureGrad(ironSurface,uv,du,dv).rgb:textureGrad(claySurface,uv,du,dv).rgb;
    float phase=tau*x/.0665-9.*theta;
    float ridge=(.5+.5*sin(phase))*steel;
    float band=1.-smoothstep(2.,6.,length(vec2(dFdx(x),dFdy(x)))*94.5);
    float rise=cos(phase)*steel*band;
    vec3 tangent=vec3(0.,sin(theta),cos(theta));
    vec3 radial=vec3(0.,cos(theta),-sin(theta));
    vec2 slope=(mat.rg-.5)/1.82;
    vec3 surfaceN=normalize(radial+vec3(.69*rise+slope.x,0.,0.)+tangent*(slope.y-.11*rise));
    // Recessed couplers and bright rolled edges respond separately to grazing light.
    float along=(fract((x-(x<14.45?.15:14.5))*.5+.5)-.5)*2.;
    float seam=abs(along);
    float collar=1.-smoothstep(.009,.022,seam);
    float stain=1.-smoothstep(.006,.019,abs(seam-.019));
    float pits=mult(vec2(x*134.,theta*48.));
    float width=clamp(fwidth(x)*.51,.0004,.35);
    float rolled=1.-smoothstep(.002,.006+width,abs(along+.006*sign(ray.x)+.003*(pits-.5)));
    rolled*=.006/(.006+width);
    float patina=.92+.15*mult(vec2(x*.76,tangent.y*1.8+tangent.z*.47));
    float moisture=(1.-smoothstep(.04,.25,y+.018*patina+.016*mat.r))*damp;
    float crust=smoothstep(.39,.79,alb.r)*smoothstep(.44,.74,alb.g);
    float algae=smoothstep(.035,.17,alb.g-alb.b);
    alb*=patina*mix(vec3(1.1,.97,.86),vec3(1.03,1.03,1.03),steel);
    alb=mix(alb,vec3(.35,.32,.29),stain*.69);
    alb=mix(alb,vec3(.46,.47,.46)*(.26+.96*pits+.41*mat.r),collar);
    alb*=1.-moisture*(.14+.17*(1.-smoothstep(.06,.18,y+.05*(mat.b-.5))));
    alb*=.96+.10*hash(floor(vec2(x*1010.,theta*625.)));
    float occlusion=1.-.36*ridge*ridge*band-.31*stain;
    occlusion*=1.-.45*moisture*(1.-smoothstep(.035,.085,y));
    vec3 radiance;
    if(walk<.5){
      radiance=alb*alb*occlusion*(.71+.31*abs(dot(N,sunDir)));
    }else{
      // A small light above and right of the eye. Decouple incidence, view
      // and beam axes so highlights move when the eye leaves the centreline.
      vec3 horizontal=normalize(cross(forward,vec3(0,1,0)));
      vec3 up=cross(horizontal,forward);
      vec3 toLight=cameraPosition+.08*horizontal+.035*up-p;
      float r2=dot(toLight,toLight);
      vec3 L=normalize(toLight),H=normalize(L-ray);
      float cone=dot(-L,forward);
      float spot=smoothstep(.27,.78,cone)*(.76+.24*smoothstep(.75,.99,cone));
      float nL=clamp(dot(surfaceN,L),0.,1.);
      float nH=clamp(dot(surfaceN,H),0.,1.);
      float grazing=clamp(dot(radial,L),0.,1.);
      float nV=clamp(dot(surfaceN,-ray),0.,1.);
      float shadow=mix(1.,smoothstep(-.12,.48,grazing-.26*ridge),steel*ridge*band);
      // Occlusion at the rib foot, soft hemispherical bounce and
      // compensating roughness where many facets project to a single pixel.
      float power=(beam/.55)/(.16+r2);
      // The lens falls off near the edge of the inspection beam.
      power*=mix(1.18,.77,steel)+(steel*.41+.08)*smoothstep(.71,.85,cone);
      float adapted=smoothstep(-1.,.8,min(cameraPosition.x,66.-cameraPosition.x));
      power*=mix(.10,1.,adapted);
      float bounces=.32*(.60+.40*max(cone,0.))*(1.-.45*ridge)*(.66+.34*smoothstep(.0,.25,y));
      float falloff=1.-smoothstep(1.34,5.10,dist);
      float reflected=power*falloff*(bounces+1.86*spot*shadow*nL);
      reflected*=1.-.23*smoothstep(1.6,3.1,dist);
      float illumination=sun*exp(-max(0.,nearEnd)*1.95)*(.41+.56*abs(surfaceN.x));
      illumination*=mix(.35,1.,adapted);
      float roughness=clamp(mat.b+.073+.15*(1.-band)+crust*.09-moisture*.075,.27,.87);
      float alpha2=pow(roughness,4.);
      float d=(nH*nH)*(alpha2-1.)+1.;
      float D=alpha2/max(.001,3.14159*d*d);
      float k=.125*pow(roughness+1.,2.);
      float G=nL/(nL*(1.-k)+k)/(nV*(1.-k)+k);
      float f0=mix(.033,.21,steel)*(1.-.72*algae)*(1.-.49*crust)+.04*moisture;
      vec3 glossy=vec3(.92,.98,1.)*power*falloff*spot*shadow*D*G*f0*.21;
      radiance=alb*alb*(reflected*vec3(1.01,1.,.98)+illumination)+glossy;
      float polish=(.41+pits)*(1.-.91*moisture)*(.51+mat.r);
      polish*=1.-.92*steel*smoothstep(2.35,4.5,dist);
      radiance+=vec3(.78,.85,.89)*power*spot*polish*(collar*(.1+.18*nH*nH)+rolled*(.86+min(dist*dist,18.)*.39));
      // Silvery spangles on the galvanized skin, softened at a distance.
      float spangle=smoothstep(.68,.86,pits+.16*slope.x);
      radiance+=vec3(.72,.78,.82)*power*falloff*steel*spangle*spot*(.04+.25*nH)*(1.-algae);
      radiance*=occlusion;
    }
    vec3 outputColor=sqrt(max(vec3(0.),radiance));
    if(evidence>.5){
      vec3 evidenceColor=x<=16.5?vec3(.42,.65,1.):vec3(.96,.61,.21);
      outputColor=mix(evidenceColor*.48+outputColor*.44,evidenceColor,.22);
    }
    outputColor*=bias;
    outputColor=min(outputColor,vec3(.68))+.32*(1.-exp(-max(vec3(0.),outputColor-.68)/.32));
    gl_FragColor=vec4(outputColor,1.);
    return;
  }
`;

// Match the quick stream and the sculpted water at the change of detail.
export const boreWater=`
  if(walk>.5&&nearEnd>.0){
    // The detailed outlet is reflected about x=33 m. The long channel
    // stays in world coordinates, even with the far-side detail active.
    #if KIND >= 13
      float depthX=mix(x,66.-x,outlet);
      vec3 worldRay=vec3(ray.x*(1.-2.*outlet),ray.yz);
    #else
      float depthX=x;
      vec3 worldRay=ray;
    #endif
    vec2 q=vec2(depthX,z);
    float ripple=mult(q*vec2(34.,71.));
    float glimmer=mult(q*vec2(11.,43.));
    float lightPower=beam/.55*smoothstep(.26,.76,dot(worldRay,forward))/(.14+dist*dist);
    float daylightPower=exp(-max(0.,nearEnd)*1.63)*sun;
    vec3 sediment=texture2D(siltMap,q*vec2(.54,.71)+.03*ripple).rgb;
    vec3 surfaceColor=sediment*sqrt(.09*lightPower+.57*daylightPower)*(.52+.91*glimmer);
    // Reflections of the opposed grooves on the moving view ray.
    vec3 reflected=reflect(worldRay,normalize(vec3(.038*(ripple-.5),1.,.021*(glimmer-.5))));
    float run=.98/max(.02,length(reflected.yz));
    float opposite=depthX+run*reflected.x;
    float rTheta=atan(reflected.z,-reflected.y);
    float corrugation=sin(94.484*opposite-9.*rTheta);
    float detail=1.-smoothstep(.03,.12,abs(dFdx(opposite))+abs(dFdy(opposite)));
    float ridge=1.-.59*detail*corrugation*(1.-smoothstep(14.4,14.5,opposite));
    float nearExit=1.-smoothstep(.0,.54,nearEnd);
    surfaceColor*=mix(.53,1.28,nearExit);
    surfaceColor+=vec3(.076,.081,.079)*ridge*sqrt(lightPower)*pow(1.-abs(ray.y),1.65);
    float distanceToEnd=worldRay.x>.0?66.-cameraPosition.x:cameraPosition.x;
    float width=.0045+.47/max(1.,distanceToEnd)+.012*(ripple-.5);
    float streak=1.-smoothstep(.1*width,width,abs(ray.z)+.003*abs(glimmer-.49));
    surfaceColor+=vec3(.48,.51,.24)*streak*pow(1.-abs(ray.y),16.)*(.6+.65*ripple);
    surfaceColor+=vec3(.29,.31,.34)*pow(ripple,6.)*sqrt(lightPower);
    if(evidence>.5)surfaceColor=mix(surfaceColor,vec3(.42,.65,1.),.57);
    gl_FragColor=vec4(surfaceColor*bias,1.);
    return;
  }
`;
