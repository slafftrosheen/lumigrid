"""Secondary components & service envelopes, mm. Run after shells.py."""
from shells import OUT, D, bd, block, pin, KEYS, TERMS
from itertools import combinations
def populated(k):
    board=bd.import_step(OUT/(k+'-fit.step'))
    shapes=list(board.children)
    def add(n,p,col='#444a4f'):
        assert p.is_valid
        p.label=n;p.color=col
        shapes.append(p)
    def blk(n,color,*args):add(n,block(*args),color)
    green='#19835f';gray='#a3afbc';ink='#15181e';gold='#e4a948'
    if k=='R':
        blk('USB C',gray,0,-67.405,.05,3.26,8.94,7.15,.42)
        blk('J3 and mating shell',gray,25,-62,-11.6,-1.6,8.3,5.2,.35)
        blk('Battery allowance',gray,0,-32,-11.4,-2.4,56,44,2)
        blk('Radio including plug',gray,-12,38,0,5.5,18,19.2,.24)
        blk('Insulator',ink,0,36,6.61,7.09,52,36.4,.4)
        blk('LCD glass allowance',ink,0,36,7.1,9.2,51.8,36.2,.35)
        for x in [-23.9,23.9]:blk('Tape '+str(x),gray,x,36,9.2,9.6,3.2,31,.2)
        pet=block(0,0,11.6,11.87,80,140,8)-block(0,35.6,11,12,42.4,32.4,.9)
        for x in [-20,20]:pet=pet-pin(x,2,11,12,4)
        add('Graphic carrier',pet,'#313439')
        blk('Lens',ink,0,35.6,11.89,12.18,46.6,36.2,2.4)
        for i,(x,y) in enumerate(KEYS):
            blk('Switch '+str(i),gray,x,y,0,1.7,5.1,5.1,.22)
            actuator=pin(x,y,1.85,6.6,1.75)+pin(x,y,6.6,11.6,3.46)
            add('Key stem '+str(i),actuator)
            blk('Emboss '+str(i),gray,x,y,11.87,12.42,10.94,10.94,2.49)
            if not i:bd.export_step(actuator,OUT/'R10-stem.step')
        for x in [-20,20]:
            blk('Encoder '+str(x),gray,x,2,0,4.5,11.7,11.5,.4)
            add('Bush '+str(x),pin(x,2,4.5,11.5,3.5),gray)
            add('Shaft '+str(x),pin(x,2,11.5,24.5,3),gray)
            add('Bezel '+str(x),pin(x,2,11.87,12.82,12.25)-pin(x,2,11,13,4),ink)
            cap=pin(x,2,14.55,26.56,11)-pin(x,2,14,24.8,3.04)
            add('Knob '+str(x),cap,ink)
            if x<0:
                bd.export_step(cap,OUT/'R10-knob-gauge.step')
                bd.export_step(shapes[-2],OUT/'R10-bezel.step')
            assert 14.55-1.5-12.82>.2
        add('RF barrel',bd.Pos(0,72.95,1.65)*bd.Rot(90,0,0)*bd.Cylinder(3.14,14.4),gold)
        for name,y,l in [('inner',69.225,1.85),('outer',72.925,2.35)]:
            ring=pin(0,0,-l/2,l/2,4.78)-pin(0,0,-2,2,3.18)
            add(name+' hardware limit',bd.Pos(0,y,1.65)*bd.Rot(90,0,0)*ring,gold)
    else:
        for i,(x,y,width) in enumerate(TERMS):
            pw=width==10
            blk('J'+str([2,6,3,4,1][i]),green,x,y,0,14.1 if pw else 8.6,width+.9,10.8 if pw else 7.8,.15)
        blk('J8',ink,1.37,-2.85,0,9,5.1,15.3)
        blk('Radio including plug',gray,-12.95,-2.5,0,5.2,19.2,18,.24)
        add('RF barrel',pin(17,12,11.4,25.8,3.14),gold)
        for name,z,h in [('inner',13.4,1.85),('outer',17.4,2.35)]:
            add(name+' hardware limit',pin(17,12,z,z+h,4.78)-pin(17,12,z-.1,z+h+.1,3.18),gold)
    clashes=[];count=0
    for a,b in combinations(shapes,2):
        u,v=a.bounding_box(),b.bounding_box()
        if any(y<=x+1e-6 or j<=i+1e-6 for x,y,i,j in zip(u.min,v.max,v.min,u.max)):continue
        count+=1
        q=a&b
        if q and sum(t.volume for t in q.solids())>1e-5:clashes.append((a.label,b.label,round(q.volume,6)))
    print(k,len(shapes),'parts,',count,'possible overlaps checked. Clashes',clashes,flush=True)
    assert not clashes and count>5
    bd.export_step(bd.Compound(children=shapes),OUT/(k+'-interfaces.step'))
if __name__=='__main__':
    populated('E')
    populated('R')
