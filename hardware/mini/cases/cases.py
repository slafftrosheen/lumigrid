"""A0 printed fit studies in mm. PCB origin is the centre of its top face."""
import build123d as bd
from pathlib import Path
import json
out=Path(__file__).resolve().parent
pieces={}
def block(x,y,z,end,w,l,r=0):
    profile=bd.RectangleRounded(w,l,r) if r else bd.Rectangle(w,l)
    return bd.Pos(x,y,z)*bd.extrude(profile,amount=end-z)
def pin(x,y,z,end,r):
    return bd.Pos(x,y,(z+end)/2)*bd.Cylinder(r,abs(end-z))
def port(x,y,z,w,h,r):
    return bd.Pos(x,y,z)*bd.Rot(90,0,0)*block(0,0,-5,5,w,h,r)
def shell(w,l,r,a,b):
    s=1 if b>a else -1
    case=block(0,0,a,b,w,l,r)
    edge=[e for e in case.edges() if abs(e.bounding_box().min.Z-b)<.001 and abs(e.bounding_box().max.Z-b)<.001]
    case=bd.fillet(edge,1.8)
    return case-block(0,0,a-.5*s,b-2*s,w-4,l-4,r-2)
def save(name,part,flip=False):
    assert part.is_valid and len(part.solids())==1,name
    part.label=name
    bd.export_step(part,out/(name+'.step'))
    printpart=bd.Rot(180,0,0)*part if flip else part
    dz=-printpart.bounding_box().min.Z
    printpart=bd.Pos(0,0,dz)*printpart
    bd.export_stl(printpart,out/(name+'.stl'),tolerance=.025,angular_tolerance=.12)
    pieces[name]=[flip,dz,round(part.volume,2)]
    print(name,pieces[name],flush=True)

# R2. Upper posts avoid the glass edges by terminating at the PCB on the rear.
holes=[(-26,41),(26,41),(-26,-41),(26,-27)]
base=shell(68,98,5,1.6,-14)
front=shell(68,98,5,1.6,11.6)
# Lower posts accept M2.5 plastite trial screws from the PCB face.
for x,y in holes:
    base=base+pin(x,y,-12.1,-1.6,2.4)
    base=base-pin(x,y,-11,-1,1.0)
front=front-block(0,22,9,13,43.2,33,1.6)-pin(0,-15,9,13,4.6)
for x in [-21,21]:
    front=front-pin(x,-15,9,13,3.8)
    # Floating plunger retained by overlay and flange.
save('R2-stem',pin(0,0,0,9.6,3.4)+pin(0,0,6.65,7.65,4.8))
for c in [port(0,-49,1.6,15,8,2),port(0,49,1.6,6.5,6.5,3.249)]:
    front=front-c
    base=base-c
save('R2-rear',base)
save('R2-front',front,True)
# M1 on lower rails, P40 top plane at z=20. Short flexible link inside east chase.
# Wide side post strips keep screws and link clear of both board outlines.
base=shell(70,65,5,15,-7)
front=shell(70,65,5,15,34)
for s in [-1,1]:
    for y in [-22,22]:
        x=s*29
        base=base+pin(x,y,-5.1,15,3.15)
        base=base-pin(x,y,-8,16,1.55)
        front=front+pin(x,y,15,32.1,3.15)
        front=front-pin(x,y,14,25,1.18)
    for y in [-16,13]:
        base=base+block(s*22.2,y,-5.1,-1.6,1.5,8)
    # Broad edge seats on independent webs for the P40 PCB
    for y in [-13,12]:
        base=base+block(s*25.8,y,-5.1,18.4,4.8,7)
        base=base+block(s*25.8,y,0.5,11,1.9,17)
        front=front+block(s*24.4,y,20.15,32.1,1.6,6)
    for y in [-13,-9,-5,-1,3,7,11,15]:
        front=front-block(24*s,y,31,35,7,1.65,.8)
# opposite cable entries for J1 and J2, separate logic opening
for y in [-32.5,32.5]:
    front=front-port(0,y,23.5,15.5,12,3)
base=base-port(-4.25,-32.5,3.2,11,10,1.5)
base=base-port(15,32.5,5,6.5,6.5,3.249)
save('M1-base',base)
save('M1-cover',front,True)
(out/'parts.json').write_text(json.dumps(pieces,indent=2)+'\n')
