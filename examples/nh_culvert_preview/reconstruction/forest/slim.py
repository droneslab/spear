from inspect_a import *
import subprocess
for n in ['tree_small_02','jacaranda_tree']:
 for part,v,nm,uv,f,tex in read(n):
  if part=='leaves':continue
  path=n+'_'+part
  v.tofile('pos.tmp');f.astype('u4').tofile('faces.tmp')
  i=0 if n.startswith('tree') else 1
  t=([2800,5300] if part=='trunk' else [4400,9800])[i]
  subprocess.run(['node','simplify.mjs',path,'faces.tmp','pos.tmp',str(t)],check=True)
