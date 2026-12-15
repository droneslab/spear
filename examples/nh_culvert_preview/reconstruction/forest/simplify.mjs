import {MeshoptSimplifier as M} from 'meshoptimizer';
import {readFileSync,writeFileSync} from 'node:fs';
await M.ready;
let [n,f,v,target]=process.argv.slice(2);
const xyz=new Float32Array(new Uint8Array(readFileSync(v)).buffer),faces=new Uint32Array(new Uint8Array(readFileSync(f)).buffer);
let [res,err]=M.simplify(faces,xyz,3,3*Number(target),1,['Prune','Permissive']);
console.log(n,res.length/3,err);
writeFileSync(n,res);
