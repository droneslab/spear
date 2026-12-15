// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
import fs from 'node:fs';
import {grove} from './creek.js';
const {trees,meshes}=grove();
for(const [name,mesh] of Object.entries(meshes)){
 for(const key of ['xyz','uv','faces']){
   const type=key==='faces'?Int32Array:Float32Array;
   fs.writeFileSync('work/wood/'+name+'.'+key,Buffer.from(new type(mesh[key]).buffer));
 }
}
fs.writeFileSync('work/wood/scene.json',JSON.stringify({trees,meshes:Object.keys(meshes)}));
