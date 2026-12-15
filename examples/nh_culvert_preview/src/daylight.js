// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
import {bankHeader} from './bake.js';

// The survey coordinate system stays fixed. The far opening uses a reflected
// variant of the detail model in the absence of an outlet scan.
export const localCoordinates=`
uniform float outlet;
vec3 localEye(){return mix(cameraPosition,vec3(66.-cameraPosition.x,cameraPosition.yz),outlet);}
vec3 localRay(vec3 dir){return vec3(dir.x*(1.-2.*outlet),dir.yz);}
`;
export const sunlight=`
${bankHeader}
uniform float afternoon;
const vec3 solar=vec3(-.1813,.9066,-.3808);
vec3 daylightRGB(vec3 p,vec3 n,float translucent,float ao,vec2 visibility){
 float facing=dot(n,solar);
 float cosI=mix(max(0.,facing),.18+.82*abs(facing),translucent);
 float up=clamp(.5+.5*n.y,0.,1.);
 float ambient=clamp(visibility.x, .08,1.);
 float woods=smoothstep(2.,8.,-p.x);
 vec3 under=mix(vec3(.98,.89,.65),vec3(.78,.897,1.08),up);
 vec3 indirect=under*(.244+.47*up)*(.16+.84*ambient)*ao;
 indirect+=vec3(.114,.147,.059)*ambient*(1.-up);
 float direct=visibility.y*cosI;
 vec3 clear=indirect+direct*vec3(3.15,2.78,2.13)*mix(1.,.72,woods);
 vec3 cloud=indirect*1.41+vec3(.37,.36,.325)*direct;
 return mix(cloud,clear,afternoon);
}
vec3 air(vec3 color,vec3 delta){
 float meters=length(delta);
 float t=1.-exp(-.007*max(0.,meters-3.)*(1.+.41*max(0.,delta.y/meters)));
 return sqrt(mix(color*color,vec3(.52,.59,.66),t));
}
`;
