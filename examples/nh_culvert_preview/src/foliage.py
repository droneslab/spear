# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Seeded, metre-scale May riparian plants for the dry bank, in Blender XYZ."""

import math
import random

import bpy
import numpy as np


def _material(name, transmission):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    leaf = nodes.get('Principled BSDF')
    leaf.inputs['Roughness'].default_value = .59
    leaf.inputs['Specular IOR Level'].default_value = .23
    color = nodes.new('ShaderNodeVertexColor')
    color.layer_name = 'Pigment'
    color.location = (-420, 220)
    links.new(color.outputs['Color'], leaf.inputs['Base Color'])
    if transmission:
        diff = nodes.new('ShaderNodeBsdfTranslucent')
        diff.location = (-110, -420)
        links.new(color.outputs['Color'], diff.inputs['Color'])
        mix = nodes.new('ShaderNodeMixShader')
        mix.location = (250, 160)
        mix.inputs[0].default_value = transmission
        links.new(leaf.outputs['BSDF'], mix.inputs[1])
        links.new(diff.outputs[0], mix.inputs[2])
        output = nodes.get('Material Output')
        output.location = (500, 160)
        links.new(mix.outputs[0], output.inputs['Surface'])
    return mat


class Batch:
    def __init__(self):
        self.verts = []
        self.tris = []
        self.rgb = []

    def strip(self, sections, pigment):
        # Successive left and right edges with an independent midrib tilt.
        base = len(self.verts)
        for i, (x, y, z, dx, dy, dz, intensity) in enumerate(sections):
            k = base + i * 2
            if i:
                self.tris.append((k-2, k-1, k))
            if dx == dy == dz == 0:
                self.verts.append((x,y,z))
                self.rgb.append((*[intensity * c for c in pigment], 1))
                break
            self.verts.extend(((x-dx,y-dy,z-dz), (x+dx,y+dy,z+dz)))
            self.rgb.extend([(*[intensity * c * .85 for c in pigment], 1),
                             (*[intensity * c for c in pigment], 1)])
            if i:
                self.tris.append((k-1, k+1, k))

    def emit(self, group, name, transmission, smooth=False):
        if not self.tris:
            return
        mesh = bpy.data.meshes.new(name)
        mesh.vertices.add(len(self.verts))
        mesh.vertices.foreach_set('co', np.asarray(self.verts, dtype=np.float32).ravel())
        mesh.loops.add(3*len(self.tris))
        mesh.loops.foreach_set('vertex_index', np.asarray(self.tris, dtype=np.int32).ravel())
        mesh.polygons.add(len(self.tris))
        mesh.polygons.foreach_set('loop_start', 3*np.arange(len(self.tris), dtype=np.int32))
        if smooth:
            mesh.polygons.foreach_set('use_smooth', np.ones(len(self.tris), np.bool_))
        mesh.update(calc_edges=True)
        attr = mesh.color_attributes.new(name='Pigment', type='BYTE_COLOR', domain='POINT')
        attr.data.foreach_set('color', np.asarray(self.rgb, np.float32).ravel())
        mesh.materials.append(_material(name, transmission))
        obj = bpy.data.objects.new(name, mesh)
        group.objects.link(obj)


def add_plants(height):
    """Add bankside planting to the current scene. Ground samples are metres above invert."""
    rng = random.Random(11052025)
    u, r = rng.uniform, rng.random
    tau, sin, cos = math.tau, math.sin, math.cos
    grass, forbs, straw, flowers, roots = [Batch() for _ in range(5)]
    def ground(x, y):
        if x < 0 and abs(y) < (1.17 if x < -2 else .66-.22*x):
            return None
        z = height(x,y)
        if z is None or not math.isfinite(z) or z < .05 or (x >= 0 and z < 1.18 and abs(y)<.66):
            return None
        return z

    def patches(x,y):
        # Broad groups overlaid with irregular 10–30 cm tufts and bare patches.
        return .53 + .16*sin(3.7*x + 3*sin(y*1.8)) + .13*sin(5*y - 1.74*x) + .11*cos(9*x+11*y) + .09*sin(x*21-17*y)

    def flowering(x,y,z,h):
        yaw = u(0,tau)
        cx,cy,cz=x+.17*h*cos(yaw),y+.17*h*sin(yaw),z+h
        flowers.strip([(x,y,z,.0016,0,0,.44),(cx,cy,cz,.0013,.0005,0,1)],
                      (.163,.265,.016))
        radius = u(.014,.023)
        for band in (1., .64, .33):
            for j in range(int(16*band)+3):
                a=j*2.4 + band
                dx,dy=cos(a),sin(a)
                d=radius*band*u(.85,1.1)
                w=u(.0016,.0034)
                flowers.strip([(cx,cy,cz,-dy*w,dx*w,0,.76),
                               (cx+d*dx,cy+d*dy,cz+d*u(.1,.56)+.006*(1-band),0,0,0,1)],
                              (u(.86,1),u(.39,.71),.004))

    for index in range(26000):
        if index < 18800:
            x,y=u(-3.8,2.4),u(-2.65,2.65)
        else:
            x,y=u(-5,4),u(-5,5)
            if -3.8<x<2.4 and -2.65<y<2.65:
                continue
        patch=patches(x,y)
        if r()>.10 + .99*patch:
            continue
        z=ground(x,y)
        if z is None:
            continue
        z-=.022
        size=u(.058,.177)*(.48+patch*1.16)
        # Taller clumps on each side of the rolled edge.
        if -.20<x<.75 and .5<abs(y)<1.45:
            size*=1.31
        tint=u(.67,1.25)
        yellow=u(.19,.51)
        if len(grass.tris)<460000:
            for i in range(rng.randint(4,8)):
                a=u(0,tau)
                dx,dy=cos(a),sin(a)
                h=size*u(.58,1.26)
                reach=u(.12,.75)*h
                sag=u(.05,.55)*h
                w=u(.0015,.0046)
                shade=u(.75,1.3)*tint
                color=(yellow*.35*shade,.302*shade,.022*shade) if r()>.10 else (.39,.27,.086)
                sections=[]
                for t, width, amt in ((0,.82,.22),(.4,1,.61),(.73,.58,.93),(1,0,1.10)):
                    advance=.012+reach*t*t
                    angle=a+.85*t
                    sections.append((x+dx*advance+.023*t*t,y+dy*advance,z+h*t-sag*t**3,
                                     -sin(angle)*w*width,cos(angle)*w*width,w*.16*width,amt))
                grass.strip(sections,color)
        if r()<.078 and len(forbs.tris)<88000:
            # Curved, folded lanceolate leaves radiating from the crown.
            for j in range(rng.randint(5,9)):
                angle=u(-.35,.35)+2.4*j
                dx,dy=cos(angle),sin(angle)
                reach=size*u(.41,1.12)
                h=u(.35,1.)*size
                w=reach*u(.089,.18)
                lean=u(-.45,.45)
                color=(u(.046,.152)*tint,u(.165,.339)*tint,u(.016,.041))
                for sign in (-1,1):
                    sections=[]
                    for t, width, amt in ((0,.035,.15),(.35,.72,.66),(.66,1.,.87),(.86,.55,1),(1.,0,1.16)):
                        half=width*w*.5*sign
                        dz=half*lean+abs(half)*.38
                        sections.append((x+dx*t*reach-dy*half,y+dy*t*reach+dx*half,
                                         z+h*t*(1.72-t)+dz,-dy*half,dx*half,dz,amt))
                    forbs.strip(sections,color)
            if r()<.115:
                flowering(x,y,z,size*u(.97,1.54))
        if r()<.24 and len(straw.tris)<10400:
            a=u(0,tau)
            dx,dy=cos(a),sin(a)
            h=u(.02,.10)
            w=u(.0006,.0019)
            straw.strip([(x,y,z,-dy*w,dx*w,0,.55),
                         (x+dx*.041,y+dy*.041,z+h,-dy*w,dx*w,.0004,.85),
                         (x+dx*.095,y+dy*.095,z+h*.72,0,0,0,1)],(.34,.229,.11))
        if r()<.023 and len(straw.tris)<15000:
            h=size*1.64
            stem_x=.18*h
            straw.strip([(x,y,z,.0007,.0004,0,.45),(x+stem_x,y,z+h,.0005,.0004,0,.97)],
                        (.22,.27,.047))
            for j in range(12):
                t=1-.013*j
                a=2.4*j
                tx=x+stem_x*t
                straw.strip([(tx,y,z+h*t,.0008,.0013,0,.84),
                             (tx+.005*cos(a),y+.005*sin(a),z+h*t+.014,0,0,0,1)],(.43,.41,.118))

    # A few wispy roots and last year's dry blades over the edge.
    for i in range(135):
        x=u(.01,.062)
        y=u(-.55,.55)
        z=ground(x,y)
        if z is None or z>1.55:
            continue
        length=u(.046,.163)
        drop=(.048+r()**4*.238)
        w=u(.00043,.0018)
        sections=[]
        for j in range(7):
            t=j/6
            sections.append((x-length*(2*t-t*t),y+.015*sin(8*t)+.019*t,
                             z+.032*sin(4*t)-drop*t*t,0,w*(1-t),w*.32*(1-t),.66+.28*t))
        roots.strip(sections,(.27,.18,.078))
    group=bpy.data.collections.new('May bank | grasses and forbs')
    bpy.context.scene.collection.children.link(group)
    grass.emit(group,'Spring grass',.26,True)
    forbs.emit(group,'Folded broadleaf rosettes',.21,True)
    straw.emit(group,'Straw and seed heads',.14)
    flowers.emit(group,'Dandelions',.26)
    roots.emit(group,'Hanging rootlets',.10)
    return group
