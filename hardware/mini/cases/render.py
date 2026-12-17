"""LumiGrid presentation scene. Dimensions are mm. bpy 4.5, Python 3.11."""
from pathlib import Path
import bpy as b,bmesh, math, json,sys
from math import sin,cos,pi,radians
from mathutils import Vector
D=Path(__file__).resolve().parents[1]
W=D/'cases'
b.ops.wm.read_factory_settings(use_empty=True)
S=b.context.scene
S.unit_settings.system='METRIC'
S.unit_settings.scale_length=.001
S.unit_settings.length_unit='MILLIMETERS'
S.render.engine='CYCLES'
S.cycles.samples=24
S.cycles.use_denoising=True
S.cycles.max_bounces=5
S.cycles.transparent_max_bounces=8
S.view_settings.view_transform='AgX'
S.view_settings.look='AgX - Medium High Contrast'
S.world=b.data.worlds.new('Cool studio')
S.world.use_nodes=True
S.world.node_tree.nodes.get('Background').inputs[0].default_value=(.53,.61,.78,1)
S.world.node_tree.nodes.get('Background').inputs[1].default_value=.36
def rgb(c):
    return tuple(((int(c[i:i+2],16)/255+.055)/1.055)**2.4 for i in [0,2,4])+(1,)
def finish(n,col,r=.4,m=0,tex=None,emit=0,grain=False,alpha=False):
    a=b.data.materials.new(n)
    a.use_nodes=True
    a.diffuse_color=rgb(col)
    tree=a.node_tree
    def node(t,x,y=0):
        v=tree.nodes.new('ShaderNode'+t);v.location=(x,y);return v
    def link(src,i,t,j):tree.links.new(src.outputs[i],t.inputs[j])
    p=tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value=rgb(col)
    p.inputs['Metallic'].default_value=m
    p.inputs['Roughness'].default_value=r
    p.inputs['Specular IOR Level'].default_value=.31
    if tex:
        t=node('TexImage',-610,300)
        t.image=b.data.images.load(str(W/(tex+'.png')),check_existing=True)
        t.extension='CLIP'
        link(t,0,p,0)
        if alpha:link(t,1,p,'Alpha')
        if emit:
            link(t,0,p,'Emission Color');p.inputs['Emission Strength'].default_value=emit
    if grain:
        co=node('TexCoord',-1000,-250);q=node('TexNoise',-770,-225)
        q.inputs['Scale'].default_value=8
        q.inputs['Detail'].default_value=2
        link(co,'Object',q,'Vector')
        j=node('Bump',-485,-200)
        j.inputs['Strength'].default_value=.20;j.inputs['Distance'].default_value=.017
        link(q,0,j,'Height');link(j,0,p,'Normal')
    return a
abs1=finish('Graphite | satin ABS','30353c',.41,grain=True)
abs2=finish('Basalt | underside','1b2027',.38,grain=True)
rim=finish('Bushed aluminium','3c444c',.32,.68)
knob=finish('Black anodised dial','1b1f26',.32,.42,grain=True)
stripe=finish('White index','f5f5ee',.29)
black=finish('Void','060a10',.58)
glass=finish('Smoked lens surround','0c1118',.15)
steel=finish('Satin nickel','b9c3cf',.26,.84)
tin=finish('Solder','c2c6c8',.27,.8)
brass=finish('Jack | gold flash','edaf4b',.245,.84)
ptfe=finish('Insulator','ffe6af')
cable=finish('Grey RF micro coax','889498')
mask=finish('Black solder resist','101e21',.34)
silicon=finish('IC mould','1e2125',.47)
ceramic=finish('MLCC','9a7550')
term=finish('Terminal green','007e5a',.36)
spring=finish('Spring copper','a57541',.35,.67)
def collection(n,par=None):
    c=b.data.collections.new(n);(par or S.collection).children.link(c);return c
def new(n,data,xyz,mat=None):
    o=b.data.objects.new(n,data);C.objects.link(o);o.parent=P;o.location=xyz
    if mat:o.data.materials.append(mat)
    return o
def mesh(n,v,f,xyz,mat,rad=0):
    data=b.data.meshes.new(n);data.from_pydata(v,[],f);data.update()
    o=new(n,data,xyz,mat)
    if rad:
        a=o.modifiers.new('Soft edge','BEVEL');a.segments=3;a.width=rad;a.harden_normals=True
        a.limit_method='ANGLE';a.angle_limit=.51
        a=o.modifiers.new('Face normals','WEIGHTED_NORMAL');a.keep_sharp=True
    return o
def extr(n,x,y,z,pts,h,mat,rad=0):
    a=len(pts)
    v=[(u,v,t) for t in (0,h) for u,v in pts]
    f=[list(reversed(range(a))),list(range(a,2*a))]+[(j,(j+1)%a,a+(j+1)%a,a+j) for j in range(a)]
    return mesh(n,v,f,(x,y,z),mat,rad)
def box(n,x,y,z,w,l,h,mat,rad=0,angle=0,corner=0):
    a=w/2;d=l/2;r=corner;pts=[]
    for j,(u,v) in enumerate([(a,d),(-a,d),(-a,-d),(a,-d)]):
        for i in range(10 if r else 1):
            t=(j+i/9)*pi/2
            pts.append((u-math.copysign(r,u)+r*cos(t),v-math.copysign(r,v)+r*sin(t)))
    o=extr(n,x,y,z,pts,h,mat,rad);o.rotation_euler.z=angle
    return o
def cyl(n,x,y,z,r,h,mat,edge=.0,N=48):
    o=extr(n,x,y,z,[(r*cos(2*pi*i/N),r*sin(2*pi*i/N)) for i in range(N)],h,mat,edge)
    if N>=24:
        for i in list(o.data.polygons)[2:]:i.use_smooth=True
    return o
def art(tex,x,y,z,w,l,emit=0,alpha=True,r=.45,angle=0):
    m=finish(tex,'ffffff',r,tex=tex,emit=emit,alpha=alpha)
    o=mesh(tex,[(-w/2,-l/2,0),(w/2,-l/2,0),(w/2,l/2,0),(-w/2,l/2,0)],[(0,1,2,3)],(x,y,z),m)
    uv=o.data.uv_layers.new()
    for p,q in zip(uv.data,[(0,0),(1,0),(1,1),(0,1)]):p.uv=q
    o.rotation_euler.z=angle
    return o
def solid(n,mat):
    b.ops.wm.stl_import(filepath=str(W/(n+'.stl')))
    o=b.context.object
    for c in list(o.users_collection):c.objects.unlink(o)
    C.objects.link(o);o.parent=P;o.data.materials.append(mat)
    bm=bmesh.new();bm.from_mesh(o.data);bm.normal_update()
    for f in bm.faces:f.smooth=True
    for e in bm.edges:e.smooth=e.calc_face_angle(2)<.55
    bm.to_mesh(o.data);bm.free()
    return o
def wire(n,pts,r,m,style='BEZIER'):
    d=b.data.curves.new(n,'CURVE');d.dimensions='3D';d.resolution_u=18;d.bevel_depth=r;d.bevel_resolution=4
    s=d.splines.new(style)
    if style=='BEZIER':
        s.bezier_points.add(len(pts)-1)
        for a,p in zip(s.bezier_points,pts):a.co=p;a.handle_left_type=a.handle_right_type='AUTO'
    else:
        s.points.add(len(pts)-1)
        for a,p in zip(s.points,pts):a.co=(*p,1)
    return new(n,d,(0,0,0),m)
def group(name,root,dz=0):
    global C,P
    C=collection(name,product);P=root;P=new(name,None,(0,0,0));P.empty_display_size=2
    if dz:
        P.keyframe_insert(data_path='location',frame=1);P.location.z=dz;P.keyframe_insert(data_path='location',frame=70);P.location.z=0
    return P
def rf(origin,rot):
    global P
    old=P;P=new('ANT • measured sample required',None,origin);P.rotation_euler.x=rot
    cyl('RF stem',0,0,-6,2.88,14.4,brass,.08)
    cyl('Inner stop',0,0,-3.45 if rot else -4,4.55,1.85,brass,.12,6)
    cyl('Washer',0,0,0,4.78,.5,brass,.085,80)
    cyl('Nut 8 AF',0,0,.49,4.62,1.87,brass,.14,6)
    wire('Helical thread',[(2.93*cos(t*pi/20),2.93*sin(t*pi/20),2.28+t*.705/40) for t in range(337)],.195,brass,'POLY')
    cyl('Mouth',0,0,8.398,2.32,.025,black)
    cyl('Dielectric',0,0,8.425,2.06,.02,ptfe)
    cyl('Contact',0,0,8.45,.62,.06,brass,.015)
    cyl('Bore',0,0,8.512,.34,.01,black)
    cyl('Heat shrink',0,0,-9,1.25,3,abs2,.2)
    P=old
def dial(x,theta):
    y=-15
    cyl('Shaft bezel',x,y,11.86,12.25,.56,black,.19,104)
    cyl('Hairline',x,y,12.4,11.94,.26,rim,.11,104)
    cyl('Shadow well',x,y,12.65,11.43,.17,black,.05,96)
    cyl('Skirt',x,y,14.55,10.94,1.32,knob,.25,112)
    pts=[]
    for i in range(76*4):
        t=i*2*pi/304;rad=(10.61,10.99,10.99,10.61)[i%4];pts.append((rad*cos(t),rad*sin(t)))
    extr('Straight knurl | 76',x,y,15.8,pts,9.52,knob,.07)
    cyl('Diamond cut lip',x,y,25.25,10.56,.52,rim,.175,112)
    cyl('Dial crown',x,y,25.62,10.16,.83,knob,.36,112)
    cyl('Thumb disc',x,y,26.42,8.98,.14,abs1,.055,112)
    box('Position',x-sin(theta)*7.92,y+cos(theta)*7.92,26.564,.77,3.8,.12,stripe,.04,theta,.38)
def terminal(x,y,n,pitch,s):
    big=pitch==5;w=n*pitch;h=14.1 if big else 8.6;depth=10.28 if big else 7.4
    y0=y+s*(.24 if big else .2)
    box('Terminal cage',x,y0,.04,w,depth,h*.58,term,.18)
    box('Terminal crown',x,y0,h*.57,w,depth*.76,h*.43,term,.23)
    for i in range(n):
        xx=x+(i-(n-1)/2)*pitch
        rr=pitch*.40
        cyl('Screw well',xx,y,h-.05,rr+.11,.12,black,.03)
        cyl('Clamp screw',xx,y,h+.06,rr-.06,.24,steel,.095)
        box('Driver slot',xx,y,h+.31,rr*1.76,.39,.03,black,.01,(.42+i*.83)*s)
        a=y0+s*depth*.5
        box('Conductor port',xx,a,1.02,pitch*.78,.15,h*.37,black,.07)
        box('Clamp plate',xx,a+s*.09,1.27,pitch*.58,.07,.45,spring,.029)
        box('Tinned contact',xx,y,-(4.3 if big else 3.5),.7,.52,4.4,tin,.07)
def light(name,xyz,size,width,watts,col):
    a=b.data.lights.new(name,'AREA');a.shape='RECTANGLE';a.size=size;a.size_y=width;a.energy=watts;a.color=col
    o=new(name,a,xyz);o.rotation_euler=(-o.location).to_track_quat('-Z','Y').to_euler()
import resvg_py, csv
from PIL import Image
parts=json.loads((W/'parts.json').read_text())
def raster(s,n):
    (W/(n+'.png')).write_bytes(resvg_py.svg_to_bytes(svg_string=s,width=1900))
raster((D/'R2/face-study.svg').read_text(encoding='utf8').replace('68mm','680').replace('98mm','980').replace('0 0 680 980','23 23 634 934').replace('font-family="Arial,sans-serif"','font-family="Arial"'),'R2-print')
raster("""<svg width="420" height="580" viewBox="0 0 420 580" xmlns="http://www.w3.org/2000/svg"><g font-family="Arial" font-weight="bold" fill="#ecf1f3">
<g fill="#eaf3ff"><path d="M25 94h16v16H25z M45 94h16v16H45z M25 114h16v16H25z M45 114h16v16H45z"/></g>
<text x="78" y="130" font-size="46">LumiGrid</text><text x="393" y="128" font-size="33" fill="#ffb356" text-anchor="end">M1</text>
<text x="210" y="35" text-anchor="middle" fill="#ffc670" font-size="24">▲    P1    LOAD −</text>
<path d="M25 161h370 M25 423h370" stroke="#64717e" stroke-width="2"/>
<path d="M26 257h49v-57h55v57h56v-57h54v57h57v-57h54v57h42" stroke="#ffb355" stroke-width="10" stroke-linejoin="round" fill="none"/>
<g fill="#69f0dc">"""+''.join('<rect x="%s" y="306" width="17" height="17" rx="3" opacity="%s"/>'%(26+i*27,.24+.76*(i%5)/4) for i in range(14))+"""
</g><text x="210" y="389" font-size="21" fill="#bcc5ce" text-anchor="middle" letter-spacing="3">RECLAME FABRIEK</text>
<text x="210" y="482" text-anchor="middle" font-size="24">A1   /   VIN +</text>
<text x="210" y="552" text-anchor="middle" fill="#ffc670" font-size="24">▼    PSU −</text></g></svg>""",'M1-print')
def shell(n,mat):
    obj=solid(n,mat)
    flip,dz,_=parts[n]
    if flip:obj.rotation_euler.x=pi
    obj.location.z=dz if flip else -dz
    return obj
def pcb(name,w,l):
    box(name,0,0,-1.6,w,l,1.6,mask,.15,corner=.6)
    for row in csv.DictReader((D/name/'parts.csv').open(encoding='utf-8-sig')):
        ref=row['Ref'];x=float(row['X'])-w/2;y=l/2-float(row['Y'])
        if ref.startswith(('TP','J','ENC')):continue
        if ref=='U1' and name!='P40':
            box('WROOM shield',x,y,0,16,16,3,steel,.45)
            continue
        a,c,h,mat=(5,6,1,silicon) if name=='P40' and ref.startswith('Q') else (3,3,1,silicon) if ref[0] in 'UQLD' else (1.55,.8,.6,ceramic if ref[0]=='C' else silicon)
        box(ref,x,y,0,a,c,h,mat,.08,radians(float(row['Deg'])))
        for sign in [-1,1]:
            box('pad',x+sign*a*.48,y,0,.4,c,.18,tin,.03)
C=collection('Studio');P=None
light('Key',(-110,-80,185),140,95,490000,(1,.96,.93))
light('Mint rim',(80,120,105),120,42,405000,(.48,.9,1))
light('Amber rim',(-95,100,65),76,28,158000,(1,.66,.33))
light('Fill',(60,-165,45),88,70,154000,(.8,.87,1))
cam=new('Studio lens',b.data.cameras.new('Studio'),(0,0,300))
cam.data.type='ORTHO';cam.data.clip_end=2000;S.camera=cam
product=collection('R2');R=product
rr=group('R2 body',None)
shell('R2-rear',abs2);rf((0,49,1.6),-pi/2)
group('R2 electronics',rr)
pcb('R2',62,92)
box('USB shell',0,-44,0,9,6.6,3.3,steel,.55)
box('USB mouth',0,-47.34,.4,8,.15,2.4,black,.07)
box('USB tongue',0,-47.45,1.3,6,.45,.5,abs1,.07)
box('Pack volume',0,-2,-9.6,35,48,6,silicon,.8)
box('Screen',0,22,6,51.8,36.2,3.4,glass,.35)
group('R2 fascia',rr,24)
shell('R2-front',abs1)
art('R2-print',0,0,11.67,63.4,93.4,.28,False,.36)
dial(0,-.7)
product=collection('M1');M=product
mr=group('M1 body',None)
shell('M1-base',abs2);rf((15,32.5,5),-pi/2)
pcb('M1',46,55);terminal(-4.25,-21.5,2,3.5,-1)
group('P40 power',mr,12)
P.location.z=20
P.keyframe_insert(data_path='location',frame=1);P.location.z=32;P.keyframe_insert(data_path='location',frame=70)
pcb('P40',50,48)
for side,yy in [(1,16.6),(-1,-7.4)]:
    cyl('Terminal land',0,yy,0,5.8,.25,brass,.05)
    cyl('Eyelet',0,yy,.3,5.5,1.8,tin,.23)
    cyl('Washer',0,yy,2.1,5,1,steel,.16)
    cyl('M5 clamp',0,yy,3.1,4.55,3.6,steel,.13,6)
    wire('Insulated lead',[(0,yy+side*5,2.7),(0,side*27,3.5),(0,side*37,3.5)],3.65,black)
    wire('Boot',[(0,side*29,3.5),(0,side*36,3.5)],5,abs2)
group('M1 enclosure',mr,48)
shell('M1-cover',abs1)
art('M1-print',0,0,34.06,42,58,.28)
S.frame_set(1)
S.render.film_transparent=True
S.cycles.samples=10
S.render.resolution_percentage=100
S.render.resolution_x=S.render.resolution_y=1180
S.render.image_settings.file_format='PNG'
S.render.image_settings.color_mode='RGBA'
S.frame_end=70
S.cycles.samples=12
S.render.threads_mode='FIXED';S.render.threads=6
for remote in [True,False]:
    R.hide_render=not remote;M.hide_render=remote
    name='R2' if remote else 'M1'
    target=Vector((0,1,2 if remote else 14))
    cam.location=target+Vector((89 if remote else -105,-127 if remote else -174,366 if remote else 278))
    cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
    cam.data.ortho_scale=129 if remote else 117
    S.render.filepath=str(W/(name+'.png'))
    b.ops.render.render(write_still=True)
    im=Image.open(W/(name+'.png'))
    im.save(W/(name+'.webp'),quality=92)
M.hide_render=R.hide_render=False;rr.location.x=-43;mr.location.x=44
cam.location=(82,-250,477)
cam.rotation_euler=(Vector((0,0,9))-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.ortho_scale=203
S.render.resolution_y=830
b.ops.file.pack_all()
b.ops.wm.save_as_mainfile(filepath=str(W/'LumiGrid-Mini.blend'),compress=True)
