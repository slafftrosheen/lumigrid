"""LumiGrid injection mould study • mm • F.Cu z0 • North = +Y.
Run from hardware/enclosures. The mould blanks carry drafted pulls.
Check cad/mould/*.step along -z for fronts and +z for rears, ABS.
The finished solids include secondary end machining. All STLs use finished parts.
"""
from pathlib import Path
import math, json, sys
import build123d as bd
from bd_materials import plastics
from bd_materials.processes import molded

D=Path(__file__).resolve().parents[1]
OUT=D/'cad'
OUT.mkdir(exist_ok=True)
(OUT/'mould').mkdir(exist_ok=True)
(D/'review').mkdir(exist_ok=True)
(D/'work').mkdir(exist_ok=True)
RF_DIAMETER=6.5
KEYS=[(x,y) for x in (-30,-15,0,15,30) for y in (-31,-48)]
POSTS={'E':[(x,y) for x in (-29.2,29.2) for y in (-22,22)],
       'R':[(x,y) for x in (-34,34) for y in (64,-10,-64)]}
# width, length, corner radius, side stock, split, front and rear faces
SPEC={'E':(72,76.2,5,2,.1,17.4,-7.2),'R':(84,144,8.4,1.9,1.65,11.6,-14.4)}
TERMS=[(-13,29.15,10.5),(4.75,29.15,7),(-16.4,-29.15,10.5),(-5.25,-29.15,7),(16.95,-27.1,10)]
def rect(x,y,z,w,l,r):
    return bd.Pos(x,y,z)*(bd.RectangleRounded(w,l,r) if r else bd.Rectangle(w,l))
def block(x,y,z,end,w,l,r=0,draft=0):
    d=abs(end-z)*math.tan(math.radians(draft))
    return bd.loft([rect(x,y,z,w,l,r),rect(x,y,end,w-2*d,l-2*d,r-d if r else 0)],ruled=True)
def pin(x,y,z,end,rad,angle=0):
    return bd.Pos(x,y,z)*bd.extrude(bd.Circle(rad),amount=end-z,taper=angle)
def round_at(p,z,rad,maxlen=None):
    edges=[e for e in p.edges() if abs(e.bounding_box().min.Z-z)<1e-4 and abs(e.bounding_box().max.Z-z)<1e-4 and (maxlen is None or e.length<maxlen)]
    return bd.fillet(edges,rad) if edges else p
def end_tool(x,y,z,w,h,r):
    # mill normal to the short edge with the empty halves clamped in a fixture
    return bd.Pos(x,y,z)*bd.Rot(90,0,0)*block(0,0,-5,5,w,h,r)

def body(k,front,write_blank=True):
    w,l,r,t,s,u,v=SPEC[k]
    sign=1 if front else -1
    end=u if front else v
    roof=end-sign*2
    a=block(0,0,s,end,w,l,r,2.2)
    a=round_at(a,end,1.5 if k=='R' and front else 3.1)
    # crisp mould shutoff. Visual edge break only in Blender.
    cavity=block(0,0,s-sign*.5,roof,w-2*t+.035,l-2*t+.035,r-t+.0175,2.2)
    cavity=round_at(cavity,roof,1.05 if k=='R' and front else 1.1)
    a=a.cut(cavity)
    # Opposed cored tubes with root radius. Rear clears screw, front takes thread.
    landing=(0 if front else -1.6) if k=='R' else (1.55 if front else .05)
    bosses=[]; cuts=[]
    for x,y in POSTS[k]:
        if k=='E' and not front:
            cuts.append(pin(x,y,end-.1,roof+.1,1.56,2.1))
            continue
        # Outside and core taper in parallel for a uniform cored post.
        draft=2.1
        slope=math.tan(math.radians(draft))
        bore=.965 if front else 1.405
        bosses.append(pin(x,y,roof+sign*.1,landing,bore+1.178+(abs(landing-roof)+.1)*slope,draft))
        cuts.append(pin(x,y,end+.1*sign,landing-sign*.1,bore+(abs(landing-end)+.1)*slope,draft))
    if bosses:a=a.fuse(*bosses)
    roots=[e for e in a.edges() if e.geom_type==bd.GeomType.CIRCLE and abs(e.center().Z-roof)<1e-4 and 2.2<e.radius<3.12]
    if roots:a=bd.fillet(roots,.63)
    ops=[]
    if k=='R':
        # Drill along Y in a nest. Two spotfaces seat the nut and washer squarely.
        def counterbore(y0,y1,rad):
            return bd.Pos(0,(y0+y1)/2,s)*bd.Rot(90,0,0)*bd.Cylinder(rad,y1-y0)
        ops.extend([counterbore(66,78,RF_DIAMETER/2),counterbore(71.75,74,5.4),counterbore(68,70.15,5.4)])
        ops.append(end_tool(0,-72,s,15.4,8,2))
        if front:
            cuts.append(block(0,35.6,u+.1,roof-.1,43.2,33.2,1.45,2))
            cuts.extend(pin(x,2,u+.1,roof-.1,4.27,2) for x in (-20,20))
            cuts.extend(pin(x,y,u+.1,roof-.1,3.8,2) for x,y in KEYS)
    elif front:
        for x,y,width in TERMS:
            power=width==10
            cuts.append(block(x,y,u+.1,roof-.1,width+.7,5.9 if power else 4.65,1.55,2))
            if x==-5.25:continue   # one continuous cable mouth for J3 and J4
            if x==-16.4:x,width=-11.7,20.1
            high=9.3 if power else 6.55
            ops.append(end_tool(x,math.copysign(38.1,y),(high-3)/2,width+2.3,high+3,1.5))
        if RF_DIAMETER:cuts.append(pin(17,12,u+.1,roof-.1,RF_DIAMETER/2+.084,2.1))
        # ventilation on both sides of the legend
        for x in [-28,28]:
            for y in [-12,-9,-6,-3,0,3,6,9,12]:
                cuts.append(block(x,y,u+.1,roof-.1,6.6,1.52,.72,2))
    else:
        for x in (-16,-12,-8,-4,0,4,8,12,16):
            cuts.append(block(x,13,end-.1,roof+.1,1.8,18,.85,2))
    a=a.cut(*cuts)
    label=('R10' if k=='R' else 'RevE')+('-front' if front else '-rear')
    assert a.is_valid and len(a.solids())==1
    if write_blank:
        a.label=label+'-blank'
        bd.export_step(a,OUT/'mould'/(label+'.step'))
    volume=a.volume
    for tool in ops:a=a.cut(tool)
    print(label,'removed mm3',round(volume-a.volume,3),flush=True)
    assert a.is_valid and len(a.solids())==1
    a.label=label
    a.material=plastics.abs_(process=molded())
    a.color='#30353b' if front else '#20252a'
    return a
def pcb(k):
    if k=='E': p=block(0,0,-1.6,0,50,71)
    else:
        p=block(0,0,-1.6,0,78,138,5)-block(0,65,-2,1,34,14,2)
        p=bd.fillet([e for e in p.edges().filter_by(bd.Axis.Z) if abs(abs(e.center().X)-17)<.01 and e.center().Y>68],2)
        p=p.cut(*[pin(x,y,-2,1,1.4) for x,y in POSTS[k]])
    p.label=k+'-PCB'
    p.color='#15332e'
    return p
def export(p,step=True):
    print(p.label,p.is_valid,len(p.solids()),p.bounding_box().size,round(p.volume,2),flush=True)
    if step:bd.export_step(p,OUT/(p.label+'.step'))
    bd.export_stl(p,D/'work'/(p.label+'.stl'),tolerance=.009,angular_tolerance=.08)
def check(k,parts):
    front,back,p=parts
    probes=[p]
    if k=='E':
        probes+=[block(x,y,.0,14.1 if n==10 else 8.6,n+.9,10.8 if n==10 else 7.8) for x,y,n in TERMS]
        probes+=[block(1.37,-2.85,0,9,5.1,15.3),block(-12.95,-2.5,0,5.2,19.2,18)]
        if RF_DIAMETER:probes.append(pin(17,12,10,26,3.14))
        for sign in (-1,1):
            # Two identical 52 mm lengths of insulating channel. Rotate one by 180.
            rail=block(sign*28,0,-5.2,1.55,8.4,52)
            rail=rail.cut(block(sign*22.83,0,-1.6,.2,5,54))
            for y in (-22,22):rail=rail.cut(pin(sign*29.2,y,-6,2,1.47))
            assert rail.is_valid and len(rail.solids())==1
            rail.label='RevE-rail'+('-left' if sign<0 else '')
            rail.color='#46494c'
            parts.append(rail)
            probes.append(rail)
        export(rail)
    else:
        probes+=[block(0,-32,-11.4,-2.4,56,44,2),block(25,-62,-11.6,-1.6,8.3,5.2),block(0,-67.5,.05,3.26,9,7.2),block(0,36,7.1,9.2,51.8,36.2),block(-12,38,0,5.5,18,19.2),block(0,63.5,8,9.5,25.4,8.9)]
        if RF_DIAMETER:probes.append(bd.Pos(0,72,1.65)*bd.Rot(90,0,0)*bd.Cylinder(3.14,16))
        for x in [-20,20]:
            probes.extend([block(x,2,0,4.5,11.7,11.5),pin(x,2,4.5,11.5,3.5),pin(x,2,11.5,24.5,3)])
        for x,y in KEYS:probes.extend([block(x,y,0,1.7,5.1,5.1),pin(x,y,1.85,11.6,3.48)])
    def overlap(a,b):
        q=a&b
        return round(sum(c.volume for c in q.solids()),6) if q else 0
    assert overlap(p,block(0,0,-1,1,1,1))==1
    if k=='E':
        # screwdriver and wire approaches, external to the component bodies
        for x,y,n in TERMS:
            power=n==10
            for i in range(round(n/(5 if power else 3.5))):
                xx=x-n/2+(i+.5)*(5 if power else 3.5)
                driver=pin(xx,y,14.2 if power else 8.7,30,1.95 if power else 1.48)
                cable=bd.Pos(xx,math.copysign(39,y),5.2 if power else 3.15)*bd.Rot(90,0,0)*bd.Cylinder(2.4 if power else 1.85,14)
                assert all(not overlap(shell,tool) for tool in (driver,cable) for shell in [front,back])
        print('12 wire and 12 tool paths clear of shells',flush=True)
    test={'shell against shell':overlap(front,back)}
    for i,b in enumerate(probes):
        for a in [front,back]:
            test[a.label+' / '+str(i)]=overlap(a,b)
    for i,a in enumerate(probes):
        for j,b in enumerate(probes[:i]):
            if a.bounding_box().overlaps(b.bounding_box()) if hasattr(a.bounding_box(),'overlaps') else True:
                test[str(i)+' / '+str(j)]=overlap(a,b)
    print(k,'CLASHES',{name:v for name,v in test.items() if v},flush=True)
    (D/'review'/(k+'-fit.json')).write_text(json.dumps({'probe_bounds_mm':[[list(x.bounding_box().min),list(x.bounding_box().max)] for x in probes],'intersection_mm3':test},indent=1))
    assert not any(test.values())
if __name__=='__main__':
    for k in (sys.argv[1] if len(sys.argv)>1 else 'ER'):
        parts=[]
        for front in (True,False):
            part=body(k,front)
            export(part)
            parts.append(part)
        parts.append(pcb(k))
        export(parts[-1],False)
        check(k,parts)
        bd.export_step(bd.Compound(children=parts),OUT/(k+'-fit.step'))
