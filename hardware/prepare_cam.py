"""Rebuild current JLCPCB artwork and prototype placement pairs with KiCad 10."""
from pathlib import Path
import tempfile,subprocess,sys,zipfile,re,csv,collections
root=Path(__file__).resolve().parent
cli=sys.argv[1] if len(sys.argv)>1 else 'kicad-cli'
def run(*opts):
    subprocess.run([cli,'pcb',*opts],check=True,stdout=subprocess.DEVNULL)
def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(path,header,data):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f)
        w.writerow(header)
        w.writerows(data)
def commands(path):
    return [s for s in path.read_text().splitlines() if s and not s.startswith(('G04','%TF','%TO','%TA','%TD',';'))]
def export(name,count,tmp):
    rev=name=='RevE'
    remote=name in ('R10','R2')
    folder=root/('controller-rev-e' if rev else 'remote-r10' if name=='R10' else 'mini/'+name)
    pcb=folder/(('main' if rev else name)+'.kicad_pcb')
    run('drc','--refill-zones','--all-track-errors','--exit-code-violations',*([] if rev else ['--schematic-parity']),'-o',tmp/'drc.txt',pcb)
    run('export','gerbers','--no-x2','--no-netlist','--subtract-soldermask','-l','F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Silkscreen,B.Silkscreen,Edge.Cuts','-o',str(tmp)+'/',pcb)
    run('export','drill','--excellon-separate-th','-o',str(tmp)+'/',pcb)
    archive=folder/f'LumiGrid-{name}-JLCPCB.zip'
    with zipfile.ZipFile(tmp/'pcb.zip','w',zipfile.ZIP_DEFLATED) as z:
        for ext in ['gtl','g1','g2','gbl','gts','gbs','gto','gbo','gm1','drl']:
            f=next(tmp.glob('*-PTH.drl' if ext=='drl' else '*.'+ext))
            if rev:assert commands(f)==commands(folder/'fabrication'/(f.stem+('.drl' if ext=='drl' else '.gbr')))
            z.writestr(name+('-PTH' if ext=='drl' else '')+'.'+ext,f.read_bytes())
        holes=next(tmp.glob('*-NPTH.drl'))
        if any(s.startswith('X') for s in commands(holes)):z.writestr(name+'-NPTH.drl',holes.read_bytes())
    with zipfile.ZipFile(tmp/'pcb.zip') as z:assert not z.testzip()
    archive.write_bytes((tmp/'pcb.zip').read_bytes())
    print(name,archive.name,flush=True)
    a=folder/'assembly'
    a.mkdir(exist_ok=True)
    if not rev:
        run('export','pos','--format','csv','--units','mm','--exclude-dnp','-o',tmp/'pos.csv',pcb)
        places={r['Ref']:r for r in rows(tmp/'pos.csv')}
        parts={}
        if name=='R10':
            for row in rows(folder/'R10-BOM.csv'):
                if row['Scope']=='PCB':
                    for r in row['References'].split():parts[r]=(row['Reference MPN'],row['KiCad footprint'],row['LCSC reference'])
        else:
            for row in rows(folder/'parts.csv'):
                r=row['Ref']
                if r.startswith(('H','TP')) or (name=='P40' and r in ['J1','J2','J7']) or (name=='M1' and r in ['J5','J7']):continue
                parts[r]=(row['MPN'],row['Footprint'],row['LCSC reference'])
        groups=collections.defaultdict(list)
        placement=[]
        for r,(mpn,fp,code) in sorted(parts.items()):
            assert code and mpn,(r,mpn)
            groups[(mpn,fp,code)].append(r)
            p=places[r]
            x,y=float(p['PosX']),float(p['PosY'])
            # KiCad pin-1 anchors to nominal mechanical centers, mm.
            if remote and r.startswith('ENC'):
                x,y={'R10':{'ENC1':(19,-67),'ENC2':(59,-67)},'R2':{'ENC1':(31,-61)}}[name][r]
            if remote and r=='J3':x-=2;y-=.55
            if remote and r=='J2':y-=.21
            if name=='M1' and r=='J1':x+=1.75;y-=.2
            placement.append([r,f'{x:.4f}',f'{y:.4f}',{'top':'Top','bottom':'Bottom'}[p['Side']],f"{float(p['Rot'])%360:g}"])
        write(a/'CPL.csv',['Designator','Mid X','Mid Y','Layer','Rotation'],placement)
        write(a/'JLCPCB-BOM.csv',['Comment','Designator','Footprint','JLCPCB Part #'],[[m,','.join(rs),f,c] for (m,f,c),rs in groups.items()])
    refs=[r for row in rows(a/'JLCPCB-BOM.csv') for r in row['Designator'].split(',')]
    cpl=rows(a/'CPL.csv')
    assert len(set(refs))==len(refs)==len(cpl)==count and sorted(refs)==sorted(r['Designator'] for r in cpl)
    assert [r['Designator'] for r in cpl if r['Layer']=='Bottom']==(['J3'] if remote else [])
    if not rev:
        with zipfile.ZipFile(folder/f'LumiGrid-{name}-assembly.zip','w',zipfile.ZIP_DEFLATED) as z:
            for f in ('CPL.csv','JLCPCB-BOM.csv'):z.writestr(f,(a/f).read_bytes())
            z.writestr('Assembly.md',(root/'ASSEMBLY.md').read_bytes())
    print(name,len(refs),'unique fitted references',flush=True)
if __name__=='__main__':
    if not __debug__:raise ValueError('Run without -O')
    for board,count in [('RevE',83),('R10',78),('R2',51),('M1',43),('P40',18)]:
        with tempfile.TemporaryDirectory() as t: export(board,count,Path(t))
