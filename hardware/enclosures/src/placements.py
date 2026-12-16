"""Invoke with KiCad's bundled Python, from the enclosures directory."""
import pcbnew as k, json, pathlib, hashlib
P=pathlib.Path
P('work').mkdir(exist_ok=True)
for model,path in [('E','../controller-rev-e/main.kicad_pcb'),('R','../remote-r10/R10.kicad_pcb')]:
    b=k.LoadBoard(path)
    out={}
    def xy(p):return [round(i/1e6,5) for i in [p.x,p.y]]
    for f in b.GetFootprints():
        pads=[xy(p.GetPosition())+xy(p.GetSize())+[round(p.GetOrientationDegrees(),3),p.GetDrillSize().x/1e6,p.GetNumber()] for p in f.Pads()]
        out[f.GetReference()]=[str(f.GetFPID().GetLibItemName()),*xy(f.GetPosition()),f.GetOrientationDegrees(),pads]
    print(path,hashlib.sha256(P(path).read_bytes()).hexdigest(),len(out))
    P('work/'+model+'.json').write_text(json.dumps(out,sort_keys=True,indent=1))
