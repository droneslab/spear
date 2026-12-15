from pathlib import Path
import bpy
for f in sorted(Path('input/assets/plants').glob('*/*.blend')):
 print('==',f)
 bpy.ops.wm.open_mainfile(filepath=str(f.resolve()),use_scripts=False,load_ui=False)
 print([(c.name,len(c.objects)) for c in bpy.data.collections][:24])
 for o in [o for o in bpy.data.objects if o.type=='MESH'][:25]:
  print(o.name, tuple(round(a,3) for a in o.dimensions),tuple(round(a,3) for a in o.location), tuple(round(a,3) for a in o.scale),len(o.data.polygons),[m.name for m in o.data.materials], [(m.name,m.type) for m in o.modifiers][:4])
 print('mats',[(m.name,[n.type for n in m.node_tree.nodes if n.type not in ('REROUTE','FRAME')]) for m in bpy.data.materials if m.node_tree][:3])
 print([i.filepath for i in bpy.data.images][:8])
