# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
"""Spring woodland beyond the surveyed creek, and a separate distant-only environment."""
from pathlib import Path
from math import sin,cos,pi,tau,atan2,sqrt
import argparse,os,random,sys,time
import bpy,numpy as np
from mathutils import Vector as V

root=Path(__file__).resolve().parents[1]
work=root/'work/grove'
site=root/'site/grove'
assets=root/'site/forest'
output=root/'model/Culvert110_grove.blend'
lib=work/'layers.blend'
ap=argparse.ArgumentParser()
ap.add_argument('--make',action='store_true')
ap.add_argument('--save',action='store_true')
ap.add_argument('--compose',action='store_true')
ap.add_argument('--distant',action='store_true')
ap.add_argument('--preview',default='')
ap.add_argument('--exposure',type=float,default=2.15)
ap.add_argument('--width',type=int,default=2048)
ap.add_argument('--samples',type=int,default=8)
ap.add_argument('shots',nargs='*')
args=ap.parse_args()
rng=random.Random(1129)
u=rng.uniform;r=rng.random;pick=rng.choice
zero=V((0,0,0))
eye=V((-.66,.08,1.32))
bpy.context.preferences.filepaths.save_version=0
def load(path):
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    bpy.context.preferences.filepaths.save_version=0

def sky(scene):
    world=bpy.data.worlds.new('Cloudbreak • May')
    scene.world=world
    world.use_nodes=True
    t=world.node_tree
    bg=t.nodes['Background'];bg.inputs[1].default_value=.84
    img=t.nodes.new('ShaderNodeTexEnvironment')
    img.image=bpy.data.images.load(str(root/'work/wood/nature_reserve_forest_4k.hdr'))
    rot=t.nodes.new('ShaderNodeMapping');rot.inputs['Rotation'].default_value[2]=-1.24
    t.links.new(t.nodes.new('ShaderNodeTexCoord').outputs[0],rot.inputs[0]);t.links.new(rot.outputs[0],img.inputs[0])
    t.links.new(img.outputs[0],bg.inputs[0])
    # Directly visible sky has no embedded trees. Physical geometry supplies every silhouette.
    t.links.new(bg.outputs[0],t.nodes['World Output'].inputs[0])
    ray=t.nodes.new('ShaderNodeLightPath')
    mix=t.nodes.new('ShaderNodeMixShader')
    c=t.nodes.new('ShaderNodeBackground');c.inputs[0].default_value=(.77,.859,.95,1);c.inputs[1].default_value=1.31
    z=t.nodes.new('ShaderNodeSeparateXYZ')
    t.links.new(t.nodes.new('ShaderNodeTexCoord').outputs[0],z.inputs[0])
    ramp=t.nodes.new('ShaderNodeValToRGB')
    for idx,h,color in [(0,.0,(.68,.765,.826,1.)),(1,.98,(.103,.169,.27,1.))]:
        el=ramp.color_ramp.elements[idx];el.position=h;el.color=color
    t.links.new(z.outputs[2],ramp.inputs[0]);t.links.new(ramp.outputs[0],c.inputs[0])
    t.links.new(ray.outputs['Is Camera Ray'],mix.inputs[0])
    t.links.new(bg.outputs[0],mix.inputs[1]);t.links.new(c.outputs[0],mix.inputs[2])
    t.links.new(mix.outputs[0],t.nodes['World Output'].inputs[0])

def illum(s):
    sun=bpy.data.objects.get('Afternoon sun')
    if sun is None:
        d=bpy.data.lights.new('Afternoon sun','SUN')
        sun=bpy.data.objects.new('Afternoon sun',d);s.collection.objects.link(sun)
    sun.rotation_euler=V((-.33,.38,-.8)).to_track_quat('-Z','Y').to_euler()
    sun.data.energy=2.14;sun.data.color=(1.,.915,.79);sun.data.angle=.097
    s.render.engine='CYCLES';s.view_settings.view_transform='AgX'
    s.view_settings.look='AgX - Medium High Contrast'
    s.view_settings.exposure=args.exposure

def shader(label,file=None,gain=1):
    m=bpy.data.materials.new(label)
    m.use_nodes=True;t=m.node_tree
    def node(name):return t.nodes.new('ShaderNode'+name)
    link=t.links.new;bs=t.nodes['Principled BSDF']
    bs.inputs['Roughness'].default_value=.73
    bs.inputs['Specular IOR Level'].default_value=.15
    ob=node('ObjectInfo')
    if file:
        tx=node('TexImage');tx.image=bpy.data.images.load(str(assets/file))
        hue=node('HueSaturation');hue.inputs[1].default_value=.72
        hue.inputs[2].default_value=gain
        link(tx.outputs[0],hue.inputs['Color'])
        mix=node('MixRGB');mix.blend_type='MULTIPLY';mix.inputs[0].default_value=.77
        link(hue.outputs[0],mix.inputs[1]);link(ob.outputs['Color'],mix.inputs[2])
        link(mix.outputs[0],bs.inputs[0])
        bump=node('Bump');bump.inputs['Strength'].default_value=.69
        bump.inputs['Distance'].default_value=.024
        link(tx.outputs[0],bump.inputs['Height']);link(bump.outputs[0],bs.inputs['Normal'])
        surface=bs.outputs[0]
    else:
        pigment=node('VertexColor');pigment.layer_name='Pigment'
        mul=node('MixRGB');mul.blend_type='MULTIPLY';mul.inputs[0].default_value=.84
        link(pigment.outputs[0],mul.inputs[1]);link(ob.outputs['Color'],mul.inputs[2]);link(mul.outputs[0],bs.inputs[0])
        trans=node('BsdfTranslucent');link(mul.outputs[0],trans.inputs[0])
        mix=node('MixShader');mix.inputs[0].default_value=.47
        link(bs.outputs[0],mix.inputs[1]);link(trans.outputs[0],mix.inputs[2])
        surface=mix.outputs[0]
    # Subtle depth-dependent skylight in camera rays only (aerial perspective).
    fog=node('Emission');fog.inputs[0].default_value=(.119,.155,.174,1)
    ray=node('LightPath');ramp=node('MapRange');ramp.inputs[1].default_value=9.;ramp.inputs[2].default_value=61.
    ramp.inputs[3].default_value=0.;ramp.inputs[4].default_value=.31
    link(ray.outputs['Ray Length'],ramp.inputs[0])
    a=node('Math');a.operation='MULTIPLY'
    link(ray.outputs['Is Camera Ray'],a.inputs[0]);link(ramp.outputs[0],a.inputs[1])
    m2=node('MixShader');link(a.outputs[0],m2.inputs[0]);link(surface,m2.inputs[1]);link(fog.outputs[0],m2.inputs[2])
    link(m2.outputs[0],t.nodes['Material Output'].inputs[0])
    return m

def geo(name,v,f,mat,tex=None,pigment=None):
    d=bpy.data.meshes.new(name)
    v=np.asarray(v,'f').reshape(-1,3);f=np.asarray(f,'i').reshape(-1,3)
    d.vertices.add(len(v));d.vertices.foreach_set('co',v.ravel())
    d.loops.add(f.size);d.loops.foreach_set('vertex_index',f.ravel())
    d.polygons.add(len(f));d.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
    d.polygons.foreach_set('use_smooth',np.ones(len(f),dtype=bool))
    d.update(calc_edges=True)
    if tex is not None:
        layer=d.uv_layers.new(name='UV')
        layer.data.foreach_set('uv',np.asarray(tex,'f').reshape(-1,2)[f].ravel())
    if pigment is not None:
        a=d.color_attributes.new(name='Pigment',type='BYTE_COLOR',domain='POINT')
        a.data.foreach_set('color',np.asarray(pigment,'f').ravel())
    d.materials.append(mat)
    return d

def side(angle,d,z):return V((cos(angle)*d,sin(angle)*d,z))

def shape(label,tree,bark,green,amount):
    # Individual branches curve irregularly. Larger branches have coarse bark UVs,
    # and progressively thinner twigs carry small clusters of folded individual leaves.
    xyz=[];faces=[];uv=[];lv=[];lf=[];rgb=[]
    def limb(a,b,w,v,n=4):
        h=b-a;d=h.length
        x=h.orthogonal().normalized();y=h.cross(x).normalized()
        k=len(xyz);q=u(0,2)
        for j in range(n+1):
            t=j*tau/n;p=x*cos(t)+y*sin(t)
            xyz.extend((a+p*w,b+p*v));uv.extend(((w*t,q),(v*t,q+d*.77)))
            if j:
                z=k+2*j
                faces.extend(((z-2,z,z-1),(z-1,z,z+1)))
    def leaf(a,t,size,tint):
        w=size*u(.21,.47);f=V((w*cos(t+.5*pi),w*sin(t+.5*pi),u(-.9,.9)*w))
        d=side(t,size,size*u(-.71,.84))
        b=a+d*.43+V((0,0,.13*size));k=len(lv)
        lv.extend([a,b-f,b+V((0,0,.08*size)),b+f,a+d])
        lf.extend(((k,k+1,k+2),(k+1,k+4,k+2),(k+2,k+4,k+3),(k,k+2,k+3)))
        c=tint*u(.58,1.13)
        for power in (.39,.87,1.07,.73,1.12):
            p=c*power;rgb.append((p*.215,p*.337,p*.041,1.))
    def sprig(a,yaw,size,tint):
        v=side(yaw,size,size*u(-.4,.99));mid=a+v*.46+side(yaw+1.57,size*.13,size*.12);tip=a+v
        limb(a,mid,.006 if tree else .003,.003,3);limb(mid,tip,.003,.001,3)
        if r()<amount:
            for j in range(8):
                h=j/8
                pt=a.lerp(mid,2*h) if h<.5 else mid.lerp(tip,2*h-1)
                leaf(pt,yaw+2.41*j,u(.079,.187) if tree else u(.057,.125),tint)
    height=15. if tree else 1.94
    radius=u(.125,.30) if tree else .022
    trunk=[zero]
    count=15 if tree else 7
    axis=u(0,tau);lean=u(.014,.17) if tree else u(.14,.36)
    for i in range(count):
        p=trunk[-1]
        t=i/count
        new=p+side(axis,lean*height/count,height/count)+side(u(0,tau),u(.015,.11) if tree else .052,0)
        limb(p,new,radius*(1-t**1.5)*(1.39 if i==0 else 1),max(.003,radius*(1-((i+1)/count)**1.5)),9 if tree else 5)
        trunk.append(new)
    branchcount=22 if tree else 10
    base=u(.18,.52) if tree else u(.08,.23)
    for j in range(branchcount):
        h=(base+(1-base)*j/branchcount)*count
        a=trunk[int(h)].lerp(trunk[int(h)+1],h%1)
        theta=j*2.404+u(-.6,.6)
        length=(u(1.24,3.1) if tree else u(.24,.76))*(1.21-.69*(h/count)**3)
        tint=u(.63,1.05)
        w=radius*u(.125,.345)
        for k in range(4):
            b=a+side(theta+u(-.3,.36),.27*length,length*u(-.046,.29))
            limb(a,b,w*(1-k*.214),w*(.8-k*.224),5)
            for sign in [-1,1]:
                child=b.lerp(a,u(0,.54))
                az=theta+sign*u(.38,1.4)
                size=length*u(.24,.66)
                split=child+side(az,size*.42,size*u(.1,.53))
                tip=split+side(az+u(-.45,.38),size*.55,size*u(.12,.64))
                limb(child,split,w*.27,w*.16);limb(split,tip,w*.16,w*.09)
                for z in range(5 if tree else 4):
                    f=u(0,1)
                    pivot=child.lerp(split,2*f) if f<.5 else split.lerp(tip,2*f-1)
                    sprig(pivot,az+u(-1.63,1.63),u(.22,.57) if tree else u(.11,.31),tint)
            a=b
    return geo(label+' bark',xyz,faces,bark,uv),geo(label+' leaves',lv,lf,green,pigment=rgb)

def plant(meshes,col,pos,theta,scale,zscale):
    c=u(.49,1.26);g=u(.81,1.29)
    for i,data in enumerate(meshes):
        ob=bpy.data.objects.new(data.name,data);col.objects.link(ob)
        ob.location=pos;ob.rotation_euler.z=theta;ob.scale=(scale,scale,zscale)
        ob.color=(c,c*.99,c*.95,1) if not i else (g*u(.60,.97),g,g*u(.73,1.18),1)

def altitude(x,y):
    d=np.hypot(x,y)
    grade=np.clip((d-35)/30,0,1)**1.4*(9.3+np.sin(x*.31+y*.04)*1.7+np.cos(y*.39)*1.45)
    return grade+.34+np.clip((d-12)/11,0,1)*(.93+.67*np.sin(y*.27+x*.13)+.51*np.cos(x*.34-y*.13))+.15*np.sin(1.47*y+x*.49)*np.cos(.77*x-.54*y)+.069*np.cos(3*y+2*x)

def layers(s):
    sky(s);illum(s)
    col=bpy.data.collections.new('Grove • distant woodland')
    s.collection.children.link(col)
    bark=shader('Grove • spring bark','bark.jpg',.88)
    green=shader('Grove • new leaves')
    duff=shader('Grove • humus','forest_leaves_03.jpg',.52)
    trees=[shape('Canopy '+str(i),True,bark,green,a) for i,a in enumerate([.11,.29,.51,.81,.41,.68,.97])]
    brush=[shape('Hawthorn '+str(i),False,bark,green,a) for i,a in enumerate([.45,.87,.97,.67])]
    for i in range(618):
        theta=u(0,tau);d=sqrt(u(11.6**2,53**2));x=cos(theta)*d;y=sin(theta)*d
        if x < -9 and x>-23 and abs(y-1.2)<1.84:continue
        h=u(.62,1.52)
        plant(pick(trees),col,(x,y,altitude(x,y)-.21),u(0,tau),h*u(.64,1.26),h)
    for i in range(1030):
        theta=u(0,tau);d=u(10.9,34);x=cos(theta)*d;y=sin(theta)*d
        if x < -9 and x>-23 and abs(y-1.2)<1.53:continue
        h=u(.29,1.21)
        plant(pick(brush),col,(x,y,altitude(x,y)-.12),u(0,tau),h*u(.7,1.45),h)
    # Heterogeneous sapling and overstory heights interrupt the distant skyline.
    for i in range(1060):
        theta=u(0,tau);d=u(14.,63.)
        x=cos(theta)*d;y=sin(theta)*d
        h=u(.17,.71) if i<797 else u(.58,1.34)
        plant(pick(trees),col,(x,y,altitude(x,y)-.28),u(0,tau),h*u(.57,1.22),h)
    # Continue the bed below the camera into a closed, rolling forest floor.
    x,y=np.meshgrid(np.linspace(-71,71,420),np.linspace(-71,71,420))
    z=altitude(x,y)-.54*np.clip((11-np.hypot(x,y))/4,0,1)
    v=np.stack((x,y,z),-1).reshape(-1,3)
    q=np.arange(x.size).reshape(x.shape)[:-1,:-1].ravel()
    f=q[:,None]+np.array([[0,1,420,1,421,420]])
    floor=geo('Grove • floor',v,f,duff,v[:,:2]/2.21)
    col.objects.link(bpy.data.objects.new('Grove • floor',floor))
    d=bpy.data.cameras.new('Horizon')
    ob=bpy.data.objects.new('Horizon',d);s.collection.objects.link(ob)
    ob.location=eye;s.camera=ob

def compose():
    load(root/'model/Culvert110_woodland.blend')
    s=bpy.context.scene
    print("Loaded original",time.time(),flush=True)
    ts=[o for o in s.objects if o.name.startswith(('tree_small_02','jacaranda_tree'))]
    positions=[(o.name.startswith('tree_small_02'),tuple(o.location),o.rotation_euler.z,tuple(o.scale)) for o in ts]
    for ob in ts:
        ob.hide_render=True;ob.hide_viewport=True
    layers(s)
    print("Grove built",time.time(),flush=True)
    col=bpy.data.collections['Grove • distant woodland']
    # The near stream and canal bank retain their surveyed profile.
    floor=bpy.data.objects['Grove • floor'].data
    verts=np.empty((len(floor.vertices),3),'f')
    floor.vertices.foreach_get('co',verts.ravel())
    def taper(x,y):
        channel=np.exp(-((y-1.76)/4.8)**2)*np.clip((x+22.4)/2.1,0,1)*np.clip(-x,0,1)
        bank=np.clip((14-np.hypot(x,y))/6,0,1)
        return np.maximum(bank*1.72,channel*1.63)
    verts[:,2]-=taper(verts[:,0],verts[:,1])
    floor.vertices.foreach_set('co',verts.ravel());floor.update()
    discard=[]
    for o in col.objects:
        if o.data==floor:continue
        x,y,z=o.location
        if x>2 and abs(y)<24:discard.append(o);continue
        o.location.z-=float(taper(x,y))
    for ob in discard:ob.hide_render=True;ob.hide_viewport=True
    print("Thinned canal side",time.time(),flush=True)
    # Rebuild spring crowns at the existing trunk locations with bent twigs and individual leaves.
    branch=bpy.data.collections.new('08  Creek canopy')
    s.collection.children.link(branch)
    def shapes(prefix,n):
        return [tuple(bpy.data.meshes[prefix+' '+str(i)+' '+kind] for kind in ('bark','leaves')) for i in range(n)]
    dense=[tuple(pair) for pair in shapes('Canopy',7)]
    young=[tuple(pair) for pair in shapes('Hawthorn',4)]
    for small,p,angle,(x,y,z) in positions:
        if small:
            plant(pick(young),branch,p,angle,x*1.55,z*1.51)
        else:
            plant(pick(dense),branch,p,angle,x*1.61,z*1.23)
    # The hand-placed smooth trunks are preserved, with a new irregular crown starting at the fork.
    bark=bpy.data.objects['Creek bark'].data
    v=np.empty((len(bark.vertices),3),'f');bark.vertices.foreach_get('co',v.ravel())
    # Graft the smaller lateral leaders into the existing trunk instead of leaving a second flared base.
    grafts=[]
    for wood,foliage in dense:
        narrow=wood.copy()
        for j in range(15):
            for end in [0,1]:
                ring=[narrow.vertices[j*20+2*k+end] for k in range(10)]
                middle=sum((a.co for a in ring[:9]),zero.copy())/9
                radius=.055*(1-((j+end)/15)**2)+.001
                for vertex in ring:
                    vertex.co=middle+(vertex.co-middle).normalized()*radius
        narrow.update()
        grafts.append((narrow,foliage))
    for i in range(0,len(v)-550,560):
        if np.linalg.norm(v[i+10]-v[i])>.01:break
        root0=v[i:i+10].mean(0)
        tip=v[i+52:i+59].mean(0)
        if tip[2]-root0[2]<4:continue
        apex=root0*.43+tip*.57
        plant(pick(grafts[1:]),branch,apex,u(0,tau),u(.45,1.02),(tip[2]-root0[2])*u(.033,.052))
    # Bridge the edge of the near creek geometry with irregular low spring growth.
    bed=bpy.data.objects['Creek bank'].data
    arr=np.empty((len(bed.vertices),3),'f');bed.vertices.foreach_get('co',arr.ravel())
    for index in range(306):
        x,y,z=pick(arr)
        if z<.16 or x< -19 or x> -3.1 or abs(y)>14:continue
        if abs(y)<4.2 and x>-7.2:continue
        if abs(y)<2.1 and x> -9:continue
        h=u(.17,.91)
        plant(pick(young),branch,(x,y,z-.09),u(0,tau),h*u(.72,1.4),h)
    # Turn under the creek-bank seam away from the bank toe and soften it with young growth.
    for sign in [-1,1]:
        side=arr[(arr[:,0]>-1.95)&(arr[:,1]*sign>1.41)]
        x,y,z=side.T;k=np.arange(len(side)-1)
        cap=np.vstack([side,np.column_stack([x+.16,y,z-.51])])
        f=k[:,None]+np.array([[0,1,len(side),1,len(side)+1,len(side)]])
        m=geo('Creek fold',cap,f,bpy.data.materials['Creek bank'],cap[:,[1,2]])
        branch.objects.link(bpy.data.objects.new('Creek fold',m))
        for _ in range(49):
            x,y,z=pick(side)
            if abs(y)<2.03 or abs(y)>10:continue
            h=u(.11,.49)*min(abs(y)*.29,1.6)
            plant(pick(young),branch,(x-.04,y,z-.08),u(0,tau),h*u(.71,1.52),h)
    # Near trunks are pale gray-brown in the May drone pass.
    wood=bpy.data.materials['Creek bark']
    tint=wood.node_tree.nodes.get('Mix')
    for node in wood.node_tree.nodes:
        if node.type=='MIX_RGB':node.inputs[2].default_value=(.93,.99,1.06,1.)
    s['grove']='Visual forest extension beyond about 11 m. Near trunk positions guided by drone footage. Canopy, farther terrain and leaf distribution are inferred.'
    s.camera=bpy.data.objects['Creek']
    illum(s)
    if args.save:
        print("Saving",time.time(),flush=True)
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=str(output),compress=True)

if args.compose:compose()
elif args.make:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version=0
    layers(bpy.context.scene)
    bpy.ops.wm.save_as_mainfile(filepath=str(lib),compress=False)
else:
    load(lib if args.distant else output)
s=bpy.context.scene
illum(s)
dev=bpy.context.preferences.addons['cycles'].preferences
dev.compute_device_type='OPTIX'
for device in dev.get_devices_for_type('OPTIX'):device.use=device.type=='OPTIX'
s.cycles.device='GPU'
s.cycles.samples=args.samples;s.cycles.denoiser='OPTIX'
s.cycles.adaptive_threshold=.024 if args.samples>10 else .064
s.cycles.max_bounces=5;s.cycles.diffuse_bounces=2
s.render.use_persistent_data=True
s.render.resolution_percentage=100
for shot in args.shots:
    pano=shot.endswith('-sphere') or shot=='horizon'
    cam=bpy.data.objects['Horizon' if shot=='horizon' else shot.split('-')[0]]
    s.camera=cam
    if pano:
        cam.data.type='PANO';cam.data.panorama_type='EQUIRECTANGULAR'
        cam.rotation_euler=V((-1,0,0) if shot in ('horizon','Creek-sphere') else (1,0,0)).to_track_quat('-Z','Y').to_euler()
    width=args.width if pano else min(args.width,1920)
    s.cycles.samples=args.samples if pano else max(args.samples,42) if not args.preview else args.samples
    s.render.resolution_x=width;s.render.resolution_y=width//2 if pano else round(width*9/16)
    s.render.image_settings.file_format='JPEG' if pano else 'PNG';s.render.image_settings.quality=96
    s.render.filepath=str((work if args.preview else site)/(args.preview+shot+('.jpg' if pano else '.png')))
    bpy.ops.render.render(write_still=True)
