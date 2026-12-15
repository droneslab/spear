# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Physical sun & sky, contact detail and a less uniform wet surface."""
import os
import bpy
from pathlib import Path
import math
root=Path(__file__).resolve().parents[1]

def atmosphere(scene,sun,over,bg,world,water,group):
    t=world.node_tree
    env=t.nodes.new('ShaderNodeTexEnvironment')
    env.name='Summer HDR'
    env.image=bpy.data.images.load(str(root/'input/assets/meadow_2_2k.hdr'))
    uv=t.nodes.new('ShaderNodeTexCoord')
    rotation=t.nodes.new('ShaderNodeMapping')
    rotation.name='Sky orientation'
    rotation.inputs['Rotation'].default_value[2]=-1.24
    t.links.new(uv.outputs['Generated'],rotation.inputs['Vector'])
    t.links.new(rotation.outputs[0],env.inputs['Vector'])
    t.links.new(env.outputs[0],bg.inputs[0])
    bg.inputs[1].default_value=.79
    env.location=(-600,220);rotation.location=(-900,220);uv.location=(-1140,220)
    sun.data.energy=1.4
    over.data.energy=90.
    sun.data.color=(1.,.917,.797)
    # Warm reflection from the shallow stream and skylight into the dark mouth.
    fill=bpy.data.lights.new('Apron bounce','AREA')
    fill.energy=10.
    fill.color=(1.,.94,.81)
    fill.shape='DISK'
    fill.size=1.7
    ob=bpy.data.objects.new('Apron bounce',fill)
    group.objects.link(ob)
    ob.location=(-2.21,-.27,1.19)
    from mathutils import Vector
    ob.rotation_euler=(Vector((0,0,.42))-ob.location).to_track_quat('-Z','Y').to_euler()
    ob.visible_glossy=False
    # Lighter sky reflection and wetting where the flow meets the walls.
    bs=water.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Coat Weight'].default_value=.68
    bs.inputs['Coat Roughness'].default_value=.037
    bs.inputs['Coat IOR'].default_value=1.41
    # Water is a shallow lens over a separately modeled sediment bed.
    nodes=water.node_tree.nodes
    bs=nodes.get('Principled BSDF')
    bs.inputs['Roughness'].default_value=.021
    bs.inputs['Base Color'].default_value=(.875,.904,.914,1)
    bump=next(n for n in nodes if n.type=='BUMP')
    bump.inputs['Strength'].default_value=.53
    bump.inputs['Distance'].default_value=.0073
    nodes=water.node_tree.nodes
    water.node_tree.links.new(bump.outputs['Normal'],bs.inputs['Coat Normal'])
    for name in ('Moss -1','Moss 1','Oxide','Coupler','Rolled zinc','Gravel 0','Gravel 1','Gravel 2','Gravel 3'):
        material=bpy.data.materials.get(name)
        if not material:continue
        m=material.node_tree
        bs=m.nodes.get('Principled BSDF')
        n=m.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value=210 if name.startswith('Moss') else 72
        n.inputs['Detail'].default_value=6.
        coord=m.nodes.new('ShaderNodeNewGeometry')
        m.links.new(coord.outputs['Position'],n.inputs['Vector'])
        ramp=m.nodes.new('ShaderNodeValToRGB')
        c=tuple(bs.inputs[0].default_value)
        for a,b,f in [(0,.34,.20),(1,.66,1.7)]:
            el=ramp.color_ramp.elements[a]
            el.position=b;el.color=tuple(x*f for x in c[:3])+(1,)
        m.links.new(n.outputs['Fac'],ramp.inputs[0])
        m.links.new(ramp.outputs[0],bs.inputs[0])
        b=m.nodes.new('ShaderNodeBump');b.inputs['Distance'].default_value=.002
        m.links.new(n.outputs['Fac'],b.inputs['Height'])
        m.links.new(b.outputs[0],bs.inputs['Normal'])
