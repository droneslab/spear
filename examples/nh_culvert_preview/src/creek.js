// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
// Measured in metres. Looking downstream, -X is forward, +Z is camera left.
import * as T from 'three';
const {min,max,cos,sin,abs,PI}=Math;
const clamp=x=>min(1,max(0,x)),smooth=x=>clamp(x)**2*(3-2*clamp(x));
const v=(...xyz)=>new T.Vector3(...xyz);
function seedRandom(seed){
 return (a=0,b=1)=>a+(b-a)*((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
}
const course=[[1.85,0,1.11],[2.38,-.29,.84],[3.6,-.91,.71],[4.7,-1.22,.56],[6,-1,.43],[8,-1.65,.52],[10,-1.92,.59],[14,-.12,.46],[17,-1.5,.52],[21,-3.3,.51],[25,-2,.58]];
export function stream(x){
 let i=1;
 while(i<course.length-1&&-x>course[i][0])i++;
 const [a,l,r]=course[i-1],[b,m,n]=course[i],k=clamp((-x-a)/(b-a)),e=k*.49+.51*smooth(k);
 return [l+(m-l)*e+.032*sin(7*x)+.017*sin(14*x),r+(n-r)*e+.028*sin(5.3*x)+.014*cos(18*x)];
}
export function floorY(x,z){
 const [line,half]=stream(x),d=abs(z-line)-half;
 const a=sin(x*3.88+z*2.47)*cos(z*5.7+x*.7),b=sin(x*11-z*5.76)*sin(x*8.55+z*13.1);
 const uneven=.045*a+.019*b+.013*sin(19*x+16*z)*cos(11*z);
 const ground=.012+.137*smooth((d+.087)/.32)+.19*smooth(d/1.16);
 const rise=(.5+.17*sin(x*.82+z*.93)+.17*cos(z*.65-x*.56))*smooth((d-.45)/3);
 const clearing=.25*Math.exp(-((x+3.62)**2+(z-2.)**2)*.61);
 return ground+uneven*(.44+smooth(d*3))+rise-clearing*smooth(d/.7)+.15*smooth((-x-10)/9);
}
class Shape{
 constructor(){this.xyz=[];this.faces=[];this.uv=[]}
 grid(rows,cols,fn,flip=false){
   const first=this.xyz.length/3;
   for(let i=0;i<=rows;i++)for(let j=0;j<=cols;j++){
    const [x,y,z,u,w]=fn(i/rows,j/cols,i,j);
    this.xyz.push(x,y,z);this.uv.push(u,w);
    const a=first+i*(cols+1)+j,b=a+cols+1;
    if(i<rows&&j<cols)this.faces.push(...(flip?[a,a+1,b,b,a+1,b+1]:[a,b,a+1,b,b+1,a+1]));
   }
 }
 toGeometry(){
   const g=new T.BufferGeometry();
   g.setAttribute('position',new T.Float32BufferAttribute(this.xyz,3));
   g.setAttribute('uv',new T.Float32BufferAttribute(this.uv,2));
   g.setIndex(this.faces);g.computeVertexNormals();return g;
 }
}
export function grove(){
 const bank=new Shape(),water=new Shape(),rocks=new Shape(),bark=new Shape(),trees=[];
 const rng=seedRandom(11009),turn=()=>rng(0,2*PI);
 // Densest sampling by the photographed steps, with a sinuous thalweg behind.
 bank.grid(292,234,(u,t)=>{
  const x=-1.925-21*u*(.49+.51*u),s=2*t-1;
  const z=stream(x)[0]+s*(4.3+13*s*s);
  return [x,floorY(x,z),z,x,z];
 });
 water.grid(273,36,(u,t)=>{
  const x=-1.932-20.5*u,[c,w]=stream(x),z=c+(2*t-1)*(w+.139);
  const y=.041+.014*Math.exp((x+1.94)*6)+.00078*sin(x*13+z*17)+.0012*cos(25*z+14*x+sin(17*x));
  return [x,y,z,x,z];
 });
 function slab(x,z,r,h,depth,base,detail=1){
   const a=turn(),q=turn(),u0=rng(),v0=rng();
   const geo=new T.IcosahedronGeometry(1,detail).attributes.position;
   for(let i=0;i<geo.count;i++){
     const v=geo.getX(i),w=geo.getZ(i),m=geo.getY(i);
     const scale=1.+.15*sin(v*16+w*7+q)+.08*sin(w*6+3*m+q);
     const X=v*r*scale,Z=w*depth*scale,H=h*(min(.71,m)+.18*v+.07*cos(w*15+v*2));
     rocks.faces.push(rocks.xyz.length/3);
     rocks.xyz.push(x+X*cos(a)-Z*sin(a),base+H,z+X*sin(a)+Z*cos(a));
     rocks.uv.push(u0+X+.49*H,v0+Z+.37*H);
   }
 }
 for(const [x,z,r,l] of [[-2.31,-.52,.194,.127],[-2.28,-.86,.121,.112],[-2.24,-1.089,.16,.102],
    [-3.6,-1.69,.29,.135],[-4.37,-1.62,.155,.106],[-4.57,-1.21,.19,.112],[-3.16,.46,.14,.105],
    [-3.89,1.15,.166,.115],[-4.7,-.65,.115,.065],[-5.37,-.65,.124,.12]]){
   slab(x,z,r,l,r*.57,max(.046,floorY(x,z)),2);
 }
 for(let i=0;i<550;i++){
  const x=rng(-12,-2.19),[c,r]=stream(x),z=c+(r+rng(-.26,1.1))*(rng()<.5?-1:1);
  const rad=.014+.092*rng()**3;
  slab(x,z,rad,.55*rad,rad*rng(.59,1.13),floorY(x,z),0);
 }
 function limb(a,b,r,s,segs=7){
   const axis=b.clone().sub(a),right=axis.clone().cross(v(.2,.33,1)).normalize();
   const front=axis.clone().cross(right).normalize(),len=axis.length();
   const phase=turn(),u=rng(),w=rng();
   bark.grid(1,segs,(k,t)=>{
     const theta=t*PI*2+phase,size=(r+(s-r)*k)*(1+.073*sin(t*PI*6+phase));
     const p=a.clone().addScaledVector(axis,k).addScaledVector(right,size*cos(theta)).addScaledVector(front,size*sin(theta));
     return [p.x,p.y,p.z,u+t*max(.27,r*6.3),w+k*len*.77];
   },true);
 }
 function snag(x,z,r,h){
   const foot=v(x,floorY(x,z)-.12,z);
   const slope=v(rng(-.15,.15),1,rng(-.11,.11));
   const point=t=>foot.clone().addScaledVector(slope,h*t);
   limb(foot,point(.045),r*1.44,r,10);
   limb(point(.041),point(.6),r,r*.78,10);
   limb(point(.59),point(1),r*.79,r*.12,7);
   for(let i=0;i<7;i++){
     const a=turn(),d=r*rng(2.21,4.2);
     limb(foot.clone().add(v(0,r*1.45,0)),foot.clone().add(v(cos(a)*d,.098,sin(a)*d)),r*.51,.02,5);
   }
   for(let j=0;j<13;j++){
    const t=rng(.15,.93),a=turn(),p=point(t),len=rng(.35,1.17)*min(.32*h,1.88);
    const next=p.clone().add(v(len*cos(a),len*.33,len*sin(a)));
    const r1=r*rng(.09,.24);
    limb(p,next,r1,r1*.4,5);
    for(const sign of [-1,1]){
     const end=next.clone().add(v(.76*len*cos(a+.72*sign),rng(.24,1.13)*len,.76*len*sin(a+.72*sign)));
     limb(next,end,r1*.45,.003,4);
    }
   }
 }
 for(const p of [[-5.23,.52,.085,7.4],[-6.39,1.51,.24,14.5],[-6.76,4.17,.219,13.6],[-5.65,-2.47,.161,10.2],
  [-5.96,1.98,.06,7.64],[-7.85,-.55,.155,12.6],[-8.1,2.34,.145,11.15],[-3.97,-4.23,.136,12]])snag(...p);
 for(let i=0;i<66;i++){
   const x=rng(-19,-5.33),z=rng(-13.2,14.1);
   if(abs(z-stream(x)[0])<1.07)continue;
   snag(x,z,rng(.061,.245),rng(7,18));
 }
 function leafy(x,z,height,large=false){
  const scale=height/(large?19.4:4.58);
  trees.push([large?'jacaranda_tree':'tree_small_02',x,floorY(x,z)-.11,z,turn(),scale*rng(.52,.81),scale]);
 }
 for(let i=0;i<15;i++)leafy(rng(-20,-8),rng(-13,14),rng(12,19),true);
 for(let i=0;i<55;i++){
   const x=rng(-14,-3.75),z=rng(-11.9,11.8);
   if(abs(z-stream(x)[0])<.65||x>-6&&z>-1.3&&z<4.)continue;
   leafy(x,z,rng(1.23,4.33));
 }
 for(const [x,z] of [[-5,-1.83],[-5.7,-.36],[-6.18,-1.66],[-4.64,-2.65],[-8,.54],[-4,4.7],[-7.1,3.68]])leafy(x,z,rng(1.94,3.26));
 for(let i=0;i<95;i++){
   const x=rng(-12.8,-3.16),z=rng(-6,6);
   if(abs(z-stream(x)[0])<.84)continue;
   const a=turn(),d=rng(.13,1.35),X=x+d*cos(a),Z=z+d*sin(a);
   limb(v(x,floorY(x,z)+.023,z),v(X,floorY(X,Z)+.032,Z),rng(.013,.046),.009,5);
 }
 return {trees,meshes:{bank,water,rocks,bark}};
}
