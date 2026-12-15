# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Rebuild the near portal at survey scale for the standalone Cycles review."""
import sys,json,math,os,time
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector,Matrix
from math import sin,cos,pi,sqrt,exp
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'src'))
natural=os.environ.get('NATURAL')=='1'
if natural:
    from fieldplants import add_plants
else:
    from foliage import add_plants
from camera_fit import rotation
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version=0
s=bpy.context.scene
s.unit_settings.system='METRIC'
s.render.engine='CYCLES'
s.render.resolution_percentage=100
s.render.image_settings.file_format='PNG'
s.render.image_settings.color_mode='RGB'
s.cycles.samples=32
s.cycles.max_bounces=8
s.cycles.transparent_max_bounces=24
s.cycles.diffuse_bounces=4
s.cycles.glossy_bounces=4
s.cycles.transmission_bounces=6
s.cycles.use_denoising=True
s.cycles.use_adaptive_sampling=True
s.cycles.adaptive_threshold=.013
s.view_settings.view_transform='AgX'
s.view_settings.look='AgX - Medium High Contrast'
s.view_settings.exposure=1.98 if natural else .72
s.render.resolution_x=1920;s.render.resolution_y=1080
s['description']='Culvert 110 | May inlet detail pass. One metre per Blender unit. Preview materials, no collision.'
s['origin']='Centreline on invert at the near end of barrel. +X into pipe; +Y camera left; +Z up.'
s['measurements']='Nominal 1.20 m ID. 66 m adopted length. 66.5 mm helical repeat. Transition near 14.5 m.'
rng=np.random.default_rng(110)
ran=rng.uniform
def group(name):
    col=bpy.data.collections.new(name)
    s.collection.children.link(col)
    return col
metal=group('01  Galvanized inlet')
pipe=group('02  Lining')
earth=group('03  Banks')
water=group('04  Water and sediment')
camset=group('05  Matched views and lighting')
def material(name,col,rough=.55,met=0):
    m=bpy.data.materials.new(name);m.use_nodes=True
    bs=m.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value=(*col,1)
    bs.inputs['Roughness'].default_value=rough
    bs.inputs['Metallic'].default_value=met
    m.diffuse_color=(*col,1)
    return m
def maps(name,metallic,scale):
    if natural and name in ('left','right'):metallic=.26
    m=material(name,(.29,.32,.31),met=metallic)
    t=m.node_tree
    bs=t.nodes.get('Principled BSDF')
    for i,(layer,target) in enumerate([('color','Base Color'),('rough','Roughness'),('bump','Normal')]):
        tex=t.nodes.new('ShaderNodeTexImage')
        tex.location=(-680,360-340*i)
        tex.image=bpy.data.images.load(str(root/('work/natural/maps' if natural else 'work/pbr')/(name+'_'+layer+'.png')))
        if i!=0:tex.image.colorspace_settings.name='Non-Color'
        sock=tex.outputs['Color']
        if i==2:
            bump=t.nodes.new('ShaderNodeBump')
            bump.inputs['Strength'].default_value=.52;bump.inputs['Distance'].default_value=scale
            bump.location=(-310,-390)
            t.links.new(sock,bump.inputs['Height'])
            sock=bump.outputs['Normal']
        if layer=='color' and name in ['left','right']:
            tone=t.nodes.new('ShaderNodeHueSaturation')
            tone.inputs['Saturation'].default_value=.86 if natural else .64
            t.links.new(sock,tone.inputs['Color']);sock=tone.outputs[0]
        if natural and name in ('mud','earth') and layer=='bump':
            n=t.nodes.new('ShaderNodeNormalMap')
            tx=t.nodes.new('ShaderNodeTexImage')
            tx.image=bpy.data.images.load(str(root/'work/natural/maps'/(name+'_normal.png')))
            tx.image.colorspace_settings.name='Non-Color'
            tx.location=(-880,-820);n.location=(-550,-770)
            n.inputs['Strength'].default_value=.84
            t.links.new(tx.outputs[0],n.inputs['Color'])
            t.links.new(n.outputs['Normal'],bump.inputs['Normal'])
        t.links.new(sock,bs.inputs[target])
    return m
plate=[maps('left',.39,.0025),maps('right',.39,.0025)]
zinc=maps('zinc',.54,.0038)
liner=maps('liner',.04,.004)
dirt=maps('earth',0,.018)
mud=maps('mud',.005,.008)
# Ground appearance from the drone atlas with a subdued value range to reduce double lighting.
t=dirt.node_tree
bs=t.nodes.get('Principled BSDF')
if natural:
    bs.inputs['Specular IOR Level'].default_value=.105
    for link in list(bs.inputs['Roughness'].links):t.links.remove(link)
    bs.inputs['Roughness'].default_value=.89
original=bs.inputs['Base Color'].links[0].from_socket
coord=t.nodes.new('ShaderNodeNewGeometry')
vec=t.nodes.new('ShaderNodeVectorMath');vec.operation='ADD'
vec.inputs[1].default_value=(4,3.5,0)
t.links.new(coord.outputs['Position'],vec.inputs[0])
scale=t.nodes.new('ShaderNodeVectorMath');scale.operation='SCALE';scale.inputs['Scale'].default_value=1/7.
t.links.new(vec.outputs[0],scale.inputs[0])
atlas=t.nodes.new('ShaderNodeTexImage')
atlas.image=bpy.data.images.load(str(root/'work/dronefit/ground_field.jpg'))
t.links.new(scale.outputs[0],atlas.inputs[0])
mix=t.nodes.new('ShaderNodeMixRGB');mix.inputs[0].default_value=.78
t.links.new(original,mix.inputs[1]);t.links.new(atlas.outputs[0],mix.inputs[2])
shade=t.nodes.new('ShaderNodeMixRGB');shade.blend_type='MULTIPLY';shade.inputs[0].default_value=1
shade.inputs[2].default_value=(.187,.29,.09,1) if natural else (.184,.30,.073,1)
t.links.new(mix.outputs[0],shade.inputs[1]);t.links.new(shade.outputs[0],bs.inputs['Base Color'])

edge=material('Rolled zinc',(.38,.40,.41),.42,.69)
rust=material('Oxide',(.074,.035,.017),.64,.18)
washer=material('Coupler',(.127,.134,.112),.35,.57)
dark=material('Wet silt',(.048,.028,.011),.36)
def add(name,v,f,m,col,uv=None,smooth=False):
    vs=np.array(v,dtype='f').reshape(-1,3)
    fs=np.asarray(f,dtype='i').reshape(-1,3)
    mesh=bpy.data.meshes.new(name)
    mesh.vertices.add(len(vs));mesh.vertices.foreach_set('co',vs.ravel())
    mesh.loops.add(fs.size);mesh.loops.foreach_set('vertex_index',fs.ravel())
    mesh.polygons.add(len(fs));mesh.polygons.foreach_set('loop_start',np.arange(len(fs),dtype='i')*3)
    if smooth:mesh.polygons.foreach_set('use_smooth',np.ones(len(fs),dtype=bool))
    mesh.update(calc_edges=True)
    if uv is not None:
        a=mesh.uv_layers.new(name='Field projection')
        a.data.foreach_set('uv',np.asarray(uv,'f').reshape(-1,2)[fs].ravel())
    mesh.materials.append(m)
    o=bpy.data.objects.new(name,mesh)
    col.objects.link(o)
    return o
def grid(name,col,m,nu,nv,fn,reverse=False,smooth=True,mask=None):
    u,v=np.meshgrid(np.linspace(0,1,nu+1),np.linspace(0,1,nv+1),indexing='ij')
    pts,uv=fn(u,v)
    idx=np.arange(u.size).reshape(u.shape)[:-1,:-1].ravel()
    b=idx+nv+1
    faces=np.stack([idx,b,b+1,idx,b+1,idx+1],axis=1).reshape(-1,3)
    if reverse:faces=faces[:,::-1]
    co=np.stack(pts,-1).reshape(-1,3)
    if mask is not None:faces=faces[mask(co[faces].mean(axis=1))]
    return add(name,co,faces,m,col,np.stack(uv,-1),smooth)
def curve(name,col,m,points,r):
    path=bpy.data.curves.new(name,'CURVE');path.dimensions='3D';path.bevel_depth=r;path.bevel_resolution=2
    line=path.splines.new('POLY');line.points.add(len(points)-1)
    line.points.foreach_set('co',np.column_stack([points,np.ones(len(points))]).astype('f').ravel())
    path.materials.append(m)
    ob=bpy.data.objects.new(name,path);col.objects.link(ob);return ob

# Profile of the bevelled outlet, measured approximately from several sides.
length=1.87
extra=.535
radius=.608
sampled=np.load(root/'work/dronefit/ground_grid.npz')
observed=sampled['z'];confidence=sampled['confidence']*(~sampled['exclude'])
def terrain_sample(x,y,z,d):
    a=(x+4)*30;b=(y+3.5)*30
    i=math.floor(a);j=math.floor(b)
    if not(0<=i<210 and 0<=j<210):return z
    A=a-i;B=b-j
    def sample(m):return (1-B)*((1-A)*m[j,i]+A*m[j,i+1])+B*((1-A)*m[j+1,i]+A*m[j+1,i+1])
    w=max(0.,min(1.,min(i,209-i,j,209-j)/18,d*4))*sample(confidence)
    return z+min(.22,max(-.22,sample(observed)-.065-z))*w*.92

def crest(u):
    return .6+radius-.749*u-.186*u*u
def wing(u,v,sign):
    x=-length*u
    z=.003+v*(crest(u)-.003)
    y=np.sqrt(np.maximum(0.,radius**2-np.maximum(0.,z-.60)**2))+extra*u
    y-=np.maximum(.0,(radius-np.sqrt(np.maximum(0.,radius**2-np.maximum(.0,.60-z)**2))))*np.exp(-u*10.)
    y+=.003*np.sin(6*u+v*1.7)*np.sin(pi*v)+.004*np.sin(14*u)*v
    return (x,y*sign,z),(u*.97+.015,(z+.035*np.exp(-u*5)+.006*np.sin(33*u))/1.32)
for j,side in enumerate((1,-1)):
    ob=grid('Flared sheet '+str(j),metal,plate[j],220,112,lambda u,v:wing(u,v,side),side==-1)
    mod=ob.modifiers.new('Sheet thickness','SOLIDIFY');mod.thickness=.005
    rim=[wing(u,1,side)[0] for u in np.linspace(0,1,280)]
    curve('Rolled hem',metal,edge,rim,.009)
    curve('Leading edge',metal,edge,[wing(1,v,side)[0] for v in np.linspace(0,1,60)],.008)
    curve('Foot seam',metal,rust,[wing(u,.038/crest(u),side)[0] for u in np.linspace(0,1,120)],.004)
def lip(x,r,delta,m,name):
    pts=[(x, r*cos(a),.6+r*sin(a)) for a in np.linspace(0,2*pi,181)]
    curve(name,pipe,m,pts,delta)
def bore(a,b,material,step,rough):
    def make(u,v):
        x=a+u*(b-a);theta=(v-.5)*2*np.pi
        phase=2*np.pi*x/.0665-9*theta
        rad=.6+rough*np.sin(phase)+.0008*np.sin(23*theta+4*x)
        return (x,-rad*np.sin(theta),.6-rad*np.cos(theta)),(x/6.144,1-v)
    grid('Barrel %0.2f m'%a,pipe,material,math.ceil((b-a)/step),144,make,True)
bore(-.009,5.5,zinc,.0048,.0076)
bore(5.5,14.5,zinc,.008,.0076)
bore(14.5,66,liner,.11,0.)
for x in [0, .066,2.1,4.1,6.1,8.1,10.1,12.1,14.5,*np.arange(16.5,66,2)]:
    lip(x,.598,.009,washer if x<14.5 else edge,'Collar')
    lip(x+.014,.598,.004,rust,'Joint wear')
for x in [.04,2.1,4.1]:
    for a in np.linspace(.12,2*pi-.12,10):
        bpy.ops.mesh.primitive_cylinder_add(vertices=6,radius=.006,depth=.007,location=(x,.587*cos(a),.6+.587*sin(a)),rotation=(a-pi/2,0,0))
        o=bpy.context.object;o.name='Galvanized hex bolt';o.data.materials.append(edge)
        for co in list(o.users_collection):co.objects.unlink(o)
        metal.objects.link(o)

# The two side slopes meet the actual rolled lip at its varying plan width.
def side_width(x):
    u=np.clip(-x/length,0.,1.)
    return np.sqrt(np.maximum(0,radius**2-np.maximum(0.,crest(u)-.60)**2))+extra*u
def height(x,y):
    if x<0 and abs(y)<side_width(x):return None
    u=max(0.,min(1.,-x/length))
    z=crest(u)+max(0,x)*.34
    if x<-length:z=max(.095,.295+(x+length)*.32)
    d=max(0,abs(y)-side_width(x))
    k=min(1,d*4+.025)
    if natural:
        k*=.83-.42*min(1,max(0,(abs(y)+max(0,x)-2)/2.4))
    z+=k*(.046*sin(x*6.8-y*4.9)+.058*sin(x*3.42+y*4.37)+.031*sin(13.1*y+10.4*x)+.014*cos(y*25.6-21*x)+.009*sin(x*76+y*51))
    z+=min(.52,d*.12)*min(1,max(0,-x*.66))
    z=terrain_sample(x,y,z,d)
    if natural:
        z+=.004*sin(63*y+18*x+2*sin(x*8-y*3))
    else:z+=.008*sin(63*y+18*x)
    if x<-length:z-=min(.035,(-x-length)*.12)
    return z
for sign in [1,-1]:
    def bank(u,v):
        x=np.interp(u,[0,.1,.55,1],[-8,-length,0,9])
        span=side_width(x)
        y=(span+(9-span)*v**1.48)*sign
        h=np.array([height(float(a),float(b)) for a,b in zip(x.ravel(),y.ravel())],dtype=float).reshape(u.shape)
        h=np.nan_to_num(h,nan=.16)
        return (x,y,h-.017),(x/2.5,y/2.5)
    grid('Cut bank',earth,dirt,470,212,bank,sign==-1)
# Covered edge, underside and sloped return of soil.
for side in [1,-1]:
    def back(u,v):
        x=-length*u
        z=.003+v*(crest(u)-.003)
        _,y,_=wing(u,v,side)[0]
        return (x,y+side*(.016+v*0),z+.002),(x/2,z/2)
    grid('Edge substrate',earth,dirt,180,72,back,side==-1)
def ramp(u,v):
    x=-u*length
    return (x,(2*v-1)*(.62+extra*u),.007+.009*u+.006*np.sin(6*v+u)+.008*np.cos(11*v+u*3)),(x/1.8,v)
grid('Deposited silt on apron',water,mud,160,120,ramp,True)
curve('Apron edge',metal,rust,[(-length,y,.012) for y in np.linspace(-1.16,1.16,90)],.023)
def bed(u,v):
    x=-length+.003-u*7;y=(v*2-1)*1.152
    return (x,y,-.012+.024*np.sin(x*6+y*5)+.013*np.sin(27*x-16*y)+.087*(np.abs(y)/1.17)**6),(x/2,y/2)
grid('Pebble bed',water,mud,176,123,bed,True)
# Close off corners at the contact between round barrel and flat apron.
for sign in [1,-1]:
    def close(u,v):
        y=u*.616;z=(.602-np.sqrt(np.maximum(0,.591**2-y*y)))*v
        return (u*0+.004,y*sign,z),(u,z/1.32)
    grid('Shoulder infill',metal,plate[0],104,5,close,sign==1)
def water_surface(u,v):
    x=-8.9+u*75
    w=np.interp(x,[-9,-1.87,.0,.64,65.8,66],[.89,1.14,.24,.157,.157,.225])
    w=np.where((x<0)&(x>=-length),.61-.29*x-.34*np.exp(x*5.),w)
    y=(v*2-1)*w
    z=np.interp(x,[-9,-2.4,-2.,0,1.,66],[.041,.038,.055,.05,.027,.027])
    k=np.maximum(0,np.minimum(1,(-x-.4)*.56))
    z+=k*(.00198*np.sin(73*x+2*np.sin(16*y))+.00123*np.sin(48*x+13*y)+.00084*np.cos(57*x+y*19))
    if natural:
        z+=k*(.0017*np.sin(48*x+5*np.sin(x*4+9*y))+.0013*np.cos(28*x-10*y+2*np.sin(x*9+y*16)))
    z+=.00027*np.cos(80*x+19*y)
    return (x,y,z),(x,y)
aqua=material('Runoff | water 1.333',(.894,.883,.836),.039)
t=aqua.node_tree
bs=t.nodes.get('Principled BSDF')
bs.inputs['Transmission Weight'].default_value=1.
bs.inputs['IOR'].default_value=1.333
tex=t.nodes.new('ShaderNodeTexNoise');tex.inputs['Scale'].default_value=29.;tex.inputs['Detail'].default_value=4
coord=t.nodes.new('ShaderNodeTexCoord')
t.links.new(coord.outputs['UV'],tex.inputs['Vector'])
bump=t.nodes.new('ShaderNodeBump');bump.inputs['Strength'].default_value=.47;bump.inputs['Distance'].default_value=.0036
t.links.new(tex.outputs['Fac'],bump.inputs['Height']);t.links.new(bump.outputs['Normal'],bs.inputs['Normal'])
grid('Flow surface',water,aqua,4500,74,water_surface)
# Fractured gravel, flecks, moss and bubbles.
from mathutils import Vector
import bmesh
bm=bmesh.new()
bmesh.ops.create_icosphere(bm,subdivisions=1,radius=1)
bm.verts.ensure_lookup_table();bm.verts.index_update()
verts=np.array([tuple(v.co) for v in bm.verts]);faces=np.array([[q.index for q in f.verts] for f in bm.faces]);bm.free()
def rubble(name,col,material,items):
    if not len(items):return
    v=np.empty((len(items),len(verts),3))
    for i,(x,y,z,r,vertical) in enumerate(items):
        a=ran(0,6.28);co=verts*[r,r*ran(.49,1.2),r*vertical]
        co*=ran(.71,1.32,(len(verts),1))
        v[i]=co@np.array([[cos(a),sin(a),0],[-sin(a),cos(a),0],[0,0,1]])+[x,y,z]
    add(name,v,faces[None,:,:]+np.arange(len(items))[:,None,None]*len(verts),material,col)
# Sloped end caps keep the exposed soil continuous under the rolled edges.
for sign in (-1,1):
    def endcap(u,v):
        x=-length-4*u;y=sign*(radius+extra-.129+.157*v+.043*np.sin(u*38)+.023*np.cos(u*116))
        z=np.array([height(float(a),float(b)) or .05 for a,b in zip(x.ravel(),y.ravel())]).reshape(x.shape)
        return (x,y,(z+.052)*v-.052*(1-v)),(x/3,y/2)
    grid('Bank end',earth,dirt,160,8,endcap)
    def seal(u,v):
        return (-length+.008+u*.026,sign*(.608+extra+v*.04),-.04+.343*v),(u,v)
    grid('Ground seam',earth,dirt,4,4,seal)
    for j in range(2):
        def slope(u,v):
            y=sign*(1.139+.5*u)
            z=.27*(v-.31)
            return (-length+.03+u*.25,y,z),(y*.6,z*.8)
        if j==0:grid('Bank return',earth,dirt,24,18,slope)

for ix,color in enumerate([(.133,.121,.096),(.263,.196,.135),(.078,.054,.041),(.35,.307,.253)]):
    stones=[]
    for i in range(1300):
        x,y=ran(-4.4,2),ran(-2.5,2.5)
        h=height(x,y)
        if h is not None:stones.append((x,y,h-.014,.005+.037*ran()**4,.57))
        elif -length<x<-.21 and abs(y)<.62-.21*x:
            stones.append((x,y,.012,.001+.022*ran()**6,.43))
        elif x<-length:stones.append((x,y,.005,.003+.05*ran()**3,.61))
    for i in range(530):
        x,y=ran(0,6),ran(-.32,.32)
        stones.append((x,y,.60-sqrt(.36-y*y),.002+.026*ran()**5,.37))
    rubble('Gravel %d'%ix,water,material('Gravel %d'%ix,color,.76),stones)
for side in (1,-1):
    moss=[]
    for i in range(5200):
        u=ran(0,1);x=-u*length
        if sin(u*37)+sin(u*9)+ran(-1.6,1.6)<.78:continue
        y=wing(u,.093/crest(u),side)[0][1]-.004*side
        z=.089+.017*sin(27*u)+ran(-.016,.029)
        moss.append((x,y,z,ran(.001,.006),.89))
    rubble('Waterline moss',metal,material('Moss '+str(side),(.026,.049,.003),.82),moss)
bubbles=[]
for i in range(240):
    x,y=ran(-1.84,-.12),ran(-.68,.68)
    z=.053-.0025*x
    if natural:
        width=.61-.29*x-.34*exp(x*5.)
        y*=min(1,.92*width/.68)
        z=water_surface((x+8.9)/75,.5+.5*y/width)[0][2]
        bubbles.append((x,y,z+.00008,ran(.001,.0065),.22))
    else:bubbles.append((x,y,z+.0007,ran(.001,.008),.23))
rubble('Foam',water,material('Foam',(.79,.83,.80),.24),bubbles)
add_plants(height)
# Second row of unsown tufts across the lip and along the discharge edge.
from foliage import Batch
stems=Batch()
for j in range(6800):
    if j<4600:
        x,y=ran(-1.8,2.6),ran(-2.45,2.4)
        g=height(x,y)
        if g is None or g<.15:continue
    elif j<6350:
        x=ran(-3.1,-1.82);y=ran(.855,1.38)*rng.choice([-1,1]);g=.042+.12*max(0,abs(y)-1)
    else:
        x=ran(.024,.175);y=ran(-.50,.46);g=height(x,y)
    span=ran(.06,.21)
    for i in range(5):
        angle=ran(0,6.283)
        C=cos(angle);S=sin(angle)
        w0=ran(.0013,.0037);r=ran(.4,1.04);tone=ran(.5,1.3)
        blade=[]
        for k in range(5):
            t=k*.25
            bend=span*(.21*t+.46*t*t)/r
            w1=(1-t**2)*w0
            blade.append((x+C*bend,y+S*bend,g-.023+span*r*t*(1.45-t*.6),-S*w1,C*w1,w1*.3,.36+.77*t))
        stems.strip(blade,(.17*tone,.265*tone,.014*tone) if ran()>.08 else (.32,.234,.13))
stems.emit(earth,'Fine sedges',.38,True)
for i in range(13):
    y=ran(-.32,.48)
    length_root=ran(.04,.31)
    curve('Hanging fibre',earth,dark,[(-.032-.08*t+.009*sin(t*5),y+.022*sin(5*t),1.253-t*length_root) for t in np.linspace(0,1,11)],ran(.0006,.0022))


def lamp(name,kind,pos,aim,power,color):
    data=bpy.data.lights.new(name,kind)
    data.energy=power;data.color=color
    ob=bpy.data.objects.new(name,data);camset.objects.link(ob)
    ob.location=pos;ob.rotation_euler=(Vector(aim)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
    return ob
sun=lamp('Afternoon sun','SUN',(-1.4,2.94,7),(0,0,0),4.95,(1,.95,.9))
sun.data.angle=.048
w=bpy.data.worlds.new('Skylight');w.use_nodes=True;s.world=w
bg=w.node_tree.nodes.get('Background');bg.inputs[0].default_value=(.67,.807,1,1);bg.inputs[1].default_value=1.43
# Inspection beam is toggled only on the interior cameras.
beam=lamp('Inspection beam','SPOT',(0,0,.6),(2,0,.6),0,(1,.982,.944))
beam.data.spot_size=1.98;beam.data.spot_blend=.88;beam.data.shadow_soft_size=.029
def camera(name,eye,aim,lens=23,rot=None):
    d=bpy.data.cameras.new(name);d.lens=lens;d.clip_start=.01;d.clip_end=180
    ob=bpy.data.objects.new(name,d);camset.objects.link(ob);ob.location=eye
    ob.rotation_euler=(Vector(aim)-Vector(eye)).to_track_quat('-Z','Y').to_euler() if rot is None else Matrix(rot).to_euler()
    return ob
fit=json.load(open(root/'work/dronefit/metric_cameras.json'))
for name in ['3_066','1_170','1_216','2_120','3_004']:
    ref=fit['extrinsics'][name]
    drone=camera(name,ref['center'],None,fit['f']*36/1600,ref['rotation_camera_to_world'])
    if name=='3_066':s.camera=drone

if natural:
    low=camera('Runoff',(-3.12,.64,.35),(.01,-.04,.527),26)
    low.data.dof.use_dof=True
    low.data.dof.focus_distance=2.68
    low.data.dof.aperture_fstop=3.4
    low.data.dof.aperture_blades=7
camera('Entry',(-2.74,-.43,1.14),(.23,.0,.54),20)
camera('Phone',(-1.08,.11,.77),(1.1,.032,.16),21)
camera('Field',(-3.52,1.15,1.74),(-.4,-.06,.705),22)
camera('Walk',(-4.,.4,1.01),(.12,0,.61),21)
camera('Throat',(-.62,.074,.73),(1,.02,.60),17)
camera('Inside',(2.3,0,.63),(8,0,.59),16.2)
camera('Station5',(5.,.035,.61),(10,0,.64),16.2)
camera('Invert',(.55,.022,.63),(1.57,.023,.19),17.5)
camera('Seam',(13.88,0,.62),(18,0,.60),16.2)
# Background shrubs on the bank. Keep all plants outside the approach and pipe.
twigs=Batch()
for n in range(250):
    x=ran(-1.1,5.3);y=ran(-7.6,-3.73)
    z=height(x,y)-.12
    ht=ran(.23,2.3)
    phi=ran(0.,6.28)
    X=x+ht*.27*cos(phi);Y=y+ht*.27*sin(phi)
    curve('Hedgerow',earth,dark,[(x,y,z),(.48*X+.52*x,.65*y+.35*Y,z+ht*.61),(X,Y,z+ht)],ran(.007,.021))
    for j in range(10):
        a=j*2.35
        start=np.array([X,Y,z+ht])-np.array([X-x,Y-y,ht])*(j*.07)
        delta=np.array([.37*cos(a),.41*sin(a),.32])*ht*.82
        twigs.strip([(*start,.005,.005,0,.54),(*(start+delta),.0004,.0004,0,.88)],(.07,.05,.023))
        for k in range(10):
            root0=start+delta*(.13+.084*k)
            b=k*2.27
            r=ran(.047,.115)
            color=ran(.44,1.12)
            twigs.strip([(*root0,.002,0,0,.47),(*(root0+[r*.5*cos(b),r*.5*sin(b),r*.39]),-r*.32*sin(b),r*.32*cos(b),.004,.74),(*(root0+[r*cos(b),r*sin(b),r*.41]),0,0,0,1)],(.076*color,.138*color,.02*color))
twigs.emit(earth,'Hedgerow foliage',.18)
# Reed patches on the stream margin, including the exposed cut end.
reeds=Batch()
for i in range(2600):
    x=ran(-3.7,-1.69)
    sign=rng.choice([-1.,1.])
    y=sign*ran(.87,1.35)
    if x>-length and abs(y)<1.12:continue
    z=.025+max(0,abs(y)-1.03)*.52
    c=ran(.6,1.16)
    h=ran(.075,.37)
    a=ran(0,6.28);dx=cos(a);dy=sin(a);w0=ran(.003,.012)
    parts=[]
    for k in range(5):
        t=k*.25;r=h*t*(.3+.46*t);w0t=w0*(1-t*t)
        parts.append((x+r*dx,y+r*dy,z+h*t*(1.33-t*.7),-dy*w0t,dx*w0t,w0t*.31,.33+.67*t))
    reeds.strip(parts,(.115*c,.223*c,.012),)
reeds.emit(earth,'Water grass',.34,True)
# A broad sky break reflected across the moving surface.
over=lamp('Sky gap','AREA',(2.1,-3.6,5.4),(-1.,0.,.04),480,(.85,.927,1.))
over.data.shape='RECTANGLE';over.data.size=2.1;over.data.size_y=2.9
for area in bpy.context.screen.areas:
    if area.type=='VIEW_3D':area.spaces.active.region_3d.view_perspective='CAMERA'
if natural:
    # Soften and irregularize the bed margin.
    for k in range(12):
        x=ran(-2,-.12);u=-x/length
        sign=rng.choice([-1,1])
        y=sign*(.57+extra*u-.24*exp(-u*10.))
        material1=material('Straw weathered '+str(k),(.099,.059,.019),.9)
        curve('Washed reeds',water,material1,[(x+t*.021,y-sign*.22*t,.055+.003*sin(t*5.)) for t in np.linspace(0,1,7)],ran(.0007,.0019))
    from optics import atmosphere
    atmosphere(s,sun,over,bg,w,aqua,camset)
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(root/('model/Culvert110_natural.blend' if natural else 'model/Culvert110_portal.blend')),compress=True)
