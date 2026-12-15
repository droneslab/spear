// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
import * as T from 'three';

// The creek varies by a few millimetres at the portal. Its reflection plane
// sits at the mean level. A coarser target keeps specular highlights stable.
export function reflectionPass(renderer,camera,scene,detail,flow,U){
 const mirror=new T.PerspectiveCamera();
 const image=new T.WebGLRenderTarget(1,1,{depthBuffer:true});
 const axis=new T.Vector3(),up=new T.Vector3();
 return function refresh(on){
   U.hasReflection.value=0;
   if(!on)return;
   const level=.043;
   const w=Math.min(800,Math.round(renderer.domElement.width*.62));
   const h=Math.round(w/camera.aspect);
   if(w!==image.width||h!==image.height)image.setSize(w,h);
   camera.getWorldDirection(axis);
   if(axis.y>.69||axis.y<-.94)return;
   up.set(0,1,0).applyQuaternion(camera.quaternion);up.y=-up.y;
   axis.y=-axis.y;
   mirror.position.copy(camera.position);mirror.position.y=2*level-camera.position.y;
   mirror.up.copy(up);mirror.lookAt(axis.add(mirror.position));
   mirror.near=camera.near;mirror.far=camera.far;
   mirror.fov=camera.fov;mirror.aspect=camera.aspect;
   mirror.updateProjectionMatrix();mirror.updateMatrixWorld();
   U.mirrorTransform.value.multiplyMatrices(mirror.projectionMatrix,mirror.matrixWorldInverse);
   const liquid=detail.children.filter(el=>el.visible&&el.name==='water');
   const hadFlow=flow.visible;
   try{
     for(const el of liquid)el.visible=false;
     flow.visible=false;
     U.reflecting.value=1;U.waterMirror.value=null;
     renderer.setRenderTarget(image);renderer.render(scene,mirror);
   }finally{
     renderer.setRenderTarget(null);
     U.reflecting.value=0;flow.visible=hadFlow;
     for(const el of liquid)el.visible=true;
   }
   U.waterMirror.value=image.texture;
   U.hasReflection.value=1;
 };
}
