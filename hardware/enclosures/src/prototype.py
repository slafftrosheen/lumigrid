"""Build with the CAD environment. One finished part per STL in mm."""
import build123d as bd
from pathlib import Path
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.StlAPI import StlAPI_Writer
import json
D=Path(__file__).resolve().parents[1]
P=D/'stl'
P.mkdir(exist_ok=True)
manifest={}
for name,axis,qty in [('R10-front','x',1),('R10-rear','',1),('R10-bezel','',2),('R10-stem','x',10),('R10-knob-gauge','x',2),('RevE-front','x',1),('RevE-rear','',1),('RevE-rail','y',2)]:
    obj=bd.import_step(D/'cad'/(name+'.step'))
    assert obj.is_valid and len(obj.solids())==1,name
    if axis=='x':obj=bd.Rot(180,0,0)*obj
    if axis=='y':obj=bd.Rot(0,90,0)*obj
    u=obj.bounding_box()
    obj=bd.Pos(-u.center().X,-u.center().Y,-u.min.Z)*obj
    mesh=BRepMesh_IncrementalMesh(obj.wrapped,.015,False,.12,True)
    assert mesh.IsDone()
    writer=StlAPI_Writer()
    writer.ASCIIMode=False
    assert writer.Write(obj.wrapped,str(P/(name+'.stl')))
    manifest[name]={'quantity':qty,'mm':[round(n,4) for n in u.size],'solid_mm3':round(obj.volume,5)}
    print(name,manifest[name],flush=True)
(D/'review/print-parts.json').write_text(json.dumps(manifest,indent=2))
