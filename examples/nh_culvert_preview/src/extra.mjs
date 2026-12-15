// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
import {MeshoptEncoder as enc} from 'meshoptimizer';
import fs from 'node:fs';
await enc.ready;
const data=JSON.parse(fs.readFileSync('work/extra.json'));
if(fs.existsSync('work/briar.json'))data.meshes.briar=JSON.parse(fs.readFileSync('work/briar.json'));
for(const [key,m] of Object.entries(data.meshes)){
 const read=ext=>new Uint8Array(fs.readFileSync('work/'+key+'.'+ext));
 const idx=new Uint32Array(read('f').buffer),v=read('v');
 const [map,n]=enc.reorderMesh(idx,true,true);
 const target=new Uint8Array(n*12);
 for(let i=0;i<m.count;i++){target.set(v.subarray(i*12,i*12+12),map[i]*12)}
 const pos=enc.encodeVertexBuffer(target,n,12),faces=enc.encodeIndexBuffer(new Uint8Array(idx.buffer),idx.length,4);
 m.vertexBytes=pos.length;
 fs.writeFileSync('site/'+key+'.bin',Buffer.concat([pos,faces]));
}
fs.writeFileSync('site/extra.json',JSON.stringify(data));
