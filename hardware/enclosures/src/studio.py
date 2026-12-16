"""LumiGrid presentation scene. Dimensions are mm. bpy 4.5, Python 3.11."""
from pathlib import Path
import bpy as b,bmesh, math, json,sys
from math import sin,cos,pi,radians
from mathutils import Vector
D=Path(__file__).resolve().parents[1]
W=D/'work'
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
    y=2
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
def board(k):
    w,l=(50,71) if k=='E' else (78,138)
    solid(k+'-PCB',mask)
    art(k+'-ink',0,0,.011,w,l)
    for ref,(pkg,u,v,ang,pads) in json.loads((W/(k+'.json')).read_text()).items():
        x,y,a=u-w/2,l/2-v,radians(ang)
        if ref.startswith('H'):continue
        for uu,vv,dx,dy,t,drill,num in pads:
            xx,yy=uu-w/2,l/2-vv
            if drill:
                cyl(ref+' annulus',xx,yy,.005,min(dx,dy)/2,.05,brass,N=20)
                cyl(ref+' drill',xx,yy,.056,drill/2,.01,black,N=16)
                cyl(ref+' joint',xx,yy,-1.89,min(dx,dy)*.44,.32,tin,.12,20)
            elif ref.startswith('TP'):cyl(ref,xx,yy,-1.65,dx/2,.05,brass,N=24)
            else:
                box(ref+' land '+num,xx,yy,.012,dx,dy,.084,tin,.033,radians(t))
        if ref=='U1':
            def off(u,v):return (x+u*cos(a)-v*sin(a),y+u*sin(a)+v*cos(a))
            box('U1 | 32UE-N8',x,y,.1,18,19.2,.72,mask,.08,a)
            for i in [-1,1]:
                for j in range(14):box('Castellation',*off(i*8.74,8.41-j*1.27),.15,.62,.65,.7,brass,.05,a)
            for j in range(10):box('Castellation',*off(j*1.27-5.715,-9.3),.15,.7,.62,.7,brass,.05,a)
            box('Shield',*off(0,-1.18),.82,15.9,14.8,2.32,steel,.24,a)
            art('can',*off(0,-1.18),3.145,14,12,angle=a)
            cyl('U.FL',*off(-5.4,7.75),.82,1.43,1.63,brass,.13)
            cyl('Mated plug',*off(-5.4,7.75),2.45,1.29,.94,steel,.12)
        elif ref in ['J1','J2','J3','J4','J6'] and k=='E':
            terminal(sum(p[0] for p in pads)/len(pads)-25,y,len(pads),5 if ref=='J1' else 3.5,1 if y>0 else -1)
        elif ref=='J8':
            box('J8 • expansion',x+1.27,y-6.35,0,5.08,15.24,8.45,silicon,.14)
            for u,v,*_ in pads:
                box('Socket',u-25,35.5-v,8.46,1.35,1.35,.05,black,.02)
                box('J8 tail',u-25,35.5-v,-3.3,.55,.55,3.3,tin)
        elif ref=='J1' and k=='R':
            box('J1 flex latch',x,y,.05,3,8,.91,stripe,.14)
            box('Lock',x+1,y,.94,1.12,8,.28,silicon,.06)
        elif ref=='J2' and k=='R':
            box('USB-C',x,y-.205,.05,8.94,7.15,3.21,steel,.54)
            box('Receptacle',x,y-3.78,.34,8.31,.2,2.58,black,.09)
            box('Tongue',x,y-3.89,1.34,6.7,.12,.58,abs1,.044)
            for i in [-2.6,-1.9,-.6,.6,1.9,2.6]:box('VBUS / CC',x+i,y-3.96,1.73,.34,.06,.12,brass)
        elif ref=='J3' and k=='R':
            box('J3 • PH',25,-62,-8.1,8.1,4.7,6.5,stripe,.19)
            box('Plug',25,-62,-11.5,6.8,3.8,3.4,ptfe,.18)
        elif ref.startswith('ENC'):
            x=-20 if ref=='ENC1' else 20
            box(ref,x,2,.05,11.7,11.5,4.45,steel,.46)
            cyl('Bearing',x,2,4.5,4.65,.6,rim,.11)
            cyl('Bushing',x,2,5.1,3.44,6.4,steel,.15)
            for j in range(10):cyl('Thread',x,2,5.4+.59*j,3.54,.21,tin,.09)
            cyl('Push shaft',x,2,11.5,3,13,steel,.1)
        elif ref.startswith('SW'):
            q=5.1 if k=='R' else 2.5
            box(ref,x,y,.04,q,q,.92,silicon,.14)
            box('Plate',x,y,.96,q*.93,q*.93,.18,steel,.07)
            cyl('Tact',x,y,1.14,q*.313,.56,abs2,.1)
        elif ref.startswith(('TP','J')):continue
        elif ref[0] in 'RC':
            dx,dy,h=next((v for p,v in {'0805':(2,1.25,1.1),'1210':(3.2,2.5,2.2),'1206':(3.2,1.6,1.5)}.items() if p in pkg),(1.6,.8,.68 if ref[0]=='C' else .43))
            box(ref,x,y,.09,dx,dy,h,tin,.06,a)
            box(ref+' body',x,y,.105,dx*.68,dy+.012,h+.01,ceramic if ref[0]=='C' else black,.045,a)
        else:
            dx,dy,h=next((v for p,v in {'SO8FL':(5.1,5.8,1.1),'NR5040':(5,5,4),'TSSOP24':(4.4,7.8,1.15),'TSSOP':(4.4,6.5,1.15),'SOT23':(1.65,2.9,1.12),'SOT-23':(1.65,2.9,1.12),'SOD':(3.5,1.8,1.13),'SMB':(4.6,3.6,2.4),'WIP':(2.5,2,1.2),'MSOP':(3,3,1.1),'DLA':(2,2.5,.9),'451':(6.1,2.7,2.7)}.items() if p in pkg),(1.4,2,1))
            box(ref+' '+pkg,x,y,.105,dx,dy,h,rim if ref[0]=='L' else silicon,.12,a)
            if ref[0]=='U':cyl('Pin 1',x-.28*dx*cos(a)-.32*dy*sin(a),y-.28*dx*sin(a)+.32*dy*cos(a),h+.107,.13,.025,rim,N=14)
    if k=='E':
        wire('RF • unplug for service',[(-20.7,-7.9,3.14),(-19,-8,5.6),(-12,10,7),(-1,15,7),(11,14,6.1),(17,12,8.4)],.6,cable)
    else:
        wire('RF',[(-17.4,45.75,3.16),(-18,50,4.5),(-12,58,4.5),(-4,59,2.4),(0,63,1.65)],.57,cable)
        rf((0,71.75,1.65),-pi/2)
def product_scene(k):
    global C,P,product
    remote=k=='R';name='R10' if remote else 'RevE'
    product=collection('01   /   '+('R10   HANDSET' if remote else 'COMPACT   REV E'))
    C=product;P=None
    root=new(name+' | move assembly',None,(0,0,0));root.empty_display_size=6
    group(name+'   01   /   Base',root,-35)
    solid(name+'-rear',abs2)
    if remote:
        box('Protected LiPo • space study',0,-32,-11.4,56,44,9,steel,.95,corner=2)
        box('Insulating sheet',0,-32,-2.39,55.8,43.8,.18,abs1,.05,corner=2)
        box('Pack tail',0,-53,-10.65,54,2.5,7,spring,.36)
        for i,col in enumerate([silicon,ptfe,finish('BAT+','c23131')]):
            wire('Harness',[(12+i*2,-54,-9),(14+i*2,-58,-10),(21+i*2,-60,-11.8),(23+i*2,-62,-11.52)],.42,col)
    for x in ([-34,34] if remote else [-29.2,29.2]):
        for y in ([64,-10,-64] if remote else [-22,22]):
            z=-14.4 if remote else -7.2
            cyl('Fastener head',x,y,z-1.42,2.94,1.42,rim,.25)
            cyl('Thread envelope',x,y,z,1.14,20 if remote else 16,steel,.06,24)
            cyl('Recess',x,y,z-1.45,1,.04,black,N=6)
            cyl('Non-slip pad',x,y,z-2.25,3.12,.84,abs2,.18)
    group(name+'   02   /   PCB and radio',root,0)
    board(k)
    if remote:
        group('R10   03   /   LCD stack',root,32)
        box('Insulating backer',0,36,6.61,52,36.4,.48,abs1,.16)
        box('Display',0,36,7.1,51.8,36.2,2.1,black,.24)
        box('FPC',19.85,39,1.14,13.42,7,.14,spring,.06)
        box('FPC upturn',26.55,39,1.14,.14,7,6.8,spring)
        for x in [-23.9,23.9]:box('Foam bond',x,36,9.2,3.2,31,.4,abs2)
        art('studio',0,36,9.22,40.8,30.6,1.52,False,.39)
    else:
        group('RevE   03   /   Edge rails',root,0)
        for i in [-1,1]:
            o=solid('RevE-rail',abs1);o.scale.x=i
    group(name+'   04   /   Cover',root,76 if remote else 56)
    solid(name+'-front',abs1)
    if remote:
        for i in range(-30,31,15):
            for j in [-31,-48]:
                cyl('Plunger tip',i,j,1.85,1.75,4.75,abs2,.15)
                cyl('Guide',i,j,6.6,3.46,5,abs1,.18)
        group('R10   05   /   Embossed PET + lens',root,107)
        film=box('PET carrier',0,0,11.6,80,140,.27,abs1,.08,corner=8)
        for cut in [box('Lens aperture',0,35.6,11,42.4,32.4,2,black,corner=.9)]+[cyl('Bush',x,2,11,4,2,black) for x in [-20,20]]:
            m=film.modifiers.new('Die cut','BOOLEAN');m.operation='DIFFERENCE';m.object=cut
            cut.hide_render=True;cut.hide_set(True);cut.display_type='WIRE'
        art('panel',0,0,11.883,80,140)
        clear=finish('Optical window','16253c',.19)
        clear.node_tree.nodes.get('Principled BSDF').inputs['Alpha'].default_value=.11
        box('Hardcoat',0,35.6,11.89,46.6,36.2,.29,clear,.11,corner=2.4)
        for i in range(-30,31,15):
            for j in [-31,-48]:
                box('Emboss',i,j,11.89,10.94,10.94,.53,rim,.23,corner=2.49)
                art('key'+str(i+40)+'-'+str(70-j),i,j,12.431,11,11)
        group('R10   06   /   Dial pair',root,132)
        dial(-20,.77);dial(20,-.61)
    else:
        for x in [-29.2,29.2]:
            for y in [-22,22]:cyl('Service dot',x,y,17.4,2.55,.14,abs2,.045)
        art('legend',0,0,17.41,69,78)
        rf((17,12,17.4),0)
    return product,root
E,er=product_scene('E')
R,rr=product_scene('R')
C=collection('03   /   Light stage');P=None
def light(name,xyz,size,width,watts,col):
    a=b.data.lights.new(name,'AREA');a.shape='RECTANGLE';a.size=size;a.size_y=width;a.energy=watts;a.color=col
    o=new(name,a,xyz);o.rotation_euler=(-o.location).to_track_quat('-Z','Y').to_euler()
light('Left softbox',(-125,-95,210),165,120,680000,(1,.955,.92))
light('Cool kicker',(150,85,110),180,32,475000,(.68,.84,1))
light('North strip',(-50,190,115),140,25,310000,(.92,.98,1))
light('Face fill',(30,-240,60),98,115,175000,(.87,.94,1))
floor=box('Seamless paper',0,0,-18.7,3000,3000,2,finish('Mist','cbd4da',.67))
cam=new('Product camera',b.data.cameras.new('Studio 85 mm'),(0,0,500))
cam.data.lens=85;cam.data.clip_end=5000;S.camera=cam
S.frame_end=70
S.timeline_markers.new('Assembled',frame=1);S.timeline_markers.new('Exploded • unplug first',frame=70)
def shoot(name='LumiGrid',draft=False):
    for c in [E,R]:
        c.hide_render=False
        for g in c.children:g.hide_render=False
    S.frame_set(1)
    er.location=(-53,-6,-7.2);rr.location=(44,1,0)
    er.rotation_euler.z=.22;rr.rotation_euler.z=-.20
    scale=246;tilt=.39;target=(0,0,2)
    for o in b.data.objects:
        if o.name.startswith('Hardcoat'):o.hide_render=name=='Exploded'
        if o.name.startswith(('Thread envelope','RF • unplug')):o.hide_render=name=='Boards' or name.endswith('open')
    res=(2240,1600)
    floor.hide_render=False;S.render.film_transparent=False
    if name in ['R10','Compact','R10-open','Compact-open']:
        remote=name.startswith('R10')
        E.hide_render=remote;R.hide_render=not remote
        (rr if remote else er).location.x=0
        (rr if remote else er).location.y=0
        er.rotation_euler.z=.39;rr.rotation_euler.z=-.27
        scale=183 if remote else 131
        target=(0,0,5 if remote else 0)
        res=(1760,1760);tilt=.44 if remote else .64
        S.render.film_transparent=True;floor.hide_render=True
        if name.endswith('open'):
            for g in (R if remote else E).children:
                if any(t in g.name for t in ['Cover','Dial','PET','LCD']):g.hide_render=True
            tilt=.42
    if name=='Boards':
        for c in [R,E]:
            for g in c.children:
                if any(t in g.name for t in ['Cover','Dial','PET','LCD']):g.hide_render=True
        tilt=.4;scale=242
    if name=='Exploded':
        S.frame_set(70);floor.hide_render=True;S.render.film_transparent=True
        er.location=(-62,0,18);rr.location=(46,0,0);er.rotation_euler.z=.42;rr.rotation_euler.z=.34
        tilt=1.235;target=(0,0,52);scale=309;res=(2000,2000)
    if name=='Antenna':
        er.rotation_euler.z=pi+.22;rr.rotation_euler.z=pi-.22
        er.location.y=-8;rr.location.y=25;er.location.x=-56;rr.location.x=48
        tilt=1.08;target=(0,-16,3);scale=232;res=(2240,1260)
    if name=='Face':
        rr.rotation_euler.z=0;er.rotation_euler.z=0
        tilt=.001;scale=242;res=(2048,1536)
        S.render.film_transparent=True;floor.hide_render=True
    cam.location=Vector(target)+Vector((0,-sin(tilt),cos(tilt)))*(scale*85/36)
    cam.rotation_euler=(Vector(target)-cam.location).to_track_quat('-Z','Y').to_euler()
    S.render.resolution_x,S.render.resolution_y=res
    S.render.resolution_percentage=42 if draft else 100
    S.cycles.samples=5 if draft else 16
    S.render.threads_mode="FIXED";S.render.threads=11
    S.render.image_settings.file_format='PNG';S.render.image_settings.color_mode='RGBA'
    S.render.filepath=str((W if draft else D/'website')/(name+'.png'))
    b.context.view_layer.update()
for area in b.context.screen.areas:
    if area.type=='VIEW_3D':
        space=area.spaces.active;space.clip_end=5000;space.region_3d.view_distance=245;space.region_3d.view_perspective='CAMERA'
        space.overlay.show_overlays=False;space.shading.color_type='MATERIAL'
b.ops.object.select_all(action='DESELECT')
b.context.preferences.filepaths.save_version=0
shoot('Exploded')
detail=new('Exploded camera',cam.data.copy(),tuple(cam.location))
detail.rotation_euler=cam.rotation_euler.copy()
S.timeline_markers[0].camera=cam
S.timeline_markers[1].camera=detail
shoot()
S.camera=cam
S.render.filepath='//website/LumiGrid.png'
b.ops.file.pack_all()
b.ops.wm.save_as_mainfile(filepath=str(D/'LumiGrid.blend'),compress=True)
for nm in sys.argv[1:]:
    shoot(nm.strip('~'),nm.startswith('~'))
    b.ops.render.render(write_still=True)
