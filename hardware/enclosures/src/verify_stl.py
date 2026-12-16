"""Verify the binary files, independently of STEP generation."""
import numpy as np, trimesh as tm, manifold3d as mf, json
from pathlib import Path
D=Path(__file__).resolve().parents[1]
parts=json.loads((D/'review/print-parts.json').read_text())
for name,s in parts.items():
    p=D/'stl'/(name+'.stl')
    m=tm.load_mesh(p,process=True)
    assert np.isfinite(m.vertices).all()
    solid=mf.Manifold(mf.Mesh(np.array(m.vertices,dtype='float32'),np.array(m.faces,dtype='uint32')))
    print(name,len(m.faces),m.is_volume,m.body_count,solid.status(),m.bounds[0,2],flush=True)
    assert m.is_volume and m.is_watertight and m.is_winding_consistent and m.body_count==1 and solid.status()==mf.Error.NoError
    assert np.allclose(m.extents,s['mm'],atol=.04) and abs(m.bounds[0,2])<.001
    assert abs(m.volume/s['solid_mm3']-1)<.005
    s.update(triangles=len(m.faces),watertight=True,manifold=True,single_volume=True,mesh_mm3=round(float(m.volume),5))
(D/'review/mesh-check.json').write_text(json.dumps(parts,indent=2))
