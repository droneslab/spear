// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
// Browser and editable review copy share the resolved vertices.
import fs from 'node:fs';
globalThis.fetch=async name=>new Response(fs.readFileSync('site/'+name));
const model=await import('./model.js');
model.build();
await model.scanned;
const records=[];
for(const [group,layer] of [['01  Fitted survey',model.survey],['02  Channel and banks',model.land],['03  Culvert',model.bore],['04  Watercourse',model.flow],['05  Added planting',model.vegetation]]){
 for(const obj of layer.children){
  const g=obj.geometry;if(!g)continue;
  const file='work/mesh/'+records.length;
  for(const [suffix,array] of [['xyz',g.attributes.position.array],['faces',g.index.array],['color',g.attributes.color.array]])fs.writeFileSync(file+'.'+suffix,Buffer.from(array.buffer,array.byteOffset,array.byteLength));
  records.push({file,group,kind:obj.material.defines.KIND,name:obj.name,byte:g.attributes.color.array instanceof Uint8Array,vertices:g.attributes.position.count,triangles:g.index.count/3});
 }
}
fs.writeFileSync('work/mesh/export.json',JSON.stringify(records,null,1));
console.log(records.length,'meshes',records.reduce((a,b)=>a+b.triangles,0),'triangles');
